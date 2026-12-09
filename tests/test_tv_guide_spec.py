#!/usr/bin/env python3
"""
<summary>
Spec tests for the TV user guide window (roadmap item 26): a Guide entry on
the Skin Settings Overall page opens a scrolling guide built from the help
panel strings and the README.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed; the skin XML is read with
ElementTree and as text, and strings.po as data. One line is printed per
check and the script exits 1 when any check fails.

Usage:
    python3 tests/test_tv_guide_spec.py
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
SIDEBAR = {"overall": "7003", "themes": "7010", "mainmenu": "7006", "home": "7001", "background": "7005", "media": "7002",
           "lists": "7007", "video": "7004", "radarr": "7008", "addons": "7009"}  # the page list buttons
PAGES = {"overall": "31235", "themes": "32097", "mainmenu": "31437", "home": "31237",
         "background": "31236", "media": "31238", "lists": "31438",
         "video": "31239", "radarr": "31580", "addons": "31687"}
ROW_TYPES = ("button", "radiobutton", "togglebutton", "spincontrolex",
             "spincontrol", "edit", "sliderex")
FAILURES = []


def check(name, ok, detail=""):
    """
    <summary>Record and print one check.</summary>
    <param name="name">What the check covers, named after the requirement.</param>
    <param name="ok">True when the requirement holds.</param>
    <param name="detail">Extra text shown on failure.</param>
    <returns>Nothing.</returns>
    <remarks>Failures are collected so every check runs.</remarks>
    """
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok or not detail else "  [" + detail + "]"))
    if not ok:
        FAILURES.append(name)


def read(name):
    """
    <summary>Read a skin XML file as text.</summary>
    <param name="name">File name inside the skin xml folder.</param>
    <returns>The file text, or an empty string when it is missing.</returns>
    <remarks>A missing file makes its checks fail rather than crash.</remarks>
    """
    path = os.path.join(XML, name)
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def parse(name):
    """
    <summary>Parse a skin XML file.</summary>
    <param name="name">File name inside the skin xml folder.</param>
    <returns>The root element, or None when missing or malformed.</returns>
    <remarks>Used for every structural check.</remarks>
    """
    try:
        return ET.fromstring(read(name).encode("utf-8"))
    except ET.ParseError:
        return None


def text_of(node, tag):
    """
    <summary>Text of the first direct child with a tag.</summary>
    <param name="node">The parent element.</param>
    <param name="tag">The child tag.</param>
    <returns>Stripped text, or None when absent.</returns>
    <remarks>Empty elements give an empty string.</remarks>
    """
    child = node.find(tag)
    return None if child is None else (child.text or "").strip()


def by_id(root, cid):
    """
    <summary>Find a control by its id attribute.</summary>
    <param name="root">Element to search under.</param>
    <param name="cid">The id as a string.</param>
    <returns>The control element, or None.</returns>
    <remarks>Searches all descendants.</remarks>
    """
    for ctl in root.iter("control"):
        if ctl.get("id") == cid:
            return ctl
    return None


def page_group(settings, key):
    """
    <summary>Find the settings page group for a category key.</summary>
    <param name="settings">Root of SkinSettings.xml.</param>
    <param name="key">The settings_category value.</param>
    <returns>The group element whose visible names the key, or None.</returns>
    <remarks>Matches settings_category),KEY) in a direct visible child.</remarks>
    """
    needle = "settings_category),%s)" % key
    for grp in settings.iter("control"):
        if grp.get("type") != "group":
            continue
        for vis in grp.findall("visible"):
            if needle in (vis.text or ""):
                return grp
    return None


def label_id(label):
    """
    <summary>The string id a row label points at.</summary>
    <param name="label">The label text.</param>
    <returns>The bare number or first LOCALIZE id, or None.</returns>
    <remarks>None means the row label has no string of its own.</remarks>
    """
    if re.fullmatch(r"\d+", label):
        return label
    found = re.search(r"\$LOCALIZE\[(\d+)\]", label)
    return found.group(1) if found else None


def help_map(helptext):
    """
    <summary>Map control ids to help string ids from SettingsHelp.</summary>
    <param name="helptext">Text of Includes_SettingsHelp.xml.</param>
    <returns>Dict of control id to help string id.</returns>
    <remarks>Reads the values of the SettingsHelp variable only.</remarks>
    """
    root = ET.fromstring(helptext.encode("utf-8"))
    out = {}
    for var in root.iter("variable"):
        if var.get("name") != "SettingsHelp":
            continue
        for val in var.findall("value"):
            ids = re.findall(r"Control\.HasFocus\((\d+)\)", val.get("condition", ""))
            loc = re.search(r"\$LOCALIZE\[(\d+)\]", val.text or "")
            for cid in ids:
                if loc:
                    out[cid] = loc.group(1)
    return out


def guide_values():
    """
    <summary>Read the GuideText variable.</summary>
    <param name="">None.</param>
    <returns>List of (condition, text) pairs, or None when missing.</returns>
    <remarks>Conditions are None for an unconditioned value.</remarks>
    """
    root = parse("Includes_Guide.xml")
    if root is None:
        return None
    for var in root.iter("variable"):
        if var.get("name") == "GuideText":
            return [(v.get("condition"), v.text or "") for v in var.findall("value")]
    return None


def po_ids():
    """
    <summary>Read strings.po as a dict.</summary>
    <param name="">None.</param>
    <returns>Dict of numeric id to msgid.</returns>
    <remarks>Single line msgids only, which is all the checks need.</remarks>
    """
    with open(PO, encoding="utf-8") as handle:
        data = handle.read()
    return dict(re.findall(r'msgctxt "#(\d+)"\s*\nmsgid "(.*)"', data))


def main():
    """
    <summary>Run every check.</summary>
    <param name="">None.</param>
    <returns>Process exit code, 1 when any check failed.</returns>
    <remarks>One printed line per check.</remarks>
    """
    win = parse("Custom_1157_Guide.xml")
    settings = parse("SkinSettings.xml")
    values = guide_values()
    helps = help_map(read("Includes_SettingsHelp.xml"))
    po = po_ids()

    # 1. The window.
    check("window 1157 exists with id 1157", win is not None and win.tag == "window" and (win.get("id") == "1157" or text_of(win, "id") == "1157"))
    sections = []
    if win is not None:
        check("window default control is 9000", text_of(win, "defaultcontrol") == "9000")
        lst = by_id(win, "9000")
        check("list 9000 exists", lst is not None)
        if lst is not None:
            check("list 9000 onright is 1000", text_of(lst, "onright") == "1000")
            for item in lst.iter("item"):
                prop = [p.text.strip() for p in item.findall("property") if p.get("name") == "section"]
                sections.append(prop[0] if prop else None)
                lab = text_of(item, "label") or ""
                check("list item %s label is a LOCALIZE" % (prop[:1],), re.fullmatch(r"\$LOCALIZE\[\d+\]", lab) is not None, lab)
            check("list has static items with section properties", len(sections) > 0 and None not in sections)
        box = by_id(win, "5")
        check("textbox 5 shows GuideText", box is not None and box.get("type") == "textbox" and text_of(box, "label") == "$VAR[GuideText]")
        check("textbox 5 pagecontrol is 60", box is not None and text_of(box, "pagecontrol") == "60")
        bar = by_id(win, "60")
        check("scrollbar 60 exists", bar is not None and bar.get("type") == "scrollbar")
        btn = by_id(win, "1000")
        check("hidden button 1000 pages the text", btn is not None and text_of(btn, "onup") == "PageUp(60)" and text_of(btn, "ondown") == "PageDown(60)" and text_of(btn, "onleft") == "9000")
        bad = [c.get("id") for c in win.iter("control") if c.get("type") in ("button", "radiobutton") and c.find("disabledcolor") is None]
        check("every button and radiobutton has a disabledcolor", not bad, str(bad))

    # 2. The variable and its include.
    check("Includes.xml loads Includes_Guide.xml", '<include file="Includes_Guide.xml"/>' in read("Includes.xml").replace(" />", "/>"))
    check("GuideText variable exists", values is not None)
    keys = []
    if values:
        conds, last = values[:-1], values[-1]
        check("last GuideText value has no condition and empty text", last[0] is None and last[1].strip() == "")
        pat = re.compile(r"^String\.IsEqual\(Container\(9000\)\.ListItem\.Property\(section\),(\w+)\)$")
        matches = [pat.match((c or "").strip()) for c, _ in conds]
        check("every GuideText condition has the section form", all(matches))
        keys = [m.group(1) for m in matches if m]
        check("GuideText keys equal the list section properties", set(keys) == set(s for s in sections if s), "%s vs %s" % (sorted(set(keys)), sorted(set(sections))))
        check("GuideText keys are unique", len(keys) == len(set(keys)))
        for key in ("start", "homescreen", "library", "know") + tuple(PAGES):
            check("GuideText has key " + key, key in keys)

    # Page keys come from SkinSettings.xml.
    if settings is not None:
        found = set(re.findall(r"settings_category\),(\w+)\)", read("SkinSettings.xml")))
        check("settings page keys are the ten expected", set(PAGES) <= found, str(sorted(found)))

    # 3. Page content.
    text_by_key = dict(zip(keys, [t for _, t in (values or [])[:-1]])) if values else {}
    for key, title in PAGES.items():
        body = text_by_key.get(key)
        if body is None or settings is None:
            check("page %s has a GuideText value" % key, False)
            continue
        grp = page_group(settings, key)
        check("page %s group found in SkinSettings.xml" % key, grp is not None)
        if grp is None:
            continue
        flat = re.sub(r"\s+", "", body)
        # refined after review: a page opens with its page list summary, which
        # names the page, in place of a bold title that would repeat it
        summary = helps.get(SIDEBAR.get(key, ""))
        check("page %s starts with its page list summary" % key,
              summary is not None and flat.startswith("$LOCALIZE[%s][CR][CR]" % summary), flat[:60])
        pos = 0
        ordered = True
        missing = []
        rows = 0
        for ctl in grp.iter("control"):
            if ctl.get("type") not in ROW_TYPES or not ctl.get("id"):
                continue
            label = text_of(ctl, "label")
            if not label:
                continue
            rows += 1
            hid = helps.get(ctl.get("id"))
            if hid is None:
                missing.append(ctl.get("id") + " (no help)")
                continue
            lid = label_id(label)
            snippet = ("[B]$LOCALIZE[%s][/B][CR]$LOCALIZE[%s]" % (lid, hid)) if lid else "$LOCALIZE[%s]" % hid
            at = flat.find(snippet, pos)
            if at < 0:
                if snippet not in flat:
                    missing.append(ctl.get("id"))
                elif snippet not in flat[:pos]:
                    ordered = False
                # refined after review: a row said already (the main menu
                # slots share their three rows) is not said again
                continue
            pos = at + len(snippet)
        check("page %s has %d rows, each with label and help present" % (key, rows), rows > 0 and not missing, str(missing))
        check("page %s rows appear in drawing order" % key, ordered and not missing, str(missing))

    # 4. Prose and strings.
    for sid in ("32008", "32009", "32010", "32011"):
        used = sid in re.findall(r"\$LOCALIZE\[(\d+)\]", read("Custom_1157_Guide.xml"))
        check("string %s is a list label" % sid, used)
    for n in range(32012, 32023):
        count = sum(1 for _, t in (values or []) if "$LOCALIZE[%d]" % n in t)
        check("body %d appears in exactly one GuideText value" % n, count == 1, "count %d" % count)
    check("string 32005 is Guide", po.get("32005") == "Guide")
    check("string 32006 is Open the Guide", po.get("32006") == "Open the Guide")
    check("string 32007 contains [CR]Where:", "[CR]Where:" in po.get("32007", ""))

    # 5. The Overall page button.
    if settings is not None:
        grp = page_group(settings, "overall")
        btn = by_id(grp, "7337") if grp is not None else None
        check("button 7337 exists on Overall", btn is not None and btn.get("type") == "button")
        if btn is not None:
            check("7337 label is 32006", text_of(btn, "label") == "32006")
            check("7337 onclick is ActivateWindow(1157)", text_of(btn, "onclick") == "ActivateWindow(1157)")
            check("7337 has a disabledcolor", btn.find("disabledcolor") is not None)
            check("7337 onup is 7315 and ondown is 7900", text_of(btn, "onup") == "7315" and text_of(btn, "ondown") == "7900")
            check("7337 onleft is 7322", text_of(btn, "onleft") == "7322")
            box = None
            try:
                box = tuple(int(text_of(btn, t)) for t in ("left", "top", "width", "height"))
            except (TypeError, ValueError):
                pass
            check("7337 has numeric left, top, width and height", box is not None)
            if box:
                clash = []
                for ctl in grp.iter("control"):
                    if ctl is btn or not (text_of(ctl, "label") or ""):
                        continue
                    try:
                        o = tuple(int(text_of(ctl, t)) for t in ("left", "top", "width", "height"))
                    except (TypeError, ValueError):
                        continue
                    if box[0] < o[0] + o[2] and o[0] < box[0] + box[2] and box[1] < o[1] + o[3] and o[1] < box[1] + box[3]:
                        clash.append(ctl.get("id") or ctl.get("type"))
                check("7337 overlaps no other labelled control", not clash, str(clash))
        for cid, tag, want in (("7315", "ondown", "7337"), ("7900", "onup", "7337"), ("7322", "onright", "7337")):
            ctl = by_id(grp, cid) if grp is not None else None
            check("%s %s is %s" % (cid, tag, want), ctl is not None and text_of(ctl, tag) == want)
    helptext = read("Includes_SettingsHelp.xml")
    shown = re.search(r'<expression name="settings_help_shown">(.*?)</expression>', helptext, re.S)
    check("settings_help_shown contains 7337", bool(shown) and "Control.HasFocus(7337)" in shown.group(1))
    check("SettingsHelp maps 7337 to 32007", helps.get("7337") == "32007")
    none = re.search(r'<expression name="settings_preview_none">(.*?)</expression>', read("Includes_SettingsPreview.xml"), re.S)
    check("settings_preview_none contains 7337", bool(none) and "Control.HasFocus(7337)" in none.group(1))

    # 6. Footprint.
    allowed = {"Custom_1157_Guide.xml", "Includes_Guide.xml", "SkinSettings.xml", "Includes_SettingsHelp.xml", "Includes_SettingsPreview.xml", "Includes.xml"}
    pattern = re.compile(r"1157|GuideText|Includes_Guide")
    strays = []
    for name in sorted(os.listdir(XML)):
        if name.endswith(".xml") and name not in allowed and pattern.search(read(name)):
            strays.append(name)
    check("no other xml file mentions 1157, GuideText or Includes_Guide", not strays, str(strays))
    check("Home.xml has no mention of the guide", not pattern.search(read("Home.xml")) and not pattern.search(read("Includes_Home.xml")))

    print("\n%d failure(s)" % len(FAILURES) if FAILURES else "\nAll checks passed")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
