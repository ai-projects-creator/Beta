"""One cut-paper illustration per blog post. Claude composes the scene: it picks a mood and props and can draw a prop of
its own from flat shapes. This file does the drawing, so a picture can't contain text, logos, brands or real people."""
from __future__ import annotations

import math
import random
import struct
import zlib
from typing import Literal

from pydantic import BaseModel

W, H = 1200, 630
INK, PAPER, BOX, BOXD = "#1c1a17", "#f6f1e6", "#c99a62", "#a97a45"
COLORS = {"red": "#d8432b", "blue": "#2b50d8", "green": "#1e8a5b", "yellow": "#ffd23f", "orange": "#e58a2d", "pink": "#f09bb8",
          "teal": "#1f7f8c", "purple": "#6b4fa3", "ink": INK, "paper": PAPER, "cardboard": BOX, "dark cardboard": BOXD,
          "gray": "#8b857a", "night": "#23264a", "white": "#ffffff"}
Color = Literal["red", "blue", "green", "yellow", "orange", "pink", "teal", "purple", "ink", "paper", "cardboard",
                "dark cardboard", "gray", "night", "white"]
Background = Literal["red", "blue", "green", "yellow", "orange", "pink", "teal", "purple", "night"]
PropName = Literal["newspapers", "magnifier", "wrench", "clock", "moon", "stars", "coins", "stop", "tree", "gift", "monkey", "laptop",
                   "scales", "target", "coffee", "blueprint", "gears", "sieve", "trophy", "bandage", "ticket", "mountain",
                   "plant", "hourglass", "shredder", "door", "fishing", "umbrella", "ladder", "balloon"]


class Prop(BaseModel):
    name: PropName
    x: int          # centre, 0 to 1200
    y: int          # centre, 0 to 630
    size: float     # 1 is about 200 by 200
    tilt: int       # degrees


class Shape(BaseModel):
    color: Color
    points: list[list[int]]   # corners as [x, y] on the 1200 by 630 picture


class Picture(BaseModel):
    background: Background
    mood: Literal["happy", "sad", "smug", "worried", "sleepy"]
    arms: Literal["down", "up", "one up"]
    robot_x: int
    robot_size: float             # 0.8 to 1.3
    hat: bool                     # a red winter hat, only in late December
    props: list[Prop]
    extra_shapes: list[Shape]     # one prop of its own, built from flat shapes; may be empty
    alt: str                      # one sentence describing the picture for people who can't see it


class Pen:
    def __init__(self, seed: str):
        self.r, self.out, self.bg = random.Random(seed), [], ""

    def fill(self, col: str) -> str:
        """The colour, or a darker shade of it where it would vanish against the background."""
        c = COLORS.get(col, col)
        return "#" + "".join(f"{int(int(c[i:i + 2], 16) * .72):02x}" for i in (1, 3, 5)) if c == self.bg else c

    def cut(self, pts, col, j=2.5, sh=7.0):
        q = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            n = max(1, round(math.dist(a, b) / 120))
            q += [(a[0] + (b[0] - a[0]) * k / n + self.r.uniform(-j, j), a[1] + (b[1] - a[1]) * k / n + self.r.uniform(-j, j)) for k in range(n)]
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in q)
        if sh:
            self.out.append(f'<polygon points="{p}" transform="translate({sh} {sh * 1.3:.1f})" fill="#140c05" fill-opacity=".25"/>')
        self.out.append(f'<polygon points="{p}" fill="{self.fill(col)}"/>')

    def rect(self, x, y, w, h, col, **k):
        self.cut([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], col, **k)

    def disc(self, x, y, r, col, ry=None, **k):
        n = 22
        self.cut([(x + math.cos(i / n * math.tau) * r, y + math.sin(i / n * math.tau) * (ry or r)) for i in range(n)], col, **{"j": r * .015, **k})

    def line(self, d, w=11, col=INK):
        self.out.append(f'<path d="{d}" fill="none" stroke="{self.fill(col)}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')

    def at(self, x, y, size, tilt, draw):
        self.out.append(f'<g transform="translate({x} {y}) rotate({tilt}) scale({size})">')
        draw()
        self.out.append("</g>")


