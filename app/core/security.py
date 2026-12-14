"""Хеширование паролей и шифрование файлов."""

import os

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet

from app.config import ROOT

hasher = PasswordHasher()


def verify(encoded: str, password: str) -> bool:
    """Проверить Argon2id."""
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False


def key() -> bytes:
    """Создать локальный ключ только при первом запуске."""
    if os.getenv("DATA_KEY"):
        return os.environ["DATA_KEY"].encode()
    path = ROOT / "secret.key"
    if not path.exists():
        with path.open("xb") as file:
            file.write(Fernet.generate_key())
        path.chmod(0o600)
    return path.read_bytes()


cipher = Fernet(key())
