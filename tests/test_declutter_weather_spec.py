#!/usr/bin/env python3
"""
<summary>
Tests for Weather In Centre, the option that puts the weather in the middle of
the decluttered Home screen.
</summary>
<remarks>
No Kodi is needed; these read the skin's XML, its English strings and the
generated settings map. They prove the switch is off by default, that its
row, strings, help and preview entries are in place, that the centre stack
places the weather correctly and that the corner weather line fades while the
centre shows it. How the line looks on a television is the live check's job.
Exits non zero when a test fails.

Usage:
    python3 tests/test_declutter_weather_spec.py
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
WEATHER_LABEL = "$INFO[Weather.Temperature], $INFO[Weather.Conditions]"
YEAR_LABEL = "$INFO[Window(home).Property(home_bg_year)]"
CLOCK_LABEL = "$INFO[System.Time]"
DATE_LABEL = "$INFO[System.Date]"
SIZE_ATOM = "Skin.String(declutter_centre_size)"
SETTING = "Skin.HasSetting(declutter_centre_weather)"
WEATHER_EXP = "$EXP[declutter_centre_weather]"
CLOCK_EXP = "$EXP[declutter_centre_clock]"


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


def positions(label):
    """
    <summary>Where the labels with one exact text sit in the centre stack.</summary>
    <param name="label">The label text.</param>
    <returns>A list of positions in child order.</returns>
    """
    return [i for i, (c, _) in enumerate(centre_controls())
            if c.get("type") == "label" and text_of(c, "label") == label]


def weather_labels():
    """
    <summary>The weather labels of the centre stack.</summary>
    <returns>A list of (position, control, conditions).</returns>
    """
    return [(i, c, v) for i, (c, v) in enumerate(centre_controls())
            if c.get("type") == "label" and text_of(c, "label") == WEATHER_LABEL]


def clock_side(conditions):
    """
    <summary>Which set a weather label belongs to, judged by the clock term.</summary>
    <param name="conditions">The visible texts that govern the label.</param>
    <returns>"with" when the clock term is only plain, "without" when it is only
    negated, otherwise None.</returns>
    """
    joined = " + ".join(conditions)
    negated = joined.count("!" + CLOCK_EXP)
    plain = joined.count(CLOCK_EXP) - negated
    if plain and not negated:
        return "with"
    if negated and not plain:
        return "without"
    return None


def weather_set(side):
    """
    <summary>The weather labels of one set.</summary>
    <param name="side">"with" for set A, "without" for set B.</param>
    <returns>A list of (position, control, conditions).</returns>
    """
    return [item for item in weather_labels() if clock_side(item[2]) == side]


class OffByDefault(unittest.TestCase):
    """<summary>The weather line is off until the user switches it on.</summary>"""

    def test_nothing_sets_the_setting_but_its_own_row(self):
        """<summary>No skin XML sets declutter_centre_weather, and only its row toggles it.</summary>"""
        toggles = []
        for path in glob.glob(os.path.join(SKIN, "**", "*.xml"), recursive=True):
            text = read(path)
            self.assertNotRegex(text, r"Skin\.(SetBool|Set|SetString)\(declutter_centre_weather\s*[,)]",
                                os.path.basename(path))
            toggles += [os.path.basename(path)] * text.count("Skin.ToggleSetting(declutter_centre_weather)")
        self.assertEqual(toggles, ["SkinSettings.xml"])


class SettingsRow(unittest.TestCase):
    """<summary>The radiobutton 7353 in SkinSettings.xml.</summary>"""

    def row(self):
        """
        <summary>Control 7353 and the parent holding it.</summary>
        <returns>A (parent, control) pair.</returns>
        <exception cref="AssertionError">There is not exactly one such control.</exception>
        """
        found = [(p, c) for p in root("SkinSettings.xml").iter()
                 for c in p if c.tag == "control" and c.get("id") == "7353"]
        self.assertEqual(len(found), 1, "control id 7353 must appear exactly once")
        return found[0]

    def test_id_7353_appears_exactly_once(self):
        """<summary>No other control shares the id.</summary>"""
        self.row()

    def test_row_is_a_radiobutton_directly_after_7352(self):
        """<summary>Same parent as 7352 and the very next control.</summary>"""
        parent, row = self.row()
        self.assertEqual(row.get("type"), "radiobutton")
        ids = [c.get("id") for c in parent.findall("control")]
        self.assertIn("7352", ids)
        self.assertEqual(ids[ids.index("7352") + 1:][:1], ["7353"])

    def test_row_label_is_32262(self):
        """<summary>The row is named by string 32262.</summary>"""
        self.assertIn(text_of(self.row()[1], "label"), ("32262", "$LOCALIZE[32262]"))

    def test_row_shows_and_toggles_the_setting(self):
        """<summary>selected reads the setting and the one onclick toggles it.</summary>"""
        row = self.row()[1]
        self.assertEqual(text_of(row, "selected"), SETTING)
        self.assertEqual([(e.text or "").strip() for e in row.findall("onclick")],
                         ["Skin.ToggleSetting(declutter_centre_weather)"])

    def test_row_is_enabled_only_with_declutter_and_something_centred(self):
        """<summary>Greyed out unless Declutter is on and Centre While Decluttered is not off.</summary>"""
        self.assertEqual(
            [" ".join((e.text or "").split()) for e in self.row()[1].findall("enable")],
            ["Skin.HasSetting(declutter) + !String.IsEmpty(Skin.String(declutter_centre))"])

    def test_row_moves_left_to_7000_and_right_to_7022(self):
        """<summary>Navigation matches the neighbouring rows.</summary>"""
        row = self.row()[1]
        self.assertEqual(text_of(row, "onleft"), "7000")
        self.assertEqual(text_of(row, "onright"), "7022")


class Strings(unittest.TestCase):
    """<summary>The row's name and help text in the English strings.</summary>"""

    def test_32262_is_weather_in_centre_once(self):
        """<summary>One entry only, with the agreed name.</summary>"""
        self.assertEqual(read(STRINGS).count('msgctxt "#32262"'), 1)
        self.assertEqual(po_entries("32262"), ["Weather In Centre"])

    def test_32263_is_help_about_the_weather_ending_with_where(self):
        """<summary>One entry only, non empty, about the weather, closing with its Where line.</summary>"""
        self.assertEqual(read(STRINGS).count('msgctxt "#32263"'), 1)
        entries = po_entries("32263")
        self.assertEqual(len(entries), 1)
        parts = entries[0].split("[CR]")
        self.assertGreater(len(parts), 1, "no [CR] line break")
        self.assertRegex(parts[-1], r"^Where: \S")
        self.assertIn("weather", "[CR]".join(parts[:-1]).lower())


