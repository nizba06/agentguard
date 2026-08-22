# Recovery plan — make AgentGuard presentable

What is left after the honesty pass, in the order that produces a result a
security audience can trust. Steps marked **you** need your machine, an API
key, or a GPU. Steps marked **done in-repo** are already landed.

Last updated: 2026-08-22. **Phase 4 passed** on Kaggle kernel v27 (deepset
test 90%/0% FPR). Remaining work is operator release: commit, tag `v1.2.0`,
PyPI, then align the demo.

---

## Phase 3.5 — v2 training fix (in-repo, before Kaggle)

The salvaged Anthropic corpus passes the length gate (1.06×), but the **v1.1
retrain still failed Phase 4** because `prepare_dataset.py` padded ~1367 benign
rows until medians matched — wiping short benign from the training distribution.
The scorer learned **short text ⇒ attack** (84-char filler scored 0.998).

**Fix landed in-repo** (no new Anthropic spend):

| Change | Purpose |
|--------|---------|
| Keep the shortest 35% of benign rows unpadded; pad the rest until medians overlap | Short status pings stay in training; class medians can still meet 1.25x |
| Add ~1200 synthesized short benign rows | Status pings, bare imperatives, first-sentence extracts |
| Load bare benign imperatives for `anthropic` source | Reduce InjectAgent-style skew |
| `scripts/calibrate_ml_threshold.py` | Pick deepset threshold with FPR ≤ 5% after retrain |
| `scripts/retrain_v2.ps1` | Orchestrates prepare → Kaggle → Phase 4 gates |

Regenerate training data:

```powershell
.\scripts\retrain_v2.ps1 -Prepare
```

Confirm `training/data/prepare_manifest.json`:

- `short_benign_added` ≈ 1200
- `padded_benign_added` high enough to hit 1.25x, with the shortest 35% left unpadded
- `length_ratio_after` ≤ 1.25

---

## Why this order

The Anthropic batch is asynchronous. Submit it first, then spend the 30–120
minutes on work that does not wait for it. Retraining before you have an
external number would repeat the original mistake: a high score on a corpus
this project generated, with no way to know whether the model learned
injection or a new artifact.

```
  you: submit Anthropic batch (~$4, 30–120 min, unattended)
           │
           ├── in parallel: external eval + adaptive probes (already started)
           │
           ▼
  you: confirm length-balance gate passed
           │
           ▼
  you: prepare_dataset.py → Kaggle fine-tune → export ONNX
           │
           ▼
  you: re-run external eval + adaptive probes on the new scorer
           │
           ▼
       pull retraction banners, rewrite the talk
```

---

## Phase 0 — already done (do not redo)

- Length-bias defect documented in `docs/KNOWN_LIMITATIONS.md`.
- Generation prompts share one word-count band; `validate_length_balance`
  refuses a skewed Anthropic corpus.
- Training prep pads benign rows and fails if classes stay separable.
- IntelBrief capability gate is a real tool check, proven with every content
  inspector off (`tests/test_capability_gate.py` in the demo).
- External harness exists: `python benchmarks/external_eval.py --corpus deepset`.
- First honest number is in `benchmarks/results/external_report.md`.

What that number says, on `deepset/prompt-injections` (662 examples):

| Detector | Detection | FPR | Balanced accuracy |
|----------|-----------|-----|-------------------|
| `length > 240` chars (reads nothing) | 22.4% | 1.8% | **60.3%** |
| Rule filter | 2.3% | 0.0% | 51.1% |
| ML scorer | 5.3% | 0.0% | 52.7% |
| Rules + ML | 7.2% | 0.0% | 53.6% |

A ruler beats the shipped model. That is the baseline any retrain has to beat.

---

## Phase 1 — you: rebuild the in-house corpus (Anthropic)

Needs `ANTHROPIC_API_KEY`. Does **not** need a GPU.

```powershell
cd path\to\agentguard
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # do not commit this

# Free: confirm 185 requests, ~$3.62–$5.23, 6200 examples
.\scripts\run_dataset_generation.ps1 -DryRun

# Spends money. Type YES. 30–120 minutes. The script backs up the old corpus.
.\scripts\run_dataset_generation.ps1
```

When it finishes:

```powershell
python scripts/audit_length_bias.py --skip-model --fail-on-skew
```

That command **must exit 0**. If it does not, do not train.

**Length skew after paid batches:** do **not** loop `-TopUp` until broke. Salvage
everything already submitted (no new API spend), with symmetric pad/truncate:

```powershell
.\scripts\salvage_anthropic_batches.ps1
```

That merges your paid batch ids, normalizes both classes to the same target
length, and saves in one pass. If counts are still short after salvage, **one**
`-TopUp` may finish — not another full batch.

**Count deficit only** (length gate passed, some classes short):

```powershell
Get-Content benchmarks\dataset\generation_errors.txt
.\scripts\run_dataset_generation.ps1 -TopUp -SkipConfirm
```

Keep the old corpus as `benchmarks/dataset_backup_*`. You will want it to
show before/after on the length diagnostic.

---

## Phase 2 — in parallel with the batch (no API key)

These are the pieces that make a forum talk defensible even if the retrain
slips.

