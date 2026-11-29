"""Live capture against a local fake of Twitch IRC and mocked Twitch auth endpoints."""
from __future__ import annotations

import asyncio
import json
import time
from urllib.parse import parse_qsl

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.analysis.config import DetectionSettings
from app.chat.parsers import parse_chat_file
from app.config import Settings, get_settings
from app.database import build_engine
from app.services.capture import CaptureManager
from app.services.hub import Hub
from app.services.store import Store
from app.twitch.auth import Identity, TwitchAuth, TwitchAuthError
from app.twitch.irc import TwitchChat, message_from_privmsg, normalize_channel, parse_line
from tests.conftest import upgrade_database

LINE = ("@badges=subscriber/2;display-name=Alice;emotes=25:0-4,12-16;id=abc;tmi-sent-ts=1794695704800;user-id=7 "
        ":alice!alice@alice.tmi.twitch.tv PRIVMSG #jynxzi :Kappa hello Kappa :)")


def test_privmsg_parsing_keeps_metadata_and_emotes():
    tags, prefix, command, params = parse_line(LINE)
    message = message_from_privmsg(tags, prefix, params)
    assert command == "PRIVMSG" and message.text == "Kappa hello Kappa :)"
    assert (message.username, message.channel, message.message_id, message.user_id) == ("Alice", "jynxzi", "abc", "7")
    assert message.emotes == ["Kappa", "Kappa"] and message.ts == pytest.approx(1794695704.8)
    bare = message_from_privmsg({}, "bob!bob@x", ["#c", "\x01ACTION waves\x01"], now=5.0)
    assert (bare.username, bare.text, bare.ts, bare.metadata["action"]) == ("bob", "waves", 5.0, True)
    assert message_from_privmsg({}, "", ["#c"]) is None
    assert parse_line("@a=x\\sy\\:z\\\\s PING")[0]["a"] == "x y;z\\s"


def test_channel_normalization():
    assert normalize_channel(" https://www.twitch.tv/Jynxzi ") == "jynxzi"
    for bad in ("", "a b", "x\r\nJOIN #y", "a" * 26):
        with pytest.raises(ValueError):
            normalize_channel(bad)


class FakeTwitch:
    def __init__(self, reject=False, join=True, drop_first=False):
        self.reject, self.join, self.drop_first = reject, join, drop_first
        self.received: list[str] = []
        self.connections = 0
        self.writer = None

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.server.close()
        if self.writer:
            self.writer.close()

    async def handle(self, reader, writer):
        self.connections += 1
        self.writer = writer
        while line := (await reader.readline()).decode().strip():
            self.received.append(line)
            if line.startswith("NICK"):
                self.send(":tmi.twitch.tv NOTICE * :Login authentication failed" if self.reject else ":tmi.twitch.tv 001 me :Welcome")
            if line.startswith("JOIN") and self.join:
                self.send(":me.tmi.twitch.tv 366 me #jynxzi :End of /NAMES list")
                self.send("PING :tmi.twitch.tv")
                self.send("garbage that is not irc")
                self.send(LINE)
                self.send(LINE)  # redelivery
                if self.drop_first and self.connections == 1:
                    await asyncio.sleep(0.05)
                    writer.close()
                    return

    def send(self, text):
        self.writer.write((text + "\r\n").encode())


async def identity():
    return Identity("secret-token", "me", ["chat:read"], 3600)


def client_for(fake, messages, statuses, **kwargs):
    return TwitchChat("jynxzi", identity, messages.append, lambda s, d: statuses.append((s, d)),
                      host="127.0.0.1", port=fake.port, use_tls=False, backoff=0.05, **kwargs)


