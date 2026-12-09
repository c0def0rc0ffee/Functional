#!/usr/bin/env python3
"""
<summary>
Spec tests for roadmap item 23, Light and Dim colour themes: the two colour
files laid over defaults.xml, the colour_theme skin string and its Overall
page row, the help and preview wiring, the service's choice of Kodi colour
set, the off by default rule, the overlay guard for files drawn over video,
and the rule that every colour name used is defined.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: xbmc, xbmcgui, xbmcaddon and
xbmcvfs are stubbed in sys.modules before service.py is imported, the XML is
read with ElementTree, and build_preview_art.py is read with ast so that no
imaging library is required. Each check prints one PASS or FAIL line and the
script exits 1 when any check fails. Colours are AARRGGBB and luma is
0.299 R + 0.587 G + 0.114 B.

Usage:
    python3 tests/test_colour_themes_spec.py
</remarks>
"""
import ast
import os
import re
import sys
import time
import types
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
COLORS = os.path.join(SKIN, "colors")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
ART = os.path.join(ROOT, "build_preview_art.py")

SETTING = "colour_theme"
ROW_ID = "7336"
ACCENT_ROW_ID = "7300"
LABEL_VARIABLE = "ColourThemeLabel"
NEW_NAMES = ("text_over", "text_over_dim", "grey_over", "disabled_over", "line_over",
             "track_over", "bg_osd", "bg_info", "bg_scrim", "bg_home", "bg_menu",
             "line", "track")
TWINS = {"text_over": "text", "text_over_dim": "text_dim", "grey_over": "grey_mid",
         "disabled_over": "disabled", "line_over": "line", "track_over": "track",
         "bg_home": "bg"}
THEMED = ("text", "text_dim", "grey_mid", "disabled", "line", "track")
OVERLAY_FILES = ("VideoOSD.xml", "MusicOSD.xml", "DialogSeekBar.xml", "DialogFullScreenInfo.xml",
                 "VideoFullScreen.xml", "VideoOSDBookmarks.xml", "Custom_1155_StartBadge.xml",
                 "MusicVisualisation.xml")
LITERALS = ("FF181C22", "E0181C22", "EE181C22", "F4181C22", "FF0F1217", "C0101418",
            "F2101418", "FF141820", "40FFFFFF")
COLOUR_TAGS = ("textcolor", "focusedcolor", "selectedcolor", "disabledcolor", "colordiffuse")
HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")

INFO = {}
TRUE_CONDS = []
JSONRPC = []
PROPS = []
CURRENT = ["SKINDEFAULT"]
FAILURES = []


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


def xml_files():
    """
    <summary>Lists every XML file under the skin's xml folder.</summary>
    <returns>A sorted list of file names.</returns>
    """
    return sorted(n for n in os.listdir(XML) if n.endswith(".xml"))


def parse(path):
    """
    <summary>Parses an XML file.</summary>
    <param name="path">Absolute path.</param>
    <returns>The root element, or None when the file is missing or broken.</returns>
    """
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None


def read(path):
    """
    <summary>Reads a text file.</summary>
    <param name="path">Absolute path.</param>
    <returns>Its text, or an empty string when it cannot be read.</returns>
    """
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def colours(name):
    """
    <summary>Reads one colour file into a name to AARRGGBB map.</summary>
    <param name="name">File name inside the colors folder.</param>
    <returns>A dict of colour name to upper case value, empty when missing.</returns>
    """
    root = parse(os.path.join(COLORS, name))
    if root is None:
        return {}
    return {c.get("name"): (c.text or "").strip().upper() for c in root.iter("color")}


def luma(value):
    """
    <summary>Brightness of an AARRGGBB colour.</summary>
    <param name="value">The hex string.</param>
    <returns>0.299 R + 0.587 G + 0.114 B, or None when not a colour.</returns>
    """
    if not value or not HEX8.match(value):
        return None
    r, g, b = (int(value[i:i + 2], 16) for i in (2, 4, 6))
    return 0.299 * r + 0.587 * g + 0.114 * b


def alpha(value):
    """
    <summary>Alpha byte of an AARRGGBB colour.</summary>
    <param name="value">The hex string.</param>
    <returns>0 to 255, or None when not a colour.</returns>
    """
    return int(value[:2], 16) if value and HEX8.match(value) else None


