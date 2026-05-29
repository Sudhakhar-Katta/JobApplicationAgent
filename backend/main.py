from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from profile import blank_profile

from backend import db
from backend.adapters.greenhouse import GreenhouseAdapter
from backend.jobs import fetch_targets
from backend.ollama_client import OllamaError, draft_answer, structure_profile
from backend.questions import match_answer
from backend.resume import extract_pdf_text, heuristic_profile


app = FastAPI(title="Local Job Application Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ApplyRequest(BaseModel):
    job_ids: list[str]


@app.on_event("startup")
def startup() -> None:
    db.init_db()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/resume")
async def upload_resume(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Upload a PDF resume.")
    db.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    resume_path = db.UPLOAD_DIR / "resume.pdf"
    with resume_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    raw_text = extract_pdf_text(resume_path)
    settings = db.get_settings()
    model = settings.get("ollama_model", "llama3.1")
    try:
        profile = await structure_profile(model, raw_text, blank_profile())
    except OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    heuristic = heuristic_profile(raw_text, resume_path)
    merged_profile = dict(heuristic)
    for key, value in profile.items():
        if value not in ("", None):
            merged_profile[key] = value
    profile = {**merged_profile, "resume_path": str(resume_path)}
    db.save_profile(profile, raw_text)
    return {"profile": profile}


@app.get("/api/profile")
def get_profile() -> dict[str, Any]:
    return {"profile": db.get_profile() or blank_profile()}


@app.put("/api/profile")
def put_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {"profile": db.save_profile(profile)}


@app.post("/api/jobs/fetch")
def fetch_jobs_endpoint(filters: dict[str, Any]) -> dict[str, Any]:
    settings = db.get_settings()
    merged = {
        "repo": settings.get("repo"),
        "branch": settings.get("branch"),
        **(settings.get("default_filters") or {}),
        **filters,
    }
    try:
        targets = fetch_targets(merged)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch jobs: {exc}") from exc
    db.upsert_jobs(targets)
    return {"jobs": targets, "count": len(targets)}


@app.get("/api/jobs")
def list_jobs_endpoint() -> dict[str, Any]:
    return {"jobs": db.list_jobs()}


@app.get("/api/questions/frequency")
def question_frequency_endpoint() -> list[dict[str, Any]]:
    try:
        return db.get_question_frequency()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read question_frequency.json: {exc}") from exc


@app.get("/api/answers")
def get_answers_endpoint() -> dict[str, Any]:
    return {"answers": db.get_answers()}


@app.put("/api/answers")
def put_answers_endpoint(answers: dict[str, Any]) -> dict[str, Any]:
    if isinstance(answers.get("answers"), dict):
        answers = answers["answers"]
    return {"answers": db.save_answers(answers)}


async def apply_job(job: dict[str, Any], app_id: int) -> None:
    db.update_application(app_id, status="running", message="Opening the application in a headful browser.")
    profile = db.get_profile()
    if not profile:
        db.update_application(app_id, status="skipped", message="No profile saved.")
        db.update_job_status(job["id"], "skipped", "No profile saved.")
        return
    if job.get("ats") != "greenhouse":
        reason = f"Only Greenhouse is supported for now; got {job.get('ats') or 'unknown'}."
        db.update_application(app_id, status="skipped", message=reason)
        db.update_job_status(job["id"], "skipped", reason)
        return

    settings = db.get_settings()
    model = settings.get("ollama_model", "llama3.1")
    raw_resume_text = db.get_raw_resume_text()
    answer_bank = db.get_answers()

    async def draft_for(question: str) -> str:
        bank_match = match_answer(question, answer_bank, company=job.get("company") or "")
        if bank_match:
            return bank_match[1]
        return await draft_answer(
            model,
            profile=profile,
            raw_resume_text=raw_resume_text,
            company=job.get("company") or "",
            role=job.get("title") or "",
            question=question,
        )

    adapter = GreenhouseAdapter()
    result = await adapter.fill(job, profile, draft_for)
    db.update_application(
        app_id,
        status=result["status"],
        message=result["message"],
        filled_fields=result.get("filled_fields") or {},
        drafted_answers=result.get("drafted_answers") or {},
    )
    db.update_job_status(
        job["id"],
        "filled" if result["status"] == "review_required" else result["status"],
        None if result["status"] == "review_required" else result["message"],
    )


def run_apply(job: dict[str, Any], app_id: int) -> None:
    import asyncio

    asyncio.run(apply_job(job, app_id))


async def review_job(job_id: str) -> dict[str, Any]:
    job = db.get_job_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.get("ats") != "greenhouse":
        raise HTTPException(status_code=400, detail=f"Review is only supported for Greenhouse jobs; got {job.get('ats') or 'unknown'}.")

    profile = db.get_profile()
    if not profile:
        raise HTTPException(status_code=400, detail="No profile saved.")

    application = db.get_latest_application_for_job(job_id)
    if not application or application.get("status") not in {"filled", "review_required"}:
        raise HTTPException(status_code=400, detail="This job has not been filled yet.")

    adapter = GreenhouseAdapter()
    result = await adapter.open_for_review(job, profile, application.get("drafted_answers") or {})
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=result.get("message") or "Failed to open application.")
    return result


@app.post("/api/apply")
def apply_endpoint(payload: ApplyRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
    jobs = db.get_jobs_by_ids(payload.job_ids)
    if not jobs:
        raise HTTPException(status_code=404, detail="No matching jobs found.")
    app_ids: list[int] = []
    for job in jobs:
        app_id = db.add_application(job, "queued", "Waiting to start.")
        app_ids.append(app_id)
        background_tasks.add_task(run_apply, job, app_id)
    return {"application_ids": app_ids, "message": "Application fill jobs queued. Poll /api/applications for progress."}


@app.post("/api/review/{job_id}")
async def review_endpoint(job_id: str) -> dict[str, Any]:
    return await review_job(job_id)


@app.post("/api/browser-sessions/close")
def close_browser_sessions_endpoint() -> dict[str, Any]:
    return {"closed": GreenhouseAdapter.close_live_sessions()}


@app.get("/api/applications")
def list_applications_endpoint() -> dict[str, Any]:
    return {"applications": db.list_applications()}


@app.put("/api/applications/{application_id}/drafts")
def update_drafts(application_id: int, drafts: dict[str, Any]) -> dict[str, Any]:
    updated = db.update_application_drafts(application_id, drafts)
    if not updated:
        raise HTTPException(status_code=404, detail="Application not found.")
    return {"application": updated}


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return {"settings": db.get_settings()}


@app.put("/api/settings")
def put_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return {"settings": db.save_settings(settings)}
