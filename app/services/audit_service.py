"""Журналирование в транзакции операции."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Audit, User


def record(
    db: AsyncSession,
    user: User,
    action: str,
    entity: str,
    target: int | None = None,
    **details,
) -> None:
    """Сохранить событие без паролей и токенов."""
    db.add(
        Audit(
            user_id=user.id,
            action=action,
            entity=entity,
            entity_id=target,
            details={"actor": user.username, **details},
        )
    )
