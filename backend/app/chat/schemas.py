"""The normalized chat message shared by file import, live capture and analysis."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(slots=True)
class ChatMessage:
    # Unix epoch seconds when timing is "absolute"; seconds from stream start when "relative".
    ts: float
    username: str
    text: str
    channel: str | None = None
    user_id: str | None = None
    message_id: str | None = None
    badges: str | None = None
    # Emote names reported by the platform (empty when the source has no emote data).
    emotes: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def format_ts(ts: float, timing: str = "absolute") -> str:
    """ISO-8601 UTC for absolute timing, H:MM:SS offset for relative timing."""
    if timing == "relative":
        total = int(ts)
        return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()
