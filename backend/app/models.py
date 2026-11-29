from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, validates


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class JobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class FeedbackType(str, enum.Enum):
    good = "good"
    bad = "bad"
    too_short = "too_short"
    too_long = "too_long"
    missed_opportunity = "missed_opportunity"


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    media_assets: Mapped[list[MediaAsset]] = relationship(back_populates="project", cascade="all, delete-orphan")
    candidates: Mapped[list[HighlightCandidate]] = relationship(back_populates="project", cascade="all, delete-orphan")
    feedback: Mapped[list[UserFeedback]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ContentProfile(Base):
    __tablename__ = "content_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    scoring_overrides: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(100), default="initial", nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    candidates: Mapped[list[HighlightCandidate]] = relationship(back_populates="content_profile")
    feedback: Mapped[list[UserFeedback]] = relationship(back_populates="content_profile")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("provider", "model_name", "version", name="uq_model_version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(100), nullable=False)
    quantization: Mapped[str | None] = mapped_column(String(100))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    candidates: Mapped[list[HighlightCandidate]] = relationship(back_populates="model_version")


class ScoringVersion(Base):
    __tablename__ = "scoring_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    weights: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    candidates: Mapped[list[HighlightCandidate]] = relationship(back_populates="scoring_version")


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    mime_type: Mapped[str | None] = mapped_column(String(255))
    file_size_bytes: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    media_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="media_assets")
    jobs: Mapped[list[ProcessingJob]] = relationship(back_populates="media_asset", cascade="all, delete-orphan")
    candidates: Mapped[list[HighlightCandidate]] = relationship(back_populates="media_asset", cascade="all, delete-orphan")
    feedback: Mapped[list[UserFeedback]] = relationship(back_populates="media_asset")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint("progress_percent >= 0 AND progress_percent <= 100", name="ck_processing_jobs_progress_range"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    media_asset_id: Mapped[str] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=JobStatus.pending.value, nullable=False, index=True)
    progress_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    media_asset: Mapped[MediaAsset] = relationship(back_populates="jobs")

    @validates("status")
    def validate_status(self, _key: str, value: str | JobStatus) -> str:
        return JobStatus(value).value


class HighlightCandidate(Base):
    __tablename__ = "highlight_candidates"
    __table_args__ = (
        CheckConstraint("core_start_seconds >= 0", name="ck_candidates_core_start_nonnegative"),
        CheckConstraint("core_end_seconds > core_start_seconds", name="ck_candidates_core_range"),
        CheckConstraint("context_start_seconds >= 0", name="ck_candidates_context_start_nonnegative"),
        CheckConstraint("context_end_seconds >= 0", name="ck_candidates_context_end_nonnegative"),
        CheckConstraint("context_start_seconds <= core_start_seconds", name="ck_candidates_context_contains_core_start"),
        CheckConstraint("context_end_seconds >= core_end_seconds", name="ck_candidates_context_contains_core_end"),
        CheckConstraint("context_end_seconds >= context_start_seconds", name="ck_candidates_context_range"),
        CheckConstraint("minimum_start_seconds IS NULL OR minimum_start_seconds >= 0", name="ck_candidates_minimum_start_nonnegative"),
        CheckConstraint("maximum_end_seconds IS NULL OR maximum_end_seconds >= 0", name="ck_candidates_maximum_end_nonnegative"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_asset_id: Mapped[str] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    content_profile_id: Mapped[str | None] = mapped_column(ForeignKey("content_profiles.id", ondelete="SET NULL"), index=True)
    model_version_id: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"), index=True)
    scoring_version_id: Mapped[str | None] = mapped_column(ForeignKey("scoring_versions.id", ondelete="SET NULL"), index=True)
    core_start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    core_end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    context_start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    context_end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    minimum_start_seconds: Mapped[float | None] = mapped_column(Float)
    maximum_end_seconds: Mapped[float | None] = mapped_column(Float)
    engagement_score: Mapped[float | None] = mapped_column(Float, index=True)
    rank: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(50), default="proposed", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="candidates")
    media_asset: Mapped[MediaAsset] = relationship(back_populates="candidates")
    content_profile: Mapped[ContentProfile | None] = relationship(back_populates="candidates")
    model_version: Mapped[ModelVersion | None] = relationship(back_populates="candidates")
    scoring_version: Mapped[ScoringVersion | None] = relationship(back_populates="candidates")
    evidence: Mapped[CandidateEvidence | None] = relationship(back_populates="candidate", cascade="all, delete-orphan", uselist=False)
    feedback: Mapped[list[UserFeedback]] = relationship(back_populates="candidate", cascade="all, delete-orphan")


class CandidateEvidence(Base):
    __tablename__ = "candidate_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("highlight_candidates.id", ondelete="CASCADE"), unique=True, nullable=False)
    transcript_excerpt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    transcript_segment_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    contextual_indicators: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    audio_signals: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    scene_events: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    component_scores: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    llm_rationale: Mapped[str | None] = mapped_column(Text)
    llm_result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    deduplication_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    candidate: Mapped[HighlightCandidate] = relationship(back_populates="evidence")


class UserFeedback(Base):
    __tablename__ = "user_feedback"
    __table_args__ = (
        CheckConstraint(
            "(suggested_start_seconds IS NULL AND suggested_end_seconds IS NULL) OR "
            "(suggested_start_seconds IS NOT NULL AND suggested_end_seconds IS NOT NULL AND "
            "suggested_start_seconds >= 0 AND suggested_end_seconds > suggested_start_seconds)",
            name="ck_feedback_suggested_range",
        ),
        CheckConstraint(
            "feedback_type != 'missed_opportunity' OR media_asset_id IS NOT NULL",
            name="ck_feedback_missed_opportunity_has_media",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_asset_id: Mapped[str | None] = mapped_column(ForeignKey("media_assets.id", ondelete="RESTRICT"), index=True)
    candidate_id: Mapped[str | None] = mapped_column(ForeignKey("highlight_candidates.id", ondelete="SET NULL"), index=True)
    content_profile_id: Mapped[str | None] = mapped_column(ForeignKey("content_profiles.id", ondelete="SET NULL"), index=True)
    feedback_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    suggested_start_seconds: Mapped[float | None] = mapped_column(Float)
    suggested_end_seconds: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    score_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="feedback")
    media_asset: Mapped[MediaAsset | None] = relationship(back_populates="feedback")
    candidate: Mapped[HighlightCandidate | None] = relationship(back_populates="feedback")
    content_profile: Mapped[ContentProfile | None] = relationship(back_populates="feedback")

    @validates("feedback_type")
    def validate_feedback_type(self, _key: str, value: str | FeedbackType) -> str:
        return FeedbackType(value).value


@event.listens_for(Session, "before_flush")
def validate_feedback_source_project(session: Session, _flush_context: object, _instances: object) -> None:
    """Validate rules that require values from more than one column or table."""
    for feedback in session.new.union(session.dirty):
        if not isinstance(feedback, UserFeedback):
            continue
        if (
            feedback.feedback_type == FeedbackType.missed_opportunity.value
            and feedback.media_asset_id is None
            and feedback.media_asset is None
        ):
            raise ValueError("Missed-opportunity feedback requires a media asset.")
        media_asset = feedback.media_asset
        if media_asset is None and feedback.media_asset_id is not None:
            media_asset = session.get(MediaAsset, feedback.media_asset_id)
        if media_asset is None:
            continue  # The database foreign key provides the authoritative missing-record error.
        feedback_project_id = feedback.project.id if feedback.project is not None else feedback.project_id
        if media_asset.project_id != feedback_project_id:
            raise ValueError("Feedback media asset must belong to the same project as the feedback.")


# ---------------------------------------------------------------- chat analysis


class ChatSession(Base):
    """One live capture or one imported chat log."""

    __tablename__ = "chat_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # "live" | "import"
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # capturing | completed | interrupted
    channel: Mapped[str | None] = mapped_column(String(100), index=True)
    source_name: Mapped[str | None] = mapped_column(String(512))
    timing: Mapped[str] = mapped_column(String(10), default="absolute", nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_ts: Mapped[float | None] = mapped_column(Float)
    last_ts: Mapped[float | None] = mapped_column(Float)
    jsonl_path: Mapped[str | None] = mapped_column(String(1024))
    txt_path: Mapped[str | None] = mapped_column(String(1024))
    content_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    import_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatMessageRecord(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "message_id", name="uq_chat_message_id"),
        Index("ix_chat_messages_session_ts", "session_id", "ts"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(100))
    ts: Mapped[float] = mapped_column(Float, nullable=False)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str | None] = mapped_column(String(100))
    badges: Mapped[str | None] = mapped_column(Text)
    emotes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ChatAnalysis(Base):
    __tablename__ = "chat_analyses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False)  # "live" | "offline"
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    timeline: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ChatCandidate(Base):
    """A chat-derived clip candidate. Separate from media-based HighlightCandidate."""

    __tablename__ = "chat_candidates"
    __table_args__ = (CheckConstraint("score >= 0 AND score <= 100", name="ck_chat_candidates_score"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("chat_analyses.id", ondelete="CASCADE"), nullable=False, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    peak_ts: Mapped[float] = mapped_column(Float, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
