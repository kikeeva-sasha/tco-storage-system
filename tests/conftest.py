"""Независимая БД в каталоге временных файлов."""

import tempfile, os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config
import asyncio

root = Path(tempfile.mkdtemp())
os.environ.update(
    DATABASE_URL="sqlite+aiosqlite:///" + (root / "test.db").as_posix(),
    DATA_DIR=str(root),
    REDIS_URL="",
    DATA_KEY="",
)
from app.main import app
from scripts.seed import seed
from app.database import engine


@pytest.fixture(scope="session")
def client():
    """Проверить цикл миграции и наполнить стенд."""
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    asyncio.run(seed())
    with TestClient(app) as c:
        yield c
    asyncio.run(engine.dispose())


@pytest.fixture
def login(client):
    """Открыть сессию выбранной роли."""

    def enter(role="user"):
        client.cookies.clear()
        r = client.post(
            "/auth/login",
            json=dict(username=role, password=role.capitalize() + "2026!"),
        )
        assert r.status_code == 200, r.text
        return client

    return enter
