# Render PBR EEVEE before/after/compare views for:
#   - robed characters (pug, patrus, farmwife): walk, run, sprint (side, back, three_quarter, front34, game_top) + idle
#   - farmgirl (before = farmgirl_cloth_KEEP.glb vs after = farmgirl_cloth.glb): ALL 9 clips!
# Usage:
#   blender.exe -b --factory-startup --python-exit-code 1 -P tools/bake/render_robe_feet.py -- <before|after|compare> OUT_ROOT [char1 ...]
import math
import os
import sys
import bpy
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
MODE = args[0]
OUT_ROOT = args[1]
CHARS = args[2:] if len(args) > 2 else ['patrus', 'pug', 'farmwife', 'farmgirl']

W, H = 480, 480

# Character faces -Y at rest, +Z up.
GAIT_SPECS = [
    ('walk',   [4, 12, 20, 28]),
    ('run',    [0, 6, 11, 17]),
    ('sprint', [0, 5, 9, 14]),
]

# View name -> (offset_xyz, tgt_z_fac, ortho_fac, use_floor)
GAIT_VIEWS = [
    ('side',          (-2.95, -0.40, 0.52), 0.24, 0.64, True),
    ('back',          ( 0.00,  2.95, 0.96), 0.24, 0.64, True),
    ('three_quarter', (-2.05,  2.05, 0.92), 0.24, 0.64, True),
    ('front34',       (-2.05, -2.05, 0.92), 0.24, 0.64, True),
    ('game_top',      (-1.05,  1.50, 2.65), 0.22, 0.72, True),
]

IDLE_VIEWS = [
    ('front34_user',  ( 0.38, -2.85, 1.30), 0.46, 1.05, True),
    ('three_quarter', (-2.05, -2.05, 0.90), 0.48, 1.05, True),
    ('side',          (-2.95, -0.35, 0.50), 0.48, 1.05, True),
    ('game_top',      (-1.05,  1.50, 2.65), 0.45, 1.05, True),
]

FARMGIRL_VIEWS = [
    ('side',          (-2.95, -0.30, 0.40), 0.36, 0.95, True),
    ('side_l',        ( 2.95, -0.20, 0.40), 0.36, 0.95, True),
    ('front34',       (-2.05, -2.05, 0.70), 0.38, 1.00, True),
    ('game_top',      (-1.05,  1.50, 2.65), 0.38, 1.00, True),
]


def _glb_path(ch, which):
    if which == 'before':
        return f'C:/BoK16-9HD/public/models/compare/{ch}_cloth.glb'
    return f'C:/BoK16-9HD/art/characters/_bake/{ch}_tripo/{ch}_cloth.glb'


def _setup_scene(z_floor):
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_EEVEE'
    sc.eevee.taa_render_samples = 8
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0.2

    world = bpy.data.worlds.new('w')
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs['Color'].default_value = (0.34, 0.35, 0.38, 1.0)
        bg.inputs['Strength'].default_value = 0.65
    sc.world = world

    # Three.js compare.html-matched key + rim/fill studio lights
    key_d = bpy.data.lights.new('key', 'SUN')
    key_d.energy = 2.6
    key = bpy.data.objects.new('key', key_d)
    sc.collection.objects.link(key)
    key.rotation_euler = (Vector((-0.45, 0.55, -0.90))).to_track_quat('-Z', 'Y').to_euler()

    fill_d = bpy.data.lights.new('fill', 'SUN')
    fill_d.energy = 0.9
    fill = bpy.data.objects.new('fill', fill_d)
    sc.collection.objects.link(fill)
    fill.rotation_euler = (Vector((0.60, -0.60, -0.45))).to_track_quat('-Z', 'Y').to_euler()

    bpy.ops.mesh.primitive_circle_add(vertices=48, radius=1.5, fill_type='NGON', location=(0.0, 0.0, z_floor - 0.002))
    floor = bpy.context.active_object
    floor.name = 'render_floor'
    mat = bpy.data.materials.new('floor_mat')
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    if bsdf:
        bsdf.inputs['Base Color'].default_value = (0.28, 0.28, 0.30, 1.0)
        bsdf.inputs['Roughness'].default_value = 0.92
    floor.data.materials.append(mat)

    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = 'ORTHO'
    cam.data.clip_start = 0.05
    cam.data.clip_end = 50.0
    return sc, cam, floor


def _point_cam(cam, tgt, offset):
    cam.location = tgt + Vector(offset)
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()


