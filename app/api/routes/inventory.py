"""Каталог, жизненный цикл и восстановление."""

import base64
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, func, select

from app.api.deps import DB, Actor, Admin, settings
from app.core.security import cipher
from app.models import Asset, History, User
from app.schemas import Label, Schema
from app.schemas.catalog import Catalog, CopyInfo, Imported, Metrics, Verified
from app.services.audit_service import record
from app.services.backups import backup, copies, unpack
from app.services.inventory import LIMIT, decode, encode, metrics, scan

router = APIRouter(tags=["Инвентаризация и резервирование"])


class Metadata(Schema):
    name: Label
    category: Label
    department: Label
    archived: bool


async def owner(db: DB, actor: Actor, uid: int | None = None) -> int:
    """Ограничить каталог текущим владельцем или администратором."""
    if uid is None or uid == actor.id:
        return actor.id
    if actor.role != "admin":
        raise HTTPException(403, "Нет доступа к чужому каталогу.")
    if not await db.get(User, uid):
        raise HTTPException(404, "Нет владельца.")
    return uid


UID = Annotated[int, Depends(owner, scope="function")]


async def assets(db: DB, uid: int) -> list[Asset]:
    """Выбрать файлы одного владельца."""
    return list(
        await db.scalars(select(Asset).where(Asset.user_id == uid).order_by(Asset.id))
    )


async def snapshot(db: DB, actor: Actor, uid: int, save: bool = True) -> dict:
    """Применить политику хранения при обращении и снять метрики."""
    rows = await assets(db, uid)
    items, stats = await run_in_threadpool(metrics, rows, await settings(db))
    for row, item in zip(rows, items, strict=True):
        if item["expired"] and not row.archived:
            row.archived = item["archived"] = True
            record(db, actor, "Автоархив", "Файл", row.id, owner=uid)
            save = True
    if save:
        db.add(History(user_id=uid, metrics=stats))
    return dict(items=items, stats=stats)


@router.get("/inventory", response_model=Catalog)
async def catalog(db: DB, actor: Actor, uid: UID) -> dict:
    """Вернуть метаданные, показатели и их историю."""
    result = await snapshot(db, actor, uid, False)
    history = await db.scalars(
        select(History).where(History.user_id == uid).order_by(History.id)
    )
    return dict(
        **result,
        history=[
            dict(time=h.created_at, score=h.metrics["score"], total=h.metrics["total"])
            for h in history
        ],
        users=await db.scalar(select(func.count(User.id))),
        objects=await db.scalar(select(func.count(Asset.id))),
        uid=uid,
    )


@router.post("/inventory/scan", response_model=Imported)
async def import_files(db: DB, actor: Actor, uid: UID) -> dict:
    """Импортировать новые файлы и изменённые версии без удаления исходников."""
    incoming = await run_in_threadpool(scan, uid)
    rows = await assets(db, uid)
    existing = [decode(r) for r in rows]
    known = {(m["name"], m["sha256"]) for m in existing}
    size = sum(m["size"] for m in existing)
    count = 0
    for m, data in incoming:
        if (m["name"], m["sha256"]) in known:
            continue
        size += len(data)
        if size > LIMIT or len(rows) + count >= 500:
            raise HTTPException(413, "Каталог заполнен. Предел 32 МиБ и 500 объектов.")
        db.add(
            Asset(user_id=uid, payload=cipher.encrypt(data), metadata_cipher=encode(m))
        )
        count += 1
    record(db, actor, "Инвентаризация", "Каталог", uid, added=count)
    await snapshot(db, actor, uid)
    return {"added": count}


async def find(db: DB, uid: int, id: int) -> Asset:
    """Получить объект в пределах разрешённой коллекции."""
    row = await db.get(Asset, id)
    if not row or row.user_id != uid:
        raise HTTPException(404, "Файл не найден.")
    return row


@router.put("/inventory/{id}", response_model=Metrics)
async def edit(id: int, data: Metadata, db: DB, actor: Actor, uid: UID) -> dict:
    """Изменить описание или переместить в логический архив."""
    row = await find(db, uid, id)
    m = decode(row)
    m.update(data.model_dump(exclude={"archived"}))
    row.archived = data.archived
    row.metadata_cipher = encode(m)
    record(db, actor, "Изменение", "Файл", id, archived=row.archived)
    return (await snapshot(db, actor, uid))["stats"]


@router.get("/inventory/{id}/download")
async def download(id: int, db: DB, actor: Actor, uid: UID) -> Response:
    """Проверить и выгрузить содержимое без выполнения файла."""
    row = await find(db, uid, id)
    raw = cipher.decrypt(row.payload)
    if sha256(raw).hexdigest() != decode(row)["sha256"]:
        raise HTTPException(409, "Неверная контрольная сумма.")
    record(db, actor, "Скачивание", "Файл", id)
    return Response(
        raw,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="asset-{id}.bin"'},
    )


@router.delete("/inventory/{id}", status_code=204)
async def erase(id: int, db: DB, actor: Admin, uid: UID, confirm: bool = False) -> None:
    """Удалить из каталога подтверждённый архивный объект."""
    row = await find(db, uid, id)
    if not confirm or not row.archived:
        raise HTTPException(409, "Сначала архивируйте объект и подтвердите удаление.")
    await db.delete(row)
    record(db, actor, "Удаление", "Файл", id, owner=uid)
    await snapshot(db, actor, uid)


@router.get("/backups")
async def listing(actor: Admin, uid: UID) -> list[str]:
    """Перечислить точки восстановления."""
    return copies(uid)


@router.post("/backups", response_model=CopyInfo)
async def make(kind: Literal["full", "delta"], db: DB, actor: Admin, uid: UID) -> dict:
    """Создать и прочитать резервную копию для проверки."""
    result = await run_in_threadpool(backup, uid, await assets(db, uid), kind)
    record(db, actor, "Копирование", "Каталог", uid, **result)
    return result


@router.post("/backups/{name}/{operation}", response_model=Verified)
async def recover(
    name: Label,
    operation: Literal["verify", "restore"],
    db: DB,
    actor: Admin,
    uid: UID,
    confirm: bool = False,
) -> dict:
    """Проверить цепочку или восстановить коллекцию в транзакции."""
    state = await run_in_threadpool(unpack, uid, name)
    if operation == "restore":
        if not confirm:
            raise HTTPException(409, "Подтвердите замену каталога.")
        await db.execute(delete(Asset).where(Asset.user_id == uid))
        for value in state.values():
            db.add(
                Asset(
                    user_id=uid,
                    payload=cipher.encrypt(base64.b64decode(value["data"])),
                    metadata_cipher=encode(value["meta"]),
                    archived=value["archived"],
                )
            )
        await db.flush()
        restored = await assets(db, uid)
        for row, item in zip(restored, state.values(), strict=True):
            if (
                decode(row) != item["meta"]
                or sha256(cipher.decrypt(row.payload)).hexdigest()
                != item["meta"]["sha256"]
            ):
                raise HTTPException(
                    409, "Восстановление отменено из-за несовпадения данных."
                )
        await snapshot(db, actor, uid)
    record(
        db,
        actor,
        "Проверка" if operation == "verify" else "Восстановление",
        "Каталог",
        uid,
        copy=name,
    )
    return {"verified": len(state)}
