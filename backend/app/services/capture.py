"""Live capture: Twitch chat -> rolling statistics and detection -> files, database, WebSocket.

"Connect" joins a channel and monitors it. "Start capture" begins saving messages
and candidates. The detector runs from the moment of connection, so a baseline is
often already established when recording starts.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, TextIO

from app.analysis.config import DetectionSettings
from app.analysis.detector import Candidate, Detector, TickResult
from app.analysis.offline import downsample
from app.chat.schemas import ChatMessage, format_ts
from app.config import Settings
from app.services.hub import Hub
from app.services.store import Store
from app.twitch.auth import TwitchAuth
from app.twitch.irc import TwitchChat, normalize_channel

logger = logging.getLogger(__name__)
LAG_SECONDS = 2  # wait this long for late messages before evaluating a second
RECENT_MESSAGES = 200
CHART_POINTS = 600
TIMELINE_LIMIT = 3600


class CaptureError(RuntimeError):
    pass


def capture_record(message: ChatMessage) -> dict[str, Any]:
    """The original capture record, plus emote and metadata fields when present."""
    record: dict[str, Any] = {
        "timestamp": format_ts(message.ts), "username": message.username, "user_id": message.user_id,
        "message": message.text, "message_id": message.message_id, "badges": message.badges, "channel": message.channel,
    }
    if message.emotes:
        record["emotes"] = message.emotes
    if message.metadata:
        record["metadata"] = message.metadata
    return record


def message_view(message: ChatMessage) -> dict[str, Any]:
    return {"id": message.message_id, "ts": message.ts, "time": format_ts(message.ts),
            "username": message.username, "text": message.text, "emotes": message.emotes,
            "color": message.metadata.get("color")}


class _Recording:
    def __init__(self, session_id: str, analysis_id: str, jsonl: Path, txt: Path, settings: DetectionSettings):
        self.session_id, self.analysis_id, self.settings = session_id, analysis_id, settings
        self.jsonl_path, self.txt_path = jsonl, txt
        self.jsonl: TextIO = open(jsonl, "a", encoding="utf-8")
        self.txt: TextIO = open(txt, "a", encoding="utf-8")
        self.started = time.time()
        self.count = 0
        self.users: set[str] = set()
        self.pending: list[ChatMessage] = []
        self.candidates: dict[str, dict[str, Any]] = {}
        self.timeline: list[dict[str, Any]] = []
        self.scored_seconds = 0


class CaptureManager:
    def __init__(self, settings: Settings, store: Store, auth: TwitchAuth, hub: Hub,
                 chat_factory: Callable[..., TwitchChat] = TwitchChat):
        self.settings, self.store, self.auth, self.hub = settings, store, auth, hub
        self.chat_factory = chat_factory
        # Called with each saved candidate (used for automatic clipping).
        self.on_candidate: Callable[[dict[str, Any]], None] | None = None
        self._lock = asyncio.Lock()
        self._reset()

    def _reset(self) -> None:
        self.channel: str | None = None
        self.state = "disconnected"  # disconnected | connecting | connected | reconnecting | error
        self.error: str | None = None
        self.recording: _Recording | None = None
        self.last_recording: dict[str, Any] | None = getattr(self, "last_recording", None)
        self.detector: Detector | None = None
        self.messages: deque[ChatMessage] = deque(maxlen=RECENT_MESSAGES)
        self.chart: deque[dict[str, Any]] = deque(maxlen=CHART_POINTS)
        self._outbox: list[dict[str, Any]] = []
        self._chat: TwitchChat | None = None
        self._tasks: list[asyncio.Task] = []
        self._next_tick: int | None = None
        self._latest: TickResult | None = None
        self._joined = asyncio.Event()
        self._total = 0
        self._lost_since: float | None = None

    # ---------------------------------------------------------------- control

    async def connect(self, channel: str) -> dict[str, Any]:
        channel = normalize_channel(channel)
        async with self._lock:
            await self._connect(channel)
        return self.snapshot()

    async def _connect(self, channel: str) -> None:
        if self.channel == channel and self.state in ("connected", "connecting", "reconnecting"):
            return
        if self.recording:
            raise CaptureError(f"Capture of #{self.channel} is running. Stop it before switching channels.")
        await self._shutdown_connection()
        await self.auth.get_identity()  # fail now, with a clear message, if Twitch is not set up
        self._reset()
        self.channel, self.state = channel, "connecting"
        self.detector = Detector(self.store.get_settings(), channel)
        self._chat = self.chat_factory(channel, self.auth.get_identity, self._on_message, self._on_status)
        self._tasks = [asyncio.create_task(self._chat.run()), asyncio.create_task(self._ticker())]
        try:
            await asyncio.wait_for(self._joined.wait(), 20)
        except asyncio.TimeoutError:
            pass  # still retrying; the status shows why
        if self.state == "error":
            error = self.error
            await self._shutdown_connection()
            self.state = "error"
            raise CaptureError(error or "Could not connect to Twitch chat.")

    async def start(self, channel: str | None = None) -> dict[str, Any]:
        async with self._lock:
            target = normalize_channel(channel) if channel else self.channel
            if not target:
                raise CaptureError("Enter a channel name first.")
            if self.recording:
                if self.recording and target == self.channel:
                    return self.snapshot()
                raise CaptureError(f"Capture of #{self.channel} is already running.")
            await self._connect(target)
            settings = self.store.get_settings()
            if self.detector is None or self.detector.settings != settings:
                self.detector = Detector(settings, target)
                self._next_tick = None
            else:
                self.detector.flush()  # moments that began before recording are not part of it
            directory = self.settings.captures_dir
            directory.mkdir(parents=True, exist_ok=True)
            stem = f"{target}_{datetime.now():%Y%m%d_%H%M%S}"
            jsonl, txt = directory / f"{stem}.jsonl", directory / f"{stem}.txt"
            session_id = self.store.create_session(
                kind="live", status="capturing", channel=target, source_name=jsonl.name, timing="absolute",
                jsonl_path=str(jsonl), txt_path=str(txt),
            )
            analysis_id = self.store.create_analysis(session_id, "live", settings, self._summary(None, settings), [])
            self.recording = _Recording(session_id, analysis_id, jsonl, txt, settings)
            self._announce()
            return self.snapshot()

    async def stop(self) -> dict[str, Any]:
        """Stop recording and keep everything collected. The connection stays open."""
        async with self._lock:
            self._stop_recording()
            self._announce()
            return self.snapshot()

    async def disconnect(self) -> dict[str, Any]:
        async with self._lock:
            self._stop_recording()
            await self._shutdown_connection()
            self._reset()
            self._announce()
            return self.snapshot()

    async def _shutdown_connection(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _stop_recording(self, status: str = "completed") -> None:
        recording = self.recording
        if recording is None:
            return
        if self.detector:
            # Score the seconds still waiting for late messages, then close open moments.
            if self._next_tick is not None:
                self._advance(math.floor(time.time()) + 1)
            for candidate in self.detector.flush():
                self._publish_candidate(candidate)
        self.recording = None
        try:
            self._persist(recording)
            self.store.finish_session(recording.session_id, status)
        finally:
            recording.jsonl.close()
            recording.txt.close()
        self.last_recording = self._recording_view(recording)

    # ----------------------------------------------------------------- events

    def _on_status(self, state: str, detail: str | None) -> None:
        if state == "reconnecting" and self._lost_since is None:
            self._lost_since = time.time()
        if state == "connected":
            if self._lost_since and self.detector and time.time() - self._lost_since > self.detector.settings.window_seconds:
                # Messages were missed, so the old baseline no longer describes continuous chat.
                for candidate in self.detector.start_segment(time.time()):
                    self._publish_candidate(candidate)
                self._next_tick = None
            self._lost_since = None
        self.state, self.error = state, detail
        if state in ("connected", "error"):
            self._joined.set()
        if state == "error" and self.recording:
            self._stop_recording("interrupted")
        self._announce()

    def _on_message(self, message: ChatMessage) -> None:
        self._total += 1
        self.messages.append(message)
        self._outbox.append(message_view(message))
        if self.detector:
            self.detector.add(message)
        recording = self.recording
        if recording:
            try:
                recording.jsonl.write(json.dumps(capture_record(message), ensure_ascii=False) + "\n")
                line = message.text.replace("\r", " ").replace("\n", " ")
                recording.txt.write(f"[{format_ts(message.ts)}] {message.username}: {line}\n")
                recording.jsonl.flush()
                recording.txt.flush()
            except OSError as error:
                self.error = f"Could not write the capture file: {error.strerror}"
                logger.error("capture_write_failed error=%s", error)
            recording.count += 1
            recording.users.add(message.username.casefold())
            recording.pending.append(message)

    async def _ticker(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                self.step(time.time())
            except Exception:
                logger.exception("capture_tick_failed")
                self.error = "Live analysis hit an error. Messages are still being saved; see the backend log."
                self._announce()

    def step(self, now: float) -> None:
        """One second of live work: evaluate, persist and broadcast."""
        if self.state in ("connected", "reconnecting"):
            self._advance(math.floor(now) - LAG_SECONDS)
        if self.recording:
            self._persist(self.recording)
        if self._outbox:
            batch, self._outbox = self._outbox[-100:], []
            self.hub.publish({"type": "messages", "messages": batch})
        self.hub.publish({"type": "stats", "stats": self.stats(), "point": self.chart[-1] if self.chart else None})

    def _advance(self, until: int) -> None:
        detector = self.detector
        if detector is None:
            return
        step = detector.settings.step_seconds
        if self._next_tick is None or until - self._next_tick > 600:  # e.g. the laptop slept
            if self._next_tick is not None:
                for candidate in detector.start_segment(until):
                    self._publish_candidate(candidate)
            self._next_tick = until
        while self._next_tick <= until:
            result = detector.tick(self._next_tick)
            self._latest = result
            for candidate in [*result.opened, *result.updated, *result.closed]:
                self._publish_candidate(candidate)
            evaluation = result.evaluation
            point = {
                "ts": self._next_tick - detector.settings.window_seconds / 2, "rate": evaluation.window.rate, "unique": evaluation.window.unique_users,
                "baseline": evaluation.baseline["messages"] / detector.settings.window_seconds if evaluation.baseline else None,
                "score": round(evaluation.score, 1) if evaluation.baseline else None,
            }
            self.chart.append(point)
            if self.recording:
                self.recording.timeline.append(point)
                self.recording.scored_seconds += step if evaluation.baseline else 0
                if len(self.recording.timeline) > TIMELINE_LIMIT:
                    self.recording.timeline = downsample(self.recording.timeline, TIMELINE_LIMIT // 2)
            self._next_tick += step

    def _publish_candidate(self, candidate: Candidate) -> None:
        recording = self.recording
        data = candidate.to_dict()
        if recording:
            # A moment must overlap the recording to belong to it.
            if candidate.event_end < recording.started - 1:
                return
            is_new = candidate.candidate_id not in recording.candidates
            data = self.store.upsert_candidate(recording.analysis_id, {**data, "live": True})
            recording.candidates[candidate.candidate_id] = data
            data = {**data, "analysis_id": recording.analysis_id}
            self.hub.publish({"type": "candidate", "candidate": data, "new": is_new, "saved": True})
            if self.on_candidate:
                self.on_candidate(data)

    def _summary(self, recording: _Recording | None, settings: DetectionSettings) -> dict[str, Any]:
        warnings = [f"Live results: the first {settings.min_history_seconds + settings.window_seconds}s after connecting build the baseline."]
        return {
            "message_count": recording.count if recording else 0,
            "unique_chatters": len(recording.users) if recording else 0,
            "span_seconds": round(time.time() - recording.started, 1) if recording else 0,
            "scored_seconds": recording.scored_seconds if recording else 0,
            "segments": [], "candidate_count": len(recording.candidates) if recording else 0,
            "threshold": settings.threshold, "timing": "absolute", "warnings": warnings,
        }

    def _persist(self, recording: _Recording) -> None:
        pending, recording.pending = recording.pending, []
        try:
            self.store.add_messages(recording.session_id, pending)
        except Exception:
            recording.pending = pending + recording.pending  # retry next second
            raise
        self.store.update_analysis(recording.analysis_id, self._summary(recording, recording.settings),
                                   downsample(recording.timeline, 600))

    # ------------------------------------------------------------------ views

    def _recording_view(self, r: _Recording) -> dict[str, Any]:
        return {"session_id": r.session_id, "analysis_id": r.analysis_id, "started_at": r.started,
                "message_count": r.count, "unique_chatters": len(r.users), "candidate_count": len(r.candidates),
                "jsonl_path": str(r.jsonl_path), "txt_path": str(r.txt_path)}

    def stats(self) -> dict[str, Any]:
        detector, latest = self.detector, self._latest
        now = time.time()
        rate = unique = score = 0.0
        activity, warmup, baseline_rate, signals = "idle", None, None, {}
        top: dict[str, Any] = {}
        if detector and latest and self.state != "disconnected":
            evaluation, window = latest.evaluation, latest.evaluation.window
            rate, unique = window.rate, window.unique_users
            top = {"emote": window.top_emote, "emote_users": window.top_emote_users,
                   "phrase": window.top_phrase, "phrase_users": window.top_phrase_users}
            if evaluation.baseline is None:
                activity = "warming up"
                needed = detector.settings.min_history_seconds + detector.settings.window_seconds
                start = detector._segment_start
                warmup = max(0, round(needed - (now - LAG_SECONDS - start))) if start else needed
            else:
                score = evaluation.score
                signals = {k: round(v * 100) for k, v in evaluation.components.items()}
                baseline_rate = evaluation.baseline["messages"] / detector.settings.window_seconds
                if evaluation.triggered:
                    activity = "spike"
                elif score >= detector.settings.threshold * 0.5:
                    activity = "elevated"
                elif window.messages == 0:
                    activity = "silent"
                else:
                    activity = "normal"
        return {
            "state": self.state, "channel": self.channel, "capturing": self.recording is not None,
            "messages_seen": self._total, "messages_per_second": rate, "unique_chatters_window": int(unique),
            "window_seconds": detector.settings.window_seconds if detector else None,
            "activity": activity, "warmup_seconds_left": warmup, "baseline_rate": baseline_rate,
            "score": round(score, 1), "threshold": detector.settings.threshold if detector else None,
            "signals": signals, "top": top,
            "reconnects": self._chat.reconnects if self._chat else 0,
            "malformed": self._chat.malformed if self._chat else 0,
            "recording": self._recording_view(self.recording) if self.recording else None,
            "last_recording": self.last_recording,
        }

    def snapshot(self) -> dict[str, Any]:
        return {"state": self.state, "error": self.error, "stats": self.stats(), "chart": list(self.chart),
                "messages": [message_view(m) for m in self.messages],
                # Read from the database so clip links are included.
                "candidates": self.store.list_candidates(self.recording.analysis_id, "latest") if self.recording else []}

    def _announce(self) -> None:
        self.hub.publish({"type": "status", "state": self.state, "error": self.error, "stats": self.stats()})

    async def shutdown(self) -> None:
        self._stop_recording()
        await self._shutdown_connection()
