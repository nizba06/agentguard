"""Framework adapters."""

from typing import Any

from agentguard.adapters.langgraph import LangGraphAdapter

__all__ = ["AgentGuardMiddleware", "LangGraphAdapter"]


def __getattr__(name: str) -> Any:
    # Lazy import so the optional langchain dependency is only required
    # when AgentGuardMiddleware is actually used.
    if name == "AgentGuardMiddleware":
        from agentguard.adapters.langchain import AgentGuardMiddleware

        return AgentGuardMiddleware
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
