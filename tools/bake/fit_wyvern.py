"""Rig a quadruped/folded-wing Pixal3D wyvern bake onto the ISOBaK 31-bone wyv rig.

Usage:
    blender -b --factory-startup --python-exit-code 1 -P tools/bake/fit_wyvern.py -- \
        <donor_wyv.glb> <baked_wyvern.glb> <out_rig.glb>
"""

import heapq
import math
import os
import sys
from collections import defaultdict, deque

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector


# Expected 31-bone wyv rig hierarchy: (bone_name, parent_name)
WYV_BONE_PARENTS = [
    ('pivot', None),
    ('hips', 'pivot'),
    ('chest', 'hips'),
    ('neck1', 'chest'),
    ('neck2', 'neck1'),
    ('neck3', 'neck2'),
    ('head', 'neck3'),
    ('jaw', 'head'),
    ('warm_l', 'chest'),
    ('wfore_l', 'warm_l'),
    ('wfing0_l', 'wfore_l'),
    ('wfing1_l', 'wfore_l'),
    ('wfing2_l', 'wfore_l'),
    ('wfing3_l', 'wfore_l'),
    ('warm_r', 'chest'),
    ('wfore_r', 'warm_r'),
    ('wfing0_r', 'wfore_r'),
    ('wfing1_r', 'wfore_r'),
    ('wfing2_r', 'wfore_r'),
    ('wfing3_r', 'wfore_r'),
    ('tail1', 'hips'),
    ('tail2', 'tail1'),
    ('tail3', 'tail2'),
    ('tail4', 'tail3'),
    ('tail5', 'tail4'),
    ('thigh_l', 'hips'),
    ('shin_l', 'thigh_l'),
    ('foot_l', 'shin_l'),
    ('thigh_r', 'hips'),
    ('shin_r', 'thigh_r'),
    ('foot_r', 'shin_r'),
]


def _mean_pt(pts, fallback):
    if not pts:
        return Vector(fallback)
    return sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)


def _slice_center(vs, y0, half_y=0.12, x_lim=None, z_lim=None, fallback=(0.0, 0.0, 0.8)):
    sub = [
        v for v in vs
        if abs(v.y - y0) <= half_y
        and (x_lim is None or x_lim[0] <= v.x <= x_lim[1])
        and (z_lim is None or z_lim[0] <= v.z <= z_lim[1])
    ]
    if not sub:
        return Vector(fallback)
    mx = sum(v.x for v in sub) / len(sub)
    mz = sum(v.z for v in sub) / len(sub)
    return Vector((mx, y0, mz))


