"""Background cleanup: TTL job expiry, ComfyUI artifacts, orphan files."""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from .config import settings, STORAGE_DIR, OUTPUTS_DIR, UPLOADS_DIR, THUMBS_DIR
from .db import SessionLocal, Job

_log = logging.getLogger(__name__)

_thread: threading.Thread | None = None
_stop = threading.Event()


def comfy_output_gkv_dir() -> Path:
    return settings.COMFY_OUTPUT_DIR / "gkv"


def purge_comfy_artifacts(job_id: str, image_path: str | None = None) -> None:
    """Remove ComfyUI output/input files tied to a job."""
    gkv = comfy_output_gkv_dir()
    if gkv.is_dir():
        for f in gkv.iterdir():
            if f.is_file() and f.name.startswith(job_id):
                f.unlink(missing_ok=True)

    if image_path:
        name = Path(image_path).name
        comfy_in = settings.COMFY_INPUT_DIR / name
        if comfy_in.is_file():
            comfy_in.unlink(missing_ok=True)


def purge_storage_files(job: Job) -> None:
    """Delete GKVideo storage artifacts for a job."""
    for rel in (job.output_path, job.thumb_path):
        if rel:
            p = STORAGE_DIR / rel
            if p.is_file():
                p.unlink(missing_ok=True)
    if job.image_path:
        Path(job.image_path).unlink(missing_ok=True)
    purge_comfy_artifacts(job.id, job.image_path)


def _job_expired(job: Job, cutoff: datetime) -> bool:
    if job.status == "running":
        return False
    ref = job.finished_at or job.created_at
    return ref is not None and ref < cutoff


def delete_expired_jobs() -> int:
    """Delete non-running jobs older than JOB_TTL_HOURS."""
    cutoff = datetime.utcnow() - timedelta(hours=settings.JOB_TTL_HOURS)
    with SessionLocal() as s:
        rows = s.scalars(select(Job).where(Job.status != "running")).all()
        expired = [j for j in rows if _job_expired(j, cutoff)]
        if not expired:
            return 0
        for job in expired:
            purge_storage_files(job)
            s.delete(job)
        s.commit()
        return len(expired)


def purge_orphan_files() -> int:
    """Remove on-disk files not referenced by any job record."""
    with SessionLocal() as s:
        jobs = list(s.scalars(select(Job)).all())

    active_outputs = {j.output_path for j in jobs if j.output_path}
    active_thumbs = {j.thumb_path for j in jobs if j.thumb_path}
    active_upload_names = {Path(j.image_path).name for j in jobs if j.image_path}
    active_ids = {j.id for j in jobs}
    removed = 0

    for d, active_rel in (
        (OUTPUTS_DIR, active_outputs),
        (THUMBS_DIR, active_thumbs),
    ):
        if not d.is_dir():
            continue
        prefix = d.name  # outputs | thumbnails
        for f in d.iterdir():
            if not f.is_file():
                continue
            rel = f"{prefix}/{f.name}"
            if rel not in active_rel:
                f.unlink(missing_ok=True)
                removed += 1

    if UPLOADS_DIR.is_dir():
        for f in UPLOADS_DIR.iterdir():
            if f.is_file() and f.name not in active_upload_names:
                f.unlink(missing_ok=True)
                removed += 1

    gkv = comfy_output_gkv_dir()
    if gkv.is_dir():
        for f in gkv.iterdir():
            if not f.is_file():
                continue
            if not any(f.name.startswith(jid) for jid in active_ids):
                if f.name.startswith("job_"):
                    f.unlink(missing_ok=True)
                    removed += 1

    if settings.COMFY_INPUT_DIR.is_dir():
        for f in settings.COMFY_INPUT_DIR.glob("job_*"):
            if f.is_file() and f.name not in active_upload_names:
                f.unlink(missing_ok=True)
                removed += 1

    return removed


def run_cleanup_cycle() -> tuple[int, int]:
    expired = delete_expired_jobs()
    orphans = purge_orphan_files()
    if expired or orphans:
        _log.info("cleanup: expired_jobs=%s orphan_files=%s", expired, orphans)
    return expired, orphans


def _loop():
    while not _stop.is_set():
        try:
            run_cleanup_cycle()
        except Exception:  # noqa: BLE001
            _log.exception("cleanup cycle failed")
        _stop.wait(settings.JOB_CLEANUP_INTERVAL_SECS)


def start_cleanup_worker():
    global _thread
    if settings.JOB_TTL_HOURS <= 0:
        _log.info("job TTL cleanup disabled (JOB_TTL_HOURS=%s)", settings.JOB_TTL_HOURS)
        return
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="gkv-cleanup")
    _thread.start()
    try:
        run_cleanup_cycle()
    except Exception:  # noqa: BLE001
        _log.exception("initial cleanup failed")
    _log.info(
        "cleanup worker started (ttl=%sh, interval=%ss)",
        settings.JOB_TTL_HOURS,
        settings.JOB_CLEANUP_INTERVAL_SECS,
    )