# Rig a baked Tripo character (tools/bake/run.sh output: A-pose, front -y in Blender) onto the game's party skeleton
# (65 bones: root, pelvis, spine_01..03, neck_01, Head, clavicle/upperarm/lowerarm/hand + fingers, thigh/calf/foot/ball)
# and carry over every clip of the reference model, so the game loads it exactly like the current party models.
# Adapted from the tripo-to-game skill's fit_rig.py (Mixamo version):
#   - the reference skeleton is scaled to the new mesh by head-top height, the spine moved to the centre of the torso
#     slices, knee/ankle to the leg slices, elbow/wrist to slices along the shoulder -> hand-tip line (A-pose arms);
#   - heat weights on a welded copy (the baked mesh is split along UV seams, heat weights fail on it), copied back by
#     nearest vertex; finger weights go to the hand (Tripo hands are solid); unweighted bits go to the nearest bone;
#   - each clip is re-baked so every bone keeps its pose relative to its parent, which converts the reference's T-pose
#     rest to the new A-pose rest; root and pelvis travel is scaled with the skeleton.
# blender -b -P fit_party.py -- REFERENCE.glb MESH.glb OUT.glb
import bpy, sys, os, re, math, json
import numpy as np
from mathutils import Vector, Matrix, Quaternion
from mathutils.kdtree import KDTree
from mathutils.geometry import intersect_point_line

REF, MESH, OUT = sys.argv[sys.argv.index('--') + 1:][:3]
GARMENTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'garments.json')
with open(GARMENTS_PATH, 'r', encoding='utf-8') as _gf:
    GARMENTS = json.load(_gf)
CHAR_ID = os.environ.get('CHAR') or os.path.basename(OUT).split('_')[0].lower()
GCFG = GARMENTS[CHAR_ID]
if GCFG.get('locked'):
    print(f'SKIPPED fit_party: {CHAR_ID} is locked in garments.json')
    sys.exit(0)
bpy.ops.wm.read_factory_settings(use_empty=True)

# --- reference: armature (the clips' source, kept with its original rest) and its mesh (for the head-top height) ---
bpy.ops.import_scene.gltf(filepath=REF)
src = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
ref_meshes = [o for o in bpy.data.objects if o.type == 'MESH' and o.parent == src]   # skip loose helpers (an Icosphere)
clips = [a for a in bpy.data.actions]
if src.animation_data:
    src.animation_data.action = None
    for t in list(src.animation_data.nla_tracks): src.animation_data.nla_tracks.remove(t)
bpy.context.view_layer.update()
# measure the reference as its skeleton deforms it in rest pose (the stored mesh need not match the bones):
# head top = the highest vertex mostly on the Head bone (a hood or crossbow may stick up higher); floor = the lowest vertex
src.data.pose_position = 'REST'; bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
# only the body counts for the head top: hoods and hats are separate meshes weighted to Head
body_name = 'body' if any(o.name == 'body' for o in ref_meshes) else max(ref_meshes, key=lambda o: len(o.data.vertices)).name
rtop = -1e9; rz0 = 1e9
for o in ref_meshes:
    g = o.vertex_groups.get('Head'); ev = o.evaluated_get(dg); me = ev.to_mesh(); M = ev.matrix_world
    for v, v0 in zip(me.vertices, o.data.vertices):
        z = (M @ v.co).z; rz0 = min(rz0, z)
        if g and o.name == body_name and any(e.group == g.index and e.weight > 0.5 for e in v0.groups): rtop = max(rtop, z)
    ev.to_mesh_clear()
if rtop < -1e9 + 1:   # Head weights on another mesh (a separate head): take the top of everything mostly on Head, else the top
    for o in ref_meshes:
        g = o.vertex_groups.get('Head'); ev = o.evaluated_get(dg); me = ev.to_mesh(); M = ev.matrix_world
        for v, v0 in zip(me.vertices, o.data.vertices):
            if g and any(e.group == g.index and e.weight > 0.5 for e in v0.groups): rtop = max(rtop, (M @ v.co).z)
        ev.to_mesh_clear()
    if rtop < -1e9 + 1:
        rtop = max((o.matrix_world @ v.co).z for o in ref_meshes for v in o.data.vertices)
src.data.pose_position = 'POSE'
SM = src.matrix_world
orig = {b.name: (SM @ b.head_local, SM @ b.tail_local) for b in src.data.bones}
print('reference: floor %.3f head top %.3f, Head bone at %.3f' % (rz0, rtop, orig['Head'][0].z))
for o in [o for o in bpy.data.objects if o.type in ('MESH', 'EMPTY')]: bpy.data.objects.remove(o)

# --- target armature: a copy of the reference, fitted to the new mesh ---
arm = src.copy(); arm.data = src.data.copy(); arm.name = 'Armature'; arm.animation_data_clear()
arm.matrix_world = Matrix.Identity(4)
bpy.context.scene.collection.objects.link(arm)
src.name = 'src_ref'
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=MESH)
body = next(o for o in bpy.data.objects if o.type == 'MESH' and o not in before)
mw0 = body.matrix_world.copy(); body.parent = None; body.matrix_world = mw0
bpy.context.view_layer.objects.active = body; body.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in [o for o in bpy.data.objects if o.type == 'EMPTY']: bpy.data.objects.remove(o)
body.name = body.data.name = 'body'

V = np.array([tuple(v.co) for v in body.data.vertices]); zmin = V[:, 2].min(); Hm = V[:, 2].max() - zmin
ctr = V[np.abs(V[:, 0]) < 0.05 * Hm]; mtop = ctr[:, 2].max()
SZ = (mtop - zmin) / (rtop - rz0)
for x in bpy.context.selected_objects: x.select_set(False)
bpy.context.view_layer.objects.active = arm; arm.select_set(True); bpy.ops.object.mode_set(mode='EDIT')
IW = arm.matrix_world.inverted(); MW = arm.matrix_world
eb = arm.data.edit_bones
hip0 = orig['pelvis'][0]
sl = V[(np.abs(V[:, 2] - (zmin + (hip0.z - rz0) * SZ)) < 0.04 * Hm) & (np.abs(V[:, 0]) < 0.2 * Hm)]
y0 = float(sl[:, 1].mean()) - hip0.y * SZ if len(sl) else 0.0
print('fit: mesh H %.3f top(axis) %.3f ref H %.3f SZ %.4f y0 %.3f' % (Hm, mtop - zmin, rtop - rz0, SZ, y0))
def put(p): return Vector((p.x * SZ, p.y * SZ + y0, zmin + (p.z - rz0) * SZ))
for b in eb:
    h, t = orig[b.name]; b.head = IW @ put(h); b.tail = IW @ put(t)
def cen(mask, fallback):
    q = V[mask]; return Vector((float(q[:, 0].mean()), float(q[:, 1].mean()), float(q[:, 2].mean()))) if len(q) > 30 else fallback
def shift_tree(bone, d):
    for c in [bone] + list(bone.children_recursive): c.head = c.head + (IW.to_3x3() @ d); c.tail = c.tail + (IW.to_3x3() @ d)
def set_head(bn, p):   # move a joint, keeping the parent's tail on it when connected
    bn.head = IW @ p
    if bn.parent and bn.use_connect: bn.parent.tail = bn.head
# The reference skeleton's proportions are its own (the current party models have shoulders at ~69 % of their height),
# so the trunk and legs are placed from the new mesh: the neck is the narrowest slice between 78 and 92 % of the height,
# the rest follows standard adult proportions, and depth (y) is the centre of each torso slice. Only the bones' rotations
# carry the clips, so their lengths may change freely.
for b0 in eb: b0.use_connect = False
def Z(f): return zmin + f * Hm
def ydepth(z, half=0.12):
    q = V[(np.abs(V[:, 2] - z) < 0.015 * Hm) & (np.abs(V[:, 0]) < half * Hm)]
    if len(q) <= 30:
        return 0.0
    if GCFG['legs'] == 'trousers':
        return 0.5 * (float(np.percentile(q[:, 1], 10)) + float(np.percentile(q[:, 1], 90)))
    return float(q[:, 1].mean())
best = None
for f in np.arange(0.78, 0.92, 0.004):
    q = V[(np.abs(V[:, 2] - Z(f)) < 0.003 * Hm) & (np.abs(V[:, 0]) < 0.15 * Hm)]
    if len(q) < 20: continue
    w = float(q[:, 0].max() - q[:, 0].min())
    if best is None or w < best[0]: best = (w, f)
