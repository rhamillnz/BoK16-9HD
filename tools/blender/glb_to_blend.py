"""Import a textured GLB as one object named ref_body (for render_sheet3d.py).

blender --background --python glb_to_blend.py -- <in.glb> <out.blend> [--min-part 0.02]

Loose parts smaller than --min-part of the vertex count (floating scraps) are dropped.
"""
import sys
import bpy, bmesh

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]
min_part = float(argv[argv.index("--min-part") + 1]) if "--min-part" in argv else 0.02
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for o in bpy.context.scene.objects:
    o.select_set(o in meshes)
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.join()
ob = bpy.context.object
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
ob.name = "ref_body"
for p in ob.data.polygons:
    p.use_smooth = True
bm = bmesh.new(); bm.from_mesh(ob.data)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)  # the paint splits the mesh at UV seams
bm.verts.ensure_lookup_table()
seen, drop = set(), []
for v in bm.verts:
    if v.index in seen:
        continue
    part, stack = [], [v]
    seen.add(v.index)
    while stack:
        a = stack.pop(); part.append(a)
        for e in a.link_edges:
            b = e.other_vert(a)
            if b.index not in seen:
                seen.add(b.index); stack.append(b)
    if len(part) < min_part * len(bm.verts):
        drop += part
bmesh.ops.delete(bm, geom=drop, context="VERTS")
bm.to_mesh(ob.data); bm.free()
print(f"dropped {len(drop)} vertices in small loose parts")
for o in [o for o in bpy.data.objects if o is not ob]:
    bpy.data.objects.remove(o, do_unlink=True)
for m in ob.data.materials:  # the paint is unlit colour: let it drive emission too, like the photo paints
    nt = m.node_tree; b = nt.nodes["Principled BSDF"]
    lk = [l for l in nt.links if l.to_socket == b.inputs["Base Color"]]
    if lk:
        nt.links.new(lk[0].from_socket, b.inputs["Emission Color"])
bpy.ops.wm.save_as_mainfile(filepath=out)
print("DONE")
