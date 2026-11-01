"""Paint a generated full-body mesh with its turnaround sheet's photos and bake them into a texture.

blender --background --python ref_body.py -- <body.glb> <views dir> <out dir> [--side-faces left|right] [--res 4096]
    [--front NAME --back NAME --plusx NAME --minusx NAME] [--tq NAME --tq-faces left|right] [--tq-landmarks]
    [--faces N] [--min-part F] [--front-bias B] [--frame 0.824] [--free-scale] [--vis-radius PX] [--no-vis]

The views dir holds body_front.png, body_back.png and body_left.png (each with a *_mask.png, from split_sheet.py).
Hunyuan3D recentres each view so its mask's bounding box fills 85% of a canvas spanning -1..1, so each photo maps
straight onto the mesh: front photo x -> +x, back photo x -> -x, the profile -> y (on both sides, mirrored for the
far one). A view turned by yaw a (camera at (sin a, -cos a, 0)) maps x cos a + y sin a across the photo.

Each surface point takes the photos that see it, weighted by how squarely they see it. A point hidden from a view
(something nearer the camera within a few pixels of it, from a ray-cast depth map) takes nothing from that view, so
legs never print onto the inside of a cloak or a chin onto the neck. Points no photo sees take the colour of their
seen neighbours. An optional three-quarter photo (--tq) is placed by face landmarks (--tq-landmarks, for heads,
then warped so its landmarks land on the mesh's) or by silhouette: it fills the cheeks the front photo only grazes.
Out: body_painted.blend (mesh with UVs and a baked texture), body_tex.png, body_check.png.
"""
import sys, os, math, json
from pathlib import Path
import bpy, bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

