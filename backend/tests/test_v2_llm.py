"""Offline tests for the LiteLLM adapter. A fake client replaces the OpenAI SDK, so no network is used."""
import json
import unittest
from types import SimpleNamespace

import httpx
import openai

from backend.app.llm.litellm import LiteLLMClient
from backend.app.llm.port import LLMError

SCHEMA = {"type": "object", "properties": {"stance": {"type": "string"}}}
API_KEY = "sk-test-secret-key-123"
BASE_URL = "http://litellm.test"


def reply(content, finish_reason="stop", usage=True):
    """Build a minimal chat-completion response object."""
    resp = SimpleNamespace(
        choices=[SimpleNamespace(finish_reason=finish_reason, message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7) if usage else None,
    )
    return resp


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    def __init__(self, *outcomes):
        self.chat = SimpleNamespace(completions=FakeCompletions(outcomes))

    @property
    def calls(self):
        return self.chat.completions.calls


def make_request():
    return httpx.Request("POST", "http://test")


def status_error(cls, status):
    return cls("provider said something secret", response=httpx.Response(status, request=make_request()), body=None)


class LiteLLMClientTests(unittest.TestCase):
    def generate(self, client, **overrides):
        args = dict(role="analyst", system="You are a test.", user="{}", schema=SCHEMA, max_output_tokens=100)
        args.update(overrides)
        return client.generate_json(**args)

    def make(self, *outcomes):
        fake = FakeClient(*outcomes)
        return LiteLLMClient(BASE_URL, API_KEY, "test-model", client=fake), fake

    def test_success_returns_parsed_dict_and_usage(self):
        client, fake = self.make(reply('{"stance": "HOLD"}'))
        result = self.generate(client)
        self.assertEqual(result.data, {"stance": "HOLD"})
        self.assertEqual(result.provider, "litellm")
        self.assertEqual(result.model, "test-model")
        self.assertEqual(result.usage, {"input_tokens": 11, "output_tokens": 7})
        self.assertEqual(len(fake.calls), 1)

    def test_request_shape_and_schema_in_system_message(self):
        client, fake = self.make(reply('{"stance": "HOLD"}'))
        self.generate(client, max_output_tokens=321)
        call = fake.calls[0]
        self.assertEqual(call["model"], "test-model")
        self.assertEqual(call["max_tokens"], 321)
        self.assertEqual(call["response_format"], {"type": "json_object"})
        self.assertEqual(call["messages"][0]["role"], "system")
        self.assertIn("You are a test.", call["messages"][0]["content"])
        self.assertIn(json.dumps(SCHEMA, sort_keys=True), call["messages"][0]["content"])
        self.assertEqual(call["messages"][1], {"role": "user", "content": "{}"})

    def test_fenced_json_is_parsed(self):
        client, _ = self.make(reply('```json\n{"stance": "BUY"}\n```'))
        self.assertEqual(self.generate(client).data, {"stance": "BUY"})

    def test_plain_fence_without_language_is_parsed(self):
        client, _ = self.make(reply('```\n{"stance": "AVOID"}\n```'))
        self.assertEqual(self.generate(client).data, {"stance": "AVOID"})

    def test_invalid_then_valid_retries_once(self):
        client, fake = self.make(reply("not json at all"), reply('{"stance": "HOLD"}'))
        result = self.generate(client)
        self.assertEqual(result.data, {"stance": "HOLD"})
        self.assertEqual(len(fake.calls), 2)

    def test_invalid_twice_gives_invalid_output(self):
        client, fake = self.make(reply("nope"), reply("still nope"))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "invalid_output")
        self.assertEqual(len(fake.calls), 2)

    def test_json_that_is_not_an_object_counts_as_invalid(self):
        client, fake = self.make(reply("[1, 2, 3]"), reply("[1]"))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "invalid_output")
        self.assertEqual(len(fake.calls), 2)

    def test_empty_content_counts_as_invalid(self):
        client, fake = self.make(reply(None), reply(""))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "invalid_output")

    def test_length_finish_is_truncated_without_retry(self):
        client, fake = self.make(reply('{"stance": "HO', finish_reason="length"))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "truncated")
        self.assertEqual(len(fake.calls), 1)

    def test_rate_limit_maps_to_rate_limited_without_retry(self):
        client, fake = self.make(status_error(openai.RateLimitError, 429))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "rate_limited")
        self.assertEqual(len(fake.calls), 1)

    def test_authentication_error_maps_to_auth_error(self):
        client, _ = self.make(status_error(openai.AuthenticationError, 401))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_permission_denied_maps_to_auth_error(self):
        client, _ = self.make(status_error(openai.PermissionDeniedError, 403))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_server_error_maps_to_provider_error_with_status_only(self):
        client, _ = self.make(status_error(openai.InternalServerError, 500))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "provider_error")
        self.assertEqual(str(ctx.exception), "LiteLLM request failed (HTTP 500)")

    def test_timeout_maps_to_provider_error(self):
        client, _ = self.make(openai.APITimeoutError(request=make_request()))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "provider_error")
        self.assertEqual(str(ctx.exception), "LiteLLM request failed (connection/timeout)")

    def test_connection_error_maps_to_provider_error(self):
        client, _ = self.make(openai.APIConnectionError(request=make_request()))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "provider_error")

    def test_error_messages_never_contain_api_key_or_base_url(self):
        errors = [
            status_error(openai.RateLimitError, 429),
            status_error(openai.AuthenticationError, 401),
            status_error(openai.InternalServerError, 500),
            openai.APIConnectionError(request=make_request()),
        ]
        for exc in errors:
            client, _ = self.make(exc)
            with self.assertRaises(LLMError) as ctx:
                self.generate(client)
            message = str(ctx.exception)
            self.assertNotIn(API_KEY, message)
            self.assertNotIn(BASE_URL, message)
            self.assertNotIn("provider said something secret", message)

    def test_missing_api_key_is_auth_error(self):
        with self.assertRaises(LLMError) as ctx:
            LiteLLMClient(BASE_URL, "", "test-model", client=FakeClient())
        self.assertEqual(ctx.exception.status, "auth_error")
        self.assertEqual(str(ctx.exception), "LiteLLM base URL or API key is not configured")

    def test_missing_base_url_is_auth_error(self):
        with self.assertRaises(LLMError) as ctx:
            LiteLLMClient("", API_KEY, "test-model", client=FakeClient())
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_base_url_is_normalised_to_v1(self):
        # Building the SDK object does not send a request, so this stays offline.
        for raw in ("https://x", "https://x/", "https://x/v1", "https://x/v1/"):
            client = LiteLLMClient(raw, API_KEY, "test-model")
            base = str(client.client.base_url)
            self.assertTrue(base.startswith("https://x/v1"), f"{raw} -> {base}")
            self.assertFalse(base.startswith("https://x/v1/v1"), f"{raw} -> {base}")

    def test_missing_usage_gives_empty_usage(self):
        client, _ = self.make(reply('{"stance": "HOLD"}', usage=False))
        self.assertEqual(self.generate(client).usage, {})


if __name__ == "__main__":
    unittest.main()
