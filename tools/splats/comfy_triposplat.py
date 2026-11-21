# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""One picture -> a 3D Gaussian splat, on the local ComfyUI (TripoSplat, the core nodes).

Queues TripoSplat on http://127.0.0.1:8188 and waits. Writes into ComfyUI's output folder, under splats/<name>:
  <name>_*.ply      the splat, full spherical harmonics (opens in SuperSplat, Brush, Postshot, Blender add-ons)
  <name>_*.spz      the same splat compressed (base colour only)
  <name>_in_*.png   the cut-out, centred picture the model saw
  <name>_turn_*.png a turntable of renders, for checking without a viewer

  uv run tools/splats/comfy_triposplat.py <picture in ComfyUI/input> --name pug_front [--seed 46] [--frames 8]
      [--gaussians 262144] [--steps 20] [--cfg 3.0] [--own-mask | --limit-mask]
"""

import argparse
import json
import time
import urllib.request
import uuid

SERVER = "http://127.0.0.1:8188"


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def get(path: str) -> dict:
    with urllib.request.urlopen(SERVER + path) as r:
        return json.load(r)


def workflow(a: argparse.Namespace) -> dict:
    out = f"splats/{a.name}/{a.name}"
    return {
        "load": {"class_type": "LoadImage", "inputs": {"image": a.picture}},
        "bgm": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
        "birefnet": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["bgm", 0], "image": ["load", 0]}},
        # The picture's alpha (LoadImage gives 1 - alpha as its mask, so invert it): --own-mask uses it as the
        # cut-out, --limit-mask keeps BiRefNet's soft edges but only inside it (drops a plate BiRefNet keeps).
        "alpha": {"class_type": "InvertMask", "inputs": {"mask": ["load", 1]}},
        "limited": {"class_type": "MaskComposite", "inputs": {"destination": ["birefnet", 0], "source": ["alpha", 0],
                                                              "x": 0, "y": 0, "operation": "multiply"}},
        "prep": {"class_type": "TripoSplatPreprocessImage",
                 "inputs": {"image": ["load", 0], "erode_radius": 1, "size": 1024,
                            "mask": ["alpha", 0] if a.own_mask else ["limited", 0] if a.limit_mask else ["birefnet", 0]}},
        "save_in": {"class_type": "SaveImage", "inputs": {"images": ["prep", 0], "filename_prefix": out + "_in"}},
        "dino": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "dino_v3_vit_h.safetensors"}},
        "fluxvae": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "gsvae": {"class_type": "VAELoader", "inputs": {"vae_name": "triposplat_vae_decoder_fp16.safetensors"}},
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "triposplat_fp16.safetensors", "weight_dtype": "default"}},
        "cond": {"class_type": "TripoSplatConditioning",
                 "inputs": {"clip_vision": ["dino", 0], "vae": ["fluxvae", 0], "image": ["prep", 0]}},
        "sample": {"class_type": "KSampler",
                   "inputs": {"model": ["unet", 0], "positive": ["cond", 0], "negative": ["cond", 1], "latent_image": ["cond", 2],
                              "seed": a.seed, "steps": a.steps, "cfg": a.cfg, "sampler_name": "dpmpp_2m",
                              "scheduler": "simple", "denoise": 1.0}},
        "decode": {"class_type": "VAEDecodeTripoSplat",
                   "inputs": {"samples": ["sample", 0], "vae": ["gsvae", 0], "num_gaussians": a.gaussians, "seed": a.seed}},
        "ply": {"class_type": "SplatToFile3D", "inputs": {"splat": ["decode", 0], "format": "ply"}},
        "save_ply": {"class_type": "SaveGLB", "inputs": {"mesh": ["ply", 0], "filename_prefix": out}},
        "spz": {"class_type": "SplatToFile3D", "inputs": {"splat": ["decode", 0], "format": "spz"}},
        "save_spz": {"class_type": "SaveGLB", "inputs": {"mesh": ["spz", 0], "filename_prefix": out}},
        "render": {"class_type": "RenderSplat",
                   "inputs": {"splat": ["decode", 0], "width": 768, "height": 768, "frames": a.frames, "splat_scale": 1.0,
                              "sharpen": 2.0, "headlight_shading": 0.0, "opacity_threshold": 0.0, "render_style": "color",
                              "background": "#848484"}},
        "save_turn": {"class_type": "SaveImage", "inputs": {"images": ["render", 0], "filename_prefix": out + "_turn"}},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("picture", help="file name in ComfyUI/input")
    ap.add_argument("--name", required=True)
    ap.add_argument("--seed", type=int, default=46)
    ap.add_argument("--steps", type=int, default=20)
    ap.add_argument("--cfg", type=float, default=3.0)
    ap.add_argument("--gaussians", type=int, default=262144)
    ap.add_argument("--frames", type=int, default=8)
    ap.add_argument("--own-mask", action="store_true", help="use the picture's alpha as the cut-out instead of BiRefNet")
    ap.add_argument("--limit-mask", action="store_true", help="BiRefNet's cut-out, but only inside the picture's alpha")
    a = ap.parse_args()

    client = str(uuid.uuid4())
    pid = post("/prompt", {"prompt": workflow(a), "client_id": client})["prompt_id"]
    t0 = time.time()
    while True:
        h = get(f"/history/{pid}")
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                raise SystemExit(f"failed: {json.dumps(msgs)[:2000]}")
            files = []
            for node in h[pid]["outputs"].values():
                for kind in node.values():
                    if isinstance(kind, list):
                        files += [f"{x.get('subfolder', '')}/{x['filename']}" for x in kind if isinstance(x, dict) and "filename" in x]
            print(f"done in {time.time() - t0:.0f}s")
            for f in files:
                print(f)
            return
        time.sleep(2)


if __name__ == "__main__":
    main()
