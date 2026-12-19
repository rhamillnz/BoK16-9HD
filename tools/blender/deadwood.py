"""Fallen logs and stumps for green zones (the new look), made from scratch in headless Blender.

    blender --background --python tools/blender/deadwood.py -- <wood_texture.png> <out_dir>

Each piece is a cylinder pushed about by noise (bark ridges, a slight bend, ragged broken ends), with moss painted
onto its upper side through vertex colours, decimated to LOD0 and LOD1, smart-UV'd and given the wood texture.
Writes log1.glb (long and thin), log2.glb (short and thick) and stump1.glb (with root flares). Units are metres =
render units; every piece rests on the origin.
"""

import math
import random
import sys

import bpy
import mathutils
from mathutils import noise

args = sys.argv[sys.argv.index("--") + 1 :]
TEXTURE, OUT = args[0], args[1]

MOSS = (0.42, 0.5, 0.2, 1.0)
WOOD = (1.0, 1.0, 1.0, 1.0)
# Stumps: dark weathered bark on the sides, a paler ochre saw cut on top.
BARK = (0.34, 0.31, 0.27, 1.0)
CUT = (0.68, 0.58, 0.44, 1.0)


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def material():
    mat = bpy.data.materials.new("deadwood")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(TEXTURE)
    col = nodes.new("ShaderNodeVertexColor")
    mul = nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    links = mat.node_tree.links
    links.new(tex.outputs["Color"], mul.inputs[6])
    links.new(col.outputs["Color"], mul.inputs[7])
    links.new(mul.outputs[2], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.95
    return mat


def moss(obj, seed, up=0.25):
    """Paint moss where the surface faces up, broken up by noise."""
    mesh = obj.data
    layer = mesh.color_attributes.new("Color", "BYTE_COLOR", "CORNER")
    off = mathutils.Vector((seed * 3.1, seed * 5.3, seed * 1.7))
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.vertices[mesh.loops[li].vertex_index]
            n = poly.normal.z + noise.noise(v.co * 2.2 + off) * 0.45
            t = max(0.0, min(1.0, (n - up) / 0.35))
            layer.data[li].color = tuple(WOOD[i] + (MOSS[i] - WOOD[i]) * t for i in range(4))


def stump_colours(obj, seed, height):
    """Bark sides with moss creeping up from the ground, and a bare saw cut on top."""
    mesh = obj.data
    layer = mesh.color_attributes.new("Color", "BYTE_COLOR", "CORNER")
    off = mathutils.Vector((seed * 3.1, seed * 5.3, seed * 1.7))
    low = min(v.co.z for v in mesh.vertices)
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            v = mesh.vertices[mesh.loops[li].vertex_index]
            if poly.normal.z > 0.8:
                c = CUT
            else:
                h = (v.co.z - low) / height
                t = max(0.0, min(1.0, (0.45 - h + noise.noise(v.co * 3 + off) * 0.25) / 0.3))
                c = tuple(BARK[i] + (MOSS[i] - BARK[i]) * t for i in range(4))
            layer.data[li].color = c


def finish(obj, name, ratio):
    mod = obj.modifiers.new("dec", "DECIMATE")
    mod.ratio = ratio
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_smooth()
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.name = name
    return obj


def log(name, radius, length, bend, seed, ratio):
    random.seed(seed)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=radius, depth=length, end_fill_type="TRIFAN")
    obj = bpy.context.active_object
    # Lie along x, subdivide along its length for the bend and ridges.
    obj.rotation_euler = (0, math.pi / 2, 0)
    bpy.ops.object.transform_apply(rotation=True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
    for e in obj.data.edges:
        a, b = (obj.data.vertices[i].co for i in e.vertices)
        e.select = abs(a.x - b.x) > length * 0.5
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.subdivide(number_cuts=14)
    bpy.ops.object.mode_set(mode="OBJECT")
    off = mathutils.Vector((seed * 11.3, seed * 2.9, seed * 6.1))
    half = length / 2
    for v in obj.data.vertices:
        u = v.co.x / half  # -1..1 along the log
        ang = math.atan2(v.co.z, v.co.y)
        # Bark ridges run along the log; the radius tapers a little towards one end.
        ridge = noise.noise(mathutils.Vector((v.co.x * 0.6, math.cos(ang) * 3, math.sin(ang) * 3)) + off) * 0.12
        lump = noise.noise(v.co * 1.4 + off) * 0.1
        taper = 1 - 0.18 * (u + 1) / 2
        r = mathutils.Vector((0, v.co.y, v.co.z))
        if r.length > 1e-6:
            r = r.normalized() * radius * taper * (1 + ridge + lump)
        # Ragged, broken ends.
        end = abs(u) > 0.98
        x = v.co.x + (noise.noise(v.co * 6 + off) * radius * 0.6 if end else 0)
        v.co = mathutils.Vector((x, r.y, r.z + bend * (1 - u * u)))
    # Settle it into the ground a little: lowest point slightly below the origin.
    low = min(v.co.z for v in obj.data.vertices)
    for v in obj.data.vertices:
        v.co.z -= low + radius * 0.25
    moss(obj, seed)
    return finish(obj, name, ratio)


def stump(name, radius, height, seed, ratio):
    random.seed(seed)
    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=radius, depth=height, end_fill_type="TRIFAN")
    obj = bpy.context.active_object
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="DESELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
    for e in obj.data.edges:
        a, b = (obj.data.vertices[i].co for i in e.vertices)
        e.select = abs(a.z - b.z) > height * 0.5
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.subdivide(number_cuts=6)
    bpy.ops.object.mode_set(mode="OBJECT")
    off = mathutils.Vector((seed * 4.7, seed * 8.3, seed * 2.2))
    for v in obj.data.vertices:
        h = (v.co.z + height / 2) / height  # 0 at the ground, 1 at the cut
        ang = math.atan2(v.co.y, v.co.x)
        # Root flares: five buttresses widening towards the ground.
        flare = (1 - h) ** 3 * (0.35 + 0.45 * max(0.0, math.cos(ang * 5 + seed)))
        ridge = noise.noise(mathutils.Vector((math.cos(ang) * 3, math.sin(ang) * 3, v.co.z * 0.8)) + off) * 0.1
        r = mathutils.Vector((v.co.x, v.co.y, 0))
        if r.length > 1e-6:
            r = r.normalized() * radius * (1 + flare + ridge)
        # A rough, slanted saw cut on top.
        top = height / 2 + (v.co.x * 0.15 + noise.noise(v.co * 5 + off) * 0.04 if h > 0.99 else 0)
        z = top if h > 0.99 else v.co.z
        v.co = mathutils.Vector((r.x, r.y, z))
    low = min(v.co.z for v in obj.data.vertices)
    for v in obj.data.vertices:
        v.co.z -= low + 0.04
    stump_colours(obj, seed, height)
    return finish(obj, name, ratio)


PIECES = [
    ("log1", lambda n, r: log(n, 0.2, 3.6, 0.06, 1, r)),
    ("log2", lambda n, r: log(n, 0.32, 2.2, 0.03, 2, r)),
    ("stump1", lambda n, r: stump(n, 0.3, 0.5, 3, r)),
]

for name, make in PIECES:
    clear()
    mat = material()
    for lod, ratio in (("LOD0", 0.35), ("LOD1", 0.08)):
        root = bpy.data.objects.new(lod, None)
        bpy.context.scene.collection.objects.link(root)
        obj = make(f"{name}_{lod}", ratio)
        obj.data.materials.append(mat)
        obj.parent = root
    bpy.ops.export_scene.gltf(
        filepath=f"{OUT}/{name}.glb",
        export_format="GLB",
        export_yup=True,
        export_image_format="JPEG",
    )
    print("wrote", name)
