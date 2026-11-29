"""Twitch user tokens: chat:read for chat over IRC, clips:edit for creating clips.

New logins request both. A token with only chat:read still works for chat, so an
older authorization keeps working until the user reconnects.

Two ways to provide a token:
1. Device Code Grant Flow ("Connect Twitch" button) - stored with a refresh token.
2. TWITCH_ACCESS_TOKEN in .env - a token you already have.

Tokens are never logged or returned to the browser.
https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)
ID_URL = "https://id.twitch.tv/oauth2"
CHAT_SCOPE = "chat:read"  # without this, chat capture cannot work
REQUESTED_SCOPES = (CHAT_SCOPE, "clips:edit")
SCOPE_PARAMETER = " ".join(REQUESTED_SCOPES)  # space-delimited, per OAuth
VALIDATE_ATTEMPTS = 3
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


class TwitchAuthError(RuntimeError):
    """A problem the user can act on. The message never contains a secret."""


@dataclass
class Identity:
    token: str
    login: str
    scopes: list[str]
    expires_in: int

    def __repr__(self) -> str:  # keep tokens out of tracebacks and logs
        return f"Identity(login={self.login!r}, scopes={self.scopes!r})"


class TwitchAuth:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None, retry_delay: float = 2.0):
        self.settings = settings
        self.retry_delay = retry_delay
        self._client = client
        self._lock = asyncio.Lock()
        self._device_task: asyncio.Task | None = None
        self._device: dict[str, Any] | None = None
        self._last: dict[str, Any] = {}

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=15)
        return self._client

    async def close(self) -> None:
        self.cancel_device_flow()
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self.client.request(method, f"{ID_URL}/{path}", **kwargs)
        except httpx.HTTPError as error:
            raise TwitchAuthError(f"Could not reach Twitch ({type(error).__name__}). Check your internet connection.") from None

    # ---------------------------------------------------------------- storage

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self.settings.token_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, payload: dict[str, Any]) -> None:
        path = self.settings.token_path
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                {"client_id": self.settings.twitch_client_id, "access_token": payload["access_token"],
                 "refresh_token": payload.get("refresh_token"), "saved_at": int(time.time())},
                handle,
            )
        os.replace(temporary, path)

    def forget(self) -> None:
        self.cancel_device_flow()
        self.settings.token_path.unlink(missing_ok=True)
        self._last = {}

    # ------------------------------------------------------------- validation

    async def _validate(self, token: str) -> Identity | None:
        response = await self._request("GET", "validate", headers={"Authorization": f"OAuth {token}"})
        if response.status_code == 401:
            return None
        if response.status_code != 200:
            raise TwitchAuthError(f"Twitch token validation failed with HTTP {response.status_code}.")
        data = response.json()
        if not data.get("login"):
            raise TwitchAuthError("The token is an app token. Chat needs a user access token with chat:read.")
        return Identity(token, data["login"], data.get("scopes") or [], int(data.get("expires_in") or 0))

    async def _refresh(self, refresh_token: str) -> str | None:
        if not self.settings.twitch_client_id:
            return None
        form = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": self.settings.twitch_client_id}
        secret = self.settings.twitch_client_secret.get_secret_value().strip()
        if secret:
            form["client_secret"] = secret
        response = await self._request("POST", "token", data=form)
        if response.status_code != 200:
            reason = response.json().get("message", "") if "json" in response.headers.get("content-type", "") else ""
            logger.warning("twitch_token_refresh_failed status=%s reason=%s", response.status_code, reason)
            if "secret" in reason.lower():
                raise TwitchAuthError("Twitch needs your Client Secret to refresh the token. Add TWITCH_CLIENT_SECRET to .env and restart.")
            return None
        payload = response.json()
        # Saved before any check: the old refresh token may already be unusable.
        self._save(payload)
        return payload["access_token"]

    async def get_identity(self) -> Identity:
        """A validated chat token, refreshed if it has expired."""
        async with self._lock:
            stored = self._load()
            manual = self.settings.twitch_access_token.get_secret_value().strip().removeprefix("oauth:")
            identity = None
            if stored.get("access_token"):
                identity = await self._validate(stored["access_token"])
                if identity is None and stored.get("refresh_token"):
                    # No scope parameter is sent: a refresh keeps what was authorized.
                    fresh = await self._refresh(stored["refresh_token"])
                    identity = await self._validate(fresh) if fresh else None
                    if identity and (missing := self.missing_scopes(identity.scopes)):
                        logger.warning("twitch_refreshed_token_missing_scopes missing=%s", ",".join(missing))
            if identity is None and manual:
                identity = await self._validate(manual)
            if identity is None:
                if stored or manual:
                    raise TwitchAuthError("Your Twitch token has expired or was revoked. Connect Twitch again.")
                raise TwitchAuthError("Twitch is not connected. Open Settings and connect Twitch (offline analysis works without it).")
            self._last = {"login": identity.login, "scopes": identity.scopes, "expires_at": int(time.time()) + identity.expires_in}
            if CHAT_SCOPE not in identity.scopes:
                raise TwitchAuthError(
                    f"This token lacks the {CHAT_SCOPE} scope that Twitch chat (IRC) requires. Use 'Connect Twitch' to authorize it."
                )
            return identity

    @staticmethod
    def missing_scopes(scopes: list[str]) -> list[str]:
        return [scope for scope in REQUESTED_SCOPES if scope not in scopes]

    async def status(self) -> dict[str, Any]:
        stored = self._load()
        manual = bool(self.settings.twitch_access_token.get_secret_value().strip())
        result: dict[str, Any] = {
            "client_id_configured": bool(self.settings.twitch_client_id),
            "client_secret_configured": bool(self.settings.twitch_client_secret.get_secret_value().strip()),
            "token_source": "device_login" if stored.get("access_token") else "env" if manual else None,
            "requested_scopes": list(REQUESTED_SCOPES), "missing_scopes": [],
            "connected": False, "login": None, "scopes": [], "expires_at": None, "error": None,
            "device": self.device_status(),
        }
        if result["token_source"]:
            try:
                await self.get_identity()
                result["connected"] = True
            except TwitchAuthError as error:
                result["error"] = str(error)
            result.update(self._last)
            if result["connected"]:
                result["missing_scopes"] = self.missing_scopes(result["scopes"])
        return result

    # ------------------------------------------------------------ device flow

    def device_status(self) -> dict[str, Any] | None:
        if self._device is None:
            return None
        return {k: self._device[k] for k in ("status", "user_code", "verification_uri", "expires_at", "error")}

    def cancel_device_flow(self) -> None:
        if self._device_task:
            self._device_task.cancel()
        self._device_task, self._device = None, None

    async def start_device_flow(self) -> dict[str, Any]:
        if not self.settings.twitch_client_id:
            raise TwitchAuthError("Add TWITCH_CLIENT_ID to your .env file, then restart StreamIQ.")
        self.cancel_device_flow()
        response = await self._request("POST", "device", data={"client_id": self.settings.twitch_client_id, "scopes": SCOPE_PARAMETER})
        if response.status_code != 200:
            reason = response.json().get("message", "") if "json" in response.headers.get("content-type", "") else ""
            raise TwitchAuthError(f"Twitch rejected the login request (HTTP {response.status_code}). {reason}".strip())
        data = response.json()
        self._device = {"status": "pending", "user_code": data["user_code"], "verification_uri": data["verification_uri"],
                        "expires_at": int(time.time()) + int(data["expires_in"]), "error": None}
        self._device_task = asyncio.create_task(self._poll(data["device_code"], max(int(data.get("interval") or 5), 1)))
        return self.device_status()  # type: ignore[return-value]

    async def _poll(self, device_code: str, interval: float) -> None:
        state = self._device
        assert state is not None
        while time.time() < state["expires_at"]:
            await asyncio.sleep(interval)
            form = {"client_id": self.settings.twitch_client_id, "scopes": SCOPE_PARAMETER,
                    "device_code": device_code, "grant_type": DEVICE_GRANT}
            try:
                response = await self._request("POST", "token", data=form)
            except TwitchAuthError:
                continue  # transient network problem; the code is still valid
            if response.status_code == 200:
                await self._accept(response.json(), state)
                return
            message = str(response.json().get("message", "")) if "json" in response.headers.get("content-type", "") else ""
            if "authorization_pending" in message:
                continue
            if "slow_down" in message:
                interval += 5
                continue
            state.update(status="failed", error=message or f"Twitch returned HTTP {response.status_code}.")
            return
        state.update(status="failed", error="The code expired. Start the connection again.")

    async def _accept(self, payload: dict[str, Any], state: dict[str, Any]) -> None:
        """Validate a newly issued token, and only then replace the saved one."""
        problem = "Twitch rejected the new token."
        for attempt in range(VALIDATE_ATTEMPTS):
            try:
                identity = await self._validate(payload["access_token"])
            except TwitchAuthError as error:
                problem = str(error)
                if attempt + 1 < VALIDATE_ATTEMPTS:
                    await asyncio.sleep(self.retry_delay)
                continue
            if identity is None:
                break
            missing = self.missing_scopes(identity.scopes)
            if missing:
                problem = f"The new token is missing {', '.join(missing)}."
                break
            async with self._lock:  # never interleave with a refresh of the old token
                self._save(payload)
                self._last = {"login": identity.login, "scopes": identity.scopes,
                              "expires_at": int(time.time()) + identity.expires_in}
            state["status"] = "authorized"
            logger.info("twitch_device_login_completed scopes=%s", ",".join(identity.scopes))
            return
        logger.warning("twitch_device_login_not_saved reason=%s", problem)
        state.update(status="failed", error=f"{problem} Your previous login was kept. Try connecting again.")
