"""Put a body inside a rigged sheet character's shell: the base character's body, carried onto the character's
fitted rig and shrunk or grown to sit just inside the shell.

blender -b -P layer_body.py -- <rigged.glb> <base_body.gltf> <out.blend> [--inset 0.006] [--grow 0.03] [--reach 0.05] [--hand-scale 1.4]

The sheet characters (rig_sheet.py and the fix_* steps after it) are one closed shell with nothing under it, so any
gap that opens in a pose shows the background. The base character (Universal Base Characters' Superhero_Male) is on
the same 65-bone skeleton, so its body can be carried onto the character's rig bone by bone: each bone maps its base
rest frame to the character's (limbs stretched along their length only, the hand and fingers scaled as a whole), and
the body's own skin weights blend those maps. Then each body vertex looks along its normal for the shell: where the
shell is inside the body, or less than --inset outside it, the body is pulled in to --inset under it; where the shell
is further out, the body grows towards it by at most --grow (a loose skirt or cloak stays loose). Shell hits further
than --reach behind the body are ignored. The moves are smoothed over the body, and the hands, which will replace the
sheet's hands, keep their shape. The body keeps its weights and UVs; it is saved as "under" next to the rig and
the shell ("body") in <out.blend>.
"""
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1:]
rigged, base_path, out_blend = argv[0], argv[1], argv[2]


def opt(name, default):
    return float(argv[argv.index(name) + 1]) if name in argv else default


INSET = opt("--inset", 0.006)
GROW = opt("--grow", 0.03)
REACH = opt("--reach", 0.05)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(rigged))
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
shell = bpy.data.objects["body"]
# --hand-scale: fix_arms.py sized the hand bones to the sheet's closed fists (15 cm, wrist to fingertip), which makes
# an open hand far too small (13 cm against a man's 19). The hand and finger bones are scaled about the wrist, and the
# body's hands follow them; the weapon keeps its place in the world.
HSCALE = opt("--hand-scale", 1.0)
if HSCALE != 1.0:
    weapon_ = bpy.data.objects.get("weapon")
    wm = weapon_.matrix_world.copy() if weapon_ else None
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for s_ in "lr":
        hb = rig.data.edit_bones[f"hand_{s_}"]
        w_ = hb.head.copy()
        for b_ in [hb] + list(hb.children_recursive):
            b_.head, b_.tail = w_ + (b_.head - w_) * HSCALE, w_ + (b_.tail - w_) * HSCALE
    bpy.ops.object.mode_set(mode="OBJECT")
    if weapon_:
        weapon_.matrix_world = wm
    print(f"hands scaled x{HSCALE:.2f}")
mine = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(base_path))
new = [o for o in bpy.data.objects if o not in mine and not o.name.startswith("Icosphere")]
base_rig = next(o for o in new if o.type == "ARMATURE")
base = max((o for o in new if o.type == "MESH" and o.vertex_groups), key=lambda o: len(o.data.vertices))
for o in new:
    if o is not base and o is not base_rig:
        bpy.data.objects.remove(o, do_unlink=True)
base.name = "under"
base.data.name = "under"
for o in [o for o in bpy.data.objects if o.name.startswith("Icosphere")]:
    bpy.data.objects.remove(o, do_unlink=True)

me = base.data
names = [g.name for g in base.vertex_groups]
n, B = len(me.vertices), len(names)
W = np.zeros((n, B))
for v in me.vertices:
    for g in v.groups:
        W[v.index, g.group] = g.weight
W /= np.maximum(W.sum(1, keepdims=True), 1e-8)
co = np.array([v.co[:] for v in me.vertices])
# the base mesh may carry its own object transform under its armature: work in armature space
to_arm = np.array(base.matrix_basis)
co = co @ to_arm[:3, :3].T + to_arm[:3, 3]


def frame(b):
    m = np.array(b.matrix_local)
    return m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0), np.array(b.head_local[:]), b.length


hand_parts = ("hand", "thumb", "index", "middle", "ring", "pinky")


def chain_len(bones, s):
    return (Vector(bones[f"middle_04_leaf_{s}"].tail_local) - Vector(bones[f"hand_{s}"].head_local)).length


