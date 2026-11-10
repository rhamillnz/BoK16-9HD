"""Replace a generated crossbow slung on a character's back with a clean one (layer_weights.py's output in, the same
kind of .blend out, before layer_export.py).

blender -b <in.blend> -P crossbow.py -- <out.blend> --seed "<box>[;<box>...]" --allow "<box>[;<box>...]"
    [--axis-r 0.06] [--length 0.7] [--span 0.56] [--scraps 400]

The generator draws a crossbow's thin parts (the bow, the string) as broken wire. The old one is selected by flooding
the shell from the --seed boxes (rest pose, metres; "x0,y0,z0,x1,y1,z1"; the first box is on the stock) through
vertices inside the --allow boxes; below the top of the pack only near the stock's line (--axis-r). It is cut, with
the loose scraps it leaves (pieces of under --scraps faces near it), and a clean crossbow is built along the same
line: the stock from the old stock's bottom end, --length long, the bow across its top, --span wide, and the string.
It is part of the shell, carried by the chest bone alone (it is rigid), and takes the old stock's colour.
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
out_blend = argv[0]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


def boxes(s):
    return [np.array([float(x) for x in b.split(",")]).reshape(2, 3) for b in s.split(";")]


AXR = float(opt("--axis-r", 0.06))
LENGTH = float(opt("--length", 0.7))
SPAN = float(opt("--span", 0.56))
SCRAPS = int(opt("--scraps", 400))
shell = bpy.data.objects["body"]
me = shell.data
R = np.array([v.co[:] for v in me.vertices])
n = len(R)


def inside(B):
    return np.any([((R > b[0]) & (R < b[1])).all(1) for b in B], 0)


seeds = boxes(opt("--seed", ""))
seed = inside(seeds)
P = R[inside(seeds[:1])]
c0 = P.mean(0)
ax = np.linalg.svd(P - c0)[2][0]
if ax[2] < 0:
    ax = -ax  # up the stock
dax = np.linalg.norm((R - c0) - np.outer((R - c0) @ ax, ax), axis=1)
allow = inside(boxes(opt("--allow", ""))) & ((dax < AXR) | (R[:, 2] > 1.6) | (R[:, 0] > 0.28) | (R[:, 0] < -0.28))
allow |= seed
nb = [[] for _ in range(n)]
for e in me.edges:
    i, j = e.vertices
    nb[i].append(j)
    nb[j].append(i)
sel = seed.copy()
st = list(np.nonzero(seed)[0])
while st:
    i = st.pop()
    for j in nb[i]:
        if not sel[j] and allow[j]:
            sel[j] = True
            st.append(j)
t_all = (R[sel & (dax < AXR)] - c0) @ ax
bottom = c0 + ax * t_all.min()
lo, hi = R[sel].min(0) - 0.03, R[sel].max(0) + 0.03

# the old stock's colour: the UV and material of the stock vertex nearest the middle of the stock
mid = c0 + ax * (t_all.min() + t_all.max()) / 2
k_mid = int(np.argmin(np.linalg.norm(R - mid, axis=1) + 9 * ~sel))
uv0, mat0 = None, 0
for p in me.polygons:
    if k_mid in p.vertices:
        li = p.loop_indices[list(p.vertices).index(k_mid)]
        uv0, mat0 = me.uv_layers[0].data[li].uv[:], p.material_index
        break

bm = bmesh.new()
bm.from_mesh(me)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(sel)[0]], context="VERTS")
# scraps: loose pieces left near it (the string, bits of the bow)
bm.faces.ensure_lookup_table()
seen, scrap = set(), []
for f in bm.faces:
    if f.index in seen:
        continue
    comp, stack = [], [f]
    seen.add(f.index)
    while stack:
        g = stack.pop()
        comp.append(g)
        for e in g.edges:
            for h in e.link_faces:
                if h.index not in seen:
                    seen.add(h.index)
                    stack.append(h)
    co = np.array([v.co[:] for g in comp for v in g.verts])
    if len(comp) < SCRAPS and ((co > lo) & (co < hi)).all(1).mean() > 0.9:
        scrap += comp
bmesh.ops.delete(bm, geom=scrap, context="FACES_ONLY")
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
print(f"crossbow: {int(sel.sum())} vertices of the old one cut, and {len(scrap)} faces of scraps")

# ---- the new one, in the stock's frame: u up the stock, w across the back (the bow's line), v out from the back
u = ax / np.linalg.norm(ax)
v = np.array([0.0, 1.0, 0.0])
v -= (v @ u) * u
v /= np.linalg.norm(v)
w = np.cross(u, v)
depth = float(np.percentile((R[sel] - c0) @ v, 50))
base = bottom + v * (depth - (bottom - c0) @ v)
new_faces = []


def box(c, a, b, cdir, half):
    """A box at c with half sizes half[0] along a, half[1] along b, half[2] along cdir."""
    vs = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                vs.append(bm.verts.new(Vector(c + sx * half[0] * a + sy * half[1] * b + sz * half[2] * cdir)))
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    for f in q:
        new_faces.append(bm.faces.new([vs[i] for i in f]))


def beam(p0, p1, side, thick):
    d = p1 - p0
    L = np.linalg.norm(d)
    a = d / L
    b = np.cross(a, v)
    b /= np.linalg.norm(b)
    box((p0 + p1) / 2, a, b, np.cross(a, b), (L / 2, side, thick))


top = base + u * LENGTH
# the stock: a butt, the body and a narrower fore-end
beam(base, base + u * 0.22, 0.026, 0.03)
beam(base + u * 0.22, top - u * 0.04, 0.02, 0.022)
# the bow: two limbs swept forward to the tips, across the stock just under its end
bc = top - u * 0.06
tips = []
for sgn in (-1, 1):
    pts = [bc + w * sgn * SPAN / 2 * s + u * 0.07 * s ** 2 for s in np.linspace(0, 1, 5)]
    for p0, p1 in zip(pts, pts[1:]):
        beam(p0, p1, 0.013, 0.016)
    tips.append(pts[-1])
# the string, drawn back to the nut, and the stirrup at the front
nut = top - u * 0.32
beam(tips[0] - v * 0.002, nut, 0.003, 0.003)
beam(nut, tips[1] - v * 0.002, 0.003, 0.003)
beam(top - u * 0.02 - w * 0.05, top + u * 0.06, 0.007, 0.007)
beam(top + u * 0.06, top - u * 0.02 + w * 0.05, 0.007, 0.007)

uvl = bm.loops.layers.uv.active
dl = bm.verts.layers.deform.verify()
gi = shell.vertex_groups["spine_03"].index
for f in new_faces:
    f.material_index = mat0
    for lp in f.loops:
        if uv0 is not None:
            lp[uvl].uv = uv0
for f in new_faces:
    for vv in f.verts:
        vv[dl].clear()
        vv[dl][gi] = 1.0
bm.normal_update()
bm.to_mesh(me)
bm.free()
me.update()
print(f"crossbow: a new one {LENGTH:.2f} m long, bow {SPAN:.2f} m, from {np.round(base, 3)} up {np.round(u, 3)}")
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
