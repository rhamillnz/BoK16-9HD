# Gorath post-pass: his long split coat tore between the coat and the legs in walk/run/sprint.
# Cause: the coat shell near the legs is weighted to thigh_l/r (it is fused to the trouser legs in the Tripo mesh), while the
# rest of the coat follows the six cloth_panel_* chains, which the cloth sim lets hang/trail freely. When a leg swings, the
# panels stay behind, so the faces between the thigh-weighted part and the panel-weighted part (and the hem joined to the
# leg) stretch into long dark sheets.
# Fix: (1) open the front centre seam below the crotch, which the coat has by design (split_front), and split the hidden
# web between the legs into one flap per leg (split_mid);
# (2) re-key only the cloth_panel_* bones in run and sprint so each chain mostly follows the thigh on its side (a blend of
# the simulated pose and the pose the chain would have if it were rigidly carried by that thigh). Back panels follow less,
# since the back tail is continuous across both legs. Other bones, other clips and the rest of the mesh are untouched.
# Prints the number of stretched coat/leg edges per clip before and after.
# Usage: blender.exe -b --factory-startup -P tools/bake/gorath_coat_pass.py -- IN.glb OUT.glb
#   env W_FRONT, W_SIDE, W_BACK: thigh-follow weights (defaults 0.85, 0.85, 0.90); J0: factor for the upper segment (1.0); SPLIT=0 skips the splits
import os
import sys
import bmesh
import bpy
import numpy as np
from mathutils import Matrix

args = sys.argv[sys.argv.index('--') + 1:]
IN, OUT = args[0], args[1]
CLIPS = ('run', 'sprint')  # walk was clean; re-keying it made the hip helmet swing out
W = {'f': float(os.environ.get('W_FRONT', 0.85)), 's': float(os.environ.get('W_SIDE', 0.85)),
     'b': float(os.environ.get('W_BACK', 0.90))}
J0 = float(os.environ.get('J0', 1.0))  # factor for the upper segment (lower values tried: stiff flaps at the hip)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=IN)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
assert arm.matrix_world == Matrix.Identity(4)
body = bpy.data.objects['body']
sc = bpy.context.scene
ad = arm.animation_data
P = arm.pose.bones
B = arm.data.bones

chains = {}
for b in B:
    if b.name.startswith('cloth_panel_'):
        _, _, tag, j = b.name.split('_')
        chains.setdefault(tag, {})[int(j)] = b.name
chains = {t: [c[j] for j in sorted(c)] for t, c in chains.items()}
print('panel chains', chains)
TH_REST_INV = {s: B[f'thigh_{s}'].matrix_local.inverted() for s in 'lr'}

def lower_edges():
    me = body.data
    co = np.array([v.co[:] for v in me.vertices])
    ev = np.array([e.vertices[:] for e in me.edges])
    ev = ev[(co[ev[:, 0], 2] < 0.95) & (co[ev[:, 1], 2] < 0.95)]
    return ev, np.linalg.norm(co[ev[:, 0]] - co[ev[:, 1]], axis=1), np.where(co[ev[:, 0], 0] > 0, 'l', 'r')


def stretch_counts(act):
    """lower-body edges stretched > 5 cm and > 10 cm (union over frames), per side, and the worst stretch in m"""
    ev, L0, side = lower_edges()
    set_action(act)
    f0, f1 = (int(x) for x in act.frame_range)
    worst = np.zeros(len(ev))
    dg = bpy.context.evaluated_depsgraph_get()
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        ob = body.evaluated_get(dg)
        m = ob.to_mesh()
        c = np.empty(len(m.vertices) * 3)
        m.vertices.foreach_get('co', c)
        c = c.reshape(-1, 3)
        ob.to_mesh_clear()
        worst = np.maximum(worst, np.linalg.norm(c[ev[:, 0]] - c[ev[:, 1]], axis=1) - L0)
    out = {}
    for s in 'lr':
        m = side == s
        out[s] = (int((worst[m] > 0.05).sum()), int((worst[m] > 0.10).sum()), round(float(worst[m].max()), 3))
    return out


def split_front():
    """Open the coat's front centre seam below the crotch (the coat is split there by design, but the Tripo mesh joins the
    two halves): split the edges between faces that follow the left-front panel and faces that follow the right-front
    panel, then give each side's vertices only their own front panel."""
    me = body.data
    gi = {g.name: g.index for g in body.vertex_groups}
    fam = {s: [gi[n] for n in chains['f' + s]] for s in 'lr'}
    z_cut = B['thigh_l'].head_local.z - 0.05
    bm = bmesh.new()
    bm.from_mesh(me)
    dl = bm.verts.layers.deform.verify()

    def face_fam(f):
        wl = sum(v[dl].get(g, 0.0) for v in f.verts for g in fam['l'])
        wr = sum(v[dl].get(g, 0.0) for v in f.verts for g in fam['r'])
        if max(wl, wr) < 0.3 * len(f.verts) or f.calc_center_median().z > z_cut:
            return None
        return 'l' if wl > wr else 'r'
    ff = {f.index: face_fam(f) for f in bm.faces}
    cut = [e for e in bm.edges if len(e.link_faces) == 2
           and {ff[e.link_faces[0].index], ff[e.link_faces[1].index]} == {'l', 'r'}]
    bmesh.ops.split_edges(bm, edges=cut)
    bm.faces.ensure_lookup_table()
    moved = 0
    for v in bm.verts:
        sides = {face_fam(f) for f in v.link_faces} - {None}
        if len(sides) != 1:
            continue
        s = sides.pop()
        o = 'r' if s == 'l' else 'l'
        d = v[dl]
        for go, gs in zip(fam[o], fam[s]):
            w = d.get(go, 0.0)
            if w > 0.0:
                d[gs] = d.get(gs, 0.0) + w
                del d[go]
                moved += 1
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f'front split: {len(cut)} edges cut below z {z_cut:.2f}; {moved} cross-panel weights moved to own side')


