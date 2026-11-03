"""Rig a sheet-built character (hy_build.sh's merged.blend) onto the game's party skeleton and animations.

blender --background --python rig_sheet.py -- <merged.blend> <party.glb> <out.glb> [--tris 40000] [--preview DIR]
                                                                  [--head-scale 0.9] [--chin 0.85] [--add-feet]

The party model (public/models/party/<name>.glb) supplies the 65-bone rig in its T-pose rest, its seven clips and
its hand-held weapon. Its body meshes are only used as a weight source and are dropped:

1. the sheet mesh is scaled to the party model's height and cut down to --tris triangles;
2. the arm angle of the sheet's A-pose is measured, and the rig's upper arms are posed to match it;
3. the party body, deformed into that pose, gives its skin weights to the sheet mesh (nearest surface);
4. each sheet vertex is moved back through the inverse of its blended bone transform, so the mesh sits in the rig's
   own rest pose and the rig, its rest pose and its clips are exported unchanged.
Vertices whose nearest bone is a leg but which hang 4-12 cm clear of it (cloak skirts) blend over to the pelvis.
--add-feet puts MakeHuman shoes (assets/shoes03) under boots that the sheet cut off at the ground.
"""
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:]
src_blend, party_glb, out_glb = argv[:3]


def opt(name, default):
    return argv[argv.index(name) + 1] if name in argv else default


TRIS = int(opt("--tris", 40000))
PREVIEW = opt("--preview", None)
HEAD_SCALE = float(opt("--head-scale", 1.0))
CHIN = float(opt("--chin", 1.0))
ADD_FEET = "--add-feet" in argv

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(party_glb))
rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
weapon = bpy.data.objects.get("weapon")
skinned = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent is rig
           and any(m.type == "ARMATURE" for m in o.modifiers)]
for o in list(bpy.context.scene.objects):
    if o.type in ("MESH", "EMPTY") and o is not weapon and o not in skinned:
        bpy.data.objects.remove(o, do_unlink=True)
for o in skinned:  # rest pose shapes, armature space
    o.data.transform(o.matrix_world)
    o.matrix_world = Matrix.Identity(4)
bpy.context.scene.frame_set(0)
for t in rig.animation_data.nla_tracks:
    t.mute = True
rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)
bpy.context.view_layer.update()


def eval_mesh(objs):
    """Evaluated (posed) vertices, faces and vertex-group weights of several skinned meshes, joined."""
    dg = bpy.context.evaluated_depsgraph_get()
    names = [g.name for g in objs[0].vertex_groups]
    V, F, Wt, off = [], [], [], 0
    for o in objs:
        oe = o.evaluated_get(dg)
        me = oe.to_mesh()
        V.append(np.array([v.co[:] for v in me.vertices]))
        F += [[off + i for i in p.vertices] for p in me.polygons]
        idx = {g.index: names.index(g.name) for g in o.vertex_groups if g.name in names}
        w = np.zeros((len(o.data.vertices), len(names)), np.float32)
        for v in o.data.vertices:
            for g in v.groups:
                if g.group in idx:
                    w[v.index, idx[g.group]] = g.weight
        Wt.append(w)
        off += len(me.vertices)
        oe.to_mesh_clear()
    return np.concatenate(V), F, np.concatenate(Wt), names


V0, F0, _, _ = eval_mesh(skinned)
old_h = V0[:, 2].max() - V0[:, 2].min()

# ---------------------------------------------------------------- sheet mesh: scale, place, decimate
with bpy.data.libraries.load(os.path.abspath(src_blend)) as (s, d):
    d.objects = ["ref_body"]