fneck = min(max(best[1] if best else 0.86, 0.85), 0.865)   # a high collar can make the jaw the narrowest slice
print('neck at %.3f of the height (width %.3f m)' % (fneck, best[0] if best else -1))
def P(x, f, y=None): return Vector((x, ydepth(Z(f)) if y is None else y, Z(f)))
J = {'pelvis': P(0, 0.53), 'spine_01': P(0, 0.585), 'spine_02': P(0, 0.65), 'spine_03': P(0, 0.715),
     'neck_01': P(0, fneck - 0.03), 'Head': P(0, fneck + 0.012)}
if GCFG['legs'] == 'trousers':
    z_th_m = Z(min(0.36, GCFG['hem'] - 0.03))
    z_kn_m = Z(0.27)
    q_th = V[(np.abs(V[:, 2] - z_th_m) < 0.015 * Hm) & (np.abs(V[:, 0]) > 0.015 * Hm) & (np.abs(V[:, 0]) < 0.22 * Hm)]
    q_kn = V[(np.abs(V[:, 2] - z_kn_m) < 0.015 * Hm) & (np.abs(V[:, 0]) > 0.015 * Hm) & (np.abs(V[:, 0]) < 0.22 * Hm)]
    y_th = 0.5 * (float(np.percentile(q_th[:, 1], 10)) + float(np.percentile(q_th[:, 1], 90))) if len(q_th) > 20 else ydepth(Z(0.53))
    y_kn = 0.5 * (float(np.percentile(q_kn[:, 1], 10)) + float(np.percentile(q_kn[:, 1], 90))) if len(q_kn) > 20 else y_th
    y_hip_tr = max(y_th - 0.018 * Hm, min(y_th + 0.018 * Hm, y_th + (y_th - y_kn) * 0.55))
    J['pelvis'] = Vector((0.0, y_hip_tr, Z(0.53)))
    J['spine_01'] = Vector((0.0, 0.5 * (y_hip_tr + ydepth(Z(0.585))), Z(0.585)))
chain = ['pelvis', 'spine_01', 'spine_02', 'spine_03', 'neck_01', 'Head']
for n in chain: eb[n].head = IW @ J[n]
for n0, n1 in zip(chain, chain[1:]): eb[n0].tail = IW @ J[n1]
eb['Head'].tail = IW @ Vector((0, J['Head'].y, Z(1.0)))
SZT = (J['pelvis'].z - zmin) / (orig['pelvis'][0].z - rz0)   # hips travel scale for the clips
fsh = fneck - 0.075
hip_d, na_d, nk_d, toe_d, ball_d, pline_d, sx_d = {}, {}, {}, {}, {}, {}, {}
for side, sx in (('l', 1), ('r', -1)):
    if (MW @ eb['thigh_l'].head).x < 0: sx = -sx
    sx_d[side] = sx
    sh = P(sx * 0.105 * Hm, fsh, ydepth(Z(fsh)))
    eb['clavicle_' + side].head = IW @ P(sx * 0.018 * Hm, fneck - 0.06); eb['clavicle_' + side].tail = IW @ sh
    A0 = eb['upperarm_' + side]; d = sh - (MW @ A0.head)
    for c in [A0] + list(A0.children_recursive): c.head = c.head + IW.to_3x3() @ d; c.tail = c.tail + IW.to_3x3() @ d
    # legs: locate boot sole & ankle robustly (ignoring skirts and hanging pouches), derive knee along hip->ankle
    sm = (V[:, 0] * sx > 0.02 * Hm) & (V[:, 0] * sx < 0.36 * Hm)
    ft_sole = V[sm & (V[:, 2] < Z(0.035))]
    if len(ft_sole) < 10: ft_sole = V[sm & (V[:, 2] < Z(0.06))]
    bx = float(np.median(ft_sole[:, 0])) if len(ft_sole) else sx * 0.09 * Hm
    qa = V[sm & (np.abs(V[:, 2] - Z(0.05)) < 0.015 * Hm) & (np.abs(V[:, 0] - bx) < 0.065 * Hm)]
    if len(qa) > 15:
        ac = 0.5 * (np.percentile(qa, 10, axis=0) + np.percentile(qa, 90, axis=0))
        na = Vector((float(ac[0]), float(ac[1]), Z(0.05)))
    else:
        na = Vector((bx, float(ft_sole[:, 1].mean()) if len(ft_sole) else J['pelvis'].y, Z(0.05)))
    hip = Vector((sx * 0.055 * Hm, J['pelvis'].y, Z(0.50)))
    p_line = hip.lerp(na, (0.50 - 0.285) / (0.50 - 0.05))
    if GCFG['legs'] in ('long_robe', 'dress_short'):
        nk = Vector((p_line.x, p_line.y - 0.012 * Hm, Z(0.285)))
    else:
        qk = V[sm & (np.abs(V[:, 2] - Z(0.285)) < 0.02 * Hm) & (np.hypot(V[:, 0] - p_line.x, V[:, 1] - p_line.y) < 0.075 * Hm)]
        if len(qk) > 20:
            kc = 0.5 * (np.percentile(qk, 10, axis=0) + np.percentile(qk, 90, axis=0))
            nk = Vector((float(kc[0]), float(kc[1]) - 0.006 * Hm, Z(0.285)))
        else:
            nk = Vector((p_line.x, p_line.y - 0.012 * Hm, Z(0.285)))
    ft = V[sm & (V[:, 2] < Z(0.06))]
    toe_x = float(ft[:, 0].mean()) if len(ft) else na.x
    toe_y = float(ft[:, 1].min()) if len(ft) else na.y - 0.12 * Hm
    toe = Vector((toe_x, toe_y, Z(0.012)))   # front is -y
    ball = Vector((toe.x, na.y + 0.72 * (toe.y - na.y), Z(0.015)))
    hip_d[side], na_d[side], nk_d[side], toe_d[side], ball_d[side], pline_d[side] = hip, na, nk, toe, ball, p_line

# Symmetrize relative knee bend & equalize left/right total leg reach so walk IK never hits reach limit on one side only
dx_sym = 0.5 * ((nk_d['l'].x - pline_d['l'].x) - (nk_d['r'].x - pline_d['r'].x)) * sx_d['l']
dy_sym = min(-0.005 * Hm, 0.5 * ((nk_d['l'].y - pline_d['l'].y) + (nk_d['r'].y - pline_d['r'].y)))
nk_d['l'] = Vector((pline_d['l'].x + sx_d['l'] * dx_sym, pline_d['l'].y + dy_sym, Z(0.285)))
nk_d['r'] = Vector((pline_d['r'].x + sx_d['r'] * dx_sym, pline_d['r'].y + dy_sym, Z(0.285)))
def _leg_len(s): return (nk_d[s] - hip_d[s]).length + (na_d[s] - nk_d[s]).length
Ll, Lr = _leg_len('l'), _leg_len('r')
if abs(Ll - Lr) > 0.0005:
    short_s = 'l' if Ll < Lr else 'r'
    L_tgt = max(Ll, Lr)
    base_nk = nk_d[short_s].copy()
    lo_d, hi_d = 0.0, 0.045 * Hm
    for _ in range(16):
        mid_d = 0.5 * (lo_d + hi_d)
        nk_d[short_s] = Vector((base_nk.x, base_nk.y - mid_d, base_nk.z))
        if _leg_len(short_s) < L_tgt: lo_d = mid_d
        else: hi_d = mid_d
for side in ('l', 'r'):
    U = eb['thigh_' + side]; L = eb['calf_' + side]; F = eb['foot_' + side]
    hip, nk, na, toe, ball = hip_d[side], nk_d[side], na_d[side], toe_d[side], ball_d[side]
    U.head = IW @ hip; U.tail = IW @ nk; L.head = IW @ nk; L.tail = IW @ na
    F.head = IW @ na; F.tail = IW @ ball
    Bl = eb['ball_' + side]; Bl.head = IW @ ball; Bl.tail = IW @ toe
    Lf = eb.get('ball_leaf_' + side)
    if Lf: Lf.head = IW @ toe; Lf.tail = IW @ (toe + Vector((0, -0.03 * Hm, 0)))
    sh = MW @ eb['upperarm_' + side].head
    print('fit', side, 'hip', tuple(round(v, 3) for v in hip), 'knee', tuple(round(v, 3) for v in nk),
          'ankle', tuple(round(v, 3) for v in na), 'toe', tuple(round(v, 3) for v in toe), 'shoulder', tuple(round(v, 3) for v in sh))