class Expression(unittest.TestCase):
    """<summary>The declutter_centre_weather expression in Includes.xml.</summary>"""

    def text(self):
        """
        <summary>The text of the expression.</summary>
        <returns>Its text, or "" when empty.</returns>
        """
        return named("Includes.xml", "expression", "declutter_centre_weather").text or ""

    def test_expression_needs_setting_fetched_weather_and_a_centre_item(self):
        """<summary>It names the switch, fetched weather and both centre expressions.</summary>"""
        text = self.text()
        for term in (SETTING, "Weather.IsFetched", CLOCK_EXP, "$EXP[declutter_centre_caption]"):
            self.assertIn(term, text)

    def test_expression_ignores_the_corner_widget_switch(self):
        """<summary>The row is its own switch, so show_weather_widget plays no part.</summary>"""
        self.assertNotIn("show_weather_widget", self.text())


class CentreStack(unittest.TestCase):
    """<summary>The weather labels of the DeclutterCentre include.</summary>"""

    def test_weather_labels_are_gated_on_the_expression(self):
        """<summary>There are weather labels, and each waits for declutter_centre_weather.</summary>"""
        labels = weather_labels()
        self.assertTrue(labels, "no weather label")
        for _, _, conditions in labels:
            self.assertTrue(any(WEATHER_EXP in v for v in conditions), conditions)
            self.assertFalse(any("!" + WEATHER_EXP in v for v in conditions), conditions)

    def test_every_weather_label_belongs_to_one_set(self):
        """<summary>Each label is for the clock centred or for the clock not centred.</summary>"""
        labels = weather_labels()
        self.assertTrue(labels, "no weather label")
        for _, _, conditions in labels:
            self.assertIsNotNone(clock_side(conditions), conditions)

    def test_clock_set_covers_every_size_exactly_once(self):
        """<summary>With the clock centred, one weather label can show at each size.</summary>"""
        labels = weather_set("with")
        for size in SIZES:
            count = sum(all(holds(c, size) for c in conds) for _, _, conds in labels)
            self.assertEqual(count, 1, "set A at size %r" % size)

    def test_no_clock_set_covers_every_size_exactly_once(self):
        """<summary>Without the clock, one weather label can show at each size.</summary>"""
        labels = weather_set("without")
        for size in SIZES:
            count = sum(all(holds(c, size) for c in conds) for _, _, conds in labels)
            self.assertEqual(count, 1, "set B at size %r" % size)

    def test_clock_set_sits_after_the_date_and_before_the_gap(self):
        """<summary>With the clock centred the weather sits under the date, above the gap.</summary>"""
        labels = [i for i, _, _ in weather_set("with")]
        dates = positions(DATE_LABEL)
        # The gap is the empty label following the date lines.
        gaps = positions("")
        self.assertTrue(labels, "no set A label")
        self.assertTrue(dates, "no date label")
        self.assertTrue(gaps, "no gap label")
        self.assertGreater(min(labels), max(dates))
        self.assertLess(max(labels), min(gaps))

    def test_no_clock_set_is_the_last_line(self):
        """<summary>Without the clock the weather comes after every year label.</summary>"""
        labels = [i for i, _, _ in weather_set("without")]
        years = positions(YEAR_LABEL)
        self.assertTrue(labels, "no set B label")
        self.assertTrue(years, "no year label")
        self.assertGreater(min(labels), max(years))

    def test_weather_labels_are_centred_and_1600_wide_on_the_label(self):
        """<summary>Width and alignment are written on each label itself.</summary>"""
        labels = weather_labels()
        self.assertTrue(labels, "no weather label")
        for _, control, _ in labels:
            self.assertEqual(text_of(control, "width"), "1600")
            self.assertEqual(text_of(control, "align"), "center")

    def test_weather_visible_keeps_the_older_clock_count_intact(self):
        """<summary>No weather visible joins the clock term straight to a size test.</summary>"""
        labels = weather_labels()
        self.assertTrue(labels, "no weather label")
        for _, control, _ in labels:
            for visible in control.findall("visible"):
                self.assertNotIn(CLOCK_EXP + " + String.Is", visible.text or "")

    def test_clock_labels_are_still_present(self):
        """<summary>The clock lines the weather sits under remain in the stack.</summary>"""
        self.assertTrue(positions(CLOCK_LABEL), "no clock label")


