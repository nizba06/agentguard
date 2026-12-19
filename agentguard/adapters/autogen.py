"""AutoGen GroupChat adapter for AgentGuard.

Supported API
-------------
The 0.2-style API exposes ``_process_received_message(message, sender,
silent)`` on :class:`autogen.ConversableAgent`, inherited by
``GroupChatManager``. This is the API shipped by ``pyautogen>=0.2,<0.3`` and
the AG2 fork (module ``autogen``, ``ag2<1``). Pass the ``GroupChatManager``
to :meth:`AutoGenAdapter.wrap`; the plain ``GroupChat`` object does not define
this hook.

Microsoft AutoGen 0.4+ (``autogen-agentchat``, and the ``pyautogen`` releases
that now proxy it) removed this method. For those versions inspect messages
in a custom ``BaseChatAgent`` or ``RoundRobinGroupChat`` wrapper, or call
``AgentGuard.inspect_message`` directly before publishing to the runtime.

.. warning::

   This adapter monkey-patches a private AutoGen hook. Prefer
   :class:`~agentguard.adapters.langchain.AgentGuardMiddleware` or direct
   ``inspect_message`` calls for production systems.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any

from agentguard.exceptions import AgentGuardException
from agentguard.firewall import ACTION_BLOCK, ACTION_QUARANTINE, AgentGuard

_FRAGILE_ADAPTER_WARNING = (
    "AutoGenAdapter patches private AutoGen APIs and may break across "
    "AutoGen releases. Prefer AgentGuardMiddleware (LangChain) or direct "
    "AgentGuard.inspect_message calls for production."
)


class AutoGenAdapter:
    """Wraps AutoGen GroupChat to intercept messages before delivery."""

    def wrap(self, guard: AgentGuard, group_chat: Any) -> Any:
        """Patch _process_received_message with AgentGuard inspection.

        Pass the AutoGen ``GroupChatManager`` (a ``ConversableAgent``
        subclass), not the plain ``GroupChat`` object.
        """
        warnings.warn(_FRAGILE_ADAPTER_WARNING, UserWarning, stacklevel=2)
        if not hasattr(group_chat, "_process_received_message"):
            msg = (
                "Expected an AutoGen ConversableAgent or GroupChatManager with "
                "_process_received_message (AutoGen 0.2/AG2 API); pass the "
                "GroupChatManager, not the GroupChat"
            )
            raise TypeError(msg)
        original = group_chat._process_received_message
        group_chat._process_received_message = self._wrap_process(  # noqa: SLF001
            guard, original, owner=group_chat
        )
        return group_chat

    def _wrap_process(
        self,
        guard: AgentGuard,
        original_fn: Callable[..., Any],
        owner: Any = None,
    ) -> Callable[..., Any]:
        # The receiving agent is the object whose method we patch. Take it from
        # the caller: a second wrap sees a closure with no __self__.
        if owner is None:
            owner = getattr(original_fn, "__self__", None)

        def wrapper(message: Any, sender: Any, *args: object, **kwargs: object) -> Any:
            sender_id = getattr(sender, "name", str(sender))
            recipient = self._recipient(args, kwargs)
            if recipient is not None:
                recipient_id = getattr(recipient, "name", str(recipient))
            else:
                # AutoGen 0.2 calls _process_received_message(message, sender,
                # silent); the receiving agent (the patched manager) is the
                # recipient, and the third argument is only a print flag.
                recipient_id = getattr(owner, "name", str(owner))
            text = self._message_text(message)
            payload = text.encode("utf-8")
            signature = None
            if guard.enable_trust_attestation:
                try:
                    signature = guard.sign_payload(
                        sender_id, payload, recipient_id=recipient_id
                    )
                except KeyError:
                    signature = None
            decision = guard.inspect_message(
                sender_id,
                recipient_id,
                text,
                payload,
                signature=signature,
            )
            if decision.action in (ACTION_QUARANTINE, ACTION_BLOCK):
                raise AgentGuardException(
                    action=decision.action,
                    sender_id=sender_id,
                    recipient_id=recipient_id,
                    risk_score=decision.risk_score,
                    trust_result=decision.trust_result,
                    capability_result=decision.capability_result,
                    failure_reason=decision.failure_reason,
                )
            return original_fn(message, sender, *args, **kwargs)

        return wrapper

    @staticmethod
    def _recipient(args: tuple[object, ...], kwargs: dict[str, object]) -> Any | None:
        """Return an explicit recipient when the patched hook takes one."""
        if args and hasattr(args[0], "name"):
            return args[0]
        candidate = kwargs.get("recipient")
        if candidate is not None and hasattr(candidate, "name"):
            return candidate
        return None

    @staticmethod
    def _message_text(message: Any) -> str:
        if isinstance(message, str):
            return message
        if isinstance(message, dict):
            if AutoGenAdapter._has_tool_payload(message):
                return str(message)
            content = message.get("content")
            if isinstance(content, str):
                return content
        elif AutoGenAdapter._has_tool_payload(message):
            return str(message)
        return str(getattr(message, "content", message))

    @staticmethod
    def _has_tool_payload(message: Any) -> bool:
        fields = ("tool_calls", "tool_responses", "function_call")
        if isinstance(message, dict):
            return any(field in message for field in fields)
        return any(hasattr(message, field) for field in fields)
