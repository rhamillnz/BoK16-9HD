# Rig a baked humanoid Pixal3D creature (troll, goblin, rusalki) onto ISOBaK's 65-bone humanoid skeleton
# and carry over all clips from the corresponding ISOBaK creature GLB (tro.glb, gob.glb, rus.glb).
# Adapted from tools/bake/fit_party.py with per-creature anatomical presets so hunched/long-armed
# creatures (goblin), broad/hump-backed creatures (troll), and long-dress creatures (rusalki) rig
# accurately without altering tools/bake/fit_party.py or party characters.
#
# Usage:
#   blender -b --factory-startup --python-exit-code 1 -P tools/bake/fit_creature.py -- \
#       REF.glb MESH.glb OUT.glb --preset <troll|goblin|rusalki>

import heapq
import math
import os
import re
import sys
from collections import deque

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.geometry import intersect_point_line
from mathutils.kdtree import KDTree

PRESETS = {
    'troll': {
        'legs': 'trousers',
        'hem': 0.46,
        'belt': 0.48,
        'posture': 0.85,
        'crouch': 0.85,
        'auto_neck': False,
        'pelvis_z': 0.50,
        'spine_zs': (0.57, 0.65, 0.73),
        'neck_z': 0.81,
        'head_z': 0.86,
        'head_tail_z': 0.99,
        'fsh': 0.76,
        'sh_x': 0.20,
        'clav_x': 0.035,
        'hip_x': 0.115,
        'hip_z': 0.47,
        'knee_z': 0.27,
        'ankle_z': 0.065,
        'leg_x_min': 0.08,
        'leg_x_max': 0.28,
        'knee_x_max': 0.28,
        'knee_search_r': 0.13,
        'force_knee_front': False,
        'near_leg_r': 0.16,
        'crotch_lo': 0.24,
        'crotch_hi': 0.48,
        'loincloth_blend': True,
        'arm_tip_mode': 'max_dist',
        'arm_x_margin': 0.04,
        'arm_x_min_tip': 0.30,
        'arm_cut_margin': 0.01,
        'arm_z_min': 0.28,
        'arm_tube_r': 0.14,
        'arm_x_min_slice': 0.0,
        'elbow_k': 0.41,
        'wrist_k': 0.77,
        'debleed_d': 0.145,
        'torso_y_pcts': (10, 90),
        'head_y_pcts': (10, 55),
        'head_x_band': 0.14,
        'face_x_band': 0.14,
        'face_rad': 0.15,
        'face_beard': True,
    },
    'goblin': {
        'legs': 'trousers',
        'hem': 0.42,
        'belt': 0.48,
        'posture': 1.0,
        'crouch': 1.0,
        'auto_neck': False,
        'pelvis_z': 0.47,
        'spine_zs': (0.54, 0.62, 0.71),
        'neck_z': 0.78,
        'head_z': 0.84,
        'head_tail_z': 0.99,
        'fsh': 0.74,
        'sh_x': 0.14,
        'clav_x': 0.025,
        'hip_x': 0.095,
        'hip_z': 0.45,
        'knee_z': 0.30,
        'ankle_z': 0.06,
        'leg_x_min': 0.05,
        'leg_x_max': 0.24,
        'knee_x_max': 0.23,
        'knee_search_r': 0.11,
        'force_knee_front': True,
        'near_leg_r': 0.115,
        'crotch_lo': 0.26,
        'crotch_hi': 0.47,
        'loincloth_blend': False,
        'arm_tip_mode': 'max_dist',
        'arm_x_margin': 0.03,
        'arm_x_min_tip': 0.27,
        'arm_cut_margin': 0.025,
        'arm_z_min': 0.14,
        'arm_tube_r': 0.09,
        'arm_x_min_slice': 0.23,
        'elbow_k': 0.40,
        'wrist_k': 0.72,
        'debleed_d': 0.08,
        'torso_y_pcts': (10, 65),
        'head_y_pcts': (10, 65),
        'head_x_band': 0.11,
        'face_x_band': 0.12,
        'face_rad': 0.12,
        'face_beard': True,
    },
    'rusalki': {
        'legs': 'long_robe',
        'hem': 0.105,
        'belt': 0.55,
        'posture': 0.6,
        'crouch': 0.65,
        'auto_neck': True,
        'pelvis_z': 0.52,
        'spine_zs': (0.585, 0.65, 0.715),
        'neck_z': 0.82,
        'head_z': 0.86,
        'head_tail_z': 1.0,
        'fsh': 0.78,
        'sh_x': 0.105,
        'clav_x': 0.018,
        'hip_x': 0.055,
        'hip_z': 0.49,
        'knee_z': 0.28,
        'ankle_z': 0.042,
        'leg_x_min': 0.02,
        'leg_x_max': 0.36,
        'knee_x_max': 0.36,
        'knee_search_r': 0.075,
        'force_knee_front': False,
        'near_leg_r': 0.115,
        'crotch_lo': 0.28,
        'crotch_hi': 0.49,
        'loincloth_blend': False,
        'arm_tip_mode': 'max_x',
        'arm_x_margin': 0.02,
        'arm_x_min_tip': 0.24,
        'arm_cut_margin': 0.015,
        'arm_z_min': 0.42,
        'arm_tube_r': 0.085,
        'arm_x_min_slice': 0.0,
        'elbow_k': 0.41,
        'wrist_k': 0.77,
        'debleed_d': 0.095,
        'torso_y_pcts': None,
        'head_y_pcts': (25, 75),
        'head_x_band': 0.09,
        'face_x_band': 0.11,
        'face_rad': 0.105,
        'face_beard': False,
    },
}


def parse_args():
    args = sys.argv[sys.argv.index('--') + 1:]
    if len(args) < 3:
        raise SystemExit('usage: fit_creature.py -- REF.glb MESH.glb OUT.glb --preset <troll|goblin|rusalki>')
    ref, mesh, out = args[:3]
    preset_name = None
    i = 3
    while i < len(args):
        if args[i] == '--preset' and i + 1 < len(args):
            preset_name = args[i + 1].lower()
            i += 2
        else:
            raise SystemExit(f'unknown argument: {args[i]}')
    if preset_name not in PRESETS:
        raise SystemExit(f'unknown preset {preset_name!r}; expected one of {sorted(PRESETS)}')
    return ref, mesh, out, preset_name, PRESETS[preset_name]