class CornerWeather(unittest.TestCase):
    """<summary>The corner of Home fades what the centre is showing.</summary>"""

    def keeps_around(self, include_name):
        """
        <summary>The DeclutterFade keep values of the groups holding one include.</summary>
        <param name="include_name">The include referenced inside the group.</param>
        <returns>A list with, per reference in Home.xml, the keep values of the
        nearest enclosing group that also references DeclutterFade.</returns>
        <remarks>The group need not be the direct parent of the reference.</remarks>
        """
        home = root("Home.xml")
        parents = {child: parent for parent in home.iter() for child in parent}
        results = []
        for ref in home.iter("include"):
            if include_name not in (ref.get("content"), (ref.text or "").strip()):
                continue
            node = ref
            keeps = []
            while node in parents and not keeps:
                node = parents[node]
                if node.tag != "control" or node.get("type") != "group":
                    continue
                for fade in node.findall("include"):
                    if fade.get("content") == "DeclutterFade":
                        keeps += [p.get("value") for p in fade.findall("param") if p.get("name") == "keep"]
            results.append(keeps)
        return results

    def test_corner_weather_fades_while_the_centre_shows_it(self):
        """<summary>The group holding HomeWeather keeps it only when the centre has no weather.</summary>"""
        found = self.keeps_around("HomeWeather")
        self.assertTrue(found, "Home.xml does not reference HomeWeather")
        for keeps in found:
            self.assertEqual(keeps, ["!" + WEATHER_EXP])

    def test_corner_clock_still_fades_while_the_centre_shows_it(self):
        """<summary>The existing clock equivalent is still there.</summary>"""
        found = self.keeps_around("HomeClock")
        self.assertTrue(found, "Home.xml does not reference HomeClock")
        for keeps in found:
            self.assertEqual(keeps, ["!" + CLOCK_EXP])


class HelpAndPreview(unittest.TestCase):
    """<summary>The settings stage knows the new row.</summary>"""

    def test_help_value_for_the_row(self):
        """<summary>Focus on 7353 shows string 32263.</summary>"""
        found = [(v.text or "").strip() for v in root("Includes_SettingsHelp.xml").iter("value")
                 if v.get("condition") == "Control.HasFocus(7353)"]
        self.assertEqual(found, ["$LOCALIZE[32263]"])

    def test_help_shown_includes_the_row(self):
        """<summary>settings_help_shown is true with 7353 focused.</summary>"""
        text = named("Includes_SettingsHelp.xml", "expression", "settings_help_shown").text
        self.assertIn("Control.HasFocus(7353)", text)

    def test_no_preview_includes_the_row(self):
        """<summary>settings_preview_none is true with 7353 focused.</summary>"""
        text = named("Includes_SettingsPreview.xml", "expression", "settings_preview_none").text
        self.assertIn("Control.HasFocus(7353)", text)


class SettingsMap(unittest.TestCase):
    """<summary>The generated settings map lists the new row.</summary>"""

    def test_map_holds_the_row_once(self):
        """<summary>One object with id 7353, its setting key and its name.</summary>"""
        found = []

        def walk(node):
            """
            <summary>Searches the map at any depth.</summary>
            <param name="node">A JSON value.</param>
            """
            if isinstance(node, dict):
                if node.get("id") == "7353":
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(json.loads(read(os.path.join(SKIN, "settings_map.json"))))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("key"), "declutter_centre_weather")
        self.assertEqual(found[0].get("label"), "Weather In Centre")


if __name__ == "__main__":
    unittest.main()