maps = np.zeros((B, 3, 4))
for i, nm in enumerate(names):
    if nm not in rig.data.bones or nm not in base_rig.data.bones:
        maps[i, :, :3] = np.eye(3)
        continue
    R1, h1, l1 = frame(rig.data.bones[nm])
    R0, h0, l0 = frame(base_rig.data.bones[nm])
    part = nm.split("_")[0]
    side = nm[-1]
    if part in hand_parts and side in "lr":
        S = np.eye(3) * (chain_len(rig.data.bones, side) / chain_len(base_rig.data.bones, side))
        # the whole hand scales about its wrist, so finger bones keep their places in it
        hw1 = np.array(rig.data.bones[f"hand_{side}"].head_local[:])
        hw0 = np.array(base_rig.data.bones[f"hand_{side}"].head_local[:])
        Rh1, _, _ = frame(rig.data.bones[f"hand_{side}"])
        Rh0, _, _ = frame(base_rig.data.bones[f"hand_{side}"])
        A = Rh1 @ S @ Rh0.T
        maps[i, :, :3], maps[i, :, 3] = A, hw1 - A @ hw0
    else:
        k = l1 / l0 if part in ("upperarm", "lowerarm", "thigh", "calf") else 1.0
        S = np.diag([1.0, k, 1.0])  # a bone's own y axis runs along it
        A = R1 @ S @ R0.T
        maps[i, :, :3], maps[i, :, 3] = A, h1 - A @ h0
M = np.einsum("nb,bij->nij", W, maps)
co = np.einsum("nij,nj->ni", M[:, :, :3], co) + M[:, :, 3]

# ---- fit inside the shell
# the rest mesh, not the evaluated one (that is posed by whatever clip plays at frame 1)
shell_bvh = BVHTree.FromPolygons([v.co for v in shell.data.vertices], [p.vertices[:] for p in shell.data.polygons])
faces = [list(p.vertices) for p in me.polygons]
nb = [[] for _ in range(n)]
for f in faces:
    for a, b in zip(f, f[1:] + f[:1]):
        nb[a].append(b)
        nb[b].append(a)
nbr = [np.unique(x) for x in nb]
deg = np.array([len(x) for x in nbr])
rows = np.repeat(np.arange(n), deg)
cols = np.concatenate(nbr)
hand_w = W[:, [i for i, nm in enumerate(names) if nm.split("_")[0] in hand_parts]].sum(1)
free = np.clip(1 - (hand_w - 0.2) / 0.6, 0, 1)  # the hands keep their shape


def normals(p):
    nrm = np.zeros_like(p)
    for f in faces:
        a, b, c = p[f[0]], p[f[1]], p[f[2]]
        fn = np.cross(b - a, c - a)
        for v in f:
            nrm[v] += fn
    return nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)


def smooth(d, it):
    for _ in range(it):
        avg = np.zeros_like(d)
        np.add.at(avg, rows, d[cols])
        d = 0.5 * d + 0.5 * avg / np.maximum(deg, 1)[:, None]
    return d


# each vertex is measured from its main bone: out along the line from the bone to the vertex, where is the shell?
bonesegs = []
for nm in names:
    bb = rig.data.bones.get(nm)
    bonesegs.append((np.array(bb.head_local[:]), np.array(bb.tail_local[:])) if bb else (np.zeros(3), np.zeros(3)))
main = W.argmax(1)
centre = np.zeros_like(co)
for i in range(n):
    a_, b_ = bonesegs[main[i]]
    ab = b_ - a_
    t = np.clip((co[i] - a_) @ ab / max(ab @ ab, 1e-12), 0, 1)
    centre[i] = a_ + t * ab
r0 = np.linalg.norm(co - centre, axis=1)
u = (co - centre) / np.maximum(r0, 1e-9)[:, None]
rs = np.full(n, np.inf)  # how far out the shell is
for i in range(n):
    start = Vector(centre[i] + u[i] * 0.25 * r0[i])
    loc, _, _, t = shell_bvh.ray_cast(start, Vector(u[i]), 0.6)
    if loc is not None:
        rs[i] = 0.25 * r0[i] + t
cap = np.maximum(rs - INSET, 0.35 * r0)  # never more than this far out
want = np.where(np.isfinite(rs), np.minimum(cap, r0 + GROW), r0)  # no shell found: keep the body as it is
delta = (want - r0) * free + 0 * r0
hi = np.where(np.isfinite(rs), cap - r0, np.inf)
for _ in range(30):
    avg = np.zeros(n)
    np.add.at(avg, rows, delta[cols])
    delta = np.minimum(0.5 * delta + 0.5 * avg / np.maximum(deg, 1), np.where(free > 0.5, hi, np.inf))
