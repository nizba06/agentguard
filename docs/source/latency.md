# Latency and deployment modes

AgentGuard’s design target was **P95 ≤ 15 ms** for inspection. Measured
CPU ONNX P95 on the Anthropic holdout set is on the order of **~3.3 s**
per message (DeBERTa INT8, onnxruntime CPU — see
`benchmarks/results/holdout_report.md`). **v1.0 ships with an explicit CPU latency SLA
exception:** production enforce+ML on CPU is supported for offline / low-QPS
pipelines; high-QPS paths must use **rules-only**, **GPU ONNX**, or **async**
inspection (below). The 15 ms figure remains the design goal for GPU/async.

## Mode matrix

| Mode | ML ONNX | Blocking | Typical use |
|------|---------|----------|-------------|
| **Rules-only** | Off | Yes | Fast path; pattern + capability + trust |
| **Monitor** | Optional | No (audit only) | Shadow deploy; collect FPs before enforce |
| **Enforce + ML (CPU)** | On | Yes | Highest detection; accept ~3.3 s P95 |
| **Enforce + ML (GPU)** | On (CUDA EP) | Yes | Lower ML latency when CUDA available |
| **Async / eventual** | On | Deferred | Deliver first; quarantine on late high risk |

## Rules-only (lowest latency)

Omit the ONNX file and keep `require_ml_model=False` (default). Rule filter,
Ed25519 trust, and capability manifests still run. Contextual consistency checks
(`all-MiniLM-L6-v2`) only run when `task_objective` is set and
`sentence-transformers` is installed.

Measured with 200 clean and 200 malicious messages (signed envelopes, 20 warmup)
on an AMD Ryzen 7 7700 8-Core CPU running Linux (x86_64) and Python 3.12:

| Configuration | P50 | P95 | P99 |
|---------------|-----|-----|-----|
| Without `task_objective` (rules + trust + audit) | 0.15 ms | 0.27 ms | 0.34 ms |
| With `task_objective` (rules + trust + consistency + audit) | 7.22 ms | 20.40 ms | 37.04 ms |

Results vary by hardware, OS, Python version, and whether the consistency
embedding model is loaded (malicious messages caught by rules short-circuit
before consistency scoring, while clean messages incur the embedding pass).
Reproduce locally with `python benchmarks/rules_only_latency.py`.

```python
guard = AgentGuard(
    require_ml_model=False,
    mode="enforce",
    audit_log_path="./audit.jsonl",
)
```

## Monitor-only (zero blocking)

```python
guard = AgentGuard(mode="monitor", require_ml_model=True, audit_log_path="./audit.jsonl")
```

Decisions are logged; messages and tool calls are not blocked. Use this to
measure false positives on production traffic before switching to `enforce`.

## GPU ONNX

`MLRiskScorer` prefers `CUDAExecutionProvider` when onnxruntime reports it,
otherwise CPU. Install a CUDA build of onnxruntime (or `onnxruntime-gpu`)
and ensure drivers match your ORT version.

```bash
pip uninstall onnxruntime
pip install onnxruntime-gpu
python scripts/download_release_model.py
```

## Async / high-frequency pipelines

For chatty multi-agent graphs where ~3.3 s synchronous inspection is too slow:

1. Run **rules-only** (or monitor) on the hot path.
2. Offload ML scoring to a worker queue; quarantine or page on high risk.
3. Cap which hops call `inspect_message` (e.g. tool-return and external-facing agents only).

Adapters already wrap async LangGraph node functions; keep ML off the
critical path until GPU or async inspection is in place.

## Benchmark tip

```powershell
.\scripts\run_benchmark_evaluation.ps1 -RequireModel
```

See `benchmarks/results/report.md` for the latest P95 figures.
