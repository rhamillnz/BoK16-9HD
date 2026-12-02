"""Render 5-view EEVEE comparison sheets for rigged wyvern GLBs across all clips.

Usage:
    blender -b --factory-startup --python-exit-code 1 -P tools/bake/review_wyvern.py -- \
        <rig.glb> <out_prefix> [--before <before.glb>]
"""

import math
import os
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector


CELL = 400
LINE = 2
PAIR_GAP = 6
CLIP_NAMES = ['idle', 'walk', 'attack', 'block', 'cast', 'hit', 'death']
VIEWS = [
    ('game', Vector((0.4056, -0.4056, 0.8192)).normalized()),
    ('side', Vector((1.0, 0.0, 0.05)).normalized()),
    ('back', Vector((0.0, 1.0, 0.08)).normalized()),
    ('front34', Vector((-0.38, -0.89, 0.30)).normalized()),
    ('top', Vector((0.0, 0.0, 1.0))),
]


def _pick_eevee_engine(scene):
    engines = {e.identifier for e in scene.render.bl_rna.properties['engine'].enum_items}
    for cand in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE'):
        if cand in engines:
            scene.render.engine = cand
            return cand
    scene.render.engine = 'CYCLES'
    return 'CYCLES'


def _setup_lighting_and_cam(scene):
    world = bpy.data.worlds.new('ReviewWorld')
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs[0].default_value = (0.20, 0.22, 0.25, 1.0)
        bg.inputs[1].default_value = 0.8

    for name, rot_deg, energy in [
        ('KeySun', (48.0, 0.0, -35.0), 3.0),
        ('FillSun', (65.0, 0.0, 145.0), 1.4),
        ('RimSun', (35.0, 0.0, 180.0), 1.2),
    ]:
        ldata = bpy.data.lights.new(name=name, type='SUN')
        ldata.energy = energy
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        lobj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        bpy.context.collection.objects.link(lobj)

    cdata = bpy.data.cameras.new('ReviewCam')
    cdata.type = 'ORTHO'
    cdata.clip_start = 0.05
    cdata.clip_end = 100.0
    cobj = bpy.data.objects.new('ReviewCam', cdata)
    bpy.context.collection.objects.link(cobj)
    scene.camera = cobj

    # Subtle Z=0 ground reference disk so foot/wrist contact and death contact are clear
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=2.4, depth=0.004, location=(0.0, 0.0, -0.004))
    disk = bpy.context.active_object
    disk.name = 'GroundDisk'
    mat = bpy.data.materials.new('GroundMat')
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    if bsdf:
        bsdf.inputs['Base Color'].default_value = (0.14, 0.15, 0.17, 1.0)
        bsdf.inputs['Roughness'].default_value = 0.95
    disk.data.materials.append(mat)
    return cobj


def _aim_ortho_cam(cam_obj, center, view_dir, ortho_scale, dist=10.0):
    pos = center + view_dir * dist
    cam_obj.location = pos
    if abs(view_dir.z) > 0.99:
        cam_obj.rotation_euler = (0.0, 0.0, math.pi)
    else:
        track = (-view_dir).to_track_quat('-Z', 'Y')
        cam_obj.rotation_euler = track.to_euler()
    cam_obj.data.ortho_scale = ortho_scale


def _import_model(glb_path, collection_name):
    col = bpy.data.collections.new(collection_name)
    bpy.context.scene.collection.children.link(col)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb_path)
    raw_objs = [o for o in bpy.data.objects if o not in before]
    objs = []
    for o in raw_objs:
        in_unexported = any(c.name == 'glTF_not_exported' for c in o.users_collection)
        if o.name.startswith('Icosphere') or in_unexported:
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        objs.append(o)
    for uc in list(bpy.data.collections):
        if uc.name == 'glTF_not_exported' and not uc.objects:
            bpy.data.collections.remove(uc)
    arms = [o for o in objs if o.type == 'ARMATURE']
    meshes = [o for o in objs if o.type == 'MESH']
    return col, objs, arms[0], meshes


def _eval_bbox_and_hips(arm, meshes):
    deps = bpy.context.evaluated_depsgraph_get()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for m in meshes:
        ev = m.evaluated_get(deps)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            p = mw @ v.co
            mn.x = min(mn.x, p.x)
            mn.y = min(mn.y, p.y)
            mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x)
            mx.y = max(mx.y, p.y)
            mx.z = max(mx.z, p.z)
        ev.to_mesh_clear()
    hips = arm.matrix_world @ arm.pose.bones['hips'].head
    return mn, mx, hips.copy()


def _reset_pose(arm):
    if arm.animation_data:
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.rotation_euler = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()


def _set_action(arm, clip_name):
    if not arm.animation_data:
        return None
    # Match exact clip name or suffix
    for act in bpy.data.actions:
        if act in _model_actions(arm) and (act.name == clip_name or act.name.startswith(clip_name + '.')):
            arm.animation_data.action = act
            return act
    return None


def _model_actions(arm):
    acts = set()
    if arm.animation_data:
        if arm.animation_data.action:
            acts.add(arm.animation_data.action)
        for trk in arm.animation_data.nla_tracks:
            for st in trk.strips:
                if st.action:
                    acts.add(st.action)
    return acts


def _load_rgba(filepath):
    img = bpy.data.images.load(filepath)
    w, h = img.size[0], img.size[1]
    arr = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)
    return arr


