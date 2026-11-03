"""Re-weight a rigged sheet character's cloak or skirt below the hips so the legs neither pass through it nor drag it.

blender -b -P fix_cloak.py -- <in.glb> <out.glb> [--follow 0.45] [--leg 0.075] [--behind 0.05]

rig_sheet.py puts cloth that hangs 4-12 cm clear of a leg on the pelvis alone, and anything closer on the nearest
leg bone. So a cloak hanging straight from the hips stays put while the thighs swing through it, and the parts that
brush the backs of the legs are glued to the thighs and calves and fold up with them like trousers.

Here, below the hips, anything off the legs (further than --leg from the thigh and shin bones, or more than --behind
behind them: a cloak brushing the back of the calves) is cloth. Cloth follows the pelvis, plus a share of its own
side's thigh that grows from nothing at the hips to --follow at the ground: the hem swings out of the way of a
stepping leg, and the middle of the back, between the legs, stays with the hips. It fades in over 3 cm, so the
trousers keep their own weights. The mesh itself is not moved.
"""
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


FOLLOW = float(opt("--follow", 0.45))
LEG = float(opt("--leg", 0.075))
BEHIND = float(opt("--behind", 0.05))
FRONT = float(opt("--front", 0.0))  # how far in front of the hip line the cloak reaches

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
u = (co[:, 2].max() - co[:, 2].min()) / 1.8
bones = rig.data.bones


def seg(p, a, b):
    a, b = np.array(a[:]), np.array(b[:])
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    q = a + np.outer(t, b - a)
    return np.linalg.norm(p - q, axis=1), q


hip_z = bones["pelvis"].head_local.z
ankle_z = max(bones["foot_l"].head_local.z, bones["foot_r"].head_local.z)
on_leg = np.zeros(n)
for s in "lr":
    d1, q1 = seg(co, bones[f"thigh_{s}"].head_local, bones[f"calf_{s}"].head_local)
    d2, q2 = seg(co, bones[f"calf_{s}"].head_local, bones[f"foot_{s}"].head_local)
    d, q = np.where(d1 < d2, d1, d2), np.where((d1 < d2)[:, None], q1, q2)
    off = np.clip((d - LEG * u) / (0.03 * u), 0, 1)
    behind = np.clip((co[:, 1] - q[:, 1] - BEHIND * u) / (0.03 * u), 0, 1)  # the front of the model is -y
    on_leg = np.maximum(on_leg, 1 - np.maximum(off, behind))
cloth = 1 - on_leg
# only below the hips, above the feet, and not the arms or anything already on the upper body
below = np.clip((hip_z - co[:, 2]) / (0.06 * u), 0, 1) * (co[:, 2] > ankle_z + 0.03 * u)
upper = [names.index(nm) for nm in names if nm.split("_")[0] in
         ("clavicle", "upperarm", "lowerarm", "hand", "index", "middle", "ring", "pinky", "thumb", "neck", "Head",
          "spine")]
cloth *= below * (W[:, upper].sum(1) < 0.5)
# a cloak hangs at the back and sides; what hangs in front of the hips (a scabbard, pouches, an open coat's front)
# keeps its weights, fading in over --front-fade from the hip line
front = np.clip((co[:, 1] - bones["pelvis"].head_local.y + FRONT * u) / (0.04 * u), 0, 1)
cloth *= front
# share of its own side's thigh: nothing at the hips, FOLLOW at the ground; across the middle both thighs
drop = np.clip((hip_z - co[:, 2]) / (hip_z - ankle_z), 0, 1)
share = FOLLOW * drop
side_l = np.clip(0.5 + co[:, 0] / (0.08 * u), 0, 1)  # the model's left is +x
cw = np.zeros((n, B), np.float32)
cw[:, names.index("pelvis")] = 1 - share
cw[:, names.index("thigh_l")] = share * side_l
cw[:, names.index("thigh_r")] = share * (1 - side_l)
W = (1 - cloth)[:, None] * W + cloth[:, None] * cw
order = np.argsort(-W, 1)[:, 4:]
np.put_along_axis(W, order, 0, 1)
W /= np.maximum(W.sum(1, keepdims=True), 1e-8)
print(f"cloth below the hips: {int((cloth > 0.5).sum())} vertices (of {n})")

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
