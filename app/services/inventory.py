"""Инвентаризация ограниченного каталога и количественная оценка данных."""

import json
import re
import zlib
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException

from app.config import ROOT
from app.core.security import cipher
from app.models import Asset, now
from app.schemas import Settings

LIMIT = 32 * 1024**2


def encode(meta: dict) -> bytes:
    """Зашифровать метаданные вместе с контрольной суммой."""
    return cipher.encrypt(json.dumps(meta, ensure_ascii=False).encode())


def decode(row: Asset) -> dict:
    """Прочитать защищённые поля."""
    return json.loads(cipher.decrypt(row.metadata_cipher))


def stamp(value: float) -> str:
    """Преобразовать системную дату в UTC."""
    return datetime.fromtimestamp(value, UTC).replace(tzinfo=None).isoformat()


def scan(uid: int) -> list[tuple[dict, bytes]]:
    """Снять снимок доступных обычных файлов пользователя до чтения содержимого."""
    source = ROOT / "inbox" / str(uid)
    if (
        not source.is_dir()
        or source.is_symlink()
        or source.resolve().parent != (ROOT / "inbox").resolve()
    ):
        raise HTTPException(404, f"Создайте папку data/inbox/{uid} и добавьте файлы.")
    rows = []
    size = 0
    for path in sorted(source.rglob("*")):
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(source.resolve())
        ):
            continue
        st = path.stat()
        if size + st.st_size > LIMIT or len(rows) >= 500:
            raise HTTPException(413, "Предел импорта — 500 файлов и 32 МиБ.")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT - size + 1)
        size += len(raw)
        if len(raw) != st.st_size:
            raise HTTPException(
                409, "Файл изменился в процессе чтения. Повторите импорт."
            )
        rel = path.relative_to(source)
        kind = path.suffix.lower() or "без расширения"
        try:
            owner = path.owner()
        except (NotImplementedError, KeyError):
            owner = f"Пользователь №{uid}"
        meta = dict(
            name=str(rel),
            type=kind,
            size=len(raw),
            owner=owner,
            created=stamp(getattr(st, "st_birthtime", min(st.st_ctime, st.st_mtime))),
            modified=stamp(st.st_mtime),
            accessed=stamp(st.st_atime),
            sha256=sha256(raw).hexdigest(),
            category="Архивы" if kind in (".zip", ".7z", ".rar") else "Документы",
            department=rel.parts[0] if len(rel.parts) > 1 else "Общее",
            compressed=len(zlib.compress(raw)),
        )
        rows.append((meta, raw))
    if not rows:
        raise HTTPException(422, "Папка пуста. Добавьте обычные файлы.")
    return rows


def metrics(rows: list[Asset], rules: Settings) -> tuple[list, dict]:
    """Оценить качество и избыточность без повторного подсчёта одного объекта."""
    items = []
    seen = set()
    newest = set()
    total = excess = compressed = 0
    by = {k: Counter() for k in ("category", "type", "department")}
    for row in rows:
        m = decode(row)
        raw = cipher.decrypt(row.payload)
        age = (now() - datetime.fromisoformat(m["created"])).days
        idle = (now() - datetime.fromisoformat(m["accessed"])).days
        m.update(
            id=row.id,
            archived=row.archived,
            age=age,
            dark=idle >= rules.dark_days,
            expired=age >= rules.retention.get(m["category"], 10**9),
            missing=not all(
                m.get(k)
                for k in ("owner", "category", "department", "name", "type", "sha256")
            ),
            invalid=sha256(raw).hexdigest() != m["sha256"],
            anomaly=age < 0
            or idle < 0
            or m["modified"] > now().isoformat()
            or m["size"] == 0
            or m["size"] != len(raw),
        )
        items.append(m)
    for m in sorted(items, key=lambda x: (x["modified"], x["id"]), reverse=True):
        path = Path(m["name"])
        base = re.sub(
            r"(?i)([ _.-]+(v\d+|версия\s*\d+|копия|copy|backup|bak|\(\d+\)))+$",
            "",
            path.stem,
        )
        family = (str(path.parent), base.lower(), m["type"])
        m["duplicate"] = m["sha256"] in seen
        m["version"] = family in newest and not m["duplicate"]
        m["copy"] = base != path.stem
        seen.add(m["sha256"])
        newest.add(family)
        m["candidate"] = m["duplicate"] or m["dark"] or m["version"] or m["expired"]
        if m["candidate"]:
            excess += m["size"]
        total += m["size"]
        compressed += m["compressed"]
        for k in by:
            by[k][m[k]] += m["size"]
    n = len(items) or 1
    ratios = {
        k: sum(m[k] for m in items) / n
        for k in (
            "duplicate",
            "copy",
            "version",
            "dark",
            "expired",
            "missing",
            "invalid",
            "anomaly",
        )
    }
    bad = sum(any(m[k] for k in ("missing", "invalid", "anomaly")) for m in items) / n
    stale = sum(m["dark"] or m["expired"] for m in items) / n
    redundant = sum(m["duplicate"] or m["version"] for m in items) / n
    fraction = excess / (total or 1)
    score = (
        round(
            100 * (1 - 0.4 * fraction - 0.25 * redundant - 0.2 * stale - 0.15 * bad), 2
        )
        if items
        else None
    )
    return items, dict(
        total=total,
        excess=excess,
        share=round(fraction, 9),
        score=score,
        count=len(items),
        compression=round(total / (compressed or 1), 3),
        mean_age=round(sum(x["age"] for x in items) / n, 1),
        max_age=max([x["age"] for x in items], default=0),
        **ratios,
        **by,
    )
