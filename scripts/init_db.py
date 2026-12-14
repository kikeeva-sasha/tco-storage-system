"""Миграция и необязательные демонстрационные данные."""

from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
import os, subprocess, sys

load_dotenv()
if __name__ == "__main__":
    command.upgrade(Config("alembic.ini"), "head")
    if os.getenv("DEMO", "1") == "1":
        subprocess.run([sys.executable, "-m", "scripts.seed"], check=True)
