"""
<summary>
Generate the home corner icons as combined disc+glyph PNGs.
</summary>
<remarks>
Each PNG has:
  * an alpha~80 white disc (so colordiffuse tints it semi-strong)
  * an alpha=255 white glyph (cog / 2x2 grid / power / star / lines / bars / person) on top

When Kodi colordiffuses the texture, the disc appears as a darker shade
of the target colour while the glyph appears full-strength, giving
contrast on both focused (accent) and unfocused (bg_panel) buttons.
The icon is then a single texture on a normal <button>, which keeps it
focus-navigable inside its grouplist parent.

ICON-STABLE: an icon already on disc is kept; run with the word "redraw"
(python3 build_home_icons.py redraw) to draw all seven again.

ROUND-SELECTOR: each icon is also written as home_NAME_glyph.png, the glyph
without the disc (see glyph_only), which the Round Buttons selector draws
over the user's own picture.
</remarks>
"""
import sys
from PIL import Image, ImageDraw
from math import cos, sin, radians
from pathlib import Path

OUT = Path(__file__).parent / "skin.functional" / "media" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

SIZE = 128
TRANS = (0, 0, 0, 0)
DISC_ALPHA = 90               # semi-transparent disc
DISC_COLOUR = (255, 255, 255, DISC_ALPHA)
GLYPH_COLOUR = (255, 255, 255, 255)


def base_disc():
    """
    <summary>
    Start a new icon: a transparent canvas with the semi-transparent white disc.
    </summary>
    <returns>The image and its ImageDraw handle, ready for a glyph.</returns>
    """
    img = Image.new("RGBA", (SIZE, SIZE), TRANS)
    d = ImageDraw.Draw(img)
    d.ellipse([4, 4, SIZE - 4, SIZE - 4], fill=DISC_COLOUR)
    return img, d


def cog(path: Path):
    """
    <summary>
    Eight tooth cog with the centre punched back to the disc, for the Settings button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    cx, cy = SIZE / 2, SIZE / 2
    teeth = 8
    inner_r = 14
    outer_r = 36
    base_r = 27
    half = 11

    pts = []
    step = 360 / teeth
    for i in range(teeth):
        a = i * step - 90
        for ang, r in (
            (a - half, base_r),
            (a - half * 0.55, outer_r),
            (a + half * 0.55, outer_r),
            (a + half, base_r),
        ):
            pts.append((cx + r * cos(radians(ang)), cy + r * sin(radians(ang))))
        nxt = (i + 1) * step - 90 - half
        for k in (1, 2):
            ang = a + half + (nxt - a - half) * k / 3
            pts.append((cx + base_r * cos(radians(ang)), cy + base_r * sin(radians(ang))))
    d.polygon(pts, fill=GLYPH_COLOUR)
    # Punch centre hole back to transparent.
    d.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=TRANS)
    # Restore the disc inside the hole so we don't punch through the background.
    d.ellipse([cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r], fill=DISC_COLOUR)
    img.save(path)


def puzzle(path: Path):
    """
    <summary>
    2x2 grid of rounded squares, for the Add-ons button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    pad = 36
    gap = 6
    side = (SIZE - 2 * pad - gap) // 2
    for row in range(2):
        for col in range(2):
            x = pad + col * (side + gap)
            y = pad + row * (side + gap)
            d.rounded_rectangle([x, y, x + side, y + side], radius=4, fill=GLYPH_COLOUR)
    img.save(path)


def power(path: Path):
    """
    <summary>
    Power symbol: an open ring with a vertical bar through the gap at the top, for the Power button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    cx, cy = SIZE / 2, SIZE / 2
    ring_outer = 32
    ring_inner = 24
    d.pieslice(
        [cx - ring_outer, cy - ring_outer, cx + ring_outer, cy + ring_outer],
        start=-65,
        end=245,
        fill=GLYPH_COLOUR,
    )
    # Clear interior of the ring.
    d.ellipse([cx - ring_inner, cy - ring_inner, cx + ring_inner, cy + ring_inner], fill=TRANS)
    d.ellipse([cx - ring_inner, cy - ring_inner, cx + ring_inner, cy + ring_inner], fill=DISC_COLOUR)
    # Widen the gap at the top so the vertical bar sits cleanly.
    bar_w = 10
    d.rectangle([cx - bar_w / 2 - 2, 4, cx + bar_w / 2 + 2, cy - 4], fill=TRANS)
    d.rectangle([cx - bar_w / 2 - 2, 4, cx + bar_w / 2 + 2, cy - 4], fill=DISC_COLOUR)
    # Vertical bar.
    d.rounded_rectangle([cx - bar_w / 2, cy - 38, cx + bar_w / 2, cy - 8], radius=3, fill=GLYPH_COLOUR)
    img.save(path)


def star(path: Path):
    """
    <summary>
    Five point star with the first point straight up, for the Favourites button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    cx, cy = SIZE / 2, SIZE / 2
    outer_r = 38
    inner_r = 15
    pts = []
    # 5-point star: alternate outer/inner vertices, first point straight up.
    for i in range(10):
        ang = radians(-90 + i * 36)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append((cx + r * cos(ang), cy + r * sin(ang)))
    d.polygon(pts, fill=GLYPH_COLOUR)
    img.save(path)


