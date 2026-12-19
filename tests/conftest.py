import pytest
from fastapi.testclient import TestClient

from app.config import Settings, TeamSeed
from app.main import create_app

TEAMS = [
    TeamSeed("platform", "Platform Team", "test-platform-key",
             budget_usd=5.0, token_budget=200_000,
             rate_capacity=10, rate_refill_per_sec=10 / 60),
    TeamSeed("tiny", "Tiny", "test-tiny-key",
             budget_usd=0.000001, token_budget=10,
             rate_capacity=10, rate_refill_per_sec=10 / 60),
    TeamSeed("burst", "Burst", "test-burst-key",
             budget_usd=5.0, token_budget=200_000,
             rate_capacity=2, rate_refill_per_sec=0.001),  # ~never refills in-test
]
KEY = {"X-API-Key": "test-platform-key"}


def make_client(tmp_path, **overrides):
    overrides.setdefault("teams", list(TEAMS))
    settings = Settings(db_path=str(tmp_path / "test.db"),
                        retry_base_delay_s=0.001, **overrides)
    return TestClient(create_app(settings))


@pytest.fixture()
def client(tmp_path):
    return make_client(tmp_path)