async def until(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        await asyncio.sleep(0.01)


def test_irc_login_ping_dedupe_and_reconnect():
    async def scenario():
        async with FakeTwitch(drop_first=True) as fake:
            messages, statuses = [], []
            chat = client_for(fake, messages, statuses)
            task = asyncio.create_task(chat.run())
            await until(lambda: fake.connections == 2 and [s for s, _ in statuses].count("connected") == 2)
            await asyncio.sleep(0.05)
            task.cancel()
            assert fake.received[:3] == ["PASS oauth:secret-token", "NICK me", "CAP REQ :twitch.tv/tags twitch.tv/commands"]
            assert "PONG :tmi.twitch.tv" in fake.received
            assert len(messages) == 1 and chat.reconnects == 1
            assert "reconnecting" in [s for s, _ in statuses]
            assert not any("secret-token" in str(d) for _, d in statuses)

    asyncio.run(scenario())


@pytest.mark.parametrize("options,expected", [({"reject": True}, "rejected the login"), ({"join": False}, "Could not join")])
def test_irc_fatal_errors_stop_retrying(options, expected):
    async def scenario():
        async with FakeTwitch(**options) as fake:
            statuses = []
            await asyncio.wait_for(client_for(fake, [], statuses, join_timeout=0.3).run(), 3)
            assert statuses[-1][0] == "error" and expected in statuses[-1][1]

    asyncio.run(scenario())


# ----------------------------------------------------------------------- auth


def auth_with(tmp_path, handler, **env):
    settings = Settings(_env_file=None, chat_dir=tmp_path, TWITCH_CLIENT_ID="cid", **env)
    return TwitchAuth(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)), retry_delay=0)


def twitch_endpoints(valid=("good", "fresh"), scopes=("chat:read", "clips:edit"), polls=1, seen=None,
                     scopes_by_token=None, poll_error=None, validate_failures=0):
    state = {"polls": 0, "validate_failures": validate_failures}

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((request.url.path.rsplit("/", 1)[1], dict(parse_qsl(request.content.decode()))))
        if request.url.path.endswith("validate"):
            token = request.headers["authorization"].split()[1]
            if token == "good" and state["validate_failures"] > 0:
                state["validate_failures"] -= 1
                return httpx.Response(503)
            if token in valid:
                granted = (scopes_by_token or {}).get(token, scopes)
                return httpx.Response(200, json={"login": "me", "scopes": list(granted), "expires_in": 100})
            return httpx.Response(401, json={"message": "invalid access token"})
        if request.url.path.endswith("device"):
            return httpx.Response(200, json={"device_code": "dev-secret", "user_code": "ABCD", "expires_in": 60,
                                             "interval": 1, "verification_uri": "https://www.twitch.tv/activate"})
        if b"refresh_token=old-refresh" in request.content:
            return httpx.Response(200, json={"access_token": "fresh", "refresh_token": "next"})
        state["polls"] += 1
        if state["polls"] <= polls:
            return httpx.Response(400, json={"message": "authorization_pending"})
        if poll_error:
            return httpx.Response(400, json={"message": poll_error})
        return httpx.Response(200, json={"access_token": "good", "refresh_token": "r1"})

    return handle


def test_device_login_saves_a_private_token_and_hides_secrets(tmp_path):
    async def scenario():
        auth = auth_with(tmp_path, twitch_endpoints())
        shown = await auth.start_device_flow()
        assert shown["user_code"] == "ABCD" and "dev-secret" not in json.dumps(shown)
        await asyncio.wait_for(auth._device_task, 5)
        status = await auth.status()
        assert status["connected"] and status["login"] == "me" and status["token_source"] == "device_login"
        assert not any(word in json.dumps(status) for word in ("good", "r1", "dev-secret"))
        assert auth.settings.token_path.stat().st_mode & 0o777 == 0o600
        assert "good" not in repr(await auth.get_identity())

    asyncio.run(scenario())


def test_expired_token_is_refreshed_and_rotated(tmp_path):
    async def scenario():
        auth = auth_with(tmp_path, twitch_endpoints())
        auth._save({"access_token": "expired", "refresh_token": "old-refresh"})
        assert (await auth.get_identity()).token == "fresh"
        assert json.loads(auth.settings.token_path.read_text())["refresh_token"] == "next"

    asyncio.run(scenario())