argv = sys.argv[sys.argv.index("--") + 1:]
src, views, out = argv[:3]
def opt(k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d


side_faces = opt("--side-faces", "left")
res = int(opt("--res", 4096))
FRAME = float(opt("--frame", 0.824))
target_faces = int(opt("--faces", 220000))
VIS_TOL = float(opt("--vis-tol", 0.02))
VIS_R = float(opt("--vis-radius", 3))  # photo pixels: how close an occluder may come before a point counts as hidden
NAMES = {"front": opt("--front", "body_front"), "back": opt("--back", "body_back" if not opt("--front") else None),
         "plusx": opt("--plusx"), "minusx": opt("--minusx"), "tq": opt("--tq")}
if not NAMES["plusx"] and not NAMES["minusx"]:  # body sheets: one profile, named body_left, facing side_faces
    NAMES["plusx" if side_faces == "left" else "minusx"] = "body_left"
YAW = {"front": 0.0, "back": 180.0, "plusx": 90.0, "minusx": -90.0}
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


def axes(yaw):
    """Photo-right and toward-camera directions for a view turned by yaw degrees."""
    a = math.radians(yaw)
    return np.array([math.cos(a), math.sin(a), 0.0]), np.array([math.sin(a), -math.cos(a), 0.0])


def mapping(name):
    m = load_img(views / f"{name}_mask.png")[:, :, 0] > 0.5
    ys, xs = np.where(m)
    b = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    return {"scale": 2 * 0.85 / max(b[2] - b[0], b[3] - b[1]), "u0": (b[0] + b[2]) / 2, "v0": (b[1] + b[3]) / 2,
            "size": list(m.shape[::-1])}


co0 = np.array([v.co[:] for v in ob.data.vertices])
nrm = np.array([v.normal[:] for v in ob.data.vertices])


def iou_search(name, horiz, mp, scales, shifts=80):
    """Shift (and optionally scale) a mapping so the mesh outline best covers the photo's mask."""
    mask = load_img(views / f"{name}_mask.png")[:, :, 0] > 0.5
    small = mask[::6, ::6]

    def score(sc_, du, dv):
        u = ((mp["u0"] + du + horiz / sc_) / 6).astype(int)
        v = ((mp["v0"] + dv - co0[:, 2] / sc_) / 6).astype(int)
        ok = (u >= 0) & (u < small.shape[1]) & (v >= 0) & (v < small.shape[0])
        g = np.zeros_like(small); g[v[ok], u[ok]] = True
        for _ in range(2):
            g2 = g.copy(); g2[1:] |= g[:-1]; g2[:-1] |= g[1:]; g2[:, 1:] |= g[:, :-1]; g2[:, :-1] |= g[:, 1:]; g = g2
        g2 = g.copy(); g2[1:] &= g[:-1]; g2[:-1] &= g[1:]; g2[:, 1:] &= g[:, :-1]; g2[:, :-1] &= g[:, 1:]; g = g2
        return (g & small).sum() / max(1, (g | small).sum())

    best = (-1.0, mp)
    for sc_ in scales:
        for du in range(-shifts, shifts + 1, 10):
            for dv in range(-shifts, shifts + 1, 10):
                s_ = score(sc_, du, dv)
                if s_ > best[0]:
                    best = (s_, dict(mp, scale=sc_, u0=mp["u0"] + du, v0=mp["v0"] + dv))
    b = best[1]
    for k in (np.linspace(0.97, 1.03, 7) if len(scales) > 1 else [1.0]):
        for du in range(-8, 9, 2):
            for dv in range(-8, 9, 2):
                sc_ = b["scale"] * k
                s_ = score(sc_, b["u0"] - mp["u0"] + du, b["v0"] - mp["v0"] + dv)
                if s_ > best[0]:
                    best = (s_, dict(mp, scale=sc_, u0=b["u0"] + du, v0=b["v0"] + dv))
    return best


def fit(key):
    mp = mapping(NAMES[key])
    r, _ = axes(YAW[key])
    # Hunyuan3D's mesh sits at 0.824 of the canvas scale for every view (measured on all three sheets), so only
    # the offset is searched unless --free-scale asks otherwise
    scales = [mp["scale"] / k for k in np.linspace(0.85, 1.4, 23)] if "--free-scale" in argv else [mp["scale"] / FRAME]
    sco, b = iou_search(NAMES[key], co0 @ r, mp, scales)
    print(f"  {key}: IoU {sco:.3f}, size x{mp['scale'] / b['scale']:.3f}")
    return dict(b, yaw=YAW[key])


maps = {k: fit(k) for k in ("front", "back", "plusx", "minusx") if NAMES[k]}
warps = {}  # view -> (photo landmarks, the mesh's landmarks projected into that photo)
bvh = BVHTree.FromPolygons([Vector(c) for c in co0], [tuple(p.vertices) for p in ob.data.polygons])


def project(key, pts):
    mp = maps[key]
    r, _ = axes(mp["yaw"])
    return np.stack([mp["u0"] + pts @ r / mp["scale"], mp["v0"] - pts[:, 2] / mp["scale"]], 1)


if NAMES["tq"]:
    tq_sign = 1.0 if opt("--tq-faces", "left") == "left" else -1.0
    if "--tq-landmarks" in argv:
        import face_fit
        flm = face_fit.run_landmarks(str(views / f"{NAMES['front']}.png"), str(out / "lm_front.json"))
        tlm = face_fit.run_landmarks(str(views / f"{NAMES['tq']}.png"), str(out / "lm_tq.json"))
        fm = maps["front"]
        oval = set(flm["oval"])
        p3, p2 = [], []
        for i in range(468):
            if i in oval:
                continue
            u, v = flm["points"][i][:2]
            hit = bvh.ray_cast(Vector(((u - fm["u0"]) * fm["scale"], -50.0, (fm["v0"] - v) * fm["scale"])),
                               Vector((0, 1, 0)))
            if hit[0] is not None:
                p3.append(hit[0][:]); p2.append(tlm["points"][i][:2])
        p3, p2 = np.array(p3), np.array(p2, float)
        best = None
        for yaw in np.concatenate([np.arange(10.0, 80.1, 1.0), -np.arange(10.0, 80.1, 1.0)]):
            r, _ = axes(yaw)
            # u = u0 + k (p.r), v = v0 - k z: linear in (u0, v0, k)
            A = np.zeros((2 * len(p3), 3)); y = np.concatenate([p2[:, 0], p2[:, 1]])
            A[:len(p3), 0] = 1; A[:len(p3), 2] = p3 @ r
            A[len(p3):, 1] = 1; A[len(p3):, 2] = -p3[:, 2]
            sol = np.linalg.lstsq(A, y, rcond=None)[0]
            err = np.sqrt(((A @ sol - y) ** 2).mean())
            if best is None or err < best[0]:
                best = (err, yaw, sol)
        err, yaw, (u0, v0, k) = best
        tmask = load_img(views / f"{NAMES['tq']}_mask.png")
        maps["tq"] = {"scale": 1.0 / k, "u0": u0, "v0": v0, "size": [tmask.shape[1], tmask.shape[0]], "yaw": float(yaw)}
        warps["tq"] = (p2, project("tq", p3))
        print(f"  tq: yaw {yaw:.0f}, landmark rms {err:.1f}px over {len(p3)} points")
    else:
        mp = mapping(NAMES["tq"])
        base = maps["front"]["scale"]
        best = (-1, None)
        for yaw in np.arange(20.0, 70.1, 5.0) * tq_sign:
            r, _ = axes(yaw)
            sco, b = iou_search(NAMES["tq"], co0 @ r, mp, [base * k for k in np.linspace(0.85, 1.2, 8)], 120)
            if sco > best[0]:
                best = (sco, dict(b, yaw=float(yaw)))
        maps["tq"] = best[1]
        print(f"  tq: yaw {maps['tq']['yaw']:.0f}, IoU {best[0]:.3f}")
if "tq" in maps and "--tq-mirror" in argv:  # the other cheek: the three-quarter photo flipped, at the opposite yaw
    t = maps["tq"]
    maps["tqm"] = dict(t, u0=t["size"][0] - 1 - t["u0"], yaw=-t["yaw"])
json.dump(maps, open(out / "body_align.json", "w"), indent=1, default=float)


# --- which views see each vertex -------------------------------------------------------------------------------
def visible(mp):
    """True where nothing nearer the camera lies within VIS_R photo pixels (ray-cast depth map, max-filtered)."""
    r, c = axes(mp["yaw"])
    step = 1.5 * mp["scale"]  # depth-map cell, in mesh units (1.5 photo pixels)
    hx, zz, dd = co0 @ r, co0[:, 2], co0 @ c
    x0, z0 = hx.min() - 2 * step, zz.min() - 2 * step
    nx, nz = int((hx.max() - x0) / step) + 3, int((zz.max() - z0) / step) + 3
    far = float(dd.max()) + 1.0
    depth = np.full((nz, nx), -np.inf)
    cv, rv = Vector(c.tolist()), Vector(r.tolist())
    dirn = -cv
    for j in range(nz):
        zj = z0 + (j + 0.5) * step
        for i in range(nx):
            o = rv * (x0 + (i + 0.5) * step) + cv * far
            o.z = zj
            hit = bvh.ray_cast(o, dirn)
            if hit[0] is not None:
                depth[j, i] = far - hit[3]
    rad = max(1, int(round(VIS_R / 1.5)))
    pad = np.pad(depth, rad, constant_values=-np.inf)
    mx = depth.copy()
    for dj in range(-rad, rad + 1):
        for di in range(-rad, rad + 1):
            if dj * dj + di * di <= rad * rad:
                mx = np.maximum(mx, pad[rad + dj:rad + dj + nz, rad + di:rad + di + nx])
    i = np.clip(((hx - x0) / step).astype(int), 0, nx - 1)
    j = np.clip(((zz - z0) / step).astype(int), 0, nz - 1)
    # a surface sloping up to ~58 degrees still counts as its own occluder, and so does anything closer than
    # --vis-tol of the figure's height (brows over eyes, a nose over its nostrils): only real occluders count
    tol = max(1.6 * rad * step + step, VIS_TOL * float(np.ptp(co0[:, 2])))
    return dd >= mx[j, i] - tol


have = {}  # weight key -> (photo key, yaw of the camera the weight and visibility are taken from)
for k in ("front", "back", "plusx", "minusx"):
    if k in maps:
        have[k] = (k, YAW[k])
for k, opp in (("plusx", "minusx"), ("minusx", "plusx")):
    if k not in have and opp in maps:
        have[k] = (opp, YAW[k])  # the far side borrows the near profile, mirrored (same photo, same y mapping)
for k in ("tq", "tqm"):
    if k in maps:
        have[k] = (k, maps[k]["yaw"])
FRONT_BIAS = float(opt("--front-bias", 1.0))  # >1: the front photo wins further round the sides (faces)
P = float(opt("--sharp", 6.0))  # sharp hand-over between views, so each point takes the photo that sees it best
W = {}
cov = np.zeros(len(co0))
for k, (pk, yaw) in have.items():
    _, c = axes(yaw)
    w = np.maximum(nrm @ c, 0.0) ** P
    if "--no-vis" not in argv:
        vis = visible(dict(maps[pk], yaw=yaw))
        w = w * vis
        print(f"  {k}: {vis.mean() * 100:.0f}% of vertices visible")
    W[k] = w * (FRONT_BIAS ** P if k == "front" else float(opt("--tq-weight", 1.0)) if k in ("tq", "tqm") else 1.0)
    cov = np.maximum(cov, np.clip((nrm @ c) / 0.03, 0, 1) * (vis if "--no-vis" not in argv else 1.0))
tot = sum(W.values())
# weights normalised per vertex; coverage says how far to trust them over the neighbour-filled colour
for k in W:
    W[k] = np.where(tot > 0, W[k] / np.maximum(tot, 1e-30), 0.0)


# --- photos: backdrop filled with figure colours, warped onto the mesh's landmarks where we have them -------------
def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def filled_arr(name):
    rgb = load_img(views / f"{name}.png")
    m = load_img(views / f"{name}_mask.png")[:, :, 0] > 0.5
    for _ in range(2):  # shrink the mask a little: its edge pixels are part backdrop
        m2 = m.copy(); m2[1:] &= m[:-1]; m2[:-1] &= m[1:]; m2[:, 1:] &= m[:, :-1]; m2[:, :-1] &= m[:, 1:]; m = m2
    col = np.where(m[:, :, None], rgb, 0.0); hv = m.astype(np.float32)
    for _ in range(60):
        acc = np.zeros_like(col); cnt = np.zeros_like(hv)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            acc += np.roll(col * hv[:, :, None], (dy, dx), (0, 1)); cnt += np.roll(hv, (dy, dx), (0, 1))
        new = (cnt > 0) & (hv == 0)
        col[new] = acc[new] / cnt[new][:, None]; hv[new] = 1.0
    return col


def warp(col, src_pts, dst_pts, width):
    """Resample the photo so the point at src_pts lands at dst_pts (Gaussian RBF on the offsets, pixels)."""
    d = src_pts - dst_pts
    K = np.exp(-((dst_pts[:, None] - dst_pts[None]) ** 2).sum(-1) / (2 * width ** 2))
    a = np.linalg.solve(K + 0.3 * np.eye(len(K)), d)
    h, w, _ = col.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    g = np.stack([xx.ravel(), yy.ravel()], 1)
    off = np.zeros_like(g)
    for s in range(0, len(g), 20000):
        kk = np.exp(-((g[s:s + 20000, None] - dst_pts[None]) ** 2).sum(-1) / (2 * width ** 2))
        off[s:s + 20000] = kk @ a
    sx = np.clip(g[:, 0] + off[:, 0], 0, w - 1.001); sy = np.clip(g[:, 1] + off[:, 1], 0, h - 1.001)
    x0, y0 = sx.astype(int), sy.astype(int); fx, fy = (sx - x0)[:, None], (sy - y0)[:, None]
    out_ = (col[y0, x0] * (1 - fx) * (1 - fy) + col[y0, x0 + 1] * fx * (1 - fy)
            + col[y0 + 1, x0] * (1 - fx) * fy + col[y0 + 1, x0 + 1] * fx * fy)
    print(f"  warp: mean shift {np.linalg.norm(d, axis=1).mean():.1f}px")
    return out_.reshape(h, w, 3).astype(np.float32)


photos = {}
for k in maps:
    if k == "tqm":
        continue
    col = filled_arr(NAMES[k])
    if k in warps:
        col = warp(col, *warps[k], width=0.08 * max(col.shape[:2]))
    photos[k] = col
if "tqm" in maps:
    photos["tqm"] = np.ascontiguousarray(photos["tq"][:, ::-1])


def sample(k, pts):
    col = photos[k]
    uv = project(k, pts)
    h, w, _ = col.shape
    u = np.clip(uv[:, 0].astype(int), 0, w - 1); v = np.clip(uv[:, 1].astype(int), 0, h - 1)
    return col[v, u]


# vertex colours for the points no photo sees: their seen neighbours' colour, spread over the mesh
vc = np.zeros((len(co0), 3))
for k, (pk, _) in have.items():
    vc += W[k][:, None] * sample(pk, co0)
known = cov > 0.2
ed = np.array([e.vertices[:] for e in ob.data.edges])
for it in range(400):
    if known.all():
        break
    acc = np.zeros_like(vc); cnt = np.zeros(len(vc))
    for a_, b_ in ((0, 1), (1, 0)):
        m = known[ed[:, a_]]
        np.add.at(acc, ed[m, b_], vc[ed[m, a_]]); np.add.at(cnt, ed[m, b_], 1)
    new = (~known) & (cnt > 0)
    vc[new] = acc[new] / cnt[new][:, None]; known = known | new
print(f"  {100 * (cov <= 0.2).mean():.1f}% of vertices seen by no photo (filled from neighbours)")


def add_attr(name, vals):
    at = ob.data.color_attributes.new(name, "FLOAT_COLOR", "POINT")
    rgba = np.ones((len(vals), 4), np.float32); rgba[:, :vals.shape[1]] = vals
    at.data.foreach_set("color", rgba.ravel())


keys = list(have)
add_attr("fill", np.concatenate([srgb_to_lin(vc), cov[:, None]], 1))
for gi in range(0, len(keys), 3):
    grp = [W[k] for k in keys[gi:gi + 3]]
    add_attr(f"w{gi // 3}", np.stack(grp + [np.zeros(len(co0))] * (3 - len(grp)), 1))

# UVs for the bake
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.003)
bpy.ops.object.mode_set(mode="OBJECT")