def lines(path: Path):
    """
    <summary>
    Three rounded horizontal bars, for the Lists corner button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    bar_w, bar_h, gap = 60, 12, 10
    x0 = (SIZE - bar_w) / 2
    top = (SIZE - (3 * bar_h + 2 * gap)) / 2
    for i in range(3):
        y = top + i * (bar_h + gap)
        d.rounded_rectangle([x0, y, x0 + bar_w, y + bar_h], radius=bar_h / 2, fill=GLYPH_COLOUR)
    img.save(path)


def bars(path: Path):
    """
    <summary>
    Three rising vertical bars, for the Stats corner button.
    </summary>
    <param name="path">Where the PNG is written.</param>
    """
    img, d = base_disc()
    bar_w, gap = 14, 10
    heights = (26, 44, 62)
    total_w = 3 * bar_w + 2 * gap
    x = (SIZE - total_w) / 2
    base = SIZE / 2 + 31
    for h in heights:
        d.rounded_rectangle([x, base - h, x + bar_w, base], radius=4, fill=GLYPH_COLOUR)
        x += bar_w + gap
    img.save(path)


def person(path: Path):
    """
    <summary>
    Head and shoulders, for the Switch profile corner button (PROFILE-BUTTON).
    </summary>
    <param name="path">Where the PNG is written.</param>
    <remarks>
    The shoulders are the top half of an ellipse cut flat at the base, so the
    glyph sits centred in the disc with the same margin as the others.
    </remarks>
    """
    img, d = base_disc()
    cx = SIZE / 2
    head_r = 15
    head_cy = 47
    d.ellipse([cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r], fill=GLYPH_COLOUR)
    sh_w, sh_top, sh_base = 31, 68, 90
    d.pieslice([cx - sh_w, sh_top, cx + sh_w, sh_top + 2 * (sh_base - sh_top)], 180, 360, fill=GLYPH_COLOUR)
    img.save(path)


def glyph_only(src: Path, dst: Path):
    """
    <summary>
    ROUND-SELECTOR, 29/12/2026: write a copy of a corner icon with the disc
    taken away, leaving the white glyph alone on a clear ground.
    </summary>
    <param name="src">The combined disc and glyph PNG.</param>
    <param name="dst">Where the glyph only PNG is written.</param>
    <remarks>
    The Round Buttons selector draws this over your own picture, where the
    button's own texture is switched clear, because a button cannot show
    its glyph without its disc. Alpha at or under the disc's becomes
    nothing and the rest is stretched back to the full range, so a glyph
    edge that blends into the disc stays smooth.
    </remarks>
    """
    img = Image.open(src).convert("RGBA")
    span = 255 - DISC_ALPHA
    alpha = img.getchannel("A").point(lambda a: 0 if a <= DISC_ALPHA else round((a - DISC_ALPHA) * 255 / span))
    out = Image.new("RGBA", img.size, (255, 255, 255, 0))
    out.putalpha(alpha)
    out.save(dst)


# ICON-STABLE, 29/12/2026: an icon that is already there is kept unless
# "redraw" is given, so a run on a machine whose drawing library smooths
# edges a little differently does not change the shipped pictures.
DRAWERS = (("settings", cog), ("addons", puzzle), ("power", power), ("favourites", star),
           ("lists", lines), ("stats", bars), ("profile", person))
REDRAW = "redraw" in sys.argv[1:]
for name, draw in DRAWERS:
    target = OUT / ("home_%s.png" % name)
    if REDRAW or not target.exists():
        draw(target)
        print("Wrote:", target.name)
    else:
        print("Kept:", target.name)
for name in ("settings", "addons", "power", "favourites", "lists", "stats", "profile"):
    glyph_only(OUT / ("home_%s.png" % name), OUT / ("home_%s_glyph.png" % name))
print("Wrote the glyph only copies: home_NAME_glyph.png")
