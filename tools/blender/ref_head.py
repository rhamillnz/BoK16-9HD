"""Tidy a generated head mesh and line it up with the sheet photos it came from.

blender --background --python ref_head.py -- head.glb front.png side.png out_dir [--side-faces left|right]

- keeps the largest connected piece (drops floating crumbs), decimates to ~150k faces
- measures the mesh silhouette against each photo's mask (front: x/z, side: y/z) and
  writes the photo->mesh mapping to out_dir/align.json
- paints vertex colours by projecting the photos (front weighted by how much a surface
  faces the camera, the side photo on both sides, mirrored for the far side)
- saves out_dir/head_clean.blend and a check strip out_dir/align_check.png
"""
import sys, os, json, math
from pathlib import Path
import bpy, bmesh
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, front_p, side_p, out = argv[:4]
side_faces = argv[argv.index("--side-faces") + 1] if "--side-faces" in argv else "right"
out = Path(out); out.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
ob = [o for o in bpy.context.scene.objects if o.type == "MESH"][0]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
ob.parent = None

# largest connected piece
bm = bmesh.new(); bm.from_mesh(ob.data)
bm.verts.ensure_lookup_table()
seen = set(); best = []
for v in bm.verts:
    if v in seen:
        continue
    comp, stack = [], [v]; seen.add(v)
    while stack:
        x = stack.pop(); comp.append(x)
        for e in x.link_edges:
            y = e.other_vert(x)
            if y not in seen:
                seen.add(y); stack.append(y)
    if len(comp) > len(best):
        best = comp
keep = set(best)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in keep], context="VERTS")
bm.to_mesh(ob.data); bm.free()
dec = ob.modifiers.new("dec", "DECIMATE")
dec.ratio = min(1.0, 150000 / max(1, len(ob.data.polygons)))
bpy.ops.object.modifier_apply(modifier="dec")
for p in ob.data.polygons:
    p.use_smooth = True
ob.name = "ref_head"

co = np.array([v.co[:] for v in ob.data.vertices])
lo, hi = co.min(0), co.max(0)
print("mesh bbox", lo.round(3), hi.round(3), "verts", len(co))

def load_img(path):
    """RGB float array, row 0 at the top (Blender stores images bottom-up)."""
    im = bpy.data.images.load(str(path))
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(h, w, 4)[::-1, :, :3].copy()


def mask_bbox(path):
    m = load_img(Path(path).with_name(Path(path).stem + "_mask.png"))[:, :, 0] > 0.5
    ys, xs = np.where(m)
    return m, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)

front_m, fb = mask_bbox(front_p)
side_m, sb = mask_bbox(side_p)
# Hunyuan recentres each view: the mask's bounding box is scaled so its longer side fills 85% of the
# canvas, centred, and the canvas spans -1..1 in mesh units. So the mask centre is the mesh origin.
def mapping(b):
    return {"scale": 2 * 0.85 / max(b[2] - b[0], b[3] - b[1]), "u0": (b[0] + b[2]) / 2, "v0": (b[1] + b[3]) / 2}

