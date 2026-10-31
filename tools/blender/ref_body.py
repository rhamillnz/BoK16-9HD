"""Paint a generated full-body mesh with its turnaround sheet's photos and bake them into a texture.

blender --background --python ref_body.py -- <body.glb> <views dir> <out dir> [--side-faces left|right] [--res 4096]

The views dir holds body_front.png, body_back.png and body_left.png (each with a *_mask.png, from split_sheet.py).
Hunyuan3D recentres each view so its mask's bounding box fills 85% of a canvas spanning -1..1, so each photo maps
straight onto the mesh: front photo x -> +x, back photo x -> -x, the profile -> y (on both sides, mirrored for the
far one). Each surface point takes the photo it faces most squarely. Out: body_painted.blend (mesh with UVs and a
baked texture), body_tex.png, body_check.png (front, side, back, three-quarter renders).
"""
import sys, os, math, json
from pathlib import Path
import bpy, bmesh
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, views, out = argv[:3]
def opt(k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d


side_faces = opt("--side-faces", "left")
res = int(opt("--res", 4096))
FRAME = float(opt("--frame", 0.824))
target_faces = int(opt("--faces", 220000))
NAMES = {"front": opt("--front", "body_front"), "back": opt("--back", "body_back" if not opt("--front") else None),
         "plusx": opt("--plusx"), "minusx": opt("--minusx")}
if not NAMES["plusx"] and not NAMES["minusx"]:  # body sheets: one profile, named body_left, facing side_faces
    NAMES["plusx" if side_faces == "left" else "minusx"] = "body_left"
views, out = Path(views), Path(out)
out.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
ob = [o for o in bpy.context.scene.objects if o.type == "MESH"][0]
bpy.context.view_layer.objects.active = ob
ob.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
ob.parent = None
for o in [o for o in bpy.context.scene.objects if o is not ob]:
    bpy.data.objects.remove(o, do_unlink=True)

# drop floating crumbs, then thin the mesh to something a texture bake and a rig can handle
bm = bmesh.new(); bm.from_mesh(ob.data); bm.verts.ensure_lookup_table()
seen, comps = set(), []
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
    comps.append(comp)
big = max(len(c) for c in comps)
drop = [v for c in comps if len(c) < big * float(opt('--min-part', 0.02)) for v in c]
bmesh.ops.delete(bm, geom=drop, context="VERTS")
bm.to_mesh(ob.data); bm.free()
dec = ob.modifiers.new("dec", "DECIMATE")
dec.ratio = min(1.0, target_faces / max(1, len(ob.data.polygons)))
bpy.ops.object.modifier_apply(modifier="dec")
for p in ob.data.polygons:
    p.use_smooth = True
ob.name = "ref_body"


def load_img(path):
    im = bpy.data.images.load(str(path))
    w, h = im.size
    px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(h, w, 4)[::-1, :, :3].copy()


def mapping(name):
    m = load_img(views / f"{name}_mask.png")[:, :, 0] > 0.5
    ys, xs = np.where(m)
    b = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    return {"scale": 2 * 0.85 / max(b[2] - b[0], b[3] - b[1]), "u0": (b[0] + b[2]) / 2, "v0": (b[1] + b[3]) / 2,
            "size": list(m.shape[::-1])}


maps = {k: mapping(n) for k, n in NAMES.items() if n}
co0 = np.array([v.co[:] for v in ob.data.vertices])


def fit(key, horiz):
    """Scale and shift a view's mapping so the mesh outline best covers the photo's mask (filled silhouettes)."""
    mp = maps[key]
    mask = load_img(views / f"{NAMES[key]}_mask.png")[:, :, 0] > 0.5
    small = mask[::6, ::6]
    best = (-1.0, mp)

    def score(sc_, du, dv):
        u = ((mp["u0"] + du + horiz / sc_) / 6).astype(int)
        v = ((mp["v0"] + dv - co0[:, 2] / sc_) / 6).astype(int)
        ok = (u >= 0) & (u < small.shape[1]) & (v >= 0) & (v < small.shape[0])
        g = np.zeros_like(small); g[v[ok], u[ok]] = True
        for _ in range(2):
            g2 = g.copy(); g2[1:] |= g[:-1]; g2[:-1] |= g[1:]; g2[:, 1:] |= g[:, :-1]; g2[:, :-1] |= g[:, 1:]; g = g2
        g2 = g.copy(); g2[1:] &= g[:-1]; g2[:-1] &= g[1:]; g2[:, 1:] &= g[:, :-1]; g2[:, :-1] &= g[:, 1:]; g = g2
        return (g & small).sum() / max(1, (g | small).sum())

    # Hunyuan3D's mesh sits at 0.824 of the canvas scale for every view (measured on all three sheets), so only
    # the offset is searched unless --free-scale asks otherwise
    scales = np.linspace(0.85, 1.4, 23) if "--free-scale" in argv else [FRAME]
    for ds in scales:
        for du in range(-80, 81, 10):
            for dv in range(-80, 81, 10):
                sc_ = mp["scale"] / ds
                sco = score(sc_, du, dv)
                if sco > best[0]:
                    best = (sco, dict(mp, scale=sc_, u0=mp["u0"] + du, v0=mp["v0"] + dv))
    b = best[1]
    for ds in (np.linspace(0.97, 1.03, 7) if "--free-scale" in argv else [1.0]):
        for du in range(-8, 9, 2):
            for dv in range(-8, 9, 2):
                sc_ = b["scale"] / ds
                sco = score(sc_, b["u0"] - mp["u0"] + du, b["v0"] - mp["v0"] + dv)
                if sco > best[0]:
                    best = (sco, dict(mp, scale=sc_, u0=b["u0"] + du, v0=b["v0"] + dv))
    print(f"  {key}: IoU {best[0]:.3f}, size x{mp['scale'] / best[1]['scale']:.3f}")
    return best[1]


# how each photo's x axis runs across the mesh: front -> +x, back -> -x, the +x side's profile (face to image-left)
# -> +y, the -x side's profile (face to image-right) -> -y
HORIZ = {"front": (0, 1.0), "back": (0, -1.0), "plusx": (1, 1.0), "minusx": (1, -1.0)}
maps = {k: fit(k, HORIZ[k][1] * co0[:, HORIZ[k][0]]) for k in maps}
json.dump(maps, open(out / "body_align.json", "w"), indent=1, default=float)

# UVs for the bake
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.003)
bpy.ops.object.mode_set(mode="OBJECT")

