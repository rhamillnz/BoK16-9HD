"""Reshape an MPFB face to match a reference head mesh made from the character's turnaround sheet.

Used by mpfb_character.py when the spec has a "face_fit" block:

  "face_fit": {"dir": "ref/head",          # holds head_clean.blend (object ref_head), align.json, landmarks_front.json
               "strength": 1.0,             # how far toward the reference surface
               "beard": 0.5,                # weight below the lower lip (the reference has the beard's bulk there)
               "reach": 0.02,               # max distance (m) a skin point may move
               "falloff": 0.02,             # blend width (m) outside the face outline
               "smooth": 15}

Steps: MediaPipe finds the same 468 landmarks on the sheet's front photo and on a front render of the MPFB
face; they give a similarity transform that brings the reference head onto the MPFB head. Each face vertex then
moves to the nearest point of the reference surface, weighted inside the face outline and smoothed, and the
result is stored as the shape key "face_fit". MPFB refits eyes, brows, lashes, hair and the rig to it.
"""
import json
import math
import os
import subprocess
import tempfile

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANDMARKS = os.path.join(TOOLS, "refs", "face_landmarks.py")


def run_landmarks(image, out_json):
    cmd = ["uv", "run", "-p", "3.12", "--with", "mediapipe==0.10.14", "--with", "pillow",
           "python", "-I", LANDMARKS, image, out_json, "--overlay", out_json.replace(".json", "_lm.png")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("landmarks failed: " + r.stdout[-500:] + r.stderr[-1500:])
    return json.load(open(out_json))


def shape_mix(basemesh):
    """World positions and normals of the basemesh with its shape keys but no modifiers (indices preserved)."""
    saved = [(m, m.show_viewport) for m in basemesh.modifiers]
    for m, _ in saved:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = basemesh.evaluated_get(dg)
    me = ev.to_mesh()
    mw = basemesh.matrix_world
    co = np.array([(mw @ v.co)[:] for v in me.vertices])
    nm = np.array([(mw.to_3x3() @ v.normal).normalized()[:] for v in me.vertices])
    tris = [tuple(p.vertices) for p in me.polygons]
    edges = [tuple(e.vertices) for e in me.edges]
    ev.to_mesh_clear()
    for m, s in saved:
        m.show_viewport = s
    return co, nm, tris, edges


def render_front(objects, centre, size, path, res=1024):
    sc = bpy.context.scene
    hidden = []
    for o in sc.objects:
        if o.type in ("MESH", "CURVES", "CURVE") and o not in objects and not o.hide_render:
            o.hide_render = True
            hidden.append(o)
    cam = bpy.data.objects.new("ff_cam", bpy.data.cameras.new("ff_cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = size
    cam.location = (centre[0], centre[1] - 3.0, centre[2])
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(cam)
    sun = bpy.data.objects.new("ff_sun", bpy.data.lights.new("ff_sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(70), 0, math.radians(-15))
    sc.collection.objects.link(sun)
    old = (sc.camera, sc.render.engine, sc.render.resolution_x, sc.render.resolution_y, sc.render.filepath, sc.world)
    if sc.world is None:
        sc.world = bpy.data.worlds.new("ff_world")
    sc.world.color = (0.45, 0.45, 0.45)
    sc.camera = cam
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    sc.camera, sc.render.engine, sc.render.resolution_x, sc.render.resolution_y, sc.render.filepath, sc.world = old
    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.data.objects.remove(sun, do_unlink=True)
    for o in hidden:
        o.hide_render = False


def umeyama(src, dst):
    """Similarity (s, R, t) minimising |s R src + t - dst|."""
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    u, sig, vt = np.linalg.svd(b.T @ a / len(src))
    d = np.eye(3)
    if np.linalg.det(u @ vt) < 0:
        d[2, 2] = -1
    r = u @ d @ vt
    s = np.trace(np.diag(sig) @ d) / (a ** 2).sum(1).mean()
    return s, r, md - s * r @ ms


def inside_poly(pts, poly):
    """Signed distance in 2D to a closed polygon (negative inside)."""
    n = len(poly)
    d = np.full(len(pts), np.inf)
    inside = np.zeros(len(pts), bool)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ab = b - a
        t = np.clip(((pts - a) @ ab) / max(1e-12, ab @ ab), 0, 1)
        d = np.minimum(d, np.linalg.norm(pts - (a + t[:, None] * ab), axis=1))
        cross = ((a[1] > pts[:, 1]) != (b[1] > pts[:, 1])) & \
                (pts[:, 0] < (b[0] - a[0]) * (pts[:, 1] - a[1]) / (b[1] - a[1] + 1e-12) + a[0])
        inside ^= cross
    return np.where(inside, -d, d)


def oval_order(pts2, idx):
    c = pts2[idx].mean(0)
    ang = np.arctan2(pts2[idx, 1] - c[1], pts2[idx, 0] - c[0])
    return [idx[i] for i in np.argsort(ang)]


def fit(basemesh, rig, spec, char_dir, by_type, out_dir):
    from bl_ext.blender_org.mpfb.services.humanservice import HumanService
    ref_dir = os.path.join(char_dir, spec.get("dir", "ref/head"))
    align = json.load(open(os.path.join(ref_dir, "align.json")))
    ref_lm = json.load(open(os.path.join(ref_dir, "landmarks_front.json")))

    # reference head and its landmarks in its own (mesh) coordinates
    with bpy.data.libraries.load(os.path.join(ref_dir, "head_clean.blend")) as (src, dst):
        dst.objects = ["ref_head"]
    ref = dst.objects[0]
    rco = np.array([v.co[:] for v in ref.data.vertices])
    rtris = [tuple(p.vertices) for p in ref.data.polygons]
    rbvh = BVHTree.FromPolygons([Vector(c) for c in rco], rtris)
    fa = align["front"]

    def ref_point(u, v):
        x, z = (u - fa["u0"]) * fa["scale"], (fa["v0"] - v) * fa["scale"]
        hit = rbvh.ray_cast(Vector((x, -5.0, z)), Vector((0, 1, 0)))
        return None if hit[0] is None else np.array(hit[0][:])

    # MPFB face: render, find landmarks, cast them onto the mesh
    co, nm, tris, edges = shape_mix(basemesh)
    head_bone = rig.pose.bones.get("head") if rig else None
    hz = (rig.matrix_world @ head_bone.head).z if head_bone else co[:, 2].max() - 0.12
    face = co[(co[:, 2] > hz - 0.02) & (co[:, 2] < hz + 0.2)]
    centre = Vector((float(np.median(face[:, 0])), 0.0, float(hz + 0.07)))
    size = 0.32
    shots = [o for o in [basemesh] + by_type.get("Eyes", []) + by_type.get("Eyebrows", []) + by_type.get("Eyelashes", [])]
    tmp = os.path.join(out_dir, "face_fit_mpfb.png")
    render_front(shots, centre, size, tmp)
    mlm = run_landmarks(tmp, tmp.replace(".png", ".json"))
    bvh = BVHTree.FromPolygons([Vector(c) for c in co], tris)
    w_px = mlm["size"][0]

    def mpfb_point(u, v):
        x = centre.x + (u / w_px - 0.5) * size
        z = centre.z + (0.5 - v / w_px) * size
        hit = bvh.ray_cast(Vector((x, -5.0, z)), Vector((0, 1, 0)))
        return None if hit[0] is None else np.array(hit[0][:])

    oval = set(ref_lm["oval"])
    pairs = []
    for i in range(468):
        a = ref_point(*ref_lm["points"][i][:2])
        b = mpfb_point(*mlm["points"][i][:2])
        if a is not None and b is not None:
            pairs.append((i, a, b))
    inner = [(a, b) for i, a, b in pairs if i not in oval]
    s, r, t = umeyama(np.array([a for a, _ in inner]), np.array([b for _, b in inner]))
    lm_ids = [i for i, _, _ in pairs]
    lm_ref = s * np.array([a for _, a, _ in pairs]) @ r.T + t
    lm_mh = np.array([b for _, _, b in pairs])
    err = np.linalg.norm(lm_ref - lm_mh, axis=1)
    print(f"  face_fit: {len(pairs)} landmark pairs, scale {s:.4f}, rms {1000 * np.sqrt((err ** 2).mean()):.1f} mm before warp")
    rw = s * rco @ r.T + t
    wbvh = BVHTree.FromPolygons([Vector(c) for c in rw], rtris)

    # weights: inside the MPFB face outline (front view), fading outside, front half only
    oval_pts = np.array([mpfb_point(*mlm["points"][i][:2]) for i in mlm["oval"]
                         if mpfb_point(*mlm["points"][i][:2]) is not None])
    poly = oval_pts[:, [0, 2]]
    poly = poly[np.argsort(np.arctan2(poly[:, 1] - poly[:, 1].mean(), poly[:, 0] - poly[:, 0].mean()))]
    sd = inside_poly(co[:, [0, 2]], poly)
    fall = spec.get("falloff", 0.02)
    w = np.clip(1.0 - np.maximum(sd, 0) / fall, 0, 1)
    front_y = oval_pts[:, 1].max() + 0.01
    w *= np.clip((front_y - co[:, 1]) / 0.02, 0, 1)
    lips = [mpfb_point(*mlm["points"][i][:2]) for i in mlm["groups"]["lips"]]
    lip_z = min(p[2] for p in lips if p is not None)
    w = np.where(co[:, 2] < lip_z, w * spec.get("beard", 0.5), w)

    # 1. landmark warp: a smooth (biharmonic RBF + affine) field taking each MPFB landmark to the reference one
    d_lm = lm_ref - lm_mh
    beard_lm = lm_mh[:, 2] < lip_z
    d_lm[beard_lm] *= spec.get("beard", 0.5) ** 0.5
    # Gaussian RBF: positive definite without a polynomial term (the landmarks are nearly coplanar, so an affine
    # part is ill-posed in depth), and it fades to nothing away from the face
    sig = spec.get("rbf_width", 0.035)
    K = np.exp(-(np.linalg.norm(lm_mh[:, None] - lm_mh[None], axis=2) / sig) ** 2)
    alpha = np.linalg.solve(K + spec.get("rbf_smooth", 0.05) * np.eye(len(lm_mh)), d_lm)
    wide = np.clip(1.0 - np.maximum(sd, 0) / spec.get("warp_falloff", 0.05), 0, 1)
    wide *= np.clip((front_y + 0.04 - co[:, 1]) / 0.04, 0, 1)
    act = np.where(wide > 0)[0]
    Kv = np.exp(-(np.linalg.norm(co[act][:, None] - lm_mh[None], axis=2) / sig) ** 2)
    warp = np.zeros_like(co)
    warp[act] = (Kv @ alpha) * wide[act, None]
    co_w = co + warp
    print(f"  face_fit: landmark warp max {1000 * np.abs(warp).max():.1f} mm")

    # 2. surface detail: move a short way to the nearest point of the reference surface
    reach = spec.get("reach", 0.006)
    disp = np.zeros_like(co)
    for i in np.where(w > 0)[0]:
        hit = wbvh.find_nearest(Vector(co_w[i]), reach)
        if hit[0] is not None:
            disp[i] = (np.array(hit[0][:]) - co_w[i]) * w[i]
    # smooth the field over the mesh, holding everything outside the face at zero
    nb = [[] for _ in co]
    for a, b in edges:
        nb[a].append(b)
        nb[b].append(a)
    active = np.where(w > 0)[0]
    for _ in range(spec.get("smooth", 15)):
        new = disp.copy()
        for i in active:
            if nb[i]:
                new[i] = 0.5 * disp[i] + 0.5 * disp[nb[i]].mean(0)
        disp = new * (w > 0)[:, None]
    disp = (disp + warp) * spec.get("strength", 1.0)
    # keep the eyelids' own shape (MPFB's eyes are fitted to them): move the eye region as one piece
    for g in ("left_eye", "right_eye"):
        pts = [mpfb_point(*mlm["points"][i][:2]) for i in mlm["groups"][g]]
        pts = np.array([p for p in pts if p is not None])
        c = pts.mean(0)
        rad = np.linalg.norm(pts - c, axis=1).max() + spec.get("eye_margin", 0.006)
        dist = np.linalg.norm(co - c, axis=1)
        near = dist < rad + 0.01
        mean = disp[dist < rad].mean(0)
        k = np.clip((rad + 0.01 - dist) / 0.01, 0, 1)[:, None] * spec.get("eye_keep", 1.0)
        disp = np.where(near[:, None], disp * (1 - k) + mean * k, disp)
    if spec.get("symmetric", True):
        # the basemesh is symmetric: average each vertex's move with its mirror twin's (x flipped)
        from mathutils.kdtree import KDTree
        kd = KDTree(len(co))
        for i, c in enumerate(co):
            kd.insert(Vector(c), i)
        kd.balance()
        mx = np.median(co[:, 0])
        twin = np.array([kd.find(Vector((2 * mx - c[0], c[1], c[2])))[1] for c in co])
        mirrored = disp[twin] * np.array([-1.0, 1.0, 1.0])
        disp = 0.5 * (disp + mirrored)
    active = np.where(np.abs(disp).sum(1) > 0)[0]
    print(f"  face_fit: {len(active)} vertices moved, max {1000 * np.abs(disp).max():.1f} mm")

    if basemesh.data.shape_keys is None:
        basemesh.shape_key_add(name="Basis")
    key = basemesh.shape_key_add(name="face_fit", from_mix=False)
    inv = basemesh.matrix_world.inverted().to_3x3()
    base = basemesh.data.shape_keys.key_blocks[0].data
    for i in active:
        key.data[i].co = base[i].co + inv @ Vector(disp[i])
    key.value = 1.0
    HumanService.refit(basemesh)
    bpy.data.objects.remove(ref, do_unlink=True)
    if spec.get("photo", True):
        project_photo(basemesh, (s, r, t), align, ref_dir, spec, w, out_dir, wide)
    render_front(shots, centre, size, os.path.join(out_dir, "face_fit_photo.png"))

    # check: the fitted face beside the photo's crop at the same framing
    after = os.path.join(out_dir, "face_fit_after.png")
    render_front(shots, centre, size, after)
    return {"scale": s, "pairs": len(pairs)}


def _skin_base_sockets(basemesh):
    """(material, Base Color socket) for each of the basemesh's skin materials."""
    out, seen = [], set()

    def walk(tree):
        if tree.name in seen:
            return
        seen.add(tree.name)
        for n in tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                out.append((tree, n.inputs["Base Color"]))
            elif n.type == "GROUP" and n.node_tree:
                walk(n.node_tree)

    for m in basemesh.data.materials:
        if m and m.use_nodes:
            walk(m.node_tree)
    return out


def project_photo(basemesh, sim, align, ref_dir, spec, weight, out_dir, wide=None):
    """Bake the sheet photos onto the basemesh UVs (front photo, side photo mirrored onto both sides, blended by
    which way the surface faces) and mix them into the skin colour inside the fitted face area."""
    s, r, t = sim
    res = spec.get("photo_res", 2048)
    views = os.path.join(ref_dir, "..", "views")
    front = bpy.data.images.load(os.path.abspath(os.path.join(ref_dir, align.get("front_image", "../views/sheet2_head_front.png"))))
    side = bpy.data.images.load(os.path.abspath(os.path.join(ref_dir, align.get("side_image", "../views/sheet2_head_left.png"))))
    me = basemesh.data
    attr = me.color_attributes.get("photo_w") or me.color_attributes.new("photo_w", "FLOAT_COLOR", "POINT")
    fade = np.clip(weight * spec.get("photo_gain", 1.4), 0, 1) ** spec.get("photo_edge", 1.6)
    if wide is not None:  # the photo may reach a little past the fitted area (temples, forehead)
        fade = np.maximum(fade, np.clip(wide * spec.get("photo_gain", 1.4) - spec.get("photo_trim", 0.6), 0, 1))
    attr.data.foreach_set("color", np.repeat(fade, 4).astype(np.float32))

    mat = bpy.data.materials.new("photo_bake")
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    for n in list(nodes):
        nodes.remove(n)
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    links.new(emit.outputs[0], out.inputs[0])
    geo = nodes.new("ShaderNodeNewGeometry")
    # world -> reference mesh coordinates: R^T (p - t) / s
    rinv = r.T
    def to_ref(sock, is_normal=False):
        v = sock
        if not is_normal:
            sub = nodes.new("ShaderNodeVectorMath"); sub.operation = "SUBTRACT"
            sub.inputs[1].default_value = tuple(t)
            links.new(v, sub.inputs[0]); v = sub.outputs[0]
        comps = []
        for row in rinv:
            dot = nodes.new("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"
            dot.inputs[1].default_value = tuple(row / (1.0 if is_normal else s))
            links.new(v, dot.inputs[0]); comps.append(dot.outputs["Value"])
        return comps
    px, py, pz = to_ref(geo.outputs["Position"])
    nx, ny, nz = to_ref(geo.outputs["Normal"], True)

    def math_(op, a, b=None, val=None):
        m = nodes.new("ShaderNodeMath"); m.operation = op
        for k, x in enumerate((a, b)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                m.inputs[k].default_value = x
            else:
                links.new(x, m.inputs[k])
        return m.outputs[0]

    def photo(img, horiz, mp, sign=1.0):
        w_, h_ = img.size
        u = math_("ADD", math_("MULTIPLY", horiz, sign / mp["scale"]), mp["u0"])
        v = math_("SUBTRACT", mp["v0"], math_("MULTIPLY", pz, 1.0 / mp["scale"]))
        U = math_("DIVIDE", u, float(w_))
        V = math_("SUBTRACT", 1.0, math_("DIVIDE", v, float(h_)))
        comb = nodes.new("ShaderNodeCombineXYZ")
        links.new(U, comb.inputs[0]); links.new(V, comb.inputs[1])
        tex = nodes.new("ShaderNodeTexImage"); tex.image = img; tex.extension = "EXTEND"
        links.new(comb.outputs[0], tex.inputs[0])
        return tex.outputs["Color"]

    fa, sa = align["front"], align["side"]
    sgn = -1.0 if sa.get("faces", "right") == "right" else 1.0
    cf = photo(front, px, fa)
    cs = photo(side, py, sa, sgn)
    wf = math_("POWER", math_("MAXIMUM", math_("MULTIPLY", ny, -1.0), 0.0), 2.0)
    ws = math_("POWER", math_("ABSOLUTE", nx), spec.get("side_power", 4.0))
    tot = math_("ADD", math_("ADD", wf, ws), 1e-4)
    mix = nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
    links.new(math_("DIVIDE", ws, tot), mix.inputs[0])
    links.new(cf, mix.inputs[6]); links.new(cs, mix.inputs[7])
    col_out = mix.outputs[2]
    target = nodes.new("ShaderNodeTexImage")
    nodes.active = target

    saved = [sl.material for sl in basemesh.material_slots]
    for sl in basemesh.material_slots:
        sl.material = mat
    sc = bpy.context.scene
    old_engine = sc.render.engine
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 1
    sc.render.bake.margin = 8
    bpy.ops.object.select_all(action="DESELECT")
    basemesh.select_set(True)
    bpy.context.view_layer.objects.active = basemesh
    imgs = {}
    for key, sock in (("rgb", col_out), ("w", None)):
        img = bpy.data.images.new(f"face_photo_{key}", res, res, alpha=False, float_buffer=False)
        target.image = img
        if sock is None:
            ca = nodes.new("ShaderNodeVertexColor"); ca.layer_name = "photo_w"
            links.new(ca.outputs["Color"], emit.inputs["Color"])
        else:
            links.new(sock, emit.inputs["Color"])
        bpy.ops.object.bake(type="EMIT")
        imgs[key] = img
    for sl, m in zip(basemesh.material_slots, saved):
        sl.material = m
    sc.render.engine = old_engine

    # combine into one RGBA texture: colour from the photos, alpha from the face weight
    rgb = np.empty(res * res * 4, np.float32); imgs["rgb"].pixels.foreach_get(rgb)
    wt = np.empty(res * res * 4, np.float32); imgs["w"].pixels.foreach_get(wt)
    rgb = rgb.reshape(-1, 4); rgb[:, 3] = wt.reshape(-1, 4)[:, 0]
    # bring the photo's overall colour toward the skin texture (times the spec's tan) so the patch blends
    diff = None
    for t2, _ in _skin_base_sockets(basemesh):
        for n in t2.nodes:
            if n.type == "TEX_IMAGE" and n.image and "diffuse" in n.image.name.lower():
                diff = n.image
    match = spec.get("photo_match", 0.6)
    if diff is not None and match > 0:
        dw, dh = diff.size
        dp = np.empty(dw * dh * 4, np.float32); diff.pixels.foreach_get(dp)
        dp = dp.reshape(dh, dw, 4)
        ys, xs = np.divmod(np.arange(res * res), res)
        ds = dp[(ys * dh // res), (xs * dw // res), :3]
        m = rgb[:, 3] > 0.6
        tan = np.array(spec.get("tan_for_match", [1.0, 1.0, 1.0]))
        ratio = (ds[m].mean(0) * tan) / np.maximum(1e-4, rgb[m, :3].mean(0))
        rgb[:, :3] *= (1 - match) + match * ratio
        print(f"  face_fit: photo colour scaled by {np.round((1 - match) + match * ratio, 2)}")
    final = bpy.data.images.new("face_photo", res, res, alpha=True)
    final.pixels.foreach_set(rgb.ravel())
    path = os.path.join(out_dir, "face_photo.png")
    final.filepath_raw = path; final.file_format = "PNG"; final.save()
    final.pack()
    print(f"  face_fit: photo baked to {path}")

    # mix into every skin material, using the basemesh UVs
    for t2, base in _skin_base_sockets(basemesh):
        tex = t2.nodes.new("ShaderNodeTexImage"); tex.image = final
        uvn = t2.nodes.new("ShaderNodeUVMap")
        t2.links.new(uvn.outputs[0], tex.inputs[0])
        mx = t2.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"
        if base.is_linked:
            t2.links.new(base.links[0].from_socket, mx.inputs[6])
        else:
            mx.inputs[6].default_value = base.default_value
        t2.links.new(tex.outputs["Color"], mx.inputs[7])
        k = t2.nodes.new("ShaderNodeMath"); k.operation = "MULTIPLY"
        k.inputs[1].default_value = spec.get("photo_strength", 1.0)
        t2.links.new(tex.outputs["Alpha"], k.inputs[0])
        t2.links.new(k.outputs[0], mx.inputs[0])
        t2.links.new(mx.outputs[2], base)
