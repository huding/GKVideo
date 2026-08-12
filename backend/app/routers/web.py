"""Browser-facing routes for the bundled web UI (no API key required)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from sqlalchemy import select, desc

from ..config import settings
from ..db import SessionLocal, Job
from ..schemas import GenerateRequest, JobOut
from ..service import create_job, retry_job, delete_job, delete_finished_jobs

router = APIRouter(prefix="/ui", tags=["web"])


@router.get("/config")
def ui_config():
    return {
        "vram_profile": settings.VRAM_PROFILE,
        "allowed_resolutions": settings.ALLOWED_RESOLUTIONS,
        "allowed_durations": settings.ALLOWED_DURATIONS,
        "max_frames": settings.MAX_FRAMES,
        "max_pixels": settings.MAX_PIXELS,
    }


@router.post("/text-to-video", response_model=JobOut)
def text_to_video(req: GenerateRequest):
    return _job(create_job(req, mode="text2video"))


@router.post("/image-to-video", response_model=JobOut)
def image_to_video(
    prompt: str = Form(...),
    negative_prompt: str = Form(default=""),
    width: int = Form(default=704),
    height: int = Form(default=512),
    frames: int = Form(default=121),
    fps: int = Form(default=24),
    steps: int = Form(default=8),
    cfg: float = Form(default=1.0),
    seed: int = Form(default=0),
    image: UploadFile = File(...),
):
    req = GenerateRequest(
        prompt=prompt,
        negative_prompt=negative_prompt or GenerateRequest.model_fields["negative_prompt"].default,
        width=width, height=height, frames=frames, fps=fps,
        steps=steps, cfg=cfg, seed=seed,
    )
    return _job(create_job(req, mode="image2video", image=image))


@router.get("/jobs/count")
def count_jobs():
    with SessionLocal() as s:
        return {"total": s.query(Job).count()}


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(limit: int = 20, offset: int = 0):
    with SessionLocal() as s:
        rows = s.scalars(
            select(Job).order_by(desc(Job.created_at)).offset(offset).limit(limit)
        ).all()
        return [JobOut.from_model(j) for j in rows]


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str):
    return _job(job_id)


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry(job_id: str):
    try:
        return _job(retry_job(job_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/jobs")
def cleanup_finished():
    """Remove all done/error jobs from the library."""
    count = delete_finished_jobs()
    return {"ok": True, "deleted": count}


@router.delete("/jobs/{job_id}")
def delete(job_id: str):
    try:
        delete_job(job_id)
        return {"ok": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _job(job_id: str) -> JobOut:
    with SessionLocal() as s:
        j = s.get(Job, job_id)
        if not j:
            raise HTTPException(status_code=404, detail="Job not found")
        return JobOut.from_model(j)
