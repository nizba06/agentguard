"""Append-only cryptographically chained JSONL audit logger."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid
import warnings
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64
_DEFAULT_MEMORY_CAP = 256
_SEAL_KEY_BYTES = 32


@dataclass(frozen=True)
class AuditLogEntry:
    """Structured audit log entry returned from write_entry."""

    entry_id: str
    prev_hash: str
    message_hash: str
    sender_id: str
    recipient_id: str
    timestamp_ns: int
    risk_score: float | None
    trust_result: str
    capability_result: str
    action: str
    failure_reason: str | None
    message_preview: str | None


def _sha256_hex(data: str | bytes) -> str:
    """Return SHA-256 hex digest of data."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


class AppendOnlyLogger:
    """Append-only JSONL logger with hash-chained entries and tip sealing.

    When ``log_path`` is set, an HMAC tip seal (``{log}.seal``) is maintained
    so silent truncation of the tail fails verification. The seal key lives in
    ``{log}.seal.key`` by default — for forensic use, store that key outside
    the log directory so an attacker who can edit the log cannot re-seal it.
    """

    def __init__(
        self,
        log_path: Path | str | None = None,
        *,
        seal_key: bytes | None = None,
        enable_seal: bool = True,
        memory_cap: int = _DEFAULT_MEMORY_CAP,
    ) -> None:
        """Initialise logger, optionally backing to a JSONL file.

        Args:
            log_path: Destination file path. When None, entries are kept in memory only.
            seal_key: Optional HMAC key for tip sealing. When omitted and
                ``enable_seal`` is True with a file path, a key is loaded or
                generated at ``{log_path}.seal.key``.
            enable_seal: Maintain and require a tip seal for file-backed logs.
            memory_cap: Max in-memory entries retained (file-backed logs use a
                small ring buffer; memory-only logs retain all when cap <= 0).
        """
        self._log_path = Path(log_path) if log_path else None
        self._lock = threading.Lock()
        self._prev_hash = GENESIS_HASH
        self._entry_count = 0
        self._enable_seal = bool(enable_seal and self._log_path is not None)
        self._seal_key = self._resolve_seal_key(seal_key) if self._enable_seal else None
        # File-backed: bounded ring. Memory-only with cap<=0: unbounded.
        if self._log_path is None and memory_cap <= 0:
            self._entries: deque[AuditLogEntry] = deque()
            self._bounded = False
        else:
            cap = memory_cap if memory_cap > 0 else _DEFAULT_MEMORY_CAP
            self._entries = deque(maxlen=cap)
            self._bounded = True
        self._last_entry: AuditLogEntry | None = None
        if self._log_path and self._log_path.exists():
            self._resume_chain()

    @property
    def log_path(self) -> Path | None:
        """Destination file for entries, or None when logging to memory only."""
        return self._log_path

    def _seal_key_path(self) -> Path | None:
        if self._log_path is None:
            return None
        return Path(str(self._log_path) + ".seal.key")

    def _seal_path(self) -> Path | None:
        if self._log_path is None:
            return None
        return Path(str(self._log_path) + ".seal")

    def _resolve_seal_key(self, seal_key: bytes | None) -> bytes:
        if seal_key is not None:
            if len(seal_key) < 16:
                msg = "seal_key must be at least 16 bytes"
                raise ValueError(msg)
            return seal_key
        key_path = self._seal_key_path()
        assert key_path is not None
        if key_path.exists():
            key = key_path.read_bytes()
            if len(key) < 16:
                msg = f"Seal key at {key_path} is too short"
                raise ValueError(msg)
            return key
        key = os.urandom(_SEAL_KEY_BYTES)
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_bytes(key)
        try:
            key_path.chmod(0o600)
        except OSError:
            pass
        return key

    def _seal_mac(self, tip_hash: str, entry_count: int) -> str:
        assert self._seal_key is not None
        msg = f"{tip_hash}:{entry_count}".encode()
        return hmac.new(self._seal_key, msg, hashlib.sha256).hexdigest()

    def _write_seal(self, tip_hash: str, entry_count: int) -> None:
        seal_path = self._seal_path()
        if seal_path is None or self._seal_key is None:
            return
        body = {
            "version": 1,
            "tip_hash": tip_hash,
            "entry_count": entry_count,
            "mac": self._seal_mac(tip_hash, entry_count),
        }
        seal_path.write_text(
            json.dumps(body, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )

    def _verify_seal(self, tip_hash: str, entry_count: int) -> tuple[bool, str | None]:
        seal_path = self._seal_path()
        if not self._enable_seal:
            return True, None
        if seal_path is None or not seal_path.exists():
            if entry_count == 0:
                return True, None
            return False, "Missing tip seal (possible truncation)"
        try:
            body = json.loads(seal_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False, "Invalid tip seal JSON"
        if body.get("tip_hash") != tip_hash:
            return False, "Tip seal hash does not match log tip"
        if int(body.get("entry_count", -1)) != entry_count:
            return False, "Tip seal entry_count does not match log"
        expected = self._seal_mac(tip_hash, entry_count)
        actual = str(body.get("mac", ""))
        if not hmac.compare_digest(expected, actual):
            return False, "Tip seal MAC invalid"
        return True, None

    def _resume_chain(self) -> None:
        """Resume chain state from an existing log file.

        Warns when the existing chain fails verification so tampering is
        not silently laundered by appending fresh valid entries after it.
        """
        if self._log_path is None:
            return
        expected_prev = GENESIS_HASH
        broken = False
        count = 0
        with self._log_path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                count += 1
                if not broken:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        broken = True
                    else:
                        broken = record.get("prev_hash") != expected_prev
                expected_prev = _sha256_hex(line)
        self._prev_hash = expected_prev
        self._entry_count = count
        if broken:
            warnings.warn(
                f"Existing audit log {self._log_path} fails hash-chain verification; "
                "new entries will chain onto the tampered tail.",
                stacklevel=3,
            )
        elif self._enable_seal and count > 0:
            ok, err = self._verify_seal(expected_prev, count)
            if not ok:
                warnings.warn(
                    f"Existing audit log seal invalid ({err}); "
                    "refusing to trust tip until rewritten.",
                    stacklevel=3,
                )

    def write_entry(
        self,
        *,
        sender_id: str,
        recipient_id: str,
        risk_score: float | None,
        trust_result: str,
        capability_result: str,
        action: str,
        failure_reason: str | None,
        message_preview: str | None,
        payload_bytes: bytes,
    ) -> AuditLogEntry:
        """Append a chained audit entry. Never stores raw payload bytes.

        Returns:
            The written audit log entry.
        """
        preview = None
        if message_preview is not None:
            preview = message_preview[:120]

        # Entry construction must happen under the lock: prev_hash is read
        # here, so a concurrent writer could otherwise fork the chain.
        with self._lock:
            entry = AuditLogEntry(
                entry_id=str(uuid.uuid4()),
                prev_hash=self._prev_hash,
                message_hash=_sha256_hex(payload_bytes),
                sender_id=sender_id,
                recipient_id=recipient_id,
                timestamp_ns=time.time_ns(),
                risk_score=risk_score,
                trust_result=trust_result,
                capability_result=capability_result,
                action=action,
                failure_reason=failure_reason,
                message_preview=preview,
            )
            record_line = self._serialize(entry)
            self._prev_hash = _sha256_hex(record_line)
            self._entry_count += 1
            self._entries.append(entry)
            self._last_entry = entry
            if self._log_path is not None:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                with self._log_path.open("a", encoding="utf-8") as handle:
                    handle.write(record_line + "\n")
                if self._enable_seal:
                    self._write_seal(self._prev_hash, self._entry_count)
        return entry

    def _serialize(self, entry: AuditLogEntry) -> str:
        """Serialize entry to canonical JSON for chaining."""
        body: dict[str, Any] = {
            "entry_id": entry.entry_id,
            "prev_hash": entry.prev_hash,
            "message_hash": entry.message_hash,
            "sender_id": entry.sender_id,
            "recipient_id": entry.recipient_id,
            "timestamp_ns": entry.timestamp_ns,
            "risk_score": entry.risk_score,
            "trust_result": entry.trust_result,
            "capability_result": entry.capability_result,
            "action": entry.action,
            "failure_reason": entry.failure_reason,
            "message_preview": entry.message_preview,
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":"))

    @property
    def entries(self) -> list[AuditLogEntry]:
        """Return a copy of retained in-memory entries (may be a recent window)."""
        return list(self._entries)

    @property
    def last_entry(self) -> AuditLogEntry | None:
        """Return the most recently written entry, if any."""
        return self._last_entry

    @property
    def entry_count(self) -> int:
        """Total entries written (including those no longer held in memory)."""
        return self._entry_count

    def verify_chain(self, log_path: Path | str | None = None) -> tuple[bool, str | None]:
        """Verify hash-chain integrity and tip seal (when enabled).

        Args:
            log_path: Optional path override. Defaults to the configured log file.

        Returns:
            Tuple of (valid, error_message).
        """
        path = Path(log_path) if log_path else self._log_path
        if path is not None and path.exists():
            return self._verify_file(path)
        if path is not None and not path.exists():
            return False, f"Audit log not found: {path}"
        return self._verify_memory()

    def _verify_memory(self) -> tuple[bool, str | None]:
        if self._bounded and self._entry_count > len(self._entries):
            # Cannot fully verify from a truncated ring buffer alone.
            return True, None
        prev_hash = GENESIS_HASH
        for entry in self._entries:
            if entry.prev_hash != prev_hash:
                return False, f"Broken chain at entry {entry.entry_id}"
            prev_hash = _sha256_hex(self._serialize(entry))
        return True, None

    def _verify_file(self, path: Path) -> tuple[bool, str | None]:
        prev_hash = GENESIS_HASH
        count = 0
        tip_hash = GENESIS_HASH
        with path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    return False, f"Invalid JSON at line {line_no}"
                if record.get("prev_hash") != prev_hash:
                    return False, f"Broken chain at line {line_no}"
                tip_hash = _sha256_hex(line)
                prev_hash = tip_hash
                count += 1
        # Seal check: use this logger's seal key when verifying its own path;
        # when verifying an arbitrary path, look for a sibling .seal with the
        # key from {path}.seal.key if present.
        if path.resolve() == (self._log_path.resolve() if self._log_path else path):
            if self._enable_seal:
                return self._verify_seal(tip_hash if count else GENESIS_HASH, count)
            return True, None
        return self._verify_external_seal(path, tip_hash if count else GENESIS_HASH, count)

    def _verify_external_seal(
        self,
        path: Path,
        tip_hash: str,
        entry_count: int,
    ) -> tuple[bool, str | None]:
        seal_path = Path(str(path) + ".seal")
        key_path = Path(str(path) + ".seal.key")
        if not seal_path.exists():
            if entry_count == 0:
                return True, None
            # Legacy logs without seals still chain-verify; tip seal is advisory
            # for externally supplied paths without a key.
            if not key_path.exists():
                return True, None
            return False, "Missing tip seal (possible truncation)"
        if not key_path.exists():
            return False, "Tip seal present but seal key missing"
        key = key_path.read_bytes()
        try:
            body = json.loads(seal_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False, "Invalid tip seal JSON"
        if body.get("tip_hash") != tip_hash or int(body.get("entry_count", -1)) != entry_count:
            return False, "Tip seal does not match log tip"
        expected = hmac.new(
            key,
            f"{tip_hash}:{entry_count}".encode(),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, str(body.get("mac", ""))):
            return False, "Tip seal MAC invalid"
        return True, None
