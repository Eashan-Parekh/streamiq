"""Run the detector over a complete, time-sorted chat log."""
from __future__ import annotations

import math
from typing import Any, Callable, Sequence

from app.analysis.config import DetectionSettings
from app.analysis.detector import Candidate, Detector
from app.chat.schemas import ChatMessage, format_ts

TIMELINE_POINTS = 600


def split_segments(messages: Sequence[ChatMessage], gap_seconds: float) -> list[tuple[int, int]]:
    """Index ranges separated by silences longer than `gap_seconds`."""
    segments, first = [], 0
    for i in range(1, len(messages)):
        if messages[i].ts - messages[i - 1].ts > gap_seconds:
            segments.append((first, i))
            first = i
    if messages:
        segments.append((first, len(messages)))
    return segments


def analyze_messages(
    messages: Sequence[ChatMessage],
    settings: DetectionSettings | None = None,
    channel: str | None = None,
    timing: str = "absolute",
    progress: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    settings = settings or DetectionSettings()
    messages = sorted(messages, key=lambda m: m.ts)
    candidates: list[Candidate] = []
    timeline: list[dict[str, Any]] = []
    segments = split_segments(messages, settings.gap_reset_seconds)
    step = settings.step_seconds
    evaluated = scored = 0
    segment_info = []
    done = 0
    warnings: list[str] = []

    for first, stop in segments:
        # A fresh detector per segment: a baseline must never span a capture gap.
        detector = Detector(settings, channel, timing)
        start = math.floor(messages[first].ts)
        last = math.floor(messages[stop - 1].ts) + 1
        index = first
        segment_scored = 0
        for tick in range(start + step, last + step, step):
            while index < stop and messages[index].ts < tick:
                detector.add(messages[index])
                index += 1
            result = detector.tick(tick)
            candidates.extend(result.closed)
            evaluation = result.evaluation
            evaluated += 1
            segment_scored += evaluation.baseline is not None
            window = evaluation.window
            timeline.append({
                # Plotted at the middle of the window it describes.
                "ts": tick - settings.window_seconds / 2, "rate": window.rate, "unique": window.unique_users,
                "baseline": evaluation.baseline["messages"] / settings.window_seconds if evaluation.baseline else None,
                "score": round(evaluation.score, 1) if evaluation.baseline else None,
            })
            done_now = done + (index - first)
            if progress and evaluated % 500 == 0:
                progress(done_now / len(messages))
        candidates.extend(detector.flush())
        done += stop - first
        scored += segment_scored
        segment_info.append({
            "start": messages[first].ts, "end": messages[stop - 1].ts,
            "start_label": format_ts(messages[first].ts, timing), "end_label": format_ts(messages[stop - 1].ts, timing),
            "messages": stop - first, "scored_seconds": segment_scored * step,
        })

    if len(segments) > 1:
        warnings.append(
            f"Found {len(segments) - 1} gap(s) longer than {settings.gap_reset_seconds}s with no messages. "
            "Each part is analyzed separately with its own baseline."
        )
    needed = settings.min_history_seconds + settings.window_seconds
    if not messages:
        warnings.append("There are no timestamped messages to analyze.")
    elif not scored:
        warnings.append(
            f"Not enough continuous history to judge any moment: at least {needed}s of chat is needed before the first window can be scored."
        )
    else:
        warnings.append(f"The first {needed}s of each continuous part build the baseline and are not scored.")

    candidates.sort(key=lambda c: (-c.score, c.peak))
    span = messages[-1].ts - messages[0].ts if messages else 0.0
    return {
        "candidates": [c.to_dict(timing) for c in candidates],
        "timeline": downsample(timeline, TIMELINE_POINTS),
        "summary": {
            "message_count": len(messages),
            "unique_chatters": len({m.username.casefold() for m in messages}),
            "span_seconds": round(span, 1),
            "scored_seconds": scored * step,
            "segments": segment_info,
            "candidate_count": len(candidates),
            "threshold": settings.threshold,
            "timing": timing,
            "warnings": warnings,
        },
    }


def downsample(points: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Reduce to `limit` points while keeping each group's peak values visible."""
    if len(points) <= limit:
        return points
    size = math.ceil(len(points) / limit)
    out = []
    for i in range(0, len(points), size):
        group = points[i : i + size]
        peak = max(group, key=lambda p: (p["score"] or 0, p["rate"]))
        out.append({**peak, "rate": max(p["rate"] for p in group)})
    return out
