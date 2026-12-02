"""Fit a baked prop GLB to the slot of the model it replaces in the game.

blender -b -P tools/bake/fit_to_slot.py -- NEW.glb OLD.glb OUT.glb [--turn DEG] [--height H]

The new model is scaled uniformly to the old model's height (or to --height H), turned so its longest ground side lies along the old
model's longest ground side (plus --turn degrees about the vertical), centred on the old footprint and set on the old
model's bottom. Materials and textures pass through unchanged (WebP stays WebP).
"""
import math
import sys

import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
new_path, old_path, out_path = argv[:3]
turn = float(argv[argv.index("--turn") + 1]) if "--turn" in argv else 0.0
height = float(argv[argv.index("--height") + 1]) if "--height" in argv else None


def load(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    objs = [o for o in bpy.data.objects if o not in before]
    return [o for o in objs if o.type == "MESH"], objs


def bounds(meshes):
    pts = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    lo = Vector((min(p[i] for p in pts) for i in range(3)))
    hi = Vector((max(p[i] for p in pts) for i in range(3)))
    return lo, hi


bpy.ops.wm.read_factory_settings(use_empty=True)
old_meshes, old_all = load(old_path)
olo, ohi = bounds(old_meshes)
old_size = ohi - olo
for o in old_all:
    bpy.data.objects.remove(o, do_unlink=True)

new_meshes, new_all = load(new_path)
# Bake every object's transform into its mesh and drop parents, so one matrix can move the whole model.
for o in new_meshes:
    o.data.transform(o.matrix_world)
    o.parent = None
    o.matrix_world = Matrix.Identity(4)
for o in new_all:
    if o.type != "MESH":
        bpy.data.objects.remove(o, do_unlink=True)

nlo, nhi = bounds(new_meshes)
new_size = nhi - nlo
# Line the longest ground sides up (X or Y), then apply the extra turn.
angle = 0.0 if (new_size.x >= new_size.y) == (old_size.x >= old_size.y) else math.pi / 2
angle += math.radians(turn)
centre = (nlo + nhi) / 2
s = (height or old_size.z) / new_size.z
m = Matrix.Rotation(angle, 4, "Z") @ Matrix.Scale(s, 4) @ Matrix.Translation(Vector((-centre.x, -centre.y, -nlo.z)))
for o in new_meshes:
    o.data.transform(m)
lo, hi = bounds(new_meshes)
shift = Vector(((olo.x + ohi.x) / 2 - (lo.x + hi.x) / 2, (olo.y + ohi.y) / 2 - (lo.y + hi.y) / 2, olo.z - lo.z))
for o in new_meshes:
    o.data.transform(Matrix.Translation(shift))
lo, hi = bounds(new_meshes)
print(f"FIT old size {tuple(round(v, 3) for v in old_size)} -> new size {tuple(round(v, 3) for v in hi - lo)}"
      f" scale {s:.3f} turn {math.degrees(angle):.0f}")
bpy.ops.export_scene.gltf(filepath=out_path, export_format="GLB", export_image_format="WEBP", export_yup=True)
