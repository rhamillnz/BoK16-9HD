"""Save the fitted shoes of an MPFB character build (and the feet they were fitted to) for dressing another body.

blender --background <mpfb build>.blend --python tools/blender/mpfb_export_shoes.py -- <shoe name part> <out dir>

Writes <out>/shoes.obj (world space, metres, the MPFB character's shoes) and <out>/shoes.json with each foot's
bounding box on the MPFB body (left = +x), which mh_outfit.py uses to fit each shoe to the new feet.
"""
import json
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
PART, OUT = argv[0], os.path.abspath(argv[1])
os.makedirs(OUT, exist_ok=True)
dg = bpy.context.evaluated_depsgraph_get()
shoe = next(o for o in bpy.data.objects if o.type == "MESH" and PART in o.name)
body = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.endswith(".body"))

ev = shoe.evaluated_get(dg)
mesh = ev.to_mesh()
with open(os.path.join(OUT, "shoes.obj"), "w") as f:
    for v in mesh.vertices:
        p = shoe.matrix_world @ v.co
        f.write(f"v {p.x:.6f} {p.y:.6f} {p.z:.6f}\n")
    for poly in mesh.polygons:
        f.write("f " + " ".join(str(i + 1) for i in poly.vertices) + "\n")
ev.to_mesh_clear()

# feet: body vertices weighted to the foot and toe bones, posed
names = [g.name for g in body.vertex_groups]
feet = {"left": [], "right": []}
# the body's shaped, posed vertices: with the masks that hide skin under the clothes switched off, so the evaluated
# mesh keeps every vertex (otherwise the counts differ and only the unshaped base mesh would be measured)
masks = [m for m in body.modifiers if m.type == "MASK" and m.show_viewport]
for m in masks:
    m.show_viewport = False
dg = bpy.context.evaluated_depsgraph_get()
dg.update()
evb = body.evaluated_get(dg)
for v in body.data.vertices:
    w = sum(g.weight for g in v.groups if names[g.group].startswith(("foot", "toe")))
    if w > 0.5:
        if len(evb.data.vertices) != len(body.data.vertices):
            raise RuntimeError("the evaluated body has lost vertices; cannot measure its feet")
        p = body.matrix_world @ evb.data.vertices[v.index].co
        feet["left" if p.x > 0 else "right"].append(p)
box = {k: {"min": [min(p[i] for p in ps) for i in range(3)], "max": [max(p[i] for p in ps) for i in range(3)]}
       for k, ps in feet.items()}
json.dump({"feet": box}, open(os.path.join(OUT, "shoes.json"), "w"), indent=2)
print("SHOES", len(mesh.vertices) if False else "saved", box)
