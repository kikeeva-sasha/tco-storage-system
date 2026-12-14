"""Настройки запуска и каталоги экземпляра."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
ROOT = Path(os.getenv("DATA_DIR", "data"))
ROOT.mkdir(parents=True, exist_ok=True)
URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data/storage.db")
REDIS = os.getenv("REDIS_URL")
SECURE = os.getenv("COOKIE_SECURE") == "1"
