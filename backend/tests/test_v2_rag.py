"""Tests for embeddings, source snapshots and passage search. Database tests use only AOO_TEST_DATABASE_URL."""
import unittest
import uuid
from types import SimpleNamespace

import httpx
import openai
import psycopg

from backend.app.llm.embeddings import FakeEmbedder, LiteLLMEmbedder, index_key
from backend.app.llm.port import LLMError
from backend.app.v2 import db, settings
from backend.app.v2.passages import IndexMismatch, PassageStore, chunk_words
from backend.app.v2.snapshots import SnapshotStore

URL = None
API_KEY = "sk-test-secret-key-123"
BASE_URL = "http://litellm.test"


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, query_vectors, source_snapshots, alembic_version")
    db.upgrade(URL)
    db.upgrade(URL)


def passage(passage_id, symbol, filed, embedding, text="filler text"):
    return {"passage_id": passage_id, "symbol": symbol, "filing_id": "0000-25-000001", "section": "item1",
            "filed": filed, "source_url": "https://www.sec.gov/Archives/edgar/data/1/0000/x.htm",
            "text": text, "embedding": embedding}


class MigrationTests(unittest.TestCase):
    def test_revision_is_0007_after_repeated_upgrade(self):
        self.assertEqual(db.current_revision(URL), "0007")

    def test_tables_and_vector_extension_exist(self):
        with psycopg.connect(URL) as conn:
            tables = {row[0] for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'").fetchall()}
            ext = conn.execute("SELECT count(*) FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        self.assertTrue({"source_snapshots", "passages", "query_vectors"} <= tables)
        self.assertEqual(ext, 1)


class SnapshotStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = SnapshotStore(URL)
        self.symbol = "T" + uuid.uuid4().hex[:8]

    def test_same_payload_twice_stores_one_row(self):
        payload = b"<html>same</html>" + uuid.uuid4().bytes
        first = self.store.save("sec", self.symbol, "10k", {"accession": "a"}, payload, "1.0")
        second = self.store.save("sec", self.symbol, "10k", {"accession": "a"}, payload, "1.0")
        self.assertEqual(first, second)
        self.assertEqual(self.store.counts()[self.symbol], {"sec:10k": 1})

    def test_latest_returns_newest_payload_with_metadata(self):
        self.store.save("yahoo", self.symbol, "history", {"n": 1}, b"old" + uuid.uuid4().bytes, "0.9")
        new_payload = b"new" + uuid.uuid4().bytes
        self.store.save("yahoo", self.symbol, "history", {"n": 2}, new_payload, "0.9")
        latest = self.store.latest("yahoo", self.symbol, "history")
        self.assertEqual(latest["payload"], new_payload)
        self.assertEqual(latest["params"], {"n": 2})
        self.assertEqual(latest["library_version"], "0.9")
        self.assertEqual(len(latest["sha256"]), 64)
        self.assertIsNone(self.store.latest("sec", self.symbol, "missing"))


class PassageStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = PassageStore(URL)
        self.symbol = "S" + uuid.uuid4().hex[:8]
        self.index = index_key(FakeEmbedder().identity, "words-180-30-v1", "test-" + uuid.uuid4().hex)

    def test_search_returns_closest_passage_first(self):
        embedder = FakeEmbedder()
        texts = ["cloud revenue growth from azure", "retail stores and grocery shelves", "chip supply risk"]
        vectors = embedder.embed(texts)
        self.store.add(self.index, [passage(f"p{i}", self.symbol, "2025-07-30", v, t)
                                    for i, (v, t) in enumerate(zip(vectors, texts))])
        hits = self.store.search(self.index, self.symbol, "2025-12-31", embedder.embed(["azure cloud revenue"])[0], k=3)
        self.assertEqual(hits[0]["text"], texts[0])
        self.assertLessEqual(hits[0]["distance"], hits[1]["distance"])
        self.assertEqual(hits[0]["filed"], "2025-07-30")

    def test_search_filters_by_symbol_and_cutoff(self):
        embedder = FakeEmbedder()
        same = embedder.embed(["revenue growth"])[0]
        other_symbol = "X" + uuid.uuid4().hex[:8]
        self.store.add(self.index, [
            passage("inside", self.symbol, "2025-07-30", same),
            passage("after", self.symbol, "2026-07-30", same),
            passage("other", other_symbol, "2025-07-30", same),
        ])
        hits = self.store.search(self.index, self.symbol, "2025-12-31", same, k=5)
        self.assertEqual([h["passage_id"] for h in hits], ["inside"])

    def test_search_with_filing_id_keeps_only_that_filing(self):
        same = FakeEmbedder().embed(["revenue growth"])[0]
        old = passage("old-filing", self.symbol, "2024-07-30", same)
        old["filing_id"] = "0000-24-000001"
        latest = passage("latest-filing", self.symbol, "2025-07-30", same)
        latest["filing_id"] = "0000-25-000001"
        self.store.add(self.index, [old, latest])
        filtered = self.store.search(self.index, self.symbol, "2025-12-31", same, k=5, filing_id="0000-25-000001")
        self.assertEqual([h["passage_id"] for h in filtered], ["latest-filing"])
        unfiltered = self.store.search(self.index, self.symbol, "2025-12-31", same, k=5)
        self.assertEqual({h["passage_id"] for h in unfiltered}, {"old-filing", "latest-filing"})

    def test_cutoff_is_inclusive_for_the_filing_date(self):
        vector = FakeEmbedder().embed(["risk"])[0]
        self.store.add(self.index, [passage("edge", self.symbol, "2025-12-31", vector)])
        hits = self.store.search(self.index, self.symbol, "2025-12-31", vector)
        self.assertEqual([h["passage_id"] for h in hits], ["edge"])

    def test_add_twice_keeps_one_row_per_passage_id(self):
        vector = FakeEmbedder().embed(["risk"])[0]
        rows = [passage("dup", self.symbol, "2025-07-30", vector)]
        self.store.add(self.index, rows)
        self.store.add(self.index, rows)
        self.assertEqual(self.store.existing_ids(self.index), {"dup"})

    def test_unknown_index_key_raises_index_mismatch(self):
        vector = FakeEmbedder().embed(["risk"])[0]
        with self.assertRaises(IndexMismatch) as ctx:
            self.store.search("never-built|index", self.symbol, "2025-12-31", vector)
        self.assertIn("index_mismatch", str(ctx.exception))

    def test_query_vector_round_trip(self):
        vector = FakeEmbedder().embed(["business overview"])[0]
        query_id = "overview-" + uuid.uuid4().hex
        self.store.save_query(self.index, query_id, "business overview", vector)
        loaded = self.store.query_vector(self.index, query_id)
        self.assertEqual(len(loaded), 1536)
        self.assertTrue(all(abs(a - b) < 1e-6 for a, b in zip(loaded, vector)))
        self.assertIsNone(self.store.query_vector(self.index, "missing-" + uuid.uuid4().hex))


class ChunkAndKeyTests(unittest.TestCase):
    def test_chunks_have_180_words_and_30_word_overlap(self):
        words = [f"w{i}" for i in range(400)]
        chunks = chunk_words(" ".join(words))
        self.assertEqual(chunks[0].split(), words[0:180])
        self.assertEqual(chunks[1].split(), words[150:330])
        self.assertEqual(chunks[-1].split()[-1], "w399")

    def test_empty_text_gives_no_chunks(self):
        self.assertEqual(chunk_words("   \n "), [])

    def test_index_key_includes_every_identity_part(self):
        key = index_key({"provider": "litellm", "model": "openai/text-embedding-3-small", "dimensions": 1536},
                        "words-180-30-v1", "2025-12-31-v1")
        self.assertEqual(key, "litellm|openai/text-embedding-3-small|1536|words-180-30-v1|2025-12-31-v1")


class FakeEmbedderTests(unittest.TestCase):
    def test_same_text_same_vector_and_unit_length(self):
        embedder = FakeEmbedder()
        a, b = embedder.embed(["Cloud revenue grew.", "Cloud revenue grew."])
        self.assertEqual(a, b)
        self.assertAlmostEqual(sum(x * x for x in a), 1.0)
        self.assertEqual(len(a), 1536)

    def test_empty_text_is_unit_vector_on_bucket_zero(self):
        vector = FakeEmbedder(dimensions=8).embed([""])[0]
        self.assertEqual(vector, [1.0] + [0.0] * 7)


class FakeEmbeddingsAPI:
    """Stands in for client.embeddings. Replies in reverse order so the adapter must sort by index."""

    def __init__(self, dims, error=None, bad_dims=False):
        self.dims = dims
        self.error = error
        self.bad_dims = bad_dims
        self.calls = []

    def create(self, *, model, input):
        self.calls.append(list(input))
        if self.error is not None:
            raise self.error
        size = self.dims - 1 if self.bad_dims else self.dims
        data = [SimpleNamespace(index=i, embedding=[float(len(text))] + [0.0] * (size - 1))
                for i, text in enumerate(input)]
        data.reverse()
        return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=len(input) * 10))


