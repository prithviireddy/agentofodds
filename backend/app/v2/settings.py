"""Configuration for the v2 walking skeleton: .env loading, database URLs and the model provider."""
import os
import sys
import tomllib
from decimal import Decimal, InvalidOperation
from pathlib import Path

from backend.app.sec_probe import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
MODEL_CONFIG_PATH = ROOT / "config/model_v2.toml"
DEFAULT_MODEL_CONFIG = {"provider": "fixture", "model": "anthropic/claude-sonnet-5-5",
                        "fallback_provider": None, "fallback_model": None}
DEFAULT_DATA_CONFIG = {"data_source": "fixture", "embed_model": "openai/text-embedding-3-small",
                       "cutoff": "2025-12-31", "fill_date": "2026-01-02", "price_poll_seconds": 60}


def load_env() -> None:
    """Load the git-ignored .env file without overriding variables already set in the shell."""
    load_dotenv(ROOT / ".env")


def database_url(test: bool = False) -> str | None:
    """Return AOO_TEST_DATABASE_URL when test is true, otherwise AOO_DATABASE_URL; None when unset."""
    name = "AOO_TEST_DATABASE_URL" if test else "AOO_DATABASE_URL"
    return os.environ.get(name, "").strip() or None


def _read_config() -> dict:
    with MODEL_CONFIG_PATH.open("rb") as file:
        return tomllib.load(file)


def model_config() -> dict:
    """The LLM provider and model from config/model_v2.toml, falling back to the offline fixture provider."""
    values = _read_config()
    return {key: values.get(key, default) for key, default in DEFAULT_MODEL_CONFIG.items()}


def data_config() -> dict:
    """The run data source and embedding model from config/model_v2.toml (FEAT-0003)."""
    values = _read_config()
    return {key: values.get(key, default) for key, default in DEFAULT_DATA_CONFIG.items()}


def data_module():
    """The data source for runs: fixture_data (synthetic, default) or snapshot_data (stored SEC and Yahoo data)."""
    source = data_config()["data_source"]
    if source == "fixture":
        from backend.app.v2 import fixture_data

        return fixture_data
    if source == "snapshot":
        from backend.app.v2 import snapshot_data

        return snapshot_data
    raise ValueError(f"Unknown data_source in config/model_v2.toml: {source}")


def price_poll_seconds() -> int:
    """Seconds between 1-minute price polls while the market is open (FEAT-0007). Rejects values below 60."""
    value = data_config()["price_poll_seconds"]
    if isinstance(value, bool) or not isinstance(value, int) or value < 60:
        raise ValueError("price_poll_seconds in config/model_v2.toml must be a whole number of seconds, 60 or more")
    return value


def _litellm_client(config: dict):
    """A LiteLLM client for the configured fallback model, or None when it is not configured or not set up in .env."""
    if config.get("fallback_provider") is None:
        return None
    if config["fallback_provider"] != "litellm":
        raise ValueError(f"Unknown v2 fallback provider in config/model_v2.toml: {config['fallback_provider']}")
    base_url, api_key = os.environ.get("LITELLM_BASE_URL", ""), os.environ.get("LITELLM_API_KEY", "")
    if not base_url or not api_key:
        return None
    from backend.app.llm.litellm import LiteLLMClient

    return LiteLLMClient(base_url, api_key, config["fallback_model"])


def make_llm():
    """Build the configured LLM client. The fixture provider is offline and is the default."""
    config = model_config()
    if config["provider"] == "fixture":
        from backend.app.llm.fixture import FixtureLLM
        from backend.app.v2 import fixture_data

        return FixtureLLM(fixture_data.default_responder)
    if config["provider"] == "litellm":
        from backend.app.llm.litellm import LiteLLMClient

        return LiteLLMClient(os.environ.get("LITELLM_BASE_URL", ""), os.environ.get("LITELLM_API_KEY", ""), config["model"])
    if config["provider"] == "anthropic":
        from backend.app.llm.anthropic_client import AnthropicClient
        from backend.app.llm.fallback import FallbackLLM
        from backend.app.llm.port import LLMError

        fallback = _litellm_client(config)
        try:
            primary = AnthropicClient(os.environ.get("ANTHROPIC_API_KEY", ""), config["model"])
        except LLMError as exc:
            if exc.status == "auth_error" and fallback is not None:
                print("ANTHROPIC_API_KEY is not set; using LiteLLM", file=sys.stderr)
                return fallback
            raise
        return primary if fallback is None else FallbackLLM(primary, fallback)
    raise ValueError(f"Unknown v2 model provider in config/model_v2.toml: {config['provider']}")


def anthropic_budget_usd() -> Decimal:
    """The Anthropic spending limit per budget period, from config/model_v2.toml (FEAT-0008). Default 200."""
    text = str(_read_config().get("anthropic_budget_usd", "200"))
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("anthropic_budget_usd in config/model_v2.toml must be a decimal string") from None
    if not value.is_finite() or value < 0:
        raise ValueError("anthropic_budget_usd in config/model_v2.toml must be zero or more")
    return value


def anthropic_budget_reset_day() -> int:
    """The day of the month (1 to 28) on which the Anthropic credit renews (FEAT-0008). Default 1."""
    value = _read_config().get("anthropic_budget_reset_day", 1)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 28:
        raise ValueError("anthropic_budget_reset_day in config/model_v2.toml must be a whole number from 1 to 28")
    return value
