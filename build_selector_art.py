#!/usr/bin/env python3
"""
<summary>
Draws the selector presets (THEMES, LOOK-SELECTOR) into
skin.functional/media/selector/: burst.png (Comic Burst), hearts.png and
planes.png, the pictures shown behind a focused item when the Selector row
or the Comic Book theme asks for one; media/selector.png, the plain white
focus fill every button uses; and the texture themes media/burst.xbt,
hearts.xbt and planes.xbt, each holding its preset as selector.png so the
buttons take the preset when Kodi's skin theme setting names it.
</summary>
<remarks>
Every picture is drawn here from shapes, nothing traced, as for
build_theme_art.py. Kodi draws them nine sliced (SelectorBack in
Includes.xml, border 20 on most rows, less on thin ones), so the corners
are never stretched and carry the motif: a star point, a heart, a plane
or a cloud. The edges are a plain ink outline and a coloured band, and the
middle is one flat colour, because both are stretched to the item's size
and a pattern there would smear. Everything that matters sits within
CORNER pixels of an edge, which keeps it whole at any border from 8 to 20.

Drawn at SS times the size and scaled down, for smooth edges. Run it by
hand after changing a drawing; the outputs are committed and the skin
build does not call this. The texture themes need Kodi's TexturePacker
(kodi-TexturePacker, Ubuntu package kodi-tools-texturepacker); each is
packed from a temporary folder this script makes and Python tidies away.
selector.png is 64 square so it is larger than the 20 pixel border the
buttons slice it with; plain white sliced is plain white, so Plain draws
the old accent fill exactly.

Usage:
    python3 build_selector_art.py
</remarks>
"""
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "skin.functional" / "media" / "selector"
MEDIA = OUT.parent
PACKER = "kodi-TexturePacker"
SIZE = 160   # output square, in pixels
SS = 4       # supersampling factor
CORNER = 20  # the motif fits inside this square at each corner
INK = (20, 20, 24, 255)


def save_png(img, path):
    """
    <summary>Write a PNG with no ancillary chunks at all.</summary>
    <param name="img">RGBA image.</param>
    <param name="path">Destination.</param>
    """
    img.info = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG", optimize=True)


def canvas(fill, band, outline=INK):
    """
    <summary>The common frame: a flat middle, a coloured band and an ink outline.</summary>
    <param name="fill">The middle's colour, RGBA.</param>
    <param name="band">The band's colour, just inside the outline.</param>
    <param name="outline">The outline's colour.</param>
    <returns>The supersampled image and its drawing context.</returns>
    """
    s = SIZE * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=4 * SS, fill=outline)
    d.rounded_rectangle((3 * SS, 3 * SS, s - 1 - 3 * SS, s - 1 - 3 * SS), radius=3 * SS, fill=band)
    d.rectangle((7 * SS, 7 * SS, s - 1 - 7 * SS, s - 1 - 7 * SS), fill=fill)
    return img, d


def corners():
    """
    <summary>The centre of each corner square, supersampled.</summary>
    <returns>Four (x, y) points: top left, top right, bottom left, bottom right.</returns>
    """
    c = CORNER * SS / 2
    far = SIZE * SS - c
    return [(c, c), (far, c), (c, far), (far, far)]


def star(d, centre, outer, inner, points, fill):
    """
    <summary>A starburst with an ink edge.</summary>
    <param name="d">Drawing context.</param>
    <param name="centre">(x, y).</param>
    <param name="outer">Radius of the points.</param>
    <param name="inner">Radius between the points.</param>
    <param name="points">How many points.</param>
    <param name="fill">Colour, RGBA.</param>
    """
    cx, cy = centre
    pts = []
    for i in range(points * 2):
        r = outer if i % 2 == 0 else inner
        a = math.pi * i / points - math.pi / 2
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    d.polygon(pts, fill=fill, outline=INK, width=SS)


def heart(d, centre, size, fill):
    """
    <summary>A heart with an ink edge, drawn from the classic parametric curve.</summary>
    <param name="d">Drawing context.</param>
    <param name="centre">(x, y).</param>
    <param name="size">Roughly its width.</param>
    <param name="fill">Colour, RGBA.</param>
    """
    cx, cy = centre
    k = size / 34.0
    pts = []
    for i in range(120):
        t = 2 * math.pi * i / 120
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * k, cy - y * k - 1 * k))
    d.polygon(pts, fill=fill, outline=INK, width=SS)


