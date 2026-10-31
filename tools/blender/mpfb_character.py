"""Build a book character with MPFB2 (MakeHuman in Blender) from a JSON spec and render a turnaround.

blender --background --python tools/blender/mpfb_character.py -- art/characters/locklear/locklear.json <out dir>

Needs the user's Blender profile (not --factory-startup) so the MPFB extension and its system asset pack load.
Writes <out dir>/<name>_{front,three_quarter,side,head}.png and <name>.blend.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

from bl_ext.blender_org.mpfb.services.humanservice import HumanService
from bl_ext.blender_org.mpfb.services.objectservice import ObjectService

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mpfb_outfit as outfit  # noqa: E402
import face_fit  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
SPEC_PATH, OUT = os.path.abspath(argv[0]), os.path.abspath(argv[1])
os.makedirs(OUT, exist_ok=True)
spec = json.load(open(SPEC_PATH, encoding="utf-8"))
NAME = spec["name"]
ASSETS = os.path.join(bpy.utils.user_resource("EXTENSIONS"), ".user", "blender_org", "mpfb", "data")


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)


def build_human():
    info = HumanService._create_default_human_info_dict()
    info["name"] = NAME
    info["phenotype"].update({k: v for k, v in spec["phenotype"].items() if k != "race"})
    info["phenotype"]["race"] = spec["phenotype"]["race"]
    info["targets"] = [{"target": k, "value": v} for k, v in spec.get("targets", {}).items()]
    for part in ("eyes", "eyebrows", "eyelashes", "hair", "teeth", "tongue"):
        info[part] = spec.get(part, "")
    info["clothes"] = [c["asset"] for c in spec.get("clothes", [])]
    info["skin_mhmat"] = spec["skin"]
    info["skin_material_type"] = "ENHANCED_SSS"
    info["rig"] = spec.get("rig", "default")
    settings = HumanService.get_default_deserialization_settings()
    settings["subdiv_levels"] = 1
    return HumanService.deserialize_from_dict(info, settings)


def relatives(basemesh):
    rig = basemesh.parent
    root = rig if rig else basemesh
    return [root] + list(root.children_recursive)


def tint(obj, rgb, *, keep_luma=False, gain=1.0):
    """Multiply every image texture feeding the object's materials by a colour (keep_luma: recolour by brightness)."""
    trees = []
    for slot in obj.material_slots:
        if slot.material and slot.material.use_nodes:
            trees.append(slot.material.node_tree)
    # The enhanced skin material keeps its textures inside a node group.
    trees += [n.node_tree for t in list(trees) for n in t.nodes if n.type == "GROUP" and n.node_tree]
    for nt in trees:
        for tex in [n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image and "diffuse" in (n.name + n.image.name).lower()]:
            links = [l for l in nt.links if l.from_node == tex and l.from_socket.name == "Color"]
            if not links:
                continue
            src = tex.outputs["Color"]
            if keep_luma:
                hs = nt.nodes.new("ShaderNodeHueSaturation")
                hs.inputs["Saturation"].default_value = 0.0
                hs.inputs["Value"].default_value = gain
                nt.links.new(src, hs.inputs["Color"])
                src = hs.outputs["Color"]
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            nt.links.new(src, mix.inputs[6])
            mix.inputs[7].default_value = (*rgb, 1.0)
            for l in links:
                to = l.to_socket
                nt.links.remove(l)
                nt.links.new(mix.outputs[2], to)


def set_eye_colour(eyes, colour):
    path = os.path.join(ASSETS, "eyes", "materials", f"{colour}_eye.png")
    for slot in eyes.material_slots:
        if slot.material and slot.material.use_nodes:
            for n in slot.material.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image and "_eye" in n.image.name.lower():
                    n.image = bpy.data.images.load(path, check_existing=True)


def dress(objs):
    by_type = {}
    for o in objs:
        t = ObjectService.get_object_type(o)
        by_type.setdefault(t, []).append(o)
    for o in by_type.get("Basemesh", []) + by_type.get("Proxymeshes", []):
        if "tan" in spec:
            tint(o, spec["tan"])
    for key in ("Hair", "Eyebrows"):
        for o in by_type.get(key, []):
            if "hair_color" in spec:
                tint(o, spec["hair_color"], keep_luma=True, gain=spec.get("hair_gain", 2.2))
    for c in spec.get("clothes", []):
        stem = c["asset"].split("/")[-1].replace(".mhclo", "")
        for o in by_type.get("Clothes", []):
            if stem not in o.name:
                continue
            if c.get("hide"):  # only a last for a garment shaped over it
                o.hide_render = True
            if "material" in c:  # replace the asset's textured material with a plain one of ours
                m = c["material"]
                o.data.materials.clear()
                o.data.materials.append(outfit.material(stem, m["kind"], m["color"], **m.get("overrides", {})))
            elif "tint" in c:
                tint(o, c["tint"], keep_luma=c.get("keep_luma", False), gain=c.get("gain", 1.0))
    for o in by_type.get("Eyes", []):
        if "eye_material" in spec:
            set_eye_colour(o, spec["eye_material"])
    return by_type


