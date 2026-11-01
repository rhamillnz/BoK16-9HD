"""Swap a sheet-built body's head for the sharper head made from the head sheet.

blender --background --python merge_head.py -- <body_painted.blend> <ref/head dir> <out .blend> [--neck 0.05] [--head-tex DIR] [--no-backfill] [--reach 0.035] [--body-neck 0.005]

Landmarks found on a front render of the body's face and on the head sheet's front photo give a similarity transform
that puts the head mesh (ref_head.py's head_clean.blend, painted with the head photos) onto the body. The body is cut
a little below the chin and the head a little lower still, so the head overlaps into the collar or hood with no gap.
The two are joined into one object, "ref_body", each keeping its own material.
"""
import sys, os, json, math
import bpy, bmesh
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import face_fit  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
body_p, head_dir, out_p = argv[:3]
neck = float(argv[argv.index("--neck") + 1]) if "--neck" in argv else 0.05
bpy.ops.wm.open_mainfile(filepath=body_p)
body = bpy.data.objects["ref_body"]
bco = np.array([v.co[:] for v in body.data.vertices])
blo, bhi = bco.min(0), bco.max(0)
H = bhi[2] - blo[2]

# front render of the body's head
top = bhi[2]
headpts = bco[bco[:, 2] > top - 0.16 * H]
centre = Vector((float(np.median(headpts[:, 0])), 0.0, float(top - 0.07 * H)))
size = 0.16 * H
img = os.path.join(os.path.dirname(out_p), "body_face.png")
mat = body.data.materials[0]
b = mat.node_tree.nodes["Principled BSDF"]
old_em = b.inputs["Emission Strength"].default_value
b.inputs["Emission Strength"].default_value = 1.0
face_fit.render_front([body], centre, size, img)
b.inputs["Emission Strength"].default_value = old_em
blm = face_fit.run_landmarks(img, img.replace(".png", ".json"))
bbvh = BVHTree.FromPolygons([Vector(c) for c in bco], [tuple(p.vertices) for p in body.data.polygons])
wpx = blm["size"][0]


def body_point(u, v):
    x = centre.x + (u / wpx - 0.5) * size
    z = centre.z + (0.5 - v / wpx) * size
    hit = bbvh.ray_cast(Vector((x, -50.0, z)), Vector((0, 1, 0)))
    return None if hit[0] is None else np.array(hit[0][:])


# head mesh and its landmarks
align = json.load(open(os.path.join(head_dir, "align.json")))
hlm = json.load(open(os.path.join(head_dir, "landmarks_front.json")))
painted = os.path.join(head_dir, "..", argv[argv.index("--head-tex") + 1] if "--head-tex" in argv else "head_tex",
                       "body_painted.blend")
if os.path.exists(painted):  # the head baked from the head sheet (ref_body.py on the head mesh)
    with bpy.data.libraries.load(painted) as (src, dst):
        dst.objects = ["ref_body"]
else:
    with bpy.data.libraries.load(os.path.join(head_dir, "head_clean.blend")) as (src, dst):
        dst.objects = ["ref_head"]
head = dst.objects[0]
head.name = "ref_head_part"
bpy.context.scene.collection.objects.link(head)
hco = np.array([v.co[:] for v in head.data.vertices])
if "photo" in head.data.color_attributes:
    # ref_head stored the photo's sRGB values in a linear colour layer: convert so they render as in the photo
    ca = head.data.color_attributes["photo"]
    cv = np.empty(len(ca.data) * 4, np.float32); ca.data.foreach_get("color", cv)
    cv = cv.reshape(-1, 4)
    cv[:, :3] = np.where(cv[:, :3] <= 0.04045, cv[:, :3] / 12.92, ((cv[:, :3] + 0.055) / 1.055) ** 2.4)
    ca.data.foreach_set("color", cv.ravel())
hbvh = BVHTree.FromPolygons([Vector(c) for c in hco], [tuple(p.vertices) for p in head.data.polygons])
fa = align["front"]


def head_point(u, v):
    x, z = (u - fa["u0"]) * fa["scale"], (fa["v0"] - v) * fa["scale"]
    hit = hbvh.ray_cast(Vector((x, -5.0, z)), Vector((0, 1, 0)))
    return None if hit[0] is None else np.array(hit[0][:])


oval = set(hlm["oval"])
pairs = []
for i in range(468):
    if i in oval:
        continue
    a, c = head_point(*hlm["points"][i][:2]), body_point(*blm["points"][i][:2])
    if a is not None and c is not None:
        pairs.append((a, c))
src = np.array([p[0] for p in pairs]); dstp = np.array([p[1] for p in pairs])
s, r, t = face_fit.umeyama(src, dstp)
err = np.linalg.norm(s * src @ r.T + t - dstp, axis=1)
print(f"head onto body: {len(pairs)} landmarks, scale {s:.3f}, rms {np.sqrt((err ** 2).mean()) / H * 1800:.1f} mm at 1.8 m")
M = Matrix.Identity(4)
for i in range(3):
    for j in range(3):
        M[i][j] = s * r[i, j]
    M[i][3] = t[i]
