#!/usr/bin/env python3
"""Astral Age — One Minute of Star Magic: video generator.

Renders 8 original scenes (540x960) with Pillow + numpy, synthesises an
80s New Age synth-pad soundtrack with numpy, assembles a 42.4 s vertical
1080x1920 H.264 + AAC video with ffmpeg, and writes keyframes.jpg with the
exact commands from the bounty RULES.txt.

Everything is drawn/synthesised here: no borrowed clips, art, music, logos
or characters. Run: python3 make_video.py  (needs ffmpeg/ffprobe on PATH)
"""
import math
import os
import random
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 540, 960
SCENE_S = 6.0          # seconds per scene
XFADE = 0.8            # crossfade seconds
N_SCENES = 8
FPS = 25
DUR = N_SCENES * SCENE_S - (N_SCENES - 1) * XFADE   # 42.4 s
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# ---------------------------------------------------------------- helpers
def vgrad(w, h, stops):
    """Vertical gradient. stops: [(pos0..1, (r,g,b)), ...]"""
    ys = np.linspace(0, 1, h)
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        xs = [p for p, _ in stops]
        vs = [col[c] for _, col in stops]
        arr[:, :, c] = np.interp(ys, xs, vs)[:, None]
    return Image.fromarray(arr, "RGB")


def add_blobs(img, blobs, blur=60):
    """Soft coloured nebula blobs. blobs: (x, y, r, (r,g,b), alpha0..255)."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for (x, y, r, col, a) in blobs:
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def starfield(img, n, seed, ymin=0, ymax=None, xmax=None):
    rng = random.Random(seed)
    d = ImageDraw.Draw(img, "RGBA")
    ymax = ymax or img.height
    xmax = xmax or img.width
    for _ in range(n):
        x = rng.uniform(0, xmax)
        y = rng.uniform(ymin, ymax)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        b = rng.randint(140, 255)
        col = (b, b, min(255, b + 20))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,))
        if r >= 2 and rng.random() < 0.5:  # sparkle cross
            L = r * 4
            d.line([x - L, y, x + L, y], fill=col + (120,), width=1)
            d.line([x, y - L, x, y + L], fill=col + (120,), width=1)
    return img


def glow_disc(img, cx, cy, r, color, blur=18):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color + (200,))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def traveller(d, x, y, s, rim=(255, 110, 190)):
    """Hooded traveller silhouette, feet at (x, y), height s. Staff + orb."""
    pts = [
        (x, y - s),
        (x + 0.10 * s, y - 0.86 * s),
        (x + 0.20 * s, y - 0.68 * s),
        (x + 0.24 * s, y - 0.30 * s),
        (x + 0.27 * s, y - 0.05 * s),
        (x + 0.26 * s, y),
        (x - 0.26 * s, y),
        (x - 0.27 * s, y - 0.05 * s),
        (x - 0.24 * s, y - 0.30 * s),
        (x - 0.20 * s, y - 0.68 * s),
        (x - 0.10 * s, y - 0.86 * s),
    ]
    rim_pts = [(px - 2, py - 2) for (px, py) in pts]
    d.polygon(rim_pts, fill=rim)
    d.polygon(pts, fill=(6, 5, 14))
    # staff in the right hand, orb glowing at its tip
    d.line([x + 0.22 * s, y - 0.55 * s, x + 0.32 * s, y - 1.08 * s],
           fill=(10, 8, 20), width=max(2, int(s * 0.02)))
    ox, oy = x + 0.32 * s, y - 1.10 * s
    d.ellipse([ox - 0.05 * s, oy - 0.05 * s, ox + 0.05 * s, oy + 0.05 * s],
              fill=(180, 240, 255))
    return (ox, oy)


def striped_sun(d, cx, cy, r, top=(255, 214, 90), bot=(255, 80, 60)):
    """Retro synthwave sun with horizontal cuts in its lower half."""
    for i in range(r, 0, -1):
        t = 1 - i / r
        col = tuple(int(top[c] + (bot[c] - top[c]) * t) for c in range(3))
        d.ellipse([cx - i, cy - i, cx + i, cy + i], fill=col)
    # cut stripes, thicker toward the bottom
    y = cy + int(r * 0.05)
    gap = 3
    while y < cy + r:
        d.rectangle([cx - r - 2, y, cx + r + 2, y + gap], fill=(12, 4, 32))
        y += gap + int(r * 0.16)
        gap += 2


def mountains(d, base, color, seed, amp=90, step=18):
    rng = random.Random(seed)
    pts = [(0, H), (0, base - rng.uniform(0, amp))]
    x = 0
    while x < W:
        x += step
        pts.append((x, base - rng.uniform(0, amp)))
    pts += [(W, H)]
    d.polygon(pts, fill=color)


def grid_floor(d, horizon, color=(255, 46, 136), alpha=160):
    # horizontal lines, spacing grows toward the viewer
    y = horizon + 6
    gap = 6
    while y < H:
        d.line([0, y, W, y], fill=color + (alpha,), width=2)
        gap = int(gap * 1.45) + 2
        y += gap
    # converging verticals
    for i in range(-6, 7):
        x_top = W / 2 + i * 26
        x_bot = W / 2 + i * 190
        d.line([x_top, horizon, x_bot, H], fill=color + (alpha,), width=2)


def sigil_rings(d, cx, cy, r, color=(41, 230, 255), ticks=48):
    for rr, wdt in [(r, 3), (int(r * 0.78), 2), (int(r * 0.55), 2)]:
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=color, width=wdt)
    for i in range(ticks):
        a = 2 * math.pi * i / ticks
        x1 = cx + (r - 8) * math.cos(a)
        y1 = cy + (r - 8) * math.sin(a)
        x2 = cx + (r + 8) * math.cos(a)
        y2 = cy + (r + 8) * math.sin(a)
        d.line([x1, y1, x2, y2], fill=color, width=2)
    # rune blocks on the middle ring
    for i in range(12):
        a = 2 * math.pi * i / 12 + 0.26
        x = cx + int(r * 0.78) * math.cos(a)
        y = cy + int(r * 0.78) * math.sin(a)
        s = 10
        d.rectangle([x - s / 2, y - s / 2, x + s / 2, y + s / 2],
                    outline=(255, 209, 102), width=2)


def octahedron(d, cx, cy, size, rot, color=(41, 230, 255)):
    """Wireframe octahedron, rotated around Y by rot, slight X tilt."""
    verts = [(0, 1, 0), (0, -1, 0), (1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1)]
    cy_, sy_ = math.cos(rot), math.sin(rot)
    tx = math.radians(18)
    cx_, sx_ = math.cos(tx), math.sin(tx)
    proj = []
    for (vx, vy, vz) in verts:
        x1 = vx * cy_ + vz * sy_
        z1 = -vx * sy_ + vz * cy_
        y1 = vy * cx_ - z1 * sx_
        z2 = vy * sx_ + z1 * cx_
        px = cx + x1 * size
        py = cy - y1 * size * 0.9 + z2 * size * 0.12
        proj.append((px, py))
    edges = [(0, 2), (0, 3), (0, 4), (0, 5), (1, 2), (1, 3), (1, 4), (1, 5),
             (2, 3), (3, 4), (4, 5), (5, 2)]
    for (a, b) in edges:
        d.line([proj[a], proj[b]], fill=color, width=3)
    for (px, py) in proj:
        d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(255, 209, 102))


def aurora(img, seed, base_y, colors=((120, 80, 255), (41, 230, 255), (255, 46, 136))):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rng = random.Random(seed)
    for k, col in enumerate(colors):
        y0 = base_y + k * 70
        pts = []
        for x in range(0, W + 20, 20):
            y = y0 + 26 * math.sin(x / 90.0 + k * 1.7 + rng.uniform(-0.2, 0.2))
            pts.append((x, y))
        d.line(pts, fill=col + (110,), width=34, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(24))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def title_text(img, text, sub, cx, y):
    f_big = ImageFont.truetype(FONT_BOLD, 64)
    f_small = ImageFont.truetype(FONT_BOLD, 24)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    bb = d.textbbox((0, 0), text, font=f_big)
    tw = bb[2] - bb[0]
    d.text((cx - tw / 2, y), text, font=f_big, fill=(255, 240, 200, 255))
    bb2 = d.textbbox((0, 0), sub, font=f_small)
    d.text((cx - (bb2[2] - bb2[0]) / 2, y + 78), sub, font=f_small,
           fill=(41, 230, 255, 255))
    glow = layer.filter(ImageFilter.GaussianBlur(6))
    out = img.convert("RGBA")
    out.alpha_composite(glow)
    out.alpha_composite(layer)
    return out.convert("RGB")

# ---------------------------------------------------------------- scenes
def scene_1():
    """Opening: the traveller appears under a sigil ring."""
    img = vgrad(W, H, [(0, (10, 4, 32)), (0.55, (38, 10, 70)), (1, (8, 3, 24))])
    img = add_blobs(img, [(120, 200, 190, (123, 47, 255), 90),
                          (430, 320, 170, (255, 46, 136), 70),
                          (270, 700, 220, (41, 90, 255), 60)])
    img = starfield(img, 260, seed=11)
    img = glow_disc(img, 270, 250, 110, (255, 46, 136))
    d = ImageDraw.Draw(img, "RGBA")
    sigil_rings(d, 270, 250, 105)
    mountains(d, 880, (16, 6, 34), seed=5, amp=70)
    d = ImageDraw.Draw(img, "RGBA")
    ox, oy = traveller(d, 270, 880, 150)
    img = glow_disc(img, int(ox), int(oy), 26, (150, 230, 255))
    return img


def scene_2():
    """Chrome dawn: striped sun over a neon grid."""
    img = vgrad(W, H, [(0, (24, 4, 56)), (0.5, (120, 20, 90)), (0.62, (255, 110, 60)),
                       (1, (10, 4, 28))])
    img = starfield(img, 120, seed=22, ymax=420)
    d = ImageDraw.Draw(img, "RGBA")
    striped_sun(d, 270, 470, 150)
    mountains(d, 640, (20, 6, 40), seed=7, amp=110)
    mountains(d, 700, (12, 4, 28), seed=8, amp=80)
    d = ImageDraw.Draw(img, "RGBA")
    grid_floor(d, 700)
    return img


def scene_3():
    """Phoenix constellation."""
    img = vgrad(W, H, [(0, (4, 6, 30)), (0.6, (16, 12, 60)), (1, (6, 4, 26))])
    img = add_blobs(img, [(100, 300, 200, (60, 40, 180), 80),
                          (450, 650, 210, (255, 46, 136), 55)])
    img = starfield(img, 320, seed=33)
    d = ImageDraw.Draw(img, "RGBA")
    # phoenix: wings spread, head high, tail sweeping down
    pts = [(270, 210), (190, 300), (110, 260), (170, 380), (230, 470),
           (270, 560), (310, 470), (370, 380), (430, 260), (350, 300)]
    for a, b in zip(pts, pts[1:]):
        d.line([a, b], fill=(255, 209, 102, 220), width=2)
    d.line([pts[0], (270, 330)], fill=(255, 209, 102, 220), width=2)
    for (x, y) in pts + [(270, 330)]:
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(255, 240, 200))
        d.ellipse([x - 12, y - 12, x + 12, y + 12], outline=(255, 209, 102), width=2)
    img = glow_disc(img, 270, 380, 130, (255, 180, 80))
    return img


def scene_4():
    """Chrome geometry: a floating octahedron."""
    img = vgrad(W, H, [(0, (8, 4, 36)), (0.5, (52, 14, 96)), (1, (10, 4, 30))])
    img = add_blobs(img, [(270, 480, 260, (123, 47, 255), 80),
                          (90, 820, 160, (41, 230, 255), 50)])
    img = starfield(img, 220, seed=44)
    img = glow_disc(img, 270, 430, 190, (41, 230, 255))
    d = ImageDraw.Draw(img, "RGBA")
    octahedron(d, 270, 430, 165, rot=0.6)
    mountains(d, 900, (14, 5, 32), seed=9, amp=60)
    return img


def scene_5():
    """The sigils: concentric rune circles."""
    img = vgrad(W, H, [(0, (6, 10, 34)), (0.55, (20, 30, 90)), (1, (8, 4, 26))])
    img = add_blobs(img, [(270, 430, 240, (41, 120, 255), 70),
                          (430, 180, 150, (255, 46, 136), 50)])
    img = starfield(img, 200, seed=55)
    img = glow_disc(img, 270, 430, 150, (41, 230, 255))
    d = ImageDraw.Draw(img, "RGBA")
    sigil_rings(d, 270, 430, 165)
    sigil_rings(d, 270, 430, 88, color=(255, 209, 102), ticks=24)
    d.ellipse([270 - 26, 430 - 26, 270 + 26, 430 + 26], fill=(255, 240, 200))
    mountains(d, 900, (14, 5, 32), seed=10, amp=60)
    return img


def scene_6():
    """The walk: aurora sky, traveller with staff."""
    img = vgrad(W, H, [(0, (6, 8, 40)), (0.5, (24, 16, 80)), (1, (8, 4, 26))])
    img = add_blobs(img, [(120, 250, 200, (90, 50, 220), 70),
                          (440, 420, 180, (41, 230, 255), 45)])
    img = aurora(img, seed=66, base_y=180)
    img = starfield(img, 260, seed=66)
    d = ImageDraw.Draw(img, "RGBA")
    mountains(d, 860, (14, 6, 34), seed=12, amp=80)
    d = ImageDraw.Draw(img, "RGBA")
    ox, oy = traveller(d, 270, 870, 260, rim=(41, 230, 255))
    img = glow_disc(img, int(ox), int(oy), 34, (150, 230, 255))
    return img


def scene_7():
    """The portal: a ring of light, stars streaming in."""
    img = vgrad(W, H, [(0, (4, 4, 26)), (0.5, (30, 10, 70)), (1, (8, 3, 24))])
    img = add_blobs(img, [(270, 460, 260, (150, 40, 200), 90)])
    img = starfield(img, 240, seed=77)
    d = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(77)
    for _ in range(46):  # radial streaks toward the ring
        a = rng.uniform(0, 2 * math.pi)
        r0 = rng.uniform(190, 320)
        x1 = 270 + r0 * math.cos(a)
        y1 = 460 + r0 * math.sin(a) * 1.4
        x2 = 270 + (r0 + 46) * math.cos(a)
        y2 = 460 + (r0 + 46) * math.sin(a) * 1.4
        d.line([x1, y1, x2, y2], fill=(200, 220, 255, 170), width=2)
    img = glow_disc(img, 270, 460, 170, (255, 120, 220))
    d = ImageDraw.Draw(img, "RGBA")
    for rr, wdt in [(150, 10), (132, 4), (168, 3)]:
        d.ellipse([270 - rr, 460 - rr, 270 + rr, 460 + rr],
                  outline=(255, 240, 200), width=wdt)
    d = ImageDraw.Draw(img, "RGBA")
    ox, oy = traveller(d, 270, 880, 120, rim=(255, 209, 102))
    img = glow_disc(img, int(ox), int(oy), 22, (150, 230, 255))
    return img


def scene_8():
    """The gate: traveller reaches the sigil gate, phoenix above, title."""
    img = vgrad(W, H, [(0, (10, 4, 34)), (0.55, (44, 12, 80)), (1, (8, 3, 24))])
    img = add_blobs(img, [(270, 300, 220, (123, 47, 255), 85),
                          (100, 700, 180, (255, 46, 136), 55),
                          (450, 700, 180, (41, 230, 255), 55)])
    img = starfield(img, 280, seed=88)
    d = ImageDraw.Draw(img, "RGBA")
    # gate pillars + ring
    d.rectangle([120, 420, 165, 880], fill=(20, 8, 44))
    d.rectangle([375, 420, 420, 880], fill=(20, 8, 44))
    d.rectangle([120, 420, 165, 880], outline=(255, 209, 102), width=3)
    d.rectangle([375, 420, 420, 880], outline=(255, 209, 102), width=3)
    d.ellipse([150, 330, 390, 570], outline=(255, 240, 200), width=6)
    d.ellipse([170, 350, 370, 550], outline=(41, 230, 255), width=3)
    img = glow_disc(img, 270, 450, 120, (255, 220, 150))
    d = ImageDraw.Draw(img, "RGBA")
    # small phoenix constellation above the gate
    pts = [(270, 120), (225, 165), (180, 140), (215, 200), (270, 235),
           (325, 200), (360, 140), (315, 165)]
    for a, b in zip(pts, pts[1:]):
        d.line([a, b], fill=(255, 209, 102, 220), width=2)
    for (x, y) in pts:
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 240, 200))
    mountains(d, 880, (16, 6, 34), seed=13, amp=60)
    d = ImageDraw.Draw(img, "RGBA")
    ox, oy = traveller(d, 270, 880, 170, rim=(255, 209, 102))
    img = glow_disc(img, int(ox), int(oy), 28, (150, 230, 255))
    img = title_text(img, "ASTRAL AGE", "ONE MINUTE OF STAR MAGIC", 270, 40)
    return img


SCENES = [scene_1, scene_2, scene_3, scene_4,
          scene_5, scene_6, scene_7, scene_8]

# ---------------------------------------------------------------- audio
def synth_audio(path, dur):
    """80s New Age pad: Am - F - C - G, sine partials + soft plucks."""
    sr = 44100
    n = int(sr * dur)
    t = np.arange(n) / sr
    chords = [
        [110.00, 130.81, 164.81],   # Am
        [87.31, 110.00, 130.81],    # F
        [130.81, 164.81, 196.00],   # C
        [98.00, 123.47, 146.83],    # G
    ]
    sig = np.zeros(n)
    seg = n // 4
    for ci, chord in enumerate(chords):
        s0, s1 = ci * seg, (ci + 1) * seg if ci < 3 else n
        tt = t[s0:s1]
        env = np.minimum(1.0, np.arange(s1 - s0) / (sr * 1.5))
        env *= np.minimum(1.0, np.arange(s1 - s0)[::-1] / (sr * 1.5) + 0.4)
        env = np.clip(env, 0, 1)
        trem = 0.85 + 0.15 * np.sin(2 * np.pi * 0.12 * tt)
        for f in chord:
            sig[s0:s1] += (0.30 * np.sin(2 * np.pi * f * tt)
                           + 0.12 * np.sin(2 * np.pi * 2 * f * tt)
                           + 0.05 * np.sin(2 * np.pi * 3 * f * tt)) * env * trem
    # sparse pentatonic plucks, seeded
    rng = np.random.default_rng(7)
    scale = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00, 523.25]
    for _ in range(26):
        start = int(rng.uniform(0.5, dur - 2.0) * sr)
        f = float(rng.choice(scale)) * rng.choice([1.0, 1.0, 2.0])
        L = int(sr * 1.8)
        end = min(n, start + L)
        tt = np.arange(end - start) / sr
        pluck = 0.16 * np.sin(2 * np.pi * f * tt) * np.exp(-tt * 2.2)
        sig[start:end] += pluck
    # stereo width: right channel slightly detuned shimmer
    shimmer = 0.02 * np.sin(2 * np.pi * 880 * t + 0.4 * np.sin(2 * np.pi * 0.07 * t))
    left = sig + 0.5 * shimmer
    right = sig - 0.5 * shimmer
    peak = max(np.max(np.abs(left)), np.max(np.abs(right)), 1e-6)
    left = (left / peak * 0.7 * 32767).astype(np.int16)
    right = (right / peak * 0.7 * 32767).astype(np.int16)
    stereo = np.empty((n, 2), dtype=np.int16)
    stereo[:, 0] = left
    stereo[:, 1] = right
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())
    return path

# ---------------------------------------------------------------- assembly
def run(cmd, **kw):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, **kw)


def main():
    work = os.path.join(HERE, "build")
    os.makedirs(work, exist_ok=True)
    scene_files = []
    for i, fn in enumerate(SCENES):
        p = os.path.join(work, f"scene-{i}.png")
        fn().save(p)
        print("scene", i, "->", p, os.path.getsize(p), "bytes")
        scene_files.append(p)
    audio = os.path.join(work, "pad.wav")
    synth_audio(audio, DUR)
    print("audio ->", audio, os.path.getsize(audio), "bytes")

    # one zoompan clip per scene, then xfade chain
    inputs, filters = [], []
    for i, p in enumerate(scene_files):
        # single still image in: zoompan emits d frames per input frame,
        # so one frame + d=150 gives exactly a 6 s clip (no -loop/-t).
        inputs += ["-i", p]
        zoom = "zoom+0.0004" if i % 2 == 0 else "max(1.08-0.0004*on,1.0)"
        start = "1.0" if i % 2 == 0 else "1.08"
        filters.append(
            f"[{i}:v]scale=1080:1920,"
            f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={int(SCENE_S * FPS)}:s=1080x1920:fps={FPS},"
            f"settb=AVTB[v{i}]")
    # xfade chain: each join offsets by one scene minus the fade
    parts, prev = [], "[v0]"
    off = SCENE_S - XFADE
    for i in range(1, N_SCENES):
        out = f"[x{i}]" if i < N_SCENES - 1 else "[vout]"
        parts.append(f"{prev}[v{i}]xfade=transition=fade:duration={XFADE}:offset={off:.1f}{out}")
        prev = out
        off += SCENE_S - XFADE
    fc = ";".join(filters + parts)
    video = os.path.join(HERE, "video.mp4")
    run(["ffmpeg", "-v", "error", "-y", *inputs,
         "-i", audio, "-filter_complex", fc,
         "-map", "[vout]", "-map", f"{N_SCENES}:a",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-preset", "medium", "-movflags", "+faststart",
         "-c:a", "aac", "-b:a", "128k", "-shortest", video])
    print("video ->", video, os.path.getsize(video), "bytes")

    # keyframes.jpg with the EXACT commands from RULES.txt
    script = (
        'D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)\n'
        'for i in 0 1 2 3 4 5 6 7; do\n'
        '  T=$(awk -v i=$i -v d="$D" \'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }\')\n'
        '  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \\\n'
        '    -vf "scale=248:441:force_original_aspect_ratio=decrease,'
        'pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png\n'
        'done\n'
        'ffmpeg -v error -y -i still-%d.png '
        '-vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 keyframes.jpg\n'
    )
    subprocess.run(["bash", "-c", script], cwd=HERE, check=True)
    print("keyframes ->", os.path.join(HERE, "keyframes.jpg"),
          os.path.getsize(os.path.join(HERE, "keyframes.jpg")), "bytes")


if __name__ == "__main__":
    main()
