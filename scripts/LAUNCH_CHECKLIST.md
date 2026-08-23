# AgentGuard Launch Checklist & Launch Gap Analysis

Track everything required to ship **v1.2.0** (validated ML + prefix scoring).

---

## Launch gap summary

| Gap | Status | Action |
|-----|--------|--------|
| Phase 4 gates (deepset test vs ruler, adaptive, holdout, verify) | **Done locally** | 2026-08-22, Kaggle kernel v27 |
| Docs: quote deepset, withdraw 99.4% | **Done in-repo** | [KNOWN_LIMITATIONS.md](../docs/KNOWN_LIMITATIONS.md) |
| Code commit / push | **Done** | `099a6b0` on `master` |
| GitHub release **v1.2.0** + ONNX | **Done** | https://github.com/nizba06/agentguard/releases/tag/v1.2.0 |
| PyPI `inter-agent-guard` 1.2.0 | **Done** | Operator published |
| Demo pin + `install_model.py` tag | **Local demo only** | `inter-agent-guard-demo` — no hosted Render instance |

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
| Demo repo | **Local only** | Pin `>=1.2.0`; download GitHub `v1.2.0`. No hosted URL. |
| OWASP review prep | **Done in-repo** | [OWASP_REVIEWER_PACKET.md](../docs/OWASP_REVIEWER_PACKET.md) |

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
