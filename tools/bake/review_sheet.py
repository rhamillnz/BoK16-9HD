"""Review sheet renderer for rigged game characters.

Usage:
    blender -b --factory-startup --python-exit-code 1 -P review_sheet.py -- \
        IN.glb OUT_PREFIX [--before BEFORE.glb]

Writes OUT_PREFIX_<clip>.png (one sheet per clip) and OUT_PREFIX_legend.md.
"""

import math
import os
import shutil
import sys
import tempfile
import time

import bpy
import numpy as np
from mathutils import Vector

CLIPS = ('idle', 'walk', 'run', 'sprint', 'attack', 'block', 'cast', 'hit', 'death')
GAITS = ('walk', 'run', 'sprint')
VIEWS = ('game', 'side', 'back', 'front34', 'legs')

CELL = 400
LINE = 2                 # thin divider between cells
PAIR_GAP = 6             # before|after divider
MAX_SIDE = 4096
LINE_COL = (0.10, 0.10, 0.10, 1.0)
PAIR_COL = (0.16, 0.16, 0.16, 1.0)
MISSING_COL = (0.42, 0.42, 0.44, 1.0)

CAM_DIST = 8.0
BODY_ORTHO_FAC = 1.18
LEGS_ORTHO_FAC = 1.15

_GAME_ELEV = math.radians(55.0)
_OFFSETS = {
    'game': Vector((-math.cos(_GAME_ELEV) / math.sqrt(2.0),
                    math.cos(_GAME_ELEV) / math.sqrt(2.0),
                    math.sin(_GAME_ELEV))) * CAM_DIST,
    'side': Vector((-1.0, 0.0, 0.0)) * CAM_DIST,
    'back': Vector((0.0, math.cos(math.radians(12.0)),
                    math.sin(math.radians(12.0)))) * CAM_DIST,
    'front34': Vector((-1.0, -1.0, 0.30)).normalized() * CAM_DIST,
    'legs': Vector((-1.0, 0.0, 0.0)) * CAM_DIST,
}


# --------------------------------------------------------------------------- #
# CLI / scene


def parse_args(argv):
    args = argv[argv.index('--') + 1:] if '--' in argv else []
    if len(args) < 2:
        raise SystemExit('usage: review_sheet.py -- IN.glb OUT_PREFIX [--before BEFORE.glb]')
    inp, prefix = args[0], args[1]
    before = None
    i = 2
    while i < len(args):
        if args[i] == '--before' and i + 1 < len(args):
            before = args[i + 1]
            i += 2
        else:
            raise SystemExit(f'unknown argument: {args[i]}')
    return inp, prefix, before


def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import_glb(path):
    bpy.ops.import_scene.gltf(filepath=path)
    scene = bpy.context.scene
    arm = next((o for o in scene.objects if o.type == 'ARMATURE'), None)
    if arm is None:
        raise RuntimeError(f'no armature in {path}')
    return scene, arm


def _mesh_objects(scene):
    return [o for o in scene.objects if o.type == 'MESH' and not o.hide_render]


def _main_mesh(scene):
    """Character mesh used for rest bounds: 'body', else the largest mesh."""
    meshes = _mesh_objects(scene)
    if not meshes:
        raise RuntimeError('no mesh objects')
    body = next((o for o in meshes if o.name.lower() == 'body'), None)
    return body or max(meshes, key=lambda o: len(o.data.vertices))


def _rest_metrics(scene, arm):
    """Return (floor z, height, rest pelvis z) in world space."""
    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    mesh = _main_mesh(scene)
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    z0, top = min(zs), max(zs)
    pelvis = _pbone(arm, 'pelvis')
    pelvis_z = (arm.matrix_world @ pelvis.head).z if pelvis else z0 + 0.55 * (top - z0)
    arm.data.pose_position = 'POSE'
    bpy.context.view_layer.update()
    height = max(0.5, top - z0)
    return z0, height, pelvis_z


