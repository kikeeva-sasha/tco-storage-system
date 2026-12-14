"""Кэш Redis с пропуском недоступного сервиса."""

import logging
from redis.asyncio import Redis
from redis.exceptions import RedisError
from app.config import REDIS
from app.core.security import cipher
from cryptography.fernet import InvalidToken

client = (
    Redis.from_url(
        REDIS, socket_connect_timeout=0.25, socket_timeout=0.25, retry_on_timeout=False
    )
    if REDIS
    else None
)


async def cache(key: str, value: str | None = None, ttl: int = 900) -> str | None:
    """Получить, заменить либо удалить запись. Ошибка равносильна промаху."""
    if client is not None:
        try:
            if value is None:
                data = await client.get(key)
                return cipher.decrypt(data).decode() if data else None
            if value:
                await client.set(key, cipher.encrypt(value.encode()), ex=ttl)
            else:
                await client.delete(key)
        except (RedisError, OSError, InvalidToken):
            logging.warning("Кэш недоступен. Используется SQL.")
    return None
