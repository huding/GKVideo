from pathlib import Path

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .config import settings, STORAGE_DIR


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    negative_prompt: str = Field(
        default=(
            "blurry, oversaturated, pixelated, low resolution, grainy, distorted, "
            "noise, compression artifacts, watermark, text, logo, distorted sound"
        ),
        max_length=4000,
    )
    width: int = Field(default=settings.DEFAULT_WIDTH, ge=256, le=1280)
    height: int = Field(default=settings.DEFAULT_HEIGHT, ge=256, le=1280)
    frames: int = Field(default=settings.DEFAULT_FRAMES, ge=25, le=257)
    fps: int = Field(default=settings.DEFAULT_FPS, ge=8, le=30)
    steps: int = Field(default=settings.DEFAULT_STEPS, ge=1, le=40)
    cfg: float = Field(default=settings.DEFAULT_CFG, ge=1.0, le=10.0)
    seed: int = Field(default=0, ge=0, le=2**63 - 1)


class SimpleGenerateRequest(BaseModel):
    """Simple API params — same choices as the web UI; server derives width/height/frames/etc."""
    prompt: str = Field(..., min_length=1, max_length=4000)
    negative_prompt: str = Field(
        default=(
            "blurry, oversaturated, pixelated, low resolution, grainy, distorted, "
            "noise, compression artifacts, watermark, text, logo, distorted sound"
        ),
        max_length=4000,
    )
    aspect: Literal["16:9", "9:16", "1:1", "4:3"] = "16:9"
    resolution: Literal["480p", "720p", "1080p"] = "720p"
    duration: Literal[3, 5, 8] = 5
    seed: int = Field(default=0, ge=0, le=2**63 - 1)

    @field_validator("resolution")
    @classmethod
    def check_resolution(cls, v: str) -> str:
        if v not in settings.ALLOWED_RESOLUTIONS:
            allowed = ", ".join(settings.ALLOWED_RESOLUTIONS)
            raise ValueError(f"resolution '{v}' not allowed (allowed: {allowed})")
        return v

    @field_validator("duration")
    @classmethod
    def check_duration(cls, v: int) -> int:
        if v not in settings.ALLOWED_DURATIONS:
            allowed = ", ".join(str(x) for x in settings.ALLOWED_DURATIONS)
            raise ValueError(f"duration {v}s not allowed (allowed: {allowed}s)")
        return v


class JobOut(BaseModel):
    id: str
    mode: str
    status: str
    progress: float
    prompt: str
    error: Optional[str] = None
    video_url: Optional[str] = None
    thumb_url: Optional[str] = None
    ref_image_url: Optional[str] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    frames: Optional[int] = None
    fps: Optional[int] = None
    aspect: Optional[str] = None
    resolution: Optional[str] = None
    duration_sec: Optional[float] = None
    elapsed_sec: Optional[int] = None

    @staticmethod
    def from_model(j) -> "JobOut":
        from .job_meta import job_display_meta
        from .timeutil import to_vn_iso

        meta = job_display_meta(j)
        ref_image_url = None
        if j.image_path:
            p = Path(j.image_path)
            if p.is_file():
                try:
                    ref_image_url = f"/files/{p.resolve().relative_to(STORAGE_DIR.resolve()).as_posix()}"
                except ValueError:
                    pass
        return JobOut(
            id=j.id,
            mode=j.mode,
            status=j.status,
            progress=j.progress,
            prompt=j.prompt,
            error=j.error,
            video_url=f"/files/{j.output_path}" if j.output_path else None,
            thumb_url=f"/files/{j.thumb_path}" if j.thumb_path else None,
            ref_image_url=ref_image_url,
            created_at=to_vn_iso(j.created_at),
            started_at=to_vn_iso(meta["_started_dt"]),
            finished_at=to_vn_iso(meta["_finished_dt"]),
            width=meta["width"],
            height=meta["height"],
            frames=meta["frames"],
            fps=meta["fps"],
            aspect=meta["aspect"],
            resolution=meta["resolution"],
            duration_sec=meta["duration_sec"],
            elapsed_sec=meta["elapsed_sec"],
        )