# projection shader: object position -> each photo's pixel, blended by the per-vertex weights
mat = bpy.data.materials.new("sheet_bake"); mat.use_nodes = True
nt = mat.node_tree; N, L = nt.nodes, nt.links
for n in list(N):
    N.remove(n)
outn = N.new("ShaderNodeOutputMaterial"); emit = N.new("ShaderNodeEmission")
L.new(emit.outputs[0], outn.inputs[0])
geo = N.new("ShaderNodeNewGeometry")
sep = N.new("ShaderNodeSeparateXYZ"); L.new(geo.outputs["Position"], sep.inputs[0])
px, py, pz = sep.outputs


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


def v_(op, a, b=None, scale=None):
    m = N.new("ShaderNodeVectorMath"); m.operation = op
    L.new(a, m.inputs[0])
    if b is not None:
        L.new(b, m.inputs[1])
    if scale is not None:
        L.new(scale, m.inputs["Scale"])
    return m.outputs[0]


def photo_node(k):
    mp = maps[k]
    col = photos[k]
    h, w, _ = col.shape
    img = bpy.data.images.new(f"photo_{k}", w, h)
    img.pixels.foreach_set(np.concatenate([col[::-1], np.ones((h, w, 1), np.float32)], 2).astype(np.float32).ravel())
    r, _ = axes(mp["yaw"])
    horiz = m_("ADD", m_("MULTIPLY", px, float(r[0])), m_("MULTIPLY", py, float(r[1])))
    u = m_("ADD", m_("MULTIPLY", horiz, 1.0 / mp["scale"]), mp["u0"])
    v = m_("SUBTRACT", mp["v0"], m_("MULTIPLY", pz, 1.0 / mp["scale"]))
    comb = N.new("ShaderNodeCombineXYZ")
    L.new(m_("DIVIDE", u, float(w)), comb.inputs[0])
    L.new(m_("SUBTRACT", 1.0, m_("DIVIDE", v, float(h))), comb.inputs[1])
    tex = N.new("ShaderNodeTexImage"); tex.image = img; tex.extension = "EXTEND"
    L.new(comb.outputs[0], tex.inputs[0])
    return tex.outputs["Color"]


