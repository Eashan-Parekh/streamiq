"""Read Twitch chat over IRC with TLS, reconnecting when the connection drops.

Evolved from scripts/twitch_chat_test.py: same server, login order, capabilities
and output record, rebuilt on asyncio.
https://dev.twitch.tv/docs/chat/irc/
"""
from __future__ import annotations

import asyncio
import logging
import re
import ssl
import time
from collections import OrderedDict
from typing import Any, Awaitable, Callable

from app.chat.schemas import ChatMessage
from app.twitch.auth import Identity, TwitchAuthError

logger = logging.getLogger(__name__)
HOST, PORT = "irc.chat.twitch.tv", 6697
CHANNEL_NAME = re.compile(r"^[a-z0-9_]{1,25}$")
_UNESCAPE = {"s": " ", ":": ";", "\\": "\\", "r": "\r", "n": "\n"}


def normalize_channel(value: str) -> str:
    name = value.strip().lower()
    name = re.sub(r"^(https?://)?(www\.)?twitch\.tv/", "", name).strip("/#@ ")
    if not CHANNEL_NAME.match(name):
        raise ValueError("Enter a Twitch channel name (letters, numbers and underscores, up to 25 characters).")
    return name


def parse_tags(tag_string: str) -> dict[str, str]:
    tags = {}
    for item in tag_string.split(";"):
        key, _, value = item.partition("=")
        tags[key] = re.sub(r"\\(.?)", lambda m: _UNESCAPE.get(m.group(1), m.group(1)), value)
    return tags


def parse_line(line: str) -> tuple[dict[str, str], str, str, list[str]]:
    """Split an IRC line into (tags, prefix, command, params)."""
    tags: dict[str, str] = {}
    prefix = ""
    if line.startswith("@"):
        raw, _, line = line[1:].partition(" ")
        tags = parse_tags(raw)
    if line.startswith(":"):
        prefix, _, line = line[1:].partition(" ")
    head, separator, trailing = line.partition(" :")
    parts = head.split()
    if separator:
        parts.append(trailing)
    return tags, prefix, parts[0] if parts else "", parts[1:]


def _emote_names(spec: str, text: str) -> list[str]:
    """Resolve the emotes tag ("id:0-4,6-10/id2:12-14", code point offsets) to names."""
    names = []
    for group in filter(None, spec.split("/")):
        _, _, ranges = group.partition(":")
        for span in ranges.split(","):
            first, _, last = span.partition("-")
            if first.isdigit() and last.isdigit():
                name = text[int(first) : int(last) + 1].strip()
                if name:
                    names.append(name)
    return names


def message_from_privmsg(tags: dict[str, str], prefix: str, params: list[str], now: float | None = None) -> ChatMessage | None:
    if len(params) < 2 or "!" not in prefix:
        return None
    channel, text = params[0].lstrip("#"), params[1]
    is_action = text.startswith("\x01ACTION ")
    if is_action:
        text = text[8:].rstrip("\x01")
    emotes = _emote_names(tags.get("emotes", ""), text)
    if not text.strip():
        return None
    sent = tags.get("tmi-sent-ts", "")
    ts = int(sent) / 1000 if sent.isdigit() else (now if now is not None else time.time())
    metadata: dict[str, Any] = {k: tags[k] for k in ("color", "bits", "first-msg", "reply-parent-msg-id", "room-id") if tags.get(k) not in (None, "", "0")}
    if is_action:
        metadata["action"] = True
    return ChatMessage(
        ts=ts,
        username=tags.get("display-name") or prefix.split("!", 1)[0],
        text=text,
        channel=channel,
        user_id=tags.get("user-id") or None,
        message_id=tags.get("id") or None,
        badges=tags.get("badges", ""),
        emotes=emotes,
        metadata=metadata,
    )


class FatalChatError(RuntimeError):
    """Retrying cannot help (bad credentials, unknown or banned channel)."""


