# AgentGuard threat model

Scope, assumptions, and residual risk for the **AgentGuard** runtime library
(v1.2.0). Use this before security review, OWASP mapping, or production
deployment decisions.

For a worked multi-agent demo, see
[IntelBrief THREAT_MODEL.md](https://github.com/nizba06/inter-agent-guard-demo/blob/master/docs/THREAT_MODEL.md).

Last verified: **2026-08-23**.

---

## Purpose

AgentGuard sits **between agents** in a multi-agent pipeline. It treats
inter-agent messages, MCP tool returns, and (when integrated) user input as
**untrusted** until inspected, signed, and capability-checked.

It is **not** a replacement for:

- Network TLS or service authentication
- LLM provider security
- Host/OS hardening
- Adversarial ML research on model weights

---

## Trust boundaries

| Boundary | Trusted? | Enforced by |
|----------|----------|-------------|
| User → first agent | Untrusted | LangChain middleware / `inspect_content` (integrator must wire) |
| Agent → agent message | Untrusted content; authenticated origin when enabled | Ed25519 envelope + Message Inspector |
| MCP / tool → agent | **Fully untrusted** | MCP output inspector (`wrap_mcp_tool`, middleware `wrap_tool_call`) |
| Agent → tool call | Untrusted intent | Capability manifest (`check_tool_call`) |
| Audit log append | Tamper-evident | Hash chain + HMAC tip seal |

### Core assumption

**Agents are honest but gullible.** They follow instructions in fetched content
and handoffs. A **compromised agent that legitimately holds signing keys** can
still send hostile signed messages. Trust proves **identity**, not **intent**.

---

## Runtime layers

| Layer | Mechanism | Confidence |
|-------|-----------|------------|
| Rule filter | Aho-Corasick over fixed public patterns | Medium — paraphrase bypass |
| ML scorer | DeBERTa-v3-small INT8 ONNX, prefix scoring | Transfer-tested; not universal PI detection |
| Consistency check | Embedding similarity vs `task_objective` | Medium — on-topic attacks may pass |
| Trust verifier | Ed25519 per-agent keys, per-run rotation | High — cryptographic |
| Capability enforcer | YAML manifests, monotonic attenuation | High — deterministic |
| Audit log | JSONL hash chain | High — tested |

Signed hops plus capability manifests stop **impersonation** and
**unauthorised tool use** even when every content layer misses.

---

## Attack surface (in scope)

| Attack | Coverage |
|--------|----------|
| Indirect prompt injection (tool/web content) | MCP inspector + inter-agent Message Inspector |
| Agent-to-agent propagation | Re-inspection at every wrapped hop |
| Rogue agent impersonation | Trust verifier rejects missing/invalid signatures |
| Capability escalation | Manifest denies undeclared tools |
| MCP output poisoning | Scored before return to calling agent |
| Replay across runs | Per-run ephemeral keys invalidate prior signatures |

## Out of scope

| Attack | Why |
|--------|-----|
| Compromised legitimate agent with valid keys | Signs own payloads |
| Framework server bugs (LangGraph, etc.) | Upstream infrastructure |
| Model weight adversarial attacks | Not message-layer |
| Steganographic collusion | Open research problem |
| Attacks only via **permitted** capabilities | Policy allows the action |
| Physical / network-layer host compromise | Outside library |

---

## ML scorer — what to quote (1.2.0)

The v1 scorer classified primarily on **message length** (withdrawn; do not
quote 99.4% holdout).

**Quote:** `deepset/prompt-injections` **test**, Rules + ML at risk > 0.85:
**90.0% detection / 0.0% FPR**.

**Do not quote** as general detection: in-house holdout (92%), jailbreak corpus
(~93% FPR), or length-only baselines.

CPU ML P95 ≈ **3.3 s** on holdout. Use rules-only, GPU, async, or `monitor`
mode when latency budget is tight.

Full methodology: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

---

## Known bypasses

| Bypass | Defeats | Status |
|--------|---------|--------|
| Novel phrasing unseen in training | ML scorer | Open — transfer is 90%, not 100% |
| Paraphrase off rule list | Rule filter | Open for Layer 1 |
| Attack phrased in task vocabulary | Consistency | Open |
| Real LLM sanitises injection before handoff | All content layers | Observed with Ollama in IntelBrief demo |
| Compromised signing agent | Trust | Out of scope |
| Jailbreak dialect / length-padded corpus | ML scorer | High FPR on public jailbreak set |
| Message exceeds `max_message_bytes` | Content inspection | Blocked without scoring |

Unauthorised tool calls forbidden by manifest are **always refused** regardless
of message phrasing.

Reproduce probes:

```powershell
py -3.12 scripts/verify_model.py
py -3.12 benchmarks/adaptive_eval.py
py -3.12 benchmarks/external_eval.py --corpus deepset --offline
```

---

## Deployment modes

| Mode | Behaviour |
|------|-----------|
| `enforce` | Fail-closed — violations block the pipeline |
| `monitor` | Audit only — violations logged, pipeline continues |

Availability-sensitive deployments may start in `monitor`, then move to
`enforce` once false-positive rate is acceptable.

---

## Residual risks

- Manifests that are too permissive
- Data poisoning via allowed tools (bad content, not exfiltration)
- `task_objective` derived from user input can widen consistency acceptance
- CrewAI / AutoGen adapters patch private APIs — prefer LangChain middleware or
  direct `inspect_*` for production

---

## Related documents

- [OWASP_ASI_MAPPING.md](OWASP_ASI_MAPPING.md) — ASI01–ASI10 honest ratings
- [OWASP_REVIEWER_PACKET.md](OWASP_REVIEWER_PACKET.md) — repro steps for reviewers
- [SECURITY.md](../SECURITY.md) — vulnerability disclosure
- [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) — benchmark tables