body = d.objects[0]
bpy.context.scene.collection.objects.link(body)
body.name = "body"
body.data.transform(body.matrix_world)
body.matrix_world = Matrix.Identity(4)
co = np.array([v.co[:] for v in body.data.vertices])
lo, hi = co.min(0), co.max(0)
s = old_h / (hi[2] - lo[2])
pel = rig.data.bones["pelvis"].head_local
headv = co[co[:, 2] > hi[2] - 0.13 * (hi[2] - lo[2])]
cx, cy = float(np.median(headv[:, 0])), float(np.median(headv[:, 1]))
chin_z = (body["chin_z"] - lo[2]) * s + V0[:, 2].min() if "chin_z" in body else None
body.data.transform(Matrix.Translation((0, 0, V0[:, 2].min())) @ Matrix.Diagonal((s, s, s, 1))
                    @ Matrix.Translation((-cx, -cy, -lo[2])))
ntri = sum(len(p.vertices) - 2 for p in body.data.polygons)
if ntri > TRIS:
    dm = body.modifiers.new("dec", "DECIMATE"); dm.ratio = TRIS / ntri
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.modifier_apply(modifier="dec")
print(f"sheet mesh: x{s:.3f} to {old_h:.3f} m, {sum(len(p.vertices) - 2 for p in body.data.polygons)} tris")

