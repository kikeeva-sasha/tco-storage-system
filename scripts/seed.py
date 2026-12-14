"""Повторяемое заполнение учебного стенда."""

import asyncio
import os
import time
from pathlib import Path

from sqlalchemy import select

from app.api.routes.inventory import assets, import_files, snapshot
from app.api.routes.scenarios import add_option, create, run
from app.config import ROOT
from app.database import Session, engine
from app.models import Setting, User
from app.schemas import Account, OptionIn, ScenarioIn, Settings
from app.services.audit_service import record
from app.services.auth_service import create_user
from app.services.inventory import decode, encode


async def seed() -> None:
    """Создать учебные записи без сброса изменений существующих пользователей."""
    async with Session.begin() as db:
        if await db.get(Setting, "seed-v1"):
            return
        if not await db.get(Setting, "system"):
            db.add(Setting(key="system", value=Settings().model_dump(mode="json")))
        for role in ("admin", "analyst", "user"):
            if await db.scalar(select(User).where(User.username == role)):
                continue
            actor = await create_user(
                db,
                Account(username=role, password=role.capitalize() + "2026!", role=role),
            )
            row = await create(
                ScenarioIn(
                    name="Архив компании",
                    data_volume_gb=5000,
                    growth_rate="0.02",
                    storage_period_months=36,
                ),
                db,
                actor,
            )
            for option in (
                OptionIn(
                    storage_type="local",
                    equipment_cost=240000,
                    power_watts=250,
                    tariff_electricity=6,
                    maintenance_cost=2500,
                    backup_cost=1000,
                ),
                OptionIn(
                    storage_type="cloud",
                    cloud_price_per_gb_month=2,
                    egress_share="0.1",
                    price_per_gb_out=1,
                    backup_cost=500,
                    kwh_per_gb_month="0.005",
                ),
            ):
                await add_option(row.id, option, db, actor)
            await run(row.id, db, actor)
            folder = ROOT / "inbox" / str(actor.id) / "Учебные данные"
            folder.mkdir(parents=True, exist_ok=True)
            for name, content, days in [
                ("Отчёт v1.txt", "Январь", 400),
                ("Отчёт v2.txt", "Январь и февраль", 10),
                ("Отчёт копия.txt", "Январь и февраль", 8),
                ("Каталог.csv", "код,стоимость", 1),
            ]:
                path = folder / name
                if not path.exists():
                    path.write_bytes((content + "\n").encode() * 1000)
                    moment = time.time() - days * 86400
                    os.utime(path, (moment, moment))
            await import_files(db, actor, actor.id)
            # У учебных файлов моделируем даты независимо от времени распаковки.
            for asset in await assets(db, actor.id):
                meta = decode(asset)
                if Path(meta["name"]).parent == Path("Учебные данные"):
                    meta["created"] = meta["accessed"] = meta["modified"]
                    asset.metadata_cipher = encode(meta)
            record(db, actor, "Учебные даты", "Каталог", actor.id)
            await snapshot(db, actor, actor.id)
        db.add(Setting(key="seed-v1", value={"done": True}))


if __name__ == "__main__":

    async def start() -> None:
        """Заполнить и освободить соединения."""
        await seed()
        await engine.dispose()

    asyncio.run(start())
