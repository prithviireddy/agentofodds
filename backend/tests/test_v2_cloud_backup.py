"""Cloud backup tests (v2). Offline: subprocess and psycopg are replaced with fakes; no podman, network or real database.

Every path the module writes (state, lock, dump) is redirected to a temporary directory. A guard fails the test if the
real user state directory is used, and tearDownModule checks that the real files were not touched."""
import contextlib
import fcntl
import io
import json
import os
import signal
import stat
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

from backend.app.v2 import cloud_backup
from backend.app.v2.cloud_backup import BackupError, Refused

_REAL_WRITE_STATE = cloud_backup._write_state
_REAL_ACQUIRE_LOCK = cloud_backup._acquire_lock
_REAL_OPEN_DUMP = cloud_backup._open_dump_for_write
REAL_STATE_PATH = cloud_backup.STATE_PATH  # the real user state: tests must never write it
REAL_LOCK_PATH = cloud_backup.LOCK_PATH
REAL_DUMP_PATH = cloud_backup.DUMP_PATH
REAL_STATE_DIR = cloud_backup.STATE_DIR
CLOUD_IP = "203.0.113.7"
GUARD_VIOLATIONS: list[str] = []


def _real_files_snapshot():
    listing = sorted(p.name for p in REAL_STATE_DIR.iterdir()) if REAL_STATE_DIR.exists() else None
    stats = [(p.exists(), p.stat().st_mtime if p.exists() else None) for p in (REAL_STATE_PATH, REAL_LOCK_PATH,
                                                                                REAL_DUMP_PATH)]
    return listing, stats


def setUpModule():
    """Record the real state directory so a test that touches it fails the run."""
    GUARD_VIOLATIONS.clear()
    setUpModule.before = _real_files_snapshot()


def tearDownModule():
    assert not GUARD_VIOLATIONS, f"tests tried to use real backup paths: {GUARD_VIOLATIONS}"
    assert _real_files_snapshot() == setUpModule.before, "a test changed the real cloud backup state directory"


def _guarded_write_state(path, *args):
    if Path(path) == REAL_STATE_PATH:
        GUARD_VIOLATIONS.append(str(path))
        raise AssertionError("test attempted to write the real cloud backup state")
    return _REAL_WRITE_STATE(path, *args)


def _guarded_acquire_lock():
    if cloud_backup.LOCK_PATH == REAL_LOCK_PATH:
        GUARD_VIOLATIONS.append(str(REAL_LOCK_PATH))
        raise AssertionError("test attempted to take the real cloud backup lock")
    return _REAL_ACQUIRE_LOCK()


def _guarded_open_dump():
    if cloud_backup.DUMP_PATH == REAL_DUMP_PATH:
        GUARD_VIOLATIONS.append(str(REAL_DUMP_PATH))
        raise AssertionError("test attempted to write the real cloud backup dump")
    return _REAL_OPEN_DUMP()


LOCAL_URL = "postgresql://aoo:localpw-123@localhost:5432/aoo"
CLOUD_HOST = "ep-quiet-test.neon.example"
CLOUD_PASSWORD = "@Secret/pw"  # url-encoded below; the decoded form must never leak
CLOUD_URL = f"postgresql://neonuser:%40Secret%2Fpw@{CLOUD_HOST}/aoodb?sslmode=require"
LOCAL_COUNTS = {"alembic_version": 1, "users": 2, "runs": 3, "price_bars": 100, "passages": 40}


