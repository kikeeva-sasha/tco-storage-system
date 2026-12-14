"""Реляционная модель системы хранения и сравнения."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.orm import Mapped as M
from sqlalchemy.orm import mapped_column as col


def now() -> datetime:
    """Время UTC для полей TIMESTAMP."""
    return datetime.now(UTC).replace(tzinfo=None)


big = BigInteger().with_variant(Integer, "sqlite")
doc = JSON().with_variant(JSONB, "postgresql")
ID = Annotated[int, col(big, primary_key=True)]
Time = Annotated[datetime, col(default=now)]
Money = Annotated[Decimal, col(Numeric(20, 6), default=0)]
Owner = Annotated[int, col(big, ForeignKey("users.id", ondelete="CASCADE"), index=True)]
ScenarioId = Annotated[
    int,
    col(big, ForeignKey("calculation_scenarios.id", ondelete="CASCADE"), index=True),
]


class Base(DeclarativeBase):
    type_annotation_map = {dict: doc, list: doc}


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role in ('admin','analyst','user')"),
        {"sqlite_autoincrement": True},
    )
    id: M[ID]
    username: M[str] = col(String(100), unique=True)
    password_hash: M[str] = col(String(255))
    role: M[str] = col(String(30))
    created_at: M[Time]
    is_active: M[bool] = col(default=True)


class Ticket(Base):
    __tablename__ = "sessions"
    digest: M[str] = col(String(64), primary_key=True)
    user_id: M[Owner]
    expires: M[datetime]


class Scenario(Base):
    __tablename__ = "calculation_scenarios"
    id: M[ID]
    name: M[str] = col(String(200))
    data_volume_gb: M[Decimal] = col(Numeric(21, 9))
    storage_period_months: M[int]
    growth_rate: M[Money]
    excess_share: M[Decimal] = col(Numeric(10, 9), default=0)
    created_at: M[Time]
    user_id: M[Owner]


class Option(Base):
    __tablename__ = "storage_options"
    __table_args__ = (
        CheckConstraint("storage_type in ('local','cloud')"),
        UniqueConstraint("scenario_id", "storage_type"),
    )
    id: M[ID]
    scenario_id: M[ScenarioId]
    storage_type: M[str] = col(String(30))
    equipment_cost: M[Money]
    storage_cost: M[Money]
    electricity_cost: M[Money]
    maintenance_cost: M[Money]
    backup_cost: M[Money]
    data_transfer_cost: M[Money]
    tariff_electricity: M[Money]
    power_watts: M[Money]
    cloud_price_per_gb_month: M[Money]
    egress_share: M[Money]
    price_per_gb_out: M[Money]
    kwh_per_gb_month: M[Money]
    depreciation_months: M[int] = col(default=0)


class Result(Base):
    __tablename__ = "calculation_results"
    id: M[ID]
    scenario_id: M[ScenarioId]
    storage_option_id: M[int] = col(
        big, ForeignKey("storage_options.id", ondelete="CASCADE"), unique=True
    )
    total_cost: M[Decimal] = col(Numeric(26, 2))
    energy_consumption_kwh: M[Decimal] = col(Numeric(26, 9))
    calculated_at: M[Time]
    cost_breakdown: M[dict]
    monthly_costs: M[list]
    impact: M[dict]


class Audit(Base):
    __tablename__ = "audit_log"
    id: M[ID]
    user_id: M[int | None] = col(big, ForeignKey("users.id", ondelete="SET NULL"))
    action: M[str]
    entity: M[str]
    entity_id: M[int | None] = col(big)
    details: M[dict]
    created_at: M[Time]


class Setting(Base):
    __tablename__ = "system_settings"
    key: M[str] = col(String(100), primary_key=True)
    value: M[dict]
    updated_at: M[Time] = col(onupdate=now)


class Asset(Base):
    __tablename__ = "assets"
    id: M[ID]
    user_id: M[Owner]
    metadata_cipher: M[bytes]
    payload: M[bytes]
    archived: M[bool] = col(default=False)
    __table_args__ = {"sqlite_autoincrement": True}


class History(Base):
    __tablename__ = "history"
    id: M[ID]
    user_id: M[Owner]
    created_at: M[Time]
    metrics: M[dict]
