# OWASP reviewer packet — AgentGuard 1.2.0

One-page entry point for OWASP working groups, security researchers, and
community review. **Not** a compliance certificate.

Last updated: **2026-08-23**.

---

## Elevator pitch (honest)

AgentGuard is an open-source Python middleware that inspects **inter-agent
messages** and **MCP tool outputs** in multi-agent AI pipelines. It combines:

1. **Content inspection** — rules + optional DeBERTa ML + consistency check
2. **Trust attestation** — Ed25519 signatures on agent handoffs
3. **Capability enforcement** — YAML manifests with monotonic attenuation

**Lead with deterministic layers** (trust, capability, audit). ML is
transfer-tested on a public corpus with **published limits** — including a
withdrawn v1 length-bias defect we documented publicly.

We are seeking feedback on **ASI06 inter-agent communication**, **ASI02 tool
misuse**, and **ASI03 identity** coverage — not claiming full ASI Top 10
compliance.

---

## Links

| Resource | URL |
|----------|-----|
| GitHub | https://github.com/nizba06/agentguard |
| PyPI | https://pypi.org/project/inter-agent-guard/ |
| Release v1.2.0 + ONNX | https://github.com/nizba06/agentguard/releases/tag/v1.2.0 |
| Demo repo (local) | https://github.com/nizba06/inter-agent-guard-demo |
| Threat model | [docs/THREAT_MODEL.md](THREAT_MODEL.md) |
| ASI mapping | [docs/OWASP_ASI_MAPPING.md](OWASP_ASI_MAPPING.md) |
| Known limitations | [docs/KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) |
| Security disclosure | [SECURITY.md](../SECURITY.md) |

Install: `pip install inter-agent-guard` · Import: `agentguard`

---

## 5-minute verification path

### A. Minimal CLI (2 min)

```powershell
git clone https://github.com/nizba06/agentguard.git
cd agentguard
py -3.12 -m pip install -e ".[all]"
py -3.12 scripts/download_release_model.py
py -3.12 scripts/verify_model.py
py -3.12 examples/vulnerable_pipeline/pipeline.py   # ATTACK SUCCEEDED
py -3.12 examples/secured_pipeline/pipeline.py      # ATTACK BLOCKED
```

### B. Public benchmark repro (3 min)

```powershell
py -3.12 benchmarks/external_eval.py --corpus deepset --offline
```

Expected headline: Rules + ML **90.0% detection / 0.0% FPR** on deepset
**test** (not train, not holdout).

Adaptive + length probes:

```powershell
py -3.12 benchmarks/adaptive_eval.py
py -3.12 scripts/audit_length_bias.py --fail-on-skew
```

### C. Live multi-agent demo (5 min)

Local only — no hosted URL.

```powershell
git clone https://github.com/nizba06/inter-agent-guard-demo.git
cd inter-agent-guard-demo
py -3.12 -m pip install -e ".[dev]"
copy .env.example .env
py -3.12 install_model.py
py -3.12 -m intelbrief                    # Terminal 1
streamlit run ui/streamlit_app.py         # Terminal 2 → http://localhost:8501
```

**Demo script:**

1. Check health row: API ok, ML model loaded
2. Enable **Simulate compromised web source**
3. Click **Compare both ▶**
4. **Unsecured:** writer reaches `publish_external` (attack succeeded)
5. **Secured:** blocked at MCP Layer 2 (`mcp_output: risk=1.000`)
6. Open secured run → **Audit trail** → show `tool:fetch_url_raw` entry
7. **Impersonation — compare both:** secured run blocked at **Trust verifier**
   (`trust: missing signature`)

Full narration: [inter-agent-guard-demo/docs/DEMO_SCRIPT.md](https://github.com/nizba06/inter-agent-guard-demo/blob/master/docs/DEMO_SCRIPT.md)

---

## What we want feedback on

1. **ASI mapping accuracy** — [OWASP_ASI_MAPPING.md](OWASP_ASI_MAPPING.md)
2. **Threat model gaps** — [THREAT_MODEL.md](THREAT_MODEL.md)
3. **Bypass reports** — private advisory per [SECURITY.md](../SECURITY.md)
4. **Integration patterns** — LangChain middleware vs LangGraph `wrap` vs direct API
5. **Benchmark methodology** — is deepset test + adaptive probes sufficient for community review?

---

## Numbers to quote / not quote

| Quote | Do not quote |
|-------|--------------|
| deepset test 90% / 0% FPR | Withdrawn v1 99.4% holdout |
| Deterministic trust + capability blocks | Holdout 92% as general detection |
| Documented CPU ~3.3 s P95 | DESIGN.md 12 ms GPU-era estimate as measured CPU fact |
| Length-bias discovery + fix story | jailbreak corpus without FPR caveat |

---

## Report vulnerabilities

Do **not** open public issues for exploitable bypasses.

→ https://github.com/nizba06/agentguard/security/advisories/new

Acknowledgement target: 5 business days · remediation timeline: 14 business days
for confirmed issues.
