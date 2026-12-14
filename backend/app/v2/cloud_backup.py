"""Occasional backup of the local v2 database to a cloud Postgres (Neon).

Run one backup now:  uv run --locked python -m backend.app.v2.cloud_backup
Show the last good backup:  uv run --locked python -m backend.app.v2.cloud_backup --status

The local database is only read. pg_dump runs inside the Podman container into one fixed dump file in the state
directory, and pg_restore reads that file inside the container and writes the cloud copy in a single transaction, so
a failed restore leaves the previous cloud copy in place. Cloud credentials reach the container as environment
variables inherited from this process (podman exec -e NAME), never in argv, a file, logs or exception text.
"""
import argparse
import atexit
import fcntl
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg

from backend.app.v2 import settings

CONTAINER = "aoo-postgres"
STATE_DIR = Path.home() / ".local" / "state" / "agent-of-odds"
STATE_PATH = STATE_DIR / "cloud_backup.json"
LOCK_PATH = STATE_DIR / "cloud_backup.lock"
DUMP_PATH = STATE_DIR / "cloud_backup.dump"
MAX_AGE = timedelta(hours=24)
FIRST_DELAY_SECONDS = 120
CHECK_INTERVAL_SECONDS = 3600
RESTORE_TIMEOUT_SECONDS = 1800  # enforced inside the container by timeout(1); the host waits a little longer
HOST_WAIT_SECONDS = RESTORE_TIMEOUT_SECONDS + 60
RESOLVE_TRIES = 5
RESOLVE_WAIT_SECONDS = 3
RESTORE_TRIES = 3
RESTORE_WAIT_SECONDS = 15
# pg_restore stderr fragments that mean "could not reach the cloud server"; a retry is safe because the restore
# runs in one transaction that is rolled back on failure.
CONNECTION_ERROR_MARKERS = ("could not connect to server", "could not translate host name", "Network is unreachable",
                            "Connection refused", "timeout expired", "No route to host")
