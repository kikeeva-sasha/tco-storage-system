"""Создание учётных записей и отзывных сессий."""

from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache
from app.core.security import hasher
from app.models import Ticket, User, now
from app.schemas import Account
from app.services.audit_service import record


def digest(token: str) -> str:
    """Получить идентификатор сессии из непрозрачного токена."""
    return sha256(token.encode()).hexdigest()


async def create_user(
    db: AsyncSession, data: Account, actor: User | None = None
) -> User:
    """Сохранить уникальную учётную запись."""
    user = User(
        **data.model_dump(exclude={"password"}),
        password_hash=await run_in_threadpool(hasher.hash, data.password),
    )
    db.add(user)
    await db.flush()
    record(db, actor or user, "Создание", "Пользователь", user.id, role=user.role)
    return user


async def issue(db: AsyncSession, user: User) -> str:
    """Выдать билет на восемь часов."""
    token = token_urlsafe(32)
    key = digest(token)
    await db.execute(delete(Ticket).where(Ticket.expires <= now()))
    db.add(Ticket(digest=key, user_id=user.id, expires=now() + timedelta(hours=8)))
    await cache("session:" + key, str(user.id), 28800)
    record(db, user, "Вход", "Сессия")
    return token
