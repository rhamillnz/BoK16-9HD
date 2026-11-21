# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Edit parts of a big picture on the local ComfyUI and paste them back, leaving the rest untouched.

Each box is cut out, edited at about one megapixel (Qwen Image Edit, via tools/cutscenes/comfy_scene.py), scaled
back to the box and pasted in with a soft edge. Used for touching up character sheets (eye colour, wear) without
regenerating, and so shrinking, the whole sheet.

  uv run tools/portraits/comfy_patch.py <in> <out> --prompt "<edit>" --box l,t,r,b [--box ...] [--seed N]
      [--feather 24]
"""

import argparse
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
SCENE = ROOT / "tools" / "cutscenes" / "comfy_scene.py"
TARGET_PIXELS = 1_050_000


def edit_size(w: int, h: int) -> tuple[int, int]:
    """About TARGET_PIXELS with the box's shape, in multiples of 16."""
    k = math.sqrt(TARGET_PIXELS / (w * h))
    return max(16, round(w * k / 16) * 16), max(16, round(h * k / 16) * 16)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--box", action="append", required=True, help="l,t,r,b in source pixels")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--feather", type=int, default=24)
    args = ap.parse_args()

    img = Image.open(args.src).convert("RGB")
    with tempfile.TemporaryDirectory() as tmp:
        for n, spec in enumerate(args.box):
            l, t, r, b = (int(v) for v in spec.split(","))
            l, t, r, b = max(0, l), max(0, t), min(img.width, r), min(img.height, b)
            piece = img.crop((l, t, r, b))
            size = edit_size(*piece.size)
            src = Path(tmp) / f"in{n}.png"
            dst = Path(tmp) / f"out{n}.png"
            piece.save(src)
            cmd = ["uv", "run", str(SCENE), "--out", str(dst), "--prompt", args.prompt, "--seed", str(args.seed + n),
                   "--size", f"{size[0]}x{size[1]}", str(src)]
            res = subprocess.run(cmd, capture_output=True, text=True)
            print((res.stdout + res.stderr).strip().splitlines()[-1] if (res.stdout + res.stderr).strip() else "")
            if res.returncode != 0:
                sys.exit(f"box {spec} failed")
            edited = Image.open(dst).convert("RGB").resize(piece.size, Image.LANCZOS)
            # Soft edge: full strength inside, fading to the original over `feather` pixels at the box's border.
            f = args.feather
            mask = Image.new("L", piece.size, 0)
            ImageDraw.Draw(mask).rectangle((f, f, piece.width - 1 - f, piece.height - 1 - f), fill=255)
            mask = mask.filter(ImageFilter.GaussianBlur(f / 2))
            img.paste(Image.composite(edited, piece, mask), (l, t))
            print(f"patched {spec}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out, quality=95)
    print(args.out)


if __name__ == "__main__":
    main()
