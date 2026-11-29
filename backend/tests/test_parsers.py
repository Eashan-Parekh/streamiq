from __future__ import annotations

import json

import pytest

from app.chat.parsers import ImportFailure, parse_chat_file, parse_timestamp

ISO = "2026-11-14T22:35:04.800000+00:00"


def write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def record(**extra):
    return {"timestamp": ISO, "username": "Alice", "user_id": "1", "message": "hi", "message_id": "m1", "badges": "", "channel": "jynxzi", **extra}


def test_existing_capture_jsonl_format(tmp_path):
    result = parse_chat_file(write(tmp_path, "c.jsonl", json.dumps(record()) + "\n"))
    message = result.messages[0]
    assert (message.username, message.text, message.channel, message.user_id, message.message_id) == ("Alice", "hi", "jynxzi", "1", "m1")
    assert result.timing == "absolute" and message.ts == pytest.approx(1794695704.8)


def test_existing_capture_txt_format(tmp_path):
    result = parse_chat_file(write(tmp_path, "c.txt", f"[{ISO}] Alice: hello: world\n[{ISO.replace('04', '05')}] Bob: yo\n"))
    assert [m.text for m in result.messages] == ["hello: world", "yo"]


@pytest.mark.parametrize("value", [ISO, "2026-11-14T22:35:04.8Z", 1794695704.8, 1794695704800, "1794695704800", "1794695704800000"])
def test_timestamp_normalization(value):
    seconds, timing, _ = parse_timestamp(value)
    assert timing == "absolute" and seconds == pytest.approx(1794695704.8)


def test_relative_naive_and_invalid_timestamps():
    assert parse_timestamp("1:02:03")[:2] == (3723.0, "relative")
    assert parse_timestamp(12.5)[:2] == (12.5, "relative")
    assert parse_timestamp("2026-11-14 22:35:04")[2] is True
    for bad in (None, "", "yesterday", -5, True, 99_999_999):
        assert parse_timestamp(bad) is None


def test_json_array_object_and_vod_shapes(tmp_path):
    assert len(parse_chat_file(write(tmp_path, "a.json", json.dumps([record()]))).messages) == 1
    assert len(parse_chat_file(write(tmp_path, "b.json", json.dumps({"messages": [record()]}))).messages) == 1
    vod = {"streamer": {"name": "x"}, "comments": [
        {"_id": "c1", "created_at": ISO, "content_offset_seconds": 61, "commenter": {"display_name": "Bo"}, "message": {"body": "W"}}]}
    result = parse_chat_file(write(tmp_path, "v.json", json.dumps(vod)))
    assert result.timing == "relative" and result.messages[0].ts == 61 and result.messages[0].channel == "x"


def test_json_file_containing_json_lines(tmp_path):
    result = parse_chat_file(write(tmp_path, "l.json", json.dumps(record()) + "\n" + json.dumps(record(message_id="m2")) + "\n"))
    assert len(result.messages) == 2 and result.warnings


@pytest.mark.parametrize("name", ["e.jsonl", "e.json", "e.txt"])
def test_empty_files(tmp_path, name):
    result = parse_chat_file(write(tmp_path, name, ""))
    assert result.messages == [] and result.timing == "none" and result.skipped == 0


def test_malformed_records_are_reported_not_fatal(tmp_path):
    lines = [json.dumps(record()), "{not json", "[1,2]", json.dumps(record(message_id="m2", message="")),
             json.dumps(record(message_id="m3", timestamp="soon")), json.dumps({"username": "a", "message": "no time"}),
             json.dumps({"timestamp": ISO, "message": "who"})]
    result = parse_chat_file(write(tmp_path, "m.jsonl", "\n".join(lines)))
    assert len(result.messages) == 1 and result.skipped == 6
    assert result.skip_reasons["malformed JSON"] == 1 and result.skip_reasons["missing timestamp"] == 1
    assert all(issue["reason"] for issue in result.issues)


def test_txt_without_timestamps_explains_the_limit(tmp_path):
    result = parse_chat_file(write(tmp_path, "n.txt", "alice: hi\nbob: yo\n"))
    assert result.messages == [] and result.skip_reasons["missing timestamp"] == 2
    assert any("none was invented" in w for w in result.warnings)


def test_duplicates_removed_and_order_restored(tmp_path):
    lines = [record(message_id="b", timestamp="2026-11-14T22:35:09+00:00"), record(), record()]
    result = parse_chat_file(write(tmp_path, "d.jsonl", "\n".join(map(json.dumps, lines))))
    assert [m.message_id for m in result.messages] == ["m1", "b"] and result.duplicates == 1


@pytest.mark.parametrize("name,content", [("x.csv", "a,b"), ("x.json", '{"nothing": 1}'), ("x.json", "[1,")])
def test_unusable_files_raise(tmp_path, name, content):
    with pytest.raises(ImportFailure):
        parse_chat_file(write(tmp_path, name, content))
