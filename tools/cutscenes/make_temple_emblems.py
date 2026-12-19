# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy"]
# ///
"""Builds the masters of chapter 1's temple stills GDS70A-J.

The ten pictures are one chamber (the same room as GDS11D) with a different
blue emblem on the right wall's lattice. Redrawing each one lost the emblem,
so each master is the GDS11D redraw with that still's emblem, taken from the
original picture (pixels that differ from GDS11D), drawn over the lattice as
a glowing crystal.

    uv run tools/cutscenes/make_temple_emblems.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
WIN = (15, 11, 304, 112)  # the picture window in a 320x200 scene
# The redraw's lattice keeps the original's left, right and top edges but is shorter.
LATTICE_TOP = 155  # master pixels
LATTICE_SQUASH = 0.81


def emblem_layer(orig: np.ndarray, base: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """RGBA layer at master size holding the pixels where `orig` differs from `base`."""
    mask = np.abs(orig.astype(int) - base.astype(int)).sum(2) > 30
    rgba = np.zeros((*mask.shape, 4), np.uint8)
    rgba[..., :3] = orig
    rgba[..., 3] = mask * 255
    w, h = size
    big = Image.fromarray(rgba).resize((w, round(h * LATTICE_SQUASH)), Image.LANCZOS)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    # A row at y lands at LATTICE_TOP + (y - LATTICE_TOP) * squash: shift the squashed layer to match.
    layer.paste(big, (0, round(LATTICE_TOP * (1 - LATTICE_SQUASH))))
    return layer.filter(ImageFilter.GaussianBlur(1.5))


def compose(master: Image.Image, layer: Image.Image) -> Image.Image:
    out = master.convert("RGB")
    # Soft blue glow under the crystal, then the crystal itself.
    a = np.asarray(layer, float)
    glow = Image.fromarray(np.uint8(a[..., 3])).filter(ImageFilter.GaussianBlur(14))
    g = np.asarray(glow, float)[..., None] / 255 * 0.7
    o = np.asarray(out, float)
    o = 255 - (255 - o) * (1 - g * np.array([0.35, 0.6, 1.0]))  # screen with a pale blue
    out = Image.fromarray(np.uint8(np.clip(o, 0, 255)))
    out.paste(layer, (0, 0), layer)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", type=Path, default=ROOT / "art" / "derived" / "scenes")
    args = ap.parse_args()
    index = {e["gds"]: e["hash"] for e in json.load(open(args.scenes / "index.json")) if e["chapter"] == 1}
    master = Image.open(ROOT / "art" / "scenes" / "z11" / "GDS11D.png")
    base = np.asarray(Image.open(args.scenes / f"{index['GDS11D']}.png").convert("RGB").crop(WIN))
    out_dir = ROOT / "art" / "scenes" / "z70"
    out_dir.mkdir(parents=True, exist_ok=True)
    for letter in "ABCDEFGHIJ":
        gds = f"GDS70{letter}"
        orig = np.asarray(Image.open(args.scenes / f"{index[gds]}.png").convert("RGB").crop(WIN))
        layer = emblem_layer(orig, base, master.size)
        compose(master, layer).save(out_dir / f"{gds}.png")
        # The palette pass greys the small blue crystal: make_scene_stills.py lays this on again after it.
        layer.save(out_dir / f"{gds}_over.png")
        print(gds)


if __name__ == "__main__":
    main()
