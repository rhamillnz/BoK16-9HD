"""Move a rigged sheet character's leg bones into the middle of its legs.

blender -b -P fix_legs.py -- <in.glb> <out.glb> [--shift x,y] [--back 0.15] [--neck a,b]

The party rig's legs are the base character's. A sheet character's legs can stand somewhere else: Owyn's (Locklear's
borrowed lower legs, on his own thighs) are 2-3 cm wider apart and 5-7 cm further forward, so the bones run down the
backs of his shins and the knees bend round the back of the leg. Here each side's leg is sliced at the knee and the
ankle (vertices that are all leg weight), the middle of each slice is found (3rd-97th percentile box, then --back of
its depth towards the back, where the joint sits), and the whole leg chain (thigh and everything under it) is moved
by the average offset, the same on both sides (mirrored). Moving the chain as one keeps every bone's rest direction,
so the clips play exactly as before; only the pivots move into the legs. --shift x,y sets the move (metres, the
model's left side; the right side is mirrored) instead of measuring it. The mesh and its weights are unchanged.

--neck a,b does the same for a sheet character with a longer neck than the rig's (Gorath's head stands 11 cm higher
than the others' on the same spine): the neck and everything on it go up a metres, and the head b metres more, so the
head turns about its own neck and not about the middle of the throat.
"""
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


BACK = float(opt("--back", 0.15))
SHIFT = opt("--shift", None)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(in_glb))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
body = bpy.data.objects["body"]
weapon = bpy.data.objects.get("weapon")
me = body.data
names = [g.name for g in body.vertex_groups]
co = np.array([v.co[:] for v in me.vertices])
W = np.zeros((len(co), len(names)))
for v in me.vertices:
    for g in v.groups:
        W[v.index, g.group] = g.weight
bones = rig.data.bones


def middle(s, z, half=0.02):
    leg = W[:, [names.index(f"{b}_{s}") for b in ("thigh", "calf", "foot", "ball") if f"{b}_{s}" in names]].sum(1)
    m = (np.abs(co[:, 2] - z) < half) & (leg > 0.8)
    x0, x1 = np.percentile(co[m, 0], [3, 97])
    y0, y1 = np.percentile(co[m, 1], [3, 97])
    return np.array([(x0 + x1) / 2, (y0 + y1) / 2 + BACK * (y1 - y0)]), int(m.sum())  # the back is +y


if SHIFT:
    d = np.array([float(c) for c in SHIFT.split(",")])
else:
    offs = []
    for s, sg in (("l", 1), ("r", -1)):
        for joint in ("calf", "foot"):
            h = bones[f"{joint}_{s}"].head_local
            mid, cnt = middle(s, h.z + (0.03 if joint == "foot" else 0))
            off = mid - np.array([h.x, h.y])
            print(f"{joint}_{s} head at ({h.x:.3f}, {h.y:.3f}): leg middle ({mid[0]:.3f}, {mid[1]:.3f}) "
                  f"from {cnt} vertices")
            offs.append(off * [sg, 1])
    d = np.mean(offs, 0)
print(f"leg chains moved {d[0] * 100:+.1f} cm out, {d[1] * 100:+.1f} cm back (left side; right mirrored)")

bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = rig.data.edit_bones


def chain(b):
    yield b
    for c in b.children:
        yield from chain(c)


for s, sg in (("l", 1), ("r", -1)):
    v = Vector((d[0] * sg, d[1], 0))
    eb[f"thigh_{s}"].use_connect = False
    for b in chain(eb[f"thigh_{s}"]):
        b.head += v
        b.tail += v
NECK = opt("--neck", None)
if NECK:
    a_, b_ = (float(x) for x in NECK.split(","))
    eb["neck_01"].use_connect = False
    eb["Head"].use_connect = False
    for nm, dz in (("neck_01", a_), ("Head", b_)):
        for b in chain(eb[nm]):
            b.head.z += dz
            b.tail.z += dz
    print(f"neck moved up {a_ * 100:.1f} cm, the head {(a_ + b_) * 100:.1f} cm")
bpy.ops.object.mode_set(mode="OBJECT")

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
