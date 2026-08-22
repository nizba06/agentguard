# AgentGuard Launch Checklist & Launch Gap Analysis

Track everything required to ship **v1.2.0** (validated ML + prefix scoring).

---

## Launch gap summary

| Gap | Status | Action |
|-----|--------|--------|
| Phase 4 gates (deepset test vs ruler, adaptive, holdout, verify) | **Done locally** | 2026-08-22, Kaggle kernel v27 |
| Docs: quote deepset, withdraw 99.4% | **Done in-repo** | [KNOWN_LIMITATIONS.md](../docs/KNOWN_LIMITATIONS.md) |
| Code commit / push | **Operator** | Commit 1.2.0, push `master` |
| GitHub release **v1.2.0** + ONNX | **Operator** | `.\scripts\create_github_release.ps1` |
| PyPI `inter-agent-guard` 1.2.0 | **Operator** | `.\scripts\publish_pypi.ps1` |
| Demo pin + `install_model.py` tag | **After this release** | `inter-agent-guard-demo` |
| Hosted Render redeploy | **After demo bump** | https://intelbrief-demo.onrender.com |

**Quote:** deepset test 90% / 0% FPR. Do not headline holdout 92% or the
withdrawn 99.4%. Deterministic layers (trust, capability, audit) stand.

---

## Release readiness matrix

| Area | Status | Notes |
|------|--------|-------|
| Firewall / trust / capability / MCP | **Done** | |
| Prefix scoring + v27 ONNX (local) | **Done** | Not on GitHub until you tag |
| Tests + CI + Docker | **Done** | |
| LICENSE + CONTRIBUTING | **Done** | |
| PyPI `inter-agent-guard` 1.2.0 | **Pending tag** | Wheel does not include ONNX |
| Blog / known limitations | **Updated in-repo** | |
| Demo repo | **Pending 1.2.0 tag** | Still downloads `v1.0.0` |

---

## Quick reference — scripts

| Script | Purpose |
|--------|---------|
| `scripts/verify_release.ps1` | Pre-release lint/tests/smoke |
| `scripts/publish_pypi.ps1` | Publish `inter-agent-guard` |
| `scripts/create_github_release.ps1` | Tag `v1.2.0` + ONNX assets |
| `scripts/download_release_model.py` | Public ONNX install (`v1.2.0`) |
| `benchmarks/external_eval.py` | deepset test vs length ruler |
| `benchmarks/adaptive_eval.py` | Paraphrase + length probes |
