"""Persistence for chat sessions, messages, analyses, candidates and settings."""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from sqlalchemy import delete, func, insert, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from app.analysis.config import DetectionSettings
from app.chat.schemas import ChatMessage, format_ts
from app.models import AppSetting, ChatAnalysis, ChatCandidate, ChatMessageRecord, ChatSession, utc_now

CHUNK = 2000
SETTINGS_KEY = "detection"


class Store:
    def __init__(self, factory: sessionmaker[Session]):
        self.factory = factory

    # -------------------------------------------------------------- settings

    def get_settings(self) -> DetectionSettings:
        with self.factory() as db:
            row = db.get(AppSetting, SETTINGS_KEY)
        if row is None:
            return DetectionSettings()
        # Ignore keys from other versions rather than losing every saved preference.
        known = {k: v for k, v in row.value.items() if k in DetectionSettings.model_fields}
        return DetectionSettings(**known)

    def save_settings(self, settings: DetectionSettings) -> None:
        with self.factory.begin() as db:
            row = db.get(AppSetting, SETTINGS_KEY)
            if row is None:
                db.add(AppSetting(key=SETTINGS_KEY, value=settings.model_dump()))
            else:
                row.value = settings.model_dump()

    def get_value(self, key: str) -> dict[str, Any] | None:
        with self.factory() as db:
            row = db.get(AppSetting, key)
            return dict(row.value) if row else None

    def save_value(self, key: str, value: dict[str, Any]) -> None:
        with self.factory.begin() as db:
            row = db.get(AppSetting, key)
            if row is None:
                db.add(AppSetting(key=key, value=value))
            else:
                row.value = value

    # -------------------------------------------------------------- sessions

    def create_session(self, **fields: Any) -> str:
        with self.factory.begin() as db:
            row = ChatSession(**fields)
            db.add(row)
            db.flush()
            return row.id

    def add_messages(self, session_id: str, messages: Sequence[ChatMessage]) -> None:
        """Insert messages, ignoring ones whose platform ID is already stored."""
        if not messages:
            return
        with self.factory.begin() as db:
            inserted = 0
            for i in range(0, len(messages), CHUNK):
                inserted += db.connection().execute(
                    sqlite_insert(ChatMessageRecord.__table__).on_conflict_do_nothing(),
                    [
                        {"session_id": session_id, "message_id": m.message_id, "ts": m.ts, "username": m.username,
                         "user_id": m.user_id, "text": m.text, "channel": m.channel, "badges": m.badges,
                         "emotes": m.emotes, "extra": m.metadata}
                        for m in messages[i : i + CHUNK]
                    ],
                ).rowcount
            row = db.get(ChatSession, session_id)
            if row:
                first, last = min(m.ts for m in messages), max(m.ts for m in messages)
                row.message_count += inserted
                row.first_ts = first if row.first_ts is None else min(row.first_ts, first)
                row.last_ts = last if row.last_ts is None else max(row.last_ts, last)

    def finish_session(self, session_id: str, status: str = "completed") -> None:
        with self.factory.begin() as db:
            row = db.get(ChatSession, session_id)
            if row:
                row.status, row.ended_at = status, utc_now()

    def mark_interrupted(self) -> int:
        """Captures left open by a crash or forced quit keep their data."""
        with self.factory.begin() as db:
            rows = db.scalars(select(ChatSession).where(ChatSession.status == "capturing")).all()
            for row in rows:
                row.status, row.ended_at = "interrupted", utc_now()
            return len(rows)

    def delete_session(self, session_id: str) -> bool:
        with self.factory.begin() as db:
            if db.get(ChatSession, session_id) is None:
                return False
            db.execute(delete(ChatSession).where(ChatSession.id == session_id))
            return True

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.factory() as db:
            row = db.get(ChatSession, session_id)
            return self._session_dict(db, row) if row else None

    def find_import(self, sha256: str) -> str | None:
        with self.factory() as db:
            return db.scalar(select(ChatSession.id).where(ChatSession.content_sha256 == sha256).limit(1))

    def list_sessions(self) -> list[dict[str, Any]]:
        with self.factory() as db:
            rows = db.scalars(select(ChatSession).order_by(ChatSession.created_at.desc())).all()
            return [self._session_dict(db, row) for row in rows]

    def _session_dict(self, db: Session, row: ChatSession) -> dict[str, Any]:
        latest = db.execute(
            select(ChatAnalysis.id).where(ChatAnalysis.session_id == row.id)
            .order_by(ChatAnalysis.created_at.desc()).limit(1)
        ).scalar_one_or_none()
        candidates = db.scalar(select(func.count()).select_from(ChatCandidate).where(ChatCandidate.analysis_id == latest)) if latest else 0
        return {
            "id": row.id, "kind": row.kind, "status": row.status, "channel": row.channel,
            "source_name": row.source_name, "timing": row.timing, "message_count": row.message_count,
            "first_ts": row.first_ts, "last_ts": row.last_ts, "jsonl_path": row.jsonl_path, "txt_path": row.txt_path,
            "import_report": row.import_report, "created_at": row.created_at.isoformat() + ("" if row.created_at.tzinfo else "+00:00"),
            "latest_analysis_id": latest, "candidate_count": candidates,
        }

    # -------------------------------------------------------------- messages

    def load_messages(self, session_id: str) -> list[ChatMessage]:
        columns = ChatMessageRecord.__table__.c
        with self.factory() as db:
            rows = db.execute(
                select(columns.ts, columns.username, columns.text, columns.channel, columns.user_id,
                       columns.message_id, columns.badges, columns.emotes)
                .where(columns.session_id == session_id).order_by(columns.ts, columns.id)
            )
            return [ChatMessage(r.ts, r.username, r.text, r.channel, r.user_id, r.message_id, r.badges, r.emotes or []) for r in rows]

    def page_messages(
        self, session_id: str, limit: int, offset: int = 0, start: float | None = None, end: float | None = None, newest: bool = False
    ) -> dict[str, Any]:
        with self.factory() as db:
            session = db.get(ChatSession, session_id)
            if session is None:
                return {"total": 0, "messages": []}
            where = [ChatMessageRecord.session_id == session_id]
            if start is not None:
                where.append(ChatMessageRecord.ts >= start)
            if end is not None:
                where.append(ChatMessageRecord.ts <= end)
            total = db.scalar(select(func.count()).select_from(ChatMessageRecord).where(*where))
            order = (ChatMessageRecord.ts.desc(), ChatMessageRecord.id.desc()) if newest else (ChatMessageRecord.ts, ChatMessageRecord.id)
            rows = db.scalars(select(ChatMessageRecord).where(*where).order_by(*order).limit(limit).offset(offset)).all()
            if newest:
                rows = list(reversed(rows))
            return {"total": total, "messages": [
                {"ts": r.ts, "time": format_ts(r.ts, session.timing), "username": r.username, "text": r.text,
                 "channel": r.channel, "emotes": r.emotes, "badges": r.badges, "message_id": r.message_id,
                 "user_id": r.user_id, "metadata": r.extra}
                for r in rows
            ]}

    # -------------------------------------------------- analyses & candidates

    def create_analysis(self, session_id: str, source: str, settings: DetectionSettings,
                        summary: dict[str, Any], timeline: list[dict[str, Any]], candidates: Iterable[dict[str, Any]] = ()) -> str:
        with self.factory.begin() as db:
            row = ChatAnalysis(session_id=session_id, source=source, settings=settings.model_dump(), summary=summary, timeline=timeline)
            db.add(row)
            db.flush()
            rows = [self._candidate_row(row.id, c) for c in candidates]
            if rows:
                db.execute(insert(ChatCandidate), rows)
            return row.id

    @staticmethod
    def _candidate_row(analysis_id: str, c: dict[str, Any]) -> dict[str, Any]:
        return {"id": c["candidate_id"], "analysis_id": analysis_id, "score": c["score"], "peak_ts": c["peak"], "data": c}

    def upsert_candidate(self, analysis_id: str, candidate: dict[str, Any]) -> dict[str, Any]:
        """Save the latest version of a live candidate, keeping any clip already made for it."""
        with self.factory.begin() as db:
            existing = db.get(ChatCandidate, candidate["candidate_id"])
            if existing and existing.data.get("clip"):
                candidate = {**candidate, "clip": existing.data["clip"]}
            values = self._candidate_row(analysis_id, candidate)
            statement = sqlite_insert(ChatCandidate).values(**values)
            db.execute(statement.on_conflict_do_update(index_elements=["id"], set_={k: values[k] for k in ("score", "peak_ts", "data")}))
        return candidate

    def set_clip(self, candidate_id: str, clip: dict[str, Any]) -> dict[str, Any] | None:
        with self.factory.begin() as db:
            row = db.get(ChatCandidate, candidate_id)
            if row is None:
                return None
            row.data = {**row.data, "clip": clip}
            return {**row.data, "analysis_id": row.analysis_id}

    def update_analysis(self, analysis_id: str, summary: dict[str, Any], timeline: list[dict[str, Any]]) -> None:
        with self.factory.begin() as db:
            row = db.get(ChatAnalysis, analysis_id)
            if row:
                row.summary, row.timeline = summary, timeline

    def get_analysis(self, analysis_id: str | None = None) -> dict[str, Any] | None:
        """The requested analysis, or the most recent one."""
        with self.factory() as db:
            if analysis_id:
                row = db.get(ChatAnalysis, analysis_id)
            else:
                row = db.scalars(select(ChatAnalysis).order_by(ChatAnalysis.created_at.desc()).limit(1)).first()
            if row is None:
                return None
            session = db.get(ChatSession, row.session_id)
            return {"id": row.id, "session_id": row.session_id, "source": row.source, "settings": row.settings,
                    "summary": row.summary, "timeline": row.timeline, "channel": session.channel,
                    "source_name": session.source_name, "timing": session.timing,
                    "created_at": row.created_at.isoformat()}

    def list_candidates(self, analysis_id: str, sort: str = "score", min_score: float = 0) -> list[dict[str, Any]]:
        order = {"score": (ChatCandidate.score.desc(), ChatCandidate.peak_ts),
                 "earliest": (ChatCandidate.peak_ts,), "latest": (ChatCandidate.peak_ts.desc(),)}[sort]
        with self.factory() as db:
            rows = db.scalars(
                select(ChatCandidate).where(ChatCandidate.analysis_id == analysis_id, ChatCandidate.score >= min_score).order_by(*order)
            ).all()
            return [{**r.data, "analysis_id": r.analysis_id} for r in rows]

    def list_clips(self, limit: int = 200) -> list[dict[str, Any]]:
        """Every candidate with a clip attempt, newest first."""
        with self.factory() as db:
            rows = db.scalars(
                select(ChatCandidate).where(func.json_extract(ChatCandidate.data, "$.clip").is_not(None))
                .order_by(ChatCandidate.peak_ts.desc()).limit(limit)
            ).all()
            return [{**r.data, "analysis_id": r.analysis_id} for r in rows]

    def get_candidate(self, candidate_id: str) -> dict[str, Any] | None:
        with self.factory() as db:
            row = db.get(ChatCandidate, candidate_id)
            return {**row.data, "analysis_id": row.analysis_id} if row else None
