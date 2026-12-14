"""Проверки полномочий и общая транзакция запроса."""

from typing import Annotated, Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cache
from app.database import database
from app.models import Setting, Ticket, User, now
from app.schemas import Settings
from app.services.auth_service import digest

DB = Annotated[AsyncSession, Depends(database, scope="function")]


async def current(request: Request, db: DB) -> User:
    """Проверять отзыв и блокировку даже при попадании в Redis."""
    token = request.cookies.get("sid")
    if token:
        key = digest(token)
        uid = await cache("session:" + key)
        query = (
            select(User)
            .join(Ticket)
            .where(Ticket.digest == key, Ticket.expires > now(), User.is_active)
        )
        if uid:
            query = query.where(User.id == int(uid))
        user = await db.scalar(query)
        if user:
            return user
    raise HTTPException(401, "Войдите в систему заново.")


Actor = Annotated[User, Depends(current, scope="function")]


def roles(*allowed: str) -> Callable:
    """Ограничить маршрут списком ролей."""

    async def check(actor: Actor) -> User:
        if actor.role not in allowed:
            raise HTTPException(403, "Недостаточно прав.")
        return actor

    return check


Admin = Annotated[User, Depends(roles("admin"), scope="function")]
Staff = Annotated[User, Depends(roles("admin", "analyst"), scope="function")]


async def settings(db: DB) -> Settings:
    """Получить параметры экземпляра."""
    row = await db.get(Setting, "system")
    return Settings(**row.value) if row else Settings()