def wear(by_type, height):
    body = by_type["Basemesh"][0]
    rig = body.parent
    rest = outfit.rest_body_mesh(body)
    skin = outfit.skin_mask(rest, body)
    covered = set()
    worn = [outfit.garment(rest, body, rig, part, height, skin, covered) for part in spec.get("outfit", [])]
    outfit.hide_covered_skin(body, covered)
    if "moustache" in spec:
        outfit.moustache(rest, body, rig, spec["moustache"], skin)
    if "beard" in spec:
        outfit.beard(rest, body, rig, spec["beard"], skin)
    if "scar" in spec:
        outfit.scar(body, rig, spec["scar"])
    outfit.pose(rig, spec.get("pose", {}))
    panels = []
    if "tabard" in spec:
        pts = outfit.posed_vertices(body, height)
        panels = outfit.tabard_panels(pts, rig, spec["tabard"], height)
        if spec["tabard"].get("emblem"):
            target = panels[0]
            img = os.path.join(os.path.dirname(SPEC_PATH), spec["tabard"]["emblem"]["image"])
            outfit.emblem_decal(target, rig, spec["tabard"]["emblem"], height, img)
    if "belt" in spec:
        pts = outfit.posed_vertices(body, height)
        for g in worn:
            if g.name in spec["belt"].get("over", []):
                pts += outfit.posed_vertices(g, height)
        for g in panels:
            pts += outfit.posed_vertices(g, height)
        outfit.belt(pts, rig, spec["belt"], height)
    if "cloak" in spec:
        pts = outfit.posed_vertices(body, height)
        for g in worn:
            if g.name in spec["cloak"].get("fit_over", []):
                pts += outfit.posed_vertices(g, height)
        for g in panels:  # the cloak hangs over the tabard too
            pts += outfit.posed_vertices(g, height)
        outfit.cloak(pts, rig, spec["cloak"], height)
    for w in spec.get("weapons", []):
        outfit.sword_at_hip(rig, w, height, 1 if w.get("side", "left") == "left" else -1)
    if spec.get("back"):
        pts = outfit.posed_vertices(body, height)
        for g in worn:
            pts += [(p, False) for p, _ in outfit.posed_vertices(g, height)]
        outfit.back_gear(pts, rig, spec["back"], height)


def setup_render(height):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
        sc.cycles.device = "GPU"
    except Exception as e:
        print("GPU setup failed, using CPU:", e)
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -0.4
    world = bpy.data.worlds.new("studio") if not sc.world else sc.world
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.22, 0.21, 0.2, 1)
    bg.inputs["Strength"].default_value = 0.35

    # Backdrop: a curved floor-to-wall sweep.
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 4, 0))
    floor = bpy.context.object
    mat = bpy.data.materials.new("backdrop")
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.16, 0.15, 0.14, 1)
    mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.9
    floor.data.materials.append(mat)

    def area(name, loc, energy, size, colour=(1, 1, 1)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        l = bpy.context.object
        l.name = name
        l.data.energy = energy
        l.data.size = size
        l.data.color = colour
        direction = Vector((0, 0, height * 0.6)) - l.location
        l.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    area("key", (-2.2, -3.0, height * 1.3), 380, 2.0, (1.0, 0.95, 0.88))
    area("fill", (2.8, -2.2, height * 0.8), 120, 3.0, (0.85, 0.9, 1.0))
    area("rim", (1.2, 3.0, height * 1.5), 450, 1.5)


def shoot(name, target, distance, yaw_deg, height, lens, res):
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = res
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam = bpy.data.objects.new(name, cam_data)
    sc.collection.objects.link(cam)
    yaw = math.radians(yaw_deg)
    cam.location = Vector((math.sin(yaw) * distance, -math.cos(yaw) * distance, height))
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sc.render.filepath = os.path.join(OUT, f"{NAME}_{name}.png")
    bpy.ops.render.render(write_still=True)


clear_scene()
basemesh = build_human()
objs = relatives(basemesh)
by_type = dress(objs)
dims = basemesh.dimensions
height = max(dims.z, 1.0)
if spec.get("face_fit"):
    face_fit.fit(basemesh, basemesh.parent, spec["face_fit"], os.path.dirname(SPEC_PATH), by_type, OUT)
wear(by_type, height)
print(f"BUILT {NAME}: height {height:.3f} m, objects {[o.name for o in objs]}")
setup_render(height)
mid = (0, 0, height * 0.52)
head = (0, 0, height * 0.93)
shoot("front", mid, 3.1, 0, height * 0.55, 50, (900, 1350))
shoot("three_quarter", mid, 3.1, -35, height * 0.55, 50, (900, 1350))
shoot("side", mid, 3.1, -90, height * 0.55, 50, (900, 1350))
shoot("head", head, 0.95, -20, height * 0.94, 85, (1000, 1000))
shoot("back", mid, 3.1, 160, height * 0.55, 50, (900, 1350))
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, f"{NAME}.blend"))
print("DONE")
