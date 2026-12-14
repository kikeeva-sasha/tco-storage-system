"""Валидация форм и контрактов API."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


Username = Annotated[str, Field(pattern=r"^[\w.-]{3,100}$")]
Password = Annotated[str, Field(min_length=8, max_length=128, pattern=r"\S")]
Role = Literal["admin", "analyst", "user"]
Rate = Annotated[Decimal, Field(ge=0, le=1, decimal_places=6)]
Amount = Annotated[Decimal, Field(ge=0, le=10**9, decimal_places=6)]
Label = Annotated[
    str, Field(min_length=1, max_length=200, pattern=r"^[^\s\x00-\x1f][^\x00-\x1f]*$")
]


class Credentials(Schema):
    username: Username
    password: Password


class Account(Credentials):
    role: Role = "user"
    is_active: bool = True


class EditAccount(Schema):
    username: Username
    role: Role
    is_active: bool
    password: Password | None = None


class Profile(Schema):
    id: int
    username: str
    role: Role
    is_active: bool
    created_at: datetime


class ScenarioIn(Schema):
    name: Label
    data_volume_gb: Decimal = Field(ge=0, le=10**9, decimal_places=9)
    storage_period_months: int = Field(ge=1, le=600)
    growth_rate: Rate = Decimal(0)
    excess_share: Decimal = Field(default=Decimal(0), ge=0, le=1, decimal_places=9)

    @model_validator(mode="after")
    def limit(self) -> Self:
        """Ограничить рост объёма."""
        if (
            self.data_volume_gb
            * (1 + self.growth_rate) ** (self.storage_period_months - 1)
            > 10**11
        ):
            raise ValueError(
                "Итоговый объём превышает 100 млрд ГБ. Уменьшите рост или период."
            )
        return self


class ScenarioOut(ScenarioIn):
    id: int
    created_at: datetime
    user_id: int


class OptionIn(Schema):
    storage_type: Literal["local", "cloud"]
    equipment_cost: Amount = Decimal(0)
    storage_cost: Amount = Decimal(0)
    electricity_cost: Amount = Decimal(0)
    maintenance_cost: Amount = Decimal(0)
    backup_cost: Amount = Decimal(0)
    data_transfer_cost: Amount = Decimal(0)
    tariff_electricity: Amount = Decimal(0)
    power_watts: Amount = Decimal(0)
    cloud_price_per_gb_month: Amount = Decimal(0)
    egress_share: Rate = Decimal(0)
    price_per_gb_out: Amount = Decimal(0)
    kwh_per_gb_month: Decimal = Field(
        default=Decimal(0), ge=0, le=100, decimal_places=6
    )
    depreciation_months: int = Field(default=0, ge=0, le=600)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Проверить соответствие типу хранения."""
        if self.storage_type == "cloud" and any(
            [
                self.equipment_cost,
                self.depreciation_months,
                self.power_watts,
                self.tariff_electricity,
                self.electricity_cost,
            ]
        ):
            raise ValueError("Оборудование и питание задаются только локально.")
        if self.storage_type == "local" and self.cloud_price_per_gb_month:
            raise ValueError("Цена облака недоступна для локального варианта.")
        return self


class OptionOut(OptionIn):
    id: int
    scenario_id: int


class Details(ScenarioOut):
    options: list[OptionOut]


class Calculation(Schema):
    total_cost: Decimal
    energy_consumption_kwh: Decimal
    monthly_costs: list[dict]
    cost_breakdown: dict[str, Decimal]
    impact: dict[str, Decimal]


class ResultOut(Calculation):
    calculated_at: datetime
    storage_option_id: int
    storage_type: str


class Advice(Schema):
    winner: str | None
    savings: Decimal
    crossings: list[int]
    message: str


class Report(Schema):
    scenario: Details
    results: list[ResultOut]
    recommendation: Advice


class Settings(Schema):
    tariff_electricity: Amount = Decimal("6")
    cloud_price_per_gb_month: Amount = Decimal("2")
    dark_days: int = Field(ge=1, le=36500, default=90)
    retention: dict[Label, Annotated[int, Field(ge=1, le=36500)]] = Field(
        default={"Документы": 365, "Архивы": 730}, max_length=50
    )
    author: Label = "Кикеева Александра Владимировна"
    group: str = Field(default="", max_length=120)
    contact: str = Field(default="", max_length=150)
    dates: str = Field(default="", max_length=120)
    experience: Label = "В проекте использованы Python, FastAPI, SQLAlchemy, Redis и Plotly для расчёта и визуализации затрат."


class Event(Schema):
    id: int
    user_id: int | None
    entity: str
    entity_id: int | None
    details: dict
    action: str
    created_at: datetime
