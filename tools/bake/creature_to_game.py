# Export a reviewed creature rig (troll_rig.glb, goblin_rig.glb, rusalki_rig.glb) into the game format
# (C:/BoK16-9HD/art/creatures/_game/<tro|gob|rus>.glb) matching ISOBaK's expectations:
#   - Renames armature to `Rig` and writes `height` (rest-pose standing height x HEIGHT_RATIO) + copies `alpha` extra if present.
#   - Drops all meshes/armatures/actions imported from the reference creature GLB (troll has no weapon).
#   - Optionally caps texture dimensions (--max-tex N) and WebP quality (--webp-q Q) to keep GLBs well under 4 MB.
#   - Re-imports the exported GLB to verify nodes, extras, bone count, clips, and byte size.
#
# Usage:
#   blender -b --factory-startup --python-exit-code 1 -P tools/bake/creature_to_game.py -- \
#       NEW_RIG.glb OLD_GAME.glb OUT.glb [--max-tex 1536] [--webp-q 80] [--clamp-metallic 0.08] [--ao-floor 0.68] [--normal-strength 0.45]

import os
import sys

import bpy
import numpy as np

HEIGHT_RATIO = 1.8283412456512451 / 1.8094


def parse_args():
    args = sys.argv[sys.argv.index('--') + 1:]
    if len(args) < 3:
        raise SystemExit(
            'usage: creature_to_game.py -- NEW_RIG.glb OLD_GAME.glb OUT.glb '
            '[--max-tex N] [--webp-q Q] [--clamp-metallic M] [--ao-floor A] [--normal-strength S]'
        )
    new_path, old_path, out_path = args[:3]
    max_tex = 0
    webp_q = 80
    clamp_metallic = 1.0
    ao_floor = 0.0
    normal_strength = 1.0
    i = 3
    while i < len(args):
        if args[i] == '--max-tex' and i + 1 < len(args):
            max_tex = int(args[i + 1])
            i += 2
        elif args[i] == '--webp-q' and i + 1 < len(args):
            webp_q = int(args[i + 1])
            i += 2
        elif args[i] == '--clamp-metallic' and i + 1 < len(args):
            clamp_metallic = float(args[i + 1])
            i += 2
        elif args[i] == '--ao-floor' and i + 1 < len(args):
            ao_floor = float(args[i + 1])
            i += 2
        elif args[i] == '--normal-strength' and i + 1 < len(args):
            normal_strength = float(args[i + 1])
            i += 2
        else:
            raise SystemExit(f'unknown argument: {args[i]}')
    return new_path, old_path, out_path, max_tex, webp_q, clamp_metallic, ao_floor, normal_strength


