import os
import hashlib
import uuid
import redis
import time

from sentence_transformers import SentenceTransformer
from redisvl.utils.vectorize import HFTextVectorizer
from redisvl.extensions.cache.embeddings import EmbeddingsCache
from redisvl.extensions.cache.llm import SemanticCache
from app.schemas.request import ChatRequest
from app.schemas.response import ChatResponse
from app.metrics.evaluation import SemanticCacheEvaluator
from app.config.config import (
    EMBEDDING_MODEL,
    TTL,
    DISTANCE_THRESHOLD,
    LOCK_TTL_MS,
    LOCK_POLL_INTERVAL,
    LOCK_MAX_WAIT_SECONDS,
    BUCKET_BIN_WIDTH,
)
from app.providers.llm_providers import Router
from dotenv import load_dotenv
from fastapi import HTTPException

load_dotenv()

router = Router()

encoder = SentenceTransformer("all-mpnet-base-v2")

# Docker.yaml
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

r = redis.Redis.from_url(REDIS_URL)

try:
    r.ping()
    print("Redis connected")
except redis.exceptions.ConnectionError as e:
    raise RuntimeError(f"Cannot reach Redis at {REDIS_URL}: {e}") from e
except redis.exceptions.RedisError as e:
    raise RuntimeError(f"Redis error: {e}") from e

vectorizer = HFTextVectorizer(
    model=EMBEDDING_MODEL, cache=EmbeddingsCache(redis_client=r, ttl=3600)
)

dist_threshold = DISTANCE_THRESHOLD


semantic_cache = SemanticCache(
    name="LLM-Gateway-Cache",
    vectorizer=vectorizer,
    redis_client=r,
    distance_threshold=dist_threshold,
    ttl=TTL,
)

supported_models = router.supported_models()
evaluator = SemanticCacheEvaluator()


def _embedding_bucket(prompt: str) -> str:
    """Quantize the prompt embedding into a coarse bucket ID for lock sharding.

    Nearby vectors (paraphrases) quantize to the same bins, so they share a
    lock and serialize on the first LLM call. Unrelated prompts land in
    different buckets and proceed independently.
    """
    vector = encoder.encode(prompt)
    bins = [int(round(float(v) / BUCKET_BIN_WIDTH)) for v in vector]
    bucket_hash = hashlib.sha256(",".join(str(b) for b in bins).encode()).hexdigest()[:12]
    return f"sem_cache:lock:bucket:{bucket_hash}"


def _acquire_lock(lock_key: str, token: str) -> bool:
    """Try to acquire a distributed Redis lock. Returns True if we won."""
    try:
        return bool(r.set(lock_key, token, nx=True, px=LOCK_TTL_MS))
    except Exception:
        # Redis unavailable: degrade gracefully, caller proceeds without lock
        return False


_RELEASE_LOCK_SCRIPT = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


def _release_lock(lock_key: str, token: str) -> None:
    """Release the lock only if we still own it (compare-and-delete via Lua)."""
    try:
        r.eval(_RELEASE_LOCK_SCRIPT, 1, lock_key, token)
    except Exception:
        pass


class CacheService:
    def get_or_set(self, query: ChatRequest):

        model = query.llm_model
        if model not in supported_models:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "unsupported_model",
                    "model": query.llm_model,
                    "supported": supported_models,
                },
            )

        # Retrieving the cache..
        cache_start = time.perf_counter()
        cached = self.check(query)
        cache_latency = (time.perf_counter() - cache_start) * 1000

        if cached:
            distance = float(cached[0]["vector_distance"])
            similarity = 1 - distance

            return ChatResponse(
                response=cached[0]["response"],
                cache_hit=True,
                similarity_score=similarity,
                cache_latency=cache_latency,
                llm_latency=0.0,
            )

        # Cache miss — serialize concurrent requests for the same (or
        # semantically similar) prompt behind a Redis lock on the embedding
        # bucket, so only one caller hits the LLM.
        lock_key = _embedding_bucket(query.prompt)
        token = str(uuid.uuid4())
        lock_acquired = _acquire_lock(lock_key, token)

        if lock_acquired:
            # Holder: call the LLM, store the result, release the lock.
            try:
                llm_latency_start = time.perf_counter()
                resp = router.invoke(query.llm_model, query.prompt)
                llm_latency_final = (time.perf_counter() - llm_latency_start) * 1000
                self.store(query.prompt, resp)
                return ChatResponse(
                    response=resp,
                    cache_hit=False,
                    similarity_score=None,
                    cache_latency=cache_latency,
                    llm_latency=llm_latency_final,
                )
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e)) from e
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"LLM call failed: {e}") from e
            finally:
                _release_lock(lock_key, token)

        # Waiter: poll the cache until the holder populates it, then fall back
        # to calling the LLM directly if we time out.
        deadline = time.perf_counter() + LOCK_MAX_WAIT_SECONDS
        while time.perf_counter() < deadline:
            time.sleep(LOCK_POLL_INTERVAL)
            cached = self.check(query)
            if cached:
                distance = float(cached[0]["vector_distance"])
                similarity = 1 - distance
                return ChatResponse(
                    response=cached[0]["response"],
                    cache_hit=True,
                    similarity_score=similarity,
                    cache_latency=cache_latency,
                    llm_latency=0.0,
                )

        # Fallback: no cache entry appeared within the wait window. Call the
        # LLM directly without a lock.
        llm_latency_start = time.perf_counter()
        try:
            resp = router.invoke(query.llm_model, query.prompt)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"LLM call failed: {e}") from e

        llm_latency_final = (time.perf_counter() - llm_latency_start) * 1000
        self.store(query.prompt, resp)

        return ChatResponse(
            response=resp,
            cache_hit=False,
            similarity_score=None,
            cache_latency=cache_latency,
            llm_latency=llm_latency_final,
        )

    def check(self, query: ChatRequest):
        return semantic_cache.check(
            query.prompt, return_fields=["response", "vector_distance"]
        )

    def store(self, prompt, response):
        return semantic_cache.store(prompt=prompt, response=response)

    def delete(self):
        return semantic_cache.clear()


cache_service = CacheService()
