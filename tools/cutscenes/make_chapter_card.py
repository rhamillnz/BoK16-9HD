# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy"]
# ///
"""Build the frames of a chapter title card (CHAPTERn.TTM: the dragon card, a flame that writes the numeral)
from two redrawn masters in art/cutscenes/ch<n>card/: card.png (no numeral) and card_I.png (with it).

The flame is rendered anew as light, from where the original's flame is brighter than its card, with an
orange-to-white ramp. Output as make_c11_frames.py: public/cutscenes/<hash>.png (1280x800, the whole screen)
and art/cutscenes/_ch<n>card_preview.png.

Usage: uv run tools/cutscenes/make_chapter_card.py --chapter 1 [--frames art/derived/cutscene-frames] [--list]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "public" / "cutscenes"
W, H = 1280, 800
# The numeral is in place from this frame of the card on (earlier ones show the plain card, with the flame).
NUMERAL_FROM = 9
NUMERAL_MASTER = "card_I2.png"


def old_school(img: Image.Image, colors: int = 56) -> Image.Image:
    """As make_c11_frames.old_school, for the whole 320x200 screen: 640x400 blocks, no-dither palette."""
    small = img.convert("RGB").resize((640, 400), Image.LANCZOS)
    small = ImageEnhance.Color(small).enhance(1.08)
    small = small.filter(ImageFilter.UnsharpMask(radius=1, percent=55, threshold=2))
    pal = small.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    return pal.resize((W, H), Image.NEAREST)


def toward(img: Image.Image, target: np.ndarray, k: float) -> Image.Image:
    """Moves `img` part way (k) toward the channel means and spreads of `target`: the redrawn parchment is paler."""
    a = np.asarray(img, dtype=float)
    flat, t = a.reshape(-1, 3), target.reshape(-1, 3).astype(float)
    matched = (a - flat.mean(0)) / (flat.std(0) + 1e-6) * t.std(0) + t.mean(0)
    return Image.fromarray(np.uint8(np.clip(a * (1 - k) + matched * k, 0, 255)))


def add_flame(pic: Image.Image, frame: np.ndarray, card: np.ndarray) -> Image.Image:
    """Screen-blends a flame where `frame` is brighter and warmer than the bare `card` (both 320x200 originals)."""
    lum = frame.mean(2)
    m = (np.abs(frame - card).sum(2) > 60) & (lum > 90) & (frame[..., 0] > frame[..., 2] + 40)
    if not m.any():
        return pic
    heat = np.clip((lum - 90) / 150, 0, 1) * m

    def up(a: np.ndarray, blur: float) -> np.ndarray:
        im = Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255)).resize((W, H), Image.BICUBIC)
        return np.asarray(im.filter(ImageFilter.GaussianBlur(blur)), dtype=float) / 255

    body = up(m.astype(float), 2.5)
    halo = up(m.astype(float), 18)
    hot = up(heat, 3)
    # painted over the parchment (light would not show on it): deep red at the edges, orange, a yellow-white core
    t = np.clip(hot * 1.4, 0, 1)[..., None]
    colour = np.array([0.62, 0.12, 0.03]) * (1 - t) + np.array([1.0, 0.62, 0.16]) * t
    colour = colour + np.clip(t - 0.75, 0, 1) * np.array([0, 1.2, 2.4])
    alpha = np.clip(body * 0.95 + halo * 0.22, 0, 1)[..., None]
    base = np.asarray(pic, dtype=float) / 255
    out = base * (1 - alpha) + np.clip(colour, 0, 1) * alpha
    return Image.fromarray(np.uint8(np.clip(out, 0, 1) * 255))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--frames", type=Path, default=ROOT / "art" / "derived" / "cutscene-frames")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    masters = ROOT / "art" / "cutscenes" / f"ch{args.chapter}card"
    hashes = json.load(open(args.frames / "index.json"))[f"CHAPTER{args.chapter}.TTM"]
    orig = [np.asarray(Image.open(args.frames / f"{h}.png").convert("RGB"), dtype=np.int16) for h in hashes]
    tan = lambda name: toward(Image.open(masters / name).convert("RGB"), orig[0], 0.5)
    plain_card = old_school(tan("card.png"))
    numeral_card = old_school(tan(NUMERAL_MASTER))
    OUT.mkdir(parents=True, exist_ok=True)
    built = []
    for i, (h, f) in enumerate(zip(hashes, orig)):
        if f.mean() < 8:
            continue  # black: the original is already right
        pic = numeral_card if i >= NUMERAL_FROM else plain_card
        if 1 < i <= NUMERAL_FROM:  # the flame burns from the third frame until the numeral is written
            pic = add_flame(pic, f, orig[0])
        pic.save(OUT / f"{h}.png")
        built.append((h, f, pic))
        if args.list:
            print(h)
    sheet = Image.new("RGB", (640 * 2, 400 * len(built)))
    for k, (h, f, pic) in enumerate(built):
        sheet.paste(Image.fromarray(np.uint8(f)).resize((640, 400), Image.NEAREST), (0, k * 400))
        sheet.paste(pic.resize((640, 400)), (640, k * 400))
    sheet.save(ROOT / "art" / "cutscenes" / f"_ch{args.chapter}card_preview.png")
    print(f"{len(built)} frames -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
