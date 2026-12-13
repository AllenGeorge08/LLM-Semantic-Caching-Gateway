# Semantic Cache Threshold Comparison

Evaluation of the semantic cache across four distance thresholds (0.30, 0.50, 0.75, 0.90) on 105 labeled queries, with `gpt_luna_pro` as the backing LLM.

## Setup

#### How to Reproduce

- Tune the `DISTANCE_THRESHOLD` from `app/config/config.py`

- Run
```python
make evaluate
```

| Item | Value |
|---|---|
| Queries | 105 (80 expected hits: paraphrases of cached queries; 25 expected misses: near-miss and unrelated queries) |
| Cache | RedisVL semantic cache, cosine distance |
| Threshold meaning | `distance_threshold`: a cached entry is returned if its cosine distance to the query is within the threshold. **Lower is stricter.** |
| Backing LLM | gpt_luna_pro (via OpenRouter) |
| Positive class | "should be served from cache" |

Definitions:

- **TP**: expected hit, served from cache (correct hit)
- **FP**: expected miss, served from cache (wrong answer returned)
- **FN**: expected hit, sent to the LLM (missed saving)
- **TN**: expected miss, sent to the LLM (correct miss)
- **False-hit rate**: FP / (FP + TN), the share of queries that should miss but are served a cached answer
- **Balanced accuracy**: mean of recall and true-negative rate, which is robust to the 80/25 class imbalance

## Results

| Metric | 0.30 | 0.30 (V2, post-lock) | 0.50 | 0.50 (V2, post-lock) | 0.75 | 0.75 (V2, post-lock) | 0.90 | 0.90 (V2, post-lock) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Queries | 105 | 105 | 105 | 105 | 105 | 105 | 105 | 105 |
| Cache hits / misses | 62 / 43 | 63 / 42 | 105 / 0 | 105 / 0 | 105 / 0 | 105 / 0 | 105 / 0 | 105 / 0 |
| Cache hit ratio | 59.05% | 60.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Precision | **95.16%** | 93.65% | 76.19% | 76.19% | 76.19% | 76.19% | 76.19% | 76.19% |
| Recall | 73.75% | 73.75% | **100.00%** | **100.00%** | **100.00%** | **100.00%** | **100.00%** | **100.00%** |
| **False-hit rate** | **12.00%** | 16.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| Accuracy | 77.14% | 76.19% | 76.19% | 76.19% | 76.19% | 76.19% | 76.19% | 76.19% |
| Balanced accuracy | **80.88%** | 77.78% | 50.00% | 50.00% | 50.00% | 50.00% | 50.00% | 50.00% |
| F1 score | 83.10% | 82.52% | 86.49% | 86.49% | 86.49% | 86.49% | 86.49% | 86.49% |
| TP | 59 | 59 | 80 | 80 | 80 | 80 | 80 | 80 |
| FP | 3 | 4 | 25 | 25 | 25 | 25 | 25 | 25 |
| FN | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| TN | 22 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |

### V2 run notes (post-Redis lock + embedding bucketing)

**Threshold 0.30:**
- **1 additional hit vs. pre-lock** at threshold 0.30 (62 → 63), but it was a false positive: FP increased 3→4 and TN decreased 22→21.
- **Precision dropped 1.5pp** (95.16% → 93.65%); **accuracy dropped ~1pp** (77.14% → 76.19%); recall unchanged at 73.75%.
- The lock did not change TP/FN classification — it only shifted one borderline query from a correct miss (TN) to a wrong hit (FP). This is consistent with the embedding bucket allowing one more paraphrase through that happened to be within threshold of the wrong cached entry.
- Balanced accuracy dropped to 77.78% (from 80.88%), reinforcing that 0.30 remains the only discriminating threshold.

**Thresholds 0.50 / 0.75 / 0.90 — identical to pre-lock:**
- All 105 evaluation queries are within threshold of a pre-populated FAQ entry, so every request hits on the first check and the lock path is never exercised. Cache serves everything, including all 25 near-miss/unrelated queries that should be misses, so precision is stuck at 76.19% and the lock changes nothing.

**Summary of what changed with V2:**
- Added a distributed Redis lock (`SET NX PX`) keyed on an embedding-hash bucket to prevent cache stampedes when 50–100 users fire the same or semantically similar prompt at once.
- First caller in a bucket hits the LLM and stores the result; waiters poll every 2s for up to 55s, then fall back to calling the LLM directly.
- Lock TTL is 60s with owner-token compare-and-delete release (deadlock protection); Redis lock failures degrade gracefully to the direct-LLM miss path.
- Tunables moved to `config.py` (`LOCK_TTL_MS`, `LOCK_POLL_INTERVAL`, `LOCK_MAX_WAIT_SECONDS`, `BUCKET_BIN_WIDTH`).
- Only at threshold 0.30 — where real misses occur — did the lock affect results: one extra (wrong) hit, slightly lower precision/accuracy, unchanged recall.


- **Only 0.30 discriminates.** At 0.50, 0.75 and 0.90 every one of the 105 queries is served from cache, so the results are identical. These thresholds are too loose for this embedding model: all 25 near-miss queries sit within 0.50 distance of a cached entry.
- **At 0.30, 3 of 25 near-miss queries (12%) receive a wrong cached answer**, versus 100% at the looser thresholds. Precision is 95.16%.
- **0.30 gives up recall to get there.** 59 of 80 paraphrases hit (73.75%), and 21 are sent to the LLM unnecessarily. A miss costs an LLM call, while a false hit returns a wrong answer, so this is the safer side of the tradeoff.
- **Accuracy and F1 are not the deciding metrics here.** With 80 positives and 25 negatives, serving everything from cache already scores 76.19% accuracy and 86.49% F1, which is why the loose thresholds look competitive on those two. Balanced accuracy (80.88% vs 50.00%) and false-hit rate show the real difference.
- **There is an ambiguous band between 0.30 and 0.50.** It contains 43 queries: 21 that should hit and 22 that should miss. Raising the threshold within this band recovers paraphrases at roughly the same rate it admits wrong hits, which suggests the distance score alone cannot separate these cases cleanly.

## Latency

Latency figures from this evaluation run are not reported as cache-hit latency. The per-query timings in this harness (about 5-6 s at thresholds of 0.50 and above, and about 144 s on average at 0.30) are far above the lookup latency measured in isolation, and they do not isolate the embedding and vector-search path. The weighted-latency and speedup values this script printed are also omitted, because they combine milliseconds and seconds in one formula.

LLM latency on the miss path at 0.30 (43 misses), which the script printed with an "s" label but whose values are milliseconds:

| Metric | Value |
|---|---:|
| Average LLM latency | 7,094.8 ms |
| P50 LLM latency | 6,574.2 ms |
| P95 LLM latency | 13,638.2 ms |
| P99 LLM latency | 15,945.1 ms |

Cache vs. LLM latency across models is reported separately in the latency benchmark, with lookup timed on its own.

## Conclusion

Of the thresholds tested, **0.30 is the only usable operating point**: 95.16% precision and a 12% false-hit rate, at the cost of 73.75% recall. It is not yet tuned. Thresholds of 0.50 and above should not be used with this embedding model on this query set.

