# stage 4: Cycles bake hp → <name>_game: base colour (through emission — a metal's DIFFUSE/COLOR bake is black), normal, roughness,
# metal (through emission), AO. blender -b -P h_bake.py -- work/NAME/NAME RES NAME_game CAGE   (one bake at a time: two on one GPU lose maps)
import bpy, sys, time, os, numpy as np
a = sys.argv[sys.argv.index('--')+1:]; B, res, G = a[0], int(a[1]), a[2]
bpy.ops.wm.open_mainfile(filepath=B + '.blend')
sc = bpy.context.scene; sc.render.engine = 'CYCLES'
if os.environ.get('BAKE_DEVICE', 'GPU') == 'CPU': sc.cycles.device = 'CPU'  # when another job holds the GPU
else:
    pr = bpy.context.preferences.addons['cycles'].preferences; pr.compute_device_type = 'OPTIX'; pr.get_devices()
    for d in pr.devices: d.use = True
    sc.cycles.device = 'GPU'
hp, lp = bpy.data.objects['hp'], bpy.data.objects[G]
for o in sc.objects: o.hide_render = o not in (hp, lp)
T = os.path.dirname(B) + '/tex/'; os.makedirs(T, exist_ok=True)
for x in bpy.context.selected_objects: x.select_set(False)
hp.select_set(True); lp.select_set(True); bpy.context.view_layer.objects.active = lp
b = sc.render.bake; b.use_selected_to_active = True; b.cage_extrusion = float(a[3]); b.max_ray_distance = 2.5 * float(a[3]); b.margin = 16; b.margin_type = 'EXTEND'
m = bpy.data.materials.new('bk'); m.use_nodes = True; lp.data.materials.clear(); lp.data.materials.append(m)
tn = m.node_tree.nodes.new('ShaderNodeTexImage'); m.node_tree.nodes.active = tn
hm = hp.active_material; hn = hm.node_tree; ps = next(n for n in hn.nodes if n.type == 'BSDF_PRINCIPLED'); out = next(n for n in hn.nodes if n.type == 'OUTPUT_MATERIAL')
def bake(name, kind, float_=False, **kw):
    img = bpy.data.images.new(name, res, res, alpha=False, float_buffer=float_)
    img.colorspace_settings.name = 'sRGB' if name.endswith('base') else 'Non-Color'
    tn.image = img; t = time.time(); bpy.ops.object.bake(type=kind, **kw); print('baked', name, round(time.time() - t, 1), flush=True)
    img.filepath_raw = T + name + '.png'; img.file_format = 'PNG'; img.save(); return img
sc.cycles.samples = 1
# Colour and metal: the source briefly emits its own input (a DIFFUSE/COLOR bake gives metal a black albedo).
def viaEmit(name, inp):
    src = ps.inputs[inp].links[0].from_socket if ps.inputs[inp].links else None
    em = hn.nodes.new('ShaderNodeEmission'); old = out.inputs['Surface'].links[0].from_socket
    if src: hn.links.new(src, em.inputs['Color'])
    else:
        v = ps.inputs[inp].default_value
        em.inputs['Color'].default_value = (v,) * 3 + (1,) if isinstance(v, float) else tuple(v)
    hn.links.new(em.outputs[0], out.inputs['Surface'])
    bake(name, 'EMIT')
    hn.links.new(old, out.inputs['Surface']); hn.nodes.remove(em)
viaEmit('m_base', 'Base Color')
bake('m_normal', 'NORMAL', True)
bake('m_rough', 'ROUGHNESS')
viaEmit('m_metal', 'Metallic')
sc.cycles.samples = 64; b.use_selected_to_active = False
for o in sc.objects: o.hide_render = o is not lp
hp.select_set(False)
bake('m_ao', 'AO')
bpy.ops.wm.save_as_mainfile(filepath=B + '.blend')