# ---------------------------------------------------------------- feet the sheet never showed
# A sheet that hides the feet (Owyn's boots stand in ground mist) gives boots cut off flat at the ground, which look
# set in concrete. --add-feet does what the MetaHuman builds do: MakeHuman's shoes03 (CC0, the MPFB-fitted copy in
# assets/shoes03, with the foot box it was fitted to) is mapped from that foot box onto the party model's own feet,
# turned with them, a man's size, and the sheet's baggy lower leg is slimmed into a fitted boot over it. The shoe
# is coloured from the boot's own leather; its weights come from the party model's feet below like everything else.
if ADD_FEET:
    import json
    me = body.data
    ground = V0[:, 2].min()
    u = old_h / 1.8
    asset = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "shoes03")
    boxes = json.load(open(os.path.join(asset, "shoes.json")))["feet"]
    sv, sf = [], []
    for line in open(os.path.join(asset, "shoes.obj")):
        if line.startswith("v "):
            sv.append(tuple(map(float, line.split()[1:4])))
        elif line.startswith("f "):
            sf.append([int(i) - 1 for i in line.split()[1:]])
    sv = np.array(sv)
    allco = np.array([v.co[:] for v in me.vertices])

    # the boot's leather colour: the texture under the bottom of the boot shafts (sRGB pixels -> linear)
    feet_idx = set(np.nonzero(allco[:, 2] < ground + 0.12 * u)[0].tolist())
    uvl = me.uv_layers.active.data
    samples = {}
    for p in me.polygons:
        if all(i in feet_idx for i in p.vertices):
            samples.setdefault(p.material_index, []).extend(uvl[li].uv[:] for li in p.loop_indices)
    mi, uvs = max(samples.items(), key=lambda kv: len(kv[1]))
    img = next(n.image for n in me.materials[mi].node_tree.nodes if n.type == "TEX_IMAGE" and n.image)
    iw, ih = img.size
    px = np.empty(iw * ih * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(ih, iw, 4)
    uvs = np.array(uvs) % 1.0
    col = np.mean(px[(uvs[:, 1] * (ih - 1)).astype(int), (uvs[:, 0] * (iw - 1)).astype(int), :3], axis=0)
    col = col ** 2.2 * 0.9  # a shade darker: the shoe takes the scuffs and the dirt
    sm = bpy.data.materials.new("shoes")
    sm.use_nodes = True
    sm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*col, 1)
    me.materials.append(sm)
    shoe_mat = len(me.materials) - 1

    bm = bmesh.new()
    bm.from_mesh(me)
    orig = list(bm.verts)
    for side, key, sx in (("l", "left", 1), ("r", "right", -1)):
        # the foot frame from the rig's bones (heel to toe along, outward across)
        fb = np.array(rig.data.bones[f"foot_{side}"].head_local[:2])
        bb = np.array(rig.data.bones[f"ball_{side}"].head_local[:2])
        along = (bb - fb) / np.linalg.norm(bb - fb)  # heel to toe
        across = np.array([-along[1], along[0]])
        if np.sign(across[0]) != sx:
            across = -across  # toward the outside of the foot
        c = fb
        # the MPFB shoe in its foot's box (straight ahead: along = -y, across = outward x), normalised
        a_ = boxes[key]
        m = sv[:, 0] > 0 if key == "left" else sv[:, 0] < 0
        v = sv[m]
        t_al = (a_["max"][1] - v[:, 1]) / (a_["max"][1] - a_["min"][1])
        ox = (v[:, 0] - a_["min"][0]) / (a_["max"][0] - a_["min"][0])
        t_ac = ox if key == "left" else 1 - ox
        t_z = (v[:, 2] - a_["min"][2]) / (a_["max"][2] - a_["min"][2])
        # a man's shoe on the skeleton's foot: 27.5 cm for 1.8 m, heel 5 cm behind the ankle, the MPFB proportions
        L = 0.275 * u
        k = L / (a_["max"][1] - a_["min"][1])
        W = (a_["max"][0] - a_["min"][0]) * k
        xy = c + np.outer(-0.05 * u + t_al * L, along) + np.outer((t_ac - 0.5) * W, across)
        z = ground + t_z * (a_["max"][2] - a_["min"][2]) * k
        hem, cut = ground + 0.05 * k, ground + 0.058 * k
        loc = np.c_[(xy - c) @ along, (xy - c) @ across]
        band = (z > hem - 0.005) & (z < cut + 0.008)
        clo, chi = loc[band].min(0), loc[band].max(0)
        hc_, hh_ = (clo + chi) / 2, (chi - clo) / 2 / 0.92  # the hem 8% outside the shoe's collar
        # the leg: the sheet draws baggy trousers over a wide, straight boot (16 cm across), far wider than the boots
        # on the sheet. From the knee down it is slimmed into a fitted boot: 13.5 x 15 cm at the boot top (28 cm up),
        # narrowing to the hem round the shoe's collar, and centred down onto the foot. Each height's section is
        # measured (3-97%, so torn rags do not count) and mapped onto that target, so the texture stays put.
        z_top, z_boot = ground + 0.46 * u, ground + 0.28 * u
        boot_h = np.array([0.075, 0.0675]) * u
        near = [v_ for v_ in orig if v_.co.z < z_top and v_.co.x * sx > 0
                and np.hypot(*(np.array(v_.co[:2]) - fb)) < 0.2 * u]
        sh = np.array([v_.co[:] for v_ in near])
        sloc = np.c_[(sh[:, :2] - c) @ along, (sh[:, :2] - c) @ across]
        top = np.abs(sh[:, 2] - z_boot) < 0.012 * u
        boot_c = np.array([hc_[0], 0.5 * (np.percentile(sloc[top, 1], 3) + np.percentile(sloc[top, 1], 97))])
        slabs = {}
        for v_, pl in zip(near, sloc):
            zc = max(v_.co.z, hem)
            key_ = round((zc - ground) / (0.006 * u))
            if key_ not in slabs:
                sel = np.abs(np.maximum(sh[:, 2], hem) - zc) < 0.012 * u
                blo, bhi = np.percentile(sloc[sel], 3, 0), np.percentile(sloc[sel], 97, 0)
                slabs[key_] = ((blo + bhi) / 2, np.maximum((bhi - blo) / 2, 1e-3))
            bc_, bh_ = slabs[key_]
            if zc <= z_boot:
                f = (zc - hem) / (z_boot - hem)
                tc, th = hc_ + f * (boot_c - hc_), hh_ + f * (boot_h - hh_)
            else:
                f = (zc - z_boot) / (z_top - z_boot)
                f = f * f * (3 - 2 * f)
                tc, th = boot_c + f * (bc_ - boot_c), np.minimum(boot_h + f * (bh_ - boot_h), np.maximum(bh_, boot_h))
            q = tc + (pl - bc_) / bh_ * th
            w_ = c + along * q[0] + across * q[1]
            v_.co.x, v_.co.y, v_.co.z = w_[0], w_[1], zc
        th_ = hh_
        keep = z < cut
        new = [bm.verts.new((x_, y_, z_)) if kp else None for (x_, y_), z_, kp in zip(xy, z, keep)]
        remap = {old: j for j, old in enumerate(np.nonzero(m)[0])}
        for fc in sf:
            if all(i in remap and new[remap[i]] is not None for i in fc):
                try:
                    f_ = bm.faces.new([new[remap[i]] for i in fc])
                except ValueError:
                    continue
                f_.material_index = shoe_mat
                f_.smooth = True
        bm.verts.ensure_lookup_table()
        print(f"shoe {side}: {L:.3f} m long, {W:.3f} m wide, cut at {cut - ground:.3f} m; boot hem "
              f"{2 * th_[0]:.3f} x {2 * th_[1]:.3f} m at {hem - ground:.3f} m")
    bm.to_mesh(me)
    bm.free()
    me.update()

