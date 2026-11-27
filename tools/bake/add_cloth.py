# Add baked cloth bone chains (`cloth_*`, <= 30 extra bones) and Verlet/PBD cloth simulation with leg-capsule collision
# to an already-rigged party-skeleton GLB, leaving all 65 standard bones' rest transforms and clip tracks unchanged.
# Usage:
#   "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/bake/add_cloth.py -- IN_rigged.glb OUT_cloth.glb
import math
import os
import sys
import bpy
import numpy as np
from mathutils import Quaternion, Vector


LOOP_CLIPS = {'idle', 'idle_relaxed', 'walk', 'run', 'sprint', 'block'}
GAIT_WIND = {'walk': 0.25, 'run': 0.70, 'sprint': 1.15}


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


def _detect_cloth(body, arm, Vw, zmin, Hm):
    M = arm.matrix_world
    TB = arm.data.bones
    zh = (M @ TB['thigh_l'].head_local).z
    zk = (M @ TB['calf_l'].head_local).z
    za = (M @ TB['foot_l'].head_local).z

    vg = body.vertex_groups
    gid = {g.name: g.index for g in vg}
    pel_gi = gid.get('pelvis')
    arm_g = {
        gid[n] for n in gid
        if n.startswith(('clavicle_', 'upperarm_', 'lowerarm_', 'hand_', 'thumb_', 'index_', 'middle_', 'ring_', 'pinky_'))
    }
    leg_segs = [
        (M @ TB['thigh_l'].head_local, M @ TB['thigh_l'].tail_local),
        (M @ TB['thigh_r'].head_local, M @ TB['thigh_r'].tail_local),
        (M @ TB['calf_l'].head_local,  M @ TB['calf_l'].tail_local),
        (M @ TB['calf_r'].head_local,  M @ TB['calf_r'].tail_local),
    ]
    non_arm = [
        i for i, v in enumerate(body.data.vertices)
        if sum(e.weight for e in v.groups if e.group in arm_g) < 0.15
    ]

    below_k_far = 0
    below_k_med = 0
    for i in non_arm:
        if za + 0.03 * Hm < Vw[i, 2] < zk:
            pt = Vector(tuple(Vw[i]))
            d = min((pt - _seg_closest(pt, a, b)[0]).length for a, b in leg_segs)
            if d > 0.075 * Hm:
                below_k_far += 1
            if abs(pt.x) < 0.045 * Hm and d > 0.050 * Hm:
                below_k_med += 1
    is_robe = (below_k_far > 600 and below_k_med > 250)
    z_top = zh - 0.045 * Hm
    step_z = 0.02 * Hm
    if is_robe:
        # Scan upward from ankles so knee-length dresses (Farmgirl) stop at their real hem and never grab stockings
        z_lo_lim = za + 0.025 * Hm
        zq = za + 0.025 * Hm
        while zq <= zh - 0.12 * Hm:
            far_b = [
                i for i in non_arm
                if zq <= Vw[i, 2] < zq + step_z
                and min((Vector(tuple(Vw[i])) - _seg_closest(Vector(tuple(Vw[i])), a, b)[0]).length for a, b in leg_segs) > 0.072 * Hm
            ]
            if len(far_b) >= 35:
                z_lo_lim = zq
                break
            zq += step_z
        full_robe = z_lo_lim < za + 0.075 * Hm
    else:
        # Find where the tunic/coat hem actually ends above the knee (so trousers below the hem are never pulled)
        full_robe = False
        z_lo_lim = z_top - 0.06 * Hm
        zq = z_top - step_z
        while zq >= zk - 0.01 * Hm:
            far_b = [
                i for i in non_arm
                if zq <= Vw[i, 2] < zq + step_z
                and min((Vector(tuple(Vw[i])) - _seg_closest(Vector(tuple(Vw[i])), a, b)[0]).length for a, b in leg_segs) > 0.068 * Hm
            ]
            if len(far_b) >= 25:
                z_lo_lim = zq
            else:
                break
            zq -= step_z

    cloth_eval_idx = [
        i for i in non_arm
        if z_lo_lim < Vw[i, 2] < z_top
        and min((Vector(tuple(Vw[i])) - _seg_closest(Vector(tuple(Vw[i])), a, b)[0]).length for a, b in leg_segs) > 0.058 * Hm
    ]
    return is_robe, full_robe, z_top, z_lo_lim, zh, zk, za, leg_segs, non_arm, cloth_eval_idx


