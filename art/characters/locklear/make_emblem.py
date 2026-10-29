"""Locklear's tabard device: a silver eagle soaring over a mountain peak, on a transparent background.

uv run --with pillow art/characters/locklear/make_emblem.py  ->  art/characters/locklear/emblem_eagle.png
Shapes are in 0-1 units (x right, y down), drawn 4x large and scaled down for smooth edges.
"""
import os

from PIL import Image, ImageDraw

S = 4096
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "emblem_eagle.png")
SILVER, SHADE, LINE = (214, 217, 224, 255), (150, 155, 166, 255), (92, 96, 108, 255)


def P(pts):
    return [(x * S, y * S) for x, y in pts]


def mirror(pts):
    return [(1.0 - x, y) for x, y in pts]


im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
w = int(S * 0.006)

# Mountain: a main peak with two shoulders, a snow line, and ridge lines.
mountain = [(0.1, 0.93), (0.31, 0.66), (0.4, 0.73), (0.55, 0.5), (0.69, 0.69), (0.76, 0.63), (0.92, 0.93)]
d.polygon(P(mountain), fill=SILVER, outline=LINE, width=w)
d.polygon(P([(0.55, 0.5), (0.61, 0.585), (0.585, 0.575), (0.56, 0.6), (0.535, 0.57), (0.5, 0.585)]), fill=(240, 242, 246, 255))
for a, b in [((0.55, 0.5), (0.5, 0.93)), ((0.55, 0.5), (0.63, 0.8)), ((0.31, 0.66), (0.27, 0.93)),
             ((0.76, 0.63), (0.8, 0.93)), ((0.4, 0.73), (0.43, 0.85))]:
    d.line(P([a, b]), fill=SHADE, width=w)
d.polygon(P(mountain), outline=LINE, width=w)

# Eagle: wings spread in a shallow V, primaries fingered, head turned to its right (our left), tail fanned.
wing = [(0.47, 0.245), (0.36, 0.2), (0.24, 0.155), (0.07, 0.115),
        (0.11, 0.16), (0.06, 0.18), (0.13, 0.2), (0.09, 0.235), (0.18, 0.24), (0.15, 0.275),
        (0.25, 0.27), (0.24, 0.31), (0.33, 0.3), (0.34, 0.335), (0.46, 0.33)]
for pts in (wing, mirror(wing)):
    d.polygon(P(pts), fill=SILVER, outline=LINE, width=w)
    # feather lines from the shoulder toward each finger
    sh = pts[0]
    for tip in pts[4:13:2]:
        mid = ((sh[0] * 0.35 + tip[0] * 0.65), (sh[1] * 0.35 + tip[1] * 0.65))
        d.line(P([mid, tip]), fill=SHADE, width=w)
    d.line(P([pts[1], pts[3]]), fill=SHADE, width=w)
tail = [(0.465, 0.37), (0.42, 0.47), (0.46, 0.455), (0.5, 0.49), (0.54, 0.455), (0.58, 0.47), (0.535, 0.37)]
d.polygon(P(tail), fill=SILVER, outline=LINE, width=w)
for x in (0.46, 0.5, 0.54):
    d.line(P([(0.5, 0.39), (x, 0.47)]), fill=SHADE, width=w)
d.ellipse(P([(0.452, 0.2), (0.548, 0.405)]), fill=SILVER, outline=LINE, width=w)  # body
d.ellipse(P([(0.457, 0.135), (0.543, 0.215)]), fill=SILVER, outline=LINE, width=w)  # head
d.polygon(P([(0.462, 0.152), (0.425, 0.158), (0.405, 0.172), (0.402, 0.196), (0.418, 0.184), (0.45, 0.188), (0.468, 0.182)]),
          fill=SILVER, outline=LINE, width=w)  # hooked beak
d.line(P([(0.462, 0.152), (0.505, 0.155)]), fill=LINE, width=w * 2)  # heavy brow
d.ellipse(P([(0.472, 0.158), (0.486, 0.172)]), fill=LINE)  # eye
for y in (0.27, 0.31, 0.35):  # breast feathers
    d.arc(P([(0.47, y - 0.02), (0.53, y + 0.02)]), 20, 160, fill=SHADE, width=w)

im.resize((1024, 1024), Image.LANCZOS).save(OUT)
print("wrote", OUT)
