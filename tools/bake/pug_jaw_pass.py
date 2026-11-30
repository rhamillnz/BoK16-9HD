# Pug post-pass: make the whole face, jaw, beard and hood follow the Head bone rigidly, and blend the collar/neck
# from Head to neck to chest over a short band below the jaw. Changes ONLY vertex-group weights of the `body` mesh,
# only for vertices in the head/neck column; bones, animations, other meshes and all other vertices are untouched.
#   z >= hz - FULL            -> 100% Head (jaw, beard, hood)
#   hz - BAND_END < z < that  -> smoothstep blend from the existing weights to 100% Head
#   outside radius R0..R1 of the neck axis (shoulders) the blend fades out.
# Usage: blender.exe -b --factory-startup -P tools/bake/pug_jaw_pass.py -- IN.glb OUT.glb
import os
import sys
import bpy
from mathutils import Matrix

args = sys.argv[sys.argv.index('--') + 1:]
IN, OUT = args[0], args[1]
FULL = float(os.environ.get('JAW_FULL', '0.045'))      # metres below the Head bone origin that are still 100% Head
BAND = float(os.environ.get('JAW_BAND', '0.055'))      # length of the blend band below that
R0 = float(os.environ.get('JAW_R0', '0.15'))
R1 = float(os.environ.get('JAW_R1', '0.20'))
MAXINF = 4

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=IN)
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
assert arm.matrix_world == Matrix.Identity(4)
body = bpy.data.objects['body']
vg = body.vertex_groups
hg = vg['Head'].index
hz = arm.data.bones['Head'].head_local.z
ny = arm.data.bones['neck_01'].head_local.y
names = {g.index: g.name for g in vg}
def sstep(t):
    t = max(0.0, min(1.0, t)); return t * t * (3 - 2 * t)

stats = {'full': 0, 'band': 0}
for v in body.data.vertices:
    x, y, z = v.co
    rad = (x * x + (y - ny) ** 2) ** 0.5
    if z < hz - FULL - BAND or z > hz + 0.4 or rad > R1:
        continue
    t = 1.0 if z >= hz - FULL else 1.0 - sstep((hz - FULL - z) / BAND)
    t *= 1.0 - sstep((rad - R0) / (R1 - R0))
    if t < 0.01:
        continue
    ws = {e.group: e.weight for e in v.groups if e.weight > 1e-6}
    cur = ws.get(hg, 0.0)
    if cur >= 0.9999 and t >= 0.9999:
        continue
    new = {g: w * (1 - t) for g, w in ws.items() if g != hg}
    new[hg] = cur * (1 - t) + t
    top = sorted(new.items(), key=lambda kv: -kv[1])[:MAXINF]
    tot = sum(w for _, w in top)
    for g in [e.group for e in v.groups]:
        vg[g].remove([v.index])
    for g, w in top:
        if w / tot > 1e-5:
            vg[g].add([v.index], w / tot, 'REPLACE')
    stats['full' if t >= 0.9999 else 'band'] += 1
print('jaw pass: hz %.3f; vertices set to full Head %d, blended in band %d' % (hz, stats['full'], stats['band']))

for o in bpy.data.objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_skins=True,
                          export_animations=True, export_animation_mode='ACTIONS', export_force_sampling=True,
                          export_frame_step=1, export_optimize_animation_size=True, export_tangents=True,
                          export_image_format='WEBP', export_image_quality=90, export_yup=True,
                          export_draco_mesh_compression_enable=True)
print('done')
