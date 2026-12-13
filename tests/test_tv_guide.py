#!/usr/bin/env python3
"""
<summary>
Tests for the Guide window (roadmap item 26): the generated text is current,
every help string the help panel shows appears in the guide, every page of
Skin Settings has a section and a list item, the window and the Overall
page button are wired and reachable, and the strings exist.
</summary>
<remarks>
No Kodi is needed. build_guide.py is imported and its build() compared with
Includes_Guide.xml on disk, so a help line added without rerunning the
script fails here. Exits non zero when a check fails.
Usage:
    python3 tests/test_tv_guide.py
</remarks>
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
WINDOW = "Custom_1157_Guide.xml"
BUTTON = "7337"
HELP_STRING = "32007"
STRINGS = tuple(range(32005, 32027))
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
    <summary>Parses one XML file from the skin's xml folder.</summary>
    <param name="name">The file name.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def test_generated_text_is_current():
    """<summary>Includes_Guide.xml equals what build_guide.py writes today, with nothing skipped.</summary>"""
    print("running test_generated_text_is_current")
    sys.path.insert(0, ROOT)
    import build_guide  # noqa: E402
    text, skipped = build_guide.build()
    with open(build_guide.OUT, encoding="utf-8") as fh:
        if fh.read() != text:
            fail("Includes_Guide.xml is out of date: run build_guide.py")
    for page, rid in skipped:
        fail("row %s on %s has no help line, so the guide leaves it out" % (rid, page))


def test_every_help_string_is_in_the_guide():
    """<summary>Each help string the SettingsHelp variable can show appears in GuideText.</summary>"""
    print("running test_every_help_string_is_in_the_guide")
    helpers = parse("Includes_SettingsHelp.xml")
    var = next(v for v in helpers.iter("variable") if v.get("name") == "SettingsHelp")
    wanted = {m for v in var.findall("value") for m in re.findall(r"\$LOCALIZE\[(\d+)\]", v.text or "")}
    guide = parse("Includes_Guide.xml")
    text = next(v for v in guide.iter("variable") if v.get("name") == "GuideText")
    shown = {m for v in text.findall("value") for m in re.findall(r"\$LOCALIZE\[(\d+)\]", v.text or "")}
    missing = sorted(wanted - shown)
    if missing:
        fail("help strings not in the guide: %s" % ", ".join(missing))
    print("  %d help strings checked" % len(wanted))


def test_sections_and_items_match():
    """<summary>Every section the text knows has a list item and the other way round, and every settings page is one.</summary>"""
    print("running test_sections_and_items_match")
    guide = parse("Includes_Guide.xml")
    text = next(v for v in guide.iter("variable") if v.get("name") == "GuideText")
    sections = {m.group(1) for v in text.findall("value")
                for m in [re.search(r"Property\(section\),(\w+)\)", v.get("condition") or "")] if m}
    window = parse(WINDOW)
    lst = next(c for c in window.iter("control") if c.get("id") == "9000")
    items = {p.text for item in lst.iter("item") for p in item.findall("property") if p.get("name") == "section"}
    if sections != items:
        fail("sections %s against list items %s" % (sorted(sections), sorted(items)))
    settings = parse("SkinSettings.xml")
    pages = set(re.findall(r"settings_category\),(\w+)\)",
                           " ".join((v.text or "") for v in settings.iter("visible"))))
    for page in pages:
        if page not in sections:
            fail("settings page %s has no guide section" % page)
    import build_guide  # noqa: E402
    intros = build_guide.page_intros()
    for page, sid in intros.items():
        value = next((v for v in text.findall("value") if "Property(section),%s)" % page in (v.get("condition") or "")), None)
        if value is None or not (value.text or "").startswith("$LOCALIZE[%d][CR]" % sid):
            fail("page %s does not open with its page list summary %d" % (page, sid))
    last = text.findall("value")[-1]
    if last.get("condition") or (last.text or "").strip():
        fail("GuideText should end with an empty unconditioned value")


def test_window_wiring():
    """<summary>The list goes Right to the hidden pager, which pages scrollbar 60 and goes Left to the list; the textbox reads GuideText and pages by 60.</summary>"""
    print("running test_window_wiring")
    window = parse(WINDOW)
    if window.get("id") != "1157":
        fail("the guide window id is %s, expected 1157" % window.get("id"))
    ctrls = {c.get("id"): c for c in window.iter("control") if c.get("id")}
    for cid in ("9000", "5", "60", "1000"):
        if cid not in ctrls:
            fail("control %s is missing" % cid)
    if all(cid in ctrls for cid in ("9000", "5", "60", "1000")):
        if ctrls["9000"].findtext("onright") != "1000":
            fail("Right from the list should land on the pager")
        if ctrls["1000"].findtext("onleft") != "9000" or ctrls["1000"].findtext("onup") != "PageUp(60)" \
                or ctrls["1000"].findtext("ondown") != "PageDown(60)":
            fail("the pager must go Left to the list and page scrollbar 60")
        if ctrls["5"].findtext("label") != "$VAR[GuideText]" or ctrls["5"].findtext("pagecontrol") != "60":
            fail("the textbox must show GuideText and page by scrollbar 60")
        if (window.findtext("defaultcontrol") or "").strip() != "9000":
            fail("the list should take focus first")
    if "SetFocus(9000,0,absolute)" not in [(o.text or "") for o in window.findall("onload")]:
        fail("the window should open on the first section every time")


def test_overall_button():
    """
    <summary>Open the Guide sits on the Overall page, opens window 1157, is reachable and has help, and no preview by choice.</summary>
    <remarks>ABOUT-CODE-52: the tap target that sat below the button is gone, so its Down stays on it.</remarks>
    """
    print("running test_overall_button")
    settings = parse("SkinSettings.xml")
    button = next((c for c in settings.iter("control") if c.get("id") == BUTTON), None)
    if button is None:
        fail("no control %s" % BUTTON)
        return
    if "ActivateWindow(1157)" not in [(o.text or "") for o in button.findall("onclick")]:
        fail("the button does not open window 1157")
    if button.find("disabledcolor") is None:
        fail("the button has no disabledcolor")
    links = {c.get("id"): c for c in settings.iter("control") if c.get("id")}
    if links["7315"].findtext("ondown") != BUTTON or links["7322"].findtext("onright") != BUTTON:
        fail("the button is not reached from Restore from Backup or from the bottom left row")
    if button.findtext("onup") != "7315" or button.findtext("ondown") != BUTTON or button.findtext("onleft") != "7322":
        fail("the button's own Up, Down and Left are wrong")
    helpers = parse("Includes_SettingsHelp.xml")
    shown = next(e.text for e in helpers.iter("expression") if e.get("name") == "settings_help_shown")
    var = next(v for v in helpers.iter("variable") if v.get("name") == "SettingsHelp")
    if "Control.HasFocus(%s)" % BUTTON not in shown:
        fail("the button is not in settings_help_shown")
    if not any("Control.HasFocus(%s)" % BUTTON in (v.get("condition") or "") and HELP_STRING in (v.text or "")
               for v in var.findall("value")):
        fail("the button has no help line %s" % HELP_STRING)
    preview = parse("Includes_SettingsPreview.xml")
    none = next(e.text for e in preview.iter("expression") if e.get("name") == "settings_preview_none")
    if "Control.HasFocus(%s)" % BUTTON not in none:
        fail("the button should be form None in the preview map")
    includes = parse("Includes.xml")
    if not any(i.get("file") == "Includes_Guide.xml" for i in includes.iter("include")):
        fail("Includes.xml does not load Includes_Guide.xml")


def test_strings():
    """<summary>Strings 32005 to 32022 exist and the help string carries a Where line.</summary>"""
    print("running test_strings")
    with open(PO, encoding="utf-8") as fh:
        po = fh.read()
    for sid in STRINGS:
        if 'msgctxt "#%d"' % sid not in po:
            fail("strings.po has no %d" % sid)
    m = re.search(r'msgctxt "#%s"\nmsgid "([^"]*)"' % HELP_STRING, po)
    if not m or "[CR]Where:" not in m.group(1):
        fail("help string %s lacks a Where line" % HELP_STRING)


if __name__ == "__main__":
    test_generated_text_is_current()
    test_every_help_string_is_in_the_guide()
    test_sections_and_items_match()
    test_window_wiring()
    test_overall_button()
    test_strings()
    if FAILURES:
        print("test_tv_guide: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_tv_guide: all checks passed")
