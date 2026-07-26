# inter-agent-guard v1.1.0 — Release Notes

**Released:** 2026-07-26  
**PyPI:** `inter-agent-guard` · **Import:** `agentguard`  
**Repo:** https://github.com/nizba06/agentguard  
**Docs:** https://inter-agent-guard.readthedocs.io/

## Highlights

- **LangChain 1.0 middleware** — `AgentGuardMiddleware` for `create_agent(middleware=[...])`: user-input scan, tool-output inspection (including `Command` updates), capability enforcement, sync + async
- **Envelope signatures** — `sign_payload(..., recipient_id=...)` binds sender, recipient, nonce, and payload (81-byte wire form). Redirect / replay rejected; legacy raw 64-byte signatures no longer accepted
- **Audit tip seal** — HMAC tip seal (`audit.jsonl.seal` + `audit.jsonl.seal.key`) so silent truncation fails `agentguard verify`
- Public `inspect_content()` / `inspect_tool_output()` / `get_manifest()` for unsigned and tool boundaries
- Security hardening: URL-aware endpoint allow-lists; NFKC / zero-width normalization in the rule filter

## Breaking

`sign_payload` now **requires** `recipient_id` matching the recipient used at `inspect_message` time:

```python
sig = guard.sign_payload("researcher", payload, recipient_id="writer")
decision = guard.inspect_message(
    "researcher", "writer", text, payload, signature=sig,
)
```

## Install

```bash
pip install "inter-agent-guard==1.1.0"
# adapters:
pip install "inter-agent-guard[langchain]"   # or [all], [otel], …
```

### ML model (unchanged from v1.0.0)

ONNX weights are **not** in the wheel. Download from the **v1.0.0** GitHub Release (same INT8 artifact) into `agentguard/models/`:

| Artifact | Notes |
|----------|-------|
| `risk_scorer.onnx` | Dynamic INT8 (~164 MB); SHA-256 `1f758299994793a033153c27a033eb998c5e37090d51da3ce0af1c4807fe6894` |
| `tokenizer.json` / `tokenizer_config.json` | Bundled in the wheel |

```powershell
py -3.12 scripts/download_release_model.py   # from a checkout
py -3.12 scripts/verify_model.py
```

## Audit verify

```powershell
agentguard inspect -m "…" --audit-log .\audit.jsonl
agentguard verify .\audit.jsonl
```

Keep `*.seal.key` outside the log directory when the audit trail is forensic evidence.

## Changelog

Full detail: [CHANGELOG.md](../CHANGELOG.md) → `[1.1.0]`.
