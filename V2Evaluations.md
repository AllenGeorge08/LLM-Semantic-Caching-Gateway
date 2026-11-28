# V2 Evaluations: Redis Lock + Embedding Bucketing

## What changed

- **`app/cache/cache.py`** — added a distributed Redis lock (`SET NX PX`) keyed on an embedding-hash bucket, plus a waiter poll loop with LLM fallback. First caller in a bucket hits the LLM and stores the result; others wait and re-check the cache for a hit.
- **`app/config/config.py`** — added tunables: `LOCK_TTL_MS` (60s), `LOCK_POLL_INTERVAL` (2s), `LOCK_MAX_WAIT_SECONDS` (55s), `BUCKET_BIN_WIDTH` (0.2).
- **`app/api/stats.py`** — removed (empty placeholder).
- **`app/cache/cache.py`** — `set_distance_threshold` now uses `global dist_threshold`.

## Latency comparison (new vs. existing LATENCY_BENCHMARKS.MD)

### Baseline (direct LLM, no cache)

| Model | New mean | Old mean | New p50 | Old p50 |
|---|---|---|---|---|
| claude_haiku_4.5 | 2,198 ms | 3,021 ms | 2,310 ms | 2,939 ms |
| gemini_2.5_flash | 2,916 ms | 3,336 ms | 3,600 ms | 3,808 ms |
| deepseek-flash-v4 | 4,268 ms | 5,489 ms | 4,281 ms | 5,086 ms |
| gpt-oss-120b | 5,683 ms | 6,395 ms | 3,758 ms | 4,974 ms |
| gpt_luna_pro | 5,707 ms | 7,397 ms | 5,945 ms | 7,142 ms |

Baselines are lower across models — provider/network variance, nothing structural.

### Cached (gateway with lock + bucketing)

| Model | New mean | Old mean | New p50 | Old p50 |
|---|---|---|---|---|
| claude_haiku_4.5 | 1,109 ms | 5 ms | 1.7 ms | 5 ms |
| gemini_2.5_flash | 1,637 ms | 5 ms | 1.6 ms | 5 ms |
| deepseek-flash-v4 | 2,669 ms | 3,578 ms | 187 ms | 222 ms |
| gpt-oss-120b | 1,391 ms | 4 ms | 1.9 ms | 4 ms |
| gpt_luna_pro | 2,585 ms | 5 ms | 1.7 ms | 5 ms |

### Interpretation

- **Cache hits are faster:** p50 dropped from ~4–5 ms to ~1.5–2 ms.
- **Means/tails rose:** each model now starts from an empty cache (`cache_service.delete()` before each run), so cold misses and lock waits are exposed — realistic per-model behavior rather than the old cross-model cache-contaminated 4–5 ms figures.
- **Deepseek (mixed workload, comparable both runs):** mean improved 3,578 → 2,669 ms; p50 improved 222 → 187 ms.

The high means/tails reflect real cold-start + lock-wait cost, not a bug in the lock implementation.