class Env:
    """Shared state for the fakes: what the databases hold and how the commands behave."""

    def __init__(self):
        self.local = dict(LOCAL_COUNTS)
        self.cloud = None  # None until a restore fills it
        self.tamper: dict = {}  # values written into the cloud copy after a restore (verification tests)
        self.calls: list[list[str]] = []
        self.envs: list[dict | None] = []
        self.dump_fail = False
        self.dump_seen: bytes | None = None
        self.dump_mode_seen: int | None = None
        self.restore_fail = False
        self.restore_stderr = b""
        self.restore_errors: list[bytes] = []  # one entry per failing restore attempt, consumed in order
        self.restore_calls = 0
        self.exit_during_restore = False  # simulate SIGTERM while pg_restore runs
        self.pipe_closed = 0
        self.terminated = 0
        self.handler_seen = None
        self.dns_failures = 0
        self.dns_calls: list[int] = []
        self.connect_args: list = []


class FakeCursor:
    def __init__(self, rows=None, one=None):
        self._rows, self._one = rows or [], one

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._one


class FakeConn:
    def __init__(self, tables):
        self.tables = tables

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params=None):
        if "pg_tables" in query:
            return FakeCursor(rows=[(name,) for name in sorted(self.tables)])
        if query.startswith("SELECT count(*) FROM"):
            return FakeCursor(one=(self.tables[query.split('"')[1]],))
        if "EXISTS" in query:
            return FakeCursor(one=(False,))
        return FakeCursor()


def make_connect(env):
    def connect(*args, **kwargs):
        env.connect_args.append((args, kwargs))
        if args and args[0] == LOCAL_URL:
            return FakeConn(dict(env.local))
        if kwargs.get("host") == CLOUD_HOST:
            return FakeConn(dict(env.cloud or {}))
        raise AssertionError("unexpected connection target")
    return connect


class FakePipe:
    """The child's stdin. The feeder thread writes the dump into it and closes it at the end."""

    def __init__(self, env):
        self.env = env
        self.buffer = b""
        self.closed = False

    def write(self, data):
        if self.closed:
            raise ValueError("write to closed pipe")
        self.buffer += data

    def close(self):
        if not self.closed:
            self.closed = True
            self.env.pipe_closed += 1
            self.env.dump_seen = self.buffer


class FakeProc:
    def __init__(self, shared, argv, env=None, stdin=None, stdout=None, stderr=None):
        self.shared = shared
        self.argv = list(argv)
        self.returncode = None
        self.done = False
        self._rc = 0
        err = b""
        shared.calls.append(list(argv))
        self.stdin = FakePipe(shared) if stdin == subprocess.PIPE else None
        if "pg_dump" in argv:
            if shared.dump_fail:
                self._rc, err = 1, b"pg_dump: error: could not connect"
            else:
                stdout.write(b"PGDMP-FAKE-DUMP")
        elif "pg_restore" in argv:
            shared.envs.append(env)
            shared.restore_calls += 1
            shared.handler_seen = signal.getsignal(signal.SIGTERM)
            shared.dump_mode_seen = stat.S_IMODE(os.stat(cloud_backup.DUMP_PATH).st_mode)
            if shared.restore_errors:
                self._rc, err = 1, shared.restore_errors.pop(0)
            elif shared.restore_fail:
                self._rc, err = 1, shared.restore_stderr
            else:
                shared.cloud = {**shared.local, **shared.tamper}
        self.stderr = io.BytesIO(err)

    def wait(self, timeout=None):
        if self.shared.exit_during_restore and "pg_restore" in self.argv:
            self.shared.exit_during_restore = False
            raise SystemExit(143)  # what the SIGTERM handler raises in the main thread
        self.done = True
        self.returncode = self._rc
        return self.returncode

    def poll(self):
        return self.returncode if self.done else None

    def terminate(self):
        self.shared.terminated += 1
        self.done, self.returncode = True, -15

    def kill(self):
        self.done, self.returncode = True, -9


class CloudBackupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.state_path = self.dir / "state" / "cloud_backup.json"
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.dump_path = self.dir / "state" / "cloud_backup.dump"
        self.env = Env()
        self.sleep = mock.Mock()
        self.patches = [
            mock.patch.object(cloud_backup, "STATE_PATH", self.state_path),
            mock.patch.object(cloud_backup, "LOCK_PATH", self.dir / "state" / "cloud_backup.lock"),
            mock.patch.object(cloud_backup, "DUMP_PATH", self.dump_path),
            mock.patch.object(cloud_backup, "_write_state", side_effect=_guarded_write_state),
            mock.patch.object(cloud_backup, "_acquire_lock", side_effect=_guarded_acquire_lock),
            mock.patch.object(cloud_backup, "_open_dump_for_write", side_effect=_guarded_open_dump),
            mock.patch.object(cloud_backup.socket, "getaddrinfo", side_effect=self._fake_getaddrinfo),
            mock.patch.object(cloud_backup.time, "sleep", self.sleep),
            mock.patch.object(cloud_backup.psycopg, "connect", side_effect=make_connect(self.env)),
            mock.patch.object(cloud_backup.subprocess, "Popen", side_effect=lambda *a, **k: FakeProc(self.env, *a, **k)),
        ]
        for patcher in self.patches:
            patcher.start()

    def tearDown(self):
        for patcher in self.patches:
            patcher.stop()
        self.assertFalse(self.dump_path.exists(), "the dump file was left behind")
        self._tmp.cleanup()

    def _fake_getaddrinfo(self, host, port, family=0, type=0, *args, **kwargs):
        self.env.dns_calls.append(family)
        if self.env.dns_failures > 0:
            self.env.dns_failures -= 1
            raise cloud_backup.socket.gaierror("Temporary failure in name resolution")
        return [(cloud_backup.socket.AF_INET, cloud_backup.socket.SOCK_STREAM, 6, "", (CLOUD_IP, port))]

    def run_backup(self, cloud_url=CLOUD_URL, local_url=LOCAL_URL):
        return cloud_backup.backup_once(local_url, cloud_url, self.state_path)

    def all_argv(self):
        return " ".join(" ".join(argv) for argv in self.env.calls)

    def assert_no_secrets(self, text):
        for secret in (CLOUD_PASSWORD, "%40Secret%2Fpw", "localpw-123", CLOUD_HOST, CLOUD_IP, CLOUD_URL, LOCAL_URL):
            self.assertNotIn(secret, text)

    def test_guard_points_at_temporary_paths(self):
        self.assertNotEqual(cloud_backup.STATE_PATH, REAL_STATE_PATH)
        self.assertNotEqual(cloud_backup.LOCK_PATH, REAL_LOCK_PATH)
        self.assertNotEqual(cloud_backup.DUMP_PATH, REAL_DUMP_PATH)

    # Refusals: nothing is started and nothing is written.

    def test_empty_cloud_url_is_refused_without_commands(self):
        with self.assertRaises(Refused):
            self.run_backup(cloud_url="")
        self.assertEqual(self.env.calls, [])

    def test_cloud_url_equal_to_local_is_refused(self):
        with self.assertRaises(Refused):
            self.run_backup(cloud_url=LOCAL_URL)
        self.assertEqual(self.env.calls, [])

    def test_localhost_cloud_targets_are_refused(self):
        for host in ("localhost", "127.0.0.1", "[::1]"):
            with self.subTest(host=host):
                url = f"postgresql://neonuser:pw@{host}:5433/aoodb"
                with self.assertRaises(Refused):
                    self.run_backup(cloud_url=url)
        self.assertEqual(self.env.calls, [])

    def test_empty_local_database_is_refused_and_cloud_untouched(self):
        self.env.local = {"alembic_version": 1, "users": 0, "runs": 0, "price_bars": 500}
        with self.assertRaises(Refused):
            self.run_backup()
        self.assertEqual(self.env.calls, [])
        self.assertFalse(self.state_path.exists())

    def test_main_reports_missing_cloud_url_with_exit_2(self):
        out = io.StringIO()
        with mock.patch.object(cloud_backup.settings, "load_env"), \
                mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": ""}), contextlib.redirect_stdout(out):
            code = cloud_backup.main([])
        self.assertEqual(code, 2)
        self.assertIn("AOO_CLOUD_DATABASE_URL is not set", out.getvalue())
        self.assertEqual(self.env.calls, [])

    # Success path: dump file, restore environment and secrets.

    def test_success_runs_dump_then_single_transaction_restore_under_timeout(self):
        result = self.run_backup()
        dump, restore = self.env.calls
        self.assertIn("pg_dump", dump)
        self.assertIn("-Fc", dump)
        self.assertEqual(restore[restore.index("timeout"):restore.index("timeout") + 4],
                         ["timeout", "-k", "5", "1800"])
        for flag in ("--single-transaction", "--exit-on-error", "--clean", "--if-exists", "--no-owner", "--no-acl"):
            self.assertIn(flag, restore)
        self.assertEqual(result.tables, len(LOCAL_COUNTS))
        self.assertEqual(result.rows, sum(LOCAL_COUNTS.values()))
        self.assertEqual(cloud_backup.success_message(result),
                         f"Cloud backup finished in {result.seconds} s: 5 tables, 146 rows.")

    def test_no_env_file_and_values_only_in_process_environment(self):
        self.run_backup()
        restore = self.env.calls[1]
        self.assertNotIn("--env-file", restore)
        for name in ("PGHOST", "PGHOSTADDR", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGSSLMODE"):
            self.assertEqual(restore[restore.index(name) - 1], "-e")
        values = self.env.envs[-1]
        self.assertEqual(values["PGPASSWORD"], CLOUD_PASSWORD)
        self.assertEqual(values["PGHOST"], CLOUD_HOST)
        self.assertEqual(values["PGHOSTADDR"], CLOUD_IP)
        self.assertEqual(values["PGSSLMODE"], "require")
        self.assertNotIn(CLOUD_PASSWORD, self.all_argv())
        self.assertNotIn(CLOUD_HOST, self.all_argv())

    def test_dump_is_0600_during_restore_fed_to_stdin_and_removed(self):
        self.run_backup()
        self.assertEqual(self.env.dump_mode_seen, 0o600)
        self.assertEqual(self.env.dump_seen, b"PGDMP-FAKE-DUMP")
        self.assertEqual(self.env.pipe_closed, 1)
        self.assertFalse(self.dump_path.exists())

    def test_stale_dump_from_interrupted_run_is_replaced(self):
        self.dump_path.parent.mkdir(parents=True, exist_ok=True)
        self.dump_path.write_bytes(b"STALE-OLD-DUMP")
        self.run_backup()
        self.assertEqual(self.env.dump_seen, b"PGDMP-FAKE-DUMP")
        self.assertFalse(self.dump_path.exists())

    def test_no_secret_in_argv_or_connection_arguments_on_success(self):
        self.run_backup()
        self.assertNotIn(CLOUD_PASSWORD, self.all_argv())
        self.assertNotIn("localpw-123", self.all_argv())
        self.assertNotIn(CLOUD_HOST, self.all_argv())

    def test_password_never_in_printed_output_on_success(self):
        out = io.StringIO()
        with mock.patch.object(cloud_backup.settings, "load_env"), \
                mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL, "AOO_DATABASE_URL": LOCAL_URL}), \
                contextlib.redirect_stdout(out):
            code = cloud_backup.main([])
        self.assertEqual(code, 0)
        self.assertIn("Cloud backup finished", out.getvalue())
        self.assert_no_secrets(out.getvalue())

    def test_state_is_written_after_verified_success(self):
        result = self.run_backup()
        record = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(record["rows"], result.rows)
        self.assertEqual(record["tables"], result.tables)
        self.assertIn("last_success_utc", record)

    # Failure paths: dump removed, secrets redacted, previous state kept.

    def test_failed_restore_removes_dump_keeps_old_state_and_hides_secrets(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        previous = {"last_success_utc": "2026-12-01T00:00:00+00:00", "seconds": 9, "tables": 5, "rows": 7}
        self.state_path.write_text(json.dumps(previous), encoding="utf-8")
        self.env.restore_fail = True
        self.env.restore_stderr = f"pg_restore: error for {CLOUD_PASSWORD} at {CLOUD_HOST} ({CLOUD_IP})".encode()
        with self.assertRaises(BackupError) as caught:
            self.run_backup()
        message = str(caught.exception)
        self.assertIn("pg_restore failed", message)
        self.assert_no_secrets(message)
        self.assertIsNone(caught.exception.__context__)
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8")), previous)
        self.assertNotIn(CLOUD_PASSWORD, self.all_argv())

    def test_failed_dump_removes_dump_file(self):
        self.env.dump_fail = True
        with self.assertRaises(BackupError):
            self.run_backup()
        self.assertEqual(len(self.env.calls), 1)
        self.assertFalse(self.state_path.exists())

    def test_verification_mismatch_fails_and_state_not_written(self):
        self.env.tamper = {"passages": 1}  # the cloud copy lost rows
        with self.assertRaises(BackupError) as caught:
            self.run_backup()
        self.assertIn("Verification failed", str(caught.exception))
        self.assertIn("passages", str(caught.exception))
        self.assertFalse(self.state_path.exists())

    def test_sigterm_during_restore_ends_child_closes_stdin_and_removes_dump(self):
        self.env.exit_during_restore = True
        with self.assertRaises(SystemExit):
            self.run_backup()
        self.assertGreaterEqual(self.env.pipe_closed, 1)
        self.assertGreaterEqual(self.env.terminated, 1)
        self.assertFalse(self.dump_path.exists())
        self.assertFalse(self.state_path.exists())

    def test_main_turns_sigterm_into_exit_and_restores_handler(self):
        before = signal.getsignal(signal.SIGTERM)
        with mock.patch.object(cloud_backup.settings, "load_env"), \
                mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL, "AOO_DATABASE_URL": LOCAL_URL}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cloud_backup.main([]), 0)
        self.assertIs(self.env.handler_seen, cloud_backup._exit_on_term)
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_missing_podman_gives_plain_message(self):
        with mock.patch.object(cloud_backup.subprocess, "Popen", side_effect=FileNotFoundError("podman")):
            with self.assertRaises(BackupError) as caught:
                self.run_backup()
        self.assertIn("Is Podman installed", str(caught.exception))
        self.assertFalse(self.state_path.exists())

    # Count comparison rules.

    def test_compare_counts_exact_when_local_unchanged(self):
        self.assertEqual(cloud_backup.compare_counts({"users": 2}, {"users": 2}, {"users": 2}), [])
        self.assertEqual(len(cloud_backup.compare_counts({"users": 2}, {"users": 2}, {"users": 3})), 1)

    def test_compare_counts_window_for_changed_and_price_bars(self):
        before, after = {"price_bars": 100, "runs": 3}, {"price_bars": 110, "runs": 4}
        self.assertEqual(cloud_backup.compare_counts(before, after, {"price_bars": 105, "runs": 3}), [])
        self.assertNotEqual(cloud_backup.compare_counts(before, after, {"price_bars": 120, "runs": 3}), [])
        self.assertNotEqual(cloud_backup.compare_counts(before, after, {"price_bars": 100, "runs": 9}), [])

    # Age logic and status text.

    def test_age_logic(self):
        now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

        def state(age):
            return {"last_success_utc": (now - age).isoformat(timespec="seconds")}

        self.assertTrue(cloud_backup.is_due(None, now))
        self.assertFalse(cloud_backup.is_due(state(timedelta(hours=23)), now))
        self.assertTrue(cloud_backup.is_due(state(timedelta(hours=25)), now))

    def test_status_messages(self):
        now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
        self.assertEqual(cloud_backup.status_message(None, now), "No cloud backup has been recorded yet.")
        record = {"last_success_utc": "2026-12-14T10:00:00+00:00", "seconds": 170, "rows": 462000, "tables": 14}
        self.assertIn("2.0 h ago", cloud_backup.status_message(record, now))
        self.assertIn("462,000 rows", cloud_backup.status_message(record, now))

    def test_unreadable_state_counts_as_no_backup(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text("{not json", encoding="utf-8")
        self.assertIsNone(cloud_backup.read_state(self.state_path))

    # Lock.

    def test_second_backup_is_refused_while_lock_is_held(self):
        cloud_backup.LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(cloud_backup.LOCK_PATH, "w") as holder:
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BackupError) as caught:
                self.run_backup()
        self.assertIn("already running", str(caught.exception))
        self.assertEqual(self.env.calls, [])

    # Parsing and redaction.

    def test_parse_target_decodes_parts(self):
        target = cloud_backup.parse_target(CLOUD_URL)
        self.assertEqual(target.password, CLOUD_PASSWORD)
        self.assertEqual(target.user, "neonuser")
        self.assertEqual(target.dbname, "aoodb")
        self.assertEqual(target.port, 5432)

    def test_bad_url_error_does_not_echo_it(self):
        with self.assertRaises(BackupError) as caught:
            cloud_backup.parse_target("postgresql://user:pw@host:notaport/db")
        self.assertNotIn("pw", str(caught.exception))

    def test_redact(self):
        self.assertEqual(cloud_backup.redact("a secret b", ["secret", ""]), "a [redacted] b")

    # Network: IPv4 resolution, restore retries and the useful error line.

    def test_resolve_retries_until_ipv4_answers(self):
        self.env.dns_failures = 4
        self.assertEqual(cloud_backup.resolve_ipv4(CLOUD_HOST, 5432), CLOUD_IP)
        self.assertEqual(self.env.dns_calls, [cloud_backup.socket.AF_INET] * 5)
        self.assertEqual(self.sleep.call_count, 4)
        self.sleep.assert_called_with(3)

    def test_resolve_gives_up_after_five_tries(self):
        self.env.dns_failures = 99
        with self.assertRaises(BackupError) as caught:
            cloud_backup.resolve_ipv4(CLOUD_HOST, 5432)
        self.assertIn("no IPv4 address after 5 tries", str(caught.exception))
        self.assertEqual(len(self.env.dns_calls), 5)

    def test_ipv4_address_goes_to_restore_environment_and_psycopg_hostaddr(self):
        self.run_backup()
        self.assertEqual(self.env.envs[-1]["PGHOSTADDR"], CLOUD_IP)
        cloud_kwargs = [kwargs for _, kwargs in self.env.connect_args if kwargs.get("host") == CLOUD_HOST]
        self.assertTrue(cloud_kwargs)
        self.assertTrue(all(kwargs["hostaddr"] == CLOUD_IP for kwargs in cloud_kwargs))

    def test_restore_retries_connection_error_then_succeeds(self):
        unreachable = (b"pg_restore: error: could not connect to server: Network is unreachable\n"
                       b"\tIs the server running on that host and accepting TCP/IP connections?\n")
        self.env.restore_errors = [unreachable]
        result = self.run_backup()
        self.assertEqual(self.env.restore_calls, 2)
        self.sleep.assert_any_call(15)
        self.assertEqual(result.rows, sum(LOCAL_COUNTS.values()))
        self.assertTrue(self.state_path.exists())

    def test_restore_gives_up_after_three_connection_errors(self):
        unreachable = b"pg_restore: error: could not connect to server: Network is unreachable\n"
        self.env.restore_errors = [unreachable] * 3
        with self.assertRaises(BackupError) as caught:
            self.run_backup()
        self.assertEqual(self.env.restore_calls, 3)
        self.assertIn("Network is unreachable", str(caught.exception))
        self.assertFalse(self.state_path.exists())

    def test_other_restore_errors_are_not_retried(self):
        self.env.restore_errors = [b"pg_restore: error: syntax error at or near SELECT\n"]
        with self.assertRaises(BackupError):
            self.run_backup()
        self.assertEqual(self.env.restore_calls, 1)
        self.assertNotIn(mock.call(15), self.sleep.mock_calls)

    def test_error_line_prefers_pg_restore_error_line(self):
        self.env.restore_errors = [b"pg_restore: connecting to database for restore\n"
                                   b"pg_restore: error: could not execute query: ERROR boom\n"
                                   b"Is the server running on that host\n"]
        with self.assertRaises(BackupError) as caught:
            self.run_backup()
        self.assertIn("pg_restore: error: could not execute query", str(caught.exception))
        self.assertNotIn("Is the server running", str(caught.exception))

    def test_guard_refuses_real_paths(self):
        with self.assertRaises(AssertionError):
            _guarded_write_state(REAL_STATE_PATH, 1, 1, 1)
        with mock.patch.object(cloud_backup, "DUMP_PATH", REAL_DUMP_PATH):
            with self.assertRaises(AssertionError):
                _guarded_open_dump()
        GUARD_VIOLATIONS.clear()


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.state_path = Path(self._tmp.name) / "cloud_backup.json"
        patcher = mock.patch.object(cloud_backup, "STATE_PATH", self.state_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_no_thread_without_cloud_address(self):
        with mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": ""}), \
                mock.patch.object(cloud_backup.threading, "Thread") as thread:
            cloud_backup.maybe_start_background(LOCAL_URL, state_path=self.state_path)
        thread.assert_not_called()

    def test_worker_starts_even_when_last_backup_is_recent(self):
        recent = datetime.now(UTC) - timedelta(hours=1)
        self.state_path.write_text(json.dumps({"last_success_utc": recent.isoformat(), "seconds": 1,
                                               "tables": 1, "rows": 1}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL}), \
                mock.patch.object(cloud_backup.threading, "Thread") as thread, \
                mock.patch.object(cloud_backup.atexit, "register"):
            cloud_backup.maybe_start_background(LOCAL_URL, state_path=self.state_path)
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()

    def test_daemon_thread_when_backup_is_due(self):
        with mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL}), \
                mock.patch.object(cloud_backup.threading, "Thread") as thread, \
                mock.patch.object(cloud_backup.atexit, "register"):
            cloud_backup.maybe_start_background(LOCAL_URL, state_path=self.state_path)
        self.assertTrue(thread.call_args.kwargs["daemon"])
        thread.return_value.start.assert_called_once()

    def test_background_mode_installs_no_signal_handler(self):
        with mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL}), \
                mock.patch.object(cloud_backup.threading, "Thread"), \
                mock.patch.object(cloud_backup.atexit, "register"), \
                mock.patch.object(cloud_backup.signal, "signal") as install:
            cloud_backup.maybe_start_background(LOCAL_URL, state_path=self.state_path)
        install.assert_not_called()

    def test_start_failure_never_raises_and_hides_secrets(self):
        with mock.patch.dict(os.environ, {"AOO_CLOUD_DATABASE_URL": CLOUD_URL}), \
                mock.patch.object(cloud_backup.threading, "Thread", side_effect=RuntimeError(CLOUD_PASSWORD)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            cloud_backup.maybe_start_background(LOCAL_URL, state_path=self.state_path)
        self.assertIn("not running", out.getvalue())
        self.assertNotIn(CLOUD_PASSWORD, out.getvalue())

    def test_attempt_skips_while_research_run_is_running(self):
        with mock.patch.object(cloud_backup, "_research_running", return_value=True), \
                mock.patch.object(cloud_backup, "backup_once") as backup, \
                contextlib.redirect_stdout(io.StringIO()):
            cloud_backup._attempt(LOCAL_URL, CLOUD_URL, self.state_path)
        backup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
