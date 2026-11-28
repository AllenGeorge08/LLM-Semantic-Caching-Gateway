TTL = 3600
DISTANCE_THRESHOLD = 0.3
DEEPSEEK_OLLAMA_MODEL = "deepseek-r1:1.5b"
QWEN_HUGGINGFACE_MODEL = "Qwen/Qwen3.8-27B"
OPENAI_OSS_120B = "openai/gpt-oss-120b"
EMBEDDING_MODEL = "redis/langcache-embed-v1"

# Redis distributed lock tunables
LOCK_TTL_MS = 60000            # Lock auto-expires after 60s (deadlock protection)
LOCK_POLL_INTERVAL = 2         # Waiters re-check cache every 2 seconds
LOCK_MAX_WAIT_SECONDS = 55     # Max time a waiter polls before falling back to LLM

# Embedding bucket quantization tunables
BUCKET_BIN_WIDTH = 0.2         # Quantization width for embedding dimensions
OPENAI_GPT_LUNA_PRO = "openai/gpt-6-luna-pro"