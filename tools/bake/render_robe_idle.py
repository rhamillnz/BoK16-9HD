# Render before/after/compare views for long robes in idle, block, cast, walk, and run
# Usage:
#   blender.exe -b --factory-startup --python-exit-code 1 -P tools/bake/render_robe_idle.py -- <before|after|compare> OUT_ROOT [char1 ...]
import os
import sys
import bpy
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
MODE = args[0]
OUT_ROOT = args[1]
CHARS = args[2:] if len(args) > 2 else ['pug', 'patrus', 'farmwife']

W, H = 520, 600


def _glb_path(ch, which):
    if which == 'before':
        return f'C:/BoK16-9HD/public/models/compare/{ch}_cloth.glb'
    return f'C:/BoK16-9HD/art/characters/_bake/{ch}_tripo/{ch}_cloth.glb'


def _setup_scene():
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.color_type = 'TEXTURE'
    sc.display.shading.light = 'STUDIO'
    sc.display.shading.show_shadows = True
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.world = bpy.data.worlds.new('w')
    bpy.ops.mesh.primitive_plane_add(size=6)
    floor = bpy.context.active_object
    floor.name = 'render_floor'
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


def _iter_specs(bpy_actions):
    # Returns list of (clip, frame, view_name, cam_offset, tgt_z_fac, ortho_fac, use_floor)
    specs = []
    act_idle = next((a for a in bpy_actions if a.name == 'idle'), None)
    if act_idle is not None:
        f0, f1 = int(round(act_idle.frame_range[0])), int(round(act_idle.frame_range[1]))
        fmid = (f0 + f1) // 2
        idle_views = [
            ('above', (0.0, -2.0, 2.55), 0.44, 1.05, True),
            ('side', (-3.0, -0.35, 0.14), 0.48, 1.05, True),
            ('three_quarter', (-2.1, -2.0, 0.55), 0.46, 1.05, True),
            ('below', (0.15, -1.15, -2.65), 0.34, 0.98, False),
        ]
        for fr in (f0, fmid):
            for vn, off, zf, of, fl in idle_views:
                specs.append(('idle', fr, vn, off, zf, of, fl))
    for cname, frames in [('walk', [8, 24]), ('run', [6, 16])]:
        act = next((a for a in bpy_actions if a.name == cname), None)
        if act is not None:
            for fr in frames:
                specs.append((cname, fr, 'side', (-3.0, 0.0, 0.12), 0.46, 1.02, True))
    for cname in ('block', 'cast'):
        act = next((a for a in bpy_actions if a.name == cname), None)
        if act is not None:
            f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
            fmid = (f0 + f1) // 2
            specs.append((cname, fmid, 'side', (-3.0, -0.35, 0.14), 0.48, 1.05, True))
            specs.append((cname, fmid, 'three_quarter', (-2.1, -2.0, 0.55), 0.46, 1.05, True))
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

        sc, cam, floor = _setup_scene()
        out_dir = os.path.join(OUT_ROOT, which, ch)
        os.makedirs(out_dir, exist_ok=True)
        specs = _iter_specs(bpy.data.actions)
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
            sc.render.filepath = os.path.join(out_dir, f'{cname}_f{fr}_{vn}.png')
            bpy.ops.render.render(write_still=True)
        print(f'Rendered ({which}) {ch}: {len(specs)} images -> {out_dir}')


def render_compare():
    comp_dir = os.path.join(OUT_ROOT, 'compare')
    os.makedirs(comp_dir, exist_ok=True)
    div_w = 4
    total = 0
    for ch in CHARS:
        b_dir = os.path.join(OUT_ROOT, 'before', ch)
        a_dir = os.path.join(OUT_ROOT, 'after', ch)
        if not os.path.isdir(b_dir) or not os.path.isdir(a_dir):
            raise FileNotFoundError(f'Missing before/after dirs for {ch}: {b_dir}, {a_dir}')
        files = sorted(fn for fn in os.listdir(b_dir) if fn.endswith('.png'))
        for fn in files:
            bp = os.path.join(b_dir, fn)
            ap = os.path.join(a_dir, fn)
            if not os.path.isfile(ap):
                continue
            ib = bpy.data.images.load(bp)
            ia = bpy.data.images.load(ap)
            wb, hb = ib.size[0], ib.size[1]
            wa, ha = ia.size[0], ia.size[1]
            if (wb, hb) != (wa, ha):
                bpy.data.images.remove(ib)
                bpy.data.images.remove(ia)
                continue
            pb = np.array(ib.pixels[:], dtype=np.float32).reshape(hb, wb, 4)
            pa = np.array(ia.pixels[:], dtype=np.float32).reshape(ha, wa, 4)
            bpy.data.images.remove(ib)
            bpy.data.images.remove(ia)
            div = np.full((hb, div_w, 4), [0.18, 0.18, 0.18, 1.0], dtype=np.float32)
            comp = np.concatenate([pb, div, pa], axis=1)
            out_im = bpy.data.images.new('comp', width=wb + div_w + wa, height=hb, alpha=True)
            out_im.pixels.foreach_set(comp.ravel())
            out_p = os.path.join(comp_dir, f'{ch}_{fn}')
            out_im.filepath_raw = out_p
            out_im.file_format = 'PNG'
            out_im.save()
            bpy.data.images.remove(out_im)
            total += 1
        print(f'Compared {ch}: {len(files)} images')
    print(f'Total comparison images written: {total} -> {comp_dir}')


if MODE in ('before', 'after'):
    render_side(MODE)
elif MODE == 'compare':
    render_compare()
else:
    raise ValueError(f'Unknown mode: {MODE}')
