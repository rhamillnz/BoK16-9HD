# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["pillow", "rembg[cpu]"]
# ///
"""Old-school party portraits from the character pictures in art/characters.

For each character it writes, into public/portraits/:
  <name>_talk.png  the dialogue portrait: a bust cut out of its background, at about the size of the original's
                   ACT00n.BMX (104 x 94), in a small palette with hard-edged transparency
  <name>_head.png  the party-bar head: the face in a dark-rimmed oval, the size of a HEADS.BMX head (56 x 45)
and art/characters/_portraits_preview.png, the new ones beside the originals (when --orig points at their PNGs).

Usage: uv run tools/portraits/make_portraits.py [--orig <dir of exported originals>] [--colors 40]
Crops are in source pixels of art/characters/<name>/<picture>; edit CHARACTERS to reframe.
"""

import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
TALK_SIZE = (104, 94)
HEAD_SIZE = (56, 45)

# name: picture, bust crop (left, top, width) and face crop (left, top, width); heights follow the target shapes.
# "orig" is the character's index in the original (HEADS.BMX order: Locklear, Gorath, Owyn, Pug, James, Patrus).
# Optional "face_picture" takes the face from another picture, and "face_keep" (left, top, right, bottom) keeps
# only that part of it: the rest is filled with the background colour, so a crop may run past the edge of the
# picture or past a neighbouring view on a turnaround sheet.
CHARACTERS = {
    "locklear": {"picture": "locklear/Locklear.jpg", "bust": (1150, 60, 490), "face": (1255, 95, 290), "orig": 0},
    "gorath": {"picture": "gorath/gorath_v2.jpg", "bust": (700, 30, 676), "face": (780, 115, 410), "orig": 1},
    "owyn": {"picture": "owyn/owyn.jpg", "bust": (1160, 110, 490), "face": (1265, 140, 290), "orig": 2},
    # The "v4" Pug (aged up from the boy picture). Bust from the full-length sheet, face from the head sheet (its
    # third view mirrored and the irises darkened with dark_eyes.py --core).
    "pug": {
        "picture": "pug/Pug v4 turnaround.jpg",
        "bust": (95, 28, 235),
        "face_picture": "pug/Pug v4 head turnaround.jpg",
        "face": (-12, 75, 440),
        "face_keep": (0, 0, 404, 768),
        "face_bg": (46, 40, 32),
        "orig": 3,
    },
    # A turnaround sheet: the bust from the full-length front view, the face from the front head view.
    "james": {
        "picture": "james/James turnaround sheet rapier.jpg",
        "bust": (110, 85, 340),
        "face": (-80, 1480, 645),
        "face_keep": (0, 1350, 462, 2150),
        # The sheet's flat grey behind the head looks wrong in the oval: cut it out onto a dark tone instead.
        "face_bg": (46, 40, 32),
        "orig": 4,
    },
    # Bust (with his staff, like the original's) from the full-length sheet, face from the head-and-shoulders one.
    "patrus": {
        "picture": "patrus/Patrus turnaround.jpg",
        "bust": (83, 69, 605),
        "face_picture": "patrus/Patrus head and shoulders turnaround.jpg",
        "face": (-101, 230, 946),
        "face_keep": (0, 0, 790, 1536),
        "face_bg": (46, 40, 32),
        # The cut-out models drop his staff: also keep whatever clearly differs from the sheet's plain grey.
        "keep_off_background": 16,
        "orig": 5,
    },
}


def keep_only(img: Image.Image, keep: tuple[int, int, int, int]) -> Image.Image:
    """`img` with everything outside `keep` filled with the colour just inside its top-left corner."""
    bg = img.getpixel((keep[0] + 8, keep[1] + 8))
    out = Image.new("RGB", img.size, bg)
    out.paste(img.crop(keep), keep[:2])
    return out


def with_off_background(rgb: Image.Image, cut: Image.Image, threshold: int) -> Image.Image:
    """`cut` (RGBA) with every pixel of `rgb` that differs from its plain background colour (sampled at the top-left
    corner) by more than `threshold` made opaque too: keeps thin props a person cut-out drops."""
    bg = rgb.getpixel((4, 4))
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, bg)).convert("L").point(lambda v: 255 if v > threshold else 0)
    # Close small gaps (a lit edge close to the grey), then drop specks.
    diff = diff.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))
    diff = diff.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    out = rgb.convert("RGBA")
    out.putalpha(ImageChops.lighter(cut.getchannel("A"), diff))
    return out


def crop(img: Image.Image, b: tuple[int, int, int, int]) -> Image.Image:
    """Crop that may run past the picture's edges; the outside takes the colour at the nearest top-left pixel."""
    bg = img.getpixel((max(0, b[0]) + 8, max(0, b[1]) + 8))
    out = Image.new("RGB", (b[2] - b[0], b[3] - b[1]), bg)
    out.paste(img.crop((max(0, b[0]), max(0, b[1]), min(img.width, b[2]), min(img.height, b[3]))),
              (max(0, -b[0]), max(0, -b[1])))
    return out


def box(left: int, top: int, width: int, size: tuple[int, int]) -> tuple[int, int, int, int]:
    return (left, top, left + width, top + round(width * size[1] / size[0]))


