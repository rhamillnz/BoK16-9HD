"""Bake and export a MetaHuman outfit built by mh_outfit.py, for Unreal.

blender --background <out>/outfit.blend --python tools/blender/mh_outfit_export.py -- <spec.json> <out dir> [size]

Every garment gets its procedural material baked to textures (<out>/textures/<garment>_{color,rough,metal,normal}.png)
in its UVs (generated where it has none). The tabard's emblem decal is painted into the tabard material instead of
being a separate see-through card. Pieces hung on one bone (tabard, belt, cloak, weapons, shoes) are weighted fully
to it, and everything is exported with the MetaHuman skeleton as <out>/outfit.fbx with one material slot per
garment, plus <out>/outfit.json listing each slot's textures.
"""
import json
import math
import os
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
SPEC_PATH, OUT = os.path.abspath(argv[0]), os.path.abspath(argv[1])
SIZE = int(argv[2]) if len(argv) > 2 else 1024
TEX = os.path.join(OUT, "textures")
os.makedirs(TEX, exist_ok=True)
spec = json.load(open(SPEC_PATH, encoding="utf-8"))
rig = bpy.data.objects["mh_rig"]
SKIP = {"mh_body", "mh_face", "Plane", "emblem"}


def emblem_into_tabard():
    """Lay the emblem image onto the tabard material in object space (the panels are built in world space)."""
    em = bpy.data.objects.get("emblem")
    e = spec.get("tabard", {}).get("emblem")
    if not em or not e:
        return
    image = em.data.materials[0].node_tree.nodes["Image Texture"].image
    height = max((bpy.data.objects["mh_face"].matrix_world @ v.co).z for v in bpy.data.objects["mh_face"].data.vertices)
    size, zc = e.get("size", 0.2), e["z"] * height
    bpy.data.objects.remove(em, do_unlink=True)
    mat = bpy.data.objects["tabard_front"].data.materials[0]
    nt = mat.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])

    def lin(src, scale, offset):
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = "MULTIPLY_ADD"
        nt.links.new(src, m.inputs[0])
        m.inputs[1].default_value, m.inputs[2].default_value = scale, offset
        return m.outputs[0]

    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(lin(sep.outputs["X"], 1 / size, 0.5), comb.inputs["X"])
    nt.links.new(lin(sep.outputs["Z"], 1 / size, 0.5 - zc / size), comb.inputs["Y"])
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "CLIP"
    nt.links.new(comb.outputs[0], tex.inputs["Vector"])
    silver = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(tex.outputs["Color"], silver.inputs["Base Color"])
    silver.inputs["Metallic"].default_value = e.get("metallic", 0.85)
    silver.inputs["Roughness"].default_value = 0.35
    out = nt.nodes["Material Output"]
    prev = out.inputs["Surface"].links[0].from_socket
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(prev, mix.inputs[1])
    nt.links.new(silver.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    print("  emblem painted into the tabard")


def garments():
    return [o for o in bpy.data.objects if o.type == "MESH" and o.name not in SKIP and not o.hide_render]


def make_mesh_final(ob):
    """Apply every modifier but the armature, and weight one-bone pieces to their bone."""
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    for m in list(ob.modifiers):
        if m.type == "SUBSURF":
            m.levels = 1
        if m.type != "ARMATURE":
            bpy.ops.object.modifier_apply(modifier=m.name)
    if ob.parent_type == "BONE":
        bone = ob.parent_bone
        mw = ob.matrix_world.copy()
        ob.parent_type = "OBJECT"
        ob.parent = None
        ob.matrix_world = mw
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        for g in list(ob.vertex_groups):
            ob.vertex_groups.remove(g)
        g = ob.vertex_groups.new(name=bone)
        g.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
        ob.parent = rig
        ob.matrix_parent_inverse = rig.matrix_world.inverted()
        ob.modifiers.new("Armature", "ARMATURE").object = rig
    if not ob.data.uv_layers:
        try:
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.mesh.select_all(action="SELECT")
            bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.01)
        except RuntimeError as e:
            # e.g. pieces converted from curves: fall back to a cylindrical projection round the body axis
            print(f"  {ob.name}: smart UV project failed ({str(e)[:60]}), using a cylindrical projection")
            if ob.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            me = ob.data
            uv = me.uv_layers.new(name="UVMap")
            zs = [v.co.z for v in me.vertices] or [0.0]
            z0, z1 = min(zs), max(zs) + 1e-6
            for loop in me.loops:
                c = me.vertices[loop.vertex_index].co
                uv.data[loop.index].uv = ((math.atan2(c.x, c.y) / math.tau) % 1.0, (c.z - z0) / (z1 - z0))
            return
        bpy.ops.object.mode_set(mode="OBJECT")
    # bake into the first UV map only
    while len(ob.data.uv_layers) > 1:
        ob.data.uv_layers.remove(ob.data.uv_layers[-1])
    # MetaHuman body UVs sit in the second UDIM tile (u 1-2): bring them into 0-1, where the bake writes
    uv = ob.data.uv_layers[0].data
    if len(uv) and not ob.get("skin"):  # skin pieces keep the face's UVs for the face's own material
        du = math.floor(sum(d.uv.x for d in uv) / len(uv))
        dv = math.floor(sum(d.uv.y for d in uv) / len(uv))
        if du or dv:
            for d in uv:
                d.uv.x -= du
                d.uv.y -= dv