co = centre + u * (r0 + delta * free + (1 - free) * 0)[:, None]
outside = np.isfinite(rs) & (r0 + delta > rs) & (free > 0.5)
print(f"body: {n} vertices; shell found for {int(np.isfinite(rs).sum())}; {int(outside.sum())} still outside it; "
      f"moved {np.percentile(np.abs(delta), 50) * 100:.1f} cm median, {np.abs(delta).max() * 100:.1f} cm at most")

# ---- colour: each body vertex takes the colour of the shell's surface nearest to it, so whatever of the body shows
# through a gap looks like the cloth around it (and the hands, where the shell's hands were, get their colour)
smesh = shell.data
suv = smesh.uv_layers[0].data
images = []
for m in smesh.materials:
    img = None
    if m and m.use_nodes:
        bsdf = next((nd for nd in m.node_tree.nodes if nd.type == "BSDF_PRINCIPLED"), None)
        if bsdf and bsdf.inputs["Base Color"].links:
            nd = bsdf.inputs["Base Color"].links[0].from_node
            img = getattr(nd, "image", None)
    if img is not None:
        px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(px)
        images.append((px.reshape(img.size[1], img.size[0], 4), img.size[0], img.size[1]))
    else:
        images.append(None)
sco = np.array([v.co[:] for v in smesh.vertices])
cols = np.zeros((n, 4), np.float32)
for i in range(n):
    loc, _, fi, _ = shell_bvh.find_nearest(Vector(co[i]))
    if loc is None:
        cols[i] = (0.5, 0.45, 0.4, 1)
        continue
    poly = smesh.polygons[fi]
    vs, ls = list(poly.vertices), list(poly.loop_indices)
    a_, b_, c_ = sco[vs[0]], sco[vs[1]], sco[vs[2]]
    v0, v1, v2 = b_ - a_, c_ - a_, np.array(loc[:]) - a_
    d00, d01, d11, d20, d21 = v0 @ v0, v0 @ v1, v1 @ v1, v2 @ v0, v2 @ v1
    den = d00 * d11 - d01 * d01
    y_ = (d11 * d20 - d01 * d21) / den if abs(den) > 1e-14 else 0
    z_ = (d00 * d21 - d01 * d20) / den if abs(den) > 1e-14 else 0
    uv = (1 - y_ - z_) * np.array(suv[ls[0]].uv[:]) + y_ * np.array(suv[ls[1]].uv[:]) + z_ * np.array(suv[ls[2]].uv[:])
    im = images[poly.material_index]
    if im is None:
        cols[i] = (0.5, 0.45, 0.4, 1)
        continue
    px, w_, h_ = im
    cols[i] = px[int(np.clip(uv[1] % 1, 0, 1) * (h_ - 1)), int(np.clip(uv[0] % 1, 0, 1) * (w_ - 1))]
for a in list(me.color_attributes):
    me.color_attributes.remove(a)
ca = me.color_attributes.new("Col", "BYTE_COLOR", "POINT")
ca.data.foreach_set("color_srgb", cols.ravel())  # image pixels of an 8-bit texture are sRGB values
me.color_attributes.active_color = ca
me.color_attributes.render_color_index = 0
mat = bpy.data.materials.new("under")
mat.use_nodes = True
bsdf = mat.node_tree.nodes["Principled BSDF"]
attr = mat.node_tree.nodes.new("ShaderNodeVertexColor")
attr.layer_name = "Col"
mat.node_tree.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
bsdf.inputs["Roughness"].default_value = 0.85
me.materials.clear()
me.materials.append(mat)

me.vertices.foreach_set("co", ((co - to_arm[:3, 3]) @ np.linalg.inv(to_arm[:3, :3]).T).astype(np.float32).ravel())
me.update()
base.parent = rig
base.matrix_parent_inverse = Matrix.Identity(4)
base.matrix_basis = Matrix(to_arm.tolist())
for m in base.modifiers:
    if m.type == "ARMATURE":
        m.object = rig
if not any(m.type == "ARMATURE" for m in base.modifiers):
    base.modifiers.new("Armature", "ARMATURE").object = rig
bpy.data.objects.remove(base_rig, do_unlink=True)
for t in rig.animation_data.nla_tracks:
    t.mute = False
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out_blend))
print(f"wrote {out_blend}")