class TwitchChat:
    def __init__(
        self,
        channel: str,
        get_identity: Callable[[], Awaitable[Identity]],
        on_message: Callable[[ChatMessage], None],
        on_status: Callable[[str, str | None], None],
        host: str = HOST,
        port: int = PORT,
        use_tls: bool = True,
        join_timeout: float = 15,
        idle_timeout: float = 360,
        backoff: float = 1.0,
    ):
        self.channel = normalize_channel(channel)
        self.get_identity, self.on_message, self.on_status = get_identity, on_message, on_status
        self.host, self.port, self.use_tls = host, port, use_tls
        self.join_timeout, self.idle_timeout, self.backoff = join_timeout, idle_timeout, backoff
        self.malformed = 0
        self.reconnects = 0
        self._seen: OrderedDict[str, None] = OrderedDict()  # Twitch may redeliver

    async def run(self) -> None:
        """Stay connected until cancelled or a fatal error occurs."""
        delay = self.backoff
        auth_failures = 0
        self.on_status("connecting", None)
        while True:
            joined_at: list[float] = []
            try:
                identity = await self.get_identity()
                await self._session(identity, joined_at)
                reason = "Twitch closed the connection."
            except asyncio.CancelledError:
                raise
            except FatalChatError as error:
                self.on_status("error", str(error))
                return
            except _LoginRejected:
                auth_failures += 1
                if auth_failures > 1:  # get_identity already had one chance to refresh
                    self.on_status("error", "Twitch rejected the login. Connect Twitch again.")
                    return
                reason = "Login rejected; retrying with a fresh token."
            except TwitchAuthError as error:
                if "reach Twitch" not in str(error):
                    self.on_status("error", str(error))
                    return
                reason = str(error)
            except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, ValueError) as error:
                reason = f"Connection lost ({type(error).__name__})."
            if joined_at:
                auth_failures = 0
                if time.monotonic() - joined_at[0] > 30:
                    delay = self.backoff
            self.reconnects += 1
            logger.warning("twitch_chat_reconnecting channel=%s delay=%.0f reason=%s", self.channel, delay, reason)
            self.on_status("reconnecting", f"{reason} Retrying in {delay:.0f}s.")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _session(self, identity: Identity, joined_at: list[float]) -> None:
        context = ssl.create_default_context() if self.use_tls else None
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port, ssl=context, limit=1 << 18), self.join_timeout
        )

        async def send(command: str) -> None:
            writer.write((command + "\r\n").encode("utf-8"))
            await writer.drain()

        try:
            await send(f"PASS oauth:{identity.token}")
            await send(f"NICK {identity.login}")
            await send("CAP REQ :twitch.tv/tags twitch.tv/commands")
            joined = awaiting_pong = False
            deadline = time.monotonic() + self.join_timeout
            while True:
                timeout = self.idle_timeout if joined else max(0.01, deadline - time.monotonic())
                if awaiting_pong:
                    timeout = self.join_timeout
                try:
                    raw = await asyncio.wait_for(reader.readline(), timeout)
                except asyncio.TimeoutError:
                    if not joined:
                        raise FatalChatError(
                            f"Could not join #{self.channel}. Check the channel name (it may not exist or be suspended)."
                        ) from None
                    if awaiting_pong:
                        raise
                    await send("PING :tmi.twitch.tv")
                    awaiting_pong = True
                    continue
                if not raw:
                    return
                awaiting_pong = False
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line:
                    continue
                try:
                    tags, prefix, command, params = parse_line(line)
                    if command == "PRIVMSG":
                        message = message_from_privmsg(tags, prefix, params)
                        if message is None:
                            self.malformed += 1
                        elif not self._duplicate(message):
                            self.on_message(message)
                    elif command == "PING":
                        await send(f"PONG :{params[-1] if params else 'tmi.twitch.tv'}")
                    elif command == "001":
                        await send(f"JOIN #{self.channel}")
                    elif command in ("366", "ROOMSTATE") and not joined:
                        joined = True
                        joined_at.append(time.monotonic())
                        self.on_status("connected", None)
                    elif command == "RECONNECT":
                        return
                    elif command == "NOTICE":
                        text = params[-1] if params else ""
                        if "authentication failed" in text.lower() or "improperly formatted auth" in text.lower():
                            raise _LoginRejected()
                        if tags.get("msg-id") in ("msg_channel_suspended", "msg_banned", "tos_ban"):
                            raise FatalChatError(f"Twitch: {text}")
                        logger.info("twitch_notice channel=%s text=%s", self.channel, text)
                except (_LoginRejected, FatalChatError, OSError):
                    raise
                except Exception:
                    # One bad line must never end the capture.
                    self.malformed += 1
                    logger.warning("twitch_malformed_line channel=%s", self.channel, exc_info=True)
        finally:
            writer.close()

    def _duplicate(self, message: ChatMessage) -> bool:
        if not message.message_id:
            return False
        if message.message_id in self._seen:
            return True
        self._seen[message.message_id] = None
        if len(self._seen) > 5000:
            self._seen.popitem(last=False)
        return False


class _LoginRejected(Exception):
    pass
