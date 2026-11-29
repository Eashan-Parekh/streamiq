"""add chat sessions, messages, analyses, candidates and settings

Revision ID: 0003_chat_analysis
Revises: 0002_milestone_one_integrity
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_chat_analysis"
down_revision = "0002_milestone_one_integrity"
branch_labels = None
depends_on = None


def _id(**kwargs):
    return sa.Column("id", sa.String(36), primary_key=True, **kwargs)


def _created(name="created_at", nullable=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "chat_sessions",
        _id(),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(100)),
        sa.Column("source_name", sa.String(512)),
        sa.Column("timing", sa.String(10), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False),
        sa.Column("first_ts", sa.Float()),
        sa.Column("last_ts", sa.Float()),
        sa.Column("jsonl_path", sa.String(1024)),
        sa.Column("txt_path", sa.String(1024)),
        sa.Column("content_sha256", sa.String(64)),
        sa.Column("import_report", sa.JSON(), nullable=False),
        _created(),
        _created("ended_at", True),
    )
    op.create_index("ix_chat_sessions_channel", "chat_sessions", ["channel"])
    op.create_index("ix_chat_sessions_content_sha256", "chat_sessions", ["content_sha256"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.String(100)),
        sa.Column("ts", sa.Float(), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("user_id", sa.String(100)),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("channel", sa.String(100)),
        sa.Column("badges", sa.Text()),
        sa.Column("emotes", sa.JSON(), nullable=False),
        sa.Column("extra", sa.JSON(), nullable=False),
        sa.UniqueConstraint("session_id", "message_id", name="uq_chat_message_id"),
    )
    op.create_index("ix_chat_messages_session_ts", "chat_messages", ["session_id", "ts"])
    op.create_table(
        "chat_analyses",
        _id(),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("timeline", sa.JSON(), nullable=False),
        _created(),
    )
    op.create_index("ix_chat_analyses_session_id", "chat_analyses", ["session_id"])
    op.create_table(
        "chat_candidates",
        _id(),
        sa.Column("analysis_id", sa.String(36), sa.ForeignKey("chat_analyses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("peak_ts", sa.Float(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.CheckConstraint("score >= 0 AND score <= 100", name="ck_chat_candidates_score"),
    )
    op.create_index("ix_chat_candidates_analysis_id", "chat_candidates", ["analysis_id"])
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
        _created("updated_at"),
    )


def downgrade() -> None:
    for table in ("app_settings", "chat_candidates", "chat_analyses", "chat_messages", "chat_sessions"):
        op.drop_table(table)
