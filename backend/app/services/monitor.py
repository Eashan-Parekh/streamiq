"""Watch a list of streamers: capture every live one (up to a limit) and clip strong moments.

Each watched channel gets its own CaptureManager, so capture, detection and files
behave exactly as they do on the Live capture page. Clips are published through
ClipService, which still refuses moments that are too old to clip.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import Settings
from app.services.capture import CaptureManager
from app.services.clips import API_URL, ClipError, ClipService
from app.services.hub import Hub
from app.services.store import Store
from app.twitch.auth import TwitchAuth, TwitchAuthError
from app.twitch.irc import TwitchChat, normalize_channel

logger = logging.getLogger(__name__)
CONFIG_KEY = "monitor"
OFFLINE_CHECKS = 2  # consecutive "not live" answers before capture stops
MAX_CHANNELS = 100  # Twitch accepts 100 names per live-status request


class MonitorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channels: list[str] = Field(default_factory=list, max_length=MAX_CHANNELS, description="In priority order")
    enabled: bool = True
    auto_clip: bool = True
    clip_threshold: float = Field(65, ge=0, le=100)
    max_concurrent: int = Field(7, ge=1, le=15)

    @field_validator("channels")
    @classmethod
    def clean_channels(cls, values: list[str]) -> list[str]:
        names = [normalize_channel(v) for v in values if v.strip()]
        return list(dict.fromkeys(names))


class Monitor:
    def __init__(self, settings: Settings, store: Store, auth: TwitchAuth, clips: ClipService,
                 client: httpx.AsyncClient | None = None, chat_factory=TwitchChat,
                 poll_seconds: float = 60, clip_delay: float = 10):
        self.settings, self.store, self.auth, self.clips = settings, store, auth, clips
        self.chat_factory = chat_factory
        self.poll_seconds = poll_seconds
        # Waiting a little after the chat peak puts the audience reaction inside the clip.
        self.clip_delay = clip_delay
        self._client = client
        self.workers: dict[str, CaptureManager] = {}
        self.live: set[str] = set()
        self.errors: dict[str, str] = {}
        self.error: str | None = None
        self.checked_at: float | None = None
        self._misses: dict[str, int] = {}
        self._starting: dict[str, asyncio.Task] = {}
        self._clip_tasks: dict[str, asyncio.Task] = {}  # candidate id -> task; one attempt each
        self._waiting: set[str] = set()  # clips not yet sent to Twitch
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self._loop_task: asyncio.Task | None = None
        self._closing = False

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15)
        return self._client

    # ----------------------------------------------------------------- config

    def config(self) -> MonitorConfig:
        saved = self.store.get_value(CONFIG_KEY) or {}
        return MonitorConfig(**{k: v for k, v in saved.items() if k in MonitorConfig.model_fields})

    async def configure(self, config: MonitorConfig) -> None:
        self.store.save_value(CONFIG_KEY, config.model_dump())
        if not config.auto_clip:
            self._cancel_clips()
        self._wake.set()
        # Apply removals immediately; additions follow on the next check.
        async with self._lock:
            for channel in list(self.workers):
                if not config.enabled or channel not in config.channels:
                    await self._stop(channel)

    # -------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self._loop_task = asyncio.create_task(self._run())

    async def close(self) -> None:
        self._closing = True
        if self._loop_task:
            self._loop_task.cancel()
            await asyncio.gather(self._loop_task, return_exceptions=True)
        self._cancel_clips()
        # Let requests already sent to Twitch finish, so their links are recorded.
        await asyncio.gather(*self._clip_tasks.values(), return_exceptions=True)
        for channel in list(self.workers):
            await self._stop(channel)
        if self._client is not None:
            await self._client.aclose()

    async def _run(self) -> None:
        while True:
            self._wake.clear()
            try:
                await self.check()
            except Exception:
                logger.exception("monitor_check_failed")
                self.error = "The live check hit an error; see the backend log. It will retry."
            try:
                await asyncio.wait_for(self._wake.wait(), self.poll_seconds)
            except asyncio.TimeoutError:
                pass

    # ------------------------------------------------------------- live check

    async def _live_channels(self, channels: list[str]) -> set[str]:
        client_id = self.settings.twitch_client_id
        if not client_id:
            raise TwitchAuthError("Add TWITCH_CLIENT_ID to your .env file, then restart StreamIQ.")
        identity = await self.auth.get_identity()
        response = await self.client.get(
            f"{API_URL}/streams",
            headers={"Authorization": f"Bearer {identity.token}", "Client-Id": client_id},
            params=[("user_login", c) for c in channels] + [("first", "100")],
        )
        if response.status_code != 200:
            raise TwitchAuthError(f"Twitch live-status check failed with HTTP {response.status_code}.")
        return {row["user_login"].lower() for row in response.json()["data"] if row.get("type") == "live"}

    async def check(self) -> None:
        """One pass: find who is live, stop finished captures, start new ones."""
        async with self._lock:
            config = self.config()
            if not config.enabled or not config.channels:
                for channel in list(self.workers):
                    await self._stop(channel)
                self.live, self.error = set(), None
                return
            try:
                live = await self._live_channels(config.channels)
            except (TwitchAuthError, httpx.HTTPError, KeyError, ValueError) as error:
                # Unknown is not offline: keep the captures that are running.
                self.error = str(error) if isinstance(error, TwitchAuthError) else "Could not check which channels are live; retrying."
                return
            self.live, self.error, self.checked_at = live, None, time.time()

            for channel, worker in list(self.workers.items()):
                self._misses[channel] = 0 if channel in live else self._misses.get(channel, 0) + 1
                dead = channel not in self._starting and (worker.state == "error" or worker.recording is None)
                if dead:
                    self.errors[channel] = worker.error or "Capture stopped; retrying."
                if channel not in config.channels or self._misses[channel] >= OFFLINE_CHECKS or dead:
                    await self._stop(channel)

            for channel in config.channels:  # list order is priority order
                if len(self.workers) >= config.max_concurrent:
                    break
                if channel in live and channel not in self.workers:
                    self._start(channel)

    def _start(self, channel: str) -> None:
        worker = CaptureManager(self.settings, self.store, self.auth, Hub(), self.chat_factory)
        worker.on_candidate = self._on_candidate
        self.workers[channel] = worker
        self._misses[channel] = 0

        async def run() -> None:
            try:
                await worker.start(channel)
                self.errors.pop(channel, None)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # shown to the user; retried on the next check
                logger.warning("monitor_start_failed channel=%s error=%s", channel, error)
                self.errors[channel] = str(error)
                self.workers.pop(channel, None)
                await worker.shutdown()
            finally:
                self._starting.pop(channel, None)

        self._starting[channel] = asyncio.create_task(run())

    async def _stop(self, channel: str) -> None:
        starting = self._starting.pop(channel, None)
        if starting:
            starting.cancel()
            await asyncio.gather(starting, return_exceptions=True)
        worker = self.workers.pop(channel, None)
        self._misses.pop(channel, None)
        if worker:
            await worker.shutdown()  # saves the session

    # ------------------------------------------------------------ auto clips

    def _on_candidate(self, candidate: dict[str, Any]) -> None:
        if self._closing:
            return
        config = self.config()
        candidate_id = candidate["candidate_id"]
        if not (config.enabled and config.auto_clip) or candidate["score"] < config.clip_threshold:
            return
        if candidate_id in self._clip_tasks or candidate.get("clip"):
            return
        self._clip_tasks[candidate_id] = asyncio.create_task(self._clip(candidate_id))

    async def _clip(self, candidate_id: str) -> None:
        candidate = self.store.get_candidate(candidate_id)
        if candidate is None:
            return
        self._waiting.add(candidate_id)
        try:
            await asyncio.sleep(max(0.0, candidate["peak"] + self.clip_delay - time.time()))
        finally:
            self._waiting.discard(candidate_id)
        config = self.config()
        if not (config.enabled and config.auto_clip):
            return
        try:
            await self.clips.create(candidate_id)
        except ClipError as error:
            logger.warning("auto_clip_failed candidate=%s reason=%s", candidate_id, error)
            self.clips.record_failure(candidate_id, str(error))
        except Exception:
            logger.exception("auto_clip_error candidate=%s", candidate_id)
            self.clips.record_failure(candidate_id, "Unexpected error; see the backend log.")

    def _cancel_clips(self) -> None:
        # Never interrupt a request in flight: only clips still waiting to be sent.
        for candidate_id in list(self._waiting):
            self._clip_tasks.pop(candidate_id).cancel()
        self._waiting.clear()

    # ------------------------------------------------------------------ view

    def status(self) -> dict[str, Any]:
        config = self.config()
        rows = []
        for channel in config.channels:
            worker = self.workers.get(channel)
            stats = worker.stats() if worker else None
            if worker:
                state = "capturing" if worker.recording else "starting"
                if worker.state == "reconnecting":
                    state = "reconnecting"
            elif channel in self.live:
                state = "error" if channel in self.errors else "waiting"  # waiting for a free slot
            else:
                state = "offline" if self.checked_at else "unknown"
            recording = stats["recording"] if stats else None
            rows.append({
                "channel": channel, "state": state, "live": channel in self.live, "error": self.errors.get(channel),
                "messages_per_second": stats["messages_per_second"] if stats else None,
                "activity": stats["activity"] if stats else None,
                "score": stats["score"] if stats else None,
                "message_count": recording["message_count"] if recording else None,
                "candidate_count": recording["candidate_count"] if recording else None,
                "analysis_id": recording["analysis_id"] if recording else None,
            })
        return {"config": config.model_dump(), "channels": rows, "error": self.error, "checked_at": self.checked_at,
                "active": len(self.workers)}
