"""
services/redis_service.py — Redis cache + rate limit helper.
- Cache: avoids re-downloading the same URL
- Rate limit: per-user daily download counter (TTL = midnight)
- Queue: tracks active downloads
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

import redis.asyncio as aioredis
from config import settings

logger = logging.getLogger(__name__)

# ── Module-level Redis client (initialized at startup) ────────
_redis: Optional[aioredis.Redis] = None


async def init_redis() -> None:
    global _redis
    _redis = aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
        max_connections=20,
    )
    await _redis.ping()
    logger.info("✅ Redis connected")


async def close_redis() -> None:
    if _redis:
        await _redis.aclose()
    logger.info("🔌 Redis connection closed")


def _get_redis() -> aioredis.Redis:
    if _redis is None:
        raise RuntimeError("Redis not initialized. Call init_redis() first.")
    return _redis


# ─────────────────────────────────────────────────────────────
# URL CACHE
# Cache key: "cache:{url_hash}"
# Value: JSON with download info (direct_url, title, etc.)
# TTL: 3 hours
# ─────────────────────────────────────────────────────────────

CACHE_TTL = 3 * 60 * 60  # 3 hours in seconds


def _url_key(url: str) -> str:
    import hashlib
    return "cache:" + hashlib.sha256(url.encode()).hexdigest()


async def get_cached_download(url: str) -> Optional[dict]:
    """Return cached download info or None."""
    r = _get_redis()
    data = await r.get(_url_key(url))
    if data:
        logger.debug(f"🎯 Cache HIT for URL")
        return json.loads(data)
    return None


async def set_cached_download(url: str, info: dict) -> None:
    """Cache download info for 3 hours."""
    r = _get_redis()
    await r.setex(_url_key(url), CACHE_TTL, json.dumps(info))
    logger.debug(f"💾 Cached download info")


async def invalidate_cache(url: str) -> None:
    r = _get_redis()
    await r.delete(_url_key(url))


# ─────────────────────────────────────────────────────────────
# RATE LIMITING (per-user daily counter)
# Key: "ratelimit:{user_id}:{date}"
# TTL: until midnight UTC
# ─────────────────────────────────────────────────────────────

def _rate_key(user_id: int) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"ratelimit:{user_id}:{today}"


def _seconds_until_midnight() -> int:
    now = datetime.now(timezone.utc)
    midnight = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int((midnight - now).total_seconds())


async def increment_user_downloads(user_id: int) -> int:
    """Increment user's daily download count. Returns new count."""
    r = _get_redis()
    key = _rate_key(user_id)
    count = await r.incr(key)
    if count == 1:
        # Set TTL only on first increment
        await r.expire(key, _seconds_until_midnight())
    return count


async def get_user_downloads_today(user_id: int) -> int:
    r = _get_redis()
    val = await r.get(_rate_key(user_id))
    return int(val) if val else 0


async def reset_user_downloads(user_id: int) -> None:
    r = _get_redis()
    await r.delete(_rate_key(user_id))


# ─────────────────────────────────────────────────────────────
# ACTIVE DOWNLOADS TRACKING
# Prevents same user from spamming multiple concurrent downloads
# ─────────────────────────────────────────────────────────────

async def mark_user_downloading(user_id: int) -> bool:
    """
    Marks user as currently downloading. Returns True if lock acquired,
    False if already downloading.
    """
    r = _get_redis()
    key = f"downloading:{user_id}"
    # NX = only set if not exists | EX = expire in 120s (safety timeout)
    result = await r.set(key, "1", nx=True, ex=120)
    return result is True


async def clear_user_downloading(user_id: int) -> None:
    r = _get_redis()
    await r.delete(f"downloading:{user_id}")


# ─────────────────────────────────────────────────────────────
# SPAM PROTECTION (anti-flood)
# ─────────────────────────────────────────────────────────────

async def check_spam(user_id: int, window_seconds: int = 3) -> bool:
    """
    Returns True if user is spamming (sent message within window).
    """
    r = _get_redis()
    key = f"spam:{user_id}"
    result = await r.set(key, "1", nx=True, ex=window_seconds)
    return result is None  # None means key already existed → spam