def _iter_specs(ch, bpy_actions):
    specs = []
    if ch == 'farmgirl':
        # Every one of the 9 clips! More frames in run/sprint/walk where spikes appeared.
        all_names = ['idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death']
        for cname in all_names:
            act = next((a for a in bpy_actions if a.name.lower() == cname or a.name.lower().startswith(cname)), None)
            if act is None:
                continue
            f0 = int(round(act.frame_range[0]))
            f1 = int(round(act.frame_range[1]))
            if cname == 'run':
                frs = [0, 6, 8, 11, 17, 19]
            elif cname == 'sprint':
                frs = [0, 5, 9, 14]
            elif cname == 'walk':
                frs = [4, 12, 20, 28]
            elif cname == 'death':
                frs = [f0 + (f1 - f0) // 2, f1]
            else:
                frs = [f0, (f0 + f1) // 2]
            for fr in frs:
                if fr < f0 or fr > f1:
                    continue
                for vn, off, zf, of, use_fl in FARMGIRL_VIEWS:
                    specs.append((act.name, fr, vn, off, zf, of, use_fl))
        return specs

    for stand_cname in ('idle', 'block', 'cast', 'hit'):
        act_st = next((a for a in bpy_actions if a.name == stand_cname), None)
        if act_st is not None:
            f0 = int(round(act_st.frame_range[0]))
            f1 = int(round(act_st.frame_range[1]))
            fmid = (f0 + f1) // 2
            for fr in (f0, fmid):
                for vn, off, zf, of, use_fl in IDLE_VIEWS:
                    specs.append((stand_cname, fr, vn, off, zf, of, use_fl))
    for cname, frames in GAIT_SPECS:
        act = next((a for a in bpy_actions if a.name == cname), None)
        if act is None:
            continue
        f0 = int(round(act.frame_range[0]))
        f1 = int(round(act.frame_range[1]))
        for fr in frames:
            if fr < f0 or fr > f1:
                fr = f0 + fr
            if fr < f0 or fr > f1:
                continue
            for vn, off, zf, of, use_fl in GAIT_VIEWS:
                specs.append((cname, fr, vn, off, zf, of, use_fl))
    return specs


def render_side(which):
    for ch in CHARS:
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
        if arm.animation_data is None:
            arm.animation_data_create()
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)

        sc, cam, floor = _setup_scene(z0)
        out_dir = os.path.join(OUT_ROOT, which, ch)
        os.makedirs(out_dir, exist_ok=True)
        specs = _iter_specs(ch, bpy.data.actions)
        last_clip = None
        last_fr = None
        pel = None
        for cname, fr, vn, off, zf, of, use_fl in specs:
            if cname != last_clip:
                act = next(a for a in bpy.data.actions if a.name == cname)
                arm.animation_data.action = act
                if hasattr(arm.animation_data, 'action_slot') and act.slots:
                    arm.animation_data.action_slot = act.slots[0]
                last_clip = cname
                last_fr = None
            if fr != last_fr:
                sc.frame_set(fr)
                bpy.context.view_layer.update()
                pel = M @ arm.pose.bones['pelvis'].head
                last_fr = fr
            floor.hide_render = not use_fl
            cam.data.ortho_scale = of * Hm
            tgt = Vector((pel.x, pel.y, z0 + zf * Hm))
            _point_cam(cam, tgt, off)
            sc.render.filepath = os.path.join(out_dir, f'{cname}_f{fr:02d}_{vn}.png')
            bpy.ops.render.render(write_still=True)
        print(f'Rendered ({which}) {ch}: {len(specs)} images -> {out_dir}')


def _load_rgba(path):
    im = bpy.data.images.load(path)
    w, h = im.size[0], im.size[1]
    arr = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    bpy.data.images.remove(im)
    return arr


def _save_rgba(arr, path):
    h, w, _ = arr.shape
    im = bpy.data.images.new('out', width=w, height=h, alpha=True)
    im.pixels.foreach_set(arr.ravel())
    im.filepath_raw = path
    im.file_format = 'PNG'
    im.save()
    bpy.data.images.remove(im)


def render_compare():
    comp_dir = os.path.join(OUT_ROOT, 'compare')
    sheet_dir = os.path.join(OUT_ROOT, 'sheets')
    os.makedirs(comp_dir, exist_ok=True)
    os.makedirs(sheet_dir, exist_ok=True)
    div_w = 4
    total = 0
    for ch in CHARS:
        b_dir = os.path.join(OUT_ROOT, 'before', ch)
        a_dir = os.path.join(OUT_ROOT, 'after', ch)
        if not os.path.isdir(b_dir) or not os.path.isdir(a_dir):
            raise FileNotFoundError(f'Missing before/after dirs for {ch}: {b_dir}, {a_dir}')
        files = sorted(fn for fn in os.listdir(b_dir) if fn.endswith('.png'))
        pair_map = {}
        for fn in files:
            bp = os.path.join(b_dir, fn)
            ap = os.path.join(a_dir, fn)
            if not os.path.isfile(ap):
                continue
            pb = _load_rgba(bp)
            pa = _load_rgba(ap)
            if pb.shape != pa.shape:
                continue
            div = np.full((pb.shape[0], div_w, 4), [0.16, 0.16, 0.16, 1.0], dtype=np.float32)
            comp = np.concatenate([pb, div, pa], axis=1)
            out_p = os.path.join(comp_dir, f'{ch}_{fn}')
            _save_rgba(comp, out_p)
            pair_map[fn] = comp
            total += 1
        # Build sheets grouped by (clip, view)
        clips_views = {}
        for fn in files:
            if fn not in pair_map:
                continue
            stem = fn[:-4]
            parts = stem.split('_')
            # e.g. run_f06_side or three_quarter -> find '_fNN_'
            f_idx = next((idx for idx, pt in enumerate(parts) if len(pt) >= 2 and pt[0] == 'f' and pt[1:].isdigit()), None)
            if f_idx is None:
                continue
            cname = '_'.join(parts[:f_idx])
            vn = '_'.join(parts[f_idx + 1:])
            clips_views.setdefault((cname, vn), []).append(pair_map[fn])
        for (cname, vn), rows in clips_views.items():
            if len(rows) >= 2:
                h_div = np.full((div_w, rows[0].shape[1], 4), [0.16, 0.16, 0.16, 1.0], dtype=np.float32)
                stacked = []
                for ri, r_im in enumerate(rows):
                    if ri > 0:
                        stacked.append(h_div)
                    stacked.append(r_im)
                _save_rgba(np.concatenate(stacked, axis=0), os.path.join(sheet_dir, f'{ch}_{cname}_{vn}_sheet.png'))
        print(f'Compared {ch}: {len(files)} pairs')
    print(f'Total comparison pairs: {total} -> {comp_dir} (sheets -> {sheet_dir})')


if MODE in ('before', 'after'):
    render_side(MODE)
elif MODE == 'compare':
    render_compare()
else:
    raise ValueError(f'Unknown mode: {MODE}')
