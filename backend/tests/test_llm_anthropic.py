"""Offline tests for the Anthropic adapter, the primary/fallback wrapper and provider selection. No network is used."""
import contextlib
import io
import os
import unittest
import unittest.mock
from types import SimpleNamespace

import anthropic
import httpx2

from backend.app.llm.anthropic_client import THINKING_HEADROOM, AnthropicClient
from backend.app.llm.fallback import FallbackLLM
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.litellm import LiteLLMClient
from backend.app.llm.port import LLMError, LLMResult
from backend.app.v2 import settings

SCHEMA = {"type": "object", "properties": {"stance": {"type": "string"}}}
API_KEY = "sk-ant-test-secret-key-123"


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def thinking_block(text):
    return SimpleNamespace(type="thinking", thinking=text)


def message(*blocks, stop_reason="end_turn"):
    return SimpleNamespace(content=list(blocks), stop_reason=stop_reason,
                           usage=SimpleNamespace(input_tokens=11, output_tokens=7))


class FakeMessages:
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
        self.messages = FakeMessages(outcomes)

    @property
    def calls(self):
        return self.messages.calls


def api_error(cls, status, error_type=None):
    """Build a real SDK exception with a minimal response; the message deliberately contains the key."""
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://api.test/v1/messages"))
    body = {"type": "error", "error": {"type": error_type or "api_error", "message": f"leaked {API_KEY}"}}
    return cls(f"leaked {API_KEY}", response=response, body=body)


class FakeLLM:
    """A primary or fallback stand-in whose generate_json either returns a result or raises."""
    def __init__(self, provider, model, outcome):
        self.provider = provider
        self.model = model
        self.outcome = outcome
        self.calls = 0

    def generate_json(self, **kwargs):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return LLMResult(self.outcome, self.provider, self.model, {})


class AnthropicClientTests(unittest.TestCase):
    def generate(self, client, **overrides):
        args = dict(role="analyst", system="You are a test.", user="{}", schema=SCHEMA, max_output_tokens=100)
        args.update(overrides)
        return client.generate_json(**args)

    def make(self, *outcomes):
        fake = FakeClient(*outcomes)
        return AnthropicClient(API_KEY, "claude-haiku-5-5", client=fake), fake

    def test_request_shape(self):
        client, fake = self.make(message(text_block('{"stance": "HOLD"}')))
        self.generate(client, max_output_tokens=321)
        call = fake.calls[0]
        self.assertEqual(call["model"], "claude-haiku-5-5")
        self.assertEqual(call["max_tokens"], 321 + THINKING_HEADROOM)
        self.assertEqual(call["output_config"], {"effort": "low"})
        for key in ("thinking", "temperature", "top_p", "top_k"):
            self.assertNotIn(key, call)
        self.assertIn('"stance"', call["system"])
        self.assertEqual(call["messages"], [{"role": "user", "content": "{}"}])

    def test_success_returns_parsed_dict_and_usage(self):
        client, fake = self.make(message(text_block('{"stance": "HOLD"}')))
        result = self.generate(client)
        self.assertEqual(result.data, {"stance": "HOLD"})
        self.assertEqual(result.provider, "anthropic")
        self.assertEqual(result.model, "claude-haiku-5-5")
        self.assertEqual(result.usage, {"input_tokens": 11, "output_tokens": 7})
        self.assertEqual(len(fake.calls), 1)

    def test_text_blocks_joined_and_thinking_ignored(self):
        client, _ = self.make(message(thinking_block("plan the answer"), text_block('{"stance": '),
                                      text_block('"BUY"}')))
        self.assertEqual(self.generate(client).data, {"stance": "BUY"})

    def test_fenced_json_is_parsed(self):
        client, _ = self.make(message(text_block('```json\n{"stance": "SELL"}\n```')))
        self.assertEqual(self.generate(client).data, {"stance": "SELL"})

    def test_invalid_then_valid_uses_second_attempt(self):
        client, fake = self.make(message(text_block("not json")), message(text_block('{"stance": "HOLD"}')))
        self.assertEqual(self.generate(client).data, {"stance": "HOLD"})
        self.assertEqual(len(fake.calls), 2)

    def test_invalid_twice_raises_invalid_output(self):
        client, fake = self.make(message(text_block("nope")), message(text_block("still nope")))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "invalid_output")
        self.assertEqual(len(fake.calls), 2)

    def test_max_tokens_stop_reason_is_truncated(self):
        client, _ = self.make(message(text_block('{"stance": '), stop_reason="max_tokens"))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "truncated")

    def test_refusal_stop_reason_is_provider_error(self):
        client, _ = self.make(message(stop_reason="refusal"))
        with self.assertRaises(LLMError) as ctx:
            self.generate(client)
        self.assertEqual(ctx.exception.status, "provider_error")

    def test_error_mapping_never_echoes_key(self):
        cases = [
            (api_error(anthropic.RateLimitError, 429), "rate_limited"),
            (api_error(anthropic.OverloadedError, 529, "overloaded_error"), "rate_limited"),
            (api_error(anthropic.PaymentRequiredError, 402, "billing_error"), "quota_exhausted"),
            (api_error(anthropic.AuthenticationError, 401), "auth_error"),
            (api_error(anthropic.PermissionDeniedError, 403), "auth_error"),
            (api_error(anthropic.BadRequestError, 400), "provider_error"),
            (anthropic.APIConnectionError(message="x", request=httpx2.Request("POST", "https://api.test")),
             "provider_error"),
        ]
        for error, status in cases:
            with self.subTest(error=type(error).__name__):
                client, _ = self.make(error)
                with self.assertRaises(LLMError) as ctx:
                    self.generate(client)
                self.assertEqual(ctx.exception.status, status)
                self.assertNotIn(API_KEY, str(ctx.exception))

    def test_missing_key_is_auth_error(self):
        with self.assertRaises(LLMError) as ctx:
            AnthropicClient("", "claude-haiku-5-5", client=FakeClient())
        self.assertEqual(ctx.exception.status, "auth_error")


