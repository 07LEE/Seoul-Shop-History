"""Tests run against the loaded database. Settings come from the project .env, as in the app."""

import os
from pathlib import Path

import pytest

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
for line in ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []:
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@pytest.fixture(scope="session")
def conn():
    from sqlalchemy import text

    from app.db import engine

    try:
        with engine.connect() as c:
            if not c.execute(text("SELECT to_regclass('district_year') IS NOT NULL")).scalar_one():
                pytest.skip("district_year is not built")
            yield c
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"database not reachable: {e}")


@pytest.fixture(scope="session")
def settings():
    from app.config import settings

    return settings


@pytest.fixture(scope="session")
def last_year(conn):
    from sqlalchemy import text

    return conn.execute(text("SELECT max(year) - 1 FROM district_year")).scalar_one()
