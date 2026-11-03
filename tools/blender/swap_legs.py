"""Give a rigged party model another rigged party model's lower legs (both on the same 65-bone skeleton).

blender --background --python swap_legs.py -- <target.glb> <donor.glb> <out.glb> [--cut 0.50] [--overlap 0.03] [--back 0.075]
    [--boot-top 0.25] [--no-recolor]

Everything of the target's legs below --cut (metres, just under the knee) is dropped and the donor's legs from
there down are joined on with their own texture and skin weights, unchanged: the skeletons are the same, so the
donor's legs fit the bones as they are. The donor's piece reaches --overlap higher, and the target's trouser
legs are gathered in over the last 10 cm onto it (5% outside), so the seam reads as trousers tucked into boots.
Only the donor's legs move over (a box, --back metres behind the middle at most): a cloak hanging behind
the calves stays behind. The target's legs are cut along a plane, so the trouser hem is a straight edge.
The donor's legs are recoloured to the target's own colours (a copy of the donor's texture, the texels its legs use):
above --boot-top the target's trouser colour, below it the target's own boot colour, each matched by mean and
spread so the donor's folds and shading stay, with a darker boot rim at the line. --no-recolor keeps the donor's.
"""
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
target_glb, donor_glb, out_glb = argv[:3]


def opt(name, default):
    return float(argv[argv.index(name) + 1]) if name in argv else default


CUT = opt("--cut", 0.50)
OVER = opt("--overlap", 0.03)
BACK = opt("--back", 0.075)
BOOT_TOP = opt("--boot-top", 0.25)
RECOLOR = "--no-recolor" not in argv
BAND = 0.10

bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    objs = [o for o in bpy.data.objects if o not in before]
    rig = next(o for o in objs if o.type == "ARMATURE")
    body = next(o for o in objs if o.type == "MESH" and o.parent is rig and any(m.type == "ARMATURE" for m in o.modifiers)
                and o.name.startswith("body"))
    body.data.transform(body.matrix_world)
    body.matrix_world = Matrix.Identity(4)
    return objs, rig, body


t_objs, rig, body = load(target_glb)
weapon = next((o for o in t_objs if o.name.startswith("weapon")), None)
for o in t_objs:
    if o.type == "MESH" and o not in (body, weapon):
        bpy.data.objects.remove(o, do_unlink=True)
bpy.context.scene.frame_set(0)
for t in rig.animation_data.nla_tracks:
    t.mute = True
rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
d_objs, d_rig, d_body = load(donor_glb)


def chain(r, side):
    """Points down the leg's bones (knee to toe), for distance tests."""
    pts = []
    for b in (f"thigh_{side}", f"calf_{side}", f"foot_{side}", f"ball_{side}"):
        bn = r.data.bones[b]
        h, t = np.array(bn.head_local[:]), np.array(bn.tail_local[:])
        pts += [h + (t - h) * s for s in np.linspace(0, 1, 12)]
    return np.array(pts)


def near_leg(co, r, radius):
    out = np.zeros(len(co), bool)
    for side, sx in (("l", 1), ("r", -1)):
        ch = chain(r, side)
        d = np.min(np.linalg.norm(co[:, None, :] - ch[None, :, :], axis=2), axis=1)
        out |= (d < radius) & (co[:, 0] * sx > 0)
    return out


# the donor's lower legs: near the leg bones, below the cut plus the overlap
dco = np.array([v.co[:] for v in d_body.data.vertices])
# a cloak can hang right against the backs of the calves (Locklear's starts 8 cm behind the leg's front, 2 cm
# behind the calf), so the donor's legs are a box: each side of the middle, out to 19 cm (26 cm at the feet), at most BACK behind
keep = ((dco[:, 2] < CUT + OVER) & (dco[:, 1] < BACK)
        & (np.abs(dco[:, 0]) < np.where(dco[:, 2] < 0.12, 0.26, 0.19)))  # the feet splay wider than the legs
