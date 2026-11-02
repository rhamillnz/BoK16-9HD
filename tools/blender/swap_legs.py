"""Give a rigged party model another rigged party model's lower legs (both on the same 65-bone skeleton).

blender --background --python swap_legs.py -- <target.glb> <donor.glb> <out.glb> [--cut 0.50] [--overlap 0.03] [--back 0.075]

Everything of the target's legs below --cut (metres, just under the knee) is dropped and the donor's legs from
there down are joined on with their own texture and skin weights, unchanged: the skeletons are the same, so the
donor's legs fit the bones as they are. The donor's piece reaches --overlap higher, and the target's trouser
legs are gathered in over the last 10 cm onto it (5% outside), so the seam reads as trousers tucked into boots.
Only the donor's legs move over (a box, --back metres behind the middle at most): a cloak hanging behind
the calves stays behind.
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
bm.to_mesh(d_body.data)
bm.free()
dco = np.array([v.co[:] for v in d_body.data.vertices])
print(f"donor legs: {len(dco)} vertices")

# the target's lower legs go
tco = np.array([v.co[:] for v in body.data.vertices])
leg = near_leg(tco, rig, 0.2)
drop = leg & (tco[:, 2] < CUT)
bm = bmesh.new()
bm.from_mesh(body.data)
bm.verts.ensure_lookup_table()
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
    tco[sel] = new[sel]
    print(f"trouser leg {side}: gathered from {2 * h[0]:.3f} x {2 * h[1]:.3f} onto "
          f"{2 * d_h[0]:.3f} x {2 * d_h[1]:.3f} m at {CUT:.2f} m")
body.data.vertices.foreach_set("co", tco.astype(np.float32).ravel())
body.data.update()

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
