import argparse
import os
import sys
from pathlib import Path
from huggingface_hub import hf_hub_download

M = Path("ComfyUI/models")
diff_dir = M / "diffusion_models"
vae_dir = M / "vae"
te_dir = M / "text_encoders"

for d in (diff_dir, vae_dir, te_dir):
    d.mkdir(parents=True, exist_ok=True)

COMMON = [
    ("Kijai/LTX2.3_comfy", "vae/LTX23_video_vae_bf16.safetensors", vae_dir, "LTX23_video_vae_bf16.safetensors"),
    ("Kijai/LTX2.3_comfy", "vae/LTX23_audio_vae_bf16.safetensors", vae_dir, "LTX23_audio_vae_bf16.safetensors"),
    ("Kijai/LTX2.3_comfy", "text_encoders/ltx-2.3_text_projection_bf16.safetensors", te_dir, "ltx-2.3_text_projection_bf16.safetensors"),
]

PROFILES = {
    "safe": [
        ("QuantStack/LTX-2.3-GGUF", "LTX-2.3-distilled/LTX-2.3-distilled-Q3_K_S.gguf", diff_dir, "LTX-2.3-distilled-Q3_K_S.gguf"),
        ("unsloth/gemma-3-12b-it-GGUF", "gemma-3-12b-it-Q3_K_M.gguf", te_dir, "gemma-3-12b-it-Q3_K_M.gguf"),
    ],
    "max-gpu": [
        ("QuantStack/LTX-2.3-GGUF", "LTX-2.3-distilled/LTX-2.3-distilled-Q4_K_S.gguf", diff_dir, "LTX-2.3-distilled-Q4_K_S.gguf"),
        ("unsloth/gemma-3-12b-it-GGUF", "gemma-3-12b-it-Q4_K_M.gguf", te_dir, "gemma-3-12b-it-Q4_K_M.gguf"),
    ],
    "fp8-max": [
        (
            "Kijai/LTX2.3_comfy",
            "diffusion_models/ltx-2.3-22b-distilled_transformer_only_fp8_scaled.safetensors",
            diff_dir,
            "ltx-2.3-22b-distilled_transformer_only_fp8_scaled.safetensors",
        ),
        (
            "Kijai/LTX2.3_comfy",
            "text_encoders/gemma_3_12B_it_fp8_e4m3fn.safetensors",
            te_dir,
            "gemma_3_12B_it_fp8_e4m3fn.safetensors",
        ),
    ],
}


def download_one(repo, filename, dest, name):
    target_path = dest / name
    if target_path.exists() and target_path.stat().st_size > 1024 * 1024:
        print(f"  OK  {name} (already exists)")
        return
    print(f"  DL  {name} from {repo}...")
    tmp_path = hf_hub_download(
        repo_id=repo,
        filename=filename,
        local_dir=str(dest),
        local_dir_use_symlinks=False,
    )
    downloaded = Path(tmp_path)
    if downloaded.exists() and downloaded != target_path:
        downloaded.replace(target_path)
    print(f"  OK  {name}")


def main():
    parser = argparse.ArgumentParser(description="Download LTX-2.3 model files for GKVideo")
    parser.add_argument(
        "--profile",
        choices=["safe", "max-gpu", "fp8-max", "all"],
        default="safe",
        help="VRAM profile (default: safe). 'all' downloads every variant.",
    )
    args = parser.parse_args()

    profiles = list(PROFILES.keys()) if args.profile == "all" else [args.profile]
    models = list(COMMON)
    for p in profiles:
        models.extend(PROFILES[p])

    print(f"Downloading models for profile(s): {', '.join(profiles)}")
    for repo, filename, dest, name in models:
        try:
            download_one(repo, filename, dest, name)
        except Exception as e:
            print(f"  ERR {name}: {e}", file=sys.stderr)
            sys.exit(1)

    for sub in ("diffusion_models", "vae", "text_encoders"):
        for base in (diff_dir, vae_dir, te_dir):
            nested = base / sub
            if nested.exists():
                import shutil
                shutil.rmtree(nested, ignore_errors=True)

    print("All downloads verified and completed!")


if __name__ == "__main__":
    main()