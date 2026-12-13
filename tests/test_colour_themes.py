#!/usr/bin/env python3
"""
<summary>
Tests for Light and Dim colours (roadmap item 23) that the spec test,
tests/test_colour_themes_spec.py, does not cover: the calendar's seasonal
theme beating the colour pick on its own dates, the two "every year"
switches letting the pick through, the seasonal colour files carrying
their own over twins so their look is unchanged, and the exact value
names in defaults.xml matching the literals they replaced.
</summary>
<remarks>
No Kodi is needed. The xbmc modules are stubbed in sys.modules before the
real service.py is imported, so update_theme and _theme_colours are the
shipped code; _jsonrpc is replaced with a recorder. Exits non zero when a
check fails.
Usage:
    python3 tests/test_colour_themes.py
</remarks>
"""
import os
import re
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
COLOURS = os.path.join(SKIN, "colors")
XML = os.path.join(SKIN, "xml")
INFO = {}
COND = {}
CALLS = []
FAILURES = []
# the literal each exact value name replaced, from the sweep of 03/12/2026
EXACT = {"heading": "FFFFFFFF", "bg_glass": "CC181C22", "bg_sheet": "F4181C22",
         "mark": "30FFFFFF", "hairline": "14FFFFFF", "bg_dialog": "FF181C22",
         "bg_osd": "E0181C22", "bg_info": "EE181C22", "bg_scrim": "C0101418",
         "bg_menu": "F2101418", "line": "40FFFFFF", "track": "20FFFFFF"}


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


class _Window:
    """<summary>Stand in for xbmcgui.Window that records Home properties.</summary>"""

    PROPS = {}

    def __init__(self, _id=0):
        """<summary>Any window id is accepted.</summary>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Keeps the value.</summary>"""
        self.PROPS[key] = value

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Drops the value.</summary>"""
        self.PROPS.pop(key, None)

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Returns the kept value or empty.</summary>"""
        return self.PROPS.get(key, "")


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda text: COND.get(text, False)
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda text, *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
    # LOOK-NOTICE: a colour pick changed with Skin Settings closed raises a notice
    xbmcgui.Dialog = type("Dialog", (), {"notification": lambda self, *a, **k: None})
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


def _helper(service):
    """
    <summary>Makes a bare helper instance with update_theme's state set and its
    moving parts stubbed.</summary>
    <param name="service">The imported service module.</param>
    <returns>The instance.</returns>
    """
    cls = next(c for c in vars(service).values()
               if isinstance(c, type) and "update_theme" in vars(c))
    h = object.__new__(cls)
    h._theme_seen = None
    h._theme_colours_ok = None
    h._theme_colours_at = 0.0
    h._season_seen = False
    h._intro_start = None
    h._theme_intro_check = lambda *a, **k: None
    h._theme_motion = lambda *a, **k: None
    # THEMES (08/12/2026): the font set and texture theme writers share the
    # call path and the fake JSON-RPC answers every setting with the colour
    # file, so they are switched off here; tests/test_themes.py covers them.
    h._theme_font = lambda *a, **k: False
    h._theme_skintheme = lambda *a, **k: False
    return h


def _run(service, h, current, colour_theme, theme="", when=(2026, 6, 15, 20, 0),
         seasonal_off=False, christmas_off=False):
    """
    <summary>Runs update_theme once at a frozen time and returns the colour set
    the service asked Kodi for, or None when it asked for nothing.</summary>
    <param name="service">The imported service module.</param>
    <param name="h">The helper instance.</param>
    <param name="current">What Kodi's colour setting holds.</param>
    <param name="colour_theme">Skin.String(colour_theme).</param>
    <param name="theme">Skin.String(theme), the seasonal pick.</param>
    <param name="when">Year, month, day, hour and minute of the frozen clock.</param>
    <param name="seasonal_off">Skin.HasSetting(theme_seasonal_off).</param>
    <param name="christmas_off">Skin.HasSetting(theme_christmas_off).</param>
    <returns>The value of the one Settings.SetSettingValue call, or None.</returns>
    """
    INFO.clear()
    INFO["Skin.String(colour_theme)"] = colour_theme
    INFO["Skin.String(theme)"] = theme
    COND.clear()
    COND["Skin.HasSetting(theme_seasonal_off)"] = seasonal_off
    COND["Skin.HasSetting(theme_christmas_off)"] = christmas_off
    CALLS.clear()
    h._theme_colours_ok = None
    h._theme_colours_at = 0.0
    h._theme_reload_at = None  # LOOK-RELOAD: each case starts with the reload gap free
    h._look_seen = None  # LOOK-NOTICE: each case is a fresh start, not a change the user made

    def jsonrpc(method, params=None):
        """<summary>Stand in for Kodi's JSON-RPC: records the call and answers with the current colour file.</summary>"""
        CALLS.append((method, params))
        if method == "Settings.GetSettingValue":
            return {"result": {"value": current}}
        return {"result": True}
    service._jsonrpc = jsonrpc
    frozen = time.struct_time((when[0], when[1], when[2], when[3], when[4], 0, 0, 1, -1))
    real = time.localtime
    time.localtime = lambda *_a: frozen
    try:
        h.update_theme()
    finally:
        time.localtime = real
    sets = [p["value"] for m, p in CALLS if m == "Settings.SetSettingValue"]
    if len(sets) > 1:
        fail("more than one colour set written in one tick: %s" % sets)
    return sets[0] if sets else None


