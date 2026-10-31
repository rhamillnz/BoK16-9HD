"""Locklear's tabard device: a silver eagle stooping onto a mountain summit, on a transparent background.

uv run --with pillow art/characters/locklear/make_emblem.py  ->  art/characters/locklear/emblem_eagle.png
Shapes are in 0-1 units (x right, y down), drawn 4x large and scaled down for smooth edges. Heraldic and
engraved in look: wings raised high and fanned into long blade feathers, head in profile, beak and talons gilt,
over three faceted peaks with snow caps. Pass --preview to also write a copy on the tabard purple.
"""
import math
import os
import random
import sys

from PIL import Image, ImageChops, ImageDraw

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
    """The bird's right wing (our left), displayed heraldically; m mirrors points for the other wing. The flight
    feathers fan in one sweep round a centre under the arm, from the raised wingtip down to the body, with a row of
    shorter coverts over their roots and the arm's leading edge on top."""
    M = lambda pts: [m(p) for p in pts]
    curl = 0.04 if m((0, 0))[0] == 0 else -0.04
    centre, wrist, shoulder = (0.32, 0.27), (0.24, 0.16), (0.43, 0.29)
    fan = []
    for i in range(15):
        u = i / 14
        a = math.radians(-98 - 157 * u)
        r = 0.255 - 0.09 * u ** 1.4
        tip = (centre[0] + r * math.cos(a), centre[1] + r * math.sin(a))
        base = lerp(lerp(wrist, shoulder, u), centre, 0.35)
        fan.append((base, tip, 0.02 + 0.008 * u))
    for base, tip, w in fan:  # flight feathers, each lower one lying over the one above
        b, t = M([base, tip])
        feather(b, t, w, curl=curl)
    for base, tip, w in fan[2:12]:  # coverts: short, over the roots, in two shades
        b, t = M([base, lerp(base, tip, 0.42)])
        feather(b, t, w * 1.2, curl=curl, fill=MID)
    arm = [(0.46, 0.25), (0.41, 0.2), (0.35, 0.16), (0.29, 0.135), (0.24, 0.122), (0.205, 0.132),
           (0.215, 0.152), (0.26, 0.165), (0.31, 0.188), (0.36, 0.218), (0.41, 0.255), (0.45, 0.3)]
    poly(M(arm), MID)
    for row, (start, end) in enumerate((((0.25, 0.128), (0.43, 0.24)), ((0.26, 0.145), (0.43, 0.262)))):
        for k in range(6 - row):  # lesser coverts: two rows of scallops along the arm
            c = M([lerp(start, end, (k + 0.5 * row) / 5.5)])[0]
            box = [(c[0] - 0.017, c[1] - 0.014), (c[0] + 0.017, c[1] + 0.02)]
            d.arc(P(box), 20, 160, fill=SHADE, width=W)
    d.line(P(M([(0.455, 0.25), (0.41, 0.2), (0.35, 0.16), (0.29, 0.135), (0.24, 0.122), (0.205, 0.132)])),
           fill=HI, width=W * 3, joint="curve")


rnd = random.Random(11)


def jag(a, b, levels, rough):
    """A rocky line from a to b by midpoint displacement."""
    pts = [a, b]
    for _ in range(levels):
        out = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            dx, dy = q[0] - p[0], q[1] - p[1]
            n = math.hypot(dx, dy) or 1.0
            off = rnd.uniform(-1, 1) * rough * n
            out += [((p[0] + q[0]) / 2 - dy / n * off, (p[1] + q[1]) / 2 + dx / n * off), q]
        pts = out
        rough *= 0.75
    return pts


def mask(pts):
    mk = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mk).polygon(P(pts), fill=255)
    return mk


def peak(apex, foot_l, foot_r, ridge_foot, snow_y):
    """A rocky peak: broken ridgelines, a lit face and a shadowed face split by a crooked ridge, gullies, and snow
    that runs down them in tongues."""
    left, right = jag(foot_l, apex, 5, 0.09), jag(apex, foot_r, 5, 0.09)
    ridge = jag(apex, ridge_foot, 5, 0.14)
    lit = left + ridge[1:]
    shade = ridge + right[::-1][:-1]
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.polygon(P(lit), fill=MID)
    ld.polygon(P(shade), fill=SHADE)
    snow = [(foot_l[0] - 0.05, 0.0)]
    x, step = foot_l[0] - 0.05, 0.024
    while x < foot_r[0] + 0.05:
        dip = rnd.uniform(0.04, 0.09) if rnd.random() < 0.22 else rnd.uniform(-0.01, 0.01)
        snow.append((x, snow_y + dip))
        x += step
        snow.append((x, snow_y + rnd.uniform(-0.015, 0.0)))
    snow.append((foot_r[0] + 0.05, 0.0))
    sm = mask(snow)
    for face, col in ((lit, HI), (shade, SILVER)):
        layer.paste(Image.new("RGBA", (S, S), col), (0, 0), ImageChops.multiply(mask(face), sm))
    for g in range(2):  # a couple of crooked gullies on each face
        for face_top, face_foot, col in ((lerp(apex, foot_l, 0.3 + 0.25 * g), lerp(foot_l, ridge_foot, 0.35 + 0.3 * g), SHADE),
                                         (lerp(apex, foot_r, 0.35 + 0.25 * g), lerp(ridge_foot, foot_r, 0.4 + 0.3 * g), MID)):
            ld.line(P(jag(face_top, face_foot, 4, 0.22)), fill=col, width=W)
    ld.line(P(ridge), fill=LINE, width=W, joint="curve")
    ld.line(P(left + right[1:] + [foot_l]), fill=LINE, width=W, joint="curve")
    im.alpha_composite(layer)


# Tail first, so the mountain hides its lower end and the legs lie over it.
for x, a in [(-0.07, 0.05), (-0.035, 0.02), (0.0, 0.0), (0.035, -0.02), (0.07, -0.05)]:
    feather((0.5, 0.42), (0.5 + x * 0.8, 0.585), 0.02, curl=a)

# Mountains: two shoulders behind, the main summit in front.
peak((0.235, 0.7), (0.03, 0.95), (0.45, 0.95), (0.29, 0.95), 0.77)
peak((0.775, 0.68), (0.55, 0.95), (0.97, 0.95), (0.81, 0.95), 0.75)
peak((0.5, 0.59), (0.18, 0.95), (0.84, 0.95), (0.55, 0.95), 0.7)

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
