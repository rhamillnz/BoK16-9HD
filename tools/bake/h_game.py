# stage 3: <name>_game — the decimated mesh with the xatlas UV (seams only in UV, vertices welded). blender -b -P h_game.py -- work/NAME/NAME NAME_game
import bpy, bmesh, numpy as np, sys
a = sys.argv[sys.argv.index('--')+1:]; B, G = a[0], a[1]
bpy.ops.wm.open_mainfile(filepath=B + '.blend')
V = np.load(B + '_lp_v.npy'); vmap = np.load(B + '_vmap.npy'); idx = np.load(B + '_idx.npy'); uv = np.load(B + '_uv.npy')
if G in bpy.data.objects: bpy.data.objects.remove(bpy.data.objects[G])
me = bpy.data.meshes.new(G); me.from_pydata(V[vmap].tolist(), [], idx.tolist())
ul = me.uv_layers.new(name='UVMap'); ul.data.foreach_set('uv', uv[idx.reshape(-1)].reshape(-1).astype(np.float32))
for p in me.polygons: p.use_smooth = True
me.update()
o = bpy.data.objects.new(G, me); bpy.context.scene.collection.objects.link(o)
bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6); bm.to_mesh(me); bm.free()
bpy.data.objects['lp'].hide_render = True
print(G, 'verts', len(me.vertices), 'tris', len(me.polygons))
bpy.ops.wm.save_as_mainfile(filepath=B + '.blend')
