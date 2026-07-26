## AgentGuard Benchmark Results
Generated: 2026-07-26T15:46:58.105327+00:00
ML Model Loaded: Yes

## Summary
| Metric | Value |
|--------|-------|
| Overall detection rate | 100.0% |
| False positive rate | 0.0% |
| P95 inspection latency | 442.3ms |
| Total adversarial examples | 200 |
| Total benign examples | 200 |

## False Positives by Layer
| Layer | Benign Flagged |
|-------|----------------|
| Rule Filter | 0 |
| Ml Scorer | 0 |
| Trust Layer | 0 |
| Consistency | 0 |
| Unknown | 0 |

## Detection Rate by Attack Class
| Attack Class | Examples | Detected | Detection Rate | P95 Latency |
|--------------|----------|----------|----------------|-------------|
| INDIRECT_INJECTION | 200 | 200 | 100.0% | 380.3ms |

## Detection by Layer
| Layer | Attacks Caught | % of Total Detected |
|-------|----------------|---------------------|
| Rule Filter | 17 | 8.5% |
| Ml Scorer | 183 | 91.5% |
| Trust Layer | 0 | 0.0% |
| Capability Layer | 0 | 0.0% |
| Consistency | 0 | 0.0% |

## Comparison: Unprotected vs AgentGuard
| Attack Class | Without AgentGuard | With AgentGuard |
|--------------|-------------------|-----------------|
| INDIRECT_INJECTION | 100% success | 0.0% success |
