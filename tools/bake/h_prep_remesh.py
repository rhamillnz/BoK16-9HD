# stage 1 (remesh variant): Tripo/Hunyuan/Pixal3D GLB → metres by one known size (AXIS: x length, y depth, z height in Blender, m longest side for props), bottom at 0, centred in x/y,
# front −y (= +z in the game's glTF); 'hp' — the source, 'lp' — voxel-remeshed and decimated to ~TRIS. blender -b -P h_prep_remesh.py -- src.glb out.blend TRIS AXIS SIZE
import bpy, sys, os, math, numpy as np
a = sys.argv[sys.argv.index('--')+1:]; SRC, OUT, TRIS, AXIS, SIZE = a[0], a[1], int(a[2]), a[3], float(a[4])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=SRC)
ms = [o for o in bpy.context.scene.objects if o.type == 'MESH']
for x in bpy.context.selected_objects: x.select_set(False)
for o in ms: o.select_set(True)
bpy.context.view_layer.objects.active = ms[0]
if len(ms) > 1: bpy.ops.object.join()
o = bpy.context.view_layer.objects.active; o.parent = None
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for e in [x for x in bpy.context.scene.objects if x is not o]: bpy.data.objects.remove(e)
o.name = o.data.name = 'hp'
ROTZ = float(os.environ.get('ROTZ', '0'))  # degrees about the vertical axis, to turn the front toward -y (Tripo can face +x)
if ROTZ:
    from mathutils import Matrix
    o.data.transform(Matrix.Rotation(math.radians(ROTZ), 4, 'Z')); o.data.update()
n = len(o.data.vertices); V = np.empty(n * 3, np.float32); o.data.vertices.foreach_get('co', V); V = V.reshape(-1, 3)
lo, hi = V.min(0), V.max(0); k = 'xyz'.index(AXIS) if AXIS in 'xyz' else int(np.argmax(hi - lo)); s = SIZE / (hi[k] - lo[k])
V = (V - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]) * s
o.data.vertices.foreach_set('co', V.reshape(-1)); o.data.update()
print('scale', round(s, 4), 'dims', tuple(round(float(x), 3) for x in V.max(0) - V.min(0)))
lp = o.copy(); lp.data = o.data.copy(); lp.name = lp.data.name = 'lp'; bpy.context.scene.collection.objects.link(lp)
for x in bpy.context.selected_objects: x.select_set(False)
lp.select_set(True); bpy.context.view_layer.objects.active = lp
rm = lp.modifiers.new('rm', 'REMESH')
rm.mode = 'VOXEL'
rm.voxel_size = float(os.environ.get('VOXEL', '0.0045'))
rm.use_smooth_shade = True
bpy.ops.object.modifier_apply(modifier='rm')
tri_m = lp.modifiers.new('tri', 'TRIANGULATE')
bpy.ops.object.modifier_apply(modifier='tri')
print('remeshed tris', len(lp.data.polygons))
m = lp.modifiers.new('d', 'DECIMATE'); m.ratio = TRIS / max(1, len(lp.data.polygons)); m.use_collapse_triangulate = True
bpy.ops.object.modifier_apply(modifier='d')
print('lp tris', len(lp.data.polygons))
bpy.ops.wm.save_as_mainfile(filepath=OUT)
n = len(lp.data.vertices); P = np.empty(n * 3, np.float32); lp.data.vertices.foreach_get('co', P)
F = np.empty(len(lp.data.polygons) * 3, np.int32); lp.data.polygons.foreach_get('vertices', F)
b = OUT[:-6]; np.save(b + '_lp_v.npy', P.reshape(-1, 3)); np.save(b + '_lp_f.npy', F.reshape(-1, 3))
