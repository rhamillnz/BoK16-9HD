"""Re-weight the arms of a rigged sheet character so they follow the arm bones.

blender -b -P fix_arms.py -- <in.glb> <out.glb> [--sheet-angles L,R]

rig_sheet.py copies weights from the old party body by nearest surface. Where the sheet's arms hang beside the hips
the nearest old surface is the hips, so the arms came out weighted to the pelvis and spine and ride along with the
torso: the hands never reach the hand bones (or the weapon on them) and the skeleton sits outside the limbs.

1. the sheet mesh is recovered, and the rig's upper arms and forearms are aimed down the middle of its arms;
2. a copy of that posed body (UV seams joined) gets Blender's bone-heat weights from the rig with that pose as its rest;
3. each vertex takes its arm share (clavicle, upper arm, forearm, hand; fingers count as the hand) from the heat
   weights and keeps its old weights, without their arm part, for the rest;
4. the posed body is moved back through the new weights into the rig's rest pose, so rig and clips stay unchanged.

--sheet-angles undoes the flipped arm turn of rig_sheet.py builds made before that was fixed (all three party models);
leave it out for a model rigged since. --grow, --reach, --hand-reach and --behind tune what counts as arm (see below);
--wrist, --hand and --split fit the bone lengths to the sheet (see 1c), which also centres the arm chains in the limbs,
seats the weapon in the fist and cuts a hand free of the thigh it rests on. The party models were built with:
Owyn --sheet-angles 69,66 --wrist 0.40,0.40 --hand 0.15 --split (then fix_knees.py);
Locklear --sheet-angles 54,54 --reach 0.12 --hand-reach 0.17 --behind 0.055 --wrist 0.29,0.29 --hand 0.15 --split
(his cloak hangs right behind his arms; then fix_cloak.py); Gorath --sheet-angles 57,54 --wrist 0.17,0.17 --hand 0.15
(on cut_patch.py's output; then fix_cloak.py). The wrists were read off renders of the sheet's arms with 5 cm marks.
The body is also made double-sided: single-sheet cloth and inward-facing faces showed as holes.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


SHEET = opt("--sheet-angles", None)
GROW = float(opt("--grow", 0.55))  # the heat share an arm vertex needs
REACH = float(opt("--reach", 0.15))  # metres from the upper arm and forearm bones (for 1.8 m)
BEHIND = float(opt("--behind", 0.07))  # how far behind the arm bones still counts as arm
HAND_REACH = float(opt("--hand-reach", REACH + 0.03))  # and from the hand and finger bones

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(in_glb))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
body = bpy.data.objects.get("body") or max(
    (o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("body")), key=lambda o: len(o.data.vertices))
body.name = "body"
weapon = bpy.data.objects.get("weapon")
for t in rig.animation_data.nla_tracks:
    t.mute = True
rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()
names = [g.name for g in body.vertex_groups]
B = len(names)
me = body.data
n = len(me.vertices)
W0 = np.zeros((n, B), np.float32)
for v in me.vertices:
    for g in v.groups:
        W0[v.index, g.group] = g.weight


def posed_coords():
    dg = bpy.context.evaluated_depsgraph_get()
    m = body.evaluated_get(dg).to_mesh()
    c = np.empty(len(m.vertices) * 3)
    m.vertices.foreach_get("co", c)
    body.evaluated_get(dg).to_mesh_clear()
    return (np.array(body.matrix_world) @ np.c_[c.reshape(-1, 3), np.ones(n)].T).T[:, :3]


def arm_pose(side, a, sign):
    """rig_sheet.py's A-pose: the upper arm turned about the forward axis by a (sign -1 is its flipped, arm-up turn)."""
    sx = 1 if side == "l" else -1
    R = Matrix.Rotation(sign * sx * a, 4, "Y")
    pb = rig.pose.bones[f"upperarm_{side}"]
    rest = pb.bone.matrix_local
    pb.matrix_basis = rest.inverted() @ Matrix.Translation(rest.to_translation()) @ R \
        @ Matrix.Translation(-rest.to_translation()) @ rest


