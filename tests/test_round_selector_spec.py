#!/usr/bin/env python3
"""
<summary>
Tests for the Round Buttons selector, the choice of how the focused round
button in Home's corner bar is marked.
</summary>
<remarks>
No Kodi is needed; these read the skin's XML, its English strings, the
generated settings map and the new images. They cover the two settings rows,
the strings, the expressions and variables, the shadow rows around the corner
bar, the new includes, the glyph and glow images and the help, preview and map
entries. How the selector looks on a television is the live check's job.
Exits non zero when a test fails.

Usage:
    python3 tests/test_round_selector_spec.py
</remarks>
"""

import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, "..", "skin.functional")
XML = os.path.join(SKIN, "xml")
MEDIA = os.path.join(SKIN, "media")
STRINGS = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")

SEL = "Skin.String(look_sel_round)"
STYLE = "Skin.String(look_roundsel)"
CHOICES = ("plain", "burst", "hearts", "planes", "flash", "glow", "own")
NAMES = ("stats", "lists", "favourites", "addons", "settings", "profile", "power")
ROUND_IDS = tuple("$PARAM[id_%s]" % n for n in
                  ("stats", "lists", "fav", "addons", "settings", "profile", "power"))
GAPS = (("button", "$PARAM[id_sleep_btn]", "70"), ("label", "$PARAM[id_sleep]", "130"),
        ("button", "$PARAM[id_resume]", "520"), ("button", "$PARAM[id_queue]", "140"))
BAR_ID = "$PARAM[id_bar]"
FOCUS = "Control.HasFocus($PARAM[id])"
SHOWN = "Control.IsVisible($PARAM[id])"
ACCENT = "$VAR[AccentColor]"
OWN_FILE = "$INFO[Skin.String(look_selector_file)]"
STILL = "!Skin.HasSetting(reduce_motion)"


def is_sel(value):
    """
    <summary>The condition that Round Buttons holds one value.</summary>
    <param name="value">The value.</param>
    <returns>The condition text.</returns>
    """
    return "String.IsEqual(%s,%s)" % (SEL, value)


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
    <exception cref="AssertionError">There is not exactly one such element.</exception>
    """
    found = [el for el in root(file_name).iter(tag) if el.get("name") == name]
    if len(found) != 1:
        raise AssertionError("expected one %s %s, found %d" % (tag, name, len(found)))
    return found[0]


def body(include_name):
    """
    <summary>The element holding the controls of an include in Includes_Home.xml.</summary>
    <param name="include_name">The include name.</param>
    <returns>Its definition child, or the include itself when it has none.</returns>
    """
    include = named("Includes_Home.xml", "include", include_name)
    definition = include.find("definition")
    return include if definition is None else definition


def squash(text):
    """
    <summary>Text with runs of white space made into one space.</summary>
    <param name="text">The text, which may be None.</param>
    <returns>The tidied text.</returns>
    """
    return " ".join((text or "").split())


def text_of(el, tag):
    """
    <summary>The tidied text of one direct child.</summary>
    <param name="el">The parent element.</param>
    <param name="tag">The child tag.</param>
    <returns>The text, or "" when the child is absent or empty.</returns>
    """
    return squash(el.findtext(tag))


def texts(el, tag):
    """
    <summary>The tidied texts of every direct child with one tag.</summary>
    <param name="el">The parent element.</param>
    <param name="tag">The child tag.</param>
    <returns>A list in document order.</returns>
    """
    return [squash(c.text) for c in el.findall(tag)]


def onclicks(el):
    """
    <summary>The onclick actions of a control.</summary>
    <param name="el">The control.</param>
    <returns>A list of (condition, action) pairs in order.</returns>
    """
    return [(squash(c.get("condition")), squash(c.text)) for c in el.findall("onclick")]


def values(name):
    """
    <summary>The values of one variable in Includes.xml.</summary>
    <param name="name">The variable name.</param>
    <returns>A list of (condition, text) pairs in order, "" for no condition.</returns>
    """
    return [(squash(v.get("condition")), squash(v.text))
            for v in named("Includes.xml", "variable", name).findall("value")]


def setting_control(control_id):
    """
    <summary>One control of the settings window and the parent holding it.</summary>
    <param name="control_id">The control id.</param>
    <returns>A (parent, control) pair.</returns>
    <exception cref="AssertionError">There is not exactly one such control.</exception>
    """
    found = [(p, c) for p in root("SkinSettings.xml").iter()
             for c in p if c.tag == "control" and c.get("id") == control_id]
    if len(found) != 1:
        raise AssertionError("control id %s appears %d times" % (control_id, len(found)))
    return found[0]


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


def outcome(condition, round_value):
    """
    <summary>What a Kodi boolean condition gives when only Round Buttons is known.</summary>
    <param name="condition">The condition, using +, |, ! and square brackets.</param>
    <param name="round_value">The value of look_sel_round.</param>
    <returns>True or False when Round Buttons alone decides it, otherwise None.</returns>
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
        <returns>True, False or None when unknown.</returns>
        """
        value = both()
        while tokens and tokens[0] == "|":
            tokens.pop(0)
            other = both()
            if value is True or other is True:
                value = True
            elif value is None or other is None:
                value = None
        return value

    def both():
        """
        <summary>Terms joined by +.</summary>
        <returns>True, False or None when unknown.</returns>
        """
        value = one()
        while tokens and tokens[0] == "+":
            tokens.pop(0)
            other = one()
            if value is False or other is False:
                value = False
            elif value is None or other is None:
                value = None
        return value

    def one():
        """
        <summary>A single term, a negation or a bracketed group.</summary>
        <returns>True, False or None when unknown.</returns>
        """
        token = tokens.pop(0)
        if token == "!":
            value = one()
            return None if value is None else not value
        if token == "[":
            value = either()
            tokens.pop(0)
            return value
        match = re.fullmatch(r"String\.IsEqual\(%s,\s*(\w+)\)" % re.escape(SEL), token)
        if match:
            return round_value == match.group(1)
        if token == "String.IsEmpty(%s)" % SEL:
            return round_value == ""
        return None

    return either()


class SelectorRow(unittest.TestCase):
    """<summary>Settings row 7354, the Round Buttons selector.</summary>"""

    def test_7354_is_a_button_directly_after_7255(self):
        """<summary>Same parent as 7255 and the very next control.</summary>"""
        parent, row = setting_control("7354")
        self.assertEqual(row.get("type"), "button")
        ids = [c.get("id") for c in parent.findall("control")]
        self.assertIn("7255", ids)
        self.assertEqual(ids[ids.index("7255") + 1:][:1], ["7354"])

    def test_7354_label(self):
        """<summary>The row's name followed by the chosen value.</summary>"""
        self.assertEqual(text_of(setting_control("7354")[1], "label"),
                         "$LOCALIZE[32264] $VAR[LookRoundSelLabel]")

    def test_7354_cycles_look_sel_round_in_order(self):
        """<summary>Unset, plain, burst, hearts, planes, flash, glow, own and back to unset.</summary>"""
        expected = [("String.IsEmpty(%s)" % SEL, "Skin.SetString(look_sel_round,plain)")]
        expected += [(is_sel(a), "Skin.SetString(look_sel_round,%s)" % b)
                     for a, b in zip(CHOICES, CHOICES[1:])]
        expected.append((is_sel("own"), "Skin.Reset(look_sel_round)"))
        self.assertEqual(onclicks(setting_control("7354")[1]), expected)

    def test_7354_moves_left_to_7000_and_right_to_7029(self):
        """<summary>Navigation as specified.</summary>"""
        row = setting_control("7354")[1]
        self.assertEqual(texts(row, "onleft"), ["7000"])
        self.assertEqual(texts(row, "onright"), ["7029"])

    def test_7354_is_always_enabled_and_shown(self):
        """<summary>No enable and no visible element.</summary>"""
        row = setting_control("7354")[1]
        self.assertEqual(row.findall("enable"), [])
        self.assertEqual(row.findall("visible"), [])


