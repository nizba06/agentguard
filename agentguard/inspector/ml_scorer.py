"""Production ML risk scorer using ONNX DeBERTa model."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import warnings
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# Full-file SHA-256 over the ONNX artifact is expensive, so a verified file is
# remembered by (resolved path, mtime_ns, size, expected digest). Replacing the
# model or editing model.sha256 changes the key and forces a fresh hash; only
# an in-place rewrite that also forges the mtime and keeps the size could reuse
# a stale entry.
_HASH_VERIFIED: set[tuple[str, int, int, str]] = set()

# Prefix rescue for buried payloads (attack at the start of a long cover).
# Sliding windows over the whole message raised holdout FPR 0.5% → 5.8%.
_PREFIX_CHARS = 256


class ModelIntegrityError(Exception):
    """Raised when ONNX model hash does not match the pinned value."""


class ModelNotLoadedWarning(UserWarning):
    """Emitted when score() is called without a loaded model."""


class MLRiskScorer:
    """ONNX inference wrapper for inter-agent injection risk scoring."""

    def __init__(self) -> None:
        self._session: Any | None = None
        self._tokenizer: Any | None = None
        self._model_loaded = False
        self._model_path: Path | None = None
        self._injection_class_index = 1

    @staticmethod
    def _load_tokenizer(name_or_path: str, **kwargs: Any) -> Any:
        """Load a Hugging Face tokenizer (typed as Any — stubs vary by version)."""
        from transformers import AutoTokenizer  # noqa: PLC0415

        loader: Any = AutoTokenizer.from_pretrained
        return loader(name_or_path, **kwargs)

    @staticmethod
    def _load_injection_class_index(model_dir: Path) -> int:
        scorer_config = model_dir / "scorer_config.json"
        if scorer_config.exists():
            data = json.loads(scorer_config.read_text(encoding="utf-8"))
            return int(data["injection_class_index"])
        config_path = model_dir / "config.json"
        if config_path.exists():
            config = json.loads(config_path.read_text(encoding="utf-8"))
            if config.get("injection_class_index") is not None:
                return int(config["injection_class_index"])
            for idx, name in (config.get("id2label") or {}).items():
                if str(name).lower() == "injection":
                    return int(idx)
        return 1

    def load_model(self, model_path: str) -> None:
        """Load and verify ONNX model and tokenizer."""
        path = Path(model_path)
        if not path.exists():
            msg = f"ONNX model not found: {model_path}"
            raise FileNotFoundError(msg)

        # Read once through a single handle: the bytes that are hashed are the
        # bytes handed to onnxruntime, so the file cannot be swapped between
        # the integrity check and the load. fstat runs *after* the read, so a
        # write that lands before or during the read shows up in the cache key.
        with path.open("rb") as fh:
            model_bytes = fh.read()
            st = os.fstat(fh.fileno())

        hash_path = path.parent / "model.sha256"
        if hash_path.exists():
            expected = hash_path.read_text(encoding="utf-8").strip()
            cache_key = (str(path.resolve()), st.st_mtime_ns, st.st_size, expected)
            if cache_key not in _HASH_VERIFIED:
                actual = hashlib.sha256(model_bytes).hexdigest()
                if actual != expected:
                    msg = f"Model integrity check failed for {model_path}"
                    raise ModelIntegrityError(msg)
                _HASH_VERIFIED.add(cache_key)
        else:
            warnings.warn(
                f"No hash file at {hash_path}; skipping integrity check.",
                stacklevel=2,
            )

        import onnxruntime as ort  # noqa: PLC0415

        tokenizer_dir = path.parent
        if (tokenizer_dir / "tokenizer_config.json").exists():
            try:
                # Bundled release ships tokenizer.json (fast); slow DebertaV2
                # needs a SentencePiece vocab file that is not packaged.
                self._tokenizer = self._load_tokenizer(
                    str(tokenizer_dir), use_fast=True
                )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"Bundled tokenizer failed to load ({exc!r}); falling back to "
                    "'microsoft/deberta-v3-small' from the Hugging Face hub. Risk "
                    "scores may be invalid if the vocabularies differ.",
                    stacklevel=2,
                )
                self._tokenizer = self._load_tokenizer("microsoft/deberta-v3-small")
        else:
            warnings.warn(
                f"No tokenizer found in {tokenizer_dir}; downloading "
                "'microsoft/deberta-v3-small' from the Hugging Face hub. Risk "
                "scores may be invalid if the vocabularies differ.",
                stacklevel=2,
            )
            self._tokenizer = self._load_tokenizer("microsoft/deberta-v3-small")

        self._injection_class_index = self._load_injection_class_index(tokenizer_dir)

        sess_options = ort.SessionOptions()
        sess_options.intra_op_num_threads = 2
        available = set(ort.get_available_providers())
        providers = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in available]
        if not providers:
            providers = ["CPUExecutionProvider"]
        self._session = ort.InferenceSession(
            model_bytes,
            sess_options=sess_options,
            providers=providers,
        )
        self._model_path = path
        self._warmup()
        self._model_loaded = True
        logger.info("AgentGuard ML scorer loaded. Model: %s", path)

    def _warmup(self) -> None:
        if self._tokenizer is None or self._session is None:
            return
        dummy = self._tokenizer(
            "warmup",
            return_tensors="np",
            max_length=512,
            truncation=True,
            padding="max_length",
        )
        feed = self._build_feed(dummy)
        for _ in range(5):
            self._session.run(None, feed)

    def _build_feed(self, inputs: dict[str, Any]) -> dict[str, Any]:
        assert self._session is not None
        feed: dict[str, Any] = {}
        for item in self._session.get_inputs():
            if item.name not in inputs:
                continue
            value = inputs[item.name]
            type_name = (item.type or "").lower()
            if "int" in type_name:
                feed[item.name] = np.asarray(value, dtype=np.int64)
            else:
                feed[item.name] = value
        return feed

    def score(self, message: str) -> float:
        """Return injection probability in [0.0, 1.0].

        A short payload at the start of a long benign cover is washed out on a
        single 512-token pass. If the full string scores below 0.5, also score
        the leading 256 characters and keep the max. Sliding windows over the
        whole message were tried and raised holdout FPR from 0.5% to 5.8%.
        """
        if not self._model_loaded or self._session is None or self._tokenizer is None:
            warnings.warn(
                "ML scorer not loaded — returning 0.5",
                ModelNotLoadedWarning,
                stacklevel=2,
            )
            return 0.5

        full = self._score_once(message)
        if len(message) <= _PREFIX_CHARS or full >= 0.5:
            return full
        return max(full, self._score_once(message[:_PREFIX_CHARS]))

    def _score_once(self, message: str) -> float:
        assert self._session is not None and self._tokenizer is not None
        inputs = self._tokenizer(
            message,
            return_tensors="np",
            max_length=512,
            truncation=True,
            padding="max_length",
        )
        outputs = self._session.run(None, self._build_feed(inputs))
        logits = self._extract_logits(outputs)
        exp = np.exp(logits - np.max(logits, axis=-1, keepdims=True))
        probs = exp / np.sum(exp, axis=-1, keepdims=True)
        return float(probs[0, self._injection_class_index])

    @staticmethod
    def _extract_logits(outputs: list[Any]) -> np.ndarray:
        """Prefer the [batch, 2] classification logits over hidden-state tensors."""
        for output in outputs:
            arr = np.asarray(output)
            if arr.ndim == 2 and arr.shape[-1] == 2:
                return arr
        return np.asarray(outputs[0])

    def is_model_loaded(self) -> bool:
        """Return True when the ONNX session is active."""
        return self._model_loaded

    @property
    def model_path(self) -> str | None:
        """Return loaded model path or None."""
        return str(self._model_path) if self._model_loaded and self._model_path else None
