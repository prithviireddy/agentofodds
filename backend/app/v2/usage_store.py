"""LLM usage log and the Usage page summary (FEAT-0008).

record() is the recorder the app installs with llm.usage.set_recorder. summary() aggregates in SQL.
Days are calendar days in Asia/Kolkata. Money is Decimal inside and fixed-point strings in the output.
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

from backend.app.llm.usage import DEFAULT_SIZES, RunSizes, estimate, cost_usd
from backend.app.v2 import settings

LOCAL_TIMEZONE = "Asia/Kolkata"
ZONE = ZoneInfo(LOCAL_TIMEZONE)
RANGES = ("today", "7d", "30d", "all")
BUDGET_PROVIDER = "anthropic"
MAX_BY_RUN = 20
MAX_RECENT = 50
ESTIMATE_RUNS = 5  # newest complete runs used for recorded sizes

INSERT_SQL = """
    INSERT INTO llm_calls (provider, model, purpose, run_id, symbol, status, input_tokens, output_tokens,
                           cache_read_tokens, cache_write_tokens, cost_usd, duration_ms)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

# Aggregates over the alias l (llm_calls). Costs are summed over known costs only; unknown ones are counted.
AGG_SQL = """
    count(*) AS calls,
    COALESCE(SUM(l.input_tokens), 0) AS input_tokens,
    COALESCE(SUM(l.output_tokens), 0) AS output_tokens,
    COALESCE(SUM(l.cache_read_tokens), 0) AS cache_read_tokens,
    COALESCE(SUM(l.cache_write_tokens), 0) AS cache_write_tokens,
    COALESCE(SUM(l.cost_usd), 0) AS cost_usd,
    count(*) FILTER (WHERE l.cost_usd IS NULL) AS unknown_cost_calls
"""
ORDER_BY_COST = "ORDER BY COALESCE(SUM(l.cost_usd), 0) DESC, count(*) DESC"


def _first_day(range_name: str, today: date) -> date | None:
    """First calendar day in the range, or None for "all" (resolved from the data)."""
    if range_name == "today":
        return today
    if range_name == "7d":
        return today - timedelta(days=6)
    if range_name == "30d":
        return today - timedelta(days=29)
    return None


def budget_period(today: date, reset_day: int) -> tuple[date, date]:
    """The budget period that contains `today`: (period_start, resets_on). The credit renews on reset_day of each month."""
    if not 1 <= reset_day <= 28:
        raise ValueError("reset_day must be from 1 to 28")
    if today.day >= reset_day:
        start = date(today.year, today.month, reset_day)
    else:
        start = _shift_month(today.year, today.month, -1, reset_day)
    return start, _shift_month(start.year, start.month, 1, reset_day)


