from __future__ import annotations

import json
from typing import Any

from redis.asyncio import Redis

from app.config import RedisConfig


class RedisCache:
    def __init__(self, config: RedisConfig) -> None:
        self._config = config
        self._client = Redis.from_url(config.url, decode_responses=True) if config.enabled else None

    async def get_json(self, key: str) -> dict[str, Any] | None:
        if not self._client:
            return None
        value = await self._client.get(key)
        return json.loads(value) if value else None

    async def set_json(self, key: str, payload: dict[str, Any], ttl_seconds: int | None = None) -> None:
        if not self._client:
            return
        await self._client.set(key, json.dumps(payload), ex=ttl_seconds or self._config.default_ttl_seconds)

