"""Зашифрованный Redis-кэш с ограничением времени ожидания."""

import asyncio
import logging
import time

from cryptography.fernet import InvalidToken
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from app.config import REDIS
from app.core.security import cipher

client = (
    Redis.from_url(
        REDIS,
        socket_connect_timeout=0.4,
        socket_timeout=0.4,
        retry=Retry(NoBackoff(), 0),
    )
    if REDIS
    else None
)
retry_at = 0.0
logger = logging.getLogger(__name__)


async def cache(key: str, value: str | None = None, ttl: int = 900) -> str | None:
    """Получить, заменить либо удалить запись. При сбое пропускать Redis 30 секунд."""
    global retry_at
    if client is not None and time.monotonic() >= retry_at:
        try:
            async with asyncio.timeout(1):
                if value is None:
                    data = await client.get(key)
                    return cipher.decrypt(data).decode() if data else None
                if value:
                    await client.set(key, cipher.encrypt(value.encode()), ex=ttl)
                else:
                    await client.delete(key)
        except (RedisError, OSError, InvalidToken):
            retry_at = time.monotonic() + 30
            logger.warning("Кэш недоступен. Используется SQL.")
    return None
