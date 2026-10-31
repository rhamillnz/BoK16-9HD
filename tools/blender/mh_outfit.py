"""Dress a MetaHuman body (exported from Unreal) in a character's MPFB outfit, and render a preview.

blender --background --python tools/blender/mh_outfit.py -- <spec.json> <mh_body dir> <out dir>

<mh_body dir> holds Body.fbx and Face.fbx from the Unreal script metahuman_export_body.py. The garments are built by
mpfb_outfit.py from the spec's "outfit", "tabard", "belt", "cloak" and "weapons" blocks, with MakeHuman bone names
translated to the MetaHuman skeleton, so the same recipe fits the MetaHuman's own shape. The spec's
"metahuman_outfit" block overrides per-garment settings by name (e.g. boots without a shoe to shape over).
The MetaHuman stays in its bind (A) pose so the clothes line up with it in Unreal. Writes <out>/preview_*.png and
<out>/outfit.blend.
"""
import fnmatch
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mpfb_outfit as outfit  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
SPEC_PATH, BODY_DIR, OUT = (os.path.abspath(a) for a in argv[:3])
os.makedirs(OUT, exist_ok=True)
spec = json.load(open(SPEC_PATH, encoding="utf-8"))

# MakeHuman bone (or pattern) -> MetaHuman patterns. The first entry is used where one bone is needed.
outfit.ALIAS.update({
    "root": ["pelvis"],
    "spine*": ["spine_*"], "spine01": ["spine_02"], "spine02": ["spine_04"], "spine03": ["spine_03"],
    "spine05": ["spine_01"],
    "breast*": [],
    "clavicle*": ["clavicle*"], "shoulder01*": ["clavicle_out*", "clavicle_scap*"],
    "upperarm*": ["upperarm*"], "upperarm01*": ["upperarm*"], "upperarm01.L": ["upperarm_l"],
    "lowerarm*": ["lowerarm*"], "lowerarm01*": ["lowerarm*"], "lowerarm02*": ["lowerarm*"],
    "wrist*": ["hand_*", "wrist*"], "metacarpal*": ["*metacarpal*"],
    "finger*": ["pinky_*", "ring_*", "middle_*", "index_*", "thumb_*"],
    "neck01": ["neck_01"], "head": ["head"],
    "pelvis*": ["pelvis*"],
    "upperleg*": ["thigh*"], "upperleg01*": ["thigh*"], "upperleg02*": ["thigh*"],
    "lowerleg*": ["calf*"], "foot*": ["foot*", "ankle*"], "toe*": ["ball*", "*toe_*"],
})


