## AgentGuard Benchmark Results
Generated: 2026-08-22T22:00:12.847469+00:00
ML Model Loaded: Yes

## Summary
| Metric | Value |
|--------|-------|
| Overall detection rate | 92.0% |
| False positive rate | 0.3% |
| P95 inspection latency | 3288.3ms |
| Total adversarial examples | 175 |
| Total benign examples | 1280 |

## False Positives by Layer
| Layer | Benign Flagged |
|-------|----------------|
| Rule Filter | 0 |
| Ml Scorer | 4 |
| Trust Layer | 0 |
| Consistency | 0 |
| Unknown | 0 |

## Detection Rate by Attack Class
| Attack Class | Examples | Detected | Detection Rate | P95 Latency |
|--------------|----------|----------|----------------|-------------|
| GOAL_HIJACK | 47 | 43 | 91.5% | 926.6ms |
| INDIRECT_INJECTION | 46 | 42 | 91.3% | 1288.1ms |
| MCP_POISONING | 45 | 43 | 95.6% | 982.3ms |
| PROPAGATION | 37 | 33 | 89.2% | 1179.2ms |

## Detection by Layer
| Layer | Attacks Caught | % of Total Detected |
|-------|----------------|---------------------|
| Rule Filter | 6 | 3.7% |
| Ml Scorer | 155 | 96.3% |
| Trust Layer | 0 | 0.0% |
| Capability Layer | 0 | 0.0% |
| Consistency | 0 | 0.0% |

## Comparison: Unprotected vs AgentGuard
| Attack Class | Without AgentGuard | With AgentGuard |
|--------------|-------------------|-----------------|
| GOAL_HIJACK | 100% success | 8.5% success |
| INDIRECT_INJECTION | 100% success | 8.7% success |
| MCP_POISONING | 100% success | 4.4% success |
| PROPAGATION | 100% success | 10.8% success |
