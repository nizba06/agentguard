"""CrewAI adapter for AgentGuard.

.. warning::

   This adapter monkey-patches CrewAI private/unstable attributes
   (``agent.execute_task``, ``tool._run``). It is validated against both
   mocks and a real crew (see ``tests/test_adapters.py``), but CrewAI
   reorganises these APIs between releases: ``tool._run`` is now found on
   ``agent.tools`` and CrewAI's pydantic models reject ordinary attribute
   assignment, so the patch uses ``object.__setattr__``. Prefer
   :class:`~agentguard.adapters.langchain.AgentGuardMiddleware` or direct
   ``inspect_message`` / ``inspect_tool_output`` calls for production systems.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any

from agentguard.exceptions import AgentGuardException
from agentguard.firewall import ACTION_BLOCK, ACTION_FORWARD, ACTION_QUARANTINE, AgentGuard
from agentguard.mcp.output_inspector import MCPPoisoningException

_FRAGILE_ADAPTER_WARNING = (
    "CrewAIAdapter patches private CrewAI APIs and may break across CrewAI "
    "releases. Prefer AgentGuardMiddleware (LangChain) or direct "
    "AgentGuard.inspect_* calls for production."
)


class CrewAIAdapter:
    """Wraps CrewAI crews to intercept agent tasks and tool outputs."""

    def wrap(self, guard: AgentGuard, crew: Any) -> Any:
        """Patch crew agents and tools with AgentGuard interception."""
        warnings.warn(_FRAGILE_ADAPTER_WARNING, UserWarning, stacklevel=2)
        agents = getattr(crew, "agents", []) or []
        for agent in agents:
            agent_id = getattr(agent, "role", "crew_agent")
            if hasattr(agent, "execute_task"):
                original = agent.execute_task
                wrapper = self._wrap_agent_execute(guard, agent_id, original)
                object.__setattr__(agent, "execute_task", wrapper)
        tools = list(getattr(crew, "tools", []) or [])
        for agent in agents:
            tools.extend(getattr(agent, "tools", []) or [])
        seen: set[int] = set()
        for tool in tools:
            if id(tool) in seen:
                continue
            seen.add(id(tool))
            if hasattr(tool, "_run"):
                agent_id = getattr(tool, "agent_id", "crew_tool")
                wrapped = guard.wrap_mcp_tool(tool._run, agent_id)  # noqa: SLF001
                object.__setattr__(tool, "_run", wrapped)
        return crew

    def _wrap_agent_execute(
        self,
        guard: AgentGuard,
        agent_id: str,
        original_fn: Callable[..., Any],
    ) -> Callable[..., Any]:
        def wrapper(task: Any, *args: object, **kwargs: object) -> Any:
            message = task if isinstance(task, str) else str(getattr(task, "description", task))
            payload = message.encode("utf-8")
            recipient_id = "crew_task"
            signature = None
            if guard.enable_trust_attestation:
                try:
                    signature = guard.sign_payload(
                        agent_id, payload, recipient_id=recipient_id
                    )
                except KeyError:
                    signature = None
            decision = guard.inspect_message(
                agent_id,
                recipient_id,
                message,
                payload,
                signature=signature,
            )
            if decision.action in (ACTION_QUARANTINE, ACTION_BLOCK):
                raise AgentGuardException(
                    action=decision.action,
                    sender_id=agent_id,
                    recipient_id=recipient_id,
                    risk_score=decision.risk_score,
                    trust_result=decision.trust_result,
                    capability_result=decision.capability_result,
                    failure_reason=decision.failure_reason,
                )
            result = original_fn(task, *args, **kwargs)
            output = result if isinstance(result, str) else str(result)
            decision = guard.inspect_tool_output("task_output", output, agent_id)
            if decision.action != ACTION_FORWARD:
                raise MCPPoisoningException(
                    tool_name="task_output",
                    agent_id=agent_id,
                    risk_score=decision.risk_score,
                    flagged_patterns=[],
                    action=decision.action,
                    failure_reason=decision.failure_reason,
                )
            return result

        return wrapper
