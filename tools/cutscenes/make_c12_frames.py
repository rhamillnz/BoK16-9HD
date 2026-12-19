# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy"]
# ///
"""Build the frames of C12.TTM (end of chapter 1: Arutha and Pug, Gorath unhooding, the arrow and the spell)
from redrawn master shots, the way make_c11_frames.py does for C11.

Every original frame is matched to one master shot (a redrawn still of that pose, art/cutscenes/c12/*.png,
made with comfy_scene.py). What moves on top is drawn anew at the master's size: the arrow is drawn from scratch
at the place and length it has in the original frame, and the spell (fireball, burst) is rendered as a glow from
the shape and brightness of the original effect. The result gets the same palette treatment as C11 and goes to
  public/cutscenes/<hash>.png            1280x800 frames, keyed by the original frame's hash
  art/cutscenes/_c12_preview.png         contact sheet, original | remake

Plain black and white frames are left to the originals.

Usage: uv run tools/cutscenes/make_c12_frames.py [--frames art/derived/cutscene-frames] [--list]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from make_c11_frames import BORDER_COLOR, CANVAS_H, CANVAS_W, WIN_H, WIN_W, WIN_X, WIN_Y, old_school  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MASTERS = ROOT / "art" / "cutscenes" / "c12"
OUT = ROOT / "public" / "cutscenes"

# Original frames that show each pose (by hash), and the master drawn for it.
POSES = {
    "d9b4de55": "arutha_pug_wide",
    "5035758d": "arutha_pug_wide",
    "a5ea4385": "arutha_pug_raise",
    "f54409c8": "arutha_pug_cast",
    "93e9a915": "hall_hooded",
    "7e3189d2": "hall_hands",
    "245bff3c": "hall_unhooded",
    "a3e828fc": "caster",
}
# Which take of each master is used (later takes fixed poses or colours the model got wrong).
MASTER_FILE = {
    "hall_hooded": "hall_hooded2",
    "hall_hands": "hall_hands3",
    "hall_unhooded": "hall_unhooded4",
    "wall": "wall3",  # the first take with its torch cropped off (wall2 came out pale and flat)
    "caster": "caster2",
}
# Masters given the original's overall colour (the redrawn wall came out pale yellow; the original is red-brown).
MATCH_COLOURS = {"wall", "caster"}
# How far toward the original's colours (all the way flattens the stone).
MATCH_SHARE = 0.6
# Masters the spell is drawn on.
SPELL_ON = {"arutha_pug_raise", "arutha_pug_cast", "caster", "wall"}
# Arrow length in scene pixels when wholly in view (measured on the originals).
ARROW_LEN = 105


def match_colours(img: Image.Image, target: np.ndarray) -> Image.Image:
    """Shifts and scales each channel of `img` to the mean and spread of `target` (an original window)."""
    a = np.asarray(img, dtype=float)
    t = target.reshape(-1, 3).astype(float)
    flat = a.reshape(-1, 3)
    out = (a - flat.mean(0)) / (flat.std(0) + 1e-6) * t.std(0) + t.mean(0)
    return Image.fromarray(np.uint8(np.clip(a * (1 - MATCH_SHARE) + out * MATCH_SHARE, 0, 255)))


def window(a: np.ndarray) -> np.ndarray:
    return a[11:112, 15:304]


def spell_mask(w: np.ndarray) -> np.ndarray:
    r, g, b = w[..., 0], w[..., 1], w[..., 2]
    return (r > g + 35) & (b > g + 25)


def add_spell(pic: Image.Image, win: np.ndarray, mask: np.ndarray) -> Image.Image:
    """Adds the spell as light: outline from the mask, a violet glow, hot pink flame and a white core by brightness."""
    if not mask.any():
        return pic
    size = pic.size
    lum = win.mean(2) / 255.0 * mask

    def up(a: np.ndarray, blur: float) -> np.ndarray:
        im = Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255)).resize(size, Image.BICUBIC)
        return np.asarray(im.filter(ImageFilter.GaussianBlur(blur)), dtype=float) / 255

    k = size[0] / 289
    body = up(mask.astype(float), 0.8 * k)
    halo = up(mask.astype(float), 6 * k)
    hot = up(np.clip((lum - 0.35) * 2.2, 0, 1), 1.0 * k)
    light = (
        halo[..., None] * np.array([0.55, 0.12, 0.75]) * 0.9
        + body[..., None] * np.array([0.85, 0.22, 0.72])
        + hot[..., None] * np.array([1.0, 0.75, 0.95]) * 1.2
    )
    base = np.asarray(pic, dtype=float) / 255
    out = 1 - (1 - base) * (1 - np.clip(light, 0, 1))  # screen blend
    return Image.fromarray(np.uint8(np.clip(out, 0, 1) * 255))


def arrows(win: np.ndarray) -> list[tuple[float, float, float]]:
    """(tip x, tail x, y) in scene pixels of the arrow in a wall frame, if there is one. Its steel and fletching
    are the only grey, fairly bright pixels on the reddish wall; only the head reaches full brightness, and the
    thin shaft between them often does not show, so the arrow is placed by its head, or by its tail without one."""
    sat = win.max(2) - win.min(2)
    lum = win.mean(2)
    m = (sat < 30) & (lum > 70) & ~spell_mask(win)
    rows = m.sum(1)
    y = int(rows.argmax())
    if rows[y] < 6:
        return []
    band = slice(max(0, y - 3), y + 4)
    xs = np.where(m[band].any(0))[0]
    head = [x for x in xs if lum[band, x][m[band, x]].max() >= 195]
    if head:
        tip = float(min(head))
        return [(tip, tip + ARROW_LEN, float(y))]
    tail = float(xs.max())
    return [(tail - ARROW_LEN, tail, float(y))]


def draw_arrow(img: Image.Image, tip: float, tail: float, y: float) -> None:
    """An arrow flying left: steel head at `tip`, ash shaft, grey goose fletching at `tail` (scene pixels)."""
    sx = img.width / 289
    sy = img.height / 101
    X = lambda v: v * sx
    Y = lambda v: v * sy
    d = ImageDraw.Draw(img, "RGBA")
    # shadow on the wall
    d.line([(X(tip + 4), Y(y + 1.8)), (X(tail), Y(y + 1.8))], fill=(0, 0, 0, 90), width=round(sy * 1.6))
    d.line([(X(tip + 5), Y(y)), (X(tail), Y(y))], fill=(70, 50, 32, 255), width=round(sy * 1.7))
    d.line([(X(tip + 5), Y(y)), (X(tail), Y(y))], fill=(196, 172, 132, 255), width=round(sy * 1.1))
    d.line([(X(tip + 5), Y(y - 0.25)), (X(tail), Y(y - 0.25))], fill=(236, 220, 188, 255), width=max(1, round(sy * 0.35)))
    # head
    d.polygon([(X(tip), Y(y)), (X(tip + 9), Y(y - 2.4)), (X(tip + 7), Y(y)), (X(tip + 9), Y(y + 2.4))], fill=(60, 62, 68, 255))
    d.polygon([(X(tip + 0.6), Y(y)), (X(tip + 8.3), Y(y - 1.9)), (X(tip + 6.8), Y(y)), (X(tip + 8.3), Y(y + 1.9))], fill=(184, 190, 198, 255))
    d.line([(X(tip + 0.6), Y(y)), (X(tip + 7.5), Y(y - 1.6))], fill=(240, 242, 246, 255), width=max(1, round(sy * 0.4)))
    # fletching
    for s in (-1, 1):
        d.polygon(
            [(X(tail - 12), Y(y)), (X(tail - 3), Y(y + s * 2.6)), (X(tail + 0.5), Y(y + s * 2.6)), (X(tail - 4), Y(y))],
            fill=(214, 206, 192, 255) if s < 0 else (160, 150, 138, 255),
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=Path, default=ROOT / "art" / "derived" / "cutscene-frames")
    ap.add_argument("--block", type=int, default=2)
    ap.add_argument("--colors", type=int, default=56)
    ap.add_argument("--list", action="store_true", help="print the hashes built, one per line")
    args = ap.parse_args()

    hashes = json.load(open(args.frames / "index.json"))["C12.TTM"]
    orig = {h: np.asarray(Image.open(args.frames / f"{h}.png").convert("RGB"), dtype=np.int16) for h in hashes}
    refs = {name: window(orig[h]) for h, name in POSES.items()}
    plain = lambda w: w.mean() < 8 or w.mean() > 240
    wall_frames = [
        w
        for w in (window(orig[h]) for h in hashes)
        if not plain(w) and min(np.abs(w - r).mean() for r in refs.values()) > 20
    ]
    # the bare wall: per-pixel median of the frames closest to it
    stack = np.stack(wall_frames)
    med = np.median(stack, 0)
    stack = stack[np.abs(stack - med).mean((1, 2, 3)) < 25]
    wall = np.median(stack, 0)
    refs["wall"] = wall

    masters: dict[str, Image.Image] = {}
    built: list[tuple[str, Image.Image, np.ndarray]] = []
    OUT.mkdir(parents=True, exist_ok=True)
    for h in hashes:
        w = window(orig[h])
        if plain(w):
            continue  # black or white: the original is already right
        name = min(refs, key=lambda n: np.abs(w - refs[n]).mean())
        if name not in masters:
            masters[name] = Image.open(MASTERS / f"{MASTER_FILE.get(name, name)}.png").convert("RGB")
            if name in MATCH_COLOURS:
                masters[name] = match_colours(masters[name], refs[name])
        pic = masters[name].copy()
        if name == "wall":
            for tip, tail, y in arrows(w):
                draw_arrow(pic, tip, tail, y)
        win = old_school(pic, args.block, args.colors) if args.colors > 0 else pic.resize((WIN_W, WIN_H), Image.LANCZOS)
        if name in SPELL_ON:
            win = add_spell(win, w, spell_mask(w))
        canvas = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))
        ImageDraw.Draw(canvas).rectangle(
            (WIN_X - 4, WIN_Y - 4, WIN_X + WIN_W + 3, WIN_Y + WIN_H + 3), outline=BORDER_COLOR, width=4
        )
        canvas.paste(win, (WIN_X, WIN_Y))
        canvas.save(OUT / f"{h}.png")
        built.append((h, win, w))
        if args.list:
            print(h)

    cw, ch = 578, 202
    sheet = Image.new("RGB", (cw * 2, ch * len(built)), (20, 16, 14))
    for i, (h, win, w) in enumerate(built):
        sheet.paste(Image.fromarray(np.uint8(w)).resize((cw, ch), Image.NEAREST), (0, i * ch))
        sheet.paste(win.resize((cw, ch), Image.NEAREST), (cw, i * ch))
        ImageDraw.Draw(sheet).text((cw + 8, i * ch + 6), f"{i:02d} {h}", fill=(255, 230, 130))
    sheet.save(ROOT / "art" / "cutscenes" / "_c12_preview.png")
    print(f"{len(built)} frames -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
