from __future__ import annotations

import asyncio
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import OUTPUT_DIR, UPLOAD_DIR, settings
from app.core import db
from app.core.models import JobStatus
from app.worker.runner import JobRunner

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

runner = JobRunner()
BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    runner.start()
    yield
    runner.stop()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.mount("/downloads", StaticFiles(directory=str(OUTPUT_DIR)), name="downloads")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    jobs = db.list_jobs(limit=20)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "request": request,
            "jobs": jobs,
            "settings": settings,
            "running_statuses": [JobStatus.queued.value, JobStatus.running.value],
        },
    )


@app.post("/jobs")
async def create_job(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Envie um arquivo .xlsx")

    job_id = str(uuid.uuid4())
    safe_name = Path(file.filename).name
    input_path = UPLOAD_DIR / f"{job_id}_{safe_name}"

    contents = await file.read()
    input_path.write_bytes(contents)

    db.create_job(job_id=job_id, original_filename=safe_name, input_path=str(input_path))
    runner.enqueue(job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")

    if job["status"] in (JobStatus.completed.value, JobStatus.failed.value, JobStatus.cancelled.value):
        return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)

    runner.cancel(job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return templates.TemplateResponse(
        request,
        "job_detail.html",
        {
            "request": request,
            "job": job,
            "status_completed": JobStatus.completed.value,
            "status_failed": JobStatus.failed.value,
            "status_cancelled": JobStatus.cancelled.value,
            "running_statuses": [JobStatus.queued.value, JobStatus.running.value],
        },
    )


@app.get("/api/jobs/{job_id}", response_class=JSONResponse)
def job_status(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return job


@app.get("/jobs/{job_id}/download")
def download_processed_file(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    if job["status"] != JobStatus.completed.value or not job["output_path"]:
        raise HTTPException(status_code=409, detail="Arquivo ainda não está disponível")
    output_path = Path(job["output_path"])
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Arquivo processado não encontrado")
    return FileResponse(path=output_path, filename=output_path.name)