class StyleRow(unittest.TestCase):
    """<summary>Settings row 7355, the picture style.</summary>"""

    def test_7355_is_a_button_directly_after_7258(self):
        """<summary>Same parent as 7258 and the very next control.</summary>"""
        parent, row = setting_control("7355")
        self.assertEqual(row.get("type"), "button")
        ids = [c.get("id") for c in parent.findall("control")]
        self.assertIn("7258", ids)
        self.assertEqual(ids[ids.index("7258") + 1:][:1], ["7355"])

    def test_row_ids_appear_once_and_the_dropped_labels_are_gone(self):
        """<summary>7354 and 7355 are each used by one control, 7088 and 7089 by none.</summary>"""
        ids = [c.get("id") for c in root("SkinSettings.xml").iter("control")]
        for control_id, expected in (("7354", 1), ("7355", 1), ("7088", 0), ("7089", 0)):
            self.assertEqual(ids.count(control_id), expected, control_id)

    def test_7355_label(self):
        """<summary>The row's name followed by the chosen style.</summary>"""
        self.assertEqual(text_of(setting_control("7355")[1], "label"),
                         "$LOCALIZE[32266] $VAR[LookRoundStyleLabel]")

    def test_7355_is_enabled_only_for_your_own_picture_and_never_hidden(self):
        """<summary>Greyed out unless Round Buttons is own, with no visible element.</summary>"""
        row = setting_control("7355")[1]
        self.assertEqual(texts(row, "enable"), [is_sel("own")])
        self.assertEqual(row.findall("visible"), [])

    def test_7355_cycles_look_roundsel(self):
        """<summary>Unset to only, only to big, big back to unset.</summary>"""
        self.assertEqual(onclicks(setting_control("7355")[1]), [
            ("String.IsEmpty(%s)" % STYLE, "Skin.SetString(look_roundsel,only)"),
            ("String.IsEqual(%s,only)" % STYLE, "Skin.SetString(look_roundsel,big)"),
            ("String.IsEqual(%s,big)" % STYLE, "Skin.Reset(look_roundsel)")])

    def test_7355_moves_left_to_7028_and_right_to_7059(self):
        """<summary>Navigation as specified.</summary>"""
        row = setting_control("7355")[1]
        self.assertEqual(texts(row, "onleft"), ["7028"])
        self.assertEqual(texts(row, "onright"), ["7059"])


