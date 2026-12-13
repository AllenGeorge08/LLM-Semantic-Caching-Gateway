# Changes: Redis lock for cache stampede protection

## Implementation

### 1. Distributed Redis lock
- Added `acquire_lock` / `release_lock` helpers in `app/cache/cache.py`.
- Lock acquired via `SET lock_key <token> NX PX <ttl_ms>` (atomic, expires automatically).
- Lock key: `semantic_cache:lock:<bucket_id>`.
- Token = UUID per request; release uses Lua compare-and-delete (`if get(key)==token then del(key)`) so a request never deletes another's lock.

### 2. Embedding-hash bucket strategy (quantized binning)

**How quantized binning works:**

1. Embed the prompt → vector (e.g., 768 floats from `redis/langcache-embed-v1`).
2. Quantize each dimension → snap each float to a bin by dividing by a bin width and flooring. Example with bin width `0.2`:
   - `0.12` → bin `0` (0.12 / 0.2 = 0)
   - `-0.04` → bin `-1` (-0.04 / 0.2 = -0.2 → -1)
   - `0.89` → bin `4` (0.89 / 0.2 = 4.45 → 4)
3. Combine bin IDs → concatenate into a string, then hash to a fixed-length bucket ID (e.g., `sha256("0--1-4-...")[:12]` → `a3f7d2`).
4. Lock key: `semantic_cache:lock:bucket:<bucket_id>`.

**Why it catches paraphrases:**

Embedding models place semantically similar prompts close together in vector space. "What is Redis?" and "Explain Redis to me" produce nearby vectors, so most dimensions quantize to the same bin → same bucket ID → same lock → serialized. Unrelated prompts fall into distant bins → different buckets → independent.

**Coarse vs. fine bin width tradeoff:**
- **Coarse bins** (wide): more paraphrases share a bucket → better dedup, but more false contention (unrelated prompts block each other).
- **Fine bins** (narrow): less false contention, but paraphrases more likely to land in different buckets → duplicate LLM calls.

**Concrete example:**
```
Prompt A: "What is Redis?"
Embedding:  [0.12, -0.04, 0.89, ...]
Quantized (width 0.2): [0, -1, 4, ...]
Bucket: "sem_cache:lock:bucket:a3f7d2"

Prompt B: "Explain Redis to me"   ← nearby vector
Embedding:  [0.11, -0.03, 0.87, ...]
Quantized (width 0.2): [0, -1, 4, ...]   ← same bins
Bucket: "sem_cache:lock:bucket:a3f7d2"   ← SAME lock → serialized

Prompt C: "How do I reverse a linked list?"   ← far vector
Embedding:  [-0.45, 0.91, 0.02, ...]
Quantized: [-3, 5, 0, ...]   ← different bins
Bucket: "sem_cache:lock:bucket:9e1b44"   ← different lock → independent
```

**Tunables:** bin width (quantization granularity), which dimensions to include (all vs. top-K variance), hash length for bucket ID.

### 3. Lock TTL
- `PX 60000` — lock expires after 60 seconds if not released (deadlock protection if holder crashes).

### 4. Poll interval
- Waiters sleep 2 seconds between cache re-checks while waiting for the lock holder to populate the cache.

### 5. Fallback behavior
- Waiter re-checks cache after each poll; if hit, returns cached response (`cache_hit=True`).
- If waiter exhausts retries (lock TTL window) with no hit, it calls the LLM directly (never blocks forever).
- If Redis lock operations fail entirely, degrade to the existing miss path (call LLM, store).

### 6. Holder flow
1. Acquire lock.
2. Call LLM.
3. Store result in `semantic_cache`.
4. Release lock (compare-and-delete).
5. Return response with `cache_hit=False`.

### 7. Waiter flow
1. Fail to acquire lock.
2. Sleep 2s, re-check cache.
3. On hit → return cached. On miss → repeat up to TTL window.
4. On timeout → call LLM directly.

---

## Tradeoffs

| Tradeoff | Impact |
|---|---|
| **Added latency** | Waiters add ~2s polling before getting a cache hit; still far faster than an LLM call (seconds). |
| **False contention** | Unrelated prompts that hash to the same bucket block each other (waiter waits for an unrelated LLM call). |
| **False negatives** | Paraphrases that hash to different buckets still trigger duplicate LLM calls. Coarser buckets reduce false positives but increase false negatives. |
| **Bucket instability** | Changing/upgrading the embedding model changes bucket assignments; existing cache entries become unreachable under new buckets until re-populated. |
| **Skewed buckets** | Popular topics become hot spots with high contention; rare buckets see little use. |
| **Complexity** | New lock acquire/poll/release/fallback logic to maintain and test. |
| **Deadlock risk** | Mitigated by 60s TTL, owner tokens, compare-and-delete release, `finally` block, and LLM fallback on timeout. |
| **Availability** | No new external dependency (Redis already required); lock failures degrade gracefully to direct LLM path. |
