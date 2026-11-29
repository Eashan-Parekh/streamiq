"""Detection settings. Every number the detector relies on is configurable here."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScoringWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    velocity: float = Field(0.35, ge=0, le=1, description="Chat rate relative to baseline")
    participation: float = Field(0.25, ge=0, le=1, description="Unique chatters relative to baseline")
    emotes: float = Field(0.15, ge=0, le=1, description="Emote activity relative to baseline")
    reactions: float = Field(0.15, ge=0, le=1, description="Shared reactions and repeated phrases")
    persistence: float = Field(0.10, ge=0, le=1, description="How long the spike lasts")

    @model_validator(mode="after")
    def need_a_live_signal(self) -> "ScoringWeights":
        if self.velocity + self.participation + self.emotes + self.reactions <= 0:
            raise ValueError("At least one of velocity, participation, emotes or reactions needs a weight above zero.")
        return self


class DetectionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sensitivity: float = Field(0.5, ge=0, le=1)
    window_seconds: int = Field(10, ge=3, le=120)
    step_seconds: int = Field(1, ge=1, le=30)
    baseline_seconds: int = Field(300, ge=60, le=3600)
    min_history_seconds: int = Field(60, ge=20, le=1800)
    recent_seconds: int = Field(60, ge=0, le=600, description="Short baseline that absorbs gradual growth; 0 disables it")
    context_before_seconds: int = Field(30, ge=0, le=600)
    context_after_seconds: int = Field(30, ge=0, le=600)
    merge_gap_seconds: int = Field(30, ge=0, le=600)
    max_messages_per_user: int = Field(3, ge=1, le=100, description="Per window, extra messages from one person are not counted as activity")
    min_messages: int = Field(8, ge=1, le=10000)
    min_unique_users: int = Field(5, ge=1, le=10000)
    min_signals: int = Field(2, ge=1, le=4)
    persistence_full_seconds: int = Field(30, ge=5, le=600)
    gap_reset_seconds: int = Field(120, ge=30, le=3600, description="Silence longer than this is treated as a capture gap")
    max_excerpts: int = Field(15, ge=1, le=100)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)

    @model_validator(mode="after")
    def check_relationships(self) -> "DetectionSettings":
        if self.step_seconds > self.window_seconds:
            raise ValueError("Step must not exceed the window duration.")
        if self.min_history_seconds > self.baseline_seconds:
            raise ValueError("Minimum history must not exceed the baseline duration.")
        if self.baseline_seconds < self.window_seconds * 3:
            raise ValueError("Baseline must be at least three windows long.")
        if self.gap_reset_seconds <= self.window_seconds:
            raise ValueError("Capture-gap threshold must be longer than the window.")
        return self

    @property
    def threshold(self) -> float:
        """Score a window needs to open a candidate: sensitivity 0 -> 70, 0.5 -> 45, 1 -> 20."""
        return 70.0 - 50.0 * self.sensitivity
