# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "pillow"]
# ///
"""Paint a reference picture with simulated media. The code plans every stroke from the reference and renders it
through brush.py's bristle brush (or, for watercolour, a wash simulation); nothing is filtered from the pixels.

  uv run tools/paint/auto_paint.py <reference.png> <out.png> --style oil|gouache|watercolor|impressionist
      [--mask figures_mask.png] [--seed 1] [--steps dir]
"""

import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, sobel, map_coordinates, binary_dilation

sys.path.insert(0, str(Path(__file__).parent))
from brush import Canvas  # noqa: E402


def load(p):
    return np.asarray(Image.open(p).convert("RGB"), np.float32) / 255


def lum(rgb):
    return rgb @ np.array([0.299, 0.587, 0.114], np.float32)


def blur3(rgb, s):
    return np.stack([gaussian_filter(rgb[..., k], s) for k in range(3)], -1) if s > 0 else rgb


def orientation(rgb, s):
    """Stroke direction field: along the contours (perpendicular to the smoothed gradient), as unit (dx, dy)."""
    L = gaussian_filter(lum(rgb), max(1.0, s * 0.5))
    gx, gy = sobel(L, 1), sobel(L, 0)
    jxx, jxy, jyy = (gaussian_filter(v, max(2.0, s)) for v in (gx * gx, gx * gy, gy * gy))
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy) + math.pi / 2
    strength = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    return np.cos(theta), np.sin(theta), strength


def sample(arr, x, y):
    h, w = arr.shape[:2]
    return arr[int(min(h - 1, max(0, y))), int(min(w - 1, max(0, x)))]


def trace(ref_b, canvas, dx, dy, x, y, r, maxlen, minlen=2, curve=1.0):
    """Hertzmann's curved stroke: follow the contour direction while the colour still fits better than the canvas."""
    c = sample(ref_b, x, y)
    pts = [(x, y)]
    px, py = 0.0, 0.0
    h, w = ref_b.shape[:2]
    for i in range(maxlen):
        if i >= minlen:
            here = sample(ref_b, x, y)
            if np.abs(here - sample(canvas, x, y)).sum() < np.abs(here - c).sum():
                break
        vx, vy = sample(dx, x, y), sample(dy, x, y)
        if px * vx + py * vy < 0:
            vx, vy = -vx, -vy
        if i > 0:
            vx, vy = curve * vx + (1 - curve) * px, curve * vy + (1 - curve) * py
            n = math.hypot(vx, vy) + 1e-6
            vx, vy = vx / n, vy / n
        x, y = x + r * vx, y + r * vy
        if not (0 <= x < w and 0 <= y < h):
            break
        pts.append((x, y))
        px, py = vx, vy
    return c, pts


def hexc(c):
    return np.clip(c, 0, 1).astype(np.float32)


def layered(ref, cv: Canvas, rng, radii, thresh, maxlen, brush, load, mask=None, detail_boost=0.0, jitter=0.0,
            wob=None, steps=None, tag=""):
    for li, r in enumerate(radii):
        t0 = time.time()
        ref_b = blur3(ref, r * 0.5)
        dx, dy, _ = orientation(ref, r)
        err = np.abs(cv.rgb - ref_b).sum(-1)
        if mask is not None and detail_boost:
            err = err * (1 + detail_boost * mask)
        grid = max(1, int(r))
        cells = []
        h, w = err.shape
        for gy in range(0, h, grid):
            for gx in range(0, w, grid):
                e = err[gy:gy + grid, gx:gx + grid]
                if e.mean() > thresh:
                    iy, ix = np.unravel_index(np.argmax(e), e.shape)
                    cells.append((gx + ix, gy + iy))
        rng.shuffle(cells)
        for (x, y) in cells:
            c, pts = trace(ref_b, cv.rgb, dx, dy, float(x), float(y), r, maxlen)
            if jitter:
                c = c + rng.normal(0, jitter, 3)
            if len(pts) == 1:
                pts.append((pts[0][0] + 0.6 * r * sample(dx, x, y), pts[0][1] + 0.6 * r * sample(dy, x, y)))
            cv.stroke(hexc(c), 2 * r, pts, load=load, b=brush, wob=(min(4.0, 0.08 * r) if wob is None else wob),
                      seed=int(rng.integers(1 << 30)))
        cv.dry()
        print(f"{tag} layer r={r}: {len(cells)} strokes, {time.time() - t0:.0f}s", flush=True)
        if steps:
            cv.image().save(Path(steps) / f"{tag}_{li:02d}_r{r}.png")
        yield len(cells)


# ---------------------------------------------------------------- styles

def oil(ref, mask, rng, steps):
    cv = Canvas(ref.shape[1], ref.shape[0], int(rng.integers(1 << 30)))
    cv.ground(np.array([0.33, 0.24, 0.2], np.float32))   # warm umber ground, as old masters did
    n = sum(layered(ref, cv, rng, [32, 16, 8, 4, 2], thresh=0.10, maxlen=14, brush="round", load=1.0, mask=mask,
                    detail_boost=1.5, steps=steps, tag="oil"))
    return cv, n


