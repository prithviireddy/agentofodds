"""LLM usage tests (FEAT-0008). Offline except TestUsageStoreDb, which needs AOO_TEST_DATABASE_URL.

Fake clients stand in for the Anthropic, OpenAI-format and embedding SDKs. No key is read or sent."""
import contextlib
import importlib.util
import io
import tempfile
import unittest
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import anthropic
import httpx
import httpx2
import openai
import psycopg
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.llm import usage
from backend.app.llm.anthropic_client import AnthropicClient
from backend.app.llm.embeddings import LiteLLMEmbedder
from backend.app.llm.fallback import FallbackLLM
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.litellm import LiteLLMClient
from backend.app.llm.port import LLMError
from backend.app.llm.usage import DEFAULT_SIZES, RunSizes, UsageEvent, cost_usd, estimate, load_prices
from backend.app.v2 import db, fixture_data, settings, universe
from backend.app.v2.api import create_app
from backend.app.v2.auth import AuthSettings
from backend.app.v2.graph import build_graph, initial_state
from backend.app.v2.service import RunService
from backend.app.v2.store import MemoryStore, PostgresStore, default_portfolio_id
from backend.app.v2.usage_store import ZONE, UsageStore, budget_period
from backend.tests.test_v2_api import FakeOAuth, sign_in

SCHEMA = {"type": "object", "properties": {"stance": {"type": "string"}}}
KEY = "sk-test-secret-value-987"
PRICES = load_prices()
AUTH = AuthSettings(public_url="http://localhost:8770", session_secret="test-secret", client_id="cid",
                    client_secret="csec", allowed_emails=frozenset())
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=ZONE)