# ---------------------------------------------------------------- arm angle of the A-pose
bco = np.array([v.co[:] for v in body.data.vertices])
bvh = BVHTree.FromPolygons([Vector(c) for c in bco], [tuple(p.vertices) for p in body.data.polygons])


def inside(p):
    loc, nrm, _, _ = bvh.find_nearest(Vector(p))
    return loc is not None and (Vector(p) - loc).dot(nrm) < 0


def arm_angle(side):
    b = rig.data.bones[f"upperarm_{side}"]
    sh = np.array(b.head_local[:])
    length = (b.length + rig.data.bones[f"lowerarm_{side}"].length)
    sx = 1 if side == "l" else -1
    best = (-1, 0)
    for deg in range(0, 76, 3):
        a = math.radians(deg)
        dirv = np.array([sx * math.cos(a), 0, -math.sin(a)])
        score = sum(inside(sh + dirv * length * t) for t in np.linspace(0.35, 0.95, 13))
        if score > best[0]:
            best = (score, deg)
    print(f"arm {side}: {best[1]} degrees down ({best[0]}/13 samples inside)")
    return math.radians(best[1])


for side in ("l", "r"):
    a = arm_angle(side)
    sx = 1 if side == "l" else -1
    R = Matrix.Rotation(sx * a, 4, "Y")  # arm points down: rotate about the forward axis (this was -sx, which raised them)
    pb = rig.pose.bones[f"upperarm_{side}"]
    rest = pb.bone.matrix_local
    pb.matrix_basis = rest.inverted() @ Matrix.Translation(rest.to_translation()) @ R \
        @ Matrix.Translation(-rest.to_translation()) @ rest
bpy.context.view_layer.update()

# ---------------------------------------------------------------- weights from the posed party body
V1, F1, W1, names = eval_mesh(skinned)
pbvh = BVHTree.FromPolygons([Vector(c) for c in V1], F1)
bw = np.zeros((len(bco), len(names)), np.float32)
dist = np.zeros(len(bco))
for i, c in enumerate(bco):
    loc, _, fi, dist[i] = pbvh.find_nearest(Vector(c))
    f = F1[fi]
    P = V1[f[:3]]
    # barycentric weights on the nearest face's first triangle
    v0, v1, v2 = P[1] - P[0], P[2] - P[0], np.array(loc[:]) - P[0]
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    if abs(den) < 1e-12:
        l = np.array([1.0, 0, 0])
    else:
        lb = (d11 * d20 - d01 * d21) / den; lc = (d00 * d21 - d01 * d20) / den
        l = np.clip(np.array([1 - lb - lc, lb, lc]), 0, 1); l /= l.sum()
    bw[i] = l @ W1[f[:3]]