def reset_pose():
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()


# 1a. the sheet's own shape. rig_sheet.py meant to lower the rig's arms into the sheet's A-pose before copying weights
# and moving the mesh into the rest pose, but turned them up instead; with the old weights, that same pose gives the
# sheet mesh back exactly. --sheet-angles are the angles rig_sheet.py printed; without them the rest mesh stands in.
if SHEET:
    for side, deg in zip("lr", SHEET.split(",")):
        arm_pose(side, math.radians(float(deg)), -1)
    bpy.context.view_layer.update()
P = posed_coords()
reset_pose()

# 1b. the arm chain fitted into the sheet's arms: the upper arm, then the forearm with the hand, each aimed down the
# middle of the limb (the line that stays deepest inside the surface)
u = (P[:, 2].max() - P[:, 2].min()) / 1.8
bvh = BVHTree.FromPolygons([Vector(c) for c in P], [tuple(p.vertices) for p in me.polygons])


def depth(p):
    """How well a point sits in a limb: deep enough inside (3.5 cm and more counts in full), but not so deep that it
    is in the chest (past 7 cm), and well outside counts against it."""
    loc, nrm, _, d = bvh.find_nearest(Vector(p))
    if loc is None:
        return -1.0
    if (Vector(p) - loc).dot(nrm) >= 0:
        return -3 * d
    return min(d, 0.035 * u) - 2 * max(d - 0.07 * u, 0)


DOWN = [int(v) for v in opt("--down-range", "30,90").split(",")]  # upper-arm search, degrees below horizontal


def aim(start, length, ts, sx, down=(30, 90)):
    best = (-1e9, None)
    for a in range(down[0], down[1], 2):
        for b in range(-30, 31, 3):
            ar, br = math.radians(a), math.radians(b)
            d = np.array([sx * math.cos(ar) * math.cos(br), math.sin(br), -math.sin(ar) * math.cos(br)])
            s = sum(depth(start + d * length * t) for t in ts)
            if s > best[0]:
                best = (s, d, a, b)
    return best


for side in "lr":
    sx = 1 if side == "l" else -1
    up, lo = rig.pose.bones[f"upperarm_{side}"], rig.pose.bones[f"lowerarm_{side}"]
    sh = np.array(up.head[:])
    # --down-range keeps the upper arm off a sword or scabbard hanging straight down beside it (the new Gorath)
    _, d1, a1, b1 = aim(sh, up.length, np.linspace(0.2, 1.0, 9), sx, DOWN)
    R = Vector((up.tail - up.head)).normalized().rotation_difference(Vector(d1)).to_matrix().to_4x4()
    up.matrix = Matrix.Translation(Vector(sh)) @ R @ Matrix.Translation(-Vector(sh)) @ up.matrix
    bpy.context.view_layer.update()
    el = np.array(lo.head[:])
    _, d2, a2, b2 = aim(el, lo.length + 0.08 * u, np.linspace(0.15, 1.0, 10), sx)
    R = Vector((lo.tail - lo.head)).normalized().rotation_difference(Vector(d2)).to_matrix().to_4x4()
    lo.matrix = Matrix.Translation(Vector(el)) @ R @ Matrix.Translation(-Vector(el)) @ lo.matrix
    bpy.context.view_layer.update()
    print(f"arm {side}: upper arm {a1} deg down, {b1:+d} back; forearm {a2} down, {b2:+d} back")

