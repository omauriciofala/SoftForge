import asyncio
import os
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, cast

from loguru import logger
from redis.asyncio import Redis

from src.config import settings

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local cutoff = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
local member = ARGV[5]

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local oldest_score = now
  if oldest and #oldest >= 2 then
    oldest_score = tonumber(oldest[2]) or now
  end
  return {0, count, tostring(oldest_score)}
end

redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, ttl)
return {1, count + 1, tostring(now)}
"""


@dataclass
class RateLimitResult:
    """Resultado da checagem de cota de requisições."""

    allowed: bool
    limit: int
    remaining: int
    reset_time: int
    retry_after: int


class BaseRateLimiter:
    """Interface abstrata para limitadores de taxa."""

    async def is_allowed(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        raise NotImplementedError

    def clear(self) -> None:
        pass


class MemoryRateLimiter(BaseRateLimiter):
    """
    Limitador Sliding Window em memória com alto desempenho (sub-milissegundo).
    Utilizado para testes automatizados offline e desenvolvimento local.
    """

    def __init__(self) -> None:
        self._windows: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
        self._ops_since_gc = 0

    def _evict_expired_keys(self, now: float, max_idle_seconds: float) -> None:
        stale_keys = [
            k
            for k, dq in self._windows.items()
            if not dq or dq[-1] <= now - max_idle_seconds
        ]
        for k in stale_keys:
            self._windows.pop(k, None)

    async def is_allowed(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        async with self._lock:
            now = time.time()
            cutoff = now - window_seconds
            self._ops_since_gc += 1
            if self._ops_since_gc >= 256 or len(self._windows) > 2048:
                self._evict_expired_keys(now, max(window_seconds, 60))
                self._ops_since_gc = 0

            timestamps = self._windows[key]

            # Remove timestamps fora da janela deslizante
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            count = len(timestamps)

            if count >= limit:
                oldest = timestamps[0]
                reset_time = int(oldest + window_seconds)
                retry_after = max(1, int(reset_time - now))
                return RateLimitResult(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_time=reset_time,
                    retry_after=retry_after,
                )

            # Registra a requisição atual
            timestamps.append(now)
            remaining = limit - (count + 1)
            reset_time = int(now + window_seconds)

            return RateLimitResult(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_time=reset_time,
                retry_after=0,
            )

    def clear(self) -> None:
        self._windows.clear()
        self._ops_since_gc = 0


class RedisRateLimiter(BaseRateLimiter):
    """
    Limitador Sliding Window distribuído baseado em Redis Sorted Sets (ZSET).
    Executa atomicamente ZREMRANGEBYSCORE, ZCARD e ZADD via script Lua com expiração automática.
    """

    def __init__(self, redis_client: Redis, fallback: MemoryRateLimiter) -> None:
        self.redis = redis_client
        self.fallback = fallback

    async def is_allowed(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        try:
            now = time.time()
            cutoff = now - window_seconds
            redis_key = f"rl:{key}"
            member = f"{now}:{uuid.uuid4().hex[:8]}"

            raw_res = await cast(
                Any,
                self.redis.eval(
                    _SLIDING_WINDOW_LUA,
                    1,
                    redis_key,
                    str(now),
                    str(cutoff),
                    str(limit),
                    str(window_seconds + 5),
                    member,
                ),
            )
            allowed_flag = int(raw_res[0])
            count = int(raw_res[1])
            ref_score = float(raw_res[2])

            if allowed_flag == 0:
                reset_time = int(ref_score + window_seconds)
                retry_after = max(1, int(reset_time - now))
                return RateLimitResult(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_time=reset_time,
                    retry_after=retry_after,
                )

            remaining = max(0, limit - count)
            reset_time = int(now + window_seconds)

            return RateLimitResult(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_time=reset_time,
                retry_after=0,
            )
        except Exception as exc:
            logger.warning(
                f"[RateLimit] Falha ao comunicar com Redis ({exc}). Ativando fallback em memória."
            )
            return await self.fallback.is_allowed(key, limit, window_seconds)

    def clear(self) -> None:
        self.fallback.clear()


# Singletons
_memory_limiter = MemoryRateLimiter()
_rate_limiter: BaseRateLimiter | None = None


def get_rate_limiter() -> BaseRateLimiter:
    """Retorna o limitador ativo (MemoryLimiter para dev/testes ou Redis em produção)."""
    global _rate_limiter

    # Se estiver rodando pytest ou em desenvolvimento local, usa o limitador em memória
    if os.environ.get("TESTING", "").strip().lower() in ("1", "true") or settings.ENVIRONMENT == "development":
        return _memory_limiter

    if _rate_limiter is None:
        try:
            redis_client = Redis.from_url(settings.REDIS_URL, decode_responses=False)
            _rate_limiter = RedisRateLimiter(redis_client, fallback=_memory_limiter)
        except Exception:
            _rate_limiter = _memory_limiter

    return _rate_limiter
