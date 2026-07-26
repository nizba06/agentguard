"""Official LangChain 1.0 ``AgentMiddleware`` integration for AgentGuard.

Usage::

    from langchain.agents import create_agent
    from agentguard import AgentGuard
    from agentguard.adapters.langchain import AgentGuardMiddleware

    guard = AgentGuard(task_objective="Analyse Q3 competitor pricing")
    agent = create_agent(
        model="gpt-5.5",
        tools=[...],
        middleware=[AgentGuardMiddleware(guard)],
    )

The middleware plugs AgentGuard's inspection pipeline into the two
untrusted boundaries of a LangChain agent loop:

- **User input** (``before_agent``): the new human messages for this turn
  are scanned before the first model call.
- **Tool outputs** (``wrap_tool_call``): every tool return value — plain
  ``ToolMessage`` results and ``ToolMessage`` objects carried inside
  ``Command`` state updates — is scanned for indirect prompt injection /
  MCP poisoning before the model sees it. Capability manifests are
  enforced *before* the tool executes.

Violations are handled per ``on_violation``:

- ``"replace"`` (default): the poisoned content never reaches the model.
  Tool outputs are replaced with an error ``ToolMessage``; flagged user
  input is scrubbed from state (``RemoveMessage``) and the run
  short-circuits with a refusal message.
- ``"raise"``: an :class:`~agentguard.exceptions.AgentGuardException` is
  raised, matching the behaviour of the other AgentGuard adapters.

Every decision is written to the AgentGuard audit log either way, and
``mode="monitor"`` on the guard turns all quarantines into audited
forwards, so you can observe before you enforce.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable
from typing import Any

try:
    from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
    from langchain.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
    from langgraph.types import Command
except ImportError as exc:  # pragma: no cover - exercised only without extra
    msg = (
        "AgentGuardMiddleware requires langchain>=1.0. "
        'Install it with: pip install "inter-agent-guard[langchain]"'
    )
    raise ImportError(msg) from exc

from agentguard.exceptions import AgentGuardException
from agentguard.firewall import ACTION_BLOCK, ACTION_FORWARD, AgentGuard
from agentguard.firewall_types import CAP_FAIL, TRUST_SKIP, FirewallDecision

_ON_VIOLATION_CHOICES = ("replace", "raise")

USER_INPUT_QUARANTINED_MESSAGE = (
    "This request was quarantined by AgentGuard and was not processed."
)


def _message_text(content: Any) -> str:
    """Flatten a message ``content`` (string or content blocks) to text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return str(content)


