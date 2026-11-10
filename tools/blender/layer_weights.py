"""Give a sheet character's shell new skin weights from the body under it (layer_body.py), by weight inpainting.

blender -b <in.blend> -P layer_weights.py -- <out.blend> [--sheet sheet.npz | --arms 69,66] [--dist 0.04] [--angle 35] [--cut-hands 0.01] [--far 0.05] [--smooth 30]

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
    # in the rig's own space (a rig can be scaled: Gorath's is 1.07), where the bones' matrices are
    rel = np.array(rig.matrix_world.inverted() @ o.matrix_world)
    return c.reshape(-1, 3) @ rel[:3, :3].T + rel[:3, 3]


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
# but not a sleeve, however loose: what lies on the body's arm in the sheet's pose (the arm is the nearest part of the
# body, within 6 cm, fading out by 7) is the arm's, not something carried on the trunk or the back
arm_all = [j for j, nm in enumerate(names) if nm.split("_")[0] in ("upperarm", "lowerarm")]
sleeve = (W[:, arm_all].sum(1) > 0.5) * np.clip((0.07 - dist) / 0.01, 0, 1)
print(f"rigid on the trunk: {int(((off > 0.5) & (sleeve > 0.5)).sum())} vertices are sleeve, left with the arm")
off *= 1 - sleeve
keep = np.zeros(len(names), bool)
keep[trunk] = True
# what a rule leaves with no weight at all follows the trunk where the body nearest it in the rest pose does (its
# trunk weights), or the chest: never an even share of every trunk bone, which pins it to the root on the ground
W_Tt = W_T * (keep & (np.array(names) != "root"))
W_Tt[W_Tt.sum(1) < 1e-6, names.index("spine_03")] = 1
W_Tt /= W_Tt.sum(1, keepdims=True)


def refill(X):
    z = X.sum(1) < 1e-6
    X[z] = W_Tt[z]
    return X


X = X * np.where(keep, 1.0, 1 - off[:, None])
X = refill(X)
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
    # but not hair: a ponytail or long hair hangs behind the neck and goes with the head (where the generator fused
    # it to a pack or bedroll behind it, the two are cut apart below)
    headc = [names.index(x) for x in ("neck_01", "neck_02", "Head") if x in names]
    neck_z = rig.data.bones["neck_01"].head_local.z
    hs0 = X[:, headc].sum(1) / np.maximum(X.sum(1), 1e-9)
    hair = np.clip((hs0 - 0.3) / 0.4, 0, 1) * (S[:, 2] > neck_z - 0.04)
    behind_hair = behind * hair
    behind *= 1 - hair
    # nor a sleeve: an elbow hangs behind the line of the back too
    print(f"behind the back: {int(((behind > 0.5) & (sleeve > 0.5)).sum())} vertices are sleeve, left with the arm")
    behind *= 1 - sleeve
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
    X = refill(X)
    print(f"cape: {int((capef > 0.5).sum())} vertices off the arms")

# cloth below the hips (fix_cloak.py's rule): what is not on a leg (more than --behind behind the thigh and shin
# bones, past the back of a trouser leg, or further than --leg from them) follows the pelvis plus a share of its own side's thigh, nothing at the hips and
# --follow at the ground. The body under a tunic is all seat and thigh, so copied weights would glue a tunic's back
# to one thigh in patches; this keeps the cloth whole and lets the legs swing under it.
FOLLOW = float(opt("--follow", 0.45))
LEG = float(opt("--leg", 9))  # off by default: baggy trousers stand 9-10 cm off the bone and are still legs
BEHIND = float(opt("--behind", 0.11))
# the sheet is in the sheet pose (which can move the legs): measure it against the posed bones, not the rest pose
bones_ = rig.pose.bones
hip_z = bones_["pelvis"].head.z
ankle_z = max(bones_["foot_l"].head.z, bones_["foot_r"].head.z)


def seg_(p, a, b):
    a, b = np.array(a[:]), np.array(b[:])
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    q = a + np.outer(t, b - a)
    return np.linalg.norm(p - q, axis=1), q


on_leg = np.zeros(n)
dleg = np.full(n, np.inf)
for sd in "lr":
    d1, q1 = seg_(S, bones_[f"thigh_{sd}"].head, bones_[f"calf_{sd}"].head)
    d2, q2 = seg_(S, bones_[f"calf_{sd}"].head, bones_[f"foot_{sd}"].head)
    d, q = np.where(d1 < d2, d1, d2), np.where((d1 < d2)[:, None], q1, q2)
    dleg = np.minimum(dleg, d)
    offl = np.clip((d - LEG) / 0.03, 0, 1)
    beh = np.clip((S[:, 1] - q[:, 1] - BEHIND) / 0.03, 0, 1)  # the back is +y
    on_leg = np.maximum(on_leg, 1 - np.maximum(offl, beh))
# --cloak D: a cloak hanging beside the legs (not only behind them) is cloth too wherever it stands more than D
# metres off the body in the sheet's pose; a trouser leg never does. Off unless given (a skirt of loose cloth can
# lie against the legs).
CLOAK = opt("--cloak", None)
if CLOAK is not None:
    # (and more than 10 cm from the leg bones: a wide boot or a trouser leg stands well off a thin body leg)
    on_leg *= 1 - np.clip((dist - float(CLOAK)) / 0.02, 0, 1) * np.clip((dleg - 0.10) / 0.02, 0, 1)
# the boots are always on the legs, however big (within 8 cm of the foot bones, ankle to toes)
for sd in "lr":
    fh, bh, bt = (np.array(v_[:]) for v_ in (bones_[f"foot_{sd}"].head, bones_[f"ball_{sd}"].head,
                                             bones_[f"ball_{sd}"].tail))
    d3, _ = seg_(S, fh, bh)
    d4, _ = seg_(S, bh, bh + 2 * (bt - bh))  # a big boot's toe runs well past the toe bone
    on_leg = np.maximum(on_leg, 1 - np.clip((np.minimum(d3, d4) - 0.08) / 0.02, 0, 1))
    # and a wide boot's sole and toe cap, measured flat: below the ankle and in front of the heel, within 15 cm of the
    # foot's line seen from above (a cloak's hem down there hangs behind the heel)
    flat = np.array([1.0, 1.0, 0.0])
    d5, _ = seg_(S * flat, fh * flat, (bh + 2 * (bt - bh)) * flat)
    low = (S[:, 2] < fh[2] + 0.06) & (S[:, 1] < fh[1] + 0.04)
    on_leg = np.maximum(on_leg, low * (1 - np.clip((d5 - 0.15) / 0.02, 0, 1)))
# down to the hem: a cloak's hem stops at the boots, and left on the legs it is pinned to them (the feet themselves
# are on the leg: in front of the shin bone, or a few centimetres behind it)
cloth = (1 - on_leg) * np.clip((hip_z - S[:, 2]) / 0.06, 0, 1)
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
# nothing above the hips follows a shin or a foot, and the thighs fade out within 15 cm over them: a cloak matched to
# the body only at its hem would otherwise carry the calf's weight up to the armpit by inpainting, and swing with it
zr = S_T[:, 2] - rig.data.bones["pelvis"].head_local.z
lower_ = [j for j, nm in enumerate(names) if nm.split("_")[0] in ("calf", "foot", "ball")]
thigh_ = [j for j, nm in enumerate(names) if nm.split("_")[0] == "thigh"]
up_ = zr > 0.05
moved = int((up_ & (X[:, lower_].sum(1) > 0.05)).sum())
X[:, lower_] *= 1 - np.clip((zr[:, None] - 0.0) / 0.05, 0, 1)
X[:, thigh_] *= 1 - np.clip((zr[:, None] - 0.05) / 0.10, 0, 1)
X = refill(X)
print(f"legs off the upper body: {moved} vertices")

# the arms against the sides: in the sheet the arms hang down the flanks and the generator fused sleeve and side into
# one surface. Below the shoulders (--seam metres under the shoulder joint) that surface is cut along the line where
# the arm's share of the weights is one half, and each side follows its own part alone: the sleeve the arm, the side
# the trunk. Opening the arm shows the body under the seam instead of a sheet stretched from sleeve to hip.
SEAM = float(opt("--seam", 0.04))
ARM_OUT = [float(x) for x in opt("--arm-out", "0").split(",")]  # upper arm, forearm radii (metres); off unless given
ARM_OUT = None if not any(ARM_OUT) else (ARM_OUT * 2)[:2]
CARVE = float(opt("--carve", 0))  # metres from the arm's line; off unless given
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
        if ARM_OUT or CARVE:
            # where the arm lies in the sheet: its bones' line, shoulder to knuckles
            pbs = rig.pose.bones
            pts = [np.array(v_[:]) for v_ in (pbs[f"upperarm_{side}"].head, pbs[f"lowerarm_{side}"].head,
                                              pbs[f"hand_{side}"].head, pbs[f"hand_{side}"].tail)]
            ds_ = []
            for p0, p1 in zip(pts, pts[1:]):
                t_ = np.clip(((S - p0) @ (p1 - p0)) / ((p1 - p0) @ (p1 - p0)), 0, 1)
                ds_.append((np.linalg.norm(S - (p0 + np.outer(t_, p1 - p0)), axis=1), t_))
            d_ax = np.minimum.reduce([d_ for d_, _ in ds_])
            on_upper = ds_[0][0] <= d_ax + 1e-9
            # clear of the shoulder itself, whose joint is inside the trunk
            clear = np.where(on_upper, ds_[0][1] > 0.35, True) & (below > 0.5)
        if ARM_OUT:
            # nothing further out than a sleeve follows the arm: it is the side of a pack or a pouch the arm lay on
            r_out = np.where(on_upper, ARM_OUT[0], ARM_OUT[1])
            hand_x = [j for j, nm in enumerate(names) if nm.split("_")[0] in ("hand", "thumb", "index", "middle", "ring", "pinky")]
            hand_s = [j for j, nm in enumerate(snames) if nm.split("_")[0] in ("hand", "thumb", "index", "middle", "ring", "pinky")]
            # (not a glove: the hands are cut off further down, with what is left of them)
            far_ = (a > 0.5) & (d_ax > r_out) & clear & (X[:, hand_x].sum(1) < 0.3) & (Ws[:, hand_s].sum(1) < 0.3)
            X[np.ix_(far_, acols)] = 0
            X = refill(X)
            a = X[:, acols].sum(1) / np.maximum(X.sum(1), 1e-9)
            print(f"arm {side}: {int(far_.sum())} vertices too far out to be sleeve given back to the trunk")
        for k, f in enumerate(spolys_):
            af = a[list(f)]
            if af.min() < 0.5 < af.max() and below[list(f)].min() > 0.5:
                seam_faces.add(k)
        if CARVE:
            # and the trunk's surface inside the arm's own channel is the crater the fused arm left (torn flank, scraps
            # of sleeve): it goes, and the body under it shows instead. Not a cloak lying over the arm.
            cv = (a <= 0.5) & (d_ax < CARVE) & clear & (dist < (float(CAPE) if CAPE is not None else np.inf))
            nc = 0
            for k, f in enumerate(spolys_):
                if cv[list(f)].all():
                    seam_faces.add(k)
                    nc += 1
            print(f"arm {side}: {nc} faces of the trunk carved out of the arm's channel")
        others = np.ones(len(names), bool)
        others[acols] = False
        arm_side = (a > 0.5)[:, None]
        X = np.where(arm_side, X * np.where(others, 1 - below[:, None], 1.0),
                     X * np.where(others, 1.0, 1 - below[:, None]))
    X = refill(X)
    print(f"arm seams: {len(seam_faces)} faces along the armpits")
    # hair and what hangs behind it: faces behind the neck whose corners go one with the head, one with the back
    hs = X[:, headc].sum(1) / np.maximum(X.sum(1), 1e-9)
    region = np.maximum(behind, behind_hair) > 0.5  # clear of the body: never the nape itself
    nh = 0
    for k, f in enumerate(spolys_):
        h_ = hs[list(f)]
        if h_.min() < 0.5 < h_.max() and region[list(f)].any():
            seam_faces.add(k)
            nh += 1
    print(f"hair seam: {nh} faces between the hair and the pack")
# the throat: a sheet character's chin can sit right at the neck joint, so the copied weights go from chest to head
# in a centimetre or two and the throat bunches up when the head nods. Over the neck (from --neck-drop under the
# neck joint up to the head joint, within 11 cm of the neck) the weights are smoothed --neck-smooth times.
NS = int(opt("--neck-smooth", 40))
if NS:
    nb_ = rig.data.bones["neck_01"].head_local
    hz = rig.data.bones["Head"].head_local.z
    rr = np.linalg.norm(S_T[:, :2] - np.array([nb_.x, nb_.y]), axis=1)
    neck = (S_T[:, 2] > nb_.z - float(opt("--neck-drop", 0.07))) & (S_T[:, 2] < hz) & (rr < 0.11)
    if SHEET or ARMS:
        neck &= behind_hair < 0.5
    deg_ = np.bincount(e.ravel(), minlength=n).astype(float)
    for _ in range(NS):
        acc = np.zeros_like(X)
        np.add.at(acc, e[:, 0], X[e[:, 1]])
        np.add.at(acc, e[:, 1], X[e[:, 0]])
        X = np.where((neck & (deg_ > 0))[:, None], acc / np.maximum(deg_, 1)[:, None], X)
    print(f"neck: {int(neck.sum())} vertices smoothed")
# ---- 2b. smooth the weights along the surface. The rules above go by each vertex's own distance from the body or the
# bones, and a generated surface is wrinkled: on a cloak, neighbours a centimetre apart land on different sides of a
# rule, follow different bones, and the cloth tears into shards as soon as an arm or a leg moves. --smooth passes of
# averaging with the neighbours (half way each pass; 30 passes reach about 9 cm) make every part of the cloth move
# with its surroundings. The cuts stay: no edge of a cut face carries weight across, and the head keeps its own.
SMOOTH = int(opt("--smooth", 30))
if SMOOTH:
    ng = int(inv_.max()) + 1  # vertices that coincide (UV seams) are one
    fe = set()
    for k, f in enumerate(spolys):
        if k in seam_faces:
            continue
        for a_, b_ in zip(f, f[1:] + f[:1]):
            ga, gb = int(inv_[a_]), int(inv_[b_])
            if ga != gb:
                fe.add((min(ga, gb), max(ga, gb)))
    ge = np.array(sorted(fe))
    cnt = np.bincount(inv_, minlength=ng)[:, None]
    G = np.zeros((ng, X.shape[1]))
    np.add.at(G, inv_, X / np.maximum(X.sum(1, keepdims=True), 1e-9))
    G /= cnt
    gdeg = np.bincount(ge.ravel(), minlength=ng).astype(float)
    hold = (G[:, [names.index(x) for x in ("Head",) if x in names]].sum(1) > 0.95) | (gdeg == 0)
    G0 = G.copy()
    for _ in range(SMOOTH):
        acc = np.zeros_like(G)
        np.add.at(acc, ge[:, 0], G[ge[:, 1]])
        np.add.at(acc, ge[:, 1], G[ge[:, 0]])
        G = np.where(hold[:, None], G, 0.5 * G + 0.5 * acc / np.maximum(gdeg, 1)[:, None])
    X = G[inv_]
    print(f"smoothed: {SMOOTH} passes, mean change {np.abs(G - G0).sum(1).mean():.3f}")
if os.environ.get("LW_DEBUG") and (SHEET or ARMS):
    for side in "lr":
        acols = [j for j, nm in enumerate(names) if nm.endswith("_" + side) and nm.split("_")[0] in
                 ("upperarm", "lowerarm", "hand", "thumb", "index", "middle", "ring", "pinky")]
        a = X[:, acols].sum(1) / np.maximum(X.sum(1), 1e-9)
        cr = [k for k, f in enumerate(spolys_) if a[list(f)].min() < 0.5 < a[list(f)].max() and k not in seam_faces]
        zc = rig.data.bones[f"upperarm_{side}"].head_local.z
        zs_ = np.array([S[list(spolys_[k]), 2].mean() for k in cr])
        xs_ = np.array([S[list(spolys_[k]), 0].mean() for k in cr])
        print(f"DBG {side}: {len(cr)} faces cross the arm line uncut; sheet z-zc pct "
              f"{np.percentile(zs_ - zc, [5, 25, 50, 75, 95]).round(3)}; x pct {np.percentile(xs_, [5, 50, 95]).round(3)}")
        np.save(os.environ["LW_DEBUG"] + f"_{side}.npy", np.array(sorted({v for k in cr for v in spolys_[k]})))
    np.savez(os.environ["LW_DEBUG"] + "_v.npz", S=S, S_T=S_T, dist=dist, good=good, off=off, behind=behind,
             Warm=W[:, arm_all].sum(1), Xarm=X[:, arm_all].sum(1), d_T=d_T, agree=agree)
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
    wsl = []
    for s in "lr":
        w = np.array(bones[f"hand_{s}"].head_local[:])
        d = w - np.array(bones[f"lowerarm_{s}"].head_local[:])
        d /= np.linalg.norm(d)
        past = (rest - w) @ d
        near = np.linalg.norm(rest - w, axis=1) < 0.25
        kill |= near & (past > cut) & (hw > 0.3)
        # and where the glove was in the sheet: a rule above (a cloak's) can have handed a glove to the trunk, which
        # leaves it at the hip in the rest pose, far from the rest wrist
        if SHEET or ARMS:
            Mh, Ml = bone_mats[f"hand_{s}"], bone_mats[f"lowerarm_{s}"]
            ws = (Mh @ np.r_[w, 1])[:3]
            es = (Ml @ np.r_[np.array(bones[f"lowerarm_{s}"].head_local[:]), 1])[:3]
            ds = (ws - es) / np.linalg.norm(ws - es)
            kill |= (np.linalg.norm(S - ws, axis=1) < 0.25) & ((S - ws) @ ds > cut) & (Ws[:, shand].sum(1) > 0.3)
            wsl.append(ws)
    bm = bmesh.new()
    bm.from_mesh(sm)
    bm.verts.ensure_lookup_table()
    oid = bm.verts.layers.int.new("oid")
    for v_ in bm.verts:
        v_[oid] = v_.index
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(kill)[0]], context="VERTS")
    # then the loose crumbs a glove leaves (small pieces near where the sheet's hands were, whatever they now follow)
    # and slivers (small pieces stretched long, a strand from a glove's fingers to the hip that the weights pull
    # between hand and pelvis)
    seen_, crumbs = set(), []
    at_ = {}  # the shell is split at UV seams: vertices at one spot are one piece
    for v_ in bm.verts:
        at_.setdefault(tuple(np.round(np.array(v_.co[:]) / 0.0005).astype(int)), []).append(v_)
    for v0 in bm.verts:
        if v0 in seen_:
            continue
        comp_, st_ = [], [v0]
        seen_.add(v0)
        while st_:
            x_ = st_.pop()
            comp_.append(x_)
            for y_ in [e_.other_vert(x_) for e_ in x_.link_edges] +                     at_[tuple(np.round(np.array(x_.co[:]) / 0.0005).astype(int))]:
                if y_ not in seen_:
                    seen_.add(y_)
                    st_.append(y_)
        if len(comp_) >= 60:
            continue
        ids = np.array([x_[oid] for x_ in comp_])
        long_ = (rest[ids].max(0) - rest[ids].min(0)).max() > 0.2
        by_hand = any((np.linalg.norm(S[ids] - w_, axis=1) < 0.2).any() for w_ in wsl)
        if long_ or by_hand:
            crumbs += comp_
    bmesh.ops.delete(bm, geom=crumbs, context="VERTS")
    bm.verts.layers.int.remove(oid)
    bm.to_mesh(sm)
    bm.free()
    print(f"hands: {int(kill.sum())} shell vertices cut, and {len(crumbs)} of crumbs and slivers")

# ---- 5. pinholes: the generator leaves small holes (a few triangles missing in a bedroll's end). The shell is welded
# where its pieces coincide (they share weights already) and holes of under --hole metres round are filled.
HOLE = float(opt("--hole", 0.06))
bm = bmesh.new()
bm.from_mesh(sm)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
bm.edges.ensure_lookup_table()
bd = [e_ for e_ in bm.edges if len(e_.link_faces) == 1]
par = {}


def fnd2(x):
    while par.get(x, x) != x:
        x = par[x]
    return x


for e_ in bd:
    a_, b_ = fnd2(e_.verts[0].index), fnd2(e_.verts[1].index)
    if a_ != b_:
        par[a_] = b_
loops = {}
for e_ in bd:
    loops.setdefault(fnd2(e_.verts[0].index), []).append(e_)
small = [es for es in loops.values() if sum(e_.calc_length() for e_ in es) < HOLE and len(es) <= 16]
uvl = bm.loops.layers.uv.active
before = set(bm.faces)
for es in small:
    bmesh.ops.holes_fill(bm, edges=es, sides=16)
for f in set(bm.faces) - before:
    nf = next((g for e_ in f.edges for g in e_.link_faces if g is not f), None)
    if nf is not None:
        f.material_index = nf.material_index
    for lp in f.loops:
        other = next((l2 for l2 in lp.vert.link_loops if l2.face is not f), None)
        if other is not None and uvl is not None:
            lp[uvl].uv = other[uvl].uv
bm.to_mesh(sm)
bm.free()
sm.update()
print(f"pinholes: {len(small)} filled")

# ---- 6. the body's colour, again: layer_body.py gave each body vertex the colour of the nearest shell surface, but
# where the shell has since been cut (the armpits) that was often the wrong part (a sleeve's colour on the flank).
# Now each body vertex takes it from the nearest shell surface that moves with the same part of the body: trunk, or
# that side's arm, leg or hand.


def part(nm):
    b, s = nm.split("_")[0], nm.split("_")[-1]
    if b in ("upperarm", "lowerarm"):
        return "arm_" + s
    if b in ("hand", "thumb", "index", "middle", "ring", "pinky"):
        return "hand_" + s
    if b in ("thigh", "calf", "foot", "ball"):
        return "leg_" + s
    return "trunk"


parts = sorted({part(nm) for nm in names})
pcol = np.array([parts.index(part(nm)) for nm in names])


def part_of(Wm):
    P = np.zeros((len(Wm), len(parts)))
    for j in range(len(names)):
        P[:, pcol[j]] += Wm[:, j]
    return P.argmax(1)


sn2, Xs = weights(shell)
Xs_full = np.zeros((len(sm.vertices), len(names)))
Xs_full[:, [names.index(x) for x in sn2]] = Xs
vpart = part_of(Xs_full)
sco = np.array([v.co[:] for v in sm.vertices])
spoly = list(sm.polygons)
fpart = np.array([np.bincount(vpart[list(p_.vertices)], minlength=len(parts)).argmax() for p_ in spoly])
images = []
for m_ in sm.materials:
    img = None
    if m_ and m_.use_nodes:
        bsdf = next((nd for nd in m_.node_tree.nodes if nd.type == "BSDF_PRINCIPLED"), None)
        if bsdf and bsdf.inputs["Base Color"].links:
            img = getattr(bsdf.inputs["Base Color"].links[0].from_node, "image", None)
    if img is not None:
        px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(px)
        images.append((px.reshape(img.size[1], img.size[0], 4), img.size[0], img.size[1]))
    else:
        images.append(None)
suv = sm.uv_layers[0].data
trees = {}
for k in range(len(parts)):
    fs = np.nonzero(fpart == k)[0]
    if len(fs):
        trees[k] = (BVHTree.FromPolygons([Vector(c) for c in sco], [spoly[i].vertices[:] for i in fs]), fs)
bpart = part_of(Wu_full)
ca = under.data.color_attributes.get("Col")
cols = np.empty(len(under.data.vertices) * 4, np.float32)
ca.data.foreach_get("color_srgb", cols)
cols = cols.reshape(-1, 4)
moved = 0
for i in range(len(B_T)):
    k = bpart[i]
    if parts[k].startswith("hand") or k not in trees:
        continue  # the hands keep theirs (the gloves' colour, from where the gloves were)
    tree, fs = trees[k]
    loc, _, ti, _ = tree.find_nearest(Vector(B_T[i]))
    if loc is None:
        continue
    p_ = spoly[fs[ti]]
    vs, ls = list(p_.vertices), list(p_.loop_indices)
    a_, b_, c_ = sco[vs[0]], sco[vs[1]], sco[vs[2]]
    v0, v1, v2 = b_ - a_, c_ - a_, np.array(loc[:]) - a_
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    y_ = (d11 * d20 - d01 * d21) / den if abs(den) > 1e-14 else 0
    z_ = (d00 * d21 - d01 * d20) / den if abs(den) > 1e-14 else 0
    uv = (1 - y_ - z_) * np.array(suv[ls[0]].uv[:]) + y_ * np.array(suv[ls[1]].uv[:]) + z_ * np.array(suv[ls[2]].uv[:])
    im = images[p_.material_index]
    if im is None:
        continue
    px, w_, h_ = im
    cols[i] = px[int(np.clip(uv[1] % 1, 0, 1) * (h_ - 1)), int(np.clip(uv[0] % 1, 0, 1) * (w_ - 1))]
    moved += 1
ca.data.foreach_set("color_srgb", cols.ravel())
print(f"body colour: {moved} vertices from the shell part they move with")

for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
print(f"wrote {out_blend}")
