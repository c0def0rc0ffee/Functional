#!/usr/bin/env python3
"""
<summary>
Tests for Year Under Title, the option that puts the year on its own line
below the title or logo in the middle of the decluttered Home screen.
</summary>
<remarks>
No Kodi is needed; these read the skin's XML, its English strings and the
generated settings map. They prove the switch is off by default, that its
row, strings, help and preview entries are in place, that only the centre
stack changes and that the corner caption is left alone. How the line looks
on a television is the live check's job. Exits non zero when a test fails.

Usage:
    python3 tests/test_declutter_year_spec.py
</remarks>
"""

import glob
import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, "..", "skin.functional")
XML = os.path.join(SKIN, "xml")
STRINGS = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")

SIZES = ("", "larger", "largest")
YEAR_LABEL = "$INFO[Window(home).Property(home_bg_year)]"
SIZE_ATOM = "Skin.String(declutter_centre_size)"
SETTING = "Skin.HasSetting(declutter_centre_year)"


def read(path):
    """
    <summary>The whole text of one file, closed again afterwards.</summary>
    <param name="path">The file to read.</param>
    <returns>Its text.</returns>
    """
    with open(path, encoding="utf-8") as f:
        return f.read()


def root(file_name):
    """
    <summary>The parsed root of one skin XML file.</summary>
    <param name="file_name">File in the xml folder.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, file_name)).getroot()


def named(file_name, tag, name):
    """
    <summary>One named include, variable or expression from a skin XML file.</summary>
    <param name="file_name">File in the xml folder.</param>
    <param name="tag">include, variable or expression.</param>
    <param name="name">Its name attribute.</param>
    <returns>The element.</returns>
    <exception cref="AssertionError">No element of that tag has the name.</exception>
    """
    for el in root(file_name).iter(tag):
        if el.get("name") == name:
            return el
    raise AssertionError("no %s %s" % (tag, name))


def text_of(el, tag):
    """
    <summary>The stripped text of one direct child.</summary>
    <param name="el">The parent element.</param>
    <param name="tag">The child tag.</param>
    <returns>The text, or "" when the child is absent or empty.</returns>
    """
    return (el.findtext(tag) or "").strip()


def po_entries(ident):
    """
    <summary>Every msgid filed under one string id in the English strings.</summary>
    <param name="ident">The number without the hash.</param>
    <returns>A list with one joined msgid per matching msgctxt.</returns>
    """
    found = []
    pattern = r'^msgctxt "#%s"\s*\nmsgid ((?:"(?:[^"\\]|\\.)*"\s*\n?)+)' % ident
    for match in re.finditer(pattern, read(STRINGS), re.M):
        found.append("".join(re.findall(r'"((?:[^"\\]|\\.)*)"', match.group(1))))
    return found


def holds(condition, size):
    """
    <summary>Whether a Kodi boolean condition can be true at one Centre Text Size.</summary>
    <param name="condition">The condition, using +, |, ! and square brackets.</param>
    <param name="size">The value of declutter_centre_size.</param>
    <returns>The result, with every term that is not about the size taken as true.</returns>
    <remarks>A negated term that is not about the size is taken as true as well,
    so only the size decides.</remarks>
    """
    tokens = []
    buf = ""
    depth = 0
    for ch in condition:
        # Square brackets belonging to $EXP[...] stay inside their term.
        if ch == "[" and (depth or buf.strip().endswith("$EXP")):
            depth += 1
        elif ch == "]" and depth:
            depth -= 1
            buf += ch
            continue
        if not depth and ch in "+|![]":
            if buf.strip():
                tokens.append(buf.strip())
            tokens.append(ch)
            buf = ""
        else:
            buf += ch
    if buf.strip():
        tokens.append(buf.strip())

    def either():
        """
        <summary>Terms joined by |.</summary>
        <returns>True, False or None when the size plays no part.</returns>
        """
        value = both()
        while tokens and tokens[0] == "|":
            tokens.pop(0)
            other = both()
            if value is True or other is True:
                value = True
            elif value is None or other is None:
                value = None
            else:
                value = False
        return value

    def both():
        """
        <summary>Terms joined by +.</summary>
        <returns>True, False or None when the size plays no part.</returns>
        """
        value = one()
        while tokens and tokens[0] == "+":
            tokens.pop(0)
            other = one()
            if value is False or other is False:
                value = False
            elif value is None:
                value = other
        return value

    def one():
        """
        <summary>A single term, a negation or a bracketed group.</summary>
        <returns>True, False or None when the size plays no part.</returns>
        """
        token = tokens.pop(0)
        if token == "!":
            value = one()
            return None if value is None else not value
        if token == "[":
            value = either()
            tokens.pop(0)
            return value
        if token == "String.IsEmpty(%s)" % SIZE_ATOM:
            return size == ""
        match = re.fullmatch(r"String\.IsEqual\(%s,\s*(\w*)\)" % re.escape(SIZE_ATOM), token)
        if match:
            return size == match.group(1)
        return None

    return either() is not False


def centre_controls():
    """
    <summary>The controls of the DeclutterCentre grouplist in document order.</summary>
    <returns>A list of (control, conditions) pairs, where conditions holds the
    control's own visible texts and those of the groups around it inside the
    grouplist.</returns>
    <exception cref="AssertionError">The include holds no grouplist.</exception>
    """
    include = named("Includes_Home.xml", "include", "DeclutterCentre")
    grouplist = next((c for c in include.iter("control") if c.get("type") == "grouplist"), None)
    if grouplist is None:
        raise AssertionError("DeclutterCentre has no grouplist")
    found = []

    def walk(el, inherited):
        """
        <summary>Collects the controls below one element.</summary>
        <param name="el">The element to descend.</param>
        <param name="inherited">Visible texts of the groups above.</param>
        """
        for child in el:
            if child.tag == "control":
                own = inherited + [(v.text or "").strip() for v in child.findall("visible")]
                found.append((child, own))
                walk(child, own)
            else:
                walk(child, inherited)

    walk(grouplist, [])
    return found


def caption_labels():
    """
    <summary>The caption text labels of the centre stack.</summary>
    <returns>A list of (position, control, conditions).</returns>
    """
    return [(i, c, v) for i, (c, v) in enumerate(centre_controls())
            if c.get("type") == "label" and text_of(c, "label") == "$VAR[BgCaptionCentreText]"]


def year_labels():
    """
    <summary>The year labels of the centre stack.</summary>
    <returns>A list of (position, control, conditions).</returns>
    """
    return [(i, c, v) for i, (c, v) in enumerate(centre_controls())
            if c.get("type") == "label" and text_of(c, "label") == YEAR_LABEL]


class OffByDefault(unittest.TestCase):
    """<summary>The year line is off until the user switches it on.</summary>"""

    def test_nothing_sets_the_setting_but_its_own_row(self):
        """<summary>No skin XML sets declutter_centre_year, and only its row toggles it.</summary>"""
        toggles = []
        for path in glob.glob(os.path.join(SKIN, "**", "*.xml"), recursive=True):
            text = read(path)
            self.assertNotRegex(text, r"Skin\.(SetBool|Set|SetString)\(declutter_centre_year\s*[,)]",
                                os.path.basename(path))
            toggles += [os.path.basename(path)] * text.count("Skin.ToggleSetting(declutter_centre_year)")
        self.assertEqual(toggles, ["SkinSettings.xml"])


class SettingsRow(unittest.TestCase):
    """<summary>The radiobutton 7352 in SkinSettings.xml.</summary>"""

    def row(self):
        """
        <summary>Control 7352 and the parent holding it.</summary>
        <returns>A (parent, control) pair.</returns>
        <exception cref="AssertionError">There is not exactly one such control.</exception>
        """
        found = [(p, c) for p in root("SkinSettings.xml").iter()
                 for c in p if c.tag == "control" and c.get("id") == "7352"]
        self.assertEqual(len(found), 1, "control id 7352 must appear exactly once")
        return found[0]

    def test_id_7352_appears_exactly_once(self):
        """<summary>No other control shares the id.</summary>"""
        self.row()

    def test_row_is_a_radiobutton_directly_after_7349(self):
        """<summary>Same parent as 7349 and the very next control.</summary>"""
        parent, row = self.row()
        self.assertEqual(row.get("type"), "radiobutton")
        ids = [c.get("id") for c in parent.findall("control")]
        self.assertIn("7349", ids)
        self.assertEqual(ids[ids.index("7349") + 1:][:1], ["7352"])

    def test_row_label_is_32260(self):
        """<summary>The row is named by string 32260.</summary>"""
        self.assertIn(text_of(self.row()[1], "label"), ("32260", "$LOCALIZE[32260]"))

    def test_row_shows_and_toggles_the_setting(self):
        """<summary>selected reads the setting and the one onclick toggles it.</summary>"""
        row = self.row()[1]
        self.assertEqual(text_of(row, "selected"), SETTING)
        self.assertEqual([(e.text or "").strip() for e in row.findall("onclick")],
                         ["Skin.ToggleSetting(declutter_centre_year)"])

    def test_row_is_enabled_only_with_declutter_and_a_centre_caption(self):
        """<summary>Greyed out unless Declutter is on and the centre shows the caption or both.</summary>"""
        self.assertEqual(
            [" ".join((e.text or "").split()) for e in self.row()[1].findall("enable")],
            ["Skin.HasSetting(declutter) + [String.IsEqual(Skin.String(declutter_centre),caption) | "
             "String.IsEqual(Skin.String(declutter_centre),both)]"])

    def test_row_moves_left_to_7000_and_right_to_7022(self):
        """<summary>Navigation matches the neighbouring rows.</summary>"""
        row = self.row()[1]
        self.assertEqual(text_of(row, "onleft"), "7000")
        self.assertEqual(text_of(row, "onright"), "7022")


class Strings(unittest.TestCase):
    """<summary>The row's name and help text in the English strings.</summary>"""

    def test_32260_is_year_under_title_once(self):
        """<summary>One entry only, with the agreed name.</summary>"""
        self.assertEqual(po_entries("32260"), ["Year Under Title"])
        self.assertEqual(read(STRINGS).count('msgctxt "#32260"'), 1)

    def test_32261_is_help_about_the_year_ending_with_where(self):
        """<summary>One entry only, non empty, about the year, closing with its Where line.</summary>"""
        self.assertEqual(read(STRINGS).count('msgctxt "#32261"'), 1)
        entries = po_entries("32261")
        self.assertEqual(len(entries), 1)
        parts = entries[0].split("[CR]")
        self.assertGreater(len(parts), 1, "no [CR] line break")
        self.assertRegex(parts[-1], r"^Where: \S")
        self.assertIn("year", "[CR]".join(parts[:-1]).lower())


