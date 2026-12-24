import os
import tempfile
from pathlib import Path

# Point the app at an isolated SQLite file before importing any app modules.
_TMP_DIR = tempfile.TemporaryDirectory(prefix="twiggy-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP_DIR.name) / 'test.db'}"
# Empty value overrides .env.local so tests never seed the Neon database.
os.environ["DATABASE_URL_UNPOOLED"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine
from app.main import app
from app.seed import seed


@pytest.fixture(scope="session", autouse=True)
def _database():
    seed()
    yield
    engine.dispose()
    _TMP_DIR.cleanup()


@pytest.fixture()
def db() -> Session:
    with SessionLocal() as session:
        yield session


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
