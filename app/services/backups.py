"""Проверяемая цепочка зашифрованных резервных копий коллекции."""

import base64
import json
import re
from hashlib import sha256
from pathlib import Path

from fastapi import HTTPException

from app.config import ROOT
from app.core.security import cipher
from app.models import Asset, now
from app.services.inventory import decode


def folder(uid: int) -> Path:
    """Каталог резервирования пользователя."""
    path = ROOT / "backups" / str(uid)
    path.mkdir(exist_ok=True, parents=True)
    return path


def copies(uid: int) -> list[str]:
    """Вернуть имена завершённых копий."""
    return sorted([p.stem for p in folder(uid).glob("*.bak")], reverse=True)


def unpack(uid: int, name: str) -> dict:
    """Проверить все звенья до полной копии, собрать актуальное состояние."""
    chain = []
    seen = set()
    while name:
        if not re.fullmatch(r"\d{20}-(full|delta)", name) or name in seen:
            raise HTTPException(422, "Некорректная цепочка копий.")
        seen.add(name)
        path = folder(uid) / (name + ".bak")
        if not path.is_file():
            raise HTTPException(404, "Не найдено звено резервной копии.")
        entry = json.loads(cipher.decrypt(path.read_bytes()))
        if entry["uid"] != uid or entry["name"] != name:
            raise HTTPException(409, "Содержимое копии не соответствует имени.")
        chain.append(entry)
        name = entry["parent"]
    state = {}
    for part in reversed(chain):
        for k in part["removed"]:
            state.pop(k, None)
        state.update(part["changed"])
        for value in part["changed"].values():
            if (
                sha256(base64.b64decode(value["data"])).hexdigest()
                != value["meta"]["sha256"]
            ):
                raise HTTPException(409, "Ошибка контрольной суммы файла.")
    return state


def backup(uid: int, rows: list[Asset], kind: str) -> dict:
    """Сохранить полную копию либо изменения и список удалений."""
    previous = copies(uid)
    if kind == "delta" and not previous:
        raise HTTPException(409, "Сначала сделайте полную копию.")
    parent = previous[0] if kind == "delta" else None
    old = unpack(uid, parent) if parent else {}
    state = {
        str(a.id): dict(
            meta=decode(a),
            data=base64.b64encode(cipher.decrypt(a.payload)).decode(),
            archived=a.archived,
        )
        for a in rows
    }
    changed = {k: v for k, v in state.items() if old.get(k) != v}
    name = now().strftime("%Y%m%d%H%M%S%f") + "-" + kind
    entry = dict(
        uid=uid,
        name=name,
        parent=parent,
        changed=changed,
        removed=list(old.keys() - state.keys()),
    )
    path = folder(uid) / (name + ".bak")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(cipher.encrypt(json.dumps(entry).encode()))
    tmp.replace(path)
    if unpack(uid, name) != state:
        raise HTTPException(409, "Проверка резервной копии не пройдена.")
    return dict(
        name=name,
        changed=len(changed),
        removed=len(entry["removed"]),
        verified=len(state),
    )
