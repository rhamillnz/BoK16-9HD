# James post-pass: in the run, corners of his tunic hem poke up because add_cloth.py stopped at
# z_hard_lo ~ 0.692m and measured trouser radius without excluding cross-leg verts, leaving tunic
# hem corners at cl=0.00 (weighted ~0.94-0.99 to thigh_l/thigh_r). When the thigh lifts, those
# corners rise above neighbouring cloth_*-driven hem vertices.
#
# This weights-only post-pass:
# 1. Computes clean trouser radii around each thigh bone (0.55..0.63m, strictly own side) and
#    clearance clr for non-arm vertices in 0.64..0.90m.
# 2. Scans all candidate tunic shell hem vertices (0.665 <= z < 0.895, clr > 0.024, outside
#    crotch box, NOT filtered by cl0 > 0.05) across every frame of the 'run' clip to find
#    vertices that spike upward relative to nearby same-side cloth reference vertices (cl0 > 0.45,
#    0.70 <= z <= 0.85).
# 3. Builds a smooth, non-diluting blend alpha over welded mesh adjacency (including 0.1mm UV-seam
#    position buckets) and transfers weight monotonically from lower-body bones (preserving the
#    pelvis/thigh/calf ratio) to the inverse-distance mean of the nearest same-side cloth_* chain.
# Everything else (rest positions, bones, all clips, arms, belt/pouch/other vertices) is unchanged.
#
# Usage:
#   blender.exe -b --factory-startup --python-exit-code 1 -P tools/bake/james_hem_pass.py -- IN.glb OUT.glb [SPIKE]
import math
import sys
import numpy as np
import bpy
from mathutils import Matrix, Vector

A = sys.argv[sys.argv.index('--') + 1:]
IN, OUT = A[0], A[1]
SPIKE = float(A[2]) if len(A) > 2 else 0.04

Z_TOP = 0.895
CLR_MIN = 0.024
ARM_PREFIXES = (
    'clavicle_', 'upperarm_', 'lowerarm_', 'hand_',
    'thumb_', 'index_', 'middle_', 'ring_', 'pinky_',
)
LOWER_NAMES = {'pelvis', 'root', 'thigh_l', 'thigh_r', 'calf_l', 'calf_r'}

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=IN)

arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
body = bpy.data.objects['body']
assert arm.matrix_world == Matrix.Identity(4) and body.matrix_world == Matrix.Identity(4)

me = body.data
n = len(me.vertices)
names = {g.index: g.name for g in body.vertex_groups}


def eval_mesh():
    ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = ev.to_mesh()
    co = np.array([v.co[:] for v in m.vertices], dtype=np.float64)
    no = np.array([v.normal[:] for v in m.vertices], dtype=np.float64)
    ev.to_mesh_clear()
    return co, no


def deformed():
    ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = ev.to_mesh()
    co = np.array([v.co[:] for v in m.vertices], dtype=np.float64)
    ev.to_mesh_clear()
    return co


