from __future__ import annotations

import csv
import io
import json
import time

import pytest

from tests.synthetic import scenarios, to_jsonl

SPIKES = to_jsonl(scenarios()["separate_spikes"])


@pytest.fixture()
def api(tmp_path, monkeypatch, request):
    monkeypatch.setenv("STREAMIQ_CHAT_DIR", str(tmp_path / "chat"))
    for name in ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_ACCESS_TOKEN"):
        monkeypatch.setenv(name, "")
    return request.getfixturevalue("client")


def upload(api, content=SPIKES, name="synthetic_chat.jsonl"):
    return api.post("/api/analyze/upload", files={"file": (name, content.encode())})


def analyze(api, session_id, **body):
    job = api.post("/api/analyze/run", json={"session_id": session_id, **body}).json()
    for _ in range(200):
        job = api.get(f"/api/analyze/jobs/{job['id']}").json()
        if job["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "completed", job
    return job["analysis_id"]


def test_health_status_and_empty_state(api):
    assert api.get("/api/health").json()["status"] == "ok"
    status = api.get("/api/status").json()
    assert status["capture"]["state"] == "disconnected" and status["twitch"]["connected"] is False
    assert api.get("/api/candidates").json() == {"analysis": None, "candidates": []}
    assert api.get("/api/export/csv").status_code == 404


def test_upload_analyze_sort_filter_and_export(api):
    imported = upload(api).json()
    session = imported["session"]
    assert imported["report"]["imported"] == session["message_count"] > 2000 and session["channel"] == "synthetic"
    analysis_id = analyze(api, session["id"])
    listed = api.get("/api/candidates", params={"analysis_id": analysis_id}).json()
    rows = listed["candidates"]
    assert len(rows) == 2 and rows[0]["score"] >= rows[1]["score"] and listed["analysis"]["timeline"]
    early = api.get("/api/candidates", params={"sort": "earliest"}).json()["candidates"]
    late = api.get("/api/candidates", params={"sort": "latest"}).json()["candidates"]
    assert early[0]["peak"] < early[1]["peak"] and late == early[::-1]
    assert api.get("/api/candidates", params={"min_score": 100.1}).status_code == 422
    top = api.get("/api/candidates", params={"min_score": rows[0]["score"]}).json()["candidates"]
    assert all(c["score"] >= rows[0]["score"] for c in top)
    assert api.get(f"/api/candidates/{rows[0]['candidate_id']}").json()["reasons"] == rows[0]["reasons"]
    assert api.get("/api/candidates/nope").status_code == 404

    exported = api.get("/api/export/json", params={"analysis_id": analysis_id})
    assert "attachment" in exported.headers["content-disposition"]
    assert [c["candidate_id"] for c in exported.json()["candidates"]] == [c["candidate_id"] for c in rows]
    table = list(csv.DictReader(io.StringIO(api.get("/api/export/csv").text)))
    assert len(table) == 2 and float(table[0]["score"]) == rows[0]["score"] and table[0]["detection_reasons"]

    window = api.get(f"/api/sessions/{session['id']}/messages", params={"start": rows[0]["start"], "end": rows[0]["end"]}).json()
    assert window["total"] > 0 and all(rows[0]["start"] <= m["ts"] <= rows[0]["end"] for m in window["messages"])

    # Running again keeps the earlier result.
    second = analyze(api, session["id"], settings={"sensitivity": 0.0})
    assert second != analysis_id and len(api.get("/api/candidates", params={"analysis_id": analysis_id}).json()["candidates"]) == 2


def test_reupload_does_not_duplicate_messages(api):
    first, again = upload(api).json(), upload(api).json()
    assert again["already_imported"] and again["session"]["id"] == first["session"]["id"]
    assert len(api.get("/api/sessions").json()["sessions"]) == 1


def test_upload_reports_problems(api):
    assert upload(api, "x", "a.csv").status_code == 422
    assert upload(api, '{"a":1}', "a.json").status_code == 422
    empty = upload(api, "", "a.txt").json()
    assert empty["session"] is None and empty["report"]["imported"] == 0
    mixed = upload(api, '{"timestamp":"2026-01-01T00:00:00Z","username":"a","message":"x"}\nbroken\n', "b.jsonl").json()
    assert mixed["report"]["imported"] == 1 and mixed["report"]["skipped"] == 1


def test_local_capture_files_and_path_traversal(api, tmp_path):
    captures = tmp_path / "chat" / "captures"
    captures.mkdir(parents=True, exist_ok=True)
    (captures / "jynxzi_chat.txt").write_text("[2026-01-01T00:00:00+00:00] a: hi\n")
    assert [f["name"] for f in api.get("/api/files").json()["files"]] == ["jynxzi_chat.txt"]
    imported = api.post("/api/files/import", json={"name": "jynxzi_chat.txt"}).json()
    assert imported["session"]["channel"] == "jynxzi"
    assert api.post("/api/files/import", json={"name": "../.env"}).status_code == 404


def test_csv_neutralizes_spreadsheet_formulas():
    from app.services.export import to_csv
    row = {"candidate_id": "a", "channel": "=cmd", "score": 1, "component_scores": {}, "reasons": ["+x"],
           "excerpts": [{"username": "@evil", "text": "=1+1"}]}
    out = next(csv.DictReader(io.StringIO(to_csv([row]))))
    assert out["channel"] == "'=cmd" and out["chat_excerpts"].startswith("'@evil") and out["detection_reasons"] == "'+x"


def test_settings_persist_and_validate(api):
    body = api.get("/api/settings").json()["settings"]
    body.update(sensitivity=0.8, window_seconds=15)
    assert api.put("/api/settings", json=body).status_code == 200
    assert api.get("/api/settings").json()["settings"]["window_seconds"] == 15
    assert api.put("/api/settings", json={**body, "step_seconds": 25}).status_code == 422
    assert api.put("/api/settings", json={**body, "unknown": 1}).status_code == 422


def test_capture_requires_twitch_setup_and_valid_channel(api):
    assert api.post("/api/capture/connect", json={"channel": "bad name!"}).status_code == 422
    response = api.post("/api/capture/start", json={"channel": "jynxzi"})
    assert response.status_code == 409 and "Twitch is not connected" in response.json()["detail"]
    assert api.post("/api/capture/start", json={}).status_code == 409
    assert api.post("/api/capture/stop").status_code == 200
    assert "TWITCH_CLIENT_ID" in api.post("/api/twitch/device/start").json()["detail"]


def test_cross_site_requests_are_refused(api):
    assert api.post("/api/capture/stop", headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    assert api.post("/api/capture/stop", headers={"Origin": "http://localhost:5173"}).status_code == 200


def test_websocket_sends_snapshot(api):
    with api.websocket_connect("/api/ws") as socket:
        message = socket.receive_json()
        assert message["type"] == "snapshot" and message["stats"]["state"] == "disconnected"
