# Long-robe post-pass for the DEATH clip only (pug, farmwife, patrus).
# Cause: in death the cloth_robe_* chains are keyed rigidly off the pelvis (hanging "down" in the pelvis frame), while the
# thigh/calf/foot bones fold forward. The robe (and the legs inside it) therefore lies under/behind the body and only the boots
# (weighted to foot_/ball_) stay with the feet, so they look detached on the floor.
# Fix: re-key only the cloth_robe_* bones of the `death` action so each chain's three segments follow the hip->knee->ankle
# polyline of the leg on its side (centre chains average both legs). Mesh, weights, other bones and other clips are untouched.
# Usage: blender.exe -b --factory-startup -P tools/bake/robe_death_boots_pass.py -- IN.glb OUT.glb
import sys
import bpy
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index('--') + 1:]
IN, OUT = args[0], args[1]
CLIP = 'death'

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=IN)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
assert arm.matrix_world == Matrix.Identity(4)
sc = bpy.context.scene
ad = arm.animation_data
P = arm.pose.bones
chains = {}
for b in arm.data.bones:
    if b.name.startswith('cloth_robe_'):
        _, _, i, k = b.name.split('_')
        chains.setdefault(int(i), {})[int(k)] = b.name
NSEG = max(len(c) for c in chains.values())
side_w = {}
for i, c in chains.items():
    x = arm.data.bones[c[0]].head_local.x
    t = min(1.0, max(0.0, 0.5 + x / 0.20))
    side_w[i] = t * t * (3 - 2 * t)  # 1 = left leg (x>0), 0 = right leg


def leg_pts(sd):
    return [P[f'thigh_{sd}'].head.copy(), P[f'calf_{sd}'].head.copy(), P[f'foot_{sd}'].head.copy()]


def along(pts, t):
    seg = [(pts[1] - pts[0]).length, (pts[2] - pts[1]).length]
    d = t * (seg[0] + seg[1])
    if d <= seg[0]:
        return pts[0].lerp(pts[1], d / seg[0])
    return pts[1].lerp(pts[2], min(1.0, (d - seg[0]) / seg[1]))


act = bpy.data.actions[CLIP]
ad.action = act
if act.slots:
    ad.action_slot = act.slots[0]
f0, f1 = int(act.frame_range[0]), int(act.frame_range[1])
poses = {}
for f in range(f0, f1 + 1):
    sc.frame_set(f)
    L, R = leg_pts('l'), leg_pts('r')
    for i, c in chains.items():
        w = side_w[i]
        for k in range(NSEG):
            pb = P[c[k]]
            t0, t1 = k / NSEG, (k + 1) / NSEG
            a = along(L, t0).lerp(along(R, t0), 1 - w)
            b = along(L, t1).lerp(along(R, t1), 1 - w)
            # aim the segment at the leg point where it should end; the first segment keeps the leg direction
            dn = (b - a).normalized() if k == 0 else (b - pb.head).normalized()
            d = (pb.tail - pb.head).normalized()
            Rm = d.rotation_difference(dn).to_matrix().to_4x4()
            h = pb.head.copy()
            pb.matrix = Matrix.Translation(h) @ Rm @ Matrix.Translation(-h) @ pb.matrix
            bpy.context.view_layer.update()
            pb.keyframe_insert('rotation_quaternion', frame=f)
print('re-keyed', sum(len(c) for c in chains.values()), 'cloth bones in', CLIP, 'frames', f0, f1)

for o in bpy.data.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True,
                          export_animations=True, export_animation_mode='ACTIONS', export_force_sampling=True,
                          export_frame_step=1, export_optimize_animation_size=True, export_tangents=True,
                          export_image_format='WEBP', export_image_quality=90, export_yup=True,
                          export_draco_mesh_compression_enable=True)
print('done')