def impressionist(ref, mask, rng, steps):
    cv = Canvas(ref.shape[1], ref.shape[0], int(rng.integers(1 << 30)))
    cv.ground(np.array([0.85, 0.82, 0.74], np.float32))
    # Punch the colour up first: impressionists painted brighter, more saturated light.
    L = lum(ref)[..., None]
    vivid = np.clip(L + (ref - L) * 1.5, 0, 1)
    vivid = np.clip(vivid * 1.06 + 0.02, 0, 1)
    n = sum(layered(vivid, cv, rng, [20, 10, 6, 4, 3], thresh=0.06, maxlen=3, brush="round", load=0.9, mask=mask,
                    detail_boost=1.0, jitter=0.07, wob=0.6, steps=steps, tag="imp"))
    return cv, n


def gouache(ref, mask, rng, steps):
    """Arcane-ish: flat value planes painted with flat brushes, crisp darks, warm key / teal rim accents."""
    h, w = ref.shape[:2]
    # Simplify into planes: smooth, then quantise each pixel's value to a few bands while keeping its colour.
    sm = ref.copy()
    for s in (2, 3, 2):
        sm = blur3(sm, s) * 0.5 + sm * 0.5
    if mask is not None:
        # The background is a soft gradient: keep it smooth so the value bands do not turn its noise into blots.
        mb = gaussian_filter(mask, 3)[..., None]
        sm = sm * mb + blur3(ref, 14) * (1 - mb)
    L = lum(sm)
    bands = np.clip(np.floor(L * 6) / 6 + 1 / 12, 0, 1)
    flat = np.clip(sm * (bands / np.maximum(L, 1e-3))[..., None], 0, 1)
    # Stylised light: warm on left-facing planes, cool teal in the shadows.
    gx = sobel(gaussian_filter(L, 4), 1)
    warm = np.clip(-gx * 6, 0, 1)[..., None] * np.array([0.12, 0.05, -0.04])
    cool = np.clip(0.45 - L, 0, 1)[..., None] * np.array([-0.06, 0.04, 0.10])
    flat = np.clip(flat + warm + cool, 0, 1)
    if mask is not None:
        flat = flat * mb + blur3(ref, 14) * (1 - mb)  # no value bands in the soft background
    cv = Canvas(w, h, int(rng.integers(1 << 30)))
    cv.ground(np.array([0.16, 0.2, 0.24], np.float32))
    n = sum(layered(flat, cv, rng, [28, 14, 7, 4, 2], thresh=0.09, maxlen=10, brush="flat", load=1.0, mask=mask,
                    detail_boost=1.5, wob=0.5, steps=steps, tag="gou"))
    # Crisp dark accents along the strongest edges of the original (eyes, lids, jaw lines, straps).
    Ls = gaussian_filter(lum(ref), 1.0)
    mag = np.hypot(sobel(Ls, 1), sobel(Ls, 0))
    dx, dy, _ = orientation(ref, 2)
    thr = np.percentile(mag, 97)
    ys, xs = np.nonzero(mag > thr)
    inside = (mask > 0.5) if mask is not None else np.ones_like(mag, bool)
    ys, xs = np.nonzero((mag > thr) & inside)
    pick = rng.choice(len(xs), size=min(1600, len(xs)), replace=False)
    for i in pick:
        x, y = float(xs[i]), float(ys[i])
        if lum(sample(ref, x, y)[None])[0] > 0.4:
            continue  # accents are the darks
        c = sample(ref, x, y) * 0.6
        ux, uy = sample(dx, x, y), sample(dy, x, y)
        cv.stroke(hexc(c), 1.8, [(x - 6 * ux, y - 6 * uy), (x, y), (x + 6 * ux, y + 6 * uy)], load=1, o=0.75,
                  wob=0.3, seed=int(rng.integers(1 << 30)))
    n += len(pick)
    # Rim lights: teal on the right-hand silhouette edges of the figures, warm on the left.
    if mask is not None:
        m = gaussian_filter(mask, 1.5)
        ex, ey = sobel(m, 1), sobel(m, 0)
        for sign, col in ((-1, np.array([0.5, 0.92, 0.92])),):
            edge = (ex * sign) > 0.25
            ys, xs = np.nonzero(edge)
            pick = rng.choice(len(xs), size=min(1400, len(xs)), replace=False)
            for i in pick:
                gx_, gy_ = ex[ys[i], xs[i]], ey[ys[i], xs[i]]
                gn = math.hypot(gx_, gy_) + 1e-6
                tx, ty = -gy_ / gn, gx_ / gn          # along the silhouette
                nx, ny = gx_ / gn, gy_ / gn           # into the figure
                x, y = float(xs[i]) + 3 * nx, float(ys[i]) + 3 * ny
                cv.stroke(hexc(col), 2.5, [(x - 9 * tx, y - 9 * ty), (x, y), (x + 9 * tx, y + 9 * ty)], load=0.8,
                          o=0.35, wob=0.3, seed=int(rng.integers(1 << 30)))
            n += len(pick)
    return cv, n


