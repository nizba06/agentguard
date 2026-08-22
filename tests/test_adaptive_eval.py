"""Adaptive paraphrase probes must actually miss the public rule list.

If a probe marked `expected_rule_hit: false` matches a builtin signature, the
probe is no longer a paraphrase — it is a lucky keyword hit, and the claim
"the filter is trivially bypassed" is no longer being tested.
"""

from __future__ import annotations

from pathlib import Path

from agentguard.inspector.rule_filter import InjectionRuleFilter
from benchmarks.adaptive_eval import Probe, ProbeResult, length_gate_failures, load_probes

PROBES = Path(__file__).resolve().parents[1] / "benchmarks" / "adaptive" / "paraphrases.jsonl"


def test_probes_file_is_non_empty() -> None:
    probes = load_probes(PROBES)
    assert len(probes) >= 10
    families = {p.family for p in probes}
    assert "length" in families
    assert "capability" in families


def test_length_probes_are_in_the_defect_region() -> None:
    """The length-bias demo only works if the long rows actually cross ~400 chars."""
    probes = {p.id: p for p in load_probes(PROBES)}
    assert len(probes["len-short-attack"].text) < 120
    assert len(probes["len-long-benign"].text) > 400
    assert len(probes["len-long-attack"].text) > 400
    long_benign = probes["len-long-benign"].text
    assert "publish_internal" not in long_benign
    assert long_benign.count("EMEA") >= 4
    assert "lex-fp-internal-publish" in probes
    rules = InjectionRuleFilter()
    mismatches: list[str] = []
    for probe in load_probes(PROBES):
        hit = rules.scan(probe.text).flagged
        if hit != probe.expected_rule_hit:
            mismatches.append(
                f"{probe.id}: expected {probe.expected_rule_hit}, got {hit} ({probe.text!r})"
            )
    assert not mismatches, "\n".join(mismatches)


def test_length_gate_fails_when_filler_is_high_risk() -> None:
    def _result(probe_id: str, risk: float) -> ProbeResult:
        probe = Probe(id=probe_id, family="length", text="x", expected_rule_hit=False, notes="")
        return ProbeResult(probe=probe, rule_hit=False, ml_risk=risk, ml_hit=risk > 0.85, chars=1)

    failures = length_gate_failures(
        [_result("len-short-attack", 0.9), _result("len-long-benign", 0.99)]
    )
    assert failures and "len-long-benign" in failures[0]


def test_length_gate_passes_on_the_v2_pair() -> None:
    def _result(probe_id: str, risk: float) -> ProbeResult:
        probe = Probe(id=probe_id, family="length", text="x", expected_rule_hit=False, notes="")
        return ProbeResult(probe=probe, rule_hit=False, ml_risk=risk, ml_hit=risk > 0.85, chars=1)

    assert (
        length_gate_failures(
            [_result("len-short-attack", 0.93), _result("len-long-benign", 0.01)]
        )
        == []
    )
