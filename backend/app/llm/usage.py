"""LLM usage events and cost estimates (FEAT-0008). No database or SDK imports.

Each provider adapter calls record() once per provider request. The app sets the recorder at start-up
(see backend/app/v2/usage_store.py). With no recorder, record() does nothing. An event never holds a
prompt, a reply or a key; it holds counts, the model, the purpose and the run and company when known.
"""
import sys
import tomllib
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

PRICES_PATH = Path(__file__).resolve().parents[3] / "config" / "llm_prices.toml"
STATUSES = ("ok", "invalid_output", "truncated", "refused", "error", "uncertain")
PROVIDER_PREFIXES = ("anthropic/", "openai/")
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class UsageEvent:
    provider: str
    model: str
    purpose: str
    status: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    duration_ms: int = 0
    run_id: str | None = None
    symbol: str | None = None

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"Unknown usage status: {self.status}")


@dataclass(frozen=True)
class LongPrompt:
    over_input_tokens: int
    input: Decimal
    output: Decimal


@dataclass(frozen=True)
class ModelPrice:
    input: Decimal
    output: Decimal
    long_prompt: LongPrompt | None = None


_context: ContextVar[dict] = ContextVar("llm_usage_context", default={})
_recorder = None


def _decimal(value) -> Decimal:
    """Prices are TOML strings. Floats are refused so no binary rounding enters a cost."""
    if not isinstance(value, str):
        raise ValueError("Prices in config/llm_prices.toml must be quoted strings")
    return Decimal(value)


def load_prices(path=PRICES_PATH) -> dict[str, ModelPrice]:
    """The dated price table keyed by bare model name, for example claude-haiku-5-5."""
    with Path(path).open("rb") as file:
        data = tomllib.load(file)
    prices = {}
    for model, entry in data.get("models", {}).items():
        long = entry.get("long_prompt")
        tier = None
        if long is not None:
            tier = LongPrompt(int(long["over_input_tokens"]), _decimal(long["input"]), _decimal(long["output"]))
        prices[model] = ModelPrice(_decimal(entry["input"]), _decimal(entry["output"]), tier)
    return prices


def _price_for(model: str, prices: dict) -> ModelPrice | None:
    for prefix in PROVIDER_PREFIXES:
        if model.startswith(prefix):
            model = model[len(prefix):]
            break
    return prices.get(model)


def cost_usd(event: UsageEvent, prices: dict) -> Decimal | None:
    """Estimated USD for one call, or None when it is unknown. Errors cost 0; uncertain calls and unknown models have no cost."""
    if event.status == "error":
        return Decimal(0)  # the provider refused the request, so it billed nothing
    if event.status == "uncertain":
        return None  # the provider may have billed a request whose reply was lost
    price = _price_for(event.model, prices)
    if price is None:
        return None
    if event.cache_read_tokens or event.cache_write_tokens:
        return None  # no cache rates in config/llm_prices.toml
    rate_in, rate_out = price.input, price.output
    if price.long_prompt is not None and event.input_tokens > price.long_prompt.over_input_tokens:
        rate_in, rate_out = price.long_prompt.input, price.long_prompt.output
    total = Decimal(event.input_tokens) * rate_in + Decimal(event.output_tokens) * rate_out
    return total / MILLION


@contextmanager
def usage_context(run_id: str | None = None, symbol: str | None = None):
    """Attach run and company to every event recorded inside the block. Inner values override outer ones only when given."""
    values = dict(_context.get())
    if run_id is not None:
        values["run_id"] = run_id
    if symbol is not None:
        values["symbol"] = symbol
    token = _context.set(values)
    try:
        yield
    finally:
        _context.reset(token)


def set_recorder(recorder) -> None:
    """Install the callable that stores each event, or None to stop recording."""
    global _recorder
    _recorder = recorder


def record(event: UsageEvent) -> None:
    """Pass the event to the recorder with run and company filled from the context. Never raises."""
    recorder = _recorder
    if recorder is None:
        return
    context = _context.get()
    if event.run_id is None or event.symbol is None:
        event = replace(event, run_id=event.run_id or context.get("run_id"),
                        symbol=event.symbol or context.get("symbol"))
    try:
        recorder(event)
    except Exception as exc:  # a run must not fail because usage could not be stored
        print(f"LLM usage was not recorded ({type(exc).__name__})", file=sys.stderr)


# Default size of each call, in tokens, used until recorded runs exist. The lead calibrates these after a live run.
UPPER_MARGIN = Decimal("1.15")  # headroom for one extra analyst, rationale and critic call (a revision)


@dataclass(frozen=True)
class RunSizes:
    """Tokens per analyst call, and per company for the rationale and critic calls. critic_fixed_out is added once."""
    analyst_in: Decimal
    analyst_out: Decimal
    rationale_in: Decimal
    rationale_out: Decimal
    critic_in: Decimal
    critic_out: Decimal
    critic_fixed_out: Decimal


DEFAULT_SIZES = RunSizes(
    analyst_in=Decimal(8500), analyst_out=Decimal(2500),
    rationale_in=Decimal(600), rationale_out=Decimal(250),
    critic_in=Decimal(9500), critic_out=Decimal(150), critic_fixed_out=Decimal(1500),
)


def estimate(companies: int, sizes: RunSizes, prices: dict, model: str) -> dict:
    """Expected and upper USD for a run of `companies` companies: N analyst calls, one rationale and one critic call.

    Each call is priced on its own, so the long-prompt tier applies per call. Costs are None when the model is unknown.
    """
    analyst = cost_usd(UsageEvent("anthropic", model, "analyst", "ok", sizes.analyst_in, sizes.analyst_out), prices)
    rationale = cost_usd(UsageEvent("anthropic", model, "rationale", "ok", sizes.rationale_in * companies,
                                    sizes.rationale_out * companies), prices)
    critic = cost_usd(UsageEvent("anthropic", model, "critic", "ok", sizes.critic_in * companies,
                                 sizes.critic_out * companies + sizes.critic_fixed_out), prices)
    result = {"calls": companies + 2, "expected": None, "upper": None}
    if analyst is None or rationale is None or critic is None:
        return result
    expected = analyst * companies + rationale + critic
    extra = analyst + rationale + critic  # one more of each call, as after a revision
    result["expected"] = expected
    result["upper"] = (expected + extra) * UPPER_MARGIN
    return result
