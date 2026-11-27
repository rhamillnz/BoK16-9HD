# Measure L/R leg weight mixing, max stretched leg/garment edges, and render before/after crotch & stride checks.
# Usage: blender -b -P tools/bake/verify_crotch.py -- <before|after> [char1 ...]
import json
import os
import sys
from collections import deque
import bmesh
import bpy
from mathutils import Vector
from mathutils.geometry import intersect_point_line

args = sys.argv[sys.argv.index('--') + 1:]
WHICH = args[0]
FILTER = set(args[1:]) if len(args) > 1 else None

GARMENTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'garments.json')
with open(GARMENTS_PATH, 'r', encoding='utf-8') as f:
    GARMENTS = json.load(f)

TROUSER_CHARS = [c for c, g in GARMENTS.items() if g.get('legs') == 'trousers']
OUT_ROOT = 'C:/BoK16-9HD/shots/_tmp_crotch'


def _glb_path(ch):
    if WHICH == 'before':
        return f'C:/BoK16-9HD/public/models/compare/{ch}_cloth.glb'
    return f'C:/BoK16-9HD/art/characters/_bake/{ch}_tripo/{ch}_cloth.glb'


def _seg_dist(p, a, b):
    _, k = intersect_point_line(p, a, b)
    k = min(1.0, max(0.0, k))
    return (p - (a + (b - a) * k)).length


def _crotch_height(body, arm, vs, zmin, Hm):
    M = arm.matrix_world
    TB = arm.data.bones
    leg_s = {
        s: [
            (M @ TB['thigh_' + s].head_local, M @ TB['thigh_' + s].tail_local),
            (M @ TB['calf_' + s].head_local,  M @ TB['calf_' + s].tail_local),
            (M @ TB['foot_' + s].head_local,  M @ TB['ball_' + s].tail_local),
        ]
        for s in ('l', 'r')
    }
    bm = bmesh.new()
    bm.from_mesh(body.data)
    Mw = body.matrix_world
    for v in bm.verts:
        v.co = Mw @ v.co
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-4)
    bm.verts.ensure_lookup_table()
    near_leg = [
        min(_seg_dist(v.co, a, b) for s in ('l', 'r') for a, b in leg_s[s]) < 0.125 * Hm
        for v in bm.verts
    ]
    sx_l = 1.0 if (M @ TB['thigh_l'].head_local).x >= 0.0 else -1.0
    l_seeds = [v.index for v in bm.verts if near_leg[v.index] and (v.co.z - zmin) / Hm < 0.06 and v.co.x * sx_l > 0.02 * Hm]
    r_seeds = {v.index for v in bm.verts if near_leg[v.index] and (v.co.z - zmin) / Hm < 0.06 and v.co.x * sx_l < -0.02 * Hm}
    adj = [[e.other_vert(v).index for e in v.link_edges] for v in bm.verts]
    lo, hi = 0.20, 0.50
    for _ in range(20):
        mid = 0.5 * (lo + hi)
        z_cap = zmin + mid * Hm
        vis = set(l_seeds)
        q = deque(l_seeds)
        hit_r = False
        while q:
            u = q.popleft()
            if u in r_seeds:
                hit_r = True
                break
            for w in adj[u]:
                if w not in vis and near_leg[w] and bm.verts[w].co.z <= z_cap:
                    vis.add(w)
                    q.append(w)
        if hit_r:
            hi = mid
        else:
            lo = mid
    bm.free()
    return zmin + lo * Hm, lo


def _point_cam(cam, tgt, off):
    cam.location = tgt + Vector(off)
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()


