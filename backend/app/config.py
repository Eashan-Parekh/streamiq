from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and an optional .env file."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_DIR / ".env",
        env_prefix="STREAMIQ_",
        case_sensitive=False,
        extra="ignore",
    )

    environment: str = "development"
    log_level: str = "INFO"
    data_dir: Path = Field(default_factory=lambda: PROJECT_DIR / "media")
    database_url: str | None = None
    chat_dir: Path = Field(default_factory=lambda: PROJECT_DIR / "data")
    max_upload_mb: int = 200

    # Twitch credentials use their conventional names, without the STREAMIQ_ prefix.
    twitch_client_id: str = Field("", validation_alias="TWITCH_CLIENT_ID")
    twitch_client_secret: SecretStr = Field(SecretStr(""), validation_alias="TWITCH_CLIENT_SECRET")
    twitch_access_token: SecretStr = Field(SecretStr(""), validation_alias="TWITCH_ACCESS_TOKEN")

    @field_validator("data_dir", "chat_dir", mode="before")
    @classmethod
    def resolve_relative_data_dir(cls, value: str | Path) -> Path:
        path = Path(value).expanduser()
        return path if path.is_absolute() else PROJECT_DIR / path

    @field_validator("database_url")
    @classmethod
    def restrict_to_local_sqlite(cls, value: str | None) -> str | None:
        """Keep the MVP database local and make relative SQLite paths deterministic."""
        if value is None:
            return None
        if value == "sqlite:///:memory:":
            return value
        if not value.startswith("sqlite:///"):
            raise ValueError("Only local SQLite database URLs are supported in the StreamIQ MVP.")
        database_path = Path(value.removeprefix("sqlite:///"))
        if not database_path.is_absolute():
            database_path = PROJECT_DIR / database_path
        return f"sqlite:///{database_path.expanduser().resolve()}"

    @property
    def captures_dir(self) -> Path:
        return self.chat_dir.expanduser().resolve() / "captures"

    @property
    def token_path(self) -> Path:
        return self.chat_dir.expanduser().resolve() / ".twitch_token.json"

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir.expanduser().resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.resolved_data_dir / 'streamiq.sqlite3'}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
