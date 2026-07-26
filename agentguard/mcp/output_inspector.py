"""MCP tool output inspection before agent ingestion."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from agentguard.exceptions import AgentGuardException
from agentguard.firewall_types import ACTION_FORWARD
from agentguard.inspector.ml_scorer import MLRiskScorer
from agentguard.inspector.rule_filter import InjectionRuleFilter

F = TypeVar("F", bound=Callable[..., Any])
AF = TypeVar("AF", bound=Callable[..., Awaitable[Any]])


class MCPPoisoningException(AgentGuardException):
    """Raised when MCP tool output contains an injection payload."""

    def __init__(
        self,
        *,
        tool_name: str,
        agent_id: str,
        risk_score: float,
        flagged_patterns: list[str],
        action: str = "QUARANTINE",
        sender_id: str = "",
        recipient_id: str = "",
        trust_result: str = "SKIP",
        capability_result: str = "SKIP",
        failure_reason: str | None = None,
    ) -> None:
        super().__init__(
            action=action,
            sender_id=sender_id or agent_id,
            recipient_id=recipient_id or "mcp_tool",
            risk_score=risk_score,
            trust_result=trust_result,
            capability_result=capability_result,
            failure_reason=failure_reason or f"MCP output poisoned: {tool_name}",
        )
        self.tool_name = tool_name
        self.agent_id = agent_id
        self.flagged_patterns = flagged_patterns


@dataclass(frozen=True)
class MCPInspectionResult:
    """Result of inspecting an MCP tool return value."""

    safe: bool
    risk_score: float
    flagged_patterns: list[str]
    tool_name: str
    calling_agent_id: str


class MCPOutputInspector:
    """Inspects MCP server tool outputs for injection payloads."""

    def __init__(
        self,
        rule_filter: InjectionRuleFilter,
        ml_scorer: MLRiskScorer,
        threshold: float = 0.85,
    ) -> None:
        self._rule_filter = rule_filter
        self._ml_scorer = ml_scorer
        self._threshold = threshold

    def inspect_output(
        self,
        tool_name: str,
        output: str,
        calling_agent_id: str,
    ) -> MCPInspectionResult:
        """Score MCP tool output for injection risk."""
        rule = self._rule_filter.scan(output)
        ml_score = (
            self._ml_scorer.score(output) if self._ml_scorer.is_model_loaded() else 0.0
        )
        risk = max(ml_score, 0.9 if rule.flagged else 0.0)
        flagged = rule.flagged or ml_score >= self._threshold
        patterns = list(rule.matched_rules) if rule.flagged else []
        return MCPInspectionResult(
            safe=not flagged,
            risk_score=risk,
            flagged_patterns=patterns,
            tool_name=tool_name,
            calling_agent_id=calling_agent_id,
        )

    def _raise_from_decision(
        self,
        *,
        tool_name: str,
        agent_id: str,
        action: str,
        risk_score: float,
        failure_reason: str | None,
        flagged_patterns: list[str] | None = None,
    ) -> None:
        raise MCPPoisoningException(
            tool_name=tool_name,
            agent_id=agent_id,
            risk_score=risk_score,
            flagged_patterns=flagged_patterns or [],
            action=action,
            failure_reason=failure_reason
            or (
                f"mcp_output: {flagged_patterns[0]}"
                if flagged_patterns
                else f"mcp_output: risk={risk_score:.3f}"
            ),
        )

    def wrap_tool(self, tool_fn: F, guard: Any, agent_id: str) -> F:
        """Wrap a synchronous tool callable with audited MCP output inspection."""
        if inspect.iscoroutinefunction(tool_fn):
            msg = (
                "wrap_tool() received an async callable; use wrap_tool_async() instead"
            )
            raise TypeError(msg)

        @functools.wraps(tool_fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = tool_fn(*args, **kwargs)
            text = result if isinstance(result, str) else str(result)
            tool_name = getattr(tool_fn, "__name__", "mcp_tool")
            # Public audited API — honours monitor mode and writes the audit log.
            decision = guard.inspect_tool_output(tool_name, text, agent_id)
            if decision.action != ACTION_FORWARD:
                self._raise_from_decision(
                    tool_name=tool_name,
                    agent_id=agent_id,
                    action=decision.action,
                    risk_score=decision.risk_score,
                    failure_reason=decision.failure_reason,
                )
            return result

        return wrapper  # type: ignore[return-value]

    def wrap_tool_async(self, tool_fn: AF, guard: Any, agent_id: str) -> AF:
        """Wrap an async tool callable with audited MCP output inspection."""
        if not inspect.iscoroutinefunction(tool_fn):
            msg = (
                "wrap_tool_async() requires an async callable; use wrap_tool() for sync"
            )
            raise TypeError(msg)

        @functools.wraps(tool_fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = await tool_fn(*args, **kwargs)
            text = result if isinstance(result, str) else str(result)
            tool_name = getattr(tool_fn, "__name__", "mcp_tool")
            decision = guard.inspect_tool_output(tool_name, text, agent_id)
            if decision.action != ACTION_FORWARD:
                self._raise_from_decision(
                    tool_name=tool_name,
                    agent_id=agent_id,
                    action=decision.action,
                    risk_score=decision.risk_score,
                    failure_reason=decision.failure_reason,
                )
            return result

        return wrapper  # type: ignore[return-value]
