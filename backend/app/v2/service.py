"""Application service: starts runs, reads them and records approvals. The HTTP layer calls only this."""
import threading
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction

from langgraph.types import Command

from backend.app.agents.profiles import PROFILES
from backend.app.v2 import fixture_data, universe
from backend.app.v2.graph import figures_from_state as graph_figures_from_state, initial_state
from backend.app.v2.market_hours import NEW_YORK
from backend.app.v2.progress import ProgressStore

MIN_COMPANIES = 2
RUN_LIST_LIMIT = 30
RUN_IN_PROGRESS = "A research run is already in progress. Wait for it to finish."
CRASH_ERROR = {"status": "run_failed", "message": "The run stopped unexpectedly. Start it again."}
INTERRUPTED_ERROR = {"status": "run_interrupted", "message": "The run was interrupted. Start it again."}
CENT = Decimal("0.01")
SIX_PLACES = Decimal("0.000001")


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


def _ordered(items: dict, order: list) -> dict:
    """The dict with the keys in `order` first, then any others in their own order."""
    return {key: items[key] for key in order if key in items} | {k: v for k, v in items.items() if k not in order}


def _progress_view(record: dict | None) -> dict | None:
    if record is None:
        return None
    return {key: record[key] for key in ("phase", "started_at", "finished_at", "companies", "calls_done", "events")}


def _exact(value) -> Fraction:
    """An exact number from a stored book value ("47291026837/1250000", "1000.00", 3) or a stored float close."""
    if isinstance(value, float):
        return Fraction(repr(value))  # the shortest decimal the float prints as, not its binary expansion
    return Fraction(value)


def _round_half_up(value: Fraction, places: Decimal) -> Decimal:
    """Round an exact value only for output, half up, computed with enough digits to be exact."""
    with localcontext() as context:
        context.prec = 80
        exact = Decimal(value.numerator) / Decimal(value.denominator)
    return exact.quantize(places, rounding=ROUND_HALF_UP)


def _money(value: Fraction | None) -> str | None:
    return None if value is None else str(_round_half_up(value, CENT))


def _fraction(value: Fraction | None) -> float | None:
    return None if value is None else float(_round_half_up(value, SIX_PLACES))


def _shares_and_price(quantity: Fraction, cost: Fraction, ledger_price: Fraction,
                      buy_close: Fraction | None) -> tuple[Fraction, Fraction]:
    """Shares held today and the purchase price to show, from the ledger and the stored purchase-day close.

    The ledger price is what was paid. Stored closes are split-adjusted, so a ratio between the two near 1 means no
    split: the recorded quantity stands. A ratio outside 4/5 to 5/4 means a split after the purchase: the shares are
    cost / the adjusted close, and that close is the purchase price. A missing close keeps the recorded quantity.
    """
    if buy_close is None or buy_close <= 0:
        return quantity, ledger_price
    ratio = ledger_price / buy_close
    if Fraction(4, 5) < ratio < Fraction(5, 4):
        return quantity, ledger_price
    return cost / buy_close, buy_close


