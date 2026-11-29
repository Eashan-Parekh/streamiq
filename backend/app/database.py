from __future__ import annotations

from collections.abc import Generator

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import BACKEND_DIR, Settings, get_settings


def _enable_sqlite_foreign_keys(dbapi_connection: object, _connection_record: object) -> None:
    cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def build_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    database_url = settings.resolved_database_url
    engine = create_engine(database_url, connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {})
    if database_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class DatabaseMigrationRequiredError(RuntimeError):
    """Raised when the database is not at the Alembic head revision."""


def verify_database_migrations(database_engine: Engine | None = None) -> None:
    """Require explicit Alembic schema setup before the API accepts requests."""
    database_engine = database_engine or engine
    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    expected_revision = ScriptDirectory.from_config(alembic_config).get_current_head()
    try:
        with database_engine.connect() as connection:
            actual_revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except SQLAlchemyError as error:
        raise DatabaseMigrationRequiredError(
            "Database migrations have not been applied. Run `alembic upgrade head` from streamiq/backend before starting StreamIQ."
        ) from error
    if actual_revision != expected_revision:
        raise DatabaseMigrationRequiredError(
            "Database schema is not at the current StreamIQ migration revision. "
            "Run `alembic upgrade head` from streamiq/backend before starting StreamIQ."
        )


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