# 1c. the bones made the sheet's lengths. The rig's arms are the old body's: on a sheet whose forearm is longer the
# hand bone (and the weapon on it) stops short of the hand; on a shorter one it pokes out past the knuckles; and the
# rig's fingers, 24 cm long, splay well beyond a closed sheet hand. --wrist L,R is where the sheet's wrist is, in
# metres from the fitted elbow along the forearm; --split shares shoulder-to-wrist out between upper arm and forearm
# in the rig's proportions (for a straight arm, where the elbow cannot be seen); --hand is the sheet's wrist to
# fingertip, and the hand and finger bones are scaled to it. Only lengths change, not directions or rolls, so the
# clips (rotations) play as before; the weapon keeps its place on the hand.
WRIST = opt("--wrist", None)
HAND = opt("--hand", None)
if WRIST or HAND:
    plan = {}
    for side, wv in zip("lr", WRIST.split(",") if WRIST else (None, None)):
        up, lo, ha = (rig.pose.bones[f"{p_}_{side}"] for p_ in ("upperarm", "lowerarm", "hand"))
        S, E, W_ = (np.array(b.head[:]) for b in (up, lo, ha))
        du, df = (E - S) / np.linalg.norm(E - S), (W_ - E) / np.linalg.norm(W_ - E)
        Wr = E + df * float(wv) if wv else W_
        E2 = E
        if "--split" in argv:
            lu, lf = np.linalg.norm(E - S), np.linalg.norm(Wr - E)
            s_ = (lu + lf) * up.length / (up.length + lo.length)
            E2 = S + du * s_ if s_ <= lu else E + df * (s_ - lu)
        hb = rig.data.bones[f"hand_{side}"]
        hl = (rig.data.bones[f"middle_04_leaf_{side}"].tail_local - hb.head_local).length
        plan[side] = (np.linalg.norm(E2 - S), np.linalg.norm(Wr - E2), float(HAND) / hl if HAND else 1.0,
                      (E2 - S) / np.linalg.norm(E2 - S), (Wr - E2) / np.linalg.norm(Wr - E2))
        print(f"arm {side}: upper arm {up.length:.3f} -> {plan[side][0]:.3f} m, forearm {lo.length:.3f} -> "
              f"{plan[side][1]:.3f} m, hand and fingers x{plan[side][2]:.2f}")
    reset_pose()
    w_world = weapon.matrix_world.copy() if weapon else None
    old_wrist = rig.matrix_world @ rig.data.bones[weapon.parent_bone if weapon else "hand_r"].head_local
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    for side, (Lu, Lf, hs, _, _) in plan.items():
        up, lo, ha = (eb[f"{p_}_{side}"] for p_ in ("upperarm", "lowerarm", "hand"))
        below = lambda b: [b] + list(b.children_recursive)
        d = (up.tail - up.head).normalized()
        shift = up.head + d * Lu - lo.head
        up.tail = up.head + d * Lu
        for b in below(lo):
            b.head, b.tail = b.head + shift, b.tail + shift
        d = (lo.tail - lo.head).normalized()
        shift = lo.head + d * Lf - ha.head
        lo.tail = lo.head + d * Lf
        for b in below(ha):
            b.head, b.tail = b.head + shift, b.tail + shift
        w = ha.head.copy()
        for b in below(ha):
            b.head, b.tail = w + (b.head - w) * hs, w + (b.tail - w) * hs
    bpy.ops.object.mode_set(mode="OBJECT")
    if weapon:
        new_wrist = rig.matrix_world @ rig.data.bones[weapon.parent_bone].head_local
        weapon.matrix_world = Matrix.Translation(new_wrist - old_wrist) @ w_world
    bpy.context.view_layer.update()
    # and posed again, along the same lines
    for side, (_, _, _, du, df) in plan.items():
        for nm, d in ((f"upperarm_{side}", du), (f"lowerarm_{side}", df)):
            pb = rig.pose.bones[nm]
            h = Vector(pb.head)
            R = Vector((pb.tail - pb.head)).normalized().rotation_difference(Vector(d)).to_matrix().to_4x4()
            pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ pb.matrix
            bpy.context.view_layer.update()
        # the sheet's hands are bent at the wrist: the hand bone is aimed at the middle of the hand, the surface
        # past the wrist and within a hand's length of it
        pb = rig.pose.bones[f"hand_{side}"]
        w = np.array(pb.head[:])
        along = (P - w) @ df
        radial = np.linalg.norm(P - w - np.outer(along, df), axis=1)
        L = float(HAND) if HAND else 0.15 * u
        sel = (along > 0.02 * u) & (np.linalg.norm(P - w, axis=1) < L) & (radial < 0.6 * L)
        dh = P[sel].mean(0) - w
        dh /= np.linalg.norm(dh)
        h = Vector(pb.head)
        R = Vector((pb.tail - pb.head)).normalized().rotation_difference(Vector(dh)).to_matrix().to_4x4()
        pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ pb.matrix
        bpy.context.view_layer.update()
        print(f"hand {side}: bent {math.degrees(math.acos(np.clip(dh @ df, -1, 1))):.0f} deg at the wrist "
              f"({int(sel.sum())} vertices)")