class ExpressionAndVariables(unittest.TestCase):
    """<summary>The new expression and caption variable in Includes.xml.</summary>"""

    def values(self, name):
        """
        <summary>The values of one variable.</summary>
        <param name="name">The variable name.</param>
        <returns>A list of (condition or None, text) pairs in order.</returns>
        """
        return [(v.get("condition"), (v.text or "").strip())
                for v in named("Includes.xml", "variable", name).findall("value")]

    def test_expression_needs_caption_setting_and_a_year(self):
        """<summary>declutter_centre_year is true only for a centre caption, the switch on and a known year.</summary>"""
        text = named("Includes.xml", "expression", "declutter_centre_year").text
        self.assertIn("$EXP[declutter_centre_caption]", text)
        self.assertIn(SETTING, text)
        self.assertIn("!String.IsEmpty(Window(home).Property(home_bg_year))", text)
        self.assertNotIn("|", text, "all three terms are required together")

    def test_centre_text_drops_the_year_when_switched_on(self):
        """<summary>A value conditioned on the setting uses the bare title, not the label.</summary>"""
        matches = [t for c, t in self.values("BgCaptionCentreText")
                   if c and SETTING in c and "!" + SETTING not in c
                   and "Window(home).Property(home_bg_title)" in t and "home_bg_label" not in t]
        self.assertTrue(matches, "no value shows the title alone")

    def test_centre_text_falls_back_to_the_label(self):
        """<summary>The last value is unconditional and shows the usual label.</summary>"""
        values = self.values("BgCaptionCentreText")
        self.assertTrue(values)
        condition, text = values[-1]
        self.assertFalse(condition)
        self.assertIn("Window(home).Property(home_bg_label)", text)

    def test_centre_text_is_unchanged_with_the_setting_off(self):
        """<summary>Leaving out the year values, the centre text reads as the corner caption text does.</summary>"""
        off = [(c, t) for c, t in self.values("BgCaptionCentreText")
               if not (c and SETTING in c and "!" + SETTING not in c)]
        self.assertEqual(off, self.values("BgCaptionText"))

    def test_watched_values_need_last_played(self):
        """<summary>Any centre value showing home_bg_watched waits for bg_lastplayed.</summary>"""
        for condition, text in self.values("BgCaptionCentreText"):
            if "Window(home).Property(home_bg_watched)" in text:
                self.assertIn("!String.IsEmpty(Skin.String(bg_lastplayed))", condition or "", text)

    def test_corner_caption_variable_is_unchanged(self):
        """<summary>BgCaptionText knows nothing of the title property or the new setting.</summary>"""
        el = named("Includes.xml", "variable", "BgCaptionText")
        text = ET.tostring(el, encoding="unicode")
        self.assertNotIn("home_bg_title", text)
        self.assertNotIn("declutter_centre_year", text)