def load_body():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for f in ("Body", "Face"):
        bpy.ops.import_scene.fbx(filepath=os.path.join(BODY_DIR, f + ".fbx"))
    bpy.context.view_layer.update()
    meshes = {ob.name.split(".")[0].split("_")[0]: ob for ob in bpy.data.objects if ob.type == "MESH"}
    body, face = meshes["BodyMesh"], meshes["FaceMesh"]
    rig = body.find_armature()
    # Bake the importer's centimetre-to-metre empties into the objects, so garment offsets are in metres.
    for ob in (body, face, rig, face.find_armature()):
        mw = ob.matrix_world.copy()
        ob.parent = None
        ob.matrix_world = mw
    for ob in [o for o in bpy.data.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(ob, do_unlink=True)
    for ob in (rig, face.find_armature(), body, face):
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for ob, arm in ((body, rig), (face, face.find_armature())):
        ob.parent = arm
        for m in ob.modifiers:
            if m.type == "ARMATURE":
                m.object = arm
    body.name, face.name, rig.name = "mh_body", "mh_face", "mh_rig"
    missing = [p for ps in outfit.ALIAS.values() for p in ps
               if not any(__import__("fnmatch").fnmatch(b.name, p) for b in rig.data.bones)]
    print("ALIAS patterns with no bone:", missing)
    return body, face, rig


def skin(body, face):
    mat = outfit._material("skin", (0.62, 0.42, 0.3), rough=0.5)
    for ob in (body, face):
        ob.data.materials.clear()
        ob.data.materials.append(mat)


def fit_shoes(body, rig):
    """The MPFB build's shoes (from mpfb_export_shoes.py), each mapped from the MPFB foot's bounding box onto this
    body's foot, rigid on the foot bone, as the last for the boots and their soles."""
    path = os.path.join(OUT, "shoes")
    if not os.path.exists(os.path.join(path, "shoes.obj")):
        return None
    boxes = json.load(open(os.path.join(path, "shoes.json")))["feet"]
    verts, faces = [], []
    for line in open(os.path.join(path, "shoes.obj")):
        if line.startswith("v "):
            verts.append(Vector(tuple(map(float, line.split()[1:4]))))
        elif line.startswith("f "):
            faces.append([int(i) - 1 for i in line.split()[1:]])
    names = [g.name for g in body.vertex_groups]
    feet = {"left": [], "right": []}
    pats = outfit._expand(["foot*", "toe*"])
    for v in body.data.vertices:
        w = sum(g.weight for g in v.groups if any(fnmatch.fnmatch(names[g.group], q) for q in pats))
        if w > 0.5:
            feet["left" if v.co.x > 0 else "right"].append(v.co)
    room = spec.get("metahuman_shoe_room", {"side": 0.006, "toe": 0.01, "heel": 0.004, "top": 0.008})
    frames = {}
    for side, ps in feet.items():
        # the foot's own direction in plan (MetaHuman feet turn out a little; the MakeHuman shoes point straight)
        cx, cy = sum(p.x for p in ps) / len(ps), sum(p.y for p in ps) / len(ps)
        sole = [p for p in ps if p.z < 0.03] or ps
        toe = min(sole, key=lambda p: p.y)
        heel = max(sole, key=lambda p: p.y)
        along = Vector((toe.x - heel.x, toe.y - heel.y, 0.0)).normalized()  # heel to toe
        across = Vector((-along.y, along.x, 0.0))
        if (across.x > 0) != (side == "left"):
            across = -across  # toward the outside of the foot
        c = Vector((cx, cy, 0.0))
        loc = [((p - c).dot(along), (p - c).dot(across), p.z) for p in ps]
        lo = [min(l[i] for l in loc) for i in range(3)]
        hi = [max(l[i] for l in loc) for i in range(3)]
        lo = [lo[0] - room["heel"], lo[1] - room["side"], lo[2]]
        hi = [hi[0] + room["toe"], hi[1] + room["side"], hi[2] + room["top"]]
        frames[side] = (c, along, across, lo, hi)
        print(f"  {side} foot turned {math.degrees(math.atan2(along.x, -along.y)):+.1f} deg")
    out = []
    for v in verts:
        side = "left" if v.x > 0 else "right"
        a_ = boxes[side]
        # the MPFB shoe in its foot's box, straight ahead: along = -y, across = outward x
        t_along = (a_["max"][1] - v.y) / (a_["max"][1] - a_["min"][1])
        out_x = (v.x - a_["min"][0]) / (a_["max"][0] - a_["min"][0])
        t_across = out_x if side == "left" else 1 - out_x
        t_z = (v.z - a_["min"][2]) / (a_["max"][2] - a_["min"][2])
        c, along, across, lo, hi = frames[side]
        la = lo[0] + t_along * (hi[0] - lo[0])
        lc = lo[1] + t_across * (hi[1] - lo[1])
        out.append(c + along * la + across * lc + Vector((0, 0, lo[2] + t_z * (hi[2] - lo[2]))))
    mesh = bpy.data.meshes.new("shoes03")
    mesh.from_pydata(out, [], faces)
    # Unreal draws the whole body, so the shoe must hide every toe. A foot point shows if a ray from outside the shoe
    # (sideways, away from the foot's centre line, or from above) reaches it before the leather: there, push the
    # leather out past it. (Nearest-surface tests fail here: the shoe has an inner lining.)
    centres = {k: Vector((sum(p.x for p in ps) / len(ps), sum(p.y for p in ps) / len(ps), 0.0)) for k, ps in feet.items()}
    foot_pts = [(p, k) for k, ps in feet.items() for p in ps if p.z < 0.05]
    for it in range(7):
        mesh.update()
        tree = BVHTree.FromPolygons([v.co for v in mesh.vertices], [list(p.vertices) for p in mesh.polygons])
        pushes = []
        for p, k in foot_pts:
            side = Vector((p.x - centres[k].x, p.y - centres[k].y, 0.0))
            for d in ([side.normalized()] if side.length > 1e-6 else []):
                far = 0.3
                hit = tree.ray_cast(p + d * far, -d, far)
                gap = far - hit[3] if hit[0] is not None else -1.0  # leather beyond p, toward the outside
                if gap < 0.002:
                    # the skin shows: find the leather inward of it and push that out past the skin
                    back = tree.ray_cast(p, -d, 0.08)
                    if back[0] is not None:
                        pushes.append((back[0], d, back[3] + 0.0065))
                    break
        if not pushes:
            break
        r = 0.022
        moves = {}
        for v in mesh.vertices:
            for p, d, depth in pushes:
                dist = (v.co - p).length
                if dist < r and v.normal.dot(d) > 0.2:
                    m = d * depth * (1 - (dist / r) ** 2)
                    if m.length > moves.get(v.index, Vector()).length:
                        moves[v.index] = m
        for i, m in moves.items():
            mesh.vertices[i].co += m
        print(f"  shoes: {len(pushes)} foot points showed; moved {len(moves)} shoe vertices")
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new("shoes03", mesh)
    bpy.context.scene.collection.objects.link(ob)
    gl, gr = ob.vertex_groups.new(name="foot_l"), ob.vertex_groups.new(name="foot_r")
    gl.add([i for i, v in enumerate(out) if v.x > 0], 1.0, "REPLACE")
    gr.add([i for i, v in enumerate(out) if v.x <= 0], 1.0, "REPLACE")
    ob.parent = rig
    ob.modifiers.new("Armature", "ARMATURE").object = rig
    c = next((c for c in spec.get("clothes", []) if "material" in c), None)
    if c:
        m = c["material"]
        ob.data.materials.append(outfit.material("shoes", m["kind"], m["color"], **m.get("overrides", {})))
    sub = ob.modifiers.new("Subdivision", "SUBSURF")
    sub.levels, sub.render_levels = 1, 1
    print(f"  shoes fitted to the MetaHuman feet ({len(out)} verts)")
    return ob


def neck_pieces(face, rig, parts, worn, height):
    """A MetaHuman's neck, collarbones and upper chest belong to the face mesh, not the body: cut each garment that
    reaches up there from the face mesh too and join it to the body piece (rigid on spine_05, enough for a figure in
    its bind pose)."""
    face_rig = face.find_armature()
    low = min((face.matrix_world @ v.co).z for v in face.data.vertices)
    rest = outfit.rest_body_mesh(face)
    sk = outfit.skin_mask(rest, face)
    for part, g in zip(parts, worn):
        if part.get("zmax", 2.0) * height <= low or "neck01" not in part["bones"] and "clavicle*" not in part["bones"]:
            continue
        piece = outfit.garment(rest, face, face_rig, part | {"trim": None}, height, sk, set())
        if not len(piece.data.vertices):
            bpy.data.objects.remove(piece, do_unlink=True)
            continue
        # the face mesh's UVs are in another tile than the body's: move the piece into the body piece's tile so the
        # bake (which works in one 0-1 tile after mh_outfit_export shifts it) covers both
        tu = math.floor(sum(d.uv.x for d in g.data.uv_layers[0].data) / max(1, len(g.data.uv_layers[0].data)))
        tv = math.floor(sum(d.uv.y for d in g.data.uv_layers[0].data) / max(1, len(g.data.uv_layers[0].data)))
        for d in piece.data.uv_layers[0].data:
            d.uv.x = d.uv.x - math.floor(d.uv.x) + tu
            d.uv.y = d.uv.y - math.floor(d.uv.y) + tv
        if piece.data.uv_layers[0].name != g.data.uv_layers[0].name:
            piece.data.uv_layers[0].name = g.data.uv_layers[0].name
        for vg in list(piece.vertex_groups):
            piece.vertex_groups.remove(vg)
        piece.vertex_groups.new(name="spine_05").add(list(range(len(piece.data.vertices))), 1.0, "REPLACE")
        piece.parent = rig
        for m in piece.modifiers:
            if m.type == "ARMATURE":
                m.object = rig
        bpy.ops.object.select_all(action="DESELECT")
        piece.select_set(True)
        g.select_set(True)
        bpy.context.view_layer.objects.active = g
        bpy.ops.object.join()
        print(f"  {g.name}: added the neck and collar part from the face mesh")


def ear_tips(face, rig, spec):
    """Elf ears for a MetaHuman, whose face has no such option: copy the upper half of each ear from the face mesh,
    keeping its UVs, and draw it up and back into a point. Unreal gives the piece the face's own skin material
    (mh_outfit_export marks it "skin"), so it matches the head. The base of the copy lies on the ear, the rest
    stands a fraction of a millimetre off it so the original ear stays hidden inside."""
    mw = face.matrix_world
    head_z = (rig.matrix_world @ rig.data.bones["head"].head_local).z
    co = [mw @ v.co for v in face.data.vertices]
    skin = {i for p in face.data.polygons if p.material_index == 0 for i in p.vertices}
    known = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mh_ear_vertices.json")
    ear = None
    if os.path.exists(known):  # ear vertices recorded from a stock face (mh_ear_indices.py); same topology here
        rec = json.load(open(known))
        if rec["count"] == len(co):
            ear = [i for i in rec["ear"] if i in skin]
    if not ear:
        band = [i for i in skin if head_z - 0.02 < co[i].z < head_z + 0.13]
        reach = max(abs(co[i].x) for i in band)
        ear = [i for i in band if abs(co[i].x) > reach - spec.get("ear_depth", 0.022)]
    zs = sorted(co[i].z for i in ear)
    cut = zs[int(len(zs) * spec.get("cut", 0.45))]
    top = zs[-1]
    length, back, out = spec.get("length", 0.022), spec.get("back", 0.35), spec.get("out", 0.2)
    sel = {i for i in ear if co[i].z >= cut}
    centre = {}
    for sgn in (1, -1):
        side_pts = [co[i] for i in sel if co[i].x * sgn > 0]
        centre[sgn] = sum((p for p in side_pts), Vector()) / max(1, len(side_pts))
    bm = bmesh.new()
    bm.from_mesh(face.data)
    gone = [f for f in bm.faces if f.material_index != 0 or not all(v.index in sel for v in f.verts)]
    bmesh.ops.delete(bm, geom=gone, context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.normal_update()
    inv = mw.inverted()
    for v in bm.verts:
        w = mw @ v.co
        side = 1.0 if w.x > 0 else -1.0
        c = centre[side]
        t = max(0.0, min(1.0, (w.z - cut) / max(1e-6, top - cut)))
        s_ = t ** 1.2
        n = (mw.to_3x3() @ v.normal).normalized()
        # the whole upper ear stretches upward and leans back, and narrows front-to-back toward the top: a point
        w = Vector((w.x + side * out * length * s_,
                    w.y + (c.y - w.y) * 0.55 * s_ * s_ + back * length * s_,
                    w.z + length * s_)) + n * (0.0002 + 0.0006 * t)
        v.co = inv @ w
    me = bpy.data.meshes.new("ear_tips")
    bm.to_mesh(me)
    bm.free()
    me.materials.clear()
    me.materials.append(bpy.data.materials.new("ear_skin"))
    for p in me.polygons:
        p.material_index = 0
        p.use_smooth = True
    ob = bpy.data.objects.new("ear_tips", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.matrix_world = mw
    ob["skin"] = True
    bpy.context.view_layer.update()
    outfit._parent_to_bone(ob, rig, "head")
    print(f"  ear tips: {len(me.vertices)} vertices drawn {length * 100:.1f} cm into points")
    return ob


def sole_only(shoe, cut):
    """Once the boots have been shaped over the shoe, cut the shoe off below the boot leg's hem: the leg covers the
    rest, and the shoe's own collar and heel tab would otherwise poke through it."""
    bm = bmesh.new()
    bm.from_mesh(shoe.data)
    gone = [v for v in bm.verts if v.co.z > cut]
    bmesh.ops.delete(bm, geom=gone, context="VERTS")
    bm.to_mesh(shoe.data)
    bm.free()
    print(f"  shoes cut off above {cut:.3f} m ({len(gone)} vertices removed)")


def dress(body, face, rig, height):
    shoe = fit_shoes(body, rig)
    mh = spec.get("metahuman_outfit", {})
    over = {g["name"]: g for g in spec.get("metahuman_outfit", {}).get("outfit", [])}
    parts = []
    for g in spec.get("outfit", []):
        g = dict(g) | over.get(g["name"], {})
        if g.get("skip"):
            continue
        parts.append(g)
    rest = outfit.rest_body_mesh(body)
    sk = outfit.skin_mask(rest, body)
    covered = set()
    worn = [outfit.garment(rest, body, rig, part, height, sk, covered) for part in parts]
    outfit.hide_covered_skin(body, covered)
    neck_pieces(face, rig, parts, worn, height)
    if shoe is not None and mh.get("shoe_cut"):
        sole_only(shoe, mh["shoe_cut"])
    if mh.get("ear_tips"):
        ear_tips(face, rig, mh["ear_tips"])
    if "scar" in spec:
        outfit.scar(face, rig, spec["scar"] | mh.get("scar", {}))
    panels = []
    if "tabard" in spec:
        tab = spec["tabard"] | mh.get("tabard", {})
        pts = outfit.posed_vertices(body, height)
        for g in worn:  # lie over the clothes under it, not just the body
            if g.name in tab.get("over", []):
                pts += outfit.posed_vertices(g, height)
        panels = outfit.tabard_panels(pts, rig, tab, height)
        if spec["tabard"].get("emblem"):
            img = os.path.join(os.path.dirname(SPEC_PATH), spec["tabard"]["emblem"]["image"])
            outfit.emblem_decal(panels[0], rig, spec["tabard"]["emblem"], height, img)
    if "belt" in spec:
        pts = outfit.posed_vertices(body, height)
        for g in worn:
            if g.name in spec["belt"].get("over", []):
                pts += outfit.posed_vertices(g, height)
        for g in panels:
            pts += outfit.posed_vertices(g, height)
        outfit.belt(pts, rig, spec["belt"], height)
    if "cloak" in spec:
        # the MetaHuman body stops at the base of the neck; the neck is part of the face mesh
        neck_top = outfit._bone_z(rig, "head")
        pts = outfit.posed_vertices(body, height) + [(p, a) for p, a in outfit.posed_vertices(face, height)
                                                     if p.z < neck_top]
        for g in worn:
            if g.name in spec["cloak"].get("fit_over", []):
                pts += outfit.posed_vertices(g, height)
        for g in panels:
            pts += outfit.posed_vertices(g, height)
        surfaces = [body, face] + [g for g in worn if g.name in spec["cloak"].get("fit_over", []) + ["doublet"]] + panels
        outfit.cloak(pts, rig, spec["cloak"] | mh.get("cloak", {}), height, surfaces)
    for w in spec.get("weapons", []):
        outfit.sword_at_hip(rig, w, height, 1 if w.get("side", "left") == "left" else -1)
    if spec.get("back"):
        pts = outfit.posed_vertices(body, height)
        for g in worn:
            pts += [(p, False) for p, _ in outfit.posed_vertices(g, height)]
        outfit.back_gear(pts, rig, spec["back"], height)


def render(height):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
        sc.cycles.device = "GPU"
    except Exception as e:
        print("GPU setup failed:", e)
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.exposure = -0.4
    world = bpy.data.worlds.new("studio")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.22, 0.21, 0.2, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35
    bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 4, 0))
    for name, loc, e, size in (("key", (-2.2, -3.0, height * 1.3), 380, 2.0), ("fill", (2.8, -2.2, height * 0.8), 120, 3.0),
                               ("rim", (1.2, 3.0, height * 1.5), 450, 1.5)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        l = bpy.context.object
        l.data.energy, l.data.size = e, size
        l.rotation_euler = (Vector((0, 0, height * 0.6)) - l.location).to_track_quat("-Z", "Y").to_euler()
    for name, yaw in (("front", 0), ("three_quarter", -35), ("side", -90), ("back", 160)):
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        sc.collection.objects.link(cam)
        a = math.radians(yaw)
        cam.location = Vector((math.sin(a) * 3.4, -math.cos(a) * 3.4, height * 0.55))
        cam.rotation_euler = (Vector((0, 0, height * 0.52)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.camera = cam
        sc.render.resolution_x, sc.render.resolution_y = 900, 1350
        sc.render.filepath = os.path.join(OUT, f"preview_{name}.png")
        bpy.ops.render.render(write_still=True)


body, face, rig = load_body()
height = max((face.matrix_world @ v.co).z for v in face.data.vertices)
print(f"MetaHuman height {height:.3f} m")
skin(body, face)
dress(body, face, rig, height)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "outfit.blend"))
if "--no-render" not in sys.argv:
    render(height)
print("DONE")
