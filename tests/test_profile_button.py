#!/usr/bin/env python3
"""
<summary>
Checks for the round Switch profile button on the Home corner bar
(PROFILE-BUTTON, 06/12/2026): the button itself, its Skin Settings switch,
help line, settings preview hooks, strings and icon, and the corner bar box
still wide enough for every item it can show at once.
</summary>
<remarks>
No Kodi is needed: the skin XML is read as text and parsed with
ElementTree. The box arithmetic matters because a grouplist that overflows
its width drops its alignment and scrolls, which once clipped the Power
icon off screen. A standalone script: build_zip.py runs it and stops on a
non zero exit.
Usage:
    python3 tests/test_profile_button.py
</remarks>
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
FAILURES = []
SETTING = "7127"


def check(cond, what):
    """
    <summary>Record a failed expectation instead of stopping at it.</summary>
    <param name="cond">The expectation.</param>
    <param name="what">What was expected, for the report.</param>
    """
    if not cond:
        FAILURES.append(what)
        print("  FAILED: " + what)


def parse(name):
    """
    <summary>Parse one skin XML file.</summary>
    <param name="name">File name inside skin.functional/xml.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def corner_bar():
    """
    <summary>The HomeCornerBar include definition.</summary>
    <returns>The include element from Includes_Home.xml.</returns>
    """
    root = parse("Includes_Home.xml")
    return next(i for i in root.iter("include") if i.get("name") == "HomeCornerBar")


def test_button():
    """<summary>The button logs off to the profile picker and shows only with more than one profile and its switch on.</summary>"""
    print("test_button")
    bar = corner_bar()
    btn = next((c for c in bar.iter("control") if c.get("id") == "$PARAM[id_profile]"), None)
    check(btn is not None, "HomeCornerBar has a button with id $PARAM[id_profile]")
    if btn is None:
        return
    check(btn.get("type") == "button", "the profile control is a plain button, so the grouplist's arrows reach it")
    clicks = [c.text for c in btn.findall("onclick")]
    # PROFILE-MODE (07/12/2026): the press goes to the helper, which logs off
    # in the master profile and loads the master from Kids or Adult.
    check(clicks == ["Skin.SetString(profile_mode_command,switch)"],
          "the button hands the press to the helper, got %r" % clicks)
    vis = btn.findtext("visible") or ""
    check("Integer.IsGreater(System.ProfileCount,1)" in vis, "hidden while Kodi has one profile")
    check("Skin.HasSetting(hide_profile_button)" in vis and "$PARAM[flip_profile]" in vis,
          "follows hide_profile_button and flips in the settings preview")
    check(any(i.get("content") == "HomeCircleFade" for i in btn.findall("include")),
          "fades with the other round buttons while Home is decluttered")
    textures = [t.text for t in btn if t.tag in ("texturefocus", "texturenofocus")]
    check(textures == ["icons/home_profile.png"] * 2, "uses icons/home_profile.png, got %r" % textures)
    ids = [c.get("id") for c in bar.iter("control") if c.get("type") == "button"]
    check(ids.index("$PARAM[id_profile]") + 1 == ids.index("$PARAM[id_power]"),
          "the profile button sits just before Power")


def test_box_width():
    """<summary>The box holds every item at once with slack, and each instance keeps its 40px margin.</summary>"""
    print("test_box_width")
    bar = corner_bar()
    grp = next(c for c in bar.iter("control") if c.get("id") == "$PARAM[id_bar]")
    width = int(grp.findtext("width"))
    gap = int(grp.findtext("itemgap"))
    items = [int(c.findtext("width")) for c in grp if c.tag == "control"]
    need = sum(items) + gap * (len(items) - 1)
    check(need <= width, "every item at once needs %d, the box is %d" % (need, width))
    for name in ("Home.xml", "Includes_Home.xml"):
        for inc in parse(name).iter("include"):
            if inc.get("content") != "HomeCornerBar":
                continue
            params = {p.get("name"): p.get("value") for p in inc.findall("param")}
            left, align = int(params.get("left", "400")), params.get("align", "right")
            if align == "right":
                check(left + width == 1880, "%s right instance ends at x 1880, got %d" % (name, left + width))
            elif align == "left":
                check(left == 40, "%s left instance starts at x 40, got %d" % (name, left))
            else:
                check(left * 2 + width == 1920, "%s centre instance is centred, left %d" % (name, left))


def test_instances():
    """<summary>Every corner bar instance passes its own unique id_profile; the stage flips on the setting.</summary>"""
    print("test_instances")
    for name in ("Home.xml", "Includes_Home.xml"):
        text = open(os.path.join(XML, name), encoding="utf-8").read()
        insts = [i for i in parse(name).iter("include") if i.get("content") == "HomeCornerBar"]
        check(len(insts) == 3, "%s has three corner bar instances, got %d" % (name, len(insts)))
        for inc in insts:
            params = {p.get("name"): p.get("value") for p in inc.findall("param")}
            pid = params.get("id_profile")
            check(bool(pid), "%s instance %s passes id_profile" % (name, params.get("id_bar")))
            if pid:
                check(len(re.findall(r'(?:id|value)="%s"' % pid, text)) == 1,
                      "%s id %s is used once in the window" % (name, pid))
            if name == "Includes_Home.xml":
                check(params.get("flip_profile") == "Control.HasFocus(%s)" % SETTING,
                      "the stage instance %s flips on the setting" % params.get("id_bar"))


def test_setting():
    """<summary>The Skin Settings switch, its help line, preview hooks, strings and icon are all in place.</summary>"""
    print("test_setting")
    root = parse("SkinSettings.xml")
    rb = [c for c in root.iter("control") if c.get("id") == SETTING]
    check(len(rb) == 1, "SkinSettings has one control %s" % SETTING)
    if rb:
        check(rb[0].findtext("onclick") == "Skin.ToggleSetting(hide_profile_button)", "the switch toggles hide_profile_button")
        check(rb[0].findtext("selected") == "!Skin.HasSetting(hide_profile_button)", "the switch reads on by default")
        check(rb[0].findtext("label") == "32054", "the switch is labelled by string 32054")
    hlp = open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8").read()
    check('<value condition="Control.HasFocus(%s)">$LOCALIZE[32055]</value>' % SETTING in hlp, "help line 32055 for the switch")
    check(re.search(r'name="settings_help_shown">[^<]*Control\.HasFocus\(%s\)' % SETTING, hlp) is not None,
          "the help panel shows for the switch")
    pv = open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8").read()
    for expr in ("settings_preview_shown", "stage_region_cornerbar"):
        check(re.search(r'name="%s">[^<]*Control\.HasFocus\(%s\)' % (expr, SETTING), pv) is not None,
              "%s includes the switch" % expr)
    po = open(os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po"), encoding="utf-8").read()
    for sid in ("32054", "32055"):
        check(po.count('msgctxt "#%s"' % sid) == 1, "string %s is defined once" % sid)
    check(os.path.isfile(os.path.join(SKIN, "media", "icons", "home_profile.png")), "icons/home_profile.png exists")


def main():
    """<summary>Run every check and exit non zero on any failure.</summary>"""
    for test in (test_button, test_box_width, test_instances, test_setting):
        test()
    if FAILURES:
        print("%d failure(s)" % len(FAILURES))
        sys.exit(1)
    print("all profile button checks passed")


if __name__ == "__main__":
    main()
