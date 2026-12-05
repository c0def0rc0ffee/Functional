#!/usr/bin/env python3
"""
<summary>
Tests for the Christmas snow controls (THEME-SNOW): the snow switch and the
Snow Speed row on the Overall page of Skin Settings. Covers the default,
every speed value, an empty and an unrecognised value, and the off switch,
by evaluating the skin's own visibility conditions, label variable and
onclick lines against a stand in for Kodi's skin settings.
</summary>
<remarks>
No Kodi is needed; the XML is read with ElementTree. Conditions are
evaluated by a small parser that knows the operators Kodi uses here
(!, +, | and square brackets, with ! binding tightest and | loosest) and the
three facts the snow reads: Skin.String(theme_snow_speed), whether that
string is empty, and Skin.HasSetting(theme_snow_off). Any other fact in a
condition the test evaluates is a failure, so a new dependency cannot slip
in unseen. How fast the snow really looks on a TV is the live check's job.
Exits non zero when a check fails.

Usage:
    python3 tests/test_theme_snow.py
</remarks>
"""

import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
STRINGS = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
DOCS = os.path.join(ROOT, "docs")

SWITCH_ID = "7341"
SPEED_ID = "7342"
SPEED = "theme_snow_speed"
OFF = "theme_snow_off"
# <summary>The fall time of one screen before the setting existed, far layer
# then near; Fast keeps it, everything else must be slower.</summary>
OLD_MS = (16000, 9000)
# <summary>Each stored value, what it must read as, and the label string id.
# Empty and anything unrecognised read as Normal, the new default.</summary>
CASES = (
    ("", "normal", "32050"),
    ("veryslow", "veryslow", "32048"),
    ("slow", "slow", "32049"),
    ("fast", "fast", "32051"),
    ("normal", "normal", "32050"),
    ("warp", "normal", "32050"),
    ("Slow", "slow", "32049"),
)
NEW_STRINGS = ("32046", "32047", "32048", "32049", "32050", "32051", "32052", "32053")

FAILURES = []


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


