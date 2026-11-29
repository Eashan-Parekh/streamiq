"""REST and WebSocket API. Interactive documentation: /docs"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from typing import Literal

import anyio
from fastapi import APIRouter, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.analysis.config import DetectionSettings
from app.chat.parsers import ImportFailure, parse_chat_file
from app.services import export
from app.services.capture import CaptureError
from app.services.clips import ClipError
from app.services.monitor import MonitorConfig
from app.twitch.auth import TwitchAuthError

router = APIRouter(prefix="/api")
SUFFIXES = (".jsonl", ".ndjson", ".json", ".txt", ".log")


def services(request: Request | WebSocket):
    return request.app.state.services


class ChannelRequest(BaseModel):
    channel: str | None = Field(None, max_length=200)


class RunRequest(BaseModel):
    session_id: str
    settings: DetectionSettings | None = None


class FileRequest(BaseModel):
    name: str


# ------------------------------------------------------------------- system


@router.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "streamiq-api"}


@router.get("/status", tags=["system"])
async def status(request: Request):
    s = services(request)
    return {"capture": s.capture.stats(), "error": s.capture.error, "twitch": await s.auth.status()}


# ------------------------------------------------------------------- twitch


@router.post("/twitch/device/start", tags=["twitch"])
async def device_start(request: Request):
    try:
        return await services(request).auth.start_device_flow()
    except TwitchAuthError as error:
        raise HTTPException(400, str(error)) from None


@router.delete("/twitch/token", tags=["twitch"])
async def forget_token(request: Request):
    """Delete the locally cached token (TWITCH_ACCESS_TOKEN in .env is untouched)."""
    services(request).auth.forget()
    return {"ok": True}


# ------------------------------------------------------------------ capture


async def _control(action):
    try:
        return await action
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except (CaptureError, TwitchAuthError) as error:
        raise HTTPException(409, str(error)) from None


@router.post("/capture/connect", tags=["capture"])
async def connect(request: Request, body: ChannelRequest):
    if not body.channel:
        raise HTTPException(422, "Enter a channel name.")
    return await _control(services(request).capture.connect(body.channel))


@router.post("/capture/start", tags=["capture"])
async def start(request: Request, body: ChannelRequest):
    return await _control(services(request).capture.start(body.channel))


@router.post("/capture/stop", tags=["capture"])
async def stop(request: Request):
    return await services(request).capture.stop()


@router.post("/capture/disconnect", tags=["capture"])
async def disconnect(request: Request):
    return await services(request).capture.disconnect()


@router.get("/capture/stats", tags=["capture"])
async def capture_stats(request: Request):
    return services(request).capture.stats()


@router.get("/capture/messages", tags=["capture"])
async def capture_messages(request: Request, limit: int = Query(100, ge=1, le=200)):
    return {"messages": services(request).capture.snapshot()["messages"][-limit:]}


@router.websocket("/ws")
async def live_socket(socket: WebSocket):
    if not socket.app.state.origin_allowed(socket.headers.get("origin")):
        await socket.close(code=1008)
        return
    await socket.accept()
    s = services(socket)
    queue = s.hub.subscribe()

    async def send() -> None:
        await socket.send_json({"type": "snapshot", **s.capture.snapshot()})
        while True:
            await socket.send_json(await queue.get())

    try:
        async with anyio.create_task_group() as group:
            group.start_soon(_quietly, send)
            try:
                while True:  # notices disconnects even while idle
                    await socket.receive_text()
            except WebSocketDisconnect:
                pass
            group.cancel_scope.cancel()
    finally:
        s.hub.unsubscribe(queue)


async def _quietly(send) -> None:
    try:
        await send()
    except (WebSocketDisconnect, RuntimeError):
        pass  # the browser went away mid-send


# ----------------------------------------------------------------- sessions


def _import(store, path: Path, filename: str, digest: str):
    existing = store.find_import(digest)
    if existing:
        session = store.get_session(existing)
        return {"session": session, "report": session["import_report"], "already_imported": True}
    try:
        result = parse_chat_file(path, filename)
    except ImportFailure as error:
        raise HTTPException(422, str(error)) from None
    report = result.report()
    if not result.messages:
        # Nothing to analyze: report why, and store nothing.
        return {"session": None, "report": report, "already_imported": False}
    channels = {m.channel for m in result.messages if m.channel}
    guessed = re.match(r"^([A-Za-z0-9_]{1,25}?)_(?:chat|\d{8})", filename)
    channel = next(iter(channels)) if len(channels) == 1 else (guessed.group(1).lower() if guessed and not channels else None)
    if len(channels) > 1:
        report["warnings"].append(f"The file mixes {len(channels)} channels; they are analyzed as one stream.")
    session_id = store.create_session(
        kind="import", status="importing", channel=channel, source_name=filename, timing=result.timing,
        content_sha256=digest, import_report=report,
    )
    try:
        store.add_messages(session_id, result.messages)
    except Exception:
        store.delete_session(session_id)
        raise
    store.finish_session(session_id)
    return {"session": store.get_session(session_id), "report": report, "already_imported": False}


@router.post("/analyze/upload", tags=["analysis"])
async def upload(request: Request, file: UploadFile):
    """Import a .jsonl, .json or .txt chat log. No Twitch account is needed."""
    s = services(request)
    filename = Path(file.filename or "").name
    if Path(filename).suffix.lower() not in SUFFIXES:
        raise HTTPException(422, "Unsupported file type. Use .jsonl, .json or .txt.")
    limit = s.settings.max_upload_mb * 1024 * 1024
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ("upload" + Path(filename).suffix.lower())
        size = 0
        with open(path, "wb") as handle:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"File is larger than {s.settings.max_upload_mb} MB.")
                digest.update(chunk)
                handle.write(chunk)
        return await run_in_threadpool(_import, s.store, path, filename, digest.hexdigest())


@router.get("/files", tags=["analysis"])
def capture_files(request: Request):
    """Chat logs saved in the captures folder."""
    directory = services(request).settings.captures_dir
    files = sorted(directory.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True) if directory.is_dir() else []
    return {"directory": str(directory), "files": [
        {"name": p.name, "size": p.stat().st_size, "modified": p.stat().st_mtime}
        for p in files if p.suffix.lower() in SUFFIXES and p.is_file() and not p.is_symlink()
    ]}


@router.post("/files/import", tags=["analysis"])
def import_capture_file(request: Request, body: FileRequest):
    s = services(request)
    directory = s.settings.captures_dir
    path = directory / body.name
    if Path(body.name).name != body.name or path.is_symlink() or not path.is_file():
        raise HTTPException(404, "No such capture file.")
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return _import(s.store, path, path.name, digest.hexdigest())


@router.get("/sessions", tags=["sessions"])
def sessions(request: Request):
    return {"sessions": services(request).store.list_sessions()}


@router.get("/sessions/{session_id}/messages", tags=["sessions"])
def session_messages(
    request: Request, session_id: str, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0),
    start: float | None = None, end: float | None = None, newest: bool = False,
):
    store = services(request).store
    if store.get_session(session_id) is None:
        raise HTTPException(404, "Session not found.")
    return store.page_messages(session_id, limit, offset, start, end, newest)


@router.delete("/sessions/{session_id}", tags=["sessions"])
def delete_session(request: Request, session_id: str):
    """Remove a session from the database. Capture files on disk are kept."""
    s = services(request)
    if s.capture.recording and s.capture.recording.session_id == session_id:
        raise HTTPException(409, "Stop the capture before deleting it.")
    if not s.store.delete_session(session_id):
        raise HTTPException(404, "Session not found.")
    return {"ok": True}


# ----------------------------------------------------- analysis & candidates


@router.post("/analyze/run", tags=["analysis"], status_code=202)
def run_analysis(request: Request, body: RunRequest):
    s = services(request)
    if s.store.get_session(body.session_id) is None:
        raise HTTPException(404, "Session not found.")
    return s.jobs.start(body.session_id, body.settings or s.store.get_settings())


@router.get("/analyze/jobs/{job_id}", tags=["analysis"])
def job_status(request: Request, job_id: str):
    job = services(request).jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return job


def _analysis(request: Request, analysis_id: str | None):
    analysis = services(request).store.get_analysis(analysis_id)
    if analysis is None and analysis_id:
        raise HTTPException(404, "Analysis not found.")
    return analysis


@router.get("/analyses/{analysis_id}", tags=["analysis"])
def get_analysis(request: Request, analysis_id: str):
    return _analysis(request, analysis_id)


Sort = Literal["score", "earliest", "latest"]


@router.get("/candidates", tags=["candidates"])
def candidates(request: Request, analysis_id: str | None = None, sort: Sort = "score", min_score: float = Query(0, ge=0, le=100)):
    """Candidates of one analysis (the most recent when analysis_id is omitted)."""
    analysis = _analysis(request, analysis_id)
    if analysis is None:
        return {"analysis": None, "candidates": []}
    return {"analysis": analysis, "candidates": services(request).store.list_candidates(analysis["id"], sort, min_score)}


@router.get("/candidates/{candidate_id}", tags=["candidates"])
def candidate(request: Request, candidate_id: str):
    found = services(request).store.get_candidate(candidate_id)
    if found is None:
        raise HTTPException(404, "Candidate not found.")
    return found


@router.post("/candidates/{candidate_id}/clip", tags=["candidates"])
async def create_clip(request: Request, candidate_id: str):
    """Publish a Twitch clip, under your account, for a moment that was just detected live."""
    try:
        return await services(request).clips.create(candidate_id)
    except ClipError as error:
        raise HTTPException(error.status, str(error)) from None


@router.get("/monitor", tags=["monitor"])
async def monitor_status(request: Request):
    return services(request).monitor.status()


@router.put("/monitor", tags=["monitor"])
async def monitor_configure(request: Request, body: MonitorConfig):
    """Save the streamer list. With auto_clip on, strong moments are published as clips."""
    monitor = services(request).monitor
    await monitor.configure(body)
    return monitor.status()


@router.get("/clips", tags=["monitor"])
def clip_list(request: Request):
    return {"clips": services(request).store.list_clips()}


def _download(request: Request, analysis_id: str | None, sort: Sort, min_score: float, kind: str) -> Response:
    analysis = _analysis(request, analysis_id)
    if analysis is None:
        raise HTTPException(404, "There is nothing to export yet.")
    rows = services(request).store.list_candidates(analysis["id"], sort, min_score)
    body = export.to_json(analysis, rows) if kind == "json" else export.to_csv(rows)
    name = re.sub(r"[^A-Za-z0-9_-]", "_", analysis["channel"] or "chat")
    return Response(
        body, media_type="application/json" if kind == "json" else "text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="streamiq_{name}_{analysis["id"][:8]}.{kind}"'},
    )


@router.get("/export/json", tags=["export"])
def export_json(request: Request, analysis_id: str | None = None, sort: Sort = "score", min_score: float = Query(0, ge=0, le=100)):
    return _download(request, analysis_id, sort, min_score, "json")


@router.get("/export/csv", tags=["export"])
def export_csv(request: Request, analysis_id: str | None = None, sort: Sort = "score", min_score: float = Query(0, ge=0, le=100)):
    return _download(request, analysis_id, sort, min_score, "csv")


# ----------------------------------------------------------------- settings


@router.get("/settings", tags=["settings"])
def get_settings_route(request: Request):
    return {"settings": services(request).store.get_settings().model_dump(), "defaults": DetectionSettings().model_dump()}


@router.put("/settings", tags=["settings"])
def put_settings(request: Request, body: DetectionSettings):
    services(request).store.save_settings(body)
    return {"settings": body.model_dump()}
