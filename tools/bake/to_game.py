# Export a finished Tripo party character into the game (C:/ISOBaK/public/models/party_tripo/<name>.glb).
# Takes the reviewed compare model (public/models/compare/<name>_cloth.glb) and the game's old party model
# (C:/ISOBaK/public/models/party/<name>.glb) and:
#   - moves the old model's `weapon` (bone-parented to hand_r) onto the new rig, same offset from the hand;
#   - names the armature `Rig` and writes the `height` extra the game scales by (body height x 1.0104, the same
#     ratio as the old Locklear: extras 1.8283 / body 1.8094);
#   - exports with the usual settings plus extras.
# Mesh, weights and clips of the new model are not changed.
# Usage: blender.exe -b --factory-startup -P tools/bake/to_game.py -- NEW_cloth.glb OLD_party.glb OUT.glb
import sys
import bpy

NEW, OLD, OUT = sys.argv[sys.argv.index('--') + 1:][:3]
HEIGHT_RATIO = 1.8283412456512451 / 1.8094

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=NEW)
new_objs = set(bpy.data.objects)
arm = next(o for o in new_objs if o.type == 'ARMATURE')
body = bpy.data.objects['body']

bpy.ops.import_scene.gltf(filepath=OLD)
old_objs = set(bpy.data.objects) - new_objs
weapon = next((o for o in old_objs if o.name.startswith('weapon') and o.type == 'MESH'), None)
if weapon is not None:
    assert weapon.parent_type == 'BONE' and weapon.parent_bone == 'hand_r', (weapon.parent_type, weapon.parent_bone)
    basis = weapon.matrix_basis.copy()
    pinv = weapon.matrix_parent_inverse.copy()
    weapon.parent = arm
    weapon.parent_type = 'BONE'
    weapon.parent_bone = 'hand_r'
    weapon.matrix_parent_inverse = pinv
    weapon.matrix_basis = basis
    weapon.name = 'weapon'
    old_objs.discard(weapon)
for o in old_objs:
    bpy.data.objects.remove(o, do_unlink=True)
for a in list(bpy.data.armatures):
    if a.users == 0:
        bpy.data.armatures.remove(a)

arm.name = 'Rig'
zs = [(body.matrix_world @ v.co).z for v in body.data.vertices]
arm['height'] = (max(zs) - min(zs)) * HEIGHT_RATIO
print(f'weapon: {weapon is not None}; Rig height extra {arm["height"]:.4f}; clips {sorted(a.name for a in bpy.data.actions)}')

# the old model's actions were imported too; keep only the new model's (they come first, the old ones get .001)
for a in list(bpy.data.actions):
    if a.name.endswith('.001'):
        bpy.data.actions.remove(a)

for o in bpy.data.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True, export_extras=True,
                          export_animations=True, export_animation_mode='ACTIONS', export_force_sampling=True,
                          export_frame_step=1, export_optimize_animation_size=True, export_tangents=True,
                          export_image_format='WEBP', export_image_quality=90, export_yup=True,
                          export_draco_mesh_compression_enable=True)
print('done', OUT)