PG_ENV_NAMES = ("PGHOST", "PGHOSTADDR", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGSSLMODE")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
# Append-heavy table: the cloud count must sit between the counts taken just before and just after the dump.
APPEND_HEAVY_TABLES = {"price_bars"}


class BackupError(Exception):
    """A failed backup with a plain, already redacted message."""


class Refused(BackupError):
    """A safety refusal: nothing was written to the cloud copy."""


class ConnectionFailure(BackupError):
    """A command could not reach the database server. Retrying is safe for the single-transaction restore."""


@dataclass(frozen=True)
class Target:
    host: str
    port: int
    dbname: str
    user: str
    password: str


@dataclass(frozen=True)
class BackupResult:
    seconds: int
    tables: int
    rows: int
    notes: list[str]


def parse_target(url: str) -> Target:
    """Split a postgresql:// URL into parts, url-decoding user, password and database name."""
    try:
        parts = urlsplit(url)
        port = parts.port or 5432
    except ValueError:
        raise BackupError("A database address could not be read. Check AOO_DATABASE_URL and AOO_CLOUD_DATABASE_URL.") from None
    if parts.scheme not in ("postgresql", "postgres"):
        raise BackupError("A database address must start with postgresql://.")
    target = Target(host=parts.hostname or "", port=port, dbname=unquote(parts.path.lstrip("/")),
                    user=unquote(parts.username or ""), password=unquote(parts.password or ""))
    if not (target.host and target.dbname and target.user):
        raise BackupError("A database address must include host, user and database name.")
    return target


def cloud_database_url() -> str:
    """AOO_CLOUD_DATABASE_URL from the environment (load .env first), or an empty string."""
    return os.environ.get("AOO_CLOUD_DATABASE_URL", "").strip()


def redact(text: str, secrets: list[str]) -> str:
    """Replace every non-empty secret in text with [redacted]."""
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return text


def resolve_ipv4(host: str, port: int) -> str:
    """The first IPv4 address of host. Retries because the WSL DNS sometimes answers only with unreachable IPv6."""
    for attempt in range(RESOLVE_TRIES):
        try:
            return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        except socket.gaierror:
            if attempt < RESOLVE_TRIES - 1:
                time.sleep(RESOLVE_WAIT_SECONDS)
    raise BackupError(f"The cloud host has no IPv4 address after {RESOLVE_TRIES} tries. Check the network.")


def check_targets(local_url: str, cloud_url: str) -> tuple[Target, Target]:
    """Refuse unsafe cloud targets before any connection is made."""
    if not cloud_url:
        raise Refused("AOO_CLOUD_DATABASE_URL is not set, so there is no cloud copy to write. "
                      "Add it to .env (see .env.example) to enable cloud backups.")
    if cloud_url == local_url:
        raise Refused("AOO_CLOUD_DATABASE_URL is the same as AOO_DATABASE_URL. Refusing to back up onto itself.")
    local = parse_target(local_url)
    cloud = parse_target(cloud_url)
    if cloud.host.lower() in LOCAL_HOSTS:
        raise Refused("AOO_CLOUD_DATABASE_URL points to this machine. A cloud backup needs a remote host.")
    return local, cloud


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def table_counts(conn) -> dict[str, int]:
    """Row count of every public table in one connection."""
    names = [row[0] for row in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename").fetchall()]
    return {name: conn.execute(f"SELECT count(*) FROM {_quote_ident(name)}").fetchone()[0] for name in names}


def _local_counts(local_url: str) -> dict[str, int]:
    with psycopg.connect(local_url, connect_timeout=10) as conn:
        conn.execute("SET default_transaction_read_only = on")
        return table_counts(conn)


def _cloud_counts(cloud: Target, address: str) -> dict[str, int]:
    with psycopg.connect(host=cloud.host, hostaddr=address, port=cloud.port, dbname=cloud.dbname, user=cloud.user,
                         password=cloud.password, sslmode="require", connect_timeout=15) as conn:
        conn.execute("SET default_transaction_read_only = on")
        return table_counts(conn)


def compare_counts(before: dict[str, int], after: dict[str, int], cloud: dict[str, int]) -> list[str]:
    """Return mismatch descriptions. Unchanged local tables must match exactly; changed or append-heavy tables
    must fall between the counts taken just before and just after the dump."""
    problems = []
    if set(cloud) != set(before) | set(after):
        problems.append(f"table list differs: cloud has {sorted(cloud)}")
    for name in sorted(set(before) | set(after)):
        if name not in cloud:
            continue
        low, high = min(before.get(name, 0), after.get(name, 0)), max(before.get(name, 0), after.get(name, 0))
        value = cloud[name]
        if name in APPEND_HEAVY_TABLES or low != high:
            if not low <= value <= high:
                problems.append(f"{name}: cloud {value}, local between {low} and {high}")
        elif value != low:
            problems.append(f"{name}: cloud {value}, local {low}")
    return problems


def _acquire_lock():
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise BackupError("Another cloud backup is already running.") from None
    return handle


# The running child, so a stop (SIGTERM, app exit) can end it. The lock guarantees one dump file at a time.
_child_lock = threading.Lock()
_child: subprocess.Popen | None = None
_stop_event = threading.Event()


def _drain(stream, sink: list) -> None:
    sink.append(stream.read())


def _feed(path, pipe) -> None:
    """Copy the dump into the child's stdin, then close it. An early stop closes the pipe, so the child sees the end
    of input and pg_restore rolls back."""
    try:
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1 << 20), b""):
                pipe.write(chunk)
    except (OSError, ValueError):
        pass  # the child went away or the pipe was closed by a stop
    finally:
        try:
            pipe.close()
        except (OSError, ValueError):
            pass


