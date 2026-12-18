# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Tileable textures and PBR material maps on the local ComfyUI (MOSS-Image + Comfy Tatami).

Two steps, both queued on http://127.0.0.1:8188 (stop Basalt first: they need the whole GPU):

  texture  MOSS-Image text-to-image with seamless tiling: a flat, top-down, evenly lit texture.
           uv run tools/textures/comfy_tatami.py texture --name cliff_rock --prompt "..." [--seed 7] [--size 1024]
  maps     Comfy Tatami: one texture in ComfyUI/input -> basecolor, normal, height, roughness and AO maps.
           uv run tools/textures/comfy_tatami.py maps <picture in ComfyUI/input> --name cliff_rock [--no-tile]

Output goes to ComfyUI/output/materials/<name>/: <name>_texture_*.png, <name>_basecolor_*.png (8-bit sRGB),
<name>_normal_*.png (8-bit, DirectX convention: flip green for three.js), <name>_height_*.png (16-bit grey),
<name>_roughness_*.png and <name>_ao_*.png (8-bit grey).

The Tatami graph follows Comfy's "Image to Material" template (one Euler step at sigma 0.5 per map).
"""

import argparse
import json
import time
import urllib.request
import uuid

SERVER = "http://127.0.0.1:8188"

# map -> (LoRA, conditioning, VAE, Marigold post-process or None)
TATAMI = {
    "basecolor": ("comfy_tatami_basecolor", "albedo", "albedo", "albedo"),
    "normal": ("comfy_tatami_normal", "normals", "normals", "normals"),
    "height": ("comfy_tatami_height", "depth", "depth_log_stage2", "depth"),
    "roughness": ("comfy_tatami_roughness", "albedo", "albedo", None),
    "ao": ("comfy_tatami_ao", "depth", "depth_log_stage2", None),
}
GREY = {"height", "roughness", "ao"}

NEGATIVE = "perspective, horizon, sky, shadows from objects, vignette, border, text, watermark, people"


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"ComfyUI refused the graph: {e.read().decode()[:3000]}")


def get(path: str) -> dict:
    with urllib.request.urlopen(SERVER + path) as r:
        return json.load(r)


def save(prefix: str, images: list, bits: str = "8-bit", channels: str = "auto") -> dict:
    return {"class_type": "SaveImageAdvanced",
            "inputs": {"images": images, "filename_prefix": prefix, "format": "png",
                       "format.bit_depth": bits, "format.input_color_space": "sRGB", "format.channels": channels}}


def texture_graph(a: argparse.Namespace) -> dict:
    out = f"materials/{a.name}/{a.name}_texture"
    prompt = (f"Seamless tileable texture, flat orthographic top-down view filling the whole frame, even diffuse "
              f"overcast lighting, no cast shadows, photoreal material scan. {a.prompt}")
    return {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "moss_image_sft_int8_convrot.safetensors", "weight_dtype": "default"}},
        "tile": {"class_type": "SeamlessTiling", "inputs": {"model": ["unet", 0], "tile_x": True, "tile_y": True}},
        "slg": {"class_type": "SkipLayerGuidanceDiTSimple", "inputs": {"model": ["tile", 0], "double_layers": "", "single_layers": "22",
                                                                       "start_percent": 0.0, "end_percent": 0.5}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3.5_9b_w4a8_gptq.safetensors", "type": "moss_image", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae_small.safetensors"}},
        "tvae": {"class_type": "SeamlessTilingVAE", "inputs": {"vae": ["vae", 0], "tile_x": True, "tile_y": True}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": prompt}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": NEGATIVE}},
        "latent": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": a.size, "height": a.size, "batch_size": 1}},
        "sample": {"class_type": "KSampler", "inputs": {"model": ["slg", 0], "positive": ["pos", 0], "negative": ["neg", 0],
                                                        "latent_image": ["latent", 0], "seed": a.seed, "steps": a.steps, "cfg": a.cfg,
                                                        "sampler_name": "er_sde", "scheduler": "simple", "denoise": 1.0}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["sample", 0], "vae": ["tvae", 0]}},
        "save": {"class_type": "SaveImage", "inputs": {"images": ["decode", 0], "filename_prefix": out}},
    }


def maps_graph(a: argparse.Namespace) -> dict:
    tile = not a.no_tile
    g: dict = {
        "load": {"class_type": "LoadImage", "inputs": {"image": a.picture}},
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_edit_2509_int8_convrot.safetensors", "weight_dtype": "default"}},
        "tile": {"class_type": "SeamlessTiling", "inputs": {"model": ["unet", 0], "tile_x": tile, "tile_y": tile}},
        "shift": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["tile", 0], "shift": 1.73, "sampling": "img_to_img_velocity"}},
        "noise": {"class_type": "DisableNoise", "inputs": {}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "sigmas": {"class_type": "ManualSigmas", "inputs": {"sigmas": "0.5, 0"}},
    }
    for vae in {v[2] for v in TATAMI.values()}:
        g[f"vae_{vae}"] = {"class_type": "VAELoader", "inputs": {"vae_name": f"marigold_v2_{vae}_vae.safetensors"}}
        g[f"tvae_{vae}"] = {"class_type": "SeamlessTilingVAE", "inputs": {"vae": [f"vae_{vae}", 0], "tile_x": tile, "tile_y": tile}}
        g[f"enc_{vae}"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["load", 0], "vae": [f"tvae_{vae}", 0]}}
    for cond in {v[1] for v in TATAMI.values()}:
        g[f"cond_{cond}"] = {"class_type": "ConditioningLoader", "inputs": {"conditioning_name": f"marigold_v2_{cond}_conditioning.safetensors"}}
    for m, (lora, cond, vae, post_kind) in TATAMI.items():
        if a.only and m not in a.only:
            continue
        g[f"lora_{m}"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["shift", 0], "lora_name": f"{lora}.safetensors", "strength_model": 1.0}}
        g[f"guide_{m}"] = {"class_type": "BasicGuider", "inputs": {"model": [f"lora_{m}", 0], "conditioning": [f"cond_{cond}", 0]}}
        g[f"run_{m}"] = {"class_type": "SamplerCustomAdvanced",
                         "inputs": {"noise": ["noise", 0], "guider": [f"guide_{m}", 0], "sampler": ["sampler", 0],
                                    "sigmas": ["sigmas", 0], "latent_image": [f"enc_{vae}", 0]}}
        g[f"dec_{m}"] = {"class_type": "VAEDecode", "inputs": {"samples": [f"run_{m}", 0], "vae": [f"tvae_{vae}", 0]}}
        img = [f"dec_{m}", 0]
        if post_kind:
            g[f"post_{m}"] = {"class_type": "MarigoldV2PostProcess", "inputs": {"image": img, "prediction": post_kind}}
            img = [f"post_{m}", 0]
        g[f"save_{m}"] = save(f"materials/{a.name}/{a.name}_{m}", img,
                              bits="16-bit" if m == "height" else "8-bit",
                              channels="grayscale (1 channel)" if m in GREY else "auto")
    return g


def run(graph: dict) -> None:
    pid = post("/prompt", {"prompt": graph, "client_id": str(uuid.uuid4())})["prompt_id"]
    t0 = time.time()
    while True:
        h = get(f"/history/{pid}")
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                raise SystemExit(f"failed: {json.dumps(msgs)[:3000]}")
            files = []
            for node in h[pid]["outputs"].values():
                for kind in node.values():
                    if isinstance(kind, list):
                        files += [f"{x.get('subfolder', '')}/{x['filename']}" for x in kind if isinstance(x, dict) and "filename" in x]
            print(f"done in {time.time() - t0:.0f}s")
            for f in sorted(files):
                print(f)
            return
        time.sleep(2)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("texture")
    t.add_argument("--name", required=True)
    t.add_argument("--prompt", required=True)
    t.add_argument("--seed", type=int, default=7)
    t.add_argument("--size", type=int, default=1024)
    t.add_argument("--steps", type=int, default=30)
    t.add_argument("--cfg", type=float, default=4.0)
    m = sub.add_parser("maps")
    m.add_argument("picture", help="file name in ComfyUI/input")
    m.add_argument("--name", required=True)
    m.add_argument("--no-tile", action="store_true", help="the input does not tile")
    m.add_argument("--only", nargs="*", choices=list(TATAMI), help="just these maps")
    a = ap.parse_args()
    run(texture_graph(a) if a.cmd == "texture" else maps_graph(a))


if __name__ == "__main__":
    main()