class AgentGuardMiddleware(AgentMiddleware):  # type: ignore[misc]
    """LangChain agent middleware backed by an :class:`AgentGuard` firewall.

    Args:
        guard: Configured AgentGuard instance (thresholds, mode, manifests).
        agent_id: Identifier used for audit entries and capability lookups.
            Register a :class:`~agentguard.CapabilityManifest` under this id
            on the guard to enforce tool allow/deny lists.
        inspect_user_input: Scan the newest human message once per
            invocation, before the first model call.
        inspect_tool_outputs: Scan every ``ToolMessage`` returned by a tool
            before it reaches the model.
        enforce_tool_capabilities: Enforce the registered capability
            manifest before tools execute. Skipped when no manifest is
            registered for ``agent_id``.
        on_violation: ``"replace"`` swaps flagged content for a safe
            notice; ``"raise"`` raises :class:`AgentGuardException`.
    """

    def __init__(
        self,
        guard: AgentGuard,
        *,
        agent_id: str = "agent",
        inspect_user_input: bool = True,
        inspect_tool_outputs: bool = True,
        enforce_tool_capabilities: bool = True,
        on_violation: str = "replace",
    ) -> None:
        super().__init__()
        if on_violation not in _ON_VIOLATION_CHOICES:
            msg = f"on_violation must be one of {_ON_VIOLATION_CHOICES}, got {on_violation!r}"
            raise ValueError(msg)
        self.guard = guard
        self.agent_id = agent_id
        self.inspect_user_input = inspect_user_input
        self.inspect_tool_outputs = inspect_tool_outputs
        self.enforce_tool_capabilities = enforce_tool_capabilities
        self.on_violation = on_violation

    # ------------------------------------------------------------------
    # User input inspection
    # ------------------------------------------------------------------

    @hook_config(can_jump_to=["end"])  # type: ignore[untyped-decorator]
    def before_agent(self, state: AgentState, runtime: Any) -> dict[str, Any] | None:
        """Scan the newest human message before the agent loop starts."""
        return self._check_user_input(state)

    @hook_config(can_jump_to=["end"])  # type: ignore[untyped-decorator]
    async def abefore_agent(self, state: AgentState, runtime: Any) -> dict[str, Any] | None:
        """Async variant of :meth:`before_agent`."""
        return self._check_user_input(state)

    def _check_user_input(self, state: AgentState) -> dict[str, Any] | None:
        """Scan the trailing human messages (the new input for this turn).

        Flagged messages are scrubbed from state with ``RemoveMessage`` so a
        quarantined injection cannot resurface from checkpointed history on
        later turns.
        """
        if not self.inspect_user_input:
            return None
        flagged: list[HumanMessage] = []
        for message in reversed(state["messages"]):
            if not isinstance(message, HumanMessage):
                break
            text = _message_text(message.content)
            if not text:
                continue
            decision = self.guard.inspect_content("user", self.agent_id, text)
            if decision.action != ACTION_FORWARD:
                if self.on_violation == "raise":
                    self._raise(decision, sender="user")
                flagged.append(message)
        if not flagged:
            return None
        removals = [RemoveMessage(id=m.id) for m in flagged if m.id]
        return {
            "messages": [*removals, AIMessage(content=USER_INPUT_QUARANTINED_MESSAGE)],
            "jump_to": "end",
        }

    # ------------------------------------------------------------------
    # Tool-call capability enforcement + output inspection
    # ------------------------------------------------------------------

    def wrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Any],
    ) -> Any:
        """Enforce capabilities, run the tool, and inspect its output."""
        denial = self._check_tool_capability(request)
        if denial is not None:
            return denial
        return self._inspect_tool_result(request, handler(request))

    async def awrap_tool_call(
        self,
        request: Any,
        handler: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        """Async variant of :meth:`wrap_tool_call`."""
        denial = self._check_tool_capability(request)
        if denial is not None:
            return denial
        return self._inspect_tool_result(request, await handler(request))

    def _check_tool_capability(self, request: Any) -> ToolMessage | None:
        """Return a denial ToolMessage when the manifest forbids this tool."""
        if not self.enforce_tool_capabilities:
            return None
        if self.guard.get_manifest(self.agent_id) is None:
            return None
        tool_name = request.tool_call["name"]
        if self.guard.check_tool_call(self.agent_id, tool_name):
            return None
        if self.on_violation == "raise":
            raise AgentGuardException(
                action=ACTION_BLOCK,
                sender_id=self.agent_id,
                recipient_id=f"tool:{tool_name}",
                risk_score=0.0,
                trust_result=TRUST_SKIP,
                capability_result=CAP_FAIL,
                failure_reason=f"capability: tool '{tool_name}' not permitted",
            )
        return ToolMessage(
            content=(
                f"AgentGuard blocked this call: tool '{tool_name}' is not "
                f"permitted by the capability manifest for '{self.agent_id}'."
            ),
            tool_call_id=request.tool_call["id"],
            status="error",
        )

    def _inspect_tool_result(self, request: Any, result: Any) -> Any:
        """Scan a tool result for poisoning before the model sees it.

        Handles both plain ``ToolMessage`` results and ``Command`` results
        that carry ``ToolMessage`` objects in their state update — otherwise
        a Command-returning tool would bypass inspection entirely.
        """
        if not self.inspect_tool_outputs:
            return result
        if isinstance(result, ToolMessage):
            return self._inspect_tool_message(request, result)
        if isinstance(result, Command):
            return self._inspect_command(request, result)
        return result

    def _inspect_tool_message(self, request: Any, message: ToolMessage) -> ToolMessage:
        tool_name = request.tool_call["name"]
        text = _message_text(message.content)
        if not text:
            return message
        decision = self.guard.inspect_tool_output(tool_name, text, self.agent_id)
        if decision.action == ACTION_FORWARD:
            return message
        if self.on_violation == "raise":
            self._raise(decision, sender=f"tool:{tool_name}")
        return ToolMessage(
            content=(
                f"AgentGuard quarantined the output of tool '{tool_name}' "
                f"(risk={decision.risk_score:.2f}, "
                f"reason={decision.failure_reason or 'security check failed'}). "
                "The original output was withheld."
            ),
            tool_call_id=message.tool_call_id,
            status="error",
        )

    def _inspect_command(self, request: Any, command: Command[Any]) -> Command[Any]:
        update = command.update
        if isinstance(update, dict) and "messages" in update:
            sanitized, changed = self._sanitize_messages(request, update["messages"])
            if changed:
                return dataclasses.replace(command, update={**update, "messages": sanitized})
            return command
        if isinstance(update, (list, tuple)):
            entries: list[Any] = []
            changed = False
            for entry in update:
                if isinstance(entry, tuple) and len(entry) == 2 and entry[0] == "messages":
                    sanitized, entry_changed = self._sanitize_messages(request, entry[1])
                    changed |= entry_changed
                    entries.append((entry[0], sanitized))
                else:
                    entries.append(entry)
            if changed:
                return dataclasses.replace(command, update=entries)
            return command
        return command

    def _sanitize_messages(self, request: Any, messages: Any) -> tuple[Any, bool]:
        """Inspect ToolMessages within a Command update; return (value, changed)."""
        if isinstance(messages, ToolMessage):
            sanitized = self._inspect_tool_message(request, messages)
            return sanitized, sanitized is not messages
        if isinstance(messages, (list, tuple)):
            out: list[Any] = []
            changed = False
            for message in messages:
                if isinstance(message, ToolMessage):
                    sanitized = self._inspect_tool_message(request, message)
                    changed |= sanitized is not message
                    out.append(sanitized)
                else:
                    out.append(message)
            return out, changed
        return messages, False

    def _raise(self, decision: FirewallDecision, *, sender: str) -> None:
        raise AgentGuardException(
            action=decision.action,
            sender_id=sender,
            recipient_id=self.agent_id,
            risk_score=decision.risk_score,
            trust_result=decision.trust_result,
            capability_result=decision.capability_result,
            failure_reason=decision.failure_reason,
        )
