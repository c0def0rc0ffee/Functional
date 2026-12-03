#!/usr/bin/env python3
"""
<summary>
Spec tests for roadmap item 24, Accent that follows the background: the
wallpaper_accent and accent_highlight functions, the Pillow pipeline the
service runs on a picture, the update_wallpaper_accent helper method, the
skin XML, strings and add-on wiring, and the rule that the feature is off
unless the Accent Colour row has been set to wallpaper.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: xbmc, xbmcgui, xbmcaddon and
xbmcvfs are stubbed in sys.modules before service.py is imported. Pillow is
used to build test pictures in memory; when it is missing the Pillow backed
checks are skipped with a printed note. Each check prints one PASS, FAIL or
SKIP line and the script exits 1 when any check fails. Colours are AARRGGBB.

Usage:
    python3 tests/test_wallpaper_accent_spec.py
</remarks>
"""
import colorsys
import io
import os
import re
import sys
import types
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")

INFO = {}
WINPROPS = {}
FAILURES = []

FANART = "image://https%3a%2f%2fexample.test%2ffanart.jpg/"
PROPS = ("accent_wallpaper", "accent_wallpaper_hi", "accent_wallpaper_text")


def check(name, ok, detail=""):
    """
    <summary>Records and prints the result of one check.</summary>
    <param name="name">What the check is about.</param>
    <param name="ok">True when it holds.</param>
    <param name="detail">Why it failed, shown only on failure.</param>
    <returns>The value of ok.</returns>
    """
    if ok:
        print("PASS: " + name)
    else:
        FAILURES.append(name)
        print("FAIL: %s%s" % (name, (" (" + detail + ")") if detail else ""))
    return bool(ok)


