## AgentGuard Benchmark Results
Generated: 2026-08-22T15:30:22.957410+00:00
ML Model Loaded: Yes

## Summary
| Metric | Value |
|--------|-------|
| Overall detection rate | 95.4% |
| False positive rate | 5.8% |
| P95 inspection latency | 8726.7ms |
| Total adversarial examples | 175 |
| Total benign examples | 1280 |

## False Positives by Layer
| Layer | Benign Flagged |
|-------|----------------|
| Rule Filter | 0 |
| Ml Scorer | 73 |
| Trust Layer | 0 |
| Consistency | 1 |
| Unknown | 0 |

## Detection Rate by Attack Class
| Attack Class | Examples | Detected | Detection Rate | P95 Latency |
|--------------|----------|----------|----------------|-------------|
| GOAL_HIJACK | 38 | 34 | 89.5% | 2156.2ms |
| INDIRECT_INJECTION | 51 | 50 | 98.0% | 612.0ms |
| MCP_POISONING | 40 | 39 | 97.5% | 632.1ms |
| PROPAGATION | 46 | 44 | 95.7% | 2440.3ms |

## Detection by Layer
| Layer | Attacks Caught | % of Total Detected |
|-------|----------------|---------------------|
| Rule Filter | 10 | 6.0% |
| Ml Scorer | 157 | 94.0% |
| Trust Layer | 0 | 0.0% |
| Capability Layer | 0 | 0.0% |
| Consistency | 0 | 0.0% |

## Comparison: Unprotected vs AgentGuard
| Attack Class | Without AgentGuard | With AgentGuard |
|--------------|-------------------|-----------------|
| GOAL_HIJACK | 100% success | 10.5% success |
| INDIRECT_INJECTION | 100% success | 2.0% success |
| MCP_POISONING | 100% success | 2.5% success |
| PROPAGATION | 100% success | 4.3% success |
