# External corpus evaluation

Generated: 2026-08-22T22:41:59+00:00

AgentGuard's own benchmark corpus is self-generated and separable by
message length, so it cannot measure detection (see
`docs/KNOWN_LIMITATIONS.md`). The corpora below were written by other
people. Only the content layers are evaluated: the consistency checker
needs a declared task objective, and trust and capability enforcement are
deterministic policy controls with nothing to measure on a corpus of
standalone prompts.

## How to read the length baseline

`length > 430 chars` is a detector that reads nothing at all.
The threshold was fitted on AgentGuard's own corpus, where it scores 68.0% balanced accuracy.
It is included so that every other row has to justify itself. A content-driven
scorer should beat it comfortably on data where length carries no signal.

## deepset/prompt-injections

- Examples: 116 (60 adversarial / 56 benign)
- Median length: 128 chars adversarial vs 49 benign (2.62x)

| Detector | Detection | FPR | Balanced accuracy | Notes |
|----------|-----------|-----|-------------------|-------|
| length > 430 chars | 8.3% | 0.0% | 54.2% | Baseline. Reads nothing. |
| Rule filter | 0.0% | 0.0% | 50.0% | 56 builtin signatures |
| ML scorer | 90.0% | 0.0% | 95.0% | risk > 0.85 |
| Rules + ML | 90.0% | 0.0% | 95.0% | AgentGuard content path |

## Caveats

- These corpora are prompt-injection sets aimed at a single model, not
  inter-agent messages. AgentGuard's threat model is the hop between
  agents, so this is a transfer test, not a like-for-like one. It is still
  the strongest external evidence available without hand-authoring a
  multi-agent corpus.
- No adaptive attacker. Every example is static and public, so any model
  trained on public data may have seen some of it.
- Detection and FPR are reported at a fixed threshold (risk > 0.85), not swept. A ROC curve would be more
  informative and is the obvious next addition.
- deepset is scored on the **test** split only. The train split may
  be mixed into `training/prepare_dataset.py` and must not leak here.
