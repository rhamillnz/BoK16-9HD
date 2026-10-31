"""Clay renders of a mesh file from the front, side and three-quarter views, in one strip.

blender --background --python preview_mesh.py -- mesh.glb|obj|ply out.png [--yaw-fix DEG]
The mesh is centred and scaled; its front is assumed to face -Y after import (glTF +Z forward
becomes -Y in Blender). --yaw-fix rotates it about Z first if it faces elsewhere.
"""
import sys, math
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
yaw = float(argv[argv.index("--yaw-fix") + 1]) if "--yaw-fix" in argv else 0.0
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = src.lower().rsplit(".", 1)[-1]
if ext in ("glb", "gltf"):
    bpy.ops.import_scene.gltf(filepath=src)
elif ext == "obj":
    bpy.ops.wm.obj_import(filepath=src)
elif ext == "ply":
    bpy.ops.wm.ply_import(filepath=src)
obs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in obs:
    o.select_set(True)
bpy.context.view_layer.objects.active = obs[0]
if len(obs) > 1:
    bpy.ops.object.join()
ob = bpy.context.object
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
ob.rotation_euler.z = math.radians(yaw)
bpy.ops.object.transform_apply(rotation=True)
pts = [ob.matrix_world @ v.co for v in ob.data.vertices]
lo = Vector([min(p[i] for p in pts) for i in range(3)])
hi = Vector([max(p[i] for p in pts) for i in range(3)])
size = max(hi - lo)
ob.location = -(lo + hi) / 2
for p in ob.data.polygons:
    p.use_smooth = True
mat = bpy.data.materials.new("clay")
mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.6, 0.55, 0.5, 1)
mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6
ob.data.materials.clear()
ob.data.materials.append(mat)
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x = sc.render.resolution_y = 600
sc.world = bpy.data.worlds.new("w")
sc.world.color = (0.25, 0.25, 0.27)
for rot, e in (((math.radians(50), 0, math.radians(-30)), 3.0), ((math.radians(60), 0, math.radians(120)), 1.0)):
    l = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    l.data.energy = e
    l.rotation_euler = rot
    sc.collection.objects.link(l)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.type = "ORTHO"
cam.data.ortho_scale = size * 1.1
sc.collection.objects.link(cam)
sc.camera = cam
frames = []
for name, ang in (("front", 0), ("side", 90), ("tq", 35)):
    a = math.radians(ang)
    cam.location = (size * 3 * math.sin(a), -size * 3 * math.cos(a), 0)
    cam.rotation_euler = (math.radians(90), 0, a)
    p = out.replace(".png", f"_{name}.png")
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    frames.append(p)
imgs = [bpy.data.images.load(p) for p in frames]
w = 600
strip = bpy.data.images.new("strip", w * len(imgs), w)
px = [0.0] * (w * len(imgs) * w * 4)
for k, im in enumerate(imgs):
    src_px = list(im.pixels)
    for y in range(w):
        row = src_px[y * w * 4:(y + 1) * w * 4]
        start = (y * w * len(imgs) + k * w) * 4
        px[start:start + w * 4] = row
strip.pixels = px
strip.filepath_raw = out
strip.file_format = "PNG"
strip.save()
print("wrote", out)
