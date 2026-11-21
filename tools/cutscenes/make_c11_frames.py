# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Build the 13 active frames of C11.TTM (the intro campfire & assassin scene) from the master shots.

Crops and zooms each frame from the static master keyframes in art/cutscenes/c11/ so characters never flicker,
applies the same crisp old-school colour/palette treatment as tools/portraits/make_portraits.py, and writes:
  public/cutscenes/<hash>.png           1280x800 frames (4x scene pixels, matching cutsceneHd.ts)
  art/cutscenes/_c11_preview.png        contact sheet comparing original vs remake

Usage: uv run tools/cutscenes/make_c11_frames.py [--block 2] [--colors 56]
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
MASTERS = ROOT / "art" / "cutscenes" / "c11"
OUT = ROOT / "public" / "cutscenes"

# 1280x800 (4x 320x200); the picture window inside (14,10,305,113) is (15,11)-(304,112) -> 289x101.
CANVAS_W, CANVAS_H = 1280, 800
WIN_X, WIN_Y = 15 * 4, 11 * 4
WIN_W, WIN_H = 289 * 4, 101 * 4  # 1156 x 404
BORDER_COLOR = (90, 14, 14)

# (hash, master_filename, crop_box_normalized (left, top, right, bottom))
FRAMES: list[tuple[str, str, tuple[float, float, float, float]]] = [
    # Campfire sequence (00..06): Gorath raises chained arms & camera pushes in
    ("18f3df55", "camp_calm.png", (0.00, 0.00, 1.00, 1.00)),
    ("d687d481", "camp_calm.png", (0.03, 0.02, 0.97, 0.96)),
    ("81713e6f", "camp_spread.png", (0.00, 0.00, 1.00, 1.00)),
    ("641eadb5", "camp_spread.png", (0.04, 0.02, 0.96, 0.94)),
    ("c6a380f1", "camp_spread.png", (0.09, 0.03, 0.91, 0.88)),
    ("c0ac9fbe", "camp_spread.png", (0.15, 0.04, 0.85, 0.80)),
    ("f7a74f9c", "camp_spread.png", (0.21, 0.04, 0.79, 0.72)),
    # Fight sequence (08..13): Gorath grapples the assassin & forces him back
    ("ef09b9b1", "grapple_up.png", (0.00, 0.00, 1.00, 1.00)),
    ("d248604f", "grapple_up.png", (0.03, 0.00, 0.97, 0.94)),
    ("ba432c14", "grapple_down.png", (0.02, 0.00, 0.96, 0.94)),
    ("839e1ce2", "grapple_down.png", (0.05, 0.00, 0.94, 0.89)),
    ("374fce90", "grapple_down.png", (0.08, 0.01, 0.92, 0.85)),
    ("c7ccd474", "grapple_down.png", (0.11, 0.02, 0.90, 0.81)),
]


def old_school(img: Image.Image, block: int, colors: int) -> Image.Image:
    """Downscale by `block` (1 = full 289x101 retro pixels, 2 = 578x202 crisp 2x2 blocks), quantize without dither, upscale NEAREST."""
    small_size = (289 * block, 101 * block)
    small = img.convert("RGB").resize(small_size, Image.LANCZOS)
    small = ImageEnhance.Color(small).enhance(1.12)
    small = ImageEnhance.Contrast(small).enhance(1.08)
    small = small.filter(ImageFilter.UnsharpMask(radius=1, percent=55, threshold=2))
    pal = small.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    return pal.resize((WIN_W, WIN_H), Image.NEAREST)


def crop_aspect(im: Image.Image, norm_box: tuple[float, float, float, float]) -> Image.Image:
    """Crop normalized box while preserving the target 1156:404 aspect ratio."""
    w, h = im.size
    l, t, r, b = norm_box[0] * w, norm_box[1] * h, norm_box[2] * w, norm_box[3] * h
    cw, ch = r - l, b - t
    target_ar = WIN_W / WIN_H
    if cw / ch > target_ar:
        cw = ch * target_ar
        cx = (l + r) / 2
        l = cx - cw / 2
    else:
        ch = cw / target_ar
        cy = (t + b) / 2
        t = cy - ch / 2
    l = max(0.0, min(w - cw, l))
    t = max(0.0, min(h - ch, t))
    return im.crop((round(l), round(t), round(l + cw), round(t + ch)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", type=int, default=2, choices=(1, 2, 4), help="pixel block factor: 1=4x4 blocks, 2=2x2 blocks, 4=1x1")
    ap.add_argument("--colors", type=int, default=56, help="palette size for median-cut quantization (0 = keep full color)")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    cache: dict[str, Image.Image] = {}
    built: list[tuple[str, Image.Image]] = []

    for h, master_name, box in FRAMES:
        if master_name not in cache:
            p = MASTERS / master_name
            if not p.exists():
                raise SystemExit(f"Missing master shot: {p}")
            cache[master_name] = Image.open(p).convert("RGB")

        cropped = crop_aspect(cache[master_name], box)
        if args.colors > 0:
            win = old_school(cropped, args.block, args.colors)
        else:
            win = cropped.resize((WIN_W, WIN_H), Image.LANCZOS)

        canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((WIN_X - 4, WIN_Y - 4, WIN_X + WIN_W + 3, WIN_Y + WIN_H + 3), outline=BORDER_COLOR, width=4)
        canvas.paste(win, (WIN_X, WIN_Y))
        out_path = OUT / f"{h}.png"
        canvas.save(out_path)
        built.append((h, win))
        print(f"wrote {out_path}")

    # Side-by-side contact sheet of all 13 active windows (578x202 each)
    cw, ch = 578, 202
    cols = 2
    rows = (len(built) + 1) // 2
    sheet = Image.new("RGB", (cw * cols, ch * rows), (20, 16, 14))
    sdraw = ImageDraw.Draw(sheet)
    for i, (h, win) in enumerate(built):
        thumb = win.resize((cw, ch), Image.NEAREST)
        x = (i % cols) * cw
        y = (i // cols) * ch
        sheet.paste(thumb, (x, y))
        sdraw.rectangle((x + 4, y + 4, x + 90, y + 22), fill=(0, 0, 0))
        sdraw.text((x + 8, y + 7), f"{i:02d} {h}", fill=(255, 230, 130))
    preview = ROOT / "art" / "cutscenes" / "_c11_preview.png"
    sheet.save(preview)
    print(f"preview -> {preview}")


if __name__ == "__main__":
    main()
