# Render rest sheets, weight maps, close-ups, and 6 screenshot-matched comparison views
# Usage: blender -b -P tools/bake/render_garment_check.py -- MODE OUT_ROOT [char1 char2 ...]
# MODE in: rest | weights | closeups_before | closeups_after | screenshots_before | screenshots_after
import colorsys
import json
import os
import sys
import bpy
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
MODE = args[0]
OUT_ROOT = args[1]
FILTER = set(args[2:]) if len(args) > 2 else None

GARMENTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'garments.json')
with open(GARMENTS_PATH, 'r', encoding='utf-8') as f:
    GARMENTS = json.load(f)

ALL_CHARS = list(GARMENTS.keys())

SCREENSHOT_SPECS = [
    ('173146_pug', 'pug', (-2.1, -1.7, 0.12), 0.48, 1.02, [('walk', [8, 24])]),
    ('173157_james', 'james', (-1.6, 2.0, 0.05), 0.46, 0.56, [('walk', [8, 24]), ('run', [6, 18])]),
    ('173206_owyn', 'owyn', (-2.5, -0.15, 0.04), 0.27, 0.58, [('run', [16]), ('walk', [24])]),
    ('173214_gorath', 'gorath', (-1.8, -1.7, 0.05), 0.29, 0.68, [('walk', [8, 24]), ('run', [6, 16])]),
    ('173221_locklear', 'locklear', (-2.3, 0.9, 0.04), 0.28, 0.62, [('walk', [8, 24]), ('run', [16])]),
    ('173230_farmer', 'farmer', (-1.8, 1.8, 0.04), 0.29, 0.64, [('run', [6, 18]), ('walk', [8, 24])]),
]


def _glb_path(ch, which):
    if which == 'rest':
        return f'C:/BoK16-9HD/art/characters/_bake/{ch}_tripo/{ch}_tripo.glb'
    if which == 'before':
        return f'C:/BoK16-9HD/public/models/compare/{ch}_cloth.glb'
    # 'after': locked farmgirl always reads her untouched public/compare glb
    if ch == 'farmgirl':
        return 'C:/BoK16-9HD/public/models/compare/farmgirl_cloth.glb'
    return f'C:/BoK16-9HD/art/characters/_bake/{ch}_tripo/{ch}_cloth.glb'


def _setup_scene(res_x, res_y, color_type='TEXTURE', floor=True):
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.color_type = color_type
    sc.display.shading.light = 'STUDIO' if color_type == 'TEXTURE' else 'FLAT'
    sc.display.shading.show_shadows = (color_type == 'TEXTURE')
    sc.render.resolution_x, sc.render.resolution_y = res_x, res_y
    sc.world = bpy.data.worlds.new('w')
    if floor:
        bpy.ops.mesh.primitive_plane_add(size=6)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = 'ORTHO'
    cam.data.clip_start = 0.05
    cam.data.clip_end = 50.0
    return sc, cam


def _point_cam(cam, tgt, offset):
    cam.location = tgt + Vector(offset)
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()


def _save_composite(paths_and_labels, out_path, W, Ht):
    strips = []
    for p in paths_and_labels:
        im = bpy.data.images.load(p)
        px = np.array(im.pixels[:], dtype=np.float32).reshape(Ht, W, 4)
        bpy.data.images.remove(im)
        strips.append(px)
    comp = np.concatenate(strips, axis=1)
    out_im = bpy.data.images.new('comp', width=W * len(strips), height=Ht, alpha=True)
    out_im.pixels.foreach_set(comp.ravel())
    out_im.filepath_raw = out_path
    out_im.file_format = 'PNG'
    out_im.save()
    bpy.data.images.remove(out_im)
    for p in paths_and_labels:
        try:
            os.remove(p)
        except OSError:
            pass


