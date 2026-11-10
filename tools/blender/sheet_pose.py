"""Recover a rigged sheet character's own shape (the sheet's A-pose) and the rig pose that gives it, for its current
build, so later steps can work where the shell has the shape it was generated in.

blender -b -P sheet_pose.py -- <first_rig.glb> <angles L,R> <current.glb> <out.npz>

<first_rig.glb> is the character as rig_sheet.py left it (before fix_arms.py), and <angles> the arm angles rig_sheet.py
printed (fix_arms.py's --sheet-angles): turning that rig's upper arms up by them (rig_sheet.py's flipped turn) gives
the sheet mesh back exactly. <current.glb> is the same mesh after later fixes, which moved its rest shape and weights
(and Draco stored its vertices in another order: they are matched by UV and material). The rig pose that takes the
current rest shape to the sheet shape is fitted bone by bone (a rigid fit of the vertices that bone carries alone);
a bone with too few such vertices takes its parent's move. Writes sheet (the sheet shape in the current vertex order,
in the rig's space), mats (names and 4x4 pose matrices, armature space, posed @ rest^-1), and the fit errors.
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
first, angles, current, out = argv[0], [math.radians(float(a)) for a in argv[1].split(",")], argv[2], argv[3]


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = bpy.data.objects["body"]
    for t in rig.animation_data.nla_tracks:
        t.mute = True
    rig.animation_data.action = None
    for pb in rig.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    me = body.data
    uv = np.zeros((len(me.vertices), 2))
    mat = np.zeros(len(me.vertices), int)
    for p in me.polygons:
        for li in p.loop_indices:
            vi = me.loops[li].vertex_index
            uv[vi] = me.uv_layers[0].data[li].uv
            mat[vi] = p.material_index
    return rig, body, uv, mat


def posed(o):
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    c = np.empty(len(m.vertices) * 3)
    m.vertices.foreach_get("co", c)
    e.to_mesh_clear()
    # in the rig's own space (a rig can be scaled: Gorath's is 1.07), where the bones' rest matrices are
    rel = np.array(rig.matrix_world.inverted() @ o.matrix_world)
    return c.reshape(-1, 3) @ rel[:3, :3].T + rel[:3, 3]


# the sheet shape, from the first rig
rig, body, uv0, mat0 = load(first)
co0 = np.array([v.co[:] for v in body.data.vertices])
for side, a in zip("lr", angles):
    sx = 1 if side == "l" else -1
    pb = rig.pose.bones[f"upperarm_{side}"]
    rest = pb.bone.matrix_local
    R = Matrix.Rotation(-sx * a, 4, "Y")
    pb.matrix_basis = rest.inverted() @ Matrix.Translation(rest.to_translation()) @ R \
        @ Matrix.Translation(-rest.to_translation()) @ rest
bpy.context.view_layer.update()
sheet0 = posed(body)

# the current build, matched vertex for vertex
rig, body, uv1, mat1 = load(current)
co1 = np.array([v.co[:] for v in body.data.vertices])
names = [g.name for g in body.vertex_groups]
W = np.zeros((len(co1), len(names)))
for v in body.data.vertices:
    for g in v.groups:
        W[v.index, g.group] = g.weight
idx = np.full(len(co1), -1)
err = np.zeros(len(co1))
for m in np.unique(mat1):
    src = np.nonzero(mat0 == m)[0]
    kd = KDTree(len(src))
    for k, i in enumerate(src):
        kd.insert((uv0[i, 0], uv0[i, 1], 0.0), k)
    kd.balance()
    for i in np.nonzero(mat1 == m)[0]:
        # vertices sharing a UV (rare) are told apart by where they are in the rest pose
        hits = kd.find_n((uv1[i, 0], uv1[i, 1], 0.0), 4)
        best = min(hits, key=lambda h: (round(h[2], 5), np.linalg.norm(co0[src[h[1]]] - co1[i])))
        idx[i], err[i] = src[best[1]], best[2]
print(f"matched by UV: median {np.median(err):.1e}, worst {err.max():.1e}; "
      f"{len(np.unique(idx))} distinct of {len(co1)}")
sheet = sheet0[idx]

# the rig pose, bone by bone
mats = {}
bones = rig.data.bones


def kabsch(A, B):
    ca, cb = A.mean(0), B.mean(0)
    U, _, Vt = np.linalg.svd((A - ca).T @ (B - cb))
    D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, cb - R @ ca
    return M


def walk(b):
    j = names.index(b.name) if b.name in names else None
    sel = W[:, j] > 0.97 if j is not None else np.zeros(len(co1), bool)
    if sel.sum() >= 12:
        M = kabsch(co1[sel], sheet[sel])
        e = np.linalg.norm((co1[sel] @ M[:3, :3].T + M[:3, 3]) - sheet[sel], axis=1)
        print(f"{b.name}: {int(sel.sum())} vertices, fit within {np.median(e) * 1000:.1f} mm (median)")
    else:
        M = mats[b.parent.name] if b.parent else np.eye(4)
    mats[b.name] = M
    for c in b.children:
        walk(c)


for b in bones:
    if b.parent is None:
        walk(b)
np.savez(out, sheet=sheet, names=np.array(list(mats)), mats=np.array(list(mats.values())))
print(f"wrote {out}")
