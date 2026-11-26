# Contact sheet of every clip of a rigged GLB: 4 frames per clip, front three-quarter, Workbench with texture colour.
# blender -b -P render_clips.py -- RIGGED.glb OUT_DIR
import bpy, sys, os, math
from mathutils import Vector
src, out = sys.argv[sys.argv.index('--') + 1:][:2]
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'; sc.display.shading.color_type = 'TEXTURE'; sc.display.shading.light = 'STUDIO'
sc.display.shading.show_shadows = True
sc.render.resolution_x, sc.render.resolution_y = 360, 480
w = bpy.data.worlds.new('w'); sc.world = w
bpy.ops.mesh.primitive_plane_add(size=6); fl = bpy.context.active_object
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; cam.data.ortho_scale = 2.9
import os as _o; d = Vector(tuple(float(v) for v in _o.environ.get('CAMDIR', '1.6,-4.0,1.6').split(','))); cam.location = Vector((0, 0, 1.0)) + d
cam.rotation_euler = (Vector((0, 0, 1.0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
if arm.animation_data is None: arm.animation_data_create()
for t in list(arm.animation_data.nla_tracks): arm.animation_data.nla_tracks.remove(t)
for act in bpy.data.actions:
    arm.animation_data.action = act
    if hasattr(arm.animation_data, 'action_slot') and act.slots: arm.animation_data.action_slot = act.slots[0]
    f0, f1 = (int(round(x)) for x in act.frame_range)
    for k in range(4):
        sc.frame_set(round(f0 + (f1 - f0) * k / 4))
        sc.render.filepath = os.path.join(out, '%s_%d.png' % (act.name, k)); bpy.ops.render.render(write_still=True)
print('clips', [a.name for a in bpy.data.actions])
