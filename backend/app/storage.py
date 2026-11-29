from __future__ import annotations

from pathlib import Path

from app.config import Settings


MEDIA_SUBDIRECTORIES = ("input", "work/audio", "work/transcripts", "work/scenes", "work/previews", "output")


def initialize_media_storage(settings: Settings) -> dict[str, Path]:
    """Create and return the only directories available for StreamIQ media artifacts."""
    root = settings.resolved_data_dir
    root.mkdir(parents=True, exist_ok=True)
    resolved_root = root.resolve()
    paths = {"root": root}
    for relative_path in MEDIA_SUBDIRECTORIES:
        path = root / relative_path
        path.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or resolved_root not in path.resolve().parents:
            raise ValueError(f"Media directory escapes the configured storage root: {relative_path}")
        paths[relative_path] = path
    return paths


def safe_media_path(settings: Settings, category: str, filename: str) -> Path:
    """Resolve a file inside an approved media category and reject traversal attempts."""
    if category not in MEDIA_SUBDIRECTORIES:
        raise ValueError(f"Unsupported media category: {category}")
    if not filename or Path(filename).name != filename or "\\" in filename:
        raise ValueError("A media filename must not include a directory path.")
    root = settings.resolved_data_dir
    resolved_root = root.resolve()
    category_root = root / category
    if category_root.is_symlink() or resolved_root not in category_root.resolve().parents:
        raise ValueError("Media category escapes the configured storage directory.")
    target = (root / category / filename).resolve()
    allowed_root = category_root.resolve()
    if allowed_root not in target.parents:
        raise ValueError("Media path escapes the approved storage directory.")
    return target