def split_mid():
    """The Tripo mesh closes the inside of the coat with a web of faces between the legs below the crotch (weighted to
    pelvis and both thighs), which tears into dark shards under the hem when the legs split. Split that web down the
    middle so each half becomes a flap on its own leg, and weight each flap to its own thigh."""
    me = body.data
    gi = {g.name: g.index for g in body.vertex_groups}
    z_mid = B['thigh_l'].head_local.z - 0.17
    own = {'l': gi['thigh_l'], 'r': gi['thigh_r']}
    move = {'l': [gi[n] for n in ('thigh_r', 'calf_r', 'pelvis')], 'r': [gi[n] for n in ('thigh_l', 'calf_l', 'pelvis')]}
    bm = bmesh.new()
    bm.from_mesh(me)
    dl = bm.verts.layers.deform.verify()

    def fam(f):
        c = f.calc_center_median()
        if abs(c.x) < 0.08 and 0.50 < c.z < z_mid and -0.10 < c.y < 0.17:
            return 'l' if c.x > 0 else 'r'
        return None
    ff = {f.index: fam(f) for f in bm.faces}
    cut = [e for e in bm.edges if len(e.link_faces) == 2
           and {ff[e.link_faces[0].index], ff[e.link_faces[1].index]} == {'l', 'r'}]
    bmesh.ops.split_edges(bm, edges=cut)
    n = 0
    for v in bm.verts:
        sides = {fam(f) for f in v.link_faces} - {None}
        if len(sides) != 1 or v.co.z >= z_mid:
            continue
        s = sides.pop()
        k = min(1.0, (z_mid - v.co.z) / 0.04)  # fade in below the crotch
        d = v[dl]
        for g in move[s]:
            w = d.get(g, 0.0) * k
            if w > 0.0:
                d[g] = d[g] - w
                d[own[s]] = d.get(own[s], 0.0) + w
        n += 1
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f'mid split: {len(cut)} edges cut between the legs below z {z_mid:.2f}; {n} flap vertices weighted to own thigh')


def set_action(act):
    ad.action = act
    if act.slots:
        ad.action_slot = act.slots[0]


def kind(tag):
    return tag[0]  # f / s / b


def own_side(tag):
    return tag[1]  # l / r


MEASURE = ('walk', 'run', 'sprint')
before = {a: stretch_counts(bpy.data.actions[a]) for a in MEASURE if a in bpy.data.actions}
if os.environ.get('SPLIT', '1') == '1':
    split_front()
    split_mid()

for name in CLIPS:
    if name not in bpy.data.actions:
        continue
    act = bpy.data.actions[name]
    set_action(act)
    f0, f1 = (int(x) for x in act.frame_range)
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        T = {s: P[f'thigh_{s}'].matrix @ TH_REST_INV[s] for s in 'lr'}  # rigid thigh carry, rest -> pose
        for tag, names in chains.items():
            w = W[kind(tag)]
            Ts = T[own_side(tag)]
            for j, bn in enumerate(names):
                pb = P[bn]
                sim_tail = pb.tail.copy()
                rigid_tail = Ts @ B[bn].tail_local
                tgt = sim_tail.lerp(rigid_tail, w * (J0 if j == 0 else 1.0))
                h = pb.head.copy()
                d = (pb.tail - h).normalized()
                Rm = d.rotation_difference((tgt - h).normalized()).to_matrix().to_4x4()
                pb.matrix = Matrix.Translation(h) @ Rm @ Matrix.Translation(-h) @ pb.matrix
                bpy.context.view_layer.update()
                pb.keyframe_insert('rotation_quaternion', frame=f)
    print('re-keyed panel chains in', name, f0, f1)

after = {a: stretch_counts(bpy.data.actions[a]) for a in before}
for a in before:
    print(f'{a}: stretched edges (>5cm, >10cm, worst m) before {before[a]}  after {after[a]}')

for o in bpy.data.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True,
                          export_animations=True, export_animation_mode='ACTIONS', export_force_sampling=True,
                          export_frame_step=1, export_optimize_animation_size=True, export_tangents=True,
                          export_image_format='WEBP', export_image_quality=90, export_yup=True,
                          export_draco_mesh_compression_enable=True)
print('done')