bm = bmesh.new()
bm.from_mesh(d_body.data)
bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(~keep)[0]], context="VERTS")
loose = [v for v in bm.verts if not v.link_faces]
bmesh.ops.delete(bm, geom=loose, context="VERTS")
# a straight top edge too, a little under the overlap: the ragged one poked out through the trousers
bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, CUT + OVER - 0.008),
                       plane_no=(0, 0, 1), dist=1e-5, clear_outer=True)
bm.to_mesh(d_body.data)
bm.free()
dco = np.array([v.co[:] for v in d_body.data.vertices])
# and the overlap drawn in by up to 12% toward each leg's middle, so it stays inside the gathered trouser leg
for sx in (1, -1):
    sd = dco[:, 0] * sx > 0
    ring = sd & (np.abs(dco[:, 2] - CUT) < 0.012)
    mid = (np.percentile(dco[ring, :2], 3, 0) + np.percentile(dco[ring, :2], 97, 0)) / 2
    t = np.clip((dco[:, 2] - (CUT - 0.03)) / (OVER + 0.03), 0, 1)[:, None]
    dco[sd, :2] = mid + (dco[sd, :2] - mid) * (1 - 0.12 * t[sd])
d_body.data.vertices.foreach_set("co", dco.astype(np.float32).ravel())
d_body.data.update()
# only the leg's own bones move it: Locklear's calves carry some pelvis weight from his cloak, which his cloak
# hides but bare legs would show as flaps left behind when the knees bend
LEG_BONES = ("thigh", "calf", "foot", "ball")
gname = {g.index: g.name for g in d_body.vertex_groups}
stripped = 0
for v, c in zip(d_body.data.vertices, dco):
    side = "_l" if c[0] > 0 else "_r"
    ok = lambda n: n.endswith(side) and n.split("_")[0] in LEG_BONES
    keep_w = {g.group: g.weight for g in v.groups if ok(gname[g.group])}
    total = sum(keep_w.values())
    if total < 1e-4:  # none left: the nearest of this leg's bones
        bones = [f"{b}{side}" for b in LEG_BONES]
        dist = [np.linalg.norm(np.array(d_rig.data.bones[b].head_local[:]) * 0.5 + np.array(d_rig.data.bones[b].tail_local[:]) * 0.5 - c) for b in bones]
        keep_w, total = {d_body.vertex_groups[bones[int(np.argmin(dist))]].index: 1.0}, 1.0
    for g in list(v.groups):
        if g.group not in keep_w:
            d_body.vertex_groups[g.group].remove([v.index])
            stripped += 1
    for gi, wv in keep_w.items():
        d_body.vertex_groups[gi].add([v.index], wv / total, "REPLACE")
print(f"donor legs: {stripped} weights to other bones than the legs' own removed")
print(f"donor legs: {len(dco)} vertices")


def texels(obj, mi):
    """The material's image as an (H, W, 4) array, and the image."""
    m = obj.data.materials[mi]
    img = next(n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image)
    w, h = img.size
    return np.array(img.pixels[:], np.float32).reshape(h, w, 4), img


