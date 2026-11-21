# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "pillow"]
# ///
"""A small simulated paint engine: bristle brushes, wet paint and canvas texture. Pictures are painted by stroke lists,
one stroke per line; the code only simulates the physics, every stroke is placed by hand.

Stroke file lines (blank lines and lines starting with ';' are ignored):
  #rrggbb width x,y x,y ... [key=value ...]
keys: o=opacity (0-1, default 1), load=paint load (default 1; low = dry brush that skips over the canvas grain),
      b=brush: round (default, tapers at both ends), flat (square ends), fan (sparse spread bristles),
        soft (wide soft-edged glaze), blend (a clean brush that softens the paint under it; the colour is ignored),
      wob=hand wobble in px (default 0.08*width, capped at 7), seed=n
  dry          on its own line: let the wet paint dry (no more picking up / smearing of what is underneath)
  ground #hex  on its own line: tone the whole canvas

  uv run tools/paint/brush.py <out.png> <strokes file> [<strokes file> ...] [--size 1500x1000] [--seed 1]
      [--steps out_dir]  also writes the canvas after each file
"""

import argparse
import math
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates


def hexrgb(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)], np.float32)


class Canvas:
    def __init__(self, w: int, h: int, seed: int = 1):
        self.w, self.h = w, h
        self.rng = np.random.default_rng(seed)
        self.rgb = np.ones((h, w, 3), np.float32) * np.array([0.92, 0.9, 0.85], np.float32)
        self.wet = np.zeros((h, w), np.float32)
        self.height = np.zeros((h, w), np.float32)  # impasto
        # Canvas grain: a fine linen weave plus irregular tooth, 0 (valley) .. 1 (peak).
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        weave = 0.5 + 0.25 * np.sin(xx * 1.9) * np.sin(yy * 0.35 + np.sin(xx * 0.05)) \
            + 0.25 * np.sin(yy * 1.9) * np.sin(xx * 0.35 + np.sin(yy * 0.05))
        tooth = gaussian_filter(self.rng.random((h, w)).astype(np.float32), 1.2)
        tooth = (tooth - tooth.min()) / (np.ptp(tooth) + 1e-6)
        self.grain = np.clip(0.55 * weave + 0.45 * tooth, 0, 1)

    def ground(self, color: np.ndarray) -> None:
        self.rgb[:] = color
        self.wet[:] = 0

    def dry(self) -> None:
        self.wet *= 0.0

    def stroke(self, color, width, pts, o=1.0, load=1.0, b="round", wob=None, seed=None):
        rng = np.random.default_rng(seed if seed is not None else self.rng.integers(1 << 31))
        pts = np.asarray(pts, np.float32)
        if wob is None:
            wob = min(7.0, 0.08 * width)
        path = _spline(pts)
        if len(path) < 2:
            path = np.vstack([path, path + 0.5])
        # Hand wobble: a smooth random offset along the normal.
        seg = np.diff(path, axis=0)
        L = np.concatenate([[0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])
        total = max(L[-1], 1.0)
        n = len(path)
        tang = np.gradient(path, axis=0)
        tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-6
        norm = np.stack([-tang[:, 1], tang[:, 0]], 1)
        if wob > 0 and n > 3:
            from scipy.ndimage import gaussian_filter1d
            full = gaussian_filter1d(rng.normal(0, 1, n + 400), 60, mode="wrap")
            drift = full[200:200 + n] * wob / (full.std() + 1e-6)
            path = path + norm * drift[:, None]
        t = L / total

        # Pressure: how wide the bristles spread along the stroke.
        if b == "flat":
            press = np.clip(np.minimum(t * total / max(2.0, width * 0.15), 1), 0.75, 1)
        else:
            # Rounded ends: the bristle spread follows a circle over the first and last half-width.
            s = np.clip(np.minimum(L, total - L) / max(1.0, width * 0.5), 0, 1)
            press = np.sqrt(np.clip(1 - (1 - s) ** 2, 0.02, 1))

        if b == "fan":
            nb = int(np.clip(width * 0.5, 5, 80))
            off = rng.random(nb) - 0.5
            brad = max(0.6, width / 90)
        else:
            nb = int(np.clip(width * 2.5, 8, 300))
            off = (np.arange(nb) + rng.random(nb)) / nb - 0.5          # evenly spread, jittered
            if b == "round":
                off = np.sign(off) * np.abs(off * 2) ** 1.15 / 2           # a little denser in the middle
            brad = max(0.7, width / nb * 2.2)
        bload = load * rng.uniform(0.75, 1.25, nb)                    # paint each bristle carries
        bdecay = rng.uniform(0.5, 1.5, nb) * (400 + 900 * load)       # px until it runs dry
        bval = rng.normal(0, 0.022, nb)                               # value streaks

        # Bristle sample points along the path (every ~0.8 px).
        step = max(1, int(round(n / max(2, total / 0.8))))
        idx = np.arange(0, n, step)
        P, N, T, PR, LL = path[idx], norm[idx], t[idx], press[idx], L[idx]
        # Each bristle drifts a little across the stroke, slowly.
        from scipy.ndimage import gaussian_filter1d
        jit = gaussian_filter1d(rng.normal(0, 1, (len(idx) + 40, nb)), 12, axis=0)[20:20 + len(idx)]
        jit *= width * 0.012 / (jit.std() + 1e-6)
        bx = P[:, 0:1] + N[:, 0:1] * (off[None] * width * PR[:, None] + jit)
        by = P[:, 1:2] + N[:, 1:2] * (off[None] * width * PR[:, None] + jit)
        amt = bload[None] * np.exp(-LL[:, None] / bdecay[None])        # paint left at each sample

        m = 4 * brad + 3 + (width * 0.8 if b == "soft" else 0)
        x0 = int(max(0, math.floor(bx.min() - m)))
        y0 = int(max(0, math.floor(by.min() - m)))
        x1 = int(min(self.w, math.ceil(bx.max() + m)))
        y1 = int(min(self.h, math.ceil(by.max() + m)))
        if x1 <= x0 or y1 <= y0:
            return
        hh, ww = y1 - y0, x1 - x0
        ix = np.clip(np.round(bx - x0).astype(int), 0, ww - 1).ravel()
        iy = np.clip(np.round(by - y0).astype(int), 0, hh - 1).ravel()
        a = amt.ravel()
        v = np.broadcast_to(bval[None], amt.shape).ravel()
        cov = np.zeros((hh, ww), np.float32)
        val = np.zeros((hh, ww), np.float32)
        np.add.at(cov, (iy, ix), a)
        np.add.at(val, (iy, ix), a * v)
        sig = brad * 0.6 + (width * 0.22 if b == "soft" else 0)
        cov = gaussian_filter(cov, sig)
        val = gaussian_filter(val, sig)
        if b == "soft":
            cov = cov / (cov.max() + 1e-6) * 1.2
        vmean = val / (cov + 1e-6)
        alpha = 1 - np.exp(-cov * 3.0 / max(1.0, brad * 0.8))

        g = self.grain[y0:y1, x0:x1]
        # Dry brush: thin paint only catches the peaks of the canvas grain.
        thin = np.clip(1.15 - alpha * 1.3, 0, 1) * np.clip(1.3 - load, 0.3, 1)
        alpha = alpha * (1 - thin * (1 - g) * 0.85)
        dryness = float(np.clip(1 - load, 0, 1))
        if dryness > 0:
            alpha = alpha * np.clip(1 - dryness * 1.8 * (1 - g) ** 0.7, 0, 1)
        alpha = np.clip(alpha * o, 0, 1)

        under = self.rgb[y0:y1, x0:x1]
        wet = self.wet[y0:y1, x0:x1]
        if b == "blend":
            # A clean, dry brush dragged through the paint: softens edges along the stroke, adds no colour.
            sm = np.stack([gaussian_filter(under[..., k], max(1.0, width * 0.45)) for k in range(3)], -1)
            a = (alpha * (0.6 + 0.4 * np.maximum(wet, 0.4)))[..., None]
            self.rgb[y0:y1, x0:x1] = under * (1 - a) + sm * a
            return
        # Wet-in-wet: the brush drags some of the wet paint underneath into its colour.
        mix = (wet * 0.45 * np.clip(LL.max() / 300, 0.2, 1))[..., None]
        col = color[None, None] * (1 - mix) + under * mix
        col = np.clip(col * (1 + vmean[..., None]), 0, 1)
        self.rgb[y0:y1, x0:x1] = under * (1 - alpha[..., None]) + col * alpha[..., None]
        self.wet[y0:y1, x0:x1] = np.clip(wet + alpha * 0.8, 0, 1)
        # Impasto: new paint partly covers the old ridges and leaves its own bristle ridges.
        ridge = alpha * (0.3 + 0.7 * load) * (0.5 + 0.5 * np.clip(cov, 0, 1)) * (1 + 3 * vmean)
        hgt = self.height[y0:y1, x0:x1]
        self.height[y0:y1, x0:x1] = hgt * (1 - alpha * 0.6) + ridge

    def image(self) -> Image.Image:
        """The canvas lit from the upper left so the weave and the impasto show."""
        h = gaussian_filter(np.minimum(self.height, 3.0), 1.0) * 0.12 + self.grain * 0.18
        gy, gx = np.gradient(h)
        shade = np.clip(1 + (-gx - gy) * 1.2, 0.9, 1.1)
        out = np.clip(self.rgb * shade[..., None], 0, 1)
        return Image.fromarray((out * 255).astype(np.uint8))


def _spline(pts: np.ndarray) -> np.ndarray:
    """Catmull-Rom through the waypoints, about one sample per pixel."""
    if len(pts) == 1:
        return pts
    p = np.vstack([pts[0] * 2 - pts[1], pts, pts[-1] * 2 - pts[-2]])
    out = []
    for i in range(1, len(p) - 2):
        a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
        m = max(2, int(np.hypot(*(c - b))))
        s = np.linspace(0, 1, m, endpoint=False)[:, None]
        out.append(0.5 * ((2 * b) + (-a + c) * s + (2 * a - 5 * b + 4 * c - d) * s ** 2 + (-a + 3 * b - 3 * c + d) * s ** 3))
    out.append(pts[-1:])
    return np.vstack(out)


LINE = re.compile(r"^(#[0-9a-fA-F]{6})\s+([\d.]+)\s+(.*)$")


def paint_file(c: Canvas, path: Path) -> int:
    count = 0
    for raw in path.read_text().splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line == "dry":
            c.dry()
            continue
        if line.startswith("ground"):
            c.ground(hexrgb(line.split()[1]))
            continue
        m = LINE.match(line)
        if not m:
            raise SystemExit(f"{path}: bad line: {raw}")
        pts, kw = [], {}
        for tok in m.group(3).split():
            if "=" in tok:
                k, v = tok.split("=")
                kw[k] = v if k == "b" else float(v)
            else:
                x, y = tok.split(",")
                pts.append((float(x), float(y)))
        if "seed" in kw:
            kw["seed"] = int(kw["seed"])
        c.stroke(hexrgb(m.group(1)), float(m.group(2)), pts, **kw)
        count += 1
    return count


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--size", default="1500x1000")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--steps")
    a = ap.parse_args()
    w, h = (int(v) for v in a.size.split("x"))
    c = Canvas(w, h, a.seed)
    total = 0
    for i, f in enumerate(a.files):
        total += paint_file(c, Path(f))
        c.dry()
        if a.steps:
            Path(a.steps).mkdir(parents=True, exist_ok=True)
            c.image().save(Path(a.steps) / f"{i:02d}_{Path(f).stem}.png")
    c.image().save(a.out)
    print(f"{total} strokes -> {a.out}")


if __name__ == "__main__":
    main()
