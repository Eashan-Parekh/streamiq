from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router
from app.config import PROJECT_DIR, Settings, get_settings
from app.database import DatabaseMigrationRequiredError, build_engine, verify_database_migrations
from app.logging_config import configure_logging
from app.services.capture import CaptureManager
from app.services.clips import ClipService
from app.services.hub import Hub
from app.services.jobs import AnalysisJobs
from app.services.monitor import Monitor
from app.services.store import Store
from app.storage import initialize_media_storage
from app.twitch.auth import TwitchAuth

logger = logging.getLogger(__name__)
FRONTEND_DIST = PROJECT_DIR / "frontend" / "dist"
LOCAL_HOSTS = ["localhost", "127.0.0.1", "testserver"]


@dataclass
class Services:
    settings: Settings
    store: Store
    auth: TwitchAuth
    hub: Hub
    capture: CaptureManager
    jobs: AnalysisJobs
    clips: ClipService
    monitor: Monitor


def origin_allowed(origin: str | None) -> bool:
    """Only pages served from this machine may drive the API from a browser."""
    return origin is None or urlsplit(origin).hostname in LOCAL_HOSTS


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    initialize_media_storage(settings)
    engine = build_engine(settings)
    try:
        verify_database_migrations(engine)
    except DatabaseMigrationRequiredError as error:
        logger.error("database_migration_required message=%s", error)
        engine.dispose()
        raise RuntimeError(str(error)) from error
    settings.captures_dir.mkdir(parents=True, exist_ok=True)
    store = Store(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    interrupted = store.mark_interrupted()
    if interrupted:
        logger.warning("recovered_interrupted_captures count=%s", interrupted)
    auth, hub = TwitchAuth(settings), Hub()
    clips = ClipService(store, auth, hub)
    monitor = Monitor(settings, store, auth, clips)
    app.state.services = Services(settings, store, auth, hub, CaptureManager(settings, store, auth, hub), AnalysisJobs(store),
                                  clips, monitor)
    monitor.start()
    logger.info("application_started environment=%s data_dir=%s", settings.environment, settings.resolved_data_dir)
    try:
        yield
    finally:
        await monitor.close()
        await app.state.services.capture.shutdown()
        await app.state.services.clips.close()
        await auth.close()
        engine.dispose()
        logger.info("application_stopped")


app = FastAPI(title="StreamIQ API", version="0.2.0", lifespan=lifespan)
app.state.origin_allowed = origin_allowed
# Rejects DNS-rebinding requests that reach 127.0.0.1 under a foreign host name.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)


@app.middleware("http")
async def log_requests(request: Request, call_next):  # type: ignore[no-untyped-def]
    if request.method not in ("GET", "HEAD", "OPTIONS") and not origin_allowed(request.headers.get("origin")):
        return JSONResponse(status_code=403, content={"detail": "Cross-site requests are not allowed."})
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("unhandled_request_error method=%s path=%s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info("request_completed method=%s path=%s status=%s duration_ms=%.1f", request.method, request.url.path, response.status_code, elapsed_ms)
    return response


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Confirm the API process is running after migration verification at startup."""
    return {"status": "ok", "service": "streamiq-api"}


app.include_router(router)


# The built React app, when present (`npm run build`).
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def single_page_app(path: str):
        if path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        return FileResponse(FRONTEND_DIST / "index.html")