def compute_wyvern_bones(vs):
    """Derive 31-bone (head, tail) world positions directly from wyvern mesh geometry."""
    # Torso centerline slices (exclude outer wings/limbs with tight X corridor and belly/spine Z band)
    hip_pt = _slice_center(vs, 0.15, half_y=0.12, x_lim=(-0.22, 0.25), z_lim=(0.25, 1.25), fallback=(0.02, 0.15, 0.85))
    mid_pt = _slice_center(vs, -0.25, half_y=0.12, x_lim=(-0.22, 0.25), z_lim=(0.35, 1.20), fallback=(0.03, -0.25, 0.88))
    chest_pt = _slice_center(vs, -0.60, half_y=0.12, x_lim=(-0.22, 0.28), z_lim=(0.45, 1.22), fallback=(0.08, -0.60, 0.90))

    # Neck curve chest -> head base
    n1_tail = _slice_center(vs, -0.85, half_y=0.10, x_lim=(-0.20, 0.28), z_lim=(0.48, 1.22), fallback=(0.05, -0.85, 0.85))
    n2_tail = _slice_center(vs, -1.10, half_y=0.10, x_lim=(-0.20, 0.28), z_lim=(0.55, 1.24), fallback=(0.08, -1.10, 0.92))
    n3_tail = _slice_center(vs, -1.35, half_y=0.10, x_lim=(-0.22, 0.32), z_lim=(0.72, 1.28), fallback=(0.10, -1.35, 1.04))

    # Head and snout
    snout_sub = [v for v in vs if v.y < -1.78]
    snout_pt = _mean_pt(snout_sub, (0.13, -1.88, 0.92))
    head_head = n3_tail
    head_tail = Vector((snout_pt.x, -1.78, max(snout_pt.z + 0.06, n3_tail.z - 0.04)))

    # Lower jaw
    jaw_sub = [v for v in vs if v.y < -1.40 and v.z < 0.93]
    jaw_tip = min(jaw_sub, key=lambda v: v.y) if jaw_sub else Vector((snout_pt.x, -1.85, 0.83))
    jaw_head = Vector((0.5 * (head_head.x + jaw_tip.x), -1.48, 0.88))
    jaw_tail = Vector((jaw_tip.x, jaw_tip.y + 0.05, max(0.79, jaw_tip.z + 0.02)))

    # Tail chain hips -> tail tip
    t1_head = _slice_center(vs, 0.35, half_y=0.10, x_lim=(-0.25, 0.25), z_lim=(0.35, 1.25), fallback=(0.01, 0.35, 0.85))
    t2_head = _slice_center(vs, 0.68, half_y=0.12, fallback=(-0.06, 0.68, 0.65))
    t3_head = _slice_center(vs, 1.00, half_y=0.12, fallback=(0.01, 1.00, 0.54))
    t4_head = _slice_center(vs, 1.32, half_y=0.12, fallback=(0.18, 1.32, 0.48))
    t5_head = _slice_center(vs, 1.64, half_y=0.12, fallback=(0.39, 1.64, 0.48))
    tail_tip_sub = [v for v in vs if v.y > 1.86]
    t5_tail = _mean_pt(tail_tip_sub, (0.62, 1.94, 0.44))

    # Ground contacts & folded wing / hindleg landmarks (per side)
    bones = {
        'pivot': (Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, hip_pt.z))),
        'hips': (hip_pt, mid_pt),
        'chest': (chest_pt + Vector((0.0, 0.25, -0.02)), chest_pt),
        'neck1': (chest_pt, n1_tail),
        'neck2': (n1_tail, n2_tail),
        'neck3': (n2_tail, n3_tail),
        'head': (head_head, head_tail),
        'jaw': (jaw_head, jaw_tail),
        'tail1': (t1_head, t2_head),
        'tail2': (t2_head, t3_head),
        'tail3': (t3_head, t4_head),
        'tail4': (t4_head, t5_head),
        'tail5': (t5_head, t5_tail),
    }

    for side, sgn in (('l', 1.0), ('r', -1.0)):
        on_side = (lambda v, s=sgn: v.x > 0.0) if sgn > 0 else (lambda v, s=sgn: v.x < 0.0)
        far_side = (lambda v, s=sgn: v.x > 0.30) if sgn > 0 else (lambda v, s=sgn: v.x < -0.26)

        # Grounded wing wrist (front contact, z < 0.14, y < -0.25)
        wr_sub = [v for v in vs if on_side(v) and v.z < 0.14 and v.y < -0.25]
        wrist_pt = _mean_pt(wr_sub, (0.38 * sgn, -0.78, 0.06))
        wrist_joint = Vector((wrist_pt.x, wrist_pt.y, max(0.08, wrist_pt.z + 0.03)))

        # Wing crest peak (high outer wing ridge z > 0.95, y in [-1.05, 0.35], outer X)
        crest_sub = [v for v in vs if far_side(v) and v.z > 0.95 and -1.05 <= v.y <= 0.35]
        if crest_sub:
            top_v = max(crest_sub, key=lambda v: v.z)
            # Slightly inboard/below absolute razor edge so weight seed captures main wing spar
            crest_pt = Vector((top_v.x * 0.92, top_v.y, top_v.z - 0.06))
        else:
            crest_pt = Vector((0.38 * sgn, -0.05, 1.25))

        # Wing shoulder on chest side
        shoulder_pt = Vector((chest_pt.x + 0.16 * sgn, chest_pt.y + 0.05, chest_pt.z - 0.02))
        bones[f'warm_{side}'] = (shoulder_pt, wrist_joint)
        bones[f'wfore_{side}'] = (wrist_joint, crest_pt)

        # Wing fingers fan from crest peak back/down along wing membrane
        outer_sub = [v for v in vs if far_side(v) and -1.10 <= v.y <= 0.45 and 0.25 <= v.z <= 1.20]
        aft_wing = max(outer_sub, key=lambda v: v.y) if outer_sub else Vector((0.36 * sgn, 0.30, 1.00))
        out_wing = max(outer_sub, key=lambda v: abs(v.x)) if outer_sub else Vector((0.65 * sgn, -0.28, 0.65))
        low_wing = _slice_center(vs, 0.05, half_y=0.25,
                                 x_lim=(0.32, 0.75) if sgn > 0 else (-0.75, -0.28),
                                 z_lim=(0.25, 0.65),
                                 fallback=(0.45 * sgn, 0.05, 0.42))
        fwd_wing = min(outer_sub, key=lambda v: v.y) if outer_sub else Vector((0.30 * sgn, -0.95, 0.75))

        fing_targets = [
            Vector((0.7 * crest_pt.x + 0.3 * fwd_wing.x, 0.5 * crest_pt.y + 0.5 * fwd_wing.y, max(0.55, crest_pt.z - 0.18))),
            Vector((out_wing.x * 0.88, out_wing.y, out_wing.z + 0.12)),
            Vector((aft_wing.x * 0.90, aft_wing.y, max(0.65, aft_wing.z * 0.85))),
            Vector((low_wing.x * 0.90, max(0.05, low_wing.y), low_wing.z)),
        ]
        for fi, ft in enumerate(fing_targets):
            if (ft - crest_pt).length < 0.08:
                ft = crest_pt + Vector((0.05 * sgn, 0.15, -0.20 - 0.08 * fi))
            bones[f'wfing{fi}_{side}'] = (crest_pt, ft)

        # Hind foot contact (z < 0.14, y >= -0.25)
        ft_sub = [v for v in vs if on_side(v) and v.z < 0.14 and v.y >= -0.25]
        foot_pt = _mean_pt(ft_sub, (0.24 * sgn, 0.0, 0.05))
        foot_fwd = min(ft_sub, key=lambda v: v.y) if ft_sub else foot_pt + Vector((0.0, -0.15, 0.0))

        # Hind leg mid (knee/hock) inside leg Y band [-0.30, 0.30], X near foot-to-hip corridor
        hip_side = Vector((hip_pt.x + 0.15 * sgn, hip_pt.y - 0.05, hip_pt.z - 0.08))
        knee_pt = Vector((
            0.45 * hip_side.x + 0.55 * foot_pt.x + 0.06 * sgn,
            min(hip_side.y, foot_pt.y) - 0.14,
            0.56,
        ))
        ankle_pt = Vector((
            foot_pt.x * 0.95,
            max(hip_side.y, foot_pt.y) + 0.10,
            0.25,
        ))
        foot_head = Vector((foot_pt.x, foot_pt.y + 0.04, 0.06))
        foot_tail = Vector((foot_fwd.x * 0.6 + foot_pt.x * 0.4, min(foot_head.y - 0.12, foot_fwd.y + 0.02), 0.03))
        bones[f'thigh_{side}'] = (hip_side, knee_pt)
        bones[f'shin_{side}'] = (knee_pt, ankle_pt)
        bones[f'foot_{side}'] = (foot_head, foot_tail)

    return bones


