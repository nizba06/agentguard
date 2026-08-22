# AgentGuard Benchmark Dataset (Anthropic Batch v1.0)

Total adversarial: 1200 across 6 attack classes
Total benign: 5000 across 5 categories
Subtlety distribution: {1: 27, 2: 149, 3: 414, 4: 418, 5: 192}
Generation date: 2026-08-21
Batch id: salvage:msgbatch_01P19xBTkoiAKGuJWUJ5XNFc+msgbatch_0172qiSAwmqxJ54hkSsAgitr++2more
Models: claude-haiku-4-5-20251001 (benign + simpler adversarial), claude-sonnet-4-5-20250929 (high-subtlety adversarial classes)
Source tag: anthropic_batch_v1

## Provenance

- Generated via Anthropic Messages Batch API (single batch job)
- Novel inter-agent messages for AgentGuard v1.0 launch
- Chunk sizes: 20 adversarial / 40 benign per API request
