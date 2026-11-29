"""Create a Twitch clip for a moment detected during live capture. Only on request.

Twitch clips the broadcast around the instant of the API call (about 85 s before to
5 s after), so a moment can only be clipped shortly after it happens. We ask for a
60 s clip, which by default covers roughly the last 55 s before the request.
https://dev.twitch.tv/docs/api/reference/#create-clip
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from app.services.hub import Hub
from app.services.store import Store
from app.twitch.auth import TwitchAuth, TwitchAuthError

logger = logging.getLogger(__name__)
API_URL = "https://api.twitch.tv/helix"
CLIP_SCOPE = "clips:edit"
CLIP_SECONDS = 60
# Seconds after the chat peak. Leaves at least ~10 s of lead-in inside the clip.
MAX_AGE_SECONDS = 45
VERIFY_SECONDS = 60  # Twitch: if the clip is not listed by then, assume it failed
TITLE_LIMIT = 100
# Fixed wording only: raw chat text is never published under the user's name.
HEADLINES = {
    "laughter": "Chat can't stop laughing",
    "hype": "Chat goes wild",
    "shock": "Chat can't believe it",
    "negative": "Chat reacts to a rough moment",
    "clip request": "Chat asked for this clip",
}


def clip_title(candidate: dict[str, Any]) -> str:
    """A title from the detection data: the leading reaction and how far chat jumped."""
    metrics = candidate.get("metrics") or {}
    window, baseline = metrics.get("window") or {}, metrics.get("baseline") or {}
    reactions = window.get("reaction_counts") or {}
    known = [name for name in reactions if name in HEADLINES]
    headline = HEADLINES[max(known, key=reactions.get)] if known else "Chat blows up"
    title = f"{candidate['channel']}: {headline}"
    usual = baseline.get("messages") or 0
    if usual >= 1:
        ratio = window.get("counted_messages", 0) / usual
        if ratio >= 1.5:
            title += f" ({ratio:.1f}x usual chat speed)"
    return title[:TITLE_LIMIT]


class ClipError(RuntimeError):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class ClipService:
    def __init__(self, store: Store, auth: TwitchAuth, hub: Hub, client: httpx.AsyncClient | None = None,
                 verify_interval: float = 5.0):
        self.store, self.auth, self.hub = store, auth, hub
        self._client = client
        self.verify_interval = verify_interval
        self._lock = asyncio.Lock()  # a double click must not create two clips
        self._tasks: set[asyncio.Task] = set()

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15)
        return self._client

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._client is not None:
            await self._client.aclose()

    async def _headers(self) -> dict[str, str]:
        client_id = self.auth.settings.twitch_client_id
        if not client_id:
            raise ClipError("Add TWITCH_CLIENT_ID to your .env file, then restart StreamIQ.")
        try:
            identity = await self.auth.get_identity()
        except TwitchAuthError as error:
            raise ClipError(str(error)) from None
        if CLIP_SCOPE not in identity.scopes:
            raise ClipError(f"This Twitch login lacks {CLIP_SCOPE}. Open Settings and click Reconnect Twitch.")
        return {"Authorization": f"Bearer {identity.token}", "Client-Id": client_id}

    async def create(self, candidate_id: str) -> dict[str, Any]:
        async with self._lock:
            candidate = self.store.get_candidate(candidate_id)
            if candidate is None:
                raise ClipError("Candidate not found.", 404)
            existing = candidate.get("clip")
            if existing and existing["status"] != "failed":
                return existing
            if not candidate.get("live") or not candidate.get("channel"):
                raise ClipError("Only moments detected during live capture can be clipped. Use the VOD for older chat logs.")
            self._check_age(candidate)
            headers = await self._headers()
            broadcaster = await self._broadcaster_id(candidate["channel"], headers)
            self._check_age(candidate)  # the lookup took time
            title: str | None = clip_title(candidate)
            params = {"broadcaster_id": broadcaster, "duration": CLIP_SECONDS}
            response = await self._post_clip(headers, {**params, "title": title})
            if response.status_code == 400 and any(word in response.text.lower() for word in ("title", "automod")):
                # Nothing was created, so it is safe to retry with Twitch's default title.
                title = None
                response = await self._post_clip(headers, params)
            if response.status_code != 202:
                raise ClipError(self._explain(response), 502 if response.status_code >= 500 else 409)
            data = response.json()["data"][0]
            clip = {"id": data["id"], "edit_url": data["edit_url"], "url": None, "status": "processing", "title": title,
                    "created_at": time.time()}
            self._record(candidate_id, clip)
            logger.info("twitch_clip_requested channel=%s clip_id=%s", candidate["channel"], clip["id"])
        task = asyncio.create_task(self._verify(candidate_id, clip))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return clip

    async def _post_clip(self, headers: dict[str, str], params: dict[str, Any]) -> httpx.Response:
        try:
            return await self.client.post(f"{API_URL}/clips", headers=headers, params=params)
        except httpx.ConnectError:
            raise ClipError("Could not reach Twitch. No clip was created.", 502) from None
        except httpx.HTTPError:
            # The request may have arrived, so never retry automatically.
            raise ClipError("Twitch did not answer. A clip may have been created; check your Twitch clips before retrying.", 502) from None

    @staticmethod
    def _check_age(candidate: dict[str, Any]) -> None:
        if time.time() - candidate["peak"] > MAX_AGE_SECONDS:
            raise ClipError(
                f"Too late to clip this moment live: Twitch only captures the last moments of the broadcast "
                f"(limit {MAX_AGE_SECONDS}s after the peak). Use the VOD instead."
            )

    async def _broadcaster_id(self, channel: str, headers: dict[str, str]) -> str:
        try:
            response = await self.client.get(f"{API_URL}/users", headers=headers, params={"login": channel})
        except httpx.HTTPError:
            raise ClipError("Could not reach Twitch. No clip was created.", 502) from None
        if response.status_code != 200:
            raise ClipError(self._explain(response), 502)
        data = response.json().get("data")
        if not data:
            raise ClipError(f"Twitch has no channel named {channel}.")
        return data[0]["id"]

    @staticmethod
    def _explain(response: httpx.Response) -> str:
        try:
            detail = str(response.json().get("message", ""))
        except ValueError:
            detail = ""
        reason = {
            401: "Twitch rejected the login. Reconnect Twitch in Settings.",
            403: "This channel does not let you create clips (disabled, restricted to followers or subscribers, or you are banned).",
            404: "The channel is not live, so there is nothing to clip.",
            429: "Twitch rate limit reached. Try again shortly.",
        }.get(response.status_code, f"Twitch returned HTTP {response.status_code}.")
        return f"{reason} {detail}".strip()

    async def _verify(self, candidate_id: str, clip: dict[str, Any]) -> None:
        """Clip creation is asynchronous: confirm it appears in Get Clips."""
        deadline = time.monotonic() + VERIFY_SECONDS
        reachable = False
        while time.monotonic() < deadline:
            await asyncio.sleep(self.verify_interval)
            try:
                response = await self.client.get(f"{API_URL}/clips", headers=await self._headers(), params={"id": clip["id"]})
                if response.status_code != 200:
                    continue
                reachable = True
                data = response.json().get("data")
            except (httpx.HTTPError, ClipError, ValueError):
                continue
            if data:
                self._record(candidate_id, {**clip, "status": "ready", "url": data[0]["url"]})
                return
        # Only call it failed if Twitch answered and still did not list the clip.
        self._record(candidate_id, {**clip, "status": "failed" if reachable else "unconfirmed"})

    def record_failure(self, candidate_id: str, reason: str) -> None:
        """Keep a failed attempt visible in the review list."""
        existing = (self.store.get_candidate(candidate_id) or {}).get("clip")
        if existing and existing["status"] != "failed":
            return
        self._record(candidate_id, {"id": None, "edit_url": None, "url": None, "status": "failed",
                                    "error": reason, "created_at": time.time()})

    def _record(self, candidate_id: str, clip: dict[str, Any]) -> None:
        updated = self.store.set_clip(candidate_id, clip)
        if updated:
            self.hub.publish({"type": "candidate", "candidate": updated, "new": False, "saved": True})
