"""Side-by-side comparison of a character's turnaround sheet with its MPFB and MetaHuman renders.

uv run --with pillow python compare_sheet.py <name> <out.png> [--mpfb dir] [--mh dir]

Rows: sheet, MPFB, MetaHuman. Columns: front, three-quarter, side, back, face. Renders are cropped to a fixed
window around the figure (each tool frames its shots the same way every time) and every cell is scaled to one
height so proportions can be compared directly.
"""
import sys, argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("name"); ap.add_argument("out")
ap.add_argument("--mpfb"); ap.add_argument("--mh"); ap.add_argument("--s3d")
ap.add_argument("--h", type=int, default=520)
a = ap.parse_args()
n = a.name
ART = Path(f"C:/BoK16-9HD/art/characters/{n}")
V = ART / "ref" / "views"
mpfb = Path(a.mpfb or ART / "renders" / "mpfb_v2")
mh = Path(a.mh or f"C:/BoK16-9HD-Unreal/staging/characters/{n}/mh_renders")
s3d = Path(a.s3d or ART / "renders" / "sheet3d_v1")


def first(*names):
    for x in names:
        p = V / x
        if p.exists():
            return p
    return None


ref = [first("body_front.png"), first("body_three_quarter.png"), first("body_left.png"), first("body_back.png"),
       first("head_tq.png", "sheet2_head_tq.png")]
COLS = ["Front", "Three-quarter", "Side", "Back", "Face"]
# crop windows (fractions of the frame) per tool and shot
CROP = {"s3d": {"body": (0.12, 0.06, 0.88, 0.96), "head": (0.0, 0.0, 1.0, 1.0)}, "mpfb": {"body": (0.12, 0.08, 0.88, 0.94), "head": (0.1, 0.05, 0.9, 0.95)},
        "mh": {"body": (0.15, 0.2, 0.85, 0.8), "head": (0.12, 0.0, 0.88, 0.85)}}
shots = ["front", "three_quarter", "side", "back", "head"]


def cell(path, crop=None):
    if path is None or not Path(path).exists():
        return None
    im = Image.open(path).convert("RGB")
    if crop:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    return im.resize((max(1, int(im.width * a.h / im.height)), a.h))


rows = [("Your sheet", [cell(p) for p in ref]),
        ("MPFB2", [cell(mpfb / f"{n}_{s}.png", CROP["mpfb"]["head" if s == "head" else "body"]) for s in shots]),
        ("MetaHuman", [cell(mh / f"{n}_{s}.png", CROP["mh"]["head" if s == "head" else "body"]) for s in shots])]
if s3d.exists():
    rows.insert(1, ("Built from the sheet (Hunyuan3D + sheet photos)", [cell(s3d / f"{n}_{s}.png", CROP["s3d"]["head" if s == "head" else "body"]) for s in shots]))
colw = [max((r[1][c].width if r[1][c] else 0) for r in rows) for c in range(5)]
lab = 34
W, H = sum(colw) + 8 * 6, lab + len(rows) * (a.h + lab)
sheet = Image.new("RGB", (W, H), (24, 24, 26))
d = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("arial.ttf", 22)
except OSError:
    font = ImageFont.load_default()
x = 8
for c in range(5):
    d.text((x + 4, 6), COLS[c], fill=(220, 220, 220), font=font)
    x += colw[c] + 8
for r, (title, cells) in enumerate(rows):
    y = lab + r * (a.h + lab)
    d.text((12, y + 4), title, fill=(255, 210, 120), font=font)
    x = 8
    for c in range(5):
        if cells[c]:
            sheet.paste(cells[c], (x + (colw[c] - cells[c].width) // 2, y + lab))
        x += colw[c] + 8
sheet.save(a.out, quality=88)
print("wrote", a.out, sheet.size)