def is_light(value, floor):
    """
    <summary>Whether a colour is brighter than a floor.</summary>
    <param name="value">The hex string.</param>
    <param name="floor">Luma it must exceed.</param>
    <returns>True when its luma is above the floor.</returns>
    """
    lu = luma(value)
    return lu is not None and lu > floor


def is_dark(value, ceiling):
    """
    <summary>Whether a colour is darker than a ceiling.</summary>
    <param name="value">The hex string.</param>
    <param name="ceiling">Luma it must stay under.</param>
    <returns>True when its luma is below the ceiling.</returns>
    """
    lu = luma(value)
    return lu is not None and lu < ceiling


def translucent(value, rgb):
    """
    <summary>Whether a colour is a translucent shade of one RGB value.</summary>
    <param name="value">The hex string.</param>
    <param name="rgb">Six hex digits it must have.</param>
    <returns>True when the RGB matches and alpha is neither 00 nor FF.</returns>
    """
    a = alpha(value)
    return a is not None and value[2:] == rgb and 0 < a < 255


def test_colour_files():
    """
    <summary>Checks light.xml and dim.xml against defaults.xml: subsets, the
    new names in all three files, the over twins in defaults, and the luma
    and alpha semantics of each theme.</summary>
    """
    print("running test_colour_files")
    d = colours("defaults.xml")
    light = colours("light.xml")
    dim = colours("dim.xml")
    check("light.xml exists and has colours", bool(light))
    check("dim.xml exists and has colours", bool(dim))
    for label, table in (("light.xml", light), ("dim.xml", dim)):
        extra = sorted(set(table) - set(d))
        check("%s defines nothing that is not in defaults.xml" % label, bool(table) and not extra, str(extra))
    for name in NEW_NAMES:
        check("defaults.xml defines new name %s" % name, name in d)
        check("light.xml defines new name %s" % name, name in light)
        check("dim.xml defines new name %s" % name, name in dim)
    for over, twin in TWINS.items():
        check("defaults.xml: %s equals %s" % (over, twin), over in d and d.get(over) == d.get(twin),
              "%s vs %s" % (d.get(over), d.get(twin)))
    L = light.get
    check("light: text is dark", is_dark(L("text"), 100))
    check("light: text_dim is dark", is_dark(L("text_dim"), 100))
    for name in ("bg", "bg_dialog", "grey_mid", "grey_dark"):
        check("light: %s is light" % name, is_light(L(name), 180))
    check("light: disabled is translucent black", translucent(L("disabled"), "000000"))
    check("light: line is translucent black", translucent(L("line"), "000000"))
    check("light: track is translucent black", translucent(L("track"), "000000"))
    check("light: text_over stays light", is_light(L("text_over"), 180))
    for name in ("bg_osd", "bg_info", "bg_scrim", "bg_home"):
        check("light: %s stays dark" % name, is_dark(L(name), 60))
    check("light: grey_over stays dark", is_dark(L("grey_over"), 100))
    check("light: disabled_over stays translucent white", translucent(L("disabled_over"), "FFFFFF"))
    check("dim: text is light", is_light(dim.get("text"), 128))
    check("dim: bg is dark", is_dark(dim.get("bg"), 60))
    base = luma(d.get("bg"))
    lu = luma(dim.get("bg"))
    check("dim: bg is lighter than the default bg", base is not None and lu is not None and lu > base,
          "%s vs %s" % (dim.get("bg"), d.get("bg")))


def balanced_tokens(expression):
    """
    <summary>Splits a Kodi condition into operators and atoms.</summary>
    <param name="expression">The condition text.</param>
    <returns>A list of "[", "]", "+", "|", "!" and atom strings.</returns>
    """
    tokens, i = [], 0
    while i < len(expression):
        ch = expression[i]
        if ch.isspace():
            i += 1
        elif ch in "[]+|!":
            tokens.append(ch)
            i += 1
        else:
            depth, start = 0, i
            while i < len(expression):
                c = expression[i]
                if c in "([":
                    depth += 1
                elif c in ")]":
                    if depth == 0:
                        break
                    depth -= 1
                elif depth == 0 and (c in "+|" or c.isspace()):
                    break
                i += 1
            tokens.append(expression[start:i])
    return tokens


