"""Deterministic synthetic chat for tests. This is generated data, not a real stream.

Regenerate sample files with:  python -m tests.synthetic  (from backend/)
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from app.chat.schemas import ChatMessage, format_ts

T0 = 1_800_000_000.0
WORDS = "the a game chat nice stream why play that was good bro i think he should go left map rank today music".split()


def background(duration: float, rate: float | callable, users: int = 300, seed: int = 1, start: float = T0) -> list[ChatMessage]:
    """Poisson chat at `rate` messages/second (a number, or a function of elapsed seconds)."""
    rng = random.Random(seed)
    rate_at = rate if callable(rate) else lambda _t: rate
    out, t = [], 0.0
    while True:
        current = max(rate_at(t), 1e-6)
        t += rng.expovariate(current)
        if t >= duration:
            return out
        text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(2, 7)))
        if rng.random() < 0.08:
            text += " Kappa"
        elif rng.random() < 0.06:
            text = "lol"
        out.append(ChatMessage(ts=start + t, username=f"user{rng.randrange(users)}", text=text, channel="synthetic"))


def burst(at: float, seconds: float = 10, count: int = 120, seed: int = 2, start: float = T0) -> list[ChatMessage]:
    """A shared audience reaction: many different people, emotes and repeated phrases."""
    rng = random.Random(seed)
    lines = ["OMEGALUL", "KEKW KEKW", "NO WAY", "LMAOOO", "clip it", "OMG", "PogChamp", "WWWW", "what just happened ???"]
    return [
        ChatMessage(ts=start + at + rng.random() * seconds, username=f"hype{rng.randrange(400)}", text=rng.choice(lines), channel="synthetic")
        for _ in range(count)
    ]


def merge(*groups: list[ChatMessage]) -> list[ChatMessage]:
    return sorted((m for group in groups for m in group), key=lambda m: m.ts)


def scenarios() -> dict[str, list[ChatMessage]]:
    return {
        "normal": background(900, 4.0),
        "sudden_spike": merge(background(900, 3.0), burst(500)),
        "consecutive_spikes": merge(background(900, 3.0), burst(400, seed=3), burst(414, seed=4), burst(428, seed=5)),
        "separate_spikes": merge(background(900, 3.0), burst(300, seed=6), burst(600, seed=7)),
        "quiet": background(1200, 0.05, users=8),
        "gradual_increase": background(1200, lambda t: 1.0 + 7.0 * t / 1200),
        "random_noise": background(1200, lambda t: random.Random(int(t // 7)).uniform(1.0, 5.0)),
    }


def to_jsonl(messages: list[ChatMessage]) -> str:
    return "".join(
        json.dumps({"timestamp": format_ts(m.ts), "username": m.username, "message": m.text, "channel": m.channel}) + "\n"
        for m in messages
    )


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / "data" / "synthetic"
    target.mkdir(parents=True, exist_ok=True)
    for name, messages in scenarios().items():
        (target / f"{name}.jsonl").write_text(to_jsonl(messages), encoding="utf-8")
        print(f"{name}: {len(messages)} messages")
