import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def database_url(tmp_path) -> str:
    """A fresh SQLite file per test, so tests never touch kotova.db."""
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def client(database_url: str):
    with TestClient(create_app(database_url)) as test_client:  # "with" runs startup (seeding)
        yield test_client