# cloak skirts hanging well clear of the legs follow the hips, not the nearest thigh or calf (or they bend like
# trousers when walking); boots and the legs themselves keep their own weights
FAR0, FAR1 = 0.04, 0.12
legs = [names.index(n) for n in ("thigh_l", "thigh_r", "calf_l", "calf_r")]
ankle = max(rig.data.bones["foot_l"].head_local.z, rig.data.bones["foot_r"].head_local.z)
leggy = np.isin(np.argmax(bw, 1), legs) & (bco[:, 2] > ankle + 0.12)
t = np.clip((dist - FAR0) / (FAR1 - FAR0), 0, 1) * leggy
bw = (1 - t[:, None]) * bw
bw[:, names.index("pelvis")] += t
print(f"{(t > 0.5).mean() * 100:.0f}% of vertices follow the hips")
# keep the four strongest bones per vertex (glTF skins), normalised
order = np.argsort(-bw, 1)[:, 4:]
np.put_along_axis(bw, order, 0, 1)
bw /= np.maximum(bw.sum(1, keepdims=True), 1e-8)
# head and neck weights by position, not copied: under the chin the nearest old surface is the old collar and
# shoulders, and a chin that copies neck or arm weights lags behind the face when the head turns (a stretched,
# smeared jaw). Everything from the chin up follows the head bone alone, fading to the neck over 3 cm below it and
# then to the upper spine. Packs and crossbows behind the head keep their own weights. With no chin measured (older
# merges) the head bone's height stands in for it.
hb = rig.data.bones["Head"].head_local
neck_z = rig.data.bones["neck_01"].head_local.z
u = old_h / 1.8
rel = bco - np.array(hb[:])
c = (chin_z - hb.z) if chin_z is not None else 0.0
# down to the bottom of the neck the painted head brings with it (merge_head.py --neck, 10 cm below the chin):
# anything lower keeps the old body's weights, and under the chin those are the old head's
low = min(neck_z - 0.03 * u, hb.z + c - 0.12 * u)
up = (bco[:, 2] > low) & (np.hypot(rel[:, 0], rel[:, 1]) < 0.16 * u) & (rel[:, 1] < 0.11 * u)
t_head = np.clip((rel[:, 2] - c + 0.03 * u) / (0.03 * u), 0, 1)
t_neck = np.clip((bco[:, 2] - neck_z + 0.03 * u) / (0.05 * u), 0, 1)
hw = np.zeros((up.sum(), len(names)), np.float32)
hw[:, names.index("Head")] = t_head[up]
hw[:, names.index("neck_01")] = (1 - t_head[up]) * t_neck[up]
hw[:, names.index("spine_03")] = (1 - t_head[up]) * (1 - t_neck[up])
bw[up] = hw
# the jaw: the measured chin_z can sit a couple of centimetres above the chin's underside, which then half follows
# the neck (and shrinks less with --head-scale): a long, jutting crescent of a chin. Everything in front of the throat
# down to the bottom of the chin goes with the head, fading over 2 cm back to the throat.
face = (bco[:, 2] > low) & (np.hypot(rel[:, 0], rel[:, 1]) < 0.22 * u) & (rel[:, 1] < 0.11 * u)
near_c = face & (np.abs(rel[:, 0]) < 0.03 * u)
lvl = near_c & (np.abs(rel[:, 2] - (c - 0.035 * u)) < 0.008 * u)
throat_y = bco[lvl, 1].min() if lvl.any() else hb.y - 0.06 * u  # front of the neck (the front is -y)
fwd = np.clip((throat_y - bco[:, 1]) / (0.02 * u), 0, 1)
jaw = face & (fwd > 0) & (rel[:, 2] > c - 0.1 * u) & (rel[:, 2] < c + 0.06 * u)
chin_bot = hb.z + c  # walk down the profile from the measured chin until it is back at the throat (the collar
for dz in np.arange(c, c - 0.08 * u, -0.004 * u):  # stands out in front again lower down)
    lv = near_c & (np.abs(rel[:, 2] - dz) < 0.003 * u)
    if lv.any() and bco[lv, 1].min() > throat_y - 0.006 * u:
        break
    chin_bot = hb.z + dz
jaw &= bco[:, 2] > chin_bot - 0.01 * u
hwj = np.maximum(bw[jaw, names.index("Head")], fwd[jaw])
bw[jaw] *= (1 - hwj)[:, None] / np.maximum(1 - bw[jaw, names.index("Head")], 1e-6)[:, None]
bw[jaw, names.index("Head")] = hwj
bw /= np.maximum(bw.sum(1, keepdims=True), 1e-8)
print(f"{up.sum()} head and neck vertices weighted by position; chin {c:+.3f} m from the head bone, "
      f"{(t_head[up] == 1).sum()} on the head alone; jaw {jaw.sum()} vertices down to "
      f"{chin_bot - hb.z:+.3f} m, throat at y {throat_y:.3f}")