# projection shader: object position -> each photo's pixel, blended by the surface normal
mat = bpy.data.materials.new("sheet_bake"); mat.use_nodes = True
nt = mat.node_tree; N, L = nt.nodes, nt.links
for n in list(N):
    N.remove(n)
outn = N.new("ShaderNodeOutputMaterial"); emit = N.new("ShaderNodeEmission")
L.new(emit.outputs[0], outn.inputs[0])
geo = N.new("ShaderNodeNewGeometry")
sep = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs[0])
sepn = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Normal"], sepn.inputs[0])
px, py, pz = sep.outputs
nx, ny, nz = sepn.outputs


def m_(op, a, b=None):
    m = N.new("ShaderNodeMath"); m.operation = op
    for k, x in enumerate((a, b)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            m.inputs[k].default_value = x
        else:
            L.new(x, m.inputs[k])
    return m.outputs[0]


def filled(name):
    """The photo with its background replaced by the nearest figure colour, so edges never pick up the backdrop."""
    rgb = load_img(views / f"{name}.png")
    m = load_img(views / f"{name}_mask.png")[:, :, 0] > 0.5
    # shrink the mask a little: its edge pixels are part backdrop
    for _ in range(2):
        m2 = m.copy(); m2[1:] &= m[:-1]; m2[:-1] &= m[1:]; m2[:, 1:] &= m[:, :-1]; m2[:, :-1] &= m[:, 1:]; m = m2
    col = np.where(m[:, :, None], rgb, 0.0); have = m.astype(np.float32)
    for _ in range(60):
        acc = np.zeros_like(col); cnt = np.zeros_like(have)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            acc += np.roll(col * have[:, :, None], (dy, dx), (0, 1)); cnt += np.roll(have, (dy, dx), (0, 1))
        new = (cnt > 0) & (have == 0)
        col[new] = acc[new] / cnt[new][:, None]; have[new] = 1.0
    h, w, _ = col.shape
    img = bpy.data.images.new(f"filled_{name}", w, h)
    img.pixels.foreach_set(np.concatenate([col[::-1], np.ones((h, w, 1), np.float32)], 2).astype(np.float32).ravel())
    return img


def photo(key):
    mp = maps[key]
    img = filled(NAMES[key])
    horiz, sign = (px if HORIZ[key][0] == 0 else py), HORIZ[key][1]
    w, h = img.size
    u = m_("ADD", m_("MULTIPLY", horiz, sign / mp["scale"]), mp["u0"])
    v = m_("SUBTRACT", mp["v0"], m_("MULTIPLY", pz, 1.0 / mp["scale"]))
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(m_("DIVIDE", u, float(w)), comb.inputs[0])
    L.new(m_("SUBTRACT", 1.0, m_("DIVIDE", v, float(h))), comb.inputs[1])
    tex = N.new("ShaderNodeTexImage"); tex.image = img; tex.extension = "EXTEND"
    L.new(comb.outputs[0], tex.inputs[0])
    return tex.outputs["Color"]


p_ = 6.0  # sharp hand-over between views, so each point takes the photo that sees it best
neg = lambda x: m_("MULTIPLY", x, -1.0)
FRONT_BIAS = float(opt("--front-bias", 1.0))  # >1: the front photo wins further round the sides (faces)
weights = {"front": m_("MULTIPLY", m_("MAXIMUM", neg(ny), 0.0), FRONT_BIAS), "back": m_("MAXIMUM", ny, 0.0),
           "plusx": m_("MAXIMUM", nx, 0.0), "minusx": m_("MAXIMUM", neg(nx), 0.0)}
# a missing view borrows the one opposite (mirrored side, or the front for the back of a head)
fallback = {"plusx": "minusx", "minusx": "plusx", "back": "plusx" if "plusx" in maps else "minusx", "front": None}
cols = {k: photo(k) for k in maps}
acc_c, acc_w = None, None
for k in ("front", "back", "plusx", "minusx"):
    src_k = k if k in cols else fallback[k]
    if src_k is None or src_k not in cols:
        continue
    w_ = m_("POWER", weights[k], p_)
    if k != src_k and k in ("plusx", "minusx"):
        # mirrored profile: sample the other side's photo at this point mirrored across x
        w_ = m_("MULTIPLY", w_, 1.0)
    c_ = cols[src_k]
    if acc_c is None:
        acc_c, acc_w = c_, w_
        continue
    tot = m_("ADD", acc_w, w_)
    mix = N.new("ShaderNodeMix"); mix.data_type = "RGBA"
    L.new(m_("DIVIDE", w_, m_("ADD", tot, 1e-5)), mix.inputs[0])
    L.new(acc_c, mix.inputs[6]); L.new(c_, mix.inputs[7])
    acc_c, acc_w = mix.outputs[2], tot
L.new(acc_c, emit.inputs["Color"])
target = N.new("ShaderNodeTexImage"); N.active = target
ob.data.materials.clear(); ob.data.materials.append(mat)

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 1
sc.render.bake.margin = 6
tex = bpy.data.images.new("body_tex", res, res)
target.image = tex
bpy.ops.object.bake(type="EMIT")
tex.filepath_raw = str(out / "body_tex.png"); tex.file_format = "PNG"; tex.save()

# final material: the baked texture, matte
fm = bpy.data.materials.new("body"); fm.use_nodes = True
b = fm.node_tree.nodes["Principled BSDF"]
t2 = fm.node_tree.nodes.new("ShaderNodeTexImage"); t2.image = tex
fm.node_tree.links.new(t2.outputs["Color"], b.inputs["Base Color"])
b.inputs["Roughness"].default_value = 0.8
fm.node_tree.links.new(t2.outputs["Color"], b.inputs["Emission Color"])
b.inputs["Emission Strength"].default_value = 0.6
ob.data.materials.clear(); ob.data.materials.append(fm)
tex.pack()
bpy.ops.wm.save_as_mainfile(filepath=str(out / "body_painted.blend"))

# check renders, flat light so the photo colours read as they are
sc.render.engine = "BLENDER_EEVEE"
sc.view_settings.view_transform = "Standard"
sc.render.resolution_x, sc.render.resolution_y = 500, 800
sc.world = bpy.data.worlds.new("w"); sc.world.color = (1, 1, 1)
co = np.array([v.co[:] for v in ob.data.vertices])
lo, hi = co.min(0), co.max(0)
ctr = (lo + hi) / 2
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
cam.data.type = "ORTHO"; cam.data.ortho_scale = float(hi[2] - lo[2]) * 1.05
sc.collection.objects.link(cam); sc.camera = cam
paths = []
for name, ang in (("front", 0), ("side", -90), ("back", 180), ("tq", -35)):
    a = math.radians(ang)
    cam.location = (ctr[0] + 5 * math.sin(a), ctr[1] - 5 * math.cos(a), ctr[2])
    cam.rotation_euler = (math.radians(90), 0, a)
    p = str(out / f"chk_{name}.png"); sc.render.filepath = p
    bpy.ops.render.render(write_still=True); paths.append(p)
strip = np.concatenate([load_img(p) for p in paths], 1)
h, w, _ = strip.shape
img = bpy.data.images.new("strip", w, h)
img.pixels.foreach_set(np.concatenate([strip[::-1], np.ones((h, w, 1), np.float32)], 2).ravel())
img.filepath_raw = str(out / "body_check.png"); img.file_format = "PNG"; img.save()
print("DONE", len(ob.data.vertices), "verts")
