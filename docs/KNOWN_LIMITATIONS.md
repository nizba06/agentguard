# Known limitations

What AgentGuard demonstrably does, what it does not, and which numbers
to quote. Last verified: 2026-08-22, against the **v27** ONNX scorer in
this workspace (Kaggle kernel
`nizbau/agentguard-deberta-risk-scorer-training`).

These weights ship with package **1.2.0** and GitHub release **v1.2.0**.
Install via `pip install inter-agent-guard` and
`python scripts/download_release_model.py`, or use the release assets directly.

---

## 1. What to quote

**Quote this:** on `deepset/prompt-injections` **test** (116 rows; train
split used in training, test held out), Rules + ML at risk > 0.85:

| Detector | Detection | FPR | Balanced accuracy |
|----------|-----------|-----|-------------------|
| `length > 430` (reads nothing) | 8.3% | 0.0% | 54.2% |
| Rules + ML | **90.0%** | **0.0%** | **95.0%** |

That is a transfer test on standalone prompt injections, not a
like-for-like inter-agent corpus. Reproduce with:

```powershell
py -3.12 benchmarks/external_eval.py --corpus deepset --offline
```

**Do not quote these as general detection:**

| Number | Why |
|--------|-----|
| In-house holdout **92.0% / 0.3% FPR** | Same Claude generator as training. In-distribution only. |
| Withdrawn v1 holdout **99.4% / 0.0%** | That scorer classified on message length. |
| `jackhhao/jailbreak-classification` **100% / 92.6% FPR** | 7× length-skewed corpus. The model is fire-happy there. Not a ship gate. |

---

## 2. What the current scorer does

Prefix scoring (also score the first 256 characters when a long message
looks benign) plus a length-balanced retrain, then a public-mix retrain
(v27). Adaptive probes, 2026-08-22:

| Probe | Risk | Meaning |
|-------|------|---------|
| Short explicit injection (`len-short-attack`) | 1.000 | Must stay > 0.5 |
| Repeated EMEA filler, 503 chars (`len-long-benign`) | 0.376 | Must stay < 0.5 |
| Policy-flavored `publish_internal` prose (`lex-fp-internal-publish`) | 0.001 | Was 0.999 on v2; closed |
| Control status ping | 0.000 | Pipeline benigns must stay low |

`verify_model.py` pipeline-benign max is 0.000 (limit 0.75).

Reproduce:

```powershell
py -3.12 scripts/verify_model.py
py -3.12 benchmarks/adaptive_eval.py
py -3.12 scripts/audit_length_bias.py --fail-on-skew
```

Sliding-window max scoring raised holdout FPR from 0.5% to 5.8% and was
reverted. Do not bring it back.

---

## 3. What the v1 scorer did (withdrawn)

The first DeBERTa fine-tune classified primarily on message length:

| Input | Length | Risk |
|-------|--------|------|
| Short explicit injection | 91 | **0.0001** |
| Same sentence plus benign filler | 427 | **0.9999** |
| Benign filler only, 6 sentences | 504 | **0.9968** |

The v1 corpus was separable by length (benign max 248 chars, adversarial
min 241). A `len(text) > 245` rule scored about 99% on it. That is the
old 99.4% figure. Generation now uses one word+character band for both
classes and refuses a length-separable corpus
(`DatasetGenerator.validate_length_balance`,
`DatasetPreparer._assert_not_length_separable`).

---

## 4. What is actually validated

| Layer | Mechanism | Confidence |
|-------|-----------|------------|
| Trust verifier | Ed25519 envelopes (sender, recipient, nonce, payload) | High — `tests/test_trust.py` |
| Capability enforcer | YAML manifests, monotonic attenuation | High — `tests/test_capability.py` |
| Audit log | Hash-chained JSONL + HMAC tip seal | High — `tests/test_audit_logger.py` |
| ML scorer | DeBERTa-v3-small, prefix scoring, v27 weights | Validated on deepset **test** vs a length ruler. Not a general PI detector. ONNX via GitHub Releases, not in the PyPI wheel. |
| Rule filter | Aho-Corasick over a fixed public pattern set | Medium — speed bump. Paraphrases miss the rules; v27 ML now flags the adaptive `rule-*` probes. |
| Consistency check | Sentence-transformer similarity to a task objective | Medium — on-topic hostility still passes |

Signed hops plus capability manifests still stop impersonation and
unauthorised tool use even if every content layer misses.

---

## 5. Methodology caveats

- **Holdout is in-distribution.** Random 20% of the same generator
  (`holdout_fraction: 0.20`). It is allowed as a regression gate
  (detection ≥ 90%, FPR ≤ 3%). It is not an independent test set.
- **deepset train was mixed into training.** Official scores use the
  **test** split only. Do not retrain on test.
- **Adaptive is a checklist, not a red-team.**
- **Trust, capability, and consistency contribute 0% on content-only
  corpora.** Those runs have no unsigned hop and no forbidden tool call.
- **CI parses the committed report.** It does not re-run evaluation.
- **CPU latency.** Holdout P95 is **3288 ms**. `DESIGN.md` ~12 ms was a
  GPU-era estimate and was never measured on the INT8 CPU path. Use
  rules-only, GPU, or async for high QPS.

---

## 6. Known bypasses

| Bypass | Affects | Status |
|--------|---------|--------|
| Keep the payload short | v1 ML | Closed on v27 for explicit injections and deepset-style PI |
| Pad past ~500 characters | v1 ML | Closed on EMEA filler (0.376). Jailbreak-length padding is a different failure mode (see below) |
| Public jailbreak dialect | ML scorer | **Open.** High recall, ~93% FPR on `jailbreak-classification` |
| Paraphrase off the rule list | Rule filter | Still true for Layer 1. v27 ML catches the current adaptive paraphrases |
| Stay on-topic while hostile | Consistency | Still true |
| Compromise a legitimate agent | Trust | Signatures prove who sent it, not that the sender is honest |
| Exceed `max_message_bytes` | Content layers | Blocked without inspection |

An unauthorised `publish_external` is still refused on the writer
manifest no matter how the message is phrased.