def old_school(img: Image.Image, size: tuple[int, int], colors: int) -> Image.Image:
    """Shrink to `size`, punch the colours up a little and cut them down to a small palette; 1-bit alpha."""
    rgba = img.convert("RGBA").resize(size, Image.LANCZOS)
    alpha = rgba.getchannel("A").point(lambda a: 255 if a >= 128 else 0)
    rgb = rgba.convert("RGB")
    rgb = ImageEnhance.Color(rgb).enhance(1.15)
    rgb = ImageEnhance.Contrast(rgb).enhance(1.12)
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1, percent=60, threshold=2))
    pal = rgb.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    out = pal.convert("RGBA")
    out.putalpha(alpha)
    return out


def head(img: Image.Image, colors: int) -> Image.Image:
    """The face in an oval with a dark rim, like a HEADS.BMX head."""
    w, h = HEAD_SIZE
    small = old_school(img, HEAD_SIZE, colors)
    scale = 8
    mask = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, w * scale - 1, h * scale - 1), fill=255)
    inner = Image.new("L", (w * scale, h * scale), 0)
    ImageDraw.Draw(inner).ellipse((3 * scale, 3 * scale, (w - 3) * scale - 1, (h - 3) * scale - 1), fill=255)
    mask = mask.resize(HEAD_SIZE, Image.BILINEAR).point(lambda a: 255 if a >= 128 else 0)
    inner = inner.resize(HEAD_SIZE, Image.BILINEAR)
    rim = Image.new("RGBA", HEAD_SIZE, (38, 26, 14, 255))
    out = Image.composite(small, rim, inner.point(lambda a: 255 if a >= 128 else 0))
    # A soft darkening towards the rim, in two steps so it stays blocky.
    shade = inner.filter(ImageFilter.GaussianBlur(3)).point(lambda a: 150 if a < 150 else (215 if a < 225 else 255))
    dark = Image.new("RGBA", HEAD_SIZE, (20, 12, 6, 255))
    out = Image.composite(out, Image.blend(out, dark, 0.45), shade.point(lambda a: 255 if a >= 215 else 0))
    out.putalpha(mask)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig", type=Path, help="folder of exported originals (HEADS.BMX_n.png, ACT00n.BMX_0.png)")
    ap.add_argument("--colors", type=int, default=40)
    ap.add_argument("--no-cutout", action="store_true", help="keep the background behind the bust")
    args = ap.parse_args()

    out_dir = ROOT / "public" / "portraits"
    out_dir.mkdir(parents=True, exist_ok=True)
    session = None
    if not args.no_cutout:
        from rembg import new_session, remove

        session = new_session("u2net_human_seg")

    rows = []
    for name, c in CHARACTERS.items():
        src = Image.open(ROOT / "art" / "characters" / c["picture"]).convert("RGB")
        bust = crop(src, box(*c["bust"], TALK_SIZE))
        if session is not None:
            cut = remove(bust, session=session, post_process_mask=True)
            if "keep_off_background" in c:
                cut = with_off_background(bust, cut, c["keep_off_background"])
            bust = cut
        talk = old_school(bust, TALK_SIZE, args.colors)
        talk.save(out_dir / f"{name}_talk.png")
        face_src = Image.open(ROOT / "art" / "characters" / c["face_picture"]).convert("RGB") if "face_picture" in c else src
        if "face_keep" in c:
            face_src = keep_only(face_src, c["face_keep"])
        face_img = crop(face_src, box(*c["face"], HEAD_SIZE))
        if "face_bg" in c and session is not None:
            cut = remove(face_img, session=session, post_process_mask=True)
            face_img = Image.alpha_composite(Image.new("RGBA", face_img.size, (*c["face_bg"], 255)), cut).convert("RGB")
        face = head(face_img, args.colors)
        face.save(out_dir / f"{name}_head.png")
        rows.append((name, c["orig"], talk, face))
        print(f"{name}: {out_dir / f'{name}_talk.png'}, {out_dir / f'{name}_head.png'}")

    # Preview: per character, original talk | new talk | original head | new head, enlarged without smoothing.
    k = 4
    cell_w, cell_h = 128 * k, 99 * k
    sheet = Image.new("RGB", (cell_w * 4, cell_h * len(rows)), (58, 50, 44))
    for r, (name, orig, talk, face) in enumerate(rows):
        pics: list[Image.Image | None] = [None, talk, None, face]
        if args.orig:
            for slot, file in ((0, f"ACT00{orig + 1}.BMX_0.png"), (2, f"HEADS.BMX_{orig}.png")):
                p = args.orig / file
                if p.exists():
                    o = Image.open(p).convert("RGBA")
                    expected = HEAD_SIZE[0] if slot == 2 else 160
                    if o.width > expected * 1.8:  # export-png.ts writes some pictures at 3x
                        o = o.resize((o.width // 3, o.height // 3), Image.NEAREST)
                    pics[slot] = o
        for col, pic in enumerate(pics):
            if pic is None:
                continue
            big = pic.resize((pic.width * k, pic.height * k), Image.NEAREST)
            x = col * cell_w + (cell_w - big.width) // 2
            y = r * cell_h + (cell_h - big.height) // 2
            sheet.paste(big, (x, y), big)
    preview = ROOT / "art" / "characters" / "_portraits_preview.png"
    sheet.save(preview)
    print(preview)


if __name__ == "__main__":
    main()
