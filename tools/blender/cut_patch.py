"""Cut a stray piece out of a rigged model's body mesh: the vertices inside a polygon drawn on the back or front
view (x, z in metres, rest pose) and within a depth range are deleted with their faces.

blender -b -P cut_patch.py -- <in.glb> <out.glb> --poly x,z;x,z;... [--y lo,hi] [--keep-line x,z;x,z;w]

--keep-line keeps a band (half-width w metres) round a line through the cut, e.g. a bowstring that crosses it.
Used for the flat, jagged fin Hunyuan3D grew under the left limb of Gorath's crossbow.
"""
import os
import sys

import bmesh
import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


poly = np.array([[float(c) for c in p.split(",")] for p in opt("--poly", "").split(";")])
y_lo, y_hi = (float(v) for v in opt("--y", "-9,9").split(","))
keep = opt("--keep-line", None)


def inside(pts, pg):
    """Even-odd point-in-polygon for many points."""
    res = np.zeros(len(pts), bool)
    x, y = pts[:, 0], pts[:, 1]
    for (x0, y0), (x1, y1) in zip(pg, np.roll(pg, -1, 0)):
        cross = (y0 > y) != (y1 > y)
        xi = x0 + (y - y0) * (x1 - x0) / np.where(y1 != y0, y1 - y0, 1e-12)
        res ^= cross & (x < xi)
    return res


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(in_glb))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
body = bpy.data.objects["body"]
weapon = bpy.data.objects.get("weapon")
co = np.array([v.co[:] for v in body.data.vertices])
cut = inside(co[:, [0, 2]], poly) & (co[:, 1] > y_lo) & (co[:, 1] < y_hi)
if keep:
    a, b, w = keep.split(";")
    a, b, w = np.array([float(c) for c in a.split(",")]), np.array([float(c) for c in b.split(",")]), float(w)
    p = co[:, [0, 2]]
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    cut &= np.linalg.norm(p - (a + np.outer(t, b - a)), axis=1) > w
bm = bmesh.new()
bm.from_mesh(body.data)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(cut)[0]], context="VERTS")
bm.to_mesh(body.data)
bm.free()
print(f"cut {int(cut.sum())} vertices")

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
