from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.models import Base


def test_initial_schema_contains_explainability_and_feedback_tables(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}")
    Base.metadata.create_all(engine)
    tables = set(inspect(engine).get_table_names())
    assert {"projects", "media_assets", "processing_jobs", "highlight_candidates"}.issubset(tables)
    assert {"candidate_evidence", "user_feedback", "content_profiles", "model_versions", "scoring_versions"}.issubset(tables)