def evaluate(expression, value):
    """
    <summary>Evaluates a Kodi condition with colour_theme set to a value.</summary>
    <param name="expression">The condition text.</param>
    <param name="value">What Skin.String(colour_theme) holds.</param>
    <returns>True or False with Kodi precedence: ! then + then |.</returns>
    <remarks>Understands String.IsEqual, String.IsEmpty and Skin.String over
    colour_theme only. Anything else raises ValueError rather than guessing.</remarks>
    """
    tokens = balanced_tokens(expression)
    pos = [0]

    def atom(tok):
        """<summary>Evaluate one condition token against the setting's value.</summary>"""
        m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(%s\),([^)]*)\)" % SETTING, tok)
        if m:
            return value == m.group(1)
        if re.fullmatch(r"String\.IsEmpty\(Skin\.String\(%s\)\)" % SETTING, tok):
            return value == ""
        m = re.fullmatch(r"Skin\.String\(%s(?:,([^)]*))?\)" % SETTING, tok)
        if m:
            return (value == m.group(1)) if m.group(1) is not None else value != ""
        raise ValueError("cannot evaluate %r" % tok)

    def primary():
        """<summary>Parse a negation, a bracketed group or a single token.</summary>"""
        tok = tokens[pos[0]]
        pos[0] += 1
        if tok == "!":
            return not primary()
        if tok == "[":
            v = disjunction()
            pos[0] += 1
            return v
        return atom(tok)

    def conjunction():
        """<summary>Parse terms joined by plus, true when all are.</summary>"""
        v = primary()
        while pos[0] < len(tokens) and tokens[pos[0]] == "+":
            pos[0] += 1
            v = primary() and v
        return v

    def disjunction():
        """<summary>Parse terms joined by a bar, true when any is.</summary>"""
        v = conjunction()
        while pos[0] < len(tokens) and tokens[pos[0]] == "|":
            pos[0] += 1
            v = conjunction() or v
        return v

    return disjunction()


def find_control(root, ident):
    """
    <summary>Finds a control by id.</summary>
    <param name="root">Parsed XML root.</param>
    <param name="ident">The id as text.</param>
    <returns>The element, or None.</returns>
    """
    if root is None:
        return None
    return next((c for c in root.iter("control") if c.get("id") == ident), None)


def child_text(el, tag):
    """
    <summary>Text of a child element.</summary>
    <param name="el">Parent.</param>
    <param name="tag">Child tag.</param>
    <returns>Stripped text, or an empty string.</returns>
    """
    c = el.find(tag)
    return (c.text or "").strip() if c is not None else ""


