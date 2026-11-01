"""Change the proportions of a sheet-built character (hy_build.sh's merged.blend) before rigging.

blender --background --python reshape_sheet.py -- <merged.blend> <out.blend> [--legs 1.3] [--knee-lo 0.07]
        [--crotch 0.40] [--width 0.85] [--shoulder 0.17] [--depth 0.92] [--head-width 0.95] [--forehead 0.85]

Heights are fractions of the mesh height, from the soles up. The sheet paintings draw heroic, short-legged
figures; rig_sheet.py scales the whole mesh to the party model's height, so lengthening the legs here makes the
figure taller in heads and slimmer overall.

--legs      stretch the legs between --knee-lo (above the boots' feet) and --crotch by this factor;
--width     squeeze the body toward its centre line by this factor out to --shoulder (half-width); the arms
            beyond it are moved in rigidly, so they keep their length;
--depth     squeeze front to back (chest, cloak) by this factor;
--head-width  the head's own squeeze, replacing --width and --depth above the chin;
--forehead  lower the head above the brow (half way from chin to crown) by this factor.
The chin height that rig_sheet.py reads ("chin_z") is carried through.
"""
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]


def opt(name, default):
    return float(argv[argv.index(name) + 1]) if name in argv else default


LEGS, KLO, CROTCH = opt("--legs", 1.3), opt("--knee-lo", 0.07), opt("--crotch", 0.40)
WIDTH, SHOULDER, DEPTH = opt("--width", 0.85), opt("--shoulder", 0.17), opt("--depth", 0.92)
HEAD_W, FOREHEAD = opt("--head-width", 0.95), opt("--forehead", 0.85)

bpy.ops.wm.open_mainfile(filepath=os.path.abspath(src))
body = bpy.data.objects["ref_body"]
me = body.data
mw = np.array(body.matrix_world)
co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
co = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
lo, hi = co.min(0), co.max(0)
H = hi[2] - lo[2]
chin = body.get("chin_z")
chin = float(chin) if chin is not None else lo[2] + 0.82 * H
top = hi[2]
headv = co[co[:, 2] > chin]
cx, cy = float(np.median(headv[:, 0])), float(np.median(headv[:, 1]))
new = co.copy()

# head: above the chin, near the head's axis (not the crossbow or a raised pack beside it)
dx, dy = co[:, 0] - cx, co[:, 1] - cy
near = np.hypot(dx, dy) < 0.11 * H
th = np.clip((co[:, 2] - (chin - 0.02 * H)) / (0.03 * H), 0, 1) * near  # 0 body .. 1 head

# forehead: lower everything above the brow
brow = chin + 0.5 * (top - chin)
above = (co[:, 2] > brow) & near
new[above, 2] = brow + (co[above, 2] - brow) * FOREHEAD

# width: squeeze inside the shoulder joints, move the arms in rigidly
xs = SHOULDER * H
sx = np.where(np.abs(dx) <= xs, dx * WIDTH, dx - np.sign(dx) * xs * (1 - WIDTH))
new[:, 0] = cx + (1 - th) * sx + th * dx * HEAD_W
new[:, 1] = cy + dy * ((1 - th) * DEPTH + th * HEAD_W)


# legs: piecewise-linear stretch in height, everything above the crotch moves up
def zmap(z):
    t = (z - lo[2]) / H
    seg = np.clip(t, KLO, CROTCH) - KLO
    return z + seg * (LEGS - 1) * H


new[:, 2] = zmap(new[:, 2])
inv = np.linalg.inv(mw)
loc = (new - mw[:3, 3]) @ inv[:3, :3].T
me.vertices.foreach_set("co", loc.ravel())
me.update()
body["chin_z"] = float(zmap(np.array([chin]))[0])
nh = new[:, 2].max() - new[:, 2].min()
print(f"reshaped: crotch {CROTCH:.2f} -> {(zmap(lo[2] + CROTCH * H) - lo[2]) / nh:.3f} of height, "
      f"chin {(chin - lo[2]) / H:.3f} -> {(body['chin_z'] - lo[2]) / nh:.3f}")
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
print("DONE", out)
