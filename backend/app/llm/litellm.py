"""LLM adapter for a LiteLLM proxy, exposing its OpenAI-compatible chat API.

This is the only v2 module that imports the OpenAI SDK. Provider errors are mapped to
LLMError statuses here, and error messages never include credentials or the base URL.
"""
import json
import time

import openai

from backend.app.llm.jsonutil import JSON_INSTRUCTION, parse_json_object
from backend.app.llm.port import LLMError, LLMResult
from backend.app.llm.usage import UsageEvent, record

MAX_ATTEMPTS = 2


def _normalise_base_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def _map_provider_error(exc: openai.APIError) -> LLMError:
    """Translate an OpenAI SDK exception into an LLMError without echoing its text."""
    if isinstance(exc, openai.RateLimitError):
        return LLMError("rate_limited", _status_message(exc))
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return LLMError("auth_error", _status_message(exc))
    return LLMError("provider_error", _status_message(exc))


def _status_message(exc: openai.APIError) -> str:
    if isinstance(exc, openai.APIStatusError):
        return f"LiteLLM request failed (HTTP {exc.status_code})"
    return "LiteLLM request failed (connection/timeout)"


class LiteLLMClient:
    provider = "litellm"

    def __init__(self, base_url: str, api_key: str, model: str, *, client=None, timeout: float = 60.0):
        """Create the client. Pass `client` (any object with `.chat.completions.create`) to avoid the network in tests."""
        if not base_url or not api_key:
            raise LLMError("auth_error", "LiteLLM base URL or API key is not configured")
        self.model = model
        if client is None:
            client = openai.OpenAI(
                base_url=_normalise_base_url(base_url),
                api_key=api_key,
                max_retries=0,
                timeout=timeout,
            )
        self.client = client

    def generate_json(self, *, role, system, user, schema, max_output_tokens) -> LLMResult:
        """Return one JSON object from the model, retrying once if the first reply is not valid JSON."""
        messages = [
            {"role": "system", "content": system + JSON_INSTRUCTION + json.dumps(schema, sort_keys=True)},
            {"role": "user", "content": user},
        ]
        for _ in range(MAX_ATTEMPTS):
            started = time.monotonic()
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    max_tokens=max_output_tokens,
                    response_format={"type": "json_object"},
                )
            except openai.APIConnectionError as exc:
                # Connection and timeout errors: the provider may still have billed the request.
                self._record(role, "uncertain", started)
                raise _map_provider_error(exc) from None
            except openai.APIError as exc:
                self._record(role, "error", started)
                raise _map_provider_error(exc) from None
            choice = resp.choices[0]
            data = None
            if choice.finish_reason == "length":
                kind = "truncated"
            else:
                data = parse_json_object(choice.message.content)
                if data is not None:
                    kind = "ok"
                elif getattr(choice.message, "refusal", None):
                    kind = "refused"
                else:
                    kind = "invalid_output"
            counts, reported = _token_counts(resp)
            self._record(role, kind if reported else "uncertain", started, counts)
            if kind == "truncated":
                raise LLMError("truncated", "LiteLLM reply was cut off at the output token limit")
            if data is not None:
                return LLMResult(data, self.provider, self.model, _usage(resp))
        raise LLMError("invalid_output", "Model did not return a valid JSON object")

    def _record(self, role, status, started, counts=None):
        counts = counts or {}
        record(UsageEvent(provider=self.provider, model=self.model, purpose=role, status=status,
                          duration_ms=int((time.monotonic() - started) * 1000), **counts))


def _usage(resp) -> dict:
    usage = getattr(resp, "usage", None)
    if usage is None:
        return {}
    return {"input_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens}


def _token_counts(resp) -> tuple[dict, bool]:
    """Counts for the usage log. prompt_tokens includes cached tokens, so they are moved to cache_read."""
    usage = getattr(resp, "usage", None)
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) or 0
    counts = {
        "input_tokens": max((prompt or 0) - cached, 0),
        "output_tokens": completion or 0,
        "cache_read_tokens": cached,
        "cache_write_tokens": 0,
    }
    return counts, usage is not None and prompt is not None and completion is not None
