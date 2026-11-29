# Surgically remove Farmgirl's underskirt cavity cap / knee spikes and lower-body seam tears
# starting from her locked backup (farmgirl_cloth_KEEP.glb), keeping her armature and all 9 clips intact.
# Usage:
#   blender.exe -b --factory-startup --python-exit-code 1 -P tools/bake/fix_farmgirl_spikes.py -- IN_KEEP.glb OUT_cloth.glb
from collections import deque
import math
import os
import sys
import bmesh
import bpy
import numpy as np
from mathutils import Vector


def _seg_closest(p, a, b):
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-12:
        return a.copy(), 0.0
    k = min(1.0, max(0.0, (p - a).dot(ab) / l2))
    return a + ab * k, k


def _vkey(co):
    return (int(round(co.x * 10000)), int(round(co.y * 10000)), int(round(co.z * 10000)))


def main():
    args = sys.argv[sys.argv.index('--') + 1:]
    in_path = args[0] if len(args) > 0 else 'C:/BoK16-9HD/art/characters/_bake/farmgirl_tripo/farmgirl_cloth_KEEP.glb'
    out_path = args[1] if len(args) > 1 else 'C:/BoK16-9HD/art/characters/_bake/farmgirl_tripo/farmgirl_cloth.glb'

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=in_path)

    arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    meshes = [
        o for o in bpy.data.objects
        if o.type == 'MESH' and (o.parent == arm or any(m.type == 'ARMATURE' and m.object == arm for m in o.modifiers))
    ]
    body = bpy.data.objects.get('body') or meshes[0]
    me = body.data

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

    M = arm.matrix_world
    TB = arm.data.bones
    bm_w = body.matrix_world
    bm_inv = bm_w.inverted()
    nm_w = bm_w.to_3x3().inverted().transposed()
    nm_inv = bm_w.to_3x3().transposed()

    Vw = np.array([tuple(bm_w @ v.co) for v in me.vertices])
    zmin = float(Vw[:, 2].min())
    Hm = float(Vw[:, 2].max() - zmin)
    sx_l = 1.0 if (M @ TB['thigh_l'].head_local).x >= 0.0 else -1.0

    # Measure outer skirt silhouette radius at z = 0.22..0.32H
    band = Vw[(Vw[:, 2] >= zmin + 0.22 * Hm) & (Vw[:, 2] <= zmin + 0.32 * Hm) & (np.abs(Vw[:, 0]) < 0.24 * Hm)]
    cx = 0.5 * (float(np.percentile(band[:, 0], 5)) + float(np.percentile(band[:, 0], 95)))
    cy = 0.5 * (float(np.percentile(band[:, 1], 5)) + float(np.percentile(band[:, 1], 95)))
    nb = 36
    r_outer = []
    for b in range(nb):
        th = (b + 0.5) * 2.0 * math.pi / nb
        rs = [
            math.hypot(pt[0] - cx, pt[1] - cy) for pt in band
            if abs(((math.atan2(pt[0] - cx, -(pt[1] - cy)) % (2.0 * math.pi)) - th + math.pi) % (2.0 * math.pi) - math.pi) < (math.pi / nb) * 1.5
        ]
        r_outer.append(float(np.percentile(rs, 95)) if rs else 0.14 * Hm)

    img_tex = next((im for im in bpy.data.images if 'base' in im.name.lower() and im.size[0] > 0), None)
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

    uv_orig = me.uv_layers.active.data if me.uv_layers.active else None

    leg_segs = {
        'l': (M @ TB['foot_l'].head_local, M @ TB['calf_l'].head_local, M @ TB['thigh_l'].head_local),
        'r': (M @ TB['foot_r'].head_local, M @ TB['calf_r'].head_local, M @ TB['thigh_r'].head_local),
    }

    # Build welded face adjacency across UV seams
    v_keys = [_vkey(bm_w @ v.co) for v in me.vertices]
    e2f = {}
    for poly in me.polygons:
        vs = [v_keys[vi] for vi in poly.vertices]
        for a, b in zip(vs, vs[1:] + vs[:1]):
            ek = (a, b) if a < b else (b, a)
            e2f.setdefault(ek, []).append(poly.index)
    face_adj = [[] for _ in range(len(me.polygons))]
    for fis in e2f.values():
        if len(fis) >= 2:
            for i_f in fis:
                for j_f in fis:
                    if i_f != j_f and j_f not in face_adj[i_f]:
                        face_adj[i_f].append(j_f)

    # Identify and flood-fill Tripo's dark underskirt bottom cap (0.155H .. 0.305H) bridging hem and legs
    f_info = {}
    seeds = []
    for poly in me.polygons:
        c = bm_w @ poly.center
        zf = (c.z - zmin) / Hm
        if not (0.155 < zf < 0.305) or abs(c.x - cx) > 0.22 * Hm:
            continue
        n = (nm_w @ poly.normal).normalized()
        ang = math.atan2(c.x - cx, -(c.y - cy)) % (2.0 * math.pi)
        ro = r_outer[int(ang / (2.0 * math.pi / nb)) % nb]
        rv = Vector((c.x - cx, c.y - cy, 0.0))
        r = rv.length
        n_rad = n.dot(rv / r) if r > 1e-6 else 0.0
        ql, _ = _seg_closest(c, leg_segs['l'][0], leg_segs['l'][1])
        qr, _ = _seg_closest(c, leg_segs['r'][0], leg_segs['r'][1])
        qa = ql if (c - ql).length < (c - qr).length else qr
        av = Vector((c.x - qa.x, c.y - qa.y, 0.0))
        d_leg = av.length
        n_leg = n.dot(av / d_leg) if d_leg > 1e-6 else 0.0
        if uv_orig is not None and len(poly.loop_indices):
            uv_m = sum((uv_orig[li].uv for li in poly.loop_indices), Vector((0.0, 0.0))) / len(poly.loop_indices)
            luma = float(np.mean(_sample_uv(uv_m)))
        else:
            luma = 0.2
        f_info[poly.index] = (c, zf, r, ro, n, n_rad, d_leg, n_leg, luma)
        if (n.z < -0.60 and r < ro - 0.015 * Hm) or (luma < 0.042 and r < ro - 0.020 * Hm and zf > 0.195):
            seeds.append(poly.index)

    visited = set(seeds)
    q = deque(seeds)
    while q:
        fi = q.popleft()
        for nfi in face_adj[fi]:
            if nfi in visited or nfi not in f_info:
                continue
            c, zf, r, ro, n, n_rad, d_leg, n_leg, luma = f_info[nfi]
            if r > ro - 0.014 * Hm and n_rad > 0.12 and n.z > -0.50:
                continue
            if zf < 0.234 and d_leg < 0.052 * Hm and n_leg > 0.22 and n.z > -0.35 and luma >= 0.050:
                continue
            if n.z < -0.35 or luma < 0.045 or n_rad < -0.20:
                visited.add(nfi)
                q.append(nfi)

    # Connected components after deleting cap faces; remove interior scraps, keep main + 2 leg components
    seen_f = set(visited)
    leg_comps = []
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
        zs_c = [((bm_w @ me.polygons[u].center).z - zmin) / Hm for u in comp]
        zlo_c, zhi_c = min(zs_c), max(zs_c)
        if len(comp) < 150 and zlo_c > 0.14 and zhi_c < 0.32:
            visited.update(comp)
        elif zhi_c < 0.32:
            mean_x = sum((bm_w @ me.polygons[u].center).x for u in comp) / len(comp)
            s_tag = 'l' if (mean_x - cx) * sx_l >= 0.0 else 'r'
            leg_comps.append((s_tag, comp))
        else:
            main_count += 1

    orig_loop_cn = {
        (poly.index, poly.vertices[li]): tuple(me.corner_normals[p_li].vector)
        for poly in me.polygons
        for li, p_li in enumerate(poly.loop_indices)
    }

    gid = {g.name: g.index for g in body.vertex_groups}
    skirt_gs = {g.index for g in body.vertex_groups if g.name.startswith('cloth_skirt_')}
    apron_gs = {g.index for g in body.vertex_groups if g.name.startswith('cloth_apron_')}
    all_cloth_gs = skirt_gs | apron_gs
    lower_bad_main = {
        gid[n] for n in ('root', 'calf_l', 'calf_r', 'foot_l', 'foot_r', 'ball_l', 'ball_r')
        if n in gid
    }

    # Precompute 10 skirt chain bottom and upper-skirt angles from rest bone positions
    skirt_hem_gids = []
    skirt_thetas = []
    skirt_upper_chains = []
    for k in range(10):
        bn = f'cloth_skirt_{k}_2'
        if bn in TB and bn in gid:
            tp = M @ TB[bn].tail_local
            skirt_hem_gids.append(gid[bn])
            skirt_thetas.append(math.atan2(tp.x - cx, -(tp.y - cy)) % (2.0 * math.pi))
        bn0 = f'cloth_skirt_{k}_0'
        bn1 = f'cloth_skirt_{k}_1'
        if bn1 in TB and bn1 in gid:
            hp = M @ TB[bn1].head_local
            skirt_upper_chains.append((
                gid.get(bn0),
                gid[bn1],
                math.atan2(hp.x - cx, -(hp.y - cy)) % (2.0 * math.pi),
            ))

    leg_face_side = {}
    for s_tag, comp in leg_comps:
        si = 0 if s_tag == 'l' else 1
        for fi in comp:
            leg_face_side[fi] = si

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    orig_vi_layer = bm.verts.layers.int.new('orig_vi')
    orig_fi_layer = bm.faces.layers.int.new('orig_fi')
    leg_side_layer = bm.faces.layers.int.new('leg_side')
    deform_layer = bm.verts.layers.deform.verify()
    uv_layer = bm.loops.layers.uv.active

    for v in bm.verts:
        v[orig_vi_layer] = v.index
    for f in bm.faces:
        f[orig_fi_layer] = f.index
        f[leg_side_layer] = leg_face_side.get(f.index, -1)

    if visited:
        bmesh.ops.delete(bm, geom=[bm.faces[fi] for fi in visited], context='FACES')
        orphans = [v for v in bm.verts if not v.link_faces]
        if orphans:
            bmesh.ops.delete(bm, geom=orphans, context='VERTS')

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Separate any pinch vertex shared across main vs left leg vs right leg
    for v in list(bm.verts):
        side_groups = {f[leg_side_layer] for f in v.link_faces}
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
            faces_sg = [f for f in list(v.link_faces) if f[leg_side_layer] == sg]
            for f_old in faces_sg:
                vs_new = [vn_p if fv == v else fv for fv in f_old.verts]
                uvs_old = [lp[uv_layer].uv.copy() for lp in f_old.loops] if uv_layer is not None else None
                ofi_old = f_old[orig_fi_layer]
                lsi_old = f_old[leg_side_layer]
                bm.faces.remove(f_old)
                try:
                    f_new = bm.faces.new(vs_new)
                    f_new[orig_fi_layer] = ofi_old
                    f_new[leg_side_layer] = lsi_old
                    if uvs_old is not None:
                        for lp, uvc in zip(f_new.loops, uvs_old):
                            lp[uv_layer].uv = uvc
                except ValueError:
                    pass

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Strip cloth_* and opposite-leg/root weights on legs; close stocking tops cleanly inside the skirt
    sleeve_v_axis = {}
    n_cap_polys = 0
    leg_vert_side = {}
    for side_i, s_tag in ((0, 'l'), (1, 'r')):
        s_faces = [f for f in bm.faces if f[leg_side_layer] == side_i]
        if not s_faces:
            continue
        o_tag = 'r' if s_tag == 'l' else 'l'
        opp_gs = {gid[f'{bn}_{o_tag}'] for bn in ('thigh', 'calf', 'foot', 'ball') if f'{bn}_{o_tag}' in gid}
        extra_bad = {gid[n] for n in ('root', 'pelvis') if n in gid}
        strip_gs = opp_gs | all_cloth_gs | extra_bad
        seen_lv = set()
        for f in s_faces:
            for v in f.verts:
                leg_vert_side[v.index] = side_i
                if v.index in seen_lv:
                    continue
                seen_lv.add(v.index)
                dv = v[deform_layer]
                removed = False
                for g_bad in list(dv.keys()):
                    if g_bad in strip_gs:
                        del dv[g_bad]
                        removed = True
                if removed and len(dv) > 0:
                    tot_w = sum(dv.values())
                    if tot_w > 1e-6:
                        for gk in list(dv.keys()):
                            dv[gk] /= tot_w
                elif len(dv) == 0 and f'calf_{s_tag}' in gid:
                    dv[gid[f'calf_{s_tag}']] = 1.0

        a_bot, a_mid, a_top = leg_segs[s_tag]
        uvs_tri = None
        med_luma = 0.0
        if uv_layer is not None:
            mid_recs = []
            for f in s_faces:
                fc = bm_w @ f.calc_center_median()
                zf = (fc.z - zmin) / Hm
                nz = (nm_w @ f.normal).normalized().z
                if not (0.125 <= zf <= 0.185 and -0.25 <= nz <= 0.60 and len(f.loops) >= 3):
                    continue
                u3 = [lp[uv_layer].uv.copy() for lp in f.loops[:3]]
                span = max((u3[1] - u3[0]).length, (u3[2] - u3[0]).length)
                if span < 1e-4:
                    continue
                rgb = _sample_uv((u3[0] + u3[1] + u3[2]) / 3.0)
                luma = float(np.mean(rgb))
                mid_recs.append((luma, rgb, u3, span))
            clean_recs = [r for r in mid_recs if 0.065 < r[0] < 0.45]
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

        if uv_layer is not None and uvs_tri is not None and med_luma > 0.08:
            for f in s_faces:
                for lp in f.loops:
                    vw_p = bm_w @ lp.vert.co
                    if vw_p.z <= zmin + 0.185 * Hm:
                        continue
                    luma_lp = float(np.mean(_sample_uv(lp[uv_layer].uv)))
                    if luma_lp < 0.55 * med_luma or luma_lp < 0.070:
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

        ring_verts = {0: {}, 1: {}, 2: {}, 3: {}, 4: {}}
        bedge_list = []
        for recs in edge_recs.values():
            if len(recs) != 1:
                continue
            va, vb, ka, kb, uva, uvb = recs[0]
            paw = bm_w @ va.co
            pbw = bm_w @ vb.co
            if min(paw.z, pbw.z) <= zmin + 0.16 * Hm:
                continue
            ring_verts[0][ka] = va
            ring_verts[0][kb] = vb
            bedge_list.append((va, vb, ka, kb, uva, uvb))

        if not bedge_list:
            continue

        p0_list = [bm_w @ v0.co for v0 in ring_verts[0].values()]
        cx_c = sum(p.x for p in p0_list) / len(p0_list)
        cy_c = sum(p.y for p in p0_list) / len(p0_list)
        cz_c = sum(p.z for p in p0_list) / len(p0_list)
        z_col_max = max(p.z for p in p0_list)
        z_top = max(z_col_max + 0.085 * Hm, zmin + 0.345 * Hm)
        c_bot = Vector((cx_c, cy_c, cz_c))
        c_top = Vector((0.55 * cx_c + 0.45 * cx, cy + 0.012 * Hm, z_top))
        g_calf = gid.get(f'calf_{s_tag}')
        g_thigh = gid.get(f'thigh_{s_tag}')
        g_pelvis = gid.get('pelvis')

        def _assign_sleeve_weights(vn_s, pw_pt, wc, wt, wsk):
            dv = vn_s[deform_layer]
            if g_calf is not None and wc > 1e-5:
                dv[g_calf] = wc
            if g_thigh is not None and wt > 1e-5:
                dv[g_thigh] = dv.get(g_thigh, 0.0) + wt
            if wsk > 1e-5 and skirt_upper_chains:
                th_p = math.atan2(pw_pt.x - cx, -(pw_pt.y - cy)) % (2.0 * math.pi)
                ranked_c = sorted(
                    skirt_upper_chains,
                    key=lambda item: abs(((th_p - item[2] + math.pi) % (2.0 * math.pi)) - math.pi),
                )
                g0a, g1a, th_a = ranked_c[0]
                g0b, g1b, th_b = ranked_c[1]
                da = max(1e-4, abs(((th_p - th_a + math.pi) % (2.0 * math.pi)) - math.pi))
                db = max(1e-4, abs(((th_p - th_b + math.pi) % (2.0 * math.pi)) - math.pi))
                wa = db / (da + db)
                wb = 1.0 - wa
                dv[g1a] = dv.get(g1a, 0.0) + wsk * 0.70 * wa
                if g0a is not None:
                    dv[g0a] = dv.get(g0a, 0.0) + wsk * 0.20 * wa
                dv[g1b] = dv.get(g1b, 0.0) + wsk * 0.70 * wb
                if g0b is not None:
                    dv[g0b] = dv.get(g0b, 0.0) + wsk * 0.20 * wb
                if g_pelvis is not None:
                    dv[g_pelvis] = dv.get(g_pelvis, 0.0) + wsk * 0.10
            elif g_thigh is not None and wsk > 1e-5:
                dv[g_thigh] = dv.get(g_thigh, 0.0) + wsk
            norm_s = sum(dv.values())
            if norm_s > 1e-6:
                for gk in list(dv.keys()):
                    dv[gk] /= norm_s

        ring_specs = (
            (1, 0.25, 0.76, 0.025 * Hm, 0.64, 0.12, 0.24),
            (2, 0.50, 0.58, 0.020 * Hm, 0.30, 0.16, 0.54),
            (3, 0.75, 0.40, 0.015 * Hm, 0.08, 0.14, 0.78),
            (4, 1.00, 0.22, 0.010 * Hm, 0.00, 0.10, 0.90),
        )
        ang_by_k = {}
        for kv, v0 in ring_verts[0].items():
            p0_w = bm_w @ v0.co
            rad0 = Vector((p0_w.x - cx_c, p0_w.y - cy_c, 0.0))
            r0_len = rad0.length
            rn_dir = rad0 / r0_len if r0_len > 1e-6 else Vector((1.0, 0.0, 0.0))
            ang_by_k[kv] = math.atan2(rn_dir.x, -rn_dir.y)
            for ri, u, r_scale, r_max, wc, wt, wsk in ring_specs:
                cent_xy = c_bot.lerp(c_top, u)
                z_ri = max(p0_w.z + 0.004 * ri * Hm, p0_w.z * (1.0 - u) + z_top * u)
                r_i = min(max(r0_len * r_scale, 0.006 * Hm), r_max)
                pi_w = Vector((cent_xy.x + rn_dir.x * r_i, cent_xy.y + rn_dir.y * r_i, z_ri))
                vni = bm.verts.new(bm_inv @ pi_w)
                vni[orig_vi_layer] = -1
                _assign_sleeve_weights(vni, pi_w, wc, wt, wsk)
                ring_verts[ri][kv] = vni
                sleeve_v_axis[vni] = (nm_inv @ rn_dir).normalized()

        p_cap_w = Vector((c_top.x, c_top.y, z_top + 0.006 * Hm))
        v_cap = bm.verts.new(bm_inv @ p_cap_w)
        v_cap[orig_vi_layer] = -1
        _assign_sleeve_weights(v_cap, p_cap_w, 0.00, 0.10, 0.90)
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
            if (nm_w @ nf.normal).dot(out_ref) < 0.0:
                nf.normal_flip()
                uv_seq = list(reversed(uv_seq))
            nf[orig_fi_layer] = -1
            nf[leg_side_layer] = side_i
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
            if uvs_tri is not None:
                uva_c = _patch_uv(ang_by_k[ka])
                uvb_c = _patch_uv(ang_by_k[kb])
                uv_cap = _patch_uv(0.5 * (ang_by_k[ka] + ang_by_k[kb]))
            else:
                uva_c, uvb_c, uv_cap = uva, uvb, 0.5 * (uva + uvb)
            prev_a, prev_b = va0, vb0
            for ri in (1, 2, 3, 4):
                curr_a, curr_b = ring_verts[ri][ka], ring_verts[ri][kb]
                if _make_face_checked([prev_b, prev_a, curr_a, curr_b], [uvb_c, uva_c, uva_c, uvb_c], out_dir) is not None:
                    n_cap_polys += 1
                prev_a, prev_b = curr_a, curr_b
            if _make_face_checked([prev_b, prev_a, v_cap], [uvb_c, uva_c, uv_cap], Vector((0.0, 0.0, 1.0))) is not None:
                n_cap_polys += 1

    # Strip calf/foot/ball/root & low thigh bleed on main skirt vertices (zf < 0.36) -> cloth_skirt_*
    skirt_cleaned = 0
    g_th_l = gid.get('thigh_l')
    g_th_r = gid.get('thigh_r')
    for v in bm.verts:
        if v.index in leg_vert_side or v[orig_vi_layer] < 0:
            continue
        pw = bm_w @ v.co
        zf = (pw.z - zmin) / Hm
        if zf >= 0.36:
            continue
        dv = v[deform_layer]
        bad_set = set(lower_bad_main)
        if zf < 0.24:
            if g_th_l is not None:
                bad_set.add(g_th_l)
            if g_th_r is not None:
                bad_set.add(g_th_r)
        bad_w = sum(w for g, w in dv.items() if g in bad_set)
        if bad_w <= 1e-4:
            continue
        cur_cloth = {g: w for g, w in dv.items() if g in skirt_gs and w > 1e-4}
        tot_w = sum(dv.values())
        if zf < 0.24 or sum(cur_cloth.values()) > 0.08 or bad_w > 0.20:
            for gb in list(dv.keys()):
                if gb in bad_set:
                    del dv[gb]
            if cur_cloth:
                sc_c = sum(cur_cloth.values())
                for gc, wc in cur_cloth.items():
                    dv[gc] = dv.get(gc, 0.0) + bad_w * (wc / sc_c)
            elif skirt_hem_gids:
                ang = math.atan2(pw.x - cx, -(pw.y - cy)) % (2.0 * math.pi)
                ranked = sorted(
                    range(len(skirt_hem_gids)),
                    key=lambda idx: abs(((ang - skirt_thetas[idx] + math.pi) % (2.0 * math.pi)) - math.pi),
                )
                i0, i1 = ranked[0], ranked[1]
                d0 = max(1e-4, abs(((ang - skirt_thetas[i0] + math.pi) % (2.0 * math.pi)) - math.pi))
                d1 = max(1e-4, abs(((ang - skirt_thetas[i1] + math.pi) % (2.0 * math.pi)) - math.pi))
                w0 = d1 / (d0 + d1)
                w1 = 1.0 - w0
                dv[skirt_hem_gids[i0]] = dv.get(skirt_hem_gids[i0], 0.0) + bad_w * w0
                dv[skirt_hem_gids[i1]] = dv.get(skirt_hem_gids[i1], 0.0) + bad_w * w1
            norm_t = sum(dv.values())
            if norm_t > 1e-6:
                for gk in list(dv.keys()):
                    dv[gk] /= norm_t
            skirt_cleaned += 1

    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    loop_normals = []
    final_vert_comp = {}
    for f in bm.faces:
        ofi = f[orig_fi_layer]
        lsi = f[leg_side_layer]
        f_n_obj = tuple(f.normal)
        for lp in f.loops:
            final_vert_comp[lp.vert.index] = lsi
            if ofi >= 0:
                loop_normals.append(orig_loop_cn.get((ofi, lp.vert[orig_vi_layer]), f_n_obj))
            else:
                loop_normals.append(tuple(sleeve_v_axis.get(lp.vert, f.normal)))

    bm.to_mesh(me)
    bm.free()
    if len(loop_normals) == len(me.loops):
        me.normals_split_custom_set(loop_normals)
    me.update()

    # Unify coincident UV-seam vertex weights in lower body & legs (zf < 0.54) within each component
    vg = body.vertex_groups
    seam_buckets = {}
    for v_u in me.vertices:
        pw_u = bm_w @ v_u.co
        if (pw_u.z - zmin) / Hm >= 0.54:
            continue
        cid = final_vert_comp.get(v_u.index, -1)
        key_u = (cid, int(round(pw_u.x * 10000)), int(round(pw_u.y * 10000)), int(round(pw_u.z * 10000)))
        seam_buckets.setdefault(key_u, []).append(v_u.index)
    seam_unified = 0
    for vis_u in seam_buckets.values():
        if len(vis_u) < 2:
            continue
        w_sum = {}
        for vi_u in vis_u:
            for e in me.vertices[vi_u].groups:
                if e.weight > 1e-5:
                    w_sum[e.group] = w_sum.get(e.group, 0.0) + e.weight
        if not w_sum:
            continue
        top4 = sorted([(w / len(vis_u), g) for g, w in w_sum.items() if w / len(vis_u) > 1e-4], reverse=True)[:4]
        if not top4:
            continue
        sw_u = sum(w for w, _ in top4)
        for vi_u in vis_u:
            v_obj = me.vertices[vi_u]
            for gg in [e.group for e in v_obj.groups]:
                vg[gg].remove([vi_u])
            for w_v, gg in top4:
                vg[gg].add([vi_u], w_v / sw_u, 'REPLACE')
        seam_unified += len(vis_u)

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
    print(f'farmgirl spike fix: deleted_cap={len(visited)} main={main_count} legs={len(leg_comps)} '
          f'added_cap_polys={n_cap_polys} skirt_cleaned={skirt_cleaned} seam_unified={seam_unified} export={res}')


if __name__ == '__main__':
    main()