class ExistingPictureRows(unittest.TestCase):
    """<summary>Choose Picture 7248 and its hint 7080 take account of Round Buttons.</summary>"""

    def test_choose_picture_7248_enable_ends_with_round_own(self):
        """<summary>The round choice is the last alternative and enables the row by itself.</summary>"""
        enable = texts(setting_control("7248")[1], "enable")
        self.assertEqual(len(enable), 1)
        self.assertTrue(enable[0].endswith(" | " + is_sel("own")), enable[0])
        self.assertIs(outcome(enable[0], "own"), True, enable[0])

    def test_hint_7080_is_hidden_when_round_buttons_use_your_picture(self):
        """<summary>The visible condition ends with the negation and can never hold with own.</summary>"""
        visible = texts(setting_control("7080")[1], "visible")
        self.assertEqual(len(visible), 1)
        self.assertTrue(visible[0].endswith(" + !" + is_sel("own")), visible[0])
        self.assertIs(outcome(visible[0], "own"), False, visible[0])


class Strings(unittest.TestCase):
    """<summary>The new English strings.</summary>"""

    def test_each_new_id_appears_exactly_once(self):
        """<summary>32264 to 32268 have one msgctxt and one msgid each.</summary>"""
        text = read(STRINGS)
        for ident in range(32264, 32269):
            self.assertEqual(text.count('msgctxt "#%d"' % ident), 1, ident)
            self.assertEqual(len(po_entries(str(ident))), 1, ident)

    def test_dropped_hint_string_is_gone(self):
        """<summary>32269 is nowhere in the English strings.</summary>"""
        self.assertNotIn("32269", read(STRINGS))

    def test_names(self):
        """<summary>32264, 32266 and 32267 read as agreed.</summary>"""
        for ident, expected in (("32264", "Round Buttons:"),
                                ("32266", "Round Buttons Picture Style:"),
                                ("32267", "Picture Only")):
            self.assertEqual(po_entries(ident), [expected], ident)

    def test_round_buttons_help_fits_above_the_footer(self):
        """<summary>32265 is at most 300 characters.</summary>"""
        entries = po_entries("32265")
        self.assertEqual(len(entries), 1)
        self.assertLessEqual(len(entries[0]), 300)

    def test_help_texts_end_with_a_where_line(self):
        """<summary>32265 and 32268 say something and close with [CR]Where:.</summary>"""
        for ident in ("32265", "32268"):
            entries = po_entries(ident)
            self.assertEqual(len(entries), 1, ident)
            parts = entries[0].split("[CR]")
            self.assertGreater(len(parts), 1, "%s has no [CR]" % ident)
            self.assertTrue("".join(parts[:-1]).strip(), ident)
            self.assertRegex(parts[-1], r"^Where: \S", ident)


class Expressions(unittest.TestCase):
    """<summary>The Round expressions in Includes.xml, exact text.</summary>"""

    def check(self, name, expected):
        """
        <summary>Compares one expression with the specified text.</summary>
        <param name="name">The expression name.</param>
        <param name="expected">The specified text.</param>
        """
        self.assertEqual((named("Includes.xml", "expression", name).text or "").strip(), expected)

    def test_round_own(self):
        """<summary>Own needs a chosen picture file.</summary>"""
        self.check("RoundOwn", is_sel("own") + " + !String.IsEmpty(Skin.String(look_selector_file))")

    def test_round_preset(self):
        """<summary>Burst, hearts or planes.</summary>"""
        self.check("RoundPreset", " | ".join(is_sel(v) for v in ("burst", "hearts", "planes")))

    def test_round_flash(self):
        """<summary>Flash, or unset under the comic look.</summary>"""
        self.check("RoundFlash", "%s | [String.IsEmpty(%s) + String.IsEqual(Skin.String(look),comic)]"
                   % (is_sel("flash"), SEL))

    def test_round_glow(self):
        """<summary>Glow.</summary>"""
        self.check("RoundGlow", is_sel("glow"))

    def test_round_big(self):
        """<summary>Own picture with the big style.</summary>"""
        self.check("RoundBig", "$EXP[RoundOwn] + String.IsEqual(%s,big)" % STYLE)

    def test_round_icon(self):
        """<summary>Own picture with any style but picture only.</summary>"""
        self.check("RoundIcon", "$EXP[RoundOwn] + !String.IsEqual(%s,only)" % STYLE)