def _setup_scene(scene, z0, cell):
    scene.render.engine = 'BLENDER_EEVEE'
    scene.eevee.taa_render_samples = 16
    scene.eevee.shadow_ray_count = 4
    scene.eevee.shadow_step_count = 8
    scene.render.resolution_x = cell
    scene.render.resolution_y = cell
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'None'
    scene.view_settings.exposure = 0.2

    world = bpy.data.worlds.new('review_world')
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs['Color'].default_value = (0.45, 0.47, 0.50, 1.0)
        bg.inputs['Strength'].default_value = 0.55
    scene.world = world

    key_data = bpy.data.lights.new('key', 'SUN')
    key_data.energy = 2.8
    key_data.angle = math.radians(14.0)
    key_data.use_shadow = True
    key = bpy.data.objects.new('key', key_data)
    scene.collection.objects.link(key)
    # Light sits front-left, above.
    key.rotation_euler = Vector((0.40, 0.60, -0.85)).to_track_quat('-Z', 'Y').to_euler()

    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=12.0, fill_type='NGON',
                                      location=(0.0, 0.0, z0 - 0.002))
    floor = bpy.context.active_object
    floor.name = 'review_floor'
    mat = bpy.data.materials.new('floor_mat')
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    if bsdf:
        bsdf.inputs['Base Color'].default_value = (0.58, 0.58, 0.60, 1.0)
        bsdf.inputs['Roughness'].default_value = 0.95
    floor.data.materials.append(mat)

    cam = bpy.data.objects.new('review_cam', bpy.data.cameras.new('review_cam'))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type = 'ORTHO'
    cam.data.clip_start = 0.05
    cam.data.clip_end = 50.0
    return cam


def _prepare_animation(arm):
    arm.data.pose_position = 'POSE'
    arm.animation_data_create()
    ad = arm.animation_data
    for track in list(ad.nla_tracks):
        ad.nla_tracks.remove(track)
    return ad


def _find_action(name):
    name = name.lower()
    for act in bpy.data.actions:
        n = act.name.lower()
        if n == name or n.endswith('|' + name) or n.startswith(name + '|'):
            return act
    return None


def _apply_action(ad, act):
    ad.action = act
    if getattr(act, 'slots', None):
        ad.action_slot = act.slots[0]


# --------------------------------------------------------------------------- #
# Bone sampling and frame choice


def _pbone(arm, name):
    return arm.pose.bones.get(name)


def _world(arm, bone, attr):
    v = getattr(bone, attr)
    return arm.matrix_world @ v


def _sample_clip(scene, arm, act):
    f0, f1 = (int(round(v)) for v in act.frame_range)
    samples = []
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        pelvis = _pbone(arm, 'pelvis')
        pel = _world(arm, pelvis, 'head') if pelvis else Vector((0.0, 0.0, 0.0))
        sample = {
            'frame': f,
            'pelvis': pel.copy(),
            'ball_tails': [_world(arm, _pbone(arm, f'ball_{s}'), 'tail') for s in 'lr'],
            'calf_heads': [_world(arm, _pbone(arm, f'calf_{s}'), 'head') for s in 'lr'],
            'foot_points': [],
            'hands': {},
        }
        for s in 'lr':
            for bname, attr in ((f'foot_{s}', 'head'), (f'foot_{s}', 'tail'),
                                (f'ball_{s}', 'head'), (f'ball_{s}', 'tail')):
                b = _pbone(arm, bname)
                if b:
                    sample['foot_points'].append(_world(arm, b, attr))
        for hname in ('hand_r', 'hand_l'):
            b = _pbone(arm, hname)
            if b:
                sample['hands'][hname] = _world(arm, b, 'head').copy()
        samples.append(sample)
    return f0, f1, samples


def _merge_frame(frames, frame, reason):
    for entry in frames:
        if entry['frame'] == frame:
            entry['reasons'].append(reason)
            return
    frames.append({'frame': frame, 'reasons': [reason]})


def _gait_frames(samples):
    frames = []
    best = None
    for s in samples:
        behind = [v.z for v in s['ball_tails'] if v.y > s['pelvis'].y]
        if behind and (best is None or max(behind) > best[0]):
            best = (max(behind), s['frame'])
    if best:
        _merge_frame(frames, best[1], f'max back-kick (ball tail highest behind pelvis, z={best[0]:.3f} m)')
    else:
        z, f = max((max(v.z for v in s['ball_tails']), s['frame']) for s in samples)
        _merge_frame(frames, f, f'max back-kick (no foot behind pelvis; highest ball tail z={z:.3f} m)')

    z, f = max((max(v.z for v in s['calf_heads']), s['frame']) for s in samples)
    _merge_frame(frames, f, f'max knee lift (highest calf head, z={z:.3f} m)')

    z, f = min((min(v.z for v in s['foot_points']), s['frame']) for s in samples)
    _merge_frame(frames, f, f'contact (lowest foot point, z={z:.3f} m)')
    return frames


def _hand_speeds(samples):
    speeds = {}
    for hand in ('hand_r', 'hand_l'):
        best_d, best_f = -1.0, samples[0]['frame']
        prev = samples[0]['hands'].get(hand)
        if prev is None:
            continue
        for s in samples[1:]:
            cur = s['hands'].get(hand)
            if cur is None:
                continue
            d = (cur - prev).length
            if d > best_d:
                best_d, best_f = d, s['frame']
            prev = cur
        speeds[hand] = (best_d, best_f)
    return speeds