def face_samples(obj, sel):
    """Texture colour at the middle of each face whose centre sel() picks, from the face's own material."""
    me = obj.data
    co = np.array([v.co[:] for v in me.vertices])
    uv = np.zeros(len(me.loops) * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    cache, out = {}, []
    for p in me.polygons:
        if not sel(co[list(p.vertices)].mean(0)):
            continue
        if p.material_index not in cache:
            cache[p.material_index] = texels(obj, p.material_index)[0]
        px = cache[p.material_index]
        h, w = px.shape[:2]
        u = uv[list(p.loop_indices)].mean(0)
        out.append(px[int(u[1] * h) % h, int(u[0] * w) % w, :3])
    return np.array(out)


# the target's own trouser and boot colours, measured before its lower legs go
tco = np.array([v.co[:] for v in body.data.vertices])


def leg_side(c):
    return abs(c[0]) < 0.25 and c[1] < BACK


want = {"trouser": face_samples(body, lambda c: leg_side(c) and CUT - 0.10 < c[2] < CUT + 0.08),
        "boot": face_samples(body, lambda c: leg_side(c) and 0.04 < c[2] < 0.18)}

# the target's lower legs go, along a clean cut: the legs' faces are split at the cut plane first, so the
# trouser hem is a straight edge rather than whichever triangles happened to reach below it
leg = near_leg(tco, rig, 0.2)
bm = bmesh.new()
bm.from_mesh(body.data)
bm.verts.ensure_lookup_table()
leg_faces = list({f for i in np.nonzero(leg & (tco[:, 2] < CUT + 0.05))[0] for f in bm.verts[i].link_faces})
geom = list({v for f in leg_faces for v in f.verts}) + list({e for f in leg_faces for e in f.edges}) + leg_faces
bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, CUT), plane_no=(0, 0, 1), dist=1e-5)
bm.verts.ensure_lookup_table()
bco = np.array([v.co[:] for v in bm.verts])
drop = near_leg(bco, rig, 0.2) & (bco[:, 2] < CUT - 1e-4)
bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(drop)[0]], context="VERTS")
bm.to_mesh(body.data)
bm.free()
print(f"target: dropped {drop.sum()} lower-leg vertices")

# the target's trouser legs gathered in onto the donor's legs over the last 10 cm: each height's section (3-97%)
# goes onto the donor's section at the cut, 5% outside, fading back to the target's own shape at the band's top
tco = np.array([v.co[:] for v in body.data.vertices])
leg = near_leg(tco, rig, 0.2)
for side, sx in (("l", 1), ("r", -1)):
    dm = (dco[:, 0] * sx > 0) & (np.abs(dco[:, 2] - CUT) < 0.012)
    d_lo, d_hi = np.percentile(dco[dm, :2], 3, 0), np.percentile(dco[dm, :2], 97, 0)
    d_c, d_h = (d_lo + d_hi) / 2, (d_hi - d_lo) / 2 * 1.05
    sel = np.nonzero(leg & (tco[:, 0] * sx > 0) & (tco[:, 2] < CUT + BAND))[0]
    new = tco.copy()
    for i in sel:
        z = tco[i, 2]
        sl = sel[np.abs(tco[sel, 2] - z) < 0.012]
        lo, hi = np.percentile(tco[sl, :2], 3, 0), np.percentile(tco[sl, :2], 97, 0)
        c, h = (lo + hi) / 2, np.maximum((hi - lo) / 2, 1e-3)
        f = np.clip((z - CUT) / BAND, 0, 1)
        f = f * f * (3 - 2 * f)
        tc, th = d_c + f * (c - d_c), d_h + f * (h - d_h)
        new[i, :2] = tc + (tco[i, :2] - c) / h * th
    # the sections are only boxes: wherever the gathered trousers still dip inside the donor's leg, push them out
    # to just clear it (by angle round the leg's middle, against the donor's widest point at that height)
    dsd = (dco[:, 0] * sx > 0) & (dco[:, 2] > CUT - 0.03)
    for i in sel:
        z = new[i, 2]
        if z > CUT + OVER + 0.03:
            continue
        nb = dsd & (np.abs(dco[:, 2] - z) < 0.012)
        if not nb.any():
            continue
        v = new[i, :2] - d_c
        r = np.linalg.norm(v)
        dv = dco[nb, :2] - d_c
        ang = np.abs(np.angle(np.exp(1j * (np.arctan2(dv[:, 1], dv[:, 0]) - np.arctan2(v[1], v[0])))))
        near = ang < 0.35
        if near.any():
            need = np.linalg.norm(dv[near], axis=1).max() * 1.03 + 0.003
            if r < need:
                new[i, :2] = d_c + v / max(r, 1e-6) * need
    tco[sel] = new[sel]
    print(f"trouser leg {side}: gathered from {2 * h[0]:.3f} x {2 * h[1]:.3f} onto "
          f"{2 * d_h[0]:.3f} x {2 * d_h[1]:.3f} m at {CUT:.2f} m")
body.data.vertices.foreach_set("co", tco.astype(np.float32).ravel())
body.data.update()


