"""In-memory progress of research runs started in this server process (FEAT-0009).

Graph nodes report here through build_graph(progress=...). The record holds what the dashboard needs while a run is
going: phase, per-company state, finished cards and sources, finished AI calls and events. It is never stored in the
database. Keeps the newest MAX_RUNS runs. Every method is thread-safe.
"""
import copy
import threading
from collections import OrderedDict
from datetime import datetime, timezone

MAX_RUNS = 50


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class NullProgress:
    """Stands in when no progress record is given: every report is a no-op."""

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class ProgressStore:
    def __init__(self, max_runs: int = MAX_RUNS):
        self._lock = threading.Lock()
        self._runs: OrderedDict[str, dict] = OrderedDict()
        self._max_runs = max_runs

    # --- writers: called by the service and the graph nodes -------------------------------------------------

    def start(self, run_id: str, symbols: list[str]) -> None:
        with self._lock:
            record = {"phase": "research", "started_at": _now(), "finished_at": None,
                      "companies": {symbol: "waiting" for symbol in symbols}, "calls_done": 0, "events": [],
                      "cards": {}, "sources": {}, "failure": None}
            self._runs[run_id] = record
            self._runs.move_to_end(run_id)
            while len(self._runs) > self._max_runs:
                self._runs.popitem(last=False)
            self._event(record, "run_started", None)

    def research_started(self, run_id: str, symbols: list[str]) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["phase"] = "research"
            for symbol in symbols:
                record["companies"][symbol] = "waiting"

    def company_started(self, run_id: str, symbol: str) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["companies"][symbol] = "working"
            self._event(record, "company_started", symbol)

    def company_finished(self, run_id: str, symbol: str, card: dict, sources: dict) -> None:
        """One analyst stage ended (success or failed card). Retries inside the stage do not count."""
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            failed = card.get("status") == "failed"
            record["companies"][symbol] = "failed" if failed else "done"
            record["cards"][symbol] = copy.deepcopy(card)
            record["sources"].update(copy.deepcopy(sources))
            record["calls_done"] += 1
            self._event(record, "company_failed" if failed else "company_done", symbol)

    def allocation_started(self, run_id: str) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["phase"] = "allocation"
            self._event(record, "allocation_started", None)

    def allocation_finished(self, run_id: str) -> None:
        """The allocation and its rationale call both finished."""
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["calls_done"] += 1
            self._event(record, "allocation_done", None)

    def critic_started(self, run_id: str) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["phase"] = "critic"
            self._event(record, "critic_started", None)

    def critic_finished(self, run_id: str) -> None:
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["calls_done"] += 1
            self._event(record, "critic_done", None)

    def revision_requested(self, run_id: str, target: str | None) -> None:
        """The Critic sent the run back: to one company's research, or to the allocation."""
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            symbol = target.split(":", 1)[1] if target and target.startswith("research:") else None
            if symbol is not None:
                record["phase"] = "research"
                record["companies"][symbol] = "working"
            else:
                record["phase"] = "allocation"
            self._event(record, "revision_requested", symbol)

    def finish(self, run_id: str, *, failed: bool) -> None:
        """The run reached an end state. Repeated calls change nothing."""
        with self._lock:
            record = self._runs.get(run_id)
            if record is None or record["finished_at"] is not None:
                return
            record["phase"] = "done"
            record["finished_at"] = _now()
            self._event(record, "run_failed" if failed else "run_finished", None)

    def fail(self, run_id: str, error: dict) -> None:
        """The run crashed outside the graph. The error is shown by the service."""
        with self._lock:
            record = self._runs.get(run_id)
            if record is None:
                return
            record["failure"] = copy.deepcopy(error)
        self.finish(run_id, failed=True)

    # --- reader ---------------------------------------------------------------------------------------------

    def get(self, run_id: str) -> dict | None:
        """A copy of the record, or None when the run is unknown or older than the newest MAX_RUNS."""
        with self._lock:
            record = self._runs.get(run_id)
            return None if record is None else copy.deepcopy(record)

    @staticmethod
    def _event(record: dict, kind: str, symbol: str | None) -> None:
        record["events"].append({"at": _now(), "kind": kind, "symbol": symbol})
