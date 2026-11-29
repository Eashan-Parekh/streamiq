"""Multi-channel watching and automatic clipping with simulated Twitch."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.analysis.config import DetectionSettings
from app.config import Settings
from app.database import build_engine
from app.services.clips import ClipService
from app.services.hub import Hub
from app.services.monitor import Monitor, MonitorConfig
from app.services.store import Store
from app.twitch.auth import Identity
from tests.conftest import upgrade_database
from tests.test_live import ScriptedChat

NAMES = [f"streamer{i}" for i in range(10)]


class Auth:
    def __init__(self, settings):
        self.settings = settings

    async def get_identity(self):
        return Identity("secret-token", "me", ["chat:read", "clips:edit"], 100)


class Twitch:
    def __init__(self, live=()):
        self.live, self.fail, self.create_status = set(live), False, 202
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/streams"):
            if self.fail:
                return httpx.Response(503)
            asked = request.url.params.get_list("user_login")
            return httpx.Response(200, json={"data": [{"user_login": n, "type": "live"} for n in asked if n in self.live]})
        if path.endswith("/users"):
            return httpx.Response(200, json={"data": [{"id": "1"}]})
        if request.method == "POST":
            if self.create_status != 202:
                return httpx.Response(self.create_status, json={"message": "no"})
            number = len(self.posts)
            return httpx.Response(202, json={"data": [{"id": f"Clip{number}", "edit_url": "https://example.invalid/e"}]})
        return httpx.Response(200, json={"data": [{"url": "https://example.invalid/c"}]})

    @property
    def posts(self):
        return [r for r in self.requests if r.method == "POST"]


@pytest.fixture()
def world(tmp_path):
    upgrade_database(tmp_path / "media")
    settings = Settings(_env_file=None, data_dir=tmp_path / "media", chat_dir=tmp_path / "chat", TWITCH_CLIENT_ID="cid")
    engine = build_engine(settings)
    yield settings, Store(sessionmaker(bind=engine, expire_on_commit=False))
    engine.dispose()


def build(world, twitch):
    settings, store = world
    auth = Auth(settings)
    client = httpx.AsyncClient(transport=httpx.MockTransport(twitch.handle))
    clips = ClipService(store, auth, Hub(), client, verify_interval=0.01)
    return Monitor(settings, store, auth, clips, client, ScriptedChat, clip_delay=0), store


async def settle():
    for _ in range(20):
        await asyncio.sleep(0.01)


def test_defaults_and_validation():
    config = MonitorConfig()
    assert (config.enabled, config.auto_clip, config.clip_threshold, config.max_concurrent) == (True, True, 65, 7)
    assert MonitorConfig(channels=["Jynxzi", "https://twitch.tv/jynxzi", " ", "other"]).channels == ["jynxzi", "other"]
    for bad in ({"channels": ["no spaces allowed"]}, {"clip_threshold": 101}, {"max_concurrent": 0}):
        with pytest.raises(ValidationError):
            MonitorConfig(**bad)


def test_watches_live_channels_up_to_the_limit_in_priority_order(world):
    async def scenario():
        twitch = Twitch(live=set(NAMES) - {"streamer0"})
        monitor, store = build(world, twitch)
        await monitor.configure(MonitorConfig(channels=NAMES))
        await monitor.check()
        await settle()
        assert sorted(monitor.workers) == NAMES[1:8]  # 7 slots; the offline one is skipped
        states = {row["channel"]: row["state"] for row in monitor.status()["channels"]}
        assert states["streamer0"] == "offline" and states["streamer1"] == "capturing" and states["streamer9"] == "waiting"
        assert len(twitch.requests) == 1  # one request covers the whole list

        # A failed check is not treated as everyone going offline.
        twitch.fail = True
        await monitor.check()
        assert len(monitor.workers) == 7 and monitor.status()["error"]
        twitch.fail = False

        # One missed check is tolerated; the second frees the slot for the next in line.
        twitch.live.discard("streamer1")
        await monitor.check()
        assert "streamer1" in monitor.workers
        await monitor.check()
        await settle()
        assert "streamer1" not in monitor.workers and "streamer8" in monitor.workers
        ended = [s for s in store.list_sessions() if s["channel"] == "streamer1"]
        assert ended[0]["status"] == "completed"

        await monitor.configure(MonitorConfig(channels=NAMES, enabled=False))
        assert monitor.workers == {} and all(s["status"] == "completed" for s in store.list_sessions())
        await monitor.close()

    asyncio.run(scenario())


def candidate(store, candidate_id, score, age=1.0):
    session = store.create_session(kind="live", status="capturing", channel="streamer0")
    analysis = store.create_analysis(session, "live", DetectionSettings(), {}, [])
    data = {"candidate_id": candidate_id, "channel": "streamer0", "score": score, "peak": time.time() - age,
            "live": True, "reasons": []}
    return store.upsert_candidate(analysis, data)


def test_auto_clips_only_strong_moments_once_each_without_limits(world):
    async def scenario():
        twitch = Twitch()
        monitor, store = build(world, twitch)
        await monitor.configure(MonitorConfig(channels=["streamer0"]))
        weak = candidate(store, "weak", 64.9)
        monitor._on_candidate(weak)
        strong = [candidate(store, f"s{i}", 65 + i) for i in range(4)]
        for item in strong:
            monitor._on_candidate(item)
            monitor._on_candidate(item)  # repeated live updates
        await settle()
        await asyncio.gather(*monitor.clips._tasks)
        assert len(twitch.posts) == 4
        listed = store.list_clips()
        assert {c["candidate_id"] for c in listed} == {"s0", "s1", "s2", "s3"}
        assert all(c["clip"]["status"] == "ready" for c in listed)
        # A moment that later crosses the threshold is clipped then.
        monitor._on_candidate({**weak, "score": 70})
        await settle()
        assert len(twitch.posts) == 5
        await monitor.close()
        await monitor.clips.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("config", [{"auto_clip": False}, {"enabled": False}, {"clip_threshold": 90}])
def test_switches_and_threshold_prevent_publishing(world, config):
    async def scenario():
        twitch = Twitch()
        monitor, store = build(world, twitch)
        await monitor.configure(MonitorConfig(**config))
        monitor._on_candidate(candidate(store, "c", 80))
        await settle()
        assert twitch.posts == [] and store.list_clips() == []

    asyncio.run(scenario())


def test_turning_auto_publish_off_cancels_a_waiting_clip(world):
    async def scenario():
        twitch = Twitch()
        monitor, store = build(world, twitch)
        monitor.clip_delay = 5
        monitor._on_candidate(candidate(store, "c", 80))
        await asyncio.sleep(0.05)
        await monitor.configure(MonitorConfig(auto_clip=False))
        await settle()
        assert twitch.posts == []

    asyncio.run(scenario())


@pytest.mark.parametrize("age,status,reason", [(60, 202, "Too late"), (1, 403, "does not let you")])
def test_failed_attempts_appear_in_the_review_list(world, age, status, reason):
    async def scenario():
        twitch = Twitch()
        twitch.create_status = status
        monitor, store = build(world, twitch)
        item = candidate(store, "c", 80, age)
        monitor._on_candidate(item)
        await settle()
        monitor._on_candidate(item)
        await settle()
        clip = store.list_clips()[0]["clip"]
        assert clip["status"] == "failed" and reason in clip["error"] and len(twitch.posts) <= 1

    asyncio.run(scenario())


def test_live_detection_in_a_watched_channel_publishes_a_clip(world, monkeypatch):
    """The whole path: watched channel -> chat -> detector -> threshold -> clip."""
    from tests import synthetic

    async def scenario():
        twitch = Twitch(live={"synthetic"})
        monitor, store = build(world, twitch)
        clock = [synthetic.T0]
        monkeypatch.setattr(time, "time", lambda: clock[0])
        await monitor.configure(MonitorConfig(channels=["synthetic"]))
        await monitor.check()
        await settle()
        worker = monitor.workers["synthetic"]
        worker._tasks[1].cancel()  # the test drives the clock
        messages = synthetic.merge(synthetic.background(300, 3.0), synthetic.burst(250))
        index = 0
        for second in range(1, 290):
            clock[0] = synthetic.T0 + second
            while index < len(messages) and messages[index].ts < clock[0]:
                worker._on_message(messages[index])
                index += 1
            worker.step(clock[0])
            await asyncio.sleep(0)
        await settle()
        assert len(twitch.posts) == 1
        assert store.list_clips()[0]["clip"]["id"] == "Clip1"
        await monitor.close()
        await monitor.clips.close()

    asyncio.run(scenario())


def test_monitor_api(client, monkeypatch):
    body = client.get("/api/monitor").json()
    assert body["config"]["channels"] == [] and body["config"]["auto_clip"] is True and body["active"] == 0
    assert client.put("/api/monitor", json={**body["config"], "channels": ["bad name"]}).status_code == 422
    saved = client.put("/api/monitor", json={**body["config"], "channels": ["Jynxzi"], "enabled": False}).json()
    assert saved["config"]["channels"] == ["jynxzi"] and client.get("/api/monitor").json()["config"]["enabled"] is False
    assert client.get("/api/clips").json() == {"clips": []}
    assert client.put("/api/monitor", json=body["config"], headers={"Origin": "https://evil.example"}).status_code == 403