def test_env_token_scope_and_expiry_errors(tmp_path):
    async def scenario():
        ok = auth_with(tmp_path, twitch_endpoints(), TWITCH_ACCESS_TOKEN="oauth:good")
        assert (await ok.get_identity()).login == "me"
        wrong = auth_with(tmp_path, twitch_endpoints(scopes=("user:read:chat",)), TWITCH_ACCESS_TOKEN="good")
        with pytest.raises(TwitchAuthError, match="chat:read"):
            await wrong.get_identity()
        dead = auth_with(tmp_path, twitch_endpoints(), TWITCH_ACCESS_TOKEN="dead")
        with pytest.raises(TwitchAuthError, match="expired"):
            await dead.get_identity()

    asyncio.run(scenario())


async def reconnect(auth):
    await auth.start_device_flow()
    await asyncio.wait_for(auth._device_task, 5)
    return auth.device_status()


def saved(auth):
    return json.loads(auth.settings.token_path.read_text())


def test_device_flow_requests_both_scopes_and_validates_before_saving(tmp_path):
    async def scenario():
        seen = []
        auth = auth_with(tmp_path, twitch_endpoints(polls=0, seen=seen))
        assert (await reconnect(auth))["status"] == "authorized"
        assert [name for name, _ in seen] == ["device", "token", "validate"]
        assert seen[0][1]["scopes"] == seen[1][1]["scopes"] == "chat:read clips:edit"
        assert (saved(auth)["access_token"], saved(auth)["refresh_token"]) == ("good", "r1")
        assert auth.settings.token_path.stat().st_mode & 0o777 == 0o600
        assert (await auth.status())["missing_scopes"] == []

    asyncio.run(scenario())


def test_chat_only_login_keeps_working_and_reports_the_missing_scope(tmp_path):
    async def scenario():
        auth = auth_with(tmp_path, twitch_endpoints(scopes=("chat:read",)))
        auth._save({"access_token": "good", "refresh_token": "r0"})
        status = await auth.status()
        assert status["connected"] and status["missing_scopes"] == ["clips:edit"]
        assert (await auth.get_identity()).token == "good"

    asyncio.run(scenario())


@pytest.mark.parametrize("options,reason", [
    ({"scopes_by_token": {"good": ("chat:read",)}}, "missing clips:edit"),
    ({"scopes_by_token": {"good": ("clips:edit",)}}, "missing chat:read"),
    ({"valid": ("previous",)}, "rejected the new token"),
    ({"validate_failures": 99}, "HTTP 503"),
    ({"poll_error": "access_denied"}, "access_denied"),
])
def test_failed_reauthorization_keeps_the_previous_login(tmp_path, options, reason):
    async def scenario():
        auth = auth_with(tmp_path, twitch_endpoints(polls=0, **options))
        auth._save({"access_token": "previous", "refresh_token": "previous-refresh"})
        before = auth.settings.token_path.read_bytes()
        state = await reconnect(auth)
        assert state["status"] == "failed" and reason in state["error"]
        assert auth.settings.token_path.read_bytes() == before

    asyncio.run(scenario())


def test_temporary_validation_failure_is_retried(tmp_path):
    async def scenario():
        auth = auth_with(tmp_path, twitch_endpoints(polls=0, validate_failures=2))
        assert (await reconnect(auth))["status"] == "authorized" and saved(auth)["access_token"] == "good"

    asyncio.run(scenario())


def test_refresh_keeps_both_scopes_without_requesting_new_ones(tmp_path):
    async def scenario():
        seen = []
        auth = auth_with(tmp_path, twitch_endpoints(seen=seen), TWITCH_CLIENT_SECRET="shh")
        auth._save({"access_token": "expired", "refresh_token": "old-refresh"})
        identity = await auth.get_identity()
        assert identity.scopes == ["chat:read", "clips:edit"]
        form = next(body for name, body in seen if name == "token")
        assert form["grant_type"] == "refresh_token" and form["client_secret"] == "shh" and "scope" not in form
        assert "scopes" not in form and saved(auth)["refresh_token"] == "next"

    asyncio.run(scenario())


# -------------------------------------------------------------------- capture


