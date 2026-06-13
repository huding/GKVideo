import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # /mnt/Tools/Web/GKVideo
STORAGE_DIR = BASE_DIR / "storage"
OUTPUTS_DIR = STORAGE_DIR / "outputs"
UPLOADS_DIR = STORAGE_DIR / "uploads"
THUMBS_DIR = STORAGE_DIR / "thumbnails"
FRONTEND_DIR = BASE_DIR / "frontend"

for d in (OUTPUTS_DIR, UPLOADS_DIR, THUMBS_DIR):
    d.mkdir(parents=True, exist_ok=True)


class Settings:
    # Server
    HOST = os.getenv("GKV_HOST", "0.0.0.0")
    PORT = int(os.getenv("GKV_PORT", "8100"))

    # ComfyUI backend
    COMFY_HOST = os.getenv("COMFY_HOST", "127.0.0.1")
    COMFY_PORT = int(os.getenv("COMFY_PORT", "8188"))

    @property
    def comfy_http(self) -> str:
        return f"http://{self.COMFY_HOST}:{self.COMFY_PORT}"

    @property
    def comfy_ws(self) -> str:
        return f"ws://{self.COMFY_HOST}:{self.COMFY_PORT}/ws"

    # Local ComfyUI input folder (same box as the API worker).
    COMFY_INPUT_DIR = Path(
        os.getenv("COMFY_INPUT_DIR", str(BASE_DIR / "ComfyUI" / "input"))
    )
    COMFY_OUTPUT_DIR = Path(
        os.getenv("COMFY_OUTPUT_DIR", str(BASE_DIR / "ComfyUI" / "output"))
    )

    # Auto-delete finished/queued jobs and their files after this many hours (0 = off).
    JOB_TTL_HOURS = int(os.getenv("GKV_JOB_TTL_HOURS", "24"))
    JOB_CLEANUP_INTERVAL_SECS = int(os.getenv("GKV_JOB_CLEANUP_INTERVAL_SECS", "3600"))

    # Database
    DB_URL = os.getenv("GKV_DB_URL", f"sqlite:///{BASE_DIR / 'gkvideo.db'}")

    # VRAM profile: safe | max-gpu | fp8-max (see scripts/profiles/*.env)
    VRAM_PROFILE = os.getenv("GKV_VRAM_PROFILE", "safe")
    # gguf = UnetLoaderGGUF + DualCLIPLoaderGGUF; safetensors = UNETLoader + DualCLIPLoader
    LOADER_MODE = os.getenv("GKV_LOADER_MODE", "gguf")

    # Model files (must exist inside ComfyUI/models/...).
    _DEFAULT_TRANSFORMER = (
        "ltx-2.3-22b-distilled_transformer_only_fp8_scaled.safetensors"
        if LOADER_MODE == "safetensors"
        else "LTX-2.3-distilled-Q3_K_S.gguf"
    )
    _DEFAULT_CLIP = (
        "gemma_3_12B_it_fp8_e4m3fn.safetensors"
        if LOADER_MODE == "safetensors"
        else "gemma-3-12b-it-Q3_K_M.gguf"
    )
    LTX_TRANSFORMER = os.getenv("LTX_TRANSFORMER", _DEFAULT_TRANSFORMER)
    LTX_CLIP_GEMMA = os.getenv("LTX_CLIP_GEMMA", _DEFAULT_CLIP)
    LTX_TEXT_PROJECTION = os.getenv(
        "LTX_TEXT_PROJECTION", "ltx-2.3_text_projection_bf16.safetensors"
    )
    LTX_VIDEO_VAE = os.getenv("LTX_VIDEO_VAE", "LTX23_video_vae_bf16.safetensors")
    LTX_AUDIO_VAE = os.getenv("LTX_AUDIO_VAE", "LTX23_audio_vae_bf16.safetensors")
    # Optional distilled LoRA (improves the few-step distilled output). Empty = off.
    LTX_LORA = os.getenv("LTX_LORA", "")
    LTX_LORA_STRENGTH = float(os.getenv("LTX_LORA_STRENGTH", "0.6"))

    # Generation defaults. The 22B fp8 transformer is offloaded to system RAM
    # (32GB) by ComfyUI smart memory; keep resolution modest on 16GB VRAM.
    DEFAULT_WIDTH = int(os.getenv("LTX_WIDTH", "704"))
    DEFAULT_HEIGHT = int(os.getenv("LTX_HEIGHT", "512"))
    DEFAULT_FRAMES = int(os.getenv("LTX_FRAMES", "121"))  # ~5s @ 24fps
    DEFAULT_FPS = int(os.getenv("LTX_FPS", "24"))
    DEFAULT_STEPS = int(os.getenv("LTX_STEPS", "8"))  # distilled = few steps
    DEFAULT_CFG = float(os.getenv("LTX_CFG", "1.0"))
    # image→video: lower = more motion, higher = closer to the reference still
    IMAGE2VIDEO_STRENGTH = float(os.getenv("LTX_IMAGE_STRENGTH", "0.78"))

    # Keep ComfyUI models loaded between jobs; unload after this many idle seconds.
    # Set to 0 to never auto-unload.
    MODEL_IDLE_UNLOAD_SECS = int(os.getenv("GKV_MODEL_IDLE_UNLOAD_SECS", "600"))

    # Pre-load LTX models when the backend starts (first job then skips cold start).
    MODEL_WARMUP_ON_START = os.getenv("GKV_MODEL_WARMUP_ON_START", "true").lower() in (
        "1",
        "true",
        "yes",
    )

    # Fixed API key for third-party integration (override via GKV_API_KEY).
    API_KEY = os.getenv("GKV_API_KEY", "gkv_dev")

    # Profile safety caps (stricter on max-gpu to avoid OOM on 16 GB cards)
    @staticmethod
    def _int(name: str, default: int) -> int:
        return int(os.getenv(name, str(default)))

    @property
    def MAX_FRAMES(self) -> int:
        d = 193 if self.VRAM_PROFILE in ("max-gpu", "fp8-max") else 257
        return self._int("GKV_MAX_FRAMES", d)

    @property
    def MAX_WIDTH(self) -> int:
        return self._int("GKV_MAX_WIDTH", 1280)

    @property
    def MAX_HEIGHT(self) -> int:
        return self._int("GKV_MAX_HEIGHT", 1280)

    @property
    def MAX_PIXELS(self) -> int:
        d = 880_640 if self.VRAM_PROFILE in ("max-gpu", "fp8-max") else 1_638_400
        return self._int("GKV_MAX_PIXELS", d)

    @property
    def ALLOWED_RESOLUTIONS(self) -> list[str]:
        raw = os.getenv(
            "GKV_ALLOWED_RESOLUTIONS",
            "480p,720p" if self.VRAM_PROFILE in ("max-gpu", "fp8-max") else "480p,720p,1080p",
        )
        return [x.strip() for x in raw.split(",") if x.strip()]

    @property
    def ALLOWED_DURATIONS(self) -> list[int]:
        raw = os.getenv(
            "GKV_ALLOWED_DURATIONS",
            "3,5,8" if self.VRAM_PROFILE in ("max-gpu", "fp8-max") else "3,5,8",
        )
        return [int(x.strip()) for x in raw.split(",") if x.strip()]


settings = Settings()