def build_portfolio(book: dict, values: dict, prices) -> dict:
    """The user's paper book valued at the last stored price (FEAT-0009 contract 5). Pure: `prices` supplies
    daily_close(symbol, date) (None when missing) and quote(symbol) (None or a dict with last_price and
    last_bar_at), both exact.

    Book numbers are exact: the opening ledger stores fractions such as "47291026837/1250000". All arithmetic uses
    Fraction and only the output is rounded (half up).

    Each holding's value = recorded cost x last price / stored close on the purchase date. The stored closes are
    split-adjusted, so a later split leaves the value unchanged. A missing price leaves that holding's value null and
    makes the totals null too.
    """
    balances = book["plan"]["balances"]
    cash = _exact(balances["cash"])
    purchase_day = datetime.fromisoformat(book["plan"]["execution_at"]).astimezone(NEW_YORK).date()
    cards = values.get("cards") or {}
    allocation = values.get("allocation") or {}
    rows, stamps = [], []
    for symbol, held in balances["holdings"].items():
        cost = _exact(held["cost"])
        quantity = _exact(held["quantity"])
        ledger_price = cost / quantity  # what the ledger paid per share (exact)
        buy_close = prices.daily_close(symbol, purchase_day)
        quote = prices.quote(symbol)
        last = None if quote is None else _exact(quote["last_price"])
        if quote is not None:
            stamps.append(quote["last_bar_at"])
        shares, bought_at = _shares_and_price(quantity, cost, ledger_price, buy_close)
        value = shares * last if last is not None else None
        gain = None if value is None else value - cost
        card = cards.get(symbol) or {}
        rows.append({"symbol": symbol, "name": universe.NAMES.get(symbol, symbol), "cost": cost, "buy": bought_at,
                     "shares": shares, "last": last, "value": value, "gain": gain,
                     "gain_pct": None if gain is None else gain / cost, "stance": card.get("stance"),
                     "confidence": card.get("confidence")})
    start_value = sum((row["cost"] for row in rows), Fraction(0)) + cash
    complete = all(row["value"] is not None for row in rows)
    total_value = sum((row["value"] for row in rows), Fraction(0)) + cash if complete else None
    total_gain = None if total_value is None else total_value - start_value
    rows.sort(key=lambda row: (row["value"] is None, -(row["value"] or 0)))  # largest value first, unknown last
    holdings = []
    for row in rows:
        holdings.append({
            "symbol": row["symbol"], "name": row["name"],
            "weight": _fraction(row["cost"] / start_value) if start_value else None,
            "shares": _fraction(row["shares"]), "bought_at": _money(row["buy"]), "cost": _money(row["cost"]),
            "last_price": _money(row["last"]), "value": _money(row["value"]), "gain": _money(row["gain"]),
            "gain_pct": _fraction(row["gain_pct"]), "stance": row["stance"], "confidence": row["confidence"]})
    return {
        "run_id": book["run_id"], "profile": book["profile"], "opened_at": book["plan"]["execution_at"],
        "as_of": max(stamps).isoformat() if stamps else None,
        "start_value": _money(start_value), "value": _money(total_value), "gain": _money(total_gain),
        "gain_pct": None if total_gain is None else _fraction(total_gain / start_value),
        "cash": _money(cash), "expected_volatility": _fraction(_exact(allocation["volatility"]))
        if allocation.get("volatility") is not None else None,
        "holdings": holdings,
    }


