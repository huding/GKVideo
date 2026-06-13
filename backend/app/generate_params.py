"""Map simple UI-style params (aspect, resolution, duration) to full GenerateRequest."""
from __future__ import annotations

from .config import settings
from .schemas import GenerateRequest, SimpleGenerateRequest

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:3": (4, 3)}
RESOLUTIONS = {"480p": 480, "720p": 704, "1080p": 1024}
DURATIONS = {3: 73, 5: 121, 8: 193}
FPS = 24
STEPS = 8
CFG = 1.0


def snap32(n: float) -> int:
    return round(n / 32) * 32


def calc_dimensions(aspect: str, resolution: str) -> tuple[int, int]:
    aw, ah = ASPECTS[aspect]
    base = RESOLUTIONS[resolution]
    if aw >= ah:
        height = base
        width = base * aw / ah
    else:
        width = base
        height = base * ah / aw
    scale = min(1, 1280 / width, 1280 / height)
    width = snap32(width * scale)
    height = snap32(height * scale)
    return max(256, width), max(256, height)


def simple_to_generate(req: SimpleGenerateRequest) -> GenerateRequest:
    width, height = calc_dimensions(req.aspect, req.resolution)
    return GenerateRequest(
        prompt=req.prompt,
        negative_prompt=req.negative_prompt,
        width=width,
        height=height,
        frames=DURATIONS[req.duration],
        fps=FPS,
        steps=STEPS,
        cfg=CFG,
        seed=req.seed,
    )