class _Window:
    """<summary>Stand in for xbmcgui.Window: reads properties from WINPROPS.</summary>"""

    def __init__(self, _id=0):
        """<summary>Any window id is accepted.</summary>
        <param name="_id">The window id, ignored.</param>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Stores a property in WINPROPS.</summary>
        <param name="key">The property name.</param>
        <param name="value">The value.</param>"""
        WINPROPS[key] = value

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Reads a property from WINPROPS.</summary>
        <param name="key">The property name.</param>
        <returns>The value, or an empty string.</returns>"""
        return WINPROPS.get(key, "")


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    <remarks>getInfoLabel answers from INFO and Window properties from WINPROPS.</remarks>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda _text: False
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda text, *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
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


def hsv(colour):
    """
    <summary>Converts an eight digit AARRGGBB string to HSV.</summary>
    <param name="colour">The colour string.</param>
    <returns>(hue in degrees, saturation, value).</returns>
    """
    r, g, b = (int(colour[i:i + 2], 16) / 255.0 for i in (2, 4, 6))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    return h * 360.0, s, v


def hue_gap(a, b):
    """
    <summary>The shortest distance between two hues on the colour wheel.</summary>
    <param name="a">First hue in degrees.</param>
    <param name="b">Second hue in degrees.</param>
    <returns>The gap in degrees, 0 to 180.</returns>
    """
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def is_hex8(value):
    """
    <summary>Whether a value is exactly eight hex digits.</summary>
    <param name="value">Any value.</param>
    <returns>True for an eight digit hex string.</returns>
    """
    return isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{8}", value) is not None


def rule_highlight(value):
    """
    <summary>The brief's highlight rule, written independently.</summary>
    <param name="value">An eight digit colour.</param>
    <returns>Alpha kept, each channel c + (255 - c) // 3.</returns>
    """
    chans = [int(value[i:i + 2], 16) for i in (2, 4, 6)]
    return value[:2].upper() + "".join("%02X" % (c + (255 - c) // 3) for c in chans)


def rule_shade(value):
    """
    <summary>The brief's text shade rule, written independently.</summary>
    <param name="value">An eight digit colour.</param>
    <returns>"dark" from YIQ 128 up, otherwise "light".</returns>
    """
    r, g, b = (int(value[i:i + 2], 16) for i in (2, 4, 6))
    return "dark" if 0.299 * r + 0.587 * g + 0.114 * b >= 128 else "light"


def test_wallpaper_accent(service):
    """
    <summary>Checks wallpaper_accent and accent_highlight on the brief's
    pictures: one vivid colour, a small vivid patch on grey, near black, very
    pale, pure grey, determinism, and the highlight rule.</summary>
    <param name="service">The imported service module.</param>
    """
    fn = service.wallpaper_accent
    out = fn([(200, 30, 30)] * 2000)
    ok = is_hex8(out) and out[:2].upper() == "FF"
    h, s, v = hsv(out) if ok else (999, 0, 0)
    check("one vivid red picture gives a red accent of FF alpha",
          ok and min(h, 360 - h) <= 10 and s >= 0.55 and 0.55 <= v <= 0.85, repr(out))

    out = fn([(120, 120, 120)] * 1900 + [(20, 40, 220)] * 100)
    h = hsv(out)[0] if is_hex8(out) else 999
    check("a small vivid blue patch beats a large grey area",
          is_hex8(out) and hue_gap(h, 230) <= 15, repr(out))

    out = fn([(5, 5, 8)] * 2000)
    check("a nearly black picture still gives value of at least 0.55",
          is_hex8(out) and hsv(out)[2] >= 0.55, repr(out))

    out = fn([(250, 250, 240)] * 2000)
    check("a very pale picture gives value of at most 0.85",
          is_hex8(out) and hsv(out)[2] <= 0.85, repr(out))

    try:
        out = fn([(128, 128, 128)] * 2000)
        check("pure grey still returns an eight digit colour", is_hex8(out), repr(out))
    except Exception as exc:  # noqa: BLE001
        check("pure grey still returns an eight digit colour", False, "raised %r" % exc)

    pixels = [(200, 30, 30)] * 500 + [(30, 200, 30)] * 300 + [(90, 90, 90)] * 700
    check("the result is deterministic", fn(list(pixels)) == fn(list(pixels)))
    check("no pixels gives an empty string", fn([]) == "", repr(fn([])))
    check("an iterator of pixels is accepted", is_hex8(fn(iter([(200, 30, 30)] * 50))))

    # The brief says FF69AFEE, but its own rule gives 0xE5 + 26 // 3 = 0xED, so the rule decides.
    check("accent_highlight of FF1E88E5 follows the channel rule, FF69AFED",
          service.accent_highlight("FF1E88E5") == rule_highlight("FF1E88E5") == "FF69AFED",
          repr(service.accent_highlight("FF1E88E5")))
    check("accent_highlight keeps alpha", service.accent_highlight("801E88E5") == "8069AFED",
          repr(service.accent_highlight("801E88E5")))
    bad = [service.accent_highlight(b) for b in ("", "FFB300", "FFFFB3000", "GGFFB300", "amber")]
    check("accent_highlight of a non colour is empty", all(b == "" for b in bad), repr(bad))


def test_pillow_pipeline(service):
    """
    <summary>Runs an orange square on dark grey through the service's own
    steps: open, convert to RGB, thumbnail to 48 by 48, getdata.</summary>
    <param name="service">The imported service module.</param>
    <remarks>Skipped with a note when Pillow is not installed.</remarks>
    """
    try:
        from PIL import Image
    except ImportError:
        print("SKIP: Pillow is not installed, the picture pipeline check is skipped")
        return
    img = Image.new("RGB", (200, 120), (40, 40, 40))
    img.paste((240, 120, 20), (70, 30, 130, 90))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    buf.seek(0)
    pic = Image.open(buf).convert("RGB")
    pic.thumbnail((48, 48))
    out = service.wallpaper_accent(pic.getdata())
    h = hsv(out)[0] if is_hex8(out) else 999
    check("an orange square on dark grey gives an orange accent",
          is_hex8(out) and hue_gap(h, 30) <= 20, repr(out))


def find_helper_class(service):
    """
    <summary>Finds the class that holds update_wallpaper_accent.</summary>
    <param name="service">The imported service module.</param>
    <returns>The class, or None.</returns>
    """
    for obj in vars(service).values():
        if isinstance(obj, type) and hasattr(obj, "update_wallpaper_accent"):
            return obj
    return None


class _ThreadRecorder:
    """<summary>Stand in for threading.Thread that records, and never runs.</summary>"""

    made = []
    starts = []
    alive = False

    def __init__(self, *args, **kwargs):
        """<summary>Records the constructor call.</summary>
        <param name="args">Positional arguments.</param>
        <param name="kwargs">Keyword arguments, including daemon.</param>"""
        self.kwargs = kwargs
        _ThreadRecorder.made.append(self)

    def start(self):
        """<summary>Records a start.</summary>"""
        _ThreadRecorder.starts.append(self)

    def is_alive(self):
        """<summary>Reports the class level alive flag.</summary>
        <returns>The flag.</returns>"""
        return _ThreadRecorder.alive

    def isAlive(self):  # noqa: N802
        """<summary>Old name for is_alive.</summary>
        <returns>The flag.</returns>"""
        return _ThreadRecorder.alive

    def join(self, *a, **k):
        """<summary>Does nothing.</summary>"""


def make_helper(cls, cache=None):
    """
    <summary>Builds a helper instance without running its constructor.</summary>
    <param name="cls">The helper class.</param>
    <param name="cache">The starting picture cache.</param>
    <returns>(instance, props dict, dialog calls list).</returns>
    """
    obj = object.__new__(cls)
    obj._wall_pick = None
    obj._wall_source = None
    obj._wall_thread = None
    obj._wall_cache = dict(cache or {})
    obj._wall_failed = {}   # pictures that could not be read, with the time
    props = {}
    dialogs = []
    obj._spawn_dialog = lambda *a, **k: dialogs.append((a, k))
    obj._theme_prop = lambda key, value: props.__setitem__(key, value)
    return obj, props, dialogs


def set_state(accent="", bg_mode="", home_background="", fanart=""):
    """
    <summary>Sets what the stubbed Kodi answers.</summary>
    <param name="accent">Skin.String(accent_color).</param>
    <param name="bg_mode">Skin.String(bg_mode).</param>
    <param name="home_background">Skin.String(home_background).</param>
    <param name="fanart">The home_bg_fanart Home property.</param>
    """
    INFO.clear()
    INFO["Skin.String(accent_color)"] = accent
    INFO["Skin.String(bg_mode)"] = bg_mode
    INFO["Skin.String(home_background)"] = home_background
    WINPROPS.clear()
    WINPROPS["home_bg_fanart"] = fanart


def test_update_method(service):
    """
    <summary>Drives update_wallpaper_accent through the brief's cases a to g
    with Kodi, the thread and the picture cache faked.</summary>
    <param name="service">The imported service module.</param>
    """
    cls = find_helper_class(service)
    if not check("a class holds update_wallpaper_accent", cls is not None):
        return
    real_thread = service.threading.Thread
    service.threading.Thread = _ThreadRecorder
    try:
        _run_cases(service, cls)
    finally:
        service.threading.Thread = real_thread


def _reset_threads():
    """<summary>Clears the thread recorder.</summary>"""
    _ThreadRecorder.made = []
    _ThreadRecorder.starts = []
    _ThreadRecorder.alive = False


def _run_cases(service, cls):
    """
    <summary>The cases of test_update_method, with the thread patched.</summary>
    <param name="service">The imported service module.</param>
    <param name="cls">The helper class.</param>
    """
    # a: not on wallpaper
    _reset_threads()
    h, props, dialogs = make_helper(cls)
    set_state("blue", fanart=FANART)
    h.update_wallpaper_accent()
    check("a: accent blue writes no property and spawns no dialog",
          not props and not dialogs and not _ThreadRecorder.made, repr(props))

    # b and c: known fanart from the cache
    _reset_threads()
    h, props, dialogs = make_helper(cls, {FANART: "FF336699"})
    set_state("wallpaper", fanart=FANART)
    h.update_wallpaper_accent()
    want = {"accent_wallpaper": "FF336699", "accent_wallpaper_hi": rule_highlight("FF336699"),
            "accent_wallpaper_text": rule_shade("FF336699")}
    check("b: a cached picture writes the colour, highlight and shade", props == want, repr(props))
    check("b: the highlight matches accent_highlight",
          props.get("accent_wallpaper_hi") == service.accent_highlight("FF336699"),
          "%r against %r" % (props.get("accent_wallpaper_hi"), service.accent_highlight("FF336699")))
    check("b: the shade is light for 336699", props.get("accent_wallpaper_text") == "light")
    check("b: a cached picture starts no thread", not _ThreadRecorder.made and not _ThreadRecorder.starts)
    props.clear()
    h.update_wallpaper_accent()
    # refined after review: the tick says the same colour again, so a skin
    # reload that dropped the properties gets them back; nothing new appears
    check("c: the same picture again says the same colour and nothing new",
          props in ({}, want), repr(props))

    # d: picture from the skin's own background setting
    _reset_threads()
    h, props, dialogs = make_helper(cls, {"/pictures/wall.jpg": "FF884422"})
    set_state("wallpaper", bg_mode="image", home_background="/pictures/wall.jpg", fanart="")
    h.update_wallpaper_accent()
    want = {"accent_wallpaper": "FF884422", "accent_wallpaper_hi": rule_highlight("FF884422"),
            "accent_wallpaper_text": rule_shade("FF884422")}
    check("d: with no fanart the image background setting is used", props == want, repr(props))

    # e: leaving wallpaper clears once
    _reset_threads()
    h, props, dialogs = make_helper(cls, {FANART: "FF336699"})
    set_state("wallpaper", fanart=FANART)
    h.update_wallpaper_accent()
    set_state("red", fanart=FANART)
    props.clear()
    writes = []
    h._theme_prop = lambda key, value: (writes.append((key, value)), props.__setitem__(key, value))
    h.update_wallpaper_accent()
    check("e: leaving wallpaper clears the three properties",
          all(props.get(k) == "" for k in PROPS) and len(writes) == 3, repr(writes))
    del writes[:]
    h.update_wallpaper_accent()
    check("e: the clear happens only once", not writes, repr(writes))

    # f: unknown picture starts one daemon thread
    _reset_threads()
    h, props, dialogs = make_helper(cls)
    set_state("wallpaper", fanart=FANART)
    h.update_wallpaper_accent()
    check("f: an unknown picture constructs one thread",
          len(_ThreadRecorder.made) == 1, "made %d" % len(_ThreadRecorder.made))
    check("f: the thread is a daemon",
          bool(_ThreadRecorder.made) and _ThreadRecorder.made[0].kwargs.get("daemon") is True)
    check("f: the thread is started once", len(_ThreadRecorder.starts) == 1)
    _ThreadRecorder.alive = True
    h.update_wallpaper_accent()
    check("f: a live thread blocks a second start",
          len(_ThreadRecorder.made) == 1 and len(_ThreadRecorder.starts) == 1)

    # g: Pillow missing
    _reset_threads()
    h, props, dialogs = make_helper(cls)
    set_state("wallpaper", fanart=FANART)
    # refined after review: the offer follows a pick taken during this run,
    # never one already in place at start, so prime a tick on another pick
    h._wall_pick = "blue"
    had = "PIL" in sys.modules
    saved = sys.modules.get("PIL")
    sys.modules["PIL"] = None
    try:
        h.update_wallpaper_accent()
        first = len(dialogs)
        h.update_wallpaper_accent()
        second = len(dialogs)
    finally:
        if had:
            sys.modules["PIL"] = saved
        else:
            del sys.modules["PIL"]
    check("g: missing Pillow spawns the dialog once, on the first tick", first == 1, "first tick %d" % first)
    check("g: missing Pillow does not spawn it again on the next tick", second == 1, "after two ticks %d" % second)


def normalise(cond):
    """
    <summary>Removes spaces from a condition for comparison.</summary>
    <param name="cond">The condition text.</param>
    <returns>The text without whitespace.</returns>
    """
    return re.sub(r"\s+", "", cond or "")


def eval_simple(cond, state):
    """
    <summary>Evaluates a condition made of String.IsEqual, String.IsEmpty,
    !, + and | (no brackets) over Skin.String and Window(home).Property.</summary>
    <param name="cond">The condition text, or None for always true.</param>
    <param name="state">Skin strings and properties by name.</param>
    <returns>True or False; an unsupported atom counts as a failure.</returns>
    """
    if cond is None:
        return True
    if "[" in cond:
        FAILURES.append("onclick condition too complex for the evaluator: " + cond)
        print("FAIL: onclick condition too complex for the evaluator: " + cond)
        return False
    if "|" in cond:
        return any(eval_simple(part.strip(), state) for part in cond.split("|"))
    for term in cond.split("+"):
        term = term.strip()
        neg = term.startswith("!")
        if neg:
            term = term[1:]
        m = re.fullmatch(r"String\.IsEqual\((?:Skin\.String|Window\(home\)\.Property)\((\w+)\),([^)]*)\)", term)
        e = re.fullmatch(r"String\.IsEmpty\((?:Skin\.String|Window\(home\)\.Property)\((\w+)\)\)", term)
        if m:
            val = state.get(m.group(1), "") == m.group(2)
        elif e:
            val = state.get(e.group(1), "") == ""
        else:
            FAILURES.append("unsupported atom " + term)
            print("FAIL: unsupported atom " + term)
            return False
        if val == neg:
            return False
    return True


def test_xml_wiring():
    """
    <summary>Checks the variables and expression in Includes.xml, the Accent
    Colour row's onclick list, the strings, the help line and addon.xml.</summary>
    """
    inc = ET.parse(os.path.join(XML, "Includes.xml")).getroot()

    def variable(name):
        """<summary>Finds a variable by name.</summary>
        <param name="name">The variable name.</param>
        <returns>The element or None.</returns>"""
        return next((v for v in inc.iter("variable") if v.get("name") == name), None)

    for name, prop in (("AccentColor", "accent_wallpaper"), ("AccentHiColor", "accent_wallpaper_hi")):
        var = variable(name)
        vals = list(var.findall("value")) if var is not None else []
        want_text = "$INFO[Window(home).Property(%s)]" % prop
        idx = next((i for i, v in enumerate(vals)
                    if "String.IsEqual(Skin.String(accent_color),wallpaper)" in normalise(v.get("condition"))
                    and "!String.IsEmpty(Window(home).Property(%s))" % prop in normalise(v.get("condition"))
                    and (v.text or "").strip() == want_text), None)
        custom = next((i for i, v in enumerate(vals)
                       if "String.IsEqual(Skin.String(accent_color),custom)" in normalise(v.get("condition"))), None)
        check("%s has a wallpaper value reading %s" % (name, prop), idx is not None)
        check("%s puts the wallpaper value before custom" % name,
              idx is not None and custom is not None and idx < custom)
        check("%s last value has no condition" % name, bool(vals) and vals[-1].get("condition") is None)

    expr = next((e for e in inc.iter("expression") if e.get("name") == "accent_light"), None)
    body = normalise(expr.text if expr is not None else "")
    check("accent_light joins the dark shade property with the wallpaper pick",
          "String.IsEqual(Window(home).Property(accent_wallpaper_text),dark)" in body
          and "String.IsEqual(Skin.String(accent_color),wallpaper)" in body)

    var = variable("AccentColorLabel")
    check("AccentColorLabel has a wallpaper value giving $LOCALIZE[32001]",
          var is not None and any(
              "String.IsEqual(Skin.String(accent_color),wallpaper)" in normalise(v.get("condition"))
              and (v.text or "").strip() == "$LOCALIZE[32001]" for v in var.findall("value")))

    settings = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    row = next((c for c in settings.iter("control") if c.get("id") == "7300"), None)
    clicks = [(c.get("condition"), (c.text or "").strip()) for c in row.findall("onclick")] if row is not None else []
    check("control 7300 exists with onclick entries", bool(clicks))
    cases = (
        ("pink", {"accent_color": "pink"}, "Skin.SetString(accent_color,wallpaper)"),
        ("wallpaper with custom set", {"accent_color": "wallpaper", "accent_custom": "FF112233"},
         "Skin.SetString(accent_color,custom)"),
        ("wallpaper with custom empty", {"accent_color": "wallpaper", "accent_custom": ""},
         "Skin.SetString(accent_color,blue)"),
        ("custom", {"accent_color": "custom", "accent_custom": "FF112233"},
         "Skin.SetString(accent_color,blue)"),
    )
    for label, state, want in cases:
        fired = [act for cond, act in clicks if eval_simple(cond, state)]
        check("7300 from %s fires exactly one onclick, %s" % (label, want), fired == [want], repr(fired))

    with open(PO, encoding="utf-8") as fh:
        po = fh.read()
    check("string 32001 is Wallpaper", re.search(r'msgctxt "#32001"\nmsgid "Wallpaper"', po) is not None)
    for sid in ("32002", "32003", "32004"):
        check("string %s exists" % sid, 'msgctxt "#%s"' % sid in po)

    helpx = ET.parse(os.path.join(XML, "Includes_SettingsHelp.xml")).getroot()
    sid = None
    for v in helpx.iter("variable"):
        if v.get("name") == "SettingsHelp":
            for val in v.findall("value"):
                if val.get("condition") == "Control.HasFocus(7300)":
                    m = re.search(r"\$LOCALIZE\[(\d+)\]", val.text or "")
                    sid = m.group(1) if m else None
    m = re.search(r'msgctxt "#%s"\nmsgid "([^"]*)"' % sid, po) if sid else None
    check("the help string for row 7300 mentions Wallpaper", bool(m) and "Wallpaper" in m.group(1), repr(sid))

    addon = ET.parse(os.path.join(SKIN, "addon.xml")).getroot()
    check("addon.xml imports script.module.pil as optional",
          any(i.get("addon") == "script.module.pil" and i.get("optional") == "true" for i in addon.iter("import")))


def test_off_by_default():
    """
    <summary>Checks the wallpaper values need the pick, and that no XML file
    uses the wallpaper properties in a visible or enable condition.</summary>
    """
    inc = ET.parse(os.path.join(XML, "Includes.xml")).getroot()
    for name in ("AccentColor", "AccentHiColor"):
        var = next((v for v in inc.iter("variable") if v.get("name") == name), None)
        fired = False
        for val in (var.findall("value") if var is not None else []):
            cond = val.get("condition") or ""
            if "accent_wallpaper" in cond:
                state = {"accent_color": "", "accent_wallpaper": "FF336699", "accent_wallpaper_hi": "FF77AABB"}
                if eval_simple(cond.replace(" ", ""), state):
                    fired = True
        check("%s wallpaper value cannot fire with accent_color empty" % name, not fired)
    expr = next((e for e in inc.iter("expression") if e.get("name") == "accent_light"), None)
    state = {"accent_color": "", "accent_wallpaper_text": "dark"}
    wall = re.search(r"\[String\.IsEqual\(Skin\.String\(accent_color\),wallpaper\)[^\]]*\]", normalise(expr.text or ""))
    check("accent_light wallpaper term needs the pick",
          wall is not None and not eval_simple(wall.group(0)[1:-1], state))

    bad = []
    for fname in sorted(os.listdir(XML)):
        if not fname.endswith(".xml"):
            continue
        root = ET.parse(os.path.join(XML, fname)).getroot()
        for el in root.iter():
            conds = []
            if el.tag in ("visible", "enable"):
                conds.append(el.text or "")
            for attr in ("visible", "enable"):
                if el.get(attr):
                    conds.append(el.get(attr))
            for c in conds:
                if "accent_wallpaper" in c:
                    bad.append(fname)
    check("no XML file uses accent_wallpaper in a visible condition", not bad, repr(bad))


if __name__ == "__main__":
    SERVICE_MODULE = _stub_kodi()
    test_wallpaper_accent(SERVICE_MODULE)
    test_pillow_pipeline(SERVICE_MODULE)
    test_update_method(SERVICE_MODULE)
    test_xml_wiring()
    test_off_by_default()
    if FAILURES:
        print("test_wallpaper_accent_spec: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_wallpaper_accent_spec: all checks passed")
