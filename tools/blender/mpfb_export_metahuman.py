"""Export an MPFB character build for MetaHuman conforming in Unreal.

blender --background <character>.blend --python tools/blender/mpfb_export_metahuman.py -- <out dir>

Writes to <out dir>:
  body.json      the unclothed body in the A pose (shape keys applied, helper geometry removed) in Unreal
                 coordinates: centimetres, X right, Y forward from the character's face, Z up (Blender y flipped)
  portrait.png   a front face render for MetaHuman's landmark tracker, plus portrait.json with its camera
  garments.fbx   the clothes in the A pose (no cloak or weapons, which are built for the arms-down pose)
  body.fbx       the unclothed A-pose body as a mesh (the conform needs a mesh asset for its target slot)
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
os.makedirs(OUT, exist_ok=True)
GARMENTS = ("doublet", "trousers", "boots", "gloves", "jerkin", "belt", "pauldrons", "bracers")

body = next(o for o in bpy.data.objects if o.name.endswith(".body"))
rig = body.parent

# Rest pose for everything that follows.
for pb in rig.pose.bones:
    pb.matrix_basis.identity()
bpy.context.view_layer.update()


def to_ue(v):
    return [v.x * 100.0, -v.y * 100.0, v.z * 100.0]


# ---- body.json ----
saved = [(m, m.show_viewport) for m in body.modifiers]
for m, _ in saved:
    m.show_viewport = m.type == "MASK" and m.name == "Hide helpers"
dg = bpy.context.evaluated_depsgraph_get()
mesh = bpy.data.meshes.new_from_object(body.evaluated_get(dg), depsgraph=dg)
for m, vis in saved:
    m.show_viewport = vis
bm = bmesh.new()
bm.from_mesh(mesh)
bmesh.ops.triangulate(bm, faces=bm.faces)
bm.verts.index_update()
verts = [to_ue(v.co) for v in bm.verts]
# Mirroring Y flips handedness, so reverse each triangle to keep the normals pointing out.
tris = [i for f in bm.faces for i in (f.verts[0].index, f.verts[2].index, f.verts[1].index)]
bm.free()
json.dump({"vertices": verts, "triangles": tris}, open(os.path.join(OUT, "body.json"), "w"))
zs = [v[2] for v in verts]
print(f"EXPORT body: {len(verts)} verts, {len(tris) // 3} tris, height {max(zs) - min(zs):.1f} cm")

# ---- portrait ----
sc = bpy.context.scene
hide = [o for o in bpy.data.objects if o.type in ("MESH", "CURVES", "CURVE") and
        (o.name in GARMENTS or o.name in ("cloak", "rapier", "dagger", "moustache", "Plane"))]
for o in hide:
    o.hide_render = True
head_z = (rig.matrix_world @ rig.data.bones["head"].head_local).z - 0.005
cam_data = bpy.data.cameras.new("portrait")
cam_data.sensor_fit = "HORIZONTAL"
cam_data.lens = 85.0
cam = bpy.data.objects.new("portrait", cam_data)
sc.collection.objects.link(cam)
dist = 1.0
cam.location = Vector((0.0, -dist, head_z))
cam.rotation_euler = (math.radians(90), 0, 0)  # looking along +Y at the face
sc.camera = cam
for l in [o for o in bpy.data.objects if o.type == "LIGHT"]:
    l.data.energy *= 0.8
sc.render.resolution_x = sc.render.resolution_y = 1024
sc.render.film_transparent = False
sc.render.filepath = os.path.join(OUT, "portrait.png")
bpy.ops.render.render(write_still=True)
fov = math.degrees(2 * math.atan(cam_data.sensor_width / 2 / cam_data.lens))
json.dump({"location": to_ue(cam.location), "rotation": {"pitch": 0.0, "yaw": -90.0, "roll": 0.0},
           "fov": fov, "width": 1024, "height": 1024}, open(os.path.join(OUT, "portrait.json"), "w"), indent=1)
print(f"EXPORT portrait: camera {to_ue(cam.location)}, fov {fov:.2f}")

# ---- garments.fbx (A pose, modifiers applied except the armature) ----
bpy.ops.object.select_all(action="DESELECT")
for name in GARMENTS:
    o = bpy.data.objects.get(name)
    if o:
        o.hide_render = False
        o.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "garments.fbx"), use_selection=True,
                         use_mesh_modifiers=True, object_types={"MESH"}, add_leaf_bones=False,
                         apply_scale_options="FBX_SCALE_UNITS", mesh_smooth_type="FACE")
print("EXPORT garments.fbx")

# ---- body.fbx (the same unclothed A-pose body, as a mesh asset for the conform's target-mesh slot) ----
for m in body.modifiers:
    m.show_viewport = m.type == "ARMATURE" or (m.type == "MASK" and m.name == "Hide helpers")
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "body.fbx"), use_selection=True, use_mesh_modifiers=True,
                         object_types={"MESH"}, add_leaf_bones=False, apply_scale_options="FBX_SCALE_UNITS",
                         mesh_smooth_type="FACE")
print("EXPORT body.fbx")