def _sample_world_verts(body_obj):
    deps = bpy.context.evaluated_depsgraph_get()
    ev = body_obj.evaluated_get(deps)
    me = ev.to_mesh()
    mw = ev.matrix_world
    pts = [mw @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    return pts


def main():
    new_path, old_path, out_path, max_tex, webp_q, clamp_metallic, ao_floor, normal_strength = parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=new_path)
    new_objs = set(bpy.data.objects)
    orig_actions = set(bpy.data.actions)
    arm = next(o for o in new_objs if o.type == 'ARMATURE')
    body = bpy.data.objects['body']

    bpy.ops.import_scene.gltf(filepath=old_path)
    old_objs = set(bpy.data.objects) - new_objs
    old_arm = next((o for o in old_objs if o.type == 'ARMATURE'), None)
    old_alpha = old_arm.get('alpha') if old_arm is not None else None

    for o in old_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    for a in list(bpy.data.actions):
        if a not in orig_actions:
            bpy.data.actions.remove(a)
    for a in list(bpy.data.armatures):
        if a.users == 0:
            bpy.data.armatures.remove(a)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)

    arm.name = 'Rig'
    body.name = 'body'
    arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    zs = [(body.matrix_world @ v.co).z for v in body.data.vertices]
    arm['height'] = float((max(zs) - min(zs)) * HEIGHT_RATIO)
    arm.data.pose_position = 'POSE'
    bpy.context.view_layer.update()
    if old_alpha is not None:
        arm['alpha'] = float(old_alpha)

    if max_tex > 0:
        for img in bpy.data.images:
            w, h = img.size[0], img.size[1]
            if w > max_tex or h > max_tex:
                scale = max_tex / max(w, h)
                nw = max(1, int(round(w * scale)))
                nh = max(1, int(round(h * scale)))
                print(f'scaling image {img.name}: {w}x{h} -> {nw}x{nh}')
                img.scale(nw, nh)

    if clamp_metallic < 1.0 or ao_floor > 0.0:
        for img in bpy.data.images:
            low = img.name.lower()
            if ('_orm' in low or low == 'orm') and 'normal' not in low and img.size[0] > 0:
                arr = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
                if ao_floor > 0.0:
                    arr[:, 0] = ao_floor + (1.0 - ao_floor) * arr[:, 0]
                if clamp_metallic < 1.0:
                    arr[:, 1] = np.maximum(arr[:, 1], 0.55)
                    arr[:, 2] = np.minimum(arr[:, 2], clamp_metallic)
                img.pixels.foreach_set(arr.ravel().tolist())
                img.pack()
                print(
                    f'clamped ORM {img.name}: ao_mean={float(arr[:, 0].mean()):.3f} '
                    f'rough_mean={float(arr[:, 1].mean()):.3f} metal_mean={float(arr[:, 2].mean()):.3f}'
                )

    if normal_strength < 1.0:
        flat = np.array([0.5, 0.5, 1.0], dtype=np.float32)
        for img in bpy.data.images:
            low = img.name.lower()
            if 'normal' in low and 'superhero' not in low and img.size[0] > 0:
                arr = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
                arr[:, :3] = (1.0 - normal_strength) * flat + normal_strength * arr[:, :3]
                img.pixels.foreach_set(arr.ravel().tolist())
                img.pack()
                print(f'softened normal {img.name} strength={normal_strength:.2f}')

    for x in bpy.context.selected_objects:
        x.select_set(False)
    for o in (arm, body):
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm

    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format='GLB',
        use_selection=True,
        export_skins=True,
        export_extras=True,
        export_animations=True,
        export_animation_mode='ACTIONS',
        export_force_sampling=True,
        export_frame_step=1,
        export_optimize_animation_size=True,
        export_tangents=True,
        export_image_format='WEBP',
        export_image_quality=webp_q,
        export_yup=True,
        export_draco_mesh_compression_enable=True,
    )

    # Re-import to verify final exported GLB
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=out_path)
    v_objs = [(o.name, o.type) for o in bpy.data.objects]
    v_arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    v_body = bpy.data.objects['body']
    v_extras = {k: v_arm[k] for k in v_arm.keys() if not k.startswith('_')}
    v_clips = sorted(a.name for a in bpy.data.actions)

    # Verify skinning + attack animation actually deform the exported mesh
    atk_act = next(a for a in bpy.data.actions if a.name == 'attack')
    if v_arm.animation_data is None:
        v_arm.animation_data_create()
    for trk in v_arm.animation_data.nla_tracks:
        trk.mute = True
    v_arm.animation_data.action = atk_act
    f0 = int(round(atk_act.frame_range[0]))
    f1 = int(round(atk_act.frame_range[1]))
    fm = (f0 + f1) // 2
    bpy.context.scene.frame_set(f0)
    bpy.context.view_layer.update()
    pts0 = _sample_world_verts(v_body)
    bpy.context.scene.frame_set(fm)
    bpy.context.view_layer.update()
    ptsm = _sample_world_verts(v_body)
    max_disp = max((pm - p0).length for p0, pm in zip(pts0, ptsm))
    assert max_disp > 0.05, f'Animation appears frozen: attack_disp={max_disp:.4f}'

    size_bytes = os.path.getsize(out_path)
    print(
        f'VERIFIED {os.path.basename(out_path)}: bytes={size_bytes} ({size_bytes / 1048576:.2f} MB) '
        f'objs={v_objs} bones={len(v_arm.data.bones)} extras={v_extras} clips={v_clips} '
        f'attack_disp={max_disp:.3f}m'
    )


main()
