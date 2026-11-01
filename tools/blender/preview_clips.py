"""Contact sheet of a rigged party model playing its clips (quick Workbench renders, textured).

blender --background --python preview_clips.py -- <model.glb> <out.png> [clip:fraction ...]

Default frames: idle 0, walk 0.25 and 0.75, attack 0.4, block 0.5, cast 0.5, hit 0.3, death 1.0, each from the
front three-quarter, side by side.
"""
import os
import sys
import tempfile

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]
shots = [a.split(":") for a in argv[2:]] or [("idle", "0"), ("walk", "0.25"), ("walk", "0.75"), ("attack", "0.4"),
                                             ("block", "0.5"), ("cast", "0.5"), ("hit", "0.3"), ("death", "1.0")]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.abspath(src))
rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
for t in rig.animation_data.nla_tracks:
    t.mute = True
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "TEXTURE"
sc.display.shading.show_shadows = True
sc.render.resolution_x, sc.render.resolution_y = 400, 600
sc.world = bpy.data.worlds.new("w")
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.lens = 50
cam.location = (1.9, -3.4, 1.2)
cam.rotation_euler = (Vector((0, 0, 0.9)) - cam.location).to_track_quat("-Z", "Y").to_euler()
tmp = tempfile.mkdtemp()
files = []
for i, (clip, frac) in enumerate(shots):
    act = bpy.data.actions[clip]
    rig.animation_data.action = act
    if hasattr(rig.animation_data, "action_slot") and act.slots:
        rig.animation_data.action_slot = act.slots[0]
    f0, f1 = act.frame_range
    sc.frame_set(int(round(f0 + float(frac) * (f1 - f0))))
    sc.render.filepath = os.path.join(tmp, f"{i}.png")
    bpy.ops.render.render(write_still=True)
    files.append(sc.render.filepath)
imgs = [bpy.data.images.load(f) for f in files]
w, h = imgs[0].size
sheet = bpy.data.images.new("sheet", w * len(imgs), h)
import numpy as np  # noqa: E402
px = np.zeros((h, w * len(imgs), 4), np.float32)
for i, im in enumerate(imgs):
    a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a)
    px[:, i * w:(i + 1) * w] = a.reshape(h, w, 4)
sheet.pixels.foreach_set(px.ravel())
sheet.filepath_raw = os.path.abspath(out); sheet.file_format = "PNG"; sheet.save()
print("DONE", out)
