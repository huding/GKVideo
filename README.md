# GKVideo

Dịch vụ **text-to-video** và **image-to-video** tự host, sinh **âm thanh gốc đồng bộ** trong một lần inference, dựa trên **LTX-2.3 (22B distilled)** chạy trên **ComfyUI**.

GKVideo gồm Web UI cho người dùng nội bộ, REST API cho tích hợp bên thứ ba, worker GPU một luồng, và bộ profile VRAM giúp chọn model/quant phù hợp phần cứng.

**Tham chiếu phần cứng khi phát triển:** Ubuntu/Zorin OS · i9-9900K · 32 GB RAM · RTX 4060 Ti 16 GB.

---

## Mục lục

- [Tính năng](#tính-năng)
- [Yêu cầu hệ thống](#yêu-cầu-hệ-thống)
- [Kiến trúc](#kiến-trúc)
- [Cài đặt nhanh](#cài-đặt-nhanh)
- [Cài đặt chi tiết](#cài-đặt-chi-tiết)
- [Chọn profile & model theo máy](#chọn-profile--model-theo-máy)
- [Chạy dịch vụ](#chạy-dịch-vụ)
- [Web UI](#web-ui)
- [Public API](#public-api)
- [Biến môi trường](#biến-môi-trường)
- [Xử lý sự cố](#xử-lý-sự-cố)
- [Cấu trúc thư mục](#cấu-trúc-thư-mục)

---

## Tính năng

| Tính năng | Mô tả |
|-----------|--------|
| Text → Video | Prompt văn bản → clip MP4 có âm thanh |
| Image → Video | Ảnh tham chiếu + prompt chuyển động |
| Âm thanh gốc | LTX-2.3 sinh audio+video trong một pass (không cần TTS riêng) |
| Web UI | Chọn tỉ lệ, độ phân giải, thời lượng; gallery job; hủy/retry |
| Public API | JSON đơn giản (`aspect`, `resolution`, `duration`) — giống UI |
| Hàng đợi GPU | Một job tại một thời điểm — phù hợp máy một GPU |
| Tự dọn dẹp | Job + file tự xóa sau TTL (mặc định 24 giờ) |
| Profile VRAM | `safe` / `max-gpu` / `fp8-max` — đổi model và giới hạn theo card |

---

## Yêu cầu hệ thống

### Phần cứng tối thiểu (khuyến nghị)

| Thành phần | Khuyến nghị | Ghi chú |
|------------|-------------|---------|
| GPU | NVIDIA ≥ 12 GB VRAM | RTX 4060 Ti 16 GB là baseline thực tế |
| RAM | ≥ 32 GB | Model 22B offload sang RAM qua ComfyUI smart memory |
| Disk | ≥ 80 GB trống | Model GGUF ~15–25 GB; fp8 safetensors thêm ~23 GB |
| Swap | 32–48 GB (tùy chọn) | Giúp ổn định khi peak RAM; xem `scripts/setup_swap.sh` |

### Phần mềm

- Ubuntu 22.04+ / Zorin OS / distro Linux tương đương
- Python 3.10+
- NVIDIA driver + CUDA (PyTorch cu121 được cài tự động)
- `ffmpeg` (thumbnail + mux video)
- `git`, `systemd` (user session) cho chạy nền

---

## Kiến trúc

```
Browser / 3rd-party app
        │
        ├─► FastAPI :8100  ──► Job worker (1 GPU) ──HTTP/WS──► ComfyUI :8188 ──► GPU
        │        │                    │
        │        └─ SQLite (jobs)      └─ storage/outputs/*.mp4
        │
        ├─ /ui/*        Web UI (không cần API key)
        ├─ /api/v1/*    Public API (API key)
        └─ /files/*     Video, thumbnail, ảnh upload
```

| Thành phần | Vai trò |
|------------|---------|
| `backend/` | FastAPI, worker, cleanup, ComfyUI client |
| `frontend/` | Web UI + trang API docs (`/api-docs`) |
| `ComfyUI/` | Inference engine (clone riêng, không commit git) |
| `scripts/` | Cài đặt, tải model, profile VRAM, systemd |
| `storage/` | Output, upload, thumbnail, log runtime |

Worker xây graph LTX (text2video / image2video), gửi ComfyUI qua HTTP + WebSocket, thu MP4, tạo thumbnail JPEG.

---

## Cài đặt nhanh

```bash
cd /path/to/GKVideo

# 1. ComfyUI + custom nodes + PyTorch CUDA
scripts/install_comfyui.sh

# 2. Tải model theo profile (mặc định: safe)
scripts/download_models.sh safe
# hoặc profile khác:
# scripts/download_models.sh max-gpu
# scripts/download_models.sh fp8-max

# 3. Cài systemd user service (một lần)
scripts/service.sh install

# 4. Chạy
systemctl --user start gkvideo
```

Mở trình duyệt:

- **Web UI:** http://localhost:8100
- **API docs (người đọc):** http://localhost:8100/api-docs
- **OpenAPI:** http://localhost:8100/docs

Kiểm tra sức khỏe:

```bash
curl http://localhost:8100/health
# {"status":"ok","comfyui":true}
```

---

## Cài đặt chi tiết

### Bước 1 — ComfyUI và custom nodes

```bash
scripts/install_comfyui.sh
```

Script sẽ:

1. Clone [ComfyUI](https://github.com/comfyanonymous/ComfyUI) vào `./ComfyUI/`
2. Tạo `ComfyUI/venv`, cài PyTorch **CUDA 12.1**
3. Cài custom nodes bắt buộc:
   - [ComfyUI-LTXVideo](https://github.com/Lightricks/ComfyUI-LTXVideo) — node LTX-2.3
   - [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite) — mux MP4 + audio
   - [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) — load model GGUF
   - ComfyUI-Manager (tiện bổ sung node thiếu)

Chạy lại script an toàn (idempotent).

### Bước 2 — Tải model

```bash
# Theo profile
scripts/download_models.sh safe      # Q3 GGUF — ổn định, VRAM thấp
scripts/download_models.sh max-gpu   # Q4 GGUF — cân bằng chất lượng/VRAM (mặc định env)
scripts/download_models.sh fp8-max   # fp8 safetensors — nhanh nhất nếu đủ VRAM+RAM

# Tải mọi biến thể (tốn dung lượng)
scripts/download_models.sh all
```

Model được đặt trong `ComfyUI/models/`:

| File | Thư mục | Dùng cho |
|------|---------|----------|
| `LTX-2.3-distilled-Q3_K_S.gguf` | `diffusion_models/` | Profile `safe` |
| `LTX-2.3-distilled-Q4_K_S.gguf` | `diffusion_models/` | Profile `max-gpu` |
| `ltx-2.3-22b-distilled_transformer_only_fp8_scaled.safetensors` | `diffusion_models/` | Profile `fp8-max` |
| `gemma-3-12b-it-Q3_K_M.gguf` | `text_encoders/` | `safe` |
| `gemma-3-12b-it-Q4_K_M.gguf` | `text_encoders/` | `max-gpu` |
| `gemma_3_12B_it_fp8_e4m3fn.safetensors` | `text_encoders/` | `fp8-max` |
| `ltx-2.3_text_projection_bf16.safetensors` | `text_encoders/` | Tất cả profile |
| `LTX23_video_vae_bf16.safetensors` | `vae/` | Tất cả |
| `LTX23_audio_vae_bf16.safetensors` | `vae/` | Tất cả |

Ghi đè tên file qua biến môi trường: `LTX_TRANSFORMER`, `LTX_CLIP_GEMMA`, `LTX_TEXT_PROJECTION`, `LTX_VIDEO_VAE`, `LTX_AUDIO_VAE` (xem `backend/app/config.py`).

### Bước 3 — Swap (tùy chọn, khuyến nghị 32 GB RAM)

Khi RAM đầy trong lúc offload model 22B, swap lớn giúp tránh OOM kill:

```bash
sudo bash scripts/setup_swap.sh   # mặc định 48 GB swapfile
```

### Bước 4 — Backend Python

Backend venv được tạo tự động lần đầu chạy (`scripts/run.sh app`). Có thể cài thủ công:

```bash
python3 -m venv backend/venv
source backend/venv/bin/activate
pip install -r backend/requirements.txt
```

### Bước 5 — Systemd (khuyến nghị production)

```bash
scripts/service.sh install
loginctl enable-linger $USER    # giữ service sau logout (tùy chọn)
```

---

## Chọn profile & model theo máy

Profile được chọn qua `GKV_VRAM_PROFILE` trong `scripts/gkvideo-env.sh` (mặc định: **`max-gpu`**). Mỗi profile load file `scripts/profiles/<tên>.env`.

### So sánh profile

| Profile | Transformer | Text encoder | VRAM peak* | Chất lượng | Tốc độ | Phù hợp |
|---------|-------------|--------------|------------|------------|--------|---------|
| **safe** | Q3_K_S GGUF | Q3_K_M GGUF | ~8–10 GB | Ổn | Chậm hơn | Máy yếu, ưu tiên ổn định |
| **max-gpu** | Q4_K_S GGUF | Q4_K_M GGUF | ~12–14 GB | Tốt | Cân bằng | **RTX 4060 Ti 16 GB (khuyến nghị)** |
| **fp8-max** | fp8 safetensors | Gemma fp8 | ~14–16 GB | Cao nhất | Nhanh nhất | Đã tải fp8, RAM/VRAM đủ |

\* Ước lượng khi sampling; ComfyUI stream weight qua RAM nên cần đủ system RAM.

### Giới hạn generation theo profile

| Profile | Resolution UI/API | Thời lượng | Max frames | Ghi chú |
|---------|-------------------|------------|------------|---------|
| `safe` | 480p, 720p, 1080p | 3, 5, 8 giây | 257 | Backend clamp pixel nếu vượt `GKV_MAX_PIXELS` |
| `max-gpu` | 480p, 720p | 3, 5, 8 giây | 193 | Không 1080p — tránh OOM trên 16 GB |
| `fp8-max` | 480p, 720p | 3, 5, 8 giây | 193 | `--highvram`, không dùng `--gpu-only` |

### Đổi profile

**Cách 1 — Sửa mặc định (khuyến nghị):**

```bash
# scripts/gkvideo-env.sh
export GKV_VRAM_PROFILE="${GKV_VRAM_PROFILE:-max-gpu}"   # đổi safe | max-gpu | fp8-max
```

**Cách 2 — Một lần chạy:**

```bash
GKV_VRAM_PROFILE=safe systemctl --user restart gkvideo
```

**Cách 3 — Override từng biến** trong `scripts/profiles/*.env` hoặc export trước khi start.

Sau khi đổi profile, đảm bảo đã tải đúng model:

```bash
scripts/download_models.sh max-gpu
systemctl --user restart gkvideo
```

### Hướng dẫn chọn theo GPU

| GPU VRAM | Profile khuyến nghị | Model | Lưu ý |
|----------|---------------------|-------|-------|
| 8–12 GB | `safe` | Q3 GGUF | Giữ 480p/720p, clip ngắn (3–5s) |
| 16 GB | `max-gpu` | Q4 GGUF | Cấu hình mặc định của project |
| 16 GB + 32 GB RAM + đã tải fp8 | `fp8-max` | fp8 safetensors | Nhanh nhất; cần `download_models.sh fp8-max` |
| 24 GB+ | Có thể `fp8-max` + nới `GKV_ALLOWED_RESOLUTIONS` | fp8 hoặc Q4 | Tự tăng `GKV_MAX_PIXELS`, thêm `1080p` trong profile env |

### Loader mode

| `GKV_LOADER_MODE` | Node ComfyUI | Khi nào dùng |
|-------------------|--------------|--------------|
| `gguf` | UnetLoaderGGUF + DualCLIPLoaderGGUF | Profile `safe`, `max-gpu` |
| `safetensors` | UNETLoader + DualCLIPLoader | Profile `fp8-max` |

### Tùy chỉnh nâng cao

```bash
# Đổi tên file model (nếu tự đặt symlink)
export LTX_TRANSFORMER=my-custom-transformer.gguf
export LTX_CLIP_GEMMA=my-gemma.gguf

# Image→video: độ bám ảnh (thấp = nhiều chuyển động)
export LTX_IMAGE_STRENGTH=0.78

# ComfyUI thêm flag (theo profile)
export COMFY_EXTRA_ARGS="--reserve-vram 1.5"

# Giữ model nạp sẵn giữa các job (0 = không auto-unload)
export GKV_MODEL_IDLE_UNLOAD_SECS=0
export GKV_MODEL_WARMUP_ON_START=true
```

---

## Chạy dịch vụ

### Systemd (khuyến nghị)

```bash
systemctl --user start gkvideo      # bật ComfyUI + API
systemctl --user stop gkvideo       # tắt
systemctl --user restart gkvideo    # sau đổi profile/env
systemctl --user status gkvideo

# Log
journalctl --user -u gkvideo-comfyui -u gkvideo-app -f
tail -f storage/logs/comfyui.log storage/logs/app.log
```

### Chạy thủ công (debug)

```bash
# Terminal 1 — ComfyUI
scripts/run.sh comfyui

# Terminal 2 — API + Web UI
scripts/run.sh app
```

### Cổng mặc định

| Dịch vụ | Cổng | Biến đổi |
|---------|------|----------|
| GKVideo (FastAPI) | **8100** | `GKV_PORT` |
| ComfyUI | **8188** | `COMFY_PORT` |

---

## Web UI

Truy cập http://localhost:8100

- **Text / Image mode** — prompt, ảnh tham chiếu (i2v)
- **Tỉ lệ:** `16:9`, `9:16`, `1:1`, `4:3`
- **Độ phân giải:** `480p`, `720p`, `1080p` (tùy profile)
- **Thời lượng:** 3 / 5 / 8 giây → server tự tính `width`, `height`, `frames`, `fps=24`, `steps=8`
- **Gallery** — xem tiến độ, hủy job `queued`, retry, xóa hàng loạt
- **Thời gian xử lý** — chỉ tính từ lúc job **bắt đầu chạy GPU** đến khi xong (không tính chờ hàng)

Route nội bộ (`/ui/*`) **không** yêu cầu API key. Không expose ra internet nếu không có reverse proxy / firewall.

---

## Public API

Tài liệu đầy đủ: http://localhost:8100/api-docs

### Xác thực

API key cố định mặc định: **`gkv_dev`**

```http
Authorization: Bearer gkv_dev
# hoặc
X-API-Key: gkv_dev
```

Đổi key: `export GKV_API_KEY=your-secret` trước khi start.

### Tham số đơn giản (giống Web UI)

| Param | Mặc định | Giá trị |
|-------|----------|---------|
| `prompt` | — | Bắt buộc, 1–4000 ký tự |
| `aspect` | `16:9` | `16:9`, `9:16`, `1:1`, `4:3` |
| `resolution` | `720p` | `480p`, `720p`, `1080p`* |
| `duration` | `5` | `3`, `5`, `8` (giây) |
| `negative_prompt` | có sẵn server | Tùy chọn |
| `seed` | `0` | `0` = random mỗi job |

\* `1080p` có thể bị tắt theo profile — gọi `GET /ui/config` để xem `allowed_resolutions`.

### Ví dụ

**Text → Video**

```bash
curl -X POST http://localhost:8100/api/v1/text-to-video \
  -H "Authorization: Bearer gkv_dev" \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Ocean waves at golden hour, cinematic, ambient sound",
    "aspect": "16:9",
    "resolution": "720p",
    "duration": 5
  }'
```

**Image → Video**

```bash
curl -X POST http://localhost:8100/api/v1/image-to-video \
  -H "X-API-Key: gkv_dev" \
  -F "prompt=Natural lifelike motion, preserve face" \
  -F "image=@photo.jpg" \
  -F "aspect=9:16" \
  -F "duration=8"
```

**Poll job**

```bash
curl http://localhost:8100/api/v1/jobs/job_xxxxxxxx \
  -H "Authorization: Bearer gkv_dev"
```

Luồng trạng thái: `queued` → `running` (`progress` 0.0–1.0) → `done` (`video_url`) hoặc `error`.

URL video đầy đủ: `http://localhost:8100` + `video_url` (ví dụ `/files/outputs/job_xxx.mp4`).

---

## Biến môi trường

### Server & API

| Biến | Mặc định | Mô tả |
|------|----------|-------|
| `GKV_PORT` | `8100` | Cổng Web UI + API |
| `GKV_HOST` | `0.0.0.0` | Bind address |
| `GKV_API_KEY` | `gkv_dev` | API key public API |
| `GKV_DB_URL` | `sqlite:///gkvideo.db` | Database jobs |
| `GKV_JOB_TTL_HOURS` | `24` | TTL job + file (`0` = tắt) |

### ComfyUI

| Biến | Mặc định | Mô tả |
|------|----------|-------|
| `COMFY_HOST` | `127.0.0.1` | Host ComfyUI |
| `COMFY_PORT` | `8188` | Cổng ComfyUI |
| `COMFY_EXTRA_ARGS` | theo profile | Flag thêm cho `main.py` |
| `COMFY_INPUT_DIR` | `ComfyUI/input` | Upload ảnh i2v |
| `COMFY_OUTPUT_DIR` | `ComfyUI/output` | Output tạm ComfyUI |

### Profile & giới hạn

| Biến | Mô tả |
|------|-------|
| `GKV_VRAM_PROFILE` | `safe` \| `max-gpu` \| `fp8-max` |
| `GKV_LOADER_MODE` | `gguf` \| `safetensors` |
| `GKV_MAX_FRAMES` | Số frame tối đa |
| `GKV_MAX_PIXELS` | width×height tối đa |
| `GKV_ALLOWED_RESOLUTIONS` | CSV: `480p,720p` |
| `GKV_ALLOWED_DURATIONS` | CSV giây: `3,5,8` |

### Model (ghi đè tên file)

| Biến | Mô tả |
|------|-------|
| `LTX_TRANSFORMER` | Diffusion model |
| `LTX_CLIP_GEMMA` | Gemma text encoder |
| `LTX_TEXT_PROJECTION` | Text projection |
| `LTX_VIDEO_VAE` / `LTX_AUDIO_VAE` | VAE decode |
| `LTX_LORA` / `LTX_LORA_STRENGTH` | LoRA distilled (tùy chọn) |
| `LTX_IMAGE_STRENGTH` | Độ bám ảnh i2v (mặc định `0.78`) |

### Hiệu năng

| Biến | Mặc định | Mô tả |
|------|----------|-------|
| `GKV_MODEL_WARMUP_ON_START` | `true` | Preload model khi start |
| `GKV_MODEL_IDLE_UNLOAD_SECS` | `600` / `0` theo profile | Auto-unload khi idle |

Tất cả biến trên có thể đặt trong `scripts/gkvideo-env.sh` hoặc `scripts/profiles/*.env`.

---

## Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|-------------|------------------------|------------|
| `/health` → `comfyui: false` | ComfyUI chưa chạy | `systemctl --user start gkvideo` hoặc `scripts/run.sh comfyui` |
| OOM GPU / CUDA out of memory | Profile quá nặng, 1080p dài | Chuyển `safe`, giảm resolution/duration, tăng `--reserve-vram` |
| OOM RAM / process killed | RAM 16 GB + model 22B | Tăng swap (`setup_swap.sh`), dùng Q3 thay Q4 |
| Job `error`: model missing | Chưa tải đúng profile | `scripts/download_models.sh <profile>` |
| Q4 không có, fallback Q3 | File Q4 chưa tải | `run.sh` tự fallback; hoặc tải Q4 / đổi profile |
| Job kẹt `queued` lâu | Worker bận 1 job khác | Bình thường — hàng đợi tuần tự |
| Không hủy được job | Job đang `running` | Chờ xong hoặc restart service |
| Port 8100 bận | Dịch vụ khác | `GKV_PORT=8101 systemctl --user restart gkvideo` |

Log hữu ích:

```bash
journalctl --user -u gkvideo-comfyui -n 100 --no-pager
journalctl --user -u gkvideo-app -n 100 --no-pager
```

---

## Cấu trúc thư mục

```
GKVideo/
├── backend/
│   ├── app/              # FastAPI, worker, ComfyUI client, workflows
│   └── requirements.txt
├── frontend/             # Web UI + docs.html
├── scripts/
│   ├── profiles/         # safe.env, max-gpu.env, fp8-max.env
│   ├── systemd/          # Unit files (template)
│   ├── install_comfyui.sh
│   ├── download_models.sh / .py
│   ├── run.sh            # comfyui | app
│   ├── service.sh        # systemd install
│   └── gkvideo-env.sh    # Env chung (profile, port, API key)
├── storage/              # Runtime (gitignore nội dung)
├── ComfyUI/              # Clone local (gitignore)
└── gkvideo.db            # SQLite (gitignore)
```

---

## Ghi chú vận hành

- **Một GPU, một job:** Không gửi hàng chục request song song — chúng xếp hàng, thời gian chờ tăng tuyến tính.
- **Bảo mật:** Đổi `GKV_API_KEY` khi expose ra LAN/internet; đặt reverse proxy HTTPS; chặn `/ui/*` nếu chỉ cần API.
- **ComfyUI không trong git:** Sau clone repo, bắt buộc chạy `install_comfyui.sh` + `download_models.sh`.
- **LTX distilled:** Giữ `steps=8`, `cfg=1.0` — đủ cho model distilled, không cần tăng steps.

---

## Tài liệu thêm

- API tích hợp (tiếng Việt): `/api-docs`
- OpenAPI / Swagger: `/docs`
- Model LTX-2.3: [Kijai/LTX2.3_comfy](https://huggingface.co/Kijai/LTX2.3_comfy) · [QuantStack GGUF](https://huggingface.co/QuantStack/LTX-2.3-GGUF)