# Add garment-category cloth bone chains (`cloth_*`, <= 30 extra bones) and Verlet/PBD cloth simulation
# driven explicitly by tools/bake/garments.json, keeping all 65 standard bones' rest transforms & clip tracks unchanged.
# Usage:
#   "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/bake/add_cloth.py -- IN_rigged.glb OUT_cloth.glb
import json
import math
import os
import sys
from collections import deque
import bmesh
import bpy
import numpy as np
from mathutils import Quaternion, Vector


LOOP_CLIPS = {'idle', 'idle_relaxed', 'walk', 'run', 'sprint', 'block'}
GAIT_CLIPS = {'walk', 'run', 'sprint'}

GARMENTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'garments.json')
with open(GARMENTS_PATH, 'r', encoding='utf-8') as _gf:
    GARMENTS = json.load(_gf)


def _ramp(x, w):
    return min(1.0, max(0.0, x / max(w, 1e-6)))


def _seg_closest(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-12:
        return a.copy(), 0.0
    k = min(1.0, max(0.0, (p - a).dot(ab) / l2))
    return a + ab * k, k


def _clip_base(name):
    low = name.lower()
    for base in ('idle_relaxed', 'idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death'):
        if low.startswith(base):
            return base
    return low.split('_')[0]


def _common_setup(body, arm, Vw):
    M = arm.matrix_world
    TB = arm.data.bones
    vg = body.vertex_groups
    gid = {g.name: g.index for g in vg}
    arm_g = {
        gid[n] for n in gid
        if n.startswith(('clavicle_', 'upperarm_', 'lowerarm_', 'hand_', 'thumb_', 'index_', 'middle_', 'ring_', 'pinky_'))
    }
    lower_set = {
        gid[n] for n in ('pelvis', 'root', 'thigh_l', 'thigh_r', 'calf_l', 'calf_r', 'foot_l', 'foot_r', 'ball_l', 'ball_r')
        if n in gid
    }
    foot_set = {gid[n] for n in ('foot_l', 'foot_r', 'ball_l', 'ball_r') if n in gid}
    non_arm = [
        i for i, v in enumerate(body.data.vertices)
        if sum(e.weight for e in v.groups if e.group in arm_g) < 0.15
    ]
    non_arm_set = set(non_arm)
    leg_segs = [
        (M @ TB['thigh_l'].head_local, M @ TB['thigh_l'].tail_local),
        (M @ TB['thigh_r'].head_local, M @ TB['thigh_r'].tail_local),
        (M @ TB['calf_l'].head_local,  M @ TB['calf_l'].tail_local),
        (M @ TB['calf_r'].head_local,  M @ TB['calf_r'].tail_local),
    ]
    sx_l = 1.0 if (M @ TB['thigh_l'].head_local).x >= 0.0 else -1.0

    adj_sets = [set() for _ in range(len(Vw))]
    for poly in body.data.polygons:
        vs = list(poly.vertices)
        for a_v, b_v in zip(vs, vs[1:] + vs[:1]):
            adj_sets[a_v].add(b_v)
            adj_sets[b_v].add(a_v)
    pos_buckets = {}
    for i, co_w in enumerate(Vw):
        pk = (int(round(float(co_w[0]) * 10000)), int(round(float(co_w[1]) * 10000)), int(round(float(co_w[2]) * 10000)))
        pos_buckets.setdefault(pk, []).append(i)
    for vis in pos_buckets.values():
        if len(vis) >= 2:
            merged = set(vis)
            for vi in vis:
                merged.update(adj_sets[vi])
            for vi in vis:
                adj_sets[vi] = set(merged)
                adj_sets[vi].discard(vi)
    adj = [list(s) for s in adj_sets]

    return {
        'arm_g': arm_g,
        'lower_set': lower_set,
        'foot_set': foot_set,
        'non_arm': non_arm,
        'non_arm_set': non_arm_set,
        'leg_segs': leg_segs,
        'sx_l': sx_l,
        'adj': adj,
    }


def _center_fn(arm, Vw, Hm, non_arm, z_lo, z_hi):
    M = arm.matrix_world
    pel_y = (M @ arm.data.bones['pelvis'].head_local).y

    def center_at_z(zq):
        pts = Vw[[i for i in non_arm if abs(Vw[i, 2] - zq) < 0.035 * Hm]]
        if len(pts) >= 12:
            cx = 0.5 * (float(np.percentile(pts[:, 0], 5)) + float(np.percentile(pts[:, 0], 95)))
            cy = 0.5 * (float(np.percentile(pts[:, 1], 5)) + float(np.percentile(pts[:, 1], 95)))
            return Vector((cx, cy))
        return Vector((0.0, pel_y))

    z_grid = np.linspace(z_lo - 0.02 * Hm, z_hi + 0.02 * Hm, 16)
    c_grid = [center_at_z(float(zg)) for zg in z_grid]

    def fast_center(zq):
        idx = min(len(z_grid) - 1, max(0, int(round((zq - z_grid[0]) / max(z_grid[-1] - z_grid[0], 1e-5) * (len(z_grid) - 1)))))
        return c_grid[idx]

    return center_at_z, fast_center


def _assign_vertex_weights(body, eff_map, ws_map, lower_set, chain_w_fn):
    vg = body.vertex_groups
    reweighted = 0
    for i, eff in eff_map.items():
        if eff <= 0.01 or i not in ws_map:
            continue
        ws = dict(ws_map[i])
        alloc = chain_w_fn(i, ws)
        if not alloc:
            continue
        c_tot = 0.0
        for g in list(ws):
            if g in lower_set:
                take = ws[g] * eff
                c_tot += take
                ws[g] -= take
        if c_tot <= 1e-4:
            continue
        s_al = sum(alloc.values())
        if s_al <= 1e-5:
            continue
        for gi, wf in alloc.items():
            ws[gi] = ws.get(gi, 0.0) + c_tot * (wf / s_al)
        top4 = sorted([(w, g) for g, w in ws.items() if w > 1e-4], reverse=True)[:4]
        sw = sum(w for w, _ in top4)
        for g in [e.group for e in body.data.vertices[i].groups]:
            vg[g].remove([i])
        for w, g in top4:
            vg[g].add([i], w / sw, 'REPLACE')
        reweighted += 1
    return reweighted


def _smooth_eff_map(body, Vw, eff_map, ws_map, cand_set, lower_set, foot_set, adj, n_passes, max_fw):
    if not eff_map:
        return
    for _ in range(n_passes):
        nxt = dict(eff_map)
        for i in cand_set:
            nbs = [eff_map.get(j, 0.0) for j in adj[i] if j in cand_set]
            if nbs:
                sm_e = 0.55 * eff_map.get(i, 0.0) + 0.45 * (sum(nbs) / len(nbs))
                if sm_e > 0.02:
                    nxt[i] = sm_e
        eff_map.clear()
        eff_map.update(nxt)
    for i in list(eff_map):
        if i not in ws_map:
            ws = {e.group: e.weight for e in body.data.vertices[i].groups if e.weight > 1e-5}
            if sum(w for g, w in ws.items() if g in lower_set) >= 0.4 and sum(w for g, w in ws.items() if g in foot_set) <= max_fw:
                ws_map[i] = ws
            else:
                eff_map.pop(i, None)


def _hang_helper(arm, pel_rest_inv, rest_w_vecs, seg_lens):
    def hang_dirs(Mp):
        r_pel_delta = Mp.to_3x3() @ pel_rest_inv.to_3x3()
        fw = r_pel_delta @ Vector((0.0, -1.0, 0.0))
        fw_xy = Vector((fw.x, fw.y, 0.0))
        yaw = math.atan2(fw_xy.x, -fw_xy.y) if fw_xy.length > 1e-6 else 0.0
        cos_y, sin_y = math.cos(yaw), math.sin(yaw)
        up_z = (r_pel_delta @ Vector((0.0, 0.0, 1.0))).z
        w_up = min(1.0, max(0.0, (up_z - 0.35) / 0.45))
        dirs = []
        for k in range(len(rest_w_vecs)):
            row = []
            for j_idx in range(len(rest_w_vecs[k])):
                vr = rest_w_vecs[k][j_idx]
                vyaw = Vector((cos_y * vr.x - sin_y * vr.y, sin_y * vr.x + cos_y * vr.y, vr.z))
                vpel = r_pel_delta @ vr
                vd = (vpel.lerp(vyaw, w_up)).normalized() * seg_lens[k][j_idx]
                row.append(vd)
            dirs.append(row)
        return dirs, w_up, yaw
    return hang_dirs


def _bake_chain_keys(arm, rest_local, rel_local, rest_in_pel, pel_rest_w, chain_names, pel_mats, rec, gather_seg_lens=None, key_loc=False):
    M = arm.matrix_world
    IW = M.inverted()
    n_chain = len(chain_names)
    for fi, fr_rec in enumerate(rec):
        Mp = pel_mats[fi]
        d_pel = Mp.to_3x3() @ pel_rest_w.to_3x3().inverted()
        pp = IW @ Mp
        fr, sim_grid, prev_q = fr_rec
        for k in range(n_chain):
            p_cur = pp
            head_ws = None
            if gather_seg_lens is not None and len(chain_names[k]) == 3:
                sl = gather_seg_lens[k]
                d2 = sim_grid[k][3] - sim_grid[k][2]
                d2 = d2.normalized() if d2.length > 1e-6 else Vector((0.0, 0.0, -1.0))
                h2 = sim_grid[k][3] - d2 * sl[2]
                d1 = sim_grid[k][2] - sim_grid[k][1]
                d1 = d1.normalized() if d1.length > 1e-6 else Vector((0.0, 0.0, -1.0))
                h1 = 0.5 * (sim_grid[k][1] + (h2 - d1 * sl[1]))
                head_ws = [None, h1, h2]
            for j, bn in enumerate(chain_names[k]):
                d_rest = (Mp @ rest_in_pel[k][j + 1] - Mp @ rest_in_pel[k][j]).normalized()
                d_sim = (sim_grid[k][j + 1] - sim_grid[k][j]).normalized()
                q_sw = d_rest.rotation_difference(d_sim)
                rw_t = q_sw.to_matrix() @ d_pel @ (M.to_3x3() @ rest_local[bn].to_3x3())
                ra_t = IW.to_3x3() @ rw_t
                pb = arm.pose.bones[bn]
                if head_ws is not None and head_ws[j] is not None:
                    base_m = p_cur @ rel_local[bn]
                    t_arm = ra_t.to_4x4()
                    t_arm.translation = IW @ head_ws[j]
                    m_loc = base_m.inverted() @ t_arm
                    q = m_loc.to_quaternion()
                    if bn in prev_q and prev_q[bn].dot(q) < 0.0:
                        q.negate()
                    prev_q[bn] = q
                    pb.location = m_loc.to_translation()
                    pb.rotation_quaternion = q
                    pb.keyframe_insert('location', frame=fr, group=bn)
                    pb.keyframe_insert('rotation_quaternion', frame=fr, group=bn)
                    p_cur = t_arm
                else:
                    r_loc = (p_cur.to_3x3() @ rel_local[bn].to_3x3()).inverted() @ ra_t
                    q = r_loc.to_quaternion()
                    if bn in prev_q and prev_q[bn].dot(q) < 0.0:
                        q.negate()
                    prev_q[bn] = q
                    if key_loc and j >= 1:
                        pb.location = (0.0, 0.0, 0.0)
                        pb.keyframe_insert('location', frame=fr, group=bn)
                    pb.rotation_quaternion = q
                    pb.keyframe_insert('rotation_quaternion', frame=fr, group=bn)
                    p_cur = p_cur @ rel_local[bn] @ r_loc.to_4x4()


# ---------------------------------------------------------------------------
# CATEGORY A: Trousers + upper tunic / long_tunic / coat_split
# ---------------------------------------------------------------------------
def _rig_trousers_upper(arm, body, Vw, zmin, Hm, GCFG, ctx):
    upper = GCFG['upper']
    if upper == 'none':
        print('trousers + none: 0 cloth bones added')
        return
    M = arm.matrix_world
    IW = M.inverted()
    TB = arm.data.bones
    non_arm = ctx['non_arm']
    lower_set = ctx['lower_set']
    foot_set = ctx['foot_set']
    adj = ctx['adj']
    sx_l = ctx['sx_l']

    hem_f = float(GCFG['hem'])
    belt_f = float(GCFG.get('belt', 0.53))
    is_split = upper in ('long_tunic', 'coat_split')
    is_short = (upper == 'tunic')

    z_hem = zmin + hem_f * Hm
    z_top = zmin + (belt_f - 0.015) * Hm
    z_hard_lo = z_hem - 0.001 * Hm
    if z_top - z_hard_lo < 0.04 * Hm:
        print(f'trousers + {upper}: hem too close to belt, 0 cloth bones added')
        return

    center_at_z, fast_center = _center_fn(arm, Vw, Hm, non_arm, z_hem, z_top)
    c_mid = center_at_z(0.5 * (z_hem + z_top))
    hip_y = 0.5 * ((M @ TB['thigh_l'].head_local).y + (M @ TB['thigh_r'].head_local).y)

    thigh_seg = {
        'l': (M @ TB['thigh_l'].head_local, M @ TB['thigh_l'].tail_local),
        'r': (M @ TB['thigh_r'].head_local, M @ TB['thigh_r'].tail_local),
    }

    # Measure real trouser leg perpendicular radius around each thigh bone right below z_hem (12 angular bins per side)
    n_bins = 12
    r_tr = {}
    for s in ('l', 'r'):
        ta, tb = thigh_seg[s]
        s_sign = 1.0 if s == 'l' else -1.0
        bins = [[] for _ in range(n_bins)]
        all_d = []
        for i in non_arm:
            if not (z_hem - 0.065 * Hm <= Vw[i, 2] < z_hem - 0.010 * Hm):
                continue
            if (Vw[i, 0] - c_mid.x) * sx_l * s_sign < -0.012 * Hm:
                continue
            pt = Vector(tuple(Vw[i]))
            q, _ = _seg_closest(pt, ta, tb)
            dv = pt - q
            d = dv.length
            phi = math.atan2(dv.x, -dv.y) % (2.0 * math.pi)
            b = int(phi / (2.0 * math.pi / n_bins)) % n_bins
            bins[b].append(d)
            all_d.append(d)
        fb = max(0.068 * Hm, float(np.median(all_d)) if all_d else 0.068 * Hm)
        r_tr[s] = [max(0.060 * Hm, float(np.percentile(bins[b], 95))) if len(bins[b]) >= 4 else fb for b in range(n_bins)]

    # Measure front outer shell radius for coat_split / long_tunic so front inner-thigh crotch vertices are excluded
    r_shell_front = 0.0
    if is_split:
        fr_rs = []
        for i in non_arm:
            if z_hem + 0.01 * Hm <= Vw[i, 2] < z_top - 0.03 * Hm and Vw[i, 1] < c_mid.y:
                ang = abs(math.atan2(Vw[i, 0] - c_mid.x, -(Vw[i, 1] - c_mid.y)))
                if ang > math.radians(28.0):
                    fr_rs.append(math.hypot(Vw[i, 0] - c_mid.x, Vw[i, 1] - c_mid.y))
        r_shell_front = float(np.median(fr_rs)) if fr_rs else 0.14 * Hm

    pad_r = 0.003 * Hm if is_short else 0.006 * Hm
    rad_span = 0.014 * Hm if is_short else 0.018 * Hm

    def thigh_clearance(pt):
        s = 'l' if (pt.x - c_mid.x) * sx_l >= 0.0 else 'r'
        ta, tb = thigh_seg[s]
        q, _ = _seg_closest(pt, ta, tb)
        dv = pt - q
        phi = math.atan2(dv.x, -dv.y) % (2.0 * math.pi)
        b = int(phi / (2.0 * math.pi / n_bins)) % n_bins
        clr_s = dv.length - r_tr[s][b]
        other = 'r' if s == 'l' else 'l'
        to_a, to_b = thigh_seg[other]
        qo, _ = _seg_closest(pt, to_a, to_b)
        dvo = pt - qo
        phio = math.atan2(dvo.x, -dvo.y) % (2.0 * math.pi)
        bo = int(phio / (2.0 * math.pi / n_bins)) % n_bins
        clr_o = dvo.length - r_tr[other][bo]
        return min(clr_s, clr_o)

    eff_map = {}
    ws_map = {}
    cand_set = set()
    for i in non_arm:
        co = Vector(tuple(Vw[i]))
        if not (z_hard_lo < co.z < z_top):
            continue
        clr = thigh_clearance(co)
        if clr <= pad_r:
            continue
        ws = {e.group: e.weight for e in body.data.vertices[i].groups if e.weight > 1e-5}
        if sum(w for g, w in ws.items() if g in lower_set) < 0.4:
            continue
        if sum(w for g, w in ws.items() if g in foot_set) > 0.05:
            continue
        cand_set.add(i)
        hem_fade = _ramp(co.z - z_hard_lo, 0.008 * Hm)
        rad_fade = _ramp(clr - pad_r, rad_span)
        belt_fade = _ramp(z_top - co.z, 0.038 * Hm)
        if is_short:
            seat_taper = 1.0 - 0.65 * _ramp(co.y - (hip_y + 0.01 * Hm), 0.04 * Hm) * _ramp(co.z - (z_top - 0.055 * Hm), 0.035 * Hm)
            max_eff = 0.55
        else:
            seat_taper = 1.0
            max_eff = 0.85
        eff = min(max_eff, hem_fade * rad_fade * belt_fade * seat_taper)
        if eff > 0.01:
            eff_map[i] = eff
            ws_map[i] = ws

    # Include boundary-outer ring inside candidate band (strictly above z_hard_lo & clear of trousers) for smooth shelf transition
    for i in non_arm:
        if i in cand_set:
            continue
        co = Vector(tuple(Vw[i]))
        if z_hard_lo < co.z < z_top and thigh_clearance(co) > pad_r - 0.002 * Hm:
            cand_set.add(i)

    _smooth_eff_map(body, Vw, eff_map, ws_map, cand_set, lower_set, foot_set, adj, n_passes=4, max_fw=0.05)

    if len(eff_map) < 20:
        print(f'trousers + {upper}: few hanging verts ({len(eff_map)}), 0 cloth bones added')
        return

    # Build 6 hip panels (fl, sl, bl on left thigh; br, sr, fr on right thigh)
    panel_specs = [
        ('fl', sx_l * math.radians(35.0),  'l'),
        ('sl', sx_l * math.radians(90.0),  'l'),
        ('bl', sx_l * math.radians(148.0), 'l'),
        ('br', sx_l * math.radians(212.0), 'r'),
        ('sr', sx_l * math.radians(270.0), 'r'),
        ('fr', sx_l * math.radians(325.0), 'r'),
    ]
    n_chain = len(panel_specs)
    n_seg = 1 if is_short else 2
    thetas = [p[1] % (2.0 * math.pi) for p in panel_specs]
    u_dirs = [Vector((math.sin(th), -math.cos(th), 0.0)) for th in thetas]

    z_bot_def = z_hard_lo + 0.005 * Hm
    pts_chain = []
    chain_names = []
    for k, (tag, th, _) in enumerate(panel_specs):
        uk = u_dirs[k]
        zs_k = [
            Vw[i, 2] for i in eff_map
            if abs(((math.atan2(Vw[i, 0] - c_mid.x, -(Vw[i, 1] - c_mid.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < math.radians(35.0)
        ]
        zb = max(z_bot_def, min(z_top - 0.04 * Hm, float(np.percentile(zs_k, 5)) if len(zs_k) >= 4 else z_bot_def))
        row = []
        prev_r = 0.11 * Hm
        for j in range(n_seg + 1):
            zj = z_top + (zb - z_top) * (j / n_seg)
            cz = fast_center(zj)
            rs = [
                math.hypot(Vw[i, 0] - cz.x, Vw[i, 1] - cz.y) for i in eff_map
                if abs(Vw[i, 2] - zj) < 0.035 * Hm
                and abs(((math.atan2(Vw[i, 0] - cz.x, -(Vw[i, 1] - cz.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < math.radians(40.0)
            ]
            rj = max(float(np.percentile(rs, 90)) * 1.01 if len(rs) >= 4 else prev_r, 0.08 * Hm)
            prev_r = rj
            row.append(Vector((cz.x + uk.x * rj, cz.y + uk.y * rj, zj)))
        pts_chain.append(row)

    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    for k, (tag, _, _) in enumerate(panel_specs):
        uk = u_dirs[k]
        row_names = []
        for j in range(n_seg):
            bn = f'cloth_panel_{tag}_{j}'
            b = eb.new(bn)
            b.head = IW @ pts_chain[k][j]
            b.tail = IW @ pts_chain[k][j + 1]
            b.parent = eb['pelvis'] if j == 0 else eb[f'cloth_panel_{tag}_{j - 1}']
            b.use_connect = (j > 0)
            b.use_deform = True
            b.align_roll(IW.to_3x3() @ uk)
            row_names.append(bn)
        chain_names.append(row_names)
    bpy.ops.object.mode_set(mode='OBJECT')

    vg = body.vertex_groups
    for row in chain_names:
        for bn in row:
            if vg.get(bn) is None:
                vg.new(name=bn)
    gid = {g.name: g.index for g in vg}

    def ang_dist(a, b):
        return abs(((a - b + math.pi) % (2.0 * math.pi)) - math.pi)

    def chain_w_fn(i, ws):
        co = Vector(tuple(Vw[i]))
        cz = fast_center(co.z)
        dx = co.x - cz.x
        dy = co.y - cz.y
        ang = math.atan2(dx, -dy) % (2.0 * math.pi)
        # Never share weight across front center split for coat_split / long_tunic
        if is_split and co.y < hip_y:
            cand_k = (0, 1) if dx * sx_l >= 0.0 else (4, 5)
        elif is_split:
            cand_k = (1, 2, 3, 4)
        else:
            cand_k = (0, 1, 2, 3, 4, 5)
        # Choose two closest candidate panels angularly
        ranked = sorted(cand_k, key=lambda kk: ang_dist(ang, thetas[kk]))
        k0 = ranked[0]
        k1 = ranked[1]
        d0 = ang_dist(ang, thetas[k0])
        d1 = ang_dist(ang, thetas[k1])
        span = max(d0 + d1, 1e-4)
        ak = d0 / span
        wk1 = ak * ak * (3.0 - 2.0 * ak)
        wk0 = 1.0 - wk1
        s_h = _ramp(z_top - co.z, z_top - z_bot_def)
        if n_seg == 1:
            return {gid[chain_names[k0][0]]: wk0, gid[chain_names[k1][0]]: wk1}
        seg_f = min(n_seg - 1.0001, max(0.0, s_h * n_seg - 0.25))
        j0 = int(math.floor(seg_f))
        j1 = min(n_seg - 1, j0 + 1)
        wj1 = seg_f - j0
        wj0 = 1.0 - wj1
        out = {}
        for kk, wk in ((k0, wk0), (k1, wk1)):
            if wk < 1e-4:
                continue
            if j0 == j1 or wj1 < 1e-4:
                out[gid[chain_names[kk][j0]]] = out.get(gid[chain_names[kk][j0]], 0.0) + wk
            else:
                out[gid[chain_names[kk][j0]]] = out.get(gid[chain_names[kk][j0]], 0.0) + wk * wj0
                out[gid[chain_names[kk][j1]]] = out.get(gid[chain_names[kk][j1]], 0.0) + wk * wj1
        return out

    rew = _assign_vertex_weights(body, eff_map, ws_map, lower_set, chain_w_fn)
    print(f'garment trousers+{upper}: {sum(len(r) for r in chain_names)} panel bones, reweighted={rew} (z_hem={hem_f:.2f}H..z_top={belt_f - 0.015:.2f}H)')

    # --- Simulate panels with directional thigh-carry + gravity trail ---
    rest_local = {n: TB[n].matrix_local.copy() for row in chain_names for n in row}
    rel_local = {n: TB[n].parent.matrix_local.inverted() @ TB[n].matrix_local for row in chain_names for n in row}
    pel_rest_w = M @ TB['pelvis'].matrix_local
    pel_rest_inv = pel_rest_w.inverted()
    th_rest_w = {
        'l': (M @ TB['thigh_l'].matrix_local).to_3x3(),
        'r': (M @ TB['thigh_r'].matrix_local).to_3x3(),
    }
    th_rest_inv = {s: r.inverted() for s, r in th_rest_w.items()}
    rest_in_pel = [[pel_rest_inv @ pts_chain[k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
    rest_w_vecs = [[pts_chain[k][j] - pts_chain[k][j - 1] for j in range(1, n_seg + 1)] for k in range(n_chain)]
    seg_lens = [[v.length for v in row] for row in rest_w_vecs]
    weft_pairs = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)] if is_split else [(k, (k + 1) % n_chain) for k in range(n_chain)]
    weft_d0 = {(a, b): [(pts_chain[b][j] - pts_chain[a][j]).length for j in range(n_seg + 1)] for a, b in weft_pairs}
    hang_dirs = _hang_helper(arm, pel_rest_inv, rest_w_vecs, seg_lens)

    th_ra = max(r_tr['l'][0], r_tr['r'][0], 0.068 * Hm)
    th_rb = th_ra * 0.85

    arm.data.pose_position = 'POSE'
    if arm.animation_data is None:
        arm.animation_data_create()
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    sc = bpy.context.scene

    gait_wind = {'walk': 0.06, 'run': 0.20, 'sprint': 0.35} if is_short else {'walk': 0.15, 'run': 0.45, 'sprint': 0.75}
    stiff_base = 26.0 if is_short else 18.0
    damp = 15.0 if is_short else 13.0
    max_cone = math.radians(22.0 if is_short else 36.0)
    min_neg_z = -0.78 if is_short else -0.60  # enforces downward drape angle (no flat shelf / no upward corner flip)

    for act in sorted(bpy.data.actions, key=lambda a: a.name):
        cname = _clip_base(act.name)
        is_loop = cname in LOOP_CLIPS
        arm.animation_data.action = act
        if hasattr(arm.animation_data, 'action_slot') and act.slots:
            arm.animation_data.action_slot = act.slots[0]
        f0, f1 = (int(round(x)) for x in act.frame_range)
        n_frames = f1 - f0

        pel_mats = []
        th_rots = []
        th_caps = []
        fwd_per_fr = []
        for fr in range(f0, f1 + 1):
            sc.frame_set(fr)
            bpy.context.view_layer.update()
            pel_mats.append((M @ arm.pose.bones['pelvis'].matrix).copy())
            th_rots.append({
                'l': (M.to_3x3() @ arm.pose.bones['thigh_l'].matrix.to_3x3()).copy(),
                'r': (M.to_3x3() @ arm.pose.bones['thigh_r'].matrix.to_3x3()).copy(),
            })
            th_caps.append({
                'l': (M @ arm.pose.bones['thigh_l'].head, M @ arm.pose.bones['thigh_l'].tail),
                'r': (M @ arm.pose.bones['thigh_r'].head, M @ arm.pose.bones['thigh_r'].tail),
            })
            r_root = (M.to_3x3() @ arm.pose.bones['root'].matrix.to_3x3()).normalized()
            fw = r_root @ Vector((0.0, -1.0, 0.0))
            fw.z = 0.0
            fwd_per_fr.append(fw.normalized() if fw.length > 1e-6 else Vector((0.0, -1.0, 0.0)))

        pos = [[pel_mats[0] @ rest_in_pel[k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
        vel = [[Vector((0.0, 0.0, 0.0)) for _ in range(n_seg + 1)] for _ in range(n_chain)]
        dt_frame = 1.0 / 24.0
        substeps = 8
        dt = dt_frame / substeps
        wind_mag = gait_wind.get(cname, 0.0)
        grav_extra = Vector((0.0, 0.0, -9.81)) * 0.20
        vmax = 1.4 * Hm

        def panel_targets(Mp, Rths):
            hdirs, w_up, _ = hang_dirs(Mp)
            tgts = []
            out_xys = []
            for k in range(n_chain):
                side = panel_specs[k][2]
                out_d = Mp.to_3x3() @ (pel_rest_inv.to_3x3() @ u_dirs[k])
                out_xy = Vector((out_d.x, out_d.y, 0.0))
                out_xy = out_xy.normalized() if out_xy.length > 1e-6 else Vector((u_dirs[k].x, u_dirs[k].y, 0.0))
                out_xys.append(out_xy)
                d_th = Rths[side] @ th_rest_inv[side]
                row = []
                for j in range(n_seg):
                    vh = hdirs[k][j]
                    vt = (d_th @ rest_w_vecs[k][j]).normalized()
                    vt = (vt + out_xy * 0.09).normalized() * seg_lens[k][j]
                    push = min(1.0, max(0.0, (vt.normalized() - vh.normalized()).dot(out_xy) / 0.30))
                    wc = (0.20 + 0.65 * push) if is_short else (0.12 + 0.72 * push)
                    td = vh.lerp(vt, wc).normalized() * seg_lens[k][j]
                    row.append(td)
                tgts.append(row)
            return tgts, out_xys, w_up

        def project_constraints(tgts, out_xys, caps_sub, w_up):
            for _it in range(4):
                for (ka, kb), d0s in weft_d0.items():
                    for j in range(1, n_seg + 1):
                        d = pos[kb][j] - pos[ka][j]
                        l_cur = d.length
                        l0 = d0s[j]
                        if l_cur < 0.88 * l0 and l_cur > 1e-6:
                            corr = d * ((0.88 * l0 - l_cur) / l_cur * 0.35)
                            pos[ka][j] -= corr
                            pos[kb][j] += corr
                        elif l_cur > 1.14 * l0:
                            corr = d * ((l_cur - 1.14 * l0) / l_cur * 0.35)
                            pos[ka][j] += corr
                            pos[kb][j] -= corr
                for k in range(n_chain):
                    side = panel_specs[k][2]
                    ca, cb = caps_sub[side]
                    out_xy = out_xys[k]
                    for j in range(1, n_seg + 1):
                        parent_p = pos[k][j - 1]
                        p = pos[k][j]
                        p0_c = p.copy()
                        q, kv = _seg_closest(p, ca, cb)
                        rc = (th_ra * (1.0 - kv) + th_rb * kv) * 0.90
                        diff = p - q
                        dist = diff.length
                        if dist < rc:
                            nrm = diff.normalized() if dist > 1e-5 else out_xy
                            if nrm.dot(out_xy) < 0.0:
                                nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.35).normalized()
                            p = p + nrm * ((rc - dist) * 0.35)
                        col_d = p - p0_c
                        if col_d.length > 0.008 * Hm:
                            p = p0_c + col_d.normalized() * (0.008 * Hm)
                        td = tgts[k][j - 1].normalized()
                        u = p - parent_p
                        u = u.normalized() if u.length > 1e-6 else td
                        if td.angle(u) > max_cone:
                            q_lim = td.rotation_difference(u)
                            u = Quaternion(q_lim.axis, max_cone) @ td
                        if w_up > 0.70 and u.z > min_neg_z:
                            hz_s = math.hypot(u.x, u.y)
                            target_hz = math.sqrt(max(0.0, 1.0 - min_neg_z * min_neg_z))
                            if hz_s > 1e-6:
                                u = Vector((u.x * (target_hz / hz_s), u.y * (target_hz / hz_s), min_neg_z))
                            else:
                                u = Vector((out_xy.x * target_hz, out_xy.y * target_hz, min_neg_z))
                        pos[k][j] = parent_p + u * seg_lens[k][j - 1]

        def step_to(fi0, fi1):
            Mp0, Mp1 = pel_mats[fi0], pel_mats[fi1]
            c0, c1 = th_caps[fi0], th_caps[fi1]
            r0, r1 = th_rots[fi0], th_rots[fi1]
            wind_acc = -fwd_per_fr[fi1] * wind_mag
            for sub in range(1, substeps + 1):
                alpha = sub / substeps
                Mp = Mp0.lerp(Mp1, alpha)
                Rths = {s: r0[s].to_quaternion().slerp(r1[s].to_quaternion(), alpha).to_matrix() for s in ('l', 'r')}
                caps_sub = {s: (c0[s][0].lerp(c1[s][0], alpha), c0[s][1].lerp(c1[s][1], alpha)) for s in ('l', 'r')}
                tgts, out_xys, w_up = panel_targets(Mp, Rths)
                grav_acc = grav_extra * w_up
                vf_grid = [[Vector((0.0, 0.0, 0.0)) for _ in range(n_seg + 1)] for _ in range(n_chain)]
                pp_grid = [[pos[k][j].copy() for j in range(n_seg + 1)] for k in range(n_chain)]
                for k in range(n_chain):
                    pos[k][0] = Mp @ rest_in_pel[k][0]
                    vel[k][0] = Vector((0.0, 0.0, 0.0))
                    pp_grid[k][0] = pos[k][0].copy()
                    for j in range(1, n_seg + 1):
                        target = pos[k][j - 1] + tgts[k][j - 1]
                        kj_stiff = stiff_base * (1.0 - 0.25 * (j / n_seg))
                        acc = grav_acc + wind_acc + (target - pos[k][j]) * kj_stiff
                        vf = (vel[k][j] + acc * dt) * math.exp(-damp * dt)
                        vf_grid[k][j] = vf
                        p_pr = pos[k][j] + vf * dt
                        pp_grid[k][j] = p_pr
                        pos[k][j] = p_pr.copy()
                project_constraints(tgts, out_xys, caps_sub, w_up)
                for k in range(n_chain):
                    for j in range(1, n_seg + 1):
                        vf = vf_grid[k][j]
                        corr = pos[k][j] - pp_grid[k][j]
                        if corr.length > 1e-6:
                            nc = corr.normalized()
                            vn = vf.dot(nc)
                            vn_out = (vf - nc * min(0.0, vn)) * 0.90
                        else:
                            vn_out = vf
                        if vn_out.length > vmax:
                            vn_out = vn_out.normalized() * vmax
                        vel[k][j] = vn_out

        if is_loop:
            for _pass in range(3):
                for fi in range(n_frames):
                    step_to(fi, fi + 1)
            rec = [(f0, [[p.copy() for p in r] for r in pos])]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append((f0 + fi + 1, [[p.copy() for p in r] for r in pos]))
            b_blend = min(6, max(2, n_frames // 4))
            gap = [[rec[0][1][k][j] - rec[n_frames][1][k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
            for b_i in range(b_blend + 1):
                idx_f = n_frames - b_blend + b_i
                w = 0.5 * (1.0 - math.cos(math.pi * b_i / b_blend))
                for k in range(n_chain):
                    pos[k][0] = pel_mats[idx_f] @ rest_in_pel[k][0]
                    for j in range(1, n_seg + 1):
                        pos[k][j] = rec[idx_f][1][k][j] + gap[k][j] * w
                tgts_b, ox_b, wu_b = panel_targets(pel_mats[idx_f], th_rots[idx_f])
                project_constraints(tgts_b, ox_b, th_caps[idx_f], wu_b)
                rec[idx_f] = (f0 + idx_f, [[p.copy() for p in r] for r in pos])
            rec[n_frames] = (f1, [[p.copy() for p in r] for r in rec[0][1]])
        else:
            for _ in range(16):
                step_to(0, 0)
            rec = [(f0, [[p.copy() for p in r] for r in pos])]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append((f0 + fi + 1, [[p.copy() for p in r] for r in pos]))

        frame_rec = [(fr, grid, {}) for fr, grid in rec]
        # Attach shared prev_q dict per bone across frames
        pq = {}
        frame_rec = [(fr, grid, pq) for fr, grid in rec]
        _bake_chain_keys(arm, rest_local, rel_local, rest_in_pel, pel_rest_w, chain_names, pel_mats, frame_rec)


# ---------------------------------------------------------------------------
# CATEGORY B: long_robe / dress_short + optional apron
# ---------------------------------------------------------------------------
def _prepare_long_robe_mesh(arm, body, GCFG):
    """Remove Tripo underside bottom-cap bridging inside long_robe tubes and
    extrude tight dark inner ankle/shin sleeves from each boot collar so feet
    remain solid in both standing and running frames without holes or cap box."""
    me = body.data
    M = arm.matrix_world
    TB = arm.data.bones
    bm_w = body.matrix_world
    bm_inv = bm_w.inverted()
    nm_w = bm_w.to_3x3().inverted().transposed()
    nm_inv = bm_w.to_3x3().transposed()

    Vw = np.array([tuple(bm_w @ v.co) for v in me.vertices])
    zmin = float(Vw[:, 2].min())
    Hm = float(Vw[:, 2].max() - zmin)
    hem_f = float(GCFG['hem'])
    z_hem = zmin + hem_f * Hm
    sx_l = 1.0 if (M @ TB['thigh_l'].head_local).x >= 0.0 else -1.0

    pts_band = Vw[(Vw[:, 2] >= z_hem + 0.015 * Hm) & (Vw[:, 2] <= z_hem + 0.09 * Hm)]
    if len(pts_band) >= 12:
        cx = 0.5 * (float(np.percentile(pts_band[:, 0], 5)) + float(np.percentile(pts_band[:, 0], 95)))
        cy = 0.5 * (float(np.percentile(pts_band[:, 1], 5)) + float(np.percentile(pts_band[:, 1], 95)))
    else:
        cx, cy = 0.0, (M @ TB['pelvis'].head_local).y

    nb = 36
    r_outer = []
    for b in range(nb):
        th = (b + 0.5) * 2.0 * math.pi / nb
        rs = [
            math.hypot(pt[0] - cx, pt[1] - cy) for pt in pts_band
            if abs(((math.atan2(pt[0] - cx, -(pt[1] - cy)) % (2.0 * math.pi)) - th + math.pi) % (2.0 * math.pi) - math.pi) < (math.pi / nb) * 1.5
        ]
        r_outer.append(float(np.percentile(rs, 95)) if rs else 0.14 * Hm)

    ank_segs = {}
    shoe_segs = []
    for s in ('l', 'r'):
        fh = M @ TB[f'foot_{s}'].head_local
        ch_b = M @ TB[f'calf_{s}'].head_local
        bt = M @ TB[f'ball_{s}'].tail_local
        heel = Vector((fh.x, fh.y + 0.032 * Hm, zmin + 0.016 * Hm))
        toe = Vector((bt.x, bt.y - 0.018 * Hm, zmin + 0.016 * Hm))
        ank_segs[s] = (fh, ch_b)
        shoe_segs.extend([(heel, toe), (heel, fh)])

    def _vkey(co):
        return (int(round(co.x * 20000)), int(round(co.y * 20000)), int(round(co.z * 20000)))

    v_keys = [_vkey(bm_w @ v.co) for v in me.vertices]
    edge_to_faces = {}
    for poly in me.polygons:
        vs = [v_keys[vi] for vi in poly.vertices]
        for a, b in zip(vs, vs[1:] + vs[:1]):
            ek = (a, b) if a < b else (b, a)
            edge_to_faces.setdefault(ek, []).append(poly.index)
    face_adj = [[] for _ in range(len(me.polygons))]
    for fis in edge_to_faces.values():
        if len(fis) >= 2:
            for i_f in fis:
                for j_f in fis:
                    if i_f != j_f and j_f not in face_adj[i_f]:
                        face_adj[i_f].append(j_f)

    z_cap_hi = z_hem + 0.068 * Hm
    z_cap_lo = max(zmin + 0.022 * Hm, z_hem - 0.012 * Hm)
    f_info = {}
    seeds = []
    for poly in me.polygons:
        c = bm_w @ poly.center
        zf = (c.z - zmin) / Hm
        if not (0.015 < zf < (z_cap_hi - zmin) / Hm + 0.02):
            continue
        n = (nm_w @ poly.normal).normalized()
        ang = math.atan2(c.x - cx, -(c.y - cy)) % (2.0 * math.pi)
        bi = int(ang / (2.0 * math.pi / nb)) % nb
        ro = r_outer[bi]
        rv = Vector((c.x - cx, c.y - cy, 0.0))
        r = rv.length
        r_dir = rv / r if r > 1e-6 else Vector((0.0, -1.0, 0.0))
        n_rad = n.dot(r_dir)
        d_sh = min((c - _seg_closest(c, sa, sb)[0]).length for sa, sb in shoe_segs)
        q_l, _ = _seg_closest(c, ank_segs['l'][0], ank_segs['l'][1])
        q_r, _ = _seg_closest(c, ank_segs['r'][0], ank_segs['r'][1])
        qa = q_l if (c - q_l).length < (c - q_r).length else q_r
        av = Vector((c.x - qa.x, c.y - qa.y, 0.0))
        ad = av.length
        a_dir = av / ad if ad > 1e-6 else Vector((1.0, 0.0, 0.0))
        n_ank = n.dot(a_dir)
        f_info[poly.index] = (c, r, ro, n, n_rad, d_sh, n_ank)
        if z_cap_lo < c.z < z_cap_hi and r < ro - 0.022 * Hm and d_sh > 0.042 * Hm and n.z < -0.70:
            seeds.append(poly.index)

    visited = set(seeds)
    q = deque(seeds)
    while q:
        fi = q.popleft()
        for nfi in face_adj[fi]:
            if nfi in visited or nfi not in f_info:
                continue
            c, r, ro, n, n_rad, d_sh, n_ank = f_info[nfi]
            if not (z_cap_lo < c.z < z_cap_hi):
                continue
            if r > ro - 0.018 * Hm and n_rad > 0.08 and n.z > -0.55:
                continue
            if n_rad > 0.25 and n.z > -0.45:
                continue
            if d_sh < 0.052 * Hm and (n.z > -0.30 or (n_ank > 0.20 and n.z > -0.65)):
                continue
            if n.z < -0.25 or n_rad < -0.20:
                visited.add(nfi)
                q.append(nfi)

    # Identify kept components; drop tiny disconnected underside cap scraps
    seen_f = set(visited)
    boot_comps = []
    main_count = 0
    for fi_start in range(len(me.polygons)):
        if fi_start in seen_f:
            continue
        comp = []
        dq = deque([fi_start])
        seen_f.add(fi_start)
        while dq:
            u = dq.popleft()
            comp.append(u)
            for w in face_adj[u]:
                if w not in seen_f:
                    seen_f.add(w)
                    dq.append(w)
        zs_c = [(bm_w @ me.polygons[u].center).z - zmin for u in comp]
        zlo_c, zhi_c = min(zs_c) / Hm, max(zs_c) / Hm
        if len(comp) < 250 and zhi_c < 0.25 and zlo_c > 0.015:
            visited.update(comp)
        elif zhi_c < 0.25:
            mean_x = sum((bm_w @ me.polygons[u].center).x for u in comp) / len(comp)
            s_tag = 'l' if (mean_x - cx) * sx_l >= 0.0 else 'r'
            boot_comps.append((s_tag, comp))
        else:
            main_count += 1

    # Prune dangling single-edge "ear" triangles along the hem (<= 1 kept neighbor below 0.14H)
    boot_face_set = {fi for _, comp in boot_comps for fi in comp}
    while True:
        ear_fis = []
        for fi in range(len(me.polygons)):
            if fi in visited or fi in boot_face_set:
                continue
            zf_p = ((bm_w @ me.polygons[fi].center).z - zmin) / Hm
            if zf_p > 0.14:
                continue
            kept_nbrs = sum(1 for nfi in face_adj[fi] if nfi not in visited and nfi not in boot_face_set)
            if kept_nbrs <= 1:
                ear_fis.append(fi)
        if not ear_fis:
            break
        visited.update(ear_fis)

    orig_loop_cn = {
        (poly.index, poly.vertices[li]): tuple(me.corner_normals[p_li].vector)
        for poly in me.polygons
        for li, p_li in enumerate(poly.loop_indices)
    }

    gid = {g.name: g.index for g in body.vertex_groups}
    opp_groups = {}
    for s_tag in ('l', 'r'):
        o_tag = 'r' if s_tag == 'l' else 'l'
        opp_groups[s_tag] = {
            gid[f'{bn}_{o_tag}'] for bn in ('thigh', 'calf', 'foot', 'ball') if f'{bn}_{o_tag}' in gid
        }

    boot_face_side = {}
    for s_tag, comp in boot_comps:
        side_i = 0 if s_tag == 'l' else 1
        for fi in comp:
            boot_face_side[fi] = side_i

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    orig_vi_layer = bm.verts.layers.int.new('orig_vi')
    orig_fi_layer = bm.faces.layers.int.new('orig_fi')
    boot_side_layer = bm.faces.layers.int.new('boot_side')
    deform_layer = bm.verts.layers.deform.verify()
    uv_layer = bm.loops.layers.uv.active

    for v in bm.verts:
        v[orig_vi_layer] = v.index
    for f in bm.faces:
        f[orig_fi_layer] = f.index
        f[boot_side_layer] = boot_face_side.get(f.index, -1)

    if visited:
        bmesh.ops.delete(bm, geom=[bm.faces[fi] for fi in visited], context='FACES')
        orphans = [v for v in bm.verts if not v.link_faces]
        if orphans:
            bmesh.ops.delete(bm, geom=orphans, context='VERTS')

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Detach any pinch vertex shared between boot component(s) and the robe (or left vs right boot)
    for v in list(bm.verts):
        side_groups = {f[boot_side_layer] for f in v.link_faces}
        if len(side_groups) < 2:
            continue
        keep_sg = -1 if -1 in side_groups else min(side_groups)
        for sg in sorted(side_groups):
            if sg == keep_sg:
                continue
            vn_p = bm.verts.new(v.co)
            vn_p[orig_vi_layer] = v[orig_vi_layer]
            for gk, gw in v[deform_layer].items():
                vn_p[deform_layer][gk] = gw
            faces_sg = [f for f in list(v.link_faces) if f[boot_side_layer] == sg]
            for f_old in faces_sg:
                vs_new = [vn_p if fv == v else fv for fv in f_old.verts]
                uvs_old = [lp[uv_layer].uv.copy() for lp in f_old.loops] if uv_layer is not None else None
                ofi_old = f_old[orig_fi_layer]
                bsi_old = f_old[boot_side_layer]
                bm.faces.remove(f_old)
                try:
                    f_new = bm.faces.new(vs_new)
                    f_new[orig_fi_layer] = ofi_old
                    f_new[boot_side_layer] = bsi_old
                    if uvs_old is not None:
                        for lp, uvc in zip(f_new.loops, uvs_old):
                            lp[uv_layer].uv = uvc
                except ValueError:
                    pass

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    belt_f = float(GCFG.get('belt', 0.54))
    z_top = zmin + (belt_f - 0.020) * Hm
    cloth_gs = {g.index for g in body.vertex_groups if g.name.startswith('cloth_')}
    lower_leg_gs = {
        gid[n] for n in ('root', 'thigh_l', 'thigh_r', 'calf_l', 'calf_r', 'foot_l', 'foot_r', 'ball_l', 'ball_r')
        if n in gid
    }
    pel_gid = gid.get('pelvis')
    robe_chain_gids = [[gid.get(f'cloth_robe_{k}_{j}') for j in range(3)] for k in range(8)]

    img_tex = None
    for mat in me.materials:
        if mat and mat.use_nodes and mat.node_tree:
            for nd in mat.node_tree.nodes:
                if nd.type == 'TEX_IMAGE' and nd.image is not None and nd.image.size[0] > 0:
                    img_tex = nd.image
                    break
        if img_tex is not None:
            break
    if img_tex is None:
        img_tex = next((im for im in bpy.data.images if im.size[0] > 0 and len(im.pixels) > 0), None)
    px_arr = None
    if img_tex is not None and len(img_tex.pixels) > 0:
        px_arr = np.array(img_tex.pixels[:], dtype=np.float32).reshape((img_tex.size[1], img_tex.size[0], 4))

    def _sample_uv(uv):
        if px_arr is None:
            return np.array([0.15, 0.12, 0.10], dtype=np.float32)
        h_i, w_i, _ = px_arr.shape
        ui = min(w_i - 1, max(0, int((uv.x % 1.0) * w_i)))
        vi = min(h_i - 1, max(0, int((uv.y % 1.0) * h_i)))
        return px_arr[vi, ui, :3]

    # Clean cloth & cross-leg weights on existing boot vertices; remap black AO collar UVs and build smooth leather upper shaft + cap
    sleeve_v_axis = {}
    n_sleeve_polys = 0
    boot_vert_ids = set()
    for side_i, s_tag in ((0, 'l'), (1, 'r')):
        s_faces = [f for f in bm.faces if f[boot_side_layer] == side_i]
        if not s_faces:
            continue
        opp_gs = opp_groups[s_tag]
        strip_gs = opp_gs | cloth_gs
        seen_bv = set()
        for f in s_faces:
            for v in f.verts:
                if v.index in seen_bv:
                    continue
                seen_bv.add(v.index)
                boot_vert_ids.add(v.index)
                dv = v[deform_layer]
                removed = False
                for g_bad in list(dv.keys()):
                    if g_bad in strip_gs:
                        del dv[g_bad]
                        removed = True
                if removed and len(dv) > 0:
                    tot_w = sum(dv.values())
                    if tot_w > 1e-6:
                        for g_k in list(dv.keys()):
                            dv[g_k] /= tot_w
                elif len(dv) == 0 and f'foot_{s_tag}' in gid:
                    dv[gid[f'foot_{s_tag}']] = 1.0

        a_bot, a_top = ank_segs[s_tag]
        uvs_tri = None
        med_luma = 0.0
        if uv_layer is not None:
            mid_recs = []
            for f in s_faces:
                fc = bm_w @ f.calc_center_median()
                zf = (fc.z - zmin) / Hm
                nz = (nm_w @ f.normal).normalized().z
                if not (0.012 <= zf <= 0.068 and -0.25 <= nz <= 0.70 and len(f.loops) >= 3):
                    continue
                u3 = [lp[uv_layer].uv.copy() for lp in f.loops[:3]]
                span = max((u3[1] - u3[0]).length, (u3[2] - u3[0]).length)
                if span < 1e-4:
                    continue
                uv_c = (u3[0] + u3[1] + u3[2]) / 3.0
                rgb = _sample_uv(uv_c)
                luma = float(np.mean(rgb))
                mid_recs.append((luma, rgb, u3, span))
            clean_recs = [
                r for r in mid_recs
                if 0.055 < r[0] < 0.19 and float(r[1][0]) < 0.22 and float(r[1][0] - r[1][2]) < 0.065
            ]
            if not clean_recs:
                clean_recs = [r for r in mid_recs if 0.050 < r[0] < 0.24]
            use_recs = clean_recs if clean_recs else mid_recs
            if use_recs:
                med_rgb = np.median([r[1] for r in use_recs], axis=0)
                med_luma = float(np.mean(med_rgb))
                best_r = min(use_recs, key=lambda r: float(np.linalg.norm(r[1] - med_rgb)) - 0.01 * min(r[3], 0.05))
                uvs_tri = best_r[2]

        def _patch_uv(ang):
            if uvs_tri is None:
                return Vector((0.0, 0.0))
            w0 = 0.34 + 0.18 * math.cos(ang)
            w1 = 0.33 + 0.18 * math.sin(ang)
            w2 = 1.0 - w0 - w1
            return uvs_tri[0] * w0 + uvs_tri[1] * w1 + uvs_tri[2] * w2

        if uv_layer is not None and uvs_tri is not None and med_luma > 0.05:
            for f in s_faces:
                for lp in f.loops:
                    vw_p = bm_w @ lp.vert.co
                    rgb_lp = _sample_uv(lp[uv_layer].uv)
                    luma_lp = float(np.mean(rgb_lp))
                    is_dark_collar = vw_p.z > zmin + 0.050 * Hm and (luma_lp < 0.62 * med_luma or luma_lp < 0.082)
                    if is_dark_collar:
                        qv, _ = _seg_closest(vw_p, a_bot, a_top)
                        ang_v = math.atan2(vw_p.x - qv.x, -(vw_p.y - qv.y))
                        lp[uv_layer].uv = _patch_uv(ang_v)

        edge_recs = {}
        for f in s_faces:
            loops = list(f.loops)
            for li, lp in enumerate(loops):
                lp_nxt = loops[(li + 1) % len(loops)]
                va, vb = lp.vert, lp_nxt.vert
                ka = _vkey(bm_w @ va.co)
                kb = _vkey(bm_w @ vb.co)
                ek = (ka, kb) if ka < kb else (kb, ka)
                uva = lp[uv_layer].uv.copy() if uv_layer is not None else Vector((0.0, 0.0))
                uvb = lp_nxt[uv_layer].uv.copy() if uv_layer is not None else Vector((0.0, 0.0))
                edge_recs.setdefault(ek, []).append((va, vb, ka, kb, uva, uvb))

        ring_verts = {0: {}, 1: {}}
        bedge_list = []
        for recs in edge_recs.values():
            if len(recs) != 1:
                continue
            va, vb, ka, kb, uva, uvb = recs[0]
            paw = bm_w @ va.co
            pbw = bm_w @ vb.co
            if min(paw.z, pbw.z) <= zmin + 0.024 * Hm:
                continue
            ring_verts[0][ka] = va
            ring_verts[0][kb] = vb
            bedge_list.append((va, vb, ka, kb, uva, uvb))

        if not bedge_list:
            continue

        z_col_max = max((bm_w @ v0.co).z for v0 in ring_verts[0].values())
        z_cap_top = max(z_col_max + 0.014 * Hm, zmin + 0.122 * Hm)
        az_span = max(a_top.z - a_bot.z, 1e-5)

        g_calf = gid.get(f'calf_{s_tag}')
        g_foot = gid.get(f'foot_{s_tag}')

        def _set_shaft_w(vn_s, w_calf):
            if g_calf is not None and g_foot is not None:
                vn_s[deform_layer][g_calf] = w_calf
                vn_s[deform_layer][g_foot] = 1.0 - w_calf
            elif g_calf is not None:
                vn_s[deform_layer][g_calf] = 1.0
            elif g_foot is not None:
                vn_s[deform_layer][g_foot] = 1.0

        t_top = min(0.92, max(0.0, (z_cap_top - a_bot.z) / az_span))
        q_top = a_bot.lerp(a_top, t_top)

        ang_by_k = {}
        for kv, v0 in ring_verts[0].items():
            p0_w = bm_w @ v0.co
            z_r1 = max(p0_w.z + 0.005 * Hm, 0.45 * p0_w.z + 0.55 * z_cap_top)
            t_v1 = min(0.90, max(0.0, (z_r1 - a_bot.z) / az_span))
            q1 = a_bot.lerp(a_top, t_v1)
            rad0 = Vector((p0_w.x - q1.x, p0_w.y - q1.y, 0.0))
            rn_dir = rad0.normalized() if rad0.length > 1e-6 else Vector((1.0, 0.0, 0.0))
            ang_by_k[kv] = math.atan2(rn_dir.x, -rn_dir.y)
            r1 = min(max(rad0.length * 0.52, 0.012 * Hm), 0.017 * Hm)
            p1_w = Vector((q1.x + rn_dir.x * r1, q1.y + rn_dir.y * r1, z_r1))
            vn1 = bm.verts.new(bm_inv @ p1_w)
            vn1[orig_vi_layer] = -1
            _set_shaft_w(vn1, 0.65)
            ring_verts[1][kv] = vn1
            sleeve_v_axis[vn1] = (nm_inv @ rn_dir).normalized()

        v_cap = bm.verts.new(bm_inv @ Vector((q_top.x, q_top.y, z_cap_top)))
        v_cap[orig_vi_layer] = -1
        _set_shaft_w(v_cap, 0.75)
        sleeve_v_axis[v_cap] = (nm_inv @ Vector((0.0, 0.0, 1.0))).normalized()

        def _make_face_checked(v_seq, uv_seq, out_ref):
            try:
                nf = bm.faces.new(v_seq)
            except ValueError:
                try:
                    nf = bm.faces.new(list(reversed(v_seq)))
                    uv_seq = list(reversed(uv_seq))
                except ValueError:
                    return None
            nf.normal_update()
            n_w = (nm_w @ nf.normal)
            if n_w.dot(out_ref) < 0.0:
                nf.normal_flip()
                uv_seq = list(reversed(uv_seq))
            nf[orig_fi_layer] = -1
            nf[boot_side_layer] = side_i
            if uv_layer is not None:
                for lp, uvc in zip(nf.loops, uv_seq):
                    lp[uv_layer].uv = uvc
            return nf

        for va0, vb0, ka, kb, uva, uvb in bedge_list:
            pa0_w = bm_w @ va0.co
            pb0_w = bm_w @ vb0.co
            q_m, _ = _seg_closest(0.5 * (pa0_w + pb0_w), a_bot, a_top)
            out_dir = 0.5 * (pa0_w + pb0_w) - q_m
            out_dir.z = 0.0
            if out_dir.length < 1e-6:
                out_dir = Vector((0.0, -1.0, 0.0))
            va1, vb1 = ring_verts[1][ka], ring_verts[1][kb]
            if uvs_tri is not None:
                uva_c = _patch_uv(ang_by_k[ka])
                uvb_c = _patch_uv(ang_by_k[kb])
                uv_cap = _patch_uv(0.5 * (ang_by_k[ka] + ang_by_k[kb]))
                uva0_u = uva_c if med_luma > 0.05 else uva
                uvb0_u = uvb_c if med_luma > 0.05 else uvb
            else:
                uva_c, uvb_c, uv_cap = uva, uvb, 0.5 * (uva + uvb)
                uva0_u, uvb0_u = uva, uvb
            if _make_face_checked([vb0, va0, va1, vb1], [uvb0_u, uva0_u, uva_c, uvb_c], out_dir) is not None:
                n_sleeve_polys += 1
            if _make_face_checked([vb1, va1, v_cap], [uvb_c, uva_c, uv_cap], Vector((0.0, 0.0, 1.0))) is not None:
                n_sleeve_polys += 1

    # Transfer any residual leg/foot/root weights on main robe tube vertices up to waist onto cloth_robe_*_*
    hem_cleaned = 0
    if all(g is not None for row in robe_chain_gids for g in row):
        for v in bm.verts:
            if v.index in boot_vert_ids or v[orig_vi_layer] < 0:
                continue
            pw = bm_w @ v.co
            if pw.z >= z_top - 0.030 * Hm:
                continue
            dv = v[deform_layer]
            strip_set = set(lower_leg_gs)
            if pel_gid is not None and pw.z < z_top - 0.14 * Hm:
                strip_set.add(pel_gid)
            leg_w = sum(w for g, w in dv.items() if g in strip_set)
            if leg_w <= 1e-4:
                continue
            cloth_w = sum(w for g, w in dv.items() if g in cloth_gs)
            if cloth_w + leg_w <= 0.35 and pw.z >= z_hem + 0.055 * Hm:
                continue
            for gl in list(dv.keys()):
                if gl in strip_set:
                    del dv[gl]
            ang = math.atan2(pw.x - cx, -(pw.y - cy)) % (2.0 * math.pi)
            fk = ang / (2.0 * math.pi / 8.0)
            k0 = int(math.floor(fk)) % 8
            k1 = (k0 + 1) % 8
            ak = fk - math.floor(fk)
            wk1 = ak * ak * (3.0 - 2.0 * ak)
            wk0 = 1.0 - wk1
            s_h = min(1.0, max(0.0, (z_top - pw.z) / max(z_top - z_hem, 1e-4)))
            seg_f = min(2.0 - 1e-4, max(0.0, s_h * 3.0 - 0.25))
            j0 = int(math.floor(seg_f))
            j1 = min(2, j0 + 1)
            wj1 = seg_f - j0
            wj0 = 1.0 - wj1
            for kk, wk in ((k0, wk0), (k1, wk1)):
                if wk <= 1e-4:
                    continue
                if j0 == j1 or wj1 < 1e-4:
                    gk = robe_chain_gids[kk][j0]
                    dv[gk] = dv.get(gk, 0.0) + leg_w * wk
                else:
                    gk0 = robe_chain_gids[kk][j0]
                    gk1 = robe_chain_gids[kk][j1]
                    dv[gk0] = dv.get(gk0, 0.0) + leg_w * wk * wj0
                    dv[gk1] = dv.get(gk1, 0.0) + leg_w * wk * wj1
            tot_w = sum(dv.values())
            if tot_w > 1e-6:
                for gk in list(dv.keys()):
                    dv[gk] /= tot_w
            hem_cleaned += 1

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    loop_normals = []
    boot_verts = set()
    for f in bm.faces:
        ofi = f[orig_fi_layer]
        is_boot = f[boot_side_layer] >= 0
        f_n_obj = tuple(f.normal)
        for lp in f.loops:
            if is_boot:
                boot_verts.add(lp.vert.index)
            if ofi >= 0:
                loop_normals.append(orig_loop_cn.get((ofi, lp.vert[orig_vi_layer]), f_n_obj))
            else:
                loop_normals.append(tuple(sleeve_v_axis.get(lp.vert, f.normal)))

    bm.to_mesh(me)
    bm.free()
    if len(loop_normals) == len(me.loops):
        me.normals_split_custom_set(loop_normals)
    me.update()
    print(f'long_robe cap/collar prep: deleted_cap={len(visited)} main={main_count} boots={len(boot_comps)} added_collar_polys={n_sleeve_polys} hem_cleaned={hem_cleaned}')
    return boot_verts


def _rig_robe_or_dress(arm, body, Vw, zmin, Hm, GCFG, ctx):
    M = arm.matrix_world
    IW = M.inverted()
    TB = arm.data.bones
    non_arm = ctx['non_arm']
    lower_set = ctx['lower_set']
    foot_set = ctx['foot_set']
    leg_segs = ctx['leg_segs']
    adj = ctx['adj']
    sx_l = ctx['sx_l']
    robe_boot_verts = ctx.get('robe_boot_verts') or set()

    is_long_robe = (GCFG['legs'] == 'long_robe')
    has_apron = (GCFG['upper'] == 'apron')
    hem_f = float(GCFG['hem'])
    belt_f = float(GCFG.get('belt', 0.54))
    z_hem = zmin + hem_f * Hm
    z_top = zmin + (belt_f - 0.020) * Hm
    z_hard_lo = (zmin + 0.010 * Hm) if (is_long_robe and robe_boot_verts) else (z_hem + (-0.001 if is_long_robe else 0.003) * Hm)
    z_apron = zmin + float(GCFG.get('apron_hem', hem_f)) * Hm

    if is_long_robe:
        vg_pre = body.vertex_groups
        gid_pre = {g.name: g.index for g in vg_pre}
        for tl_n, cl_n in (('thigh_l', 'calf_l'), ('thigh_r', 'calf_r')):
            if tl_n not in gid_pre or cl_n not in gid_pre:
                continue
            ti, ci = gid_pre[tl_n], gid_pre[cl_n]
            for i in non_arm:
                if i in robe_boot_verts:
                    continue
                if Vw[i, 2] < zmin + 0.20 * Hm:
                    t_strip = 1.0 - _ramp(Vw[i, 2] - (zmin + 0.13 * Hm), 0.07 * Hm)
                    if t_strip <= 1e-4:
                        continue
                    ws_i = {e.group: e.weight for e in body.data.vertices[i].groups}
                    wt = ws_i.get(ti, 0.0)
                    if wt > 1e-4:
                        mv = wt * t_strip
                        vg_pre[ti].add([i], wt - mv, 'REPLACE')
                        vg_pre[ci].add([i], ws_i.get(ci, 0.0) + mv, 'REPLACE')

    center_at_z, fast_center = _center_fn(arm, Vw, Hm, non_arm, z_hem, z_top)
    c_mid = center_at_z(0.5 * (z_hem + z_top))
    shoe_segs = []
    for _s in ('l', 'r'):
        _fh = M @ TB[f'foot_{_s}'].head_local
        _bt = M @ TB[f'ball_{_s}'].tail_local
        _heel = Vector((_fh.x, _fh.y + 0.032 * Hm, zmin + 0.016 * Hm))
        _toe = Vector((_bt.x, _bt.y - 0.018 * Hm, zmin + 0.016 * Hm))
        shoe_segs.extend([(_heel, _toe), (_heel, _fh)])

    eff_map = {}
    ws_map = {}
    max_fw = 1.01 if is_long_robe else 0.12
    for i in non_arm:
        if i in robe_boot_verts:
            continue
        co = Vector(tuple(Vw[i]))
        if not (z_hard_lo < co.z < z_top):
            continue
        ws = {e.group: e.weight for e in body.data.vertices[i].groups if e.weight > 1e-5}
        if sum(w for g, w in ws.items() if g in lower_set) < 0.4:
            continue
        if sum(w for g, w in ws.items() if g in foot_set) > max_fw:
            continue
        d_leg = min((co - _seg_closest(co, a, b)[0]).length for a, b in leg_segs)
        if is_long_robe:
            c_share = 1.0
            belt_fade = _ramp(z_top - co.z, 0.040 * Hm)
        else:
            hem_fade = _ramp(co.z - z_hard_lo, 0.025 * Hm)
            c_share = hem_fade * _ramp(d_leg - 0.052 * Hm, 0.042 * Hm)
            belt_fade = _ramp(z_top - co.z, 0.032 * Hm)
        eff = c_share * belt_fade
        if eff > 0.01:
            eff_map[i] = eff
            ws_map[i] = ws

    cand_set = {i for i in non_arm if i not in robe_boot_verts and z_hard_lo < Vw[i, 2] < z_top}
    _smooth_eff_map(body, Vw, eff_map, ws_map, cand_set, lower_set, foot_set, adj, n_passes=4, max_fw=max_fw)

    n_robe = 8
    n_seg = 3
    thetas = [k * (2.0 * math.pi / n_robe) for k in range(n_robe)]
    u_dirs = [Vector((math.sin(th), -math.cos(th), 0.0)) for th in thetas]

    raw_zbot = []
    for k, th in enumerate(thetas):
        zs_k = [
            Vw[i, 2] for i in eff_map
            if (not is_long_robe or Vw[i, 2] >= z_hem - 0.005 * Hm)
            and abs(((math.atan2(Vw[i, 0] - c_mid.x, -(Vw[i, 1] - c_mid.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < (math.pi / n_robe) * 1.3
        ]
        raw_zbot.append(float(np.percentile(zs_k, 5)) if len(zs_k) >= 6 else (z_hem + 0.015 * Hm))
    z_bots = [
        max(z_hem, min(z_top - 0.10 * Hm, 0.25 * raw_zbot[(k - 1) % n_robe] + 0.5 * raw_zbot[k] + 0.25 * raw_zbot[(k + 1) % n_robe]))
        for k in range(n_robe)
    ]

    pts_robe = []
    for k, th in enumerate(thetas):
        uk = u_dirs[k]
        zb = z_bots[k]
        row = []
        prev_r = 0.11 * Hm
        for j in range(n_seg + 1):
            zj = z_top + (zb - z_top) * (j / n_seg)
            cz = fast_center(zj)
            rs = [
                math.hypot(Vw[i, 0] - cz.x, Vw[i, 1] - cz.y) for i in non_arm
                if abs(Vw[i, 2] - zj) < 0.035 * Hm
                and abs(((math.atan2(Vw[i, 0] - cz.x, -(Vw[i, 1] - cz.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < (math.pi / n_robe) * 1.2
            ]
            rj = max(float(np.percentile(rs, 92)) * 1.02 if len(rs) >= 5 else prev_r, 0.08 * Hm)
            prev_r = rj
            row.append(Vector((cz.x + uk.x * rj, cz.y + uk.y * rj, zj)))
        pts_robe.append(row)

    # Optional apron (2 chains of 2 segments = 4 bones -> 24 + 4 = 28 <= 30 total extra bones)
    pts_apron = []
    apron_dirs = []
    apron_tags = [('l', sx_l * math.radians(18.0)), ('r', -sx_l * math.radians(18.0))]
    if has_apron:
        for tag, th in apron_tags:
            uk = Vector((math.sin(th), -math.cos(th), 0.0))
            apron_dirs.append(uk)
            row = []
            prev_r = 0.13 * Hm
            for j in range(3):
                zj = z_top + (z_apron - z_top) * (j / 2.0)
                cz = fast_center(zj)
                rs = [
                    math.hypot(Vw[i, 0] - cz.x, Vw[i, 1] - cz.y) for i in non_arm
                    if abs(Vw[i, 2] - zj) < 0.035 * Hm
                    and abs(((math.atan2(Vw[i, 0] - cz.x, -(Vw[i, 1] - cz.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < math.radians(22.0)
                ]
                rj = (max(float(np.percentile(rs, 95)) if len(rs) >= 4 else prev_r, 0.09 * Hm)) + 0.008 * Hm
                prev_r = rj
                row.append(Vector((cz.x + uk.x * rj, cz.y + uk.y * rj, zj)))
            pts_apron.append(row)

    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    robe_names = []
    for k in range(n_robe):
        uk = u_dirs[k]
        row_n = []
        for j in range(n_seg):
            bn = f'cloth_robe_{k}_{j}'
            b = eb.new(bn)
            b.head = IW @ pts_robe[k][j]
            b.tail = IW @ pts_robe[k][j + 1]
            b.parent = eb['pelvis'] if j == 0 else eb[f'cloth_robe_{k}_{j - 1}']
            b.use_connect = False if is_long_robe else (j > 0)
            b.use_deform = True
            b.align_roll(IW.to_3x3() @ uk)
            row_n.append(bn)
        robe_names.append(row_n)
    apron_names = []
    if has_apron:
        for ai, (tag, _) in enumerate(apron_tags):
            uk = apron_dirs[ai]
            row_n = []
            for j in range(2):
                bn = f'cloth_apron_{tag}_{j}'
                b = eb.new(bn)
                b.head = IW @ pts_apron[ai][j]
                b.tail = IW @ pts_apron[ai][j + 1]
                b.parent = eb['pelvis'] if j == 0 else eb[f'cloth_apron_{tag}_{j - 1}']
                b.use_connect = False if is_long_robe else (j > 0)
                b.use_deform = True
                b.align_roll(IW.to_3x3() @ uk)
                row_n.append(bn)
            apron_names.append(row_n)
    bpy.ops.object.mode_set(mode='OBJECT')

    vg = body.vertex_groups
    for row in robe_names + apron_names:
        for bn in row:
            if vg.get(bn) is None:
                vg.new(name=bn)
    gid = {g.name: g.index for g in vg}

    def chain_w_fn(i, ws):
        co = Vector(tuple(Vw[i]))
        cz = fast_center(co.z)
        ang = math.atan2(co.x - cz.x, -(co.y - cz.y)) % (2.0 * math.pi)
        fk = ang / (2.0 * math.pi / n_robe)
        k0 = int(math.floor(fk)) % n_robe
        k1 = (k0 + 1) % n_robe
        ak = fk - math.floor(fk)
        wk1 = ak * ak * (3.0 - 2.0 * ak)
        wk0 = 1.0 - wk1
        zb_interp = wk0 * z_bots[k0] + wk1 * z_bots[k1]
        s_h = min(1.0, max(0.0, (z_top - co.z) / max(z_top - zb_interp, 1e-4)))
        seg_f = min(n_seg - 1.0001, max(0.0, s_h * n_seg - 0.25))
        j0 = int(math.floor(seg_f))
        j1 = min(n_seg - 1, j0 + 1)
        wj1 = seg_f - j0
        wj0 = 1.0 - wj1
        out = {}
        for kk, wk in ((k0, wk0), (k1, wk1)):
            if wk < 1e-4:
                continue
            if j0 == j1 or wj1 < 1e-4:
                out[gid[robe_names[kk][j0]]] = out.get(gid[robe_names[kk][j0]], 0.0) + wk
            else:
                out[gid[robe_names[kk][j0]]] = out.get(gid[robe_names[kk][j0]], 0.0) + wk * wj0
                out[gid[robe_names[kk][j1]]] = out.get(gid[robe_names[kk][j1]], 0.0) + wk * wj1
        if has_apron and co.z > z_apron + 0.005 * Hm:
            ang_s = ((ang + math.pi) % (2.0 * math.pi)) - math.pi
            if abs(ang_s) < math.radians(38.0):
                ap_share = (
                    0.50
                    * _ramp(co.z - (z_apron + 0.005 * Hm), 0.040 * Hm)
                    * _ramp(math.radians(38.0) - abs(ang_s), math.radians(16.0))
                )
                if ap_share > 0.02:
                    for g_r in list(out):
                        out[g_r] *= (1.0 - ap_share)
                    wl = 0.5 + 0.5 * max(-1.0, min(1.0, ang_s / math.radians(18.0)))
                    wr = 1.0 - wl
                    sh_a = _ramp(z_top - co.z, max(z_top - z_apron, 1e-4))
                    aj0 = 0 if sh_a < 0.5 else 1
                    aj1 = 1
                    aw1 = min(1.0, max(0.0, (sh_a - 0.25) / 0.5)) if aj0 == 0 else 1.0
                    aw0 = 1.0 - aw1
                    for ai, wa in ((0, wl), (1, wr)):
                        if wa < 1e-4:
                            continue
                        if aj0 == aj1 or aw1 < 1e-4:
                            out[gid[apron_names[ai][aj0]]] = out.get(gid[apron_names[ai][aj0]], 0.0) + ap_share * wa
                        else:
                            out[gid[apron_names[ai][aj0]]] = out.get(gid[apron_names[ai][aj0]], 0.0) + ap_share * wa * aw0
                            out[gid[apron_names[ai][aj1]]] = out.get(gid[apron_names[ai][aj1]], 0.0) + ap_share * wa * aw1
        return out

    rew = _assign_vertex_weights(body, eff_map, ws_map, lower_set, chain_w_fn)
    tot_b = sum(len(r) for r in robe_names) + sum(len(r) for r in apron_names)
    print(f'garment {GCFG["legs"]}+{GCFG["upper"]}: {tot_b} robe/apron bones, reweighted={rew} (hem={hem_f:.2f}H..top={belt_f - 0.02:.2f}H)')

    # --- Simulate robe (+ apron) with rest-proportional tapered leg+heel capsules ---
    all_pts = pts_robe + pts_apron
    all_dirs = u_dirs + apron_dirs
    all_names = robe_names + apron_names
    n_tot = len(all_names)

    def _curtain_seg(p, ca, cb, r_vec, lat_s):
        ca_w = ca + r_vec * ((p - ca).dot(r_vec) * (1.0 - lat_s))
        cb_w = cb + r_vec * ((p - cb).dot(r_vec) * (1.0 - lat_s))
        return _seg_closest(p, ca_w, cb_w)

    l_side_ks = (1, 2, 3) if sx_l > 0 else (5, 6, 7)

    def _caps_for_k(k):
        if k in (0, 4) or k >= n_robe:
            return (0, 1, 2, 3, 4, 5)
        return (0, 2, 4) if k in l_side_ks else (1, 3, 5)

    def _lat_s(k):
        if k in (0, 4) or k >= n_robe:
            return 0.35
        if k in (2, 6):
            return 0.85
        if is_long_robe and k in (3, 5):
            return 0.78
        return 0.55

    rest_right = Vector((1.0, 0.0, 0.0))

    # Rest-distance-proportional radii on 6 side-aware curtain capsules (thigh l/r, calf l/r, heel-to-ball foot l/r)
    if is_long_robe:
        def _heel_to_ball(fl_p, bh_p, bt_p):
            bm_p = bh_p.lerp(bt_p, 0.55)
            uf = bm_p - fl_p
            uf = uf.normalized() if uf.length > 1e-6 else Vector((0.0, -1.0, 0.0))
            return (fl_p - uf * (0.042 * Hm), bm_p)
        rest_foot_l = _heel_to_ball(M @ TB['foot_l'].head_local, M @ TB['ball_l'].head_local, M @ TB['ball_l'].tail_local)
        rest_foot_r = _heel_to_ball(M @ TB['foot_r'].head_local, M @ TB['ball_r'].head_local, M @ TB['ball_r'].tail_local)
    else:
        rest_foot_l = (M @ TB['foot_l'].head_local, (M @ TB['ball_l'].head_local).lerp(M @ TB['ball_l'].tail_local, 0.65))
        rest_foot_r = (M @ TB['foot_r'].head_local, (M @ TB['ball_r'].head_local).lerp(M @ TB['ball_r'].tail_local, 0.65))
    rest_caps = [
        (M @ TB['thigh_l'].head_local, M @ TB['thigh_l'].tail_local),
        (M @ TB['thigh_r'].head_local, M @ TB['thigh_r'].tail_local),
        (M @ TB['calf_l'].head_local,  M @ TB['calf_l'].tail_local),
        (M @ TB['calf_r'].head_local,  M @ TB['calf_r'].tail_local),
        rest_foot_l,
        rest_foot_r,
    ]
    r_fracs = {1: (0.88, 0.054 * Hm, 0.084 * Hm), 2: (0.90, 0.050 * Hm, 0.076 * Hm), 3: (0.90, 0.048 * Hm, 0.070 * Hm)}
    node_rcoll = np.zeros((n_tot, n_seg + 1, 6))
    mid_rcoll = np.zeros((n_tot, n_seg + 1, 6))
    for k in range(n_tot):
        ns_k = len(all_names[k])
        ls_k = _lat_s(k)
        c_idxs = _caps_for_k(k)
        for j in range(1, ns_k + 1):
            p_n = all_pts[k][j]
            p_m = 0.5 * (all_pts[k][j - 1] + p_n)
            fr_m, rmin, rmax = r_fracs.get(j, (0.88, 0.048 * Hm, 0.072 * Hm))
            for ci_c in c_idxs:
                if ci_c >= 4 and j < 2:
                    continue
                ca, cb = rest_caps[ci_c]
                q, _ = _curtain_seg(p_n, ca, cb, rest_right, ls_k)
                dn = (p_n - q).length
                rc = min(max(dn * 0.94, 0.050 * Hm), 0.074 * Hm) if ci_c >= 4 else min(max(dn * fr_m, rmin), rmax)
                if is_long_robe and ci_c >= 2 and j >= 2:
                    rc = max(rc, 0.056 * Hm)
                node_rcoll[k, j, ci_c] = min(dn - 0.002 * Hm, rc) if dn > 0.012 * Hm else 0.0
                if j >= 2:
                    qm, _ = _curtain_seg(p_m, ca, cb, rest_right, ls_k)
                    dm = (p_m - qm).length
                    rcm = min(max(dm * 0.92, 0.048 * Hm), 0.072 * Hm) if ci_c >= 4 else min(max(dm * fr_m, rmin), rmax)
                    if is_long_robe and ci_c >= 2 and j >= 2:
                        rcm = max(rcm, 0.054 * Hm)
                    mid_rcoll[k, j, ci_c] = min(dm - 0.002 * Hm, rcm) if dm > 0.012 * Hm else 0.0

    rest_local = {n: TB[n].matrix_local.copy() for row in all_names for n in row}
    rel_local = {n: TB[n].parent.matrix_local.inverted() @ TB[n].matrix_local for row in all_names for n in row}
    pel_rest_w = M @ TB['pelvis'].matrix_local
    pel_rest_inv = pel_rest_w.inverted()
    rest_in_pel = [[pel_rest_inv @ all_pts[k][j] for j in range(len(all_pts[k]))] for k in range(n_tot)]
    rest_w_vecs = [[all_pts[k][j] - all_pts[k][j - 1] for j in range(1, len(all_pts[k]))] for k in range(n_tot)]
    seg_lens = [[v.length for v in row] for row in rest_w_vecs]
    weft_d0 = [[(pts_robe[(k + 1) % n_robe][j] - pts_robe[k][j]).length for j in range(n_seg + 1)] for k in range(n_robe)]
    hang_dirs = _hang_helper(arm, pel_rest_inv, rest_w_vecs, seg_lens)
    z_pel_rest = (M @ TB['pelvis'].head_local).z
    z_hem_mean = sum(z_bots) / n_robe
    pel_head_in_pel = pel_rest_inv @ (M @ TB['pelvis'].head_local)
    rest_w_vecs_stand = []
    for k in range(n_tot):
        r_damp = 0.85 if k < n_robe else 0.65
        row = []
        for j_idx, vr in enumerate(rest_w_vecs[k]):
            vs = Vector((r_damp * vr.x, r_damp * vr.y, vr.z))
            row.append(vs.normalized() * seg_lens[k][j_idx])
        rest_w_vecs_stand.append(row)

    def _stand_dirs(Mp):
        r_pel_delta = Mp.to_3x3() @ pel_rest_inv.to_3x3()
        fw = r_pel_delta @ Vector((0.0, -1.0, 0.0))
        fw_xy = Vector((fw.x, fw.y, 0.0))
        yaw = math.atan2(fw_xy.x, -fw_xy.y) if fw_xy.length > 1e-6 else 0.0
        cos_y, sin_y = math.cos(yaw), math.sin(yaw)
        dirs = []
        for k in range(n_tot):
            row = []
            for j_idx, vr in enumerate(rest_w_vecs_stand[k]):
                vyaw = Vector((cos_y * vr.x - sin_y * vr.y, sin_y * vr.x + cos_y * vr.y, vr.z))
                row.append(vyaw.normalized() * seg_lens[k][j_idx])
            dirs.append(row)
        return dirs

    arm.data.pose_position = 'POSE'
    if arm.animation_data is None:
        arm.animation_data_create()
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    sc = bpy.context.scene

    gait_wind = {'walk': 0.10, 'run': 0.24, 'sprint': 0.34} if is_long_robe else {'walk': 0.18, 'run': 0.55, 'sprint': 0.95}
    max_cone = math.radians(58.0)

    for act in sorted(bpy.data.actions, key=lambda a: a.name):
        cname = _clip_base(act.name)
        is_loop = cname in LOOP_CLIPS
        use_stand_sim = is_long_robe and (cname not in GAIT_CLIPS)
        arm.animation_data.action = act
        if hasattr(arm.animation_data, 'action_slot') and act.slots:
            arm.animation_data.action_slot = act.slots[0]
        f0, f1 = (int(round(x)) for x in act.frame_range)
        n_frames = f1 - f0

        pel_mats = []
        caps_per_fr = []
        guards_per_fr = []
        fwd_per_fr = []
        ft_sep_per_fr = []
        for fr in range(f0, f1 + 1):
            sc.frame_set(fr)
            bpy.context.view_layer.update()
            Mp_fr = (M @ arm.pose.bones['pelvis'].matrix).copy()
            pel_mats.append(Mp_fr)
            if use_stand_sim:
                fw = (Mp_fr.to_3x3() @ pel_rest_inv.to_3x3()) @ Vector((0.0, -1.0, 0.0))
            else:
                r_root = (M.to_3x3() @ arm.pose.bones['root'].matrix.to_3x3()).normalized()
                fw = r_root @ Vector((0.0, -1.0, 0.0))
            fw.z = 0.0
            fwd_per_fr.append(fw.normalized() if fw.length > 1e-6 else Vector((0.0, -1.0, 0.0)))
            fl_h = M @ arm.pose.bones['foot_l'].head
            fr_h = M @ arm.pose.bones['foot_r'].head
            ft_sep_per_fr.append(math.hypot(fl_h.x - fr_h.x, fl_h.y - fr_h.y) / Hm)
            bl_h = M @ arm.pose.bones['ball_l'].head
            bl_t = M @ arm.pose.bones['ball_l'].tail
            br_h = M @ arm.pose.bones['ball_r'].head
            br_t = M @ arm.pose.bones['ball_r'].tail
            if is_long_robe:
                fl_bm = bl_h.lerp(bl_t, 0.55)
                fl_uf = (fl_bm - fl_h).normalized() if (fl_bm - fl_h).length > 1e-6 else Vector((0.0, -1.0, 0.0))
                fr_bm = br_h.lerp(br_t, 0.55)
                fr_uf = (fr_bm - fr_h).normalized() if (fr_bm - fr_h).length > 1e-6 else Vector((0.0, -1.0, 0.0))
                foot_cap_l = (fl_h - fl_uf * (0.042 * Hm), fl_bm)
                foot_cap_r = (fr_h - fr_uf * (0.042 * Hm), fr_bm)
                cl_h = M @ arm.pose.bones['calf_l'].head
                cr_h = M @ arm.pose.bones['calf_r'].head
                ul_sh = (cl_h - fl_h).normalized() if (cl_h - fl_h).length > 1e-6 else Vector((0.0, 0.0, 1.0))
                ur_sh = (cr_h - fr_h).normalized() if (cr_h - fr_h).length > 1e-6 else Vector((0.0, 0.0, 1.0))
                guards_per_fr.append([
                    (fl_h + ul_sh * (0.024 * Hm), 0.076 * Hm),
                    (fl_h + ul_sh * (0.056 * Hm), 0.080 * Hm),
                    (fl_h + ul_sh * (0.095 * Hm), 0.070 * Hm),
                    (fl_h - fl_uf * (0.045 * Hm) + ul_sh * (0.020 * Hm), 0.078 * Hm),
                    (fl_h + fl_uf * (0.034 * Hm) + ul_sh * (0.018 * Hm), 0.064 * Hm),
                    (fr_h + ur_sh * (0.024 * Hm), 0.076 * Hm),
                    (fr_h + ur_sh * (0.056 * Hm), 0.080 * Hm),
                    (fr_h + ur_sh * (0.095 * Hm), 0.070 * Hm),
                    (fr_h - fr_uf * (0.045 * Hm) + ur_sh * (0.020 * Hm), 0.078 * Hm),
                    (fr_h + fr_uf * (0.034 * Hm) + ur_sh * (0.018 * Hm), 0.064 * Hm),
                ])
            else:
                foot_cap_l = (fl_h, bl_h.lerp(bl_t, 0.65))
                foot_cap_r = (fr_h, br_h.lerp(br_t, 0.65))
                guards_per_fr.append([])
            caps_per_fr.append([
                (M @ arm.pose.bones['thigh_l'].head, M @ arm.pose.bones['thigh_l'].tail),
                (M @ arm.pose.bones['thigh_r'].head, M @ arm.pose.bones['thigh_r'].tail),
                (M @ arm.pose.bones['calf_l'].head,  M @ arm.pose.bones['calf_l'].tail),
                (M @ arm.pose.bones['calf_r'].head,  M @ arm.pose.bones['calf_r'].tail),
                foot_cap_l,
                foot_cap_r,
            ])

        pos = [[pel_mats[0] @ rest_in_pel[k][j] for j in range(len(rest_in_pel[k]))] for k in range(n_tot)]
        vel = [[Vector((0.0, 0.0, 0.0)) for _ in range(len(rest_in_pel[k]))] for k in range(n_tot)]
        dt_frame = 1.0 / 24.0
        substeps = 8
        dt = dt_frame / substeps
        wind_mag = gait_wind.get(cname, 0.0)
        stiff_base = 7.2 if use_stand_sim else 10.5
        damp = 13.5 if use_stand_sim else 12.5
        grav_extra = Vector((0.0, 0.0, -9.81)) * (0.85 if use_stand_sim else (0.65 if is_long_robe else 0.35))
        vmax = 1.8 * Hm

        def _gait_scales():
            scales = []
            for k in range(n_robe):
                z_want = max(zmin + 0.022 * Hm, z_bots[k] + 0.006 * Hm)
                dx_k = math.hypot(pos[k][3].x - pos[k][0].x, pos[k][3].y - pos[k][0].y)
                L_tot = sum(seg_lens[k])
                L_need = math.hypot(dx_k, max(0.12 * Hm, pos[k][0].z - z_want))
                scales.append(min(1.22, max(0.98, L_need / max(L_tot, 1e-4))))
            return scales

        def _stand_state(Mp, ft_sep_sub):
            if not use_stand_sim:
                return 0.0, (_gait_scales() if is_long_robe else None)
            gb = _ramp(ft_sep_sub - 0.35, 0.14)
            pel_z = (Mp @ pel_head_in_pel).z
            dz_crouch = max(0.0, z_pel_rest - pel_z)
            z_level = max(zmin + 0.028 * Hm, z_hem_mean - 0.80 * dz_crouch)
            scales = []
            for k in range(n_robe):
                L_tot = sum(seg_lens[k])
                s_raw = min(1.02, max(0.75, (pos[k][0].z - z_level) / max(L_tot, 1e-4)))
                if gb > 1e-4:
                    z_want = max(zmin + 0.022 * Hm, z_bots[k] + 0.006 * Hm)
                    dx_k = math.hypot(pos[k][3].x - pos[k][0].x, pos[k][3].y - pos[k][0].y)
                    s_g = min(1.22, max(0.98, math.hypot(dx_k, max(0.12 * Hm, pos[k][0].z - z_want)) / max(L_tot, 1e-4)))
                else:
                    s_g = 1.0
                scales.append(s_raw * (1.0 - gb) + s_g * gb)
            return gb, scales

        def project_constraints(Mp, caps_sub, hdirs, fwd_cur, gb=0.0, scales=None, guards_sub=None):
            right_cur = Vector((-fwd_cur.y, fwd_cur.x, 0.0))
            right_cur = right_cur.normalized() if right_cur.length > 1e-6 else Vector((1.0, 0.0, 0.0))
            is_stand_now = use_stand_sim and (gb < 0.5)
            max_cone_cur = math.radians(28.0 + 30.0 * gb) if use_stand_sim else math.radians(68.0 if is_long_robe else 58.0)
            w_min = 0.92 if is_stand_now else (0.94 if is_long_robe else 0.88)
            z_fl = zmin + (0.024 if is_stand_now else 0.018) * Hm
            c_pel_w = Mp @ pel_head_in_pel
            c_xy = Vector((c_pel_w.x, c_pel_w.y, 0.0))
            da_full = math.radians(30.0)
            da_max = math.radians(62.0)
            for _it in range(5):
                for j in range(1, n_seg + 1):
                    w_gait = 1.24 if j == 1 else (1.62 if j == 2 else 2.15)
                    if use_stand_sim:
                        w_stand = 1.05 if j == 1 else (1.12 if j == 2 else 1.20)
                        w_fac = w_stand * (1.0 - gb) + w_gait * gb
                    else:
                        w_fac = w_gait
                    for k in range(n_robe):
                        kn = (k + 1) % n_robe
                        d = pos[kn][j] - pos[k][j]
                        l_cur = d.length
                        l0 = weft_d0[k][j]
                        w_max = w_fac * l0
                        if l_cur < w_min * l0 and l_cur > 1e-6:
                            corr = d * ((w_min * l0 - l_cur) / l_cur * 0.42)
                            pos[k][j] -= corr
                            pos[kn][j] += corr
                        elif l_cur > w_max:
                            corr = d * ((l_cur - w_max) / l_cur * 0.42)
                            pos[k][j] += corr
                            pos[kn][j] -= corr
                for k in range(n_tot):
                    out_d = Mp.to_3x3() @ (pel_rest_inv.to_3x3() @ all_dirs[k])
                    out_xy = Vector((out_d.x, out_d.y, 0.0))
                    out_xy = out_xy.normalized() if out_xy.length > 1e-6 else Vector((all_dirs[k].x, all_dirs[k].y, 0.0))
                    ns_k = len(all_names[k])
                    ls_k = _lat_s(k)
                    c_idxs = (0, 1, 2, 3) if is_stand_now else _caps_for_k(k)
                    s_k = scales[k] if (scales is not None and k < n_robe) else 1.0
                    z_want_k = max(z_fl, z_bots[k] + 0.006 * Hm) if k < n_robe else z_fl
                    for j in range(1, ns_k + 1):
                        parent_p = pos[k][j - 1]
                        p = pos[k][j]
                        p0_c = p.copy()
                        if is_stand_now:
                            for ci_c in c_idxs:
                                ca, cb = caps_sub[ci_c]
                                if ci_c < 2:
                                    if j > 2:
                                        continue
                                    rc_n = 0.046 * Hm if j == 1 else 0.042 * Hm
                                    rc_m = 0.044 * Hm
                                else:
                                    rc_n = None
                                q, t_seg = _seg_closest(p, ca, cb)
                                r_eff = rc_n if ci_c < 2 else (0.042 * (1.0 - t_seg) + 0.046 * t_seg) * Hm
                                diff = p - q
                                dist = diff.length
                                if dist < r_eff:
                                    nrm = diff.normalized() if dist > 1e-5 else out_xy
                                    if nrm.dot(out_xy) < -0.15:
                                        nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.25).normalized()
                                    p = p + nrm * ((r_eff - dist) * 0.65)
                                pm = 0.5 * (parent_p + p)
                                qm, tm = _seg_closest(pm, ca, cb)
                                r_meff = rc_m if ci_c < 2 else (0.042 * (1.0 - tm) + 0.045 * tm) * Hm
                                diffm = pm - qm
                                distm = diffm.length
                                if distm < r_meff:
                                    nrm = diffm.normalized() if distm > 1e-5 else out_xy
                                    if nrm.dot(out_xy) < -0.15:
                                        nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.25).normalized()
                                    p = p + nrm * ((r_meff - distm) * 0.35)
                        else:
                            for ci_c in c_idxs:
                                ca, cb = caps_sub[ci_c]
                                rc_n = node_rcoll[k, j, ci_c]
                                if rc_n > 0.0:
                                    q, _ = _curtain_seg(p, ca, cb, right_cur, ls_k)
                                    diff = p - q
                                    dist = diff.length
                                    if dist < rc_n:
                                        nrm = diff.normalized() if dist > 1e-5 else out_xy
                                        nrm = nrm - right_cur * (nrm.dot(right_cur) * (1.0 - ls_k))
                                        nrm = nrm.normalized() if nrm.length > 1e-5 else out_xy
                                        if nrm.dot(out_xy) < 0.0:
                                            nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.35).normalized()
                                        p = p + nrm * ((rc_n - dist) * 0.65)
                                rc_m = mid_rcoll[k, j, ci_c]
                                if rc_m > 0.0:
                                    pm = 0.5 * (parent_p + p)
                                    qm, _ = _curtain_seg(pm, ca, cb, right_cur, ls_k)
                                    diffm = pm - qm
                                    distm = diffm.length
                                    if distm < rc_m:
                                        nrm = diffm.normalized() if distm > 1e-5 else out_xy
                                        nrm = nrm - right_cur * (nrm.dot(right_cur) * (1.0 - ls_k))
                                        nrm = nrm.normalized() if nrm.length > 1e-5 else out_xy
                                        if nrm.dot(out_xy) < 0.0:
                                            nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.35).normalized()
                                        p = p + nrm * ((rc_m - distm) * 0.35)
                            # Gentle front no-tuck guard: ankle hem hangs smoothly below stepping knee
                            if k in (0, 1, 7) and j == 3:
                                tuck_w = _ramp((pos[k][2] - pos[k][0]).dot(fwd_cur), 0.03 * Hm)
                                if tuck_w > 0.0:
                                    dfw = (p - pos[k][2]).dot(fwd_cur)
                                    if dfw < -0.010 * Hm:
                                        p = p + fwd_cur * ((-0.010 * Hm - dfw) * tuck_w * 0.25)
                        # Couple apron nodes flush ahead of underlying front robe chains
                        if k >= n_robe and j in (1, 2):
                            side_k = 1 if (k == n_robe and sx_l > 0) or (k == n_robe + 1 and sx_l < 0) else 7
                            fr_ref = 0.60 * pos[0][j] + 0.40 * pos[side_k][j] + fwd_cur * (0.008 * Hm)
                            p = p.lerp(fr_ref, 0.55)
                        col_d = p - p0_c
                        max_step = (0.020 if is_stand_now else (0.050 if is_long_robe else 0.022)) * Hm
                        if col_d.length > max_step:
                            p = p0_c + col_d.normalized() * max_step
                        if is_long_robe and not is_stand_now and k < n_robe and guards_sub:
                            if not is_stand_now and j == 3 and p.z > z_want_k:
                                p.z = z_want_k + 0.15 * (p.z - z_want_k)
                            if j in (1, 2, 3):
                                if j == 3:
                                    g_slice = guards_sub
                                elif j == 2:
                                    g_slice = (guards_sub[1], guards_sub[2], guards_sub[3], guards_sub[6], guards_sub[7], guards_sub[8])
                                else:
                                    g_slice = (guards_sub[2], guards_sub[7])
                                j_frac = 1.0 if j == 3 else (0.86 if j == 2 else 0.48)
                                stand_gain = 0.78 if is_stand_now else 1.0
                                for gp, g_margin in g_slice:
                                    dx_g = p.x - gp.x
                                    dy_g = p.y - gp.y
                                    dz_g = p.z - gp.z
                                    if abs(dz_g) < (0.12 if j == 3 else 0.16) * Hm:
                                        dh_g = math.hypot(dx_g, dy_g)
                                        r_cyl = g_margin * (1.0 if j == 3 else 0.88) * stand_gain
                                        if dh_g < r_cyl:
                                            nxy = Vector((dx_g, dy_g, 0.0)).normalized() if dh_g > 1e-5 else out_xy
                                            if nxy.dot(out_xy) < 0.25:
                                                nxy = (nxy - out_xy * nxy.dot(out_xy) + out_xy * 0.50).normalized()
                                            p.x += nxy.x * ((r_cyl - dh_g) * 0.92)
                                            p.y += nxy.y * ((r_cyl - dh_g) * 0.92)
                                    gv = Vector((gp.x - c_xy.x, gp.y - c_xy.y, 0.0))
                                    gr = gv.length
                                    if gr > 1e-5:
                                        g_dir = gv / gr
                                        da = math.acos(max(-1.0, min(1.0, out_xy.dot(g_dir))))
                                        if da < da_max:
                                            w_sec = 1.0 if da <= da_full else (1.0 - _ramp(da - da_full, da_max - da_full))
                                            r_req = (gr + g_margin * stand_gain) / max(math.cos(min(da, da_full)), 0.86)
                                            r_min_k = r_req * j_frac * w_sec
                                            r_cur = (Vector((p.x, p.y, 0.0)) - c_xy).dot(out_xy)
                                            if r_cur < r_min_k:
                                                p = p + out_xy * ((r_min_k - r_cur) * 0.95)
                            if scales is not None and j == 3:
                                dx_tot = math.hypot(p.x - pos[k][0].x, p.y - pos[k][0].y)
                                L_need = math.hypot(dx_tot, max(0.12 * Hm, pos[k][0].z - z_want_k))
                                s_cap = 1.08 if is_stand_now else 1.22
                                s_need = min(s_cap, max(s_k, L_need / max(sum(seg_lens[k]), 1e-4)))
                                s_k = s_need
                                scales[k] = s_need
                        if p.z < z_fl:
                            p.z = z_fl
                        d_rest_seg = hdirs[k][j - 1].normalized()
                        u = p - parent_p
                        u = u.normalized() if u.length > 1e-6 else d_rest_seg
                        if d_rest_seg.angle(u) > max_cone_cur:
                            q_lim = d_rest_seg.rotation_difference(u)
                            u = Quaternion(q_lim.axis, max_cone_cur) @ d_rest_seg
                        pos[k][j] = parent_p + u * (seg_lens[k][j - 1] * s_k)
                    if k < n_robe and not is_stand_now:
                        s_k = scales[k] if scales is not None else 1.0
                        mid_l = 0.5 * (pos[k][1] + pos[k][3])
                        sag_in = (mid_l - pos[k][2]).dot(out_xy)
                        if sag_in > 0.004 * Hm:
                            pos[k][2] = pos[k][2] + out_xy * ((sag_in - 0.004 * Hm) * 0.60)
                            u2 = pos[k][2] - pos[k][1]
                            u2 = u2.normalized() if u2.length > 1e-6 else hdirs[k][1].normalized()
                            pos[k][2] = pos[k][1] + u2 * (seg_lens[k][1] * s_k)
                            u3 = pos[k][3] - pos[k][2]
                            u3 = u3.normalized() if u3.length > 1e-6 else hdirs[k][2].normalized()
                            pos[k][3] = pos[k][2] + u3 * (seg_lens[k][2] * s_k)

        def step_to(fi0, fi1):
            Mp0, Mp1 = pel_mats[fi0], pel_mats[fi1]
            c0, c1 = caps_per_fr[fi0], caps_per_fr[fi1]
            g0, g1 = guards_per_fr[fi0], guards_per_fr[fi1]
            ft0, ft1 = ft_sep_per_fr[fi0], ft_sep_per_fr[fi1]
            fwd_cur = fwd_per_fr[fi1]
            wind_acc = -fwd_cur * wind_mag
            for sub in range(1, substeps + 1):
                alpha = sub / substeps
                Mp = Mp0.lerp(Mp1, alpha)
                for k in range(n_tot):
                    pos[k][0] = Mp @ rest_in_pel[k][0]
                    vel[k][0] = Vector((0.0, 0.0, 0.0))
                if use_stand_sim:
                    gb, scales = _stand_state(Mp, ft0 * (1.0 - alpha) + ft1 * alpha)
                    hd_s = _stand_dirs(Mp)
                    if gb > 1e-4:
                        hd_g, _, _ = hang_dirs(Mp)
                        hdirs = [
                            [hd_s[k][j].lerp(hd_g[k][j], gb).normalized() * seg_lens[k][j] for j in range(len(seg_lens[k]))]
                            for k in range(n_tot)
                        ]
                    else:
                        hdirs = hd_s
                    w_up = 1.0
                else:
                    gb, scales = 0.0, (_gait_scales() if is_long_robe else None)
                    hdirs, w_up, _ = hang_dirs(Mp)
                grav_acc = grav_extra * w_up
                caps_sub = [(a0.lerp(a1, alpha), b0.lerp(b1, alpha)) for (a0, b0), (a1, b1) in zip(c0, c1)]
                guards_sub = [(p0.lerp(p1, alpha), r0) for (p0, r0), (p1, _) in zip(g0, g1)] if g0 else None
                vf_grid = [[Vector((0.0, 0.0, 0.0)) for _ in range(len(rest_in_pel[k]))] for k in range(n_tot)]
                pp_grid = [[pos[k][j].copy() for j in range(len(rest_in_pel[k]))] for k in range(n_tot)]
                for k in range(n_tot):
                    ns_k = len(all_names[k])
                    s_k = scales[k] if (scales is not None and k < n_robe) else 1.0
                    for j in range(1, ns_k + 1):
                        target = pos[k][j - 1] + hdirs[k][j - 1] * s_k
                        kj_stiff = stiff_base * (1.0 - 0.30 * (j / ns_k))
                        acc = grav_acc + wind_acc + (target - pos[k][j]) * kj_stiff
                        vf = (vel[k][j] + acc * dt) * math.exp(-damp * dt)
                        vf_grid[k][j] = vf
                        p_pr = pos[k][j] + vf * dt
                        pp_grid[k][j] = p_pr
                        pos[k][j] = p_pr.copy()
                project_constraints(Mp, caps_sub, hdirs, fwd_cur, gb=gb, scales=scales, guards_sub=guards_sub)
                for k in range(n_tot):
                    ns_k = len(all_names[k])
                    for j in range(1, ns_k + 1):
                        vf = vf_grid[k][j]
                        corr = pos[k][j] - pp_grid[k][j]
                        if corr.length > 1e-6:
                            nc = corr.normalized()
                            vn = vf.dot(nc)
                            vn_out = (vf - nc * min(0.0, vn)) * 0.90
                        else:
                            vn_out = vf
                        if vn_out.length > vmax:
                            vn_out = vn_out.normalized() * vmax
                        vel[k][j] = vn_out

        if is_loop:
            for _pass in range(3):
                for fi in range(n_frames):
                    step_to(fi, fi + 1)
            rec = [(f0, [[p.copy() for p in r] for r in pos])]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append((f0 + fi + 1, [[p.copy() for p in r] for r in pos]))
            b_blend = min(6, max(2, n_frames // 4))
            gap = [[rec[0][1][k][j] - rec[n_frames][1][k][j] for j in range(len(rest_in_pel[k]))] for k in range(n_tot)]
            for b_i in range(b_blend + 1):
                idx_f = n_frames - b_blend + b_i
                w = 0.5 * (1.0 - math.cos(math.pi * b_i / b_blend))
                for k in range(n_tot):
                    pos[k][0] = pel_mats[idx_f] @ rest_in_pel[k][0]
                    for j in range(1, len(rest_in_pel[k])):
                        pos[k][j] = rec[idx_f][1][k][j] + gap[k][j] * w
                if use_stand_sim:
                    gb_b, scales_b = _stand_state(pel_mats[idx_f], ft_sep_per_fr[idx_f])
                    hdirs_b = _stand_dirs(pel_mats[idx_f])
                else:
                    gb_b, scales_b = 0.0, (_gait_scales() if is_long_robe else None)
                    hdirs_b, _, _ = hang_dirs(pel_mats[idx_f])
                project_constraints(pel_mats[idx_f], caps_per_fr[idx_f], hdirs_b, fwd_per_fr[idx_f], gb=gb_b, scales=scales_b, guards_sub=guards_per_fr[idx_f])
                rec[idx_f] = (f0 + idx_f, [[p.copy() for p in r] for r in pos])
            rec[n_frames] = (f1, [[p.copy() for p in r] for r in rec[0][1]])
        else:
            for _ in range(16):
                step_to(0, 0)
            rec = [(f0, [[p.copy() for p in r] for r in pos])]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append((f0 + fi + 1, [[p.copy() for p in r] for r in pos]))

        pq = {}
        frame_rec = [(fr, grid, pq) for fr, grid in rec]
        _bake_chain_keys(
            arm, rest_local, rel_local, rest_in_pel, pel_rest_w, all_names, pel_mats, frame_rec,
            gather_seg_lens=(seg_lens if is_long_robe else None),
            key_loc=is_long_robe,
        )


def main():
    in_path, out_path = sys.argv[sys.argv.index('--') + 1:][:2]
    char_id = os.environ.get('CHAR') or os.path.basename(in_path).split('_')[0].lower()
    gcfg = GARMENTS[char_id]
    if gcfg.get('locked'):
        print(f'SKIPPED add_cloth: {char_id} is locked in garments.json')
        sys.exit(0)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=in_path)

    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    meshes = [
        o for o in bpy.data.objects
        if o.type == 'MESH' and (o.parent == arm or any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers))
    ]
    body = bpy.data.objects.get('body') or meshes[0]

    for act in bpy.data.actions:
        act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = None
    for tr in list(arm.animation_data.nla_tracks):
        arm.animation_data.nla_tracks.remove(tr)
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()

    bm = body.matrix_world
    Vw = np.array([tuple(bm @ v.co) for v in body.data.vertices])
    zmin = float(Vw[:, 2].min())
    Hm = float(Vw[:, 2].max() - zmin)
    ctx = _common_setup(body, arm, Vw)

    if gcfg['legs'] == 'trousers':
        _rig_trousers_upper(arm, body, Vw, zmin, Hm, gcfg, ctx)
    elif gcfg['legs'] in ('long_robe', 'dress_short'):
        _rig_robe_or_dress(arm, body, Vw, zmin, Hm, gcfg, ctx)
    else:
        raise ValueError(f'Unsupported legs category for {char_id}: {gcfg["legs"]}')

    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()

    robe_boot_verts = _prepare_long_robe_mesh(arm, body, gcfg) if gcfg['legs'] == 'long_robe' else set()

    # Unify vertex weights across coincident UV-seam duplicates (keeping boot vs robe pinch splits distinct)
    bm_u = body.matrix_world
    vg_u = body.vertex_groups
    seam_buckets = {}
    for v_u in body.data.vertices:
        pw_u = bm_u @ v_u.co
        cid = 1 if v_u.index in robe_boot_verts else 0
        key_u = (cid, int(round(pw_u.x * 10000)), int(round(pw_u.y * 10000)), int(round(pw_u.z * 10000)))
        seam_buckets.setdefault(key_u, []).append(v_u.index)
    seam_unified = 0
    for vis_u in seam_buckets.values():
        if len(vis_u) < 2:
            continue
        w_sum = {}
        for vi_u in vis_u:
            for e in body.data.vertices[vi_u].groups:
                if e.weight > 1e-5:
                    w_sum[e.group] = w_sum.get(e.group, 0.0) + e.weight
        if not w_sum:
            continue
        top4 = sorted([(w / len(vis_u), g) for g, w in w_sum.items() if w / len(vis_u) > 1e-4], reverse=True)[:4]
        if not top4:
            continue
        sw_u = sum(w for w, _ in top4)
        for vi_u in vis_u:
            v_obj = body.data.vertices[vi_u]
            cur_gs = [e.group for e in v_obj.groups]
            for gg in cur_gs:
                vg_u[gg].remove([vi_u])
            for w_v, gg in top4:
                vg_u[gg].add([vi_u], w_v / sw_u, 'REPLACE')
        seam_unified += len(vis_u)
    print('seam weights unified:', seam_unified, 'vertices')

    arm.data.pose_position = 'POSE'
    bpy.context.view_layer.update()

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in (arm, *meshes):
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm

    res = bpy.ops.export_scene.gltf(
        filepath=out_path,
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
    print('exported:', out_path, res, 'total bones:', len(arm.data.bones))


if __name__ == '__main__':
    main()