def _robot(p: Pen, q: Picture):
    def arm(sx, deg):
        def d():
            p.rect(-22, 0, 44, 165, BOXD)
            p.disc(0, 172, 34, PAPER)
        p.at(sx * 135, 70, 1, deg, d)
    up = {"down": (18, -18), "up": (145, -145), "one up": (18, -145)}[q.arms]
    arm(-1, up[0])
    arm(1, up[1])
    p.rect(-140, 20, 280, 290, BOX, j=4)
    p.rect(-95, 75, 190, 150, PAPER, sh=4)
    for i in range(5):
        p.out.append(f'<rect x="-75" y="{100 + i * 24}" width="{120 if i % 2 else 150}" height="9" fill="#8b857a"/>')

    def head():
        p.rect(-7, -320, 14, 80, INK, sh=4, j=1)
        p.disc(0, -325, 23, "yellow" if q.background == "red" else "red", sh=4)
        p.rect(-180, -250, 360, 270, BOX, j=4)
        p.rect(-180, -250, 360, 34, BOXD, sh=0)
        look = {"happy": (.2, -.3), "sad": (0, .8), "smug": (.6, 0), "worried": (-.6, -.2), "sleepy": (0, 0)}[q.mood]
        for e in (-1, 1):
            if q.mood == "sleepy":
                p.line(f"M{e * 78 - 46} -122 q46 34 92 0")
                continue
            p.disc(e * 78, -125, 54, "white", sh=4)
            p.disc(e * 78 + look[0] * 22, -125 + look[1] * 22, 23, INK, sh=0)
            brow = {"sad": 17, "worried": 14, "smug": -16}.get(q.mood)
            if brow:
                p.at(e * 78, -197, 1, e * brow, lambda: p.rect(-50, -9, 100, 17, INK, sh=0))
        m = {"happy": 1, "sad": -1, "smug": .7, "worried": -.55, "sleepy": .15}[q.mood]
        p.line(f"M-62 {-28 - m * 10} Q0 {-28 + m * 48} 62 {-28 - m * 10}", 13)
        if q.hat:
            p.cut([(-170, -235), (165, -235), (215, -385), (60, -430)], "red")
            p.rect(-190, -262, 380, 50, "white")
            p.disc(222, -380, 34, "white")
    p.at(0, 0, 1, {"worried": -4, "smug": 4, "sleepy": 6}.get(q.mood, 0), head)


