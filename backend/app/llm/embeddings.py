"""Embedding adapters: a LiteLLM proxy for real calls and a deterministic offline fake for tests.

Like backend/app/llm/litellm.py, this is an adapter. Provider errors map to LLMError statuses and
messages never contain credentials or the base URL.
"""
import hashlib
import math
import re
import time

import openai

from backend.app.llm.port import LLMError
from backend.app.llm.usage import UsageEvent, record

BATCH_SIZE = 64


def _normalise_base_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def _map_provider_error(exc: openai.APIError) -> LLMError:
    """Translate an OpenAI SDK exception into an LLMError without echoing its text."""
    if isinstance(exc, openai.APIStatusError):
        message = f"LiteLLM embedding request failed (HTTP {exc.status_code})"
    else:
        message = "LiteLLM embedding request failed (connection/timeout)"
    if isinstance(exc, openai.RateLimitError):
        return LLMError("rate_limited", message)
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return LLMError("auth_error", message)
    return LLMError("provider_error", message)


class LiteLLMEmbedder:
    provider = "litellm"

    def __init__(self, base_url: str, api_key: str, model: str = "openai/text-embedding-3-small",
                 dimensions: int = 1536, *, client=None, timeout: float = 60.0):
        """Create the embedder. Pass `client` (any object with `.embeddings.create`) to avoid the network in tests."""
        if not base_url or not api_key:
            raise LLMError("auth_error", "LiteLLM base URL or API key is not configured")
        self.model = model
        self.dimensions = dimensions
        self.usage_tokens = 0
        if client is None:
            client = openai.OpenAI(base_url=_normalise_base_url(base_url), api_key=api_key,
                                   max_retries=0, timeout=timeout)
        self.client = client

    @property
    def identity(self) -> dict:
        return {"provider": self.provider, "model": self.model, "dimensions": self.dimensions}

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text, in input order. Each vector has exactly `dimensions` values."""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start + BATCH_SIZE]
            started = time.monotonic()
            try:
                resp = self.client.embeddings.create(model=self.model, input=batch)
            except openai.APIConnectionError as exc:
                # Connection and timeout errors: the provider may still have billed the request.
                self._record("uncertain", started)
                raise _map_provider_error(exc) from None
            except openai.APIError as exc:
                self._record("error", started)
                raise _map_provider_error(exc) from None
            error = None
            batch_vectors: list[list[float]] = []
            items = sorted(resp.data, key=lambda item: item.index)
            if len(items) != len(batch):
                error = LLMError("invalid_output", "Embedding reply did not match the request size")
            else:
                for item in items:
                    vector = [float(value) for value in item.embedding]
                    if len(vector) != self.dimensions:
                        error = LLMError("invalid_output",
                                         f"Embedding has {len(vector)} dimensions, expected {self.dimensions}")
                        break
                    batch_vectors.append(vector)
            usage = getattr(resp, "usage", None)
            prompt_tokens = getattr(usage, "prompt_tokens", None)
            if prompt_tokens is not None:
                self.usage_tokens += prompt_tokens
            if error is not None:
                status = "invalid_output"
            else:
                status = "ok"
            self._record(status if prompt_tokens is not None else "uncertain", started, prompt_tokens or 0)
            if error is not None:
                raise error
            vectors.extend(batch_vectors)
        return vectors

    def _record(self, status: str, started: float, input_tokens: int = 0) -> None:
        record(UsageEvent(provider=self.provider, model=self.model, purpose="embedding", status=status,
                          input_tokens=input_tokens, output_tokens=0,
                          duration_ms=int((time.monotonic() - started) * 1000)))


class FakeEmbedder:
    """Deterministic offline embeddings: hashed word counts, L2-normalised. Same text gives the same vector."""
    provider = "fake"

    def __init__(self, dimensions: int = 1536, model: str = "fake-hash"):
        self.dimensions = dimensions
        self.model = model
        self.usage_tokens = 0

    @property
    def identity(self) -> dict:
        return {"provider": self.provider, "model": self.model, "dimensions": self.dimensions}

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"\w+", text.lower()):
            bucket = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16) % self.dimensions
            vector[bucket] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            vector[0] = 1.0  # empty text: a fixed unit vector keeps cosine distance defined
            return vector
        return [value / norm for value in vector]


def index_key(identity: dict, chunker: str, corpus: str) -> str:
    """Name one embedding index. A different model, dimension, chunker or corpus version is a different index."""
    return f"{identity['provider']}|{identity['model']}|{identity['dimensions']}|{chunker}|{corpus}"
