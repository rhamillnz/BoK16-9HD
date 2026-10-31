"""Line a reference head (from the turnaround sheet) up with a MetaHuman face, for Unreal's mesh conform.

blender --background --python mh_ref_head.py -- <mh_body dir with Face.fbx> <char ref/head dir> <out dir>

- imports Face.fbx the way mh_outfit.py does (default FBX axes, importer empties baked in), so whatever is
  exported back with the same settings lands in the same place in Unreal
- finds MediaPipe landmarks on a front render of the MetaHuman face and on the sheet photo, and moves the
  reference head onto the MetaHuman face with the similarity transform between them
- keeps only the face, forehead and ears (drops hair above the hairline, the hood and neck), and exports
  out/ref_head_mh.fbx plus out/ref_head_mh.png (a check render) and out/ref_head_mh.json (fit numbers)
"""
import json
import math
import os
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import face_fit  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
BODY, REF, OUT = (os.path.abspath(a) for a in argv[:3])
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=os.path.join(BODY, "Face.fbx"))
bpy.context.view_layer.update()
face = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("FaceMesh"))
for ob in [o for o in bpy.data.objects if o.type in ("MESH", "ARMATURE")]:
    mw = ob.matrix_world.copy()
    ob.parent = None
    ob.matrix_world = mw
for ob in [o for o in bpy.data.objects if o.type == "EMPTY"]:
    bpy.data.objects.remove(ob, do_unlink=True)
for m in list(face.modifiers):
    face.modifiers.remove(m)
bpy.ops.object.select_all(action="DESELECT")
face.select_set(True)
bpy.context.view_layer.objects.active = face
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for ob in [o for o in bpy.data.objects if o is not face]:
    bpy.data.objects.remove(ob, do_unlink=True)
mco = np.array([v.co[:] for v in face.data.vertices])
print("MH face bbox", mco.min(0).round(3), mco.max(0).round(3))

top = mco[:, 2].max()
upper = mco[mco[:, 2] > top - 0.15]
fwd = -1.0  # the reference looks toward -y; if no face shows from that side the MetaHuman is turned round
mat = bpy.data.materials.new("skin")
mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.55, 0.45, 1)
mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.5
face.data.materials.clear()
face.data.materials.append(mat)
for p in face.data.polygons:
    p.use_smooth = True

centre = Vector((float(np.median(upper[:, 0])), 0.0, float(top - 0.1)))
size = 0.3
img = os.path.join(OUT, "mh_front.png")
face_fit.render_front([face], centre, size, img)
try:
    mlm = face_fit.run_landmarks(img, img.replace(".png", ".json"))
except RuntimeError:
    fwd = 1.0
    face.data.transform(Matrix.Rotation(math.pi, 4, "Z"))
    mco = np.array([v.co[:] for v in face.data.vertices])
    face_fit.render_front([face], centre, size, img)
    mlm = face_fit.run_landmarks(img, img.replace(".png", ".json"))
print("MH face looks toward", "-y" if fwd < 0 else "+y")
tris = [tuple(p.vertices) for p in face.data.polygons]
bvh = BVHTree.FromPolygons([Vector(c) for c in mco], tris)
w_px = mlm["size"][0]


def mh_point(u, v):
    x = centre.x + (u / w_px - 0.5) * size
    z = centre.z + (0.5 - v / w_px) * size
    hit = bvh.ray_cast(Vector((x, -5.0, z)), Vector((0, 1, 0)))
    return None if hit[0] is None else np.array(hit[0][:])


# reference head and its landmarks
align = json.load(open(os.path.join(REF, "align.json")))
ref_lm = json.load(open(os.path.join(REF, "landmarks_front.json")))
with bpy.data.libraries.load(os.path.join(REF, "head_clean.blend")) as (src, dst):
    dst.objects = ["ref_head"]
ref = dst.objects[0]
bpy.context.scene.collection.objects.link(ref)
rco = np.array([v.co[:] for v in ref.data.vertices])
rbvh = BVHTree.FromPolygons([Vector(c) for c in rco], [tuple(p.vertices) for p in ref.data.polygons])
fa = align["front"]


def ref_point(u, v):
    x, z = (u - fa["u0"]) * fa["scale"], (fa["v0"] - v) * fa["scale"]
    hit = rbvh.ray_cast(Vector((x, -5.0, z)), Vector((0, 1, 0)))
    return None if hit[0] is None else np.array(hit[0][:])


oval = set(ref_lm["oval"])
pairs = []
for i in range(468):
    if i in oval:
        continue
    a, b = ref_point(*ref_lm["points"][i][:2]), mh_point(*mlm["points"][i][:2])
    if a is not None and b is not None:
        pairs.append((i, a, b))
