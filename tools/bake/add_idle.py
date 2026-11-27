# Add a calm, seamless 72-frame standing idle clip ('idle_relaxed') to a rigged party-skeleton GLB,
# preserving every existing clip unchanged and exporting with the same settings as fit_party.py.
# "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/bake/add_idle.py -- IN_rigged.glb OUT.glb
import math
import os
import sys
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector


def _ensure_armature_axes(arm):
    """Derive armature-space cardinal axes from world (-Y front, +Z up) and thigh L/R."""
    mw3_inv = arm.matrix_world.to_3x3().inverted()
    bones = arm.data.bones
    up = (mw3_inv @ Vector((0.0, 0.0, 1.0))).normalized()
    fwd = (mw3_inv @ Vector((0.0, -1.0, 0.0))).normalized()
    left = up.cross(fwd).normalized()
    if 'thigh_l' in bones and 'thigh_r' in bones:
        if (bones['thigh_l'].head_local - bones['thigh_r'].head_local).dot(left) < 0.0:
            left = -left
    return up, fwd, left


def _bone_hierarchy(arm):
    """Return root-to-leaf bone order, relative rest transforms, rest rotations, and rest heads."""
    bones = arm.data.bones
    order = []

    def walk(b):
        order.append(b.name)
        for c in b.children:
            walk(c)

    for b in bones:
        if b.parent is None:
            walk(b)
    rel_t = {
        n: (bones[n].parent.matrix_local.inverted() @ bones[n].matrix_local)
        if bones[n].parent else bones[n].matrix_local.copy()
        for n in order
    }
    rest_r = {n: bones[n].matrix_local.to_3x3() for n in order}
    rest_h = {n: bones[n].head_local.copy() for n in order}
    return order, rel_t, rest_r, rest_h


def _solve_arm_adduction(arm, body, rest_h, up, fwd, left):
    """Find per-side upper-arm inward adduction (deg) keeping hands clear of body and thighs."""
    vg = {g.name: g.index for g in body.vertex_groups}
    arm_prefixes = (
        'clavicle_', 'upperarm_', 'lowerarm_', 'hand_',
        'thumb_', 'index_', 'middle_', 'ring_', 'pinky_',
    )
    arm_groups = {vg[k] for k in vg if k.startswith(arm_prefixes)}
    b2a = arm.matrix_world.inverted() @ body.matrix_world
    verts_a = [b2a @ v.co for v in body.data.vertices]

    adduct = {}
    for side, sgn in (('l', 1.0), ('r', -1.0)):
        lat = left * sgn
        cl = rest_h['clavicle_' + side]
        sh = rest_h['upperarm_' + side]
        el = rest_h['lowerarm_' + side]
        wr = rest_h['hand_' + side]

        hg = vg.get('hand_' + side)
        tg = vg.get('thigh_' + side)
        h_pts = [
            verts_a[v.index] for v in body.data.vertices
            if hg is not None and any(e.group == hg and e.weight > 0.3 for e in v.groups)
        ]
        if not h_pts:
            h_pts = [wr]
        h_sample = h_pts[::2] if len(h_pts) > 2 else h_pts

        b_pts = np.array([
            tuple(verts_a[v.index]) for v in body.data.vertices
            if sum(e.weight for e in v.groups if e.group in arm_groups) < 0.1
            and verts_a[v.index].dot(lat) > 0.02
            and verts_a[v.index].dot(up) < sh.dot(up) - 0.25
        ])
        t_pts = np.array([
            tuple(verts_a[v.index]) for v in body.data.vertices
            if tg is not None and any(e.group == tg and e.weight > 0.2 for e in v.groups)
        ])

        best = 0.0
        for deg in np.arange(0.0, 42.5, 0.5):
            q_cl = Quaternion(fwd, math.radians(-sgn * 1.5))
            q_ua = Quaternion(left, math.radians(1.0)) @ Quaternion(fwd, math.radians(-sgn * deg)) @ q_cl
            q_la = Quaternion(left, math.radians(-3.0)) @ q_ua
            q_ha = Quaternion(fwd, math.radians(-sgn * 2.5)) @ q_la

            sh_p = cl + q_cl @ (sh - cl)
            el_p = sh_p + q_ua @ (el - sh)
            wr_p = el_p + q_la @ (wr - el)

            if wr_p.dot(lat) < sh_p.dot(lat) + 0.04:
                break
            if len(t_pts):
                d_wr_thigh = float(np.linalg.norm(t_pts - np.array(tuple(wr_p)), axis=1).min())
                if d_wr_thigh < 0.045:
                    break
            if len(b_pts):
                pts = np.array([tuple(wr_p + q_ha @ (p - wr)) for p in h_sample])
                d_mesh = min(float(np.linalg.norm(b_pts - p, axis=1).min()) for p in pts)
                if d_mesh < 0.022:
                    break
            best = float(deg)
        adduct[side] = best

    lo = min(adduct['l'], adduct['r'])
    for side in ('l', 'r'):
        adduct[side] = min(adduct[side], lo + 1.0)
    return adduct