def watercolor(ref, mask, rng, steps):
    """Transparent washes on white paper (light to dark, pigment pooling at the edges, granulation), then ink."""
    h, w = ref.shape[:2]
    paper = np.ones((h, w, 3), np.float32) * np.array([0.97, 0.95, 0.9], np.float32)
    tooth = gaussian_filter(rng.random((h, w)).astype(np.float32), 1.0)
    tooth = (tooth - tooth.min()) / np.ptp(tooth)
    fibres = gaussian_filter(rng.random((h, w)).astype(np.float32), (0.8, 6))
    fibres = (fibres - fibres.min()) / np.ptp(fibres)
    sm = blur3(ref, 2.5)
    # Lighten the reference towards paper: watercolour keeps its lights by leaving paper bare.
    target = np.clip(sm * 1.02 + 0.01, 0, 1)
    # Pigment needed (subtractive): absorbance per channel, so glazes multiply.
    need = -np.log(np.clip(target / paper, 0.03, 1))
    canvas = paper.copy()
    n = 0
    # Washes from broad and light to small and dark: each layer lays down part of the remaining absorbance in
    # puddles shaped by where the remaining need is high.
    for li, (s, frac) in enumerate(((24, 0.4), (12, 0.4), (6, 0.4), (3, 0.45), (1.5, 0.6), (1.0, 0.7))):
        cur = -np.log(np.clip(canvas / paper, 0.03, 1))
        rem = np.clip(need - cur, 0, None)
        rem_b = blur3(rem, s)
        amount = rem_b.mean(-1)
        thr = 0.03 + 0.01 * li  # absolute: light passages (skin) get their washes too
        wet = gaussian_filter((amount > thr).astype(np.float32), s * 0.3)
        # Bleed: a wobbly wet edge.
        gxn = gaussian_filter(rng.normal(0, 1, (h, w)), s)
        gyn = gaussian_filter(rng.normal(0, 1, (h, w)), s)
        jx, jy = gxn / gxn.std() * s * 0.4, gyn / gyn.std() * s * 0.4
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        wet = map_coordinates(wet, [yy + jy, xx + jx], order=1, mode="nearest")
        puddle = np.clip((wet - 0.35) * 3, 0, 1)
        # Edge darkening: pigment migrates to the drying edge of the puddle.
        edge = np.clip(puddle - gaussian_filter(puddle, max(1.5, s * 0.25)), 0, 1) * 2.2
        gran = 0.75 + 0.5 * tooth[..., None] * (0.6 + 0.4 * fibres[..., None])
        dose = rem_b * frac * puddle[..., None] * (1 + edge[..., None]) * gran
        canvas = canvas * np.exp(-dose)
        n += 1
        if steps:
            Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8)).save(Path(steps) / f"wc_{li:02d}.png")
        print(f"wc wash {li}: sigma {s}", flush=True)
    # Ink: a fine pen along the main contours, drawn as many short strokes with a slightly shaky hand.
    cv = Canvas(w, h, int(rng.integers(1 << 30)))
    cv.rgb = canvas.astype(np.float32)
    cv.grain = tooth
    Ls = gaussian_filter(lum(ref), 1.4)
    mag = np.hypot(sobel(Ls, 1), sobel(Ls, 0))
    if mask is not None:
        mag = mag * (0.35 + 0.65 * binary_dilation(mask > 0.5, iterations=3))
    dx, dy, _ = orientation(ref, 2)
    thr = np.percentile(mag, 96.5)
    ys, xs = np.nonzero(mag > thr)
    pick = rng.choice(len(xs), size=min(9000, len(xs)), replace=False)
    ink = np.array([0.16, 0.12, 0.14], np.float32)
    for i in pick:
        x, y = float(xs[i]), float(ys[i])
        ux, uy = sample(dx, x, y), sample(dy, x, y)
        L0 = 2.5 + 3 * rng.random()
        cv.stroke(ink, 0.9 + 0.5 * rng.random(), [(x - L0 * ux, y - L0 * uy), (x + L0 * ux, y + L0 * uy)],
                  load=0.8, o=0.5, wob=0.25, seed=int(rng.integers(1 << 30)))
    n += len(pick)
    cv.height *= 0  # no impasto in watercolour
    return cv, n


STYLES = {"oil": oil, "impressionist": impressionist, "gouache": gouache, "watercolor": watercolor}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ref")
    ap.add_argument("out")
    ap.add_argument("--style", required=True, choices=STYLES)
    ap.add_argument("--mask")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps")
    a = ap.parse_args()
    ref = load(a.ref)
    mask = np.asarray(Image.open(a.mask).convert("L"), np.float32) / 255 if a.mask else None
    if a.steps:
        Path(a.steps).mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    t0 = time.time()
    cv, n = STYLES[a.style](ref, mask, rng, a.steps)
    cv.image().save(a.out)
    print(f"{a.style}: {n} strokes in {time.time() - t0:.0f}s -> {a.out}")


if __name__ == "__main__":
    main()
