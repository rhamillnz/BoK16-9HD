#!/usr/bin/env python3
# what is inside a GLB, stdlib only: file size, triangles and vertices per mesh, bounds of POSITION (metres; node transforms are not
# applied — the run.sh output has none), materials and their maps, images (type, KB), skins and clips (name, seconds).
# Use it on Tripo downloads (identify a file, see the source size) and on every pipeline result before it goes into the game.
# python3 glb_info.py file.glb [more.glb …]
import json, struct, sys, os

def info(path):
    b = open(path, 'rb').read()
    magic, ver, total = struct.unpack_from('<4sII', b, 0)
    if magic != b'glTF': print(path, '— not a GLB'); return
    n, kind = struct.unpack_from('<I4s', b, 12); J = json.loads(b[20:20 + n])
    acc, bv = J.get('accessors', []), J.get('bufferViews', [])
    print(f'{os.path.basename(path)}  {os.path.getsize(path) / 1e6:.1f} MB')
    lo, hi, T, V = [1e9] * 3, [-1e9] * 3, 0, 0
    for m in J.get('meshes', []):
        t = v = 0
        for p in m['primitives']:
            pa = acc[p['attributes']['POSITION']]; v += pa['count']
            t += (acc[p['indices']]['count'] if 'indices' in p else pa['count']) // 3
            if 'min' in pa: lo = [min(a, c) for a, c in zip(lo, pa['min'])]; hi = [max(a, c) for a, c in zip(hi, pa['max'])]
            extra = sorted(k for k in p['attributes'] if k not in ('POSITION', 'NORMAL', 'TEXCOORD_0', 'TANGENT'))
        T += t; V += v
        print(f'  mesh {m.get("name", "?")!r}: {t} tris, {v} verts' + (f', also {", ".join(extra)}' if extra else ''))
    if V: print(f'  total {T} tris, {V} verts; size x {hi[0] - lo[0]:.3f}  y {hi[1] - lo[1]:.3f}  z {hi[2] - lo[2]:.3f} m'
               f' (y up); bottom y {lo[1]:.3f}, centre x {(lo[0] + hi[0]) / 2:.3f} z {(lo[2] + hi[2]) / 2:.3f}')
    tex = J.get('textures', [])
    def tx(r):
        t = tex[r['index']] if r and r['index'] < len(tex) else {}
        return t.get('source', next((e.get('source') for e in t.get('extensions', {}).values()), None))
    for mt in J.get('materials', []):
        pb = mt.get('pbrMetallicRoughness', {}); maps = []
        for k, r in (('base', pb.get('baseColorTexture')), ('orm', pb.get('metallicRoughnessTexture')), ('normal', mt.get('normalTexture')),
                     ('occlusion', mt.get('occlusionTexture')), ('emission', mt.get('emissiveTexture'))):
            if r: maps.append(f'{k}#{tx(r)}')
        print(f'  material {mt.get("name", "?")!r}: ' + (', '.join(maps) or 'NO MAPS'))
    for i, im in enumerate(J.get('images', [])):
        kb = bv[im['bufferView']]['byteLength'] / 1024 if 'bufferView' in im else 0
        print(f'  image #{i} {im.get("mimeType", im.get("uri", "?"))} {kb:.0f} KB')
    for s in J.get('skins', []): print(f'  skin: {len(s["joints"])} joints')
    for a in J.get('animations', []):
        d = max((acc[s['input']].get('max', [0])[0] for s in a['samplers']), default=0)
        print(f'  clip {a.get("name", "?")!r}: {d:.2f} s')

for p in sys.argv[1:]: info(p)
