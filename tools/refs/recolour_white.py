"""Recolour the pale, washed-out parts the paint model leaves on gear it could not see (Gorath's crossbow).

python recolour_white.py <in.glb> <out.glb> [--top 0.3] [--color 0.30,0.25,0.21] [--sat 0.2] [--val 0.45]

Faces in the top --top fraction of the height whose texture is pale (saturation < --sat, value > --val) are
repainted --color (sRGB 0..1), keeping the painted light and shade as a brightness ratio. Run in Hunyuan3D-2's venv.
"""
import sys
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFilter


def opt(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


src, out = sys.argv[1:3]
top = float(opt("--top", 0.3))
color = np.array([float(c) for c in opt("--color", "0.30,0.25,0.21").split(",")])
smax, vmin = float(opt("--sat", 0.2)), float(opt("--val", 0.45))

m = trimesh.load(src, force="mesh")
tex = np.asarray(m.visual.material.baseColorTexture.convert("RGB")).astype(np.float64) / 255
H, W = tex.shape[:2]
uv = m.visual.uv
y = m.vertices[:, 1]  # glTF is y-up
cut = y.max() - top * (y.max() - y.min())


def sample(u, v):
    px = np.clip((u * (W - 1)).round().astype(int), 0, W - 1)
    py = np.clip(((1 - v) * (H - 1)).round().astype(int), 0, H - 1)
    return tex[py, px]


fu = uv[m.faces]  # (F, 3, 2)
c = sample(fu[:, :, 0].mean(1), fu[:, :, 1].mean(1))
mx, mn = c.max(1), c.min(1)
pale = (mx > vmin) & ((mx - mn) / np.maximum(mx, 1e-3) < smax)
high = y[m.faces].mean(1) > cut
sel = np.nonzero(pale & high)[0]
print(f"{len(sel)} of {len(m.faces)} faces recoloured")

mask = Image.new("L", (W, H), 0)
d = ImageDraw.Draw(mask)
for f in sel:
    d.polygon([(u * (W - 1), (1 - v) * (H - 1)) for u, v in fu[f]], fill=255)
mask = np.asarray(mask.filter(ImageFilter.MaxFilter(5))) > 127
lum = tex.mean(2)
ratio = np.clip(lum / max(lum[mask].mean(), 1e-3), 0.4, 1.6)
new = tex.copy()
new[mask] = np.clip(color[None, :] * ratio[mask][:, None], 0, 1)
m.visual.material.baseColorTexture = Image.fromarray((new * 255).astype(np.uint8))
m.export(out)
print("DONE", out)
