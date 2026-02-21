from __future__ import annotations

import json
import logging
import os
from typing import Any

from redis.asyncio import Redis

from apps.shared.config import CONFIG

logger = logging.getLogger(__name__)

_redis = Redis.from_url(os.getenv("REDIS_URL", CONFIG.redis_url), decode_responses=True)


async def get_json(key: str) -> dict[str, Any] | None:
    try:
        data = await _redis.get(key)
        if not data:
            return None
        return json.loads(data)
    except Exception as e:
        logger.debug("Redis get failed (cache miss, continuing without cache): %s", e)
        return None


async def set_json(key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    try:
        await _redis.set(key, json.dumps(payload), ex=ttl_seconds)
    except Exception as e:
        logger.debug("Redis set failed (result will not be cached): %s", e)
