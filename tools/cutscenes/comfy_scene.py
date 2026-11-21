# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Redraw a cutscene shot with the remake's characters, on the local ComfyUI (Qwen Image Edit 2511, :8188).

The first image is the shot to redraw (an original cutscene frame, or an earlier result to change); up to two
more are character references. The picture comes out at --size (default 1728x608, the cutscene window's shape).

  uv run tools/cutscenes/comfy_scene.py --out <png> --prompt "<text>" <shot.png> [<ref1> [<ref2>]]
      [--window]   the shot is a whole 320x200 cutscene frame: cut its picture window (15,11 289x101) out first
      [--seed N] [--steps 40] [--cfg 3.0] [--size 1728x608]

See C:\\ComfyUI\\BAK_WORKFLOW.md for the install (start it with C:\\ComfyUI\\run_comfyui.bat).
"""

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from PIL import Image

SERVER = os.environ.get("COMFY_SERVER", "http://127.0.0.1:8188")
INPUT_DIR = Path(os.environ.get("COMFY_INPUT", r"C:\ComfyUI\input"))
WINDOW = (15, 11, 15 + 289, 11 + 101)
NEGATIVE = "worst quality, bad anatomy, extra fingers, watermark, text, jpeg artifact, cartoon, 3d render"


def get(path: str):
    with urllib.request.urlopen(SERVER + path, timeout=30) as r:
        return json.loads(r.read())


def post(path: str, obj):
    req = urllib.request.Request(SERVER + path, json.dumps(obj).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def workflow(names: list[str], prompt: str, seed: int, steps: int, cfg: float, size: tuple[int, int]):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2511_int8_convrot.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "6": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
        "9": {"class_type": "EmptySD3LatentImage", "inputs": {"width": size[0], "height": size[1], "batch_size": 1}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"filename_prefix": "bak_scene", "images": ["11", 0]}},
    }
    images = {}
    for i, name in enumerate(names):
        wf[f"4{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
        images[f"image{i + 1}"] = [f"4{i}", 0]
    for node, text in (("7", prompt), ("8", NEGATIVE)):
        wf[node] = {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "prompt": text, "vae": ["3", 0], **images}}
    wf["10"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["6", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0],
            "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
        },
    }
    return wf


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--window", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps", type=int, default=40)
    ap.add_argument("--cfg", type=float, default=3.0)
    ap.add_argument("--size", default="1728x608")
    args = ap.parse_args()
    size = tuple(int(v) for v in args.size.split("x"))

    staged: list[Path] = []
    try:
        for i, path in enumerate(args.images[:3]):
            im = Image.open(path).convert("RGB")
            if i == 0:
                if args.window:
                    im = im.crop(WINDOW)
                im = im.resize(size, Image.LANCZOS)
            elif max(im.size) > 1280:
                im.thumbnail((1280, 1280), Image.LANCZOS)
            dest = INPUT_DIR / f"_bak_scene_{uuid.uuid4().hex}.png"
            im.save(dest)
            staged.append(dest)

        t0 = time.time()
        wf = workflow([p.name for p in staged], args.prompt, args.seed, args.steps, args.cfg, size)
        pid = post("/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex})["prompt_id"]
        while True:
            if time.time() - t0 > 3600:
                raise SystemExit("ERROR: timed out")
            hist = get("/history/" + pid)
            if pid in hist:
                status = hist[pid].get("status", {})
                if status.get("status_str") == "error":
                    raise SystemExit("ERROR: ComfyUI failed: " + json.dumps(status.get("messages", []))[:1200])
                break
            time.sleep(2)
        outs = [im for node in hist[pid].get("outputs", {}).values() for im in node.get("images", [])]
        if not outs:
            raise SystemExit("ERROR: no output image")
        q = urllib.parse.urlencode({"filename": outs[-1]["filename"], "subfolder": outs[-1].get("subfolder", ""), "type": outs[-1].get("type", "output")})
        with urllib.request.urlopen(SERVER + "/view?" + q, timeout=120) as r:
            data = r.read()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
        print(f"OK {args.out} in {time.time() - t0:.0f}s (seed {args.seed})")
    finally:
        for p in staged:
            p.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