for side, sx in (('l', 1), ('r', -1)):
    if (MW @ eb['thigh_l'].head).x < 0: sx = -sx
    # arm: hand tip = the furthest-out arm vertex below the shoulder (ignoring capes behind the back);
    # elbow (41%) and wrist (77%) = cross-section bounding-box midpoints along shoulder -> tip
    A = eb['upperarm_' + side]; FA = eb['lowerarm_' + side]; H = eb['hand_' + side]
    sh = MW @ A.head
    cand = V[(V[:, 0] * sx > abs(sh.x) + 0.02 * Hm) & (V[:, 2] < sh.z - 0.05 * Hm) & (V[:, 1] < sh.y + 0.12 * Hm)]
    tipv = cand[np.argmax(cand[:, 0] * sx)]; near = cand[np.linalg.norm(cand - tipv, axis=1) < 0.025 * Hm]; tip = Vector(tuple(near.mean(axis=0)))
    ax = tip - sh; Lx = ax.length; axn = np.array(tuple(ax.normalized())); P_rel = V - np.array(tuple(sh)); tt = P_rel @ axn
    dist = np.linalg.norm(P_rel - np.outer(tt, axn), axis=1)
    def limb_at(k):
        p0 = np.array(tuple(sh + ax * k))
        m = (np.abs(tt - k * Lx) < 0.025 * Hm) & (dist < 0.085 * Hm) & (V[:, 0] * sx > abs(sh.x) + 0.015 * Hm) & (V[:, 1] < p0[1] + 0.08 * Hm)
        q = V[m]
        if len(q) > 15:
            c1 = 0.5 * (np.percentile(q, 5, axis=0) + np.percentile(q, 95, axis=0))
            q2 = q[np.linalg.norm(q - c1, axis=1) < 0.06 * Hm]
            if len(q2) > 10:
                c1 = 0.5 * (np.percentile(q2, 5, axis=0) + np.percentile(q2, 95, axis=0))
            return Vector((float(c1[0]), float(c1[1]), float(c1[2])))
        return Vector(tuple(p0))
    el = limb_at(0.41); wr = limb_at(0.77)
    oldH = MW @ H.head; oldT = MW @ H.tail; kids = list(H.children_recursive); pts = {c.name: (MW @ c.head, MW @ c.tail) for c in kids}
    rot = (oldT - oldH).normalized().rotation_difference((tip - wr).normalized())
    old_span = max(((pts[c.name][1] - oldH).length for c in kids), default=(oldT - oldH).length)
    hs = (tip - wr).length / max(old_span, 1e-4)
    A.tail = IW @ el; FA.head = IW @ el; FA.tail = IW @ wr; H.head = IW @ wr; H.tail = IW @ (wr + (rot @ (oldT - oldH)) * hs)
    for c in kids:
        h, t = pts[c.name]; c.head = IW @ (wr + (rot @ (h - oldH)) * hs); c.tail = IW @ (wr + (rot @ (t - oldH)) * hs)
    print('fit', side, 'elbow', tuple(round(v, 3) for v in el), 'wrist', tuple(round(v, 3) for v in wr), 'tip', tuple(round(v, 3) for v in tip))
# Arm bones carry their clips by absolute direction (the A-pose arm really is the T-pose arm turned down); transport
# reference rest frames sequentially down upperarm -> lowerarm -> hand -> fingers so A-pose bend does not inject
# spherical-triangle holonomy twist across the elbow crease.
ARMS = re.compile(r'(upperarm|lowerarm|hand|thumb|index|middle|ring|pinky)_')
SM3 = SM.to_3x3().normalized()
for side in ('l', 'r'):
    ua_n, la_n, ha_n = 'upperarm_' + side, 'lowerarm_' + side, 'hand_' + side
    def bdir_s(n): return (SM3 @ (src.data.bones[n].tail_local - src.data.bones[n].head_local)).normalized()
    def bz_s(n): return (SM3 @ src.data.bones[n].matrix_local.to_3x3().col[2]).normalized()
    def bdir_t(n): return (MW @ eb[n].tail - MW @ eb[n].head).normalized()
    q_ua = bdir_s(ua_n).rotation_difference(bdir_t(ua_n))
    eb[ua_n].align_roll(IW.to_3x3() @ (q_ua @ bz_s(ua_n)))
    q_la = (q_ua @ bdir_s(la_n)).rotation_difference(bdir_t(la_n)) @ q_ua
    eb[la_n].align_roll(IW.to_3x3() @ (q_la @ bz_s(la_n)))
    q_ha = (q_la @ bdir_s(ha_n)).rotation_difference(bdir_t(ha_n)) @ q_la
    eb[ha_n].align_roll(IW.to_3x3() @ (q_ha @ bz_s(ha_n)))
    for c in eb[ha_n].children_recursive:
        qc = (q_ha @ bdir_s(c.name)).rotation_difference(bdir_t(c.name)) @ q_ha
        c.align_roll(IW.to_3x3() @ (qc @ bz_s(c.name)))
bpy.ops.object.mode_set(mode='OBJECT')
for p in body.data.polygons: p.use_smooth = True

# --- heat weights on a welded copy, copied back by nearest vertex ---
arm.data.pose_position = 'REST'; bpy.context.view_layer.update()
import bmesh
wc = body.copy(); wc.data = body.data.copy(); bpy.context.scene.collection.objects.link(wc)
bm = bmesh.new(); bm.from_mesh(wc.data); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-4); bm.to_mesh(wc.data); bm.free()
print('weld', len(body.data.vertices), '->', len(wc.data.vertices))
for x in bpy.context.selected_objects: x.select_set(False)
wc.select_set(True); arm.select_set(True); bpy.context.view_layer.objects.active = arm
print('heat weights', bpy.ops.object.parent_set(type='ARMATURE_AUTO'))
print('welded without weights', sum(1 for v in wc.data.vertices if not any(e.weight > 1e-4 for e in v.groups)))
for g in wc.vertex_groups: body.vertex_groups.new(name=g.name)
kd = KDTree(len(wc.data.vertices))
for v in wc.data.vertices: kd.insert(v.co, v.index)
kd.balance()
gname = {g.index: g.name for g in wc.vertex_groups}
for v in body.data.vertices:
    _, j, _ = kd.find(v.co)
    for e in wc.data.vertices[j].groups: body.vertex_groups[gname[e.group]].add([v.index], e.weight, 'REPLACE')
bpy.data.objects.remove(wc)
for x in bpy.context.selected_objects: x.select_set(False)
body.select_set(True); arm.select_set(True); bpy.context.view_layer.objects.active = arm
bpy.ops.object.parent_set(type='ARMATURE_NAME')
vg = body.vertex_groups
for side in ('l', 'r'):
    hg = vg.get('hand_' + side) or vg.new(name='hand_' + side)
    fg = [g for g in vg if re.match(r'(thumb|index|middle|ring|pinky)_\d\d(_leaf)?_%s$' % side, g.name)]
    idx = {g.index for g in fg}; moved = 0
    for v in body.data.vertices:
        w = sum(e.weight for e in v.groups if e.group in idx)
        if w > 0: hg.add([v.index], w, 'ADD'); moved += 1
    for g in fg: vg.remove(g)
    print('fingers -> hand', side, moved)
for leaf, par in (('ball_leaf_l', 'ball_l'), ('ball_leaf_r', 'ball_r')):
    g0 = vg.get(leaf)
    if not g0: continue
    pg = vg.get(par) or vg.new(name=par)
    for v in body.data.vertices:
        for e in v.groups:
            if e.group == g0.index: pg.add([v.index], e.weight, 'ADD')
    vg.remove(g0)
nw = [v for v in body.data.vertices if not any(e.weight > 1e-4 for e in v.groups)]
print('verts without weights', len(nw))
if nw:
    segs = [(b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local) for b in arm.data.bones
            if b.use_deform and 'leaf' not in b.name and b.name != 'root' and not re.match(r'(thumb|index|middle|ring|pinky)', b.name)]
    for v in nw:
        p = v.co; best = None; bd = 1e9
        for n0, h, t in segs:
            q, k = intersect_point_line(p, h, t); k = min(1, max(0, k)); q = h + (t - h) * k; d = (p - q).length
            if d < bd: bd = d; best = n0
        (vg.get(best) or vg.new(name=best)).add([v.index], 1.0, 'REPLACE')
