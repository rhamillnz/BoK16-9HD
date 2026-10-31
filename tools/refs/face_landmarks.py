"""Find the 478 MediaPipe face-mesh landmarks in a front-facing photo or render.

uv run -p 3.12 --with mediapipe==0.10.14 --with pillow python -I face_landmarks.py image.png out.json [--overlay out.png]

out.json: {"size": [w, h], "points": [[x_px, y_px, z_rel], ...], "oval": [indices of the face outline],
           "groups": {"lips": [...], "left_eye": [...], ...}}
"""
import sys, json
import numpy as np
import mediapipe as mp
from PIL import Image, ImageDraw

img_p, out_p = sys.argv[1], sys.argv[2]
im = Image.open(img_p).convert("RGB")
w, h = im.size
fm = mp.solutions.face_mesh
with fm.FaceMesh(static_image_mode=True, refine_landmarks=True, max_num_faces=1) as m:
    r = m.process(np.asarray(im))
if not r.multi_face_landmarks:
    sys.exit("no face found in " + img_p)
lm = r.multi_face_landmarks[0].landmark
pts = [[p.x * w, p.y * h, p.z * w] for p in lm]

def idx(conns):
    return sorted({i for c in conns for i in c})

groups = {k: idx(getattr(fm, "FACEMESH_" + k.upper())) for k in
          ("lips", "left_eye", "right_eye", "left_eyebrow", "right_eyebrow", "face_oval", "nose", "left_iris", "right_iris")
          if hasattr(fm, "FACEMESH_" + k.upper())}
json.dump({"size": [w, h], "points": pts, "oval": groups["face_oval"], "groups": groups}, open(out_p, "w"))
print(f"{len(pts)} landmarks -> {out_p}")
if "--overlay" in sys.argv:
    d = ImageDraw.Draw(im)
    for x, y, _ in pts:
        d.ellipse((x - 1.5, y - 1.5, x + 1.5, y + 1.5), fill=(0, 255, 0))
    for i in groups["face_oval"]:
        x, y, _ = pts[i]
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(255, 0, 0))
    im.save(sys.argv[sys.argv.index("--overlay") + 1])