class CentreStack(unittest.TestCase):
    """<summary>The DeclutterCentre include in Includes_Home.xml.</summary>"""

    def test_caption_labels_use_the_centre_variable(self):
        """<summary>Three caption labels, one per size, and no use of BgCaptionText.</summary>"""
        labels = caption_labels()
        self.assertEqual(len(labels), 3)
        for size in SIZES:
            count = sum(all(holds(c, size) for c in conds) for _, _, conds in labels)
            self.assertEqual(count, 1, "caption labels at size %r" % size)
        include = named("Includes_Home.xml", "include", "DeclutterCentre")
        self.assertNotIn("$VAR[BgCaptionText]", ET.tostring(include, encoding="unicode"))

    def test_year_labels_are_gated_on_the_expression(self):
        """<summary>There is a year label, and each one waits for declutter_centre_year.</summary>"""
        labels = year_labels()
        self.assertTrue(labels, "no year label")
        for _, control, _ in labels:
            own = [(v.text or "") for v in control.findall("visible")]
            self.assertTrue(any("$EXP[declutter_centre_year]" in v for v in own), own)
            self.assertFalse(any("!$EXP[declutter_centre_year]" in v for v in own), own)

    def test_year_labels_cover_every_size_exactly_once(self):
        """<summary>At each Centre Text Size exactly one year label can show.</summary>"""
        labels = year_labels()
        for size in SIZES:
            count = sum(all(holds(c, size) for c in conds) for _, _, conds in labels)
            self.assertEqual(count, 1, "year labels at size %r" % size)

    def test_year_comes_after_every_title_and_logo(self):
        """<summary>In child order the year sits below the caption text and the logo.</summary>"""
        years = [i for i, _, _ in year_labels()]
        texts = [i for i, _, _ in caption_labels()]
        logos = [i for i, (c, _) in enumerate(centre_controls())
                 if c.get("type") == "image" and "home_bg_logo" in text_of(c, "texture")]
        self.assertTrue(years, "no year label")
        self.assertTrue(texts, "no caption label")
        self.assertTrue(logos, "no logo image")
        self.assertGreater(min(years), max(texts + logos))

    def test_year_labels_are_centred_and_1600_wide(self):
        """<summary>The year line is laid out like the other lines.</summary>"""
        labels = year_labels()
        self.assertTrue(labels, "no year label")
        for _, control, _ in labels:
            self.assertEqual(text_of(control, "align"), "center")
            self.assertEqual(text_of(control, "width"), "1600")


