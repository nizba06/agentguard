# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

### Added

- Real CrewAI crew integration test for `CrewAIAdapter` in `tests/test_adapters.py`.
  It builds a one-tool crew with a stub LLM (no API key needed), checks that a
  clean task passes through unchanged and that a poisoned tool output is
  quarantined, and is skipped when `crewai` is absent. Validated with
  **CrewAI 1.15.52**.

### Fixed

- `CrewAIAdapter` now patches `execute_task` and `_run` with
  `object.__setattr__` and also discovers tools from `agent.tools`. CrewAI 1.x
  models are pydantic-based (ordinary attribute assignment is rejected) and no
  longer expose `crew.tools`, so the previous patch silently skipped tools or
  raised on a real crew.

### Security

- ONNX integrity check: the bytes that are SHA-256 verified are now the exact
  bytes passed to onnxruntime (no re-open by path between check and load).
  Repeat loads in one process skip re-hashing only when the file's path,
  mtime, size and pinned digest are all unchanged, so a swapped model or an
  edited `model.sha256` is always re-verified.
- MCP output inspector: added 4 high-precision tool-output poisoning
  signatures (sensitive local-file read, cross-tool chaining, local-file
  exfiltration, data-exfiltration URL) covering OWASP ASI06 Memory &
  Context Poisoning, with matching benign-counterpart tests.

### Fixed

- No more spurious "No hash file … skipping integrity check" warning when a
  verified model is loaded a second time in the same process.
- CI: model-loading tests run without real weights, so coverage stays above
  the 85% gate on checkouts without the ONNX model (CI had failed on coverage
  since 2026-07-11).

### Changed

- AutoGen adapter now targets the 0.2-style
  `ConversableAgent._process_received_message` hook (inherited by
  `GroupChatManager`), and the `autogen` extra pins `pyautogen>=0.2,<0.3`.
  Microsoft AutoGen 0.4+ (`autogen-agentchat`) removed that hook and is not
  intercepted.

### Documentation

- `OWASP_ASI_MAPPING.md`, `REQUIREMENTS.md` and the reviewer packet now use
  the official ASI Top 10 numbering (ASI06 Memory & Context Poisoning,
  ASI07 Insecure Inter-Agent Communication, ASI08 Cascading Failures,
  ASI09 Human–Agent Trust Exploitation).
- Removed drafts and launch notes that no longer apply.

## [1.2.0] - 2026-08-22

### Added

- Prefix scoring in the ML layer: if a long message looks benign, also score
  the first 256 characters and take the max (keeps a leading buried attack
  visible without sliding windows).
- External corpus harness (`benchmarks/external_eval.py`) with a length-ruler
  baseline. Official gate is `deepset/prompt-injections` **test**.
- Adaptive paraphrase + length probes (`benchmarks/adaptive_eval.py`) that
  fail the process if the length pair regresses.
- Length-balanced training prep, public-mix (deepset train, test held out),
  and Phase 4 gate script (`scripts/run_phase4_gates.ps1`).

### Changed

- Retrained INT8 ONNX (Kaggle kernel v27). Deepset test: **90.0% detection,
  0.0% FPR, 95.0% balanced accuracy** vs `length > 430` at 54.2%.
- In-house holdout: **92.0% / 0.3% FPR** (regression gate only — same Claude
  generator as training).
- Withdrew the v1 **99.4%** claim (that scorer classified on message length).
- Package version **1.2.0**. ONNX assets ship on GitHub release **v1.2.0**.

### Notes

- Quote the deepset **test** table, not holdout and not
  `jailbreak-classification` (100% det / ~93% FPR on a 7× length-skewed set).
- CPU holdout P95 is ~3.3 s. Use rules-only, GPU, or async for high QPS.
- See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

## [1.1.0] - 2026-07-26

### Added

- **LangChain 1.0 `AgentMiddleware` integration** (`agentguard.adapters.langchain.AgentGuardMiddleware`)
  for `create_agent(middleware=[...])`: scans user input in `before_agent`,
  inspects every tool output for indirect injection / MCP poisoning in
  `wrap_tool_call`, and enforces capability manifests before tools execute.
  Sync + async hooks; `on_violation="replace"` (safe substitution) or `"raise"`.
  Also inspects `ToolMessage`s carried inside `Command` state updates (no
  bypass for Command-returning tools) and scrubs quarantined user input from
  checkpointed history via `RemoveMessage` so it cannot resurface on later turns.
  New extra: `pip install "inter-agent-guard[langchain]"` (also included in `[all]`)
- Public `AgentGuard.inspect_content()` — trust-skip inspection for unsigned
  boundaries (user input, framework-mediated messages); audited like any decision
- Public `AgentGuard.inspect_tool_output()` — tool/MCP output inspection that
  returns a `FirewallDecision`, honours `mode="monitor"`, and writes audit entries
- Public `AgentGuard.get_manifest()` accessor
- Runnable demo: `examples/langchain_middleware_example.py` (no API keys needed)

### Security

- Endpoint allow-list matching is now URL-aware (scheme/host/port exact, path
  segment-safe). Closes prefix bypasses like `api.example.com.attacker.net`
  and `api.example.com@attacker.net`.
- Rule filter normalizes NFKC / zero-width / whitespace / casefold before
  matching, defeating trivial spacing and Unicode evasion in rules-only mode.
- Audit logger: concurrent writers can no longer fork the hash chain; resume
  warns on a already-broken log; `verify` reports invalid JSON instead of
  crashing.
- **Tip seal**: file-backed audit logs maintain an HMAC tip seal
  (`audit.jsonl.seal` + `audit.jsonl.seal.key`) so silent truncation fails
  verification. Keep the seal key outside the log directory for forensic use.
