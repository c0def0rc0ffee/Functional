#!/usr/bin/env python3
"""
<summary>
Tests for the wallpaper accent sampler (roadmap item 24) beyond the spec
test: the dominance rule found on the live Kodi, where a golden picture
with a few vivid purple posters must give gold, not purple; a picture of
two equal vivid patches gives one of them and the same one every time;
a picture that is colour in one corner only still answers with that
colour; and the worker's read path: the texture cache asked first with the
unwrapped URL, a failed read kept for a retry without touching the colour
on screen, a late sample for a pick that moved on left unpublished, the
colour put back after a skin reload, and a log tag that names nothing.
</summary>
<remarks>
No Kodi is needed. The sampler is a module level function of service.py,
imported with the xbmc modules stubbed the way tests/test_accent_text.py
does it. Exits non zero when a check fails.
Usage:
    python3 tests/test_wallpaper_accent.py
</remarks>
"""
import colorsys
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda _text: False
    xbmc.getInfoLabel = lambda _label: ""
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, _id=0: None,
                                         "getProperty": lambda self, _k: "",
                                         "setProperty": lambda self, _k, _v: None,
                                         "clearProperty": lambda self, _k: None})
    xbmcgui.Dialog = type("Dialog", (), {})
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
        "info", "warning", "error")
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
        getLocalizedString=lambda _sid: "", getAddonInfo=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p
    xbmcvfs.exists = lambda _p: False
    xbmcvfs.mkdirs = lambda _p: True
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


def hue_of(colour):
    """
    <summary>The hue of an AARRGGBB colour in degrees.</summary>
    <param name="colour">Eight hex digits.</param>
    <returns>0 to 360.</returns>
    """
    red, green, blue = (int(colour[i:i + 2], 16) / 255.0 for i in (2, 4, 6))
    return colorsys.rgb_to_hsv(red, green, blue)[0] * 360


def near(hue, target, within=20):
    """
    <summary>Whether a hue is within a band of a target, the circle respected.</summary>
    <param name="hue">Degrees.</param>
    <param name="target">Degrees.</param>
    <param name="within">Half width in degrees.</param>
    <returns>True when close enough.</returns>
    """
    diff = abs(hue - target) % 360
    return min(diff, 360 - diff) <= within


def test_gold_beats_small_purple(service):
    """
    <summary>The Flash case from the live Kodi: a large golden glow with a few
    vivid purple posters and a dark third gives a gold accent.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_gold_beats_small_purple")
    pixels = [(230, 150, 40)] * 1500 + [(90, 20, 140)] * 300 + [(30, 30, 30)] * 500
    colour = service.wallpaper_accent(pixels)
    if not near(hue_of(colour), 35):
        fail("golden picture gave %s, hue %.0f, wanted about 35" % (colour, hue_of(colour)))


def test_two_equal_patches_pick_one_and_stay(service):
    """
    <summary>Two equal vivid patches give one of the two hues, and the same
    one on every call, so a slideshow picture never flickers between accents.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_two_equal_patches_pick_one_and_stay")
    pixels = [(220, 30, 30)] * 800 + [(30, 60, 220)] * 800
    first = service.wallpaper_accent(pixels)
    hue = hue_of(first)
    if not (near(hue, 0) or near(hue, 230)):
        fail("two patches gave %s, hue %.0f, neither red nor blue" % (first, hue))
    for _ in range(5):
        if service.wallpaper_accent(list(pixels)) != first:
            fail("two patches gave a different answer on a later call")
            break


def test_colour_in_one_corner_counts(service):
    """
    <summary>A grey picture with colour in a corner answers with that colour,
    since grey pixels carry no saturation to outvote it.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_colour_in_one_corner_counts")
    pixels = [(128, 128, 128)] * 2200 + [(20, 160, 60)] * 100
    colour = service.wallpaper_accent(pixels)
    if not near(hue_of(colour), 137):
        fail("corner of green gave %s, hue %.0f" % (colour, hue_of(colour)))


def _helper(service):
    """
    <summary>A bare helper with the wallpaper state set and its moving parts recorded.</summary>
    <param name="service">The imported service module.</param>
    <returns>(instance, published properties dict).</returns>
    """
    cls = next(c for c in vars(service).values()
               if isinstance(c, type) and "update_wallpaper_accent" in vars(c))
    h = object.__new__(cls)
    h._wall_pick = "wallpaper"
    h._wall_source = None
    h._wall_thread = None
    h._wall_cache = {}
    h._wall_failed = {}
    props = {}
    h._theme_prop = lambda key, value: props.__setitem__(key, value)
    h._spawn_dialog = lambda *a, **k: None
    return h, props


def _png_bytes(colour, size=(64, 40)):
    """
    <summary>A small PNG of one colour, as bytes, through Pillow.</summary>
    <param name="colour">(red, green, blue).</param>
    <param name="size">Width and height.</param>
    <returns>The file's bytes.</returns>
    """
    import io
    from PIL import Image
    img = Image.new("RGB", size, colour)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


class _File:
    """<summary>Stand in for xbmcvfs.File over a dict of path to bytes.</summary>"""

    STORE = {}

    def __init__(self, path, *_a):
        """<summary>Remembers the path.</summary>"""
        self.path = path

    def __enter__(self):
        """<summary>Returns itself.</summary>"""
        return self

    def __exit__(self, *_a):
        """<summary>Nothing to close.</summary>"""

    def readBytes(self, _cap):  # noqa: N802 (Kodi API)
        """<summary>The stored bytes, or b"" for a path with none.</summary>"""
        return bytearray(self.STORE.get(self.path, b""))


def test_worker_reads_the_cache_copy_first(service):
    """
    <summary>_wall_worker unwraps an image:// name, asks Kodi's texture cache
    for the URL, reads the cached copy under special://thumbnails, samples it
    and publishes while the pick and picture still stand.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_worker_reads_the_cache_copy_first")
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("  PIL missing on this box, skipped")
        return
    h, props = _helper(service)
    source = "image://https%3a%2f%2fexample.test%2fItems%2f1%2fImages%2fBackdrop/"
    asked = []

    def jsonrpc(method, params=None):
        """<summary>Stand in for Kodi's JSON-RPC: records the call and answers with one cached texture.</summary>"""
        asked.append((method, params))
        return {"result": {"textures": [{"cachedurl": "a/abc123.jpg"}]}}
    service._jsonrpc = jsonrpc
    sys.modules["xbmcvfs"].File = _File
    sys.modules["xbmcvfs"].translatePath = lambda p: p.replace("special://thumbnails/", "/thumbs/")
    service.xbmcvfs = sys.modules["xbmcvfs"]
    _File.STORE.clear()
    _File.STORE["/thumbs/a/abc123.jpg"] = _png_bytes((20, 160, 60))
    h._wall_source = source
    h._wall_worker(source)
    if not asked or asked[0][0] != "Textures.GetTextures":
        fail("the worker did not ask the texture cache first: %r" % asked[:1])
    else:
        flt = (asked[0][1] or {}).get("filter") or {}
        if flt.get("value") != "https://example.test/Items/1/Images/Backdrop":
            fail("the texture filter did not carry the unwrapped URL: %r" % flt)
    colour = props.get("accent_wallpaper", "")
    if not colour or not near(hue_of(colour), 137):
        fail("the cached copy was not sampled to green: %r" % props)
    if h._wall_cache.get(source) != colour:
        fail("the colour was not kept per picture")
    if props.get("accent_wallpaper_hi") != service.accent_highlight(colour):
        fail("the highlight does not follow the sampled colour")


