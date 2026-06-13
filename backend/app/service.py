"""Shared job-creation logic used by both the web UI and the public API."""
from __future__ import annotations

import json
import secrets
import shutil
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import select

from .cleanup import purge_storage_files
from .config import settings, UPLOADS_DIR
from .db import SessionLocal, Job, gen_job_id
from .schemas import GenerateRequest
from . import worker


def clamp_generate(req: GenerateRequest) -> GenerateRequest:
    """Enforce profile VRAM safety limits before queueing ComfyUI."""
    w = min(req.width, settings.MAX_WIDTH)
    h = min(req.height, settings.MAX_HEIGHT)
    frames = min(req.frames, settings.MAX_FRAMES)
    w -= w % 32
    h -= h % 32
    w = max(256, w)
    h = max(256, h)
    while w * h > settings.MAX_PIXELS and (w > 256 or h > 256):
        if w >= h and w > 256:
            w -= 32
        elif h > 256:
            h -= 32
        else:
            break
    data = req.model_dump()
    if w == data["width"] and h == data["height"] and frames == data["frames"]:
        return req
    data.update({"width": w, "height": h, "frames": frames})
    return GenerateRequest(**data)


def _params(req: GenerateRequest, *, image2video: bool = False) -> dict:
    req = clamp_generate(req)
    seed = req.seed
    if seed == 0:
        seed = secrets.randbelow(2**31 - 1) + 1
    out = {
        "width": req.width - (req.width % 32),
        "height": req.height - (req.height % 32),
        "frames": req.frames,
        "fps": req.fps,
        "steps": req.steps,
        "cfg": req.cfg,
        "seed": seed,
    }
    if image2video:
        out["image_strength"] = settings.IMAGE2VIDEO_STRENGTH
    return out


def create_job(
    req: GenerateRequest,
    mode: str,
    api_key_id: int | None = None,
    image: UploadFile | None = None,
) -> str:
    job_id = gen_job_id()
    image_path = None
    if mode == "image2video" and image is not None:
        ext = Path(image.filename or "ref.png").suffix or ".png"
        dest = UPLOADS_DIR / f"{job_id}{ext}"
        with open(dest, "wb") as f:
            f.write(image.file.read())
        image_path = str(dest)

    with SessionLocal() as s:
        job = Job(
            id=job_id,
            api_key_id=api_key_id,
            mode=mode,
            status="queued",
            prompt=req.prompt,
            negative_prompt=req.negative_prompt,
            params_json=json.dumps(_params(req, image2video=mode == "image2video")),
            image_path=image_path,
        )
        s.add(job)
        s.commit()

    worker.enqueue(job_id)
    return job_id


def retry_job(job_id: str) -> str:
    """Re-queue a failed or completed job with the same settings."""
    with SessionLocal() as s:
        old = s.get(Job, job_id)
        if not old:
            raise ValueError("Job not found")
        if old.status == "running":
            raise ValueError("Không thể thử lại job đang chạy")

        params = json.loads(old.params_json)
        if old.mode == "image2video":
            if not old.image_path or not Path(old.image_path).is_file():
                raise ValueError("Ảnh tham chiếu không còn, không thể thử lại")

        req = GenerateRequest(
            prompt=old.prompt,
            negative_prompt=old.negative_prompt,
            width=params["width"],
            height=params["height"],
            frames=params["frames"],
            fps=params["fps"],
            steps=params["steps"],
            cfg=params["cfg"],
            seed=0,  # new random seed on each retry
        )
        mode = old.mode
        api_key_id = old.api_key_id
        image_path = old.image_path

    new_id = gen_job_id()
    new_image_path = None
    if mode == "image2video" and image_path:
        src = Path(image_path)
        dest = UPLOADS_DIR / f"{new_id}{src.suffix}"
        shutil.copy2(src, dest)
        new_image_path = str(dest)

    with SessionLocal() as s:
        job = Job(
            id=new_id,
            api_key_id=api_key_id,
            mode=mode,
            status="queued",
            prompt=req.prompt,
            negative_prompt=req.negative_prompt,
            params_json=json.dumps(_params(req, image2video=mode == "image2video")),
            image_path=new_image_path,
        )
        s.add(job)
        s.commit()

    worker.enqueue(new_id)
    return new_id


def delete_job(job_id: str) -> None:
    """Remove a job record and its files from disk."""
    with SessionLocal() as s:
        job = s.get(Job, job_id)
        if not job:
            raise ValueError("Job not found")
        if job.status == "running":
            raise ValueError("Không thể hủy/xóa job đang chạy")
        # queued | done | error — queued jobs are removed before the worker claims them

        purge_storage_files(job)
        s.delete(job)
        s.commit()


def delete_finished_jobs() -> int:
    """Delete all completed or failed jobs (not queued/running)."""
    with SessionLocal() as s:
        rows = s.scalars(
            select(Job).where(Job.status.in_(["done", "error"]))
        ).all()
        if not rows:
            return 0
        for job in rows:
            purge_storage_files(job)
            s.delete(job)
        s.commit()
        return len(rows)
