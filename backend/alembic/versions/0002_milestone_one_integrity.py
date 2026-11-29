"""add milestone one integrity safeguards

Revision ID: 0002_milestone_one_integrity
Revises: 0001_initial_schema
Create Date: 2026-11-13
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_milestone_one_integrity"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("processing_jobs", recreate="always") as batch_op:
        batch_op.alter_column("status", existing_type=sa.String(), type_=sa.String(20), existing_nullable=False)
        batch_op.create_check_constraint("ck_processing_jobs_progress_range", "progress_percent >= 0 AND progress_percent <= 100")

    with op.batch_alter_table("highlight_candidates", recreate="always") as batch_op:
        batch_op.create_index("ix_highlight_candidates_model_version_id", ["model_version_id"])
        batch_op.create_index("ix_highlight_candidates_scoring_version_id", ["scoring_version_id"])
        batch_op.create_check_constraint("ck_candidates_core_start_nonnegative", "core_start_seconds >= 0")
        batch_op.create_check_constraint("ck_candidates_core_range", "core_end_seconds > core_start_seconds")
        batch_op.create_check_constraint("ck_candidates_context_start_nonnegative", "context_start_seconds >= 0")
        batch_op.create_check_constraint("ck_candidates_context_end_nonnegative", "context_end_seconds >= 0")
        batch_op.create_check_constraint("ck_candidates_context_contains_core_start", "context_start_seconds <= core_start_seconds")
        batch_op.create_check_constraint("ck_candidates_context_contains_core_end", "context_end_seconds >= core_end_seconds")
        batch_op.create_check_constraint("ck_candidates_context_range", "context_end_seconds >= context_start_seconds")
        batch_op.create_check_constraint("ck_candidates_minimum_start_nonnegative", "minimum_start_seconds IS NULL OR minimum_start_seconds >= 0")
        batch_op.create_check_constraint("ck_candidates_maximum_end_nonnegative", "maximum_end_seconds IS NULL OR maximum_end_seconds >= 0")

    with op.batch_alter_table("user_feedback", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("media_asset_id", sa.String(36), nullable=True))
        batch_op.alter_column("feedback_type", existing_type=sa.String(), type_=sa.String(30), existing_nullable=False)
        batch_op.create_foreign_key("fk_user_feedback_media_asset_id", "media_assets", ["media_asset_id"], ["id"], ondelete="RESTRICT")
        batch_op.create_index("ix_user_feedback_media_asset_id", ["media_asset_id"])
        batch_op.create_check_constraint(
            "ck_feedback_suggested_range",
            "(suggested_start_seconds IS NULL AND suggested_end_seconds IS NULL) OR "
            "(suggested_start_seconds IS NOT NULL AND suggested_end_seconds IS NOT NULL AND "
            "suggested_start_seconds >= 0 AND suggested_end_seconds > suggested_start_seconds)",
        )
        batch_op.create_check_constraint(
            "ck_feedback_missed_opportunity_has_media",
            "feedback_type != 'missed_opportunity' OR media_asset_id IS NOT NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("user_feedback", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_feedback_missed_opportunity_has_media", type_="check")
        batch_op.drop_constraint("ck_feedback_suggested_range", type_="check")
        batch_op.drop_index("ix_user_feedback_media_asset_id")
        batch_op.drop_constraint("fk_user_feedback_media_asset_id", type_="foreignkey")
        batch_op.drop_column("media_asset_id")

    with op.batch_alter_table("highlight_candidates", recreate="always") as batch_op:
        for name in (
            "ck_candidates_maximum_end_nonnegative",
            "ck_candidates_minimum_start_nonnegative",
            "ck_candidates_context_range",
            "ck_candidates_context_contains_core_end",
            "ck_candidates_context_contains_core_start",
            "ck_candidates_context_end_nonnegative",
            "ck_candidates_context_start_nonnegative",
            "ck_candidates_core_range",
            "ck_candidates_core_start_nonnegative",
        ):
            batch_op.drop_constraint(name, type_="check")
        batch_op.drop_index("ix_highlight_candidates_scoring_version_id")
        batch_op.drop_index("ix_highlight_candidates_model_version_id")

    with op.batch_alter_table("processing_jobs", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_processing_jobs_progress_range", type_="check")
