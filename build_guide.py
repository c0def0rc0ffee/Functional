#!/usr/bin/env python3
"""
<summary>
Writes skin.functional/xml/Includes_Guide.xml, the text of the Guide window
(roadmap item 26): one variable, GuideText, with a value per section of the
guide, built from the help panel strings and the settings rows they belong
to, each page opened by its own one line summary from the page list, so
the guide can never drift from the help panel.
</summary>
<remarks>
The window itself, Custom_1157_Guide.xml, is written by hand and reads
GuideText through the section property of its list item. The settings
sections are generated: for each page of Skin Settings, in the order the
page list shows them, every labelled row in the order it is drawn, as its
label's first string in bold followed by its help string from
Includes_SettingsHelp.xml. A row with no help line is skipped and reported.
The four prose sections (Getting started, Home at a glance, Library and
playing, And also) and Good to know are fixed strings in strings.po, kept in GUIDE_PROSE here.
tests/test_tv_guide.py regenerates the text and fails when the file on disk
differs, so a help string added without rerunning this script fails the
build.
Usage:
    python3 build_guide.py            write the include
    python3 build_guide.py --check    print "up to date" or exit 1
</remarks>
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, "skin.functional")
XML = os.path.join(SKIN, "xml")
OUT = os.path.join(XML, "Includes_Guide.xml")
ROW_TYPES = ("button", "radiobutton", "togglebutton", "spincontrolex", "spincontrol", "edit", "sliderex")
# <summary>The page list's order and each page's sidebar string, from SkinSettings.xml, used only for a page with no summary.</summary>
# <remarks>ABOUT-PAGE-51: About is read only, so its section is its summary alone.</remarks>
PAGES = (("overall", 31235), ("themes", 32097), ("mainmenu", 31437), ("home", 31237), ("background", 31236),
         ("media", 31238), ("lists", 31438), ("video", 31239), ("radarr", 31580), ("addons", 31687),
         ("about", 32205))
# prose sections: section key, its list label string, its body strings in order
GUIDE_PROSE = (
    ("start", 32008, (32012, 32013, 32014)),
    ("homescreen", 32009, (32015, 32016, 32017)),
    ("library", 32010, (32018, 32019, 32020)),
    ("also", 32024, (32025, 32026)),
)
GOOD_TO_KNOW = ("know", 32011, (32021, 32022))


def settings_rows():
    """
    <summary>The labelled rows of every Skin Settings page, in drawing order.</summary>
    <returns>A dict of page key to a list of (row id, label string id or None).</returns>
    """
    root = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    pages = {}
    for group in root.iter("control"):
        vis = " ".join((v.text or "") for v in group.findall("visible"))
        found = re.search(r"settings_category\),(\w+)", vis)
        if group.get("type") != "group" or not found or found.group(1) in pages:
            continue
        rows = []
        for ctrl in group.iter("control"):
            if ctrl.get("type") not in ROW_TYPES or not ctrl.get("id"):
                continue
            label = ctrl.find("label")
            text = (label.text or "").strip() if label is not None else ""
            if not text:
                continue
            sid = re.match(r"^(\d+)$", text) or re.search(r"\$LOCALIZE\[(\d+)\]", text)
            rows.append((ctrl.get("id"), int(sid.group(1)) if sid else None))
        pages[found.group(1)] = rows
    return pages


def help_map():
    """
    <summary>The help string of every settings row, from the help include.</summary>
    <returns>A dict of row id to help string id.</returns>
    """
    root = ET.parse(os.path.join(XML, "Includes_SettingsHelp.xml")).getroot()
    var = next(v for v in root.iter("variable") if v.get("name") == "SettingsHelp")
    out = {}
    for value in var.findall("value"):
        cond = value.get("condition") or ""
        sid = re.search(r"\$LOCALIZE\[(\d+)\]", value.text or "")
        for rid in re.findall(r"Control\.HasFocus\((\d+)\)", cond):
            if sid and rid not in out:
                out[rid] = int(sid.group(1))
    return out


def page_intros():
    """
    <summary>The help string of each page's own entry in the page list, which
    says what the page is for, keyed by page.</summary>
    <returns>A dict of page key to help string id.</returns>
    <remarks>The page list's buttons (7001 to 7009) set settings_category on
    click; their help lines in SettingsHelp are the one line summaries the
    guide opens each page section with.</remarks>
    """
    root = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    helps = help_map()
    out = {}
    for ctrl in root.iter("control"):
        if ctrl.get("type") != "button" or not ctrl.get("id"):
            continue
        for click in ctrl.findall("onclick"):
            found = re.search(r"settings_category,(\w+)\)", click.text or "")
            if found and ctrl.get("id") in helps:
                out.setdefault(found.group(1), helps[ctrl.get("id")])
    return out


def section_value(key, body):
    """
    <summary>One value of GuideText.</summary>
    <param name="key">The section property the list item carries.</param>
    <param name="body">The label text, Kodi markup allowed.</param>
    <returns>The value element as text.</returns>
    """
    return ('\t\t<value condition="String.IsEqual(Container(9000).ListItem.Property(section),%s)">%s</value>\n'
            % (key, body))


def build():
    """
    <summary>The whole include as text, and the rows it had to skip.</summary>
    <returns>(text, skipped), skipped being a list of (page, row id).</returns>
    """
    rows = settings_rows()
    helps = help_map()
    intros = page_intros()
    skipped = []
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n',
             '<!--\n  <summary>\n  The Guide window\'s text (roadmap item 26), one value per section.\n'
             '  Written by build_guide.py from the help panel strings and the\n'
             '  settings rows; do not edit by hand, run the script.\n  </summary>\n-->\n',
             '<includes>\n', '\t<variable name="GuideText">\n']
    for key, _label, body in GUIDE_PROSE:
        parts.append(section_value(key, "[CR][CR]".join("$LOCALIZE[%d]" % s for s in body)))
    for page, title in PAGES:
        lines = []
        seen = set()
        for rid, label_id in rows.get(page, []):
            help_id = helps.get(rid)
            if help_id is None:
                skipped.append((page, rid))
                continue
            # the eight main menu slots share three rows each: say them once
            if (label_id, help_id) in seen:
                continue
            seen.add((label_id, help_id))
            if label_id:
                lines.append("[B]$LOCALIZE[%d][/B][CR]$LOCALIZE[%d]" % (label_id, help_id))
            else:
                lines.append("$LOCALIZE[%d]" % help_id)
        # the page's own summary opens it; it names the page, so no title line
        head = "$LOCALIZE[%d][CR][CR]" % intros[page] if page in intros else "[B]$LOCALIZE[%d][/B][CR][CR]" % title
        body = head + "[CR][CR]".join(lines)
        parts.append(section_value(page, body))
    key, _label, body = GOOD_TO_KNOW
    parts.append(section_value(key, "[CR][CR]".join("$LOCALIZE[%d]" % s for s in body)))
    parts.append("\t\t<value></value>\n\t</variable>\n</includes>\n")
    return "".join(parts), skipped


def main(argv):
    """
    <summary>Writes the include, or checks it is current with --check.</summary>
    <param name="argv">Arguments after the script name.</param>
    <returns>0 when written or current, 1 when --check finds a difference.</returns>
    """
    text, skipped = build()
    for page, rid in skipped:
        print("no help line for row %s on %s, left out of the guide" % (rid, page))
    if "--check" in argv:
        current = open(OUT, encoding="utf-8").read() if os.path.isfile(OUT) else ""
        if current == text:
            print("Includes_Guide.xml is up to date")
            return 0
        print("Includes_Guide.xml is out of date: run build_guide.py")
        return 1
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("wrote %s, %d sections" % (os.path.relpath(OUT, HERE), text.count("<value condition")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
