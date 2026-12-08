"""LLM adapter for a LiteLLM proxy, exposing its OpenAI-compatible chat API.

This is the only v2 module that imports the OpenAI SDK. Provider errors are mapped to
LLMError statuses here, and error messages never include credentials or the base URL.
"""
import json

import openai

from backend.app.llm.port import LLMError, LLMResult

MAX_ATTEMPTS = 2
JSON_INSTRUCTION = "\n\nRespond with one JSON object only, no prose, matching this JSON schema:\n"


def _normalise_base_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def _parse_json_object(content):
    """Return the parsed dict, or None when the content is not a JSON object."""
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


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
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    max_tokens=max_output_tokens,
                    response_format={"type": "json_object"},
                )
            except openai.APIError as exc:
                raise _map_provider_error(exc) from None
            choice = resp.choices[0]
            if choice.finish_reason == "length":
                raise LLMError("truncated", "LiteLLM reply was cut off at the output token limit")
            data = _parse_json_object(choice.message.content)
            if data is not None:
                return LLMResult(data, self.provider, self.model, _usage(resp))
        raise LLMError("invalid_output", "Model did not return a valid JSON object")


def _usage(resp) -> dict:
    usage = getattr(resp, "usage", None)
    if usage is None:
        return {}
    return {"input_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens}