def plane(d, centre, size, fill, facing=1):
    """
    <summary>A small side on aeroplane: body, wing and tail fin.</summary>
    <param name="d">Drawing context.</param>
    <param name="centre">(x, y).</param>
    <param name="size">Its length.</param>
    <param name="fill">Colour, RGBA.</param>
    <param name="facing">1 nose right, -1 nose left.</param>
    """
    cx, cy = centre
    u = size / 20.0

    def p(x, y):
        """<summary>A plane point, mirrored for facing.</summary><param name="x">Along.</param><param name="y">Down.</param><returns>The point.</returns>"""
        return (cx + facing * x * u, cy + y * u)

    body = [p(-10, -1), p(7, -2), p(10, 0), p(7, 2), p(-10, 1)]
    wing = [p(-2, 0), p(3, 0), p(-3, 7), p(-6, 7)]
    fin = [p(-10, -1), p(-7, -1), p(-9, -6), p(-11, -6)]
    for shape in (wing, fin, body):
        d.polygon(shape, fill=fill, outline=INK, width=SS)


def cloud(d, centre, size, fill):
    """
    <summary>A three puff cloud with an ink edge.</summary>
    <param name="d">Drawing context.</param>
    <param name="centre">(x, y).</param>
    <param name="size">Its width.</param>
    <param name="fill">Colour, RGBA.</param>
    """
    cx, cy = centre
    r = size / 5.0
    puffs = ((-1.4, 0.3, 1.0), (0, -0.4, 1.3), (1.4, 0.3, 1.0))
    for dx, dy, k in puffs:
        x, y, rr = cx + dx * r, cy + dy * r, r * k
        d.ellipse((x - rr - SS, y - rr - SS, x + rr + SS, y + rr + SS), fill=INK)
    for dx, dy, k in puffs:
        x, y, rr = cx + dx * r, cy + dy * r, r * k
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill)


def finish(img):
    """
    <summary>Scale the supersampled drawing down to SIZE.</summary>
    <param name="img">The supersampled image.</param>
    <returns>The final image.</returns>
    """
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def burst():
    """
    <summary>Comic Burst: bright yellow, a red band, an orange starburst in each corner.</summary>
    <returns>The picture.</returns>
    """
    img, d = canvas((255, 214, 64, 255), (230, 57, 70, 255))
    for c in corners():
        star(d, c, CORNER * SS * 0.48, CORNER * SS * 0.22, 8, (255, 120, 40, 255))
    return finish(img)


def hearts():
    """
    <summary>Hearts: soft pink, a deep red band, a red heart in each corner.</summary>
    <returns>The picture.</returns>
    """
    img, d = canvas((255, 182, 203, 255), (200, 30, 70, 255))
    for c in corners():
        heart(d, c, CORNER * SS * 0.9, (235, 40, 80, 255))
    return finish(img)


def planes():
    """
    <summary>Planes: sky blue, a navy band, planes in two corners and clouds in the others.</summary>
    <returns>The picture.</returns>
    """
    img, d = canvas((150, 205, 245, 255), (30, 60, 120, 255))
    tl, tr, bl, br = corners()
    plane(d, tl, CORNER * SS * 0.8, (245, 245, 250, 255), facing=1)
    plane(d, br, CORNER * SS * 0.8, (245, 245, 250, 255), facing=-1)
    cloud(d, tr, CORNER * SS * 0.95, (255, 255, 255, 255))
    cloud(d, bl, CORNER * SS * 0.95, (255, 255, 255, 255))
    return finish(img)


def pack_theme(name, picture):
    """
    <summary>Pack one texture theme: the preset as selector.png in media/NAME.xbt.</summary>
    <param name="name">The preset, also the theme's name in Kodi.</param>
    <param name="picture">The preset picture.</param>
    <exception cref="SystemExit">TexturePacker is missing or fails.</exception>
    """
    if shutil.which(PACKER) is None:
        sys.exit("%s not found: install kodi-tools-texturepacker" % PACKER)
    with tempfile.TemporaryDirectory() as stage:
        save_png(picture, Path(stage) / "selector.png")
        out = MEDIA / ("%s.xbt" % name)
        done = subprocess.run([PACKER, "-input", stage, "-output", str(out)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if done.returncode != 0 or not out.is_file():
            sys.exit("%s failed for %s:\n%s" % (PACKER, name, done.stdout))
    print("wrote", out.relative_to(Path(__file__).parent))


def main():
    """<summary>Draw the presets and the plain selector, and pack the three texture themes.</summary>"""
    plain = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    save_png(plain, MEDIA / "selector.png")
    for name, draw in (("burst", burst), ("hearts", hearts), ("planes", planes)):
        picture = draw()
        path = OUT / ("%s.png" % name)
        save_png(picture, path)
        print("wrote", path.relative_to(Path(__file__).parent))
        pack_theme(name, picture)


if __name__ == "__main__":
    main()