def _stop_process(proc: subprocess.Popen) -> None:
    """Close the child's stdin (end of input), then terminate it if it is still running."""
    if proc.stdin is not None:
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def _run(argv: list[str], *, env: dict | None = None, stdout=None, stdin_path=None, label: str) -> None:
    global _child
    try:
        proc = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE if stdin_path else None, stdout=stdout,
                                stderr=subprocess.PIPE)
    except OSError:
        raise BackupError(f"{label} could not be started. Is Podman installed?") from None
    errors: list[bytes] = []
    workers = [threading.Thread(target=_drain, args=(proc.stderr, errors), daemon=True)]
    if stdin_path:
        workers.append(threading.Thread(target=_feed, args=(stdin_path, proc.stdin), daemon=True))
    with _child_lock:
        _child = proc
    try:
        for worker in workers:
            worker.start()
        try:
            proc.wait(timeout=HOST_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            _stop_process(proc)
            raise BackupError(f"{label} timed out.") from None
    finally:
        if proc.poll() is None:
            _stop_process(proc)
        with _child_lock:
            _child = None
        for worker in workers:
            worker.join(timeout=5)
    if proc.returncode != 0:
        text = b"".join(errors).decode("utf-8", "replace")
        lines = text.strip().splitlines()
        detail = next((line for line in lines if line.startswith(("pg_restore: error", "pg_dump: error"))),
                      lines[-1] if lines else "no error text")
        error_type = ConnectionFailure if any(marker in text for marker in CONNECTION_ERROR_MARKERS) else BackupError
        raise error_type(f"{label} failed with exit code {proc.returncode}: {detail}")


def _restore_environment(cloud: Target, address: str) -> dict[str, str]:
    """The environment of the podman client. podman exec -e NAME copies each value from here into the container."""
    values = {"PGHOST": cloud.host, "PGHOSTADDR": address, "PGPORT": str(cloud.port), "PGUSER": cloud.user,
              "PGPASSWORD": cloud.password, "PGDATABASE": cloud.dbname, "PGSSLMODE": "require"}
    return {**os.environ, **values}


def _open_dump_for_write():
    """Create the one dump file, mode 0600, overwriting any stale copy from an interrupted run."""
    DUMP_PATH.unlink(missing_ok=True)
    fd = os.open(DUMP_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    return os.fdopen(fd, "wb")


def _backup(local_url: str, cloud_url: str, state_path: Path, secrets: list[str]) -> BackupResult:
    local, cloud = check_targets(local_url, cloud_url)
    started = time.monotonic()
    before = _local_counts(local_url)
    if before.get("users", 0) == 0 and before.get("runs", 0) == 0:
        raise Refused("The local database has no users and no runs, so it looks empty. The cloud copy was not touched.")
    address = resolve_ipv4(cloud.host, cloud.port)
    secrets.append(address)
    try:
        with _open_dump_for_write() as dump_out:
            _run(["podman", "exec", CONTAINER, "pg_dump", "-Fc", "--no-owner", "--no-acl",
                  "-U", local.user, "-d", local.dbname], stdout=dump_out, label="pg_dump")
        after = _local_counts(local_url)
        restore = ["podman", "exec", "-i"]
        for name in PG_ENV_NAMES:
            restore += ["-e", name]  # names only: values come from the environment of this process
        restore += [CONTAINER, "timeout", "-k", "5", str(RESTORE_TIMEOUT_SECONDS), "pg_restore", "--no-owner",
                    "--no-acl", "--clean", "--if-exists", "--exit-on-error", "--single-transaction", "-d", cloud.dbname]
        env = _restore_environment(cloud, address)
        for attempt in range(1, RESTORE_TRIES + 1):
            try:
                _run(restore, env=env, stdin_path=DUMP_PATH, label="pg_restore")
                break
            except ConnectionFailure:
                if attempt == RESTORE_TRIES:
                    raise
                time.sleep(RESTORE_WAIT_SECONDS)
        counts = _cloud_counts(cloud, address)
        problems = compare_counts(before, after, counts)
        if problems:
            raise BackupError("Verification failed, so the last good backup time was not updated: " + "; ".join(problems))
    finally:
        DUMP_PATH.unlink(missing_ok=True)
    seconds = round(time.monotonic() - started)
    rows = sum(counts.values())
    notes = [] if before == after else ["Local data changed during the backup, so changed tables were checked "
                                        "against the counts before and after the dump."]
    _write_state(state_path, seconds, len(counts), rows)
    return BackupResult(seconds=seconds, tables=len(counts), rows=rows, notes=notes)


def backup_once(local_url: str, cloud_url: str, state_path: Path | None = None) -> BackupResult:
    """Copy the local database to the cloud copy. Raises Refused or BackupError with redacted text."""
    secrets: list[str] = []
    lock = None
    error: tuple[type, str] | None = None
    try:
        for url in (local_url, cloud_url):
            if url:
                secrets.append(url)
                try:
                    target = parse_target(url)
                    secrets += [target.host, target.password]
                except BackupError:
                    pass
        lock = _acquire_lock()
        return _backup(local_url, cloud_url, state_path or STATE_PATH, secrets)
    except BaseException as exc:  # re-raised below without the original chained exception or its secrets
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        kind = Refused if isinstance(exc, Refused) else BackupError
        text = str(exc) if isinstance(exc, BackupError) else f"Unexpected {type(exc).__name__} during backup."
        error = (kind, redact(text, secrets))
    finally:
        if lock is not None:
            lock.close()
    kind, text = error
    raise kind(text)


def _write_state(path: Path, seconds: int, tables: int, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"last_success_utc": datetime.now(UTC).isoformat(timespec="seconds"), "seconds": seconds,
              "tables": tables, "rows": rows}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_state(path: Path | None = None) -> dict | None:
    """The last good backup record, or None when there is none or the file cannot be read."""
    try:
        record = json.loads((path or STATE_PATH).read_text(encoding="utf-8"))
        datetime.fromisoformat(record["last_success_utc"])
        return record
    except (OSError, ValueError, KeyError, TypeError):
        return None


def is_due(state: dict | None, now: datetime) -> bool:
    """True when there is no good backup, or the last one is more than 24 hours old."""
    if state is None:
        return True
    return now - datetime.fromisoformat(state["last_success_utc"]) > MAX_AGE


def status_message(state: dict | None, now: datetime) -> str:
    if state is None:
        return "No cloud backup has been recorded yet."
    last = datetime.fromisoformat(state["last_success_utc"])
    age = now - last
    hours = age.total_seconds() / 3600
    age_text = f"{int(age.total_seconds() // 60)} min ago" if hours < 1 else f"{hours:.1f} h ago"
    return (f"Last good cloud backup: {last.strftime('%Y-%m-%d %H:%M:%S')} UTC ({age_text}). It took "
            f"{state['seconds']} s and holds {state['rows']:,} rows in {state['tables']} tables.")


def success_message(result: BackupResult) -> str:
    return f"Cloud backup finished in {result.seconds} s: {result.tables} tables, {result.rows:,} rows."


def _research_running(local_url: str) -> bool:
    with psycopg.connect(local_url, connect_timeout=10) as conn:
        return bool(conn.execute("SELECT EXISTS (SELECT 1 FROM runs WHERE status = 'running')").fetchone()[0])


def _attempt(local_url: str, cloud_url: str, state_path: Path) -> None:
    if not is_due(read_state(state_path), datetime.now(UTC)):
        return
    if _research_running(local_url):
        print("Cloud backup skipped: a research run is in progress.", flush=True)
        return
    result = backup_once(local_url, cloud_url, state_path)
    print(success_message(result), flush=True)


def _worker(local_url: str, cloud_url: str, state_path: Path, first_delay: float, interval: float) -> None:
    _stop_event.wait(first_delay)
    while not _stop_event.is_set():
        try:
            _attempt(local_url, cloud_url, state_path)
        except Exception as exc:  # the app must keep running; the message carries no secrets
            message = redact(str(exc) if isinstance(exc, BackupError) else type(exc).__name__,
                             [local_url, cloud_url])
            print(f"Cloud backup failed: {message}. It will try again at the next hourly check.", flush=True)
        _stop_event.wait(interval)


def _stop_background() -> None:
    """atexit hook: stop the worker, end a running backup child and remove the dump file."""
    _stop_event.set()
    with _child_lock:
        proc = _child
    if proc is not None:
        _stop_process(proc)
    DUMP_PATH.unlink(missing_ok=True)


def maybe_start_background(local_url: str, *, state_path: Path | None = None, first_delay: float = FIRST_DELAY_SECONDS,
                           interval: float = CHECK_INTERVAL_SECONDS) -> None:
    """Start a daemon thread that checks hourly and backs up when the last good copy is over 24 hours old.
    The worker decides whether a backup is due. Never raises."""
    try:
        cloud_url = cloud_database_url()
        if not cloud_url:
            return
        thread = threading.Thread(target=_worker, args=(local_url, cloud_url, state_path or STATE_PATH, first_delay,
                                                        interval),
                                  name="cloud-backup", daemon=True)
        atexit.register(_stop_background)
        thread.start()
    except Exception as exc:
        print(f"Cloud backup is not running: {type(exc).__name__}.", flush=True)


def _exit_on_term(signum, frame) -> None:
    """SIGTERM becomes a normal exit, so the finally blocks end the child and remove the dump file."""
    raise SystemExit(128 + signum)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Back up the local Agent of Odds database to the cloud copy.")
    parser.add_argument("--status", action="store_true", help="print when the last good backup was")
    args = parser.parse_args(argv)

    settings.load_env()
    if args.status:
        print(status_message(read_state(STATE_PATH), datetime.now(UTC)))
        return 0
    cloud_url = cloud_database_url()
    if not cloud_url:
        print("AOO_CLOUD_DATABASE_URL is not set, so there is no cloud copy to write. "
              "Add it to .env (see .env.example) to enable cloud backups.")
        return 2
    local_url = settings.database_url()
    if local_url is None:
        print("AOO_DATABASE_URL is not set. Add it to .env (see .env.example).", file=sys.stderr)
        return 2
    previous = signal.signal(signal.SIGTERM, _exit_on_term)
    try:
        result = backup_once(local_url, cloud_url, STATE_PATH)
    except Refused as exc:
        print(str(exc))
        return 2
    except BackupError as exc:
        print(f"Cloud backup failed: {exc}")
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous)
    print(success_message(result))
    print("Verified: every table in the cloud copy matches the local counts.")
    for note in result.notes:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
