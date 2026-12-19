# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy"]
# ///
"""Build the remake's town and location stills from redrawn masters, the way make_c11_frames.py builds cutscene
frames: the master (art/scenes/<zone>/<GDS>.png, 1728x608, made with comfy_scene.py --window from the original
picture) gets the same palette treatment and goes into the picture window of a 1280x800 frame,
  public/scenes/<hash>.png      keyed by the hash of the original composed picture (src/game/sceneHd.ts)
  art/scenes/_preview.png       contact sheet, original | remake

Usage: uv run tools/cutscenes/make_scene_stills.py [--scenes art/derived/scenes] [--list]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from make_c11_frames import CANVAS_H, CANVAS_W, WIN_H, WIN_W, WIN_X, WIN_Y, old_school  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "public" / "scenes"
# The scene pictures' window frame colour (the cutscenes use a redder one).
BORDER_COLOR = (77, 28, 24)

# GDS name -> master, relative to art/scenes/.
STILLS = {
    "GDS1A": "z1/GDS1A.png",  # village by day
    "GDS1B": "z1/GDS1B.png",  # the inn
    "GDS1C": "z1/GDS1C.png",  # the shop
    "GDS1D": "z1/GDS1D.png",  # village by night
    "GDS2A": "z2/GDS2A.png",  # castle at sunset
    "GDS2B": "z2/GDS2B.png",  # the woman in the pink robe
    "GDS2C": "z2/GDS2C.png",  # tavern
    "GDS2D": "z2/GDS2D.png",  # decorated chamber
    "GDS2E": "z2/GDS2E.png",  # door in the cave
    "GDS2F": "z2/GDS2F.png",  # armourer
    "GDS2G": "z2/GDS2G.png",  # storeroom
    "GDS3A": "z3/GDS3A.png",  # town street at sunset
    "GDS3B": "z3/GDS3B.png",  # tavern
    "GDS3C": "z3/GDS3C.png",  # decorated chamber
    "GDS3D": "z3/GDS3D.png",  # armourer
    "GDS4A": "z4/GDS4A.png",  # fortress wall in the snow
    "GDS4B": "z4/GDS4B.png",  # mountain tavern
    "GDS4D": "z4/GDS4D.png",  # general store
    "GDS5A": "z5/GDS5A.png",  # keep on a crag above the clouds
    "GDS5B": "z5/GDS5B.png",  # library
    "GDS5D": "z5/GDS5D.png",  # storeroom
    "GDS6A": "z6/GDS6A.png",  # town square
    "GDS6B": "z6/GDS6B.png",  # tavern
    "GDS7A": "z7/GDS7A.png",  # mountain town at sunset
    "GDS7B": "z7/GDS7B.png",  # tavern
    "GDS7C": "z7/GDS7C.png",  # smithy
    "GDS8A": "z8/GDS8A.png",  # castle in the canyon
    "GDS8C": "z8/GDS8C.png",  # armourer
    "GDS9A": "z9/GDS9A.png",  # town square with a fountain
    "GDS9B": "z9/GDS9B.png",  # inn
    "GDS9C": "z9/GDS9C.png",  # the merchant
}
# Share by which a master is moved toward the original's colours (the night redraw came out bright and harsh).
MATCH = {"GDS1D": 0.6}


def toward(img: Image.Image, orig: Image.Image, k: float) -> Image.Image:
    """Moves each channel of `img` part way (k) toward the mean and spread of `orig`."""
    a = np.asarray(img.convert("RGB"), dtype=float)
    t = np.asarray(orig, dtype=float).reshape(-1, 3)
    f = a.reshape(-1, 3)
    m = (a - f.mean(0)) / (f.std(0) + 1e-6) * t.std(0) + t.mean(0)
    return Image.fromarray(np.uint8(np.clip(a * (1 - k) + m * k, 0, 255)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", type=Path, default=ROOT / "art" / "derived" / "scenes")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    # GDS names come back in later chapters with other pictures: these are chapter 1's.
    index = {e["gds"]: e["hash"] for e in json.load(open(args.scenes / "index.json")) if e["chapter"] == 1}
    OUT.mkdir(parents=True, exist_ok=True)
    built = []
    for gds, master in STILLS.items():
        h = index[gds]
        pic = Image.open(ROOT / "art" / "scenes" / master)
        if gds in MATCH:
            orig = Image.open(args.scenes / f"{h}.png").convert("RGB").crop((15, 11, 304, 112))
            pic = toward(pic, orig, MATCH[gds])
        win = old_school(pic, 2, 56)
        canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))
        ImageDraw.Draw(canvas).rectangle(
            (WIN_X - 4, WIN_Y - 4, WIN_X + WIN_W + 3, WIN_Y + WIN_H + 3), outline=BORDER_COLOR, width=4
        )
        canvas.paste(win, (WIN_X, WIN_Y))
        canvas.save(OUT / f"{h}.png")
        built.append((h, gds, win))
        if args.list:
            print(h)
    cw, ch = 578, 202
    sheet = Image.new("RGB", (cw * 2, ch * len(built)))
    for i, (h, gds, win) in enumerate(built):
        orig = Image.open(args.scenes / f"{h}.png").convert("RGB").crop((15, 11, 304, 112))
        sheet.paste(orig.resize((cw, ch), Image.NEAREST), (0, i * ch))
        sheet.paste(win.resize((cw, ch), Image.NEAREST), (cw, i * ch))
        ImageDraw.Draw(sheet).text((cw + 8, i * ch + 6), f"{gds} {h}", fill=(255, 230, 130))
    sheet.save(ROOT / "art" / "scenes" / "_preview.png")
    print(f"{len(built)} stills -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
