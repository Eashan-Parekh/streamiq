from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.analysis.config import DetectionSettings, ScoringWeights
from app.analysis.detector import Detector
from app.analysis.offline import analyze_messages, split_segments
from app.chat.schemas import ChatMessage
from tests.synthetic import T0, background, burst, merge, scenarios

SCENARIOS = scenarios()


def run(name, **settings):
    return analyze_messages(SCENARIOS[name], DetectionSettings(**settings), "synthetic")


def msg(t, user, text="hello there"):
    return ChatMessage(ts=T0 + t, username=user, text=text)


def test_rolling_window_statistics():
    detector = Detector(DetectionSettings(window_seconds=10))
    for t, user, text in [(1, "a", "KEKW"), (2, "b", "KEKW"), (3, "c", "KEKW"), (4, "a", "plain words"), (15, "d", "later")]:
        detector.add(msg(t, user, text))
    window = detector.evaluate(int(T0) + 10)[0].window
    assert (window.messages, window.unique_users, window.emote_messages) == (4, 3, 3)
    assert window.rate == 0.4 and window.unique_ratio == 0.75
    assert (window.top_emote, window.top_emote_users, window.top_phrase, window.top_phrase_users) == ("KEKW", 3, "KEKW", 3)
    later = detector.evaluate(int(T0) + 20)[0].window
    assert later.messages == 1 and later.velocity_change == pytest.approx(-0.3)


def test_baseline_is_causal_robust_and_needs_history():
    detector = Detector(DetectionSettings(min_history_seconds=60, recent_seconds=0))
    for t in range(200):
        detector.add(msg(t, f"u{t % 50}"))
        detector.add(msg(t + 0.5, f"v{t % 50}"))
        result = detector.tick(T0 + t + 1)
        if t < 69:
            assert result.evaluation.baseline is None and result.evaluation.score == 0
    baseline = result.evaluation.baseline
    assert baseline["messages_median"] == 20 and baseline["messages_mad"] == 0
    assert baseline["messages_scale"] >= 1  # floor prevents divide-by-zero on flat chat
    for i in range(100):
        detector.add(msg(200 + i / 100, f"x{i}"))
    spike = detector.evaluate(int(T0) + 201)[0]
    assert spike.baseline["messages_median"] == 20 and spike.components["velocity"] == 1


@pytest.mark.parametrize("name", ["normal", "quiet", "gradual_increase", "random_noise"])
def test_no_false_positives_on_ordinary_variation(name):
    assert run(name)["candidates"] == []


def test_sudden_spike_is_found_once_with_explanation():
    candidates = run("sudden_spike")["candidates"]
    assert len(candidates) == 1
    c = candidates[0]
    assert 500 <= c["peak"] - T0 <= 512
    assert c["start"] == pytest.approx(c["peak"] - 30) and c["end"] == pytest.approx(c["peak"] + 30)
    assert 60 <= c["score"] <= 100 and len(c["reasons"]) >= 3 and c["excerpts"]
    assert c["message_count"] >= 100 and c["unique_chatters"] > 50
    assert all(0 <= v <= 100 for v in c["component_scores"].values())


def test_consecutive_spikes_merge_and_separate_spikes_do_not():
    merged = run("consecutive_spikes")["candidates"]
    assert len(merged) == 1 and merged[0]["event_end"] - merged[0]["event_start"] >= 30
    apart = run("separate_spikes")["candidates"]
    assert sorted(round(c["peak"] - T0, -2) for c in apart) == [300, 600]
    assert apart == sorted(apart, key=lambda c: -c["score"])


def test_merge_interval_controls_duplicate_suppression():
    messages = merge(background(600, 3.0), burst(250, seed=8), burst(290, seed=9))
    assert len(analyze_messages(messages, DetectionSettings(merge_gap_seconds=60))["candidates"]) == 1
    assert len(analyze_messages(messages, DetectionSettings(merge_gap_seconds=5))["candidates"]) == 2


def test_one_spammer_is_not_a_moment():
    spam = [ChatMessage(ts=T0 + 400 + i * 0.05, username="spammer", text="LUL LUL") for i in range(200)]
    assert analyze_messages(merge(background(600, 2.0), spam))["candidates"] == []


def test_quiet_chat_small_burst_is_ignored():
    messages = merge(background(600, 0.05, users=8), [msg(400 + i, f"q{i}") for i in range(4)])
    assert analyze_messages(messages)["candidates"] == []


def test_short_log_reports_insufficient_history():
    result = analyze_messages(background(50, 3.0))
    assert result["candidates"] == [] and result["summary"]["scored_seconds"] == 0
    assert any("Not enough continuous history" in w for w in result["summary"]["warnings"])


def test_empty_log():
    assert analyze_messages([])["candidates"] == []


def test_capture_gap_resets_the_baseline():
    messages = merge(background(30, 1.0), background(300, 3.0, start=T0 + 1000))
    assert len(split_segments(messages, 120)) == 2
    result = analyze_messages(messages)
    # Resuming after a gap must not look like a spike.
    assert result["candidates"] == [] and len(result["summary"]["segments"]) == 2


def test_weights_and_sensitivity_are_honored():
    default = run("sudden_spike")["candidates"][0]
    only = run("sudden_spike", weights=ScoringWeights(velocity=1, participation=0, emotes=0, reactions=0, persistence=0))
    assert only["candidates"][0]["score"] == default["component_scores"]["velocity"]
    assert DetectionSettings(sensitivity=0).threshold == 70 and DetectionSettings(sensitivity=1).threshold == 20


@pytest.mark.parametrize("bad", [
    {"step_seconds": 20, "window_seconds": 10}, {"baseline_seconds": 60, "window_seconds": 30},
    {"min_history_seconds": 600, "baseline_seconds": 300}, {"sensitivity": 2},
    {"weights": {"velocity": 0, "participation": 0, "emotes": 0, "reactions": 0, "persistence": 1}},
])
def test_invalid_settings_are_rejected(bad):
    with pytest.raises(ValidationError):
        DetectionSettings(**bad)


def test_streaming_matches_offline_and_memory_stays_bounded():
    messages = SCENARIOS["separate_spikes"]
    detector, found, index = Detector(DetectionSettings(), "synthetic"), [], 0
    for tick in range(int(messages[0].ts) + 1, int(messages[-1].ts) + 2):
        while index < len(messages) and messages[index].ts < tick:
            detector.add(messages[index])
            index += 1
        found += detector.tick(tick).closed
        assert len(detector._history) <= 311 and len(detector._buckets) <= 200
    found += detector.flush()
    offline = analyze_messages(messages, channel="synthetic")["candidates"]
    assert sorted((c.peak, c.score) for c in found) == sorted((c["peak"], c["score"]) for c in offline)
