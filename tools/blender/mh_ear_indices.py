"""Record which MetaHuman face vertices are the upper ears, from a stock-shaped face (all MetaHuman faces share
one topology, so the indices hold for conformed faces too, whose wide temples fool a geometric search).

blender --background --python mh_ear_indices.py -- <Face.fbx> <out json>
"""
import sys, json
import bpy

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=src)
face = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("FaceMesh"))
mw = face.matrix_world
co = [mw @ v.co for v in face.data.vertices]
skin = {i for p in face.data.polygons if p.material_index == 0 for i in p.vertices}
zs = [co[i].z for i in skin]
top = max(zs)
# ears: the widest skin between the top of the head minus 6..19 cm (eye to jaw height on a stock head)
band = [i for i in skin if top - 0.19 < co[i].z < top - 0.06]
reach = max(abs(co[i].x) for i in band)
ear = sorted(i for i in band if abs(co[i].x) > reach - 0.022)
json.dump({"count": len(face.data.vertices), "ear": ear}, open(out, "w"))
print(f"{len(ear)} ear vertices of {len(face.data.vertices)}")
