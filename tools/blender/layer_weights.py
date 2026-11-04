"""Give a sheet character's shell new skin weights from the body under it (layer_body.py), by weight inpainting.

blender -b <in.blend> -P layer_weights.py -- <out.blend> [--sheet sheet.npz | --arms 69,66] [--dist 0.04] [--angle 35] [--cut-hands 0.01] [--far 0.05]

Robust skin weight transfer (Abdrashitov et al., "Robust Skin Weights Transfer via Weight Inpainting", SIGGRAPH Asia
2023): copying weights from the nearest body surface goes wrong wherever the shell is not skin-tight (a hand drags the
thigh it rests on, a sleeve rides on the chest). So the weights are copied only where the match is good: the shell
vertex is within --dist of the body and their surfaces face the same way (within --angle degrees). Every other
vertex gets the smoothest weights that agree with those: the graph Laplacian of the shell, solved with the matched
vertices held fixed, one bone at a time.

The copy is made in the sheet's own pose (upper arms --arms degrees below the horizontal, left and right), where the
shell has the shape it was generated in and the body's arms lie inside its sleeves. The shell is then moved back into
the rig's rest pose through its new weights, so the rig and clips are unchanged.

--cut-hands cuts the shell's hands off --cut-hands metres past the wrists: the body's hands (with real fingers on
the finger bones) take their place, and the sleeve runs on over the body's wrist.
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:]
out_blend = argv[0]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


ARMS = opt("--arms", None)  # match in the sheet's pose (L,R degrees) instead of the rest pose
DIST = float(opt("--dist", 0.04))
ANGLE = math.radians(float(opt("--angle", 35)))
CUT = opt("--cut-hands", None)
FAR = float(opt("--far", 0.05))

rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
shell = bpy.data.objects["body"]
under = bpy.data.objects["under"]
for t in rig.animation_data.nla_tracks:
    t.mute = True
rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
for o in (shell, under):
    for m in o.modifiers:
        if m.type == "ARMATURE":
            m.object = rig


def weights(o):
    names = [g.name for g in o.vertex_groups]
    W = np.zeros((len(o.data.vertices), len(names)))
    for v in o.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    return names, W


def posed(o):
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    c = np.empty(len(m.vertices) * 3)
    m.vertices.foreach_get("co", c)
    e.to_mesh_clear()
    return c.reshape(-1, 3) @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3]


bpy.context.view_layer.update()
S_T, B_T = posed(shell), posed(under)  # the rest (T) pose

# ---- the sheet's pose: upper arms lowered about the forward axis
for side, a in zip("lr", [math.radians(float(x)) for x in ARMS.split(",")] if ARMS else ()):
    sx = 1 if side == "l" else -1
    pb = rig.pose.bones[f"upperarm_{side}"]
    rest = pb.bone.matrix_local
    R = Matrix.Rotation(sx * a, 4, "Y")
    pb.matrix_basis = rest.inverted() @ Matrix.Translation(rest.to_translation()) @ R \
        @ Matrix.Translation(-rest.to_translation()) @ rest
SHEET = opt("--sheet", None)
if SHEET:
    # sheet_pose.py's fit: the sheet's own shape and the rig pose that gives it
    sp = np.load(SHEET)
    for nm, M in zip(sp["names"], sp["mats"]):
        pb = rig.pose.bones[str(nm)]
        pb.matrix = Matrix(M.tolist()) @ pb.bone.matrix_local
        bpy.context.view_layer.update()
bpy.context.view_layer.update()
S = sp["sheet"] if SHEET else posed(shell)
Bp = posed(under)
bone_mats = {pb.name: np.array(pb.matrix) @ np.linalg.inv(np.array(pb.bone.matrix_local)) for pb in rig.pose.bones}

snames, Ws = weights(shell)
unames, Wu = weights(under)
names = list(dict.fromkeys(unames + snames))
n = len(S)
Wu_full = np.zeros((len(Bp), len(names)))
Wu_full[:, [names.index(x) for x in unames]] = Wu

# ---- 1. copy where the match is good
upolys = [p.vertices[:] for p in under.data.polygons]
tris = []
for p in upolys:
    for k in range(1, len(p) - 1):
        tris.append((p[0], p[k], p[k + 1]))
tris = np.array(tris)
bvh = BVHTree.FromPolygons([Vector(c) for c in Bp], tris.tolist())
sm = shell.data
spolys = [p.vertices[:] for p in sm.polygons]


def vnormals(P, polys):
    nrm = np.zeros_like(P)
    for f in polys:
        fn = np.cross(P[f[1]] - P[f[0]], P[f[2]] - P[f[0]])
        nrm[list(f)] += fn
    return nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)


sn = vnormals(S, spolys)
W = np.zeros((n, len(names)))
dist = np.full(n, np.inf)
good = np.zeros(n, bool)
for i in range(n):
    loc, nrm, ti, d = bvh.find_nearest(Vector(S[i]))
    if loc is None:
        continue
    a, b, c = (Bp[j] for j in tris[ti])
    # barycentric weights of the nearest point on its triangle
    v0, v1, v2 = b - a, c - a, np.array(loc[:]) - a
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-14:
        bw = np.array([1.0, 0, 0])
    else:
        y = (d11 * d20 - d01 * d21) / den
        z = (d00 * d21 - d01 * d20) / den
        bw = np.clip([1 - y - z, y, z], 0, 1)
        bw /= bw.sum()
    W[i] = bw @ Wu_full[tris[ti]]
    dist[i] = d
    # shell normals are not reliable (inward-facing patches), so either facing counts
    good[i] = d < DIST and abs(float(np.dot(sn[i], nrm[:]))) > math.cos(ANGLE)
# a match must hold in the rest pose too: arms lowered against the sides touch the hips and whatever hangs there
# (a backpack, pouches), but in the rest pose they are held well out. The weights found there must agree.
bvh_T = BVHTree.FromPolygons([Vector(c) for c in B_T], tris.tolist())
W_T = np.zeros_like(W)
d_T = np.full(n, np.inf)
for i in range(n):
    loc, _, ti, d = bvh_T.find_nearest(Vector(S_T[i]))
    if loc is None:
        continue
    d_T[i] = d
    W_T[i] = Wu_full[tris[ti]].mean(0)
agree = (W * W_T).sum(1) / np.maximum(np.linalg.norm(W, axis=1) * np.linalg.norm(W_T, axis=1), 1e-9)
print(f"{int((good & (agree <= 0.5)).sum())} matches dropped: a different part of the body in the rest pose")
good &= agree > 0.5
print(f"shell: {n} vertices, {int(good.sum())} matched ({good.mean() * 100:.0f}%), the rest inpainted")

# ---- 2. inpaint the rest: graph Laplacian, matched vertices fixed
edges = set()
for f in spolys:
    for a, b in zip(f, f[1:] + f[:1]):
        edges.add((min(a, b), max(a, b)))
# pieces of the shell split at UV seams (and the borrowed lower legs) are tied where their vertices coincide
kd_bvh = None
from mathutils.kdtree import KDTree

kd = KDTree(n)
for i, c in enumerate(S):
    kd.insert(c, i)
kd.balance()
comp = np.arange(n)


def find(x):
    while comp[x] != x:
        comp[x] = comp[comp[x]]
        x = comp[x]
    return x


for a, b in edges:
    ra, rb = find(a), find(b)
    if ra != rb:
        comp[ra] = rb
roots = np.array([find(i) for i in range(n)])
extra = 0
for i in range(n):
    for _, j, d in kd.find_range(S[i], 0.001):
        if j != i and roots[i] != roots[j]:
            edges.add((min(i, j), max(i, j)))
            extra += 1
e = np.array(sorted(edges))
# weld groups: vertices that coincide (UV seams) share a group
wp = np.arange(n)


def wf(x):
    while wp[x] != x:
        wp[x] = wp[wp[x]]
        x = wp[x]
    return x


for i in range(n):
    for _, j, d in kd.find_range(S[i], 0.0005):
        a_, b_ = wf(i), wf(j)
        if a_ != b_:
            wp[a_] = b_
roots_v = np.array([wf(i) for i in range(n)])
print(f"{len(np.unique(roots))} separate pieces, tied by {extra} short links")
deg = np.bincount(e.ravel(), minlength=n).astype(float)


def lap(X):
    """L X for the graph Laplacian L = D - A."""
    Y = deg[:, None] * X
    np.subtract.at(Y, e[:, 0], X[e[:, 1]])
    np.subtract.at(Y, e[:, 1], X[e[:, 0]])
    return Y


free = ~good
fi = np.nonzero(free)[0]
X = W.copy()
X[free] = 0
# solve L_ff X_f = -L_fk X_k by conjugate gradients (all bones at once)
rhs = -lap(np.where(good[:, None], X, 0))[fi]


def A(Xf):
    Z = np.zeros_like(X)
    Z[fi] = Xf
    return lap(Z)[fi]


Xf = W[fi].copy()  # start from the nearest-surface copy
r = rhs - A(Xf)
p = r.copy()
rs = (r * r).sum(0)
for it in range(3000):
    Ap = A(p)
    alpha = rs / np.maximum((p * Ap).sum(0), 1e-30)
    Xf += p * alpha
    r -= Ap * alpha
    rn = (r * r).sum(0)
    if np.sqrt(rn.max()) < 1e-6:
        break
    p = r + p * (rn / np.maximum(rs, 1e-30))
    rs = rn
print(f"inpainting: {it + 1} iterations, residual {np.sqrt(rn.max()):.1e}")
X[fi] = Xf
# pieces with nothing matched keep the nearest-surface copy
for rt in np.unique(roots):
    m = roots == rt
    if not good[m].any():
        X[m] = W[m]
X = np.clip(X, 0, None)
# vertices that coincide (the mesh is split at UV seams) must move as one, or the seam opens: they share the mean
# (first, so that every rule below, which goes by position and weights, treats them alike)
_, inv_ = np.unique(roots_v, return_inverse=True)
acc = np.zeros((inv_.max() + 1, X.shape[1]))
np.add.at(acc, inv_, X)
X = acc[inv_] / np.bincount(inv_)[inv_][:, None]
# what stands well off the trunk (a backpack, a bedroll, pouches) is carried by the trunk alone: it takes no arm or
# leg weight, whatever its straps touch. It fades in from FAR to 2 x FAR off the body.
trunk = [j for j, nm in enumerate(names) if nm.split("_")[0] in ("pelvis", "spine", "neck", "Head", "root")]
nearest_trunk = Wu_full[:, trunk].sum(1)
off = np.zeros(n)
for i in range(n):
    loc, _, ti, d = bvh_T.find_nearest(Vector(S_T[i]))
    if loc is not None and nearest_trunk[tris[ti]].mean() > 0.6:
        off[i] = np.clip((d - FAR) / FAR, 0, 1)
# from the hips up only: below them, cloth that hangs clear of the seat and thighs still moves with the legs
off *= np.clip((S_T[:, 2] - rig.data.bones["pelvis"].head_local.z + 0.02) / 0.04, 0, 1)
keep = np.zeros(len(names), bool)
keep[trunk] = True
X = X * np.where(keep, 1.0, 1 - off[:, None])
X[(X.sum(1) < 1e-6)] = np.where(keep, 1.0, 0) / keep.sum()
print(f"rigid on the trunk: {int((off > 0.5).sum())} vertices")
# and whatever lies behind the line of the back in the sheet's pose (a backpack, a bedroll, a cloak's shoulders):
# the sheet's arms hang at the sides and never reach behind the back, but they touch what hangs there
if SHEET or ARMS:
    tb = Wu_full[:, trunk].sum(1) > 0.8
    zb = np.round(Bp[tb, 2] / 0.02).astype(int)
    back = {}
    for z, y in zip(zb, Bp[tb, 1]):
        back[z] = max(back.get(z, -9), y)  # the back is +y
    zs = np.round(S[:, 2] / 0.02).astype(int)
    yb = np.array([back.get(z, np.inf) for z in zs])
    behind = np.clip((S[:, 1] - yb - 0.01) / 0.02, 0, 1)
    # only from the hips up: below them a tunic's or cloak's back hangs over the legs and keeps its own weights
    behind *= np.clip((S[:, 2] - rig.data.bones["pelvis"].head_local.z + 0.02) / 0.04, 0, 1)
    # carried as one piece, from the pelvis at the hips to the chest bone at the chest, so it bends with the back
    # and its bottom stays down over what it covered in the sheet (unpainted there)
    z0, z1 = rig.data.bones["pelvis"].head_local.z, rig.data.bones["spine_03"].head_local.z
    one = np.zeros_like(X)
    up_ = np.clip((S[:, 2] - z0) / (z1 - z0), 0, 1)
    one[:, names.index("spine_03")] = up_
    one[:, names.index("pelvis")] = 1 - up_
    X = X * (1 - behind[:, None]) + one * behind[:, None]
    print(f"behind the back: {int((behind > 0.5).sum())} vertices on the trunk alone")
# a cloak over the arms (--cape D): in the sheet's pose, whatever lies more than D metres out from the body (a cloak
# hanging over the shoulders and arms, not a sleeve on them) takes no arm weight; it fades in over 2 cm. Off unless
# given: a loose sleeve can stand that far out.
CAPE = opt("--cape", None)
if CAPE is not None and (SHEET or ARMS):
    capef = np.clip((dist - float(CAPE)) / 0.02, 0, 1)
    armc = np.array([nm.split("_")[0] in ("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky")
                     for nm in names])
    X = X * np.where(armc, 1 - capef[:, None], 1.0)
    X[(X.sum(1) < 1e-6)] = np.where(keep, 1.0, 0) / keep.sum()
    print(f"cape: {int((capef > 0.5).sum())} vertices off the arms")

# cloth below the hips (fix_cloak.py's rule): what is not on a leg (more than --behind behind the thigh and shin
# bones, past the back of a trouser leg, or further than --leg from them) follows the pelvis plus a share of its own side's thigh, nothing at the hips and
# --follow at the ground. The body under a tunic is all seat and thigh, so copied weights would glue a tunic's back
# to one thigh in patches; this keeps the cloth whole and lets the legs swing under it.
FOLLOW = float(opt("--follow", 0.45))
LEG = float(opt("--leg", 9))  # off by default: baggy trousers stand 9-10 cm off the bone and are still legs
BEHIND = float(opt("--behind", 0.11))
bones_ = rig.data.bones
hip_z = bones_["pelvis"].head_local.z
ankle_z = max(bones_["foot_l"].head_local.z, bones_["foot_r"].head_local.z)


def seg_(p, a, b):
    a, b = np.array(a[:]), np.array(b[:])
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    q = a + np.outer(t, b - a)
    return np.linalg.norm(p - q, axis=1), q


on_leg = np.zeros(n)
for sd in "lr":
    d1, q1 = seg_(S, bones_[f"thigh_{sd}"].head_local, bones_[f"calf_{sd}"].head_local)
    d2, q2 = seg_(S, bones_[f"calf_{sd}"].head_local, bones_[f"foot_{sd}"].head_local)
    d, q = np.where(d1 < d2, d1, d2), np.where((d1 < d2)[:, None], q1, q2)
    offl = np.clip((d - LEG) / 0.03, 0, 1)
    beh = np.clip((S[:, 1] - q[:, 1] - BEHIND) / 0.03, 0, 1)  # the back is +y
    on_leg = np.maximum(on_leg, 1 - np.maximum(offl, beh))
cloth = (1 - on_leg) * np.clip((hip_z - S[:, 2]) / 0.06, 0, 1) * (S[:, 2] > ankle_z + 0.03)
upper_ = [j for j, nm in enumerate(names) if nm.split("_")[0] in
          ("clavicle", "upperarm", "lowerarm", "hand", "index", "middle", "ring", "pinky", "thumb", "neck", "Head")]
cloth *= X[:, upper_].sum(1) < 0.5
share = FOLLOW * np.clip((hip_z - S[:, 2]) / (hip_z - ankle_z), 0, 1)
side_l = np.clip(0.5 + S[:, 0] / 0.08, 0, 1)  # the model's left is +x
cw = np.zeros_like(X)
cw[:, names.index("pelvis")] = 1 - share
cw[:, names.index("thigh_l")] = share * side_l
cw[:, names.index("thigh_r")] = share * (1 - side_l)
X = (1 - cloth)[:, None] * X + cloth[:, None] * cw
print(f"cloth below the hips: {int((cloth > 0.5).sum())} vertices")

# the arms against the sides: in the sheet the arms hang down the flanks and the generator fused sleeve and side into
# one surface. Below the shoulders (--seam metres under the shoulder joint) that surface is cut along the line where
# the arm's share of the weights is one half, and each side follows its own part alone: the sleeve the arm, the side
# the trunk. Opening the arm shows the body under the seam instead of a sheet stretched from sleeve to hip.
SEAM = float(opt("--seam", 0.04))
seam_faces = set()
if SHEET or ARMS:
    spolys_ = [p_.vertices[:] for p_ in sm.polygons]
    for side in "lr":
        sx = 1 if side == "l" else -1
        acols = [j for j, nm in enumerate(names) if nm.endswith("_" + side) and nm.split("_")[0] in
                 ("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky")]
        a = X[:, acols].sum(1) / np.maximum(X.sum(1), 1e-9)
        zc = rig.data.bones[f"upperarm_{side}"].head_local.z - SEAM
        below = np.clip((zc - S[:, 2]) / 0.04, 0, 1) * (S[:, 0] * sx > 0)
        for k, f in enumerate(spolys_):
            af = a[list(f)]
            if af.min() < 0.5 < af.max() and below[list(f)].min() > 0.5:
                seam_faces.add(k)
        others = np.ones(len(names), bool)
        others[acols] = False
        arm_side = (a > 0.5)[:, None]
        X = np.where(arm_side, X * np.where(others, 1 - below[:, None], 1.0),
                     X * np.where(others, 1.0, 1 - below[:, None]))
    X[(X.sum(1) < 1e-6)] = np.where(keep, 1.0, 0) / keep.sum()
    print(f"arm seams: {len(seam_faces)} faces along the armpits")
order = np.argsort(-X, 1)[:, 4:]
np.put_along_axis(X, order, 0, 1)
X /= np.maximum(X.sum(1, keepdims=True), 1e-8)

# ---- 3. back to the rest pose through the new weights (matched in the rest pose: the shell stays as it is)
M = np.zeros((n, 4, 4))
for j, nm in enumerate(names):
    if nm in bone_mats:
        M += X[:, j, None, None] * bone_mats[nm]
rest = np.einsum("nij,nj->ni", np.linalg.inv(M), np.c_[S, np.ones(n)])[:, :3] if (ARMS or SHEET) else S_T
sm.vertices.foreach_set("co", rest.astype(np.float32).ravel())
for g in list(shell.vertex_groups):
    shell.vertex_groups.remove(g)
for nm in names:
    shell.vertex_groups.new(name=nm)
for j, nm in enumerate(names):
    vg = shell.vertex_groups[nm]
    for i in np.nonzero(X[:, j] > 0)[0]:
        vg.add([int(i)], float(X[i, j]), "REPLACE")
sm.update()

# ---- 3b. bridges: where the generator fused two things that touched in the sheet (a hand on a hip, an arm against
# a pouch), the faces between them stretch when the two move apart. Each clip is sampled (--samples frames each) and
# faces whose edges get more than --stretch times longer than in the sheet are cut, with any scraps of fewer than 40
# faces left over; the body under them fills the gap.
STRETCH = float(opt("--stretch", 2.5))  # only with --stretch: the arm seams cut the fused arms on their own
SAMPLES = int(opt("--samples", 8))
sm.update()
poly_v = [list(p_.vertices) for p_ in sm.polygons]
ea = np.array([a_ for f in poly_v for a_, b_ in zip(f, f[1:] + f[:1])])
eb = np.array([b_ for f in poly_v for a_, b_ in zip(f, f[1:] + f[:1])])
ef = np.repeat(np.arange(len(poly_v)), [len(f) for f in poly_v])
L0 = np.maximum(np.linalg.norm(S[ea] - S[eb], axis=1), 1e-4)
worst = np.zeros(len(poly_v))
col = {nm: j for j, nm in enumerate(names)}
ad = rig.animation_data
for t in ad.nla_tracks:
    t.mute = True
for t in ad.nla_tracks:
    t.mute = False
    st = t.strips[0]
    for f in np.linspace(st.frame_start, st.frame_end, SAMPLES):
        bpy.context.scene.frame_set(int(round(f)))
        Mf = np.zeros((n, 3, 4))
        for pb in rig.pose.bones:
            if pb.name in col:
                Mb = (np.array(pb.matrix) @ np.linalg.inv(np.array(pb.bone.matrix_local)))[:3]
                Mf += X[:, col[pb.name], None, None] * Mb
        P_ = np.einsum("nij,nj->ni", Mf, np.c_[rest, np.ones(n)])
        r = np.linalg.norm(P_[ea] - P_[eb], axis=1) / L0
        np.maximum.at(worst, ef, r)
    t.mute = True
# only faces whose corners follow different parts of the body: a stretched face within one part is the clip's
# business (a twisting neck), not a bridge
mix = np.array([max(np.abs(X[a_] - X[b_]).sum() for a_ in f for b_ in f) for f in poly_v])
kill_f = set(np.nonzero((worst > STRETCH) & (mix > 0.8))[0].tolist()) if "--stretch" in argv else set()
kill_f |= seam_faces
bm = bmesh.new()
bm.from_mesh(sm)
bm.faces.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.faces[i] for i in kill_f], context="FACES_ONLY")
# scraps: small islands left by the cut (pieces split only at UV seams count as one: their vertices coincide)
bm.faces.ensure_lookup_table()
par = {}


def fnd(x):
    while par.get(x, x) != x:
        par[x] = par.get(par[x], par[x])
        x = par[x]
    return x


for f in bm.faces:
    r0_ = fnd(("v", int(roots_v[f.verts[0].index])))
    for v in f.verts:
        r1_ = fnd(("v", int(roots_v[v.index])))
        if r1_ != r0_:
            par[r1_] = r0_
size = {}
for f in bm.faces:
    k = fnd(("v", int(roots_v[f.verts[0].index])))
    size[k] = size.get(k, 0) + 1
scraps = [f for f in bm.faces if size[fnd(("v", int(roots_v[f.verts[0].index])))] < 40]
bmesh.ops.delete(bm, geom=scraps, context="FACES_ONLY")
loose = [v for v in bm.verts if not v.link_faces]
bm.to_mesh(sm)
bm.free()
print(f"bridges: {len(kill_f)} faces stretched past {STRETCH}x in the clips cut, and {len(scraps)} faces of scraps")

# ---- 4. the shell's hands give way to the body's
if CUT is not None:
    cut = float(CUT)
    bones = rig.data.bones
    kill = np.zeros(n, bool)
    hand_cols = [j for j, nm in enumerate(names) if nm.split("_")[0] in ("hand", "thumb", "index", "middle", "ring", "pinky")]
    # the shell's own hand weights (fix_arms.py's) count too: a rule above (a cloak's) may have taken a glove's away
    shand = [j for j, nm in enumerate(snames) if nm.split("_")[0] in ("hand", "thumb", "index", "middle", "ring", "pinky")]
    hw = np.maximum(X[:, hand_cols].sum(1), Ws[:, shand].sum(1))
    for s in "lr":
        w = np.array(bones[f"hand_{s}"].head_local[:])
        d = w - np.array(bones[f"lowerarm_{s}"].head_local[:])
        d /= np.linalg.norm(d)
        past = (rest - w) @ d
        near = np.linalg.norm(rest - w, axis=1) < 0.25
        kill |= near & (past > cut) & (hw > 0.3)
    bm = bmesh.new()
    bm.from_mesh(sm)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(kill)[0]], context="VERTS")
    bm.to_mesh(sm)
    bm.free()
    print(f"hands: {int(kill.sum())} shell vertices cut")

for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
print(f"wrote {out_blend}")