class CornerCaption(unittest.TestCase):
    """<summary>The BgCaption include is left as it was.</summary>"""

    def test_corner_caption_is_untouched(self):
        """<summary>It keeps BgCaptionText and shows no year label of its own.</summary>"""
        include = named("Includes_Home.xml", "include", "BgCaption")
        text = ET.tostring(include, encoding="unicode")
        self.assertIn("$VAR[BgCaptionText]", text)
        self.assertNotIn("BgCaptionCentreText", text)
        self.assertNotIn("declutter_centre_year", text)
        for label in include.iter("label"):
            self.assertNotIn("home_bg_year", label.text or "")


class HelpAndPreview(unittest.TestCase):
    """<summary>The settings stage knows the new row.</summary>"""

    def test_help_value_for_the_row(self):
        """<summary>Focus on 7352 shows string 32261.</summary>"""
        found = [(v.text or "").strip() for v in root("Includes_SettingsHelp.xml").iter("value")
                 if v.get("condition") == "Control.HasFocus(7352)"]
        self.assertEqual(found, ["$LOCALIZE[32261]"])

    def test_help_shown_includes_the_row(self):
        """<summary>settings_help_shown is true with 7352 focused.</summary>"""
        text = named("Includes_SettingsHelp.xml", "expression", "settings_help_shown").text
        self.assertIn("Control.HasFocus(7352)", text)

    def test_no_preview_includes_the_row(self):
        """<summary>settings_preview_none is true with 7352 focused.</summary>"""
        text = named("Includes_SettingsPreview.xml", "expression", "settings_preview_none").text
        self.assertIn("Control.HasFocus(7352)", text)


class SettingsMap(unittest.TestCase):
    """<summary>The generated settings map lists the new row.</summary>"""

    def test_map_holds_the_row_once(self):
        """<summary>One object with id 7352, its setting key and its name.</summary>"""
        found = []

        def walk(node):
            """
            <summary>Searches the map at any depth.</summary>
            <param name="node">A JSON value.</param>
            """
            if isinstance(node, dict):
                if node.get("id") == "7352":
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(json.loads(read(os.path.join(SKIN, "settings_map.json"))))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("key"), "declutter_centre_year")
        self.assertEqual(found[0].get("label"), "Year Under Title")


if __name__ == "__main__":
    unittest.main()
