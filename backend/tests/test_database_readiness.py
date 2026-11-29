from pathlib import Path

import pytest

from app.config import Settings
from app.database import DatabaseMigrationRequiredError, build_engine, verify_database_migrations


def test_unmigrated_database_has_a_clear_startup_error(tmp_path: Path) -> None:
    engine = build_engine(Settings(data_dir=tmp_path / "media"))
    try:
        with pytest.raises(DatabaseMigrationRequiredError, match="alembic upgrade head"):
            verify_database_migrations(engine)
    finally:
        engine.dispose()