def _save_rgba(arr, out_path):
    h, w, _ = arr.shape
    img = bpy.data.images.new('_sheet_tmp', width=w, height=h, alpha=True)
    img.pixels.foreach_set(arr.ravel().tolist())
    img.filepath_raw = out_path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def _render_model_tiles(scene, cam_obj, model_info, actions_by_clip, clips_to_render, tmp_dir, tag):
    col, objs, arm, meshes = model_info
    col.hide_render = False
    _reset_pose(arm)
    mn, mx, rest_hips = _eval_bbox_and_hips(arm, meshes)
    rest_center = 0.5 * (mn + mx)
    span = mx - mn
    ortho_scale = max(span.x, span.y, span.z) * 1.12

    tiles = {}  # (clip, row_idx, view_name) -> numpy (CELL, CELL, 4)
    for clip in clips_to_render:
        act = actions_by_clip.get(clip)
        if act is None:
            continue
        # Disable NLA while evaluating a single action directly
        for trk in arm.animation_data.nla_tracks:
            trk.mute = True
        arm.animation_data.action = act
        f0 = int(round(act.frame_range[0]))
        f1 = int(round(act.frame_range[1]))
        sample_frames = [f0 + round(k * (f1 - f0) / 4) for k in range(5)]

        for r_idx, f in enumerate(sample_frames):
            scene.frame_set(f)
            bpy.context.view_layer.update()
            hips_now = arm.matrix_world @ arm.pose.bones['hips'].head
            target_center = rest_center + (hips_now - rest_hips)
            for vname, vdir in VIEWS:
                _aim_ortho_cam(cam_obj, target_center, vdir, ortho_scale)
                out_tile = os.path.join(tmp_dir, f'{tag}_{clip}_{r_idx}_{vname}.png')
                scene.render.filepath = out_tile
                bpy.ops.render.render(write_still=True)
                tiles[(clip, r_idx, vname)] = _load_rgba(out_tile)

    col.hide_render = True
    return tiles, sample_frames


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    rig_path = argv[0]
    out_prefix = argv[1]
    before_path = None
    if '--before' in argv:
        before_path = argv[argv.index('--before') + 1]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    _pick_eevee_engine(scene)
    scene.render.resolution_x = CELL
    scene.render.resolution_y = CELL
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'

    cam_obj = _setup_lighting_and_cam(scene)

    rig_info = _import_model(rig_path, 'RigModel')
    rig_actions = {}
    for act in _model_actions(rig_info[2]):
        base = act.name.split('.')[0]
        if base in CLIP_NAMES:
            rig_actions[base] = act
    rig_info[0].hide_render = True

    before_info = None
    before_actions = {}
    if before_path:
        before_info = _import_model(before_path, 'BeforeModel')
        for act in _model_actions(before_info[2]):
            base = act.name.split('.')[0]
            if base in CLIP_NAMES:
                before_actions[base] = act
        before_info[0].hide_render = True

    os.makedirs(os.path.dirname(os.path.abspath(out_prefix)), exist_ok=True)
    clips_present = [c for c in CLIP_NAMES if c in rig_actions]

    with tempfile.TemporaryDirectory() as tmp_dir:
        rig_tiles, _ = _render_model_tiles(scene, cam_obj, rig_info, rig_actions, clips_present, tmp_dir, 'rig')
        bef_tiles = {}
        if before_info:
            bef_tiles, _ = _render_model_tiles(scene, cam_obj, before_info, before_actions, clips_present, tmp_dir, 'bef')

        num_views = len(VIEWS)
        num_rows = 5
        pair_w = (2 * CELL + LINE) if before_info else CELL
        sheet_w = num_views * pair_w + (num_views - 1) * PAIR_GAP
        sheet_h = num_rows * CELL + (num_rows - 1) * LINE

        out_paths = []
        for clip in clips_present:
            canvas = np.full((sheet_h, sheet_w, 4), [0.10, 0.11, 0.13, 1.0], dtype=np.float32)
            for r_idx in range(num_rows):
                # Note: image row 0 is bottom in Blender OpenGL buffers
                y0 = sheet_h - (r_idx + 1) * CELL - r_idx * LINE
                for v_idx, (vname, _) in enumerate(VIEWS):
                    x0 = v_idx * (pair_w + PAIR_GAP)
                    if before_info and (clip, r_idx, vname) in bef_tiles:
                        canvas[y0:y0 + CELL, x0:x0 + CELL, :] = bef_tiles[(clip, r_idx, vname)]
                        canvas[y0:y0 + CELL, x0 + CELL + LINE:x0 + 2 * CELL + LINE, :] = rig_tiles[(clip, r_idx, vname)]
                    else:
                        canvas[y0:y0 + CELL, x0:x0 + CELL, :] = rig_tiles[(clip, r_idx, vname)]

            out_png = f'{out_prefix}_{clip}.png'
            _save_rgba(canvas, out_png)
            out_paths.append(out_png)
            print(f'Saved {out_png} ({sheet_w}x{sheet_h})')

    legend_path = f'{out_prefix}_legend.md'
    with open(legend_path, 'w', encoding='utf-8') as f:
        f.write('# Wyvern Review Sheets\n\n')
        f.write(f'- Rig: `{rig_path}`\n')
        if before_path:
            f.write(f'- Before: `{before_path}` (left tile of each pair = before, right tile = rig)\n')
        f.write('- Columns (left -> right): `' + '`, `'.join(v[0] for v in VIEWS) + '`\n')
        f.write('- Rows (top -> bottom): 5 evenly spaced keyframes `[0%, 25%, 50%, 75%, 100%]`\n')
    print(f'Saved {legend_path}')


if __name__ == '__main__':
    main()