# --- arm vs trunk/hip weight de-bleeding: A-pose sleeves, cloaks and skirts sit close to (or touch) the torso and hips,
# so heat weights leak trunk/pelvis/opposite-arm pull onto the elbow and forearm (pulling elbows like chewing gum when
# the arm swings away). Distal arm/elbow vertices stay 100% on their own arm, the upperarm/armpit fades trunk share
# smoothly into the torso (no hard crease under raised arms), and trunk/skirt vertices drop stray arm/distal bleed.
gid = {g.name: g.index for g in vg}
arm_sets = {s: {gid[n] for n in ('clavicle_' + s, 'upperarm_' + s, 'lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
limb_sets = {s: {gid[n] for n in ('upperarm_' + s, 'lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
distal_sets = {s: {gid[n] for n in ('lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
sh_pos = {s: arm.matrix_world @ arm.data.bones['upperarm_' + s].head_local for s in ('l', 'r')}
el_pos = {s: arm.matrix_world @ arm.data.bones['lowerarm_' + s].head_local for s in ('l', 'r')}
trunk_keep = {gid[n] for n in ('spine_01', 'spine_02', 'spine_03', 'neck_01') if n in gid}
debleed = 0
for v in body.data.vertices:
    ws = {e.group: e.weight for e in v.groups if e.weight > 1e-5}
    if not ws: continue
    wl = sum(ws.get(g, 0.0) for g in arm_sets['l']); wr_w = sum(ws.get(g, 0.0) for g in arm_sets['r'])
    changed = False
    if wl > 0.45 or wr_w > 0.45:
        s = 'l' if wl >= wr_w else 'r'
        ua_g = gid.get('upperarm_' + s)
        du = el_pos[s] - sh_pos[s]
        t_ua = (v.co - sh_pos[s]).dot(du.normalized()) / max(du.length, 1e-4)
        w_dist = sum(ws.get(g, 0.0) for g in distal_sets[s])
        if t_ua > 0.75 or w_dist > 0.15:
            keep = limb_sets[s]
        else:
            keep = arm_sets[s] | trunk_keep
        drop = [g for g in ws if g not in keep]
        if drop and len(drop) < len(ws):
            for g in drop: del ws[g]
            changed = True
        if 0.40 < t_ua <= 0.75 and w_dist <= 0.15 and ua_g is not None:
            fade = (0.75 - t_ua) / 0.35
            for g in list(ws):
                if g in trunk_keep:
                    dw = ws[g] * (1.0 - fade)
                    ws[g] -= dw
                    ws[ua_g] = ws.get(ua_g, 0.0) + dw
                    changed = True
    else:
        for s, sx in (('l', 1), ('r', -1)):
            if sh_pos['l'].x < 0: sx = -sx
            q, k_u = intersect_point_line(v.co, sh_pos[s], el_pos[s])
            d_ua = (v.co - (sh_pos[s] + (el_pos[s] - sh_pos[s]) * min(1.0, max(0.0, k_u)))).length
            drop = [g for g in list(ws) if g in distal_sets[s] or (g in arm_sets[s] and (v.co.z < el_pos[s].z - 0.02 * Hm or d_ua > 0.095 * Hm or v.co.x * sx < 0))]
            if drop and len(drop) < len(ws):
                for g in drop: del ws[g]
                changed = True
    if changed and ws:
        tot_w = sum(ws.values())
        for g in [e.group for e in v.groups]: vg[g].remove([v.index])
        for g, w in ws.items():
            if w > 1e-5: vg[g].add([v.index], w / tot_w, 'REPLACE')
        debleed += 1
print('arm/body weight bleed cleaned on', debleed, 'vertices')
def ramp(x, w): return min(1.0, max(0.0, x / w))
# --- garment-category base body/skirt weighting from garments.json ---
# long_robe: blend skirt across left/right legs between hem and belt while shielding shoes below hem and upper buttocks;
# dress_short: blend skirt strictly above hem, leaving lower legs/stockings/boots 100% on plain leg weights;
# trousers: keep 100% pure natural leg/pelvis heat weights (zero pelvis stealing onto thighs/buttocks).
if GCFG['legs'] in ('long_robe', 'dress_short'):
    gid = {g.name: g.index for g in vg}; names = [g.name for g in vg]
    zh = (arm.matrix_world @ arm.data.bones['thigh_l'].head_local).z
    za = (arm.matrix_world @ arm.data.bones['foot_l'].head_local).z
    zk = (arm.matrix_world @ arm.data.bones['calf_l'].head_local).z
    pel_y = (arm.matrix_world @ arm.data.bones['pelvis'].head_local).y
    is_long_robe = (GCFG['legs'] == 'long_robe')
    z_hem_w = zmin + (GCFG['hem'] + (0.0 if is_long_robe else 0.005)) * Hm
    z_belt_w = zmin + GCFG.get('belt', 0.54) * Hm
    Wm = np.zeros((len(body.data.vertices), len(names)))
    for v in body.data.vertices:
        for e in v.groups: Wm[v.index, e.group] = e.weight
    lower = [gid[n] for n in gid if n.split('_')[0] in ('thigh', 'calf', 'foot', 'ball', 'pelvis', 'root')]
    idx = [v.index for v in body.data.vertices if z_hem_w < v.co.z < min(zh + 0.02 * Hm, z_belt_w) and Wm[v.index, lower].sum() > 0.6]
    if idx:
        W0 = Wm[idx].copy()   # the plain heat weights, for shoes / stockings / buttocks
        zv = np.array([body.data.vertices[i].co.z for i in idx])
        give = 0.25 + 0.45 * np.clip((zv - za) / max(zk - za, 1e-6), 0, 1)
        for side in ('l', 'r'):
            c, t = gid.get('calf_' + side), gid.get('thigh_' + side)
            if c is not None and t is not None:
                Wm[idx, t] += give * Wm[idx, c]; Wm[idx, c] *= (1 - give)
        pts = np.array([tuple(body.data.vertices[i].co) for i in idx]) * np.array([1.0, 1.0, 4.0])
        kd2 = KDTree(len(idx))
        for k, q in enumerate(pts): kd2.insert(q, k)
        kd2.balance()
        R = 0.09 * Hm
        rk = 0.55 + 0.45 * np.clip((zv - za) / max(zk - za, 1e-6), 0, 1)
        for _ in range(2):
            sub = Wm[idx].copy()
            for k, q in enumerate(pts):
                nb = [j for _, j, _ in kd2.find_range(q, R * rk[k])]
                Wm[idx[k]] = sub[nb].mean(axis=0)
        pel = gid.get('pelvis')
        if pel is not None:
            z = np.array([body.data.vertices[i].co.z for i in idx]); f = np.clip((z - (zh - 0.08 * Hm)) / (0.1 * Hm), 0, 1) * 0.5
            Wm[idx] *= (1 - f)[:, None]; Wm[idx, pel] += f
        Wm[idx] /= np.maximum(Wm[idx].sum(axis=1, keepdims=True), 1e-6)
        segc = [(arm.matrix_world @ arm.data.bones[b + x].head_local, arm.matrix_world @ arm.data.bones[b + x].tail_local) for b in ('calf_', 'thigh_') for x in ('l', 'r')]
        for k, i in enumerate(idx):
            co = body.data.vertices[i].co
            if co.z > zh - 0.05 * Hm and co.y > pel_y + 0.01 * Hm:
                seat = ramp(co.z - (zh - 0.05 * Hm), 0.035 * Hm) * ramp(co.y - (pel_y + 0.01 * Hm), 0.03 * Hm)
                Wm[i] = (1.0 - seat) * Wm[i] + seat * W0[k]
            if not is_long_robe:
                up = min(1.0, max(0.0, (zk + 0.12 * Hm - co.z) / (0.06 * Hm)))
                if up > 0:
                    d = min((co - (h + (t - h) * min(1, max(0, intersect_point_line(co, h, t)[1])))).length for h, t in segc)
                    m = 1 - up * (1 - min(1.0, max(0.0, (d - 0.060 * Hm) / (0.025 * Hm))))
                    Wm[i] = m * Wm[i] + (1 - m) * W0[k]
        for i in idx:
            for gi, w in enumerate(Wm[i]):
                if w > 1e-3: vg[gi].add([i], float(w), 'REPLACE')
                else: vg[gi].remove([i])
        print('robe weights blended on', len(idx), 'vertices')
elif GCFG['legs'] == 'trousers':
    from collections import deque
    gid = {g.name: g.index for g in vg}
    zh = (arm.matrix_world @ arm.data.bones['thigh_l'].head_local).z
    leg_g_sets = {s: {gid[n] for n in ('thigh_' + s, 'calf_' + s, 'foot_' + s, 'ball_' + s) if n in gid} for s in ('l', 'r')}
    pel_g = gid.get('pelvis')
    pel_like_g = {gid[n] for n in ('pelvis', 'root', 'spine_01') if n in gid}
    arm_all_g = arm_sets['l'] | arm_sets['r']
    leg_s = {
        s: [
            (arm.matrix_world @ arm.data.bones['thigh_' + s].head_local, arm.matrix_world @ arm.data.bones['thigh_' + s].tail_local),
            (arm.matrix_world @ arm.data.bones['calf_' + s].head_local,  arm.matrix_world @ arm.data.bones['calf_' + s].tail_local),
            (arm.matrix_world @ arm.data.bones['foot_' + s].head_local,  arm.matrix_world @ arm.data.bones['ball_' + s].tail_local),
        ]
        for s in ('l', 'r')
    }
    def _d_side(p, s):
        best = 1e9
        for a, b in leg_s[s]:
            _, k = intersect_point_line(p, a, b)
            k = min(1.0, max(0.0, k))
            best = min(best, (p - (a + (b - a) * k)).length)
        return best
    hip_p = {s: arm.matrix_world @ arm.data.bones['thigh_' + s].head_local for s in ('l', 'r')}
    kn_p = {s: arm.matrix_world @ arm.data.bones['calf_' + s].head_local for s in ('l', 'r')}
    an_p = {s: arm.matrix_world @ arm.data.bones['foot_' + s].head_local for s in ('l', 'r')}
    def _leg_axis_pt(s, z):
        hp, kp, ap = hip_p[s], kn_p[s], an_p[s]
        if z >= kp.z:
            t = min(1.0, max(0.0, (hp.z - z) / max(hp.z - kp.z, 1e-5)))
            return hp.lerp(kp, t)
        t = min(1.0, max(0.0, (kp.z - z) / max(kp.z - ap.z, 1e-5)))
        return kp.lerp(ap, t)
    def _s_plane(p):
        cl = _leg_axis_pt('l', p.z)
        cr = _leg_axis_pt('r', p.z)
        ulr = cl - cr
        ulr = ulr.normalized() if ulr.length > 1e-6 else Vector((sx_d['l'], 0.0, 0.0))
        return (p - 0.5 * (cl + cr)).dot(ulr)
    bm_w = bmesh.new()
    bm_w.from_mesh(body.data)
    bmesh.ops.remove_doubles(bm_w, verts=bm_w.verts, dist=2e-4)
    bm_w.verts.ensure_lookup_table()
    kd_w = KDTree(len(bm_w.verts))
    for wv in bm_w.verts:
        kd_w.insert(wv.co, wv.index)
    kd_w.balance()
    v_to_w = [kd_w.find(v.co)[1] for v in body.data.vertices]
    near_leg_w = [min(_d_side(wv.co, 'l'), _d_side(wv.co, 'r')) < 0.115 * Hm for wv in bm_w.verts]
    l_seeds = [wv.index for wv in bm_w.verts if near_leg_w[wv.index] and wv.co.z < zmin + 0.05 * Hm and _s_plane(wv.co) > 0.02 * Hm]
    r_seeds = [wv.index for wv in bm_w.verts if near_leg_w[wv.index] and wv.co.z < zmin + 0.05 * Hm and _s_plane(wv.co) < -0.02 * Hm]
    r_seed_set = set(r_seeds)
    adj_w = [[e.other_vert(wv).index for e in wv.link_edges] for wv in bm_w.verts]
    lo_c, hi_c = 0.28, 0.49
    for _ in range(20):
        mid_c = 0.5 * (lo_c + hi_c)
        z_cap = zmin + mid_c * Hm
        vis = set(l_seeds)
        q = deque(l_seeds)
        hit_r = False
        while q:
            u = q.popleft()
            if u in r_seed_set:
                hit_r = True
                break
            for nb in adj_w[u]:
                if nb not in vis and near_leg_w[nb] and bm_w.verts[nb].co.z <= z_cap:
                    vis.add(nb)
                    q.append(nb)
        if hit_r:
            hi_c = mid_c
        else:
            lo_c = mid_c
    z_crotch = zmin + lo_c * Hm
    def _bfs_comp(seeds, z_lim):
        vis = set(seeds)
        q = deque(seeds)
        while q:
            u = q.popleft()
            for nb in adj_w[u]:
                if nb not in vis and near_leg_w[nb] and bm_w.verts[nb].co.z <= z_lim:
                    vis.add(nb)
                    q.append(nb)
        return vis
    comp_L = _bfs_comp(l_seeds, z_crotch - 0.002 * Hm)
    comp_R = _bfs_comp(r_seeds, z_crotch - 0.002 * Hm)
    own_s_w = []
    for wv in bm_w.verts:
        wi = wv.index
        sp_w = _s_plane(wv.co)
        if wi in comp_L and wi not in comp_R:
            own_s_w.append('l')
        elif wi in comp_R and wi not in comp_L:
            own_s_w.append('r')
        else:
            own_s_w.append('l' if (sp_w >= 0.0 if abs(sp_w) > 0.004 * Hm else _d_side(wv.co, 'l') <= _d_side(wv.co, 'r')) else 'r')
    seam_pts = []
    for e_w in bm_w.edges:
        u_w, v_w = e_w.verts[0].index, e_w.verts[1].index
        if (bm_w.verts[u_w].co.z < zh + 0.025 * Hm or bm_w.verts[v_w].co.z < zh + 0.025 * Hm) and own_s_w[u_w] != own_s_w[v_w]:
            seam_pts.append(bm_w.verts[u_w].co.copy())
            seam_pts.append(bm_w.verts[v_w].co.copy())
    kd_seam = None
    if seam_pts:
        kd_seam = KDTree(len(seam_pts))
        for idx_s, pt_s in enumerate(seam_pts):
            kd_seam.insert(pt_s, idx_s)
        kd_seam.balance()
    bm_w.free()
    crotch_clean = 0
    for v in body.data.vertices:
        if v.co.z >= zh + 0.015 * Hm:
            continue
        ws = {e.group: e.weight for e in v.groups if e.weight > 1e-5}
        if not ws or sum(ws.get(g, 0.0) for g in arm_all_g) >= 0.15:
            continue
        own_s = own_s_w[v_to_w[v.index]]
        opp_s = 'r' if own_s == 'l' else 'l'
        own_set = leg_g_sets[own_s]
        opp_set = leg_g_sets[opp_s]
        th_g = gid.get('thigh_' + own_s)
        changed = False
        w_opp = sum(ws.pop(g, 0.0) for g in list(ws) if g in opp_set)
        if w_opp > 1e-5:
            s_own = sum(ws.get(g, 0.0) for g in own_set)
            if s_own > 0.05:
                for g in list(ws):
                    if g in own_set:
                        ws[g] += w_opp * (ws[g] / s_own)
            elif th_g is not None:
                ws[th_g] = ws.get(th_g, 0.0) + w_opp
            changed = True
        d_seam = kd_seam.find(v.co)[2] if kd_seam is not None else 1e9
        if d_seam < 0.042 * Hm and pel_g is not None:
            seam_t = (1.0 - ramp(d_seam, 0.042 * Hm)) ** 1.4
            min_pel = 0.92 * seam_t
            s_own = sum(ws.get(g, 0.0) for g in own_set)
            if ws.get(pel_g, 0.0) < min_pel and s_own > 0.02:
                cur_pel = ws.get(pel_g, 0.0)
                scale_o = max(0.0, 1.0 - (min_pel - cur_pel) / max(1.0 - cur_pel, 1e-5))
                for g in list(ws):
                    if g != pel_g:
                        ws[g] *= scale_o
                ws[pel_g] = min_pel
                changed = True
        elif v.co.z < z_crotch - 0.006 * Hm and d_seam >= 0.042 * Hm and _d_side(v.co, own_s) < 0.115 * Hm and th_g is not None:
            max_pel = 0.55 * ramp(v.co.z - (z_crotch - 0.032 * Hm), 0.026 * Hm)
            cur_p_all = sum(ws.get(g, 0.0) for g in pel_like_g)
            if cur_p_all > max_pel + 1e-4:
                excess = cur_p_all - max_pel
                if max_pel <= 1e-4:
                    for g in pel_like_g:
                        ws.pop(g, None)
                else:
                    sc_p = max_pel / cur_p_all
                    for g in pel_like_g:
                        if g in ws:
                            ws[g] *= sc_p
                ws[th_g] = ws.get(th_g, 0.0) + excess
                changed = True
        if changed and ws:
            tot_w = sum(ws.values())
            for g in [e.group for e in v.groups]:
                vg[g].remove([v.index])
            for g, w in ws.items():
                if w > 1e-5:
                    vg[g].add([v.index], w / tot_w, 'REPLACE')
            crotch_clean += 1
    print(f'trousers crotch split z={lo_c:.4f}H ({z_crotch:.3f}m), cleaned {crotch_clean} vertices')
# --- face and beard follow the head: the jaw sits at the Head bone's base, so heat weights split the mouth and chin with
# the neck, and a long beard/close cowl hugs clavicle_l/r; when the head turns, the lower face then skews sideways.
Mw = arm.matrix_world; hz = (Mw @ arm.data.bones['Head'].head_local).z; ny = (Mw @ arm.data.bones['neck_01'].head_local).y
hg = vg.get('Head'); nkg = vg.get('neck_01'); clavs = {vg[n].index for n in ('clavicle_l', 'clavicle_r') if n in vg}; moved = 0
for v in body.data.vertices:
    x, y, z = v.co
    if abs(x) > 0.11 * Hm or z < Z(fneck - 0.08): continue
    rad = ((x * x) + (y - ny) ** 2) ** 0.5
    ws = {e.group: e.weight for e in v.groups if e.weight > 1e-5}
    clav_moved = False
    if z > hz - 0.050 * Hm and rad < 0.105 * Hm and nkg is not None and clavs:
        cw = sum(ws.pop(cg, 0.0) for cg in clavs if cg in ws)
        if cw > 1e-5:
            ws[nkg.index] = ws.get(nkg.index, 0.0) + cw
            clav_moved = True
    m_face = ramp(z - (hz - 0.046 * Hm), 0.020 * Hm) * ramp((ny - 0.005 * Hm) - y, 0.022 * Hm) * ramp(0.082 * Hm - abs(x), 0.020 * Hm)
    m_beard = (ramp((ny - 0.042 * Hm) - y, 0.025 * Hm) * (0.45 + 0.55 * ramp(z - Z(fneck - 0.075), 0.055 * Hm)) * ramp(0.075 * Hm - abs(x), 0.02 * Hm)) if z < hz else 0.0
    m_neck = ramp(z - (hz - 0.060 * Hm), 0.048 * Hm) * ramp(0.102 * Hm - rad, 0.025 * Hm) if z < hz + 0.03 * Hm else 0.0
    m = max(m_face, m_beard, m_neck)
    if m > 0.01:
        for g in ws: ws[g] *= (1 - m)
        ws[hg.index] = ws.get(hg.index, 0.0) + m
        moved += 1
    if m > 0.01 or clav_moved:
        tot_w = sum(ws.values())
        for g in [e.group for e in v.groups]: vg[g].remove([v.index])
        for g, w in ws.items():
            if w > 1e-5: vg[g].add([v.index], w / tot_w, 'REPLACE')
print('face/beard onto Head:', moved, 'vertices')
arm.data.pose_position = 'POSE'

# --- clips ---
# Trunk, legs, feet and clavicles copy the reference's movement away from its rest (each bone turns by the same amount in
# world space), so the new mesh bends as the old one did even though its bones sit at different angles (straight spine,
# feet to the boot toe). Arms and hands copy the reference's absolute direction, which turns the A-pose arm into the
# clip's arm. The hips travel by the leg-length ratio; each ankle is then placed where the reference's is (scaled, at
# its height above the floor) by two-bone IK, so both feet plant instead of one sinking or hanging; the spine's bend is
# CROUCH (default 0.6) keeps that share of the reference's hip drop and POSTURE (default 0.5) that share of the trunk's
# forward pitch, so they stand straighter than the stooping reference clips (not death).
def rel(b): return (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local
order = []
def walk(b):
    order.append(b.name)
    for c in b.children: walk(c)
for b in arm.data.bones:
    if b.parent is None: walk(b)
TB = arm.data.bones; SB = src.data.bones
restT = {n: TB[n].matrix_local.to_3x3() for n in order}; restS = {n: (SM3 @ SB[n].matrix_local.to_3x3()).normalized() for n in order}
relT = {n: rel(TB[n]) for n in order}
def legz(bones, M):
    return (M @ bones['thigh_l'].head_local).z - (M @ bones['foot_l'].head_local).z
def leg_reach(bones, M):
    return 0.5 * sum(((M @ bones['calf_' + s].head_local - M @ bones['thigh_' + s].head_local).length +
                      (M @ bones['foot_' + s].head_local - M @ bones['calf_' + s].head_local).length) for s in ('l', 'r'))
KLEG = min(legz(TB, arm.matrix_world) / legz(SB, src.matrix_world),
           (leg_reach(TB, arm.matrix_world) / leg_reach(SB, src.matrix_world)) * 0.995)
print('leg ratio %.4f (hip-height ratio was %.4f)' % (KLEG, SZT))
FEET = [n for n in ('foot_l', 'foot_r', 'ball_l', 'ball_r') if n in TB]
restzT = {n: (arm.matrix_world @ TB[n].head_local).z for n in FEET}; restzS = {n: (src.matrix_world @ SB[n].head_local).z for n in FEET}
MW3i = arm.matrix_world.to_3x3().inverted()
U = (MW3i @ Vector((0, 0, 1))).normalized()          # up, in armature space
SPINE = ('spine_01', 'spine_02', 'spine_03', 'neck_01')
POSTURE = float(os.environ.get('POSTURE', '0.5'))      # share of the trunk's forward pitch kept (0.5 = half the stoop)
POSTURE_BONES = ('spine_01', 'spine_02', 'spine_03', 'neck_01', 'Head')
COM = ('pelvis', 'spine_02', 'neck_01', 'Head')         # centre-of-mass proxy for balance
UPPER = ('clavicle_l', 'clavicle_r', 'Head')
k_up2 = float(os.environ.get('SHOULDER_EASE', '1.0'))   # share of the collarbones' and head's roll kept
SPN = float(os.environ.get('SPINE_EASE', '1.0'))      # share of the reference's back and neck curve kept (the lean is kept)
UPR = float(os.environ.get('CROUCH', '0.6'))          # share of the reference's hip drop kept: less crouch, straighter knees
# Standing straighter means less crouch: the hips sit higher so the knees bend less. The trunk keeps the reference's
# forward lean (easing it made the characters look as if they were falling backwards over their legs). The death clip
# keeps its full motion so the body still lands flat.
NOSTAND = ('death',)
LEGS = [('thigh_' + x, 'calf_' + x, 'foot_' + x) for x in ('l', 'r')]
FWD0 = TB['ball_l'].tail_local - TB['foot_l'].head_local + TB['ball_r'].tail_local - TB['foot_r'].head_local
FWD0 = (FWD0 - U * FWD0.dot(U)).normalized()          # the character's front at rest, from the feet
SIDE0 = FWD0.cross(U).normalized()                    # the knees' hinge axis at rest
def frame(x, y):
    x = x.normalized(); y = (y - x * y.dot(x)).normalized()
    return Matrix((x, y, x.cross(y))).transposed()
restH = {n: TB[n].head_local.copy() for n in order}; restHS = {n: SM @ SB[n].head_local for n in order}
HIPW = (restH['thigh_l'] - restH['thigh_r']).dot(SIDE0) / (restHS['thigh_l'] - restHS['thigh_r']).dot(SIDE0)   # hip-width ratio
R0_wr = {s: restS['lowerarm_' + s].inverted() @ restS['hand_' + s] for s in ('l', 'r')}
MAX_EL_TWIST = math.radians(65.0)
MAX_WR_SWING = math.radians(24.0)
MAX_WR_TWIST = math.radians(35.0)
arm.animation_data_create(); src.animation_data_create(); made = []
sc = bpy.context.scene
for pb in arm.pose.bones: pb.rotation_mode = 'QUATERNION'
for clip in clips:
    src.animation_data.action = clip
    if hasattr(src.animation_data, 'action_slot') and clip.slots and src.animation_data.action_slot is None:
        src.animation_data.action_slot = clip.slots[0]
    f0, f1 = (int(round(x)) for x in clip.frame_range)
    act = bpy.data.actions.new(clip.name + '_fit'); act.use_fake_user = True; arm.animation_data.action = act
    prev = {}
    full_clip = clip.name.lower().startswith(NOSTAND)
    cname_low = clip.name.lower()
    cname = next((b for b in ('idle_relaxed', 'idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death') if cname_low.startswith(b)), cname_low.split('_')[0])
    robe_gait = (GCFG['legs'] == 'long_robe') and (cname in ('walk', 'run', 'sprint', 'attack'))
    robe_stand_narrow = (GCFG['legs'] == 'long_robe') and (cname in ('idle', 'idle_relaxed', 'block', 'cast', 'hit'))
    if robe_gait:
        k_stride = {'walk': 0.62, 'run': 0.42, 'sprint': 0.42, 'attack': 0.55}[cname]
        k_lift   = {'walk': 0.30, 'run': 0.16, 'sprint': 0.16, 'attack': 0.30}[cname]
        k_bob    = {'walk': 0.80, 'run': 0.45, 'sprint': 0.45, 'attack': 0.85}[cname]
        dz_st    = (0.018 if cname in ('walk', 'attack') else 0.034) * Hm
    elif robe_stand_narrow:
        k_stride = 0.56 if cname == 'block' else 0.50
        k_side_stand = 0.62 if cname == 'block' else 0.56
        k_crouch = 0.42 if cname == 'block' else (0.35 if cname == 'hit' else 0.22)
    def build_pose(fr, fix):
        sc.frame_set(fr)
        full = full_clip
        k_up = 1.0 if full else UPR; k_sp = 1.0 if full else SPN
        Rs_pose = {n: (SM3 @ src.pose.bones[n].matrix.to_3x3()).normalized() for n in order}
        Ds = {n: Rs_pose[n] @ restS[n].inverted() for n in order}
        Dn = {'pelvis': Ds['pelvis']}
        qrel = {n: Quaternion().slerp((Ds[TB[n].parent.name].inverted() @ Ds[n]).to_quaternion(), k_sp).to_matrix() for n in SPINE}
        def chain():
            for n in SPINE: Dn[n] = Dn[TB[n].parent.name] @ qrel[n]
        chain()
        if k_sp < 1:
            def tv(D):
                v = Vector()
                for n in SPINE[:3]: v += (D[n] @ restT[n]).col[1] * TB[n].length
                return v
            C = tv(Dn).rotation_difference(tv(Ds)).to_matrix()
            qrel['spine_01'] = (Dn['pelvis'].inverted() @ C @ Dn['pelvis']) @ qrel['spine_01']
            chain()
        for n in UPPER:
            par = TB[n].parent.name
            Dn[n] = Dn[par] @ Quaternion().slerp((Ds[par].inverted() @ Ds[n]).to_quaternion(), k_up2 if not full else 1.0).to_matrix()
        Rw0 = {}
        for n in order:
            if ARMS.match(n): Rw0[n] = Rs_pose[n]
            else: Rw0[n] = Dn.get(n, Ds[n]) @ restT[n]
        for s in ('l', 'r'):
            ua, la, ha = 'upperarm_' + s, 'lowerarm_' + s, 'hand_' + s
            Dua = Rw0[ua] @ restT[ua].inverted(); Dla = Rw0[la] @ restT[la].inverted()
            q_el = (restT[la].inverted() @ Dua.inverted() @ Dla @ restT[la]).to_quaternion()
            if q_el.w < 0: q_el.negate()
            tw_el = 2.0 * math.atan2(q_el.y, max(q_el.w, 1e-8))
            cos_b = max(0.0, Rw0[ua].col[1].normalized().dot(Rw0[la].col[1].normalized()))
            Rw0[ua] = Quaternion(Rw0[ua].col[1].normalized(), 0.55 * cos_b * tw_el).to_matrix() @ Rw0[ua]
            Dua2 = Rw0[ua] @ restT[ua].inverted()
            q_el2 = (restT[la].inverted() @ Dua2.inverted() @ Dla @ restT[la]).to_quaternion()
            if q_el2.w < 0: q_el2.negate()
            tw_rem = 2.0 * math.atan2(q_el2.y, max(q_el2.w, 1e-8))
            tw_cap = MAX_EL_TWIST * math.tanh(tw_rem / MAX_EL_TWIST)
            if abs(tw_rem - tw_cap) > 1e-4:
                Rw0[la] = Quaternion(Rw0[la].col[1].normalized(), tw_cap - tw_rem).to_matrix() @ Rw0[la]
            M_wr = (Rs_pose[la].inverted() @ Rs_pose[ha]) @ R0_wr[s].inverted()
            qw = M_wr.to_quaternion()
            if qw.w < 0: qw.negate()
            qt = Quaternion((qw.w, 0.0, qw.y, 0.0)).normalized()
            qs = qw @ qt.inverted()
            if qs.w < 0: qs.negate()
            qt_c = Quaternion((0.0, 1.0, 0.0), MAX_WR_TWIST * math.tanh(2.0 * math.atan2(qt.y, max(qt.w, 1e-8)) / MAX_WR_TWIST))
            sv = Vector((qs.x, qs.y, qs.z))
            ang_s = MAX_WR_SWING * math.tanh(2.0 * math.atan2(sv.length, max(qs.w, 1e-8)) / MAX_WR_SWING)
            qs_c = Quaternion(sv.normalized(), ang_s) if sv.length > 1e-8 else Quaternion()
            Rw0[ha] = Rw0[la] @ (qs_c @ qt_c).to_matrix() @ R0_wr[s]
            Rha_delta = Rw0[ha] @ Rs_pose[ha].inverted()
            for fn_b in TB[ha].children_recursive:
                Rw0[fn_b.name] = Rha_delta @ Rs_pose[fn_b.name]
        if POSTURE < 1 and not full:
            f = Dn['pelvis'] @ FWD0; f = (f - U * f.dot(U)).normalized()
            ax = f.cross(U).normalized()
            for n in POSTURE_BONES:
                d = Rw0[n].col[1]
                pitch = math.atan2(d.dot(f), d.dot(U))
                if pitch > 0: Rw0[n] = Matrix.Rotation(pitch * (1 - POSTURE), 3, ax) @ Rw0[n]
        if robe_gait:
            fw_p = Dn['pelvis'] @ FWD0
            fw_p = fw_p - U * fw_p.dot(U)
            fw_p = fw_p.normalized() if fw_p.length > 1e-6 else FWD0
            q_yaw = FWD0.rotation_difference(fw_p)
            for s_ft in ('l', 'r'):
                fn_s = 'foot_' + s_ft
                bn_s = 'ball_' + s_ft
                As0 = SM @ src.pose.bones[fn_s].head
                dz_r = KLEG * (As0 - restHS[fn_s]).dot(U)
                t_sw = min(1.0, max(0.0, (dz_r - dz_st) / (0.055 * Hm)))
                w_sw = t_sw * t_sw * (3.0 - 2.0 * t_sw)
                if w_sw > 1e-4:
                    for bn_f in (fn_s, bn_s):
                        if bn_f not in Rw0:
                            continue
                        qc = Rw0[bn_f].to_quaternion()
                        qr = (q_yaw.to_matrix() @ restT[bn_f]).to_quaternion()
                        if qc.dot(qr) < 0.0:
                            qr.negate()
                        Rw0[bn_f] = qc.slerp(qr, 0.68 * w_sw).to_matrix()
        Pw = {}; basis = {}
        def solve(Rw, fx=None):
            for n in order:
                sp = src.pose.bones[n]
                par = TB[n].parent
                Pp = Pw[par.name] if par else Matrix.Identity(4)
                R3 = (Pp.to_3x3() @ relT[n].to_3x3()).inverted() @ Rw[n]
                loc = Vector()
                if n in ('root', 'pelvis'):
                    off = KLEG * (SM @ sp.head - restHS[n])
                    if robe_gait or robe_stand_narrow:
                        off = off + FWD0 * (off.dot(FWD0) * (k_stride - 1.0))
                        if robe_stand_narrow:
                            off = off + SIDE0 * (off.dot(SIDE0) * (k_side_stand - 1.0))
                            dn_st = off.dot(U)
                            if dn_st < 0.0:
                                off = off - U * dn_st * (1.0 - k_crouch)
                        if robe_gait:
                            off = off + SIDE0 * (off.dot(SIDE0) * (0.85 - 1.0))
                            if n == 'pelvis':
                                up_p = off.dot(U)
                                if up_p > 0.0:
                                    off = off - U * up_p * (1.0 - k_bob)
                    if n == 'pelvis' and k_up < 1:
                        dn = off.dot(U)
                        if dn < 0: off = off - U * dn * (1 - k_up)
                    head = TB[n].head_local + off
                    if n == 'pelvis' and fx is not None: head = head + fx
                    loc = relT[n].to_3x3().inverted() @ ((Pp.inverted() @ head) - relT[n].translation)
                B4 = Matrix.Translation(loc) @ R3.to_4x4()
                basis[n] = (R3, loc); Pw[n] = Pp @ relT[n] @ B4
        solve(Rw0, fix)
        Rt = Pw['root'].translation.copy(); Rs = SM @ src.pose.bones['root'].head
        if not full:
            cs = sum((SM @ src.pose.bones[n].head for n in COM), Vector()) / len(COM)
            cs_rel = KLEG * (cs - Rs)
            if robe_gait:
                cs_rel = cs_rel + FWD0 * (cs_rel.dot(FWD0) * (k_stride - 1.0)) + SIDE0 * (cs_rel.dot(SIDE0) * (0.85 - 1.0))
            elif robe_stand_narrow:
                cs_rel = cs_rel + FWD0 * (cs_rel.dot(FWD0) * (k_stride - 1.0)) + SIDE0 * (cs_rel.dot(SIDE0) * (k_side_stand - 1.0))
            ct = sum((Pw[n].translation for n in COM), Vector()) / len(COM)
            dlt = (Rt + cs_rel) - ct; dlt = dlt - U * dlt.dot(U)
            fix = fix + dlt; solve(Rw0, fix)
        Rw = dict(Rw0); targets = {}; need_drop = 0.0
        for t, c, f in LEGS:
            H = Pw[t].translation.copy(); K = Pw[c].translation.copy(); A = Pw[f].translation.copy()
            As = SM @ src.pose.bones[f].head
            T = Rt + KLEG * (As - Rs)
            hz = restH[f].dot(U) + KLEG * (As - restHS[f]).dot(U)
            sd = Pw['root'].to_3x3() @ TB['root'].matrix_local.to_3x3().inverted() @ SIDE0
            T = T + sd * ((As - Rs).dot(sd) * (HIPW - KLEG))
            if robe_stand_narrow:
                fw_r = Pw['root'].to_3x3() @ TB['root'].matrix_local.to_3x3().inverted() @ FWD0
                fw_r = (fw_r - U * fw_r.dot(U)).normalized()
                sd_r = (sd - U * sd.dot(U)).normalized()
                d_rel = KLEG * ((As - Rs) - (restHS[f] - restHS['root']))
                dfw = d_rel.dot(fw_r)
                dsd = d_rel.dot(sd_r)
                T = T + fw_r * (dfw * (k_stride - 1.0)) + sd_r * (dsd * (k_side_stand - 1.0))
            if robe_gait:
                fw_r = Pw['root'].to_3x3() @ TB['root'].matrix_local.to_3x3().inverted() @ FWD0
                fw_r = (fw_r - U * fw_r.dot(U)).normalized()
                d_rel = KLEG * ((As - Rs) - (restHS[f] - restHS['root']))
                dfw = d_rel.dot(fw_r)
                dz_raw = KLEG * (As - restHS[f]).dot(U)
                t_sw = min(1.0, max(0.0, (dz_raw - dz_st) / (0.055 * Hm)))
                w_sw = t_sw * t_sw * (3.0 - 2.0 * t_sw)
                dfw_new = dfw * k_stride
                if w_sw > 0.0 and dfw_new < -0.105 * Hm:
                    ex_b = -0.105 * Hm - dfw_new
                    dfw_cap = -0.105 * Hm - (0.050 * Hm) * math.tanh(ex_b / (0.050 * Hm))
                    dfw_new = dfw_new * (1.0 - w_sw) + dfw_cap * w_sw
                T = T + fw_r * (dfw_new - dfw)
                dz_use = (dz_st + (dz_raw - dz_st) * k_lift) if dz_raw > dz_st else dz_raw
                hz = restH[f].dot(U) + dz_use
                if w_sw > 0.0:
                    bn_ball = 'ball_' + f.split('_')[1]
                    v_f2b = Rw0[f] @ (restT[f].inverted() @ (TB[bn_ball].head_local - TB[f].head_local))
                    v_b2t = Rw0[bn_ball] @ (restT[bn_ball].inverted() @ (TB[bn_ball].tail_local - TB[bn_ball].head_local))
                    min_hz = max(
                        restH[bn_ball].dot(U) + 0.006 * Hm * w_sw - v_f2b.dot(U),
                        TB[bn_ball].tail_local.dot(U) + 0.006 * Hm * w_sw - (v_f2b + v_b2t).dot(U),
                    )
                    if hz < min_hz:
                        hz = min_hz
            T = T + U * (hz - T.dot(U)); targets[f] = T
            L1 = (K - H).length; L2 = (A - K).length; v = T - H
            max_d = (L1 + L2) * 0.992
            if v.length > max_d:
                b_q = -v.dot(U); c_q = v.length_squared - max_d * max_d
                dz = b_q - math.sqrt(max(0.0, b_q * b_q - c_q))
                need_drop = max(need_drop, max(0.0, dz))
            d = min(max(v.length, abs(L1 - L2) + 1e-4), (L1 + L2) * 0.9995); vn = v.normalized()
            Dt = Rw0[t] @ restT[t].inverted()
            hinge = Dt @ SIDE0; front = Dt @ FWD0
            pole = hinge.cross(vn)
            if pole.dot(front) < 0: pole = -pole
            pole.normalize(); hn = vn.cross(pole).normalized()
            if hn.dot(hinge) < 0: hn = -hn
            a = (L1 * L1 + d * d - L2 * L2) / (2 * d); h = max(L1 * L1 - a * a, 0) ** 0.5
            K2 = H + vn * a + pole * h; A2 = H + vn * d
            R1 = frame(K2 - H, hn) @ frame(K - H, hinge).transposed()
            hc = R1 @ (Rw0[c] @ restT[c].inverted() @ SIDE0)
            R2 = frame(A2 - K2, hn) @ frame(R1 @ (A - K), hc).transposed()
            Rw[t] = R1 @ Rw0[t]; Rw[c] = R2 @ R1 @ Rw0[c]
        solve(Rw, fix)
        over = max(0.0, max((Pw[f].translation - targets[f]).dot(U) for _, _, f in LEGS))
        return basis, over, need_drop, fix
    max_dz = 0.0
    if not full_clip:
        for fr in range(f0, f1 + 1):
            _, _, nd, _ = build_pose(fr, Vector((0, 0, 0)))
            if nd > max_dz: max_dz = nd
    clip_fix0 = -U * min(max_dz, 0.045 * Hm)
    for fr in range(f0, f1 + 1):
        fix = clip_fix0.copy()
        basis, over, _, used = build_pose(fr, fix)
        if over >= 0.002:
            for _ in range(3):
                fix = fix - U * (over + 0.002)
                basis, over, _, _ = build_pose(fr, fix)
                if over < 0.002: break
        for n in order:
            pb = arm.pose.bones[n]; R3, loc = basis[n]; q = R3.to_quaternion()
            if n in prev and prev[n].dot(q) < 0: q.negate()
            prev[n] = q; pb.rotation_quaternion = q
            pb.keyframe_insert('rotation_quaternion', frame=fr, group=n)
            if n in ('root', 'pelvis'):
                pb.location = loc; pb.keyframe_insert('location', frame=fr, group=n)
    arm.animation_data.action = None
    made.append((clip.name, act, (f0, f1)))
src.animation_data.action = None
for clip in clips: bpy.data.actions.remove(clip)
bpy.data.objects.remove(src)
for name, act, _ in made: act.name = name
print('clips', [(n, r) for n, _, r in made])
# a T-less rest is what the game binds; leave the armature in rest pose with no active action
for x in bpy.context.selected_objects: x.select_set(False)
for o in (arm, body): o.select_set(True)
bpy.context.view_layer.objects.active = arm
print(bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True, export_animations=True,
    export_animation_mode='ACTIONS', export_force_sampling=True, export_frame_step=1, export_optimize_animation_size=True,
    export_tangents=True, export_image_format='WEBP', export_image_quality=90, export_yup=True, export_draco_mesh_compression_enable=True))
bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(OUT)[0] + '.blend')
