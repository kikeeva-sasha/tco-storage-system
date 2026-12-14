"""Создание первого администратора без учебного набора."""

import asyncio
from getpass import getpass

from app.database import Session, engine
from app.schemas import Account
from app.services.auth_service import create_user


async def main() -> None:
    """Ввести реквизиты локально без сохранения пароля в истории команд."""
    data = Account(
        username=input("Логин: "), password=getpass("Пароль: "), role="admin"
    )
    async with Session.begin() as db:
        await create_user(db, data)
    await engine.dispose()
    print("Администратор создан.")


if __name__ == "__main__":
    asyncio.run(main())
