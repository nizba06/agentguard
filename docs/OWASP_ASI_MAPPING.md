# OWASP Agentic Security Initiative (ASI) mapping

Honest coverage assessment for **AgentGuard 1.2.0** against the OWASP ASI Top 10
(2026 framing). This document is the **authoritative** mapping for external
review. Older tables in [REQUIREMENTS.md](REQUIREMENTS.md) §9.2 are aspirational;
prefer this file for security audiences.

Last verified: **2026-08-23** · Release **v1.2.0** · See
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for benchmark methodology.

---

## Coverage legend

| Rating | Meaning |
|--------|---------|
| **Full** | Deterministic control or documented test coverage for the stated threat in typical inter-agent deployments |
| **Partial** | Meaningful mitigation with documented gaps, policy dependence, or unquantified ML/consistency limits |
| **None** | Out of scope or not implemented |

---

## ASI01 — Agent Goal Hijack

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | Rule filter, DeBERTa ML scorer (prefix scoring), sentence-transformer consistency check vs declared `task_objective` |
| **Strengths** | Blocks many indirect injections at MCP fetch or inter-agent hops; deepset test transfer **90% / 0% FPR** (Rules + ML) |
| **Gaps** | On-topic hostile content can pass consistency; real LLMs may sanitize injections before inspection; not 100% on novel phrasing; jailbreak dialect high FPR (~93% on `jackhhao/jailbreak-classification`) |
| **Reproduce** | `py -3.12 benchmarks/external_eval.py --corpus deepset --offline` |

---

## ASI02 — Tool Misuse and Exploitation

| | |
|---|---|
| **Rating** | **Full** *(for manifest-declared tools)* / **Partial** *(overall)* |
| **Mechanisms** | YAML capability manifests; `check_tool_call` before dispatch; monotonic attenuation downstream |
| **Strengths** | Deterministic; tested with all content inspectors disabled (`tests/test_capability_gate.py` in demo repo) |
| **Gaps** | Only tools wired through AgentGuard; policy is only as tight as the manifest; attacks via *permitted* tools (e.g. benign-looking internal publish) are not blocked |

---

## ASI03 — Identity and Privilege Abuse

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | Ed25519 envelopes binding sender, recipient, nonce, payload; per-run ephemeral keys |
| **Strengths** | Impersonation of another agent without a valid signature is rejected deterministically |
| **Gaps** | Proves **who sent** a message, not that the sender is honest; compromised legitimate agent with a valid key is out of scope |

---

## ASI04 — Agentic Supply Chain Vulnerabilities

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | MCP tool output inspection before agent ingestion; tool allowlists in manifests |
| **Gaps** | No SBOM signing, model provenance chain, or dependency audit; does not validate MCP server identity beyond output content scoring |

---

## ASI05 — Unexpected Code Execution

| | |
|---|---|
| **Rating** | **Full** *(when forbidden in manifest)* / **Partial** *(overall)* |
| **Mechanisms** | Capability manifest denies shell/code/exec tools not explicitly allowed |
| **Gaps** | Effectiveness depends on manifest authoring; code execution via an allowed tool is not prevented |

---

## ASI06 — Insecure Inter-Agent Communication

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | Content inspection + signatures at every wrapped inter-agent hop; MCP output inspection |
| **Strengths** | Primary design centre; LangGraph `wrap`, LangChain middleware, direct `inspect_message` |
| **Gaps** | Not a transport-layer TLS/mTLS replacement; adapters for CrewAI/AutoGen are best-effort; unsigned boundaries require explicit `inspect_content` |

---

## ASI07 — Human–Agent Trust Exploitation

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | User input can be inspected via LangChain middleware `before_agent`; audit log for review |
| **Gaps** | No built-in human-in-the-loop UI or approval queue; alert routing is integrator responsibility |

---

## ASI08 — Memory and Context Poisoning

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | `inspect_content` / middleware can score retrieval results or history segments before model ingestion |
| **Gaps** | No vector-DB integration; no persistent memory sanitisation; coverage depends on caller wrapping retrieval output |

---

## ASI09 — Cascading Failures

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | Quarantine/block on violation stops downstream delivery; hash-chained audit log |
| **Gaps** | No built-in circuit breaker product; repeated violations require external monitoring on audit output |

---

## ASI10 — Rogue Agents

| | |
|---|---|
| **Rating** | **Partial** |
| **Mechanisms** | Unsigned inter-agent messages rejected when trust attestation enabled |
| **Gaps** | A rogue but registered agent with a valid key can sign hostile content; detection falls back to content layers |

---

## Summary table

| ASI risk | Rating | Primary AgentGuard layer |
|----------|--------|--------------------------|
| ASI01 Goal hijack | Partial | Message Inspector (rules + ML + consistency) |
| ASI02 Tool misuse | Full / Partial | Capability Enforcer |
| ASI03 Identity abuse | Partial | Trust Verifier |
| ASI04 Supply chain | Partial | MCP inspector + manifests |
| ASI05 Code execution | Full / Partial | Capability Enforcer |
| ASI06 Inter-agent comms | Partial | All layers at boundaries |
| ASI07 Human trust | Partial | Middleware + audit |
| ASI08 Memory poisoning | Partial | Message Inspector (when wrapped) |
| ASI09 Cascading failures | Partial | Quarantine + audit |
| ASI10 Rogue agents | Partial | Trust Verifier + content |

**Strongest deterministic claims:** ASI02, ASI03 (impersonation), ASI05 (when
manifests deny execution tools), ASI06 (signed + inspected hops).

**Do not claim:** full ASI Top 10 compliance or general prompt-injection
detection. Quote deepset test **90% / 0% FPR** only as a transfer benchmark.

---

## References

- [THREAT_MODEL.md](THREAT_MODEL.md) — scope, assumptions, bypasses
- [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) — numbers and methodology
- [OWASP LLM / Agentic resources](https://owasp.org/www-project-top-10-for-large-language-model-applications)
- Live demo: [inter-agent-guard-demo](https://github.com/nizba06/inter-agent-guard-demo)