class Variables(unittest.TestCase):
    """<summary>The new variables in Includes.xml.</summary>"""

    def test_round_shape_name(self):
        """<summary>Hearts, planes, otherwise burst.</summary>"""
        self.assertEqual(values("RoundShapeName"), [
            (is_sel("hearts"), "hearts"), (is_sel("planes"), "planes"), ("", "burst")])

    def test_home_round_focus_colour(self):
        """<summary>Clear for own, accent text colour for flash, white for the shapes,
        otherwise the accent.</summary>"""
        self.assertEqual(values("HomeRoundFocusColor"), [
            ("$EXP[RoundOwn]", "00FFFFFF"),
            ("$EXP[RoundFlash]", "$VAR[AccentTextColor]"),
            ("$EXP[RoundPreset]", "FFFFFFFF"),
            ("", ACCENT)])

    def test_look_round_sel_label(self):
        """<summary>One value per choice, then comic, then the fallback.</summary>"""
        found = values("LookRoundSelLabel")
        self.assertEqual(len(found), len(CHOICES) + 2, found)
        self.assertEqual(sorted(c for c, _ in found[:-2]), sorted(is_sel(v) for v in CHOICES))
        self.assertEqual(found[-2][0], "String.IsEqual(Skin.String(look),comic)")
        self.assertEqual(found[-1][0], "")
        for condition, text in found:
            self.assertTrue(text, condition)

    def test_look_round_style_label(self):
        """<summary>Picture only, big, and the usual style as the fallback.</summary>"""
        found = values("LookRoundStyleLabel")
        self.assertEqual(len(found), 3, found)
        self.assertEqual(dict(found[:2]), {
            "String.IsEqual(%s,only)" % STYLE: "$LOCALIZE[32267]",
            "String.IsEqual(%s,big)" % STYLE: "$LOCALIZE[32131]"})
        self.assertEqual(found[-1], ("", "$LOCALIZE[32128]"))


