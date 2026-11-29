"""Explainable rolling-window spike detector, shared by offline and live analysis.

Messages are grouped into one-second buckets. Every `step_seconds` the trailing
window is measured and compared with a *causal* baseline: windows that ended
before the current one began. Nothing here looks into the future, so replaying a
log gives the same detections that live capture would.

The score is an estimate of chat engagement relative to this channel's recent
behaviour. It does not measure how entertaining a moment is.
"""
from __future__ import annotations

import math
import uuid
from collections import Counter, deque
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Iterable

import numpy as np

from app.analysis.config import DetectionSettings
from app.analysis.signals import MessageSignals, extract, visible_text
from app.chat.schemas import ChatMessage, format_ts

INSTANT_SIGNALS = ("velocity", "participation", "emotes", "reactions")
SIGNAL_ACTIVE = 0.25  # component value that counts as "this signal fired"
EVENT_MESSAGE_CAP = 20000


@dataclass(slots=True)
class WindowStats:
    start: float
    end: float
    messages: int
    rate: float
    unique_users: int
    unique_ratio: float
    emote_messages: int
    top_emote: str | None
    top_emote_users: int
    top_phrase: str | None
    top_phrase_users: int
    reaction_messages: int
    reaction_counts: dict[str, int]
    velocity_change: float  # messages/s versus the preceding window
    # Counts with each person capped at `max_messages_per_user`; the spike signals
    # use these so one spammer cannot create a moment.
    counted_messages: int = 0
    counted_emote_messages: int = 0
    counted_reaction_messages: int = 0


@dataclass(slots=True)
class Evaluation:
    window: WindowStats
    baseline: dict[str, float] | None  # None while warming up
    components: dict[str, float]
    score: float  # instant score 0-100 (persistence excluded)
    triggered: bool


@dataclass
class _Event:
    id: str
    first_start: float
    last_end: float
    peak: Evaluation
    peak_ts: float
    excerpts: list[dict[str, Any]]
    elevated_seconds: float
    changed: bool = True


@dataclass
class Candidate:
    candidate_id: str
    channel: str | None
    start: float
    peak: float
    end: float
    event_start: float
    event_end: float
    score: float
    reasons: list[str]
    message_count: int
    unique_chatters: int
    excerpts: list[dict[str, Any]]
    component_scores: dict[str, float]
    metrics: dict[str, Any]
    final: bool = True

    def to_dict(self, timing: str = "absolute") -> dict[str, Any]:
        data = {name: getattr(self, name) for name in self.__dataclass_fields__}
        for name in ("start", "peak", "end", "event_start", "event_end"):
            data[f"{name}_label"] = format_ts(getattr(self, name), timing)
        data["duration_seconds"] = round(self.end - self.start, 1)
        data["timing"] = timing
        return data


@dataclass
class TickResult:
    evaluation: Evaluation
    opened: list[Candidate] = field(default_factory=list)
    updated: list[Candidate] = field(default_factory=list)
    closed: list[Candidate] = field(default_factory=list)


