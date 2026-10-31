"""Make a 3D mesh from turnaround views with Hunyuan3D-2mv (shape only).

Run with the Hunyuan3D-2 venv (C:/Users/user/ml/Hunyuan3D-2/.venv):
  python hunyuan_mv.py out.glb --front f.png --right r.png [--left l.png] [--back b.png]
    [--mirror-right-to-left] [--steps 50] [--octree 380] [--seed 12345]

Each view is an RGB crop with a matching *_mask.png next to it (from split_sheet.py);
the mask becomes the alpha channel. Hunyuan's "left" view looks at the object from
its left with the face pointing to image-left; a profile facing image-right is a
"right" view. --mirror-right-to-left fills a missing left view with the mirrored right.
"""
import sys, time, argparse
from pathlib import Path
sys.path.insert(0, "C:/Users/user/ml/Hunyuan3D-2")
import torch
from PIL import Image, ImageOps

ap = argparse.ArgumentParser()
ap.add_argument("out")
for k in ("front", "left", "back", "right"):
    ap.add_argument("--" + k)
ap.add_argument("--mirror-right-to-left", action="store_true")
ap.add_argument("--steps", type=int, default=50)
ap.add_argument("--octree", type=int, default=380)
ap.add_argument("--seed", type=int, default=12345)
ap.add_argument("--subfolder", default="hunyuan3d-dit-v2-mv")
a = ap.parse_args()

def rgba(path):
    p = Path(path)
    im = Image.open(p).convert("RGB")
    m = p.with_name(p.stem + "_mask.png")
    alpha = Image.open(m).convert("L") if m.exists() else Image.new("L", im.size, 255)
    im.putalpha(alpha)
    return im

views = {k: rgba(getattr(a, k)) for k in ("front", "left", "back", "right") if getattr(a, k)}
if a.mirror_right_to_left and "right" in views and "left" not in views:
    views["left"] = ImageOps.mirror(views["right"])
print("views:", sorted(views))

from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline
pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(
    "tencent/Hunyuan3D-2mv", subfolder=a.subfolder, variant="fp16")
t = time.time()
mesh = pipe(image=views, num_inference_steps=a.steps, octree_resolution=a.octree,
            num_chunks=20000, generator=torch.manual_seed(a.seed), output_type="trimesh")[0]
print(f"generated in {time.time()-t:.0f}s: {len(mesh.vertices)} verts")
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
mesh.export(a.out)
print("wrote", a.out)
