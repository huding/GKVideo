"""Builders that produce ComfyUI API-format graphs for LTX-2.3 video+audio.

Pipeline (native audio) mirrors the community LTX-2.3 single-pass graph:

  UNETLoader (22B fp8 transformer)            ─┐
  DualCLIPLoader (Gemma-3 + LTX projection)    ├─> CFGGuider ─┐
  CLIPTextEncode pos / neg ─> LTXVConditioning ┘              │
  EmptyLTXVLatentVideo  ─┐                                    │
  LTXVEmptyLatentAudio  ─┴─> LTXVConcatAVLatent ──> latent ───┤
  LTXVScheduler ─> sigmas                                     │
  KSamplerSelect / RandomNoise ─> SamplerCustomAdvanced ◄─────┘
       └─> LTXVSeparateAVLatent ─┬─> VAEDecodeTiled (video VAE) ─┐
                                 └─> LTXVAudioVAEDecode (audio) ──┴─> VHS_VideoCombine

The 22B fp8 transformer + Gemma encoder are offloaded to system RAM by
ComfyUI's smart memory manager so the working set fits in 16GB VRAM.
"""
from __future__ import annotations

from ..config import settings


def _loaders(g: dict):
    """Model / CLIP / VAE loaders. GGUF (safe/max-gpu) or safetensors (fp8-max)."""
    if settings.LOADER_MODE == "safetensors":
        g["1"] = {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": settings.LTX_TRANSFORMER,
                "weight_dtype": "fp8_e4m3fn",
            },
        }
        clip_loader = "DualCLIPLoader"
        clip_inputs = {
            "clip_name1": settings.LTX_CLIP_GEMMA,
            "clip_name2": settings.LTX_TEXT_PROJECTION,
            "type": "ltxv",
        }
    else:
        g["1"] = {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": settings.LTX_TRANSFORMER},
        }
        clip_loader = "DualCLIPLoaderGGUF"
        clip_inputs = {
            "clip_name1": settings.LTX_CLIP_GEMMA,
            "clip_name2": settings.LTX_TEXT_PROJECTION,
            "type": "ltxv",
        }

    model_ref = ["1", 0]
    if settings.LTX_LORA:
        g["2"] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": model_ref,
                "lora_name": settings.LTX_LORA,
                "strength_model": settings.LTX_LORA_STRENGTH,
            },
        }
        model_ref = ["2", 0]
    g["3"] = {"class_type": clip_loader, "inputs": clip_inputs}
    g["4"] = {
        "class_type": "VAELoader",
        "inputs": {"vae_name": settings.LTX_VIDEO_VAE},
    }
    g["5"] = {
        "class_type": "VAELoader",
        "inputs": {"vae_name": settings.LTX_AUDIO_VAE},
    }
    return model_ref, ["3", 0], ["4", 0], ["5", 0]


def _conditioning(g: dict, clip_ref, prompt: str, negative: str, fps: int):
    g["10"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"clip": clip_ref, "text": prompt},
    }
    g["11"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"clip": clip_ref, "text": negative},
    }
    g["12"] = {
        "class_type": "LTXVConditioning",
        "inputs": {"positive": ["10", 0], "negative": ["11", 0], "frame_rate": fps},
    }
    return ["12", 0], ["12", 1]