# --chin 0.85 rounds off a long, jutting chin: from the mouth down (5.5 cm above the chin's underside) the chin is
# drawn up toward the mouth and back toward the throat by 15%, fading out at the mouth and the throat
if CHIN != 1:
    mouth_z = chin_bot + 0.055 * u
    below = np.clip((mouth_z - bco[:, 2]) / (0.03 * u), 0, 1)
    m_ = jaw & (bco[:, 2] < mouth_z)
    bco[m_, 2] += (1 - CHIN) * (mouth_z - bco[m_, 2]) * fwd[m_]
    bco[m_, 1] += (1 - CHIN) * 0.6 * (throat_y - bco[m_, 1]) * fwd[m_] * below[m_]
    print(f"chin rounded by {CHIN:.2f}: {m_.sum()} vertices")
# the sheets draw big, stylised heads: shrink the head about the top of the neck, fading out down the neck with
# the head bone's weight so there is no seam
if HEAD_SCALE != 1:
    piv = np.array(rig.data.bones["Head"].head_local[:])
    k = 1 - (1 - HEAD_SCALE) * bw[:, names.index("Head")]
    bco = piv + (bco - piv) * k[:, None]
    print(f"head scaled to {HEAD_SCALE:.2f}")

# ---------------------------------------------------------------- un-pose into the rig's rest
mats = np.array([np.array(rig.pose.bones[n].matrix @ rig.data.bones[n].matrix_local.inverted())
                 if n in rig.pose.bones else np.eye(4) for n in names])  # (B, 4, 4)
M = np.einsum("vb,bij->vij", bw, mats)
hom = np.concatenate([bco, np.ones((len(bco), 1))], 1)
rest_co = np.einsum("vij,vj->vi", np.linalg.inv(M), hom)[:, :3]
body.data.vertices.foreach_set("co", rest_co.astype(np.float32).ravel())
body.data.update()
for pb in rig.pose.bones:
    pb.matrix_basis = Matrix.Identity(4)

for n in names:
    body.vertex_groups.new(name=n)
for b, n in enumerate(names):
    vg = body.vertex_groups[n]
    idx = np.nonzero(bw[:, b] > 0)[0]
    for i in idx:
        vg.add([int(i)], float(bw[i, b]), "REPLACE")
for o in skinned:
    bpy.data.objects.remove(o, do_unlink=True)
body.parent = rig
am = body.modifiers.new("Armature", "ARMATURE"); am.object = rig

# game materials: the painted texture is base colour only (the studio renders' emission link is dropped)
for m in body.data.materials:
    nt = m.node_tree
    pb_ = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    for l in list(nt.links):
        if l.to_socket == pb_.inputs["Emission Color"]:
            nt.links.remove(l)
    pb_.inputs["Emission Strength"].default_value = 0.0
    pb_.inputs["Roughness"].default_value = 0.8
    pb_.inputs["Metallic"].default_value = 0.0
    for n in [n for n in nt.nodes if n.type in ("VERTEX_COLOR", "MIX") and not n.outputs[0].links]:
        nt.nodes.remove(n)

for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.object.select_all(action="DESELECT")
for o in [rig, body] + ([weapon] if weapon else []):
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
os.makedirs(os.path.dirname(os.path.abspath(out_glb)), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out_glb), export_format="GLB", export_yup=True,
                          use_selection=True, export_image_format="WEBP", export_skins=True,
                          export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
                          export_def_bones=False, export_apply=False, export_extras=True,
                          export_draco_mesh_compression_enable=True)
print(f"wrote {out_glb}: {len(body.data.vertices)} vertices, {os.path.getsize(out_glb) / 1e6:.1f} MB")
bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(os.path.abspath(out_glb))[0] + "_rig.blend")
print("DONE")