def split_by_material(obs):
    """One object per material: only the first material of an object is baked, so a sword joined from leather,
    steel and brass parts would come out all leather."""
    out = []
    for ob in obs:
        if len([m for m in ob.data.materials if m]) < 2:
            out.append(ob)
            continue
        base = ob.name
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.separate(type="MATERIAL")
        bpy.ops.object.mode_set(mode="OBJECT")
        pieces = [o for o in bpy.context.selected_objects]
        for o in pieces:
            used = {p.material_index for p in o.data.polygons}
            mat = o.data.materials[min(used)] if used else None
            o.data.materials.clear()
            for p in o.data.polygons:
                p.material_index = 0
            if mat:
                o.data.materials.append(mat)
                o.name = base if o is ob else f"{base}_{mat.name.split('.')[0]}"
        print(f"  {base} split into {[o.name for o in pieces]}")
        out += pieces
    return out


SIZES = {"tabard_front": 4096, "tabard_back": 2048, "cloak": 2048, "doublet": 2048, "jerkin": 2048}
CHANNELS = {"color": ("Base Color", "sRGB"), "rough": ("Roughness", "Non-Color"), "metal": ("Metallic", "Non-Color")}


def bake(ob):
    """Bake base colour, roughness and metallic (by routing each through emission) and the tangent normal."""
    mats = [m for m in ob.data.materials if m]
    if not mats:
        return None
    mat = mats[0]  # main() gave each garment its own copy
    nt = mat.node_tree
    out = nt.nodes["Material Output"]
    surface = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].links else None
    result = {}
    for key, (inp, space) in list(CHANNELS.items()) + [("normal", (None, "Non-Color"))]:
        size = SIZES.get(ob.name, SIZES.get(ob.name.split("_")[0], SIZE))
        img = bpy.data.images.new(f"{ob.name}_{key}", size, size, alpha=False)
        img.colorspace_settings.name = space
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        nt.nodes.active = node
        added = []
        if inp:
            # mirror the shader tree with emissions carrying this input
            for bsdf in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
                em = nt.nodes.new("ShaderNodeEmission")
                added.append(em)
                src = bsdf.inputs[inp]
                if src.links:
                    nt.links.new(src.links[0].from_socket, em.inputs["Color"])
                else:
                    v = src.default_value
                    em.inputs["Color"].default_value = tuple(v) if hasattr(v, "__len__") else (v, v, v, 1.0)
                for l in list(bsdf.outputs[0].links):
                    nt.links.new(em.outputs[0], l.to_socket)
            if not surface or surface.node.type == "BSDF_PRINCIPLED":
                nt.links.new(added[0].outputs[0], out.inputs["Surface"])
            bpy.ops.object.bake(type="EMIT", margin=8)
        else:
            if surface:
                nt.links.new(surface, out.inputs["Surface"])
            bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", margin=8)
        # restore the shader links
        for em in added:
            nt.nodes.remove(em)
        for bsdf in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
            pass
        path = os.path.join(TEX, f"{ob.name}_{key}.png")
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
        nt.nodes.remove(node)
        result[key] = path
        # re-link the original surface (removing the emissions broke the BSDF links they had replaced)
        _relink(mat, surface)
    return mat.name, result


ORIGINAL_LINKS = {}


def _remember(mat):
    ORIGINAL_LINKS[mat.name] = [(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                                for l in mat.node_tree.links]


def _relink(mat, surface):
    nt = mat.node_tree
    for fn, fs, tn, ts in ORIGINAL_LINKS.get(mat.name, []):
        a, b = nt.nodes.get(fn), nt.nodes.get(tn)
        if a and b:
            src = next(s for s in a.outputs if s.identifier == fs)
            dst = next(s for s in b.inputs if s.identifier == ts)
            if not dst.links or dst.links[0].from_socket != src:
                nt.links.new(src, dst)


def main():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 1
    sc.cycles.device = "GPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
    except Exception as e:
        print("GPU setup failed:", e)
    emblem_into_tabard()
    obs = garments()
    print("garments:", [o.name for o in obs])
    slots, skin = {}, []
    for ob in obs:
        make_mesh_final(ob)
    obs = split_by_material(obs)
    for ob in obs:
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        if ob.data.materials and ob.data.materials[0]:
            m = ob.data.materials[0].copy()
            m.name = f"M_{ob.name}"
            ob.data.materials.clear()
            ob.data.materials.append(m)
            _remember(m)
        if ob.get("skin"):
            skin.append(ob.data.materials[0].name)
            print(f"  {ob.name}: wears the face's skin material in Unreal")
            continue
        r = bake(ob)
        if r:
            slots[r[0]] = r[1]
            print(f"  baked {ob.name}")
    # export: the rig and the garments only
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    for ob in obs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "outfit.fbx"), use_selection=True,
                             object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, use_armature_deform_only=False,
                             bake_anim=False, mesh_smooth_type="FACE", use_tspace=True,
                             apply_scale_options="FBX_SCALE_NONE", global_scale=1.0)
    json.dump({"slots": slots, "skin": skin}, open(os.path.join(OUT, "outfit.json"), "w"), indent=2)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "outfit_baked.blend"))
    print("DONE", len(slots), "materials")


main()
