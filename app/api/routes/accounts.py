"""Вход, пользователи и администрирование."""

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select

from app.api.deps import DB, Actor, Admin, Staff, settings
from app.config import SECURE
from app.core.cache import cache
from app.core.security import hasher, verify
from app.models import Asset, Audit, Scenario, Setting, Ticket, User
from app.schemas import Account, Credentials, EditAccount, Event, Profile, Settings
from app.services.audit_service import record
from app.services.auth_service import create_user, digest, issue

router = APIRouter(tags=["Доступ и администрирование"])


@router.post("/auth/register", status_code=201, response_model=Profile)
async def register(data: Credentials, db: DB) -> User:
    """Зарегистрироваться с минимальной ролью."""
    return await create_user(db, Account(**data.model_dump()))


@router.post("/auth/login", response_model=Profile)
async def login(data: Credentials, db: DB, response: Response) -> User:
    """Войти по логину и паролю."""
    user = await db.scalar(select(User).where(User.username == data.username))
    if (
        not user
        or not user.is_active
        or not await run_in_threadpool(verify, user.password_hash, data.password)
    ):
        raise HTTPException(401, "Неверный логин или пароль либо запись заблокирована.")
    response.set_cookie(
        "sid",
        await issue(db, user),
        max_age=28800,
        httponly=True,
        secure=SECURE,
        samesite="strict",
    )
    return user


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response, db: DB, actor: Actor) -> None:
    """Завершить текущую сессию."""
    key = digest(request.cookies["sid"])
    await db.execute(delete(Ticket).where(Ticket.digest == key))
    await cache("session:" + key, "")
    response.delete_cookie("sid")
    record(db, actor, "Выход", "Сессия")


@router.get("/auth/me", response_model=Profile)
async def me(actor: Actor) -> User:
    """Получить свой профиль."""
    return actor


@router.get("/users", response_model=list[Profile])
async def users(db: DB, actor: Admin) -> list[User]:
    """Показать учётные записи."""
    return list(await db.scalars(select(User).order_by(User.id)))


@router.post("/users", response_model=Profile, status_code=201)
async def add_user(data: Account, db: DB, actor: Admin) -> User:
    """Создать пользователя с назначением роли."""
    return await create_user(db, data, actor)


async def target(id: int, db: DB) -> User:
    """Найти учётную запись."""
    user = await db.get(User, id)
    if not user:
        raise HTTPException(404, "Пользователь не найден.")
    return user


@router.put("/users/{id}", response_model=Profile)
async def edit_user(id: int, data: EditAccount, db: DB, actor: Admin) -> User:
    """Изменить профиль и отозвать изменённые сессии."""
    user = await target(id, db)
    if actor.id == id and (not data.is_active or data.role != "admin"):
        raise HTTPException(409, "Нельзя отключить свой доступ.")
    for key, value in data.model_dump(exclude={"password"}).items():
        setattr(user, key, value)
    if data.password:
        user.password_hash = await run_in_threadpool(hasher.hash, data.password)
    if id != actor.id or data.password:
        await db.execute(delete(Ticket).where(Ticket.user_id == id))
    record(
        db,
        actor,
        "Изменение",
        "Пользователь",
        id,
        role=data.role,
        active=data.is_active,
    )
    return user


@router.delete("/users/{id}", status_code=204)
async def remove_user(id: int, db: DB, actor: Admin, confirm: bool = False) -> None:
    """Удалить пустой профиль после подтверждения."""
    user = await target(id, db)
    if actor.id == id or not confirm:
        raise HTTPException(409, "Подтвердите удаление чужой записи.")
    for model in (Asset, Scenario):
        if await db.scalar(select(model.id).where(model.user_id == id)):
            raise HTTPException(
                409, "У пользователя есть данные. Используйте блокировку."
            )
    record(db, actor, "Удаление", "Пользователь", id)
    await db.delete(user)


@router.get("/audit-log", response_model=list[Event])
async def events(db: DB, actor: Admin) -> list[Audit]:
    """Вывести журнал от новых событий к старым."""
    return list(await db.scalars(select(Audit).order_by(Audit.id.desc())))


@router.get("/settings")
async def read_settings(db: DB, actor: Staff) -> Settings:
    """Просмотреть тарифы и правила."""
    return await settings(db)


@router.get("/about")
async def about(db: DB, actor: Actor) -> dict:
    """Показать автора и исходные тарифы форм."""
    return (await settings(db)).model_dump(
        mode="json", exclude={"retention", "dark_days"}
    )


@router.put("/settings")
async def save_settings(data: Settings, db: DB, actor: Admin) -> Settings:
    """Заменить настройки. Ранее сохранённые тарифы не меняются."""
    await db.merge(Setting(key="system", value=data.model_dump(mode="json")))
    record(db, actor, "Настройка", "Система", rules=data.retention)
    return data