class CornerBar(unittest.TestCase):
    """<summary>The bar and its shadow rows in HomeCornerBar.</summary>"""

    def rows(self):
        """
        <summary>The direct grouplists of the definition.</summary>
        <returns>The back row, the bar and the front row.</returns>
        <exception cref="AssertionError">There are not exactly three in that order.</exception>
        """
        found = [c for c in body("HomeCornerBar").findall("control") if c.get("type") == "grouplist"]
        self.assertEqual([c.get("id") for c in found], [None, BAR_ID, None])
        return found

    def bar(self):
        """
        <summary>The bar itself, found by its id whatever else surrounds it.</summary>
        <returns>The grouplist.</returns>
        <exception cref="AssertionError">There is not exactly one such grouplist.</exception>
        """
        found = [c for c in body("HomeCornerBar").iter("control") if c.get("id") == BAR_ID]
        self.assertEqual(len(found), 1)
        return found[0]

    def round_buttons(self):
        """
        <summary>The seven round buttons of the bar.</summary>
        <returns>A list of (name, control) pairs in the specified order.</returns>
        <exception cref="AssertionError">A button is missing or repeated.</exception>
        """
        controls = self.bar().findall("control")
        found = []
        for name, control_id in zip(NAMES, ROUND_IDS):
            match = [c for c in controls if c.get("id") == control_id]
            self.assertEqual(len(match), 1, control_id)
            found.append((name, match[0]))
        return found

    def test_bar_children_are_in_the_specified_order(self):
        """<summary>Four wider items, then the seven round buttons at 70 by 70.</summary>"""
        controls = self.bar().findall("control")
        self.assertEqual([(c.get("type"), c.get("id"), text_of(c, "width")) for c in controls],
                         list(GAPS) + [("button", i, "70") for i in ROUND_IDS])
        for control in controls[len(GAPS):]:
            self.assertEqual(text_of(control, "height"), "70", control.get("id"))

    def test_round_buttons_focus_texture_uses_the_round_focus_colour(self):
        """<summary>Same icon, tinted by HomeRoundFocusColor.</summary>"""
        for name, button in self.round_buttons():
            found = button.findall("texturefocus")
            self.assertEqual(len(found), 1, name)
            self.assertEqual(found[0].get("colordiffuse"), "$VAR[HomeRoundFocusColor]", name)
            self.assertEqual(squash(found[0].text), "icons/home_%s.png" % name)

    def test_round_buttons_idle_texture_is_unchanged(self):
        """<summary>The unfocused icon keeps its idle colour.</summary>"""
        for name, button in self.round_buttons():
            found = button.findall("texturenofocus")
            self.assertEqual(len(found), 1, name)
            self.assertEqual(found[0].get("colordiffuse"), "$VAR[HomeRoundButtonIdleColor]", name)
            self.assertEqual(squash(found[0].text), "icons/home_%s.png" % name)

    def test_sleep_button_keeps_its_own_focus_colour(self):
        """<summary>The sleep button does not use HomeRoundFocusColor.</summary>"""
        found = [c for c in self.bar().findall("control") if c.get("id") == "$PARAM[id_sleep_btn]"]
        self.assertEqual(len(found), 1)
        self.assertNotIn("HomeRoundFocusColor", ET.tostring(found[0], encoding="unicode"))

    def test_definition_has_back_row_bar_and_front_row(self):
        """<summary>Three direct grouplists in that order.</summary>"""
        self.rows()

    def slides(self, row):
        """
        <summary>The animations of one grouplist.</summary>
        <param name="row">The grouplist.</param>
        <returns>A list of (attributes, text) pairs in order.</returns>
        """
        return [(dict(a.attrib), squash(a.text)) for a in row.findall("animation")]

    def bar_slide(self):
        """
        <summary>The bar's slide to the top of the screen.</summary>
        <returns>Its (attributes, text) pair.</returns>
        <exception cref="AssertionError">The bar does not have exactly one.</exception>
        """
        found = [a for a in self.slides(self.rows()[1]) if a[0].get("end") == "0,-790"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0].get("effect"), "slide")
        self.assertEqual(found[0][0].get("condition"), "$EXP[corner_bar_top]")
        return found[0]

    def test_shadow_rows_are_laid_out_like_the_bar(self):
        """<summary>Same top, gap, direction and alignment, 1580 wide against the bar's 1480.</summary>"""
        back, bar, front = self.rows()
        shared = (("left", "$PARAM[left]"), ("itemgap", "10"),
                  ("orientation", "horizontal"), ("align", "$PARAM[align]"))
        for tag, expected in shared + (("width", "1480"),):
            self.assertEqual(text_of(bar, tag), expected, "bar " + tag)
        for side, row in (("back", back), ("front", front)):
            for tag, expected in shared + (("width", "1580"), ("top", "920"), ("height", "170")):
                self.assertEqual(text_of(row, tag), expected, "%s %s" % (side, tag))

    def test_shadow_rows_slide_with_the_bar_and_shift_left(self):
        """<summary>The bar's own slide and a fixed shift of 50 to the left.</summary>"""
        rows = self.rows()
        slide = self.bar_slide()
        for side, row in (("back", rows[0]), ("front", rows[2])):
            found = self.slides(row)
            self.assertEqual(len(found), 2, side)
            self.assertEqual(found.count(slide), 1, side)
            shift = [a for a in found if a[0].get("end") == "-50,0"]
            self.assertEqual(len(shift), 1, side)
            self.assertEqual(shift[0][0].get("effect"), "slide", side)
            self.assertEqual(shift[0][0].get("time"), "0", side)
            self.assertEqual(shift[0][0].get("condition"), "true", side)

    def test_shadow_margin_arithmetic_keeps_the_rows_in_step(self):
        """
        <summary>The extra width and the shift both match one end margin.</summary>
        <remarks>A grouplist cuts its children off at its own edge, so each row
        carries 50 pixels of margin (40 plus the 10 item gap) at each end and
        starts 50 to the left of the bar, which keeps left, right and centre
        aligned bars in step.</remarks>
        """
        back, bar, front = self.rows()
        labels = body("HomeBarShadowEnd").findall("control")
        self.assertEqual(len(labels), 1)
        end_width = int(text_of(labels[0], "width"))
        for side, row in (("back", back), ("front", front)):
            margin = end_width + int(text_of(row, "itemgap"))
            self.assertEqual(int(text_of(row, "width")) - int(text_of(bar, "width")),
                             2 * margin, side)
            shifts = [a.get("end") for a in row.findall("animation")
                      if a.get("condition") == "true"]
            self.assertEqual(len(shifts), 1, side)
            self.assertEqual(int(shifts[0].split(",")[0]), -margin, side)

    def test_back_row_visibility(self):
        """<summary>Shown for flash, a shape, glow or your own picture.</summary>"""
        self.assertEqual(texts(self.rows()[0], "visible"), [
            "[$PARAM[visible]] + [$EXP[RoundFlash] | $EXP[RoundPreset] | $EXP[RoundGlow] | "
            "$EXP[RoundOwn]]"])

    def test_front_row_visibility(self):
        """<summary>Shown only while the icon is drawn over your picture.</summary>"""
        self.assertEqual(texts(self.rows()[2], "visible"),
                         ["[$PARAM[visible]] + [$EXP[RoundIcon]]"])

    def check_row(self, row, content):
        """
        <summary>Checks a shadow row's references against the real bar's children.</summary>
        <param name="row">The shadow grouplist.</param>
        <param name="content">The include used for round buttons.</param>
        """
        items = self.bar().findall("control")
        self.assertEqual(len(items), 11)
        self.assertEqual(row.findall("control"), [], "a shadow row holds only references")
        found = []
        for ref in row.findall("include"):
            params = {p.get("name"): p.get("value") for p in ref.findall("param")}
            found.append((ref.get("content"), params))
        self.assertEqual(len(found), 13)
        expected = [("HomeBarShadowEnd", {})]
        for item in items:
            if item.get("id") in ROUND_IDS:
                icon = re.fullmatch(r"icons/home_(\w+)\.png", text_of(item, "texturefocus"))
                self.assertIsNotNone(icon, item.get("id"))
                expected.append((content, {"id": item.get("id"), "icon": icon.group(1),
                                           "fade": "$PARAM[circles_fade]"}))
            else:
                expected.append(("HomeBarShadowGap", {"id": item.get("id"),
                                                      "width": text_of(item, "width")}))
        expected.append(("HomeBarShadowEnd", {}))
        self.assertEqual(found, expected)

    def test_back_row_mirrors_the_bar(self):
        """<summary>An end, four gaps and seven HomeRoundBack in the bar's order, an end.</summary>"""
        self.check_row(self.rows()[0], "HomeRoundBack")

    def test_front_row_mirrors_the_bar(self):
        """<summary>An end, four gaps and seven HomeRoundFront in the bar's order, an end.</summary>"""
        self.check_row(self.rows()[2], "HomeRoundFront")


