"""Derive display metadata from stored job generation params."""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

from .timeutil import utc_now

_ASPECTS = ((16 / 9, "16:9"), (9 / 16, "9:16"), (1.0, "1:1"), (4 / 3, "4:3"))


def _parse_params(params_json: str) -> dict[str, Any]:
    try:
        return json.loads(params_json or "{}")
    except json.JSONDecodeError:
        return {}


def infer_aspect(width: int, height: int) -> str | None:
    if not width or not height:
        return None
    ratio = width / height
    best = min(_ASPECTS, key=lambda item: abs(math.log(ratio) - math.log(item[0])))
    return best[1]


def infer_resolution(width: int, height: int) -> str | None:
    if not width or not height:
        return None
    edge = min(width, height)
    if edge <= 500:
        return "480p"
    if edge <= 720:
        return "720p"
    return "1080p"


def duration_sec(frames: int, fps: int) -> float | None:
    if not frames or not fps:
        return None
    return round(frames / fps, 1)


def job_display_meta(job) -> dict[str, Any]:
    p = _parse_params(job.params_json)
    width = int(p.get("width") or 0)
    height = int(p.get("height") or 0)
    frames = int(p.get("frames") or 0)
    fps = int(p.get("fps") or 0)
    dur = duration_sec(frames, fps)

    finished = job.finished_at
    if not finished and job.status in ("done", "error"):
        finished = job.updated_at

    def _as_utc(dt: datetime | None) -> datetime | None:
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    started_utc = _as_utc(job.started_at)
    finished_utc = _as_utc(finished)

    # Processing time only: from first GPU run until done/error (excludes queue wait).
    elapsed_sec = None
    if started_utc and job.status == "running":
        elapsed_sec = max(0, int((utc_now() - started_utc).total_seconds()))
    elif started_utc and finished_utc and job.status in ("done", "error"):
        elapsed_sec = max(0, int((finished_utc - started_utc).total_seconds()))

    return {
        "width": width or None,
        "height": height or None,
        "frames": frames or None,
        "fps": fps or None,
        "aspect": infer_aspect(width, height),
        "resolution": infer_resolution(width, height),
        "duration_sec": dur,
        "_started_dt": job.started_at,
        "_finished_dt": finished,
        "elapsed_sec": elapsed_sec,
    }