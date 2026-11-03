"""Close the seam under the knees of a model whose lower legs came from another (swap_legs.py).

blender -b -P fix_knees.py -- <in.glb> <out.glb> [--seam 0.50] [--drop 0.02] [--band 0.10]

swap_legs.py tucks the target's trouser hems over the donor's boot tops, but the two sides keep their own weights:
the hems still carry some pelvis (from rig_sheet.py's nearest-surface copy) and the boot tops are nearly all calf.
In a crouch the hem rides up with the hips, the boot stays with the shin, and the back of the knee opens into a
see-through gap. Here every leg vertex within --band of the seam (trousers and boots alike) gets the same weights,
a smooth thigh-to-calf blend by height, so hem and boot move as one; and the hem is let down by --drop so it
overlaps the boot top instead of just meeting it.
"""
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return float(argv[argv.index(name) + 1]) if name in argv else default


SEAM = opt("--seam", 0.50)
DROP = opt("--drop", 0.02)
BAND = opt("--band", 0.10)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(in_glb))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
body = bpy.data.objects["body"]
weapon = bpy.data.objects.get("weapon")
me = body.data
names = [g.name for g in body.vertex_groups]
n, B = len(me.vertices), len(names)
W = np.zeros((n, B), np.float32)
for v in me.vertices:
    for g in v.groups:
        W[v.index, g.group] = g.weight
co = np.array([v.co[:] for v in me.vertices])
bones = rig.data.bones


def seg(p, a, b):
    a, b = np.array(a[:]), np.array(b[:])
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(p - (a + np.outer(t, b - a)), axis=1)


# which vertices are the hem: the trousers' material, i.e. not the donor's
mat = np.zeros(n, int)
for p in me.polygons:
    for v in p.vertices:
        mat[v] = p.material_index
donor_mat = max(range(len(me.materials)), key=lambda i: (me.materials[i].name.endswith(".001"), -i))
done = np.zeros(n, bool)
for s in "lr":
    d = np.minimum(seg(co, bones[f"thigh_{s}"].head_local, bones[f"calf_{s}"].head_local),
                   seg(co, bones[f"calf_{s}"].head_local, bones[f"foot_{s}"].head_local))
    other = np.minimum(seg(co, bones[f"thigh_{'r' if s == 'l' else 'l'}"].head_local,
                           bones[f"calf_{'r' if s == 'l' else 'l'}"].head_local),
                       seg(co, bones[f"calf_{'r' if s == 'l' else 'l'}"].head_local,
                           bones[f"foot_{'r' if s == 'l' else 'l'}"].head_local))
    leg = (d < 0.11) & (d < other) & (np.abs(co[:, 2] - SEAM) < BAND)
    # the blend: all calf a little under the seam, all thigh BAND above it
    t = np.clip((SEAM + BAND - co[:, 2]) / (BAND + 0.02), 0, 1)
    calf = t * t * (3 - 2 * t)
    nw = np.zeros((n, B), np.float32)
    nw[:, names.index(f"calf_{s}")] = calf
    nw[:, names.index(f"thigh_{s}")] = 1 - calf
    # fade the new weights in over the band's outer 2 cm, so the trousers above keep theirs
    f = np.clip((BAND - np.abs(co[:, 2] - SEAM)) / 0.02, 0, 1)[:, None]
    W[leg] = (f * nw + (1 - f) * W)[leg]
    done |= leg
    # let the hem down over the boot top: the trousers' last 3 cm drop by up to DROP
    hem = leg & (mat != donor_mat) & (co[:, 2] < SEAM + 0.03)
    co[hem, 2] -= DROP * np.clip((SEAM + 0.03 - co[hem, 2]) / 0.03, 0, 1)
    print(f"{s}: {int(leg.sum())} seam vertices, {int(hem.sum())} hem vertices let down")
W /= np.maximum(W.sum(1, keepdims=True), 1e-8)
me.vertices.foreach_set("co", co.astype(np.float32).ravel())
me.update()
for g in list(body.vertex_groups):
    body.vertex_groups.remove(g)
for nm in names:
    body.vertex_groups.new(name=nm)
for b, nm in enumerate(names):
    vg = body.vertex_groups[nm]
    for i in np.nonzero(W[:, b] > 0)[0]:
        vg.add([int(i)], float(W[i, b]), "REPLACE")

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
print(f"wrote {out_glb}")
