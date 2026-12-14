"""Асинхронная единица работы с контролем внешних ключей."""

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import URL

engine = create_async_engine(URL, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)
if URL.startswith("sqlite"):

    @event.listens_for(engine.sync_engine, "connect")
    def sqlite_fk(connection, record) -> None:
        """Включить каскады SQLite на каждом подключении."""
        connection.execute("PRAGMA foreign_keys=ON")


async def database() -> AsyncIterator[AsyncSession]:
    """Завершить транзакцию до выдачи ответа."""
    async with Session.begin() as db:
        yield db
