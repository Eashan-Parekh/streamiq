from pathlib import Path
import os

import pytest
from pydantic import ValidationError

from app.config import PROJECT_DIR, Settings
from app.storage import MEDIA_SUBDIRECTORIES, initialize_media_storage, safe_media_path


def test_media_storage_is_initialized_under_configured_data_dir(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "media")
    paths = initialize_media_storage(settings)
    assert paths["root"] == (tmp_path / "media").resolve()
    assert all(paths[category].is_dir() for category in MEDIA_SUBDIRECTORIES)


def test_media_path_rejects_directory_traversal(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "media")
    initialize_media_storage(settings)
    with pytest.raises(ValueError, match="must not include"):
        safe_media_path(settings, "input", "../outside.mp4")
    with pytest.raises(ValueError, match="must not include"):
        safe_media_path(settings, "input", "..\\outside.mp4")


def test_media_path_rejects_a_category_symlink_that_escapes_storage(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "media")
    initialize_media_storage(settings)
    input_directory = settings.resolved_data_dir / "input"
    input_directory.rmdir()
    outside_directory = tmp_path / "outside"
    outside_directory.mkdir()
    os.symlink(outside_directory, input_directory)

    with pytest.raises(ValueError, match="escapes"):
        safe_media_path(settings, "input", "clip.mp4")


def test_relative_paths_and_database_urls_are_project_relative(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(data_dir="runtime-media", database_url="sqlite:///runtime.sqlite3")

    assert settings.resolved_data_dir == (PROJECT_DIR / "runtime-media").resolve()
    assert settings.resolved_database_url == f"sqlite:///{(PROJECT_DIR / 'runtime.sqlite3').resolve()}"
    with pytest.raises(ValidationError, match="local SQLite"):
        Settings(database_url="postgresql://localhost/streamiq")
