from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.main import create_app

# Tuesday 1.12.2026 05:30: the seed's second day, before Matti's first shift (06:00).
TEST_NOW = datetime(2026, 12, 1, 5, 30)


class FakeClock:
    """Stands in for clock.local_now. Tests move time by setting `now`."""

    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def fake_clock(monkeypatch) -> FakeClock:
    fake = FakeClock(TEST_NOW)
    monkeypatch.setattr(clock, "local_now", fake)
    return fake


@pytest.fixture
def database_url(tmp_path) -> str:
    """A fresh SQLite file per test, so tests never touch kotova.db."""
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def client(database_url: str, fake_clock: FakeClock):
    with TestClient(create_app(database_url)) as test_client:  # "with" runs startup (seeding)
        yield test_client