def _attack_frames(samples):
    frames = []
    speeds = _hand_speeds(samples)
    if speeds:
        hand = max(speeds, key=lambda h: speeds[h][0])
        d, f = speeds[hand]
        _merge_frame(frames, f, f'fastest hand motion ({hand}, {d:.3f} m/frame)')
    _merge_frame(frames, samples[-1]['frame'], 'last frame')
    return frames


def _stand_frames(f0, f1):
    frames = []
    _merge_frame(frames, f0, 'first frame')
    _merge_frame(frames, (f0 + f1) // 2, 'middle frame')
    return frames


def choose_plan(scene, arm, ad):
    """Per-clip frame choices, made from the AFTER scene."""
    plan = []
    for clip in CLIPS:
        act = _find_action(clip)
        if act is None:
            print(f'  warning: clip not found: {clip}')
            continue
        _apply_action(ad, act)
        f0, f1, samples = _sample_clip(scene, arm, act)
        if clip in GAITS:
            frames = _gait_frames(samples)
        elif clip == 'attack':
            frames = _attack_frames(samples)
        elif clip == 'death':
            frames = []
            _merge_frame(frames, f1, 'last frame')
        else:
            frames = _stand_frames(f0, f1)
        plan.append({'clip': clip, 'frames': frames})
    return plan


# --------------------------------------------------------------------------- #
# Rendering


def _aim_camera(cam, view, pelvis, z0, height, pelvis_rest_z):
    if view == 'legs':
        span = max(0.55, pelvis_rest_z - z0)
        target = Vector((pelvis.x, pelvis.y, z0 + 0.5 * span))
        cam.data.ortho_scale = span * LEGS_ORTHO_FAC
    else:
        target = Vector((pelvis.x, pelvis.y, z0 + 0.5 * height))
        cam.data.ortho_scale = height * BODY_ORTHO_FAC
    cam.location = target + _OFFSETS[view]
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()


def render_source(glb, plan, cell, out_dir):
    """Render all chosen cells for one source; returns {(clip, frame, view): path}."""
    _reset_scene()
    scene, arm = _import_glb(glb)
    z0, height, pelvis_rest_z = _rest_metrics(scene, arm)
    cam = _setup_scene(scene, z0, cell)
    ad = _prepare_animation(arm)
    os.makedirs(out_dir, exist_ok=True)

    cells = {}
    for item in plan:
        act = _find_action(item['clip'])
        if act is None:
            print(f'  warning: clip not found in {os.path.basename(glb)}: {item["clip"]}')
            continue
        _apply_action(ad, act)
        for entry in item['frames']:
            frame = entry['frame']
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            pelvis = _pbone(arm, 'pelvis')
            pel = _world(arm, pelvis, 'head') if pelvis else Vector((0.0, 0.0, 0.0))
            for view in VIEWS:
                _aim_camera(cam, view, pel, z0, height, pelvis_rest_z)
                path = os.path.join(out_dir, f'{item["clip"]}_f{frame:03d}_{view}.png')
                scene.render.filepath = path
                bpy.ops.render.render(write_still=True)
                cells[(item['clip'], frame, view)] = path
        print(f'  rendered {item["clip"]}: frames {[e["frame"] for e in item["frames"]]}')
    return cells


# --------------------------------------------------------------------------- #
# Sheet composition


def _load_rgba(path):
    im = bpy.data.images.load(path, check_existing=False)
    w, h = im.size
    arr = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    bpy.data.images.remove(im)
    return arr[::-1]  # pixels are bottom-up; keep sheets top-down


def _save_rgba(arr, path):
    arr = np.ascontiguousarray(arr[::-1])  # back to bottom-up
    h, w, _ = arr.shape
    im = bpy.data.images.new('review_out', width=w, height=h, alpha=True)
    im.pixels.foreach_set(arr.ravel())
    im.filepath_raw = path
    im.file_format = 'PNG'
    im.save()
    bpy.data.images.remove(im)


def _div(w, h, col):
    return np.full((h, w, 4), col, dtype=np.float32)


def choose_cell(rows, has_before):
    img_cols = 10 if has_before else 5
    fixed_x = (5 * PAIR_GAP if has_before else 0) + 4 * LINE + 2 * LINE
    fixed_y = (rows - 1) * LINE + 2 * LINE
    cell = min(CELL,
               (MAX_SIDE - fixed_x) // img_cols,
               (MAX_SIDE - fixed_y) // max(1, rows))
    return max(32, cell)


def build_sheet(item, cells_after, cells_before, has_before):
    rows = []
    for entry in item['frames']:
        frame = entry['frame']
        parts = []
        for vi, view in enumerate(VIEWS):
            key = (item['clip'], frame, view)
            after = _load_rgba(cells_after[key])
            if has_before:
                bpath = cells_before.get(key)
                before = _load_rgba(bpath) if bpath else _div(after.shape[1], after.shape[0], MISSING_COL)
                parts.extend([before, _div(PAIR_GAP, after.shape[0], PAIR_COL), after])
            else:
                parts.append(after)
            if vi < len(VIEWS) - 1:
                parts.append(_div(LINE, after.shape[0], LINE_COL))
        rows.append(np.concatenate(parts, axis=1))

    width = rows[0].shape[1]
    stacked = [_div(width, LINE, LINE_COL)]
    for ri, row in enumerate(rows):
        if ri:
            stacked.append(_div(width, LINE, LINE_COL))
        stacked.append(row)
    stacked.append(_div(width, LINE, LINE_COL))
    sheet = np.concatenate(stacked, axis=0)
    side = _div(LINE, sheet.shape[0], LINE_COL)
    return np.concatenate([side, sheet, side], axis=1)


# --------------------------------------------------------------------------- #
# Legend


def _legend_text(inp, before, plan, cell, has_before, sheet_files):
    out = ['# Review sheet legend', '']
    out += [f'- After (input): `{inp}`',
            f'- Before: `{before}`' if before else '- Before: (none)',
            '- Views, left to right: ' + ', '.join(VIEWS),
            f'- Cell size: {cell} x {cell} px; thin divider {LINE} px',
            f'- Before/after divider: {PAIR_GAP} px dark grey'
            if has_before else '- Mode: after only']
    out.append('')

    for item in plan:
        clip = item['clip']
        out.append(f'## {clip}')
        out.append(f'Sheet: `{os.path.basename(sheet_files[clip])}`')
        out.append('')
        out.append('Frames chosen (top to bottom):')
        for ri, entry in enumerate(item['frames'], 1):
            reason = '; '.join(entry['reasons'])
            out.append(f'- Row {ri}: frame {entry["frame"]} - {reason}')
        out.append('')
        out.append('Cells in reading order (row by row):')
        n = 1
        for ri, entry in enumerate(item['frames'], 1):
            for view in VIEWS:
                mode = 'before | after' if has_before else 'after'
                out.append(f'{n}. {clip} | row {ri} | {view} | frame {entry["frame"]} | {mode}')
                n += 1
        out.append('')
    return '\n'.join(out)


# --------------------------------------------------------------------------- #
# Main


def main():
    t0 = time.perf_counter()
    inp, prefix, before = parse_args(sys.argv)
    inp = os.path.abspath(inp)
    if before:
        before = os.path.abspath(before)
    prefix = os.path.abspath(prefix)
    out_dir = os.path.dirname(prefix) or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    has_before = before is not None

    # 1. Analyse the after scene to choose the frames.
    _reset_scene()
    scene, arm = _import_glb(inp)
    _prepare_animation(arm)
    plan = choose_plan(scene, arm, arm.animation_data)
    if not plan:
        raise RuntimeError('no clips found')

    rows = max(len(item['frames']) for item in plan)
    cell = choose_cell(rows, has_before)
    print(f'Frames per clip: ' + ', '.join(f'{p["clip"]}={[e["frame"] for e in p["frames"]]}' for p in plan))
    print(f'Cell size: {cell} px')

    tmp = tempfile.mkdtemp(prefix='review_sheet_')
    written = []
    try:
        # 2. Render every cell for each source.
        print(f'Rendering after: {os.path.basename(inp)}')
        cells_after = render_source(inp, plan, cell, os.path.join(tmp, 'after'))
        cells_before = {}
        if has_before:
            print(f'Rendering before: {os.path.basename(before)}')
            cells_before = render_source(before, plan, cell, os.path.join(tmp, 'before'))

        # 3. Compose one sheet per clip.
        sheet_files = {}
        for item in plan:
            sheet = build_sheet(item, cells_after, cells_before, has_before)
            path = f'{prefix}_{item["clip"]}.png'
            _save_rgba(sheet, path)
            sheet_files[item['clip']] = path
            written.append(path)
            print(f'  wrote {path} ({sheet.shape[1]}x{sheet.shape[0]})')

        legend_path = f'{prefix}_legend.md'
        text = _legend_text(inp, before, plan, cell, has_before, sheet_files)
        with open(legend_path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        written.append(legend_path)
        print(f'  wrote {legend_path}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print('Files written:')
    for path in written:
        print(f'  {path}')
    print(f'Total time: {time.perf_counter() - t0:.1f}s')


main()
