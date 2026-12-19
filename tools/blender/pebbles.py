"""Loose stones for barren ground (the new look), made from scratch in headless Blender.

    blender --background --python tools/blender/pebbles.py -- <stone_texture.png> <out_dir>

Each stone is a squashed icosphere pushed about by noise, with a flattened underside so it sits on the ground,
decimated to a few hundred triangles (LOD0) and far fewer (LOD1), smart-UV'd and given the stone texture.
Writes pebble1..4.glb (fist to football size) and stone_rock1..2.glb (knee-high). Units are metres = render units.
"""

import math
import random
import sys

import bpy
import mathutils
from mathutils import noise

args = sys.argv[sys.argv.index("--") + 1 :]
TEXTURE, OUT = args[0], args[1]

SPECS = [
    # name, radius, squash (x, y-up, z), roughness of the noise, seed
    ("pebble1", 0.18, (1.0, 0.55, 0.8), 0.28, 1),
    ("pebble2", 0.22, (1.0, 0.45, 0.7), 0.22, 2),
    ("pebble3", 0.15, (0.9, 0.65, 1.0), 0.32, 3),
    ("pebble4", 0.26, (1.0, 0.5, 0.85), 0.25, 4),
    ("stone_rock1", 0.5, (1.0, 0.7, 0.8), 0.3, 5),
    ("stone_rock2", 0.42, (0.9, 0.6, 1.0), 0.34, 6),
]


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def material():
    mat = bpy.data.materials.new("stone")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes["Principled BSDF"]
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(TEXTURE)
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    return mat


def stone(name, radius, squash, rough, seed, ratio):
    random.seed(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=radius)
    obj = bpy.context.active_object
    offset = mathutils.Vector((seed * 13.1, seed * 7.7, seed * 3.3))
    for v in obj.data.vertices:
        p = v.co.normalized()
        big = noise.noise(p * 1.6 + offset)
        small = noise.noise(p * 4.5 + offset * 2)
        r = radius * (1 + rough * big + rough * 0.35 * small)
        # Squash (x, up, depth) with Blender's z up.
        v.co = mathutils.Vector((p.x * squash[0], p.y * squash[2], p.z * squash[1])) * r
    # Flat underside: everything below a little under the middle rests on one plane (Blender z is up).
    floor = -radius * squash[1] * 0.35
    for v in obj.data.vertices:
        if v.co.z < floor:
            v.co.z = floor + (v.co.z - floor) * 0.15
    # Sit the underside on the origin so the stone rests on the ground where it is placed.
    low = min(v.co.z for v in obj.data.vertices)
    for v in obj.data.vertices:
        v.co.z -= low + radius * 0.05
    mod = obj.modifiers.new("dec", "DECIMATE")
    mod.ratio = ratio
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_flat()
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.name = name
    return obj


for name, radius, squash, rough, seed in SPECS:
    clear()
    mat = material()
    root0 = bpy.data.objects.new("LOD0", None)
    root1 = bpy.data.objects.new("LOD1", None)
    bpy.context.scene.collection.objects.link(root0)
    bpy.context.scene.collection.objects.link(root1)
    for root, ratio in ((root0, 0.12), (root1, 0.035)):
        obj = stone(f"{name}_{root.name}", radius, squash, rough, seed, ratio)
        obj.data.materials.append(mat)
        obj.parent = root
    bpy.ops.export_scene.gltf(
        filepath=f"{OUT}/{name}.glb",
        export_format="GLB",
        export_yup=True,
        export_image_format="JPEG",
    )
    print("wrote", name)