src = np.array([a for _, a, _ in pairs])
dstp = np.array([b for _, _, b in pairs])
s, r, t = face_fit.umeyama(src, dstp)
err = np.linalg.norm(s * src @ r.T + t - dstp, axis=1)
print(f"aligned on {len(pairs)} landmarks: scale {s:.4f}, rms {1000 * math.sqrt((err ** 2).mean()):.1f} mm")
M = Matrix.Identity(4)
for i in range(3):
    for j in range(3):
        M[i][j] = s * r[i, j]
    M[i][3] = t[i]
ref.data.transform(M)
rco = np.array([v.co[:] for v in ref.data.vertices])

# A portrait of the lined-up head in its photo colours, with the camera written in Unreal's coordinates
# (Unreal = 100 * (x, -y, z) for this FBX round trip): Unreal's face tracker reads it to align the solve.
pm = bpy.data.materials.new("photo_emit")
pm.use_nodes = True
pn = pm.node_tree
for n in list(pn.nodes):
    if n.type != "OUTPUT_MATERIAL":
        pn.nodes.remove(n)
vc = pn.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "photo"
em = pn.nodes.new("ShaderNodeEmission")
pn.links.new(vc.outputs["Color"], em.inputs["Color"])
pn.links.new(em.outputs[0], pn.nodes["Material Output"].inputs["Surface"])
ref.data.materials.clear(); ref.data.materials.append(pm)
face.hide_render = True
sc = bpy.context.scene
cam = bpy.data.objects.new("portrait", bpy.data.cameras.new("portrait"))
fov = 25.0
cam.data.sensor_fit = "HORIZONTAL"
cam.data.angle = math.radians(fov)
eye_z = float(np.mean([mh_point(*mlm["points"][i][:2])[2] for i in (33, 263) if mh_point(*mlm["points"][i][:2]) is not None]))
dist = 0.75
cam.location = (float(centre.x), -dist, eye_z - 0.02)
cam.rotation_euler = (math.radians(90), 0, 0)
sc.collection.objects.link(cam)
sc.camera = cam
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x = sc.render.resolution_y = 1024
sc.world = sc.world or bpy.data.worlds.new("w")
sc.world.color = (0.5, 0.5, 0.5)
sc.view_settings.view_transform = "Standard"
sc.render.filepath = os.path.join(OUT, "portrait.png")
bpy.ops.render.render(write_still=True)
loc = [100 * cam.location.x, -100 * cam.location.y, 100 * cam.location.z]
yaw = -90.0  # looking along Blender +y is looking along Unreal -y
if fwd > 0:
    loc, yaw = [-loc[0], -loc[1], loc[2]], 90.0
json.dump({"location": loc, "rotation": {"pitch": 0.0, "yaw": yaw, "roll": 0.0}, "fov": fov, "size": [1024, 1024]},
          open(os.path.join(OUT, "portrait.json"), "w"), indent=1)
bpy.data.objects.remove(cam, do_unlink=True)
face.hide_render = False

# keep the face, forehead and ears: below the hairline, above the chin, in front of the back of the ears
def lm_mh(idx):
    pts = [mh_point(*mlm["points"][i][:2]) for i in idx]
    return np.array([p for p in pts if p is not None])

ov = lm_mh(sorted(oval))
hair_z = ov[:, 2].max() + 0.005
chin_z = ov[:, 2].min() - 0.01
ear_back_y = ov[:, 1].max() + 0.06
keep = (rco[:, 2] < hair_z) & (rco[:, 2] > chin_z) & (rco[:, 1] < ear_back_y)
bm = bmesh.new()
bm.from_mesh(ref.data)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep[v.index]], context="VERTS")
bm.to_mesh(ref.data)
bm.free()
print(f"kept {len(ref.data.vertices)} verts between z {chin_z:.3f} and {hair_z:.3f}")

face_fit.render_front([ref, face], centre, size, os.path.join(OUT, "ref_head_mh.png"))
if fwd > 0:  # back to the MetaHuman's own facing
    for ob in (ref,):
        ob.data.transform(Matrix.Rotation(math.pi, 4, "Z"))
ref.data.materials.clear()
ref.name = "SM_RefHead"
bpy.data.objects.remove(face, do_unlink=True)
bpy.ops.object.select_all(action="DESELECT")
ref.select_set(True)
bpy.context.view_layer.objects.active = ref
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "ref_head_mh.fbx"), use_selection=True, object_types={"MESH"},
                         mesh_smooth_type="FACE", apply_scale_options="FBX_SCALE_NONE", global_scale=1.0,
                         bake_anim=False)
json.dump({"scale": s, "pairs": len(pairs), "rms_mm": float(1000 * math.sqrt((err ** 2).mean())),
           "faces_plus_y": fwd > 0, "hair_z": hair_z, "chin_z": chin_z}, open(os.path.join(OUT, "ref_head_mh.json"), "w"))
print("DONE", os.path.join(OUT, "ref_head_mh.fbx"))
