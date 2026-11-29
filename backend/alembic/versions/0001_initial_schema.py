"""initial StreamIQ schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-11
"""
from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("projects", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(255), nullable=False), sa.Column("description", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("content_profiles", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(100), nullable=False, unique=True), sa.Column("description", sa.Text()), sa.Column("scoring_overrides", sa.JSON(), nullable=False), sa.Column("rubric_version", sa.String(100), nullable=False), sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("model_versions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("provider", sa.String(100), nullable=False), sa.Column("model_name", sa.String(255), nullable=False), sa.Column("version", sa.String(100), nullable=False), sa.Column("quantization", sa.String(100)), sa.Column("configuration", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("provider", "model_name", "version", name="uq_model_version"))
    op.create_table("scoring_versions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(100), nullable=False, unique=True), sa.Column("weights", sa.JSON(), nullable=False), sa.Column("notes", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("media_assets", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("original_filename", sa.String(512), nullable=False), sa.Column("storage_path", sa.String(1024), nullable=False, unique=True), sa.Column("sha256", sa.String(64)), sa.Column("mime_type", sa.String(255)), sa.Column("file_size_bytes", sa.Integer()), sa.Column("duration_seconds", sa.Float()), sa.Column("media_metadata", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_media_assets_project_id", "media_assets", ["project_id"])
    op.create_index("ix_media_assets_sha256", "media_assets", ["sha256"])
    op.create_table("processing_jobs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("media_asset_id", sa.String(36), sa.ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False), sa.Column("job_type", sa.String(100), nullable=False), sa.Column("status", sa.String(20), nullable=False), sa.Column("progress_percent", sa.Float(), nullable=False), sa.Column("configuration", sa.JSON(), nullable=False), sa.Column("error_message", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("completed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_processing_jobs_media_asset_id", "processing_jobs", ["media_asset_id"])
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])
    op.create_table("highlight_candidates", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("media_asset_id", sa.String(36), sa.ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False), sa.Column("content_profile_id", sa.String(36), sa.ForeignKey("content_profiles.id", ondelete="SET NULL")), sa.Column("model_version_id", sa.String(36), sa.ForeignKey("model_versions.id", ondelete="SET NULL")), sa.Column("scoring_version_id", sa.String(36), sa.ForeignKey("scoring_versions.id", ondelete="SET NULL")), sa.Column("core_start_seconds", sa.Float(), nullable=False), sa.Column("core_end_seconds", sa.Float(), nullable=False), sa.Column("context_start_seconds", sa.Float(), nullable=False), sa.Column("context_end_seconds", sa.Float(), nullable=False), sa.Column("minimum_start_seconds", sa.Float()), sa.Column("maximum_end_seconds", sa.Float()), sa.Column("engagement_score", sa.Float()), sa.Column("rank", sa.Integer()), sa.Column("status", sa.String(50), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for column in ("project_id", "media_asset_id", "content_profile_id", "engagement_score"):
        op.create_index(f"ix_highlight_candidates_{column}", "highlight_candidates", [column])
    op.create_table("candidate_evidence", sa.Column("id", sa.String(36), primary_key=True), sa.Column("candidate_id", sa.String(36), sa.ForeignKey("highlight_candidates.id", ondelete="CASCADE"), nullable=False, unique=True), sa.Column("transcript_excerpt", sa.Text(), nullable=False), sa.Column("transcript_segment_ids", sa.JSON(), nullable=False), sa.Column("contextual_indicators", sa.JSON(), nullable=False), sa.Column("audio_signals", sa.JSON(), nullable=False), sa.Column("scene_events", sa.JSON(), nullable=False), sa.Column("component_scores", sa.JSON(), nullable=False), sa.Column("llm_rationale", sa.Text()), sa.Column("llm_result", sa.JSON(), nullable=False), sa.Column("deduplication_details", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("user_feedback", sa.Column("id", sa.String(36), primary_key=True), sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("candidate_id", sa.String(36), sa.ForeignKey("highlight_candidates.id", ondelete="SET NULL")), sa.Column("content_profile_id", sa.String(36), sa.ForeignKey("content_profiles.id", ondelete="SET NULL")), sa.Column("feedback_type", sa.String(30), nullable=False), sa.Column("suggested_start_seconds", sa.Float()), sa.Column("suggested_end_seconds", sa.Float()), sa.Column("note", sa.Text()), sa.Column("score_snapshot", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for column in ("project_id", "candidate_id", "content_profile_id", "feedback_type"):
        op.create_index(f"ix_user_feedback_{column}", "user_feedback", [column])


def downgrade() -> None:
    for table in ("user_feedback", "candidate_evidence", "highlight_candidates", "processing_jobs", "media_assets", "scoring_versions", "model_versions", "content_profiles", "projects"):
        op.drop_table(table)
