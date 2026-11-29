"""Background analysis jobs with pollable progress (in memory; results are persisted)."""
from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from app.analysis.config import DetectionSettings
from app.analysis.offline import analyze_messages
from app.services.store import Store

logger = logging.getLogger(__name__)


class AnalysisJobs:
    def __init__(self, store: Store):
        self.store = store
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()  # one analysis at a time

    def start(self, session_id: str, settings: DetectionSettings) -> dict[str, Any]:
        job = {"id": uuid.uuid4().hex, "session_id": session_id, "status": "queued", "progress": 0.0,
               "analysis_id": None, "error": None}
        self._jobs[job["id"]] = job
        while len(self._jobs) > 100:
            self._jobs.pop(next(iter(self._jobs)))
        threading.Thread(target=self._run, args=(job, settings), daemon=True).start()
        return dict(job)

    def get(self, job_id: str) -> dict[str, Any] | None:
        job = self._jobs.get(job_id)
        return dict(job) if job else None

    def _run(self, job: dict[str, Any], settings: DetectionSettings) -> None:
        with self._lock:
            try:
                job.update(status="running", progress=0.02)
                session = self.store.get_session(job["session_id"])
                messages = self.store.load_messages(job["session_id"])
                job["progress"] = 0.1
                result = analyze_messages(
                    messages, settings, session["channel"], session["timing"],
                    progress=lambda fraction: job.update(progress=0.1 + 0.8 * fraction),
                )
                job["progress"] = 0.92
                # Candidate IDs must be unique across repeated runs.
                job["analysis_id"] = self.store.create_analysis(
                    job["session_id"], "offline", settings, result["summary"], result["timeline"], result["candidates"]
                )
                job.update(status="completed", progress=1.0)
            except Exception:
                logger.exception("analysis_failed session_id=%s", job["session_id"])
                job.update(status="failed", error="Analysis failed. See the backend log for details.")
