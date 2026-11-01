"""Studio renders of a sheet-built character (ref_body.py's body_painted.blend) at the review page's five views.

blender --background --python render_sheet3d.py -- <body_painted.blend> <out dir> <name> <height m>

The mesh is scaled to the given height, stood on the floor and lit softly: the texture already carries the sheet's
own shading, so the lights only add shape. Writes <name>_{front,three_quarter,side,back,head}.png.
"""
import sys, os, math
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out, name, height = argv[0], argv[1], argv[2], float(argv[3])
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=src)
ob = bpy.data.objects["ref_body"]
co = np.array([v.co[:] for v in ob.data.vertices])
lo, hi = co.min(0), co.max(0)
s = height / (hi[2] - lo[2])
# centre on the head and body, not the bounding box (packs, staffs and cloaks push that sideways)
headv = co[co[:, 2] > hi[2] - 0.13 * (hi[2] - lo[2])]
cx, cy = float(np.median(headv[:, 0])), float(np.median(headv[:, 1]))
face_z = (float(np.median(headv[:, 2])) - lo[2]) * s
ob.scale = (s, s, s)
ob.location = (-cx * s, -cy * s, -lo[2] * s)
for o in [o for o in bpy.data.objects if o is not ob]:
    bpy.data.objects.remove(o, do_unlink=True)
EMIT = float(argv[argv.index("--emit") + 1]) if "--emit" in argv else 0.25
if "--smooth" in argv:  # calm the generated surface's lumps: the photo paint already carries the shading
    sm = ob.modifiers.new("smooth", "LAPLACIANSMOOTH")
    sm.iterations = int(argv[argv.index("--smooth") + 1]); sm.lambda_factor = 0.5; sm.use_volume_preserve = True
for mat in ob.data.materials:
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Emission Strength"].default_value = EMIT
    b.inputs["Roughness"].default_value = 0.75

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 48
sc.cycles.use_denoising = True
sc.view_settings.view_transform = "Standard"
sc.world = bpy.data.worlds.new("w")
sc.world.use_nodes = True
sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.16, 0.16, 0.17, 1)
sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
bpy.ops.mesh.primitive_plane_add(size=30)
floor = bpy.context.object
fm = bpy.data.materials.new("floor"); fm.use_nodes = True
fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.32, 0.32, 0.33, 1)
floor.data.materials.append(fm)


def area(nm, loc, power, size, color=(1, 1, 1)):
    l = bpy.data.objects.new(nm, bpy.data.lights.new(nm, "AREA"))
    l.data.energy, l.data.size, l.data.color = power, size, color
    l.location = loc
    d = Vector((0, 0, height * 0.55)) - Vector(loc)
    l.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(l)


area("key", (-2.2, -3.0, height * 1.3), 220, 2.5, (1.0, 0.96, 0.9))
area("fill", (2.8, -2.2, height * 0.8), 70, 3.0, (0.88, 0.92, 1.0))
area("rim", (1.2, 3.0, height * 1.5), 250, 1.5)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam


def shoot(view, target, dist, yaw, z, lens, res):
    a = math.radians(yaw)
    cam.data.lens = lens
    cam.location = (target[0] + dist * math.sin(a), target[1] - dist * math.cos(a), z)
    d = Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(out, f"{name}_{view}.png")
    bpy.ops.render.render(write_still=True)


k = height / 1.8
mid = (0, 0, height * 0.5)
for view, yaw in (("front", 0), ("three_quarter", -35), ("side", -90), ("back", 180)):
    shoot(view, mid, 3.4 * k, yaw, height * 0.55, 50, (900, 1350))
shoot("head", (0, 0, face_z), 1.1 * k, -20, face_z + 0.01, 85, (1000, 1000))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f"{name}.blend"))
print("DONE")