class ShadowGap(unittest.TestCase):
    """<summary>The HomeBarShadowGap include.</summary>"""

    def test_gap_is_one_empty_label_that_follows_its_button(self):
        """<summary>As wide as asked, 170 high, shown when the bar item is.</summary>"""
        found = body("HomeBarShadowGap").findall("control")
        self.assertEqual(len(found), 1)
        label = found[0]
        self.assertEqual(label.get("type"), "label")
        self.assertEqual(text_of(label, "width"), "$PARAM[width]")
        self.assertEqual(text_of(label, "height"), "170")
        self.assertEqual(text_of(label, "label"), "")
        self.assertEqual(texts(label, "visible"), [SHOWN])


class ShadowEnd(unittest.TestCase):
    """
    <summary>The HomeBarShadowEnd include.</summary>
    <remarks>A grouplist cuts its children off at its own edge, so each row
    carries 50 pixels of margin (40 plus the 10 item gap) at each end and starts
    50 to the left of the bar, which keeps left, right and centre aligned bars
    in step.</remarks>
    """

    def test_end_takes_no_params(self):
        """<summary>The include declares none and uses none.</summary>"""
        include = named("Includes_Home.xml", "include", "HomeBarShadowEnd")
        self.assertEqual(list(include.iter("param")), [])
        self.assertNotIn("$PARAM[", ET.tostring(include, encoding="unicode"))

    def test_end_is_one_empty_label_that_always_shows(self):
        """<summary>40 by 170, no text and no visible element.</summary>"""
        found = body("HomeBarShadowEnd").findall("control")
        self.assertEqual(len(found), 1)
        label = found[0]
        self.assertEqual(label.get("type"), "label")
        self.assertEqual(text_of(label, "width"), "40")
        self.assertEqual(text_of(label, "height"), "170")
        self.assertEqual(text_of(label, "label"), "")
        self.assertEqual(label.findall("visible"), [])


class RoundGroup(unittest.TestCase):
    """
    <summary>Shared checks for the two round shadow includes.</summary>
    <remarks>Holds helpers only and no tests of its own.</remarks>
    """

    def group(self, include_name):
        """
        <summary>The single group of an include, checked for size and visibility.</summary>
        <param name="include_name">The include name.</param>
        <returns>The group control.</returns>
        <exception cref="AssertionError">The group does not meet the shared rules.</exception>
        """
        found = body(include_name).findall("control")
        self.assertEqual(len(found), 1)
        group = found[0]
        self.assertEqual(group.get("type"), "group")
        self.assertEqual(texts(group, "visible"), [SHOWN])
        self.assertEqual(text_of(group, "width"), "70")
        self.assertEqual(text_of(group, "height"), "170")
        fades = [r for r in group.findall("include") if r.get("content") == "HomeCircleFade"]
        self.assertEqual(len(fades), 1)
        self.assertEqual({p.get("name"): p.get("value") for p in fades[0].findall("param")},
                         {"when": "$PARAM[fade]"})
        return group

    def images(self, group):
        """
        <summary>Every image inside a group.</summary>
        <param name="group">The group control.</param>
        <returns>A list in document order.</returns>
        """
        return [c for c in group.iter("control") if c.get("type") == "image"]

    def box(self, image):
        """
        <summary>Where an image sits in the group.</summary>
        <param name="image">The image control.</param>
        <returns>(left, top, width, height), taking Kodi's defaults of the
        group's origin and size for anything left out.</returns>
        """
        return tuple(float(text_of(image, tag) or default) for tag, default in
                     (("left", "0"), ("top", "0"), ("width", "70"), ("height", "170")))