def seg_closest(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-12:
        return a.copy()
    k = min(1.0, max(0.0, (p - a).dot(ab) / l2))
    return a + ab * k


def apply_action(act):
    arm.animation_data_create()
    arm.animation_data.action = act
    if getattr(act, 'slots', None):
        arm.animation_data.action_slot = act.slots[0]


# a) Read rest positions/normals and original weights
orig_action = arm.animation_data.action if arm.animation_data else None
orig_slot = arm.animation_data.action_slot if arm.animation_data else None
orig_frame = bpy.context.scene.frame_current

arm.data.pose_position = 'REST'
bpy.context.view_layer.update()
R, N = eval_mesh()
arm.data.pose_position = 'POSE'
bpy.context.view_layer.update()

W0 = [{names[g.group]: g.weight for g in v.groups if g.weight > 0.0} for v in me.vertices]
cl0 = np.array([sum(w for k, w in d.items() if k.startswith('cloth_')) for d in W0], dtype=np.float64)
is_arm = np.array([sum(w for k, w in d.items() if k.startswith(ARM_PREFIXES)) > 0.1 for d in W0], dtype=bool)

# b) Compute clean trouser radius r_tr['l'|'r'] and clearance clr
tb = arm.data.bones
thigh_seg = {
    'l': (tb['thigh_l'].head_local.copy(), tb['thigh_l'].tail_local.copy()),
    'r': (tb['thigh_r'].head_local.copy(), tb['thigh_r'].tail_local.copy()),
}
c_x = 0.5 * (thigh_seg['l'][0].x + thigh_seg['r'][0].x)
sx_l = 1.0 if (thigh_seg['l'][0].x - c_x) >= 0.0 else -1.0

n_bins = 12
r_tr = {}
for s in ('l', 'r'):
    ta, tb_end = thigh_seg[s]
    sgn = sx_l if s == 'l' else -sx_l
    bins = [[] for _ in range(n_bins)]
    all_d = []
    for i in range(n):
        if is_arm[i] or not (0.55 <= R[i, 2] <= 0.63):
            continue
        if (R[i, 0] - c_x) * sgn < 0.005:
            continue
        pt = Vector((float(R[i, 0]), float(R[i, 1]), float(R[i, 2])))
        dv = pt - seg_closest(pt, ta, tb_end)
        d = dv.length
        phi = math.atan2(dv.x, -dv.y) % (2.0 * math.pi)
        b = int(phi / (2.0 * math.pi / n_bins)) % n_bins
        bins[b].append(d)
        all_d.append(d)
    fb = float(np.median(all_d)) if all_d else 0.07
    r_tr[s] = [float(np.percentile(bins[b], 95)) if len(bins[b]) >= 4 else fb for b in range(n_bins)]

clr = np.full(n, -1.0, dtype=np.float64)
for i in range(n):
    if is_arm[i] or not (0.64 <= R[i, 2] <= 0.90):
        continue
    pt = Vector((float(R[i, 0]), float(R[i, 1]), float(R[i, 2])))
    clrs = []
    for s in ('l', 'r'):
        ta, tb_end = thigh_seg[s]
        dv = pt - seg_closest(pt, ta, tb_end)
        phi = math.atan2(dv.x, -dv.y) % (2.0 * math.pi)
        b = int(phi / (2.0 * math.pi / n_bins)) % n_bins
        clrs.append(dv.length - r_tr[s][b])
    clr[i] = min(clrs)

# c) Welded adjacency (polygon edges + 0.1mm position buckets)
adj_sets = [set() for _ in range(n)]
for poly in me.polygons:
    vs = list(poly.vertices)
    for a_v, b_v in zip(vs, vs[1:] + vs[:1]):
        adj_sets[a_v].add(b_v)
        adj_sets[b_v].add(a_v)

pos_buckets = {}
for i in range(n):
    pk = (
        int(round(float(R[i, 0]) * 10000.0)),
        int(round(float(R[i, 1]) * 10000.0)),
        int(round(float(R[i, 2]) * 10000.0)),
    )
    pos_buckets.setdefault(pk, []).append(i)

for vis in pos_buckets.values():
    if len(vis) >= 2:
        merged = set(vis)
        for vi in vis:
            merged.update(adj_sets[vi])
        for vi in vis:
            adj_sets[vi] = set(merged)
            adj_sets[vi].discard(vi)

adj = [sorted(s) for s in adj_sets]

# d) Reference cloth pool
src = np.where((cl0 > 0.45) & (R[:, 2] >= 0.70) & (R[:, 2] <= 0.85))[0]
src_cloth = {}
for s_np in src:
    s_i = int(s_np)
    cw = {k: w for k, w in W0[s_i].items() if k.startswith('cloth_') and w > 0.0}
    tot = sum(cw.values())
    if tot > 1e-6:
        src_cloth[s_i] = {k: w / tot for k, w in cw.items()}

# e) Candidate tunic shell hem (do NOT filter by cl0 > 0.05)
outside_crotch = (np.abs(R[:, 0]) > 0.04) | (np.abs(R[:, 1]) > 0.09)
hem_mask = (~is_arm) & (R[:, 2] >= 0.665) & (R[:, 2] < Z_TOP) & (clr > CLR_MIN) & outside_crotch
hem = np.where(hem_mask)[0]
hem_set = set(int(h) for h in hem)

# Hem edges for stretch diagnostics
hem_edges = []
hem_edge_rest = []
for e in me.edges:
    u, v = int(e.vertices[0]), int(e.vertices[1])
    if u in hem_set or v in hem_set:
        l0 = float(np.linalg.norm(R[u] - R[v]))
        if l0 > 1e-6:
            hem_edges.append((u, v))
            hem_edge_rest.append(l0)
hem_edges = np.array(hem_edges, dtype=np.int64)
hem_edge_rest = np.array(hem_edge_rest, dtype=np.float64)

# f) Measure run-clip spike for each hem vertex
near_src = []
for i_np in hem:
    i = int(i_np)
    if abs(R[i, 0]) > 0.025:
        side_src = src[(R[src, 0] * R[i, 0]) > -0.005]
    else:
        side_src = src
    if len(side_src) == 0:
        side_src = src
    dists = np.linalg.norm(R[side_src] - R[i], axis=1)
    within = side_src[dists < 0.09]
    if len(within) == 0:
        within = side_src[np.argsort(dists)[:6]]
    near_src.append(within)


def measure_run_spikes():
    act = bpy.data.actions['run']
    apply_action(act)
    f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    best = np.full(len(hem), -1e9, dtype=np.float64)
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        dz = deformed()[:, 2] - R[:, 2]
        for k, i_np in enumerate(hem):
            i = int(i_np)
            cur = float(dz[i] - np.median(dz[near_src[k]]))
            if cur > best[k]:
                best[k] = cur
    return best


def measure_hem_stretch(clip_name):
    act = bpy.data.actions[clip_name]
    apply_action(act)
    f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
    max_e = np.zeros(len(hem_edges), dtype=np.float64)
    if len(hem_edges) == 0:
        return 0, 0, 0.0
    u_idx = hem_edges[:, 0]
    v_idx = hem_edges[:, 1]
    for f in range(f0, f1 + 1):
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        D = deformed()
        cur_len = np.linalg.norm(D[u_idx] - D[v_idx], axis=1)
        stretch = cur_len - hem_edge_rest
        max_e = np.maximum(max_e, stretch)
    return int((max_e > 0.05).sum()), int((max_e > 0.08).sum()), float(max_e.max())


best_dz_before = measure_run_spikes()
stretch_before = {c: measure_hem_stretch(c) for c in ('run', 'sprint')}

# g) Smooth non-diluting alpha
raw_alpha = np.zeros(n, dtype=np.float64)
for k, i_np in enumerate(hem):
    i = int(i_np)
    raw_alpha[i] = (
        np.clip((best_dz_before[k] - SPIKE * 0.5) / (SPIKE * 0.5), 0.0, 1.0)
        * np.clip((clr[i] - CLR_MIN) / 0.018, 0.0, 1.0)
        * np.clip((Z_TOP - R[i, 2]) / 0.068, 0.0, 1.0)
    )

sm_zone = np.where(
    (~is_arm)
    & (R[:, 2] >= 0.66)
    & (R[:, 2] < Z_TOP)
    & (clr > CLR_MIN - 0.004)
    & outside_crotch
)[0]

alpha = raw_alpha.copy()
for _ in range(4):
    na = alpha.copy()
    for i_np in sm_zone:
        i = int(i_np)
        nbs = adj[i]
        m_nb = float(alpha[nbs].mean()) if nbs else 0.0
        na[i] = max(raw_alpha[i], 0.55 * alpha[i] + 0.45 * m_nb)
    alpha = na

alpha *= np.clip((Z_TOP - R[:, 2]) / 0.068, 0.0, 1.0)

for vis in pos_buckets.values():
    if len(vis) >= 2:
        avg_a = float(np.mean([alpha[vi] for vi in vis]))
        for vi in vis:
            alpha[vi] = avg_a

# h) Pure same-side cloth-fraction transfer
changed = 0
for idx_np in np.where(alpha > 0.03)[0]:
    i = int(idx_np)
    if abs(R[i, 0]) > 0.025:
        side_src = src[(R[src, 0] * R[i, 0]) > -0.005]
    else:
        side_src = src
    if len(side_src) == 0:
        side_src = src

    d_ = np.linalg.norm(R[side_src] - R[i], axis=1)
    if float(d_.min()) > 0.12:
        continue
    idx = np.argsort(d_)[:6]
    wts = 1.0 / (d_[idx] + 0.01)
    wts /= wts.sum()

    tgt_cl = float(np.sum(cl0[side_src[idx]] * wts))
    alloc = {}
    for j_np, wj in zip(side_src[idx], wts):
        j = int(j_np)
        for k, wf in src_cloth[j].items():
            alloc[k] = alloc.get(k, 0.0) + wf * float(wj)
    s_al = sum(alloc.values())
    if s_al <= 1e-6:
        continue

    if cl0[i] >= tgt_cl - 0.02:
        continue

    lw = sum(W0[i].get(k, 0.0) for k in LOWER_NAMES)
    if lw < 0.05:
        continue

    need = min((tgt_cl - float(cl0[i])) * float(alpha[i]), lw * 0.90)
    if need <= 0.015:
        continue

    d = dict(W0[i])
    scale = (lw - need) / lw
    for k in LOWER_NAMES:
        if k in d:
            d[k] *= scale
    for k, wf in alloc.items():
        d[k] = d.get(k, 0.0) + need * (wf / s_al)

    top = sorted([(k, w) for k, w in d.items() if w > 1e-4], key=lambda kv: -kv[1])[:4]
    s_ = sum(w for _, w in top)
    if s_ <= 1e-6:
        continue

    for g in list(me.vertices[i].groups):
        body.vertex_groups[g.group].remove([i])
    for k, w in top:
        body.vertex_groups[k].add([i], w / s_, 'REPLACE')
    changed += 1

# Ensure all mesh vertices have <= 4 normalized influences
max_inf = 0
for i in range(n):
    gs = [(g.group, g.weight) for g in me.vertices[i].groups if g.weight > 1e-4]
    if len(gs) > max_inf:
        max_inf = len(gs)
    if len(gs) > 4:
        top = sorted(gs, key=lambda kv: -kv[1])[:4]
        s_ = sum(w for _, w in top)
        for g in list(me.vertices[i].groups):
            body.vertex_groups[g.group].remove([i])
        for gid, w in top:
            body.vertex_groups[gid].add([i], w / s_, 'REPLACE')

bpy.context.view_layer.update()

# i) Diagnostics before exporting
best_dz_after = measure_run_spikes()
stretch_after = {c: measure_hem_stretch(c) for c in ('run', 'sprint')}

print(f'james_hem_pass: SPIKE={SPIKE:.3f} CLR_MIN={CLR_MIN:.3f} hem_verts={len(hem)} src_verts={len(src)} changed={changed} max_inf={max_inf}')
print(
    f'  run spikes > {SPIKE:.3f}: before={int((best_dz_before > SPIKE).sum())} (max={best_dz_before.max():.4f}m), '
    f'after={int((best_dz_after > SPIKE).sum())} (max={best_dz_after.max():.4f}m)'
)
for c in ('run', 'sprint'):
    b5, b8, bm = stretch_before[c]
    a5, a8, am = stretch_after[c]
    print(
        f'  hem-edge stretch ({c}): before >5cm={b5} >8cm={b8} max={bm:.4f}m | '
        f'after >5cm={a5} >8cm={a8} max={am:.4f}m'
    )

# Restore original scene/action state before export
arm.data.pose_position = 'POSE'
if arm.animation_data:
    arm.animation_data.action = orig_action
    if getattr(arm.animation_data, 'action_slot', None) is not None:
        try:
            arm.animation_data.action_slot = orig_slot
        except Exception:
            pass
bpy.context.scene.frame_set(orig_frame)
bpy.context.view_layer.update()

# j) Export OUT
for o in bpy.data.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(
    filepath=OUT,
    export_format='GLB',
    use_selection=True,
    export_skins=True,
    export_animations=True,
    export_animation_mode='ACTIONS',
    export_force_sampling=True,
    export_frame_step=1,
    export_optimize_animation_size=True,
    export_tangents=True,
    export_image_format='WEBP',
    export_image_quality=90,
    export_yup=True,
    export_draco_mesh_compression_enable=True,
)
print('done')