def _sample_and_decode(g, model_ref, video_vae, audio_vae, pos, neg, latent_ref, p):
    g["30"] = {
        "class_type": "LTXVScheduler",
        "inputs": {
            "steps": p["steps"],
            "max_shift": 2.05,
            "base_shift": 0.95,
            "stretch": True,
            "terminal": 0.1,
            "latent": latent_ref,
        },
    }
    g["31"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
    g["32"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": p["seed"]}}
    g["33"] = {
        "class_type": "CFGGuider",
        "inputs": {
            "model": model_ref,
            "positive": pos,
            "negative": neg,
            "cfg": p["cfg"],
        },
    }
    g["34"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {
            "noise": ["32", 0],
            "guider": ["33", 0],
            "sampler": ["31", 0],
            "sigmas": ["30", 0],
            "latent_image": latent_ref,
        },
    }
    g["35"] = {
        "class_type": "LTXVSeparateAVLatent",
        "inputs": {"av_latent": ["34", 0]},
    }
    g["36"] = {
        "class_type": "VAEDecodeTiled",
        "inputs": {
            "samples": ["35", 0],
            "vae": video_vae,
            "tile_size": 512,
            "overlap": 64,
            "temporal_size": 4096,
            "temporal_overlap": 8,
        },
    }
    g["37"] = {
        "class_type": "LTXVAudioVAEDecode",
        "inputs": {"samples": ["35", 1], "audio_vae": audio_vae},
    }
    g["38"] = {
        "class_type": "VHS_VideoCombine",
        "inputs": {
            "images": ["36", 0],
            "audio": ["37", 0],
            "frame_rate": p["fps"],
            "loop_count": 0,
            "filename_prefix": p["filename_prefix"],
            "format": "video/h264-mp4",
            "pix_fmt": "yuv420p",
            "crf": 19,
            "save_metadata": True,
            "pingpong": False,
            "save_output": True,
        },
    }


def _av_latent(g: dict, audio_vae, p: dict, video_latent_ref):
    """Concatenate an empty audio latent onto the video latent for joint sampling."""
    g["20"] = {
        "class_type": "LTXVEmptyLatentAudio",
        "inputs": {
            "audio_vae": audio_vae,
            "frames_number": p["frames"],
            "frame_rate": p["fps"],
            "batch_size": 1,
        },
    }
    g["21"] = {
        "class_type": "LTXVConcatAVLatent",
        "inputs": {"video_latent": video_latent_ref, "audio_latent": ["20", 0]},
    }
    return ["21", 0]


def build_text2video(prompt: str, negative: str, p: dict) -> dict:
    g: dict = {}
    model_ref, clip_ref, video_vae, audio_vae = _loaders(g)
    pos, neg = _conditioning(g, clip_ref, prompt, negative, p["fps"])
    g["15"] = {
        "class_type": "EmptyLTXVLatentVideo",
        "inputs": {
            "width": p["width"],
            "height": p["height"],
            "length": p["frames"],
            "batch_size": 1,
        },
    }
    latent = _av_latent(g, audio_vae, p, ["15", 0])
    _sample_and_decode(g, model_ref, video_vae, audio_vae, pos, neg, latent, p)
    return g


def warmup_params() -> dict:
    """Tiny generation used once to load models into ComfyUI's classic cache."""
    return {
        "width": 256,
        "height": 256,
        "frames": 25,
        "fps": 24,
        "steps": 1,
        "cfg": 1.0,
        "seed": 1,
        "filename_prefix": "gkv/_warmup",
    }


def build_warmup() -> dict:
    return build_text2video("warmup", "", warmup_params())


def build_image2video(prompt: str, negative: str, image_name: str, p: dict) -> dict:
    g: dict = {}
    model_ref, clip_ref, video_vae, audio_vae = _loaders(g)
    pos, neg = _conditioning(g, clip_ref, prompt, negative, p["fps"])
    g["13"] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
    # LTXVImgToVideo creates a latent conditioned on the reference image.
    # It returns (positive, negative, latent) - we use the conditioned outputs.
    g["15"] = {
        "class_type": "LTXVImgToVideo",
        "inputs": {
            "positive": pos,
            "negative": neg,
            "vae": video_vae,
            "image": ["13", 0],
            "width": p["width"],
            "height": p["height"],
            "length": p["frames"],
            "batch_size": 1,
            "strength": p.get("image_strength", settings.IMAGE2VIDEO_STRENGTH),
        },
    }
    # LTXVImgToVideo returns conditioned positive/negative and latent
    latent = _av_latent(g, audio_vae, p, ["15", 2])
    _sample_and_decode(g, model_ref, video_vae, audio_vae, ["15", 0], ["15", 1], latent, p)
    return g
