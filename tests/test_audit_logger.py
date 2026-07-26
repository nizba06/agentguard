"""Tests for AppendOnlyLogger."""

from __future__ import annotations

import json
from pathlib import Path

from agentguard.audit.logger import AppendOnlyLogger, _sha256_hex


def test_sha256_hex_deterministic() -> None:
    assert _sha256_hex(b"hello") == _sha256_hex(b"hello")


def test_verify_reports_invalid_json_instead_of_crashing(tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    log.write_text("not-json{{{\n", encoding="utf-8")
    logger = AppendOnlyLogger(log)
    ok, err = logger.verify_chain()
    assert not ok
    assert "Invalid JSON" in (err or "")


def test_resume_on_tampered_log_warns(tmp_path: Path) -> None:
    import pytest

    log = tmp_path / "audit.jsonl"
    logger = AppendOnlyLogger(log)
    for i in range(3):
        logger.write_entry(
            sender_id=f"a{i}",
            recipient_id="b",
            risk_score=None,
            trust_result="SKIP",
            capability_result="SKIP",
            action="FORWARD",
            failure_reason=None,
            message_preview=None,
            payload_bytes=b"x",
        )
    # Tamper: drop the middle line, breaking the chain.
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    log.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    with pytest.warns(UserWarning, match="hash-chain"):
        AppendOnlyLogger(log)


def test_tip_seal_detects_truncation(tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    logger = AppendOnlyLogger(log)
    for i in range(5):
        logger.write_entry(
            sender_id=f"a{i}",
            recipient_id="b",
            risk_score=None,
            trust_result="SKIP",
            capability_result="SKIP",
            action="FORWARD",
            failure_reason=None,
            message_preview=None,
            payload_bytes=str(i).encode(),
        )
    ok, err = logger.verify_chain()
    assert ok, err
    # Truncate the tail without updating the seal.
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    log.write_text("\n".join(lines[:3]) + "\n", encoding="utf-8")
    ok, err = AppendOnlyLogger(log).verify_chain()
    assert not ok
    assert err is not None and (
        "seal" in err.lower() or "truncation" in err.lower() or "match" in err.lower()
    )


def test_file_backed_logger_bounds_memory(tmp_path: Path) -> None:
    log = tmp_path / "audit.jsonl"
    logger = AppendOnlyLogger(log, memory_cap=10)
    for i in range(50):
        logger.write_entry(
            sender_id=f"a{i}",
            recipient_id="b",
            risk_score=None,
            trust_result="SKIP",
            capability_result="SKIP",
            action="FORWARD",
            failure_reason=None,
            message_preview=None,
            payload_bytes=str(i).encode(),
        )
    assert logger.entry_count == 50
    assert len(logger.entries) <= 10
    assert logger.last_entry is not None
    ok, err = logger.verify_chain()
    assert ok, err


def test_concurrent_writes_keep_chain_intact(tmp_path: Path) -> None:
    """Regression: prev_hash read outside the lock could fork the chain."""
    from concurrent.futures import ThreadPoolExecutor

    logger = AppendOnlyLogger(tmp_path / "audit.jsonl")

    def write(i: int) -> None:
        logger.write_entry(
            sender_id=f"agent-{i}",
            recipient_id="peer",
            risk_score=0.0,
            trust_result="SKIP",
            capability_result="SKIP",
            action="FORWARD",
            failure_reason=None,
            message_preview=None,
            payload_bytes=str(i).encode(),
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(200)))

    ok, err = logger.verify_chain()
    assert ok, err
    assert len(logger.entries) == 200


def test_write_entry_chains(tmp_path: Path) -> None:
    logger = AppendOnlyLogger(tmp_path / "audit.jsonl")
    logger.write_entry(
        sender_id="a",
        recipient_id="b",
        risk_score=0.1,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview="hello",
        payload_bytes=b"hello",
    )
    logger.write_entry(
        sender_id="b",
        recipient_id="c",
        risk_score=0.9,
        trust_result="PASS",
        capability_result="SKIP",
        action="QUARANTINE",
        failure_reason="rule_filter",
        message_preview="bad",
        payload_bytes=b"bad",
    )
    ok, err = logger.verify_chain()
    assert ok, err
    assert len(logger.entries) == 2
    assert logger.entries[1].prev_hash != "0" * 64


def test_verify_chain_detects_tampering(tmp_path: Path) -> None:
    log_path = tmp_path / "audit.jsonl"
    logger = AppendOnlyLogger(log_path)
    logger.write_entry(
        sender_id="a",
        recipient_id="b",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview=None,
        payload_bytes=b"x",
    )
    logger.write_entry(
        sender_id="b",
        recipient_id="c",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview=None,
        payload_bytes=b"y",
    )
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    record = json.loads(lines[1])
    record["prev_hash"] = "f" * 64
    lines[1] = json.dumps(record, sort_keys=True, separators=(",", ":"))
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, err = AppendOnlyLogger(log_path).verify_chain()
    assert not ok
    assert err is not None


def test_resume_chain_from_existing_log(tmp_path: Path) -> None:
    log_path = tmp_path / "audit.jsonl"
    first = AppendOnlyLogger(log_path)
    first.write_entry(
        sender_id="a",
        recipient_id="b",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview=None,
        payload_bytes=b"x",
    )
    second = AppendOnlyLogger(log_path)
    second.write_entry(
        sender_id="b",
        recipient_id="c",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview=None,
        payload_bytes=b"y",
    )
    ok, err = second.verify_chain()
    assert ok, err


def test_verify_chain_from_file(tmp_path: Path) -> None:
    log_path = tmp_path / "audit.jsonl"
    logger = AppendOnlyLogger(log_path)
    logger.write_entry(
        sender_id="a",
        recipient_id="b",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview=None,
        payload_bytes=b"x",
    )
    ok, err = AppendOnlyLogger().verify_chain(log_path)
    assert ok, err


def test_payload_not_stored_in_entry() -> None:
    logger = AppendOnlyLogger()
    entry = logger.write_entry(
        sender_id="a",
        recipient_id="b",
        risk_score=0.0,
        trust_result="PASS",
        capability_result="SKIP",
        action="FORWARD",
        failure_reason=None,
        message_preview="secret preview",
        payload_bytes=b"secret payload bytes",
    )
    assert entry.message_hash == _sha256_hex(b"secret payload bytes")
    assert "secret payload bytes" not in json.dumps(entry.__dict__)
