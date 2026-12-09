"""Application service: starts runs, reads them and records approvals. The HTTP layer calls only this."""
import threading
import uuid

from langgraph.types import Command

from backend.app.agents.profiles import PROFILES
from backend.app.v2 import fixture_data
from backend.app.v2.graph import initial_state


class ServiceError(Exception):
    """A request the service refuses. `http_code` is the HTTP status the API returns."""

    def __init__(self, http_code: int, status: str, message: str):
        super().__init__(message)
        self.http_code = http_code
        self.status = status


def _config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def _cited_sources(cards: dict, sources: dict) -> dict:
    """Only the sources that a finding in a research card cites, in citation order."""
    ids = []
    for card in cards.values():
        for finding in (card or {}).get("findings") or []:
            ids.extend(finding.get("citations") or [])
    return {citation: sources[citation] for citation in dict.fromkeys(ids) if citation in sources}


def _view(run_id: str, profile: str, values: dict) -> dict:
    """The run as the frontend reads it. Every value comes from graph state, never from model text."""
    cards = values.get("cards") or {}
    return {
        "run_id": run_id,
        "profile": profile,
        "status": values.get("status", "running"),
        "cards": cards,
        "sources": _cited_sources(cards, values.get("sources") or {}),
        "data_label": values.get("data_label"),
        "eligibility": values.get("eligibility"),
        "allocation": values.get("allocation"),
        "rationale": values.get("rationale"),
        "critic": values.get("critic"),
        "proposal_id": values.get("proposal_id"),
        "book": values.get("book"),
        "report": values.get("report"),
        "error": values.get("error"),
    }


class RunService:
    def __init__(self, graph, store, data=fixture_data):
        self.graph = graph
        self.store = store
        self.data = data
        self._lock = threading.RLock()  # one state change at a time within this process

    def start(self, profile: str, *, user_id: str) -> dict:
        if profile not in PROFILES:
            raise ServiceError(422, "invalid_profile", "Choose conservative, moderate or aggressive")
        run_id = "run-" + uuid.uuid4().hex
        with self._lock:
            self.store.create_run(run_id, profile, user_id)
            self.graph.invoke(initial_state(run_id, profile, self.data), _config(run_id))
            self._sync_status(run_id)
            return self.view(run_id, user_id=user_id)

    def view(self, run_id: str, *, user_id: str) -> dict:
        run = self._run_or_404(run_id, user_id)
        values = self.graph.get_state(_config(run_id)).values
        return _view(run_id, run["profile"], values)

    def approve(self, run_id: str, proposal_id: str, approved: bool = True, *, user_id: str) -> dict:
        """Record the user's decision on the proposal the run is waiting for.

        Repeating the approval of the same proposal returns the existing book.
        """
        run = self._run_or_404(run_id, user_id)
        with self._lock:
            book = self.store.get_book(run_id)
            if book is not None:
                if book["proposal_id"] == proposal_id:
                    return self.view(run_id, user_id=user_id)
                raise ServiceError(409, "approval_conflict", "This run already has a different paper book")
            values = self.graph.get_state(_config(run_id)).values
            if values.get("status") != "awaiting_approval":
                raise ServiceError(409, "not_awaiting_approval", "This run is not waiting for approval")
            if proposal_id != values.get("proposal_id"):
                raise ServiceError(409, "stale_proposal", "The proposal changed; review the run again")
            self.graph.invoke(
                Command(resume={"approved": bool(approved), "proposal_id": proposal_id}), _config(run_id))
            self._sync_status(run_id)
            return _view(run_id, run["profile"], self.graph.get_state(_config(run_id)).values)

    def _sync_status(self, run_id: str) -> None:
        status = self.graph.get_state(_config(run_id)).values.get("status", "running")
        self.store.set_status(run_id, status)

    def _run_or_404(self, run_id: str, user_id: str) -> dict:
        """The run, if it exists and belongs to this user. Other users' runs look exactly like missing ones."""
        run = self.store.get_run(run_id)
        if run is None or run["user_id"] != user_id:
            raise ServiceError(404, "run_not_found", "No run has this identifier")
        return run