align = {"front": mapping(fb), "side": mapping(sb) | {"faces": side_faces}, "bbox": [lo.tolist(), hi.tolist()]}
def refine(mp, img_mask, horiz, vert, scales=(1.0,)):
    """Nudge a view's centre and scale so the mesh outline best covers the photo's mask (the sheet crops are not
    always centred the way the generator assumed). Vertices are dense enough to stand in for the filled outline."""
    h, w = img_mask.shape
    small = img_mask[::4, ::4]
    best = (-1.0, mp)
    for ds in scales:
        for du in range(-90, 91, 6):
            for dv in range(-90, 91, 6):
                sc_ = mp["scale"] * ds
                u = ((mp["u0"] + du + horiz / sc_) / 4).astype(int)
                v = ((mp["v0"] + dv - vert / sc_) / 4).astype(int)
                ok = (u >= 0) & (u < small.shape[1]) & (v >= 0) & (v < small.shape[0])
                grid = np.zeros_like(small)
                grid[v[ok], u[ok]] = True
                for _ in range(2):  # close the gaps between projected vertices
                    g = grid.copy()
                    g[1:] |= grid[:-1]; g[:-1] |= grid[1:]; g[:, 1:] |= grid[:, :-1]; g[:, :-1] |= grid[:, 1:]
                    grid = g
                for _ in range(1):
                    g = grid.copy()
                    g[1:] &= grid[:-1]; g[:-1] &= grid[1:]; g[:, 1:] &= grid[:, :-1]; g[:, :-1] &= grid[:, 1:]
                    grid = g
                score = (grid & small).sum() / max(1, (grid | small).sum())
                if score > best[0]:
                    best = (score, dict(mp, scale=sc_, u0=mp["u0"] + du, v0=mp["v0"] + dv))
    print(f"  refined: IoU {best[0]:.3f}, du {best[1]['u0'] - mp['u0']:.0f}, dv {best[1]['v0'] - mp['v0']:.0f}, "
          f"scale x{best[1]['scale'] / mp['scale']:.3f}")
    return best[1]


sgn0 = -1.0 if side_faces == "right" else 1.0