class RunService:
    def __init__(self, graph, store, data=fixture_data, *, progress=None, prices=None, background=True):
        """`background=False` runs the graph inside start() (tests). `progress` must be the same object given to
        build_graph so that graph events reach the dashboard. `prices` is a PriceService (portfolio values)."""
        self.graph = graph
        self.store = store
        self.data = data
        self.progress = progress if progress is not None else ProgressStore()
        self.prices = prices
        self.background = background
        self._start_lock = threading.Lock()  # the in-progress check and the create happen together
        self._running: dict[str, str] = {}  # user_id -> run_id whose graph is executing in this process
        self._threads: dict[str, threading.Thread] = {}
        self._approve_lock = threading.RLock()  # approvals happen one at a time

    def start(self, profile: str, *, user_id: str, symbols: list[str] | None = None) -> dict:
        if profile not in PROFILES:
            raise ServiceError(422, "invalid_profile", "Choose conservative, moderate or aggressive")
        chosen = self._chosen_symbols(symbols)
        run_id = "run-" + uuid.uuid4().hex
        initial = initial_state(run_id, profile, self.data, chosen)
        with self._start_lock:
            if user_id in self._running:
                raise ServiceError(409, "run_in_progress", RUN_IN_PROGRESS)
            self.store.create_run(run_id, profile, user_id)
            self._running[user_id] = run_id
        self.progress.start(run_id, chosen)
        if not self.background:
            self._execute(run_id, user_id, initial)
            return self.view(run_id, user_id=user_id)
        thread = threading.Thread(target=self._execute, args=(run_id, user_id, initial),
                                  name=f"run-{run_id}", daemon=True)
        self._threads[run_id] = thread
        thread.start()
        # Built from the initial state, so the view does not depend on the first checkpoint having been written.
        return self._render(self.store.get_run(run_id), initial)

    def wait(self, run_id: str, timeout: float | None = None) -> None:
        """Wait for this process's background thread for the run to finish (tests and shutdown)."""
        thread = self._threads.get(run_id)
        if thread is not None:
            thread.join(timeout)

    def _execute(self, run_id: str, user_id: str, initial: dict) -> None:
        try:
            self.graph.invoke(initial, _config(run_id))
            self._finish(run_id, self._sync_status(run_id))
        except Exception as exc:  # the thread must not die silently; the run is marked failed
            print(f"run {run_id} stopped unexpectedly: {type(exc).__name__}", flush=True)
            self.progress.fail(run_id, CRASH_ERROR)
            self.store.set_status(run_id, "failed")
        finally:
            with self._start_lock:
                if self._running.get(user_id) == run_id:
                    del self._running[user_id]
                self._threads.pop(run_id, None)

    def _chosen_symbols(self, symbols: list[str] | None) -> list[str]:
        """All companies when none are named; otherwise the named ones, de-duplicated in order, at least two."""
        available = list(self.data.SYMBOLS)
        if symbols is None:
            return available
        chosen = list(dict.fromkeys(symbols))
        if len(chosen) < MIN_COMPANIES or any(symbol not in available for symbol in chosen):
            raise ServiceError(422, "invalid_symbols", f"Choose at least {MIN_COMPANIES} of the listed companies")
        return chosen

    def universe(self) -> dict:
        """The companies a run can research and the dates they use. Public: no run or user data."""
        dates = self.data.dates()
        names = self.data.names()
        return {
            "cutoff": dates["cutoff"],
            "price_window": dates["price_window"],
            "fill_date": dates["fill_date"],
            "data_label": self.data.data_label(),
            "companies": [{"symbol": symbol, "name": names[symbol], "sector": universe.SECTORS.get(symbol)}
                          for symbol in self.data.SYMBOLS],
        }

    def list_runs(self, user_id: str) -> dict:
        return {"runs": self.store.list_runs(user_id, RUN_LIST_LIMIT)}

    def view(self, run_id: str, *, user_id: str) -> dict:
        run = self._run_or_404(run_id, user_id)
        values = self.graph.get_state(_config(run_id)).values
        return self._render(run, values)

    def portfolio(self, user_id: str) -> dict:
        """The user's newest paper book, valued at the last stored price."""
        book = self.store.latest_book(user_id)
        if book is None:
            raise ServiceError(404, "no_portfolio", "Approve a portfolio to see it here")
        if self.prices is None:
            raise ServiceError(503, "prices_unavailable", "Price data is not configured")
        values = self.graph.get_state(_config(book["run_id"])).values
        return build_portfolio(book, values, self.prices)

    def approve(self, run_id: str, proposal_id: str, approved: bool = True, *, user_id: str) -> dict:
        """Record the user's decision on the proposal the run is waiting for.

        Repeating the approval of the same proposal returns the existing book.
        """
        run = self._run_or_404(run_id, user_id)
        with self._approve_lock:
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
            self._finish(run_id, self._sync_status(run_id))
            return self._render(run, self.graph.get_state(_config(run_id)).values)

    def _sync_status(self, run_id: str) -> str:
        status = self.graph.get_state(_config(run_id)).values.get("status", "running")
        self.store.set_status(run_id, status)
        return status

    def _finish(self, run_id: str, status: str) -> None:
        """Close the progress record when the graph reached an end state (not while waiting for approval)."""
        if status == "failed":
            self.progress.finish(run_id, failed=True)
        elif status in ("completed", "rejected", "not_approved"):
            self.progress.finish(run_id, failed=False)

    def _render(self, run: dict, values: dict) -> dict:
        """The run as the frontend reads it. Every value comes from graph state or the progress record, never from
        model text. The progress record covers cards and sources that the graph has not written yet."""
        run_id = run["run_id"]
        record = self.progress.get(run_id)
        status = values.get("status", "running")
        error = values.get("error")
        if record is not None and record["failure"] is not None:
            status, error = "failed", record["failure"]
        elif status == "running" and run["status"] == "failed":
            status, error = "failed", INTERRUPTED_ERROR
        symbols = values.get("symbols") or []
        cards = _ordered({**(values.get("cards") or {}), **((record or {}).get("cards") or {})}, symbols)
        sources = {**(values.get("sources") or {}), **((record or {}).get("sources") or {})}
        figures = values.get("figures")
        if figures is None and symbols:
            figures = graph_figures_from_state(values)  # a run saved before figures were stored
        return {
            "run_id": run_id,
            "profile": run["profile"],
            "status": status,
            "symbols": values.get("symbols"),
            "cards": cards,
            "sources": _cited_sources(cards, sources),
            "figures": figures,
            "progress": _progress_view(record),
            "data_label": values.get("data_label"),
            "eligibility": values.get("eligibility"),
            "allocation": values.get("allocation"),
            "rationale": values.get("rationale"),
            "critic": values.get("critic"),
            "proposal_id": values.get("proposal_id"),
            "book": values.get("book"),
            "report": values.get("report"),
            "error": error,
        }

    def _run_or_404(self, run_id: str, user_id: str) -> dict:
        """The run, if it exists and belongs to this user. Other users' runs look exactly like missing ones."""
        run = self.store.get_run(run_id)
        if run is None or run["user_id"] != user_id:
            raise ServiceError(404, "run_not_found", "No run has this identifier")
        return run
