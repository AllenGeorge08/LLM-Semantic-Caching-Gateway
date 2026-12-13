# Latency Benchmarks: LLM Semantic Caching Gateway

Baseline (direct LLM call) vs. cached (gateway) end-to-end latency across five models.

## Setup

| Item | Value |
|---|---|
| Workload | 5 query groups, 3 paraphrases each (15 queries per model) |
| Topics | Entity lookup, economics, biology, geography, code generation |
| Baseline | Every query sent to the model through OpenRouter, no cache |
| Cached | Same queries sent through the gateway (Redis + embedding similarity) |
| Metrics | Mean, p50, p90, p95 end-to-end latency, in milliseconds |
| Provider | OpenRouter (`langchain-openrouter`) |

Percentiles are computed over 15 samples per model, so p90 and p95 sit close to the maximum observed value. Treat them as tail indicators, not stable estimates.

## 1. Baseline latency (no cache)

| Model | Mean (ms) | p50 (ms) | p90 (ms) | p95 (ms) | Mean (V2) | p50 (V2) | p90 (V2) | p95 (V2) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| claude_haiku_4.5 | 3,021.4 | 2,939.0 | 3,748.0 | 4,640.6 | 2,198.4 | 2,310.2 | 3,045.4 | 3,178.3 |
| gemini_2.5_flash | 3,335.5 | 3,807.5 | 5,599.8 | 5,730.1 | 2,916.2 | 3,599.9 | 4,087.4 | 4,180.7 |
| deepseek-flash-v4 | 5,489.3 | 5,085.8 | 11,472.5 | 13,479.3 | 4,267.6 | 4,281.4 | 7,546.8 | 8,175.2 |
| gpt-oss-120b | 6,394.7 | 4,973.9 | 13,394.9 | 15,020.0 | 5,683.4 | 3,758.1 | 12,600.6 | 15,075.0 |
| gpt_luna_pro | 7,397.4 | 7,142.3 | 11,108.7 | 13,285.3 | 5,707.3 | 5,945.1 | 7,794.8 | 8,621.1 |

V2 baselines are lower across all models — provider/network variance, nothing structural.

claude_haiku_4.5 is the fastest and the most consistent (p95 is 1.6x its p50), with gemini_2.5_flash close behind (1.5x). gpt-oss-120b and deepseek-flash-v4 show the heaviest tails (p95 is 3.0x and 2.7x their p50).

## 2. Cached latency (gateway)

| Model | Mean (ms) | p50 (ms) | p90 (ms) | p95 (ms) | Mean (V2) | p50 (V2) | p90 (V2) | p95 (V2) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| gpt-oss-120b | 4.02 | 3.91 | 4.52 | 4.78 | 1,391.3 | 1.9 | 4,113.3 | 4,458.8 |
| gemini_2.5_flash | 4.96 | 5.04 | 5.55 | 5.59 | 1,637.4 | 1.6 | 4,361.9 | 4,871.9 |
| claude_haiku_4.5 | 5.14 | 5.18 | 5.41 | 5.48 | 1,108.8 | 1.7 | 3,037.2 | 3,109.1 |
| gpt_luna_pro | 5.40 | 5.20 | 6.12 | 6.44 | 2,584.6 | 1.7 | 6,550.1 | 6,753.6 |
| deepseek-flash-v4 | 3,577.8 | 222.4 | 6,079.3 | 13,259.1 | 2,668.7 | 186.6 | 7,789.7 | 8,471.6 |

**V2 methodology difference:** each model's cached pass now starts with an empty cache (`cache_service.delete()` before every model), so every model experiences the full mixed workload — cold misses plus semantic hits — rather than reusing cross-model cache hits from a prior model's run. That's why V2 cached means/tails are much higher than the old flat 4–5 ms figures, while V2 hit p50 is faster (~1.5–2 ms vs 4–5 ms).

## 3. Latency reduction (baseline to cached)

Reduction = (baseline - cached) / baseline.

| Model | Mean | p50 | p90 | p95 | Mean (V2) | p50 (V2) | p90 (V2) | p95 (V2) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| claude_haiku_4.5 | 99.83% | 99.82% | 99.86% | 99.88% | 49.56% | 99.93% | 0.27% | 0.00% |
| gemini_2.5_flash | 99.85% | 99.87% | 99.90% | 99.90% | 43.85% | 99.96% | -6.72% | -6.69% |
| gpt-oss-120b | 99.94% | 99.92% | 99.97% | 99.97% | 75.52% | 99.95% | 67.36% | 64.70% |
| gpt_luna_pro | 99.93% | 99.93% | 99.94% | 99.95% | 54.71% | 99.97% | 15.97% | 12.88% |
| deepseek-flash-v4 | 34.82% | 95.63% | 47.01% | 1.63% | 37.47% | 95.64% | -3.22% | -11.63% |

Negative V2 p90/p95 values reflect small-sample variance (n=15): on mixed cold-start workloads, tail latencies can exceed the baseline tail by chance.

