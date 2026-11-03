"""Freeze a rigged party model in one frame of a clip, as a plain mesh render_sheet3d.py can light and shoot.

blender --background --python pose_to_blend.py -- <model.glb> <out.blend> [clip] [fraction]
blender --background --python pose_to_blend.py -- <model.glb> <out.blend> apose <left deg> [right deg]

"apose" stands the model in its rest pose with the upper arms lowered by the given angles (rig_sheet.py prints the
angles it measured on the sheet), which is the sheet's own stance.

The posed body and hand weapon are baked into one object named ref_body; the base-colour texture is also linked
to emission (render_sheet3d.py sets its strength), as glb_to_blend.py does.
"""
import math
import os
import sys

import bpy
from mathutils import Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]
clip = argv[2] if len(argv) > 2 else "idle"
frac = float(argv[3]) if len(argv) > 3 and clip != "apose" else 0.0
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
for t in (rig.animation_data.nla_tracks if rig.animation_data else []):
    t.mute = True
for pb in rig.pose.bones:  # the importer leaves the bones in a clip's pose
    pb.matrix_basis = Matrix.Identity(4)
if clip == "apose":
    if rig.animation_data:
        rig.animation_data.action = None
    angles = {"l": float(argv[3]), "r": float(argv[4] if len(argv) > 4 else argv[3])}
    for side, deg in angles.items():
        sx = 1 if side == "l" else -1
        R = Matrix.Rotation(sx * math.radians(deg), 4, "Y")  # lowers the arms, as rig_sheet.py now does
        pb = rig.pose.bones[f"upperarm_{side}"]
        rest = pb.bone.matrix_local
        pb.matrix_basis = rest.inverted() @ Matrix.Translation(rest.to_translation()) @ R             @ Matrix.Translation(-rest.to_translation()) @ rest
    bpy.context.view_layer.update()
else:
    act = bpy.data.actions[clip]
    rig.animation_data.action = act
    if hasattr(rig.animation_data, "action_slot") and act.slots:
        rig.animation_data.action_slot = act.slots[0]
    f0, f1 = act.frame_range
    bpy.context.scene.frame_set(int(round(f0 + frac * (f1 - f0))))
dg = bpy.context.evaluated_depsgraph_get()
baked = []
for o in [o for o in bpy.context.scene.objects if o.type == "MESH" and o.data.polygons and o.parent is rig
          and not (clip == "apose" and o.name == "weapon")]:  # the hand weapon only makes sense in a clip
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg)
    me.transform(o.matrix_world)
    b = bpy.data.objects.new(o.name + "_baked", me)
    bpy.context.scene.collection.objects.link(b)
    baked.append(b)
for o in [o for o in bpy.context.scene.objects if o not in baked]:
    bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.object.select_all(action="DESELECT")
for b in baked:
    b.select_set(True)
body = max(baked, key=lambda b: len(b.data.vertices))
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
body.name = "ref_body"
for m in body.data.materials:
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    src_link = next((l for l in nt.links if l.to_socket == bsdf.inputs["Base Color"]), None)
    if src_link:
        nt.links.new(src_link.from_socket, bsdf.inputs["Emission Color"])
    elif bsdf.inputs["Base Color"].default_value:
        bsdf.inputs["Emission Color"].default_value = bsdf.inputs["Base Color"].default_value
    if "Principled BSDF" not in nt.nodes:
        bsdf.name = "Principled BSDF"
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
print("DONE", out)
