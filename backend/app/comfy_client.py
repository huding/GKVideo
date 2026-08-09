"""Thin client for talking to a running ComfyUI instance over HTTP + WebSocket."""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

import requests
import websocket  # websocket-client

from .config import settings, OUTPUTS_DIR, THUMBS_DIR

CLIENT_ID = uuid.uuid4().hex


def _http_error(r: requests.Response, action: str) -> RuntimeError:
    detail = r.text[:2000]
    try:
        body = r.json()
        if "node_errors" in body:
            detail = json.dumps(body["node_errors"], ensure_ascii=False)[:2000]
        elif "error" in body:
            detail = json.dumps(body["error"], ensure_ascii=False)[:2000]
    except Exception:
        pass
    return RuntimeError(f"ComfyUI {action} failed ({r.status_code}): {detail}")


def queue_prompt(graph: dict, client_id: str | None = None) -> str:
    cid = client_id or CLIENT_ID
    payload = {"prompt": graph, "client_id": cid}
    r = requests.post(f"{settings.comfy_http}/prompt", json=payload, timeout=30)
    if not r.ok:
        raise _http_error(r, "prompt")
    return r.json()["prompt_id"]


def get_history(prompt_id: str) -> dict:
    r = requests.get(f"{settings.comfy_http}/history/{prompt_id}", timeout=30)
    r.raise_for_status()
    return r.json()


def _normalize_ref_image(src: Path, dest: Path) -> None:
    """Re-encode to baseline RGB JPEG.

    Progressive/JFIF multi-scan files are decoded by ComfyUI LoadImage via PyAV
    as multiple frames of different sizes (e.g. 1440x1800 then 720x900), which
    crashes with: stack expects each tensor to be equal size.
    """
    from PIL import Image, ImageOps

    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im.convert("RGB").save(dest, format="JPEG", quality=95, optimize=True, progressive=False)


def upload_image(local_path: str) -> str:
    """Stage a reference image in ComfyUI's input folder. Returns its filename."""
    p = Path(local_path)
    if not p.is_file():
        raise FileNotFoundError(f"Reference image not found: {p}")

    dest_dir = settings.COMFY_INPUT_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{p.stem}.jpg"
    try:
        _normalize_ref_image(p, dest)
    except Exception:
        # Fallback: raw copy (non-image or pillow missing) — may still fail in ComfyUI.
        dest = dest_dir / p.name
        shutil.copy2(p, dest)

    if not dest.is_file() or dest.stat().st_size == 0:
        raise RuntimeError(f"Failed to stage reference image in ComfyUI input: {dest}")

    # Keep HTTP upload as a secondary sync path for setups where input is remote.
    try:
        content = dest.read_bytes()
        files = {"image": (dest.name, content, "image/jpeg")}
        data = {"overwrite": "true"}
        r = requests.post(
            f"{settings.comfy_http}/upload/image", files=files, data=data, timeout=60
        )
        if r.ok:
            return r.json().get("name", dest.name)
    except Exception:
        pass

    return dest.name


def is_alive() -> bool:
    try:
        requests.get(f"{settings.comfy_http}/system_stats", timeout=5)
        return True
    except Exception:
        return False


def free_memory(unload_models: bool = True) -> None:
    """Ask ComfyUI to drop cached node outputs and unload models from VRAM."""
    r = requests.post(
        f"{settings.comfy_http}/free",
        json={"unload_models": unload_models, "free_memory": True},
        timeout=30,
    )
    if not r.ok:
        raise _http_error(r, "free")


def run_and_wait(graph: dict, on_progress=None, client_id: str | None = None) -> str:
    """Queue a graph, stream progress over WS, return the prompt_id when done.

    on_progress(fraction: float) is called with 0..1 across the full pipeline:
      ~2–14%  prep (model cache hit, CLIP encode, latents — no sampler ticks yet)
      ~14–92% sampling steps (ComfyUI progress events)
      ~93%+   decode / mux (after sampler finishes)
    Raises RuntimeError on execution error.
    """
    cid = client_id or uuid.uuid4().hex
    ws = websocket.WebSocket()
    ws.connect(f"{settings.comfy_ws}?clientId={cid}", timeout=600)
    prompt_id = queue_prompt(graph, client_id=cid)

    prep_nodes = 0
    sampling_seen = False

    def _prep_progress() -> float:
        # Ramp slowly during pre-sampler nodes so UI doesn't sit at 1% for a minute.
        return round(0.02 + min(0.12, prep_nodes * 0.008), 3)

    try:
        while True:
            msg = ws.recv()
            if isinstance(msg, (bytes, bytearray)):
                continue
            data = json.loads(msg)
            mtype = data.get("type")
            d = data.get("data", {})
            pid = d.get("prompt_id")

            if mtype == "progress" and on_progress and pid == prompt_id:
                sampling_seen = True
                maxv = d.get("max") or 1
                sample_frac = min(1.0, d.get("value", 0) / maxv)
                on_progress(round(0.14 + 0.78 * sample_frac, 3))
            elif mtype == "execution_error" and pid == prompt_id:
                raise RuntimeError(d.get("exception_message", "ComfyUI execution error"))
            elif mtype == "executing" and pid == prompt_id:
                node = d.get("node")
                if node is None:
                    if on_progress:
                        on_progress(0.93)
                    break
                prep_nodes += 1
                if on_progress and not sampling_seen:
                    on_progress(_prep_progress())
    finally:
        ws.close()
    return prompt_id


def collect_output(prompt_id: str, job_id: str) -> tuple[str, str | None]:
    """Pull the produced video out of ComfyUI history into our storage.

    Returns (output_relpath, thumb_relpath|None) relative to storage dir.
    """
    hist = get_history(prompt_id).get(prompt_id, {})
    outputs = hist.get("outputs", {})
    video_info = None
    for node_out in outputs.values():
        for key in ("gifs", "videos", "images"):
            if key in node_out and node_out[key]:
                cand = node_out[key][0]
                fname = cand.get("filename", "")
                if fname.lower().endswith((".mp4", ".webm", ".mkv", ".mov")):
                    video_info = cand
                    break
        if video_info:
            break
    if not video_info:
        raise RuntimeError("No video output found in ComfyUI history")

    params = {
        "filename": video_info["filename"],
        "subfolder": video_info.get("subfolder", ""),
        "type": video_info.get("type", "output"),
    }
    r = requests.get(f"{settings.comfy_http}/view", params=params, timeout=120, stream=True)
    r.raise_for_status()
    ext = Path(video_info["filename"]).suffix or ".mp4"
    dest = OUTPUTS_DIR / f"{job_id}{ext}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(r.raw, f)
    return f"outputs/{dest.name}", None