def test_settings_row():
    """
    <summary>Checks the Overall page row 7336: label, cycling clicks, the
    single writer rule, disabledcolor, geometry and overlap, and the label
    variable.</summary>
    """
    print("running test_settings_row")
    settings = parse(os.path.join(XML, "SkinSettings.xml"))
    row = find_control(settings, ROW_ID)
    if not check("SkinSettings.xml has control %s" % ROW_ID, row is not None):
        return
    parent = {c: p for p in settings.iter() for c in p}
    check("row label reads the heading and label variable",
          child_text(row, "label") == "$LOCALIZE[31995] $VAR[%s]" % LABEL_VARIABLE, child_text(row, "label"))
    node, on_overall = row, False
    while node is not None:
        vis = [(node.get("visible") or "")] + [(v.text or "") for v in node.findall("visible")]
        if any("settings_category),overall)" in v for v in vis):
            on_overall = True
        node = parent.get(node)
    check("row sits on the Overall page group", on_overall)
    clicks = [((c.get("condition") or ""), (c.text or "").strip()) for c in row.findall("onclick")]
    cycle = {"": "Skin.SetString(%s,light)" % SETTING, "light": "Skin.SetString(%s,dim)" % SETTING,
             "dim": "Skin.Reset(%s)" % SETTING}
    for state, want in cycle.items():
        try:
            fired = [act for cond, act in clicks if not cond or evaluate(cond, state)]
        except ValueError as exc:
            check("clicks cycle from %r" % state, False, str(exc))
            continue
        check("click from %r does exactly %s" % (state, want), fired == [want], str(fired))
    check("row carries disabledcolor", row.find("disabledcolor") is not None)
    geo = tuple(child_text(row, t) for t in ("left", "top", "width", "height"))
    check("row geometry is 900, 230, 440, 70", geo == ("900", "230", "440", "70"), str(geo))
    accent = find_control(settings, ACCENT_ROW_ID)
    ageo = tuple(child_text(accent, t) for t in ("left", "top", "width")) if accent is not None else None
    check("accent row 7300 is at 440, 230 and 440 wide", ageo == ("440", "230", "440"), str(ageo))
    overlaps = []
    try:
        mine = [int(child_text(row, t)) for t in ("left", "top", "width", "height")]
        for c in parent[row]:
            if c is row or c.tag != "control":
                continue
            if c.find("label") is None and c.get("type") != "label":
                continue
            try:
                o = [int(child_text(c, t)) for t in ("left", "top", "width", "height")]
            except ValueError:
                continue
            if mine[0] < o[0] + o[2] and o[0] < mine[0] + mine[2] and mine[1] < o[1] + o[3] and o[1] < mine[1] + mine[3]:
                overlaps.append(c.get("id") or c.get("type"))
    except ValueError:
        overlaps.append("row geometry unreadable")
    check("row overlaps no other labelled control on its page", not overlaps, str(overlaps))
    includes = parse(os.path.join(XML, "Includes.xml"))
    var = next((v for v in includes.iter("variable") if v.get("name") == LABEL_VARIABLE), None) if includes is not None else None
    if not check("Includes.xml has variable %s" % LABEL_VARIABLE, var is not None):
        return
    values = var.findall("value")
    texts = [(v.text or "").strip() for v in values]
    check("%s ends with an unconditioned $LOCALIZE[31996]" % LABEL_VARIABLE,
          bool(values) and not values[-1].get("condition") and texts[-1] == "$LOCALIZE[31996]", str(texts))

    def resolve(state):
        """<summary>Return the text of the first value whose condition holds in the given state.</summary>"""
        for v in values:
            cond = v.get("condition")
            if cond is None or evaluate(cond, state):
                return (v.text or "").strip()
        return ""
    try:
        for state, want in (("light", "$LOCALIZE[31997]"), ("dim", "$LOCALIZE[31998]"),
                            ("", "$LOCALIZE[31996]"), ("nonsense", "$LOCALIZE[31996]")):
            check("%s resolves %r to %s" % (LABEL_VARIABLE, state, want), resolve(state) == want, resolve(state))
    except ValueError as exc:
        check("%s conditions are understood" % LABEL_VARIABLE, False, str(exc))


def test_writers_and_visibility():
    """
    <summary>Checks only the row writes colour_theme, and that no visible
    condition anywhere reads it.</summary>
    """
    print("running test_writers_and_visibility")
    pattern = re.compile(r"Skin\.(SetString|Reset)\(%s[,)]" % SETTING)
    writers = {}
    for name in xml_files():
        n = len(pattern.findall(read(os.path.join(XML, name))))
        if n:
            writers[name] = n
    check("only SkinSettings.xml writes colour_theme, three times", writers == {"SkinSettings.xml": 3}, str(writers))
    text = read(os.path.join(XML, "SkinSettings.xml"))
    for want in ("Skin.SetString(%s,light)" % SETTING, "Skin.SetString(%s,dim)" % SETTING, "Skin.Reset(%s)" % SETTING):
        check("SkinSettings.xml contains %s" % want, text.count(want) == 1, "count %d" % text.count(want))
    exps = set()
    roots = {}
    for name in xml_files():
        root = parse(os.path.join(XML, name))
        if root is None:
            continue
        roots[name] = root
        for e in root.iter("expression"):
            if SETTING in (e.text or ""):
                exps.add(e.get("name"))
    bad = []
    for name, root in roots.items():
        for el in root.iter():
            conds = [el.get("visible") or ""]
            if el.tag == "visible":
                conds.append(el.text or "")
            for c in conds:
                if SETTING in c or any("$EXP[%s]" % e in c for e in exps):
                    bad.append(name)
    check("no visible condition references colour_theme", not bad, str(sorted(set(bad))))


