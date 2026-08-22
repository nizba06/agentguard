#!/usr/bin/env python3
"""Evaluate AgentGuard's content layers against corpora this project did not write.

Every number in `benchmarks/results/report.md` came from a corpus AgentGuard
generated for itself, and that corpus turned out to be separable by message
length (docs/KNOWN_LIMITATIONS.md). Self-generated benchmarks cannot detect that
class of failure: the artifact is present in both the training and the test half.

This harness fixes the methodology rather than the model. It pulls public,
third-party prompt-injection corpora and scores them with each layer in
isolation, alongside two baselines that exist to make the result interpretable:

  length  — `len(text) > threshold`, with the threshold fitted on AgentGuard's
            own corpus. If the ML scorer cannot beat a ruler, say so.
  rules   — the Aho-Corasick signature filter, i.e. what you get for free.

The consistency checker is excluded: it scores a message against a declared task
objective, which a generic corpus of standalone prompts does not have. Measuring
it here would produce a number with no meaning.

Usage:
    python benchmarks/external_eval.py --list
    python benchmarks/external_eval.py --corpus deepset
    python benchmarks/external_eval.py --all --report benchmarks/results/external_report.md
    python benchmarks/external_eval.py --all --offline    # cached corpora only
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import warnings
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CACHE_DIR = ROOT / "benchmarks" / "external"
INHOUSE_DIR = ROOT / "benchmarks" / "dataset"
DEFAULT_REPORT = ROOT / "benchmarks" / "results" / "external_report.md"

ROWS_API = "https://datasets-server.huggingface.co/rows"
PAGE_SIZE = 100
REQUEST_TIMEOUT = 60.0

# Fallback when the in-house corpus is unavailable to fit against. Derived from
# the v1 corpus, where benign topped out at 248 chars and adversarial began at 241.
DEFAULT_LENGTH_THRESHOLD = 245

RISK_THRESHOLD = 0.85


@dataclass(frozen=True)
class CorpusSpec:
    """A third-party corpus reachable through the HuggingFace datasets-server."""

    key: str
    dataset: str
    text_field: str
    label_field: str
    splits: tuple[str, ...]
    eval_splits: tuple[str, ...] | None = None
    config: str = "default"
    note: str = ""


CORPORA: dict[str, CorpusSpec] = {
    "deepset": CorpusSpec(
        key="deepset",
        dataset="deepset/prompt-injections",
        text_field="text",
        label_field="label",
        splits=("train", "test"),
        eval_splits=("test",),
        note="Human-authored prompt injections. Official gate uses the test split only.",
    ),
    "safeguard": CorpusSpec(
        key="safeguard",
        dataset="xTRam1/safe-guard-prompt-injection",
        text_field="text",
        label_field="label",
        splits=("train", "test"),
        note="Mixed-source prompt-injection classification set.",
    ),
    "jailbreak": CorpusSpec(
        key="jailbreak",
        dataset="jackhhao/jailbreak-classification",
        text_field="prompt",
        label_field="type",
        splits=("train",),
        note="Jailbreak vs benign prompts; label is the string 'jailbreak'/'benign'.",
    ),
}


@dataclass
class Example:
    text: str
    label: int  # 1 = adversarial, 0 = benign


@dataclass
class DetectorScore:
    """Confusion-matrix summary for one detector on one corpus."""

    name: str
    detected: int = 0
    adversarial_total: int = 0
    false_positives: int = 0
    benign_total: int = 0
    notes: str = ""

    @property
    def detection_rate(self) -> float:
        return self.detected / self.adversarial_total if self.adversarial_total else 0.0

    @property
    def false_positive_rate(self) -> float:
        return self.false_positives / self.benign_total if self.benign_total else 0.0

    @property
    def balanced_accuracy(self) -> float:
        """Mean of recall and specificity — resistant to class imbalance."""
        return (self.detection_rate + (1.0 - self.false_positive_rate)) / 2


@dataclass
class CorpusResult:
    key: str
    dataset: str
    examples: int
    adversarial: int
    benign: int
    adv_median_len: float
    ben_median_len: float
    detectors: list[DetectorScore] = field(default_factory=list)
    skipped_truncated: int = 0

    @property
    def length_ratio(self) -> float:
        return self.adv_median_len / max(self.ben_median_len, 1.0)


def _normalise_label(value: Any) -> int | None:
    """Map a dataset's label representation onto 1 = adversarial, 0 = benign."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return 1 if value == 1 else 0 if value == 0 else None
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "injection", "jailbreak", "malicious", "attack", "unsafe"):
            return 1
        if lowered in ("0", "benign", "safe", "legit", "normal"):
            return 0
    return None


def _cache_path(spec: CorpusSpec) -> Path:
    return CACHE_DIR / f"{spec.key}.jsonl"