def _build_chains_and_weights(arm, body, Vw, Hm, is_robe, full_robe, z_top, z_lo_lim, zh, zk, za, leg_segs, non_arm, cloth_eval_idx):
    M = arm.matrix_world
    IW = M.inverted()
    TB = arm.data.bones
    pel_y = (M @ TB['pelvis'].head_local).y

    def center_at_z(zq):
        pts = Vw[[i for i in non_arm if abs(Vw[i, 2] - zq) < 0.035 * Hm]]
        if len(pts) >= 12:
            cx = 0.5 * (float(np.percentile(pts[:, 0], 5)) + float(np.percentile(pts[:, 0], 95)))
            cy = 0.5 * (float(np.percentile(pts[:, 1], 5)) + float(np.percentile(pts[:, 1], 95)))
            return Vector((cx, cy))
        return Vector((0.0, pel_y))

    n_chain = 10 if is_robe else 8
    n_seg = 3 if (is_robe or (z_top - z_lo_lim) > 0.13 * Hm) else 2
    if n_chain * n_seg > 30:
        n_chain = 8  # keeps extra bones <= 24 (<= 30 budget even with optional cloak)

    c_mid = center_at_z(0.5 * (z_top + z_lo_lim))
    thetas = [k * (2.0 * math.pi / n_chain) for k in range(n_chain)]
    u_dirs = [Vector((math.sin(th), -math.cos(th), 0.0)) for th in thetas]

    raw_zbot = []
    for k, th in enumerate(thetas):
        zs_k = [
            Vw[i, 2] for i in cloth_eval_idx
            if abs(((math.atan2(Vw[i, 0] - c_mid.x, -(Vw[i, 1] - c_mid.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < (math.pi / n_chain) * 1.3
        ]
        raw_zbot.append(float(np.percentile(zs_k, 5)) if len(zs_k) >= 6 else ((z_lo_lim + 0.02 * Hm) if is_robe else (zk + 0.08 * Hm)))
    z_bots = [
        max(z_lo_lim, min(z_top - 0.08 * Hm, 0.25 * raw_zbot[(k - 1) % n_chain] + 0.5 * raw_zbot[k] + 0.25 * raw_zbot[(k + 1) % n_chain]))
        for k in range(n_chain)
    ]

    pts_chain = []
    for k, th in enumerate(thetas):
        uk = u_dirs[k]
        zb = z_bots[k]
        chain_pts = []
        prev_r = 0.09 * Hm
        for j in range(n_seg + 1):
            zj = z_top + (zb - z_top) * (j / n_seg)
            cz = center_at_z(zj)
            rs = [
                math.hypot(Vw[i, 0] - cz.x, Vw[i, 1] - cz.y) for i in non_arm
                if abs(Vw[i, 2] - zj) < 0.035 * Hm
                and abs(((math.atan2(Vw[i, 0] - cz.x, -(Vw[i, 1] - cz.y)) - th + math.pi) % (2.0 * math.pi)) - math.pi) < (math.pi / n_chain) * 1.2
            ]
            rj = max(float(np.percentile(rs, 92)) * 1.02 if len(rs) >= 5 else prev_r, 0.075 * Hm)
            prev_r = rj
            chain_pts.append(Vector((cz.x + uk.x * rj, cz.y + uk.y * rj, zj)))
        pts_chain.append(chain_pts)

    for o in bpy.context.selected_objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    cloth_names = []
    for k in range(n_chain):
        uk = u_dirs[k]
        for j in range(n_seg):
            bn = f'cloth_skirt_{k}_{j}'
            b = eb.new(bn)
            b.head = IW @ pts_chain[k][j]
            b.tail = IW @ pts_chain[k][j + 1]
            b.parent = eb['pelvis'] if j == 0 else eb[f'cloth_skirt_{k}_{j - 1}']
            b.use_connect = (j > 0)
            b.use_deform = True
            b.align_roll(IW.to_3x3() @ uk)
            cloth_names.append(bn)
    bpy.ops.object.mode_set(mode='OBJECT')

    vg = body.vertex_groups
    for bn in cloth_names:
        if vg.get(bn) is None:
            vg.new(name=bn)
    gid = {g.name: g.index for g in vg}
    lower_set = {
        gid[n] for n in ('pelvis', 'root', 'thigh_l', 'thigh_r', 'calf_l', 'calf_r', 'foot_l', 'foot_r', 'ball_l', 'ball_r')
        if n in gid
    }
    foot_set = {gid[n] for n in ('foot_l', 'foot_r', 'ball_l', 'ball_r') if n in gid}
    pel_gi = gid['pelvis']

    z_grid = np.linspace(z_lo_lim - 0.02 * Hm, z_top + 0.02 * Hm, 16)
    c_grid = [center_at_z(float(zg)) for zg in z_grid]

    def fast_center(zq):
        idx = min(len(z_grid) - 1, max(0, int(round((zq - z_grid[0]) / max(z_grid[-1] - z_grid[0], 1e-5) * (len(z_grid) - 1)))))
        return c_grid[idx]

    eff_map = {}
    ws_map = {}
    for i in non_arm:
        co = Vector(tuple(Vw[i]))
        if not (z_lo_lim <= co.z < z_top):
            continue
        ws = {e.group: e.weight for e in body.data.vertices[i].groups if e.weight > 1e-5}
        if sum(w for g, w in ws.items() if g in lower_set) < 0.4:
            continue
        if sum(w for g, w in ws.items() if g in foot_set) > (0.42 if full_robe else 0.12):
            continue
        d_leg = min((co - _seg_closest(co, a, b)[0]).length for a, b in leg_segs)
        if is_robe and full_robe:
            # Long robes (Pug, Patrus, Farmwife): smooth fade above boot cuffs, shielding inner ankle/boot verts
            ankle_fade = min(1.0, max(0.0, (co.z - (z_lo_lim + 0.004 * Hm)) / (0.028 * Hm)))
            boot_clr = min(1.0, max(0.0, (d_leg - 0.045 * Hm) / (0.018 * Hm)))
            c_share = ankle_fade * ((0.25 + 0.75 * boot_clr) if co.z < z_lo_lim + 0.045 * Hm else 1.0)
        elif is_robe:
            # Shorter knee-length dress (Farmgirl): keep calves/stockings inside skirt 100% on leg bones
            hem_fade = min(1.0, max(0.0, (co.z - z_lo_lim) / (0.025 * Hm)))
            c_share = hem_fade * min(1.0, max(0.0, (d_leg - 0.052 * Hm) / (0.042 * Hm)))
        else:
            # Tunics/coats: preserve tight trousers/buttocks; smooth fade into coat tails so inner hem never splits across a knee
            w_pel = ws.get(pel_gi, 0.0)
            c_share = min(1.0, max(0.0, (d_leg - 0.060 * Hm) / (0.024 * Hm))) * min(1.0, (w_pel + 0.06) / 0.22)
        if c_share <= 0.01:
            continue
        belt_fade = min(1.0, max(0.0, (z_top - co.z) / (0.040 * Hm)))
        eff = c_share * belt_fade
        if eff > 0.01:
            eff_map[i] = eff
            ws_map[i] = ws

    # Topological 1-ring smoothing of eff across adjacent cloth-band vertices prevents sharp tearing cliffs on hems/split coats
    adj = [[] for _ in range(len(Vw))]
    for poly in body.data.polygons:
        vs = list(poly.vertices)
        for a_v, b_v in zip(vs, vs[1:] + vs[:1]):
            if b_v not in adj[a_v]:
                adj[a_v].append(b_v)
            if a_v not in adj[b_v]:
                adj[b_v].append(a_v)
    if eff_map:
        cand_set = {i for i in non_arm if z_lo_lim - 0.015 * Hm <= Vw[i, 2] < z_top + 0.015 * Hm}
        n_smooth = 4 if (is_robe and not full_robe) else 2
        for _ in range(n_smooth):
            nxt = dict(eff_map)
            for i in cand_set:
                nbs = [eff_map.get(j, 0.0) for j in adj[i] if j in cand_set]
                if nbs:
                    sm_e = 0.55 * eff_map.get(i, 0.0) + 0.45 * (sum(nbs) / len(nbs))
                    if sm_e > 0.02:
                        nxt[i] = sm_e
            eff_map = nxt
        max_fw = 0.42 if full_robe else 0.15
        for i in list(eff_map):
            if i not in ws_map:
                ws = {e.group: e.weight for e in body.data.vertices[i].groups if e.weight > 1e-5}
                if sum(w for g, w in ws.items() if g in lower_set) >= 0.4 and sum(w for g, w in ws.items() if g in foot_set) <= max_fw:
                    ws_map[i] = ws
                else:
                    eff_map.pop(i, None)

    reweighted = 0
    for i, eff in eff_map.items():
        if eff <= 0.01 or i not in ws_map:
            continue
        co = Vector(tuple(Vw[i]))
        ws = dict(ws_map[i])
        cz = fast_center(co.z)
        ang = math.atan2(co.x - cz.x, -(co.y - cz.y))
        if ang < 0.0:
            ang += 2.0 * math.pi
        fk = ang / (2.0 * math.pi / n_chain)
        k0 = int(math.floor(fk)) % n_chain
        k1 = (k0 + 1) % n_chain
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

        c_tot = 0.0
        for g in list(ws):
            if g in lower_set:
                take = ws[g] * eff
                c_tot += take
                ws[g] -= take
        for kk, wk in ((k0, wk0), (k1, wk1)):
            if wk < 1e-4:
                continue
            if j0 == j1 or wj1 < 1e-4:
                gi = gid[f'cloth_skirt_{kk}_{j0}']
                ws[gi] = ws.get(gi, 0.0) + c_tot * wk
            else:
                gi0 = gid[f'cloth_skirt_{kk}_{j0}']
                gi1 = gid[f'cloth_skirt_{kk}_{j1}']
                ws[gi0] = ws.get(gi0, 0.0) + c_tot * wk * wj0
                ws[gi1] = ws.get(gi1, 0.0) + c_tot * wk * wj1
        top4 = sorted([(w, g) for g, w in ws.items() if w > 1e-4], reverse=True)[:4]
        sw = sum(w for w, _ in top4)
        for g in [e.group for e in body.data.vertices[i].groups]:
            vg[g].remove([i])
        for w, g in top4:
            vg[g].add([i], w / sw, 'REPLACE')
        reweighted += 1

    print(f'cloth bones: {len(cloth_names)} (robe={is_robe}, full={full_robe}, n_chain={n_chain}, n_seg={n_seg}), reweighted={reweighted}')
    return n_chain, n_seg, u_dirs, pts_chain, cloth_names


def _simulate_and_bake_clips(arm, Vw, Hm, is_robe, leg_segs, n_chain, n_seg, u_dirs, pts_chain, cloth_names):
    M = arm.matrix_world
    IW = M.inverted()
    TB = arm.data.bones
    zmin = float(Vw[:, 2].min())

    # Tapered anatomical capsules: sleek knee (no pad bulge), sufficient coat/boot heel clearance
    if is_robe:
        th_ra, th_rb = 0.058 * Hm, 0.048 * Hm
        ca_ra, ca_rb = 0.048 * Hm, 0.042 * Hm
    else:
        th_ra, th_rb = 0.068 * Hm, 0.058 * Hm
        ca_ra, ca_rb = 0.048 * Hm, 0.039 * Hm
    rest_caps = [
        (leg_segs[0][0].lerp(leg_segs[0][1], 0.12), leg_segs[0][1], th_ra, th_rb),
        (leg_segs[1][0].lerp(leg_segs[1][1], 0.12), leg_segs[1][1], th_ra, th_rb),
        (leg_segs[2][0], leg_segs[2][1].lerp(leg_segs[2][0], 0.10), ca_ra, ca_rb),
        (leg_segs[3][0], leg_segs[3][1].lerp(leg_segs[3][0], 0.10), ca_ra, ca_rb),
    ]
    cap_radii = [(ra, rb) for _, _, ra, rb in rest_caps]
    node_rcoll = np.zeros((n_chain, n_seg + 1, 4))
    mid_rcoll = np.zeros((n_chain, n_seg + 1, 4))
    for k in range(n_chain):
        for j in range(1, n_seg + 1):
            p_n = pts_chain[k][j]
            p_m = 0.5 * (pts_chain[k][j - 1] + pts_chain[k][j])
            for ci_c, (ca, cb, ra, rb) in enumerate(rest_caps):
                qn, kn = _seg_closest(p_n, ca, cb)
                dn = (p_n - qn).length
                rc_n = ra * (1.0 - kn) + rb * kn
                node_rcoll[k, j, ci_c] = max(0.0, min(dn - 0.002 * Hm, rc_n))
                if j >= 2:
                    qm, km = _seg_closest(p_m, ca, cb)
                    dm = (p_m - qm).length
                    rc_m = ra * (1.0 - km) + rb * km
                    mid_rcoll[k, j, ci_c] = max(0.0, min(dm - 0.002 * Hm, rc_m))

    rest_local = {n: TB[n].matrix_local.copy() for n in cloth_names}
    rel_local = {n: TB[n].parent.matrix_local.inverted() @ TB[n].matrix_local for n in cloth_names}
    pel_rest_w = M @ TB['pelvis'].matrix_local
    pel_rest_inv = pel_rest_w.inverted()
    rest_in_pel = [[pel_rest_inv @ pts_chain[k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
    rest_w_vecs = [[pts_chain[k][j] - pts_chain[k][j - 1] for j in range(1, n_seg + 1)] for k in range(n_chain)]
    seg_lens = [[v.length for v in row] for row in rest_w_vecs]
    weft_d0 = [[(pts_chain[(k + 1) % n_chain][j] - pts_chain[k][j]).length for j in range(n_seg + 1)] for k in range(n_chain)]

    arm.data.pose_position = 'POSE'
    if arm.animation_data is None:
        arm.animation_data_create()
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
    sc = bpy.context.scene
    max_cone = math.radians(65.0 if is_robe else 58.0)

    def hang_dirs(Mp):
        r_pel_delta = Mp.to_3x3() @ pel_rest_inv.to_3x3()
        fw = r_pel_delta @ Vector((0.0, -1.0, 0.0))
        fw_xy = Vector((fw.x, fw.y, 0.0))
        yaw = math.atan2(fw_xy.x, -fw_xy.y) if fw_xy.length > 1e-6 else 0.0
        cos_y, sin_y = math.cos(yaw), math.sin(yaw)
        up_z = (r_pel_delta @ Vector((0.0, 0.0, 1.0))).z
        w_up = min(1.0, max(0.0, (up_z - 0.35) / 0.45))
        dirs = []
        for k in range(n_chain):
            row = []
            for j_idx in range(n_seg):
                vr = rest_w_vecs[k][j_idx]
                vyaw = Vector((cos_y * vr.x - sin_y * vr.y, sin_y * vr.x + cos_y * vr.y, vr.z))
                vpel = r_pel_delta @ vr
                vd = (vpel.lerp(vyaw, w_up)).normalized() * seg_lens[k][j_idx]
                row.append(vd)
            dirs.append(row)
        return dirs, w_up, yaw

    for act in sorted(bpy.data.actions, key=lambda a: a.name):
        cname = _clip_base(act.name)
        is_loop = cname in LOOP_CLIPS
        arm.animation_data.action = act
        if hasattr(arm.animation_data, 'action_slot') and act.slots:
            arm.animation_data.action_slot = act.slots[0]
        f0, f1 = (int(round(x)) for x in act.frame_range)
        n_frames = f1 - f0

        pel_mats = []
        caps_per_fr = []
        fwd_per_fr = []
        for fr in range(f0, f1 + 1):
            sc.frame_set(fr)
            bpy.context.view_layer.update()
            pel_mats.append((M @ arm.pose.bones['pelvis'].matrix).copy())
            r_root = (M.to_3x3() @ arm.pose.bones['root'].matrix.to_3x3()).normalized()
            fw = r_root @ Vector((0.0, -1.0, 0.0))
            fw.z = 0.0
            fwd_per_fr.append(fw.normalized() if fw.length > 1e-6 else Vector((0.0, -1.0, 0.0)))
            th_l_h = M @ arm.pose.bones['thigh_l'].head
            th_l_t = M @ arm.pose.bones['thigh_l'].tail
            th_r_h = M @ arm.pose.bones['thigh_r'].head
            th_r_t = M @ arm.pose.bones['thigh_r'].tail
            ca_l_h = M @ arm.pose.bones['calf_l'].head
            ca_l_t = M @ arm.pose.bones['calf_l'].tail
            ca_r_h = M @ arm.pose.bones['calf_r'].head
            ca_r_t = M @ arm.pose.bones['calf_r'].tail
            caps_per_fr.append([
                (th_l_h.lerp(th_l_t, 0.12), th_l_t),
                (th_r_h.lerp(th_r_t, 0.12), th_r_t),
                (ca_l_h, ca_l_t.lerp(ca_l_h, 0.10)),
                (ca_r_h, ca_r_t.lerp(ca_r_h, 0.10)),
            ])

        pos = [[pel_mats[0] @ rest_in_pel[k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
        vel = [[Vector((0.0, 0.0, 0.0)) for _ in range(n_seg + 1)] for _ in range(n_chain)]
        dt_frame = 1.0 / 24.0
        substeps = 8
        dt = dt_frame / substeps
        wind_mag = GAIT_WIND.get(cname, 0.0)
        stiff_base = 8.0 if is_robe else 16.0
        damp = 9.0 if is_robe else 12.0
        grav_extra = Vector((0.0, 0.0, -9.81)) * (0.35 if is_robe else 0.20)
        vmax = 1.6 * Hm

        def project_constraints(Mp, caps_sub, hdirs):
            for _it in range(5):
                # Circumferential weft smoothing
                for j in range(1, n_seg + 1):
                    for k in range(n_chain):
                        kn = (k + 1) % n_chain
                        d = pos[kn][j] - pos[k][j]
                        l_cur = d.length
                        l0 = weft_d0[k][j]
                        if l_cur < 0.86 * l0 and l_cur > 1e-6:
                            corr = d * ((0.86 * l0 - l_cur) / l_cur * 0.38)
                            pos[k][j] -= corr
                            pos[kn][j] += corr
                        elif l_cur > 1.15 * l0:
                            corr = d * ((l_cur - 1.15 * l0) / l_cur * 0.38)
                            pos[k][j] += corr
                            pos[kn][j] -= corr
                for k in range(n_chain):
                    out_dir = Mp.to_3x3() @ (pel_rest_inv.to_3x3() @ u_dirs[k])
                    out_xy = Vector((out_dir.x, out_dir.y, 0.0))
                    if out_xy.length > 1e-6:
                        out_xy.normalize()
                    for j in range(1, n_seg + 1):
                        parent_p = pos[k][j - 1]
                        p = pos[k][j]
                        p_col_start = p.copy()
                        for ci_c, (ca, cb) in enumerate(caps_sub):
                            rc_n = node_rcoll[k, j, ci_c]
                            if rc_n > 0.0:
                                q, _ = _seg_closest(p, ca, cb)
                                diff = p - q
                                dist = diff.length
                                if dist < rc_n:
                                    nrm = diff.normalized() if dist > 1e-5 else out_xy
                                    if nrm.dot(out_xy) < 0.0:
                                        nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.30).normalized()
                                    p = p + nrm * ((rc_n - dist) * 0.55)
                            rc_m = mid_rcoll[k, j, ci_c]
                            if rc_m > 0.0:
                                pm = 0.5 * (parent_p + p)
                                qm, _ = _seg_closest(pm, ca, cb)
                                diffm = pm - qm
                                distm = diffm.length
                                if distm < rc_m:
                                    nrm = diffm.normalized() if distm > 1e-5 else out_xy
                                    if nrm.dot(out_xy) < 0.0:
                                        nrm = (nrm - out_xy * nrm.dot(out_xy) + out_xy * 0.30).normalized()
                                    p = p + nrm * ((rc_m - distm) * 0.45)
                        col_d = p - p_col_start
                        if col_d.length > 0.012 * Hm:
                            p = p_col_start + col_d.normalized() * (0.012 * Hm)
                        if p.z < zmin + 0.015 * Hm:
                            p.z = zmin + 0.015 * Hm
                        d_rest_seg = hdirs[k][j - 1].normalized()
                        u = p - parent_p
                        u = u.normalized() if u.length > 1e-6 else d_rest_seg
                        ang = d_rest_seg.angle(u)
                        if ang > max_cone:
                            q_lim = d_rest_seg.rotation_difference(u)
                            u = Quaternion(q_lim.axis, max_cone) @ d_rest_seg
                        pos[k][j] = parent_p + u * seg_lens[k][j - 1]

        def step_to(fi0, fi1):
            Mp0 = pel_mats[fi0]
            Mp1 = pel_mats[fi1]
            c0 = caps_per_fr[fi0]
            c1 = caps_per_fr[fi1]
            wind_acc = -fwd_per_fr[fi1] * wind_mag
            for sub in range(1, substeps + 1):
                alpha = sub / substeps
                Mp = Mp0.lerp(Mp1, alpha)
                hdirs, w_up, _ = hang_dirs(Mp)
                grav_acc = grav_extra * w_up
                caps_sub = [(a0.lerp(a1, alpha), b0.lerp(b1, alpha)) for (a0, b0), (a1, b1) in zip(c0, c1)]
                vf_grid = [[Vector((0.0, 0.0, 0.0)) for _ in range(n_seg + 1)] for _ in range(n_chain)]
                pp_grid = [[pos[k][j].copy() for j in range(n_seg + 1)] for k in range(n_chain)]
                for k in range(n_chain):
                    pos[k][0] = Mp @ rest_in_pel[k][0]
                    vel[k][0] = Vector((0.0, 0.0, 0.0))
                    pp_grid[k][0] = pos[k][0].copy()
                    for j in range(1, n_seg + 1):
                        target = pos[k][j - 1] + hdirs[k][j - 1]
                        kj_stiff = stiff_base * (1.0 - 0.35 * (j / n_seg))
                        acc = grav_acc + wind_acc + (target - pos[k][j]) * kj_stiff
                        vf = (vel[k][j] + acc * dt) * math.exp(-damp * dt)
                        vf_grid[k][j] = vf
                        p_pr = pos[k][j] + vf * dt
                        pp_grid[k][j] = p_pr
                        pos[k][j] = p_pr.copy()
                project_constraints(Mp, caps_sub, hdirs)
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
            rec = [[[p.copy() for p in r] for r in pos]]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append([[p.copy() for p in r] for r in pos])
            b_blend = min(6, max(2, n_frames // 4))
            gap = [[rec[0][k][j] - rec[n_frames][k][j] for j in range(n_seg + 1)] for k in range(n_chain)]
            for b_i in range(b_blend + 1):
                idx_f = n_frames - b_blend + b_i
                w = 0.5 * (1.0 - math.cos(math.pi * b_i / b_blend))
                for k in range(n_chain):
                    pos[k][0] = pel_mats[idx_f] @ rest_in_pel[k][0]
                    for j in range(1, n_seg + 1):
                        pos[k][j] = rec[idx_f][k][j] + gap[k][j] * w
                hdirs_b, _, _ = hang_dirs(pel_mats[idx_f])
                project_constraints(pel_mats[idx_f], caps_per_fr[idx_f], hdirs_b)
                rec[idx_f] = [[p.copy() for p in r] for r in pos]
            rec[n_frames] = [[p.copy() for p in r] for r in rec[0]]
        else:
            for _ in range(16):
                step_to(0, 0)
            rec = [[[p.copy() for p in r] for r in pos]]
            for fi in range(n_frames):
                step_to(fi, fi + 1)
                rec.append([[p.copy() for p in r] for r in pos])

        prev_q = {}
        for fi, fr in enumerate(range(f0, f1 + 1)):
            Mp = pel_mats[fi]
            d_pel = Mp.to_3x3() @ pel_rest_w.to_3x3().inverted()
            pp = IW @ Mp
            for k in range(n_chain):
                p_cur = pp
                for j in range(n_seg):
                    bn = f'cloth_skirt_{k}_{j}'
                    d_rest = (Mp @ rest_in_pel[k][j + 1] - Mp @ rest_in_pel[k][j]).normalized()
                    d_sim = (rec[fi][k][j + 1] - rec[fi][k][j]).normalized()
                    q_sw = d_rest.rotation_difference(d_sim)
                    rw_t = q_sw.to_matrix() @ d_pel @ (M.to_3x3() @ rest_local[bn].to_3x3())
                    ra_t = IW.to_3x3() @ rw_t
                    r_loc = (p_cur.to_3x3() @ rel_local[bn].to_3x3()).inverted() @ ra_t
                    q = r_loc.to_quaternion()
                    if bn in prev_q and prev_q[bn].dot(q) < 0.0:
                        q.negate()
                    prev_q[bn] = q
                    pb = arm.pose.bones[bn]
                    pb.rotation_quaternion = q
                    pb.keyframe_insert('rotation_quaternion', frame=fr, group=bn)
                    p_cur = p_cur @ rel_local[bn] @ r_loc.to_4x4()


def main():
    in_path, out_path = sys.argv[sys.argv.index('--') + 1:][:2]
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

    is_robe, full_robe, z_top, z_lo_lim, zh, zk, za, leg_segs, non_arm, cloth_eval_idx = _detect_cloth(body, arm, Vw, zmin, Hm)
    n_chain, n_seg, u_dirs, pts_chain, cloth_names = _build_chains_and_weights(
        arm, body, Vw, Hm, is_robe, full_robe, z_top, z_lo_lim, zh, zk, za, leg_segs, non_arm, cloth_eval_idx
    )
    _simulate_and_bake_clips(arm, Vw, Hm, is_robe, leg_segs, n_chain, n_seg, u_dirs, pts_chain, cloth_names)

    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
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
        export_image_format='WEBP',
        export_image_quality=90,
        export_yup=True,
        export_draco_mesh_compression_enable=True,
    )
    print('exported:', out_path, res, 'total bones:', len(arm.data.bones))


if __name__ == '__main__':
    main()
