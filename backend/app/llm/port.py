"""The one interface every v2 agent uses to call a language model.

Agents ask for a JSON object and get back the parsed data plus usage. Provider
details (SDKs, retries, error types) stay inside the adapters.
"""
from dataclasses import dataclass, field
from typing import Protocol

ERROR_STATUSES = ("rate_limited", "quota_exhausted", "auth_error", "provider_error", "truncated", "invalid_output", "refused")


class LLMError(Exception):
    """A provider failure mapped to one of ERROR_STATUSES. Messages never contain credentials."""

    def __init__(self, status: str, message: str):
        if status not in ERROR_STATUSES:
            raise ValueError(f"Unknown LLM error status: {status}")
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class LLMResult:
    data: dict
    provider: str
    model: str
    usage: dict = field(default_factory=dict)  # input_tokens / output_tokens when reported


class LLMClient(Protocol):
    provider: str
    model: str

    def generate_json(self, *, role: str, system: str, user: str, schema: dict, max_output_tokens: int) -> LLMResult:
        """Return one JSON object. `role` names the calling agent: analyst, rationale or critic."""
        ...
