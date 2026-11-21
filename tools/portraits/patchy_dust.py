# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["pillow", "numpy", "rembg[cpu]"]
# ///
"""Make the even grey "road dust" on a dark garment patchy, keeping the cloth's own texture.

On the figure (found with rembg), the large-scale brightening of dark, colourless cloth above its clean colour is
the dust. It is taken away where a smooth random field says so and kept elsewhere, so the dust ends up in uneven
patches, a bit more of it towards the bottom of each region. Only the low-frequency part is removed: weave, folds
and frayed edges stay as they are.

  uv run tools/portraits/patchy_dust.py <in> <out> [--keep 0.4] [--scale 70] [--seed 3] [--rows t,b]
"""

import argparse

import numpy as np
from PIL import Image, ImageFilter


def blur(a: np.ndarray, r: float) -> np.ndarray:
    im = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8)) if a.ndim == 2 else None
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r)), dtype=np.float32) / 255


def blur_rgb(a: np.ndarray, r: float) -> np.ndarray:
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r)), dtype=np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--keep", type=float, default=0.4, help="share of the dust left (0..1)")
    ap.add_argument("--scale", type=float, default=70, help="size of the patches, pixels")
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--rows", help="t,b: only rows in this range are touched")
    args = ap.parse_args()

    from rembg import new_session, remove

    img = Image.open(args.src).convert("RGB")
    rgb = np.asarray(img, dtype=np.float32)
    h, w, _ = rgb.shape

    # The figures, shrunk a little so the background next to them is never touched.
    cut = remove(img, session=new_session("u2net_human_seg"), post_process_mask=True, only_mask=True)
    figure = np.asarray(cut.filter(ImageFilter.MinFilter(9)), dtype=np.float32) / 255

    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    sat = (mx - mn) / np.maximum(mx, 1)
    lum = rgb.mean(axis=2)
    # Dark, colourless cloth (not skin, rope, staff or the grey background).
    cloth = figure * (sat < 0.22) * (lum < 150)

    # Clean cloth colour: the darker cloth.
    base = np.percentile(lum[cloth > 0.5], 25)
    low = blur_rgb(rgb, 6)
    low_lum = low.mean(axis=2)
    excess = np.clip(low_lum - base, 0, None)  # how much the dust brightens it, at large scale

    # Smooth random field in 0..1, then the share that keeps its dust.
    rng = np.random.default_rng(args.seed)
    small = rng.random((max(2, int(h / args.scale)), max(2, int(w / args.scale))))
    field = np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), dtype=np.float32) / 255
    field = blur(field, args.scale / 4)
    field = (field - field.min()) / max(1e-6, field.max() - field.min())
    # A little more dust lower down the picture (hems).
    field = np.clip(field + np.linspace(-0.12, 0.12, h)[:, None], 0, 1)
    thr = np.quantile(field[cloth > 0.5], 1 - args.keep)
    keep = np.clip((field - thr) / 0.12 + 0.5, 0, 1)

    remove_amount = cloth * (1 - keep)
    if args.rows:
        t, b = (int(v) for v in args.rows.split(","))
        rows = np.zeros(h, dtype=np.float32)
        rows[t:b] = 1
        remove_amount *= blur(np.repeat(rows[:, None], w, axis=1), 20)
    remove_amount = blur(remove_amount, 3)

    # Scale the pixel down by the dust's share of its brightness: texture is kept in proportion.
    factor = (base + 1) / (low_lum + 1)
    factor = 1 - remove_amount * (1 - np.clip(factor, 0, 1))
    out = rgb * factor[:, :, None]
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(args.out, quality=95)
    print(args.out, f"base {base:.0f}")


if __name__ == "__main__":
    main()
