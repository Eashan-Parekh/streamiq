"""Clip creation against mocked Twitch endpoints. No real clip is ever created."""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.analysis.config import DetectionSettings
from app.config import Settings
from app.database import build_engine
from app.services import clips as clips_module
from app.services.clips import ClipError, ClipService
from app.services.hub import Hub
from app.services.store import Store
from app.twitch.auth import Identity
from tests.conftest import upgrade_database


class Auth:
    def __init__(self, scopes=("chat:read", "clips:edit")):
        self.settings = Settings(_env_file=None, TWITCH_CLIENT_ID="cid")
        self.scopes = list(scopes)

    async def get_identity(self):
        return Identity("secret-token", "me", self.scopes, 100)


@pytest.fixture()
def store(tmp_path):
    upgrade_database(tmp_path / "media")
    engine = build_engine(Settings(_env_file=None, data_dir=tmp_path / "media"))
    yield Store(sessionmaker(bind=engine, expire_on_commit=False))
    engine.dispose()


def add_candidate(store, age=5.0, live=True, candidate_id="c1"):
    session = store.create_session(kind="live", status="capturing", channel="somechannel")
    analysis = store.create_analysis(session, "live", DetectionSettings(), {}, [])
    data = {"candidate_id": candidate_id, "channel": "somechannel", "score": 80, "peak": time.time() - age}
    if live:
        data["live"] = True
    return analysis, store.upsert_candidate(analysis, data)


def twitch(requests, create=202, listed=True, users=True, create_error=None):
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/users"):
            return httpx.Response(200, json={"data": [{"id": "42"}] if users else []})
        if request.method == "POST":
            if create_error:
                raise create_error("boom", request=request)
            if create != 202:
                return httpx.Response(create, json={"message": "nope"})
            return httpx.Response(202, json={"data": [{"id": "Slug", "edit_url": "https://www.twitch.tv/x/clip/Slug/edit"}]})
        return httpx.Response(200, json={"data": [{"url": "https://clips.twitch.tv/Slug"}] if listed else []})

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def service(store, requests, auth=None, hub=None, **options):
    return ClipService(store, auth or Auth(), hub or Hub(), twitch(requests, **options), verify_interval=0.01)


def posts(requests):
    return [r for r in requests if r.method == "POST"]


def test_creates_one_clip_verifies_it_and_survives_live_updates(store):
    async def scenario():
        analysis, candidate = add_candidate(store)
        requests, hub = [], Hub()
        events = hub.subscribe()
        clips = service(store, requests, hub=hub)
        first, second = await asyncio.gather(clips.create("c1"), clips.create("c1"))  # double click
        assert first["id"] == second["id"] == "Slug" and len(posts(requests)) == 1
        request = posts(requests)[0]
        assert dict(request.url.params) == {"broadcaster_id": "42", "duration": "60", "title": "somechannel: Chat blows up"}
        assert first["title"] == "somechannel: Chat blows up"
        assert request.headers["authorization"] == "Bearer secret-token" and request.headers["client-id"] == "cid"
        await asyncio.gather(*clips._tasks)
        saved = store.get_candidate("c1")
        assert saved["clip"]["status"] == "ready" and saved["clip"]["url"].endswith("Slug")
        assert "secret-token" not in json.dumps(saved)
        statuses = [events.get_nowait()["candidate"]["clip"]["status"] for _ in range(events.qsize())]
        assert statuses == ["processing", "ready"]
        # The detector re-saving the moment must not erase the clip.
        updated = store.upsert_candidate(analysis, {**candidate, "score": 90})
        assert updated["clip"]["id"] == store.get_candidate("c1")["clip"]["id"] == "Slug"

    asyncio.run(scenario())


