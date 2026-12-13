"""FastAPI application.

Upload a recording (or paste a transcript) -> a background job transcribes, extracts requirements
and writes notes -> the frontend polls the job and shows the result.

Jobs are kept in memory (a restart forgets running jobs, never saved results): the finished
result is always in the database and can be re-read with ``GET /documents/{id}``.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from veritas.domain.models import Project, SourceDocument
from veritas.extraction import LLMClient, LLMError, make_llm_client, process_document
from veritas.ids import new_id
from veritas.ingest import ingest_audio, ingest_text
from veritas.storage import Repository, make_engine
from veritas.stt import AssemblyAITranscriber, SpeechToText, SpeechToTextError

from .views import build_document_view

log = logging.getLogger("veritas.api")

SttFactory = Callable[[dict[str, str]], SpeechToText]
LlmFactory = Callable[[], LLMClient]

DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


@dataclass
class Job:
    job_id: str
    meeting_id: str
    status: str = "processing"  # processing | done | failed
    stage: str = "queued"  # queued | transcribing | analysing
    error: str | None = None
    result: dict[str, Any] | None = None

    def view(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "meeting_id": self.meeting_id,
            "status": self.status,
            "stage": self.stage,
            "error": self.error,
            "result": self.result,
        }


class TextJobIn(BaseModel):
    project_id: str
    project_name: str = ""
    title: str
    text: str


def _speaker_names(raw: str) -> dict[str, str]:
    given = [n.strip() for n in raw.split(",") if n.strip()]
    return dict(zip("ABCDEFGH", given, strict=False))


def create_app(
    repo: Repository | None = None,
    *,
    stt_factory: SttFactory | None = None,
    llm_factory: LlmFactory | None = None,
    upload_dir: str | Path | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    repo = repo or Repository(make_engine())
    stt_factory = stt_factory or (lambda names: AssemblyAITranscriber(speaker_names=names))
    llm_factory = llm_factory or make_llm_client
    uploads = Path(upload_dir or os.environ.get("VERITAS_UPLOAD_DIR", "uploads"))
    origins = cors_origins or [
        o.strip()
        for o in os.environ.get("VERITAS_CORS_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
        if o.strip()
    ]

    app = FastAPI(title="VERITAS API")
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"]
    )
    jobs: dict[str, Job] = {}
    lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    def ensure_project(project_id: str, name: str) -> None:
        if repo.get_project(project_id):
            return
        try:
            repo.add_project(Project(project_id=project_id, name=name.strip() or project_id))
        except IntegrityError:  # another job created it a moment ago
            pass

    def new_job(meeting_id: str) -> Job:
        job = Job(job_id=new_id("job"), meeting_id=meeting_id)
        with lock:
            jobs[job.job_id] = job
        return job

    def analyse(job: Job, doc: SourceDocument, llm: LLMClient) -> None:
        job.stage = "analysing"
        try:
            outcome = process_document(repo, llm, doc)
            job.result = build_document_view(repo, doc.document_id, outcome.rejected)
        except LLMError as exc:
            # Keep the transcript even when the language model is unavailable (rate limit, etc.)
            log.warning("analysis failed for %s: %s", doc.document_id, exc)
            job.result = build_document_view(repo, doc.document_id)
            if job.result is not None:
                job.result["analysis_error"] = str(exc)
        job.status = "done"

    def run_audio(
        job: Job, stt: SpeechToText, llm: LLMClient, project_id: str, title: str, path: Path
    ) -> None:
        try:
            job.stage = "transcribing"
            doc, _ = ingest_audio(repo, stt, project_id, title, str(path))
            analyse(job, doc, llm)
        except (SpeechToTextError, ValueError) as exc:
            job.status, job.error = "failed", str(exc)
        except Exception:  # noqa: BLE001  - never leave a job stuck in "processing"
            log.exception("job %s crashed", job.job_id)
            job.status, job.error = "failed", "Unexpected error. Check the backend log."

    def run_text(job: Job, llm: LLMClient, project_id: str, title: str, text: str) -> None:
        try:
            doc, _ = ingest_text(repo, project_id, title, text)
            analyse(job, doc, llm)
        except ValueError as exc:
            job.status, job.error = "failed", str(exc)
        except Exception:  # noqa: BLE001
            log.exception("job %s crashed", job.job_id)
            job.status, job.error = "failed", "Unexpected error. Check the backend log."

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/meetings/{meeting_id}/recording", status_code=202)
    def upload_recording(
        meeting_id: str,
        background: BackgroundTasks,
        file: Annotated[UploadFile, File()],
        project_id: Annotated[str, Form()],
        title: Annotated[str, Form()],
        project_name: Annotated[str, Form()] = "",
        speaker_names: Annotated[str, Form()] = "",
    ) -> dict[str, str]:
        try:  # fail fast on a missing API key, before any upload is saved
            stt = stt_factory(_speaker_names(speaker_names))
            llm = llm_factory()
        except (SpeechToTextError, LLMError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        job = new_job(meeting_id)
        uploads.mkdir(parents=True, exist_ok=True)
        suffix = Path(file.filename or "").suffix.lower() or ".audio"
        path = uploads / f"{job.job_id}{suffix}"
        with path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        if path.stat().st_size == 0:
            path.unlink()
            job.status, job.error = "failed", "The uploaded file is empty."
            raise HTTPException(status_code=400, detail=job.error)
        ensure_project(project_id, project_name)
        background.add_task(run_audio, job, stt, llm, project_id, title, path)
        return {"job_id": job.job_id}

    @app.post("/meetings/{meeting_id}/text", status_code=202)
    def submit_text(
        meeting_id: str, body: TextJobIn, background: BackgroundTasks
    ) -> dict[str, str]:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="The transcript is empty.")
        try:
            llm = llm_factory()
        except LLMError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        job = new_job(meeting_id)
        ensure_project(body.project_id, body.project_name)
        background.add_task(run_text, job, llm, body.project_id, body.title, body.text)
        return {"job_id": job.job_id}

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail="Unknown job (the server may have restarted)."
            )
        return job.view()

    @app.get("/documents/{document_id}")
    def get_document(document_id: str) -> dict[str, Any]:
        view = build_document_view(repo, document_id)
        if view is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        return view

    return app
