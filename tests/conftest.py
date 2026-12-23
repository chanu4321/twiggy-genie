"""Tests run against a real Postgres (a local one, or the service container in GitHub Actions).

Set TEST_DATABASE_URL to point at it. The test database is wiped and seeded once per run.
"""

import os
import uuid

import pytest

os.environ["GENIE_WEATHER"] = "off"  # no network calls from tests
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/twiggy_test"
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import SQLModel  # noqa: E402

import models  # noqa: E402,F401
from database import get_engine  # noqa: E402
from main import app  # noqa: E402
from scripts.seed import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    engine = get_engine()
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    seed()
    yield


@pytest.fixture(scope="session")
def client():
    # One client for the whole run: the MCP session manager can only start once per process.
    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_user():
    """Sign up a fresh user and return (client with their cookie, email)."""

    def _make(city: str = "Bengaluru"):
        c = TestClient(app)
        email = f"user-{uuid.uuid4().hex[:8]}@example.com"
        r = c.post(
            "/signup",
            data={"email": email, "password": "correct-horse", "name": "Test", "city": city},
            follow_redirects=False,
        )
        assert r.status_code == 303
        return c, email

    return _make