def parse_po():
    """
    <summary>Reads strings.po into an id to msgid map.</summary>
    <returns>A dict of string id (text) to its English text.</returns>
    """
    out = {}
    for m in re.finditer(r'msgctxt "#(\d+)"\s*\nmsgid ((?:"[^"\n]*"\s*\n?)+)', read(PO)):
        out[m.group(1)] = "".join(re.findall(r'"([^"\n]*)"', m.group(2)))
    return out


def test_strings_help_preview():
    """
    <summary>Checks the language strings, the help wiring, the preview
    wiring and the preview art table.</summary>
    """
    print("running test_strings_help_preview")
    po = parse_po()
    for sid, want in (("31995", "Colours:"), ("31996", "Default"), ("31997", "Light"), ("31998", "Dim")):
        check("string %s is %r" % (sid, want), po.get(sid) == want, repr(po.get(sid)))
    check("string 31999 holds a [CR]Where: line", "[CR]Where:" in po.get("31999", ""))
    helpx = parse(os.path.join(XML, "Includes_SettingsHelp.xml"))
    focus = "Control.HasFocus(%s)" % ROW_ID
    if check("Includes_SettingsHelp.xml parses", helpx is not None):
        shown = next((e for e in helpx.iter("expression") if e.get("name") == "settings_help_shown"), None)
        check("settings_help_shown contains the row", shown is not None and focus in (shown.text or ""))
        var = next((v for v in helpx.iter("variable") if v.get("name") == "SettingsHelp"), None)
        ok = var is not None and any(v.get("condition") == focus and (v.text or "").strip() == "$LOCALIZE[31999]"
                                     for v in var.findall("value"))
        check("SettingsHelp gives the row $LOCALIZE[31999]", ok)
    prev = parse(os.path.join(XML, "Includes_SettingsPreview.xml"))
    if check("Includes_SettingsPreview.xml parses", prev is not None):
        img = next((e for e in prev.iter("expression") if e.get("name") == "settings_preview_image"), None)
        check("settings_preview_image contains the row", img is not None and focus in (img.text or ""))
        var = next((v for v in prev.iter("variable") if v.get("name") == "SettingsPreviewPicture"), None)
        names = [(v.text or "").strip() for v in var.findall("value") if focus in (v.get("condition") or "")] if var is not None else []
        for pic in ("preview/colour_theme_light.png", "preview/colour_theme_dim.png", "preview/colour_theme_default.png"):
            check("SettingsPreviewPicture names %s for the row" % pic, any(pic in n for n in names), str(names))
    source = read(ART)
    tree = None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        pass
    found = {}
    for node in (tree.body if tree else []):
        targets = node.targets if isinstance(node, ast.Assign) else ([node.target] if isinstance(node, ast.AnnAssign) else [])
        for t in targets:
            if isinstance(t, ast.Name) and t.id in ("PICTURES", "BASELINE") and node.value is not None:
                found[t.id] = node.value
    pictures = None
    if "PICTURES" in found:
        try:
            pictures = ast.literal_eval(found["PICTURES"])
        except ValueError:
            pictures = None
    if pictures is not None:
        entry = next((e for e in pictures if isinstance(e, dict) and e.get("row") == ROW_ID), None)
        ok = (entry is not None and entry.get("setting") == SETTING and entry.get("kind") == "picker"
              and list(entry.get("values", [])) == ["", "light", "dim"])
        check("PICTURES has the colour_theme picker entry for 7336", ok, str(entry))
    else:
        seg = ast.get_source_segment(source, found["PICTURES"]) if "PICTURES" in found else ""
        ok = all(s in seg for s in ('"row": "7336"', '"setting": "colour_theme"', '"kind": "picker"',
                                    '"values": ["", "light", "dim"]'))
        check("PICTURES has the colour_theme picker entry for 7336 (text match)", ok)
    base = found.get("BASELINE")
    ok = False
    if base is not None:
        try:
            ok = "colour_theme" in ast.literal_eval(base)
        except ValueError:
            ok = "colour_theme" in (ast.get_source_segment(source, base) or "")
    check("BASELINE contains colour_theme", ok)