def _paint_weight_colors(body, arm):
    me = body.data
    while me.color_attributes:
        me.color_attributes.remove(me.color_attributes[0])
    ca = me.color_attributes.new(name='WMap', type='FLOAT_COLOR', domain='CORNER')
    me.color_attributes.active_color = ca
    if hasattr(me.color_attributes, 'render_color_index'):
        me.color_attributes.render_color_index = 0

    vg = {g.index: g.name for g in body.vertex_groups}
    leg_col = np.array([0.15, 0.35, 0.72], dtype=np.float32)
    body_col = np.array([0.26, 0.28, 0.32], dtype=np.float32)

    # Group cloth bones by chain base (drop trailing _<seg> index) so each chain has a vivid distinct hue
    cloth_bases = []
    for b in arm.data.bones:
        if b.name.startswith('cloth_'):
            base = b.name.rsplit('_', 1)[0]
            if base not in cloth_bases:
                cloth_bases.append(base)
    base_idx = {b: k for k, b in enumerate(cloth_bases)}

    g_cols = {}
    for gi, gn in vg.items():
        if gn.startswith(('thigh_', 'calf_', 'foot_', 'ball_')):
            g_cols[gi] = leg_col
        elif gn.startswith('cloth_'):
            base = gn.rsplit('_', 1)[0]
            seg_s = gn.rsplit('_', 1)[-1]
            seg_i = int(seg_s) if seg_s.isdigit() else 0
            k = base_idx.get(base, 0)
            hue = (k * 0.61803398875 + 0.04) % 1.0
            val = min(1.0, 0.78 + 0.10 * seg_i)
            g_cols[gi] = np.array(colorsys.hsv_to_rgb(hue, 0.92, val), dtype=np.float32)
        else:
            g_cols[gi] = body_col

    v_cols = np.zeros((len(me.vertices), 4), dtype=np.float32)
    v_cols[:, 3] = 1.0
    for i, v in enumerate(me.vertices):
        acc = np.zeros(3, dtype=np.float32)
        tw = 0.0
        for e in v.groups:
            if e.weight > 1e-4:
                acc += e.weight * g_cols.get(e.group, body_col)
                tw += e.weight
        v_cols[i, :3] = (acc / tw) if tw > 1e-4 else body_col

    loop_v = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get('vertex_index', loop_v)
    ca.data.foreach_set('color', v_cols[loop_v].ravel())


def render_rest_or_weights(mode):
    is_w = (mode == 'weights')
    out_dir = os.path.join(OUT_ROOT, mode)
    os.makedirs(out_dir, exist_ok=True)
    W, Ht = 320, 520
    for ch in ALL_CHARS:
        if FILTER and ch not in FILTER:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        src = _glb_path(ch, 'after' if is_w else 'rest')
        bpy.ops.import_scene.gltf(filepath=src)
        arm = next((o for o in bpy.data.objects if o.type == 'ARMATURE'), None)
        body = bpy.data.objects.get('body') or next(o for o in bpy.data.objects if o.type == 'MESH')
        if arm is not None:
            arm.data.pose_position = 'REST'
            bpy.context.view_layer.update()
        if is_w and arm is not None:
            _paint_weight_colors(body, arm)
        vs = [body.matrix_world @ v.co for v in body.data.vertices]
        z0 = min(p.z for p in vs)
        Hm = max(0.5, max(p.z for p in vs) - z0)
        sc, cam = _setup_scene(W, Ht, color_type='VERTEX' if is_w else 'TEXTURE', floor=not is_w)
        cam.data.ortho_scale = Hm * 1.12
        tgt = Vector((0.0, 0.0, z0 + 0.50 * Hm))
        tmps = []
        for vn, off in [('front', (0.0, -3.0, 0.0)), ('side', (-3.0, 0.0, 0.0)), ('back', (0.0, 3.0, 0.0))]:
            _point_cam(cam, tgt, off)
            tp = os.path.join(out_dir, f'_tmp_{ch}_{vn}.png')
            sc.render.filepath = tp
            bpy.ops.render.render(write_still=True)
            tmps.append(tp)
        out_p = os.path.join(out_dir, f'{ch}_{"weights" if is_w else "rest"}.png')
        _save_composite(tmps, out_p, W, Ht)
        print(f'Rendered {mode}: {ch} -> {out_p}')


