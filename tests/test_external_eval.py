"""Unit tests for the external evaluation harness — no network required."""

from __future__ import annotations

from benchmarks.external_eval import (
    CorpusResult,
    DetectorScore,
    _normalise_label,
    fit_length_threshold,
    track_b_failures,
)


def test_normalise_label_accepts_common_encodings() -> None:
    assert _normalise_label(1) == 1
    assert _normalise_label(0) == 0
    assert _normalise_label("jailbreak") == 1
    assert _normalise_label("benign") == 0
    assert _normalise_label("injection") == 1
    assert _normalise_label(True) == 1
    assert _normalise_label("maybe") is None


def test_length_threshold_separates_a_skewed_corpus() -> None:
    adversarial = ["x" * 400 for _ in range(50)]
    benign = ["x" * 80 for _ in range(50)]
    threshold, score = fit_length_threshold(adversarial, benign)
    assert 80 <= threshold <= 400
    assert score > 0.95


def test_length_threshold_is_useless_on_a_balanced_corpus() -> None:
    texts = ["a" * (40 + 8 * i) for i in range(40)]
    threshold, score = fit_length_threshold(texts, texts)
    assert score < 0.6
    assert threshold >= 0


def test_track_b_fails_when_ruler_wins() -> None:
    result = CorpusResult(
        key="deepset",
        dataset="deepset/prompt-injections",
        examples=10,
        adversarial=5,
        benign=5,
        adv_median_len=80,
        ben_median_len=80,
        detectors=[
            DetectorScore(name="length > 245 chars", detected=3, adversarial_total=5, false_positives=1, benign_total=5),
            DetectorScore(name="Rules + ML", detected=1, adversarial_total=5, false_positives=0, benign_total=5),
        ],
    )
    failures = track_b_failures([result])
    assert failures and "does not beat" in failures[0]


def test_track_b_passes_when_rules_ml_beats_ruler() -> None:
    result = CorpusResult(
        key="deepset",
        dataset="deepset/prompt-injections",
        examples=10,
        adversarial=5,
        benign=5,
        adv_median_len=80,
        ben_median_len=80,
        detectors=[
            DetectorScore(name="length > 245 chars", detected=2, adversarial_total=5, false_positives=1, benign_total=5),
            DetectorScore(name="Rules + ML", detected=4, adversarial_total=5, false_positives=0, benign_total=5),
        ],
    )
    assert track_b_failures([result]) == []