def test_worker_keeps_the_last_colour_on_a_failed_read(service):
    """
    <summary>A picture that cannot be read is noted for a retry and nothing is
    published or cached, so the last good colour stays on screen.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_worker_keeps_the_last_colour_on_a_failed_read")
    h, props = _helper(service)
    service._jsonrpc = lambda method, params=None: {}
    sys.modules["xbmcvfs"].File = _File
    _File.STORE.clear()
    h._wall_source = "/pictures/missing.jpg"
    h._wall_worker("/pictures/missing.jpg")
    if props:
        fail("a failed read published %r" % props)
    if "/pictures/missing.jpg" in h._wall_cache:
        fail("a failed read was cached")
    if "/pictures/missing.jpg" not in h._wall_failed:
        fail("a failed read was not noted for a retry")


def test_worker_drops_a_sample_the_pick_moved_on_from(service):
    """
    <summary>A sample that finishes after the pick or the picture moved on
    is kept for the cache but not published.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_worker_drops_a_sample_the_pick_moved_on_from")
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("  PIL missing on this box, skipped")
        return
    h, props = _helper(service)
    service._jsonrpc = lambda method, params=None: {}
    sys.modules["xbmcvfs"].File = _File
    _File.STORE.clear()
    _File.STORE["/pictures/wall.jpg"] = _png_bytes((200, 40, 40))
    h._wall_source = "/pictures/wall.jpg"
    h._wall_pick = "blue"
    h._wall_worker("/pictures/wall.jpg")
    if props:
        fail("a sample for a pick that moved on was published: %r" % props)
    if "/pictures/wall.jpg" not in h._wall_cache:
        fail("the late sample was not kept for next time")


def test_tick_puts_the_colour_back_after_a_reload(service):
    """
    <summary>With the picture unchanged, a tick republishes the cached colour,
    which is what restores it after Kodi drops the Home properties on a skin
    reload.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_tick_puts_the_colour_back_after_a_reload")
    h, props = _helper(service)
    service.xbmc.getInfoLabel = lambda label: {"Skin.String(accent_color)": "wallpaper"}.get(label, "")
    service.xbmcgui.Window = type("W", (), {"__init__": lambda self, _id=0: None,
                                           "getProperty": lambda self, k: "/pictures/wall.jpg" if k == "home_bg_fanart" else ""})
    h._wall_cache["/pictures/wall.jpg"] = "FFC83232"
    h._wall_source = "/pictures/wall.jpg"
    h.update_wallpaper_accent()
    if props.get("accent_wallpaper") != "FFC83232":
        fail("an unchanged picture did not republish its colour: %r" % props)


def test_log_tag_never_names_the_picture(service):
    """
    <summary>The log tag for a picture carries none of its address: not the
    host, the file name, a query or a token.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_log_tag_never_names_the_picture")
    url = "http://jf.example.test:8096/Items/abc/Images/Backdrop/0?tag=1234&api_key=SECRETSECRET"
    tag = service._wall_short(url)
    for part in ("jf", "example", "Backdrop", "SECRET", "api_key", "1234"):
        if part in tag:
            fail("the log tag %r carries %r from the address" % (tag, part))
    if len(tag) != 8 or service._wall_short(url) != tag:
        fail("the log tag should be eight stable hex digits, got %r" % tag)


if __name__ == "__main__":
    svc = _stub_kodi()
    test_gold_beats_small_purple(svc)
    test_two_equal_patches_pick_one_and_stay(svc)
    test_colour_in_one_corner_counts(svc)
    test_worker_reads_the_cache_copy_first(svc)
    test_worker_keeps_the_last_colour_on_a_failed_read(svc)
    test_worker_drops_a_sample_the_pick_moved_on_from(svc)
    test_tick_puts_the_colour_back_after_a_reload(svc)
    test_log_tag_never_names_the_picture(svc)
    if FAILURES:
        print("test_wallpaper_accent: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_wallpaper_accent: all checks passed")