def fake_client(api):
    return SimpleNamespace(embeddings=api)


def status_error(cls, status):
    return cls("provider said " + API_KEY, response=httpx.Response(status, request=httpx.Request("POST", BASE_URL)),
               body=None)


class LiteLLMEmbedderTests(unittest.TestCase):
    def test_130_texts_make_three_batches_and_keep_order(self):
        api = FakeEmbeddingsAPI(dims=1536)
        embedder = LiteLLMEmbedder(BASE_URL, API_KEY, client=fake_client(api))
        texts = ["t" * (i + 1) for i in range(130)]
        vectors = embedder.embed(texts)
        self.assertEqual([len(call) for call in api.calls], [64, 64, 2])
        self.assertEqual([v[0] for v in vectors], [float(len(t)) for t in texts])
        self.assertEqual(embedder.usage_tokens, 1300)

    def test_identity_names_model_and_dimensions(self):
        embedder = LiteLLMEmbedder(BASE_URL, API_KEY, client=fake_client(FakeEmbeddingsAPI(1536)))
        self.assertEqual(embedder.identity, {"provider": "litellm", "model": "openai/text-embedding-3-small",
                                             "dimensions": 1536})

    def test_wrong_dimension_is_invalid_output(self):
        api = FakeEmbeddingsAPI(dims=1536, bad_dims=True)
        embedder = LiteLLMEmbedder(BASE_URL, API_KEY, client=fake_client(api))
        with self.assertRaises(LLMError) as ctx:
            embedder.embed(["hello"])
        self.assertEqual(ctx.exception.status, "invalid_output")

    def test_rate_limit_maps_to_rate_limited_without_secrets(self):
        error = status_error(openai.RateLimitError, 429)
        embedder = LiteLLMEmbedder(BASE_URL, API_KEY, client=fake_client(FakeEmbeddingsAPI(1536, error=error)))
        with self.assertRaises(LLMError) as ctx:
            embedder.embed(["hello"])
        self.assertEqual(ctx.exception.status, "rate_limited")
        self.assertNotIn(API_KEY, str(ctx.exception))
        self.assertNotIn(BASE_URL, str(ctx.exception))

    def test_auth_error_status_is_mapped(self):
        error = status_error(openai.AuthenticationError, 401)
        embedder = LiteLLMEmbedder(BASE_URL, API_KEY, client=fake_client(FakeEmbeddingsAPI(1536, error=error)))
        with self.assertRaises(LLMError) as ctx:
            embedder.embed(["hello"])
        self.assertEqual(ctx.exception.status, "auth_error")

    def test_missing_config_is_auth_error(self):
        with self.assertRaises(LLMError) as ctx:
            LiteLLMEmbedder("", "")
        self.assertEqual(ctx.exception.status, "auth_error")
        self.assertNotIn(API_KEY, str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
