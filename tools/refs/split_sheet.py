"""Split a turnaround sheet (figures on a plain grey background) into one crop per view.

usage: python split_sheet.py <sheet> <out_dir> <prefix> [--rows N] [--names a,b,c,d]

Background colour is sampled from the corners; figures are found as column runs of
non-background pixels within each row band. Writes <prefix>_<name>.png with the
background made transparent-ish via an alpha mask (also <prefix>_<name>_mask.png).
"""
import sys, argparse
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

ap = argparse.ArgumentParser()
ap.add_argument("sheet"); ap.add_argument("out"); ap.add_argument("prefix")
ap.add_argument("--rows", type=int, default=1)
ap.add_argument("--names", default="front,left,back,three_quarter")
ap.add_argument("--thresh", type=float, default=18.0)
ap.add_argument("--equal", type=int, default=0, help="split each row into N equal panels instead of finding gaps")
a = ap.parse_args()

im = np.asarray(Image.open(a.sheet).convert("RGB")).astype(np.float32)
H, W, _ = im.shape
corners = np.concatenate([im[:20, :20].reshape(-1, 3), im[:20, -20:].reshape(-1, 3)])
bg = np.median(corners, axis=0)
d = np.linalg.norm(im - bg, axis=2)
fg = d > a.thresh
fg = ndimage.binary_opening(fg, iterations=2)
fg = ndimage.binary_closing(fg, iterations=4)
fg = ndimage.binary_fill_holes(fg)
names = a.names.split(",")
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
# split rows at the emptiest horizontal line near each nominal boundary
rowfill = fg.sum(1)
cuts = [0]
for r in range(1, a.rows):
    c = r * H // a.rows
    lo, hi = c - H // 6, c + H // 6
    cuts.append(lo + int(np.argmin(rowfill[lo:hi])))
cuts.append(H)
k = 0
for r in range(a.rows):
    y0, y1 = cuts[r], cuts[r + 1]
    if r > 0:  # drop pieces of the row above that hang over the cut (feet, cloak hems)
        lab2, n2 = ndimage.label(fg[y0:y1])
        for i in set(lab2[0][lab2[0] > 0].tolist()):
            fg[y0:y1][lab2 == i] = False
    cols = fg[y0:y1].sum(0) > 3
    cols = ndimage.binary_closing(cols, iterations=25)
    lab, n = ndimage.label(cols)
    spans = [np.where(lab == i)[0] for i in range(1, n + 1)]
    spans = [s for s in spans if len(s) > W * 0.05]
    if a.equal:
        spans = []
        for i in range(a.equal):
            x0, x1 = i * W // a.equal, (i + 1) * W // a.equal
            sub = np.where(fg[y0:y1, x0:x1].any(0))[0]
            spans.append(np.arange(x0 + sub[0], x0 + sub[-1] + 1))
    for s in spans:
        x0, x1 = s[0], s[-1] + 1
        sub = fg[y0:y1, x0:x1]
        ys = np.where(sub.any(1))[0]
        yy0, yy1 = y0 + ys[0], y0 + ys[-1] + 1
        pad = 12
        X0, X1 = max(0, x0 - pad), min(W, x1 + pad)
        if a.equal:
            X0, X1 = max(X0, k % a.equal * W // a.equal), min(X1, (k % a.equal + 1) * W // a.equal)
        Y0, Y1 = max(y0, yy0 - pad), min(y1, yy1 + pad)
        name = names[k] if k < len(names) else f"view{k}"
        rgb = Image.open(a.sheet).convert("RGB").crop((X0, Y0, X1, Y1))
        m = Image.fromarray((fg[Y0:Y1, X0:X1] * 255).astype(np.uint8))
        rgb.save(out / f"{a.prefix}_{name}.png"); m.save(out / f"{a.prefix}_{name}_mask.png")
        print(f"{a.prefix}_{name}: box ({X0},{Y0})-({X1},{Y1}) size {X1-X0}x{Y1-Y0}")
        k += 1
print("bg", bg.round(1), "views", k)
