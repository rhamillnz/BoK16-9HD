# stage 6: <name>_game with base, normal, ORM (+ emission if tex/g_emit.png exists) → GLB, WebP 90, y-up. blender -b NAME.blend -P h_export.py -- out.glb NAME_game NAME
import bpy, sys
a = sys.argv[sys.argv.index('--')+1:]; out, G, NAME = a[0], a[1], a[2]
T = bpy.path.abspath('//tex/')
o = bpy.data.objects[G]
grp = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree'); grp.interface.new_socket('Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
m = bpy.data.materials.new(NAME); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes['Principled BSDF']
def tex(f, cs):
    i = bpy.data.images.load(T + f); i.colorspace_settings.name = cs; t = nt.nodes.new('ShaderNodeTexImage'); t.image = i; return t
b = tex('g_base.png', 'sRGB'); nt.links.new(b.outputs['Color'], bs.inputs['Base Color'])
n = tex('g_normal.png', 'Non-Color'); nm = nt.nodes.new('ShaderNodeNormalMap'); nt.links.new(n.outputs['Color'], nm.inputs['Color']); nt.links.new(nm.outputs['Normal'], bs.inputs['Normal'])
r = tex('g_orm.png', 'Non-Color'); sp = nt.nodes.new('ShaderNodeSeparateColor'); nt.links.new(r.outputs['Color'], sp.inputs[0])
nt.links.new(sp.outputs['Green'], bs.inputs['Roughness']); nt.links.new(sp.outputs['Blue'], bs.inputs['Metallic'])
import os
if os.path.exists(T + 'g_emit.png'):
    em = tex('g_emit.png', 'sRGB'); nt.links.new(em.outputs['Color'], bs.inputs['Emission Color']); bs.inputs['Emission Strength'].default_value = 1
g = nt.nodes.new('ShaderNodeGroup'); g.node_tree = grp; nt.links.new(sp.outputs['Red'], g.inputs['Occlusion'])
o.data.materials.clear(); o.data.materials.append(m)
for x in bpy.context.selected_objects: x.select_set(False)
o.hide_set(False); o.hide_render = False; o.select_set(True); bpy.context.view_layer.objects.active = o
o.name = NAME
print(bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', use_selection=True, export_tangents=True, export_image_format='WEBP', export_image_quality=90, export_yup=True, export_skins=False, export_animations=False))