def _ramp(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _robust(values: np.ndarray) -> tuple[float, float, float, float]:
    """median, MAD, mean, standard deviation."""
    middle = float(np.median(values))
    return middle, float(np.median(np.abs(values - middle))), float(values.mean()), float(values.std())


class Detector:
    """Feed messages with `add`, advance time with `tick`, finish with `flush`."""

    def __init__(self, settings: DetectionSettings | None = None, channel: str | None = None, timing: str = "absolute"):
        self.settings = settings or DetectionSettings()
        self.channel = channel
        self.timing = timing
        self.reset()

    def reset(self) -> None:
        self._buckets: dict[int, list[MessageSignals]] = {}
        # (window end, messages, unique users, emote messages, reaction messages)
        self._history: deque[tuple[int, int, int, int, int]] = deque()
        self._event: _Event | None = None
        self._segment_start: int | None = None
        self._last_message_second: int | None = None
        self._clock: int | None = None
        self.late_dropped = 0
        self.gaps: list[tuple[float, float]] = []

    # ------------------------------------------------------------------ input

    def add(self, message: ChatMessage) -> None:
        second = math.floor(message.ts)
        # A window already evaluated far in the past cannot be revised.
        if self._clock is not None and second < self._clock - self.settings.window_seconds:
            self.late_dropped += 1
            return
        if self._segment_start is None:
            self._segment_start = second
        self._buckets.setdefault(second, []).append(extract(message, self.channel))
        if self._last_message_second is None or second > self._last_message_second:
            self._last_message_second = second

    def start_segment(self, at: float) -> list[Candidate]:
        """Forget the baseline (after a capture gap or reconnect) and close open events."""
        closed = self.flush()
        self._history.clear()
        self._buckets = {s: v for s, v in self._buckets.items() if s >= math.floor(at)}
        self._segment_start = math.floor(at)
        self._clock = None
        return closed

    # ------------------------------------------------------------- evaluation

    def _signals_between(self, start: int, end: int) -> list[MessageSignals]:
        """Messages in seconds [start, end)."""
        out: list[MessageSignals] = []
        for second in range(start, end):
            bucket = self._buckets.get(second)
            if bucket:
                out.extend(bucket)
        return out

    def _window(self, end: int) -> tuple[WindowStats, list[MessageSignals]]:
        width = self.settings.window_seconds
        items = self._signals_between(end - width, end)
        users = {item.user for item in items}
        emote_users: dict[str, set[str]] = {}
        phrase_users: dict[str, set[str]] = {}
        reactions: Counter[str] = Counter()
        emote_messages = 0
        per_user: Counter[str] = Counter()
        counted: list[MessageSignals] = []
        for item in items:
            per_user[item.user] += 1
            if per_user[item.user] <= self.settings.max_messages_per_user:
                counted.append(item)
            emote_messages += bool(item.emotes)
            for emote in set(item.emotes):
                emote_users.setdefault(emote, set()).add(item.user)
            if item.phrase:
                phrase_users.setdefault(item.phrase, set()).add(item.user)
            reactions.update(item.reactions)
        # A reaction is a recognized pattern, or a phrase at least three people repeat.
        shared = {phrase for phrase, who in phrase_users.items() if len(who) >= 3}

        def reacting(item: MessageSignals) -> bool:
            return bool(item.reactions) or item.phrase in shared

        reaction_candidates = sum(map(reacting, items))
        emote_name, emote_who = max(emote_users.items(), key=lambda kv: len(kv[1]), default=(None, set()))
        phrase, phrase_who = max(
            ((p, w) for p, w in phrase_users.items() if len(w) >= 2), key=lambda kv: len(kv[1]), default=(None, set())
        )
        if phrase is not None:
            # Show the phrase the way chat most often typed it.
            typed = Counter(visible_text(item.message.text) for item in items if item.phrase == phrase)
            phrase = typed.most_common(1)[0][0][:80]
        previous = len(self._signals_between(end - 2 * width, end - width))
        count = len(items)
        return (
            WindowStats(
                start=end - width,
                end=end,
                messages=count,
                rate=count / width,
                unique_users=len(users),
                unique_ratio=len(users) / count if count else 0.0,
                emote_messages=emote_messages,
                top_emote=emote_name,
                top_emote_users=len(emote_who),
                top_phrase=phrase,
                top_phrase_users=len(phrase_who),
                reaction_messages=reaction_candidates,
                reaction_counts=dict(reactions),
                velocity_change=(count - previous) / width,
                counted_messages=len(counted),
                counted_emote_messages=sum(bool(item.emotes) for item in counted),
                counted_reaction_messages=sum(map(reacting, counted)),
            ),
            items,
        )

    def _baseline(self, end: int) -> dict[str, float] | None:
        s = self.settings
        window_start = end - s.window_seconds
        past = [row for row in self._history if row[0] <= window_start]
        # Require real history: enough seconds observed before this window.
        if self._segment_start is None or window_start - self._segment_start < s.min_history_seconds or len(past) < 3:
            return None
        table = np.array(past, dtype=float)
        recent = table[table[:, 0] > window_start - s.recent_seconds] if s.recent_seconds else table[:0]
        out: dict[str, float] = {"samples": float(len(past)), "history_seconds": float(window_start - self._segment_start)}
        for index, name in enumerate(("messages", "unique_users", "emote_messages", "reaction_messages"), 1):
            middle, mad, mean, std = _robust(table[:, index])
            # The recent median lifts the expectation when activity is steadily growing.
            expected = max(middle, float(np.median(recent[:, index]))) if len(recent) >= 3 else middle
            # Poisson-style floor stops quiet, very regular chat from producing huge z-scores.
            scale = max(1.4826 * mad, math.sqrt(expected + 1.0))
            out.update({name: expected, f"{name}_median": middle, f"{name}_mad": mad,
                        f"{name}_mean": mean, f"{name}_std": std, f"{name}_scale": scale})
        return out

    def _components(self, w: WindowStats, b: dict[str, float]) -> dict[str, float]:
        def spike(value: float, name: str, smoothing: float) -> float:
            z = (value - b[name]) / b[f"{name}_scale"]
            ratio = (value + smoothing) / (b[name] + smoothing)
            # Both must hold: statistically unusual AND a meaningful relative increase.
            return math.sqrt(_ramp(z, 1.5, 6.0) * _ramp(ratio, 1.25, 3.0))

        velocity = spike(w.counted_messages, "messages", 2.0)
        participation = spike(w.unique_users, "unique_users", 2.0)
        emotes = spike(w.counted_emote_messages, "emote_messages", 2.0)
        # Reactions: more of them than usual, and a large share of the window.
        share = w.counted_reaction_messages / w.counted_messages if w.counted_messages else 0.0
        baseline_share = b["reaction_messages"] / b["messages"] if b["messages"] else 0.0
        volume = spike(w.counted_reaction_messages, "reaction_messages", 2.0)
        concentration = _ramp(share - baseline_share, 0.05, 0.4) * _ramp(w.counted_reaction_messages, 2, 8)
        shared = _ramp(w.top_phrase_users, 2, max(6.0, 0.35 * w.unique_users))
        reactions = min(1.0, 0.5 * volume + 0.3 * concentration + 0.2 * shared)
        return {"velocity": velocity, "participation": participation, "emotes": emotes, "reactions": reactions}

    def _weighted(self, components: dict[str, float], names: Iterable[str]) -> float:
        weights = self.settings.weights.model_dump()
        total = sum(weights[n] for n in names)
        return 100.0 * sum(weights[n] * components[n] for n in names) / total if total else 0.0

    def evaluate(self, end: int) -> tuple[Evaluation, list[MessageSignals]]:
        s = self.settings
        window, items = self._window(end)
        baseline = self._baseline(end)
        if baseline is None:
            return Evaluation(window, None, {n: 0.0 for n in INSTANT_SIGNALS}, 0.0, False), items
        components = self._components(window, baseline)
        score = self._weighted(components, INSTANT_SIGNALS)
        enough = window.counted_messages >= s.min_messages and window.unique_users >= s.min_unique_users
        usable = [n for n in INSTANT_SIGNALS if getattr(s.weights, n) > 0]
        firing = sum(components[n] >= SIGNAL_ACTIVE for n in usable)
        # A window that is not above the usual volume cannot be a spike.
        above = window.counted_messages > baseline["messages"]
        triggered = enough and above and firing >= min(s.min_signals, len(usable)) and score >= s.threshold
        return Evaluation(window, baseline, components, score, triggered), items

    def tick(self, now: float) -> TickResult:
        """Evaluate the window ending at `now` (all messages before `now` should be added)."""
        s = self.settings
        end = math.floor(now)
        self._clock = end
        evaluation, items = self.evaluate(end)
        result = TickResult(evaluation)
        w = evaluation.window

        if evaluation.triggered:
            if self._event and w.start - self._event.last_end > s.merge_gap_seconds:
                result.closed.append(self._finish(self._event))
                self._event = None
            if self._event is None:
                self._event = _Event(
                    id=uuid.uuid4().hex[:12], first_start=w.start, last_end=w.end, peak=evaluation,
                    peak_ts=self._peak_time(items), excerpts=self._excerpts(items), elevated_seconds=0.0,
                )
                result.opened.append(self._build(self._event, final=False))
                self._event.changed = False
            else:
                event = self._event
                event.last_end = w.end
                # Scores saturate at 100, so ties go to the busier window.
                if (evaluation.score, w.counted_messages) > (event.peak.score, event.peak.window.counted_messages):
                    event.peak = evaluation
                    event.peak_ts = self._peak_time(items)
                    event.excerpts = self._excerpts(items)
                    event.changed = True

        if self._event and evaluation.baseline:
            event = self._event
            elevated = w.counted_messages >= max(s.min_messages, evaluation.baseline["messages_median"] * 1.4)
            if elevated and w.end - event.first_start <= max(s.persistence_full_seconds, event.last_end - event.first_start) + s.merge_gap_seconds:
                event.elevated_seconds += s.step_seconds
                event.changed = True
            # Close once no later window could still merge and the trailing context has passed.
            if not evaluation.triggered and w.start - event.last_end > s.merge_gap_seconds and end >= event.peak_ts + s.context_after_seconds:
                result.closed.append(self._finish(event))
                self._event = None
            elif event.changed and not result.opened:
                result.updated.append(self._build(event, final=False))
                event.changed = False

        self._history.append((w.end, w.counted_messages, w.unique_users, w.counted_emote_messages, w.counted_reaction_messages))
        horizon = end - s.baseline_seconds - s.window_seconds
        while self._history and self._history[0][0] <= horizon:
            self._history.popleft()
        self._prune(end)
        return result

    def flush(self) -> list[Candidate]:
        if self._event is None:
            return []
        candidate = self._finish(self._event)
        self._event = None
        return [candidate]

    def _prune(self, end: int) -> None:
        keep_from = end - 2 * self.settings.window_seconds - self.settings.step_seconds
        if self._event:
            keep_from = min(keep_from, math.floor(self._event.first_start))
        for second in [x for x in self._buckets if x < keep_from]:
            del self._buckets[second]

    # -------------------------------------------------------------- candidates

    @staticmethod
    def _peak_time(items: list[MessageSignals]) -> float:
        """Median message time: the middle of the burst inside the peak window."""
        return float(median(item.message.ts for item in items))

    def _excerpts(self, items: list[MessageSignals]) -> list[dict[str, Any]]:
        phrases = Counter(item.phrase for item in items if item.phrase)
        ranked = sorted(
            (i for i in range(len(items)) if visible_text(items[i].message.text)),
            key=lambda i: (-(2 * bool(items[i].reactions) + min(phrases[items[i].phrase], 3) + bool(items[i].emotes)), i),
        )
        chosen: list[int] = []
        shown: Counter[str] = Counter()
        for i in ranked:
            if shown[items[i].phrase] >= 3:
                continue
            shown[items[i].phrase] += 1
            chosen.append(i)
            if len(chosen) >= self.settings.max_excerpts:
                break
        return [
            {"ts": items[i].message.ts, "time": format_ts(items[i].message.ts, self.timing),
             "username": items[i].message.username, "text": items[i].message.text}
            for i in sorted(chosen)
        ]

    def _reasons(self, evaluation: Evaluation, elevated: float) -> list[str]:
        w, b, c = evaluation.window, evaluation.baseline or {}, evaluation.components
        width = self.settings.window_seconds

        def times(value: float, base: float) -> str:
            return f"{value / base:.1f}× baseline" if base >= 1 else "from a near-silent baseline"

        reasons: list[tuple[float, str]] = []
        if c["velocity"] >= SIGNAL_ACTIVE:
            capped = f", counting at most {self.settings.max_messages_per_user} messages per person" if w.counted_messages < w.messages else ""
            reasons.append((c["velocity"], f"Chat rate {w.counted_messages / width:.1f} msg/s, {times(w.counted_messages, b['messages'])} ({b['messages'] / width:.1f} msg/s){capped}"))
        if c["participation"] >= SIGNAL_ACTIVE:
            reasons.append((c["participation"], f"{w.unique_users} unique chatters in {width}s, {times(w.unique_users, b['unique_users'])} ({b['unique_users']:.0f})"))
        if c["emotes"] >= SIGNAL_ACTIVE:
            text = f"{w.counted_emote_messages} emote messages, {times(w.counted_emote_messages, b['emote_messages'])} ({b['emote_messages']:.0f})"
            if w.top_emote_users >= 3:
                text += f"; {w.top_emote} used by {w.top_emote_users} people"
            reasons.append((c["emotes"], text))
        if c["reactions"] >= SIGNAL_ACTIVE:
            mix = ", ".join(f"{count} {name}" for name, count in sorted(w.reaction_counts.items(), key=lambda kv: -kv[1])[:3])
            text = f"{w.reaction_messages} of {w.messages} messages are audience reactions" + (f" ({mix})" if mix else "")
            if w.top_phrase_users >= 3:
                text += f'; "{w.top_phrase}" repeated by {w.top_phrase_users} people'
            reasons.append((c["reactions"], text))
        out = [text for _, text in sorted(reasons, key=lambda r: -r[0])]
        if elevated >= max(10, width):
            out.append(f"Activity stayed elevated for about {elevated:.0f}s")
        return out

    def _build(self, event: _Event, final: bool) -> Candidate:
        s = self.settings
        peak = event.peak
        persistence = _ramp(event.elevated_seconds, 0, s.persistence_full_seconds)
        components = {**peak.components, "persistence": persistence}
        score = self._weighted(components, components.keys())
        members = self._signals_between(math.floor(event.first_start), math.ceil(event.last_end))[:EVENT_MESSAGE_CAP]
        w, b = peak.window, peak.baseline or {}
        segment_start = self._segment_start if self._segment_start is not None else event.first_start
        return Candidate(
            candidate_id=event.id,
            channel=self.channel,
            start=max(segment_start if self.timing == "absolute" else 0.0, event.peak_ts - s.context_before_seconds),
            peak=round(event.peak_ts, 3),
            end=event.peak_ts + s.context_after_seconds,
            event_start=event.first_start,
            event_end=event.last_end,
            score=round(score, 1),
            reasons=self._reasons(peak, event.elevated_seconds),
            message_count=len(members),
            unique_chatters=len({item.user for item in members}),
            excerpts=event.excerpts,
            component_scores={k: round(100 * v, 1) for k, v in components.items()},
            metrics={
                "window": {name: getattr(w, name) for name in w.__dataclass_fields__},
                "baseline": {k: round(v, 3) for k, v in b.items()},
                "elevated_seconds": event.elevated_seconds,
                "instant_score": round(peak.score, 1),
                "threshold": s.threshold,
            },
            final=final,
        )

    def _finish(self, event: _Event) -> Candidate:
        return self._build(event, final=True)
