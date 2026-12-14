"""Работа с моделями, тарифами и результатами."""

from hashlib import sha256

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete, select

from app.api.deps import DB, Actor
from app.core.cache import cache
from app.models import Option, Result, Scenario
from app.schemas import (
    Advice,
    Calculation,
    Details,
    OptionIn,
    OptionOut,
    Report,
    ResultOut,
    ScenarioIn,
    ScenarioOut,
)
from app.services.audit_service import record
from app.services.tco_calculator import calculate, recommend

router = APIRouter(prefix="/scenarios", tags=["Сравнение хранилищ"])


async def owned(id: int, db: DB, actor: Actor) -> Scenario:
    """Проверить владельца и сериализовать изменения в PostgreSQL."""
    row = await db.scalar(select(Scenario).where(Scenario.id == id).with_for_update())
    if not row or actor.role != "admin" and row.user_id != actor.id:
        raise HTTPException(404, "Сценарий не найден.")
    return row


async def invalidate(db: DB, id: int) -> None:
    """Удалить устаревшие результаты в той же транзакции."""
    await db.execute(delete(Result).where(Result.scenario_id == id))


@router.get("", response_model=list[ScenarioOut])
async def scenarios(db: DB, actor: Actor, user_id: int | None = None) -> list[Scenario]:
    """Вывести доступные сценарии с фильтром владельца."""
    query = select(Scenario).order_by(Scenario.id.desc())
    if actor.role != "admin":
        query = query.where(Scenario.user_id == actor.id)
    if user_id is not None:
        query = query.where(Scenario.user_id == user_id)
    return list(await db.scalars(query))


@router.post("", status_code=201, response_model=ScenarioOut)
async def create(data: ScenarioIn, db: DB, actor: Actor) -> Scenario:
    """Сохранить параметры нового сценария."""
    row = Scenario(**data.model_dump(), user_id=actor.id)
    db.add(row)
    await db.flush()
    record(db, actor, "Создание", "Сценарий", row.id)
    return row


@router.get("/{id}")
async def details(id: int, db: DB, actor: Actor) -> Details:
    """Получить сценарий с параметрами вариантов."""
    row = await owned(id, db, actor)
    options = await db.scalars(
        select(Option)
        .where(Option.scenario_id == id)
        .order_by(Option.storage_type.desc())
    )
    return Details(
        **ScenarioOut.model_validate(row).model_dump(), options=list(options)
    )


@router.put("/{id}", response_model=ScenarioOut)
async def update(id: int, data: ScenarioIn, db: DB, actor: Actor) -> Scenario:
    """Заменить исходные данные."""
    row = await owned(id, db, actor)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    await invalidate(db, id)
    record(db, actor, "Изменение", "Сценарий", id)
    return row


@router.delete("/{id}", status_code=204)
async def remove(id: int, db: DB, actor: Actor, confirm: bool = False) -> None:
    """Удалить сценарий вместе с вариантами и результатами."""
    row = await owned(id, db, actor)
    if not confirm:
        raise HTTPException(409, "Подтвердите удаление.")
    await db.delete(row)
    record(db, actor, "Удаление", "Сценарий", id)


@router.post("/{id}/options", response_model=OptionOut, status_code=201)
async def add_option(id: int, data: OptionIn, db: DB, actor: Actor) -> Option:
    """Добавить тариф указанного типа."""
    await owned(id, db, actor)
    await invalidate(db, id)
    row = Option(scenario_id=id, **data.model_dump())
    db.add(row)
    await db.flush()
    record(db, actor, "Добавление", "Тариф", row.id, scenario=id)
    return row


async def option(id: int, oid: int, db: DB, actor: Actor) -> Option:
    """Найти тариф в конкретном сценарии."""
    await owned(id, db, actor)
    row = await db.get(Option, oid)
    if not row or row.scenario_id != id:
        raise HTTPException(404, "Вариант не найден.")
    await invalidate(db, id)
    return row


@router.put("/{id}/options/{oid}", response_model=OptionOut)
async def update_option(
    id: int, oid: int, data: OptionIn, db: DB, actor: Actor
) -> Option:
    """Изменить параметры варианта."""
    row = await option(id, oid, db, actor)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    record(db, actor, "Изменение", "Тариф", oid)
    return row


@router.delete("/{id}/options/{oid}", status_code=204)
async def remove_option(
    id: int, oid: int, db: DB, actor: Actor, confirm: bool = False
) -> None:
    """Убрать вариант из сравнения."""
    row = await option(id, oid, db, actor)
    if not confirm:
        raise HTTPException(409, "Подтвердите удаление.")
    await db.delete(row)
    record(db, actor, "Удаление", "Тариф", oid)


@router.post("/{id}/calculate")
async def run(id: int, db: DB, actor: Actor) -> Report:
    """Рассчитать и сохранить каждый вариант."""
    s = await details(id, db, actor)
    if not s.options:
        raise HTTPException(409, "Сначала добавьте хотя бы один вариант.")
    await invalidate(db, id)
    for o in s.options:
        key = (
            "calc:v1:"
            + sha256((s.model_dump_json() + o.storage_type).encode()).hexdigest()
        )
        hit = await cache(key)
        value = Calculation.model_validate_json(hit) if hit else calculate(s, o)
        if not hit:
            await cache(key, value.model_dump_json())
        db.add(
            Result(
                scenario_id=id,
                storage_option_id=o.id,
                total_cost=value.total_cost,
                energy_consumption_kwh=value.energy_consumption_kwh,
                **value.model_dump(
                    mode="json", include={"monthly_costs", "cost_breakdown", "impact"}
                ),
            )
        )
    record(db, actor, "Расчёт", "Сценарий", id)
    await db.flush()
    return await results(id, db, actor)


@router.get("/{id}/results")
async def results(id: int, db: DB, actor: Actor) -> Report:
    """Вернуть таблицу, временные ряды и вывод."""
    s = await details(id, db, actor)
    rows = []
    for o in s.options:
        row = await db.scalar(select(Result).where(Result.storage_option_id == o.id))
        if row:
            rows.append(
                ResultOut(
                    **{
                        k: getattr(row, k)
                        for k in ResultOut.model_fields
                        if k not in ("storage_type", "total_cost")
                    },
                    storage_type=o.storage_type,
                    total_cost=row.monthly_costs[-1]["cumulative"],
                )
            )
    if not rows:
        raise HTTPException(404, "Сначала выполните расчёт.")
    return Report(scenario=s, results=rows, recommendation=recommend(rows))


@router.get("/{id}/recommendation")
async def advice(id: int, db: DB, actor: Actor) -> Advice:
    """Сравнить накопленные расходы."""
    return (await results(id, db, actor)).recommendation


@router.get("/{id}/export", response_model=Report)
async def export(id: int, db: DB, actor: Actor, response: Response) -> Report:
    """Скачать воспроизводимый отчёт JSON."""
    response.headers["Content-Disposition"] = f'attachment; filename="tco-{id}.json"'
    record(db, actor, "Экспорт", "Сценарий", id)
    return await results(id, db, actor)