def _prop(p: Pen, name: str):
    r, d, c = p.rect, p.disc, p.cut
    if name == "newspapers":
        for i, (x, a) in enumerate(((6, 0), (-10, 1), (8, 0), (-4, 1))):
            r(-105 + x, 62 - i * 36, 210, 32, "paper" if a == 0 else "white")
            p.line(f"M{-85 + x} {78 - i * 36} h{120 + i * 12}", 6, "gray")
        c([(-90, -52), (80, -78), (104, -58), (-66, -30)], "paper")
    elif name == "magnifier":
        p.at(0, 0, 1, -45, lambda: r(-15, 55, 30, 110, BOXD))
        d(-14, -24, 78, INK)
        d(-14, -24, 58, "#cfe6ea", sh=0)
        p.line("M-46 -40 q14 -30 44 -30", 9, "white")
    elif name == "wrench":
        r(-19, -45, 38, 160, "gray")
        c([(-55, -115), (-22, -115), (-22, -70), (22, -70), (22, -115), (55, -115), (55, -52), (22, -22), (-22, -22), (-55, -52)], "gray")
    elif name == "clock":
        d(0, 0, 98, INK)
        d(0, 0, 80, PAPER, sh=0)
        for i in range(12):
            a = i / 12 * math.tau
            p.line(f"M{math.cos(a) * 66:.0f} {math.sin(a) * 66:.0f} L{math.cos(a) * 72:.0f} {math.sin(a) * 72:.0f}", 7)
        p.line("M0 0 V-46 M0 0 L34 20", 11, "red")
    elif name == "moon":
        a = [(math.cos(t / 14 * math.pi + math.pi / 2) * 95, math.sin(t / 14 * math.pi + math.pi / 2) * 95) for t in range(15)]
        b = [(math.cos(t / 14 * math.pi + math.pi / 2) * 42, math.sin(t / 14 * math.pi + math.pi / 2) * 95) for t in range(13, 0, -1)]
        c([(x + 20, y) for x, y in a + b], "yellow", j=1)
    elif name == "stars":
        for x, y, s in ((-70, -40, 34), (30, -80, 24), (75, 20, 38), (-25, 60, 26)):
            c([(x + math.cos(i / 10 * math.tau - math.pi / 2) * (s if i % 2 == 0 else s * .42),
                y + math.sin(i / 10 * math.tau - math.pi / 2) * (s if i % 2 == 0 else s * .42)) for i in range(10)], "yellow", j=1, sh=4)
    elif name == "coins":
        for x, n in ((-58, 3), (8, 5), (72, 2)):
            for i in range(n):
                d(x, 80 - i * 24, 38, "orange", ry=17, sh=4)
                d(x, 75 - i * 24, 38, "yellow", ry=17, sh=0)
    elif name == "stop":
        r(-9, 20, 18, 120, "gray")
        for s, col in ((92, "white"), (80, "red")):
            c([(math.cos((i + .5) / 8 * math.tau) * s, -30 + math.sin((i + .5) / 8 * math.tau) * s) for i in range(8)], col, j=1, sh=7 if s > 90 else 0)
        r(-46, -43, 92, 24, "white", sh=0)
    elif name == "tree":
        r(-16, 80, 32, 40, BOXD)
        for y, w in ((95, 105), (35, 84), (-22, 60)):
            c([(-w, y), (w, y), (0, y - 95)], "green")
        for x, y, col in ((-42, 72, "red"), (30, 60, "yellow"), (-12, 12, "pink"), (26, 2, "red"), (0, -48, "orange")):
            d(x, y, 11, col, sh=3)
        d(0, -118, 16, "yellow", sh=3)
    elif name == "gift":
        r(-85, -30, 170, 125, "red")
        r(-98, -62, 196, 42, "pink")
        r(-17, -62, 34, 157, "yellow", sh=0)
        c([(0, -62), (-62, -108), (-78, -66)], "yellow")
        c([(0, -62), (62, -108), (78, -66)], "yellow")
    elif name == "monkey":
        r(-52, 40, 104, 90, BOXD)
        for e in (-1, 1):
            d(e * 80, -34, 30, BOXD)
            d(e * 80, -34, 17, "pink", sh=0)
        d(0, -30, 78, BOXD)
        d(-24, -44, 30, "#eac79a", sh=0)
        d(24, -44, 30, "#eac79a", sh=0)
        d(0, 0, 50, "#eac79a", ry=36, sh=0)
        for e in (-1, 1):
            d(e * 25, -42, 10, INK, sh=0)
        p.line("M-24 4 q24 22 48 0", 7)
    elif name == "laptop":
        r(-95, -80, 190, 130, INK)
        r(-81, -67, 162, 104, "teal", sh=0)
        p.line("M-62 10 h60 M-62 -14 h96 M-62 -38 h40", 8, "white")
        c([(-95, 52), (95, 52), (122, 84), (-122, 84)], "gray")
    elif name == "scales":
        r(-8, -95, 16, 175, INK)
        r(-62, 76, 124, 22, INK)
        p.line("M-92 -62 L92 -90", 11)
        for x, y, col in ((-92, -62, "yellow"), (92, -90, "pink")):
            p.line(f"M{x} {y} l-32 72 M{x} {y} l32 72", 5)
            c([(x - 44, y + 72), (x + 44, y + 72), (x + 26, y + 98), (x - 26, y + 98)], col)
    elif name == "target":
        for s, col in ((98, "red"), (74, "white"), (50, "red"), (25, "white")):
            d(0, 0, s, col, sh=7 if s > 90 else 0)
        p.line("M60 -44 L128 -92", 10)
        c([(118, -104), (150, -118), (138, -84)], "blue", sh=3)
    elif name == "coffee":
        p.line("M52 -12 q58 6 40 48 q-12 22 -46 16", 15, "white")
        c([(-66, -42), (62, -42), (50, 82), (-52, 82)], "white")
        r(-59, -30, 114, 14, BOXD, sh=0)
        p.line("M-26 -64 q-14 -20 0 -38 M16 -64 q-14 -20 0 -38", 8, "white")
    elif name == "blueprint":
        r(-115, -80, 230, 160, "blue")
        p.line("M-85 45 h60 v-70 h70 v40 h40 M-85 -50 h45", 6, "white")
        p.out.append('<circle cx="62" cy="-38" r="22" fill="none" stroke="#fff" stroke-width="6"/>')
        d(-115, 0, 15, PAPER, ry=84, sh=3)
    elif name == "gears":
        for x, y, s, col in ((-34, 18, 66, "gray"), (58, -52, 46, "orange")):
            c([(x + math.cos(i / 32 * math.tau) * (s if i % 4 < 2 else s * .76), y + math.sin(i / 32 * math.tau) * (s if i % 4 < 2 else s * .76)) for i in range(32)], col, j=1)
            d(x, y, s * .3, INK, sh=0)
    elif name == "sieve":
        for i, (x, y) in enumerate(((-55, -82), (0, -104), (52, -78), (-18, -62))):
            p.at(x, y, 1, i * 23 - 30, lambda: r(-28, -17, 56, 34, PAPER, sh=3))
        c([(-105, -40), (105, -40), (62, 45), (-62, 45)], "gray")
        for x in range(-50, 60, 25):
            d(x, 20, 6, INK, sh=0)
        r(-116, -52, 232, 22, INK)
        p.at(8, 98, 1, 12, lambda: r(-28, -17, 56, 34, "yellow", sh=3))
    elif name == "trophy":
        p.line("M-55 -70 q-58 6 -40 48 q14 24 48 22 M55 -70 q58 6 40 48 q-14 24 -48 22", 12, "orange")
        c([(-64, -92), (64, -92), (46, 0), (14, 26), (-14, 26), (-46, 0)], "yellow")
        r(-11, 20, 22, 44, "orange")
        r(-54, 62, 108, 34, BOXD)
    elif name == "bandage":
        for a in (45, -45):
            p.at(0, 0, 1, a, lambda: (r(-104, -27, 208, 54, "#eac79a"), r(-30, -27, 60, 54, "white", sh=0)))
    elif name == "ticket":
        r(-110, -52, 220, 104, "yellow")
        for y in range(-40, 50, 20):
            d(50, y, 5, INK, sh=0)
        p.line("M-86 -20 h104 M-86 4 h70 M-86 28 h90", 9)
    elif name == "mountain":
        c([(-150, 95), (-30, -95), (80, 95)], "teal")
        c([(-52, -60), (-30, -95), (-8, -58), (-26, -44), (-38, -58)], "white", sh=0)
        c([(-20, 95), (72, -40), (160, 95)], "green")
    elif name == "plant":
        for x, y, a in ((-34, -30, -35), (34, -36, 35), (0, -62, 0)):
            p.at(x, y, 1, a, lambda: d(0, 0, 25, "green", ry=56))
        c([(-52, 14), (52, 14), (38, 100), (-38, 100)], "orange")
        r(-60, 4, 120, 26, "orange")
    elif name == "hourglass":
        c([(-60, -86), (60, -86), (8, 0), (60, 86), (-60, 86), (-8, 0)], "#cfe6ea")
        c([(-34, -48), (34, -48), (3, -4), (-3, -4)], "yellow", sh=0)
        c([(-44, 80), (44, 80), (0, 36)], "yellow", sh=0)
        for y in (-104, 84):
            r(-74, y, 148, 22, BOXD)
    elif name == "shredder":
        r(-66, -122, 132, 90, PAPER)
        p.line("M-46 -100 h84 M-46 -80 h60 M-46 -60 h76", 7, "gray")
        r(-100, -42, 200, 62, INK)
        for i in range(8):
            r(-66 + i * 18, 20, 10, 50 + (i * 37) % 42, PAPER, sh=2, j=1)
    elif name == "door":
        r(-78, -122, 156, 240, BOXD)
        r(-62, -106, 124, 224, "red", sh=0)
        d(38, 14, 10, "yellow", sh=3)
        c([(-34, -46), (34, -46), (34, -8), (-34, -8)], PAPER)
        p.line("M0 -78 L-30 -46 M0 -78 L30 -46", 5)
    elif name == "fishing":
        p.line("M-110 100 L70 -110", 12, BOXD)
        p.line("M70 -110 V30", 4)
        p.at(74, 58, 1, 12, lambda: (r(-48, -30, 96, 60, PAPER), p.line("M-32 -10 h62 M-32 8 h44", 7, "gray")))
    elif name == "umbrella":
        p.line("M0 -70 V84 q0 26 26 26 q22 0 22 -22", 12)
        c([(math.cos(math.pi + i / 14 * math.pi) * 122, -4 + math.sin(math.pi + i / 14 * math.pi) * 98) for i in range(15)], "red", j=1)
        c([(-41, -4), (0, -102), (41, -4)], "white", sh=0)
    elif name == "ladder":
        for x in (-46, 34):
            r(x, -130, 14, 260, BOXD)
        for y in range(-105, 120, 42):
            r(-46, y, 94, 13, BOX, sh=3)
    elif name == "balloon":
        p.line("M0 62 q-18 40 4 86", 4)
        d(0, -20, 68, "pink", ry=82)
        c([(-12, 74), (12, 74), (0, 58)], "pink", sh=0)


