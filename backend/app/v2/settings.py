"""Configuration for the v2 walking skeleton: .env loading, database URLs and the model provider."""
import os
import tomllib
from pathlib import Path

from backend.app.sec_probe import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
MODEL_CONFIG_PATH = ROOT / "config/model_v2.toml"
DEFAULT_MODEL_CONFIG = {"provider": "fixture", "model": "anthropic/claude-haiku-5-5"}
DEFAULT_DATA_CONFIG = {"data_source": "fixture", "embed_model": "openai/text-embedding-3-small"}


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
    raise ValueError(f"Unknown v2 model provider in config/model_v2.toml: {config['provider']}")
