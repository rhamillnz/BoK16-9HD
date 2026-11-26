# Run with the Hunyuan3D-2 venv: python isolate_grey.py <picture> <out.png>
"""Cut a figure out onto flat grey (no floor shadow), centred on a square canvas with a 10% margin."""
import sys
sys.path.insert(0, "C:/Users/user/ml/Hunyuan3D-2")
from PIL import Image, ImageFilter
from hy3dgen.rembg import BackgroundRemover
src, dst = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB")
a = BackgroundRemover()(im).split()[-1]
a = a.point(lambda v: 0 if v < 40 else (255 if v > 215 else v)).filter(ImageFilter.GaussianBlur(0.8))
bb = a.point(lambda v: 255 if v > 128 else 0).getbbox(); print("figure box", bb)
fig = im.crop(bb); m = a.crop(bb)
side = round(max(fig.size) / 0.8)
can = Image.new("RGB", (side, side), (128, 128, 128))
can.paste(fig, ((side - fig.width) // 2, (side - fig.height) // 2), m)
if side > 4096: can = can.resize((4096, 4096), Image.LANCZOS)
can.save(dst); print(dst, can.size)