head.data.transform(M)

# cut: body below the chin, head below the chin minus an overlap
chin = min(p[2] for p in (body_point(*blm["points"][i][:2]) for i in (152, 148, 377)) if p is not None)
# --body-neck: how far below the chin the body's own neck is cleared where the head covers it (keep it a little
# less than --neck so the two still overlap)
cut_body = chin - (float(argv[argv.index("--body-neck") + 1]) if "--body-neck" in argv else 0.005) * H / 1.8
cut_head = chin - neck * H / 1.8


def keep_above(ob, z, above=True):
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if (v.co.z < z) == above], context="VERTS")
    bm.to_mesh(ob.data); bm.free()


# the body keeps everything except the head itself: drop body vertices above the cut that lie inside the head's
# reach (close to the head mesh), so the hood, cowl and crossbow beside the head stay
hb = BVHTree.FromPolygons([v.co.copy() for v in head.data.vertices], [tuple(p.vertices) for p in head.data.polygons])
bm = bmesh.new(); bm.from_mesh(body.data); bm.verts.ensure_lookup_table()
reach = (float(argv[argv.index("--reach") + 1]) if "--reach" in argv else 0.035) * H / 1.8
gone = [v for v in bm.verts if v.co.z > cut_body and (hb.find_nearest(v.co, reach)[0] is not None)]
bmesh.ops.delete(bm, geom=gone, context="VERTS")
bm.to_mesh(body.data); bm.free()
keep_above(head, cut_head, above=True)
print(f"cut body at {cut_body:.3f}, head at {cut_head:.3f}; removed {len(gone)} body vertices")

# the head sheets have no back view: paint the back of the head from the body sheet's back photo, which the head
# now lines up with (body_align.json maps body space straight into that photo)
body_dir = os.path.dirname(body_p)
ap = os.path.join(body_dir, "body_align.json")
balign = json.load(open(ap)) if os.path.exists(ap) else {}
back_png = os.path.join(head_dir, "..", "views", "body_back.png")
if ("back" in balign and os.path.exists(back_png) and "photo" not in head.data.color_attributes
        and "--no-backfill" not in argv):
    bk = balign["back"]
    im = bpy.data.images.load(back_png); w_, h_ = im.size
    pxl = np.empty(w_ * h_ * 4, np.float32); im.pixels.foreach_get(pxl); bpy.data.images.remove(im)
    pxl = pxl.reshape(h_, w_, 4)[::-1, :, :3]
    hc = np.array([v.co[:] for v in head.data.vertices]); hn = np.array([v.normal[:] for v in head.data.vertices])
    u = np.clip((bk["u0"] - hc[:, 0] / bk["scale"]).astype(int), 0, w_ - 1)
    v = np.clip((bk["v0"] - hc[:, 2] / bk["scale"]).astype(int), 0, h_ - 1)
    col = pxl[v, u]
    col = np.where(col <= 0.04045, col / 12.92, ((col + 0.055) / 1.055) ** 2.4)
    # back-facing, and above the ears' bottom (the collar and cowl keep the head sheet's paint)
    wb = np.clip((hn[:, 1] - 0.05) / 0.4, 0, 1) * np.clip((hc[:, 2] - chin) / (0.03 * H / 1.8), 0, 1)
    at = head.data.color_attributes.new("backfill", "FLOAT_COLOR", "POINT")
    at.data.foreach_set("color", np.concatenate([col, wb[:, None]], 1).astype(np.float32).ravel())
    nt = head.data.materials[0].node_tree
    pb = nt.nodes["Principled BSDF"]
    texn = [n for n in nt.nodes if n.type == "TEX_IMAGE"][0]
    vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "backfill"
    mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"
    nt.links.new(vc.outputs["Alpha"], mx.inputs[0])
    nt.links.new(texn.outputs["Color"], mx.inputs[6]); nt.links.new(vc.outputs["Color"], mx.inputs[7])
    nt.links.new(mx.outputs[2], pb.inputs["Base Color"]); nt.links.new(mx.outputs[2], pb.inputs["Emission Color"])
    print(f"back of head from the body's back photo on {(wb > 0.5).mean() * 100:.0f}% of head vertices")

if "photo" in head.data.color_attributes:  # head material: its painted vertex colours
    hm = bpy.data.materials.new("head_photo"); hm.use_nodes = True
    nt = hm.node_tree
    vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "photo"
    pb = nt.nodes["Principled BSDF"]
    nt.links.new(vc.outputs["Color"], pb.inputs["Base Color"])
    nt.links.new(vc.outputs["Color"], pb.inputs["Emission Color"])
    pb.inputs["Emission Strength"].default_value = old_em
    pb.inputs["Roughness"].default_value = 0.6
    head.data.materials.clear(); head.data.materials.append(hm)
else:
    head.data.materials[0].name = "head_tex"
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True); head.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
bpy.context.object.name = "ref_body"
bpy.context.object["chin_z"] = chin  # rig_sheet.py: the jaw line, so the whole face follows the head bone
bpy.ops.wm.save_as_mainfile(filepath=out_p)
print("DONE")
