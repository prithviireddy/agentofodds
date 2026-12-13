"""Primary/fallback LLM wrapper: calls the fallback only when the primary is rate-limited or out of credit."""
import sys

from backend.app.llm.port import LLMError

FALLBACK_STATUSES = ("rate_limited", "quota_exhausted")


class FallbackLLM:
    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback

    @property
    def provider(self) -> str:
        return self.primary.provider

    @property
    def model(self) -> str:
        return self.primary.model

    def generate_json(self, **kwargs):
        try:
            return self.primary.generate_json(**kwargs)
        except LLMError as exc:
            if exc.status not in FALLBACK_STATUSES:
                raise
            status = exc.status
        print(f"Anthropic {status}; using LiteLLM fallback", file=sys.stderr)
        return self.fallback.generate_json(**kwargs)
