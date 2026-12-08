"""Structured agent failures shown to the user; never raised for provider errors (see llm.port.LLMError)."""

AGENT_ERROR_STATUSES = ("invalid_research", "policy_infeasible", "invalid_rationale", "invalid_review", "no_candidates")


class AgentError(Exception):
    def __init__(self, status: str, message: str):
        if status not in AGENT_ERROR_STATUSES:
            raise ValueError(f"Unknown agent error status: {status}")
        super().__init__(message)
        self.status = status