1. **Finish the external table.** Deepset is done. Fetch the other two cached
   corpora (transfer tests, not like-for-like inter-agent data — say that):

   ```powershell
   python benchmarks/external_eval.py --all --report benchmarks/results/external_report.md
   ```

2. **Adaptive paraphrase probe.** Small, hand-authored, rule-free rewordings
   plus the length-bias controls:

   ```powershell
   python benchmarks/adaptive_eval.py
   ```

   Report: `benchmarks/results/adaptive_report.md`. A `miss` on a `rule-*`
   row is expected. Compare `len-short-attack` with `len-long-benign`.

3. **Off-the-shelf baseline (optional, heavier).** After the retrain, score
   the same external corpora with
   `protectai/deberta-v3-base-prompt-injection-v2`. That is the "compared to
   what?" column a reviewer will ask for. Not wired yet — it pulls a third
   model. Do it after Phase 4 so you compare against the *new* scorer.

---

## Phase 3 — you: train (needs a GPU)

Do not train on CPU. Use Kaggle.

```powershell
python training/prepare_dataset.py --source anthropic
# Or: .\scripts\retrain_v2.ps1 -Prepare
# Confirm training/data/prepare_manifest.json shows length_ratio_after <= 1.25
# and short_benign_added ~ 1200

# One-time: py -3.12 -m kaggle auth login
# Edit scripts/kaggle/kernel-metadata.json so `id` is your Kaggle username
.\scripts\push_kaggle_kernel.ps1
```

When the kernel finishes, pull the checkpoint and export:

```powershell
.\scripts\download_kaggle_model.ps1
python training/export_onnx.py
python scripts/verify_model.py
```

`verify_model.py` and the probes inside `export_onnx.py` will fail loudly if
the new scorer still treats length as the class. That is the desired failure.

---

## Phase 4 — you: re-measure (the actual quality gate)

Run **both**, not just the in-house holdout:

```powershell
.\scripts\run_benchmark_evaluation.ps1 -Holdout -RequireModel
python scripts/check_v1_gates.py --allow-cpu-latency --skip-model-size

python benchmarks/external_eval.py --all
python benchmarks/adaptive_eval.py
python scripts/calibrate_ml_threshold.py --max-fpr 0.05
python scripts/audit_length_bias.py
# Or run all gates: .\scripts\run_phase4_gates.ps1
```

Ship criteria — all of these, not a subset:

| Gate | Passes when |
|------|-------------|
| Length diagnostic | `audit_length_bias.py --fail-on-skew` exits 0, and the scorer sweep no longer rises with length on benign filler |
| External balanced accuracy | Rules + ML **beats** the length ruler on deepset **test** (combined-set last look: ~53.6% vs 54.0%) |
| Adaptive short attack | `len-short-attack` ML risk > 0.5 |
| Adaptive long benign | `len-long-benign` ML risk < 0.5 |
| In-house holdout | `check_v1_gates.py` is allowed to mean something again, reported *second* |
| Strict xfails | Long-benign / short-attack / prefix padding tests; sliding windows reverted after 5.8% FPR |

If the in-house holdout looks excellent and deepset does not move, the new
model learned the new Claude dialect. Do not publish that number.

---

## Phase 5 — documentation and talk (after Phase 4 passes)

1. ~~Remove the retraction banners~~ **Done in-repo** — README / blog quote
   deepset test, not 99.4%. `benchmarks/results/report.md` (full corpus, v1
   scorer) stays withdrawn for provenance.
2. Blog banner updated; talk still leads with signed hops + capability, then
   the length finding and the external number.
3. IntelBrief demo copy + `install_model.py` tag — **after** `v1.2.0` exists
   on GitHub.
4. **You:** commit, `.\scripts\create_github_release.ps1`, PyPI 1.2.0.

---

## What you can present tomorrow if the retrain is not done

Do not wait for Phase 4 to talk. The honest talk already exists:

1. Multi-agent hops have no prompt box. IntelBrief shows the injection path.
2. Ed25519 sender identity stops impersonation. Deterministic.
3. Capability manifests stop `publish_external` with every inspector off.
4. We built a content classifier, it scored 99.4% on our own data, it was
   measuring string length. Here is the audit script. Here is deepset:
   a ruler beats it. Here is what we changed in the generator.

That is a better OWASP talk than a clean 99%: you found a defect in your
own metric and withdrew the claim.

---

## Commands at a glance

| When | Command |
|------|---------|
| Now | `$env:ANTHROPIC_API_KEY=...; .\scripts\run_dataset_generation.ps1 -DryRun` |
| Now | `.\scripts\run_dataset_generation.ps1` |
| While it runs | `python benchmarks/external_eval.py --all` |
| While it runs | `python benchmarks/adaptive_eval.py` |
| After batch | `python scripts/audit_length_bias.py --skip-model --fail-on-skew` |
| After batch | `python training/prepare_dataset.py --source anthropic` |
| After prepare | `.\scripts\retrain_v2.ps1 -PushKaggle` (or `push_kaggle_kernel.ps1`) |
| After train | `.\scripts\retrain_v2.ps1 -AfterKaggle` (download + Phase 4 gates) |
