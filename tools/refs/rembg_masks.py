"""Replace split_sheet masks with background-removal masks (for sheets whose backdrop is not plain: fog, ground).

Run with the Hunyuan3D venv: python rembg_masks.py <views dir> body_front body_back ...
"""
import sys
from pathlib import Path
sys.path.insert(0, "C:/Users/user/ml/Hunyuan3D-2")
from PIL import Image
from hy3dgen.rembg import BackgroundRemover

d = Path(sys.argv[1])
rm = BackgroundRemover()
for name in sys.argv[2:]:
    im = Image.open(d / f"{name}.png").convert("RGB")
    out = rm(im)
    a = out.split()[-1].point(lambda v: 255 if v > 127 else 0)
    a.save(d / f"{name}_mask.png")
    print(name, "mask saved")
