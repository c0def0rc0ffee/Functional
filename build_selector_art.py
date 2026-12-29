#!/usr/bin/env python3
"""
<summary>
Draws the selector presets (THEMES, LOOK-SELECTOR) into
skin.functional/media/selector/: burst.png (Comic Burst), hearts.png and
planes.png, the framed pictures shown behind a focused list row when the
Library List Selector or the Comic Book theme asks for one (LOOK-SHAPE:
posters and the Home menu take the whole shapes below instead);
media/selector.png, the plain white
focus fill every button uses; and the texture themes media/burst.xbt,
hearts.xbt and planes.xbt, each holding its preset as selector.png so the
buttons take the preset when Kodi's skin theme setting names it.
</summary>
<remarks>
Every picture is drawn here from shapes, nothing traced, as for
build_theme_art.py. Kodi draws the framed presets nine sliced (SelectorBack in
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
the old accent fill exactly. selector_tile.png (LOOK-TILE) is the Home menu
tile's focus: a 64 square with border.png's 4 pixel white outline and a
clear middle, which sliced at 20 draws the same outline as border.png at
4. LOOK-SPLIT: the texture themes no longer carry it, so the Home menu's
selector (its own row) never follows the buttons'; its presets are drawn
by the Home menu's shadow row instead.

LOOK-BADGE: media/selector/badge_square.png and badge_round.png are white
masks Kodi multiplies the user's own picture by (the texture's diffuse), so
the picture is cut to a rounded square or a circle; badge_square_ring.png
and badge_round_ring.png are the matching outlines drawn over it in the
text on accent colour, so the badge stands off the accent fill. All four
are BADGE pixels square and Kodi scales them to the badge.

ROUND-SELECTOR: media/selector/glow_round.png is the Round Buttons selector's
Glow round a focused round Home button: a white ring, full strength on the
button's disc edge, fading outwards to the picture's edge and inwards over
ROUND_GLOW_INNER, drawn at twice the size Kodi shows it.

LOOK-FLASH: media/selector/glow.png is the Main Menu Selector's Glow round a focused
Home menu tile: a white rectangle edge at GLOW pixels in from each side,
full strength there, fading out over GLOW pixels outwards and over 8
inwards, with a clear middle. Kodi nine slices it at GLOW + 8 and pulses
its fade.

LOOK-FLASH, Flash: media/selector/flash.png is the Main Menu Selector's Flash, an
oval of lightning bolt points like a printed flash sticker, drawn white with
a darker grey edge, so the accent colour Kodi tints it with shows in two
shades. FLASH_W by FLASH_H, stretched to half as
large again as the tile, so its points reach over the gaps either side.
The points come from a fixed seed, so a rebuild draws the same picture.

LOOK-SHAPE, 12/12/2026: media/selector/shape_burst_tall.png and its five
fellows (burst, hearts and planes, each tall and wide) are the Main Menu and
Library Gallery Selector presets as one whole shape: a comic burst, a heart
or an aeroplane seen from above, drawn behind the focused tile or poster and
larger than it, so it reaches over the items either side. The inside is see
through (SHAPE_ALPHA), so what it covers shows dimly and the focused item on
top stays at full strength; the red or navy band and the ink edge are solid
so the shape still reads. Kodi stretches them, so tall is for posters and
wide for the Home menu tiles and wide thumbnails. burst.png, hearts.png and
planes.png stay as they were for the Sub Menu and Library List Selectors.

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
BADGE = 128  # LOOK-BADGE masks and rings, square
RING = 8     # ring width at BADGE size, about 3 pixels on a 48 pixel badge
GLOW = 24    # LOOK-FLASH: how far the glow reaches out from the tile's edge
ROUND_GLOW_SIZE = 228   # ROUND-SELECTOR: the round glow, twice its 114 pixels on screen
ROUND_GLOW_EDGE = 66    # ROUND-SELECTOR: the disc edge from the centre, twice the 33 a 70 pixel button's disc has
ROUND_GLOW_INNER = 16   # ROUND-SELECTOR: how far the glow fades in over the disc
FLASH_W, FLASH_H = 660, 360  # LOOK-FLASH: the flash, twice a 330 by 180 Big Picture
FLASH_TEETH = 15             # lightning bolt points round the oval
INK = (20, 20, 24, 255)
SHAPE_TALL = (400, 600)  # LOOK-SHAPE: behind a poster
SHAPE_WIDE = (600, 400)  # LOOK-SHAPE: behind a Home menu tile or a wide thumbnail
SHAPE_ALPHA = 150        # LOOK-SHAPE: the see through inside, of 255
SHAPE_INK = 3            # LOOK-SHAPE: ink edge, in final pixels
SHAPE_BAND = 6           # LOOK-SHAPE: coloured band inside the ink edge
BURST_POINTS = 14        # LOOK-SHAPE: points round the comic burst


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


def badge_art():
    """
    <summary>LOOK-BADGE: the two masks and two rings, Square (rounded corners) and Round.</summary>
    <returns>A dict of file name to picture.</returns>
    """
    s = BADGE * SS
    radius = s // 5
    out = {}
    for shape in ("square", "round"):
        mask = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ring = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        dm, dr = ImageDraw.Draw(mask), ImageDraw.Draw(ring)
        box = (0, 0, s - 1, s - 1)
        if shape == "square":
            dm.rounded_rectangle(box, radius=radius, fill=(255, 255, 255, 255))
            dr.rounded_rectangle(box, radius=radius, outline=(255, 255, 255, 255), width=RING * SS)
        else:
            dm.ellipse(box, fill=(255, 255, 255, 255))
            dr.ellipse(box, outline=(255, 255, 255, 255), width=RING * SS)
        out["badge_%s.png" % shape] = mask.resize((BADGE, BADGE), Image.LANCZOS)
        out["badge_%s_ring.png" % shape] = ring.resize((BADGE, BADGE), Image.LANCZOS)
    return out


def glow():
    """
    <summary>LOOK-FLASH: the Main Menu Selector's Glow, a soft white edge on a (GLOW + 8) * 3 square.</summary>
    <returns>The picture.</returns>
    <remarks>The edge is the square GLOW pixels in from each side; alpha is
    full on it, falls as (1 - d / GLOW) squared outside, so the corners
    round off of their own accord, and linearly to nothing 8 pixels
    inside.</remarks>
    """
    inner = 8
    size = (GLOW + inner) * 3
    lo, hi = GLOW, size - GLOW
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    px = img.load()
    for y in range(size):
        for x in range(size):
            cx, cy = x + 0.5, y + 0.5
            dx = max(lo - cx, 0.0, cx - hi)
            dy = max(lo - cy, 0.0, cy - hi)
            out = math.hypot(dx, dy)
            if out > 0:
                a = max(0.0, 1.0 - out / GLOW) ** 2
            else:
                into = min(cx - lo, hi - cx, cy - lo, hi - cy)
                a = max(0.0, 1.0 - into / inner)
            px[x, y] = (255, 255, 255, int(round(255 * a)))
    return img


def glow_round():
    """
    <summary>ROUND-SELECTOR, 29/12/2026: the Round Buttons selector's Glow, a soft white ring for a round Home button.</summary>
    <returns>The picture, ROUND_GLOW_SIZE square.</returns>
    <remarks>Drawn at twice the size it shows. The ring's full strength
    sits on the button's disc edge (ROUND_GLOW_EDGE from the centre);
    alpha falls as (1 - d / reach) squared outside it, as glow() does,
    and linearly to nothing ROUND_GLOW_INNER inside, so the icon on the
    disc stays clear.</remarks>
    """
    size = ROUND_GLOW_SIZE
    c = size / 2.0
    reach = c - ROUND_GLOW_EDGE
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    px = img.load()
    for y in range(size):
        for x in range(size):
            d = math.hypot(x + 0.5 - c, y + 0.5 - c) - ROUND_GLOW_EDGE
            if d > 0:
                a = max(0.0, 1.0 - d / reach) ** 2
            else:
                a = max(0.0, 1.0 + d / ROUND_GLOW_INNER)
            px[x, y] = (255, 255, 255, int(round(255 * a)))
    return img


def flash_points(cx, cy, rx, ry, scale, rng):
    """
    <summary>LOOK-FLASH: the outline of the flash, an oval of lightning bolt points.</summary>
    <param name="cx">Centre x.</param>
    <param name="cy">Centre y.</param>
    <param name="rx">Horizontal radius at the points.</param>
    <param name="ry">Vertical radius at the points.</param>
    <param name="scale">How far out each radius is, 1 for the full flash.</param>
    <param name="rng">The seeded random source, the same for every layer.</param>
    <returns>The polygon's points.</returns>
    <remarks>Each tooth is a bolt: a sharp point, a cut back inwards, a
    small kink outwards and a second cut, so the edge zigzags like
    lightning rather than a plain star.</remarks>
    """
    pts = []
    step = 2 * math.pi / FLASH_TEETH
    for i in range(FLASH_TEETH):
        base = i * step - math.pi / 2 + rng[i][0] * step * 0.15
        for frac, r in ((0.0, 0.93 + rng[i][1] * 0.07), (0.42, 0.68 + rng[i][2] * 0.04),
                        (0.55, 0.79 + rng[i][3] * 0.04), (0.82, 0.66 + rng[i][4] * 0.04)):
            a = base + frac * step
            pts.append((cx + rx * r * scale * math.cos(a), cy + ry * r * scale * math.sin(a)))
    return pts


def flash():
    """
    <summary>LOOK-FLASH: the Main Menu Selector's Flash picture.</summary>
    <returns>The picture, FLASH_W by FLASH_H.</returns>
    """
    import random
    gen = random.Random(1990)
    rng = [[gen.random() for _ in range(5)] for _ in range(FLASH_TEETH)]
    w, h = FLASH_W * SS, FLASH_H * SS
    img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    cx, cy, rx, ry = w / 2, h / 2, w / 2 - 2 * SS, h / 2 - 2 * SS
    d.polygon(flash_points(cx, cy, rx, ry, 1.0, rng), fill=(150, 150, 150, 255))
    d.polygon(flash_points(cx, cy, rx, ry, 0.93, rng), fill=(255, 255, 255, 255))
    return img.resize((FLASH_W, FLASH_H), Image.LANCZOS)


def burst_outline():
    """
    <summary>LOOK-SHAPE: the comic burst's outline in a unit box.</summary>
    <returns>Points with x and y from -1 to 1, y down.</returns>
    <remarks>Long and short points by turns, each nudged from a fixed seed
    so the burst looks hand drawn and a rebuild draws the same picture.</remarks>
    """
    import random
    gen = random.Random(1961)
    pts = []
    step = math.pi / BURST_POINTS
    for i in range(BURST_POINTS * 2):
        if i % 2 == 0:
            r = 0.86 + gen.random() * 0.14
        else:
            r = 0.60 + gen.random() * 0.06
        a = i * step - math.pi / 2 + (gen.random() - 0.5) * step * 0.3
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


def heart_outline():
    """
    <summary>LOOK-SHAPE: a heart's outline in a unit box, from the classic parametric curve.</summary>
    <returns>Points with x and y from -1 to 1, y down, touching all four sides.</returns>
    """
    raw = []
    for i in range(240):
        t = 2 * math.pi * i / 240
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        raw.append((x, -y))
    xs, ys = [q[0] for q in raw], [q[1] for q in raw]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    hx, hy = (max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2
    return [((x - cx) / hx, (y - cy) / hy) for x, y in raw]


def plane_outline():
    """
    <summary>LOOK-SHAPE: an aeroplane seen from above, nose up, in a unit box.</summary>
    <returns>Points with x and y from -1 to 1, y down.</returns>
    <remarks>The wings span the whole width, so they reach out either side
    of the item in front; the nose shows above it and the tail below.</remarks>
    """
    right = [(0.0, -1.0), (0.10, -0.86), (0.16, -0.62), (0.17, -0.26), (1.0, 0.14), (1.0, 0.33),
             (0.17, 0.22), (0.14, 0.62), (0.52, 0.82), (0.52, 0.95), (0.08, 0.88), (0.0, 1.0)]
    left = [(-x, y) for x, y in reversed(right[1:-1])]
    return right + left


def shape(outline, size, fill, band):
    """
    <summary>LOOK-SHAPE: one whole shape selector: a see through inside, a solid band and an ink edge.</summary>
    <param name="outline">Unit box points from burst_outline, heart_outline or plane_outline.</param>
    <param name="size">(width, height) of the picture.</param>
    <param name="fill">The inside's colour, RGB; SHAPE_ALPHA is added.</param>
    <param name="band">The band's colour, RGB.</param>
    <returns>The picture.</returns>
    <remarks>The band and the edge are lines drawn along the outline at
    twice their width, then everything outside the outline is cut away, so
    each keeps an even width however thin the shape gets.</remarks>
    """
    w, h = size[0] * SS, size[1] * SS
    pad = 2 * SS
    pts = [(w / 2 + x * (w / 2 - pad), h / 2 + y * (h / 2 - pad)) for x, y in outline]
    ring = pts + pts[:2]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    img = Image.new("RGBA", (w, h), tuple(fill) + (SHAPE_ALPHA,))
    d = ImageDraw.Draw(img)
    d.line(ring, fill=tuple(band) + (255,), width=2 * (SHAPE_INK + SHAPE_BAND) * SS, joint="curve")
    d.line(ring, fill=INK, width=2 * SHAPE_INK * SS, joint="curve")
    clear = Image.new("RGBA", (w, h), tuple(fill) + (0,))
    img = Image.composite(img, clear, mask)
    return img.resize(size, Image.LANCZOS)


def shape_art():
    """
    <summary>LOOK-SHAPE: the six shape selectors, each preset tall and wide.</summary>
    <returns>A dict of file name to picture.</returns>
    """
    presets = (("burst", burst_outline(), (255, 214, 64), (230, 57, 70)),
               ("hearts", heart_outline(), (255, 182, 203), (200, 30, 70)),
               ("planes", plane_outline(), (150, 205, 245), (30, 60, 120)))
    out = {}
    for name, outline, fill, band in presets:
        for aspect, size in (("tall", SHAPE_TALL), ("wide", SHAPE_WIDE)):
            out["shape_%s_%s.png" % (name, aspect)] = shape(outline, size, fill, band)
    return out


def tile_outline():
    """
    <summary>LOOK-TILE: the plain Home tile focus, border.png's 4 pixel white outline on a 64 square.</summary>
    <returns>The picture.</returns>
    """
    img = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    ImageDraw.Draw(img).rectangle((4, 4, 59, 59), fill=(0, 0, 0, 0))
    return img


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
    """<summary>Draw the presets, the plain selector, the plain tile outline, the badges, the shapes, the glow and the flash, and pack the three texture themes.</summary>"""
    plain = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    save_png(plain, MEDIA / "selector.png")
    save_png(tile_outline(), MEDIA / "selector_tile.png")
    save_png(glow(), OUT / "glow.png")
    print("wrote", (OUT / "glow.png").relative_to(Path(__file__).parent))
    save_png(glow_round(), OUT / "glow_round.png")
    print("wrote", (OUT / "glow_round.png").relative_to(Path(__file__).parent))
    save_png(flash(), OUT / "flash.png")
    print("wrote", (OUT / "flash.png").relative_to(Path(__file__).parent))
    for name, picture in badge_art().items():
        save_png(picture, OUT / name)
        print("wrote", (OUT / name).relative_to(Path(__file__).parent))
    for name, picture in shape_art().items():
        save_png(picture, OUT / name)
        print("wrote", (OUT / name).relative_to(Path(__file__).parent))
    for name, draw in (("burst", burst), ("hearts", hearts), ("planes", planes)):
        picture = draw()
        path = OUT / ("%s.png" % name)
        save_png(picture, path)
        print("wrote", path.relative_to(Path(__file__).parent))
        pack_theme(name, picture)


if __name__ == "__main__":
    main()
