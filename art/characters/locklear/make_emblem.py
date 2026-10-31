"""Locklear's tabard device: a silver eagle stooping onto a mountain summit, on a transparent background.

uv run --with pillow art/characters/locklear/make_emblem.py  ->  art/characters/locklear/emblem_eagle.png
Shapes are in 0-1 units (x right, y down), drawn 4x large and scaled down for smooth edges. Heraldic and
engraved in look: wings raised high and fanned into long blade feathers, head in profile, beak and talons gilt,
over three faceted peaks with snow caps. Pass --preview to also write a copy on the tabard purple.
"""
import math
import os
import sys

from PIL import Image, ImageDraw

S = 4096
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "emblem_eagle.png")
HI, SILVER, MID, SHADE, LINE = (240, 242, 247, 255), (205, 209, 218, 255), (168, 173, 186, 255), (122, 127, 142, 255), (52, 54, 68, 255)
GOLD, GOLD_HI = (196, 158, 74, 255), (236, 205, 120, 255)

im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
W = int(S * 0.0045)


def P(pts):
    return [(x * S, y * S) for x, y in pts]


def mirror(pts):
    return [(1.0 - x, y) for x, y in pts]


def poly(pts, fill, outline=True):
    d.polygon(P(pts), fill=fill)
    if outline:
        d.line(P(pts + pts[:1]), fill=LINE, width=W, joint="curve")


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def blade(base, tip, width, n=24, curl=0.0):
    """A long tapered feather from base to tip: round at the base, pointed at the tip, optionally curved."""
    dx, dy = tip[0] - base[0], tip[1] - base[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        bend = curl * length * math.sin(math.pi * t)
        cx, cy = base[0] + dx * t + nx * bend, base[1] + dy * t + ny * bend
        h = width * min(1.0, (t + 0.02) / 0.18) ** 0.5 * (1.0 - t) ** 0.55
        left.append((cx + nx * h, cy + ny * h))
        right.append((cx - nx * h, cy - ny * h))
    return left + right[::-1]


def feather(base, tip, width, curl=0.0, fill=SILVER):
    poly(blade(base, tip, width, curl=curl), fill)
    # engraved highlight down the spine, nearer the leading edge
    spine = blade(lerp(base, tip, 0.12), lerp(base, tip, 0.92), width * 0.28, curl=curl)
    d.polygon(P(spine), fill=HI)


def wing(m=lambda p: p):
    """The bird's right wing (our left); m mirrors points for the other wing."""
    M = lambda pts: [m(p) for p in pts]
    wrist = (0.25, 0.155)
    # primaries: fanned from the wrist, the outermost sweeping highest
    tips = [(0.2, 0.01), (0.14, 0.02), (0.09, 0.045), (0.05, 0.08), (0.025, 0.125), (0.015, 0.175), (0.025, 0.225), (0.05, 0.27)]
    for i, tip in reversed(list(enumerate(tips))):
        base = (wrist[0] + 0.03 + i * 0.006, wrist[1] + 0.015 + i * 0.012)
        b, t = M([base, tip])
        feather(b, t, 0.019, curl=0.05 if m(( 0, 0))[0] == 0 else -0.05)
    # secondaries: hanging from the arm, shorter toward the body
    for i in range(8):
        t = (i + 0.5) / 8
        base = lerp((0.27, 0.19), (0.43, 0.29), t)
        tip = (base[0] - 0.09 + 0.06 * t, base[1] + 0.2 - 0.07 * t)
        b, tp = M([base, tip])
        feather(b, tp, 0.019, fill=MID if i % 2 else SILVER)
    # coverts: the arm of the wing, leading edge smooth, trailing edge scalloped
    arm = [(0.46, 0.25), (0.40, 0.19), (0.33, 0.135), (0.265, 0.11), (0.215, 0.125), (0.205, 0.15),
           (0.245, 0.175), (0.265, 0.205), (0.29, 0.2), (0.31, 0.235), (0.335, 0.225), (0.355, 0.26),
           (0.38, 0.25), (0.40, 0.285), (0.425, 0.275), (0.45, 0.31)]
    poly(M(arm), SILVER)
    for a, b, c in [((0.255, 0.135), (0.29, 0.165), (0.33, 0.17)), ((0.30, 0.15), (0.34, 0.19), (0.38, 0.2)),
                    ((0.35, 0.18), (0.39, 0.22), (0.43, 0.24))]:
        d.line(P(M([a, b, c])), fill=SHADE, width=W, joint="curve")
    d.line(P(M([(0.44, 0.235), (0.38, 0.175), (0.31, 0.13), (0.24, 0.12)])), fill=HI, width=W * 2, joint="curve")


def peak(apex, foot_l, foot_r, ridge_x, snow):
    """A faceted peak: lit left face, shaded right face, and a snow cap with a jagged lower edge."""
    base_y = foot_l[1]
    ridge = (ridge_x, base_y)
    poly([foot_l, apex, ridge], MID)
    poly([apex, foot_r, ridge], SHADE)
    sl, sr = lerp(apex, foot_l, snow), lerp(apex, foot_r, snow * 0.8)
    rs = lerp(apex, ridge, snow * 1.05)
    cap_l = [apex, sl, lerp(sl, rs, 0.3), (lerp(sl, rs, 0.45)[0], lerp(sl, rs, 0.45)[1] - 0.025),
             lerp(sl, rs, 0.7), (lerp(sl, rs, 0.85)[0], lerp(sl, rs, 0.85)[1] + 0.02), rs]
    cap_r = [apex, rs, (lerp(rs, sr, 0.4)[0], lerp(rs, sr, 0.4)[1] - 0.02), lerp(rs, sr, 0.6), sr]
    poly(cap_l, HI)
    poly(cap_r, SILVER)


# Tail first, so the mountain hides its lower end and the legs lie over it.
for x, a in [(-0.07, 0.05), (-0.035, 0.02), (0.0, 0.0), (0.035, -0.02), (0.07, -0.05)]:
    feather((0.5, 0.42), (0.5 + x * 0.8, 0.585), 0.02, curl=a)

# Mountains: two shoulders behind, the main summit in front.
peak((0.245, 0.69), (0.04, 0.95), (0.44, 0.95), 0.27, 0.32)
peak((0.765, 0.67), (0.56, 0.95), (0.96, 0.95), 0.79, 0.32)
peak((0.5, 0.585), (0.2, 0.95), (0.82, 0.95), 0.53, 0.3)

wing()
wing(lambda p: (1.0 - p[0], p[1]))

# Legs: feathered thighs, scaled shanks and open gilt talons gripping the summit.
for side in (-1, 1):
    X = lambda x: 0.5 + side * (x - 0.5)
    thigh = [(X(0.475), 0.4), (X(0.43), 0.45), (X(0.44), 0.5), (X(0.455), 0.53), (X(0.47), 0.51), (X(0.49), 0.44)]
    poly(thigh, MID)
    poly([(X(0.452), 0.52), (X(0.447), 0.575), (X(0.462), 0.578), (X(0.468), 0.52)], GOLD)
    for tx, ty in [(0.415, 0.59), (0.435, 0.605), (0.46, 0.606), (0.475, 0.594)]:
        claw = [(X(0.454), 0.57), (X(tx), ty), (X(tx + side * 0.0 + (0.004 if side > 0 else -0.004)), ty + 0.012),
                (X(0.462), 0.58)]
        poly(claw, GOLD)

# Body: a breast of layered feathers, then the head in profile looking to the bird's right (our left).
body = []
for i in range(40):  # a breast that swells below the shoulders and narrows to the tail
    a = 2 * math.pi * i / 40
    y = 0.335 - 0.13 * math.cos(a)
    half = 0.062 * math.sin(a) * (1.0 - 0.35 * max(0.0, (y - 0.33) / 0.13))
    body.append((0.5 + half, y))
poly(body, SILVER)
for row, y in enumerate((0.27, 0.305, 0.34, 0.375, 0.41)):  # breast feathers as small chevrons
    xs = [0.5 + k * 0.026 - (row % 2) * 0.013 for k in range(-2, 3)]
    for x in xs:
        if abs(x - 0.5) < 0.045 - max(0, y - 0.36) * 0.4:
            d.line(P([(x - 0.012, y - 0.008), (x, y + 0.006), (x + 0.012, y - 0.008)]), fill=SHADE, width=W, joint="curve")
ruff = [(0.455, 0.235), (0.47, 0.215), (0.462, 0.245), (0.485, 0.225), (0.48, 0.255), (0.5, 0.232), (0.505, 0.26),
        (0.52, 0.235), (0.53, 0.258), (0.545, 0.235)]
head = [(0.545, 0.235), (0.548, 0.19), (0.535, 0.155), (0.505, 0.135), (0.47, 0.14), (0.45, 0.155), (0.445, 0.18),
        (0.455, 0.235)]
poly(head, SILVER)
d.line(P([(0.455, 0.235), (0.475, 0.225), (0.5, 0.232), (0.525, 0.224), (0.545, 0.235)]), fill=SHADE, width=W, joint="curve")
beak = [(0.452, 0.152), (0.42, 0.153), (0.398, 0.165), (0.388, 0.185), (0.392, 0.202), (0.402, 0.19), (0.418, 0.183),
        (0.445, 0.187), (0.458, 0.18)]
poly(beak, GOLD)
d.line(P([(0.42, 0.153), (0.405, 0.17), (0.398, 0.19)]), fill=GOLD_HI, width=W)
d.line(P([(0.448, 0.168), (0.42, 0.172)]), fill=LINE, width=W)  # gape
d.line(P([(0.455, 0.15), (0.48, 0.147), (0.5, 0.155)]), fill=LINE, width=W * 2, joint="curve")  # fierce brow
d.ellipse(P([(0.465, 0.155), (0.481, 0.171)]), fill=GOLD, outline=LINE, width=W)
d.ellipse(P([(0.47, 0.159), (0.478, 0.167)]), fill=LINE)
d.line(P([(0.5, 0.165), (0.525, 0.19), (0.53, 0.22)]), fill=MID, width=W, joint="curve")  # nape

small = im.resize((1024, 1024), Image.LANCZOS)
small.save(OUT)
print("wrote", OUT)
if "--preview" in sys.argv:
    bg = Image.new("RGBA", small.size, (60, 22, 96, 255))
    bg.alpha_composite(small)
    bg.save(sys.argv[sys.argv.index("--preview") + 1])
