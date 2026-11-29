from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_alembic(data_dir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["STREAMIQ_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND_DIR,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )


def test_migrations_upgrade_downgrade_upgrade_and_match_models(tmp_path: Path) -> None:
    data_dir = tmp_path / "media"

    run_alembic(data_dir, "upgrade", "head")
    run_alembic(data_dir, "downgrade", "base")
    run_alembic(data_dir, "upgrade", "head")
    check = run_alembic(data_dir, "check")

    assert "No new upgrade operations detected" in check.stdout + check.stderr