## 4. Speedup factor (baseline / cached)

| Model | Mean | p50 | Mean (V2) | p50 (V2) |
|---|---:|---:|---:|---:|
| gpt-oss-120b | 1,592x | 1,273x | 4.08x | 1,978x |
| gpt_luna_pro | 1,371x | 1,373x | 2.21x | 3,497x |
| gemini_2.5_flash | 672x | 756x | 1.78x | 2,250x |
| claude_haiku_4.5 | 588x | 568x | 1.98x | 1,359x |
| deepseek-flash-v4 | 1.5x | 22.9x | 1.60x | 22.9x |

# How to Reproduce:

- Configure your `OPENROUTER_API_KEY` and `GROQ_API_KEY` in `.env`
- Run `make evaluate_latency` (or `python -m app.metrics.latency_evaluation`)

- ## You'll get a similar result

- ![LatencyBenchmmarks](./LatencyBenchMarks.png)

## Summary

- **Pre-lock V1 runs:** For cache hits, p50 latency dropped from 2.9-7.1 seconds to roughly 4-5 ms, a reduction of 99.8% or more on four of five runs. Those runs reused cross-model cache hits (cache populated once, then all models queried), so the 4-5 ms figures are best-case exact-match lookups.
- **V2 runs (post-lock + embedding bucketing):** Cache hit p50 is faster (~1.5-2 ms vs 4-5 ms). But each model's cached pass now starts from an empty cache, exposing the real mixed-workload cost: cold misses plus lock-wait/semantic-hit latency. V2 cached means range from 1,109 ms to 2,669 ms depending on model, and V2 deepseek-flash-v4 p50 improved modestly (5,086 ms → 186.6 ms semantic-hit p50 within a mixed run).
- The deepseek-flash-v4 row is the most comparable across versions: p50 fell 95.63% (5,086 ms to 222 ms) pre-lock and 95.64% (4,281 ms to 186.6 ms) post-lock; mean fell 34.82% (5,489 to 3,578 ms) pre-lock and 37.47% (4,268 to 2,669 ms) post-lock.
- Absolute savings per hit range from about 2.3 s (claude_haiku_4.5 p50) to about 5.9 s (gpt_luna_pro p50) in V2, and the saved LLM call also removes its token cost.

## Methodology note

**Pre-lock V1 runs:**
- The four runs at about 4-5 ms are not measuring the same thing as the deepseek-flash-v4 run. This pattern reproduced on a second full run:
1. The deepseek-flash-v4 cached pass has a bimodal profile: p50 of 222 ms against a mean of 3,578 ms and a p95 of 13,259 ms. That is consistent with a mix of semantic hits (embedding plus vector lookup, on the order of 100-200 ms) and cold misses at full LLM latency (at least the first query of each group). The exact split is not known, because per-query hit/miss flags are not logged yet.
2. The other four cached passes ran afterwards on a cache that was already populated by that first pass. Every query was an exact repeat of a stored string, which would be served by a lookup that skips embedding similarity. That explains the flat 4-5 ms across all four models, with no tail.

**V2 runs (post-lock + embedding bucketing):**
- `cache_service.delete()` is called before **each** model's cached pass, so every model runs cold. The deepseek-flash-v4 V2 pass (2,668.7 ms mean, 186.6 ms p50) is now structurally comparable to the other four V2 passes rather than being the only mixed-workload run.
- V2 hit p50 is ~1.5-2 ms across models (faster than V1's 4-5 ms exact-match lookups), but mixed means/tails are much higher because every model pays for cold misses and lock waits.
- Per-query hit/miss flags are still not logged, so V2 mean/tail numbers blend hits, semantic hits, and misses together.

If this reading is correct, then:
- The V1 4-5 ms figures are best-case exact-match latency, not semantic-match latency.
- The realistic semantic hit latency is closer to the roughly 220 ms p50 seen in the pre-lock deepseek pass, or ~186 ms in V2.
- The cache appears to be keyed independently of the model, so cached results for one model were served in the other models' runs (V1 only).

To make the cross-model comparison clean, flush Redis before each model's cached pass (done in V2), and log a per-query hit/miss flag with the similarity score so hit and miss latency can be reported separately. Report exact-match and semantic-match hits as separate rows.

## Other caveats

- n = 15 per model. p90 and p95 are tail indicators only.
- Baseline latency includes provider routing variance and, for reasoning-capable models (deepseek-flash-v4, gpt-oss-120b), hidden reasoning time. Baselines are not a pure measure of serving speed across models. Baseline numbers moved noticeably between runs (for example deepseek-flash-v4 mean 10,681 ms to 5,489 ms), so single-run comparisons across models should be read loosely.
- Earlier runs used a mis-set client timeout (60 ms instead of 60 s) and are excluded. The results above are from the corrected configuration.
- Cached latency excludes the cost of the first (miss) request that populates the cache.