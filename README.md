# GKVideo

Self-hosted **text-to-video** and **image-to-video** generation with **native audio**,
powered by **LTX-2.3 (22B distilled, fp8)** running on ComfyUI. Ships a web UI and a
public REST API for third-party integration.

Tuned for: Ubuntu/Zorin OS, i9-9900K, 32GB RAM, RTX 4060 Ti 16GB.

## Architecture

```
Browser UI ─┐
            ├─> FastAPI (port 8000) ──> single-GPU job worker ──HTTP/WS──> ComfyUI (port 8188) ──> RTX 4060 Ti
3rd-party ──┘        │                        │                                   │
 (API key)          SQLite (jobs, api_keys)   storage/outputs (mp4 + audio)       LTX-2.3 22B fp8 (offloaded to RAM)
```

- **FastAPI app** (`backend/`): web UI routes (`/ui/*`), public API (`/api/v1/*`),
  admin key management (`/admin/*`), serves files from `/files/*`.
- **Worker** (`backend/app/worker.py`): one job at a time (correct for a single GPU),
  builds the LTX graph, drives ComfyUI over HTTP+WebSocket, pulls the mp4, makes a thumbnail.
- **ComfyUI**: the actual inference engine. The 22B fp8 transformer + Gemma-3 encoder are
  offloaded to system RAM by ComfyUI's smart memory manager so the working set fits in 16GB VRAM.

## Why LTX-2.3 (and the native-audio variant)

LTX-2.3 generates video **with synchronized audio in a single pass** — no separate TTS/foley
step. The pipeline samples a joint audio+video latent (`LTXVConcatAVLatent`), then decodes the
two streams with separate VAEs (video VAE + audio VAE) and muxes them into one mp4.

The distilled fp8 transformer needs only ~8 sampling steps, which is what makes ~5s clips
practical on a 4060 Ti.

## Setup

```bash
# 1. Install ComfyUI + LTX custom nodes + PyTorch (CUDA 12.1) into ./ComfyUI/venv
scripts/install_comfyui.sh

# 2. Download the LTX-2.3 model set (~50GB) into ComfyUI/models/
scripts/download_models.sh

# 3. Start the inference engine (terminal 1)
scripts/start_comfyui.sh

# 4. Start the web app + API (terminal 2)
GKV_ADMIN_TOKEN="$(openssl rand -hex 24)" scripts/start_app.sh
```

Open http://localhost:8000 for the UI. API docs at http://localhost:8000/docs.

### Models downloaded

| File | Loader node | Purpose |
|------|-------------|---------|
| `diffusion_models/ltx-2.3-22b-distilled_transformer_only_fp8_scaled.safetensors` | UNETLoader | 22B distilled diffusion transformer (fp8) |
| `text_encoders/gemma_3_12B_it_fp8_e4m3fn.safetensors` | DualCLIPLoader #1 | Gemma-3 text encoder |
| `text_encoders/ltx-2.3_text_projection_bf16.safetensors` | DualCLIPLoader #2 | LTX text projection |
| `vae/LTX23_video_vae_bf16.safetensors` | VAELoader | Video decode |
| `vae/LTX23_audio_vae_bf16.safetensors` | VAELoader | Audio decode |

Override any path via env vars (see `backend/app/config.py`: `LTX_TRANSFORMER`, `LTX_CLIP_GEMMA`, etc.).

## Public API

Mint a key (needs `GKV_ADMIN_TOKEN`):

```bash
curl -X POST http://localhost:8000/admin/api-keys \
  -H "X-Admin-Token: $GKV_ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"partner-app"}'
# => {"id":1,"key":"gkv_...","name":"partner-app"}
```

Authenticate with `Authorization: Bearer <key>` **or** `X-API-Key: <key>`.

### Text → video

```bash
curl -X POST http://localhost:8000/api/v1/text-to-video \
  -H "Authorization: Bearer gkv_..." -H "Content-Type: application/json" \
  -d '{"prompt":"a cat astronaut floating in space, cinematic, soft music",
       "frames":121,"fps":24,"steps":8,"width":704,"height":512}'
# => {"id":"job_...","status":"queued", ...}
```

### Image → video (multipart)

```bash
curl -X POST http://localhost:8000/api/v1/image-to-video \
  -H "X-API-Key: gkv_..." \
  -F prompt="make this photo come alive, gentle camera push-in" \
  -F image=@ref.png -F frames=121
```

### Poll a job

```bash
curl http://localhost:8000/api/v1/jobs/job_xxx -H "X-API-Key: gkv_..."
# status: queued -> running (progress 0..1) -> done (video_url) | error
```

When `status` is `done`, `video_url` (e.g. `/files/outputs/job_xxx.mp4`) is the finished
clip **with audio**.

## Parameters

| Param | Default | Range | Note |
|-------|---------|-------|------|
| `prompt` | — | 1–4000 chars | required |
| `negative_prompt` | sensible default | | |
| `width` / `height` | 704 / 512 | 256–1280, snapped to /32 | higher = more VRAM/time |
| `frames` | 121 (~5s) | 25–257 | |
| `fps` | 24 | 8–30 | |
| `steps` | 8 | 1–40 | distilled needs few |
| `cfg` | 1.0 | 1–10 | distilled wants ~1.0 |
| `seed` | 0 (auto) | | |

## Notes

- The job worker runs **one generation at a time**. Concurrent requests queue — correct for a
  single GPU, since parallel jobs would thrash VRAM.
- The public API is **CORS-open** and key-gated. The web UI routes (`/ui/*`) are **not**
  key-gated — put this behind a reverse proxy / network boundary if exposing beyond localhost.
- `GKV_ADMIN_TOKEN` must be set to a strong secret before exposing the admin endpoint.