@pytest.mark.parametrize("setup,message", [
    ({"age": 46}, "Too late"),
    ({"live": False}, "Only moments detected during live capture"),
])
def test_ineligible_moments_never_reach_twitch(store, setup, message):
    async def scenario():
        add_candidate(store, **setup)
        requests = []
        with pytest.raises(ClipError, match=message):
            await service(store, requests).create("c1")
        assert requests == []

    asyncio.run(scenario())


def test_missing_scope_and_unknown_candidate(store):
    async def scenario():
        add_candidate(store)
        requests = []
        with pytest.raises(ClipError, match="clips:edit"):
            await service(store, requests, auth=Auth(("chat:read",))).create("c1")
        with pytest.raises(ClipError) as missing:
            await service(store, requests).create("nope")
        assert missing.value.status == 404 and requests == []

    asyncio.run(scenario())


@pytest.mark.parametrize("options,message", [
    ({"create": 404}, "not live"), ({"create": 403}, "does not let you"), ({"create": 401}, "Reconnect"),
    ({"users": False}, "no channel"), ({"create_error": httpx.ReadTimeout}, "may have been created"),
    ({"create_error": httpx.ConnectError}, "No clip was created"),
])
def test_twitch_failures_are_explained_and_not_retried(store, options, message):
    async def scenario():
        add_candidate(store)
        requests = []
        with pytest.raises(ClipError, match=message):
            await service(store, requests, **options).create("c1")
        assert len(posts(requests)) <= 1 and "clip" not in store.get_candidate("c1")

    asyncio.run(scenario())


def test_clip_that_never_appears_is_failed_and_can_be_retried(store, monkeypatch):
    monkeypatch.setattr(clips_module, "VERIFY_SECONDS", 0.05)

    async def scenario():
        add_candidate(store)
        requests = []
        clips = service(store, requests, listed=False)
        await clips.create("c1")
        await asyncio.gather(*clips._tasks)
        assert store.get_candidate("c1")["clip"]["status"] == "failed"
        await clips.create("c1")
        assert len(posts(requests)) == 2
        await clips.close()

    asyncio.run(scenario())


def test_title_uses_fixed_wording_never_chat_text():
    candidate = {"channel": "somechannel", "excerpts": [{"text": "something rude"}], "metrics": {
        "window": {"reaction_counts": {"laughter": 19, "hype": 3}, "counted_messages": 54, "top_phrase": "something rude"},
        "baseline": {"messages": 10.0}}}
    assert clips_module.clip_title(candidate) == "somechannel: Chat can't stop laughing (5.4x usual chat speed)"
    quiet = {"channel": "c" * 25, "metrics": {"window": {"counted_messages": 9}, "baseline": {"messages": 0}}}
    assert clips_module.clip_title(quiet) == f"{'c' * 25}: Chat blows up"
    assert len(clips_module.clip_title({**candidate, "channel": "c" * 200})) == 100


def test_rejected_title_falls_back_to_twitch_default(store):
    async def scenario():
        add_candidate(store)
        requests = []

        def handle(request):
            requests.append(request)
            if request.url.path.endswith("/users"):
                return httpx.Response(200, json={"data": [{"id": "42"}]})
            if request.method == "POST" and "title" in request.url.params:
                return httpx.Response(400, json={"message": "The title did not pass AutoMod checks."})
            if request.method == "POST":
                return httpx.Response(202, json={"data": [{"id": "S", "edit_url": "https://example.invalid/e"}]})
            return httpx.Response(200, json={"data": [{"url": "https://example.invalid/c"}]})

        clips = ClipService(store, Auth(), Hub(), httpx.AsyncClient(transport=httpx.MockTransport(handle)), verify_interval=0.01)
        clip = await clips.create("c1")
        assert clip["title"] is None and len(posts(requests)) == 2
        await clips.close()

    asyncio.run(scenario())


def test_clip_endpoint(client):
    response = client.post("/api/candidates/unknown/clip")
    assert response.status_code == 404
    assert client.post("/api/candidates/unknown/clip", headers={"Origin": "https://evil.example"}).status_code == 403