def main():
    os.makedirs(OUT_ROOT, exist_ok=True)
    results = {}
    for ch in TROUSER_CHARS:
        if FILTER and ch not in FILTER:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=_glb_path(ch))
        arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        body = bpy.data.objects.get('body') or next(o for o in bpy.data.objects if o.type == 'MESH')
        M = arm.matrix_world
        Mw = body.matrix_world

        arm.data.pose_position = 'REST'
        bpy.context.view_layer.update()
        vs = [Mw @ v.co for v in body.data.vertices]
        zmin = min(p.z for p in vs)
        Hm = max(0.5, max(p.z for p in vs) - zmin)
        z_hip = 0.5 * ((M @ arm.data.bones['thigh_l'].head_local).z + (M @ arm.data.bones['thigh_r'].head_local).z)
        z_crotch, z_crotch_f = _crotch_height(body, arm, vs, zmin, Hm)

        gnames = {g.index: g.name for g in body.vertex_groups}
        L_leg = {i for i, n in gnames.items() if n in ('thigh_l', 'calf_l')}
        R_leg = {i for i, n in gnames.items() if n in ('thigh_r', 'calf_r')}

        mix_crotch = 0
        mix_hip = 0
        for v, p in zip(body.data.vertices, vs):
            wl = sum(e.weight for e in v.groups if e.group in L_leg)
            wr = sum(e.weight for e in v.groups if e.group in R_leg)
            if wl > 0.05 and wr > 0.05:
                if p.z < z_crotch:
                    mix_crotch += 1
                if p.z < z_hip - 0.015 * Hm:
                    mix_hip += 1

        arm.data.pose_position = 'POSE'
        if arm.animation_data is None:
            arm.animation_data_create()
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)
        sc = bpy.context.scene
        tri_edges = []
        seen_e = set()
        for poly in body.data.polygons:
            pvs = list(poly.vertices)
            if any(vs[idx].z >= z_hip for idx in pvs):
                continue
            for a_i in range(len(pvs)):
                u, w = pvs[a_i], pvs[(a_i + 1) % len(pvs)]
                key = (u, w) if u < w else (w, u)
                if key not in seen_e:
                    seen_e.add(key)
                    tri_edges.append((u, w, (vs[u] - vs[w]).length))

        max_edge = {'len': 0.0, 'rest': 0.0, 'ratio': 0.0, 'clip': '', 'frame': -1, 'rz_f': 0.0}
        peak_frames = {}
        for base in ('run', 'sprint', 'attack'):
            act = next((a for a in bpy.data.actions if a.name.lower().startswith(base)), None)
            if act is None:
                continue
            arm.animation_data.action = act
            if hasattr(arm.animation_data, 'action_slot') and act.slots:
                arm.animation_data.action_slot = act.slots[0]
            f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
            best_split = (-1.0, f0)
            for fr in range(f0, f1 + 1):
                sc.frame_set(fr)
                bpy.context.view_layer.update()
                split_d = ((M @ arm.pose.bones['foot_l'].head) - (M @ arm.pose.bones['foot_r'].head)).length
                if split_d > best_split[0]:
                    best_split = (split_d, fr)
                dg = bpy.context.evaluated_depsgraph_get()
                ev_obj = body.evaluated_get(dg)
                me = ev_obj.to_mesh()
                dvs = [Mw @ v.co for v in me.vertices]
                for u, w, rl in tri_edges:
                    dl = (dvs[u] - dvs[w]).length
                    if dl > max_edge['len']:
                        max_edge = {
                            'len': round(dl, 4),
                            'rest': round(rl, 4),
                            'ratio': round(dl / max(rl, 1e-4), 2),
                            'clip': act.name,
                            'frame': fr,
                            'rz_f': round(min((vs[u].z - zmin) / Hm, (vs[w].z - zmin) / Hm), 3),
                        }
                ev_obj.to_mesh_clear()
            peak_frames[base] = best_split[1]

        # Render side_r, side_l, back34, under34 at run f6/f16 and peak sprint & attack frames
        sc.render.engine = 'BLENDER_WORKBENCH'
        sc.display.shading.color_type = 'TEXTURE'
        sc.display.shading.light = 'STUDIO'
        sc.display.shading.show_shadows = True
        sc.render.resolution_x, sc.render.resolution_y = 480, 520
        sc.world = bpy.data.worlds.new('w')
        bpy.ops.mesh.primitive_plane_add(size=6)
        floor_obj = bpy.context.active_object
        cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.type = 'ORTHO'
        cam.data.ortho_scale = 0.68 * Hm
        cam.data.clip_start = 0.05
        cam.data.clip_end = 50.0

        render_jobs = [
            ('run', 6, 'run_f6', [('side_r', (-2.5, -0.15, 0.03), True), ('side_l', (2.5, -0.15, 0.03), True), ('back34', (-1.6, 2.0, 0.06), True), ('under34', (-1.8, 1.4, -0.42), False)]),
            ('run', 16, 'run_f16', [('side_r', (-2.5, -0.15, 0.03), True), ('side_l', (2.5, -0.15, 0.03), True), ('back34', (-1.6, 2.0, 0.06), True), ('under34', (-1.8, 1.4, -0.42), False)]),
            ('sprint', peak_frames.get('sprint', 4), 'sprint', [('side_r', (-2.5, -0.15, 0.03), True), ('back34', (-1.6, 2.0, 0.06), True), ('under34', (-1.8, 1.4, -0.42), False)]),
            ('attack', peak_frames.get('attack', 10), 'attack', [('side_r', (-2.5, -0.15, 0.03), True), ('back34', (-1.6, 2.0, 0.06), True), ('under34', (-1.8, 1.4, -0.42), False)]),
        ]
        ch_dir = os.path.join(OUT_ROOT, WHICH, ch)
        os.makedirs(ch_dir, exist_ok=True)
        for base, fr, prefix, views in render_jobs:
            act = next((a for a in bpy.data.actions if a.name.lower().startswith(base)), None)
            if act is None:
                continue
            arm.animation_data.action = act
            if hasattr(arm.animation_data, 'action_slot') and act.slots:
                arm.animation_data.action_slot = act.slots[0]
            sc.frame_set(fr)
            bpy.context.view_layer.update()
            pel = M @ arm.pose.bones['pelvis'].head
            tgt = Vector((pel.x, pel.y, zmin + 0.33 * Hm))
            for vn, off, show_floor in views:
                floor_obj.hide_render = not show_floor
                _point_cam(cam, tgt, off)
                sc.render.filepath = os.path.join(ch_dir, f'{prefix}_{vn}.png')
                bpy.ops.render.render(write_still=True)

        results[ch] = {
            'z_crotch_f': round(z_crotch_f, 4),
            'mix_below_crotch': mix_crotch,
            'mix_below_hip': mix_hip,
            'max_leg_edge': max_edge,
            'peak_frames': peak_frames,
        }
        print(
            f'{ch:10s} [{WHICH:6s}] crotch={z_crotch_f:.4f}H '
            f'mix(<crotch)={mix_crotch:4d} mix(<hip)={mix_hip:4d} '
            f'max_edge={max_edge["len"]:.3f}m (rest={max_edge["rest"]:.3f}m, {max_edge["ratio"]:.1f}x, {max_edge["clip"]}@{max_edge["frame"]}, z={max_edge["rz_f"]:.3f}H) '
            f'peaks={peak_frames}'
        )

    out_json = os.path.join(OUT_ROOT, f'metrics_{WHICH}.json')
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print('Saved:', out_json)


if __name__ == '__main__':
    main()
