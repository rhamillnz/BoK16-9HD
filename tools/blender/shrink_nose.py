"""Shrink a party member's nose in place (rest pose, skin weights and UVs untouched).

blender -b -P shrink_nose.py -- <in.glb> <out.glb> [--scale 0.9] [--center x,y,z] [--radii rx,ry,rz]

Vertices of the "body" mesh inside an ellipsoid round the nose are pulled toward an anchor
on the face behind the nose by (1 - scale); the pull fades to nothing between 1x and 1.6x
the radii, so cheeks, eyes and lip are left alone. Defaults fit Owyn.
"""
import bpy, sys, os
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
in_glb, out_glb = argv[0], argv[1]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


SCALE = float(opt("--scale", 0.9))
CENTER = np.array([float(v) for v in opt("--center", "0,-0.158,1.637").split(",")])
RADII = np.array([float(v) for v in opt("--radii", "0.034,0.032,0.040").split(",")])
ANCHOR = np.array([CENTER[0], float(opt("--face-y", -0.143)), CENTER[2]])  # face plane behind the nose

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(in_glb))
body = bpy.data.objects["body"]
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
weapon = bpy.data.objects.get("weapon")

me = body.data
n = len(me.vertices)
co = np.zeros(n * 3)
me.vertices.foreach_get("co", co)
co = co.reshape(-1, 3)
d = np.linalg.norm((co - CENTER) / RADII, axis=1)
t = np.clip((1.6 - d) / 0.6, 0, 1)
w = t * t * (3 - 2 * t)
w[co[:, 1] > ANCHOR[1] + 0.01] = 0  # nothing behind the face surface
co += (co - ANCHOR) * (SCALE - 1) * w[:, None]
me.vertices.foreach_set("co", co.ravel())
me.update()
print(f"nose x{SCALE}: moved {int((w > 0).sum())} vertices ({int((w > 0.99).sum())} fully)")

for tr in rig.animation_data.nla_tracks:
    tr.mute = False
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