mats = np.array([np.array(rig.pose.bones[nm].matrix @ rig.data.bones[nm].matrix_local.inverted()) for nm in names])

# 2. bone heat on a copy of the posed body, against a rig whose rest is this pose
pm = bpy.data.meshes.new("proxy")
pm.from_pydata([tuple(c) for c in P], [], [tuple(p.vertices) for p in me.polygons])
proxy = bpy.data.objects.new("proxy", pm)
bpy.context.scene.collection.objects.link(proxy)
bpy.ops.object.select_all(action="DESELECT")  # edit mode takes every selected mesh along
proxy.select_set(True)
bpy.context.view_layer.objects.active = proxy  # UV seams split the body; joined up, heat can spread across them
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=0.0005)
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")
print(f"proxy: {len(pm.vertices)} vertices")

rig2 = rig.copy()
rig2.data = rig.data.copy()
rig2.animation_data_clear()
bpy.context.scene.collection.objects.link(rig2)
for pb in rig2.pose.bones:
    pb.matrix_basis = rig.pose.bones[pb.name].matrix_basis.copy()
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = rig2
rig2.select_set(True)
bpy.ops.object.mode_set(mode="POSE")
bpy.ops.pose.armature_apply(selected=False)
bpy.ops.object.mode_set(mode="OBJECT")
proxy.select_set(True)
rig2.select_set(True)
bpy.context.view_layer.objects.active = rig2
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
gi = {g.index: g.name for g in proxy.vertex_groups}
Wp = np.zeros((len(pm.vertices), B), np.float32)
for v in pm.vertices:
    for g in v.groups:
        nm = gi[g.group]
        if nm in names:
            Wp[v.index, names.index(nm)] = g.weight
print(f"heat weights on {int((Wp.sum(1) > 0).sum())} of {len(pm.vertices)} proxy vertices")

# 3. arm share from the heat weights, the rest from the old weights
def chain(side):
    keep = [f"clavicle_{side}", f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}"]
    fingers = [nm for nm in names if nm.endswith(f"_{side}") and nm.split("_")[0] in
               ("index", "middle", "ring", "pinky", "thumb")]
    return [names.index(k) for k in keep], [names.index(f) for f in fingers]


def fold(W):
    W = W.copy()
    for s in "lr":
        idx, fing = chain(s)
        W[:, idx[3]] += W[:, fing].sum(1)
        W[:, fing] = 0
    return W


Wp = fold(Wp)
W0f = fold(W0)
pv = np.array([v.co[:] for v in pm.vertices])
ptri = [tuple(p.vertices) for p in pm.polygons]
pbvh = BVHTree.FromPolygons([Vector(c) for c in pv], ptri)
Wh = np.zeros((n, B), np.float32)
for i, c in enumerate(P):
    loc, _, fi, _ = pbvh.find_nearest(Vector(c))
    f = ptri[fi]
    T = pv[list(f)]
    v0, v1, v2 = T[1] - T[0], T[2] - T[0], np.array(loc[:]) - T[0]
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-14:
        l = np.array([1.0, 0, 0])
    else:
        lb = (d11 * d20 - d01 * d21) / den
        lc = (d00 * d21 - d01 * d20) / den
        l = np.clip(np.array([1 - lb - lc, lb, lc]), 0, 1)
        l /= l.sum()
    Wh[i] = l @ Wp[list(f)]
