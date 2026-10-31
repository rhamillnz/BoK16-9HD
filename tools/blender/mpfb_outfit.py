"""Clothing, facial hair, cloak, weapons and posing for MPFB characters (used by mpfb_character.py).

Garments are cut from the character's own body mesh and pushed out along the normals, so they fit exactly, keep
the body's skin weights and move with the rig. The cut follows the zero line of a smooth coverage value (the summed
skin weights of the garment's bones, limited by soft heights), so hems are clean curves. Heights in the spec are
fractions of the character's height.
"""
import fnmatch
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# Specs name MakeHuman bones ("upperleg01*", "spine02"). To dress another skeleton (a MetaHuman), fill ALIAS with
# each MakeHuman bone or pattern used and the patterns or bone it stands for there.
ALIAS = {}


def _expand(patterns):
    return [q for p in patterns for q in ALIAS.get(p, [p])]


def _bone(name):
    return ALIAS.get(name, [name])[0]


# ---- Materials ---------------------------------------------------------------------------------------------


def _material(name, color, *, rough=0.6, metal=0.0, sheen=0.0, bump=0.0, bump_scale=180.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Sheen Weight"].default_value = sheen
    bsdf.inputs["Coat Weight"].default_value = coat
    if bump > 0:
        coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = bump_scale
        noise.inputs["Detail"].default_value = 8.0
        nt.links.new(coord.outputs["Object"], noise.inputs["Vector"])
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = 0.002
        nt.links.new(noise.outputs["Fac"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
        # A little colour variation from the same noise so flat cloth does not read as plastic.
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 0.25
        mix.inputs[6].default_value = (*color, 1.0)
        nt.links.new(noise.outputs["Color"], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    return mat


MATERIAL_KINDS = {
    "cloth": dict(rough=0.8, sheen=0.1, bump=0.15, bump_scale=420.0),
    "wool": dict(rough=0.95, sheen=0.3, bump=0.3, bump_scale=160.0),
    "leather": dict(rough=0.68, bump=0.3, bump_scale=90.0, coat=0.05),
    "steel": dict(rough=0.28, metal=1.0, bump=0.05, bump_scale=40.0),
    "fur": dict(rough=1.0, sheen=0.5, bump=1.0, bump_scale=600.0),
    "mail": dict(rough=0.45, metal=1.0, bump=1.0, bump_scale=900.0),  # chain mail: fine dense rings
}


def _mottle(mat, spec):
    """Blotch a material's base colour toward a second colour with large soft noise (stains, faded dye)."""
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = spec.get("scale", 3.0)
    noise.inputs["Detail"].default_value = 6.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    lo, hi = spec.get("range", (0.45, 0.62))
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = lo, hi
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    src = bsdf.inputs["Base Color"]
    if src.is_linked:
        nt.links.new(src.links[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = src.default_value
    mix.inputs[7].default_value = (*spec["color"], 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix.inputs[0])
    nt.links.new(mix.outputs[2], src)


def material(name, kind, color, **overrides):
    return _material(name, color, **(MATERIAL_KINDS[kind] | overrides))


def trimmed_material(name, kind, color, trim_color, trim_width):
    """Cloth with a metallic border where the UVs come within trim_width of an edge (for panels made with 0-1 UVs)."""
    mat = material(name, kind, color)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    uv = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs[0])

    def op(kind_, a, b=None):
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = kind_
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = v
            else:
                nt.links.new(v, m.inputs[i])
        return m.outputs[0]

    u, v = sep.outputs["X"], sep.outputs["Y"]
    edge = op("MINIMUM", op("MINIMUM", u, op("SUBTRACT", 1.0, u)), op("MINIMUM", v, op("SUBTRACT", 1.0, v)))
    mask = op("LESS_THAN", edge, trim_width)
    trim = nt.nodes.new("ShaderNodeBsdfPrincipled")
    trim.inputs["Base Color"].default_value = (*trim_color, 1.0)
    trim.inputs["Metallic"].default_value = 1.0
    trim.inputs["Roughness"].default_value = 0.35
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes["Material Output"]
    nt.links.new(mask, mix.inputs["Fac"])
    nt.links.new(bsdf.outputs[0], mix.inputs[1])
    nt.links.new(trim.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def add_tooling(mat, mesh, spec):
    """Stamped leather: a diamond lattice of grooves laid out in the mesh's UVs (scaled so a diamond is spec cell
    metres across whatever the UV density), darker and pressed in, with a stamp in the middle of each diamond."""
    area3d = sum(p.area for p in mesh.polygons)
    uv = mesh.uv_layers.active
    area_uv = 0.0
    for p in mesh.polygons:
        pts = [uv.data[li].uv for li in p.loop_indices]
        area_uv += abs(sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
    k = math.sqrt(area3d / max(area_uv, 1e-9)) / spec.get("cell", 0.018)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]

    def op(kind_, a, b=None):
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = kind_
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                m.inputs[i].default_value = v
            else:
                nt.links.new(v, m.inputs[i])
        return m.outputs[0]

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs[0])
    u, v = op("MULTIPLY", sep.outputs["X"], k), op("MULTIPLY", sep.outputs["Y"], k)
    fa = op("ABSOLUTE", op("SUBTRACT", op("FRACT", op("ADD", u, v)), 0.5))  # 0.5 on the grooves, 0 mid-diamond
    fb = op("ABSOLUTE", op("SUBTRACT", op("FRACT", op("SUBTRACT", u, v)), 0.5))
    w = spec.get("groove", 0.07)
    groove = op("MAXIMUM", op("SUBTRACT", op("MAXIMUM", fa, fb), 0.5 - w), 0.0)
    groove = op("MINIMUM", op("DIVIDE", groove, w), 1.0)
    # inside each diamond: a smaller diamond outline and a stamped centre
    m_ = op("MAXIMUM", fa, fb)
    ring = op("LESS_THAN", op("ABSOLUTE", op("SUBTRACT", m_, spec.get("ring", 0.27))), w * 0.45)
    stamp = op("LESS_THAN", m_, spec.get("stamp", 0.07))
    depth = op("MAXIMUM", groove, op("MULTIPLY", op("MAXIMUM", ring, stamp), 0.8))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.invert = True
    bump.inputs["Strength"].default_value = spec.get("strength", 0.8)
    bump.inputs["Distance"].default_value = 0.0015
    nt.links.new(depth, bump.inputs["Height"])
    old = [l for l in nt.links if l.to_socket == bsdf.inputs["Normal"]]
    if old:  # keep the leather grain under the tooling
        nt.links.new(old[0].from_socket, bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    base = [l for l in nt.links if l.to_socket == bsdf.inputs["Base Color"]]
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    nt.links.new(depth, mix.inputs["Factor"])
    if base:
        nt.links.new(base[0].from_socket, mix.inputs[6])
    else:
        mix.inputs[6].default_value = bsdf.inputs["Base Color"].default_value
    mix.inputs[7].default_value = (*([spec.get("darken", 0.4)] * 3), 1.0)
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])


# ---- Rest-pose body ----------------------------------------------------------------------------------------


def rest_body_mesh(body):
    """The body with its shape keys applied, unposed and unsubdivided, vertex for vertex the same as the body
    (helper geometry included, so indices match the body's when hiding skin under clothes)."""
    disabled = []
    for m in body.modifiers:
        if m.show_viewport:
            m.show_viewport = False
            disabled.append(m)
    dg = bpy.context.evaluated_depsgraph_get()
    evaluated = bpy.data.meshes.new_from_object(body.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for m in disabled:
        m.show_viewport = True
    # Drop the copied shape keys: with keys present Blender draws the key positions, not the edited vertices.
    bm = bmesh.new()
    bm.from_mesh(evaluated)
    for layer in list(bm.verts.layers.shape.values()):
        bm.verts.layers.shape.remove(layer)
    mesh = bpy.data.meshes.new("rest_body")
    bm.to_mesh(mesh)
    bm.free()
    bpy.data.meshes.remove(evaluated)
    return mesh


def skin_mask(rest, body):
    """True for real skin vertices (MakeHuman's 'body' group), False for helper geometry."""
    if "body" not in body.vertex_groups:  # no helper geometry (not a MakeHuman mesh): all skin
        return [True] * len(rest.vertices)
    gi = body.vertex_groups["body"].index
    return [any(g.group == gi and g.weight > 0.5 for g in v.groups) for v in rest.vertices]


def _new_object(name, mesh, rig, groups_from):
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    for g in groups_from.vertex_groups:
        ob.vertex_groups.new(name=g.name)
    ob.parent = rig
    arm = ob.modifiers.new("Armature", "ARMATURE")
    arm.object = rig
    return ob


def coverage(rest, body, rig, part, height, skin):
    """Signed coverage per vertex, > 0 inside the garment."""
    names = [g.name for g in body.vertex_groups]
    deform = {b.name for b in rig.data.bones}

    def wanted(n):
        return (n in deform and any(fnmatch.fnmatch(n, p) for p in _expand(part["bones"]))
                and not any(fnmatch.fnmatch(n, p) for p in _expand(part.get("exclude", []))))

    want = [wanted(n) or n in part.get("include_groups", []) for n in names]
    zmin = part.get("zmin", -1.0) * height
    zmax = part.get("zmax", 2.0) * height
    out = []
    for i, v in enumerate(rest.vertices):
        if not skin[i]:
            out.append(-1.0)
            continue
        w = sum(g.weight for g in v.groups if want[g.group])
        out.append(min(w - part.get("threshold", 0.5), (v.co.z - zmin) * 25.0, (zmax - v.co.z) * 25.0))
    return out


def iso_cut(bm, values):
    """Cut the mesh along the zero line of a per-vertex value and keep the positive side."""
    lay = bm.verts.layers.float.new("cut")
    bm.verts.ensure_lookup_table()
    for v in bm.verts:
        v[lay] = values[v.index]
    made = set()
    for e in list(bm.edges):
        a, b = e.verts
        sa, sb = a[lay], b[lay]
        if (sa < 0) != (sb < 0):
            _, nv = bmesh.utils.edge_split(e, a, sa / (sa - sb))
            nv[lay] = 0.0
            made.add(nv)
    for f in list(bm.faces):
        zs = [v for v in f.verts if v in made]
        if len(zs) == 2 and not any(e.other_vert(zs[0]) == zs[1] for e in zs[0].link_edges):
            bmesh.ops.connect_verts(bm, verts=zs)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v[lay] < 0], context="VERTS")
    # Relax the new edge along itself so it reads as a hem, not a polyline.
    edge = [v for v in bm.verts if v.is_boundary]
    for _ in range(4):
        moves = {}
        for v in edge:
            nb = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
            if len(nb) == 2:
                moves[v] = v.co * 0.5 + (nb[0].co + nb[1].co) * 0.25
        for v, co in moves.items():
            v.co = co


def garment(rest, body, rig, part, height, skin, covered):
    cov = coverage(rest, body, rig, part, height, skin)
    for i, c in enumerate(cov):
        if c > part.get("hide_margin", 0.12):
            covered.add(i)
    if part.get("hide_bones"):
        hid = coverage(rest, body, rig, {"bones": part["hide_bones"]}, height, skin)
        covered.update(i for i, c in enumerate(hid) if c > 0)
    if part.get("trim"):
        trim_part(rest, body, rig, part, cov)
    mesh = rest.copy()
    mesh.name = part["name"]
    bm = bmesh.new()
    bm.from_mesh(mesh)
    iso_cut(bm, cov)
    bm.normal_update()
    off = part["offset"]
    flare = part.get("flare")
    for v in bm.verts:
        extra = 0.0
        if flare and v.co.z < flare["from"] * height:
            extra = flare["amount"] * min(1.0, (flare["from"] * height - v.co.z) / (flare["depth"] * height))
        v.co += v.normal * (off + extra)
    if part.get("last"):
        _onto_last(bm, part["last"])
    if part.get("smooth_bones"):
        # Boots and the like: melt toes and heel detail into one shape.
        dl = bm.verts.layers.deform.active
        idx = [g.index for g in body.vertex_groups if any(fnmatch.fnmatch(g.name, p) for p in _expand(part["smooth_bones"]))]
        soft = [v for v in bm.verts if dl and sum(v[dl].get(i, 0.0) for i in idx) > 0.3]
        if part.get("pin_edge"):  # keep the hem where it was cut so smoothing cannot shrink the garment
            soft = [v for v in soft if not v.is_boundary]
        for _ in range(part.get("smooth_iterations", 25)):
            bmesh.ops.smooth_vert(bm, verts=soft, factor=0.6, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.normal_update()
        for v in soft:
            v.co += v.normal * part.get("smooth_inflate", 0.004)
        if part.get("sole"):
            for v in bm.verts:
                if v.co.z < part["sole"]:
                    v.co.z = 0.0
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = _new_object(part["name"], mesh, rig, body)
    ob.data.materials.clear()
    ob.data.materials.append(material(part["name"], part["kind"], part["color"], **part.get("material", {})))
    if part.get("tooling"):
        add_tooling(ob.data.materials[0], mesh, part["tooling"])
    sol = ob.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = part.get("thickness", 0.002)
    sol.offset = 1.0
    ob.modifiers.move(ob.modifiers.find("Thickness"), 0)
    sub = ob.modifiers.new("Subdivision", "SUBSURF")
    sub.levels, sub.render_levels = 1, 2
    print(f"  garment {part['name']}: {len(mesh.vertices)} verts")
    return ob


def _onto_last(bm, spec):
    """Shape the foot of a boot onto a shoe worn under it (used as a cobbler's last), so the boot has the shoe's
    smooth toe instead of the body's toes. Vertices below the top of the shoe move onto its surface, blending back
    to the leg over spec blend metres."""
    shoes = [o for o in bpy.data.objects if o.type == "MESH" and spec["object"] in o.name]
    if not shoes:
        print(f"  no last {spec['object']}")
        return
    dg = bpy.context.evaluated_depsgraph_get()
    off, blend = spec.get("offset", 0.003), spec.get("blend", 0.03)
    for shoe in shoes:
        ev = shoe.evaluated_get(dg)
        mw = shoe.matrix_world
        inv = mw.inverted()
        tree = BVHTree.FromObject(shoe, dg)
        top = spec.get("top") or max((mw @ v.co).z for v in ev.data.vertices)
        xs = [(mw @ v.co).x for v in ev.data.vertices]
        lo, hi = min(xs), max(xs)
        if spec.get("outer_only"):
            # only the shoe's outside: drop its lining (facing in toward the middle of each shoe) and the underside
            # of the sole, so the leather never lands inside the shoe or folds under it
            wv = [mw @ v.co for v in ev.data.vertices]
            mids = {}
            for q in wv:
                mids.setdefault(q.x > 0, []).append(q)
            mids = {k: sum(ps, Vector()) / len(ps) for k, ps in mids.items()}
            keep = []
            for poly in ev.data.polygons:
                c = sum((wv[i] for i in poly.vertices), Vector()) / len(poly.vertices)
                n = (mw.to_3x3() @ poly.normal).normalized()
                if n.z > -0.5 and n.dot(c - mids[c.x > 0]) > 0:
                    keep.append(list(poly.vertices))
            tree = BVHTree.FromPolygons(wv, keep)
            mw, inv = Matrix.Identity(4), Matrix.Identity(4)
            print(f"  last: {len(keep)} of {len(ev.data.polygons)} shoe faces are its outside")

        def snap(v, k):
            loc, n, _, _ = tree.find_nearest(inv @ v.co)
            if loc is not None:
                v.co = v.co.lerp(mw @ loc + (mw.to_3x3() @ n).normalized() * off, k)

        near = [v for v in bm.verts if v.co.z < top and lo - 0.05 < v.co.x < hi + 0.05]
        weight = {v: min(1.0, (top - v.co.z) / blend) for v in near}
        for v in near:
            snap(v, weight[v])
        # Many body vertices (the toes) land on the same few spots of the shoe: relax them over its surface.
        inner = [v for v in near if weight[v] >= 1.0]
        for _ in range(spec.get("relax", 8)):
            bmesh.ops.smooth_vert(bm, verts=inner, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            for v in inner:
                snap(v, 1.0)
        print(f"  {len(near)} boot vertices shaped onto {shoe.name} (top {top:.3f} m)")
    if spec.get("floor"):
        # a clean welt line just above the sole, instead of the ragged cut through the toes
        bm.verts.index_update()
        bm.verts.ensure_lookup_table()
        iso_cut(bm, [v.co.z - spec["floor"] for v in bm.verts])


def trim_part(rest, body, rig, part, cov):
    """A metallic band along the garment's edges: the strip of the garment within a little of its cut line, pushed
    out just past the cloth so it reads as piping or edging."""
    t = part["trim"]
    width = t.get("width", 0.25)  # in coverage units: bone weight, or 1 per 4 cm of a height limit
    if t.get("top_only"):  # only along the upper hem (boot tops): measured down from zmax
        zmax = part["zmax"] * (max(v.co.z for v in rest.vertices) - min(v.co.z for v in rest.vertices))
        strip = [min(c, width - (zmax - v.co.z) * 25.0) for c, v in zip(cov, rest.vertices)]
    else:
        strip = [min(c, width - c) for c in cov]
    mesh = rest.copy()
    mesh.name = part["name"] + "_trim"
    bm = bmesh.new()
    bm.from_mesh(mesh)
    iso_cut(bm, strip)
    bm.normal_update()
    for v in bm.verts:
        v.co += v.normal * (part["offset"] + part.get("thickness", 0.002) + t.get("lift", 0.0015))
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = _new_object(part["name"] + "_trim", mesh, rig, body)
    ob.data.materials.clear()
    ob.data.materials.append(_material(part["name"] + "_trim", t.get("color", (0.8, 0.8, 0.82)),
                                       rough=t.get("rough", 0.32), metal=t.get("metal", 1.0)))
    sol = ob.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = t.get("thickness", 0.0025)
    sol.offset = 1.0
    ob.modifiers.move(ob.modifiers.find("Thickness"), 0)
    sub = ob.modifiers.new("Subdivision", "SUBSURF")
    sub.levels, sub.render_levels = 1, 2
    return ob


def hide_covered_skin(body, covered):
    """Mask the skin under clothes so it cannot poke through when the body bends."""
    g = body.vertex_groups.new(name="covered_by_clothes")
    g.add(sorted(covered), 1.0, "REPLACE")
    m = body.modifiers.new("Hide under clothes", "MASK")
    m.vertex_group = g.name
    m.invert_vertex_group = True
    arm = body.modifiers.find("Armature")
    body.modifiers.move(body.modifiers.find(m.name), arm + 1 if arm >= 0 else 0)


# ---- Moustache ---------------------------------------------------------------------------------------------


def moustache(rest, body, rig, spec, skin):
    """Short hair curves rooted evenly over the band of skin above the upper lip (ray cast from a fine grid in
    front of the face), following the lip line and thinning toward the corners and the top edge."""
    names = [g.name for g in body.vertex_groups]
    lips = names.index("lips")
    lip_pts = [v.co.copy() for v in rest.vertices if any(g.group == lips and g.weight > 0.5 for g in v.groups)]
    half = max(abs(p.x) for p in lip_pts)
    front_y = min(p.y for p in lip_pts)
    bins = {}
    for p in lip_pts:
        k = round(p.x / 0.003)
        bins[k] = max(bins.get(k, -9), p.z)

    def lip_top(x):
        k = round(x / 0.003)
        for d in (0, 1, -1, 2, -2, 3, -3):
            if k + d in bins:
                return bins[k + d]
        return None

    verts = [v.co for v in rest.vertices]
    polys = [list(p.vertices) for p in rest.polygons if all(skin[i] for i in p.vertices)]
    tree = BVHTree.FromPolygons(verts, polys)
    rng = random.Random(3)
    step = spec.get("spacing", 0.00032)
    reach = spec.get("height", 0.009)
    width = spec.get("width", 1.04)
    gap = spec.get("lip_gap", 0.0008)  # keep the roots off the red of the lip
    # The lower edge is a straight line just above the highest point of the lip (the cupid's bow), drooping a
    # little toward the corners, so the moustache does not trace the lip's M shape.
    peak = max(z for k, z in bins.items() if abs(k * 0.003) < half * 0.6)
    roots = []
    x = -half * width
    while x <= half * width:
        top = lip_top(x)
        u = x / half
        if spec.get("straight", False):
            # Never onto the red of the lip; past the mouth corners (no lip below) the arch carries on down.
            base = peak + gap - spec.get("droop", 0.0) * u * u
            top = (max(base, top + gap) if top is not None else base) - gap
        if top is not None:
            band = reach * max(0.05, 1.0 - spec.get("taper", 0.6) * u * u)
            z = top + gap
            while z < top + gap + band:
                h = (z - top - gap) / band
                # Even cover through the band with a soft top edge, thinning only toward the corners.
                keep = (1.0 - 0.45 * abs(u) ** 2) * (1.0 if h < 0.65 else max(0.0, 1.0 - (h - 0.65) / 0.35))
                if rng.random() < keep * spec.get("fill", 0.8):
                    jx, jz = (rng.random() - 0.5) * step, (rng.random() - 0.5) * step
                    hit = tree.ray_cast(Vector((x + jx, front_y - 0.06, z + jz)), Vector((0, 1, 0)), 0.12)
                    if hit[0] is not None:
                        n = hit[1] if hit[1].y < 0 else -hit[1]
                        roots.append((hit[0] - n * 0.0004, n, u))
                z += step
        x += step
    seg = 5
    cv = bpy.data.hair_curves.new("moustache")
    cv.add_curves([seg] * len(roots))
    pos, rad = [], []
    for p, n, u in roots:
        side = 1.0 if p.x >= 0 else -1.0
        d = (Vector((side * spec.get("splay", 0.55) * abs(u), 0, -1.0)) + n * spec.get("stand_out", 0.5)).normalized()
        length = spec.get("length", 0.008) * (0.6 + 0.6 * rng.random())
        q = p.copy()
        for s in range(seg):
            pos.extend(q)
            rad.append(spec.get("radius", 0.00004) * (1.0 - 0.75 * s / (seg - 1)))
            d = (d - n * 0.2).normalized()
            q = q + d * (length / (seg - 1))
    cv.attributes["position"].data.foreach_set("vector", pos)
    if "radius" not in cv.attributes:
        cv.attributes.new("radius", "FLOAT", "POINT")
    cv.attributes["radius"].data.foreach_set("value", rad)
    ob = bpy.data.objects.new("moustache", cv)
    bpy.context.scene.collection.objects.link(ob)
    _parent_to_bone(ob, rig, "head")
    mat = bpy.data.materials.new("moustache_hair")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    hair = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
    hair.parametrization = "MELANIN"
    hair.inputs["Melanin"].default_value = spec.get("melanin", 0.6)
    hair.inputs["Melanin Redness"].default_value = spec.get("redness", 0.75)
    hair.inputs["Random Color"].default_value = spec.get("grey", 0.0)  # per-hair melanin spread: salt and pepper
    hair.inputs["Roughness"].default_value = 0.35
    nt.links.new(hair.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    cv.materials.append(mat)
    print(f"  moustache: {len(roots)} hairs over {2 * half * 100:.1f} cm of lip")
    return ob


def beard(rest, body, rig, spec, skin):
    """A closely trimmed beard: short hair curves scattered by area over the jaw, chin and the cheeks below a line
    from the mouth corners up to the sideburns, leaving the lips bare. Uses the moustache's hair material."""
    names = [g.name for g in body.vertex_groups]
    lips = names.index("lips")
    neck = [i for i, nm in enumerate(names) if nm.startswith("neck")]
    lip_pts = [v.co for v in rest.vertices if any(g.group == lips and g.weight > 0.5 for g in v.groups)]
    mouth_z = sum(p.z for p in lip_pts) / len(lip_pts)
    mouth_half = max(abs(p.x) for p in lip_pts)
    front_y = min(p.y for p in lip_pts)
    near_lip = BVHTree.FromPolygons([v.co for v in rest.vertices],
                                    [list(p.vertices) for p in rest.polygons
                                     if all(any(g.group == lips for g in rest.vertices[i].groups) for i in p.vertices)])
    rise = spec.get("cheek_rise", 1.1)  # how steeply the cheek line climbs from the mouth corner to the sideburn
    depth = spec.get("depth", 0.085)  # how far back from the lips the beard reaches (the sideburns)
    below = spec.get("neck", 0.03)  # how far under the jaw it reaches

    def wanted(p, v):
        if sum(g.weight for g in v.groups if g.group in neck) > 0.5:  # the throat, not the jaw
            return False
        if p.y - front_y > depth or p.z < mouth_z - 0.075 - below:
            return False
        top = mouth_z + 0.004 + max(0.0, abs(p.x) - mouth_half * 0.7) * rise
        if p.z > top:
            return False
        hit = near_lip.find_nearest(p)
        return hit[0] is None or hit[3] > spec.get("lip_gap", 0.003)

    ok = [skin[i] and wanted(v.co, v) for i, v in enumerate(rest.vertices)]
    rng = random.Random(5)
    density = spec.get("density", 650000.0)  # hairs per square metre
    roots = []
    for poly in rest.polygons:
        if not all(ok[i] for i in poly.vertices):
            continue
        vs = [rest.vertices[i].co for i in poly.vertices]
        n = poly.normal.copy()
        for k in range(1, len(vs) - 1):
            a, b, c = vs[0], vs[k], vs[k + 1]
            area = (b - a).cross(c - a).length / 2
            count = int(area * density + rng.random())
            for _ in range(count):
                r1, r2 = rng.random(), rng.random()
                if r1 + r2 > 1:
                    r1, r2 = 1 - r1, 1 - r2
                roots.append((a + (b - a) * r1 + (c - a) * r2 + n * 0.0002, n))
    seg = 4
    cv = bpy.data.hair_curves.new("beard")
    cv.add_curves([seg] * len(roots))
    pos, rad = [], []
    for p, n in roots:
        d = (Vector((0, 0, -1.0)) + n * spec.get("stand_out", 0.6)).normalized()
        length = spec.get("length", 0.005) * (0.6 + 0.7 * rng.random())
        q = p.copy()
        for s in range(seg):
            pos.extend(q)
            rad.append(spec.get("radius", 0.00005) * (1.0 - 0.7 * s / (seg - 1)))
            d = (d - n * 0.15).normalized()
            q = q + d * (length / (seg - 1))
    cv.attributes["position"].data.foreach_set("vector", pos)
    if "radius" not in cv.attributes:
        cv.attributes.new("radius", "FLOAT", "POINT")
    cv.attributes["radius"].data.foreach_set("value", rad)
    ob = bpy.data.objects.new("beard", cv)
    bpy.context.scene.collection.objects.link(ob)
    _parent_to_bone(ob, rig, "head")
    mat = bpy.data.materials.get("moustache_hair")
    if mat is None:
        mat = bpy.data.materials.new("beard_hair")
        mat.use_nodes = True
        nt = mat.node_tree
        for nd in list(nt.nodes):
            if nd.type != "OUTPUT_MATERIAL":
                nt.nodes.remove(nd)
        hair = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
        hair.parametrization = "MELANIN"
        hair.inputs["Melanin"].default_value = spec.get("melanin", 0.9)
        hair.inputs["Melanin Redness"].default_value = spec.get("redness", 0.3)
        hair.inputs["Roughness"].default_value = 0.35
        nt.links.new(hair.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    cv.materials.append(mat)
    print(f"  beard: {len(roots)} hairs")
    return ob


def scar(target, rig, spec, mat_color=(0.5, 0.27, 0.25)):
    """A long healed scar down one side of the face (the character's left, +x, by default): a thin raised strip laid
    on the face surface from the temple, outside the eye, down across the cheek, rigid on the head. Landmarks come
    from the mesh itself (the nose tip), so it works on an MPFB body or a MetaHuman face."""
    me = target.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    mw = target.matrix_world
    verts = [mw @ v.co for v in me.vertices]
    tree = BVHTree.FromPolygons(verts, [list(p.vertices) for p in me.polygons])
    head_z = (rig.matrix_world @ rig.data.bones[_bone("head")].head_local).z
    face = [v for v in verts if head_z < v.z < head_z + 0.12 and abs(v.x) < 0.02]
    tip = min(face, key=lambda v: v.y)  # the nose tip is the most forward point of the face's midline
    eye_z = tip.z + spec.get("eye_above_nose", 0.035)
    side = spec.get("side", 1.0)
    path = spec.get("path", [(0.052, eye_z + 0.05), (0.055, eye_z + 0.012), (0.046, eye_z - 0.025), (0.03, eye_z - 0.055)])
    path = [(x, eye_z + z) if spec.get("path") else (x, z) for x, z in path]
    pts, normals = [], []
    for (x0, z0), (x1, z1) in zip(path, path[1:]):
        for k in range(8):
            t = k / 8
            x, z = x0 + (x1 - x0) * t, z0 + (z1 - z0) * t
            hit = tree.ray_cast(Vector((side * x, tip.y - 0.1, z)), Vector((0, 1, 0)), 0.3)
            if hit[0] is not None:
                pts.append(hit[0] + hit[1] * 0.0004)
                normals.append(hit[1])
    target.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()
    mat = _material("scar", tuple(spec.get("color", mat_color)), rough=0.45, coat=0.15)
    across = [n.cross((pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()) for i, n in enumerate(normals)]
    ob = _curve_mesh("scar", [tuple(p) for p in pts], mat, spec.get("width", 0.0035), spec.get("raise", 0.0008),
                     across=[tuple(a) for a in across])
    for p in ob.data.polygons:
        p.use_smooth = True
    _parent_to_bone(ob, rig, "head")
    print(f"  scar: {len(pts)} points down the {'left' if side > 0 else 'right'} side of the face")
    return ob


# ---- Cloak -------------------------------------------------------------------------------------------------


def posed_vertices(ob, height, arm_patterns=("shoulder01*", "upperarm*", "lowerarm*", "wrist*", "finger*",
                                             "metacarpal*")):
    """World positions of an object's vertices posed by the rig (other modifiers off), each tagged True when the
    vertex follows an arm bone. Helper geometry of the body is skipped."""
    off = [m for m in ob.modifiers if m.type != "ARMATURE" and m.show_viewport]
    for m in off:
        m.show_viewport = False
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    names = [g.name for g in ob.vertex_groups]
    arm = [any(fnmatch.fnmatch(n, p) for p in _expand(arm_patterns)) for n in names]
    body = ob.vertex_groups.get("body")
    out = []
    for v, ev_v in zip(ob.data.vertices, ev.data.vertices):
        if body is not None and not any(g.group == body.index and g.weight > 0.5 for g in v.groups):
            continue
        w = sum(g.weight for g in v.groups if arm[g.group])
        out.append((ev.matrix_world @ ev_v.co, w > 0.5))
    for m in off:
        m.show_viewport = True
    return out


def _bone_z(rig, name, tail=False):
    b = rig.data.bones[_bone(name)]
    return (rig.matrix_world @ (b.tail_local if tail else b.head_local)).z


def cloak(pts, rig, spec, height, surfaces=None):
    """A heavy cloak hung from the neck, built row by row around the posed body. Each row is the body's outline
    seen from above, measured per angle (so broad shoulders and armour are fully wrapped, unlike an ellipse):
    closed round the base of the neck, over the shoulders, then hanging from the shoulder points behind the arms,
    never narrowing on the way down, with folds deepening toward the hem.

    pts: (position, is_arm) of the posed body and the garments it lies over. Angles are measured round the body's
    vertical axis with 0 at the middle of the back."""
    top = _bone_z(rig, "neck01") + spec.get("neck_raise", 0.01)
    armpit = _bone_z(rig, "upperarm01.L") - spec.get("armpit_drop", 0.07)
    bottom = spec["bottom"] * height
    ease = spec.get("ease", 0.12)
    rows, cols = spec.get("rows", 70), spec.get("cols", 96)
    upper = [p for p, _ in pts if p.z > armpit]
    cy = sum(p.y for p in upper) / max(1, len(upper))
    neck_half = 0.07 * height / 1.77
    rng = random.Random(5)
    phases = [rng.random() * math.tau for _ in range(4)]
    sector = math.radians(spec.get("sector", 14))

    def outline(z, angles, use, margin, slab):
        """Per-angle distance from the axis to the outside of the body slice at height z, plus a margin."""
        band = [(math.atan2(p.x, p.y - cy), math.hypot(p.x, p.y - cy))
                for p, a in pts if abs(p.z - z) < slab and use(p, a)]
        if not band:
            return None
        out = []
        for ang in angles:
            near = [r for t, r in band if abs((t - ang + math.pi) % math.tau - math.pi) < sector]
            out.append(max(near) if near else 0.0)
        # fill empty sectors and smooth round the row
        best = max(out)
        out = [o if o > 0 else best * 0.6 for o in out]
        for _ in range(3):
            out = [(out[max(i - 1, 0)] + 2 * out[i] + out[min(i + 1, len(out) - 1)]) / 4 for i in range(len(out))]
        return [o + margin for o in out]

    def wrap_at(z):
        if z >= armpit:
            k = min(1.0, 2.0 * (top - z) / max(1e-6, top - armpit))
            w = spec.get("wrap_top", 150) + (spec.get("wrap_shoulder", 100) - spec.get("wrap_top", 150)) * k
        else:
            k = min(1.0, (armpit - z) / ease)
            w = spec.get("wrap_shoulder", 100) + (spec.get("wrap", 78) - spec.get("wrap_shoulder", 100)) * k
        return math.radians(w)

    m = spec.get("margin", 0.018)
    prev = None
    grid = []
    for r in range(rows):
        t = r / (rows - 1)
        z = top + (bottom - top) * t
        hang = max(0.0, (armpit - z) / (armpit - bottom))
        wrap = wrap_at(z)
        angles = [-wrap + 2 * wrap * c / (cols - 1) for c in range(cols)]
        # Over the shoulders measure a thin slice and lie close, so the cloak rests on them rather than forming a
        # shelf above (a thick slice catches the shoulder plates from below); lower down a thicker slice is fine.
        thin = spec.get("shoulder_slab", 0.005) * height
        if r == 0:
            radii = outline(z, angles, lambda p, a: abs(p.x) < neck_half, 0.008, thin)
        elif z >= armpit - ease:
            radii = outline(z, angles, lambda p, a: True, spec.get("shoulder_margin", 0.006), thin)
        else:
            radii = outline(z, angles, lambda p, a: not a, m + spec.get("stand_off", 0.03), 0.015 * height)
        radii = radii or prev
        if prev and z < armpit:  # hanging: never narrows going down, and flares a little
            radii = [max(x, pv * (1.0 + spec.get("flare", 0.12) / rows)) for x, pv in zip(radii, prev)]
        prev = radii
        row = []
        for ang, rad in zip(angles, radii):
            fold = 1.0 + spec.get("folds", 0.14) * hang ** 0.7 * (
                0.55 * math.sin(ang * 6.0 + phases[0]) + 0.3 * math.sin(ang * 11.0 + phases[1])
                + 0.15 * math.sin(ang * 19.0 + phases[3]))
            zz = z - 0.03 * hang * (0.5 + 0.5 * math.sin(ang * 5.0 + phases[2]))  # uneven hem
            row.append(Vector((math.sin(ang) * rad * fold, cy + math.cos(ang) * rad * fold, zz)))
        grid.append(row)
    drop = spec.get("front_drop", 0.0)
    if drop:
        # worn loose: the front edges fall open from the neck, lowest at the edge, nothing lowered at the armpit
        span = spec.get("front_drop_span", 0.22)  # how far round from each edge, as a fraction of the row
        for row in grid:
            depth = (row[0].z - armpit) / max(1e-6, top - armpit)
            if depth <= 0:
                continue
            for i, v in enumerate(row):
                e = max(0.0, 1.0 - min(i, cols - 1 - i) / ((cols - 1) * span))
                v.z -= drop * e * e * min(1.0, depth)
    if spec.get("drape") and surfaces:
        _drape(grid, surfaces, spec["drape"], armpit, cy)
    mesh = bpy.data.meshes.new("cloak")
    verts = [v for row in grid for v in row]
    faces = [(r * cols + c, r * cols + c + 1, (r + 1) * cols + c + 1, (r + 1) * cols + c)
             for r in range(rows - 1) for c in range(cols - 1)]
    tat = spec.get("tatter")
    if tat:
        # a ragged hem: strips of a few columns each torn off to a random depth
        trng = random.Random(tat.get("seed", 3))
        depth_rows = tat.get("depth", 0.12) * height / max(1e-6, top - bottom) * (rows - 1)
        torn, c = [], 0
        while c < cols - 1:
            w = trng.randint(1, tat.get("strip", 4))
            d = depth_rows * trng.random() ** tat.get("bias", 1.6)
            torn += [d] * w
            c += w
        faces = [f for f, (r, c) in zip(faces, [(r, c) for r in range(rows - 1) for c in range(cols - 1)])
                 if r < rows - 1 - torn[c]]
    mesh.from_pydata(verts, [], faces)
    if tat:
        used = {i for f in mesh.polygons for i in f.vertices}
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in used], context="VERTS")
        bm.to_mesh(mesh)
        bm.free()
    for p in mesh.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new("cloak", mesh)
    bpy.context.scene.collection.objects.link(ob)
    cmat = material("cloak", "wool", spec["color"])
    if spec.get("mottle"):
        _mottle(cmat, spec["mottle"])
    ob.data.materials.append(cmat)
    smooth = ob.modifiers.new("Smooth", "SMOOTH")
    smooth.factor, smooth.iterations = 0.5, 3
    sol = ob.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = spec.get("thickness", 0.008)
    sol.offset = 1.0
    sub = ob.modifiers.new("Subdivision", "SUBSURF")
    sub.levels, sub.render_levels = 1, 2
    _parent_to_bone(ob, rig, spec.get("bone", "spine01"))
    if spec.get("fur"):
        neck = grid[0]
        curve = bpy.data.curves.new("fur_collar", "CURVE")
        curve.dimensions = "3D"
        curve.bevel_depth = spec["fur"].get("thickness", 0.022)
        curve.bevel_resolution = 4
        curve.use_fill_caps = True
        sp = curve.splines.new("NURBS")
        sp.points.add(len(neck) - 1)
        grow = spec["fur"].get("thickness", 0.022) * 0.8
        for i, v in enumerate(neck):
            d = Vector((v.x, v.y - cy, 0)).normalized()
            sp.points[i].co = (v.x + d.x * grow, v.y + d.y * grow, v.z - 0.005, 1.0)
        sp.use_endpoint_u = True
        sp.order_u = 4
        fur = bpy.data.objects.new("fur_collar", curve)
        bpy.context.scene.collection.objects.link(fur)
        fur.data.materials.append(material("fur", "fur", spec["fur"]["color"]))
        _parent_to_bone(fur, rig, spec.get("bone", "spine01"))
    if spec.get("cowl"):
        # a hood worn down, bunched round the neck like a thick scarf: two lumpy rings closed at the front
        cw = spec["cowl"]
        neck = grid[0]
        c0 = Vector((0.0, cy, 0.0))
        parts = []
        for k, (grow, dz, th) in enumerate(cw.get("rings", [(0.012, 0.0, 0.03), (0.026, -0.035, 0.034)])):
            curve = bpy.data.curves.new(f"cowl{k}", "CURVE")
            curve.dimensions = "3D"
            curve.bevel_depth = th
            curve.bevel_resolution = 4
            sp = curve.splines.new("NURBS")
            ring = neck[::3]
            sp.points.add(len(ring) - 1)
            for i, v in enumerate(ring):
                d = Vector((v.x, v.y - cy, 0)).normalized()
                wob = 1.0 + 0.25 * math.sin(i * 1.7 + k * 2.0)
                sp.points[i].co = (v.x + d.x * grow * wob, v.y + d.y * grow * wob,
                                   v.z + dz - 0.01 * math.sin(i * 0.9 + k), 1.0)
            sp.use_cyclic_u = True
            sp.order_u = 4
            co = bpy.data.objects.new(f"cowl{k}", curve)
            bpy.context.scene.collection.objects.link(co)
            co.data.materials.append(cmat)
            bpy.context.view_layer.objects.active = co
            bpy.ops.object.select_all(action="DESELECT")
            co.select_set(True)
            bpy.ops.object.convert(target="MESH")
            parts.append(bpy.context.object)
        cowl = _join(parts, "cowl")
        _parent_to_bone(cowl, rig, spec.get("bone", "spine01"))
    if spec.get("clasp"):
        silver = _material("clasp", spec["clasp"].get("color", (0.8, 0.8, 0.82)), rough=0.3, metal=1.0)
        ends = [grid[0][0], grid[0][-1]]
        r = spec["clasp"].get("radius", 0.022)
        parts = []
        for e in ends:
            parts.append(_prim("cylinder", "clasp_disc", silver, radius=r, depth=0.006, vertices=24,
                               location=(e.x, e.y - 0.004, e.z - 0.012), rotation=(math.pi / 2, 0, 0)))
            parts.append(_prim("uv_sphere", "clasp_boss", silver, radius=r * 0.45, segments=16, ring_count=8,
                               location=(e.x, e.y - 0.009, e.z - 0.012)))
        sag = spec.get("clasp_sag", 0.0)
        if sag:
            # a loose chain hanging between the two discs
            a, b = [Vector((e.x, e.y - 0.007, e.z - 0.012)) for e in ends]
            n = 10
            chain = [a.lerp(b, i / n) - Vector((0, 0.004 * math.sin(math.pi * i / n), sag * 4 * (i / n) * (1 - i / n)))
                     for i in range(n + 1)]
            for p0, p1 in zip(chain, chain[1:]):
                d = p1 - p0
                parts.append(_prim("cylinder", "clasp_chain", silver, radius=0.0022, depth=d.length * 1.15,
                                   vertices=8, location=tuple((p0 + p1) / 2),
                                   rotation=tuple(d.to_track_quat("Z", "Y").to_euler())))
        else:
            mid = (ends[0] + ends[1]) / 2
            span = (ends[1] - ends[0]).length
            parts.append(_prim("cylinder", "clasp_chain", silver, radius=0.0025, depth=span, vertices=8,
                               location=(mid.x, mid.y - 0.006, mid.z - 0.02), rotation=(0, math.pi / 2, 0)))
        bpy.ops.object.select_all(action="DESELECT")
        for q in parts:
            q.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        bpy.ops.object.join()
        clasp = bpy.context.object
        clasp.name = "cloak_clasp"
        _parent_to_bone(clasp, rig, spec.get("bone", "spine01"))
    print(f"  cloak: {len(verts)} verts from {top:.2f} m to {bottom:.2f} m (armpit {armpit:.2f} m)")
    return ob


def _world_bvh(objects):
    """One BVH tree over the evaluated (posed) surfaces of several objects, in world space."""
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for ob in objects:
        ev = ob.evaluated_get(dg)
        m = ev.to_mesh()
        base = len(verts)
        verts += [ob.matrix_world @ v.co for v in m.vertices]
        polys += [[base + i for i in p.vertices] for p in m.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def _drape(grid, surfaces, spec, armpit, cy):
    """Lay the cloak's shoulders on what is under them: each vertex above the armpit moves to the nearest point of
    those surfaces plus a clearance, so it neither floats above nor passes through the shoulders. Fades out over
    spec fade metres below the armpit."""
    tree = _world_bvh(surfaces)
    off, fade = spec.get("offset", 0.012), spec.get("fade", 0.08)
    for row in grid:
        for i, v in enumerate(row):
            k = min(1.0, max(0.0, (v.z - (armpit - fade)) / fade))
            if k <= 0:
                continue
            q, n, _, _ = tree.find_nearest(v)
            if q is None:
                continue
            out = Vector((v.x, v.y - cy, 0.0))
            out = (out.normalized() if out.length > 1e-6 else Vector()) + Vector((0, 0, 0.6))
            if n.dot(out) < 0:
                n = -n
            row[i] = v.lerp(q + n * off, k)
    # relax along the rows so neighbouring vertices that landed on different surfaces do not make steps
    for _ in range(spec.get("relax", 3)):
        for r, row in enumerate(grid):
            if row[0].z < armpit - fade:
                continue
            row[1:-1] = [row[i] * 0.5 + (row[i - 1] + row[i + 1]) * 0.25 for i in range(1, len(row) - 1)]


# ---- Tabard panels and emblem ------------------------------------------------------------------------------


def tabard_panels(pts, rig, spec, height):
    """A tabard in one piece: a front and a back panel from the shoulders to the thighs, open at the sides, with a
    scooped neck. Each column of the panel follows the outside of the torso (so it lies on the chest and is drawn in
    at the belt), then below the belt falls straight, never moving back in toward the legs.

    pts: (position, is_arm) of the posed body; arms are ignored. Returns [front, back]."""
    top, bottom = spec["top"] * height, spec["bottom"] * height
    belt = spec.get("belt", 0.596) * height
    half_w = spec.get("half_width", 0.15) * height / 1.77
    neck_w = spec.get("neck_half_width", 0.075) * height / 1.77
    scoop = spec.get("neck_scoop", 0.06) * height / 1.77
    rows, cols = spec.get("rows", 48), spec.get("cols", 22)
    off = spec.get("offset", 0.028)
    torso = [p for p, a in pts if not a]
    slab = 0.012 * height
    bins = {}
    for p in torso:
        bins.setdefault(int(p.z / slab), []).append(p)
    mat = trimmed_material("tabard", "cloth", spec["color"], spec.get("trim", (0.8, 0.8, 0.82)),
                           spec.get("trim_width", 0.04))
    xs = [-1.0 + 2.0 * c / (cols - 1) for c in range(cols)]

    def col_top(xn):
        x = xn * half_w
        return top - (scoop * (1.0 - (x / neck_w) ** 2) if abs(x) < neck_w else 0.0)

    made = []
    for side in (-1.0, 1.0):  # -1 front (faces -Y), +1 back
        grid = []  # grid[r][c] = (x, y, z)
        for r in range(rows):
            t = r / (rows - 1)
            row = []
            for xn in xs:
                z = col_top(xn) + (bottom - col_top(xn)) * t
                w = half_w * (1.0 + spec.get("flare", 0.12) * max(0.0, (belt - z) / (belt - bottom)))
                x = xn * w
                near = [p for k in (int(z / slab) - 1, int(z / slab), int(z / slab) + 1) for p in bins.get(k, [])
                        if abs(p.z - z) < slab and abs(p.x - x) < 0.025]
                y = (min if side < 0 else max)(p.y for p in near) + side * off if near else None
                row.append([x, y, z])
            grid.append(row)
        # fill holes from the neighbours in the row, then the row above
        for r, row in enumerate(grid):
            for c, q in enumerate(row):
                if q[1] is None:
                    vals = [o[1] for o in row if o[1] is not None]
                    q[1] = (min(vals) if side < 0 else max(vals)) if vals else grid[r - 1][c][1]
        # cloth bridges hollows: smooth across and down a few times, but never sink back inside what it lies over
        # (smoothing alone pulls it in over the chest, where a jerkin underneath then shows through)
        floor = [[q[1] for q in row] for row in grid]
        for _ in range(spec.get("smooth", 4)):
            for row in grid:
                ys = [q[1] for q in row]
                for c in range(cols):
                    row[c][1] = (ys[max(c - 1, 0)] + 2 * ys[c] + ys[min(c + 1, cols - 1)]) / 4
            for c in range(cols):
                ys = [grid[r][c][1] for r in range(rows)]
                for r in range(rows):
                    grid[r][c][1] = (ys[max(r - 1, 0)] + 2 * ys[r] + ys[min(r + 1, rows - 1)]) / 4
            for r, row in enumerate(grid):
                for c in range(cols):
                    row[c][1] = (min if side < 0 else max)(row[c][1], floor[r][c])
        # below the belt it hangs: never back toward the body
        for c in range(cols):
            for r in range(1, rows):
                if grid[r][c][2] < belt:
                    a_, b_ = grid[r][c][1], grid[r - 1][c][1]
                    grid[r][c][1] = min(a_, b_) if side < 0 else max(a_, b_)
        verts = [Vector(q) for row in grid for q in row]
        uvs = [(c / (cols - 1), 1.0 - r / (rows - 1)) for r in range(rows) for c in range(cols)]
        faces = [(r * cols + c, r * cols + c + 1, (r + 1) * cols + c + 1, (r + 1) * cols + c)
                 for r in range(rows - 1) for c in range(cols - 1)]
        if side > 0:
            faces = [tuple(reversed(f)) for f in faces]
        mesh = bpy.data.meshes.new("tabard_front" if side < 0 else "tabard_back")
        mesh.from_pydata(verts, [], faces)
        uv = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            poly.use_smooth = True
            for li in poly.loop_indices:
                uv.data[li].uv = uvs[mesh.loops[li].vertex_index]
        ob = bpy.data.objects.new(mesh.name, mesh)
        bpy.context.scene.collection.objects.link(ob)
        ob.data.materials.append(mat)
        sol = ob.modifiers.new("Thickness", "SOLIDIFY")
        sol.thickness = 0.003
        sub = ob.modifiers.new("Subdivision", "SUBSURF")
        sub.levels, sub.render_levels = 1, 2
        _parent_to_bone(ob, rig, spec.get("bone", "spine03"))
        made.append(ob)
    print(f"  tabard from {top:.2f} m to {bottom:.2f} m, belted at {belt:.2f} m")
    return made


def emblem_decal(target, rig, spec, height, image_path):
    """An image (with alpha) laid onto a garment: a small grid in front of it, shrink-wrapped onto its surface."""
    size = spec.get("size", 0.2)
    z = spec["z"] * height
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=40, y_subdivisions=40, size=size,
                                    location=(0, -0.3, z), rotation=(math.pi / 2, 0, 0))
    ob = bpy.context.object
    ob.name = "emblem"
    sw = ob.modifiers.new("Onto garment", "SHRINKWRAP")
    sw.target = target
    sw.wrap_method = "PROJECT"
    sw.use_project_z = True  # the grid's own normal, which faces the garment
    sw.use_negative_direction = True
    sw.use_positive_direction = True
    sw.offset = spec.get("lift", 0.002)
    # Keep only the part of the grid that landed on the garment (the rest would float where it started).
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    ob.modifiers.clear()
    old_mesh, ob.data = ob.data, mesh
    bpy.data.meshes.remove(old_mesh)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if (ob.matrix_world @ v.co).y < -0.25], context="VERTS")
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("emblem")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    bsdf.inputs["Metallic"].default_value = spec.get("metallic", 0.85)
    bsdf.inputs["Roughness"].default_value = 0.35
    ob.data.materials.append(mat)
    _parent_to_bone(ob, rig, spec.get("bone", "spine02"))
    print(f"  emblem {image_path.split('/')[-1]} on {target.name}")
    return ob


def _hull(points):
    """Convex hull of 2D points (x, y), anticlockwise."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _hull_radius(hull, c, ang):
    """Distance from c to the hull along the direction (sin ang, cos ang)."""
    dx, dy = math.sin(ang), math.cos(ang)
    best = 0.0
    for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1]):
        ex, ey = bx - ax, by - ay
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = ((ax - c[0]) * ey - (ay - c[1]) * ex) / den
        u = ((ax - c[0]) * dy - (ay - c[1]) * dx) / den
        if t > 0 and -1e-9 <= u <= 1 + 1e-9:
            best = max(best, t)
    return best


def belt(pts, rig, spec, height):
    """A leather belt pulled tight round the waist (the convex outline of everything it goes over), with a round
    O-ring buckle at the front and the strap's end hanging down from it over the tabard.

    pts: (position, is_arm) of the posed body and the garments under the belt. Angles are measured round the
    vertical axis from the back (0) to the front (pi)."""
    z = spec["z"] * height
    h = spec.get("width", 0.038)
    ease = spec.get("ease", 0.004)
    thick = spec.get("thickness", 0.005)
    cols = 120
    leather = material("belt", "leather", spec["color"], **spec.get("material", {}))
    metal = _material("buckle", spec.get("buckle_color", (0.72, 0.72, 0.74)), rough=0.3, metal=1.0)
    torso = [p for p, a in pts if not a]
    rings = [_hull([(p.x, p.y) for p in torso if abs(p.z - (z + dz)) < 0.01]) for dz in (-h / 2, 0.0, h / 2)]
    cy = sum(y for x, y in rings[1]) / len(rings[1])
    c = (0.0, cy)
    # One outline for the whole strap (a belt is straight-sided): the widest of the three slices at each angle.
    angles = [math.tau * i / cols for i in range(cols)]
    radii = [max(_hull_radius(r, c, a) for r in rings) + ease for a in angles]
    verts = [Vector((math.sin(a) * r, cy + math.cos(a) * r, z + dz))
             for dz in (-h / 2, h / 2) for a, r in zip(angles, radii)]
    faces = [(i, (i + 1) % cols, cols + (i + 1) % cols, cols + i) for i in range(cols)]
    mesh = bpy.data.meshes.new("belt")
    mesh.from_pydata(verts, [], faces)
    for poly in mesh.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new("belt", mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(leather)
    sol = ob.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = thick
    sol.offset = 1.0
    sol.use_even_offset = True
    bev = ob.modifiers.new("Edges", "BEVEL")
    bev.width, bev.segments = 0.0015, 2
    _parent_to_bone(ob, rig, spec.get("bone", "root"))

    # Buckle: an O-ring lying flat on the front of the belt, a little to his left.
    ab = math.pi - spec.get("buckle_angle", 0.12)
    out = Vector((math.sin(ab), math.cos(ab), 0.0))
    at = Vector((0.0, cy, z)) + out * (max(_hull_radius(r, c, ab) for r in rings) + ease + thick + 0.004)
    ring_r = spec.get("buckle_radius", 0.026)
    bpy.ops.mesh.primitive_torus_add(major_radius=ring_r, minor_radius=spec.get("buckle_wire", 0.0045),
                                     major_segments=40, minor_segments=12, location=at)
    buckle = bpy.context.object
    buckle.name = "belt_buckle"
    buckle.rotation_euler = out.to_track_quat("Z", "Y").to_euler()
    bpy.context.view_layer.update()  # so the parenting below keeps the rotation
    buckle.data.materials.append(metal)
    for poly in buckle.data.polygons:
        poly.use_smooth = True
    _parent_to_bone(buckle, rig, spec.get("bone", "root"))

    # The loose end: out over the ring, then down the front, lying on whatever is below the belt.
    side = Vector((out.y, -out.x, 0.0))  # along the belt
    length, sw = spec.get("tail", 0.18), h * 0.9
    rows = 26
    front = [p for p in torso if p.z < z - h / 2]
    tail_v, prev = [], None
    for r in range(rows):
        t = r / (rows - 1)
        # starts folded over the top of the ring, then lies on whatever is below
        zz = at.z + ring_r * 0.7 - t * (length + ring_r * 0.7)
        cx = at.x + side.x * ring_r * 0.2
        near = [p for p in front if abs(p.z - zz) < 0.012 and abs(p.x - cx) < sw]
        y = at.y - 0.008
        if near and zz < at.z - ring_r:
            lie = min(p.y for p in near) - thick - 0.002
            k = min(1.0, (at.z - ring_r - zz) / 0.04)
            y = y + (max(lie, y) - y) * k
        prev = y
        tip = max(0.0, (t - 0.88) / 0.12)  # pointed tip
        w = sw / 2 * (1.0 - 0.85 * tip ** 0.8)
        for s_ in (-1.0, 0.0, 1.0):
            tail_v.append(Vector((cx + s_ * w, y - 0.003 * (1 - abs(s_)), zz)))
    tail_f = [(r * 3 + k, r * 3 + k + 1, r * 3 + k + 4, r * 3 + k + 3) for r in range(rows - 1) for k in range(2)]
    tm = bpy.data.meshes.new("belt_end")
    tm.from_pydata(tail_v, [], tail_f)
    for poly in tm.polygons:
        poly.use_smooth = True
    tail = bpy.data.objects.new("belt_end", tm)
    bpy.context.scene.collection.objects.link(tail)
    tail.data.materials.append(leather)
    sol = tail.modifiers.new("Thickness", "SOLIDIFY")
    sol.thickness = thick
    sub = tail.modifiers.new("Subdivision", "SUBSURF")
    sub.levels, sub.render_levels = 1, 2
    _parent_to_bone(tail, rig, spec.get("bone", "root"))
    print(f"  belt at {z:.2f} m, buckle at x {at.x:+.3f} m, end hangs {length:.2f} m")
    return ob


# ---- Weapons -----------------------------------------------------------------------------------------------


def _prim(kind, name, mat, **kw):
    getattr(bpy.ops.mesh, f"primitive_{kind}_add")(**kw)
    ob = bpy.context.object
    ob.name = name
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def sword_at_hip(rig, spec, height, side):
    """A sheathed rapier or dagger hanging from the belt: scabbard, grip, guard (swept ring) and pommel."""
    steel = material("steel", "steel", (0.62, 0.62, 0.6))
    leather = material(f"scabbard_{spec['kind']}", "leather", spec.get("scabbard", (0.09, 0.05, 0.03)))
    if spec.get("grip_metal"):  # a wire-bound steel grip
        grip_mat = _material("grip_steel", tuple(spec["grip_metal"]), rough=0.42, metal=1.0)
    else:
        grip_mat = material("grip", "leather", (0.05, 0.03, 0.02))
    brass = _material("brass", (0.65, 0.45, 0.2), rough=0.35, metal=1.0)
    blade = spec["blade"]
    width = spec.get("width", 0.017)
    grip = spec.get("grip", 0.11)
    parts = []
    # Built along -Z from the hilt at the origin, then tilted back and placed at the hip.
    parts.append(_prim("cylinder", "scabbard", leather, radius=width, depth=blade, location=(0, 0, -blade / 2),
                       vertices=16))
    parts[-1].scale = (1.0, 0.55, 1.0)
    parts.append(_prim("cylinder", "chape", brass, radius=width * 1.05, depth=0.05, location=(0, 0, -blade + 0.025),
                       vertices=16))
    parts[-1].scale = (1.0, 0.6, 1.0)
    parts.append(_prim("cylinder", "grip", grip_mat, radius=0.013, depth=grip, location=(0, 0, grip / 2 + 0.01),
                       vertices=12))
    parts.append(_prim("uv_sphere", "pommel", steel, radius=0.022, location=(0, 0, grip + 0.025), segments=16,
                       ring_count=10))
    parts.append(_prim("cylinder", "quillons", steel, radius=0.006, depth=spec.get("guard", 0.2), location=(0, 0, 0.0),
                       rotation=(0, math.pi / 2, 0), vertices=10))
    if spec["kind"] == "rapier":
        parts.append(_prim("torus", "ring", steel, major_radius=0.045, minor_radius=0.005,
                           location=(0, -0.03, -0.005), rotation=(math.pi / 2 - 0.25, 0, 0)))
        parts.append(_prim("torus", "knuckle_bow", steel, major_radius=0.07, minor_radius=0.005,
                           location=(0, -0.045, 0.07), rotation=(0, math.pi / 2, 0)))
        parts[-1].scale = (1.0, 0.65, 1.0)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.object
    ob.name = spec["kind"]
    bpy.context.scene.cursor.location = (0, 0, 0)
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    ob.rotation_euler = (math.radians(spec.get("tilt", -30)), math.radians(-side * spec.get("splay", 8)), 0)
    ob.location = Vector((side * spec.get("hip_x", 0.19) * height / 1.77, spec.get("hip_y", -0.02),
                          spec.get("hip_z", 0.56) * height))
    bpy.context.view_layer.update()
    _parent_to_bone(ob, rig, "root")
    print(f"  {spec['kind']} at the {'left' if side > 0 else 'right'} hip")
    return ob


def _back_surface(pts, height):
    """For a height z, how far back the torso reaches (largest y, the back being +y) and how far forward (chest)."""
    torso = [p for p, arm in pts if not arm and abs(p.x) < 0.09 * height / 1.77]

    def at(z, band=0.02):
        ys = [p.y for p in torso if abs(p.z - z) < band]
        return (max(ys), min(ys)) if ys else (0.12, -0.12)
    return at


def _curve_mesh(name, points, mat, width, thick, across=(1.0, 0.0, 0.0)):
    """A flat strip along a polyline: `width` wide in the `across` direction (one vector, or one per point; it is
    made square to the line), `thick` thick at right angles to both. Built directly as a mesh so the strip never
    twists or stands on edge the way a bevelled curve can."""
    pts = [Vector(p) for p in points]
    acr = [Vector(across)] * len(pts) if not hasattr(across[0], "__len__") else [Vector(a) for a in across]
    verts, faces = [], []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        a = acr[i] - t * acr[i].dot(t)
        a = a.normalized() if a.length > 1e-6 else t.orthogonal().normalized()
        n = t.cross(a).normalized()
        for sa, sn in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            verts.append(p + a * (sa * width / 2) + n * (sn * thick / 2))
    for i in range(len(pts) - 1):
        for k in range(4):
            k2 = (k + 1) % 4
            faces.append((i * 4 + k, i * 4 + k2, (i + 1) * 4 + k2, (i + 1) * 4 + k))
    faces += [(3, 2, 1, 0), tuple((len(pts) - 1) * 4 + k for k in range(4))]
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    me.materials.append(mat)
    return ob


def _apply_scale(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def _join(parts, name):
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.object
    ob.name = name
    return ob


def back_gear(pts, rig, items, height):
    """Things carried on the back, laid against it and hung on the upper spine: a travel pack on shoulder straps
    ("pack"), a quarterstaff slung diagonally ("staff") and a crossbow slung across ("crossbow"). Placed from the
    posed body points so they sit on this body's back. Returns the objects."""
    at = _back_surface(pts, height)
    s = height / 1.77
    out = []
    shoulder_z = max(p.z for p, arm in pts if not arm and 0.07 * s < abs(p.x) < 0.12 * s and p.z < 0.84 * height)
    for it in items:
        kind = it["kind"]
        z = it.get("z", 0.68) * height
        back, front = at(z)
        if kind == "pack":
            w, dpt, h = (v * s for v in it.get("size", (0.3, 0.14, 0.34)))
            mat = material(it.get("name", "pack"), "leather", tuple(it.get("color", (0.16, 0.1, 0.055))),
                           **it.get("material", {}))
            strap_mat = material("pack_strap", "leather", tuple(it.get("strap", (0.07, 0.04, 0.022))))
            parts = [_prim("cube", "pack_body", mat, size=1.0, location=(0, back + dpt / 2 + 0.012 * s, z))]
            parts[-1].scale = (w, dpt, h)
            _apply_scale(parts[-1])
            bev = parts[-1].modifiers.new("Bevel", "BEVEL")
            bev.width, bev.segments = min(w, dpt) * 0.3, 4
            parts.append(_prim("cube", "pack_flap", mat, size=1.0,
                               location=(0, back + dpt * 0.55 + 0.014 * s, z + h * 0.32)))
            parts[-1].scale = (w * 1.04, dpt * 1.1, h * 0.42)
            _apply_scale(parts[-1])
            bev = parts[-1].modifiers.new("Bevel", "BEVEL")
            bev.width, bev.segments = min(w, dpt) * 0.25, 3
            if it.get("bedroll", True):  # a rolled blanket strapped on top
                roll = tuple(it.get("roll_color", (0.25, 0.2, 0.14)))
                parts.append(_prim("cylinder", "bedroll", material("bedroll", "wool", roll), radius=0.055 * s,
                                   depth=w * 1.15, location=(0, back + dpt / 2 + 0.012 * s, z + h / 2 + 0.05 * s),
                                   rotation=(0, math.pi / 2, 0), vertices=20))
            for side in (-1, 1):  # straps from the top of the pack over each shoulder to the bottom of the pack
                x = side * w * 0.3
                top_b, top_f = at(shoulder_z - 0.03 * s)
                chest_b, chest_f = at(z + 0.02 * s)
                path = [(x, back + 0.01 * s, z + h * 0.42), (x * 1.15, top_b + 0.005, shoulder_z + 0.012 * s),
                        (x * 1.3, (top_b + top_f) / 2, shoulder_z + 0.022 * s),
                        (x * 1.35, top_f - 0.008 * s, shoulder_z - 0.01 * s),
                        (x * 1.5, chest_f - 0.012 * s, z + 0.03 * s), (x * 1.9, (chest_b + chest_f) / 2, z - 0.1 * s),
                        (x * 1.2, back + 0.01 * s, z - h * 0.45)]
                parts.append(_curve_mesh(f"pack_strap_{side}", path, strap_mat, 0.04 * s, 0.005 * s))
            for p in parts:
                bpy.context.view_layer.objects.active = p
                for m in list(p.modifiers):
                    bpy.ops.object.modifier_apply(modifier=m.name)
            ob = _join(parts, it.get("name", "pack"))
        elif kind == "staff":
            length, r = it.get("length", 1.8) * s, it.get("radius", 0.016) * s
            wood = material(it.get("name", "staff"), "leather", tuple(it.get("color", (0.22, 0.13, 0.07))),
                            rough=0.7, coat=0.0, bump=0.4, bump_scale=60.0)
            iron = material("staff_iron", "steel", (0.35, 0.35, 0.34))
            y = back + it.get("stand_off", 0.05) * s
            parts = [_prim("cylinder", "staff_shaft", wood, radius=r, depth=length, location=(0, 0, 0), vertices=14)]
            for e in (-1, 1):
                parts.append(_prim("cylinder", "staff_cap", iron, radius=r * 1.15, depth=0.05 * s,
                                   location=(0, 0, e * (length / 2 - 0.025 * s)), vertices=14))
            ob = _join(parts, it.get("name", "staff"))
            ob.rotation_euler = (0, math.radians(it.get("angle", 30)), 0)
            ob.location = (it.get("x", 0.0) * s, y, z)
        elif kind == "crossbow":
            wood = material("crossbow_stock", "leather", tuple(it.get("color", (0.12, 0.07, 0.04))),
                            rough=0.6, coat=0.1, bump=0.3, bump_scale=60.0)
            steel = material("crossbow_steel", "steel", (0.4, 0.4, 0.42))
            ln, span = it.get("length", 0.7) * s, it.get("span", 0.62) * s
            parts = [_prim("cube", "stock", wood, size=1.0, location=(0, 0, 0))]
            parts[-1].scale = (0.045 * s, 0.035 * s, ln)
            _apply_scale(parts[-1])
            # the prod: a shallow arc of steel across the front of the stock
            arc = [(span / 2 * math.sin(a), 0.0, ln / 2 - 0.04 * s - 0.06 * s * (1 - math.cos(a)))
                   for a in [math.radians(t) for t in range(-90, 91, 10)]]
            parts.append(_curve_mesh("prod", arc, steel, 0.03 * s, 0.012 * s, across=(0.0, 1.0, 0.0)))
            parts.append(_curve_mesh("string", [arc[0], (0, 0, ln / 2 - 0.2 * s), arc[-1]],
                                     material("crossbow_string", "cloth", (0.5, 0.45, 0.36)), 0.004 * s, 0.004 * s))
            parts.append(_prim("cube", "stirrup", steel, size=1.0, location=(0, 0, ln / 2 + 0.02 * s)))
            parts[-1].scale = (0.07 * s, 0.01 * s, 0.05 * s)
            _apply_scale(parts[-1])
            ob = _join(parts, "crossbow")
            ob.rotation_euler = (0, math.radians(it.get("angle", -60)), 0)
            ob.location = (it.get("x", 0.0) * s, back + it.get("stand_off", 0.035) * s, z)
        else:
            raise ValueError(f"unknown back gear {kind}")
        bpy.context.view_layer.update()
        _parent_to_bone(ob, rig, it.get("bone", "spine03"))
        print(f"  {kind} on the back")
        out.append(ob)
    return out


# ---- Pose and helpers --------------------------------------------------------------------------------------


def _parent_to_bone(ob, rig, bone):
    world = ob.matrix_world.copy()
    ob.parent = rig
    ob.parent_type = "BONE"
    ob.parent_bone = _bone(bone)
    bpy.context.view_layer.update()
    ob.matrix_world = world


def aim_bone(rig, name, world_dir):
    """Rotate a pose bone about its head so its length points along world_dir (children follow)."""
    bpy.context.view_layer.update()
    pb = rig.pose.bones[name]
    m = pb.matrix.copy()
    cur = (m.to_3x3() @ Vector((0, 1, 0))).normalized()
    want = (rig.matrix_world.inverted().to_3x3() @ Vector(world_dir)).normalized()
    rot = cur.rotation_difference(want).to_matrix().to_4x4()
    t = Matrix.Translation(m.translation)
    pb.matrix = t @ rot @ t.inverted() @ m
    bpy.context.view_layer.update()


def pose(rig, spec):
    for bone, d in spec.items():
        if bone in rig.pose.bones:
            aim_bone(rig, bone, d)
