#!/usr/bin/env python3
"""Tiny Robot Coffee Buddy — draws one square PNG with pure stdlib.

The program renders an original illustration (a tiny mint robot hugging a
warm coral mug of coffee) with a small scanline rasterizer and writes it to
/output/entry.png (1024x1024, PNG, well under 1 MiB).

No third-party packages, no network, no randomness, no clock: the same
bytes come out on every run.
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024
OUT = "/output/entry.png"

# ---------------------------------------------------------------- palette
CREAM_TOP = (255, 233, 201)
CREAM_BOT = (255, 216, 168)
GLOW = (255, 214, 150)
TEAL_DARK = (43, 133, 113)      # outline / shadow teal
TEAL = (87, 196, 173)           # robot body
TEAL_BODY = (69, 179, 154)      # robot torso
FACE = (255, 246, 232)          # face screen
BELLY = (255, 241, 214)
CORAL = (231, 111, 81)          # mug
CORAL_DARK = (205, 84, 56)
COFFEE = (92, 58, 33)
INK = (34, 51, 59)              # pupils / mouth
PINK = (255, 107, 129)          # heart / cheeks
CHEEK = (255, 150, 150)
GOLD = (244, 180, 84)
RUG = (232, 168, 124)
RUG_DARK = (214, 141, 94)
WHITE = (255, 255, 255)
BEAN = (122, 74, 43)


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.rows = [bytearray(w * 3) for _ in range(h)]

    def blend_px(self, x, y, rgb, a):
        """Blend one pixel; a in 0..1."""
        if a <= 0.0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        row = self.rows[y]
        i = x * 3
        if a >= 1.0:
            row[i], row[i + 1], row[i + 2] = rgb
            return
        inv = 1.0 - a
        row[i] = int(row[i] * inv + rgb[0] * a + 0.5)
        row[i + 1] = int(row[i + 1] * inv + rgb[1] * a + 0.5)
        row[i + 2] = int(row[i + 2] * inv + rgb[2] * a + 0.5)

    def span(self, y, x0, x1, rgb, a=1.0):
        """Fill a horizontal span on row y; fractional ends get partial alpha."""
        if y < 0 or y >= self.h or a <= 0.0:
            return
        if x1 < 0 or x0 >= self.w:
            return
        x0 = max(x0, 0.0)
        x1 = min(x1, float(self.w))
        if x1 <= x0:
            return
        row = self.rows[y]
        left = int(math.floor(x0))
        right = int(math.ceil(x1)) - 1
        # left edge pixel
        la = a * (min(left + 1.0, x1) - x0)
        self.blend_px(left, y, rgb, la)
        # right edge pixel (if distinct)
        if right > left:
            ra = a * (x1 - right)
            self.blend_px(right, y, rgb, ra)
        # solid middle
        mid0 = left + 1
        mid1 = right
        if mid1 > mid0:
            if a >= 1.0:
                for x in range(mid0, mid1):
                    i = x * 3
                    row[i], row[i + 1], row[i + 2] = rgb
            else:
                inv = 1.0 - a
                for x in range(mid0, mid1):
                    i = x * 3
                    row[i] = int(row[i] * inv + rgb[0] * a + 0.5)
                    row[i + 1] = int(row[i + 1] * inv + rgb[1] * a + 0.5)
                    row[i + 2] = int(row[i + 2] * inv + rgb[2] * a + 0.5)

    def circle(self, cx, cy, r, rgb, a=1.0):
        y0 = max(0, int(math.floor(cy - r)))
        y1 = min(self.h - 1, int(math.ceil(cy + r)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5) - cy
            if abs(dy) >= r:
                continue
            dx = math.sqrt(r * r - dy * dy)
            self.span(y, cx - dx, cx + dx, rgb, a)

    def ellipse(self, cx, cy, rx, ry, rgb, a=1.0):
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5) - cy
            t = dy / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self.span(y, cx - dx, cx + dx, rgb, a)

    def rounded_rect(self, x, y, w, h, r, rgb, a=1.0):
        y0 = max(0, int(math.floor(y)))
        y1 = min(self.h - 1, int(math.ceil(y + h)))
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            if yc < y + r:  # top corner band
                dy = yc - (y + r)
                dx = math.sqrt(max(0.0, r * r - dy * dy))
                self.span(yy, x + r - dx, x + w - r + dx, rgb, a)
            elif yc > y + h - r:  # bottom corner band
                dy = yc - (y + h - r)
                dx = math.sqrt(max(0.0, r * r - dy * dy))
                self.span(yy, x + r - dx, x + w - r + dx, rgb, a)
            else:
                self.span(yy, x, x + w, rgb, a)

    def polygon(self, pts, rgb, a=1.0):
        """Scanline fill of a simple polygon."""
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1p = pts[i]
                x2, y2p = pts[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    t = (yc - y1p) / (y2p - y1p)
                    xs.append(x1 + t * (x2 - x1))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.span(y, xs[j], xs[j + 1], rgb, a)

    def heart(self, cx, cy, s, rgb, a=1.0):
        """Classic parametric heart, s = half-width in px."""
        pts = []
        for k in range(64):
            t = 2.0 * math.pi * k / 64.0
            hx = 16.0 * math.sin(t) ** 3
            hy = (13.0 * math.cos(t) - 5.0 * math.cos(2 * t)
                  - 2.0 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + hx * s / 16.0, cy - hy * s / 16.0))
        self.polygon(pts, rgb, a)

    def arc_band(self, cx, cy, r_out, r_in, a0_deg, a1_deg, rgb, a=1.0):
        """Thick arc (angles in degrees, 0 = east, positive = clockwise/down)."""
        steps = 48
        pts = []
        for k in range(steps + 1):
            ang = math.radians(a0_deg + (a1_deg - a0_deg) * k / steps)
            pts.append((cx + r_out * math.cos(ang), cy + r_out * math.sin(ang)))
        for k in range(steps + 1):
            ang = math.radians(a1_deg - (a1_deg - a0_deg) * k / steps)
            pts.append((cx + r_in * math.cos(ang), cy + r_in * math.sin(ang)))
        self.polygon(pts, rgb, a)

    def stamp_curve(self, pts, r, rgb, a=1.0):
        """Draw a thick smooth curve through pts by stamping circles."""
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist / (r * 0.5)))
            for k in range(steps + 1):
                t = k / steps
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, rgb, a)

    def bezier(self, p0, p1, p2, r, rgb, a=1.0):
        pts = []
        for k in range(25):
            t = k / 24.0
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            pts.append((x, y))
        self.stamp_curve(pts, r, rgb, a)


def draw():
    c = Canvas(W, H)

    # ---- background: warm vertical gradient -------------------------------
    for y in range(H):
        t = y / (H - 1)
        rgb = tuple(int(CREAM_TOP[i] + (CREAM_BOT[i] - CREAM_TOP[i]) * t + 0.5)
                    for i in range(3))
        c.span(y, 0, W, rgb)

    # ---- soft glow behind the robot (layered translucent ellipses) -------
    for rx, a in ((470, 0.16), (400, 0.16), (320, 0.16)):
        c.ellipse(512, 540, rx, rx * 0.92, GLOW, a)

    # ---- tiny sparkles in the corners -------------------------------------
    for (sx, sy, s) in ((150, 180, 16), (880, 150, 13), (905, 830, 15),
                        (120, 780, 12), (830, 250, 10), (200, 300, 9)):
        c.rounded_rect(sx - 2, sy - s, 4, 2 * s, 2, GOLD, 0.85)
        c.rounded_rect(sx - s, sy - 2, 2 * s, 4, 2, GOLD, 0.85)

    # ---- rug ----------------------------------------------------------------
    c.ellipse(512, 884, 340, 92, RUG_DARK, 1.0)
    c.ellipse(512, 876, 330, 86, RUG, 1.0)
    c.ellipse(512, 876, 300, 70, (238, 183, 140), 1.0)

    # ---- ground shadow ------------------------------------------------------
    c.ellipse(512, 872, 215, 34, (120, 70, 30), 0.20)
    c.ellipse(512, 872, 175, 26, (120, 70, 30), 0.18)

    # ---- coffee beans on the rug -------------------------------------------
    for (bx, by) in ((300, 902), (724, 896), (688, 928)):
        c.ellipse(bx, by, 17, 12, BEAN, 1.0)
        c.rounded_rect(bx - 1.5, by - 9, 3, 18, 1.5, (222, 190, 150), 0.9)

    # ---- antenna: stem + glowing heart --------------------------------------
    c.rounded_rect(506, 218, 12, 96, 6, TEAL_DARK, 1.0)
    c.circle(512, 200, 34, PINK, 0.28)
    c.circle(512, 200, 26, PINK, 0.30)
    c.heart(512, 202, 26, PINK, 1.0)
    c.circle(503, 194, 5, (255, 190, 200), 0.9)

    # ---- ears / side bolts ---------------------------------------------------
    for ex in (330, 694):
        c.circle(ex, 424, 28, TEAL_DARK, 1.0)
        c.circle(ex, 424, 18, GOLD, 1.0)
        c.circle(ex - 5, 419, 5, (255, 230, 160), 0.9)

    # ---- head (outline, then face) ------------------------------------------
    c.rounded_rect(340, 292, 344, 276, 96, TEAL_DARK, 1.0)
    c.rounded_rect(348, 300, 328, 260, 88, TEAL, 1.0)
    c.rounded_rect(378, 330, 268, 200, 64, FACE, 1.0)

    # ---- eyes: big, glossy, looking down at the mug --------------------------
    for ex in (452, 572):
        c.circle(ex, 428, 54, WHITE, 1.0)
        c.circle(ex, 434, 27, INK, 1.0)
        c.circle(ex - 9, 425, 10, WHITE, 1.0)
        c.circle(ex + 8, 442, 4, WHITE, 0.9)
    # eyebrows: happy raised arcs
    c.bezier((408, 356), (440, 338), (472, 352), 7, TEAL_DARK, 1.0)
    c.bezier((552, 352), (584, 338), (616, 356), 7, TEAL_DARK, 1.0)
    # cheeks
    c.circle(402, 492, 26, CHEEK, 0.55)
    c.circle(622, 492, 26, CHEEK, 0.55)
    # smile
    c.arc_band(512, 462, 58, 46, 25, 155, INK, 1.0)
    c.circle(512 - 58 * math.cos(math.radians(25)), 462 + 58 * math.sin(math.radians(25)),
             6, INK, 1.0)
    c.circle(512 + 58 * math.cos(math.radians(25)), 462 + 58 * math.sin(math.radians(25)),
             6, INK, 1.0)

    # ---- body ------------------------------------------------------------------
    c.rounded_rect(372, 556, 280, 252, 72, TEAL_DARK, 1.0)
    c.rounded_rect(380, 564, 264, 236, 64, TEAL_BODY, 1.0)
    c.rounded_rect(420, 600, 184, 150, 40, BELLY, 1.0)
    # heart emblem + a row of three buttons on the chest, above the mug
    c.heart(512, 616, 10, PINK, 0.9)
    for i, bx in enumerate((462, 512, 562)):
        c.circle(bx, 646, 10, GOLD if i != 1 else TEAL_DARK, 1.0)
        c.circle(bx - 3, 643, 3, WHITE, 0.8)

    # ---- feet ------------------------------------------------------------------
    c.rounded_rect(404, 786, 96, 46, 22, TEAL_DARK, 1.0)
    c.rounded_rect(524, 786, 96, 46, 22, TEAL_DARK, 1.0)

    # ---- arms reaching to hug the mug -----------------------------------------
    c.bezier((392, 650), (350, 700), (428, 730), 20, TEAL_BODY, 1.0)
    c.bezier((632, 650), (674, 700), (596, 730), 20, TEAL_BODY, 1.0)
    # paws on the mug
    c.circle(436, 730, 24, TEAL, 1.0)
    c.circle(588, 730, 24, TEAL, 1.0)
    c.circle(428, 722, 6, (140, 230, 210), 0.9)
    c.circle(580, 722, 6, (140, 230, 210), 0.9)

    # ---- mug --------------------------------------------------------------------
    # handle first (behind the mug body on the right)
    c.arc_band(608, 730, 52, 32, -72, 72, CORAL_DARK, 1.0)
    c.rounded_rect(430, 664, 164, 140, 26, CORAL_DARK, 1.0)
    c.rounded_rect(436, 670, 152, 128, 22, CORAL, 1.0)
    # highlight stripe
    c.rounded_rect(452, 684, 14, 100, 7, (255, 255, 255), 0.22)
    # coffee surface
    c.ellipse(512, 680, 70, 17, (70, 42, 22), 1.0)
    c.ellipse(512, 678, 64, 14, COFFEE, 1.0)
    # latte heart on the coffee
    c.heart(512, 679, 10, (242, 214, 180), 0.95)
    # paws overlap the mug front edge
    c.circle(436, 730, 20, TEAL, 1.0)
    c.circle(588, 730, 20, TEAL, 1.0)

    # ---- steam curls (short S-curves drifting outward, below the chin) ------
    c.bezier((455, 662), (438, 625), (455, 590), 6, WHITE, 0.50)
    c.bezier((569, 662), (586, 625), (569, 590), 6, WHITE, 0.50)

    return c


def write_png(canvas, path):
    raw = bytearray()
    for row in canvas.rows:
        raw.append(0)  # filter: none
        raw += row
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    canvas = draw()
    size = write_png(canvas, OUT)
    print(f"wrote {OUT} {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