def stub_kodi():
    """
    <summary>Stubs the Kodi modules and imports service.py.</summary>
    <returns>The service module, or None when it cannot be imported.</returns>
    <remarks>getInfoLabel answers from INFO and getCondVisibility is True
    only for a condition containing a string in TRUE_CONDS.</remarks>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _t: "{}"
    xbmc.getCondVisibility = lambda text: any(k in text for k in TRUE_CONDS)
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _s: ""
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.sleep = lambda _ms: None
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, _i=0: None,
                                         "setProperty": lambda self, k, v: None,
                                         "getProperty": lambda self, k: "",
                                         "clearProperty": lambda self, k: None})
    xbmcgui.Dialog = type("Dialog", (), {})
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = "info", "warning", "error"
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(getLocalizedString=lambda _s: "", getAddonInfo=lambda _k: "",
                                                        getSetting=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p
    xbmcvfs.exists = lambda _p: False
    xbmcvfs.mkdirs = lambda _p: True
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon), ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    try:
        import service
    except Exception as exc:  # noqa: BLE001 (report any import failure as a finding)
        check("service.py imports with Kodi stubbed", False, repr(exc))
        return None
    return service


def fake_jsonrpc(method, params=None, *args, **kwargs):
    """
    <summary>Stand in for service._jsonrpc: records calls and answers the two
    settings methods.</summary>
    <param name="method">The JSON-RPC method name.</param>
    <param name="params">Its parameters.</param>
    <returns>The reply dict.</returns>
    """
    JSONRPC.append((method, params))
    if method == "Settings.GetSettingValue":
        return {"result": {"value": CURRENT[0]}}
    if method == "Settings.SetSettingValue":
        return {"result": True}
    return {}


def run_case(service, cls, colour, theme, current, playing=False):
    """
    <summary>Calls update_theme once under one scenario.</summary>
    <param name="service">The service module.</param>
    <param name="cls">The helper class.</param>
    <param name="colour">Skin.String(colour_theme).</param>
    <param name="theme">Skin.String(theme).</param>
    <param name="current">What lookandfeel.skincolors reports.</param>
    <param name="playing">When True, Player.HasMedia is visible.</param>
    <returns>A tuple of the SetSettingValue params list and the _theme_prop calls, or None on error.</returns>
    """
    INFO.clear()
    INFO["Skin.String(colour_theme)"] = colour
    INFO["Skin.String(theme)"] = theme
    del TRUE_CONDS[:]
    if playing:
        TRUE_CONDS.append("Player.HasMedia")
    del JSONRPC[:]
    del PROPS[:]
    CURRENT[0] = current
    helper = object.__new__(cls)
    helper._theme_seen = None
    helper._theme_colours_ok = None
    helper._theme_colours_at = 0.0
    helper._season_seen = False
    helper._intro_start = None
    helper._theme_intro_check = lambda *a, **k: None
    helper._theme_motion = lambda *a, **k: None
    helper._theme_prop = lambda *a, **k: PROPS.append(a)
    # THEMES (08/12/2026): the font set and texture theme writers share the
    # call path and fake_jsonrpc answers every setting with the colour file,
    # so they are switched off here; tests/test_themes.py covers them.
    helper._theme_font = lambda *a, **k: False
    helper._theme_skintheme = lambda *a, **k: False
    helper.update_theme()
    return [p for m, p in JSONRPC if m == "Settings.SetSettingValue"], list(PROPS)


def test_service():
    """
    <summary>Checks update_theme in the cases a to h of the brief, with time
    frozen to 15 June, and the constants on the class.</summary>
    """
    print("running test_service")
    service = stub_kodi()
    if service is None:
        return
    cls = next((o for o in vars(service).values() if isinstance(o, type) and "update_theme" in vars(o)), None)
    if not check("service.py has a class defining update_theme", cls is not None):
        return
    check("class has COLOUR_THEMES == ('light', 'dim')", getattr(cls, "COLOUR_THEMES", None) == ("light", "dim"),
          repr(getattr(cls, "COLOUR_THEMES", None)))
    check("THEME_COLOURS_DEFAULT is SKINDEFAULT", getattr(cls, "THEME_COLOURS_DEFAULT", None) == "SKINDEFAULT")
    colours_map = getattr(cls, "THEME_COLOURS", {})
    check("THEME_COLOURS names halloween", isinstance(colours_map, dict) and "halloween" in colours_map)
    real_jsonrpc, real_localtime = getattr(service, "_jsonrpc", None), time.localtime
    service._jsonrpc = fake_jsonrpc
    time.localtime = lambda *a: time.struct_time((2026, 6, 15, 12, 0, 0, 0, 166, 0))
    default = getattr(cls, "THEME_COLOURS_DEFAULT", "SKINDEFAULT")
    key = "lookandfeel.skincolors"
    cases = (
        ("a: default stays default, no call", ("", "", "SKINDEFAULT", False), []),
        ("b: light sets light", ("light", "", "SKINDEFAULT", False), [{"setting": key, "value": "light"}]),
        ("c: dim sets dim", ("dim", "", "SKINDEFAULT", False), [{"setting": key, "value": "dim"}]),
        ("d: hand picked halloween beats light", ("light", "halloween", "SKINDEFAULT", False),
         [{"setting": key, "value": colours_map.get("halloween", "<missing>")}]),
        ("e1: back to Default from light", ("", "", "light", False), [{"setting": key, "value": default}]),
        ("e2: back to Default from dim", ("", "", "dim", False), [{"setting": key, "value": default}]),
        ("f: a colour set picked by hand is left alone", ("", "", "somebody_elses_set", False), []),
        ("g: nonsense is treated as Default", ("nonsense", "", "SKINDEFAULT", False), []),
        ("h: held back while playing", ("light", "", "SKINDEFAULT", True), []),
    )
    try:
        for name, args, want in cases:
            try:
                sets, props = run_case(service, cls, *args)
            except Exception as exc:  # noqa: BLE001 (a crash is a finding)
                check("update_theme case " + name, False, repr(exc))
                continue
            check("update_theme case " + name, sets == want, "got %s" % sets)
            if name[0] in "bc":
                check("update_theme case %s keeps theme_name empty" % name[0], ("theme_name", "") in props, str(props))
    finally:
        time.localtime = real_localtime
        if real_jsonrpc is not None:
            service._jsonrpc = real_jsonrpc


def test_overlay_guard_and_literals():
    """
    <summary>Checks the overlay files avoid the themed names in colour tags
    and attributes, and that no XML keeps a literal panel colour.</summary>
    """
    print("running test_overlay_guard_and_literals")
    for name in OVERLAY_FILES:
        root = parse(os.path.join(XML, name))
        if not check("%s exists and parses" % name, root is not None):
            continue
        bad = []
        for el in root.iter():
            if el.tag in COLOUR_TAGS and (el.text or "").strip() in THEMED:
                bad.append("%s=%s" % (el.tag, el.text.strip()))
            if (el.get("colordiffuse") or "").strip() in THEMED:
                bad.append("colordiffuse=" + el.get("colordiffuse").strip())
        check("%s uses no themed colour name over video" % name, not bad, str(bad))
    for lit in LITERALS:
        hits = [n for n in xml_files() if lit.upper() in read(os.path.join(XML, n)).upper()]
        check("no XML carries the literal %s" % lit, not hits, str(hits))


def test_names_defined():
    """
    <summary>Checks every name used by the two colour files and by any
    colour tag or colordiffuse in the skin XML is defined in defaults.xml.</summary>
    """
    print("running test_names_defined")
    d = colours("defaults.xml")
    for f in ("light.xml", "dim.xml"):
        missing = sorted(set(colours(f)) - set(d))
        check("every name in %s is in defaults.xml" % f, bool(colours(f)) and not missing, str(missing))
    missing = {}
    for name in xml_files():
        root = parse(os.path.join(XML, name))
        if root is None:
            continue
        for el in root.iter():
            values = []
            if el.tag in COLOUR_TAGS:
                values.append((el.text or "").strip())
            if el.get("colordiffuse"):
                values.append(el.get("colordiffuse").strip())
            for v in values:
                if v and "$" not in v and not HEX8.match(v) and v not in d:
                    missing.setdefault(v, set()).add(name)
    check("every colour name used in the XML is in defaults.xml", not missing,
          str({k: sorted(v) for k, v in missing.items()}))


if __name__ == "__main__":
    test_colour_files()
    test_settings_row()
    test_writers_and_visibility()
    test_strings_help_preview()
    test_service()
    test_overlay_guard_and_literals()
    test_names_defined()
    if FAILURES:
        print("test_colour_themes_spec: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_colour_themes_spec: all checks passed")
