from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import build_engine
from app.models import CandidateEvidence, ContentProfile, HighlightCandidate, MediaAsset, ProcessingJob, Project, UserFeedback
from tests.conftest import upgrade_database


def migrated_session(tmp_path: Path) -> Session:
    settings = Settings(data_dir=tmp_path / "media")
    upgrade_database(settings.resolved_data_dir)
    return Session(build_engine(settings))


def add_project_and_asset(session: Session, asset_name: str = "recording.mp4") -> tuple[Project, MediaAsset]:
    project = Project(name="Test project")
    asset = MediaAsset(project=project, original_filename=asset_name, storage_path=f"input/{asset_name}")
    session.add_all([project, asset])
    session.commit()
    return project, asset


def add_candidate(session: Session, project: Project, asset: MediaAsset) -> HighlightCandidate:
    candidate = HighlightCandidate(
        project=project,
        media_asset=asset,
        core_start_seconds=10,
        core_end_seconds=20,
        context_start_seconds=5,
        context_end_seconds=25,
    )
    session.add(candidate)
    session.commit()
    return candidate


def test_foreign_keys_and_unique_constraints_are_enforced(tmp_path: Path) -> None:
    session = migrated_session(tmp_path)
    try:
        session.add(ProcessingJob(media_asset_id="missing", job_type="analysis"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(ContentProfile(name="gaming"))
        session.commit()
        session.add(ContentProfile(name="gaming"))
        with pytest.raises(IntegrityError):
            session.commit()
    finally:
        session.close()


def test_candidate_evidence_is_one_to_one(tmp_path: Path) -> None:
    session = migrated_session(tmp_path)
    try:
        project, asset = add_project_and_asset(session)
        candidate = add_candidate(session, project, asset)
        evidence = CandidateEvidence(candidate=candidate, transcript_excerpt="A complete moment.")
        session.add(evidence)
        session.commit()
        assert candidate.evidence is evidence

        session.add(CandidateEvidence(candidate_id=candidate.id, transcript_excerpt="Duplicate evidence."))
        with pytest.raises(IntegrityError):
            session.commit()
    finally:
        session.close()


def test_timestamp_progress_and_feedback_constraints(tmp_path: Path) -> None:
    session = migrated_session(tmp_path)
    try:
        project, asset = add_project_and_asset(session)
        session.add(
            HighlightCandidate(
                project=project,
                media_asset=asset,
                core_start_seconds=10,
                core_end_seconds=10,
                context_start_seconds=5,
                context_end_seconds=15,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(ProcessingJob(media_asset=asset, job_type="analysis", progress_percent=101))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(UserFeedback(project=project, feedback_type="good", suggested_start_seconds=5))
        with pytest.raises(IntegrityError):
            session.commit()
    finally:
        session.close()


def test_missed_opportunity_requires_matching_media_asset(tmp_path: Path) -> None:
    session = migrated_session(tmp_path)
    try:
        project, asset = add_project_and_asset(session)
        session.add(UserFeedback(project=project, feedback_type="missed_opportunity"))
        with pytest.raises(ValueError, match="requires a media asset"):
            session.commit()
        session.rollback()

        valid_feedback = UserFeedback(project=project, media_asset=asset, feedback_type="missed_opportunity")
        session.add(valid_feedback)
        session.commit()
        assert valid_feedback.media_asset_id == asset.id

        other_project, other_asset = add_project_and_asset(session, "other-recording.mp4")
        session.add(UserFeedback(project=project, media_asset=other_asset, feedback_type="good"))
        with pytest.raises(ValueError, match="same project"):
            session.commit()
        session.rollback()
    finally:
        session.close()