class Seq:
    """Returns or raises the queued outcomes in order and keeps the call kwargs."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def anth(text=None, stop="end_turn", usage_=(11, 7), cache=None):
    """An Anthropic-style reply. cache=(read, write) adds cache counts; usage_=None means no usage data."""
    blocks = [] if text is None else [SimpleNamespace(type="text", text=text)]
    if usage_ is None:
        usage_obj = None
    else:
        usage_obj = SimpleNamespace(input_tokens=usage_[0], output_tokens=usage_[1])
        if cache is not None:
            usage_obj.cache_read_input_tokens, usage_obj.cache_creation_input_tokens = cache
    return SimpleNamespace(content=blocks, stop_reason=stop, usage=usage_obj)


def chat(content=None, finish="stop", prompt=11, completion=7, cached=0, refusal=None, has_usage=True):
    """An OpenAI-format chat reply. prompt_tokens includes the cached tokens, as the real format does."""
    message = SimpleNamespace(content=content, refusal=refusal)
    usage_obj = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion,
                                prompt_tokens_details=SimpleNamespace(cached_tokens=cached)) if has_usage else None
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish, message=message)], usage=usage_obj)


def embedding_reply(count, dims=3, prompt=5, has_usage=True):
    data = [SimpleNamespace(index=i, embedding=[0.1] * dims) for i in range(count)]
    usage_obj = SimpleNamespace(prompt_tokens=prompt, total_tokens=prompt) if has_usage else None
    return SimpleNamespace(data=data, usage=usage_obj)


def anthropic_client(*outcomes):
    return SimpleNamespace(messages=Seq(outcomes))


def openai_client(*chat_outcomes, embed_outcomes=()):
    return SimpleNamespace(chat=SimpleNamespace(completions=Seq(chat_outcomes)), embeddings=Seq(embed_outcomes))


def anthropic_status(cls, status, kind="api_error"):
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://api.test/v1/messages"))
    body = {"type": "error", "error": {"type": kind, "message": f"leaked {KEY}"}}
    return cls(f"leaked {KEY}", response=response, body=body)


def openai_status(cls, status):
    request = httpx.Request("POST", "http://litellm.test/v1/chat/completions")
    return cls(f"leaked {KEY}", response=httpx.Response(status, request=request), body=None)


class UsageTestCase(unittest.TestCase):
    def setUp(self):
        self.events = []
        usage.set_recorder(self.events.append)

    def tearDown(self):
        usage.set_recorder(None)


def anthropic_adapter(client):
    return AnthropicClient("key-not-used", "claude-haiku-5-5", client=client)


def litellm_adapter(client):
    return LiteLLMClient("http://litellm.test", "key-not-used", "anthropic/claude-haiku-5-5", client=client)


def call(adapter, role="analyst"):
    return adapter.generate_json(role=role, system="s", user="u", schema=SCHEMA, max_output_tokens=100)


class AnthropicRecordingTests(UsageTestCase):
    def test_valid_reply_is_recorded_as_ok_with_tokens(self):
        result = call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}'))))
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertEqual(len(self.events), 1)
        event = self.events[0]
        self.assertEqual((event.provider, event.model, event.purpose, event.status), ("anthropic", "claude-haiku-5-5", "analyst", "ok"))
        self.assertEqual((event.input_tokens, event.output_tokens), (11, 7))
        self.assertGreaterEqual(event.duration_ms, 0)

    def test_invalid_then_valid_gives_two_rows_with_separate_tokens(self):
        client = anthropic_client(anth("not json", usage_=(5, 3)), anth('{"stance": "HOLD"}', usage_=(6, 4)))
        result = call(anthropic_adapter(client))
        self.assertEqual(result.data, {"stance": "HOLD"})
        self.assertEqual([(e.status, e.input_tokens, e.output_tokens) for e in self.events],
                         [("invalid_output", 5, 3), ("ok", 6, 4)])

    def test_two_invalid_replies_raise_and_record_both(self):
        client = anthropic_client(anth("x", usage_=(5, 3)), anth("y", usage_=(5, 2)))
        with self.assertRaises(LLMError) as raised:
            call(anthropic_adapter(client))
        self.assertEqual(raised.exception.status, "invalid_output")
        self.assertEqual([e.status for e in self.events], ["invalid_output", "invalid_output"])
        self.assertEqual(sum(e.output_tokens for e in self.events), 5)

    def test_truncated_reply_is_recorded_with_its_tokens(self):
        with self.assertRaises(LLMError) as raised:
            call(anthropic_adapter(anthropic_client(anth(None, stop="max_tokens", usage_=(9, 100)))))
        self.assertEqual(raised.exception.status, "truncated")
        self.assertEqual([(e.status, e.output_tokens) for e in self.events], [("truncated", 100)])

    def test_refusal_is_recorded_as_refused_with_its_tokens(self):
        with self.assertRaises(LLMError) as raised:
            call(anthropic_adapter(anthropic_client(anth(None, stop="refusal", usage_=(9, 1)))))
        self.assertEqual(raised.exception.status, "provider_error")
        self.assertEqual([(e.status, e.input_tokens) for e in self.events], [("refused", 9)])

    def test_connection_error_and_timeout_are_uncertain_with_zero_tokens(self):
        request = httpx2.Request("POST", "https://api.test/v1/messages")
        for exc in (anthropic.APIConnectionError(request=request), anthropic.APITimeoutError(request=request)):
            self.events.clear()
            with self.assertRaises(LLMError):
                call(anthropic_adapter(anthropic_client(exc)))
            self.assertEqual([(e.status, e.input_tokens, e.output_tokens) for e in self.events], [("uncertain", 0, 0)])

    def test_status_error_is_recorded_as_error_with_zero_tokens(self):
        exc = anthropic_status(anthropic.RateLimitError, 429, "rate_limit_error")
        with self.assertRaises(LLMError) as raised:
            call(anthropic_adapter(anthropic_client(exc)))
        self.assertEqual(raised.exception.status, "rate_limited")
        self.assertEqual([(e.status, e.input_tokens, e.output_tokens, e.cost_usd if hasattr(e, "cost_usd") else None)
                          for e in self.events], [("error", 0, 0, None)])

    def test_no_usage_data_is_recorded_as_uncertain_and_reply_still_returns(self):
        result = call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}', usage_=None))))
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertEqual([(e.status, e.input_tokens) for e in self.events], [("uncertain", 0)])

    def test_cache_counts_are_stored_and_missing_ones_are_zero(self):
        call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}', cache=(1000, 50)))))
        call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}', cache=(None, None)))))
        self.assertEqual([(e.cache_read_tokens, e.cache_write_tokens) for e in self.events], [(1000, 50), (0, 0)])

    def test_error_text_and_key_are_not_in_the_event(self):
        exc = anthropic_status(anthropic.AuthenticationError, 401, "authentication_error")
        with self.assertRaises(LLMError):
            call(anthropic_adapter(anthropic_client(exc)))
        self.assertNotIn(KEY, repr(self.events))


class LiteLLMRecordingTests(UsageTestCase):
    def test_valid_reply_splits_cached_tokens_out_of_input(self):
        result = call(litellm_adapter(openai_client(chat('{"stance": "BUY"}', prompt=1000, completion=20, cached=300))),
                      role="critic")
        self.assertEqual(result.data, {"stance": "BUY"})
        event = self.events[0]
        self.assertEqual((event.provider, event.model, event.purpose, event.status), ("litellm", "anthropic/claude-haiku-5-5", "critic", "ok"))
        self.assertEqual((event.input_tokens, event.output_tokens, event.cache_read_tokens), (700, 20, 300))

    def test_truncated_reply_is_recorded(self):
        with self.assertRaises(LLMError) as raised:
            call(litellm_adapter(openai_client(chat(None, finish="length", prompt=10, completion=50))))
        self.assertEqual(raised.exception.status, "truncated")
        self.assertEqual([(e.status, e.output_tokens) for e in self.events], [("truncated", 50)])

    def test_invalid_then_valid_gives_two_rows(self):
        client = openai_client(chat("nope", prompt=4, completion=2), chat('{"stance": "SELL"}', prompt=5, completion=3))
        self.assertEqual(call(litellm_adapter(client)).data, {"stance": "SELL"})
        self.assertEqual([(e.status, e.input_tokens, e.output_tokens) for e in self.events],
                         [("invalid_output", 4, 2), ("ok", 5, 3)])

    def test_refusal_is_recorded_as_refused_on_each_attempt(self):
        client = openai_client(chat(None, refusal="No."), chat(None, refusal="No."))
        with self.assertRaises(LLMError) as raised:
            call(litellm_adapter(client))
        self.assertEqual(raised.exception.status, "invalid_output")
        self.assertEqual([e.status for e in self.events], ["refused", "refused"])

    def test_connection_and_timeout_errors_are_uncertain(self):
        request = httpx.Request("POST", "http://litellm.test/v1/chat/completions")
        for exc in (openai.APIConnectionError(request=request), openai.APITimeoutError(request=request)):
            self.events.clear()
            with self.assertRaises(LLMError):
                call(litellm_adapter(openai_client(exc)))
            self.assertEqual([(e.status, e.input_tokens, e.output_tokens) for e in self.events], [("uncertain", 0, 0)])

    def test_rate_limit_is_recorded_as_error_with_zero_tokens(self):
        with self.assertRaises(LLMError) as raised:
            call(litellm_adapter(openai_client(openai_status(openai.RateLimitError, 429))))
        self.assertEqual(raised.exception.status, "rate_limited")
        self.assertEqual([(e.status, e.input_tokens, e.output_tokens) for e in self.events], [("error", 0, 0)])
        self.assertNotIn(KEY, repr(self.events))

    def test_no_usage_is_uncertain(self):
        result = call(litellm_adapter(openai_client(chat('{"stance": "BUY"}', has_usage=False))))
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertEqual([e.status for e in self.events], ["uncertain"])


class EmbeddingRecordingTests(UsageTestCase):
    def embedder(self, client):
        return LiteLLMEmbedder("http://litellm.test", "key-not-used", "openai/text-embedding-3-small", 3, client=client)

    def test_one_batch_is_one_embedding_row_with_zero_output(self):
        vectors = self.embedder(openai_client(embed_outcomes=[embedding_reply(2, prompt=42)])).embed(["a", "b"])
        self.assertEqual(len(vectors), 2)
        event = self.events[0]
        self.assertEqual((event.purpose, event.status, event.input_tokens, event.output_tokens), ("embedding", "ok", 42, 0))

    def test_large_input_is_one_row_per_batch(self):
        texts = [f"t{i}" for i in range(65)]
        client = openai_client(embed_outcomes=[embedding_reply(64, prompt=10), embedding_reply(1, prompt=3)])
        self.embedder(client).embed(texts)
        self.assertEqual([e.input_tokens for e in self.events], [10, 3])

    def test_connection_error_is_uncertain(self):
        request = httpx.Request("POST", "http://litellm.test/v1/embeddings")
        with self.assertRaises(LLMError):
            self.embedder(openai_client(embed_outcomes=[openai.APIConnectionError(request=request)])).embed(["a"])
        self.assertEqual([(e.status, e.input_tokens) for e in self.events], [("uncertain", 0)])

    def test_wrong_dimension_is_invalid_output_and_still_recorded(self):
        with self.assertRaises(LLMError) as raised:
            self.embedder(openai_client(embed_outcomes=[embedding_reply(1, dims=2, prompt=7)])).embed(["a"])
        self.assertEqual(raised.exception.status, "invalid_output")
        self.assertEqual([(e.status, e.input_tokens) for e in self.events], [("invalid_output", 7)])


class FallbackRecordingTests(UsageTestCase):
    def test_fallback_gives_an_anthropic_error_row_and_a_litellm_ok_row(self):
        primary = anthropic_adapter(anthropic_client(anthropic_status(anthropic.RateLimitError, 429, "rate_limit_error")))
        fallback = litellm_adapter(openai_client(chat('{"stance": "BUY"}', prompt=8, completion=4)))
        with contextlib.redirect_stderr(io.StringIO()):
            result = FallbackLLM(primary, fallback).generate_json(role="analyst", system="s", user="u", schema=SCHEMA, max_output_tokens=10)
        self.assertEqual(result.provider, "litellm")
        self.assertEqual([(e.provider, e.status, e.input_tokens) for e in self.events],
                         [("anthropic", "error", 0), ("litellm", "ok", 8)])


class RecorderFailureTests(UsageTestCase):
    def test_recorder_failure_prints_one_line_and_does_not_fail_the_call(self):
        def broken(event):
            raise ValueError("database is down")

        usage.set_recorder(broken)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            result = call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}'))))
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertEqual(stderr.getvalue(), "LLM usage was not recorded (ValueError)\n")

    def test_unreachable_database_does_not_fail_generate_json(self):
        store = UsageStore("postgresql://nobody@127.0.0.1:1/none", PRICES)
        usage.set_recorder(store.record)
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            result = call(anthropic_adapter(anthropic_client(anth('{"stance": "BUY"}'))))
        self.assertEqual(result.data, {"stance": "BUY"})
        self.assertTrue(stderr.getvalue().startswith("LLM usage was not recorded ("))

    def test_fixture_provider_records_nothing(self):
        FixtureLLM(lambda role, system, user: {"stance": "HOLD"}).generate_json(
            role="analyst", system="s", user="u", schema=SCHEMA, max_output_tokens=10)
        self.assertEqual(self.events, [])


class ContextAndEventTests(UsageTestCase):
    def test_nested_context_keeps_outer_values_that_are_not_overridden(self):
        with usage.usage_context(run_id="run-1", symbol="AAPL"):
            with usage.usage_context(symbol="MSFT"):
                usage.record(UsageEvent("p", "m", "analyst", "ok"))
            usage.record(UsageEvent("p", "m", "analyst", "ok"))
        usage.record(UsageEvent("p", "m", "analyst", "ok"))
        self.assertEqual([(e.run_id, e.symbol) for e in self.events],
                         [("run-1", "MSFT"), ("run-1", "AAPL"), (None, None)])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            UsageEvent("p", "m", "analyst", "maybe")

    def test_no_recorder_does_nothing(self):
        usage.set_recorder(None)
        usage.record(UsageEvent("p", "m", "analyst", "ok"))
        self.assertEqual(self.events, [])


class CostTests(unittest.TestCase):
    def cost(self, model, status="ok", inp=0, out=0, cache_read=0, cache_write=0, provider="anthropic"):
        return cost_usd(UsageEvent(provider, model, "analyst", status, inp, out, cache_read, cache_write), PRICES)

    def test_one_million_tokens_at_list_price(self):
        # 1,000,000 input tokens is above 100,000, so the long-prompt input rate applies to the whole call.
        self.assertEqual(self.cost("claude-haiku-5-5", inp=1_000_000), Decimal("0.50"))
        self.assertEqual(self.cost("claude-haiku-5-5", out=1_000_000), Decimal("0.50"))
        self.assertEqual(self.cost("claude-haiku-5-5", inp=100_000, out=1_000_000), Decimal("0.51"))

    def test_long_prompt_boundary_at_100000_and_100001_input_tokens(self):
        self.assertEqual(self.cost("claude-haiku-5-5", inp=100_000), Decimal("0.01"))
        self.assertEqual(self.cost("claude-haiku-5-5", inp=100_001), Decimal("0.0500005"))
        self.assertEqual(self.cost("claude-haiku-5-5", inp=100_000, out=1000), Decimal("0.0105"))
        self.assertEqual(self.cost("claude-haiku-5-5", inp=100_001, out=1000), Decimal("0.0525005"))

    def test_provider_prefix_is_stripped_for_lookup(self):
        self.assertEqual(self.cost("anthropic/claude-haiku-5-5", inp=100_000, provider="litellm"), Decimal("0.01"))

    def test_embedding_model_costs_input_only(self):
        self.assertEqual(self.cost("openai/text-embedding-3-small", inp=1_000_000, provider="litellm"), Decimal("0.02"))
        self.assertEqual(self.cost("text-embedding-3-small", inp=1_000_000), Decimal("0.02"))

    def test_unknown_model_has_no_cost(self):
        self.assertIsNone(self.cost("mystery-model", inp=1000))

    def test_cache_tokens_without_a_cache_rate_have_no_cost(self):
        self.assertIsNone(self.cost("claude-haiku-5-5", inp=10, cache_read=5))
        self.assertIsNone(self.cost("claude-haiku-5-5", inp=10, cache_write=5))

    def test_uncertain_has_no_cost_and_error_costs_zero(self):
        self.assertIsNone(self.cost("claude-haiku-5-5", status="uncertain", inp=1000))
        self.assertEqual(self.cost("claude-haiku-5-5", status="error"), Decimal(0))
        self.assertEqual(self.cost("mystery-model", status="error"), Decimal(0))

    def test_failed_reply_with_tokens_is_costed(self):
        self.assertEqual(self.cost("claude-haiku-5-5", status="invalid_output", inp=100_000, out=20), Decimal("0.01001"))

    def test_price_file_refuses_float_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "prices.toml"
            path.write_text('[models."m"]\ninput = 0.1\noutput = "0"\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_prices(path)


class EstimateTests(unittest.TestCase):
    """Hand-computed: default sizes, analyst 8500/2500, rationale 600/250 and critic 9500/150 (+1500) per company."""

    def test_two_companies_on_haiku(self):
        result = estimate(2, DEFAULT_SIZES, PRICES, "claude-haiku-5-5")
        self.assertEqual((result["calls"], result["expected"], result["upper"]),
                         (4, Decimal("0.00737"), Decimal("0.014536")))

    def test_twenty_companies_on_haiku_with_critic_above_the_tier(self):
        # critic input 190000 is above 100000, so the critic call uses 0.50 in and 2.50 out per million
        result = estimate(20, DEFAULT_SIZES, PRICES, "claude-haiku-5-5")
        self.assertEqual((result["calls"], result["expected"], result["upper"]),
                         (22, Decimal("0.15195"), Decimal("0.3036")))

    def test_twenty_companies_on_sonnet_has_no_tier(self):
        # analyst 0.042 each, rationale 0.074, critic 0.425 (190000 in at 2.00, 4500 out at 10.00)
        result = estimate(20, DEFAULT_SIZES, PRICES, "claude-sonnet-5-5")
        self.assertEqual((result["expected"], result["upper"]), (Decimal("1.339"), Decimal("2.162")))

    def test_critic_at_exactly_100000_and_100001_input_tokens(self):
        sizes = RunSizes(Decimal(0), Decimal(0), Decimal(0), Decimal(0), Decimal(100000), Decimal(0), Decimal(0))
        at = estimate(1, sizes, PRICES, "claude-haiku-5-5")
        self.assertEqual((at["expected"], at["upper"]), (Decimal("0.01"), Decimal("0.023")))
        sizes = RunSizes(Decimal(0), Decimal(0), Decimal(0), Decimal(0), Decimal(100001), Decimal(0), Decimal(0))
        above = estimate(1, sizes, PRICES, "claude-haiku-5-5")
        self.assertEqual((above["expected"], above["upper"]), (Decimal("0.0500005"), Decimal("0.11500115")))

    def test_unknown_model_has_no_estimate(self):
        result = estimate(2, DEFAULT_SIZES, PRICES, "mystery-model")
        self.assertEqual((result["calls"], result["expected"], result["upper"]), (4, None, None))


class BudgetPeriodTests(unittest.TestCase):
    def test_reset_day_one_in_december(self):
        self.assertEqual(budget_period(date(2026, 12, 13), 1), (date(2026, 12, 1), date(2027, 1, 1)))

    def test_reset_day_fifteen_before_and_after_the_fifteenth(self):
        self.assertEqual(budget_period(date(2026, 12, 14), 15), (date(2026, 11, 15), date(2026, 12, 15)))
        self.assertEqual(budget_period(date(2026, 12, 15), 15), (date(2026, 12, 15), date(2027, 1, 15)))

    def test_rollover_from_december_into_january(self):
        self.assertEqual(budget_period(date(2027, 1, 10), 15), (date(2026, 12, 15), date(2027, 1, 15)))
        self.assertEqual(budget_period(date(2027, 1, 1), 1), (date(2027, 1, 1), date(2027, 2, 1)))

    def test_reset_day_outside_one_to_twenty_eight_is_refused(self):
        with self.assertRaises(ValueError):
            budget_period(date(2026, 12, 13), 29)

    def test_settings_refuse_a_bad_reset_day(self):
        with mock.patch.object(settings, "_read_config", return_value={"anthropic_budget_reset_day": 29}):
            with self.assertRaises(ValueError):
                settings.anthropic_budget_reset_day()


class FakeUsage:
    def __init__(self):
        self.calls = []

    def summary(self, range_name, user_id):
        self.calls.append((range_name, user_id))
        return {"range": range_name, "totals": {"calls": 0}}

    def estimate(self, companies):
        return {"companies": companies, "calls": companies + 2, "expected_usd": "0.0074", "upper_usd": "0.0145",
                "basis": "defaults", "runs_used": 0}

    def run_cost(self, run_id, user_id):
        if run_id == "run-missing":
            return None
        return {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                "cache_write_tokens": 0, "cost_usd": "0.00000000", "unknown_cost_calls": 0}


class UsageApiTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        service = RunService(build_graph(FixtureLLM(fixture_data.default_responder), self.store, InMemorySaver()), self.store,
                             background=False)
        self.fake_oauth = FakeOAuth()
        self.usage = FakeUsage()
        self.app = create_app(service, AUTH, self.fake_oauth, usage=self.usage)
        self.client = TestClient(self.app, base_url=AUTH.public_url)

    def test_requires_sign_in(self):
        self.assertEqual(self.client.get("/api/v2/usage").status_code, 401)

    def test_unknown_range_is_422(self):
        sign_in(self.client, self.fake_oauth)
        response = self.client.get("/api/v2/usage?range=2y")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["status"], "invalid_range")

    def test_missing_usage_store_is_503(self):
        app = create_app(RunService(None, MemoryStore()), AUTH, self.fake_oauth)
        client = TestClient(app, base_url=AUTH.public_url)
        sign_in(client, self.fake_oauth)
        response = client.get("/api/v2/usage")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["status"], "usage_unavailable")

    def test_signed_in_request_returns_summary_with_default_range(self):
        sign_in(self.client, self.fake_oauth)
        response = self.client.get("/api/v2/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["range"], "30d")
        self.assertEqual(self.usage.calls[0][0], "30d")
        self.assertTrue(self.usage.calls[0][1].startswith("user-"))

    def test_estimate_requires_sign_in_and_a_company_count_from_two_to_the_universe(self):
        self.assertEqual(self.client.get("/api/v2/estimate?companies=5").status_code, 401)
        sign_in(self.client, self.fake_oauth)
        for bad in ("", "1", "x", str(len(universe.SYMBOLS) + 1)):
            response = self.client.get(f"/api/v2/estimate?companies={bad}")
            self.assertEqual(response.status_code, 422, bad)
            self.assertEqual(response.json()["error"]["status"], "invalid_companies")
        response = self.client.get("/api/v2/estimate?companies=5")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["calls"], 7)

    def test_estimate_without_usage_store_is_503(self):
        app = create_app(RunService(None, MemoryStore()), AUTH, self.fake_oauth)
        client = TestClient(app, base_url=AUTH.public_url)
        sign_in(client, self.fake_oauth)
        self.assertEqual(client.get("/api/v2/estimate?companies=5").status_code, 503)
        self.assertEqual(client.get("/api/v2/usage/runs/run-x").status_code, 503)

    def test_run_usage_requires_sign_in_and_is_404_for_unknown_or_foreign_runs(self):
        self.assertEqual(self.client.get("/api/v2/usage/runs/run-x").status_code, 401)
        sign_in(self.client, self.fake_oauth)
        response = self.client.get("/api/v2/usage/runs/run-missing")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["status"], "run_not_found")
        response = self.client.get("/api/v2/usage/runs/run-own")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cost_usd"], "0.00000000")

    def test_each_valid_range_is_passed_through(self):
        sign_in(self.client, self.fake_oauth)
        for name in ("today", "7d", "30d", "all"):
            self.assertEqual(self.client.get(f"/api/v2/usage?range={name}").status_code, 200)
        self.assertEqual([call[0] for call in self.usage.calls], ["today", "7d", "30d", "all"])


class GraphUsageTests(UsageTestCase):
    def test_analyst_rationale_and_critic_rows_carry_run_and_symbol(self):
        inner = FixtureLLM(fixture_data.default_responder)

        class RecordingLLM:
            provider = "fake"
            model = "fake-model"

            def generate_json(self, **kwargs):
                result = inner.generate_json(**kwargs)
                usage.record(UsageEvent("fake", "fake-model", kwargs["role"], "ok", input_tokens=1))
                return result

        store = MemoryStore()
        graph = build_graph(RecordingLLM(), store, InMemorySaver())
        run_id = "run-usage-" + uuid.uuid4().hex
        store.create_run(run_id, "moderate", "user-a", default_portfolio_id("user-a"))
        graph.invoke(initial_state(run_id, "moderate"), {"configurable": {"thread_id": run_id}})
        analyst = [e for e in self.events if e.purpose == "analyst"]
        self.assertTrue(analyst)
        self.assertTrue(all(e.run_id == run_id and e.symbol for e in analyst))
        self.assertEqual(len({e.symbol for e in analyst}), len(analyst))
        for event in self.events:
            if event.purpose in ("rationale", "critic"):
                self.assertEqual((event.run_id, event.symbol), (run_id, None))


MIGRATION_0005 = Path(__file__).resolve().parents[1] / "app" / "v2" / "migrations" / "versions" / "0005_llm_calls.py"


def create_usage_schema(url):
    """The users and runs tables (0001 and 0003 DDL), then migration 0005 applied through alembic's operations.

    The full chain needs the pgvector extension, which the scratch test server may lack, so only these tables are built."""
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, "
                     "query_vectors, source_snapshots, alembic_version")
        conn.execute("""CREATE TABLE users (user_id text PRIMARY KEY, google_sub text NOT NULL UNIQUE,
            email text NOT NULL, name text NULL, created_at timestamptz NOT NULL DEFAULT now(),
            last_login_at timestamptz NOT NULL DEFAULT now())""")
        conn.execute("""CREATE TABLE portfolios (portfolio_id text PRIMARY KEY,
            user_id text NOT NULL REFERENCES users(user_id), name text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), archived_at timestamptz NULL)""")
        conn.execute("""CREATE TABLE runs (run_id text PRIMARY KEY, profile text NOT NULL, status text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
            user_id text NULL REFERENCES users(user_id),
            portfolio_id text NULL REFERENCES portfolios(portfolio_id))""")
    spec = importlib.util.spec_from_file_location("migration_0005", MIGRATION_0005)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))
    try:
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
    finally:
        engine.dispose()


class TestUsageStoreDb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings.load_env()
        cls.url = settings.database_url(test=True)
        if not cls.url:
            raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
        create_usage_schema(cls.url)

    def setUp(self):
        with psycopg.connect(self.url, autocommit=True) as conn:
            conn.execute("TRUNCATE llm_calls")
        self.store = UsageStore(self.url, PRICES, budget_usd=Decimal("200"), reset_day=1)
        pg = PostgresStore(self.url)
        self.owner = pg.upsert_user("sub-usage-owner", "owner@example.com", "Owner")
        self.other = pg.upsert_user("sub-usage-other", "other@example.com", "Other")
        self.run = "run-" + uuid.uuid4().hex
        pg.ensure_default_portfolio(self.owner)
        pg.create_run(self.run, "moderate", self.owner, default_portfolio_id(self.owner))

    def add(self, when, **fields):
        values = dict(provider="anthropic", model="claude-haiku-5-5", purpose="analyst", status="ok",
                      input_tokens=1_000_000, output_tokens=0)
        values.update(fields)
        self.store.record(UsageEvent(**values))
        with psycopg.connect(self.url, autocommit=True) as conn:
            conn.execute("UPDATE llm_calls SET created_at = %s WHERE call_id = (SELECT max(call_id) FROM llm_calls)",
                         (when,))

    def summary(self, range_name, user=None, now=NOW):
        return self.store.summary(range_name, user or self.owner, now=now)

    def test_table_has_no_prompt_reply_or_key_column(self):
        with psycopg.connect(self.url) as conn:
            columns = {row[0] for row in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'llm_calls'")}
        self.assertEqual(columns, {"call_id", "created_at", "provider", "model", "purpose", "run_id", "symbol",
                                   "status", "input_tokens", "output_tokens", "cache_read_tokens",
                                   "cache_write_tokens", "cost_usd", "duration_ms"})

    def test_india_midnight_boundary_decides_today(self):
        self.add(datetime(2026, 12, 12, 23, 59, tzinfo=ZONE))
        self.add(datetime(2026, 12, 13, 0, 10, tzinfo=ZONE))
        self.add(datetime(2026, 12, 12, 18, 40, tzinfo=timezone.utc))  # 2026-12-13 00:10 in India
        self.assertEqual(self.summary("today")["totals"]["calls"], 2)
        self.assertEqual(self.summary("7d")["totals"]["calls"], 3)

    def test_seven_and_thirty_day_windows_have_zero_rows(self):
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE))
        seven = self.summary("7d")
        self.assertEqual(len(seven["by_day"]), 7)
        self.assertEqual(seven["by_day"][0]["day"], "2026-12-07")
        self.assertEqual(seven["by_day"][-1], {"day": "2026-12-13", "calls": 1, "input_tokens": 1_000_000,
                                               "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
                                               "cost_usd": "0.50000000", "unknown_cost_calls": 0})
        self.assertEqual(seven["by_day"][0]["calls"], 0)
        self.assertEqual(len(self.summary("30d")["by_day"]), 30)
        self.assertEqual(self.summary("all")["by_day"][0]["day"], "2026-12-13")

    def test_budget_counts_only_anthropic_in_the_current_period(self):
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE))
        self.add(datetime(2026, 12, 13, 9, 1, tzinfo=ZONE), provider="litellm", model="anthropic/claude-haiku-5-5")
        budget = self.summary("30d")["budget"]
        self.assertEqual(budget["spent_usd"], "0.50000000")
        self.assertEqual(budget["left_usd"], "199.50000000")
        self.assertEqual(budget["limit_usd"], "200.00")
        self.assertEqual((budget["period_start"], budget["resets_on"]), ("2026-12-01", "2027-01-01"))

    def test_previous_period_is_excluded_from_budget_but_kept_in_all(self):
        self.add(datetime(2026, 11, 30, 12, 0, tzinfo=ZONE))
        summary = self.summary("all")
        self.assertEqual(summary["budget"]["spent_usd"], "0.00000000")
        self.assertEqual(summary["totals"]["calls"], 1)
        self.assertEqual(summary["totals"]["cost_usd"], "0.50000000")

    def test_unknown_cost_is_counted_and_not_summed_as_zero(self):
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), model="mystery-model", input_tokens=500)
        self.add(datetime(2026, 12, 13, 9, 1, tzinfo=ZONE))
        summary = self.summary("today")
        self.assertEqual(summary["totals"]["cost_usd"], "0.50000000")
        self.assertEqual(summary["totals"]["unknown_cost_calls"], 1)
        self.assertEqual(summary["budget"]["unknown_cost_calls"], 1)
        unknown = [row for row in summary["recent"] if row["model"] == "mystery-model"][0]
        self.assertIsNone(unknown["cost_usd"])

    def test_mine_flag_follows_the_run_owner(self):
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), run_id=self.run, symbol="AAPL", purpose="analyst")
        mine = self.summary("today", user=self.owner)["by_run"][0]
        theirs = self.summary("today", user=self.other)["by_run"][0]
        self.assertEqual((mine["run_id"], mine["mine"]), (self.run, True))
        self.assertFalse(theirs["mine"])
        self.assertTrue(self.summary("today", user=self.owner)["recent"][0]["mine"])

    def test_by_run_is_capped_at_twenty_and_recent_at_fifty(self):
        for index in range(21):
            self.add(datetime(2026, 12, 13, 9, index % 60, tzinfo=ZONE), run_id=f"run-cap-{index}")
        for index in range(55):
            self.add(datetime(2026, 12, 13, 8, index % 60, tzinfo=ZONE))
        summary = self.summary("today")
        self.assertEqual(len(summary["by_run"]), 20)
        self.assertEqual(len(summary["recent"]), 50)

    def test_models_are_ordered_by_cost_then_calls(self):
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), purpose="critic")
        self.add(datetime(2026, 12, 13, 9, 1, tzinfo=ZONE), provider="litellm", model="openai/text-embedding-3-small",
                 purpose="embedding", input_tokens=1_000_000)
        models = [row["model"] for row in self.summary("today")["by_model"]]
        self.assertEqual(models, ["claude-haiku-5-5", "openai/text-embedding-3-small"])

    def test_defaults_are_used_when_no_run_is_complete(self):
        result = self.store.estimate(2, {"provider": "anthropic", "model": "claude-haiku-5-5"})
        self.assertEqual((result["expected_usd"], result["upper_usd"], result["basis"], result["runs_used"]),
                         ("0.0074", "0.0145", "defaults", 0))

    def test_fixture_provider_estimates_zero_and_unknown_model_is_null(self):
        fixture = self.store.estimate(2, {"provider": "fixture", "model": "claude-haiku-5-5"})
        self.assertEqual((fixture["expected_usd"], fixture["upper_usd"], fixture["calls"]), ("0", "0", 4))
        unknown = self.store.estimate(2, {"provider": "anthropic", "model": "mystery-model"})
        self.assertEqual((unknown["expected_usd"], unknown["upper_usd"]), (None, None))

    def test_recorded_basis_uses_newest_five_complete_runs_only(self):
        model = "claude-haiku-5-5"
        # Six complete runs of two companies. The oldest has different sizes, so it must not count.
        for index in range(6):
            run = f"run-est-{index}"
            when = datetime(2026, 12, 1 + index, 9, 0, tzinfo=ZONE)
            analyst_in = 5000 if index == 0 else 1000
            self.add(when, run_id=run, purpose="analyst", symbol="AAPL", input_tokens=analyst_in, output_tokens=100,
                     model=model)
            self.add(when, run_id=run, purpose="analyst", symbol="MSFT", input_tokens=analyst_in, output_tokens=100,
                     model=model)
            self.add(when, run_id=run, purpose="rationale", input_tokens=400, output_tokens=200, model=model)
            self.add(when, run_id=run, purpose="critic", input_tokens=800, output_tokens=60, model=model)
        # A newer partial run (no critic) with huge analyst tokens is ignored.
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), run_id="run-est-partial", purpose="analyst",
                 symbol="AAPL", input_tokens=99_999, output_tokens=1, model=model)
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), run_id="run-est-partial", purpose="rationale",
                 input_tokens=1, output_tokens=1, model=model)
        sizes, runs_used = self.store._recorded_sizes("anthropic", model)
        self.assertEqual(runs_used, 5)
        self.assertEqual(sizes, RunSizes(Decimal(1000), Decimal(100), Decimal(200), Decimal(100),
                                         Decimal(400), Decimal(30), Decimal(0)))
        result = self.store.estimate(2, {"provider": "anthropic", "model": model})
        self.assertEqual((result["basis"], result["runs_used"]), ("recorded runs", 5))
        self.assertEqual((result["expected_usd"], result["upper_usd"]), ("0.0006", "0.0011"))

    def test_run_cost_is_zero_for_a_run_without_calls_and_none_for_others(self):
        self.assertEqual(self.store.run_cost(self.run, self.owner)["calls"], 0)
        self.assertEqual(self.store.run_cost(self.run, self.owner)["cost_usd"], "0.00000000")
        self.add(datetime(2026, 12, 13, 9, 0, tzinfo=ZONE), run_id=self.run, input_tokens=1_000_000)
        totals = self.store.run_cost(self.run, self.owner)
        self.assertEqual((totals["calls"], totals["cost_usd"]), (1, "0.50000000"))
        self.assertIsNone(self.store.run_cost(self.run, self.other))

    def test_unknown_range_is_refused_by_the_store(self):
        with self.assertRaises(ValueError):
            self.store.summary("2y", self.owner)


if __name__ == "__main__":
    unittest.main()
