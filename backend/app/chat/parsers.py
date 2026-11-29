"""Parse chat logs (.jsonl, .json, .txt) into normalized messages.

Nothing is invented: a record without a usable timestamp is skipped and reported.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from app.chat.schemas import ChatMessage

MAX_ISSUE_EXAMPLES = 50
MAX_JSON_BYTES = 100 * 1024 * 1024
# Plausible range for epoch timestamps (2005-01-01 .. 2100-01-01).
_EPOCH_MIN, _EPOCH_MAX = 1_104_537_600.0, 4_102_444_800.0

_TXT_LINE = re.compile(r"^\s*\[(?P<ts>[^\]]+)\]\s*<?(?P<user>[^:<>]{1,80}?)>?\s*:\s?(?P<text>.*)$")
_TXT_NO_TS = re.compile(r"^\s*<?(?P<user>[^\s:<>\[\]]{1,40})>?\s*:\s?(?P<text>.+)$")
_CLOCK = re.compile(r"^(?:(\d+):)?([0-5]?\d):([0-5]\d)(\.\d+)?$")


class ImportFailure(ValueError):
    """The file as a whole cannot be imported."""


@dataclass
class ImportResult:
    messages: list[ChatMessage] = field(default_factory=list)
    timing: str = "none"  # "absolute" | "relative" | "none"
    total_records: int = 0
    skipped: int = 0
    duplicates: int = 0
    skip_reasons: Counter = field(default_factory=Counter)
    issues: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def skip(self, line: int, reason: str, sample: str = "") -> None:
        self.skipped += 1
        self.skip_reasons[reason] += 1
        if len(self.issues) < MAX_ISSUE_EXAMPLES:
            self.issues.append({"record": line, "reason": reason, "sample": sample[:160]})

    def report(self) -> dict[str, Any]:
        return {
            "total_records": self.total_records,
            "imported": len(self.messages),
            "skipped": self.skipped,
            "duplicates": self.duplicates,
            "skip_reasons": dict(self.skip_reasons),
            "issues": self.issues,
            "warnings": self.warnings,
            "timing": self.timing,
        }


def parse_timestamp(value: Any) -> tuple[float, str, bool] | None:
    """Return (seconds, "absolute"|"relative", assumed_utc), or None if unusable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        clock = _CLOCK.match(text)
        if clock:
            hours, minutes, seconds, fraction = clock.groups()
            total = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)
            return total + float(fraction or 0), "relative", False
        try:
            number = float(text)
        except ValueError:
            iso = text.replace(" UTC", "+00:00")
            if iso.endswith(("Z", "z")):
                iso = iso[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(iso)
            except ValueError:
                return None
            assumed = parsed.tzinfo is None
            if assumed:
                parsed = parsed.replace(tzinfo=timezone.utc)
            seconds = parsed.timestamp()
            return (seconds, "absolute", assumed) if _EPOCH_MIN <= seconds <= _EPOCH_MAX else None
        value = number
    if isinstance(value, (int, float)):
        number = float(value)
        if number != number or number < 0:
            return None
        # Epoch seconds, milliseconds, microseconds, nanoseconds.
        for divisor in (1, 1e3, 1e6, 1e9):
            if _EPOCH_MIN <= number / divisor <= _EPOCH_MAX:
                return number / divisor, "absolute", False
        # Small numbers are offsets from the start of the stream.
        return (number, "relative", False) if number < 7 * 86400 else None
    return None


def _first(record: dict, *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return value
    return None


def _emote_names(record: dict, text: str) -> list[str]:
    raw = record.get("emotes")
    if isinstance(raw, list):
        names = [item if isinstance(item, str) else _first(item, "name", "text") if isinstance(item, dict) else None for item in raw]
        return [str(name) for name in names if name]
    message = record.get("message")
    if isinstance(message, dict) and isinstance(message.get("fragments"), list):
        return [
            str(fragment.get("text"))
            for fragment in message["fragments"]
            if isinstance(fragment, dict) and (fragment.get("type") == "emote" or fragment.get("emoticon")) and fragment.get("text")
        ]
    return []


def normalize_record(record: Any) -> tuple[ChatMessage, str, bool] | str:
    """Normalize one decoded JSON record. Returns a skip reason string on failure."""
    if not isinstance(record, dict):
        return "record is not a JSON object"

    message = record.get("message")
    text = message if isinstance(message, str) else None
    if isinstance(message, dict):  # EventSub and VOD chat downloader shapes
        text = _first(message, "text", "body")
    if text is None:
        text = _first(record, "text", "body", "msg", "content")
    if not isinstance(text, str) or not text.strip():
        return "missing message text"

    commenter = record.get("commenter") if isinstance(record.get("commenter"), dict) else {}
    author = record.get("author") if isinstance(record.get("author"), dict) else {}
    user = record.get("user") if isinstance(record.get("user"), dict) else {}
    username = (
        _first(record, "username", "chatter_user_name", "display_name", "chatter", "chatter_user_login", "login", "nick")
        or _first(commenter, "display_name", "name")
        or _first(author, "name", "display_name")
        or _first(user, "display_name", "login", "name")
        or next((record[k] for k in ("user", "author") if isinstance(record.get(k), str) and record[k]), None)
    )
    if not username:
        return "missing username"

    raw_ts = _first(record, "timestamp", "ts", "time", "created_at", "sent_at", "tmi-sent-ts", "tmi_sent_ts", "datetime")
    # A VOD offset is the better clock for downloaded VOD chat.
    if record.get("content_offset_seconds") is not None:
        parsed = parse_timestamp(record["content_offset_seconds"])
        if parsed:
            parsed = (parsed[0], "relative", False)
    else:
        if raw_ts is None:
            raw_ts = _first(record, "offset", "offset_seconds", "time_in_seconds")
        parsed = parse_timestamp(raw_ts)
    if parsed is None:
        return "missing timestamp" if raw_ts is None else "invalid timestamp"
    ts, timing, assumed_utc = parsed

    channel = _first(record, "channel", "broadcaster_user_login", "broadcaster_user_name", "channel_name")
    badges = record.get("badges")
    if badges is not None and not isinstance(badges, str):
        badges = json.dumps(badges, ensure_ascii=False)
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    user_id = _first(record, "user_id", "chatter_user_id") or commenter.get("_id")
    message_id = _first(record, "message_id", "id", "_id")
    return (
        ChatMessage(
            ts=ts,
            username=str(username).strip(),
            text=text.strip(),
            channel=str(channel).lstrip("#").lower() if channel else None,
            user_id=str(user_id) if user_id else None,
            message_id=str(message_id) if message_id else None,
            badges=badges,
            emotes=_emote_names(record, text),
            metadata=metadata,
        ),
        timing,
        assumed_utc,
    )


def _iter_jsonl(lines: Iterable[str], result: ImportResult):
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        result.total_records += 1
        try:
            yield number, json.loads(line), line
        except (json.JSONDecodeError, RecursionError):
            result.skip(number, "malformed JSON", line.strip())


def _iter_txt(lines: Iterable[str], result: ImportResult):
    untimed = 0
    for number, line in enumerate(lines, 1):
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        result.total_records += 1
        match = _TXT_LINE.match(line)
        if match:
            yield number, {"timestamp": match["ts"], "username": match["user"].strip(), "message": match["text"]}, line
        elif _TXT_NO_TS.match(line):
            untimed += 1
            result.skip(number, "missing timestamp", line)
        else:
            result.skip(number, "unrecognized line format", line)
    if untimed:
        result.warnings.append(f"{untimed} lines look like chat messages but have no timestamp, so they cannot be placed in time.")


def _iter_json(path: Path, result: ImportResult):
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ImportFailure("JSON files are limited to 100 MB. Convert large logs to JSONL (one object per line).")
    content = path.read_text(encoding="utf-8-sig", errors="replace")
    if not content.strip():
        return
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, RecursionError) as error:
        # A .json file that is really JSON Lines is common.
        if content.lstrip().startswith("{") and "\n" in content.strip():
            result.warnings.append("File is not a single JSON document; read as JSON Lines.")
            yield from _iter_jsonl(content.split("\n"), result)
            return
        raise ImportFailure(f"Invalid JSON: {error}") from error
    channel = None
    if isinstance(data, dict):
        streamer = data.get("streamer")
        channel = data.get("channel") or (streamer.get("name") if isinstance(streamer, dict) else None)
        for key in ("messages", "comments", "chat", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            if any(key in data for key in ("message", "text", "body")):
                data = [data]
            else:
                raise ImportFailure("No message list found. Expected an array, or an object with 'messages' or 'comments'.")
    if not isinstance(data, list):
        raise ImportFailure("Expected a JSON array of messages.")
    for number, record in enumerate(data, 1):
        result.total_records += 1
        if channel and isinstance(record, dict) and not record.get("channel"):
            record = {**record, "channel": channel}
        yield number, record, json.dumps(record, ensure_ascii=False)[:160]


def parse_chat_file(path: Path, filename: str | None = None, progress: Callable[[int], None] | None = None) -> ImportResult:
    suffix = Path(filename or path.name).suffix.lower()
    if suffix not in (".jsonl", ".ndjson", ".json", ".txt", ".log"):
        raise ImportFailure("Unsupported file type. Use .jsonl, .json or .txt.")
    result = ImportResult()
    timed: dict[str, list[ChatMessage]] = {"absolute": [], "relative": []}
    assumed_utc_count = 0
    with open(path, "rb") as probe:
        if b"\x00" in probe.read(4096):
            raise ImportFailure("This looks like a binary file, not a chat log.")

    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        if suffix == ".json":
            records = _iter_json(path, result)
        elif suffix in (".txt", ".log"):
            records = _iter_txt(handle, result)
        else:
            records = _iter_jsonl(handle, result)
        for index, (number, record, sample) in enumerate(records):
            normalized = normalize_record(record)
            if isinstance(normalized, str):
                result.skip(number, normalized, sample.strip())
                continue
            message, timing, assumed_utc = normalized
            assumed_utc_count += assumed_utc
            timed[timing].append(message)
            if progress and index % 5000 == 0:
                progress(index)

    # One file must use one clock. Keep the majority and report the rest.
    timing = max(timed, key=lambda key: len(timed[key]))
    messages = timed[timing]
    other = "relative" if timing == "absolute" else "absolute"
    for _ in timed[other]:
        result.skip(0, f"{other} timestamp in a file using {timing} timestamps")
    if not messages:
        if result.total_records:
            result.warnings.append(
                "No message had a usable timestamp or the required fields. Detection needs message timing; none was invented."
            )
        return result

    out_of_order = sum(b.ts < a.ts for a, b in zip(messages, messages[1:]))
    messages.sort(key=lambda m: m.ts)
    seen: set[Any] = set()
    unique: list[ChatMessage] = []
    for message in messages:
        key = message.message_id or (message.ts, message.username.lower(), message.text)
        # Second-resolution logs can legitimately repeat a line; only exact IDs or
        # sub-second timestamps are strong enough to call it a duplicate.
        if message.message_id or message.ts % 1:
            if key in seen:
                result.duplicates += 1
                continue
            seen.add(key)
        unique.append(message)

    result.messages = unique
    result.timing = timing
    if out_of_order:
        result.warnings.append(f"{out_of_order} messages were out of order and have been sorted by timestamp.")
    if result.duplicates:
        result.warnings.append(f"{result.duplicates} duplicate messages were removed.")
    if assumed_utc_count:
        result.warnings.append(f"{assumed_utc_count} timestamps had no timezone and were read as UTC.")
    if timing == "relative":
        result.warnings.append("Timestamps are offsets from the start of the stream, so results show elapsed time rather than dates.")
    return result
