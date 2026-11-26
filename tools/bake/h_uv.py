# stage 2: xatlas unwrap of the game mesh → npy (vertices by chart, indices, uv). python h_uv.py work/NAME/NAME
import sys, numpy as np, xatlas
b = sys.argv[1]
V = np.load(b + '_lp_v.npy'); F = np.load(b + '_lp_f.npy')
atlas = xatlas.Atlas(); atlas.add_mesh(V, F)
co = xatlas.ChartOptions(); co.max_iterations = 2
po = xatlas.PackOptions(); po.resolution = 4096; po.padding = 8; po.bilinear = True; po.rotate_charts = True
atlas.generate(co, po)
vmap, idx, uv = atlas[0]
print('charts', atlas.chart_count, 'verts', len(vmap), 'tris', len(idx), 'util', atlas.utilization)
np.save(b + '_vmap.npy', vmap); np.save(b + '_idx.npy', idx); np.save(b + '_uv.npy', uv)