def _point_seg_dist(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-10:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length


def _build_welded_graph(mesh_obj, threshold=1e-4):
    """Build adjacency graph merging split-UV coincident vertices into topological mesh edges."""
    mw = mesh_obj.matrix_world
    verts = mesh_obj.data.vertices
    n = len(verts)
    world_pos = [mw @ v.co for v in verts]

    scale = 1.0 / threshold
    bucket_map = {}
    vid_to_weld = [0] * n
    weld_members = []
    weld_pos = []

    for i, co in enumerate(world_pos):
        key = (int(round(co.x * scale)), int(round(co.y * scale)), int(round(co.z * scale)))
        wid = bucket_map.get(key)
        if wid is None:
            wid = len(weld_members)
            bucket_map[key] = wid
            weld_members.append([i])
            weld_pos.append(co.copy())
        else:
            weld_members[wid].append(i)
        vid_to_weld[i] = wid

    nw = len(weld_members)
    for wid in range(nw):
        m = weld_members[wid]
        if len(m) > 1:
            weld_pos[wid] = sum((world_pos[i] for i in m), Vector((0.0, 0.0, 0.0))) / len(m)

    adj = [set() for _ in range(nw)]
    for e in mesh_obj.data.edges:
        a = vid_to_weld[e.vertices[0]]
        b = vid_to_weld[e.vertices[1]]
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    adj_dist = []
    for a in range(nw):
        pa = weld_pos[a]
        adj_dist.append([(b, (weld_pos[b] - pa).length) for b in adj[a]])

    # Connected components
    comp = [-1] * nw
    cid = 0
    for start in range(nw):
        if comp[start] >= 0:
            continue
        q = deque([start])
        comp[start] = cid
        while q:
            u = q.popleft()
            for v, _ in adj_dist[u]:
                if comp[v] < 0:
                    comp[v] = cid
                    q.append(v)
        cid += 1

    return world_pos, vid_to_weld, weld_members, weld_pos, adj_dist, comp, cid


def _corridor_ok(bname, p):
    """Prevent non-anatomical cross-gap seeding (e.g. wing seed grabbing torso/head or thigh)."""
    if bname.endswith('_l'):
        if bname.startswith(('warm', 'wfore', 'wfing')):
            return p.x > 0.12 and p.y > -1.25
        return p.x > 0.02 and p.y > -0.35 and p.z < 0.90
    if bname.endswith('_r'):
        if bname.startswith(('warm', 'wfore', 'wfing')):
            return p.x < -0.10 and p.y > -1.30
        return p.x < -0.02 and p.y > -0.45 and p.z < 0.90
    if bname.startswith(('neck', 'head', 'jaw')):
        return abs(p.x - 0.10) < 0.36 and p.y < -0.45
    if bname.startswith('tail'):
        return p.y > 0.20
    # hips, chest
    return -0.26 < p.x < 0.30 and -0.80 < p.y < 0.45


def assign_geodesic_weights(mesh_obj, arm_obj):
    """Assign smooth multi-bone skin weights via welded-edge Dijkstra + Laplacian smoothing."""
    mesh_obj.vertex_groups.clear()
    deform_bones = [b for b in arm_obj.data.bones if b.name != 'pivot']
    for b in deform_bones:
        mesh_obj.vertex_groups.new(name=b.name)

    world_pos, vid_to_weld, weld_members, weld_pos, adj_dist, comp, num_comp = _build_welded_graph(mesh_obj)
    nw = len(weld_pos)
    print(f'Geodesic weight solver: verts={len(world_pos)} welded={nw} comps={num_comp}')

    bone_segs = {
        b.name: (arm_obj.matrix_world @ b.head_local, arm_obj.matrix_world @ b.tail_local)
        for b in deform_bones
    }

    # Find largest component for fallback seeding of tiny floating islands
    comp_counts = defaultdict(int)
    for c in comp:
        comp_counts[c] += 1
    main_comp = max(comp_counts, key=comp_counts.get)

    dists_by_bone = {}
    INF = 1e9
    for b in deform_bones:
        a, tb = bone_segs[b.name]
        # Candidate seeds inside bone's anatomical corridor
        cands = []
        for wid in range(nw):
            p = weld_pos[wid]
            d = _point_seg_dist(p, a, tb)
            if _corridor_ok(b.name, p):
                cands.append((d, wid))
        if not cands:
            cands = [(_point_seg_dist(weld_pos[wid], a, tb), wid) for wid in range(nw)]
        cands.sort()
        min_d = cands[0][0]
        seed_cutoff = max(min_d + 0.08, 0.14)
        seeds = [(d, wid) for d, wid in cands if d <= seed_cutoff][:120]
        if not seeds:
            seeds = cands[:16]

        dist = [INF] * nw
        pq = []
        for sd, swid in seeds:
            if sd < dist[swid]:
                dist[swid] = sd
                heapq.heappush(pq, (sd, swid))
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            for v, elen in adj_dist[u]:
                nd = d + elen
                if nd < dist[v]:
                    dist[v] = nd
                    heapq.heappush(pq, (nd, v))
        dists_by_bone[b.name] = dist

    # Convert distances into sharp-then-smooth softmax/inverse-power weights on welded nodes
    w_maps = [{} for _ in range(nw)]
    bnames = [b.name for b in deform_bones]
    sharpness = 26.0
    for wid in range(nw):
        # Collect reached bones; if island component has no geodesic reach, fall back to EUCLIDEAN dist
        reached = []
        for bn in bnames:
            gd = dists_by_bone[bn][wid]
            if gd < INF * 0.5:
                reached.append((gd, bn))
        if not reached:
            p = weld_pos[wid]
            reached = [(_point_seg_dist(p, *bone_segs[bn]), bn) for bn in bnames]
        reached.sort()
        top = reached[:4]
        d0 = top[0][0]
        raw = [(bn, math.exp(-sharpness * (d - d0))) for d, bn in top]
        tot = sum(w for _, w in raw) or 1.0
        w_maps[wid] = {bn: w / tot for bn, w in raw}

    # 6 passes of graph Laplacian smoothing across welded neighbors
    for _ in range(6):
        next_maps = []
        for wid in range(nw):
            nbrs = adj_dist[wid]
            if not nbrs:
                next_maps.append(w_maps[wid])
                continue
            acc = defaultdict(float)
            for bn, w in w_maps[wid].items():
                acc[bn] += 0.55 * w
            inv_n = 0.45 / len(nbrs)
            for nb, _ in nbrs:
                for bn, w in w_maps[nb].items():
                    acc[bn] += inv_n * w
            top4 = sorted(acc.items(), key=lambda kv: -kv[1])[:4]
            s = sum(w for _, w in top4) or 1.0
            next_maps.append({bn: w / s for bn, w in top4})
        w_maps = next_maps

    # Write weights to Blender vertex groups
    vg_by_name = {vg.name: vg for vg in mesh_obj.vertex_groups}
    unweighted = 0
    for vid in range(len(world_pos)):
        wid = vid_to_weld[vid]
        wm = w_maps[wid]
        if not wm:
            unweighted += 1
            continue
        for bn, w in wm.items():
            if w > 1e-4:
                vg_by_name[bn].add([vid], w, 'REPLACE')
    return unweighted


def bind_with_auto_or_geodesic(mesh_obj, arm_obj):
    """Try Blender automatic bone heat first; fall back cleanly to geodesic if any vertex is missed."""
    bpy.ops.object.select_all(action='DESELECT')
    mesh_obj.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')

    unweighted = sum(1 for v in mesh_obj.data.vertices if not v.groups)
    print(f'ARMATURE_AUTO unweighted={unweighted}/{len(mesh_obj.data.vertices)}')
    if unweighted > 0:
        # Remove ARMATURE_AUTO groups/modifier and use clean geodesic weighting
        mesh_obj.vertex_groups.clear()
        unw = assign_geodesic_weights(mesh_obj, arm_obj)
        print(f'Geodesic fallback unweighted={unw}/{len(mesh_obj.data.vertices)}')


def _get_bone_rest_rot3(arm_obj, bname):
    return (arm_obj.matrix_world @ arm_obj.data.bones[bname].matrix_local).to_3x3()


def _sample_donor_action(donor_arm, action, frame):
    """Return per-bone world rotation (3x3) and head position at frame."""
    donor_arm.animation_data.action = action
    bpy.context.scene.frame_set(frame)
    bpy.context.view_layer.update()
    rot3 = {}
    head_pos = {}
    for bname in [bp[0] for bp in WYV_BONE_PARENTS]:
        pb = donor_arm.pose.bones[bname]
        wm = donor_arm.matrix_world @ pb.matrix
        rot3[bname] = wm.to_3x3()
        head_pos[bname] = wm.to_translation().copy()
    return rot3, head_pos


def retarget_clips(donor_arm, target_arm, height_ratio):
    """Retarget all donor actions via parent-relative armature-space delta conjugation."""
    if not donor_arm.animation_data or not target_arm.animation_data:
        pass
    if target_arm.animation_data is None:
        target_arm.animation_data_create()

    donor_rest_r = {b: _get_bone_rest_rot3(donor_arm, b) for b, _ in WYV_BONE_PARENTS}
    donor_rest_h = {
        b: (donor_arm.matrix_world @ donor_arm.data.bones[b].head_local).copy()
        for b, _ in WYV_BONE_PARENTS
    }
    target_rest_r = {b: _get_bone_rest_rot3(target_arm, b) for b, _ in WYV_BONE_PARENTS}

    for pb in target_arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))

    donor_actions = [a for a in list(bpy.data.actions) if not a.name.startswith('target_')]
    created_actions = []

    for src_act in donor_actions:
        clip_name = src_act.name
        f0 = int(round(src_act.frame_range[0]))
        f1 = int(round(src_act.frame_range[1]))
        frames = sorted(set(list(range(f0, f1 + 1))))

        dst_act = bpy.data.actions.new(name=f'target_{clip_name}')
        target_arm.animation_data.action = dst_act

        for f in frames:
            d_r, d_h = _sample_donor_action(donor_arm, src_act, f)
            bpy.context.scene.frame_set(f)
            warm_eu_y = {}

            for bname, pname in WYV_BONE_PARENTS:
                pb = target_arm.pose.bones[bname]
                # Armature-space rotation delta of donor bone vs rest
                d_w = d_r[bname] @ donor_rest_r[bname].inverted()
                if pname is None:
                    local_w = d_w
                else:
                    p_w = d_r[pname] @ donor_rest_r[pname].inverted()
                    local_w = p_w.inverted() @ d_w

                if bname.startswith('warm_'):
                    eu = local_w.to_euler('XYZ')
                    warm_eu_y[bname] = eu.y
                    if clip_name in ('attack', 'cast'):
                        eu.x *= 0.5
                        eu.y *= 0.35
                        eu.z *= 0.5
                    elif clip_name == 'block':
                        eu.x *= 0.5
                        eu.y *= 0.30
                        eu.z *= 0.55
                    elif clip_name == 'death':
                        eu.x *= 0.5
                        eu.y *= -0.35
                        eu.z *= 0.5
                    else:
                        eu.x *= 0.30
                        eu.y *= 0.30
                        eu.z *= 0.30
                    local_w = eu.to_matrix()
                elif bname.startswith('wfore_'):
                    eu = local_w.to_euler('XYZ')
                    if clip_name in ('attack', 'cast'):
                        eu.x *= 0.4
                        eu.y = -(0.60 * warm_eu_y.get(pname, 0.0) + 0.80 * eu.y)
                        eu.z *= 0.4
                    else:
                        eu.x *= 0.35
                        eu.y *= -0.35
                        eu.z *= 0.35
                    local_w = eu.to_matrix()

                # Conjugate into target rest bone local space
                r_basis = target_rest_r[bname].inverted() @ local_w @ target_rest_r[bname]
                q = r_basis.to_quaternion()

                if bname in ('neck1', 'neck2', 'neck3') and clip_name in ('attack', 'cast'):
                    q = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q, 0.45)

                if bname.startswith('wfing'):
                    q = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q, 0.35)
                elif bname.startswith('thigh_') and clip_name == 'death':
                    q = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q, 0.75)

                pb.rotation_quaternion = q
                pb.keyframe_insert(data_path='rotation_quaternion', frame=f)

                if pname is None:
                    # Pivot translation scaled by rest height ratio; keep fallen wyvern on top of Z=0
                    disp = (d_h[bname] - donor_rest_h[bname]) * height_ratio
                    if clip_name == 'death':
                        disp.z = max(0.0, disp.z)
                    elif disp.z < -0.18:
                        disp.z = -0.18
                    pb.location = target_rest_r[bname].inverted() @ disp
                    pb.keyframe_insert(data_path='location', frame=f)

        created_actions.append((dst_act, clip_name))

    return donor_actions, created_actions


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    if len(argv) != 3:
        raise SystemExit('Expected: <donor_wyv.glb> <baked_wyvern.glb> <out_rig.glb>')
    donor_path, bake_path, out_path = argv

    bpy.ops.wm.read_factory_settings(use_empty=True)

    # 1. Load baked wyvern mesh
    bpy.ops.import_scene.gltf(filepath=bake_path)
    bake_meshes = [o for o in bpy.data.objects if o.type == 'MESH']
    assert len(bake_meshes) == 1, f'Expected 1 baked mesh, got {len(bake_meshes)}'
    mesh_obj = bake_meshes[0]
    mesh_obj.name = 'body'
    mesh_obj.data.name = 'body'

    # Apply object transform so mesh vertices lie directly in world/armature Z-up space
    bpy.context.view_layer.objects.active = mesh_obj
    mesh_obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    vs = [v.co.copy() for v in mesh_obj.data.vertices]
    wyv_z_min = min(v.z for v in vs)
    wyv_z_max = max(v.z for v in vs)
    wyv_height = wyv_z_max - wyv_z_min
    print(f'Baked wyvern: verts={len(vs)} z=[{wyv_z_min:.3f}, {wyv_z_max:.3f}] height={wyv_height:.3f}')

    bone_pts = compute_wyvern_bones(vs)
    for bn, (h, t) in bone_pts.items():
        print(f'  BONE {bn:10s}: {[round(c,3) for c in h]} -> {[round(c,3) for c in t]}')

    # 2. Build 31-bone Rig armature
    arm_data = bpy.data.armatures.new('Rig')
    arm_obj = bpy.data.objects.new('Rig', arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')

    eb_map = {}
    for bname, pname in WYV_BONE_PARENTS:
        eb = arm_data.edit_bones.new(bname)
        h, t = bone_pts[bname]
        eb.head = h
        eb.tail = t if (t - h).length > 1e-4 else h + Vector((0.0, -0.05, 0.05))
        eb.use_connect = False
        if pname:
            eb.parent = eb_map[pname]
        eb_map[bname] = eb

    bpy.ops.object.mode_set(mode='OBJECT')

    # 3. Skin mesh onto 31 bones (excluding pivot)
    bind_with_auto_or_geodesic(mesh_obj, arm_obj)

    # 4. Import donor wyv.glb under temporary collection & retarget all 7 clips
    before_objs = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=donor_path)
    new_objs = [o for o in bpy.data.objects if o not in before_objs]
    donor_arms = [o for o in new_objs if o.type == 'ARMATURE']
    assert len(donor_arms) == 1, f'Expected 1 donor armature, got {len(donor_arms)}'
    donor_arm = donor_arms[0]
    donor_height = float(donor_arm.get('height', 2.0207))
    if 'pivot' in donor_arm.data.bones:
        pass
    # Donor visible mesh height / rig height ~2.02
    height_ratio = wyv_height / max(0.5, donor_height)
    print(f'Donor wyv height={donor_height:.3f}, target height={wyv_height:.3f}, ratio={height_ratio:.3f}')

    donor_actions, created_actions = retarget_clips(donor_arm, arm_obj, height_ratio)

    # Remove donor objects, Icosphere custom shapes, glTF_not_exported collection, and donor actions cleanly
    for o in list(bpy.data.objects):
        in_unexported = any(c.name == 'glTF_not_exported' for c in o.users_collection)
        if o in new_objs or o.name.startswith('Icosphere') or in_unexported:
            bpy.data.objects.remove(o, do_unlink=True)
    for col in list(bpy.data.collections):
        if col.name == 'glTF_not_exported':
            bpy.data.collections.remove(col)
    for da in donor_actions:
        if da.users == 0:
            bpy.data.actions.remove(da)
        else:
            da.name = f'_unused_{da.name}'
            bpy.data.actions.remove(da, do_unlink=True)

    # Push NLA tracks so glTF exporter writes all 7 named animations
    arm_obj.animation_data.action = None
    for act, clip_name in created_actions:
        act.name = clip_name
        trk = arm_obj.animation_data.nla_tracks.new()
        trk.name = clip_name
        strip = trk.strips.new(clip_name, int(round(act.frame_range[0])), act)
        strip.name = clip_name

    bpy.ops.outliner.orphans_purge(do_recursive=True)
    remaining = sorted((o.name, o.type) for o in bpy.data.objects)
    print(f'Remaining objects before export: {remaining}')

    # 5. Export rigged GLB
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format='GLB',
        export_animations=True,
        export_animation_mode='NLA_TRACKS',
        export_nla_strips_merged_animation_name='',
        export_draco_mesh_compression_enable=True,
        export_image_format='WEBP',
        export_image_quality=78,
    )
    print(f'Exported {out_path} ({os.path.getsize(out_path)} bytes), clips={[c for _, c in created_actions]}')


if __name__ == '__main__':
    main()