def parse(name):
    """
    <summary>Parses one XML file of the skin.</summary>
    <param name="name">File name under xml/.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def expressions(root):
    """
    <summary>Collects the named expressions of an includes file.</summary>
    <param name="root">The includes root element.</param>
    <returns>dict of name to expression text.</returns>
    """
    return {e.get("name"): (e.text or "").strip() for e in root.iter("expression")}


def evaluate(cond, exprs, speed, off):
    """
    <summary>Evaluates a Kodi visibility condition against a snow state.</summary>
    <param name="cond">The condition text.</param>
    <param name="exprs">Named expressions, for $EXP[...] references.</param>
    <param name="speed">The value of Skin.String(theme_snow_speed).</param>
    <param name="off">Whether Skin.HasSetting(theme_snow_off) is set.</param>
    <returns>True or False.</returns>
    <exception cref="ValueError">A fact the snow does not read, or bad syntax.</exception>
    """
    for _ in range(10):
        expanded = re.sub(r"\$EXP\[(\w+)\]", lambda m: "[" + exprs[m.group(1)] + "]", cond)
        if expanded == cond:
            break
        cond = expanded
    tokens = re.findall(r"!|\+|\||\[|\]|[^!+|\[\]\s][^+|\[\]]*", cond)
    tokens = [t.strip() for t in tokens if t.strip()]
    pos = [0]

    def atom(text):
        """<summary>One fact.</summary><param name="text">The fact as written.</param><returns>Its truth.</returns>"""
        if text == "true":
            return True
        if text == "Skin.HasSetting(%s)" % OFF:
            return off
        if text == "String.IsEmpty(Skin.String(%s))" % SPEED:
            return speed == ""
        m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(%s\),(\w*)\)" % SPEED, text)
        if m:
            # Kodi compares skin strings without regard to case
            return speed.lower() == m.group(1).lower()
        raise ValueError("unexpected fact in a snow condition: %s" % text)

    def peek():
        """<summary>The next token.</summary><returns>It, or None at the end.</returns>"""
        return tokens[pos[0]] if pos[0] < len(tokens) else None

    def take():
        """<summary>Consumes the next token.</summary><returns>It.</returns>"""
        pos[0] += 1
        return tokens[pos[0] - 1]

    def unary():
        """<summary>A negation, a bracketed group or a fact.</summary><returns>Its truth.</returns>"""
        t = take()
        if t == "!":
            return not unary()
        if t == "[":
            v = disj()
            if take() != "]":
                raise ValueError("unbalanced brackets in %s" % cond)
            return v
        return atom(t)

    def conj():
        """<summary>A run of terms joined by +.</summary><returns>Its truth.</returns>"""
        v = unary()
        while peek() == "+":
            take()
            v = unary() and v
        return v

    def disj():
        """<summary>A run of conjunctions joined by |.</summary><returns>Its truth.</returns>"""
        v = conj()
        while peek() == "|":
            take()
            v = conj() or v
        return v

    result = disj()
    if peek() is not None:
        raise ValueError("trailing tokens in %s" % cond)
    return result


def include(root, name):
    """
    <summary>Finds one include definition by name.</summary>
    <param name="root">The includes root element.</param>
    <param name="name">The include name.</param>
    <returns>The include element, or None.</returns>
    """
    return next((i for i in root.iter("include") if i.get("name") == name), None)


def snow_layers(includes):
    """
    <summary>Lists every ThemeSnow call inside ChristmasLayers with the
    visibility conditions of the groups around it.</summary>
    <param name="includes">The Includes.xml root.</param>
    <returns>List of (params dict, list of ancestor visible conditions).</returns>
    """
    found = []

    def walk(el, conds):
        """<summary>Depth first walk collecting group conditions.</summary>
        <param name="el">The element.</param><param name="conds">Conditions above it.</param>"""
        here = list(conds)
        vis = el.find("visible") if el.tag == "control" else None
        if vis is not None and vis.text:
            here.append(vis.text.strip())
        for child in el:
            if child.tag == "include" and child.get("content") == "ThemeSnow":
                params = {p.get("name"): p.get("value") for p in child.findall("param")}
                found.append((params, here))
            else:
                walk(child, here)

    xmas = include(includes, "ChristmasLayers")
    if xmas is None:
        fail("Includes.xml has no ChristmasLayers include")
        return found
    walk(xmas.find("definition"), [])
    return found


def visible_layers(layers, exprs, speed, off):
    """
    <summary>Says which snow layers draw for a given state.</summary>
    <param name="layers">The output of snow_layers.</param>
    <param name="exprs">Named expressions.</param>
    <param name="speed">Skin.String(theme_snow_speed).</param>
    <param name="off">Skin.HasSetting(theme_snow_off).</param>
    <returns>List of (texture, ms) for every layer that draws, the theme
    itself taken as in force.</returns>
    """
    shown = []
    for params, conds in layers:
        own = params.get("visible", "true")
        ok = True
        for cond in conds:
            if "theme_christmas" in cond or "bg_video_showing" in cond:
                continue  # the whole Christmas block's own gate, taken as true here
            ok = ok and evaluate(cond, exprs, speed, off)
        ok = ok and evaluate(own, exprs, speed, off)
        if ok:
            shown.append((params.get("texture"), int(params.get("ms"))))
    return shown


def test_snow_include_takes_a_visible_param():
    """
    <summary>ThemeSnow has a visible parameter, true by default, that gates its
    group, so a caller that does not pass it draws as before.</summary>
    """
    print("running test_snow_include_takes_a_visible_param")
    snow = include(parse("Includes.xml"), "ThemeSnow")
    if snow is None:
        fail("Includes.xml has no ThemeSnow include")
        return
    param = next((p for p in snow.findall("param") if p.get("name") == "visible"), None)
    if param is None or param.get("default") != "true":
        fail("ThemeSnow's visible parameter is missing or not true by default")
    group = snow.find("definition/control")
    vis = group.find("visible") if group is not None else None
    if vis is None or (vis.text or "").strip() != "$PARAM[visible]":
        fail("ThemeSnow's group is not gated on $PARAM[visible]")


def test_every_speed_draws_one_pair():
    """
    <summary>For every stored value, with the snow on, exactly one far and one
    near layer draw, at the times of the speed the value reads as; empty and
    unrecognised values read as Normal; Normal is slower than the old rate,
    Fast is the old rate, and the speeds are in order.</summary>
    """
    print("running test_every_speed_draws_one_pair")
    includes = parse("Includes.xml")
    exprs = expressions(includes)
    layers = snow_layers(includes)
    times = {}
    for value, reads_as, _label in CASES:
        try:
            shown = visible_layers(layers, exprs, value, False)
        except ValueError as exc:
            fail(str(exc))
            continue
        far = [ms for tex, ms in shown if tex.endswith("snow_far.png")]
        near = [ms for tex, ms in shown if tex.endswith("snow_near.png")]
        if len(far) != 1 or len(near) != 1:
            fail("speed %r draws %d far and %d near layers, expected one each" % (value, len(far), len(near)))
            continue
        pair = (far[0], near[0])
        if reads_as in times and times[reads_as] != pair:
            fail("speed %r should read as %s but draws %s, not %s" % (value, reads_as, pair, times[reads_as]))
        times.setdefault(reads_as, pair)
    if set(times) != {"veryslow", "slow", "normal", "fast"}:
        fail("not every speed was reached: %s" % sorted(times))
        return
    if times["fast"] != OLD_MS:
        fail("Fast should keep the old rate %s, it draws %s" % (OLD_MS, times["fast"]))
    normal = times["normal"]
    if not (normal[0] >= OLD_MS[0] * 1.5 and normal[1] >= OLD_MS[1] * 1.5):
        fail("the default, Normal, %s is not noticeably slower than the old %s" % (normal, OLD_MS))
    order = [times[k] for k in ("fast", "normal", "slow", "veryslow")]
    for a, b in zip(order, order[1:]):
        if not (b[0] > a[0] and b[1] > a[1]):
            fail("speeds are not in order, slowest last: %s" % order)
            break
    print("  %s" % ", ".join("%s %s" % (k, times[k]) for k in ("veryslow", "slow", "normal", "fast")))


def test_off_switch_stops_all_snow():
    """
    <summary>With theme_snow_off set no snow layer draws at any speed; with it
    clear, which is the default, the snow draws.</summary>
    """
    print("running test_off_switch_stops_all_snow")
    includes = parse("Includes.xml")
    exprs = expressions(includes)
    layers = snow_layers(includes)
    if not layers:
        fail("ChristmasLayers has no snow layers")
        return
    for value, _reads, _label in CASES:
        try:
            if visible_layers(layers, exprs, value, True):
                fail("snow still draws at speed %r with the switch off" % value)
            if not visible_layers(layers, exprs, value, False):
                fail("no snow draws at speed %r with the switch on" % value)
        except ValueError as exc:
            fail(str(exc))


def test_switch_row_and_default():
    """
    <summary>The switch row shows on while theme_snow_off is clear and only
    toggles it, and nothing in the skin's XML or service sets it, so the snow
    is on for anyone who never touches the row.</summary>
    """
    print("running test_switch_row_and_default")
    settings = parse("SkinSettings.xml")
    row = next((c for c in settings.iter("control") if c.get("id") == SWITCH_ID), None)
    if row is None or row.get("type") != "radiobutton":
        fail("no radiobutton row %s in SkinSettings.xml" % SWITCH_ID)
        return
    if (row.findtext("selected") or "").strip() != "!Skin.HasSetting(%s)" % OFF:
        fail("row %s is not selected by !Skin.HasSetting(%s)" % (SWITCH_ID, OFF))
    clicks = [(c.text or "").strip() for c in row.findall("onclick")]
    if clicks != ["Skin.ToggleSetting(%s)" % OFF]:
        fail("row %s should only toggle %s, it runs %s" % (SWITCH_ID, OFF, clicks))
    setter = re.compile(r"Skin\.(SetBool|SetSetting|ToggleSetting)\(\s*%s\b" % OFF)
    count = 0
    for name in sorted(os.listdir(XML)):
        if name.endswith(".xml"):
            with open(os.path.join(XML, name), encoding="utf-8") as fh:
                count += len(setter.findall(fh.read()))
    with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as fh:
        if OFF in fh.read():
            fail("service.py names %s; only the row may set it" % OFF)
    if count != 1:
        fail("%s is set in %d places, expected only its own row" % (OFF, count))


def test_speed_row_cycles_every_value():
    """
    <summary>From every stored value exactly one onclick line fires, the cycle
    visits all four speeds and returns, and an unrecognised value joins the
    cycle as Normal does. The row's label names the speed each value reads as.</summary>
    """
    print("running test_speed_row_cycles_every_value")
    settings = parse("SkinSettings.xml")
    includes = parse("Includes.xml")
    exprs = expressions(includes)
    row = next((c for c in settings.iter("control") if c.get("id") == SPEED_ID), None)
    if row is None:
        fail("no row %s in SkinSettings.xml" % SPEED_ID)
        return
    if "$VAR[SnowSpeedLabel]" not in (row.findtext("label") or ""):
        fail("row %s does not show $VAR[SnowSpeedLabel]" % SPEED_ID)
    clicks = [(c.get("condition") or "true", (c.text or "").strip()) for c in row.findall("onclick")]

    def click(value):
        """<summary>Runs one press of the row.</summary><param name="value">The stored value.</param>
        <returns>The value after the press, or None when not exactly one line fired.</returns>"""
        fired = [act for cond, act in clicks if evaluate(cond, exprs, value, False)]
        if len(fired) != 1:
            fail("from %r, %d onclick lines fire, expected one: %s" % (value, len(fired), fired))
            return None
        m = re.fullmatch(r"Skin\.SetString\(%s,(\w+)\)" % SPEED, fired[0])
        if m:
            return m.group(1)
        if fired[0] == "Skin.Reset(%s)" % SPEED:
            return ""
        fail("unexpected onclick action %s" % fired[0])
        return None

    reads = {v: r for v, r, _l in CASES}
    for start in [v for v, _r, _l in CASES]:
        seen = []
        value = start
        for _ in range(4):
            value = click(value)
            if value is None:
                break
            seen.append(reads.get(value, "normal"))
        if value is not None and sorted(seen) != ["fast", "normal", "slow", "veryslow"]:
            fail("four presses from %r visit %s, not every speed once" % (start, seen))

    variable = next((v for v in includes.iter("variable") if v.get("name") == "SnowSpeedLabel"), None)
    if variable is None:
        fail("Includes.xml has no SnowSpeedLabel variable")
        return
    for value, _reads, want in CASES:
        got = None
        for v in variable.findall("value"):
            if evaluate(v.get("condition") or "true", exprs, value, False):
                got = (v.text or "").strip()
                break
        if got != "$LOCALIZE[%s]" % want:
            fail("speed %r labels as %s, expected $LOCALIZE[%s]" % (value, got, want))


def test_strings_help_preview_and_docs():
    """
    <summary>The new strings exist, both rows have a help line and are named in
    the help expression, both are named as having no preview, and the
    settings and features docs mention the snow.</summary>
    """
    print("running test_strings_help_preview_and_docs")
    with open(STRINGS, encoding="utf-8") as fh:
        po = fh.read()
    for sid in NEW_STRINGS:
        if po.count('msgctxt "#%s"' % sid) != 1:
            fail("strings.po should hold string %s exactly once" % sid)
    helpers = parse("Includes_SettingsHelp.xml")
    shown = expressions(helpers).get("settings_help_shown", "")
    mapped = {v.get("condition"): (v.text or "").strip() for v in helpers.iter("value")}
    for rid, sid in ((SWITCH_ID, "32052"), (SPEED_ID, "32053")):
        if "Control.HasFocus(%s)" % rid not in shown:
            fail("row %s is not in settings_help_shown" % rid)
        if mapped.get("Control.HasFocus(%s)" % rid) != "$LOCALIZE[%s]" % sid:
            fail("row %s has no help line $LOCALIZE[%s]" % (rid, sid))
    none = expressions(parse("Includes_SettingsPreview.xml")).get("settings_preview_none", "")
    for rid in (SWITCH_ID, SPEED_ID):
        if "Control.HasFocus(%s)" % rid not in none:
            fail("row %s is not named in settings_preview_none" % rid)
    for doc in ("SETTINGS.md", "FEATURES.md"):
        with open(os.path.join(DOCS, doc), encoding="utf-8") as fh:
            if "snow" not in fh.read().lower():
                fail("docs/%s does not mention the Christmas snow" % doc)


if __name__ == "__main__":
    test_snow_include_takes_a_visible_param()
    test_every_speed_draws_one_pair()
    test_off_switch_stops_all_snow()
    test_switch_row_and_default()
    test_speed_row_cycles_every_value()
    test_strings_help_preview_and_docs()
    if FAILURES:
        print("test_theme_snow: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_theme_snow: all checks passed")