def main():
    REF, MESH, OUT, PRESET_NAME, CFG = parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # --- reference armature and clip source ---
    bpy.ops.import_scene.gltf(filepath=REF)
    src = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    ref_meshes = [o for o in bpy.data.objects if o.type == 'MESH' and o.parent == src]
    clips = [a for a in bpy.data.actions]
    if src.animation_data:
        src.animation_data.action = None
        for t in list(src.animation_data.nla_tracks):
            src.animation_data.nla_tracks.remove(t)
    bpy.context.view_layer.update()

    src.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    body_name = (
        'body'
        if any(o.name == 'body' for o in ref_meshes)
        else max(ref_meshes, key=lambda o: len(o.data.vertices)).name
    )
    rtop = -1e9
    rz0 = 1e9
    for o in ref_meshes:
        g = o.vertex_groups.get('Head')
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        M = ev.matrix_world
        for v, v0 in zip(me.vertices, o.data.vertices):
            z = (M @ v.co).z
            rz0 = min(rz0, z)
            if g and o.name == body_name and any(e.group == g.index and e.weight > 0.5 for e in v0.groups):
                rtop = max(rtop, z)
        ev.to_mesh_clear()
    if rtop < -1e9 + 1:
        for o in ref_meshes:
            g = o.vertex_groups.get('Head')
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            M = ev.matrix_world
            for v, v0 in zip(me.vertices, o.data.vertices):
                if g and any(e.group == g.index and e.weight > 0.5 for e in v0.groups):
                    rtop = max(rtop, (M @ v.co).z)
            ev.to_mesh_clear()
        if rtop < -1e9 + 1:
            rtop = max((o.matrix_world @ v.co).z for o in ref_meshes for v in o.data.vertices)

    src.data.pose_position = 'POSE'
    SM = src.matrix_world
    orig = {b.name: (SM @ b.head_local, SM @ b.tail_local) for b in src.data.bones}
    print(f'[{PRESET_NAME}] reference: floor {rz0:.3f} head top {rtop:.3f}, Head bone at {orig["Head"][0].z:.3f}')
    for o in [o for o in bpy.data.objects if o.type in ('MESH', 'EMPTY')]:
        bpy.data.objects.remove(o)

    # --- target armature and new baked mesh ---
    arm = src.copy()
    arm.data = src.data.copy()
    arm.name = 'Armature'
    arm.animation_data_clear()
    arm.matrix_world = Matrix.Identity(4)
    bpy.context.scene.collection.objects.link(arm)
    src.name = 'src_ref'

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=MESH)
    body = next(o for o in bpy.data.objects if o.type == 'MESH' and o not in before)
    mw0 = body.matrix_world.copy()
    body.parent = None
    body.matrix_world = mw0
    bpy.context.view_layer.objects.active = body
    body.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in [o for o in bpy.data.objects if o.type == 'EMPTY']:
        bpy.data.objects.remove(o)
    body.name = body.data.name = 'body'

    V = np.array([tuple(v.co) for v in body.data.vertices])
    zmin = float(V[:, 2].min())
    Hm = float(V[:, 2].max() - zmin)
    ctr = V[np.abs(V[:, 0]) < 0.08 * Hm]
    mtop = float(ctr[:, 2].max()) if len(ctr) else float(V[:, 2].max())
    SZ = (mtop - zmin) / max(rtop - rz0, 1e-5)

    for x in bpy.context.selected_objects:
        x.select_set(False)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    IW = arm.matrix_world.inverted()
    MW = arm.matrix_world
    eb = arm.data.edit_bones

    hip0 = orig['pelvis'][0]
    sl = V[(np.abs(V[:, 2] - (zmin + (hip0.z - rz0) * SZ)) < 0.04 * Hm) & (np.abs(V[:, 0]) < 0.2 * Hm)]
    y0 = float(sl[:, 1].mean()) - hip0.y * SZ if len(sl) else 0.0
    print(f'fit: mesh H {Hm:.3f} top(axis) {mtop - zmin:.3f} ref H {rtop - rz0:.3f} SZ {SZ:.4f} y0 {y0:.3f}')

    def put(p):
        return Vector((p.x * SZ, p.y * SZ + y0, zmin + (p.z - rz0) * SZ))

    for b in eb:
        h, t = orig[b.name]
        b.head = IW @ put(h)
        b.tail = IW @ put(t)
        b.use_connect = False

    def Z(f):
        return zmin + f * Hm

    def ydepth(z, half=0.14, pcts=None):
        q = V[(np.abs(V[:, 2] - z) < 0.018 * Hm) & (np.abs(V[:, 0]) < half * Hm)]
        if len(q) <= 20:
            q = V[(np.abs(V[:, 2] - z) < 0.03 * Hm) & (np.abs(V[:, 0]) < (half + 0.05) * Hm)]
        if len(q) <= 10:
            return 0.0
        if pcts is not None:
            if pcts == (10, 90):
                return 0.5 * (float(np.percentile(q[:, 1], 2)) + float(np.percentile(q[:, 1], 98)))
            return 0.5 * (float(np.percentile(q[:, 1], pcts[0])) + float(np.percentile(q[:, 1], pcts[1])))
        if CFG['legs'] == 'trousers':
            return 0.5 * (float(np.percentile(q[:, 1], 10)) + float(np.percentile(q[:, 1], 90)))
        return float(q[:, 1].mean())

    def head_ydepth():
        hz0 = Z(CFG['head_z'])
        band = CFG['head_x_band']
        q = V[(V[:, 2] >= hz0) & (V[:, 2] <= Z(0.96)) & (np.abs(V[:, 0]) < band * Hm)]
        if len(q) <= 15:
            return ydepth(hz0, band, CFG['head_y_pcts'])
        p_lo, p_hi = CFG['head_y_pcts']
        return 0.5 * (float(np.percentile(q[:, 1], p_lo)) + float(np.percentile(q[:, 1], p_hi)))

    if CFG['auto_neck']:
        best = None
        for f in np.arange(0.78, 0.92, 0.004):
            q = V[(np.abs(V[:, 2] - Z(f)) < 0.003 * Hm) & (np.abs(V[:, 0]) < 0.15 * Hm)]
            if len(q) < 20:
                continue
            w = float(q[:, 0].max() - q[:, 0].min())
            if best is None or w < best[0]:
                best = (w, f)
        fneck = min(max(best[1] if best else 0.85, 0.82), 0.86)
        fhead = fneck + 0.012
        fneck_joint = fneck - 0.03
        fsh = fneck - 0.065
        print(f'neck(auto) at {fneck:.3f}H (width {best[0] if best else -1:.3f} m)')
    else:
        fneck_joint = CFG['neck_z']
        fhead = CFG['head_z']
        fsh = CFG['fsh']
        fneck = fneck_joint + 0.03

    def P(x, f, y=None):
        yp = ydepth(Z(f), pcts=CFG['torso_y_pcts']) if y is None else y
        return Vector((x, yp, Z(f)))

    s1f, s2f, s3f = CFG['spine_zs']
    hy = head_ydepth()
    J = {
        'pelvis': P(0, CFG['pelvis_z']),
        'spine_01': P(0, s1f),
        'spine_02': P(0, s2f),
        'spine_03': P(0, s3f),
        'neck_01': P(0, fneck_joint),
        'Head': Vector((0.0, hy, Z(fhead))),
    }
    if PRESET_NAME == 'goblin':
        # Ensure spine leans cleanly from pelvis toward forward head without back-hair pullback
        ny = 0.5 * (J['spine_03'].y + J['Head'].y)
        J['neck_01'] = Vector((0.0, ny, Z(fneck_joint)))
    elif PRESET_NAME == 'troll':
        J['neck_01'] = Vector((0.0, ydepth(Z(fneck_joint), half=0.14, pcts=CFG['head_y_pcts']), Z(fneck_joint)))

    chain = ['pelvis', 'spine_01', 'spine_02', 'spine_03', 'neck_01', 'Head']
    for n in chain:
        eb[n].head = IW @ J[n]
    for n0, n1 in zip(chain, chain[1:]):
        eb[n0].tail = IW @ J[n1]
    eb['Head'].tail = IW @ Vector((0.0, J['Head'].y, Z(CFG['head_tail_z'])))

    SZT = (J['pelvis'].z - zmin) / max(orig['pelvis'][0].z - rz0, 1e-5)

    hip_d, na_d, nk_d, toe_d, ball_d, pline_d, sx_d = {}, {}, {}, {}, {}, {}, {}
    for side, sx in (('l', 1), ('r', -1)):
        if (MW @ eb['thigh_l'].head).x < 0:
            sx = -sx
        sx_d[side] = sx
        if PRESET_NAME == 'troll':
            q_sh = V[(np.abs(V[:, 2] - Z(fsh)) < 0.03 * Hm) & (np.abs(V[:, 0]) < CFG['sh_x'] * Hm)]
            sh_y = 0.5 * (float(q_sh[:, 1].min()) + float(q_sh[:, 1].max())) if len(q_sh) > 10 else J['spine_03'].y
        else:
            sh_y = ydepth(Z(fsh), half=CFG['sh_x'] * 0.85, pcts=CFG['torso_y_pcts'])
        sh = Vector((sx * CFG['sh_x'] * Hm, sh_y, Z(fsh)))
        eb['clavicle_' + side].head = IW @ Vector((sx * CFG['clav_x'] * Hm, J['neck_01'].y, Z(fsh + 0.02)))
        eb['clavicle_' + side].tail = IW @ sh
        A0 = eb['upperarm_' + side]
        d = sh - (MW @ A0.head)
        for c in [A0] + list(A0.children_recursive):
            c.head = c.head + IW.to_3x3() @ d
            c.tail = c.tail + IW.to_3x3() @ d

        # Legs: find sole & ankle inside preset x-range (excluding hanging hands!)
        sm = (V[:, 0] * sx > CFG['leg_x_min'] * Hm) & (V[:, 0] * sx < CFG['leg_x_max'] * Hm)
        ft_sole = V[sm & (V[:, 2] < Z(0.038))]
        if len(ft_sole) < 10:
            ft_sole = V[sm & (V[:, 2] < Z(0.075))]
        bx = float(np.median(ft_sole[:, 0])) if len(ft_sole) else sx * (0.5 * (CFG['leg_x_min'] + CFG['leg_x_max'])) * Hm
        qa = V[
            sm
            & (np.abs(V[:, 2] - Z(CFG['ankle_z'])) < 0.022 * Hm)
            & (np.abs(V[:, 0] - bx) < 0.08 * Hm)
            & ((V[:, 2] < Z(0.065)) if PRESET_NAME == 'rusalki' else True)
        ]
        if len(qa) > 12:
            ac = 0.5 * (np.percentile(qa, 15, axis=0) + np.percentile(qa, 85, axis=0))
            na = Vector((float(ac[0]), float(ac[1]), Z(CFG['ankle_z'])))
        else:
            na = Vector((bx, float(ft_sole[:, 1].mean()) if len(ft_sole) else J['pelvis'].y, Z(CFG['ankle_z'])))

        hip = Vector((sx * CFG['hip_x'] * Hm, J['pelvis'].y, Z(CFG['hip_z'])))
        p_line = hip.lerp(na, (CFG['hip_z'] - CFG['knee_z']) / max(CFG['hip_z'] - CFG['ankle_z'], 1e-4))
        if CFG['legs'] in ('long_robe', 'dress_short'):
            nk = Vector((p_line.x, p_line.y - 0.012 * Hm, Z(CFG['knee_z'])))
        else:
            sm_k = (V[:, 0] * sx > CFG['leg_x_min'] * Hm) & (V[:, 0] * sx < CFG['knee_x_max'] * Hm)
            qk = V[
                sm_k
                & (np.abs(V[:, 2] - Z(CFG['knee_z'])) < 0.03 * Hm)
                & (np.hypot(V[:, 0] - p_line.x, V[:, 1] - p_line.y) < CFG['knee_search_r'] * Hm)
            ]
            if len(qk) > 15:
                kc = 0.5 * (np.percentile(qk, 15, axis=0) + np.percentile(qk, 85, axis=0))
                ky = float(kc[1]) - 0.008 * Hm
                if CFG['force_knee_front']:
                    ky = min(ky, min(hip.y, na.y) - 0.018 * Hm)
                nk = Vector((float(kc[0]), ky, Z(CFG['knee_z'])))
            else:
                ky = p_line.y - 0.018 * Hm
                if CFG['force_knee_front']:
                    ky = min(ky, min(hip.y, na.y) - 0.018 * Hm)
                nk = Vector((p_line.x, ky, Z(CFG['knee_z'])))

        ft = V[sm & (V[:, 2] < Z(0.07))]
        toe_x = float(ft[:, 0].mean()) if len(ft) else na.x
        toe_y = float(np.percentile(ft[:, 1], 2)) if len(ft) > 10 else (float(ft[:, 1].min()) if len(ft) else na.y - 0.12 * Hm)
        toe = Vector((toe_x, toe_y, Z(0.014)))
        ball = Vector((toe.x, na.y + 0.70 * (toe.y - na.y), Z(0.016)))
        hip_d[side], na_d[side], nk_d[side], toe_d[side], ball_d[side], pline_d[side] = hip, na, nk, toe, ball, p_line

    # Symmetrize relative knee bend & equalize left/right total leg reach
    dx_sym = 0.5 * ((nk_d['l'].x - pline_d['l'].x) - (nk_d['r'].x - pline_d['r'].x)) * sx_d['l']
    dy_sym = min(-0.008 * Hm, 0.5 * ((nk_d['l'].y - pline_d['l'].y) + (nk_d['r'].y - pline_d['r'].y)))
    nk_d['l'] = Vector((pline_d['l'].x + sx_d['l'] * dx_sym, pline_d['l'].y + dy_sym, Z(CFG['knee_z'])))
    nk_d['r'] = Vector((pline_d['r'].x + sx_d['r'] * dx_sym, pline_d['r'].y + dy_sym, Z(CFG['knee_z'])))

    def _leg_len(s):
        return (nk_d[s] - hip_d[s]).length + (na_d[s] - nk_d[s]).length

    Ll, Lr = _leg_len('l'), _leg_len('r')
    if abs(Ll - Lr) > 0.0005:
        short_s = 'l' if Ll < Lr else 'r'
        L_tgt = max(Ll, Lr)
        base_nk = nk_d[short_s].copy()
        lo_d, hi_d = 0.0, 0.05 * Hm
        for _ in range(16):
            mid_d = 0.5 * (lo_d + hi_d)
            nk_d[short_s] = Vector((base_nk.x, base_nk.y - mid_d, base_nk.z))
            if _leg_len(short_s) < L_tgt:
                lo_d = mid_d
            else:
                hi_d = mid_d

    for side in ('l', 'r'):
        U = eb['thigh_' + side]
        L = eb['calf_' + side]
        F = eb['foot_' + side]
        hip, nk, na, toe, ball = hip_d[side], nk_d[side], na_d[side], toe_d[side], ball_d[side]
        U.head = IW @ hip
        U.tail = IW @ nk
        L.head = IW @ nk
        L.tail = IW @ na
        F.head = IW @ na
        F.tail = IW @ ball
        Bl = eb['ball_' + side]
        Bl.head = IW @ ball
        Bl.tail = IW @ toe
        Lf = eb.get('ball_leaf_' + side)
        if Lf:
            Lf.head = IW @ toe
            Lf.tail = IW @ (toe + Vector((0.0, -0.03 * Hm, 0.0)))
        sh = MW @ eb['upperarm_' + side].head
        print(
            'fit',
            side,
            'hip',
            tuple(round(v, 3) for v in hip),
            'knee',
            tuple(round(v, 3) for v in nk),
            'ankle',
            tuple(round(v, 3) for v in na),
            'toe',
            tuple(round(v, 3) for v in toe),
            'shoulder',
            tuple(round(v, 3) for v in sh),
        )

    for side, sx in (('l', 1), ('r', -1)):
        if (MW @ eb['thigh_l'].head).x < 0:
            sx = -sx
        A = eb['upperarm_' + side]
        FA = eb['lowerarm_' + side]
        H = eb['hand_' + side]
        sh = MW @ A.head
        sh_arr = np.array(tuple(sh), dtype=np.float64)
        x_min_tip = max(abs(sh.x) + CFG['arm_x_margin'] * Hm, CFG['arm_x_min_tip'] * Hm)
        cand = V[
            (V[:, 0] * sx > x_min_tip)
            & (V[:, 2] < sh.z - 0.04 * Hm)
            & (V[:, 2] > Z(CFG['arm_z_min']))
            & (V[:, 1] < sh.y + 0.18 * Hm)
        ]
        if len(cand) < 10:
            cand = V[(V[:, 0] * sx > abs(sh.x) + 0.01 * Hm) & (V[:, 2] < sh.z)]
        if CFG['arm_tip_mode'] == 'max_x':
            tipv = cand[int(np.argmax(cand[:, 0] * sx))]
        else:
            tipv = cand[int(np.argmax(np.linalg.norm(cand - sh_arr, axis=1)))]
        near = cand[np.linalg.norm(cand - tipv, axis=1) < 0.025 * Hm]
        tip = Vector(tuple(near.mean(axis=0)))

        ax = tip - sh
        Lx = ax.length
        axn = np.array(tuple(ax.normalized()))
        P_rel = V - sh_arr
        tt = P_rel @ axn
        dist = np.linalg.norm(P_rel - np.outer(tt, axn), axis=1)
        tube_r = CFG['arm_tube_r'] * Hm
        x_min_sl = max(abs(sh.x) + 0.015 * Hm, CFG['arm_x_min_slice'] * Hm)

        def limb_at(k):
            p0 = np.array(tuple(sh + ax * k))
            m = (
                (np.abs(tt - k * Lx) < 0.03 * Hm)
                & (dist < tube_r)
                & (V[:, 0] * sx > x_min_sl)
                & (V[:, 1] < p0[1] + 0.10 * Hm)
            )
            q = V[m]
            if len(q) > 15:
                c1 = 0.5 * (np.percentile(q, 5, axis=0) + np.percentile(q, 95, axis=0))
                q2 = q[np.linalg.norm(q - c1, axis=1) < 0.75 * tube_r]
                if len(q2) > 10:
                    c1 = 0.5 * (np.percentile(q2, 5, axis=0) + np.percentile(q2, 95, axis=0))
                return Vector((float(c1[0]), float(c1[1]), float(c1[2])))
            return Vector(tuple(p0))

        el = limb_at(CFG['elbow_k'])
        wr = limb_at(CFG['wrist_k'])
        oldH = MW @ H.head
        oldT = MW @ H.tail
        kids = list(H.children_recursive)
        pts = {c.name: (MW @ c.head, MW @ c.tail) for c in kids}
        rot = (oldT - oldH).normalized().rotation_difference((tip - wr).normalized())
        old_span = max(((pts[c.name][1] - oldH).length for c in kids), default=(oldT - oldH).length)
        hs = (tip - wr).length / max(old_span, 1e-4)
        A.tail = IW @ el
        FA.head = IW @ el
        FA.tail = IW @ wr
        H.head = IW @ wr
        H.tail = IW @ (wr + (rot @ (oldT - oldH)) * hs)
        for c in kids:
            h, t = pts[c.name]
            c.head = IW @ (wr + (rot @ (h - oldH)) * hs)
            c.tail = IW @ (wr + (rot @ (t - oldH)) * hs)
        print(
            'fit',
            side,
            'elbow',
            tuple(round(v, 3) for v in el),
            'wrist',
            tuple(round(v, 3) for v in wr),
            'tip',
            tuple(round(v, 3) for v in tip),
        )

    # Transport arm rest frames sequentially without holonomy twist across elbow crease
    ARMS = re.compile(r'(upperarm|lowerarm|hand|thumb|index|middle|ring|pinky)_')
    SM3 = SM.to_3x3().normalized()
    for side in ('l', 'r'):
        ua_n, la_n, ha_n = 'upperarm_' + side, 'lowerarm_' + side, 'hand_' + side

        def bdir_s(n):
            return (SM3 @ (src.data.bones[n].tail_local - src.data.bones[n].head_local)).normalized()

        def bz_s(n):
            return (SM3 @ src.data.bones[n].matrix_local.to_3x3().col[2]).normalized()

        def bdir_t(n):
            return (MW @ eb[n].tail - MW @ eb[n].head).normalized()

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
    for p in body.data.polygons:
        p.use_smooth = True

    # --- heat weights on a welded copy, copied back by nearest vertex ---
    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()

    def build_welded_graph(mesh_obj):
        bm_g = bmesh.new()
        bm_g.from_mesh(mesh_obj.data)
        bmesh.ops.remove_doubles(bm_g, verts=bm_g.verts, dist=2e-4)
        bm_g.verts.ensure_lookup_table()
        coords = [v.co.copy() for v in bm_g.verts]
        kd_g = KDTree(len(coords))
        for i_g, co_g in enumerate(coords):
            kd_g.insert(co_g, i_g)
        kd_g.balance()
        adj = [[] for _ in coords]
        for v_g in bm_g.verts:
            vi_g = v_g.index
            for e_g in v_g.link_edges:
                vj_g = e_g.other_vert(v_g).index
                adj[vi_g].append((vj_g, (coords[vj_g] - coords[vi_g]).length))
        bm_g.free()
        v_to_w = [kd_g.find(v.co)[1] for v in mesh_obj.data.vertices]
        return coords, adj, kd_g, v_to_w

    def compute_arm_comps(coords, adj, kd_g):
        sx_l = 1 if (arm.matrix_world @ arm.data.bones['thigh_l'].head_local).x >= 0 else -1
        s_map = {'l': sx_l, 'r': -sx_l}
        comps = {}
        for side_a in ('l', 'r'):
            sx_a = s_map[side_a]
            sh_a = arm.matrix_world @ arm.data.bones['upperarm_' + side_a].head_local
            el_a = arm.matrix_world @ arm.data.bones['lowerarm_' + side_a].head_local
            wr_a = arm.matrix_world @ arm.data.bones['hand_' + side_a].head_local
            tp_a = arm.matrix_world @ arm.data.bones['hand_' + side_a].tail_local
            cut_x = abs(sh_a.x) + CFG['arm_cut_margin'] * Hm
            cut_z = sh_a.z + 0.10 * Hm

            def elig(idx_a):
                co_a = coords[idx_a]
                return (co_a.x * sx_a > cut_x) and (co_a.z < cut_z)

            comp = set()
            q_a = deque()
            for pt_a in (tp_a, wr_a, el_a):
                for _, wi_a, dist_a in kd_g.find_n(pt_a, 15):
                    if dist_a < 0.12 * Hm and elig(wi_a) and wi_a not in comp:
                        comp.add(wi_a)
                        q_a.append(wi_a)
            while q_a:
                u_a = q_a.popleft()
                for nb_a, _ in adj[u_a]:
                    if nb_a not in comp and elig(nb_a):
                        comp.add(nb_a)
                        q_a.append(nb_a)
            comps[side_a] = comp
        return comps, s_map

    wc = body.copy()
    wc.data = body.data.copy()
    bpy.context.scene.collection.objects.link(wc)
    bm = bmesh.new()
    bm.from_mesh(wc.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-4)
    bm.to_mesh(wc.data)
    bm.free()
    print('weld', len(body.data.vertices), '->', len(wc.data.vertices))
    for x in bpy.context.selected_objects:
        x.select_set(False)
    wc.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    res_hw = bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    print('heat weights', res_hw)
    unw_w = sum(1 for v in wc.data.vertices if not any(e.weight > 1e-4 for e in v.groups))
    print('welded without weights', unw_w)

    if unw_w > 0.05 * len(wc.data.vertices):
        print(f'heat weights failed on welded mesh (unweighted {unw_w}/{len(wc.data.vertices)}); retrying 10x scale heat')
        skip_re = re.compile(r'^(thumb|index|middle|ring|pinky|ball_leaf|root)')
        saved_def = {b.name: b.use_deform for b in arm.data.bones}
        for b in arm.data.bones:
            if skip_re.match(b.name):
                b.use_deform = False
        wc.parent = None
        wc.modifiers.clear()
        wc.vertex_groups.clear()
        wc.scale = (10.0, 10.0, 10.0)
        arm.scale = (10.0, 10.0, 10.0)
        bpy.context.view_layer.update()
        for x in bpy.context.selected_objects:
            x.select_set(False)
        wc.select_set(True)
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        res_10 = bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        wc.parent = None
        wc.modifiers.clear()
        wc.scale = (1.0, 1.0, 1.0)
        arm.scale = (1.0, 1.0, 1.0)
        for b in arm.data.bones:
            b.use_deform = saved_def[b.name]
        bpy.context.view_layer.update()
        unw_w = sum(1 for v in wc.data.vertices if not any(e.weight > 1e-4 for e in v.groups))
        print(f'10x heat weights: {res_10} unweighted={unw_w}')

    if unw_w > 0.05 * len(wc.data.vertices):
        print('10x heat weights still unweighted; running mesh-graph Dijkstra geodesic weight solver')
        wc.parent = None
        wc.modifiers.clear()
        wc.vertex_groups.clear()
        coords_g, adj_g, kd_g, _ = build_welded_graph(wc)
        arm_comp_g, s_map_g = compute_arm_comps(coords_g, adj_g, kd_g)
        n_w = len(coords_g)
        not_arm_g = [(i not in arm_comp_g['l']) and (i not in arm_comp_g['r']) for i in range(n_w)]
        sh_g = {s: arm.matrix_world @ arm.data.bones['upperarm_' + s].head_local for s in ('l', 'r')}
        in_sh_g = {
            s: [
                abs(abs(coords_g[i].x) - abs(sh_g[s].x)) < 0.045 * Hm
                and coords_g[i].x * s_map_g[s] > 0
                and coords_g[i].z > sh_g[s].z - 0.08 * Hm
                for i in range(n_w)
            ]
            for s in ('l', 'r')
        }
        CORE_BONES = [
            bn
            for bn in (
                'pelvis',
                'spine_01',
                'spine_02',
                'spine_03',
                'neck_01',
                'Head',
                'clavicle_l',
                'upperarm_l',
                'lowerarm_l',
                'hand_l',
                'clavicle_r',
                'upperarm_r',
                'lowerarm_r',
                'hand_r',
                'thigh_l',
                'calf_l',
                'foot_l',
                'ball_l',
                'thigh_r',
                'calf_r',
                'foot_r',
                'ball_r',
            )
            if bn in arm.data.bones
        ]
        D_geo = np.full((n_w, len(CORE_BONES)), 1e6, dtype=np.float64)
        seg_geo = []
        for bi, bn in enumerate(CORE_BONES):
            b_o = arm.data.bones[bn]
            bh = arm.matrix_world @ b_o.head_local
            bt = arm.matrix_world @ b_o.tail_local
            seg_geo.append((bn, bh, bt))
            if bn.startswith(('lowerarm_', 'hand_')):
                s_b = bn[-1]
                allowed = [i in arm_comp_g[s_b] for i in range(n_w)]
            elif bn.startswith('upperarm_'):
                s_b = bn[-1]
                allowed = [(i in arm_comp_g[s_b]) or in_sh_g[s_b][i] for i in range(n_w)]
            elif bn.startswith('clavicle_'):
                s_b = bn[-1]
                allowed = [not_arm_g[i] or in_sh_g[s_b][i] for i in range(n_w)]
            else:
                allowed = not_arm_g

            cands = []
            cands_all = []
            is_leg_b = bn.startswith(('thigh_', 'calf_', 'foot_', 'ball_'))
            leg_sx = s_map_g[bn[-1]] if is_leg_b else 0
            for wi in range(n_w):
                if not allowed[wi]:
                    continue
                _, k_s = intersect_point_line(coords_g[wi], bh, bt)
                k_s = min(1.0, max(0.0, k_s))
                ds = (coords_g[wi] - (bh + (bt - bh) * k_s)).length
                cands_all.append((ds, wi))
                if (not is_leg_b) or (coords_g[wi].x * leg_sx > -0.015 * Hm):
                    cands.append((ds, wi))
            if not cands:
                cands = cands_all
            if not cands:
                continue
            cands.sort(key=lambda x: x[0])
            min_ds = cands[0][0]
            seeds = [(ds, wi) for ds, wi in cands if ds <= min_ds + 0.035 * Hm][:64]
            if len(seeds) < min(12, len(cands)):
                seeds = cands[: min(12, len(cands))]
            dist = [1e6] * n_w
            pq = []
            for ds, wi in seeds:
                dist[wi] = ds
                heapq.heappush(pq, (ds, wi))
            while pq:
                d_u, u = heapq.heappop(pq)
                if d_u > dist[u] + 1e-9:
                    continue
                for nb, wlen in adj_g[u]:
                    if not allowed[nb]:
                        continue
                    nd = d_u + wlen
                    if nd < dist[nb]:
                        dist[nb] = nd
                        heapq.heappush(pq, (nd, nb))
            D_geo[:, bi] = dist

        # Fill any isolated mesh fragments missed by Dijkstra seeds
        sh_cut_z = min(sh_g['l'].z, sh_g['r'].z) - 0.06 * Hm
        for wi in range(n_w):
            if D_geo[wi].min() > 1e5:
                co_i = coords_g[wi]
                for bi, (bn, bh, bt) in enumerate(seg_geo):
                    if wi in arm_comp_g['l'] and not bn.endswith('_l'):
                        continue
                    if wi in arm_comp_g['r'] and not bn.endswith('_r'):
                        continue
                    if not_arm_g[wi] and bn.startswith(('upperarm_', 'lowerarm_', 'hand_')):
                        continue
                    _, k_s = intersect_point_line(co_i, bh, bt)
                    k_s = min(1.0, max(0.0, k_s))
                    D_geo[wi, bi] = (co_i - (bh + (bt - bh) * k_s)).length

        sigma_g = 0.055 * Hm
        dmin_g = D_geo.min(axis=1, keepdims=True)
        W_geo = np.exp(-((D_geo - dmin_g) / sigma_g) ** 2)
        W_geo[W_geo < 0.02] = 0.0
        rs_g = W_geo.sum(axis=1, keepdims=True)
        W_geo = np.where(rs_g > 1e-6, W_geo / np.maximum(rs_g, 1e-6), 0.0)

        for _ in range(6):
            W_next = W_geo.copy()
            for wi in range(n_w):
                nbrs = [
                    nb
                    for nb, _ in adj_g[wi]
                    if not (
                        (coords_g[wi].z < sh_cut_z or coords_g[nb].z < sh_cut_z)
                        and (
                            (wi in arm_comp_g['l']) != (nb in arm_comp_g['l'])
                            or (wi in arm_comp_g['r']) != (nb in arm_comp_g['r'])
                        )
                    )
                ]
                if nbrs:
                    W_next[wi] = 0.5 * W_geo[wi] + 0.5 * W_geo[nbrs].mean(axis=0)
            rs_g = W_next.sum(axis=1, keepdims=True)
            W_geo = np.where(rs_g > 1e-6, W_next / np.maximum(rs_g, 1e-6), W_geo)

        for bn in CORE_BONES:
            wc.vertex_groups.new(name=bn)
        # Note: wc may have multiple un-welded verts mapping to one welded node
        _, _, _, v_to_wc = build_welded_graph(wc)
        for v_i, v_obj in enumerate(wc.data.vertices):
            row = W_geo[v_to_wc[v_i]]
            top = np.argsort(row)[-4:]
            vals = np.maximum(row[top], 0.0)
            s_top = float(vals.sum())
            if s_top > 1e-5:
                for bi, val in zip(top, vals):
                    if val > 1e-4:
                        wc.vertex_groups[int(bi)].add([v_i], float(val / s_top), 'REPLACE')
        unw_w = sum(1 for v in wc.data.vertices if not any(e.weight > 1e-4 for e in v.groups))
        print(f'geodesic weights: arm_comp l={len(arm_comp_g["l"])} r={len(arm_comp_g["r"])} unweighted={unw_w}')

    # Nearest bone fallback on welded copy if heat solve failed or left gaps
    if unw_w > 0:
        segs_w = [
            (b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local)
            for b in arm.data.bones
            if b.use_deform and 'leaf' not in b.name and b.name != 'root' and not re.match(r'(thumb|index|middle|ring|pinky)', b.name)
        ]
        vg_w = wc.vertex_groups
        for bname, _, _ in segs_w:
            if bname not in vg_w:
                vg_w.new(name=bname)
        for v in wc.data.vertices:
            if any(e.weight > 1e-4 for e in v.groups):
                continue
            p = v.co
            best = None
            bd = 1e9
            for n0, h, t in segs_w:
                _, k = intersect_point_line(p, h, t)
                k = min(1.0, max(0.0, k))
                d = (p - (h + (t - h) * k)).length
                if d < bd:
                    bd = d
                    best = n0
            if best:
                vg_w[best].add([v.index], 1.0, 'REPLACE')

    for g in wc.vertex_groups:
        if g.name not in body.vertex_groups:
            body.vertex_groups.new(name=g.name)
    kd = KDTree(len(wc.data.vertices))
    for v in wc.data.vertices:
        kd.insert(v.co, v.index)
    kd.balance()
    gname = {g.index: g.name for g in wc.vertex_groups}
    for v in body.data.vertices:
        _, j, _ = kd.find(v.co)
        for e in wc.data.vertices[j].groups:
            body.vertex_groups[gname[e.group]].add([v.index], e.weight, 'REPLACE')
    bpy.data.objects.remove(wc)

    for x in bpy.context.selected_objects:
        x.select_set(False)
    body.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type='ARMATURE_NAME')

    vg = body.vertex_groups
    for side in ('l', 'r'):
        hg = vg.get('hand_' + side) or vg.new(name='hand_' + side)
        fg = [g for g in vg if re.match(r'(thumb|index|middle|ring|pinky)_\d\d(_leaf)?_%s$' % side, g.name)]
        idx = {g.index for g in fg}
        moved = 0
        for v in body.data.vertices:
            w = sum(e.weight for e in v.groups if e.group in idx)
            if w > 0:
                hg.add([v.index], w, 'ADD')
                moved += 1
        for g in fg:
            vg.remove(g)
        print('fingers -> hand', side, moved)
    for leaf, par in (('ball_leaf_l', 'ball_l'), ('ball_leaf_r', 'ball_r')):
        g0 = vg.get(leaf)
        if not g0:
            continue
        pg = vg.get(par) or vg.new(name=par)
        for v in body.data.vertices:
            for e in v.groups:
                if e.group == g0.index:
                    pg.add([v.index], e.weight, 'ADD')
        vg.remove(g0)

    nw = [v for v in body.data.vertices if not any(e.weight > 1e-4 for e in v.groups)]
    print('verts without weights', len(nw))
    if nw:
        segs = [
            (b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local)
            for b in arm.data.bones
            if b.use_deform and 'leaf' not in b.name and b.name != 'root' and not re.match(r'(thumb|index|middle|ring|pinky)', b.name)
        ]
        for v in nw:
            p = v.co
            best = None
            bd = 1e9
            for n0, h, t in segs:
                _, k = intersect_point_line(p, h, t)
                k = min(1.0, max(0.0, k))
                d = (p - (h + (t - h) * k)).length
                if d < bd:
                    bd = d
                    best = n0
            (vg.get(best) or vg.new(name=best)).add([v.index], 1.0, 'REPLACE')

    # --- mesh-graph arm/body component isolation & weight de-bleeding ---
    gid = {g.name: g.index for g in vg}
    arm_sets = {s: {gid[n] for n in ('clavicle_' + s, 'upperarm_' + s, 'lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
    limb_sets = {s: {gid[n] for n in ('upperarm_' + s, 'lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
    distal_sets = {s: {gid[n] for n in ('lowerarm_' + s, 'hand_' + s) if n in gid} for s in ('l', 'r')}
    leg_all_g = {gid[n] for n in gid if n.split('_')[0] in ('thigh', 'calf', 'foot', 'ball')}
    sh_pos = {s: arm.matrix_world @ arm.data.bones['upperarm_' + s].head_local for s in ('l', 'r')}
    el_pos = {s: arm.matrix_world @ arm.data.bones['lowerarm_' + s].head_local for s in ('l', 'r')}
    trunk_keep = {gid[n] for n in ('spine_01', 'spine_02', 'spine_03', 'neck_01') if n in gid}
    non_arm_segs = [
        (gid[b.name], arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local)
        for b in arm.data.bones
        if b.name in gid
        and b.name.split('_')[0] in ('pelvis', 'spine', 'neck', 'Head', 'thigh', 'calf', 'foot', 'ball')
    ]
    hair_keep_g = {gid[n] for n in ('Head', 'neck_01', 'spine_03', 'spine_02') if n in gid}
    _, adj_iso, kd_iso, v_to_iso = build_welded_graph(body)
    coords_iso, _, _, _ = build_welded_graph(body) if False else (None, None, None, None)
    # Build coords directly once cleanly:
    bm_c = bmesh.new()
    bm_c.from_mesh(body.data)
    bmesh.ops.remove_doubles(bm_c, verts=bm_c.verts, dist=2e-4)
    bm_c.verts.ensure_lookup_table()
    coords_iso = [v.co.copy() for v in bm_c.verts]
    bm_c.free()
    arm_comp_b, s_map_b = compute_arm_comps(coords_iso, adj_iso, kd_iso)
    print(f'arm_comp isolation ({PRESET_NAME}): l={len(arm_comp_b["l"])} r={len(arm_comp_b["r"])} / welded={len(coords_iso)}')
    iso_cleaned = 0
    debleed = 0
    for v in body.data.vertices:
        ws = {e.group: e.weight for e in v.groups if e.weight > 1e-5}
        if not ws:
            continue
        changed = False
        wi = v_to_iso[v.index]
        in_l = wi in arm_comp_b['l']
        in_r = wi in arm_comp_b['r']
        if not in_l and not in_r:
            drop_a = [
                g
                for g in ws
                if g in distal_sets['l']
                or g in distal_sets['r']
                or (
                    (g in limb_sets['l'] or g in limb_sets['r'])
                    and v.co.z < min(sh_pos['l'].z, sh_pos['r'].z) - 0.06 * Hm
                )
            ]
            if drop_a:
                for g in drop_a:
                    del ws[g]
                changed = True
                iso_cleaned += 1
                if not ws and non_arm_segs:
                    best_g = None
                    best_d = 1e9
                    for gi_na, h_na, t_na in non_arm_segs:
                        _, k_na = intersect_point_line(v.co, h_na, t_na)
                        k_na = min(1.0, max(0.0, k_na))
                        d_na = (v.co - (h_na + (t_na - h_na) * k_na)).length
                        if d_na < best_d:
                            best_d = d_na
                            best_g = gi_na
                    if best_g is not None:
                        ws[best_g] = 1.0
            if PRESET_NAME == 'goblin' and v.co.y > J['spine_03'].y + 0.04 * Hm and v.co.z > Z(0.52):
                drop_hair = [g for g in ws if g in arm_sets['l'] or g in arm_sets['r']]
                if drop_hair and len(drop_hair) < len(ws):
                    for g in drop_hair:
                        del ws[g]
                    changed = True
                elif drop_hair and hair_keep_g:
                    best_g = min(
                        (s_item for s_item in non_arm_segs if s_item[0] in hair_keep_g),
                        key=lambda s_item: (v.co - (s_item[1] + (s_item[2] - s_item[1]) * min(1.0, max(0.0, intersect_point_line(v.co, s_item[1], s_item[2])[1])))).length,
                    )[0]
                    ws = {best_g: 1.0}
                    changed = True
        else:
            s_own = 'l' if in_l else 'r'
            sx_own = s_map_b[s_own]
            opp = 'r' if s_own == 'l' else 'l'
            # Distal arm stays strictly 100% on its own arm, zero torso/leg/opposite-arm pull
            if v.co.z < sh_pos[s_own].z - 0.06 * Hm and v.co.x * sx_own > abs(sh_pos[s_own].x) + 0.03 * Hm:
                keep_a = limb_sets[s_own]
                drop_o = [g for g in ws if g not in keep_a]
                if drop_o and len(drop_o) < len(ws):
                    for g in drop_o:
                        del ws[g]
                    changed = True
                    iso_cleaned += 1
            elif arm_sets[opp]:
                drop_opp = [g for g in ws if g in arm_sets[opp]]
                if drop_opp and len(drop_opp) < len(ws):
                    for g in drop_opp:
                        del ws[g]
                    changed = True

        wl = sum(ws.get(g, 0.0) for g in arm_sets['l'])
        wr_w = sum(ws.get(g, 0.0) for g in arm_sets['r'])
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
            drop = [g for g in ws if g not in keep or g in leg_all_g]
            if drop and len(drop) < len(ws):
                for g in drop:
                    del ws[g]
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
                if sh_pos['l'].x < 0:
                    sx = -sx
                _, k_u = intersect_point_line(v.co, sh_pos[s], el_pos[s])
                d_ua = (v.co - (sh_pos[s] + (el_pos[s] - sh_pos[s]) * min(1.0, max(0.0, k_u)))).length
                drop = [
                    g
                    for g in list(ws)
                    if g in distal_sets[s]
                    or (
                        g in arm_sets[s]
                        and (v.co.z < el_pos[s].z - 0.02 * Hm or d_ua > CFG['debleed_d'] * Hm or v.co.x * sx < 0)
                    )
                ]
                if drop and len(drop) < len(ws):
                    for g in drop:
                        del ws[g]
                    changed = True
        if changed and ws:
            tot_w = sum(ws.values())
            for g in [e.group for e in v.groups]:
                vg[g].remove([v.index])
            for g, w in ws.items():
                if w > 1e-5:
                    vg[g].add([v.index], w / tot_w, 'REPLACE')
            debleed += 1
    print(f'arm/body weight bleed cleaned on {debleed} vertices (arm_comp fixed {iso_cleaned})')

    def ramp(x, w):
        return min(1.0, max(0.0, x / w))

    # --- leg / skirt / trousers weighting ---
    if CFG['legs'] == 'long_robe':
        gid = {g.name: g.index for g in vg}
        names = [g.name for g in vg]
        zh = (arm.matrix_world @ arm.data.bones['thigh_l'].head_local).z
        za = (arm.matrix_world @ arm.data.bones['foot_l'].head_local).z
        zk = (arm.matrix_world @ arm.data.bones['calf_l'].head_local).z
        pel_y = (arm.matrix_world @ arm.data.bones['pelvis'].head_local).y
        z_hem_w = zmin + CFG['hem'] * Hm
        z_belt_w = zmin + CFG['belt'] * Hm
        Wm = np.zeros((len(body.data.vertices), len(names)))
        for v in body.data.vertices:
            for e in v.groups:
                Wm[v.index, e.group] = e.weight
        lower = [gid[n] for n in gid if n.split('_')[0] in ('thigh', 'calf', 'foot', 'ball', 'pelvis', 'root')]
        idx = [v.index for v in body.data.vertices if z_hem_w < v.co.z < min(zh + 0.02 * Hm, z_belt_w) and Wm[v.index, lower].sum() > 0.6]
        if idx:
            W0 = Wm[idx].copy()
            zv = np.array([body.data.vertices[i].co.z for i in idx])
            t_hem = np.clip((zv - z_hem_w) / (0.08 * Hm), 0.0, 1.0)
            give = (0.25 + 0.45 * np.clip((zv - za) / max(zk - za, 1e-6), 0, 1)) * t_hem
            for side in ('l', 'r'):
                c, t = gid.get('calf_' + side), gid.get('thigh_' + side)
                if c is not None and t is not None:
                    Wm[idx, t] += give * Wm[idx, c]
                    Wm[idx, c] *= 1 - give
            pts = np.array([tuple(body.data.vertices[i].co) for i in idx]) * np.array([1.0, 1.0, 4.0])
            kd2 = KDTree(len(idx))
            for k, q in enumerate(pts):
                kd2.insert(q, k)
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
                z = np.array([body.data.vertices[i].co.z for i in idx])
                f = np.clip((z - (zh - 0.08 * Hm)) / (0.1 * Hm), 0, 1) * 0.5
                Wm[idx] *= (1 - f)[:, None]
                Wm[idx, pel] += f
            Wm[idx] /= np.maximum(Wm[idx].sum(axis=1, keepdims=True), 1e-6)
            for k, i in enumerate(idx):
                co = body.data.vertices[i].co
                if co.z > zh - 0.05 * Hm and co.y > pel_y + 0.01 * Hm:
                    seat = ramp(co.z - (zh - 0.05 * Hm), 0.035 * Hm) * ramp(co.y - (pel_y + 0.01 * Hm), 0.03 * Hm)
                    Wm[i] = (1.0 - seat) * Wm[i] + seat * W0[k]
                Wm[i] = t_hem[k] * Wm[i] + (1.0 - t_hem[k]) * W0[k]
            for i in idx:
                for gi, w in enumerate(Wm[i]):
                    if w > 1e-3:
                        vg[gi].add([i], float(w), 'REPLACE')
                    else:
                        vg[gi].remove([i])
            print('robe weights blended on', len(idx), 'vertices')
    elif CFG['legs'] == 'trousers':
        gid = {g.name: g.index for g in vg}
        zh = (arm.matrix_world @ arm.data.bones['thigh_l'].head_local).z
        leg_g_sets = {s: {gid[n] for n in ('thigh_' + s, 'calf_' + s, 'foot_' + s, 'ball_' + s) if n in gid} for s in ('l', 'r')}
        pel_g = gid.get('pelvis')
        pel_like_g = {gid[n] for n in ('pelvis', 'root', 'spine_01') if n in gid}
        arm_all_g = arm_sets['l'] | arm_sets['r']
        leg_s = {
            s: [
                (arm.matrix_world @ arm.data.bones['thigh_' + s].head_local, arm.matrix_world @ arm.data.bones['thigh_' + s].tail_local),
                (arm.matrix_world @ arm.data.bones['calf_' + s].head_local, arm.matrix_world @ arm.data.bones['calf_' + s].tail_local),
                (arm.matrix_world @ arm.data.bones['foot_' + s].head_local, arm.matrix_world @ arm.data.bones['ball_' + s].tail_local),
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
        near_leg_w = [min(_d_side(wv.co, 'l'), _d_side(wv.co, 'r')) < CFG['near_leg_r'] * Hm for wv in bm_w.verts]
        l_seeds = [wv.index for wv in bm_w.verts if near_leg_w[wv.index] and wv.co.z < zmin + 0.06 * Hm and _s_plane(wv.co) > 0.02 * Hm]
        r_seeds = [wv.index for wv in bm_w.verts if near_leg_w[wv.index] and wv.co.z < zmin + 0.06 * Hm and _s_plane(wv.co) < -0.02 * Hm]
        r_seed_set = set(r_seeds)
        adj_w = [[e.other_vert(wv).index for e in wv.link_edges] for wv in bm_w.verts]
        lo_c, hi_c = CFG['crotch_lo'], CFG['crotch_hi']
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
        loin_clean = 0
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

            # Center loincloth flap between thighs (troll) gets smooth pelvis + gentle thigh sharing
            dl = _d_side(v.co, 'l')
            dr = _d_side(v.co, 'r')
            if (
                CFG['loincloth_blend']
                and pel_g is not None
                and abs(v.co.x) < 0.09 * Hm
                and Z(0.24) < v.co.z < J['pelvis'].z - 0.02 * Hm
                and min(dl, dr) > 0.075 * Hm
            ):
                th_l = gid.get('thigh_l')
                th_r = gid.get('thigh_r')
                if th_l is not None and th_r is not None:
                    frac_p = 0.55 + 0.35 * ramp(v.co.z - Z(0.24), 0.22 * Hm)
                    side_t = 0.5 * (1.0 - ramp(abs(v.co.x), 0.09 * Hm))
                    w_l = (1.0 - frac_p) * (side_t if v.co.x <= 0 else 1.0 - side_t)
                    w_r = (1.0 - frac_p) * (1.0 - side_t if v.co.x <= 0 else side_t)
                    ws = {pel_g: frac_p, th_l: w_l, th_r: w_r}
                    changed = True
                    loin_clean += 1
            else:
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
                elif (
                    v.co.z < z_crotch - 0.006 * Hm
                    and d_seam >= 0.042 * Hm
                    and _d_side(v.co, own_s) < CFG['near_leg_r'] * Hm
                    and th_g is not None
                ):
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
        print(f'trousers crotch split z={lo_c:.4f}H ({z_crotch:.3f}m), cleaned {crotch_clean} verts (loincloth {loin_clean})')

    # --- face / head weighting ---
    Mw = arm.matrix_world
    hz = (Mw @ arm.data.bones['Head'].head_local).z
    ny = (Mw @ arm.data.bones['neck_01'].head_local).y
    hy_b = (Mw @ arm.data.bones['Head'].head_local).y
    hg = vg.get('Head')
    nkg = vg.get('neck_01')
    clavs = {vg[n].index for n in ('clavicle_l', 'clavicle_r') if n in vg}
    moved = 0
    for v in body.data.vertices:
        x, y, z = v.co
        if abs(x) > CFG['face_x_band'] * Hm or z < Z(fneck - 0.08):
            continue
        rad = ((x * x) + (y - hy_b) ** 2) ** 0.5
        ws = {e.group: e.weight for e in v.groups if e.weight > 1e-5}
        clav_moved = False
        if z > hz - 0.050 * Hm and rad < CFG['face_rad'] * Hm and nkg is not None and clavs:
            cw = sum(ws.pop(cg, 0.0) for cg in clavs if cg in ws)
            if cw > 1e-5:
                ws[nkg.index] = ws.get(nkg.index, 0.0) + cw
                clav_moved = True
        m_face = (
            ramp(z - (hz - 0.046 * Hm), 0.020 * Hm)
            * ramp((ny - 0.005 * Hm) - y, 0.022 * Hm)
            * ramp(CFG['face_x_band'] * 0.78 * Hm - abs(x), 0.020 * Hm)
        )
        m_beard = (
            (
                ramp((ny - 0.042 * Hm) - y, 0.025 * Hm)
                * (0.45 + 0.55 * ramp(z - Z(fneck - 0.075), 0.055 * Hm))
                * ramp(CFG['face_x_band'] * 0.72 * Hm - abs(x), 0.02 * Hm)
            )
            if (CFG['face_beard'] and z < hz)
            else 0.0
        )
        m_neck = ramp(z - (hz - 0.060 * Hm), 0.048 * Hm) * ramp(CFG['face_rad'] * Hm - rad, 0.025 * Hm) if z < hz + 0.03 * Hm else 0.0
        m = max(m_face, m_beard, m_neck)
        if m > 0.01 and hg is not None:
            for g in ws:
                ws[g] *= 1 - m
            ws[hg.index] = ws.get(hg.index, 0.0) + m
            moved += 1
        if (m > 0.01 or clav_moved) and ws:
            tot_w = sum(ws.values())
            for g in [e.group for e in v.groups]:
                vg[g].remove([v.index])
            for g, w in ws.items():
                if w > 1e-5:
                    vg[g].add([v.index], w / tot_w, 'REPLACE')
    print('face/head onto Head:', moved, 'vertices')
    arm.data.pose_position = 'POSE'

    # --- clips re-baking ---
    def rel(b):
        return (b.parent.matrix_local.inverted() @ b.matrix_local) if b.parent else b.matrix_local

    order = []

    def walk(b):
        order.append(b.name)
        for c in b.children:
            walk(c)

    for b in arm.data.bones:
        if b.parent is None:
            walk(b)
    TB = arm.data.bones
    SB = src.data.bones
    restT = {n: TB[n].matrix_local.to_3x3() for n in order}
    restS = {n: (SM3 @ SB[n].matrix_local.to_3x3()).normalized() for n in order}
    relT = {n: rel(TB[n]) for n in order}

    def legz(bones, M):
        return (M @ bones['thigh_l'].head_local).z - (M @ bones['foot_l'].head_local).z

    def leg_reach(bones, M):
        return 0.5 * sum(
            (M @ bones['calf_' + s].head_local - M @ bones['thigh_' + s].head_local).length
            + (M @ bones['foot_' + s].head_local - M @ bones['calf_' + s].head_local).length
            for s in ('l', 'r')
        )

    KLEG = min(
        legz(TB, arm.matrix_world) / max(legz(SB, src.matrix_world), 1e-5),
        (leg_reach(TB, arm.matrix_world) / max(leg_reach(SB, src.matrix_world), 1e-5)) * 0.995,
    )
    print(f'leg ratio {KLEG:.4f} (hip-height ratio was {SZT:.4f})')

    MW3i = arm.matrix_world.to_3x3().inverted()
    U = (MW3i @ Vector((0, 0, 1))).normalized()
    SPINE = ('spine_01', 'spine_02', 'spine_03', 'neck_01')
    POSTURE = CFG['posture']
    POSTURE_BONES = ('spine_01', 'spine_02', 'spine_03', 'neck_01', 'Head')
    COM = ('pelvis', 'spine_02', 'neck_01', 'Head')
    UPPER = ('clavicle_l', 'clavicle_r', 'Head')
    k_up2 = 1.0
    SPN = 1.0
    UPR = CFG['crouch']
    NOSTAND = ('death',)
    LEGS = [('thigh_' + x, 'calf_' + x, 'foot_' + x) for x in ('l', 'r')]
    FWD0 = TB['ball_l'].tail_local - TB['foot_l'].head_local + TB['ball_r'].tail_local - TB['foot_r'].head_local
    FWD0 = (FWD0 - U * FWD0.dot(U)).normalized()
    SIDE0 = FWD0.cross(U).normalized()

    def frame(x, y):
        x = x.normalized()
        y = (y - x * y.dot(x)).normalized()
        return Matrix((x, y, x.cross(y))).transposed()

    restH = {n: TB[n].head_local.copy() for n in order}
    restHS = {n: SM @ SB[n].head_local for n in order}
    hip_den = (restHS['thigh_l'] - restHS['thigh_r']).dot(SIDE0)
    HIPW = (restH['thigh_l'] - restH['thigh_r']).dot(SIDE0) / hip_den if abs(hip_den) > 1e-5 else KLEG
    print(f'HIPW {HIPW:.4f}')
    R0_wr = {s: restS['lowerarm_' + s].inverted() @ restS['hand_' + s] for s in ('l', 'r')}
    MAX_EL_TWIST = math.radians(65.0)
    MAX_WR_SWING = math.radians(24.0)
    MAX_WR_TWIST = math.radians(35.0)
    arm.animation_data_create()
    src.animation_data_create()
    made = []
    sc = bpy.context.scene
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'

    for clip in clips:
        src.animation_data.action = clip
        if hasattr(src.animation_data, 'action_slot') and clip.slots and src.animation_data.action_slot is None:
            src.animation_data.action_slot = clip.slots[0]
        f0, f1 = (int(round(x)) for x in clip.frame_range)
        act = bpy.data.actions.new(clip.name + '_fit')
        act.use_fake_user = True
        arm.animation_data.action = act
        prev = {}
        full_clip = clip.name.lower().startswith(NOSTAND)
        cname_low = clip.name.lower()
        cname = next(
            (b for b in ('idle_relaxed', 'idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death') if cname_low.startswith(b)),
            cname_low.split('_')[0],
        )
        robe_gait = (CFG['legs'] == 'long_robe') and (cname in ('walk', 'run', 'sprint', 'attack'))
        robe_stand_narrow = (CFG['legs'] == 'long_robe') and (cname in ('idle', 'idle_relaxed', 'block', 'cast', 'hit'))
        if robe_gait:
            k_stride = {'walk': 0.62, 'run': 0.42, 'sprint': 0.42, 'attack': 0.55}[cname]
            k_lift = {'walk': 0.30, 'run': 0.16, 'sprint': 0.16, 'attack': 0.30}[cname]
            k_bob = {'walk': 0.80, 'run': 0.45, 'sprint': 0.45, 'attack': 0.85}[cname]
            dz_st = (0.018 if cname in ('walk', 'attack') else 0.034) * Hm
        elif robe_stand_narrow:
            k_stride = 0.56 if cname == 'block' else 0.50
            k_side_stand = 0.62 if cname == 'block' else 0.56
            k_crouch = 0.42 if cname == 'block' else (0.35 if cname == 'hit' else 0.22)

        def build_pose(fr, fix):
            sc.frame_set(fr)
            full = full_clip
            k_up = 1.0 if full else UPR
            k_sp = 1.0 if full else SPN
            Rs_pose = {n: (SM3 @ src.pose.bones[n].matrix.to_3x3()).normalized() for n in order}
            Ds = {n: Rs_pose[n] @ restS[n].inverted() for n in order}
            Dn = {'pelvis': Ds['pelvis']}
            qrel = {n: Quaternion().slerp((Ds[TB[n].parent.name].inverted() @ Ds[n]).to_quaternion(), k_sp).to_matrix() for n in SPINE}

            def chain_fn():
                for n in SPINE:
                    Dn[n] = Dn[TB[n].parent.name] @ qrel[n]

            chain_fn()
            if k_sp < 1:
                def tv(D):
                    v = Vector()
                    for n in SPINE[:3]:
                        v += (D[n] @ restT[n]).col[1] * TB[n].length
                    return v

                C = tv(Dn).rotation_difference(tv(Ds)).to_matrix()
                qrel['spine_01'] = (Dn['pelvis'].inverted() @ C @ Dn['pelvis']) @ qrel['spine_01']
                chain_fn()

            for n in UPPER:
                par = TB[n].parent.name
                Dn[n] = Dn[par] @ Quaternion().slerp((Ds[par].inverted() @ Ds[n]).to_quaternion(), k_up2 if not full else 1.0).to_matrix()

            Rw0 = {}
            for n in order:
                if ARMS.match(n):
                    Rw0[n] = Rs_pose[n]
                else:
                    Rw0[n] = Dn.get(n, Ds[n]) @ restT[n]

            for s in ('l', 'r'):
                ua, la, ha = 'upperarm_' + s, 'lowerarm_' + s, 'hand_' + s
                Dua = Rw0[ua] @ restT[ua].inverted()
                Dla = Rw0[la] @ restT[la].inverted()
                q_el = (restT[la].inverted() @ Dua.inverted() @ Dla @ restT[la]).to_quaternion()
                if q_el.w < 0:
                    q_el.negate()
                tw_el = 2.0 * math.atan2(q_el.y, max(q_el.w, 1e-8))
                cos_b = max(0.0, Rw0[ua].col[1].normalized().dot(Rw0[la].col[1].normalized()))
                Rw0[ua] = Quaternion(Rw0[ua].col[1].normalized(), 0.55 * cos_b * tw_el).to_matrix() @ Rw0[ua]
                Dua2 = Rw0[ua] @ restT[ua].inverted()
                q_el2 = (restT[la].inverted() @ Dua2.inverted() @ Dla @ restT[la]).to_quaternion()
                if q_el2.w < 0:
                    q_el2.negate()
                tw_rem = 2.0 * math.atan2(q_el2.y, max(q_el2.w, 1e-8))
                tw_cap = MAX_EL_TWIST * math.tanh(tw_rem / MAX_EL_TWIST)
                if abs(tw_rem - tw_cap) > 1e-4:
                    Rw0[la] = Quaternion(Rw0[la].col[1].normalized(), tw_cap - tw_rem).to_matrix() @ Rw0[la]
                M_wr = (Rs_pose[la].inverted() @ Rs_pose[ha]) @ R0_wr[s].inverted()
                qw = M_wr.to_quaternion()
                if qw.w < 0:
                    qw.negate()
                qt = Quaternion((qw.w, 0.0, qw.y, 0.0)).normalized()
                qs = qw @ qt.inverted()
                if qs.w < 0:
                    qs.negate()
                qt_c = Quaternion((0.0, 1.0, 0.0), MAX_WR_TWIST * math.tanh(2.0 * math.atan2(qt.y, max(qt.w, 1e-8)) / MAX_WR_TWIST))
                sv = Vector((qs.x, qs.y, qs.z))
                ang_s = MAX_WR_SWING * math.tanh(2.0 * math.atan2(sv.length, max(qs.w, 1e-8)) / MAX_WR_SWING)
                qs_c = Quaternion(sv.normalized(), ang_s) if sv.length > 1e-8 else Quaternion()
                Rw0[ha] = Rw0[la] @ (qs_c @ qt_c).to_matrix() @ R0_wr[s]
                Rha_delta = Rw0[ha] @ Rs_pose[ha].inverted()
                for fn_b in TB[ha].children_recursive:
                    Rw0[fn_b.name] = Rha_delta @ Rs_pose[fn_b.name]

            if POSTURE < 1 and not full:
                f = Dn['pelvis'] @ FWD0
                f = (f - U * f.dot(U)).normalized()
                ax = f.cross(U).normalized()
                for n in POSTURE_BONES:
                    d = Rw0[n].col[1]
                    pitch = math.atan2(d.dot(f), d.dot(U))
                    if pitch > 0:
                        Rw0[n] = Matrix.Rotation(pitch * (1 - POSTURE), 3, ax) @ Rw0[n]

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

            Pw = {}
            basis = {}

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
                            if dn < 0:
                                off = off - U * dn * (1 - k_up)
                        head = TB[n].head_local + off
                        if n == 'pelvis' and fx is not None:
                            head = head + fx
                        loc = relT[n].to_3x3().inverted() @ ((Pp.inverted() @ head) - relT[n].translation)
                    B4 = Matrix.Translation(loc) @ R3.to_4x4()
                    basis[n] = (R3, loc)
                    Pw[n] = Pp @ relT[n] @ B4

            solve(Rw0, fix)
            Rt = Pw['root'].translation.copy()
            Rs = SM @ src.pose.bones['root'].head
            if not full:
                cs = sum((SM @ src.pose.bones[n].head for n in COM), Vector()) / len(COM)
                cs_rel = KLEG * (cs - Rs)
                if robe_gait:
                    cs_rel = cs_rel + FWD0 * (cs_rel.dot(FWD0) * (k_stride - 1.0)) + SIDE0 * (cs_rel.dot(SIDE0) * (0.85 - 1.0))
                elif robe_stand_narrow:
                    cs_rel = cs_rel + FWD0 * (cs_rel.dot(FWD0) * (k_stride - 1.0)) + SIDE0 * (cs_rel.dot(SIDE0) * (k_side_stand - 1.0))
                ct = sum((Pw[n].translation for n in COM), Vector()) / len(COM)
                dlt = (Rt + cs_rel) - ct
                dlt = dlt - U * dlt.dot(U)
                fix = fix + dlt
                solve(Rw0, fix)

            Rw = dict(Rw0)
            targets = {}
            need_drop = 0.0
            for t, c, f in LEGS:
                H = Pw[t].translation.copy()
                K = Pw[c].translation.copy()
                A = Pw[f].translation.copy()
                As = SM @ src.pose.bones[f].head
                T = Rt + KLEG * (As - Rs)
                hz_f = restH[f].dot(U) + KLEG * (As - restHS[f]).dot(U)
                sd = Pw['root'].to_3x3() @ TB['root'].matrix_local.to_3x3().inverted() @ SIDE0
                T = T + sd * ((As - Rs).dot(sd) * (HIPW - KLEG))
                if robe_stand_narrow:
                    fw_r = Pw['root'].to_3x3() @ TB['root'].matrix_local.to_3x3().inverted() @ FWD0
                    fw_r = (fw_r - U * fw_r.dot(U)).normalized()
                    sd_r = (sd - U * sd.dot(U)).normalized()
                    d_rel = KLEG * ((As - Rs) - (restHS[f] - restHS['root']))
                    T = T + fw_r * (d_rel.dot(fw_r) * (k_stride - 1.0)) + sd_r * (d_rel.dot(sd_r) * (k_side_stand - 1.0))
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
                    hz_f = restH[f].dot(U) + dz_use
                    if w_sw > 0.0:
                        bn_ball = 'ball_' + f.split('_')[1]
                        v_f2b = Rw0[f] @ (restT[f].inverted() @ (TB[bn_ball].head_local - TB[f].head_local))
                        v_b2t = Rw0[bn_ball] @ (restT[bn_ball].inverted() @ (TB[bn_ball].tail_local - TB[bn_ball].head_local))
                        min_hz = max(
                            restH[bn_ball].dot(U) + 0.006 * Hm * w_sw - v_f2b.dot(U),
                            TB[bn_ball].tail_local.dot(U) + 0.006 * Hm * w_sw - (v_f2b + v_b2t).dot(U),
                        )
                        if hz_f < min_hz:
                            hz_f = min_hz
                T = T + U * (hz_f - T.dot(U))
                targets[f] = T
                L1 = (K - H).length
                L2 = (A - K).length
                v = T - H
                max_d = (L1 + L2) * 0.992
                if v.length > max_d:
                    b_q = -v.dot(U)
                    c_q = v.length_squared - max_d * max_d
                    dz = b_q - math.sqrt(max(0.0, b_q * b_q - c_q))
                    need_drop = max(need_drop, max(0.0, dz))
                d = min(max(v.length, abs(L1 - L2) + 1e-4), (L1 + L2) * 0.9995)
                vn = v.normalized()
                Dt = Rw0[t] @ restT[t].inverted()
                hinge = Dt @ SIDE0
                front = Dt @ FWD0
                pole = hinge.cross(vn)
                if pole.dot(front) < 0:
                    pole = -pole
                pole.normalize()
                hn = vn.cross(pole).normalized()
                if hn.dot(hinge) < 0:
                    hn = -hn
                a = (L1 * L1 + d * d - L2 * L2) / (2 * d)
                h = max(L1 * L1 - a * a, 0) ** 0.5
                K2 = H + vn * a + pole * h
                A2 = H + vn * d
                R1 = frame(K2 - H, hn) @ frame(K - H, hinge).transposed()
                hc = R1 @ (Rw0[c] @ restT[c].inverted() @ SIDE0)
                R2 = frame(A2 - K2, hn) @ frame(R1 @ (A - K), hc).transposed()
                Rw[t] = R1 @ Rw0[t]
                Rw[c] = R2 @ R1 @ Rw0[c]

            solve(Rw, fix)
            over = max(0.0, max((Pw[f].translation - targets[f]).dot(U) for _, _, f in LEGS))
            return basis, over, need_drop, fix

        max_dz = 0.0
        if not full_clip:
            for fr in range(f0, f1 + 1):
                _, _, nd, _ = build_pose(fr, Vector((0, 0, 0)))
                if nd > max_dz:
                    max_dz = nd
        clip_fix0 = -U * min(max_dz, 0.045 * Hm)
        for fr in range(f0, f1 + 1):
            fix = clip_fix0.copy()
            basis, over, _, _ = build_pose(fr, fix)
            if over >= 0.002:
                for _ in range(3):
                    fix = fix - U * (over + 0.002)
                    basis, over, _, _ = build_pose(fr, fix)
                    if over < 0.002:
                        break
            for n in order:
                pb = arm.pose.bones[n]
                R3, loc = basis[n]
                q = R3.to_quaternion()
                if n in prev and prev[n].dot(q) < 0:
                    q.negate()
                prev[n] = q
                pb.rotation_quaternion = q
                pb.keyframe_insert('rotation_quaternion', frame=fr, group=n)
                if n in ('root', 'pelvis'):
                    pb.location = loc
                    pb.keyframe_insert('location', frame=fr, group=n)
        arm.animation_data.action = None
        made.append((clip.name, act, (f0, f1)))

    src.animation_data.action = None
    for clip in clips:
        bpy.data.actions.remove(clip)
    bpy.data.objects.remove(src)
    for name, act, _ in made:
        act.name = name
    print('clips', [(n, r) for n, _, r in made])

    for x in bpy.context.selected_objects:
        x.select_set(False)
    for o in (arm, body):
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
        export_image_quality=78,
        export_yup=True,
        export_draco_mesh_compression_enable=True,
    )
    bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(OUT)[0] + '.blend')
    print('done', OUT, os.path.getsize(OUT), 'bytes')


main()