Wh /= np.maximum(Wh.sum(1, keepdims=True), 1e-8)
arm = chain("l")[0] + chain("r")[0]
# hands hang beside the thighs and heat leaks across; an arm is never bound to a leg, so leg heat does not count
legs = [names.index(nm) for nm in names if nm.split("_")[0] in ("thigh", "calf", "foot", "ball")]
Wh[:, legs] = 0
Wh /= np.maximum(Wh.sum(1, keepdims=True), 1e-8)
A = Wh[:, arm].sum(1)
# heat also spreads onto whatever touches the arm (a pack strap, a pouch on the hip). The arm is grown instead: from
# the surface right round the bones, out along the mesh's own edges (UV seams joined) over everything the heat gives
# to the arm, within reach of it. A pouch that only touches the hand is not joined to it, so it stays behind.
from collections import deque


def seg_dist(p, a, b):
    ab = b - a
    t = np.clip(((p - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
    return np.linalg.norm(p - (a + np.outer(t, ab)), axis=1)


key = {}
canon = np.array([key.setdefault(tuple(np.round(c / 0.0005).astype(int)), len(key)) for c in P])
ev = np.empty(len(me.edges) * 2, np.int64)
me.edges.foreach_get("vertices", ev)
ce = canon[ev.reshape(-1, 2)]
nbr = [[] for _ in range(len(key))]
for a_, b_ in ce:
    if a_ != b_:
        nbr[a_].append(b_)
        nbr[b_].append(a_)
grown = np.zeros(n, bool)
handzone = np.zeros(n, bool)
fade = np.zeros(n)
for s in "lr":
    segs = [(np.array(rig.pose.bones[f"{p_}_{s}"].head[:]), np.array(rig.pose.bones[f"{p_}_{s}"].tail[:]))
            for p_ in ("upperarm", "lowerarm")]
    segs.append((np.array(rig.pose.bones[f"hand_{s}"].head[:]), np.array(rig.pose.bones[f"middle_04_leaf_{s}"].tail[:])))
    d = np.min([seg_dist(P, a_, b_) for a_, b_ in segs], 0)
    share = Wh[:, chain(s)[0]].sum(1)
    ok_c = np.zeros(len(key), bool)
    seed_c = np.zeros(len(key), bool)
    back = P[:, 1] > rig.pose.bones[f"upperarm_{s}"].head.y + 0.08 * u  # behind the shoulders: a pack
    # a cloak hanging just behind the arm: more than --behind behind the nearest point of the arm bones
    near_pts = []
    for a_, b_ in segs:
        ab = b_ - a_
        t_ = np.clip(((P - a_) @ ab) / max(ab @ ab, 1e-12), 0, 1)
        near_pts.append(a_ + np.outer(t_, ab))
    dists = np.array([np.linalg.norm(P - q_, axis=1) for q_ in near_pts])
    near_y = np.choose(np.argmin(dists, 0), [q_[:, 1] for q_ in near_pts])
    back |= P[:, 1] - near_y > BEHIND * u
    # a bag hanging beside the upper arm can be joined to the sleeve: round the upper arm and forearm only a
    # sleeve's thickness follows (fading out over the last 4 cm of --reach from the bones), and --hand-reach round the hand
    d_arm = np.min([seg_dist(P, a_, b_) for a_, b_ in segs[:2]], 0)
    d_hand = seg_dist(P, *segs[2])
    keep = np.where(d_hand < d_arm, np.clip((HAND_REACH * u - d_hand) / (0.04 * u), 0, 1),
                    np.clip((REACH * u - d_arm) / (0.04 * u), 0, 1))
    ok = (share > GROW) & (keep > 0) & ~back  # the growth stops there, so what lies beyond is not dragged along
    np.logical_or.at(ok_c, canon, ok)
    np.logical_or.at(seed_c, canon, (share > 0.6) & (d < 0.05 * u))
    seen = seed_c & ok_c
    q = deque(np.nonzero(seen)[0])
    while q:
        x = q.popleft()
        for y in nbr[x]:
            if ok_c[y] and not seen[y]:
                seen[y] = True
                q.append(y)
    side = seen[canon] & ok
    fade = np.maximum(fade, keep * side)
    # round the hand: past the wrist, nearer the hand than the forearm
    wdir = segs[1][1] - segs[1][0]
    handzone |= (d_hand < d_arm) & (d_hand < HAND_REACH * u) & ((P - segs[2][0]) @ wdir > 0)
    print(f"arm {s}: {int(side.sum())} vertices grown from {int(seed_c.sum())} seeds")
    grown |= side
A = np.where(grown, A, 0) * fade
rest_part = W0f.copy()
rest_part[:, arm] = 0
rs = rest_part.sum(1, keepdims=True)
fallback = np.zeros(B, np.float32)
fallback[names.index("spine_03")] = 1
rest_part = np.where(rs > 1e-6, rest_part / np.maximum(rs, 1e-8), fallback)
# the head and neck were weighted by position in rig_sheet.py; leave them alone
headish = (W0[:, names.index("Head")] + W0[:, names.index("neck_01")]) > 0.5
A[headish] = 0
# a sheet hand rests on the thigh or a pouch and is joined to it; a vertex there half on the hand is pulled out into
# a spike as the hand moves (crab claws). With --hand, round the hand each vertex is all hand or not at all, and the
# faces that bridge the two are cut (below)
tear = np.zeros(n, bool)
if HAND:
    tear = handzone & (A > 0) & (A < 1)
    A[handzone] = (A[handzone] > 0.5).astype(A.dtype)
W = np.zeros((n, B), np.float32)
W[:, arm] = Wh[:, arm] * (A / np.maximum(Wh[:, arm].sum(1), 1e-8))[:, None]  # the arm share, spread as the heat has it
W += (1 - A)[:, None] * rest_part
order = np.argsort(-W, 1)[:, 4:]
np.put_along_axis(W, order, 0, 1)
W /= np.maximum(W.sum(1, keepdims=True), 1e-8)
for s in "lr":
    idx, _ = chain(s)
    old, new = W0f[:, idx].sum(1), W[:, idx].sum(1)
    print(f"arm {s}: {int((new > 0.5).sum())} vertices mostly on the arm (were {int((old > 0.5).sum())}); "
          f"hand {int((W[:, idx[3]] > 0.5).sum())} (were {int((W0f[:, idx[3]] > 0.5).sum())})")

# 4. back into the rig's rest pose through the new weights
M = np.einsum("vb,bij->vij", W, mats)
rest = np.einsum("vij,vj->vi", np.linalg.inv(M), np.c_[P, np.ones(n)])[:, :3]
inv_world = np.array(body.matrix_world.inverted())
rest = (inv_world @ np.c_[rest, np.ones(n)].T).T[:, :3]
me.vertices.foreach_set("co", rest.astype(np.float32).ravel())
me.update()
for g in list(body.vertex_groups):
    body.vertex_groups.remove(g)
for nm in names:
    body.vertex_groups.new(name=nm)
for b, nm in enumerate(names):
    idx = np.nonzero(W[:, b] > 0)[0]
    vg = body.vertex_groups[nm]
    for i in idx:
        vg.add([int(i)], float(W[i, b]), "REPLACE")

if HAND:
    import bmesh
    on = A > 0.5
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    cut = [f for f in bm.faces if all(handzone[v.index] for v in f.verts)
           and len({bool(on[v.index]) for v in f.verts}) > 1]
    bmesh.ops.delete(bm, geom=cut, context="FACES_ONLY")
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"hands: {len(cut)} faces joining a hand to the thigh or a pouch cut ({int(tear.sum())} vertices were split)")
bpy.data.objects.remove(proxy, do_unlink=True)
bpy.data.objects.remove(rig2, do_unlink=True)
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()
# the arm chains centred in the limbs: where the sheet's shoulders sit lower or further back than the old body's,
# the arms hang off their bones and swing wide of them. In the rest pose (arms along x) each 2 cm slice of the upper
# arm and forearm gives the middle of its outline in y and z; the chain, from the upper arm down, is moved by the
# median of those (moved, not turned, so the clips play the same) and the weapon with it
if WRIST or HAND:
    rw = (np.array(body.matrix_world) @ np.c_[rest, np.ones(n)].T).T[:, :3]
    shifts = {}
    for s in "lr":
        idx, _ = chain(s)
        on = W[:, idx[1]] + W[:, idx[2]] > 0.8
        sh_x = (rig.matrix_world @ rig.data.bones[f"upperarm_{s}"].head_local).x
        wr_x = (rig.matrix_world @ rig.data.bones[f"hand_{s}"].head_local).x
        mids = []
        for x0 in np.arange(min(sh_x, wr_x) + 0.06, max(sh_x, wr_x) - 0.02, 0.02):
            sl = on & (np.abs(rw[:, 0] - x0) < 0.01)
            if sl.sum() > 10:
                mids.append([(rw[sl, 1].max() + rw[sl, 1].min()) / 2, (rw[sl, 2].max() + rw[sl, 2].min()) / 2])
        b = rig.matrix_world @ rig.data.bones[f"upperarm_{s}"].head_local
        dy, dz = np.median(np.array(mids), 0) - np.array([b.y, b.z])
        shifts[s] = rig.matrix_world.inverted().to_3x3() @ Vector((0, dy, dz))
        print(f"arm {s}: chain moved {dy * 100:+.1f} cm in y, {dz * 100:+.1f} cm in z to the middle of the limb "
              f"({len(mids)} slices)")
    old_hand = rig.matrix_world @ rig.data.bones[weapon.parent_bone].head_local if weapon else None
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for s, d in shifts.items():
        b0 = rig.data.edit_bones[f"upperarm_{s}"]
        for b in [b0] + list(b0.children_recursive):
            b.head, b.tail = b.head + d, b.tail + d
    bpy.ops.object.mode_set(mode="OBJECT")
    if weapon:
        weapon.matrix_world = Matrix.Translation(rig.matrix_world @ rig.data.bones[weapon.parent_bone].head_local
                                                 - old_hand) @ weapon.matrix_world
    bpy.context.view_layer.update()
# the weapon was placed for the old body's open hand; with --hand it is slid across its own length (not along it,
# nor turned) so that its shaft runs through the middle of the sheet's fist: the far half of the hand, in the rest pose
if weapon and HAND:
    hb = names.index(weapon.parent_bone)
    wr = np.array((rig.matrix_world @ rig.data.bones[weapon.parent_bone].head_local)[:])
    rw = (np.array(body.matrix_world) @ np.c_[rest, np.ones(n)].T).T[:, :3]
    fist = (W[:, hb] > 0.6) & (np.linalg.norm(rw - wr, axis=1) > 0.4 * float(HAND))
    c = rw[fist].mean(0)
    wv = np.array([(weapon.matrix_world @ v.co)[:] for v in weapon.data.vertices])
    m = wv.mean(0)
    axis = np.linalg.svd(wv - m, full_matrices=False)[2][0]
    q = m + axis * ((c - m) @ axis)
    weapon.matrix_world = Matrix.Translation(Vector(c - q)) @ weapon.matrix_world
    print(f"weapon moved {np.linalg.norm(c - q) * 100:.1f} cm to run through the fist ({int(fist.sum())} vertices)")
# the Hunyuan surfaces are single sheets in places (cloaks, torn hems) with some faces turned inward; drawn one-sided
# those show as holes, so the body is drawn from both sides
for m in body.data.materials:
    m.use_backface_culling = False
for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.object.select_all(action="DESELECT")
for o in [rig, body] + ([weapon] if weapon else []):
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_yup=True,
                          use_selection=True, export_image_format="WEBP", export_skins=True,
                          export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
                          export_def_bones=False, export_apply=False, export_extras=True,
                          export_draco_mesh_compression_enable=True)
print(f"wrote {out_glb}: {os.path.getsize(out_glb) / 1e6:.1f} MB")
