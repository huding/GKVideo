"""Keep ComfyUI models hot across back-to-back jobs; unload after idle timeout."""
from __future__ import annotations

import logging
import threading

from .config import settings
from . import comfy_client
from .workflows import ltx

_log = logging.getLogger(__name__)

_lock = threading.Lock()
_unload_timer: threading.Timer | None = None
_warmup_started = False


def touch() -> None:
    """Cancel a pending idle-unload (new job activity)."""
    global _unload_timer
    with _lock:
        if _unload_timer is not None:
            _unload_timer.cancel()
            _unload_timer = None


def schedule_unload_if_idle(worker_queue_empty: bool, pending_jobs: int) -> None:
    """Start idle countdown when no jobs are queued or running."""
    if not worker_queue_empty or pending_jobs > 0:
        touch()
        return
    _schedule_unload()


def _schedule_unload() -> None:
    global _unload_timer
    secs = settings.MODEL_IDLE_UNLOAD_SECS
    if secs <= 0:
        return
    with _lock:
        if _unload_timer is not None:
            _unload_timer.cancel()
        _unload_timer = threading.Timer(secs, _unload_models)
        _unload_timer.daemon = True
        _unload_timer.start()
        _log.info("Model unload scheduled in %ds (no pending jobs)", secs)


def _unload_models() -> None:
    global _unload_timer
    with _lock:
        _unload_timer = None
    try:
        if not comfy_client.is_alive():
            return
        comfy_client.free_memory(unload_models=True)
        _log.info("ComfyUI models unloaded after idle timeout")
    except Exception:
        _log.exception("Failed to unload ComfyUI models")


def start_warmup(*, has_pending_jobs: bool = False) -> None:
    """Background-load LTX models on backend startup."""
    global _warmup_started
    if _warmup_started or not settings.MODEL_WARMUP_ON_START or has_pending_jobs:
        return
    _warmup_started = True
    threading.Thread(target=_warmup, daemon=True, name="gkv-warmup").start()


def _warmup() -> None:
    try:
        if not comfy_client.is_alive():
            _log.warning("Skipping model warmup: ComfyUI is not reachable")
            return
        touch()
        _log.info("Warming up ComfyUI models (one-time load into cache)")
        graph = ltx.build_warmup()
        comfy_client.run_and_wait(graph)
        _log.info("ComfyUI model warmup complete")
    except Exception:
        _log.exception("ComfyUI model warmup failed")
    finally:
        schedule_unload_if_idle(worker_queue_empty=True, pending_jobs=0)