"""Offline LLM stand-in: a Python function produces each response. Used by tests and the default demo."""
from backend.app.llm.port import LLMResult


class FixtureLLM:
    provider = "fixture"

    def __init__(self, responder, model="fixture-scripted"):
        """`responder(role, system, user)` returns the dict the model would produce, or raises LLMError."""
        self.responder = responder
        self.model = model
        self.calls = []

    def generate_json(self, *, role, system, user, schema, max_output_tokens):
        self.calls.append(role)
        return LLMResult(data=self.responder(role, system, user), provider=self.provider, model=self.model, usage={})