def svg(q: Picture, seed: str) -> str:
    p = Pen(seed)
    bg = COLORS[q.background]
    p.rect(-20, -20, W + 40, H + 40, bg, sh=0)
    floor = "#00000022" if q.background != "night" else "#ffffff14"
    p.cut([(-20, 520), (W + 20, 505), (W + 20, H + 20), (-20, H + 20)], floor, sh=0)
    p.bg = bg
    behind = [x for x in q.props if x.name in ("moon", "stars", "mountain", "door", "tree", "ladder", "balloon")]
    for x in behind:
        p.at(x.x, x.y, x.size, x.tilt, lambda: _prop(p, x.name))
    s = q.robot_size * .7
    p.at(q.robot_x, 560 - 310 * s, s, 0, lambda: _robot(p, q))
    for sh in q.extra_shapes:
        p.cut([(a[0], a[1]) for a in sh.points], sh.color, sh=5)
    for x in q.props:
        if x not in behind:
            p.at(x.x, x.y, x.size, x.tilt, lambda: _prop(p, x.name))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">' + "".join(p.out) + "</svg>"


def problems(q: Picture) -> list[str]:
    out = []
    if not 0.6 <= q.robot_size <= 1.4 or not 150 <= q.robot_x <= 1050:
        out.append("the robot must fit in the picture: robot_size 0.8 to 1.3, robot_x 200 to 1000")
    if not 1 <= len(q.props) <= 5:
        out.append("use 1 to 5 props")
    if any(not (-50 <= x.x <= 1250 and -50 <= x.y <= 680 and 0.3 <= x.size <= 2.5) for x in q.props):
        out.append("a prop is outside the picture or has an unusable size (0.5 to 2)")
    if len(q.extra_shapes) > 25 or any(len(s.points) < 3 or any(len(a) != 2 for a in s.points) for s in q.extra_shapes):
        out.append("extra_shapes: at most 25, each with 3 or more [x, y] points")
    return out


# IPTC's machine-readable mark for pictures made by AI, stored inside the file (XMP)
XMP = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
       'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" Iptc4xmpExt:DigitalSourceType='
       '"http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/></rdf:RDF></x:xmpmeta>')


def png(q: Picture, seed: str) -> bytes:
    import resvg_py
    data = bytes(resvg_py.svg_to_bytes(svg_string=svg(q, seed)))
    body = b"iTXt" + b"XML:com.adobe.xmp\0\0\0\0\0" + XMP.encode()
    return data[:33] + struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body)) + data[33:]
