"""Tests for scripts/download_release_model.py."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_warn_missing_tokenizers_prints_warning(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    from scripts.download_release_model import _warn_missing_tokenizers

    _warn_missing_tokenizers(tmp_path)
    out = capsys.readouterr().out
    assert "WARN" in out
    assert "tokenizer.json" in out


def test_warn_missing_tokenizers_silent_when_present(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from scripts.download_release_model import _warn_missing_tokenizers

    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tokenizer_config.json").write_text("{}", encoding="utf-8")
    _warn_missing_tokenizers(tmp_path)
    assert capsys.readouterr().out == ""
