"""Export a layered character (layer_body.py, then layer_weights.py) as the game's GLB: the rig with its clips, the
shell ("body"), the body under it ("under") and the weapon.

blender -b <in.blend> -P layer_export.py -- <out.glb> [--keep-hidden]

Most of the body is never seen: it only shows where the shell opens. Faces of the body that stay at least --deep
metres (default 0.012) inside the shell at rest and in every sampled clip frame are dropped, unless --keep-hidden.
"""
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:]
out_glb = argv[0]
DEEP = float(argv[argv.index("--deep") + 1]) if "--deep" in argv else 0.012

rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
shell = bpy.data.objects["body"]
under = bpy.data.objects["under"]
weapon = bpy.data.objects.get("weapon")
ad = rig.animation_data


def posed(o):
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg)
    m = e.to_mesh()
    c = np.empty(len(m.vertices) * 3)
    m.vertices.foreach_get("co", c)
    e.to_mesh_clear()
    return c.reshape(-1, 3)


if "--keep-hidden" not in argv:
    spolys = [p.vertices[:] for p in shell.data.polygons]
    upolys = [p.vertices[:] for p in under.data.polygons]
    shown = np.zeros(len(under.data.vertices), bool)
    frames = [(None, 0)]
    for t in ad.nla_tracks:
        st = t.strips[0]
        frames += [(t, f) for f in np.linspace(st.frame_start, st.frame_end, 6)]
    for t, f in frames:
        ad.action = None
        for tt in ad.nla_tracks:
            tt.mute = tt is not t
        if t is None:
            for pb in rig.pose.bones:
                pb.matrix_basis.identity()
        bpy.context.scene.frame_set(int(round(f)) if t else 1)
        S, U = posed(shell), posed(under)
        bvh = BVHTree.FromPolygons([Vector(c) for c in S], spolys)
        unrm = np.zeros_like(U)
        for p in upolys:
            fn = np.cross(U[p[1]] - U[p[0]], U[p[2]] - U[p[0]])
            unrm[list(p)] += fn
        unrm /= np.maximum(np.linalg.norm(unrm, axis=1, keepdims=True), 1e-12)
        for i in np.nonzero(~shown)[0]:
            # covered: the shell lies out along the body's normal, at least DEEP away (closer can show through)
            loc, _, _, d = bvh.ray_cast(Vector(U[i]), Vector(unrm[i]), 0.5)
            if loc is None or d < DEEP:
                shown[i] = True
    keepf = [p.index for p in under.data.polygons if shown[list(p.vertices)].any()]
    bm = bmesh.new()
    bm.from_mesh(under.data)
    bm.faces.ensure_lookup_table()
    keep = set(keepf)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES_ONLY")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(under.data)
    bm.free()
    print(f"under: kept {len(keepf)} of {len(upolys)} faces (the rest stay covered)")

for o in (shell, under):
    for m in o.data.materials:
        m.use_backface_culling = False
ad.action = None
for t in ad.nla_tracks:
    t.mute = False
for pb in rig.pose.bones:
    pb.matrix_basis.identity()
bpy.ops.object.select_all(action="DESELECT")
for o in [rig, shell, under] + ([weapon] if weapon else []):
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_yup=True,
                          use_selection=True, export_image_format="WEBP", export_skins=True,
                          export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
                          export_def_bones=False, export_apply=False, export_extras=True,
                          export_vertex_color="MATERIAL", export_draco_mesh_compression_enable=True)
print(f"wrote {out_glb}")