wsock = {}
for gi in range(0, len(keys), 3):
    a = N.new("ShaderNodeVertexColor"); a.layer_name = f"w{gi // 3}"
    s = N.new("ShaderNodeSeparateColor"); L.new(a.outputs["Color"], s.inputs[0])
    for j, k in enumerate(keys[gi:gi + 3]):
        wsock[k] = s.outputs[j]
pnode = {pk: photo_node(pk) for pk in {pk for pk, _ in have.values()}}
acc, wsum = None, None
for k, (pk, _) in have.items():
    c_ = v_("SCALE", pnode[pk], scale=wsock[k])
    acc = c_ if acc is None else v_("ADD", acc, c_)
    wsum = wsock[k] if wsum is None else m_("ADD", wsum, wsock[k])
blend = v_("SCALE", acc, scale=m_("DIVIDE", 1.0, m_("ADD", wsum, 1e-4)))
fa = N.new("ShaderNodeVertexColor"); fa.layer_name = "fill"
mix = N.new("ShaderNodeMix"); mix.data_type = "RGBA"
L.new(fa.outputs["Alpha"], mix.inputs[0])
L.new(fa.outputs["Color"], mix.inputs[6]); L.new(blend, mix.inputs[7])
L.new(mix.outputs[2], emit.inputs["Color"])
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
for nm in [a.name for a in ob.data.color_attributes]:
    ob.data.color_attributes.remove(ob.data.color_attributes[nm])
for im in [i for i in bpy.data.images if i.name.startswith("photo_")]:
    bpy.data.images.remove(im)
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
