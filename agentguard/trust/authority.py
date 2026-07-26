"""In-process Trust Authority for ephemeral agent identities."""

from __future__ import annotations

from dataclasses import dataclass, field

from agentguard.trust.envelope import (
    NonceCache,
    encode_envelope,
    make_nonce,
    pack_wire_signature,
    unpack_wire_signature,
)
from agentguard.trust.signing import generate_keypair, sign_message, verify_signature


@dataclass
class _AgentKeys:
    public_key: bytes
    # repr=False: private key bytes must never leak into logs/tracebacks.
    private_key: bytes = field(repr=False)


class TrustAuthority:
    """Generates and manages ephemeral Ed25519 keypairs in memory only."""

    def __init__(self, *, nonce_cache_size: int = 10_000) -> None:
        self._keys: dict[str, _AgentKeys] = {}
        self._nonces = NonceCache(max_size=nonce_cache_size)

    def register_agent(self, agent_id: str) -> None:
        """Generate and store an ephemeral keypair for an agent.

        Args:
            agent_id: Unique agent identifier.

        Raises:
            ValueError: If the agent is already registered.
        """
        if agent_id in self._keys:
            msg = f"Agent already registered: {agent_id}"
            raise ValueError(msg)
        public_key, private_key = generate_keypair()
        self._keys[agent_id] = _AgentKeys(public_key=public_key, private_key=private_key)

    def get_public_key(self, agent_id: str) -> bytes:
        """Return the public key for a registered agent.

        Args:
            agent_id: Registered agent identifier.

        Returns:
            32-byte Ed25519 public key.

        Raises:
            KeyError: If the agent is not registered.
        """
        if agent_id not in self._keys:
            msg = f"Unknown agent: {agent_id}"
            raise KeyError(msg)
        return self._keys[agent_id].public_key

    def sign_for_agent(self, agent_id: str, message: bytes) -> bytes:
        """Sign raw message bytes with the agent's private key (low-level).

        Prefer :meth:`sign_envelope` for inter-agent messages so sender,
        recipient, and nonce are bound into the signature.
        """
        if agent_id not in self._keys:
            msg = f"Unknown agent: {agent_id}"
            raise KeyError(msg)
        return sign_message(message, self._keys[agent_id].private_key)

    def sign_envelope(
        self,
        sender_id: str,
        recipient_id: str,
        payload_bytes: bytes,
        *,
        nonce: bytes | None = None,
    ) -> bytes:
        """Sign a sender/recipient/nonce/payload envelope; return wire signature.

        The returned bytes are ``version || nonce || ed25519_sig`` and must be
        passed unchanged to :meth:`verify_envelope`.
        """
        if sender_id not in self._keys:
            msg = f"Unknown agent: {sender_id}"
            raise KeyError(msg)
        use_nonce = nonce if nonce is not None else make_nonce()
        envelope = encode_envelope(sender_id, recipient_id, use_nonce, payload_bytes)
        ed_sig = sign_message(envelope, self._keys[sender_id].private_key)
        return pack_wire_signature(use_nonce, ed_sig)

    def verify_envelope(
        self,
        sender_id: str,
        recipient_id: str,
        payload_bytes: bytes,
        signature: bytes,
        *,
        reject_replay: bool = True,
    ) -> tuple[bool, str | None]:
        """Verify an envelope wire signature.

        Returns:
            ``(True, None)`` on success, or ``(False, reason)`` on failure.
        """
        if sender_id not in self._keys:
            return False, f"trust: unregistered sender '{sender_id}'"
        unpacked = unpack_wire_signature(signature)
        if unpacked is None:
            # Legacy 64-byte payload-only signatures are rejected: they do not
            # bind recipient/nonce and enable redirect/replay.
            return False, "trust: signature must be envelope wire format (v1)"
        nonce, ed_sig = unpacked
        envelope = encode_envelope(sender_id, recipient_id, nonce, payload_bytes)
        if not verify_signature(envelope, ed_sig, self._keys[sender_id].public_key):
            return False, "trust: invalid signature"
        # Record the nonce only after a successful verify so failed redirects
        # cannot burn a valid nonce.
        if reject_replay and not self._nonces.check_and_add(nonce):
            return False, "trust: nonce replay detected"
        return True, None

    def rotate_all_keys(self) -> None:
        """Regenerate keypairs for every registered agent (pipeline start)."""
        agent_ids = list(self._keys.keys())
        self._keys.clear()
        for agent_id in agent_ids:
            self.register_agent(agent_id)

    def registered_agents(self) -> list[str]:
        """Return registered agent identifiers."""
        return list(self._keys.keys())
