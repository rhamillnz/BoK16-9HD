"""Texture a Hunyuan3D mesh with Hunyuan3D-2's own paint model, from one picture.

Run with Hunyuan3D-2's venv (C:/Users/user/ml/Hunyuan3D-2/.venv), which has the pure-PyTorch rasterizer shim
(C:/Users/user/ml/torch_raster) on its path in place of the compiled CUDA kernel:

    python hy_paint.py <mesh.glb> <image.png> <mask.png> <out.glb> [--faces 40000]

The paint model sees only the front picture and invents the other sides itself, so they stay consistent with each
other (unlike projecting several Gemini views that disagree). The mesh is cleaned and cut down to --faces first.
"""
import sys, os, time
import numpy as np
import trimesh
from PIL import Image

sys.path.insert(0, "C:/Users/user/ml/Hunyuan3D-2")
from hy3dgen.shapegen import FaceReducer, FloaterRemover, DegenerateFaceRemover  # noqa: E402
from hy3dgen.texgen import Hunyuan3DPaintPipeline  # noqa: E402

mesh_p, img_p, mask_p, out_p = sys.argv[1:5]
faces = int(sys.argv[sys.argv.index("--faces") + 1]) if "--faces" in sys.argv else 40000

rgb = np.array(Image.open(img_p).convert("RGB"))
a = np.array(Image.open(mask_p).convert("L"))
img = Image.fromarray(np.dstack([rgb, a]), "RGBA")

t = time.time()
mesh = trimesh.load(mesh_p, force="mesh")
mesh = FloaterRemover()(mesh)
mesh = DegenerateFaceRemover()(mesh)
mesh = FaceReducer()(mesh, max_facenum=faces)
print(f"mesh {len(mesh.faces)} faces ({time.time() - t:.0f}s)", flush=True)

pipe = Hunyuan3DPaintPipeline.from_pretrained("tencent/Hunyuan3D-2", subfolder="hunyuan3d-paint-v2-0-turbo")
pipe.enable_model_cpu_offload()  # 16 GB card
t = time.time()
out = pipe(mesh, image=img)
print(f"painted ({time.time() - t:.0f}s)", flush=True)
os.makedirs(os.path.dirname(os.path.abspath(out_p)), exist_ok=True)
out.export(out_p)
print("DONE", out_p)
