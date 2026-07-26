"""Tests for trust attestation."""

from __future__ import annotations

import pytest

from agentguard.trust.authority import TrustAuthority
from agentguard.trust.signing import generate_keypair, sign_message, verify_signature


def test_generate_keypair_unique() -> None:
    pub1, priv1 = generate_keypair()
    pub2, priv2 = generate_keypair()
    assert pub1 != pub2
    assert len(pub1) == 32
    assert len(priv1) == 32


def test_sign_and_verify_roundtrip() -> None:
    public_key, private_key = generate_keypair()
    message = b"inter-agent task delegation"
    signature = sign_message(message, private_key)
    assert verify_signature(message, signature, public_key)


def test_tampered_message_fails() -> None:
    public_key, private_key = generate_keypair()
    signature = sign_message(b"original", private_key)
    assert not verify_signature(b"tampered", signature, public_key)


def test_trust_authority_register_and_sign() -> None:
    authority = TrustAuthority()
    authority.register_agent("orchestrator")
    message = b"delegate to researcher"
    signature = authority.sign_for_agent("orchestrator", message)
    assert verify_signature(message, signature, authority.get_public_key("orchestrator"))


def test_rotate_all_keys_invalidates_old_signatures() -> None:
    authority = TrustAuthority()
    authority.register_agent("agent-a")
    old_public = authority.get_public_key("agent-a")
    message = b"test"
    signature = authority.sign_for_agent("agent-a", message)
    authority.rotate_all_keys()
    new_public = authority.get_public_key("agent-a")
    assert old_public != new_public
    assert not verify_signature(message, signature, new_public)


def test_duplicate_registration_raises() -> None:
    authority = TrustAuthority()
    authority.register_agent("a")
    with pytest.raises(ValueError):
        authority.register_agent("a")


def test_unknown_agent_raises() -> None:
    authority = TrustAuthority()
    with pytest.raises(KeyError):
        authority.get_public_key("missing")


def test_envelope_binds_recipient() -> None:
    authority = TrustAuthority()
    authority.register_agent("researcher")
    payload = b"handoff report"
    wire = authority.sign_envelope("researcher", "writer", payload)
    ok, _ = authority.verify_envelope("researcher", "writer", payload, wire)
    assert ok
    # Same payload redirected to a different recipient must fail.
    ok, reason = authority.verify_envelope(
        "researcher", "attacker", payload, wire, reject_replay=False
    )
    assert not ok
    assert reason is not None and "signature" in reason


def test_envelope_rejects_nonce_replay() -> None:
    authority = TrustAuthority()
    authority.register_agent("researcher")
    payload = b"handoff report"
    wire = authority.sign_envelope("researcher", "writer", payload)
    assert authority.verify_envelope("researcher", "writer", payload, wire)[0]
    ok, reason = authority.verify_envelope("researcher", "writer", payload, wire)
    assert not ok
    assert reason is not None and "replay" in reason


def test_legacy_raw_signature_rejected() -> None:
    authority = TrustAuthority()
    authority.register_agent("researcher")
    payload = b"handoff report"
    raw = authority.sign_for_agent("researcher", payload)  # 64-byte legacy
    ok, reason = authority.verify_envelope("researcher", "writer", payload, raw)
    assert not ok
    assert reason is not None and "envelope" in reason


def test_envelope_rejects_pipe_in_ids() -> None:
    from agentguard.trust.envelope import encode_envelope, make_nonce

    with pytest.raises(ValueError, match="must not contain"):
        encode_envelope("bad|sender", "writer", make_nonce(), b"x")


def test_envelope_rejects_bad_nonce_length() -> None:
    from agentguard.trust.envelope import encode_envelope

    with pytest.raises(ValueError, match="nonce"):
        encode_envelope("researcher", "writer", b"short", b"x")


def test_pack_wire_rejects_bad_lengths() -> None:
    from agentguard.trust.envelope import pack_wire_signature

    with pytest.raises(ValueError, match="invalid"):
        pack_wire_signature(b"x" * 16, b"short")


def test_sign_envelope_unknown_sender_raises() -> None:
    authority = TrustAuthority()
    with pytest.raises(KeyError):
        authority.sign_envelope("missing", "writer", b"x")


def test_sign_for_agent_unknown_raises() -> None:
    authority = TrustAuthority()
    with pytest.raises(KeyError):
        authority.sign_for_agent("missing", b"x")


def test_verify_envelope_unknown_sender() -> None:
    authority = TrustAuthority()
    authority.register_agent("researcher")
    wire = authority.sign_envelope("researcher", "writer", b"x")
    other = TrustAuthority()
    ok, reason = other.verify_envelope("researcher", "writer", b"x", wire)
    assert not ok
    assert reason is not None and "unregistered" in reason


def test_registered_agents_lists_ids() -> None:
    authority = TrustAuthority()
    authority.register_agent("a")
    authority.register_agent("b")
    assert set(authority.registered_agents()) == {"a", "b"}


def test_nonce_cache_evicts_oldest() -> None:
    from agentguard.trust.envelope import NonceCache

    cache = NonceCache(max_size=2)
    assert cache.check_and_add(b"1" * 16)
    assert cache.check_and_add(b"2" * 16)
    assert cache.check_and_add(b"3" * 16)  # evicts first
    assert cache.check_and_add(b"1" * 16)  # first is gone, accepted again
    assert not cache.check_and_add(b"1" * 16)