def recolor(obj):
    """Repaint the donor legs' texels in the target's colours (into a new image: the donor file is untouched)."""
    me = obj.data
    mi = me.polygons[0].material_index
    px, img = texels(obj, mi)
    h, w = px.shape[:2]
    co = np.array([v.co[:] for v in me.vertices])
    uv = np.zeros(len(me.loops) * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2) * (w, h) - 0.5

    def raster(vals):
        """A per-vertex value at every texel the legs use (each triangle rasterised in UV space, the value
        interpolated across it), a few texels of margin round each island so filtering and mipmaps blend into
        the same colours, and which face each texel belongs to."""
        out = np.full((h, w, vals.shape[1]), np.nan, np.float32)
        fmap = np.full((h, w), -1, np.int32)
        for p in me.polygons:
            li, vi = list(p.loop_indices), list(p.vertices)
            for k in range(1, len(li) - 1):
                t = uv[[li[0], li[k], li[k + 1]]]
                v3 = vals[[vi[0], vi[k], vi[k + 1]]]
                x0, y0 = np.floor(t.min(0)).astype(int)
                x1, y1 = np.ceil(t.max(0)).astype(int)
                x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w - 1), min(y1, h - 1)
                d = (t[1, 1] - t[2, 1]) * (t[0, 0] - t[2, 0]) + (t[2, 0] - t[1, 0]) * (t[0, 1] - t[2, 1])
                if x1 < x0 or y1 < y0 or abs(d) < 1e-9:
                    continue
                gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
                a = ((t[1, 1] - t[2, 1]) * (gx - t[2, 0]) + (t[2, 0] - t[1, 0]) * (gy - t[2, 1])) / d
                b = ((t[2, 1] - t[0, 1]) * (gx - t[2, 0]) + (t[0, 0] - t[2, 0]) * (gy - t[2, 1])) / d
                c = 1 - a - b
                ins = (a > -0.02) & (b > -0.02) & (c > -0.02)
                out[gy[ins], gx[ins]] = (a[ins, None] * v3[0] + b[ins, None] * v3[1] + c[ins, None] * v3[2])
                fmap[gy[ins], gx[ins]] = p.index
        for _ in range(6):
            pad = np.pad(out, ((1, 1), (1, 1), (0, 0)), constant_values=np.nan)
            fpad = np.pad(fmap, 1, constant_values=-1)
            nbs = [(pad[1:-1, :-2], fpad[1:-1, :-2]), (pad[1:-1, 2:], fpad[1:-1, 2:]),
                   (pad[:-2, 1:-1], fpad[:-2, 1:-1]), (pad[2:, 1:-1], fpad[2:, 1:-1])]
            nb = np.stack([n for n, _ in nbs])
            fill = np.isnan(out[..., 0]) & ~np.all(np.isnan(nb[..., 0]), 0)
            out[fill] = np.nanmean(nb[:, fill], 0)
            for _, fn in reversed(nbs):
                take = fill & (fn >= 0)
                fmap[take] = fn[take]
        return out, fmap

    zmap, fmap = raster(co[:, 2:3])
    zmap = zmap[..., 0]
    # the backs of the donor's legs can be painted darker (Locklear's were under his cloak when his texture was
    # made): where a face's own colour is far from the colour the fronts of the legs have at its height it is
    # brought to it, blended smoothly from face to face through the vertices; small differences (folds, seams,
    # the boot against the foot) stay, and so do the feet, which no cloak covered
    nf = len(me.polygons)
    ok = fmap >= 0
    fid = fmap[ok]
    cnt = np.bincount(fid, minlength=nf)
    fcol = np.stack([np.bincount(fid, px[ok, ch], minlength=nf) for ch in range(3)], 1) / np.maximum(cnt, 1)[:, None]
    fz = np.array([co[list(p.vertices), 2].mean() for p in me.polygons])
    has = cnt > 0
    front = has & (np.array([p.normal[1] for p in me.polygons]) < -0.4)
    want_col = np.zeros((nf, 3))
    for i in range(nf):
        near = front & (np.abs(fz - fz[i]) < 0.03)
        want_col[i] = np.median(fcol[near], 0) if near.any() else fcol[i]
    lum_r = np.log(np.maximum(want_col.mean(1), 1e-3) / np.maximum(fcol.mean(1), 1e-3))
    s_ = np.clip((np.abs(lum_r) - 0.12) / 0.25, 0, 1)
    s_ = s_ * s_ * (3 - 2 * s_) * np.clip((fz - 0.10) / 0.05, 0, 1)
    # shifted rather than scaled: a near-black face scaled up comes out the wrong hue
    shift = (want_col - fcol) * s_[:, None]
    shift[~has] = 0
    vs, vn = np.zeros((len(co), 3)), np.zeros(len(co))
    for p in me.polygons:
        for vi in p.vertices:
            vs[vi] += shift[p.index]
            vn[vi] += 1
    smap = np.nan_to_num(raster(vs / np.maximum(vn, 1)[:, None])[0])
    print(f"faces brought to their height's colour: {(s_ > 0.5).sum()} of {has.sum()}")
    used = ~np.isnan(zmap)
    rgb, zz = np.clip(px[used, :3] + smap[used], 0, 1), zmap[used]
    have = {"trouser": rgb[zz > BOOT_TOP + 0.02], "boot": rgb[(zz > 0.04) & (zz < BOOT_TOP - 0.02)]}
    out = {}
    for k in ("trouser", "boot"):
        m_s, s_s = have[k].mean(0), have[k].std(0) + 1e-3
        m_t, s_t = want[k].mean(0), want[k].std(0) + 1e-3
        out[k] = (rgb - m_s) * np.clip(s_t / s_s, 0.6, 1.6) + m_t
        print(f"recolour {k}: {np.round(m_s * 255).astype(int)} -> {np.round(m_t * 255).astype(int)}")
    f = np.clip((zz - (BOOT_TOP - 0.006)) / 0.012, 0, 1)[:, None]  # 1: trouser
    f = f * f * (3 - 2 * f)
    new = out["boot"] * (1 - f) + out["trouser"] * f
    # the boot's rim a shade darker, and the trousers just over it in the shadow of the tuck
    rim = np.exp(-(((zz - (BOOT_TOP - 0.008)) / 0.006) ** 2))[:, None]
    tuck = np.exp(-(((zz - (BOOT_TOP + 0.012)) / 0.012) ** 2))[:, None]
    px[used, :3] = np.clip(new * (1 - 0.30 * rim - 0.18 * tuck), 0, 1)
    out_img = bpy.data.images.new(img.name + "_recolored", w, h, alpha=True)
    out_img.colorspace_settings.name = img.colorspace_settings.name
    out_img.pixels.foreach_set(px.ravel())
    out_img.pack()
    for n in me.materials[mi].node_tree.nodes:
        if n.type == "TEX_IMAGE" and n.image is img:
            n.image = out_img
    print(f"recoloured {used.sum()} texels of {img.name} ({w}x{h}), boot top at {BOOT_TOP:.2f} m")


if RECOLOR:
    recolor(d_body)

# join: vertex groups match by bone name, the donor's texture comes along as its own material
for o in d_objs:
    if o is not d_body:
        bpy.data.objects.remove(o, do_unlink=True)
for m in list(d_body.modifiers):
    d_body.modifiers.remove(m)
bpy.ops.object.select_all(action="DESELECT")
d_body.select_set(True)
body.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
for o in [o for o in bpy.data.objects if o.type == "ARMATURE" and o is not rig]:
    bpy.data.objects.remove(o, do_unlink=True)

for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.object.select_all(action="DESELECT")
for o in [rig, body] + ([weapon] if weapon else []):
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_yup=True,
                          use_selection=True, export_image_format="WEBP", export_skins=True,
                          export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
                          export_def_bones=False, export_apply=False, export_extras=True,
                          export_draco_mesh_compression_enable=True)
print(f"wrote {out_glb}: {len(body.data.vertices)} vertices, {os.path.getsize(out_glb) / 1e6:.1f} MB")
