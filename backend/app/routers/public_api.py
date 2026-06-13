"""Public REST API for third-party integration. All routes require an API key."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import ValidationError

from ..auth import require_api_key
from ..db import SessionLocal, Job
from ..generate_params import simple_to_generate
from ..schemas import SimpleGenerateRequest, JobOut
from ..service import create_job, delete_job

router = APIRouter(prefix="/api/v1", tags=["public"])


@router.post("/text-to-video", response_model=JobOut)
def text_to_video(req: SimpleGenerateRequest, _: None = Depends(require_api_key)):
    job_id = create_job(simple_to_generate(req), mode="text2video")
    return _job(job_id)


@router.post("/image-to-video", response_model=JobOut)
def image_to_video(
    prompt: str = Form(...),
    aspect: str = Form(default="16:9"),
    resolution: str = Form(default="720p"),
    duration: int = Form(default=5),
    negative_prompt: str = Form(default=""),
    seed: int = Form(default=0),
    image: UploadFile = File(...),
    _: None = Depends(require_api_key),
):
    try:
        req = SimpleGenerateRequest(
            prompt=prompt,
            negative_prompt=negative_prompt or SimpleGenerateRequest.model_fields["negative_prompt"].default,
            aspect=aspect,  # type: ignore[arg-type]
            resolution=resolution,  # type: ignore[arg-type]
            duration=duration,  # type: ignore[arg-type]
            seed=seed,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    job_id = create_job(simple_to_generate(req), mode="image2video", image=image)
    return _job(job_id)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: str, _: None = Depends(require_api_key)):
    return _job(job_id)


@router.delete("/jobs/{job_id}")
def remove_job(job_id: str, _: None = Depends(require_api_key)):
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