class RoundBack(RoundGroup):
    """<summary>The HomeRoundBack include, drawn behind the button.</summary>"""

    def one_image(self, texture, condition):
        """
        <summary>The one image with a texture and a condition on top of focus.</summary>
        <param name="texture">The texture path.</param>
        <param name="condition">The condition after the focus term.</param>
        <returns>The image control.</returns>
        <exception cref="AssertionError">There is not exactly one.</exception>
        """
        images = self.images(self.group("HomeRoundBack"))
        found = [i for i in images if text_of(i, "texture") == texture
                 and texts(i, "visible") == ["%s + %s" % (FOCUS, condition)]]
        self.assertEqual(len(found), 1, "%s on %s" % (texture, condition))
        return found[0]

    def test_group_is_70_by_170_and_follows_its_button(self):
        """<summary>One group with the shared fade.</summary>"""
        self.group("HomeRoundBack")

    def test_every_image_needs_focus(self):
        """<summary>No image can show unless its button has focus.</summary>"""
        images = self.images(self.group("HomeRoundBack"))
        self.assertTrue(images)
        for image in images:
            visible = texts(image, "visible")
            self.assertTrue(visible, text_of(image, "texture"))
            for condition in visible:
                self.assertTrue(condition.startswith(FOCUS + " + "), condition)

    def test_flash_image(self):
        """<summary>The flash picture in the accent colour.</summary>"""
        image = self.one_image("selector/flash.png", "$EXP[RoundFlash]")
        self.assertEqual(image.find("texture").get("colordiffuse"), ACCENT)

    def test_preset_shape_image(self):
        """<summary>The chosen shape for burst, hearts and planes.</summary>"""
        self.one_image("selector/shape_$VAR[RoundShapeName]_wide.png", "$EXP[RoundPreset]")

    def test_glow_image(self):
        """<summary>The round glow in the accent colour.</summary>"""
        image = self.one_image("selector/glow_round.png", "$EXP[RoundGlow]")
        self.assertEqual(image.find("texture").get("colordiffuse"), ACCENT)

    def test_own_picture_normal_and_big(self):
        """<summary>Your picture cut round, 70 square at top 50 or 106 square when big.</summary>"""
        normal = self.one_image(OWN_FILE, "$EXP[RoundOwn] + !$EXP[RoundBig]")
        big = self.one_image(OWN_FILE, "$EXP[RoundBig]")
        for image in (normal, big):
            self.assertEqual(image.find("texture").get("diffuse"), "selector/badge_round.png")
        self.assertEqual(self.box(normal), (0, 50, 70, 70))
        self.assertEqual(self.box(big)[2:], (106, 106))
        images = self.images(self.group("HomeRoundBack"))
        self.assertEqual(len([i for i in images if text_of(i, "texture") == OWN_FILE]), 2)

    def test_own_picture_is_scaled_so_the_round_mask_fits(self):
        """<summary>Both pictures use aspectratio scale with scalediffuse off, so a
        picture that is not square is still cut round.</summary>"""
        images = [i for i in self.images(self.group("HomeRoundBack"))
                  if text_of(i, "texture") == OWN_FILE]
        self.assertEqual(len(images), 2)
        for image in images:
            found = image.findall("aspectratio")
            self.assertEqual(len(found), 1)
            self.assertEqual(squash(found[0].text), "scale")
            self.assertEqual(found[0].get("scalediffuse"), "false")

    def test_own_picture_rings_match_the_pictures(self):
        """<summary>Each picture has an accent ring of the same place, size and condition.</summary>"""
        ring = "selector/badge_round_ring.png"
        for condition in ("$EXP[RoundOwn] + !$EXP[RoundBig]", "$EXP[RoundBig]"):
            edge = self.one_image(ring, condition)
            self.assertEqual(edge.find("texture").get("colordiffuse"), ACCENT)
            self.assertEqual(self.box(edge), self.box(self.one_image(OWN_FILE, condition)))
        images = self.images(self.group("HomeRoundBack"))
        self.assertEqual(len([i for i in images if text_of(i, "texture") == ring]), 2)

    def test_every_image_is_centred_on_the_button(self):
        """<summary>The middle of each image is at 35, 85.</summary>"""
        images = self.images(self.group("HomeRoundBack"))
        self.assertTrue(images)
        for image in images:
            left, top, width, height = self.box(image)
            self.assertEqual((left + width / 2, top + height / 2), (35, 85),
                             text_of(image, "texture"))

    def test_zoom_and_pulse_respect_reduce_motion(self):
        """<summary>Every zoom or pulsing animation is off with Reduce Motion.</summary>"""
        for animation in self.group("HomeRoundBack").iter("animation"):
            parts = [animation] + animation.findall("effect")
            moving = any(p.get("effect") == "zoom" or p.get("pulse") == "true"
                         or (p.tag == "effect" and p.get("type") == "zoom") for p in parts)
            if moving:
                self.assertEqual(animation.get("condition"), STILL,
                                 ET.tostring(animation, encoding="unicode"))


class RoundFront(RoundGroup):
    """<summary>The HomeRoundFront include, the icon drawn over your picture.</summary>"""

    def test_group_is_70_by_170_and_follows_its_button(self):
        """<summary>One group with the shared fade.</summary>"""
        self.group("HomeRoundFront")

    def test_two_glyph_images_shown_on_focus(self):
        """<summary>Exactly two images of the icon's glyph, 70 square, on focus only.</summary>"""
        images = self.images(self.group("HomeRoundFront"))
        self.assertEqual(len(images), 2)
        for image in images:
            self.assertEqual(text_of(image, "texture"), "icons/home_$PARAM[icon]_glyph.png")
            self.assertEqual(texts(image, "visible"), [FOCUS])
            self.assertEqual(self.box(image)[2:], (70, 70))

    def test_white_glyph_on_top_of_its_offset_shadow(self):
        """<summary>White last at 0, 50 and the first 2 pixels right and down.</summary>"""
        images = self.images(self.group("HomeRoundFront"))
        self.assertEqual(len(images), 2)
        shadow, white = images
        self.assertEqual(self.box(white)[:2], (0, 50))
        self.assertEqual(white.find("texture").get("colordiffuse"), "FFFFFFFF")
        self.assertEqual(self.box(shadow)[:2], (2, 52))


