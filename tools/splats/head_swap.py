"""Put a detailed head splat onto a full-body splat, in place of the body's own (blurry) head.

Both splats must face the same way (TripoSplat's are: +x forward, y down). The head splat is scaled so its
hair-top-to-chin height matches the body's, moved so the nose tips coincide, and kept down to the collar; the
body loses everything above its neck.

Run with ComfyUI's Python (it uses ComfyUI's splat readers, writers and renderer):
  C:\\ComfyUI\\venv\\Scripts\\python.exe tools/splats/head_swap.py <body.ply> <head.ply> <out stem>
      --body-top -0.488 --body-chin -0.365 --body-nose -0.400 --body-cut -0.337
      --head-top -0.445 --head-chin 0.100 --head-nose -0.050 --head-keep -0.333 [--frames 8]
Heights are y values (y points down); --head-keep is in the body's frame, after the transform. Cut the body at its
collar, not under the chin: the body's own neck is thicker than the new one and shows as a double chin and a
second head behind. The new head brings its own neck and collar down to just past the cut. Writes
<out>.ply, <out>.spz and <out>_turntable.png.
"""

import argparse
import os
import sys

import numpy as np

COMFY = r"C:\ComfyUI"
sys.path.insert(0, COMFY)
os.chdir(COMFY)
sys.argv_saved = sys.argv
sys.argv = [sys.argv[0]]  # ComfyUI's modules parse the command line on import
import torch  # noqa: E402
from comfy_extras import nodes_gaussian_splat as gs  # noqa: E402
from comfy_api.latest import Types  # noqa: E402

sys.argv = sys.argv_saved


def nose_tip(xyz, op, y, band=0.006):
    """(x, z) of the most forward visible point near height y (the nose tip): median of the front 0.5%."""
    m = (np.abs(xyz[:, 1] - y) < band) & (op > 0.3)
    s = xyz[m]
    front = s[s[:, 0] >= np.percentile(s[:, 0], 99.5)]
    return float(np.median(front[:, 0])), float(np.median(front[:, 2]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("body")
    ap.add_argument("head")
    ap.add_argument("out")
    for k in ("body-top", "body-chin", "body-nose", "body-cut", "head-top", "head-chin", "head-nose", "head-keep"):
        ap.add_argument("--" + k, type=float, required=True)
    ap.add_argument("--frames", type=int, default=8)
    a = ap.parse_args()

    bx, bs, br, bo, bsh = gs._parse_ply_gaussian(open(a.body, "rb").read())
    hx, hs, hr, ho, hsh = gs._parse_ply_gaussian(open(a.head, "rb").read())

    s = (a.body_chin - a.body_top) / (a.head_chin - a.head_top)
    bnx, bnz = nose_tip(bx, bo, a.body_nose)
    hnx, hnz = nose_tip(hx, ho, a.head_nose)
    off = np.array([bnx, a.body_nose, bnz]) - s * np.array([hnx, a.head_nose, hnz])
    hx = hx * s + off
    hs = hs * s
    print(f"scale {s:.4f}, offset {off.round(4)}, body nose ({bnx:.3f}, {bnz:.3f}), head nose ({hnx:.3f}, {hnz:.3f})")

    keep_b = bx[:, 1] >= a.body_cut
    keep_h = hx[:, 1] < a.head_keep
    print(f"body keeps {keep_b.sum()} of {len(bx)}, head keeps {keep_h.sum()} of {len(hx)}")
    k = max(bsh.shape[1], hsh.shape[1])
    pad = lambda sh: np.concatenate([sh, np.zeros((sh.shape[0], k - sh.shape[1], 3), np.float32)], 1)
    xyz = np.concatenate([bx[keep_b], hx[keep_h]])
    scale = np.concatenate([bs[keep_b], hs[keep_h]])
    rot = np.concatenate([br[keep_b], hr[keep_h]])
    op = np.concatenate([bo[keep_b], ho[keep_h]])
    sh = np.concatenate([pad(bsh[keep_b]), pad(hsh[keep_h])])

    t = lambda x: torch.from_numpy(np.ascontiguousarray(x)).float()
    args = (t(xyz), t(scale), t(rot), t(op).reshape(-1, 1), t(sh))
    open(a.out + ".ply", "wb").write(gs._gaussian_ply_bytes(*args))
    open(a.out + ".spz", "wb").write(gs._gaussian_spz_bytes(*args))

    splat = Types.SPLAT(t(xyz)[None], t(scale)[None], t(rot)[None], t(op).reshape(1, -1, 1), t(sh)[None])
    res = gs.RenderSplat.execute(splat=splat, width=768, height=768, frames=a.frames, splat_scale=1.0, sharpen=2.0,
                                 headlight_shading=0.0, opacity_threshold=0.0, render_style="color",
                                 background="#848484")
    frames = res.args[0] if hasattr(res, "args") else res[0]
    from PIL import Image

    imgs = [Image.fromarray((f.cpu().numpy() * 255).clip(0, 255).astype(np.uint8)) for f in frames]
    sheet = Image.new("RGB", (768 * len(imgs) // 2, 768 * 2))
    for i, im in enumerate(imgs):
        sheet.paste(im, ((i % (len(imgs) // 2)) * 768, (i // (len(imgs) // 2)) * 768))
    sheet.save(a.out + "_turntable.png")
    print(a.out + ".ply", a.out + ".spz", a.out + "_turntable.png")


if __name__ == "__main__":
    main()