class FallbackLLMTests(unittest.TestCase):
    ARGS = dict(role="analyst", system="s", user="{}", schema=SCHEMA, max_output_tokens=10)

    def test_rate_limited_primary_uses_fallback(self):
        primary = FakeLLM("anthropic", "claude-haiku-5-5", LLMError("rate_limited", "busy"))
        fallback = FakeLLM("litellm", "anthropic/claude-haiku-5-5", {"stance": "HOLD"})
        llm = FallbackLLM(primary, fallback)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            result = llm.generate_json(**self.ARGS)
        self.assertEqual(result.data, {"stance": "HOLD"})
        self.assertEqual(result.provider, "litellm")
        self.assertEqual(fallback.calls, 1)
        self.assertIn("Anthropic rate_limited; using LiteLLM fallback", stderr.getvalue())

    def test_quota_exhausted_primary_uses_fallback(self):
        primary = FakeLLM("anthropic", "claude-haiku-5-5", LLMError("quota_exhausted", "billing"))
        fallback = FakeLLM("litellm", "m", {"stance": "BUY"})
        with contextlib.redirect_stderr(io.StringIO()):
            result = FallbackLLM(primary, fallback).generate_json(**self.ARGS)
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertEqual(fallback.calls, 1)

    def test_other_primary_error_is_reraised_without_fallback(self):
        primary = FakeLLM("anthropic", "claude-haiku-5-5", LLMError("provider_error", "boom"))
        fallback = FakeLLM("litellm", "m", {})
        with self.assertRaises(LLMError) as ctx:
            FallbackLLM(primary, fallback).generate_json(**self.ARGS)
        self.assertEqual(ctx.exception.status, "provider_error")
        self.assertEqual(fallback.calls, 0)

    def test_both_failing_raises_fallback_error(self):
        primary = FakeLLM("anthropic", "claude-haiku-5-5", LLMError("rate_limited", "busy"))
        fallback = FakeLLM("litellm", "m", LLMError("auth_error", "bad key"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(LLMError) as ctx:
            FallbackLLM(primary, fallback).generate_json(**self.ARGS)
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_provider_and_model_come_from_primary(self):
        llm = FallbackLLM(FakeLLM("anthropic", "claude-haiku-5-5", {}), FakeLLM("litellm", "other", {}))
        self.assertEqual(llm.provider, "anthropic")
        self.assertEqual(llm.model, "claude-haiku-5-5")


class MakeLLMTests(unittest.TestCase):
    ANTHROPIC_CONFIG = {"provider": "anthropic", "model": "claude-haiku-5-5",
                        "fallback_provider": "litellm", "fallback_model": "anthropic/claude-haiku-5-5"}
    LITELLM_ENV = {"LITELLM_BASE_URL": "http://litellm.test", "LITELLM_API_KEY": "litellm-test-key"}

    def build(self, config, env):
        with unittest.mock.patch.object(settings, "model_config", return_value=config), \
                unittest.mock.patch.dict(os.environ, env, clear=True):
            return settings.make_llm()

    def test_anthropic_with_litellm_fallback_builds_fallback_wrapper(self):
        llm = self.build(self.ANTHROPIC_CONFIG, {"ANTHROPIC_API_KEY": API_KEY, **self.LITELLM_ENV})
        self.assertIsInstance(llm, FallbackLLM)
        self.assertEqual(llm.provider, "anthropic")
        self.assertIsInstance(llm.fallback, LiteLLMClient)
        self.assertEqual(llm.fallback.model, "anthropic/claude-haiku-5-5")

    def test_missing_anthropic_key_falls_back_to_litellm(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            llm = self.build(self.ANTHROPIC_CONFIG, self.LITELLM_ENV)
        self.assertIsInstance(llm, LiteLLMClient)
        self.assertIn("ANTHROPIC_API_KEY is not set; using LiteLLM", stderr.getvalue())

    def test_missing_anthropic_key_without_fallback_raises(self):
        config = {**self.ANTHROPIC_CONFIG, "fallback_provider": None}
        with self.assertRaises(LLMError) as ctx:
            self.build(config, {})
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_anthropic_without_litellm_env_returns_primary_alone(self):
        llm = self.build(self.ANTHROPIC_CONFIG, {"ANTHROPIC_API_KEY": API_KEY})
        self.assertIsInstance(llm, AnthropicClient)

    def test_fixture_provider_unchanged(self):
        config = {"provider": "fixture", "model": "fixture-scripted", "fallback_provider": None, "fallback_model": None}
        llm = self.build(config, {})
        self.assertIsInstance(llm, FixtureLLM)
        self.assertEqual(llm.provider, "fixture")


if __name__ == "__main__":
    unittest.main()