def build_idle_relaxed(arm, body):
    """Create the 72-frame seamless 'idle_relaxed' action on the armature."""
    old = bpy.data.actions.get('idle_relaxed')
    if old is not None:
        bpy.data.actions.remove(old)
    for act in bpy.data.actions:
        act.use_fake_user = True

    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = None
    for track in list(arm.animation_data.nla_tracks):
        arm.animation_data.nla_tracks.remove(track)

    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()

    up, fwd, left = _ensure_armature_axes(arm)
    order, rel_t, rest_r, rest_h = _bone_hierarchy(arm)
    bones = arm.data.bones
    adduct = _solve_arm_adduction(arm, body, rest_h, up, fwd, left)
    print(f'idle_relaxed arm adduction (deg): l={adduct["l"]:.1f}, r={adduct["r"]:.1f}')

    arm.data.pose_position = 'POSE'
    act = bpy.data.actions.new('idle_relaxed')
    act.use_fake_user = True
    arm.animation_data.action = act

    legs = [('thigh_' + s, 'calf_' + s, 'foot_' + s, 'ball_' + s) for s in ('l', 'r')]
    d0_leg = {f: (rest_h[f] - rest_h[t]).length for t, _, f, _ in legs}
    leg_lock = {
        'thigh_l', 'thigh_r', 'calf_l', 'calf_r',
        'foot_l', 'foot_r', 'ball_l', 'ball_r',
    }

    prev = {}
    for fr in range(0, 73):
        phi = 0.0 if fr == 72 else (2.0 * math.pi * fr / 72.0)
        sway = math.sin(phi)
        breath = math.sin(phi - 0.5)
        turn = math.sin(phi + 0.9)

        d_own = {n: Matrix.Identity(3) for n in order}
        d_own['pelvis'] = Quaternion(fwd, math.radians(-0.45 * sway)).to_matrix()
        d_own['spine_01'] = Quaternion(fwd, math.radians(0.25 * sway)).to_matrix()
        d_own['spine_02'] = (
            Quaternion(left, math.radians(0.55 * breath))
            @ Quaternion(fwd, math.radians(0.25 * sway))
        ).to_matrix()
        d_own['spine_03'] = Quaternion(left, math.radians(0.70 * breath)).to_matrix()
        d_own['neck_01'] = (
            Quaternion(up, math.radians(0.70 * turn))
            @ Quaternion(left, math.radians(-0.30 * breath))
        ).to_matrix()
        d_own['Head'] = (
            Quaternion(up, math.radians(1.80 * turn))
            @ Quaternion(left, math.radians(-0.35 * breath))
            @ Quaternion(fwd, math.radians(0.35 * sway))
        ).to_matrix()

        for s, sgn in (('l', 1.0), ('r', -1.0)):
            d_own['clavicle_' + s] = Quaternion(fwd, math.radians(-sgn * (1.5 + 0.35 * breath))).to_matrix()
            d_own['upperarm_' + s] = (
                Quaternion(left, math.radians(1.0 - 0.35 * breath))
                @ Quaternion(fwd, math.radians(-sgn * (adduct[s] - 0.35 * breath)))
            ).to_matrix()
            d_own['lowerarm_' + s] = Quaternion(left, math.radians(-3.0 - 0.30 * breath)).to_matrix()
            d_own['hand_' + s] = Quaternion(fwd, math.radians(-sgn * 2.5)).to_matrix()

        d_tot = {}
        rw0 = {}
        for n in order:
            par = bones[n].parent.name if bones[n].parent else None
            if n in leg_lock or n.startswith('ball_leaf'):
                d_tot[n] = Matrix.Identity(3)
                rw0[n] = rest_r[n]
            else:
                dp = d_tot[par] if par else Matrix.Identity(3)
                d_tot[n] = dp @ d_own[n]
                rw0[n] = d_tot[n] @ rest_r[n]

        pel_off = left * (0.0055 * sway) - up * (0.0012 + 0.0004 * sway * sway)
        pw = {}
        basis = {}

        def solve_fk(rw, p_off):
            for n in order:
                par = bones[n].parent
                pp = pw[par.name] if par else Matrix.Identity(4)
                r3 = (pp.to_3x3() @ rel_t[n].to_3x3()).inverted() @ rw[n]
                loc = Vector()
                if n == 'pelvis':
                    head = rest_h['pelvis'] + p_off
                    loc = rel_t[n].to_3x3().inverted() @ ((pp.inverted() @ head) - rel_t[n].translation)
                basis[n] = (r3, loc)
                pw[n] = pp @ rel_t[n] @ (Matrix.Translation(loc) @ r3.to_4x4())

        # Keep leg targets within reach of rest leg length
        for _ in range(3):
            solve_fk(rw0, pel_off)
            stretch = max(
                (rest_h[f] - pw[t].translation).length - (d0_leg[f] - 0.0002)
                for t, _, f, _ in legs
            )
            if stretch <= 0.0:
                break
            pel_off = pel_off - up * (stretch + 0.0002)

        rw = dict(rw0)
        for t, c, f, b in legs:
            h_pos = pw[t].translation.copy()
            k_pos = pw[c].translation.copy()
            a_pos = pw[f].translation.copy()
            target = rest_h[f]

            l1 = (k_pos - h_pos).length
            l2 = (a_pos - k_pos).length
            v = target - h_pos
            d = min(max(v.length, abs(l1 - l2) + 1e-4), (l1 + l2) * 0.9999)
            vn = v.normalized()

            p0 = rest_h[c] - rest_h[t]
            pole = p0 - vn * p0.dot(vn)
            if pole.length < 1e-6:
                pole = fwd - vn * fwd.dot(vn)
            pole.normalize()

            a = (l1 * l1 + d * d - l2 * l2) / (2.0 * d)
            h_ik = max(l1 * l1 - a * a, 0.0) ** 0.5
            k2 = h_pos + vn * a + pole * h_ik
            a2 = h_pos + vn * d

            r1 = (k_pos - h_pos).rotation_difference(k2 - h_pos).to_matrix()
            r2 = (r1 @ (a_pos - k_pos)).rotation_difference(a2 - k2).to_matrix()
            rw[t] = r1 @ rw0[t]
            rw[c] = r2 @ r1 @ rw0[c]
            rw[f] = rest_r[f]
            rw[b] = rest_r[b]

        solve_fk(rw, pel_off)

        for n in order:
            pb = arm.pose.bones[n]
            r3, loc = basis[n]
            q = r3.to_quaternion()
            if n in prev and prev[n].dot(q) < 0.0:
                q.negate()
            prev[n] = q
            pb.rotation_quaternion = q
            pb.keyframe_insert('rotation_quaternion', frame=fr, group=n)
            if n in ('root', 'pelvis'):
                pb.location = loc
                pb.keyframe_insert('location', frame=fr, group=n)

    # Leave armature in clean rest pose with no active action (matching fit_party.py)
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()


def main():
    args = sys.argv[sys.argv.index('--') + 1:]
    in_path, out_path = args[0], args[1]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=in_path)

    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    meshes = [
        o for o in bpy.data.objects
        if o.type == 'MESH' and (
            o.parent == arm or any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers)
        )
    ]
    body = bpy.data.objects.get('body') or meshes[0]

    build_idle_relaxed(arm, body)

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
    print('exported:', out_path, res, 'actions:', [a.name for a in bpy.data.actions])


if __name__ == '__main__':
    main()