def landmark_mapping(mp):
    """Fit the front photo's mapping (scale and centre) from face landmarks found both on the photo and on a plain
    render of the mesh: the most direct check that the photo's features land on the mesh's features."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import face_fit
    lm_path = Path(front_p).parent.parent / "head" / "landmarks_front.json"
    if not lm_path.exists():
        return None
    photo = json.load(open(lm_path))
    for p_ in ob.data.polygons:
        p_.use_smooth = True
    clay = bpy.data.materials.new("clay"); clay.use_nodes = True
    clay.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.75, 0.6, 0.5, 1)
    ob.data.materials.clear(); ob.data.materials.append(clay)
    size_ = float(max(hi[0] - lo[0], hi[2] - lo[2])) * 1.05
    ctr = Vector(((lo[0] + hi[0]) / 2, 0, (lo[2] + hi[2]) / 2))
    img = str(out / "clay_front.png")
    face_fit.render_front([ob], ctr, size_, img)
    try:
        cl = face_fit.run_landmarks(img, img.replace(".png", ".json"))
    except RuntimeError as e:
        print("  no landmarks on the clay render:", str(e)[-200:])
        return None
    wpx = cl["size"][0]
    A, B = [], []
    for i in range(468):
        x = ctr.x + (cl["points"][i][0] / wpx - 0.5) * size_
        z = ctr.z + (0.5 - cl["points"][i][1] / wpx) * size_
        A.append(photo["points"][i][:2]); B.append((x, z))
    A, B = np.array(A), np.array(B)
    # x = (u - u0) * k, z = (v0 - v) * k  ->  least squares for k, u0, v0
    M_ = np.zeros((2 * len(A), 3)); y_ = np.zeros(2 * len(A))
    M_[0::2, 0] = A[:, 0]; M_[0::2, 1] = -1; y_[0::2] = B[:, 0]          # k*u - (k*u0) = x
    M_[1::2, 0] = -A[:, 1]; M_[1::2, 2] = 1; y_[1::2] = B[:, 1]          # -k*v + (k*v0) = z
    (k, ku0, kv0), *_ = np.linalg.lstsq(M_, y_, rcond=None)
    res = np.sqrt(((M_ @ np.array([k, ku0, kv0]) - y_) ** 2).mean())
    print(f"  landmark mapping: scale x{k / mp['scale']:.3f} of the assumed, du {ku0 / k - mp['u0']:.1f}, "
          f"dv {kv0 / k - mp['v0']:.1f}, residual {res * 1000 / 0.2:.1f} (mm at head scale)")
    ob.data.materials.clear()
    return dict(mp, scale=float(k), u0=float(ku0 / k), v0=float(kv0 / k))


lm_map = landmark_mapping(align["front"])
align["front"] = lm_map or refine(align["front"], front_m, co[:, 0], co[:, 2])
# the side photo is from the same sheet at the same scale: only its centre needs finding
side_ref = refine(dict(align["side"], scale=align["front"]["scale"] * align["side"]["scale"] / mapping(fb)["scale"]),
                  side_m, sgn0 * co[:, 1], co[:, 2])
align["side"] = side_ref | {"faces": side_faces}
align["front_image"] = os.path.relpath(front_p, out).replace("\\", "/")
align["side_image"] = os.path.relpath(side_p, out).replace("\\", "/")
align = json.loads(json.dumps(align, default=float))
print("front", align["front"], "side", align["side"])
(out / "align.json").write_text(json.dumps(align, indent=1))

fimg = load_img(front_p)
simg = load_img(side_p)

def sample(img, u, v):
    h, w, _ = img.shape
    u = np.clip(u, 0, w - 1); v = np.clip(v, 0, h - 1)
    return img[v.astype(int), u.astype(int)]

def front_uv(p):
    a = align["front"]
    return a["u0"] + p[:, 0] / a["scale"], a["v0"] - p[:, 2] / a["scale"]

def side_uv(p, flip):
    a = align["side"]
    # face toward -y; in a profile facing image-right the face (-y) is at larger u
    sgn = -1.0 if a["faces"] == "right" else 1.0
    if flip:
        sgn = -sgn
    return a["u0"] + sgn * p[:, 1] / a["scale"], a["v0"] - p[:, 2] / a["scale"]

nrm = np.array([v.normal[:] for v in ob.data.vertices])
wf = np.clip(-nrm[:, 1], 0, 1) ** 2
wr = np.clip(np.abs(nrm[:, 0]), 0, 1) ** 2
u, v = front_uv(co); cf = sample(fimg, u, v)
# the side photo is of one side; use it mirrored for the other side as well
side_is_plus_x = (side_faces == "left")
u1, v1 = side_uv(co, False); cs = sample(simg, u1, v1)
col = (cf * wf[:, None] + cs * wr[:, None]) / np.maximum(1e-4, (wf + wr))[:, None]
attr = ob.data.color_attributes.new("photo", "FLOAT_COLOR", "POINT")
attr.data.foreach_set("color", np.concatenate([col, np.ones((len(col), 1))], 1).astype(np.float32).ravel())
mat = bpy.data.materials.new("photo"); mat.use_nodes = True
nt = mat.node_tree
ca = nt.nodes.new("ShaderNodeVertexColor"); ca.layer_name = "photo"
nt.links.new(ca.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Base Color"])
nt.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.7
ob.data.materials.clear(); ob.data.materials.append(mat)
bpy.ops.wm.save_as_mainfile(filepath=str(out / "head_clean.blend"))

# check renders: flat-lit so the projected colours read
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x = sc.render.resolution_y = 600
sc.world = bpy.data.worlds.new("w"); sc.world.color = (0.9, 0.9, 0.9)
size = float(max(hi - lo))
ctr = (lo + hi) / 2
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.type = "ORTHO"; cam.data.ortho_scale = size * 1.1
sc.collection.objects.link(cam); sc.camera = cam
paths = []
for name, ang in (("front", 0), ("plusx", 90), ("minusx", -90), ("tq", 35)):
    a = math.radians(ang)
    cam.location = (ctr[0] + size * 3 * math.sin(a), ctr[1] - size * 3 * math.cos(a), ctr[2])
    cam.rotation_euler = (math.radians(90), 0, a)
    p = str(out / f"chk_{name}.png"); sc.render.filepath = p
    bpy.ops.render.render(write_still=True); paths.append(p)
ims = [load_img(p) for p in paths]
strip = np.concatenate(ims, 1)
h, w, _ = strip.shape
img = bpy.data.images.new("strip", w, h)
img.pixels.foreach_set(np.concatenate([strip[::-1], np.ones((h, w, 1), np.float32)], 2).ravel())
img.filepath_raw = str(out / "align_check.png"); img.file_format = "PNG"; img.save()
print("wrote", out / "align_check.png")