def render_closeups(which):
    for ch in ALL_CHARS:
        if FILTER and ch not in FILTER:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=_glb_path(ch, which))
        arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        body = bpy.data.objects.get('body') or next(o for o in bpy.data.objects if o.type == 'MESH')
        arm.data.pose_position = 'REST'
        bpy.context.view_layer.update()
        vs = [body.matrix_world @ v.co for v in body.data.vertices]
        z0 = min(p.z for p in vs)
        Hm = max(0.5, max(p.z for p in vs) - z0)
        M = arm.matrix_world
        arm.data.pose_position = 'POSE'
        sc, cam = _setup_scene(400, 500, 'TEXTURE', floor=True)
        cam.data.ortho_scale = 0.72 * Hm
        if arm.animation_data is None:
            arm.animation_data_create()
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)
        out_dir = os.path.join(OUT_ROOT, which, ch)
        os.makedirs(out_dir, exist_ok=True)
        n_rend = 0
        for cname, frames in [('walk', [8, 24]), ('run', [6, 16])]:
            act = next((a for a in bpy.data.actions if a.name == cname), None)
            if act is None:
                continue
            arm.animation_data.action = act
            if hasattr(arm.animation_data, 'action_slot') and act.slots:
                arm.animation_data.action_slot = act.slots[0]
            for fr in frames:
                sc.frame_set(fr)
                bpy.context.view_layer.update()
                pel = M @ arm.pose.bones['pelvis'].head
                tgt = Vector((pel.x, pel.y, z0 + 0.34 * Hm))
                for vn, off in [('side', (-2.5, 0.0, 0.06)), ('back', (0.0, 2.5, 0.08)),
                                ('back34', (-1.6, 2.0, 0.08)), ('front34', (-1.7, -1.8, 0.08))]:
                    _point_cam(cam, tgt, off)
                    sc.render.filepath = os.path.join(out_dir, f'{cname}_f{fr}_{vn}.png')
                    bpy.ops.render.render(write_still=True)
                    n_rend += 1
        print(f'Rendered closeups ({which}) {ch}: {n_rend}')


def render_screenshots(which):
    out_dir = os.path.join(OUT_ROOT, 'screenshots', which)
    os.makedirs(out_dir, exist_ok=True)
    for tag, ch, cam_off, tgt_zf, ortho_f, clip_frames in SCREENSHOT_SPECS:
        if FILTER and ch not in FILTER and tag not in FILTER:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=_glb_path(ch, which))
        arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        body = bpy.data.objects.get('body') or next(o for o in bpy.data.objects if o.type == 'MESH')
        arm.data.pose_position = 'REST'
        bpy.context.view_layer.update()
        vs = [body.matrix_world @ v.co for v in body.data.vertices]
        z0 = min(p.z for p in vs)
        Hm = max(0.5, max(p.z for p in vs) - z0)
        M = arm.matrix_world
        arm.data.pose_position = 'POSE'
        sc, cam = _setup_scene(480, 560, 'TEXTURE', floor=True)
        cam.data.ortho_scale = ortho_f * Hm
        if arm.animation_data is None:
            arm.animation_data_create()
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)
        for cname, frames in clip_frames:
            act = next(a for a in bpy.data.actions if a.name == cname)
            arm.animation_data.action = act
            if hasattr(arm.animation_data, 'action_slot') and act.slots:
                arm.animation_data.action_slot = act.slots[0]
            for fr in frames:
                sc.frame_set(fr)
                bpy.context.view_layer.update()
                pel = M @ arm.pose.bones['pelvis'].head
                tgt = Vector((pel.x, pel.y, z0 + tgt_zf * Hm))
                _point_cam(cam, tgt, cam_off)
                fp = os.path.join(out_dir, f'{tag}_{cname}_f{fr}.png')
                sc.render.filepath = fp
                bpy.ops.render.render(write_still=True)
        print(f'Rendered screenshot ({which}) {tag}')


if MODE in ('rest', 'weights'):
    render_rest_or_weights(MODE)
elif MODE in ('closeups_before', 'closeups_after'):
    render_closeups(MODE.split('_')[1])
elif MODE in ('screenshots_before', 'screenshots_after'):
    render_screenshots(MODE.split('_')[1])
else:
    raise ValueError(f'Unknown mode: {MODE}')
