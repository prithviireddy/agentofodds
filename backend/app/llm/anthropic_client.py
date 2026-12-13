"""LLM adapter for the Anthropic Messages API, the primary v2 provider.

This is the only v2 module that imports the Anthropic SDK. Provider errors are mapped to
LLMError statuses here; messages never include the API key or raw exception text.
"""
import json
import time

import anthropic

from backend.app.llm.jsonutil import JSON_INSTRUCTION, parse_json_object
from backend.app.llm.port import LLMError, LLMResult
from backend.app.llm.usage import UsageEvent, record

MAX_ATTEMPTS = 2
# Some models think by default and their thinking tokens count toward max_tokens, so the budget gets this headroom.
THINKING_HEADROOM = 8000


def _map_provider_error(exc: anthropic.APIError) -> LLMError:
    """Translate an Anthropic SDK exception into an LLMError without echoing its text."""
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("rate_limited", "Anthropic request failed (HTTP 429)")
    if isinstance(exc, anthropic.APIStatusError):
        code = exc.status_code
        kind = getattr(exc, "type", None)
        if code == 529 or kind == "overloaded_error":
            return LLMError("rate_limited", "Anthropic is overloaded (HTTP 529)")
        if code == 402 or kind == "billing_error":
            return LLMError("quota_exhausted", "Anthropic billing limit reached (HTTP 402)")
        if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return LLMError("auth_error", f"Anthropic request failed (HTTP {code})")
        return LLMError("provider_error", f"Anthropic request failed (HTTP {code})")
    return LLMError("provider_error", "Anthropic request failed (connection/timeout)")


def _usage(resp) -> dict:
    if getattr(resp, "usage", None) is None:
        return {}
    return {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}


def _token_counts(resp) -> tuple[dict, bool]:
    """Counts for the usage log, and whether the reply reported usage at all. Missing cache counts are zero."""
    usage = getattr(resp, "usage", None)
    input_tokens = getattr(usage, "input_tokens", None)
    output_tokens = getattr(usage, "output_tokens", None)
    counts = {
        "input_tokens": input_tokens or 0,
        "output_tokens": output_tokens or 0,
        "cache_read_tokens": getattr(usage, "cache_read_input_tokens", None) or 0,
        "cache_write_tokens": getattr(usage, "cache_creation_input_tokens", None) or 0,
    }
    return counts, usage is not None and input_tokens is not None and output_tokens is not None


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, api_key: str, model: str, *, client=None, timeout: float = 300.0):
        """Create the client. Pass `client` (any object with `.messages.create`) to avoid the network in tests."""
        if not api_key:
            raise LLMError("auth_error", "Anthropic API key is not configured")
        self.model = model
        if client is None:
            # The SDK itself retries 429 and 5xx responses; no retry loop is written here.
            client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=timeout)
        self.client = client

    def generate_json(self, *, role, system, user, schema, max_output_tokens) -> LLMResult:
        """Return one JSON object from the model, retrying once if the first reply is not valid JSON."""
        system_prompt = system + JSON_INSTRUCTION + json.dumps(schema, sort_keys=True)
        for _ in range(MAX_ATTEMPTS):
            started = time.monotonic()
            try:
                resp = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_output_tokens + THINKING_HEADROOM,
                    system=system_prompt,
                    messages=[{"role": "user", "content": user}],
                    output_config={"effort": "low"},
                )
            except anthropic.APIConnectionError as exc:
                # Connection and timeout errors: the provider may still have billed the request.
                self._record(role, "uncertain", started)
                raise _map_provider_error(exc) from None
            except anthropic.APIError as exc:
                self._record(role, "error", started)
                raise _map_provider_error(exc) from None
            data = None
            if resp.stop_reason == "max_tokens":
                kind = "truncated"
            elif resp.stop_reason == "refusal":
                kind = "refused"
            else:
                text = "".join(block.text for block in resp.content if block.type == "text")
                data = parse_json_object(text)
                kind = "ok" if data is not None else "invalid_output"
            counts, reported = _token_counts(resp)
            self._record(role, kind if reported else "uncertain", started, counts)
            if kind == "truncated":
                raise LLMError("truncated", "Anthropic reply was cut off at the output token limit")
            if kind == "refused":
                raise LLMError("provider_error", "Anthropic declined the request")
            if data is not None:
                return LLMResult(data, self.provider, self.model, _usage(resp))
        raise LLMError("invalid_output", "Model did not return a valid JSON object")

    def _record(self, role, status, started, counts=None):
        counts = counts or {}
        record(UsageEvent(provider=self.provider, model=self.model, purpose=role, status=status,
                          duration_ms=int((time.monotonic() - started) * 1000), **counts))
