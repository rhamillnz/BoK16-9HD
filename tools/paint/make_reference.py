# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["pillow", "numpy", "scipy", "rembg[cpu]"]
# ///
"""The reference the auto painters work from: Locklear, Gorath and Owyn cut out of their character pictures and
set together on a dusk background, 1500 x 1000. Also writes the figure mask (for edge emphasis).

  uv run tools/paint/make_reference.py <out.png>
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from rembg import new_session, remove
from scipy.ndimage import gaussian_filter

ROOT = Path(__file__).resolve().parents[2]
W, H = 1500, 1000
# picture, crop box in its pixels, scale, top-left on the canvas
FIGURES = [
    ("gorath", r"C:\ComfyUI\output\bak_test\Gorath alien v2 push B.jpg", (655, 0, 1376, 768), 0.62, (527, 92)),
    ("locklear", str(ROOT / "art/characters/locklear/Locklear.jpg"), (1150, 90, 1650, 800), 1.2, (20, 255)),
    ("owyn", str(ROOT / "art/characters/owyn/owyn.jpg"), (1160, 140, 1660, 850), 1.2, (880, 262)),
]


def background() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    t = yy / H
    top, mid, low = np.array([24, 44, 54]), np.array([46, 86, 90]), np.array([74, 48, 46])
    col = np.where(t[..., None] < 0.5, top + (mid - top) * (t[..., None] / 0.5), mid + (low - mid) * ((t[..., None] - 0.5) / 0.5))
    glow = np.exp(-(((xx - 750) / 330) ** 2 + ((yy - 330) / 260) ** 2))[..., None]
    col = col * (1 - 0.7 * glow) + np.array([224, 168, 96]) * 0.7 * glow
    edge = np.exp(-((np.minimum(xx, W - xx)) / 160) ** 2)[..., None] * (0.3 + 0.4 * t[..., None])
    col = col * (1 - edge) + np.array([122, 47, 94]) * edge
    noise = gaussian_filter(np.random.default_rng(3).normal(0, 1, (H, W)), 18)
    col = col + noise[..., None] / noise.std() * 6
    return np.clip(col, 0, 255)


def main() -> None:
    out = Path(sys.argv[1])
    canvas = background()
    fig_mask = np.zeros((H, W), np.float32)
    session = new_session("u2net_human_seg")
    for name, pic, box, s, (px, py) in FIGURES:
        crop = Image.open(pic).convert("RGB").crop(box)
        crop = crop.resize((round(crop.width * s), round(crop.height * s)), Image.LANCZOS)
        rgb = np.asarray(crop, np.float32)
        if name == "gorath":
            # Flat grey studio background: cut him out by his difference from it (the person model misses it).
            from scipy import ndimage as nd
            bg = np.median(rgb[:40, :40].reshape(-1, 3), 0)
            m = np.abs(rgb - bg).max(2) > 16
            m = nd.binary_fill_holes(nd.binary_closing(m, iterations=3))
            lab, n = nd.label(m)
            m = lab == (np.argmax(nd.sum(m, lab, range(1, n + 1))) + 1)
            a = gaussian_filter(m.astype(np.float32), 1.2)
            # Extend him downwards: the bottom of the close-up (armour, fur, cloak) mirrored, darkening.
            ext = 1000 - (py + rgb.shape[0])
            if ext > 0:
                src = rgb[-70:-10]
                rows = np.asarray(Image.fromarray(src.astype(np.uint8)).resize((src.shape[1], ext), Image.BICUBIC), np.float32)
                rows = rows * np.linspace(0.95, 0.6, ext)[:, None, None]
                rgb = np.concatenate([rgb, rows], 0)
                a[-12:] = a[-24:-12].max(0)  # mask closing trims the bottom rows
                a = np.concatenate([a, np.repeat(a[-1:], ext, 0)], 0)
        else:
            cut = remove(crop, session=session, post_process_mask=True)
            a = np.asarray(cut.getchannel("A"), np.float32) / 255
        h, w = a.shape
        y0, x0 = max(0, py), max(0, px)
        y1, x1 = min(H, py + h), min(W, px + w)
        sa = a[y0 - py:y1 - py, x0 - px:x1 - px, None]
        canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - sa) + rgb[y0 - py:y1 - py, x0 - px:x1 - px] * sa
        fig_mask[y0:y1, x0:x1] = np.maximum(fig_mask[y0:y1, x0:x1], sa[..., 0])
        print(name, "placed at", (x0, y0, x1, y1))
    Image.fromarray(canvas.astype(np.uint8)).save(out)
    Image.fromarray((fig_mask * 255).astype(np.uint8)).save(out.with_name(out.stem + "_mask.png"))
    print(out)


if __name__ == "__main__":
    main()
