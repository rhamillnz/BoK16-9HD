# Farmgirl post-pass: lower the high knee lift of the run/sprint reference clips so the leading knee stays inside
# her skirt (the reference run lifts the knee almost to hip height, above the top of the skirt chains, so the shin
# and the stocking top came out in front of the hem and looked like a detached leg).
# For each frame of the listed clips, the forward swing of each thigh (angle from straight down, in the side view)
# above A_MAX degrees is softly compressed. The calf/foot keep their local rotations, so the knee bend is kept.
# Only thigh_l / thigh_r are re-keyed, only in those clips; mesh, weights, skirt bones and other clips are untouched.
# Usage:
#   blender.exe -b --factory-startup -P tools/bake/fg_knee_pass.py -- IN_cloth.glb OUT_cloth.glb [A_MAX] [SOFT]
import math
import sys
import bpy
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index('--') + 1:]
IN, OUT = args[0], args[1]
A_MAX = math.radians(float(args[2]) if len(args) > 2 else 35.0)
SOFT = float(args[3]) if len(args) > 3 else 0.25
CLIPS = ('run', 'sprint')

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=IN)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
assert arm.matrix_world == Matrix.Identity(4)
FWD = Vector((0.0, -1.0, 0.0))  # character faces -Y

sc = bpy.context.scene
ad = arm.animation_data
P = arm.pose.bones
FOOT = {sd: [n for n in (f'foot_{sd}', f'ball_{sd}') if n in P] for sd in ('l', 'r')}
REST_Z = {sd: [arm.data.bones[n].head_local.z for n in FOOT[sd]] + [arm.data.bones[FOOT[sd][-1]].tail_local.z]
          for sd in ('l', 'r')}  # ankle, ball, toe heights at rest (foot flat on the floor)
print('foot bones', FOOT, 'rest z', REST_Z)
for act in bpy.data.actions:
    if act.name not in CLIPS:
        continue
    ad.action = act
    if act.slots:
        ad.action_slot = act.slots[0]
    f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
    before, after = 0.0, 0.0
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        for side in ('l', 'r'):
            pb = arm.pose.bones[f'thigh_{side}']
            h, t = pb.head.copy(), pb.tail.copy()
            d = t - h
            fw, dn, x = d.dot(FWD), -d.z, d.x
            ang = math.atan2(fw, dn)
            before = max(before, math.degrees(ang))
            if ang <= A_MAX:
                after = max(after, math.degrees(ang))
                continue
            # foot points move rigidly with the thigh; never let them go lower than the floor clearance
            fps = [P[n].head.copy() for n in FOOT[side]] + [P[FOOT[side][-1]].tail.copy()]
            # each point (ankle, ball, toe) may not end lower than its rest height + 3.5 cm, unless it already was
            # (the heel of the boot hangs ~5-8 cm below the ankle, so the ankle needs its own floor)
            need = [min(p.z, rz + 0.035) for p, rz in zip(fps, REST_Z[side])]
            r = math.hypot(fw, dn)
            for sf in (SOFT, 0.4, 0.55, 0.7, 0.85, 1.0):
                a2 = A_MAX + (ang - A_MAX) * sf
                d2 = FWD * (math.sin(a2) * r) + Vector((0, 0, -1)) * (math.cos(a2) * r) + Vector((x, 0, 0))
                R = d.normalized().rotation_difference(d2.normalized()).to_matrix().to_4x4()
                if all((h + R.to_3x3() @ (p - h)).z >= nz - 1e-4 for p, nz in zip(fps, need)):
                    break
            after = max(after, math.degrees(a2))
            pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ pb.matrix
            bpy.context.view_layer.update()
            pb.keyframe_insert('rotation_quaternion', frame=f)
    print(f'{act.name}: max forward thigh swing {before:.0f} deg -> {after:.0f} deg')

for o in bpy.data.objects:
    o.select_set(True)  # re-export everything that was imported
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True,
                          export_animations=True, export_animation_mode='ACTIONS', export_force_sampling=True,
                          export_frame_step=1, export_optimize_animation_size=True, export_tangents=True,
                          export_image_format='WEBP', export_image_quality=90, export_yup=True,
                          export_draco_mesh_compression_enable=True)
print('done')
