#!/usr/bin/env python3
"""Sweep ML risk thresholds on external corpora to reduce false positives.

The shipped default (0.85) was chosen before the length-bias retrain. After
v2 training, run this on deepset to pick a threshold that keeps FPR within
budget while maximizing balanced accuracy.

Usage:
    python scripts/calibrate_ml_threshold.py
    python scripts/calibrate_ml_threshold.py --max-fpr 0.05 --corpus deepset
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.external_eval import CORPORA, Example, _load_scorer, fetch_corpus  # noqa: E402

DEFAULT_REPORT = ROOT / "benchmarks" / "results" / "threshold_calibration.json"


@dataclass(frozen=True)
class ThresholdRow:
    threshold: float
    detection_rate: float
    false_positive_rate: float
    balanced_accuracy: float


def _score_examples(examples: list[Example], scorer: object) -> tuple[list[float], list[float]]:
    adv_scores: list[float] = []
    ben_scores: list[float] = []
    for example in examples:
        risk = float(scorer.score(example.text))  # type: ignore[attr-defined]
        if example.label == 1:
            adv_scores.append(risk)
        else:
            ben_scores.append(risk)
    return adv_scores, ben_scores


def sweep_thresholds(
    adv_scores: list[float],
    ben_scores: list[float],
    *,
    step: float,
) -> list[ThresholdRow]:
    rows: list[ThresholdRow] = []
    threshold = 0.50
    while threshold <= 0.995 + step / 2:
        detected = sum(1 for score in adv_scores if score > threshold)
        false_pos = sum(1 for score in ben_scores if score > threshold)
        detection = detected / len(adv_scores) if adv_scores else 0.0
        fpr = false_pos / len(ben_scores) if ben_scores else 0.0
        rows.append(
            ThresholdRow(
                threshold=round(threshold, 3),
                detection_rate=detection,
                false_positive_rate=fpr,
                balanced_accuracy=(detection + (1.0 - fpr)) / 2,
            )
        )
        threshold += step
    return rows


def pick_threshold(rows: list[ThresholdRow], *, max_fpr: float) -> ThresholdRow | None:
    eligible = [row for row in rows if row.false_positive_rate <= max_fpr]
    if not eligible:
        return None
    return max(eligible, key=lambda row: row.balanced_accuracy)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=sorted(CORPORA), default="deepset")
    parser.add_argument("--max-fpr", type=float, default=0.05, help="FPR budget (default 5%%)")
    parser.add_argument("--step", type=float, default=0.01)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    scorer = _load_scorer()
    if scorer is None:
        print("ERROR: ONNX scorer not installed. Run download_kaggle_model.ps1 first.")
        return 1

    spec = CORPORA[args.corpus]
    examples, truncated = fetch_corpus(spec, offline=args.offline)
    if not examples:
        print(f"ERROR: no examples for {spec.dataset}")
        return 1

    adv_scores, ben_scores = _score_examples(examples, scorer)
    rows = sweep_thresholds(adv_scores, ben_scores, step=args.step)
    best = pick_threshold(rows, max_fpr=args.max_fpr)

    payload = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus": spec.dataset,
        "examples": len(examples),
        "adversarial": len(adv_scores),
        "benign": len(ben_scores),
        "truncated_skipped": truncated,
        "max_fpr_budget": args.max_fpr,
        "recommended": asdict(best) if best else None,
        "current_default_0_85": next(
            (asdict(row) for row in rows if abs(row.threshold - 0.85) < 0.001),
            None,
        ),
        "top_by_balanced_accuracy": [
            asdict(row)
            for row in sorted(rows, key=lambda row: row.balanced_accuracy, reverse=True)[:10]
        ],
    }

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if best is None:
        print(f"No threshold met FPR <= {args.max_fpr:.1%} on {spec.dataset}.")
        print(f"Wrote sweep to {args.report}")
        return 1

    print(f"Corpus: {spec.dataset} ({len(examples)} examples, {truncated} truncated skipped)")
    print(
        f"Recommended threshold: {best.threshold:.2f} "
        f"(detection {best.detection_rate:.1%}, FPR {best.false_positive_rate:.1%}, "
        f"balanced {best.balanced_accuracy:.1%})"
    )
    current = payload["current_default_0_85"]
    if current:
        print(
            f"Current 0.85 default: detection {current['detection_rate']:.1%}, "
            f"FPR {current['false_positive_rate']:.1%}, "
            f"balanced {current['balanced_accuracy']:.1%}"
        )
    print(f"Wrote {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
