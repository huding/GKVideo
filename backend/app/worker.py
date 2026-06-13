"""Single background worker that drains the job queue and drives ComfyUI.

Runs one job at a time, which is correct for a single-GPU box: parallel
video jobs would just thrash VRAM. Queued jobs wait their turn.
"""
from __future__ import annotations

import json
import queue
import subprocess
import threading
from pathlib import Path

from .config import settings, BASE_DIR
from .timeutil import utc_now
from .db import SessionLocal, Job
from . import comfy_client
from . import model_keeper
from .workflows import ltx

_job_queue: "queue.Queue[str]" = queue.Queue()
_worker_started = False


def enqueue(job_id: str):
    model_keeper.touch()
    _job_queue.put(job_id)


def _update(job_id: str, **fields):
    with SessionLocal() as s:
        job = s.get(Job, job_id)
        if not job:
            return
        for k, v in fields.items():
            setattr(job, k, v)
        s.commit()


def _make_thumbnail(video_rel: str, job_id: str) -> str | None:
    src = BASE_DIR / "storage" / video_rel
    dest = BASE_DIR / "storage" / "thumbnails" / f"{job_id}.jpg"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(src), "-vframes", "1", "-q:v", "3", str(dest)],
            check=True,
            capture_output=True,
            timeout=60,
        )
        return f"thumbnails/{dest.name}"
    except Exception:
        return None


def _try_claim(job_id: str) -> bool:
    """Mark a queued job as running. Returns False if it was cancelled/deleted."""
    with SessionLocal() as s:
        job = s.get(Job, job_id)
        if not job or job.status != "queued":
            return False
        job.status = "running"
        job.progress = 0.02
        job.started_at = utc_now().replace(tzinfo=None)
        s.commit()
        return True


def _process(job_id: str):
    with SessionLocal() as s:
        job = s.get(Job, job_id)
        if not job:
            return
        mode = job.mode
        prompt = job.prompt
        negative = job.negative_prompt
        params = json.loads(job.params_json)
        image_path = job.image_path

    model_keeper.touch()

    try:
        if not comfy_client.is_alive():
            raise RuntimeError(
                "ComfyUI backend is not reachable. Start it with scripts/start_comfyui.sh"
            )

        params["filename_prefix"] = f"gkv/{job_id}"
        if mode == "image2video":
            if not image_path:
                raise RuntimeError("image2video job missing reference image")
            comfy_name = comfy_client.upload_image(image_path)
            graph = ltx.build_image2video(prompt, negative, comfy_name, params)
        else:
            graph = ltx.build_text2video(prompt, negative, params)

        def on_progress(frac: float):
            _update(job_id, progress=round(frac, 3))

        prompt_id = comfy_client.run_and_wait(graph, on_progress=on_progress)
        _update(job_id, comfy_prompt_id=prompt_id, progress=0.99)

        out_rel, _ = comfy_client.collect_output(prompt_id, job_id)
        thumb_rel = _make_thumbnail(out_rel, job_id)
        _update(
            job_id,
            status="done",
            progress=1.0,
            output_path=out_rel,
            thumb_path=thumb_rel,
            finished_at=utc_now().replace(tzinfo=None),
        )
    except Exception as e:  # noqa: BLE001 - surface any failure to the job record
        _update(job_id, status="error", error=str(e), finished_at=utc_now().replace(tzinfo=None))


def _pending_job_count() -> int:
    with SessionLocal() as s:
        return (
            s.query(Job)
            .filter(Job.status.in_(["queued", "running"]))
            .count()
        )


def _on_job_finished():
    model_keeper.schedule_unload_if_idle(
        _job_queue.empty(),
        _pending_job_count(),
    )


def _loop():
    while True:
        job_id = _job_queue.get()
        try:
            if _try_claim(job_id):
                _process(job_id)
        finally:
            _job_queue.task_done()
            _on_job_finished()


def start_worker():
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    # Re-enqueue any jobs left queued/running from a previous run.
    with SessionLocal() as s:
        stale = s.query(Job).filter(Job.status.in_(["queued", "running"])).all()
        for j in stale:
            j.status = "queued"
            j.progress = 0.0
            j.error = None
        s.commit()
        ids = [j.id for j in stale]
    for jid in ids:
        _job_queue.put(jid)
    if ids:
        model_keeper.touch()
    threading.Thread(target=_loop, daemon=True, name="gkv-worker").start()
    model_keeper.start_warmup(has_pending_jobs=bool(ids))
