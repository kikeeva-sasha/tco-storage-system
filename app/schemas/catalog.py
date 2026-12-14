"""Контракты инвентаризации, сводных показателей и резервирования."""

from datetime import datetime

from pydantic import Field

from app.schemas import Schema


class ObjectInfo(Schema):
    id: int
    name: str
    type: str
    size: int
    owner: str
    created: datetime
    modified: datetime
    accessed: datetime
    sha256: str
    category: str
    department: str
    compressed: int
    archived: bool
    age: int
    dark: bool
    expired: bool
    missing: bool
    invalid: bool
    anomaly: bool
    duplicate: bool
    version: bool
    is_copy: bool = Field(alias="copy")
    candidate: bool


class Metrics(Schema):
    total: int
    excess: int
    share: float
    score: float | None
    count: int
    compression: float
    mean_age: float
    max_age: int
    duplicate: float
    copy_ratio: float = Field(alias="copy")
    version: float
    dark: float
    expired: float
    missing: float
    invalid: float
    anomaly: float
    category: dict[str, int]
    type: dict[str, int]
    department: dict[str, int]


class Point(Schema):
    time: datetime
    score: float | None
    total: int


class Catalog(Schema):
    items: list[ObjectInfo]
    stats: Metrics
    history: list[Point]
    users: int
    objects: int
    uid: int


class Imported(Schema):
    added: int


class Verified(Schema):
    verified: int


class CopyInfo(Verified):
    name: str
    changed: int
    removed: int