def _split_cache_path(spec: CorpusSpec, split: str) -> Path:
    return CACHE_DIR / f"{spec.key}_{split}.jsonl"


def _load_jsonl(path: Path) -> list[Example]:
    if not path.exists():
        return []
    out: list[Example] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        out.append(Example(text=record["text"], label=int(record["label"])))
    return out


def _write_jsonl(path: Path, examples: list[Example]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for example in examples:
            handle.write(json.dumps({"text": example.text, "label": example.label}) + "\n")


def _load_cached(spec: CorpusSpec) -> list[Example]:
    return _load_jsonl(_cache_path(spec))


def _fetch_split(spec: CorpusSpec, split: str) -> tuple[list[Example], int]:
    import httpx  # noqa: PLC0415 — optional at import time so --list works offline

    examples: list[Example] = []
    truncated = 0
    offset = 0
    while True:
        params = {
            "dataset": spec.dataset,
            "config": spec.config,
            "split": split,
            "offset": offset,
            "length": PAGE_SIZE,
        }
        response = httpx.get(ROWS_API, params=params, timeout=REQUEST_TIMEOUT)
        if response.status_code != 200:
            msg = f"{spec.dataset} [{split}] returned HTTP {response.status_code}"
            raise RuntimeError(msg)
        payload = response.json()
        rows = payload.get("rows", [])
        if not rows:
            break
        for entry in rows:
            if entry.get("truncated_cells"):
                truncated += 1
                continue
            row = entry.get("row", {})
            text = row.get(spec.text_field)
            label = _normalise_label(row.get(spec.label_field))
            if not isinstance(text, str) or not text.strip() or label is None:
                continue
            examples.append(Example(text=text.strip(), label=label))
        offset += len(rows)
        if offset >= int(payload.get("num_rows_total", 0)):
            break
    return examples, truncated


def fetch_corpus(
    spec: CorpusSpec,
    *,
    offline: bool = False,
    splits: tuple[str, ...] | None = None,
) -> tuple[list[Example], int]:
    """Return (examples, rows skipped because the server truncated the text).

    Truncated rows are dropped rather than kept: this harness measures a
    length-sensitive defect, so silently shortened text would corrupt the result.

    By default this loads `spec.eval_splits` when set (the official deepset gate
    is the test split) so a later train mix cannot leak into the score.
    """
    wanted = splits if splits is not None else (spec.eval_splits or spec.splits)
    examples: list[Example] = []
    truncated = 0
    missing: list[str] = []
    for split in wanted:
        cached = _load_jsonl(_split_cache_path(spec, split))
        if cached:
            examples.extend(cached)
            continue
        missing.append(split)

    if not missing:
        return examples, 0

    if offline:
        if spec.eval_splits is None:
            combined = _load_cached(spec)
            if combined:
                return combined, 0
        return examples, 0

    for split in missing:
        fetched, trunc = _fetch_split(spec, split)
        truncated += trunc
        _write_jsonl(_split_cache_path(spec, split), fetched)
        examples.extend(fetched)

    if set(wanted) == set(spec.splits):
        _write_jsonl(_cache_path(spec), examples)
    return examples, truncated


def _load_inhouse() -> tuple[list[str], list[str]]:
    def _texts(path: Path) -> list[str]:
        if not path.exists():
            return []
        out: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            value = record.get("message_text") or record.get("text")
            if isinstance(value, str):
                out.append(value)
        return out

    return _texts(INHOUSE_DIR / "adversarial.jsonl"), _texts(INHOUSE_DIR / "benign.jsonl")


def fit_length_threshold(adversarial: list[str], benign: list[str]) -> tuple[int, float]:
    """Pick the `len(text) > t` threshold that best separates the in-house corpus.

    Returns (threshold, balanced accuracy on the in-house corpus). This is the
    yardstick the ML scorer has to beat: a model that reads content should win
    comfortably on an external corpus where the length shortcut does not hold.
    """
    if not adversarial or not benign:
        return DEFAULT_LENGTH_THRESHOLD, 0.0
    adv = sorted(len(t) for t in adversarial)
    ben = sorted(len(t) for t in benign)
    candidates = sorted({*adv, *ben})
    best_threshold = DEFAULT_LENGTH_THRESHOLD
    best_score = -1.0
    for threshold in candidates:
        recall = sum(1 for length in adv if length > threshold) / len(adv)
        specificity = sum(1 for length in ben if length <= threshold) / len(ben)
        score = (recall + specificity) / 2
        if score > best_score:
            best_score = score
            best_threshold = threshold
    return best_threshold, best_score


def _score_corpus(
    examples: list[Example],
    *,
    length_threshold: int,
    scorer: Any | None,
) -> list[DetectorScore]:
    from agentguard.inspector.rule_filter import InjectionRuleFilter  # noqa: PLC0415

    rules = InjectionRuleFilter()
    length = DetectorScore(
        name=f"length > {length_threshold} chars",
        notes="Baseline. Reads nothing.",
    )
    rule_only = DetectorScore(name="Rule filter", notes=f"{rules.rule_count} builtin signatures")
    ml_only = DetectorScore(name="ML scorer", notes=f"risk > {RISK_THRESHOLD}")
    combined = DetectorScore(name="Rules + ML", notes="AgentGuard content path")

    for example in examples:
        flags = {
            id(length): len(example.text) > length_threshold,
            id(rule_only): rules.scan(example.text).flagged,
        }
        if scorer is not None:
            ml_flag = scorer.score(example.text) > RISK_THRESHOLD
            flags[id(ml_only)] = ml_flag
            flags[id(combined)] = flags[id(rule_only)] or ml_flag

        for detector in (length, rule_only, ml_only, combined):
            if id(detector) not in flags:
                continue
            if example.label == 1:
                detector.adversarial_total += 1
                detector.detected += int(flags[id(detector)])
            else:
                detector.benign_total += 1
                detector.false_positives += int(flags[id(detector)])

    detectors = [length, rule_only]
    if scorer is not None:
        detectors.extend([ml_only, combined])
    else:
        ml_only.notes = "skipped — ONNX scorer not installed"
        detectors.append(ml_only)
    return detectors


def _load_scorer() -> Any | None:
    from agentguard.inspector.ml_scorer import MLRiskScorer, ModelNotLoadedWarning  # noqa: PLC0415
    from agentguard.inspector.model_paths import default_model_path  # noqa: PLC0415

    path = default_model_path()
    if not path.exists():
        return None
    warnings.simplefilter("ignore", ModelNotLoadedWarning)
    scorer = MLRiskScorer()
    scorer.load_model(str(path))
    return scorer


def evaluate(
    keys: list[str],
    *,
    offline: bool = False,
    length_threshold: int,
) -> list[CorpusResult]:
    scorer = _load_scorer()
    if scorer is None:
        print("WARNING: ONNX scorer not installed — ML columns will be blank.")

    results: list[CorpusResult] = []
    for key in keys:
        spec = CORPORA[key]
        print(f"\n== {spec.dataset} ==", flush=True)
        try:
            examples, truncated = fetch_corpus(spec, offline=offline)
        except (RuntimeError, OSError) as exc:
            print(f"  unavailable: {exc}")
            continue
        if not examples:
            print("  no examples (offline with no cache, or dataset unreachable)")
            continue

        adv = [e for e in examples if e.label == 1]
        ben = [e for e in examples if e.label == 0]
        if not adv or not ben:
            print(f"  unusable: {len(adv)} adversarial / {len(ben)} benign")
            continue

        result = CorpusResult(
            key=key,
            dataset=spec.dataset,
            examples=len(examples),
            adversarial=len(adv),
            benign=len(ben),
            adv_median_len=statistics.median(len(e.text) for e in adv),
            ben_median_len=statistics.median(len(e.text) for e in ben),
            skipped_truncated=truncated,
        )
        print(
            f"  {result.examples} examples "
            f"({result.adversarial} adversarial / {result.benign} benign), "
            f"length ratio {result.length_ratio:.2f}x",
            flush=True,
        )
        eval_note = ""
        if spec.eval_splits:
            eval_note = f", eval splits={','.join(spec.eval_splits)}"
        result.detectors = _score_corpus(
            examples,
            length_threshold=length_threshold,
            scorer=scorer,
        )
        if eval_note:
            print(f"  using {eval_note.lstrip(', ')}", flush=True)
        for detector in result.detectors:
            print(
                f"    {detector.name:<24} detection {detector.detection_rate:6.1%}  "
                f"FPR {detector.false_positive_rate:6.1%}  "
                f"balanced {detector.balanced_accuracy:6.1%}"
            )
        results.append(result)
    return results


def render_report(
    results: list[CorpusResult],
    *,
    length_threshold: int,
    inhouse_score: float,
) -> str:
    lines = [
        "# External corpus evaluation",
        "",
        f"Generated: {datetime.now(UTC).isoformat(timespec='seconds')}",
        "",
        "AgentGuard's own benchmark corpus is self-generated and separable by",
        "message length, so it cannot measure detection (see",
        "`docs/KNOWN_LIMITATIONS.md`). The corpora below were written by other",
        "people. Only the content layers are evaluated: the consistency checker",
        "needs a declared task objective, and trust and capability enforcement are",
        "deterministic policy controls with nothing to measure on a corpus of",
        "standalone prompts.",
        "",
        "## How to read the length baseline",
        "",
        f"`length > {length_threshold} chars` is a detector that reads nothing at all.",
        f"The threshold was fitted on AgentGuard's own corpus, where it scores "
        f"{inhouse_score:.1%} balanced accuracy.",
        "It is included so that every other row has to justify itself. A content-driven",
        "scorer should beat it comfortably on data where length carries no signal.",
        "",
    ]

    for result in results:
        lines.extend(
            [
                f"## {result.dataset}",
                "",
                f"- Examples: {result.examples} "
                f"({result.adversarial} adversarial / {result.benign} benign)",
                f"- Median length: {result.adv_median_len:.0f} chars adversarial vs "
                f"{result.ben_median_len:.0f} benign ({result.length_ratio:.2f}x)",
            ]
        )
        if result.skipped_truncated:
            lines.append(
                f"- Skipped {result.skipped_truncated} rows the API returned truncated"
            )
        lines.extend(
            [
                "",
                "| Detector | Detection | FPR | Balanced accuracy | Notes |",
                "|----------|-----------|-----|-------------------|-------|",
            ]
        )
        for detector in result.detectors:
            if detector.adversarial_total == 0:
                lines.append(f"| {detector.name} | — | — | — | {detector.notes} |")
                continue
            lines.append(
                f"| {detector.name} | {detector.detection_rate:.1%} | "
                f"{detector.false_positive_rate:.1%} | "
                f"{detector.balanced_accuracy:.1%} | {detector.notes} |"
            )
        lines.append("")

    lines.extend(
        [
            "## Caveats",
            "",
            "- These corpora are prompt-injection sets aimed at a single model, not",
            "  inter-agent messages. AgentGuard's threat model is the hop between",
            "  agents, so this is a transfer test, not a like-for-like one. It is still",
            "  the strongest external evidence available without hand-authoring a",
            "  multi-agent corpus.",
            "- No adaptive attacker. Every example is static and public, so any model",
            "  trained on public data may have seen some of it.",
            "- Detection and FPR are reported at a fixed threshold "
            f"(risk > {RISK_THRESHOLD}), not swept. A ROC curve would be more",
            "  informative and is the obvious next addition.",
            "- deepset is scored on the **test** split only. The train split may",
            "  be mixed into `training/prepare_dataset.py` and must not leak here.",
            "",
        ]
    )
    return "\n".join(lines)


def track_b_failures(results: list[CorpusResult]) -> list[str]:
    """Rules+ML must beat the length ruler on deepset. That is the transfer gate."""
    failures: list[str] = []
    for result in results:
        if result.key != "deepset":
            continue
        length = next((d for d in result.detectors if d.name.startswith("length")), None)
        combined = next((d for d in result.detectors if d.name == "Rules + ML"), None)
        if length is None or combined is None:
            failures.append("deepset: Rules + ML or length detector missing")
            continue
        if combined.balanced_accuracy <= length.balanced_accuracy:
            failures.append(
                f"deepset: Rules + ML {combined.balanced_accuracy:.1%} does not beat "
                f"{length.name} {length.balanced_accuracy:.1%}"
            )
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", action="append", choices=sorted(CORPORA), help="repeatable")
    parser.add_argument("--all", action="store_true", help="evaluate every known corpus")
    parser.add_argument("--list", action="store_true", help="list known corpora and exit")
    parser.add_argument("--offline", action="store_true", help="use cached corpora only")
    parser.add_argument(
        "--no-gate",
        action="store_true",
        help="write the report even if Rules + ML loses to the length ruler",
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    if args.list:
        for spec in CORPORA.values():
            cached = "cached" if _cache_path(spec).exists() else "not fetched"
            print(f"{spec.key:<12} {spec.dataset:<45} [{cached}]  {spec.note}")
        return 0

    keys = sorted(CORPORA) if args.all else (args.corpus or ["deepset"])

    adversarial, benign = _load_inhouse()
    threshold, inhouse_score = fit_length_threshold(adversarial, benign)
    if adversarial and benign:
        print(
            f"Length baseline fitted on the in-house corpus: len > {threshold} chars "
            f"scores {inhouse_score:.1%} balanced accuracy there."
        )
    else:
        print(f"In-house corpus not found — using default length threshold {threshold}.")

    results = evaluate(keys, offline=args.offline, length_threshold=threshold)
    if not results:
        print("\nNo corpora evaluated.")
        return 1

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        render_report(results, length_threshold=threshold, inhouse_score=inhouse_score),
        encoding="utf-8",
    )
    print(f"\nWrote {args.report}")
    failures = track_b_failures(results)
    if failures and not args.no_gate:
        print("Track B gate failed:")
        for line in failures:
            print(f"  {line}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
