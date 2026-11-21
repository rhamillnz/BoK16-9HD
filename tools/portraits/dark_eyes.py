# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy"]
# ///
"""Turn light irises dark brown in a photo, leaving the whites, catchlights, lids and skin alone.

Each eye is given as cx,cy,r (iris centre and radius in pixels). Inside that circle, pixels darker than the
surrounding skin (the iris, not the lid) get a dark brown colour at a lower brightness, keeping their own light and
shade pattern; bright catchlights and the dark pupil are kept.

  uv run tools/portraits/dark_eyes.py <in> <out> --eye cx,cy,r [--eye ...] [--strength 1.0] [--check <png>]
"""

import argparse

import numpy as np
from PIL import Image, ImageDraw

BROWN = np.array([62, 38, 24], dtype=np.float32)  # deep brown iris at mid brightness


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--eye", action="append", required=True)
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--core", action="store_true", help="recolour the whole inner iris disc, not only darker pixels")
    ap.add_argument("--check", help="also write a zoomed before/after strip of every eye here")
    args = ap.parse_args()

    img = Image.open(args.src).convert("RGB")
    rgb = np.asarray(img, dtype=np.float32).copy()
    before = rgb.copy()
    lum = rgb.mean(axis=2)
    eyes = [tuple(float(v) for v in e.split(",")) for e in args.eye]
    for cx, cy, r in eyes:
        x0, x1 = int(cx - 2.5 * r), int(cx + 2.5 * r) + 1
        y0, y1 = int(cy - 2.5 * r), int(cy + 2.5 * r) + 1
        ys, xs = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(xs - cx, ys - cy)
        ring = (d > 1.6 * r) & (d < 2.4 * r)
        skin = np.median(lum[y0:y1, x0:x1][ring])
        inside = np.clip((r + 0.8 - d) / 1.6, 0, 1)  # soft-edged disc
        l = lum[y0:y1, x0:x1]
        iris_l = np.median(l[d < r * 0.85]) if np.any(d < r * 0.85) else l.mean()
        # Darker than the skin around it -> iris (lids and lashes are about skin brightness or darker but thin).
        darker = np.clip((skin - l) / max(8.0, (skin - iris_l) * 0.6), 0, 1)
        if args.core:
            # Mid-brown irises are close to the skin's brightness: take the whole inner disc regardless.
            darker = np.maximum(darker, np.clip((0.95 * r - d) / 1.2, 0, 1))
        # Catchlights: much brighter than the iris (an absolute level misses them in a dim, compressed photo).
        keep_light = np.clip((l - min(200.0, iris_l + 45)) / 20, 0, 1)
        w = inside * darker * (1 - keep_light) * args.strength
        # New colour: brown with the pixel's own relative shading, overall darker.
        shade = np.clip(l / max(iris_l, 1), 0.3, 1.6)
        new = BROWN[None, None, :] * shade[:, :, None]
        new = np.minimum(new, rgb[y0:y1, x0:x1])  # never brighter than it was (keeps the pupil black)
        rgb[y0:y1, x0:x1] = rgb[y0:y1, x0:x1] * (1 - w[:, :, None]) + new * w[:, :, None]

    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(args.out, quality=95)
    print(args.out)

    if args.check:
        tiles = []
        for cx, cy, r in eyes:
            b = (int(cx - 3 * r), int(cy - 2 * r), int(cx + 3 * r), int(cy + 2 * r))
            k = max(1, int(160 / (6 * r)))
            pair = []
            for src in (before, rgb):
                t = Image.fromarray(np.clip(src, 0, 255).astype(np.uint8)).crop(b)
                pair.append(t.resize((t.width * k, t.height * k), Image.NEAREST))
            tile = Image.new("RGB", (pair[0].width * 2 + 4, pair[0].height), (255, 0, 0))
            tile.paste(pair[0], (0, 0))
            tile.paste(pair[1], (pair[0].width + 4, 0))
            tiles.append(tile)
        W = max(t.width for t in tiles)
        sheet = Image.new("RGB", (W, sum(t.height + 6 for t in tiles)), (30, 30, 30))
        y = 0
        for t in tiles:
            sheet.paste(t, (0, y))
            y += t.height + 6
        sheet.save(args.check)
        print(args.check)


if __name__ == "__main__":
    main()