class ScriptedChat:
    """Stands in for TwitchChat: connects at once; the test delivers messages."""

    def __init__(self, channel, _identity, on_message, on_status):
        self.on_message, self.on_status = on_message, on_status
        self.reconnects = self.malformed = 0

    async def run(self):
        self.on_status("connected", None)
        await asyncio.Event().wait()


class ReadyAuth:
    async def get_identity(self):
        return Identity("t", "me", ["chat:read"], 1)


def test_live_capture_detects_saves_and_preserves_session(tmp_path, monkeypatch):
    monkeypatch.setenv("STREAMIQ_DATA_DIR", str(tmp_path / "media"))
    upgrade_database(tmp_path / "media")
    get_settings.cache_clear()
    settings = Settings(_env_file=None, data_dir=tmp_path / "media", chat_dir=tmp_path / "chat")
    engine = build_engine(settings)
    store = Store(sessionmaker(bind=engine, expire_on_commit=False))
    from tests import synthetic

    async def scenario():
        hub = Hub()
        events = hub.subscribe()
        manager = CaptureManager(settings, store, ReadyAuth(), hub, ScriptedChat)
        clock = [synthetic.T0]
        monkeypatch.setattr("app.services.capture.time.time", lambda: clock[0])
        await manager.start("synthetic")
        for task in manager._tasks[1:]:
            task.cancel()  # the test drives the clock instead of the ticker
        messages = synthetic.merge(synthetic.background(400, 3.0), synthetic.burst(250))
        for number, message in enumerate(messages):
            message.message_id = f"id{number}"
        index, seen = 0, []
        for second in range(1, 403):
            clock[0] = synthetic.T0 + second
            while index < len(messages) and messages[index].ts < clock[0]:
                manager._on_message(messages[index])
                index += 1
            manager.step(clock[0])
            while not events.empty():
                event = events.get_nowait()
                if event["type"] == "candidate":
                    seen.append((second, event))
        assert seen and seen[0][1]["new"] and seen[0][0] <= 265, "detected while the stream was still running"
        assert seen[0][1]["candidate"]["live"] is True
        assert manager.snapshot()["candidates"][0]["live"] is True
        assert manager.stats()["activity"] in ("normal", "elevated")
        snapshot = await manager.stop()
        assert not snapshot["stats"]["capturing"] and snapshot["state"] == "connected"
        saved = snapshot["stats"]["last_recording"]
        await manager.disconnect()

        session = store.get_session(saved["session_id"])
        assert session["status"] == "completed" and session["message_count"] == len(messages)
        rows = store.list_candidates(saved["analysis_id"])
        assert len(rows) == 1 and 250 <= rows[0]["peak"] - synthetic.T0 <= 262 and rows[0]["final"]
        for path in (saved["jsonl_path"], saved["txt_path"]):
            assert len(parse_chat_file(__import__("pathlib").Path(path)).messages) == len(messages)
        first = json.loads(open(saved["jsonl_path"]).readline())
        assert list(first)[:7] == ["timestamp", "username", "user_id", "message", "message_id", "badges", "channel"]

    asyncio.run(scenario())
    engine.dispose()


def test_session_totals_ignore_duplicate_message_ids(tmp_path):
    from app.chat.schemas import ChatMessage
    upgrade_database(tmp_path / "media")
    engine = build_engine(Settings(_env_file=None, data_dir=tmp_path / "media"))
    store = Store(sessionmaker(bind=engine, expire_on_commit=False))
    session_id = store.create_session(kind="live", status="capturing", channel="c")
    store.add_messages(session_id, [ChatMessage(10, "a", "x", message_id="1"), ChatMessage(12, "b", "y")])
    store.add_messages(session_id, [ChatMessage(10, "a", "x", message_id="1"), ChatMessage(9, "c", "z", message_id="2")])
    session = store.get_session(session_id)
    assert (session["message_count"], session["first_ts"], session["last_ts"]) == (3, 9, 12)
    assert store.mark_interrupted() == 1 and store.get_session(session_id)["status"] == "interrupted"
    engine.dispose()