def _shift_month(year: int, month: int, delta: int, day: int) -> date:
    index = year * 12 + (month - 1) + delta
    return date(index // 12, index % 12 + 1, day)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).isoformat()


def _agg(row: dict) -> dict:
    """The AGG fields of one aggregate row, with the output formats: integers and 8-place money strings."""
    return {
        "calls": int(row["calls"]),
        "input_tokens": int(row["input_tokens"]),
        "output_tokens": int(row["output_tokens"]),
        "cache_read_tokens": int(row["cache_read_tokens"]),
        "cache_write_tokens": int(row["cache_write_tokens"]),
        "cost_usd": f"{Decimal(row['cost_usd']):.8f}",
        "unknown_cost_calls": int(row["unknown_cost_calls"]),
    }


class UsageStore:
    def __init__(self, url: str, prices: dict, budget_usd: Decimal | None = None, reset_day: int | None = None):
        self.url = url
        self.prices = prices
        self.budget_usd = settings.anthropic_budget_usd() if budget_usd is None else budget_usd
        self.reset_day = settings.anthropic_budget_reset_day() if reset_day is None else reset_day

    def record(self, event) -> None:
        """Store one provider request with its estimated cost (NULL when unknown)."""
        cost = cost_usd(event, self.prices)
        with psycopg.connect(self.url) as conn:
            conn.execute(INSERT_SQL, (event.provider, event.model, event.purpose, event.run_id, event.symbol,
                                      event.status, event.input_tokens, event.output_tokens,
                                      event.cache_read_tokens, event.cache_write_tokens, cost,
                                      event.duration_ms))

    def summary(self, range_name: str, user_id: str, now: datetime | None = None) -> dict:
        """The Usage page data for one range. The budget always covers all time and Anthropic calls only."""
        if range_name not in RANGES:
            raise ValueError(f"Unknown usage range: {range_name}")
        now = now or datetime.now(timezone.utc)
        today = now.astimezone(ZONE).date()
        period_start, resets_on = budget_period(today, self.reset_day)
        period_since = datetime.combine(period_start, time(0), tzinfo=ZONE)
        with psycopg.connect(self.url, row_factory=dict_row) as conn:
            earliest = conn.execute("SELECT min(created_at) AS ts FROM llm_calls").fetchone()["ts"]
            first = _first_day(range_name, today)
            if first is None and earliest is not None:
                first = earliest.astimezone(ZONE).date()
            if first is None:
                where, params = "", {}
            else:
                where = "WHERE l.created_at >= %(since)s"
                params = {"since": datetime.combine(first, time(0), tzinfo=ZONE), "user": user_id}
            params.setdefault("user", user_id)
            totals = conn.execute(f"SELECT {AGG_SQL} FROM llm_calls l {where}", params).fetchone()
            day_rows = conn.execute(
                f"SELECT (l.created_at AT TIME ZONE '{LOCAL_TIMEZONE}')::date AS local_day, {AGG_SQL} "
                f"FROM llm_calls l {where} GROUP BY local_day", params).fetchall()
            model_rows = conn.execute(
                f"SELECT l.provider, l.model, {AGG_SQL} FROM llm_calls l {where} "
                f"GROUP BY l.provider, l.model {ORDER_BY_COST}, l.provider, l.model", params).fetchall()
            purpose_rows = conn.execute(
                f"SELECT l.purpose, {AGG_SQL} FROM llm_calls l {where} GROUP BY l.purpose {ORDER_BY_COST}, l.purpose",
                params).fetchall()
            run_rows = conn.execute(
                f"SELECT l.run_id, min(l.created_at) AS started_at, "
                f"COALESCE(bool_or(r.user_id = %(user)s), false) AS mine, {AGG_SQL} "
                f"FROM llm_calls l LEFT JOIN runs r ON r.run_id = l.run_id "
                f"{'WHERE' if where == '' else where + ' AND'} l.run_id IS NOT NULL "
                f"GROUP BY l.run_id ORDER BY started_at DESC, l.run_id LIMIT {MAX_BY_RUN}", params).fetchall()
            recent_rows = conn.execute(
                f"SELECT l.created_at, l.provider, l.model, l.purpose, l.run_id, "
                f"COALESCE(r.user_id = %(user)s, false) AS mine, l.symbol, l.status, l.input_tokens, "
                f"l.output_tokens, l.cache_read_tokens, l.cache_write_tokens, l.cost_usd, l.duration_ms "
                f"FROM llm_calls l LEFT JOIN runs r ON r.run_id = l.run_id {where} "
                f"ORDER BY l.created_at DESC, l.call_id DESC LIMIT {MAX_RECENT}", params).fetchall()
            budget = conn.execute(
                f"SELECT {AGG_SQL} FROM llm_calls l WHERE l.provider = %(provider)s AND l.created_at >= %(period)s",
                {"provider": BUDGET_PROVIDER, "period": period_since}).fetchone()
            tracking = earliest

        spent = Decimal(budget["cost_usd"])
        by_day = self._days(first, today, {row["local_day"]: _agg(row) for row in day_rows})
        return {
            "range": range_name,
            "timezone": LOCAL_TIMEZONE,
            "tracking_since": _iso(tracking),
            "budget": {
                "limit_usd": f"{self.budget_usd:.2f}",
                "spent_usd": f"{spent:.8f}",
                "left_usd": f"{self.budget_usd - spent:.8f}",
                "unknown_cost_calls": int(budget["unknown_cost_calls"]),
                "period_start": period_start.isoformat(),
                "resets_on": resets_on.isoformat(),
            },
            "totals": _agg(totals),
            "by_day": by_day,
            "by_model": [{"provider": row["provider"], "model": row["model"], **_agg(row)} for row in model_rows],
            "by_purpose": [{"purpose": row["purpose"], **_agg(row)} for row in purpose_rows],
            "by_run": [{"run_id": row["run_id"], "started_at": _iso(row["started_at"]), "mine": row["mine"],
                        **_agg(row)} for row in run_rows],
            "recent": [_recent(row) for row in recent_rows],
        }

    def estimate(self, companies: int, model_config: dict | None = None) -> dict:
        """Expected and upper cost of a run with `companies` companies, from recorded runs when there are complete ones."""
        config = model_config or settings.model_config()
        sizes, runs_used = self._recorded_sizes(config["provider"], config["model"])
        basis = "recorded runs" if sizes is not None else "defaults"
        result = estimate(companies, sizes or DEFAULT_SIZES, self.prices, config["model"])
        if config["provider"] == "fixture":
            expected, upper = "0", "0"  # the offline fixture provider costs nothing
        else:
            expected, upper = _money4(result["expected"]), _money4(result["upper"])
        return {
            "companies": companies,
            "model": config["model"],
            "provider": config["provider"],
            "calls": result["calls"],
            "expected_usd": expected,
            "upper_usd": upper,
            "basis": basis,
            "runs_used": runs_used if sizes is not None else 0,
        }

    def _recorded_sizes(self, provider: str, model: str) -> tuple[RunSizes | None, int]:
        """Per-call sizes from the newest complete ok runs of this model, or (None, 0) when there are none."""
        with psycopg.connect(self.url, row_factory=dict_row) as conn:
            row = conn.execute(SIZES_SQL, {"provider": provider, "model": model, "runs": ESTIMATE_RUNS}).fetchone()
        values = [row[key] for key in ("analyst_in", "analyst_out", "rationale_in", "rationale_out",
                                       "critic_in", "critic_out")]
        if not row["runs_used"] or any(value is None for value in values):
            return None, 0
        analyst_in, analyst_out, rationale_in, rationale_out, critic_in, critic_out = (
            Decimal(value) for value in values)
        sizes = RunSizes(analyst_in=analyst_in, analyst_out=analyst_out, rationale_in=rationale_in,
                         rationale_out=rationale_out, critic_in=critic_in, critic_out=critic_out,
                         critic_fixed_out=Decimal(0))  # recorded critic output already includes any fixed part
        return sizes, int(row["runs_used"])

    def run_cost(self, run_id: str, user_id: str) -> dict | None:
        """Totals for one run the user owns, or None when the run is missing or belongs to someone else."""
        with psycopg.connect(self.url, row_factory=dict_row) as conn:
            owner = conn.execute("SELECT user_id FROM runs WHERE run_id = %s", (run_id,)).fetchone()
            if owner is None or owner["user_id"] != user_id:
                return None
            row = conn.execute(f"SELECT {AGG_SQL} FROM llm_calls l WHERE l.run_id = %(run)s",
                               {"run": run_id}).fetchone()
        return _agg(row)

    @staticmethod
    def _days(first: date | None, today: date, found: dict) -> list[dict]:
        """One row per calendar day from first to today; days with no calls get a zero row."""
        if first is None:
            return []
        zero = _agg({"calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                     "cache_write_tokens": 0, "cost_usd": 0, "unknown_cost_calls": 0})
        rows = []
        day = first
        while day <= today:
            rows.append({"day": day.isoformat(), **(found.get(day) or zero)})
            day += timedelta(days=1)
        return rows


SIZES_SQL = """
    WITH ok AS (
        SELECT run_id, purpose, symbol, created_at,
               input_tokens + cache_read_tokens + cache_write_tokens AS in_tok,
               output_tokens AS out_tok
        FROM llm_calls
        WHERE provider = %(provider)s AND model = %(model)s AND status = 'ok' AND run_id IS NOT NULL
    ), complete AS (
        SELECT run_id, min(created_at) AS started
        FROM ok GROUP BY run_id
        HAVING bool_or(purpose = 'analyst') AND bool_or(purpose = 'rationale') AND bool_or(purpose = 'critic')
        ORDER BY started DESC LIMIT %(runs)s
    ), recent AS (
        SELECT ok.* FROM ok JOIN complete USING (run_id)
    ), companies AS (
        SELECT run_id, count(DISTINCT symbol) FILTER (WHERE purpose = 'analyst') AS n
        FROM recent GROUP BY run_id
    )
    SELECT
        (SELECT count(*) FROM complete) AS runs_used,
        AVG(r.in_tok) FILTER (WHERE r.purpose = 'analyst') AS analyst_in,
        AVG(r.out_tok) FILTER (WHERE r.purpose = 'analyst') AS analyst_out,
        AVG(r.in_tok::numeric / NULLIF(c.n, 0)) FILTER (WHERE r.purpose = 'rationale') AS rationale_in,
        AVG(r.out_tok::numeric / NULLIF(c.n, 0)) FILTER (WHERE r.purpose = 'rationale') AS rationale_out,
        AVG(r.in_tok::numeric / NULLIF(c.n, 0)) FILTER (WHERE r.purpose = 'critic') AS critic_in,
        AVG(r.out_tok::numeric / NULLIF(c.n, 0)) FILTER (WHERE r.purpose = 'critic') AS critic_out
    FROM recent r JOIN companies c USING (run_id)
"""


def _money4(value: Decimal | None) -> str | None:
    """Estimates are shown to 4 places, rounded half up. None stays None."""
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f}"


def _recent(row: dict) -> dict:
    cost = row["cost_usd"]
    return {
        "created_at": _iso(row["created_at"]),
        "provider": row["provider"],
        "model": row["model"],
        "purpose": row["purpose"],
        "run_id": row["run_id"],
        "mine": row["mine"],
        "symbol": row["symbol"],
        "status": row["status"],
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "cache_read_tokens": row["cache_read_tokens"],
        "cache_write_tokens": row["cache_write_tokens"],
        "cost_usd": None if cost is None else f"{Decimal(cost):.8f}",
        "duration_ms": row["duration_ms"],
    }