def test_seasonal_dates():
    """
    <summary>The calendar's theme beats the colour pick on its own dates, and
    the every year switches hand the dates back to the pick.</summary>
    """
    print("running test_seasonal_dates")
    service = _stub_kodi()
    h = _helper(service)
    cases = [
        ("Halloween on 31 October over Light", dict(when=(2026, 10, 31, 20, 0), colour_theme="light"), "halloween"),
        ("Devil's Night on 30 October over Dim", dict(when=(2026, 10, 30, 20, 0), colour_theme="dim"), "halloween"),
        ("Christmas Eve over Light", dict(when=(2026, 12, 24, 20, 0), colour_theme="light"), "christmas"),
        ("Christmas Day over Dim", dict(when=(2026, 12, 25, 12, 0), colour_theme="dim"), "christmas"),
        ("Halloween switched off lets Light through", dict(when=(2026, 10, 31, 20, 0), colour_theme="light", seasonal_off=True), "light"),
        ("Christmas switched off lets Dim through", dict(when=(2026, 12, 25, 12, 0), colour_theme="dim", christmas_off=True), "dim"),
        ("1 November is Light again", dict(when=(2026, 11, 1, 0, 30), colour_theme="light"), "light"),
        ("27 December is Dim again", dict(when=(2026, 12, 27, 0, 30), colour_theme="dim"), "dim"),
    ]
    for label, kw, want in cases:
        got = _run(service, h, "SKINDEFAULT", **kw)
        if got != want:
            fail("%s: wanted %s, the service asked for %s" % (label, want, got))
        name = _Window.PROPS.get("theme_name", "")
        if want in ("light", "dim") and name:
            fail("%s: theme_name is %r for a colour set" % (label, name))
    # leaving the season returns a seasonal set to the pick, not to the default
    got = _run(service, h, "halloween", colour_theme="light", when=(2026, 11, 1, 0, 30))
    if got != "light":
        fail("after Halloween with Light picked, wanted light, got %s" % got)
    print("  %d date cases checked" % (len(cases) + 1))


def _colours(name):
    """
    <summary>Reads one colour file into a dict of name to AARRGGBB.</summary>
    <param name="name">The file's base name without .xml.</param>
    <returns>The dict.</returns>
    """
    with open(os.path.join(COLOURS, name + ".xml"), encoding="utf-8") as fh:
        return dict(re.findall(r'<color name="([^"]+)">([0-9A-Fa-f]{8})</color>', fh.read()))


def test_seasonal_files_keep_their_look():
    """
    <summary>halloween.xml and christmas.xml carry the over names equal to their
    own text and greys, and bg_home equal to their bg, so the OSDs and Home
    draw in the seasonal colours they drew in before the names existed.</summary>
    """
    print("running test_seasonal_files_keep_their_look")
    for name in ("halloween", "christmas"):
        c = _colours(name)
        for over, twin in (("text_over", "text"), ("text_over_dim", "text_dim"),
                           ("grey_over", "grey_mid"), ("bg_glass", "bg_panel"), ("bg_home", "bg")):
            if over not in c:
                fail("%s.xml has no %s" % (name, over))
            elif c[over].upper() != c[twin].upper():
                fail("%s.xml: %s is %s but %s is %s" % (name, over, c[over], twin, c[twin]))
    print("  2 seasonal files checked")


def test_exact_names_match_their_literals():
    """
    <summary>Every name added to stand for a literal the sweep removed holds
    that literal's value in defaults.xml, so the default set draws the same
    pixels as before; and light.xml and dim.xml define each of them.</summary>
    """
    print("running test_exact_names_match_their_literals")
    d = _colours("defaults")
    for name, literal in EXACT.items():
        if d.get(name, "").upper() != literal:
            fail("defaults.xml: %s is %s, the literal it replaced was %s" % (name, d.get(name), literal))
    for theme in ("light", "dim"):
        c = _colours(theme)
        for name in ("heading", "bg_glass", "bg_sheet", "mark", "hairline"):
            if name not in c:
                fail("%s.xml does not define %s" % (theme, name))
    light = _colours("light")
    for name in ("heading", "mark", "hairline"):
        if light.get(name, "")[2:].upper() != "000000" and name != "heading":
            fail("light.xml: %s should be a translucent black, is %s" % (name, light.get(name)))
    if light.get("heading", "").upper() != light.get("text", "").upper():
        fail("light.xml: heading should equal text so titles on pale panels read, is %s" % light.get("heading"))
    print("  %d names checked" % len(EXACT))


def test_white_text_never_sits_on_a_themed_panel():
    """
    <summary>No window keeps a fixed white textcolor on a panel that follows the
    theme: the four custom windows, the volume disc and the next episode card
    use heading, which light.xml turns dark.</summary>
    """
    print("running test_white_text_never_sits_on_a_themed_panel")
    for name in ("Custom_1152_About.xml", "Custom_1153_Stats.xml", "Custom_1154_Colophon.xml",
                 "Custom_1156_Actor.xml", "DialogVolumeBar.xml", "script-functional-nextcard.xml"):
        with open(os.path.join(XML, name), encoding="utf-8") as fh:
            if "<textcolor>white</textcolor>" in fh.read():
                fail("%s still has a white textcolor on a themed panel" % name)
    print("  6 windows checked")


if __name__ == "__main__":
    test_seasonal_dates()
    test_seasonal_files_keep_their_look()
    test_exact_names_match_their_literals()
    test_white_text_never_sits_on_a_themed_panel()
    if FAILURES:
        print("test_colour_themes: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_colour_themes: all checks passed")
