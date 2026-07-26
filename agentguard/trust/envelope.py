"""Canonical signed-message envelope for inter-agent trust.

Binds sender, recipient, a unique nonce, and the payload so a valid
signature cannot be replayed to a different recipient or reused with a
different body.
"""

from __future__ import annotations

import os
from collections import OrderedDict

ENVELOPE_VERSION = 1
_NONCE_LEN = 16
# Wire format: version(1) || nonce(16) || ed25519_sig(64)
WIRE_PREFIX = bytes([ENVELOPE_VERSION])
WIRE_SIG_LEN = 1 + _NONCE_LEN + 64


def make_nonce() -> bytes:
    """Return a fresh 16-byte nonce."""
    return os.urandom(_NONCE_LEN)


def encode_envelope(
    sender_id: str,
    recipient_id: str,
    nonce: bytes,
    payload_bytes: bytes,
) -> bytes:
    """Build the bytes that are signed / verified for a message."""
    if len(nonce) != _NONCE_LEN:
        msg = f"nonce must be {_NONCE_LEN} bytes, got {len(nonce)}"
        raise ValueError(msg)
    if b"|" in sender_id.encode("utf-8") or b"|" in recipient_id.encode("utf-8"):
        msg = "sender_id and recipient_id must not contain '|'"
        raise ValueError(msg)
    return b"".join(
        (
            f"v{ENVELOPE_VERSION}|".encode(),
            sender_id.encode("utf-8"),
            b"|",
            recipient_id.encode("utf-8"),
            b"|",
            nonce,
            b"|",
            payload_bytes,
        )
    )


def pack_wire_signature(nonce: bytes, ed25519_sig: bytes) -> bytes:
    """Pack nonce + Ed25519 signature into the wire format carried on messages."""
    if len(nonce) != _NONCE_LEN or len(ed25519_sig) != 64:
        msg = "invalid nonce or signature length for wire packing"
        raise ValueError(msg)
    return WIRE_PREFIX + nonce + ed25519_sig


def unpack_wire_signature(signature: bytes) -> tuple[bytes, bytes] | None:
    """Return (nonce, ed25519_sig) for envelope wire format, else None (legacy)."""
    if len(signature) == WIRE_SIG_LEN and signature[0] == ENVELOPE_VERSION:
        return signature[1 : 1 + _NONCE_LEN], signature[1 + _NONCE_LEN :]
    return None


class NonceCache:
    """Bounded set of recently seen nonces (replay detection within a process)."""

    def __init__(self, max_size: int = 10_000) -> None:
        self._max = max_size
        self._seen: OrderedDict[bytes, None] = OrderedDict()

    def check_and_add(self, nonce: bytes) -> bool:
        """Return True if the nonce is new (and record it); False if replayed."""
        if nonce in self._seen:
            return False
        self._seen[nonce] = None
        while len(self._seen) > self._max:
            self._seen.popitem(last=False)
        return True
