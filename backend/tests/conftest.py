from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


BACKEND_DIR = Path(__file__).resolve().parents[1]


def upgrade_database(data_dir: Path) -> None:
    """Apply the real Alembic chain to an isolated local database."""
    previous_data_dir = os.environ.get("STREAMIQ_DATA_DIR")
    os.environ["STREAMIQ_DATA_DIR"] = str(data_dir)
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        config = Config(str(BACKEND_DIR / "alembic.ini"))
        command.upgrade(config, "head")
    finally:
        if previous_data_dir is None:
            os.environ.pop("STREAMIQ_DATA_DIR", None)
        else:
            os.environ["STREAMIQ_DATA_DIR"] = previous_data_dir
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def isolate_from_real_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must never use the real .env credentials, saved Twitch token or captures."""
    monkeypatch.setenv("STREAMIQ_CHAT_DIR", str(tmp_path / "chat"))
    for name in ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_ACCESS_TOKEN"):
        monkeypatch.setenv(name, "")
    from app.config import get_settings
    get_settings.cache_clear()


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("STREAMIQ_DATA_DIR", str(tmp_path / "media"))
    monkeypatch.delenv("STREAMIQ_DATABASE_URL", raising=False)
    from app.config import get_settings
    get_settings.cache_clear()
    upgrade_database(tmp_path / "media")
    from app.main import app
    with TestClient(app) as test_client:
        yield test_client
    get_settings.cache_clear()