- **Envelope signatures**: `sign_payload(..., recipient_id=...)` binds sender,
  recipient, a unique nonce, and payload. Redirect and in-process replay are
  rejected. Legacy raw 64-byte signatures are no longer accepted.

### Fixed

- Consistency checker no longer falsely quarantines the first message when
  `sentence-transformers` is unavailable (zero-vector embedding bug).
- CrewAI adapter task-output inspection now goes through the audited
  `inspect_tool_output` API.
- `wrap_mcp_tool` / `wrap_mcp_tool_async` now audit via `inspect_tool_output`.
- File-backed audit logger retains only a bounded recent window in memory
  (no unbounded leak on long-running processes).
- CrewAI / AutoGen adapters emit a `UserWarning` that they patch private APIs;
  README recommends LangChain middleware or direct `inspect_*` for production.
- Tokenizer fallback to Hugging Face hub now emits a loud warning.
- Private keys omitted from `_AgentKeys` repr; `AgentGuardException` remains
  hashable (`eq=False`).

### Breaking

- `sign_payload` now requires ``recipient_id`` and returns an envelope wire
  signature (81 bytes). Call sites must pass the recipient used at
  ``inspect_message`` time. Payload-only Ed25519 signatures are rejected.

### Notes

- Post-1.0: GPU P95 measurements, consistency ablation write-up, optional smaller student model.
- Tip-seal key stored beside the log is a convenience default — move/protect
  ``*.seal.key`` separately when the audit log is treated as forensic evidence.
- Package version **1.1.0**. ONNX release assets remain on GitHub tag **v1.0.0**
  (same INT8 artifact); download via `scripts/download_release_model.py`.

## [1.0.0] - 2026-07-15

### Added

- v1.0 ship gates: `scripts/check_v1_gates.py`, `scripts/ship_v1.ps1`
- Holdout evaluation path: `run_benchmark_evaluation.ps1 -Holdout`
- Dynamic INT8 ONNX release artifact (~164 MB)
- Documented CPU latency SLA exception (`docs/source/latency.md`)

### Changed

- Package version **1.0.0**
- Holdout metrics are the public authority (99.4% detection, 0.0% FPR on INT8)
- ONNX size NFR updated to &lt; 180 MB INT8
- `verify_model.py` hard-fails non-discriminative scorers; prefers holdout probes

## [0.1.1] - 2026-07-12

### Changed

- Split `firewall.py` into a thin public entry point (`AgentGuard`) plus
  `firewall_ops.FirewallEngine` / `firewall_types` (restores the 150-line
  entry-module size cap)
- Default `risk_threshold` raised from 0.75 → 0.85 and
  `consistency_ml_risk_floor` from 0.15 → 0.40 to reduce false positives
- Expanded rule filter to 50+ high-precision signatures; removed bare
  `"act as"` (too broad for benign prose)
- `docs/REQUIREMENTS.md` reconciled with shipped reality: in-process Trust
  Authority, Python 3.11/3.12 only, and measured NFR table vs v1.0 targets
- Benchmark report refreshed on Anthropic corpus: 37.1% detection, 28.9% FPR,
  ~1.59 s P95 (CPU)

### Added

- `MCPOutputInspector.wrap_tool_async` and `AgentGuard.wrap_mcp_tool_async`
  for async MCP tool callables

### Fixed

- Rules-only / unloaded-model path no longer calls `MLRiskScorer.score()`
  (eliminates per-message `ModelNotLoadedWarning` spam)

## [0.1.0] - 2026-07-11

### Added

- Three-layer Message Inspector: Aho-Corasick rules, DeBERTa ONNX ML scorer, sentence-transformer consistency check
- Trust Verifier with Ed25519 signing via PyNaCl
- Capability Enforcer with YAML manifests and monotonic delegation attenuation
- Full capability field enforcement: endpoints, data sources, output tokens, spawn/delegation depth
- Hash-chained append-only audit log and optional OpenTelemetry export
- LangGraph, CrewAI, and AutoGen adapters (optional extras)
- CLI: `verify`, `version`, `status`, `check-manifest`, `inspect`
- Benchmark evaluation harness and public-source dataset builder
- Docker runtime image, pre-commit hooks, and CI on Python 3.11/3.12
- `LICENSE` (Apache-2.0), `CONTRIBUTING.md`, `SECURITY.md`, and model verification scripts
- Cross-platform `scripts/install_model.sh` alongside PowerShell installers

### Fixed

- Schema drift: `permitted_endpoints` now validated and loadable (`comms_agent.yaml`)
- Consistency checker false positives on benign pipeline status messages (combined threshold + ML risk floor)
- Benchmark audit log reset per run and false-positive attribution by layer
- `verify_model.py` uses inter-agent framed benign samples and pipeline score checks
- Training dataset includes bare benign imperatives to reduce InjectAgent format skew
- ML scorer treats unloaded model as zero risk for consistency gating (CI-safe)
- Clearer trust failure reasons (missing vs invalid vs unregistered sender)
- Message size hard cap (`max_message_bytes`) and optional audit preview redaction

### Known Limitations

- CPU ML inference latency (~1060 ms P95) exceeds the 15 ms design target; use GPU or async paths for high-frequency pipelines
- ONNX model must be downloaded separately (Kaggle training output or local train/export); not bundled in the PyPI wheel
- Novel Anthropic Batch benchmark corpus deferred to v1.0 launch
- Trust keys are ephemeral in-process only (no HSM/KMS persistence yet)
- PyPI distribution name is `inter-agent-guard` (bare `agentguard` blocked by existing `agent-guard`); import remains `agentguard`
- Published to PyPI as `inter-agent-guard` 0.1.0
- ONNX model and GitHub Releases / Hugging Face dataset — see `scripts/LAUNCH_CHECKLIST.md`