class Media(unittest.TestCase):
    """<summary>The glyph icons and the round glow.</summary>"""

    def test_glyphs_are_cut_from_their_icons(self):
        """<summary>128 square RGBA, clear where the icon is faint and solid where it is solid.</summary>"""
        for name in NAMES:
            with self.subTest(icon=name):
                path = os.path.join(MEDIA, "icons", "home_%s_glyph.png" % name)
                self.assertTrue(os.path.isfile(path), "home_%s_glyph.png is missing" % name)
                with Image.open(path) as glyph, \
                        Image.open(os.path.join(MEDIA, "icons", "home_%s.png" % name)) as icon:
                    self.assertEqual(glyph.mode, "RGBA")
                    self.assertEqual(glyph.size, (128, 128))
                    self.assertEqual(glyph.size, icon.size)
                    pairs = list(zip(icon.convert("RGBA").getchannel("A").tobytes(),
                                     glyph.getchannel("A").tobytes()))
                self.assertEqual(sum(1 for a, g in pairs if a <= 90 and g != 0), 0,
                                 "pixels showing where the icon is faint")
                self.assertEqual(sum(1 for a, g in pairs if a == 255 and g != 255), 0,
                                 "pixels not solid where the icon is solid")
                self.assertTrue(any(g == 255 for _, g in pairs), "no opaque pixel")

    def test_glow_round_is_a_ring_of_light(self):
        """<summary>Square RGBA, clear at centre and corners, bright on the centre line.</summary>"""
        path = os.path.join(MEDIA, "selector", "glow_round.png")
        self.assertTrue(os.path.isfile(path), "glow_round.png is missing")
        with Image.open(path) as image:
            self.assertEqual(image.mode, "RGBA")
            width, height = image.size
            self.assertEqual(width, height)
            alpha = image.getchannel("A")
            for point in ((width // 2, height // 2), (0, 0), (width - 1, 0),
                          (0, height - 1), (width - 1, height - 1)):
                self.assertEqual(alpha.getpixel(point), 0, point)
            self.assertGreater(max(alpha.getpixel((x, height // 2)) for x in range(width)), 200)


class HelpAndPreview(unittest.TestCase):
    """<summary>The settings stage knows the two new rows.</summary>"""

    def test_help_values_for_the_rows(self):
        """<summary>7354 shows 32265 and 7355 shows 32268.</summary>"""
        for control_id, ident in (("7354", "32265"), ("7355", "32268")):
            found = [squash(v.text) for v in root("Includes_SettingsHelp.xml").iter("value")
                     if v.get("condition") == "Control.HasFocus(%s)" % control_id]
            self.assertTrue(found, control_id)
            self.assertEqual(set(found), {"$LOCALIZE[%s]" % ident}, control_id)

    def test_help_shown_includes_both_rows(self):
        """<summary>settings_help_shown names both.</summary>"""
        text = named("Includes_SettingsHelp.xml", "expression", "settings_help_shown").text
        for control_id in ("7354", "7355"):
            self.assertIn("Control.HasFocus(%s)" % control_id, text)

    def test_no_preview_includes_both_rows(self):
        """<summary>settings_preview_none names both.</summary>"""
        text = named("Includes_SettingsPreview.xml", "expression", "settings_preview_none").text
        for control_id in ("7354", "7355"):
            self.assertIn("Control.HasFocus(%s)" % control_id, text)


class SettingsMap(unittest.TestCase):
    """<summary>The generated settings map lists the two new rows.</summary>"""

    def entries(self, control_id):
        """
        <summary>Every object in the map with one id, at any depth.</summary>
        <param name="control_id">The id.</param>
        <returns>A list of objects.</returns>
        """
        found = []

        def walk(node):
            """
            <summary>Searches one JSON value.</summary>
            <param name="node">A JSON value.</param>
            """
            if isinstance(node, dict):
                if node.get("id") == control_id:
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(json.loads(read(os.path.join(SKIN, "settings_map.json"))))
        return found

    def test_map_holds_7354_once(self):
        """<summary>Its setting key and its name.</summary>"""
        found = self.entries("7354")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("key"), "look_sel_round")
        self.assertEqual(found[0].get("label"), "Round Buttons")

    def test_map_holds_7355_once(self):
        """<summary>Its setting key.</summary>"""
        found = self.entries("7355")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("key"), "look_roundsel")


if __name__ == "__main__":
    unittest.main()
