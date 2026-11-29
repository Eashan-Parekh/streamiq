"""JSON and CSV candidate exports."""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from app.models import utc_now

COMPONENTS = ("velocity", "participation", "emotes", "reactions", "persistence")
CSV_COLUMNS = (
    ["candidate_id", "channel", "score", "start", "peak", "end", "event_start", "event_end", "duration_seconds",
     "message_count", "unique_chatters"]
    + [f"{name}_score" for name in COMPONENTS]
    + ["detection_reasons", "chat_excerpts"]
)


def to_json(analysis: dict[str, Any], candidates: list[dict[str, Any]]) -> str:
    return json.dumps(
        {
            "exported_at": utc_now().isoformat(),
            "score_note": "Scores estimate chat engagement relative to recent activity; they are not a measure of entertainment value.",
            "analysis": {k: analysis[k] for k in ("id", "channel", "source_name", "source", "timing", "settings", "summary", "created_at")},
            "candidates": candidates,
        },
        ensure_ascii=False,
        indent=2,
    )


def _safe(value: Any) -> Any:
    """Stop chat text from running as a spreadsheet formula."""
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def to_csv(candidates: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for c in candidates:
        row = {name: c.get(name) for name in CSV_COLUMNS[:3] + CSV_COLUMNS[8:11]}
        for name in ("start", "peak", "end", "event_start", "event_end"):
            row[name] = c.get(f"{name}_label")
        for name in COMPONENTS:
            row[f"{name}_score"] = c["component_scores"].get(name)
        row["detection_reasons"] = " | ".join(c["reasons"])
        row["chat_excerpts"] = " | ".join(f"{e['username']}: {e['text']}" for e in c["excerpts"])
        writer.writerow({k: _safe(v) for k, v in row.items()})
    return buffer.getvalue()
