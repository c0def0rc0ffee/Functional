#!/usr/bin/env python3
"""
<summary>
Tests for roadmap item 52, the hidden About page's new way in and its
dedication, written from the spec alone: the five taps gone, the focus code
on the four Theme buttons run through a small interpreter, nothing showing,
the dedication string and page, and the new About page left untouched.
</summary>
<remarks>
No Kodi is needed. The skin's XML is parsed with ElementTree, strings.po and
the docs are read as text, settings_map.json is parsed as JSON, and the
earlier version of SkinSettings.xml is read from git on the main branch with
a read only command. Paths are built from this file's own location. Written
from the spec alone. Exits non zero when a test fails.

The behavioural half is an interpreter. A focus on a control runs that
control's onfocus actions from top to bottom, each condition read at the
moment its action runs, against a dictionary of Window(home) properties, and
every ActivateWindow call is recorded. Key presses follow each button's own
onleft, onright, onup and ondown. A target that has no onfocus actions, or is
not in the file, simply takes focus. Anything outside the grammar the spec
states makes the test fail with a clear message instead of being skipped.

Usage:
    python3 tests/test_hidden_about_spec.py
</remarks>
"""

import json
import os
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
MAP = os.path.join(SKIN, "settings_map.json")
DOCS = os.path.join(ROOT, "docs")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")

# <summary>The exact visible condition of the About page group.</summary>
PAGE_VISIBLE = "String.IsEqual(Skin.String(settings_category),about)"
# <summary>The four Theme buttons, a two by two block.</summary>
BLOCK = ("7300", "7336", "7320", "7333")
# <summary>Controls that clear both properties when focused.</summary>
LEAVERS = ("7301", "7310", "7322", "7003")
# <summary>The two state properties.</summary>
CODE = "about_code"
PREV = "about_prev"
# <summary>The key presses of the code, starting with focus on 7333.</summary>
KEYS = ["left", "right", "left", "right", "up", "down", "up", "down",
        "left", "right", "left", "right"]
# <summary>The focus sequence those keys give.</summary>
FOCI = ["7320", "7333", "7320", "7333", "7336", "7333",
        "7336", "7333", "7320", "7333", "7320", "7333"]
# <summary>The dedication, exactly as the spec gives it.</summary>
DEDICATION = ("Made for my wife. She finds most television menus hard going, so "
              "Functional is built around what she needs: large clear text, one "
              "obvious thing in focus and nothing to remember. Many of its "
              "features began as her ideas, and her artwork is on the way.")

ATOM_EQUAL = re.compile(r"String\.IsEqual\(Window\(home\)\.Property\((\w+)\),([^(),]*)\)")
ATOM_EMPTY = re.compile(r"String\.IsEmpty\(Window\(home\)\.Property\((\w+)\)\)")
ACT_SET = re.compile(r"SetProperty\((\w+),([^,()]*),home\)")
ACT_CLEAR = re.compile(r"ClearProperty\((\w+),home\)")
ACT_OPEN = re.compile(r"ActivateWindow\(1152\)")


class GrammarError(AssertionError):
    """
    <summary>Raised when an onfocus line uses anything outside the stated grammar.</summary>
    <remarks>
    It is an AssertionError so a test that meets it fails with the message
    rather than erroring or skipping.
    </remarks>
    """


def read(path):
    """
    <summary>Reads a text file.</summary>
    <param name="path">The absolute path.</param>
    <returns>The text.</returns>
    """
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def parse(name):
    """
    <summary>Parses one file of the skin's xml folder.</summary>
    <param name="name">The file name.</param>
    <returns>The XML root.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def xml_names():
    """
    <summary>The names of every XML file in the skin's xml folder.</summary>
    <returns>A sorted list of file names.</returns>
    """
    return sorted(n for n in os.listdir(XML) if n.endswith(".xml"))


def control(root, cid):
    """
    <summary>A control of an XML tree by id.</summary>
    <param name="root">An XML root.</param>
    <param name="cid">The id as text.</param>
    <returns>The first such element, or None.</returns>
    """
    for c in root.iter("control"):
        if c.get("id") == cid:
            return c
    return None


def settings_root():
    """
    <summary>The root of SkinSettings.xml as it is now.</summary>
    <returns>The XML root.</returns>
    """
    return parse("SkinSettings.xml")


def nav_table(root):
    """
    <summary>The own onleft, onright, onup and ondown of every control with an id.</summary>
    <param name="root">The SkinSettings.xml root.</param>
    <returns>A dict of id to a dict of key to target id, first definition winning.</returns>
    """
    table = {}
    for c in root.iter("control"):
        cid = c.get("id")
        if cid is None or cid in table:
            continue
        keys = {}
        for key in ("left", "right", "up", "down"):
            node = c.find("on" + key)
            if node is not None and (node.text or "").strip():
                keys[key] = node.text.strip()
        table[cid] = keys
    return table


def page_group(root):
    """
    <summary>The About page group, found by its exact visible condition.</summary>
    <param name="root">A SkinSettings.xml root.</param>
    <returns>The element, or None.</returns>
    """
    for c in root.iter("control"):
        if (c.findtext("visible") or "").strip() == PAGE_VISIBLE:
            return c
    return None


def serialise(el):
    """
    <summary>A whitespace insensitive structural form of an element.</summary>
    <param name="el">An element.</param>
    <returns>A nested tuple of tag, sorted attributes, stripped text and children.</returns>
    """
    return (el.tag, tuple(sorted(el.attrib.items())), (el.text or "").strip(),
            tuple(serialise(k) for k in el))


def po_strings():
    """
    <summary>strings.po as a dict.</summary>
    <returns>Numeric id as text to msgid.</returns>
    """
    text = read(PO)
    return {m.group(1): m.group(2) for m in
            re.finditer(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"', text)}


# ---- the interpreter ----

class _Cond:
    """
    <summary>A recursive descent reader and evaluator for the stated condition grammar.</summary>
    <remarks>
    Precedence follows Kodi: not binds tightest, then plus (and), then bar
    (or). Square brackets group.
    </remarks>
    """

    def __init__(self, text, props):
        """
        <summary>Tokenises a condition.</summary>
        <param name="text">The condition text.</param>
        <param name="props">The Window(home) properties, names lower cased.</param>
        <exception cref="GrammarError">Anything outside the grammar.</exception>
        """
        self.text = text
        self.props = props
        self.tokens = []
        i = 0
        while i < len(text):
            ch = text[i]
            if ch.isspace():
                i += 1
            elif ch in "!+|[]":
                self.tokens.append(ch)
                i += 1
            else:
                m = ATOM_EQUAL.match(text, i)
                if m:
                    self.tokens.append(("eq", m.group(1).lower(), m.group(2)))
                else:
                    m = ATOM_EMPTY.match(text, i)
                    if m:
                        self.tokens.append(("empty", m.group(1).lower()))
                    else:
                        raise GrammarError("condition outside the stated grammar: %r" % text)
                i = m.end()
        self.pos = 0

    def evaluate(self):
        """
        <summary>Evaluates the whole condition.</summary>
        <returns>True or False.</returns>
        <exception cref="GrammarError">A malformed condition.</exception>
        """
        value = self._or()
        if self.pos != len(self.tokens):
            raise GrammarError("condition outside the stated grammar: %r" % self.text)
        return value

    def _peek(self):
        """<summary>The next token, or None.</summary><returns>A token.</returns>"""
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _or(self):
        """<summary>One or more and terms joined by bar.</summary><returns>A bool.</returns>"""
        value = self._and()
        while self._peek() == "|":
            self.pos += 1
            right = self._and()
            value = value or right
        return value

    def _and(self):
        """<summary>One or more not terms joined by plus.</summary><returns>A bool.</returns>"""
        value = self._not()
        while self._peek() == "+":
            self.pos += 1
            right = self._not()
            value = value and right
        return value

    def _not(self):
        """<summary>A negation, a bracket group or an atom.</summary><returns>A bool.</returns>"""
        tok = self._peek()
        if tok == "!":
            self.pos += 1
            return not self._not()
        if tok == "[":
            self.pos += 1
            value = self._or()
            if self._peek() != "]":
                raise GrammarError("unbalanced brackets in condition: %r" % self.text)
            self.pos += 1
            return value
        if isinstance(tok, tuple):
            self.pos += 1
            current = self.props.get(tok[1], "")
            if tok[0] == "eq":
                return current.lower() == tok[2].lower()
            return current == ""
        raise GrammarError("condition outside the stated grammar: %r" % self.text)


# <summary>True while the simulator works out every condition of a focus before running its first action.</summary>
UP_FRONT = False


class Sim:
    """
    <summary>A focus and property simulator for the Theme button block.</summary>
    <remarks>
    Focus on a control runs its onfocus elements in document order. With
    strict set, every onfocus element must be in the stated grammar. With it
    clear (used for the neighbours that merely clear the properties), an
    onfocus element that does not mention about_ or ActivateWindow(1152) is
    some other business of that control and is left alone. Kodi may read
    each condition as its action runs, or work them all out before the
    first runs; UP_FRONT picks the second, and the code must behave the
    same under both (review of 13/12/2026).
    </remarks>
    """

    def __init__(self, props=None):
        """
        <summary>Builds a simulator on the current SkinSettings.xml.</summary>
        <param name="props">Starting Window(home) properties.</param>
        """
        self.root = settings_root()
        self.nav = nav_table(self.root)
        self.props = {k.lower(): v for k, v in (props or {}).items()}
        self.focus_id = None
        self.opens = []
        self.ordinal = 0
        self.fired = []
        self.executed = []
        self.violations = []

    def code(self):
        """<summary>The about_code property.</summary><returns>Its text, empty when unset.</returns>"""
        return self.props.get(CODE, "")

    def prev(self):
        """<summary>The about_prev property.</summary><returns>Its text, empty when unset.</returns>"""
        return self.props.get(PREV, "")

    def _run(self, action, cid, decided=False):
        """
        <summary>Runs one onfocus element if its condition holds.</summary>
        <param name="action">The onfocus element.</param>
        <param name="cid">The control id, for messages.</param>
        <param name="decided">True when the condition was already worked out and held.</param>
        <exception cref="GrammarError">The line is outside the grammar.</exception>
        """
        text = (action.text or "").strip()
        cond = action.get("condition")
        if not decided and cond is not None and not _Cond(cond, self.props).evaluate():
            return
        m = ACT_SET.fullmatch(text)
        if m:
            self.props[m.group(1).lower()] = m.group(2)
            self.executed.append(text)
            return
        m = ACT_CLEAR.fullmatch(text)
        if m:
            self.props.pop(m.group(1).lower(), None)
            self.executed.append(text)
            return
        if ACT_OPEN.fullmatch(text):
            self.fired.append(self.ordinal)
            self.opens.append(self.ordinal)
            self.executed.append(text)
            return
        raise GrammarError("onfocus action on control %s outside the stated grammar: %r" % (cid, text))

    def focus(self, cid, strict=None):
        """
        <summary>Gives a control focus and runs its onfocus actions.</summary>
        <param name="cid">The control id as text.</param>
        <param name="strict">Whether every onfocus line must be in grammar; defaults to true for the four buttons.</param>
        <exception cref="GrammarError">A line is outside the grammar.</exception>
        """
        if strict is None:
            strict = cid in BLOCK
        self.focus_id = cid
        self.executed = []
        before = self.code()
        opened = len(self.opens)
        c = control(self.root, cid)
        if c is not None:
            todo = []
            for action in c.findall("onfocus"):
                text = (action.text or "")
                if not strict and CODE not in text and PREV not in text and "ActivateWindow(1152)" not in text:
                    continue
                todo.append(action)
            if UP_FRONT:
                held = [a for a in todo if a.get("condition") is None or _Cond(a.get("condition"), self.props).evaluate()]
                for action in held:
                    self._run(action, cid, decided=True)
            else:
                for action in todo:
                    self._run(action, cid)
        after = self.code()
        if after != "" and after not in [str(n) for n in range(1, 12)]:
            self.violations.append("about_code held %r after focus on %s" % (after, cid))
        b = int(before) if before.isdigit() else 0
        a = int(after) if after.isdigit() else 0
        if len(self.opens) == opened and a - b > 1:
            self.violations.append("count moved from %r to %r in one focus on %s" % (before, after, cid))

    def press(self, key):
        """
        <summary>Presses a key on the focused control and follows its own navigation.</summary>
        <param name="key">left, right, up or down.</param>
        <remarks>No target, or a target that is the same control, leaves focus alone and fires nothing.</remarks>
        """
        target = self.nav.get(self.focus_id, {}).get(key)
        if target is None or target == self.focus_id:
            return
        self.ordinal += 1
        self.focus(target)

    def play(self, keys):
        """
        <summary>Presses a list of keys in turn.</summary>
        <param name="keys">The key names.</param>
        """
        for key in keys:
            self.press(key)


def started(cid):
    """
    <summary>A simulator with empty properties and focus just placed on a control.</summary>
    <param name="cid">The control id.</param>
    <returns>The simulator.</returns>
    """
    sim = Sim()
    sim.focus(cid)
    return sim


class FiveTapsGone(unittest.TestCase):
    """<summary>Section 1: the five taps are gone.</summary>"""

    def test_1_no_control_7900(self):
        """<summary>SkinSettings.xml has no control with id 7900.</summary>"""
        self.assertIsNone(control(settings_root(), "7900"))

    def test_1_about_taps_in_no_xml_file(self):
        """<summary>The text about_taps appears in no file under skin.functional/xml/.</summary>"""
        hits = [n for n in xml_names() if "about_taps" in read(os.path.join(XML, n))]
        self.assertEqual(hits, [])

    def test_1_no_navigation_points_at_7900(self):
        """<summary>No control has an onup, ondown, onleft or onright of 7900.</summary>"""
        bad = []
        for c in settings_root().iter("control"):
            for key in ("onup", "ondown", "onleft", "onright"):
                for node in c.findall(key):
                    if (node.text or "").strip() == "7900":
                        bad.append((c.get("id"), key))
        self.assertEqual(bad, [])

    def test_1_settings_map_has_no_row_7900(self):
        """<summary>settings_map.json has no row with id 7900 anywhere in it.</summary>"""
        with open(MAP, encoding="utf-8") as handle:
            data = json.load(handle)
        found = []

        def walk(node):
            """
            <summary>Collects every dict whose id is 7900.</summary>
            <param name="node">Any JSON value.</param>
            """
            if isinstance(node, dict):
                if str(node.get("id")) == "7900":
                    found.append(node)
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(data)
        self.assertEqual(found, [])


class StaticShape(unittest.TestCase):
    """<summary>Section 2: what can be checked without running the code.</summary>"""

    def test_2_navigation_of_the_four_is_unchanged(self):
        """<summary>7333 onleft 7320 onup 7336; 7320 onright 7333; 7336 ondown 7333; the rest as the file now has it.</summary>"""
        nav = nav_table(settings_root())
        self.assertEqual(nav["7333"].get("left"), "7320")
        self.assertEqual(nav["7333"].get("up"), "7336")
        self.assertEqual(nav["7320"].get("right"), "7333")
        self.assertEqual(nav["7336"].get("down"), "7333")
        self.assertEqual(nav["7300"], {"left": "7000", "right": "7336", "up": "7317", "down": "7320"})
        self.assertEqual(nav["7336"], {"left": "7300", "right": "7310", "up": "7322", "down": "7333"})
        self.assertEqual(nav["7320"], {"left": "7000", "right": "7333", "up": "7300", "down": "7301"})
        self.assertEqual(nav["7333"], {"left": "7320", "right": "7310", "up": "7336", "down": "7301"})

    def test_2_no_onclick_of_the_four_mentions_1152(self):
        """<summary>No onclick on any of the four mentions 1152.</summary>"""
        root = settings_root()
        for cid in BLOCK:
            for node in control(root, cid).findall("onclick"):
                self.assertNotIn("1152", node.text or "", cid)

    def test_2_only_7333_onfocus_opens_the_page(self):
        """<summary>Every ActivateWindow(1152) in SkinSettings.xml is an onfocus line of 7333, so it is done with onfocus only.</summary>"""
        root = settings_root()
        hits = []
        for c in root.iter("control"):
            for node in c.findall("*"):
                if "1152" in (node.text or ""):
                    hits.append((c.get("id"), node.tag))
        self.assertEqual(hits, [("7333", "onfocus")])

    def test_2_each_of_the_four_has_onfocus_in_the_grammar(self):
        """<summary>Each of the four has onfocus lines, all inside the stated grammar.</summary>"""
        sim = Sim()
        root = sim.root
        for cid in BLOCK:
            lines = control(root, cid).findall("onfocus")
            self.assertGreater(len(lines), 0, "no onfocus on %s" % cid)
            fresh = Sim()
            fresh.focus(cid)

    def test_2_state_is_two_window_properties_only(self):
        """<summary>No Skin.SetString, Skin.SetBool or Skin.ToggleSetting is used for the state, and the four use only the two names.</summary>"""
        root = settings_root()
        for cid in BLOCK:
            for node in control(root, cid).iter():
                text = node.text or ""
                self.assertNotRegex(text, r"Skin\.(SetString|SetBool|ToggleSetting)\(\s*about_", cid)
        names = set()
        for cid in BLOCK:
            for node in control(root, cid).findall("onfocus"):
                for m in re.finditer(r"(?:SetProperty|ClearProperty)\((\w+)", node.text or ""):
                    names.add(m.group(1))
        self.assertEqual(names, {CODE, PREV})
        for n in xml_names():
            self.assertNotRegex(read(os.path.join(XML, n)),
                                r"Skin\.(SetString|SetBool|ToggleSetting|Reset)\(\s*about_(code|prev)")

    def test_2_each_of_the_four_sets_prev_to_its_own_id_last(self):
        """<summary>Each of the four runs SetProperty(about_prev,own id,home) as its last onfocus action, whatever path it takes.</summary>"""
        for cid in BLOCK:
            for code, prev in (("", ""), ("", "7333"), ("3", "7320"), ("11", "7333"), ("6", "7336")):
                sim = Sim({CODE: code, PREV: prev})
                sim.focus(cid)
                self.assertTrue(sim.executed, "no action ran on %s" % cid)
                self.assertEqual(sim.executed[-1], "SetProperty(%s,%s,home)" % (PREV, cid),
                                 "%s with code %r prev %r" % (cid, code, prev))
                self.assertEqual(sim.prev(), cid)

    def test_2_onload_clears_both_properties(self):
        """<summary>SkinSettings.xml clears both properties in onload.</summary>"""
        loads = [(e.text or "").strip() for e in settings_root().findall("onload")]
        self.assertIn("ClearProperty(%s,home)" % CODE, loads)
        self.assertIn("ClearProperty(%s,home)" % PREV, loads)

    def test_2_leavers_clear_both_properties(self):
        """<summary>Controls 7301, 7310, 7322 and 7003 each clear about_code and about_prev on focus, even mid code.</summary>"""
        for cid in LEAVERS:
            sim = started("7333")
            sim.play(KEYS[:6])
            self.assertEqual(sim.code(), "6", "setup before %s" % cid)
            sim.focus(cid, strict=False)
            self.assertEqual(sim.code(), "", cid)
            self.assertEqual(sim.prev(), "", cid)
            self.assertEqual(sim.opens, [], cid)


class Code(unittest.TestCase):
    """<summary>Section 2: the code, run through the interpreter.</summary>"""

    def assertNoViolations(self, sim):
        """
        <summary>Fails if the count ever moved by more than one or held a bad value.</summary>
        <param name="sim">The simulator.</param>
        """
        self.assertEqual(sim.violations, [])

    def test_2_the_right_code_opens_the_page_on_the_twelfth_focus(self):
        """<summary>From 7333, the twelve keys give the stated focus sequence and open the page exactly on the twelfth.</summary>"""
        sim = started("7333")
        seen = []
        for i, key in enumerate(KEYS):
            sim.press(key)
            seen.append(sim.focus_id)
            if i < 11:
                self.assertEqual(sim.opens, [], "opened early at focus %d" % (i + 1))
                self.assertEqual(sim.code(), str(i + 1), "count after focus %d" % (i + 1))
        self.assertEqual(seen, FOCI)
        self.assertEqual(sim.opens, [12])
        self.assertNoViolations(sim)

    def test_2_the_count_is_empty_then_one_to_eleven(self):
        """<summary>about_code is empty at the start and rises one at a time through 1 to 11.</summary>"""
        sim = started("7333")
        self.assertEqual(sim.code(), "")
        self.assertEqual(sim.prev(), "7333")
        history = []
        for key in KEYS[:11]:
            sim.press(key)
            history.append(sim.code())
        self.assertEqual(history, [str(n) for n in range(1, 12)])

    def test_2_opening_clears_the_count(self):
        """<summary>When the page opens, about_code is cleared, so the code must be entered in full again.</summary>"""
        sim = started("7333")
        sim.play(KEYS)
        self.assertEqual(sim.opens, [12])
        self.assertEqual(sim.code(), "")
        sim.press("left")
        self.assertIn(sim.code(), ("", "1"), "a further move must not carry on from 11 or 12")
        self.assertEqual(sim.opens, [12])

    def test_2_the_code_entered_twice_in_a_row_opens_twice(self):
        """<summary>The code twice with nothing between opens the page twice, each time only on its own twelfth focus.</summary>"""
        sim = started("7333")
        sim.play(KEYS)
        sim.play(KEYS)
        self.assertEqual(sim.opens, [12, 24])
        self.assertNoViolations(sim)

    def test_2_the_first_move_needs_empty_count_and_prev_7333(self):
        """<summary>The first move counts only when about_code is empty and about_prev is 7333.</summary>"""
        cases = [({}, ""), ({PREV: "7336"}, ""), ({PREV: "7320"}, ""), ({PREV: "7300"}, ""),
                 ({PREV: "7333"}, "1"), ({CODE: "", PREV: "7333"}, "1")]
        for props, expected in cases:
            sim = Sim(props)
            sim.focus("7320")
            self.assertEqual(sim.code(), expected, str(props))

    def test_2_any_wrong_focus_clears_and_only_a_7320_after_7333_restarts(self):
        """
        <summary>From every count, each of the four buttons either advances by one when it is next, restarts at 1 for 7320 after 7333, or clears.</summary>
        <remarks>Also checks that only the final focus opens the page and nothing else does.</remarks>
        """
        for k in range(1, 12):
            prev = FOCI[k - 1]
            for wid in BLOCK:
                sim = Sim({CODE: str(k), PREV: prev})
                sim.focus(wid)
                label = "count %d prev %s focus %s" % (k, prev, wid)
                if wid == FOCI[k]:
                    if k == 11:
                        self.assertEqual(sim.opens, [0], label)
                        self.assertEqual(sim.code(), "", label)
                    else:
                        self.assertEqual(sim.code(), str(k + 1), label)
                        self.assertEqual(sim.opens, [], label)
                else:
                    # Under the up front reading the restart cannot see the clear, so it only clears.
                    expected = "1" if (wid == "7320" and prev == "7333" and not UP_FRONT) else ""
                    self.assertEqual(sim.code(), expected, label)
                    self.assertEqual(sim.opens, [], label)
                self.assertEqual(sim.prev(), wid, label)
                self.assertNoViolations(sim)

    def test_2_wrong_start_on_7320_does_not_open(self):
        """<summary>The right keys from a start on 7320 do not open the page.</summary>"""
        sim = started("7320")
        sim.play(KEYS)
        self.assertEqual(sim.opens, [])
        self.assertNoViolations(sim)

    def test_2_wrong_start_on_7300_does_not_open(self):
        """<summary>The right keys from a start on 7300 do not open the page.</summary>"""
        sim = started("7300")
        sim.play(KEYS)
        self.assertEqual(sim.opens, [])
        self.assertNoViolations(sim)

    def test_2_wrong_start_on_7336_does_not_open(self):
        """<summary>The right keys from a start on 7336 do not open the page.</summary>"""
        sim = started("7336")
        sim.play(KEYS)
        self.assertEqual(sim.opens, [])
        self.assertNoViolations(sim)

    def test_2_eleven_of_the_twelve_moves_do_not_open(self):
        """<summary>The first eleven moves, however often tried, do not open the page.</summary>"""
        sim = started("7333")
        sim.play(KEYS[:11])
        self.assertEqual(sim.opens, [])
        self.assertEqual(sim.code(), "11")

    def test_2_the_last_eleven_moves_do_not_open(self):
        """<summary>The last eleven moves from 7333 do not open the page.</summary>"""
        sim = started("7333")
        sim.play(KEYS[1:])
        self.assertEqual(sim.opens, [])

    def test_2_any_one_move_left_out_does_not_open(self):
        """<summary>The twelve moves with any one of them left out do not open the page.</summary>"""
        for i in range(len(KEYS)):
            keys = KEYS[:i] + KEYS[i + 1:]
            sim = started("7333")
            sim.play(keys)
            self.assertEqual(sim.opens, [], "left out move %d" % (i + 1))
            self.assertNoViolations(sim)

    def test_2_any_one_move_swapped_does_not_open(self):
        """<summary>The twelve moves with any one of them swapped for another direction do not open the page.</summary>"""
        for i in range(len(KEYS)):
            for other in ("left", "right", "up", "down"):
                if other == KEYS[i]:
                    continue
                keys = KEYS[:i] + [other] + KEYS[i + 1:]
                sim = started("7333")
                sim.play(keys)
                self.assertEqual(sim.opens, [], "move %d swapped for %s" % (i + 1, other))
                self.assertNoViolations(sim)

    def test_2_left_right_twelve_times_does_not_open(self):
        """<summary>Left Right repeated twelve times, and twelve alternating presses, do not open the page.</summary>"""
        for keys in (["left", "right"] * 12, ["left", "right"] * 6):
            sim = started("7333")
            sim.play(keys)
            self.assertEqual(sim.opens, [])
            self.assertNoViolations(sim)

    def test_2_up_down_twelve_times_does_not_open(self):
        """<summary>Up Down repeated twelve times, and twelve alternating presses, do not open the page.</summary>"""
        for keys in (["up", "down"] * 12, ["up", "down"] * 6):
            sim = started("7333")
            sim.play(keys)
            self.assertEqual(sim.opens, [])
            self.assertNoViolations(sim)

    def test_2_the_count_never_moves_by_more_than_one(self):
        """<summary>Over the right code, a double run and the wrong runs, one focus never moves the count on by more than one.</summary>"""
        runs = [KEYS, KEYS + KEYS, ["left", "right"] * 12, ["up", "down"] * 12, KEYS[:5] + KEYS]
        for keys in runs:
            sim = started("7333")
            sim.play(keys)
            self.assertNoViolations(sim)

    def test_2_a_wrong_move_midway_means_starting_again(self):
        """<summary>A wrong focus part way clears the count, and the full code from 7333 afterwards still opens the page once.</summary>"""
        sim = started("7333")
        sim.play(KEYS[:5])
        sim.press("left")
        self.assertEqual(sim.focus_id, "7300")
        self.assertEqual(sim.code(), "")
        sim.focus("7333")
        sim.play(KEYS)
        self.assertEqual(sim.opens, [sim.ordinal])
        self.assertEqual(len(sim.opens), 1)

    def test_2_leaving_the_block_means_starting_again(self):
        """<summary>After a neighbour clears the attempt, the code does not carry on, but a fresh full code from 7333 opens.</summary>"""
        for cid in LEAVERS:
            sim = started("7333")
            sim.play(KEYS[:6])
            sim.focus(cid, strict=False)
            sim.focus("7333")
            sim.play(KEYS[6:])
            self.assertEqual(sim.opens, [], cid)
            sim.focus(cid, strict=False)
            sim.focus("7333")
            sim.play(KEYS)
            self.assertEqual(len(sim.opens), 1, cid)


class OneHiddenPage(unittest.TestCase):
    """
    <summary>The older Colophon page (window 1154) is retired: nothing in the skin opens it.</summary>
    <remarks>Added 13/12/2026 when the photo moved to window 1152. Not part of the first spec.</remarks>
    """

    def test_nothing_opens_window_1154(self):
        """<summary>No skin XML file and no skin Python file runs ActivateWindow(1154).</summary>"""
        skin = os.path.dirname(XML)
        hits = []
        for folder, _dirs, files in os.walk(skin):
            for name in files:
                if name.endswith((".xml", ".py")):
                    path = os.path.join(folder, name)
                    if re.search(r"ActivateWindow\(\s*1154\b", read(path)):
                        hits.append(os.path.relpath(path, skin))
        self.assertEqual(hits, [])

    def test_home_tiles_count_no_bounces(self):
        """<summary>The credits_ properties that counted focus bounces on the Home tiles are gone from the skin's XML.</summary>"""
        for name in sorted(os.listdir(XML)):
            if name.endswith(".xml"):
                self.assertNotIn("credits_", read(os.path.join(XML, name)), name)

    def test_the_photo_is_on_the_hidden_page(self):
        """<summary>Window 1152 shows the colophon_photo picture, and only while the property is set.</summary>"""
        root = ET.parse(os.path.join(XML, "Custom_1152_About.xml")).getroot()
        groups = [g for g in root.iter("control")
                  if "$INFO[Window(home).Property(colophon_photo)]" in [(x.text or "").strip() for x in g.iter("texture")]
                  and (g.findtext("visible") or "").strip() == "!String.IsEmpty(Window(home).Property(colophon_photo))"]
        self.assertTrue(groups)


class CodeUpFront(Code):
    """
    <summary>Every Code test again, with all of a focus's conditions worked out before its first action runs.</summary>
    <remarks>Kodi's reading is not certain, so the code has to work under both.</remarks>
    """

    def setUp(self):
        """<summary>Switches the simulator to the up front reading.</summary>"""
        global UP_FRONT
        UP_FRONT = True

    def tearDown(self):
        """<summary>Switches the simulator back.</summary>"""
        global UP_FRONT
        UP_FRONT = False


class NothingShows(unittest.TestCase):
    """<summary>Section 3: nothing shows.</summary>"""

    def test_3_the_names_appear_only_in_onfocus_and_onload(self):
        """<summary>about_code and about_prev appear in no element other than an onfocus or onload, and onfocus does use them.</summary>"""
        bad = []
        in_onfocus = False
        for n in xml_names():
            for el in ET.parse(os.path.join(XML, n)).getroot().iter():
                if not isinstance(el.tag, str):
                    continue
                blob = (el.text or "") + " " + " ".join(v for k, v in el.attrib.items() if k != "condition" or el.tag not in ("onfocus", "onload"))
                if el.tag in ("onfocus", "onload"):
                    if CODE in (el.text or "") or PREV in (el.text or ""):
                        in_onfocus = True
                    continue
                if CODE in blob or PREV in blob:
                    bad.append((n, el.tag))
        self.assertEqual(bad, [])
        self.assertTrue(in_onfocus, "the names appear nowhere yet")

    def test_3_conditions_on_other_elements_do_not_use_the_names(self):
        """<summary>No visible, label or colour reads the names through any attribute, such as a condition on an animation.</summary>"""
        bad = []
        for n in xml_names():
            text = read(os.path.join(XML, n))
            for m in re.finditer(r"Property\((about_code|about_prev)\)", text):
                line = text.count("\n", 0, m.start()) + 1
                row = text.splitlines()[line - 1]
                if not re.search(r"<(onfocus|onload)\b", row):
                    bad.append((n, line))
        self.assertEqual(bad, [])

    def test_3_no_string_or_doc_describes_the_code(self):
        """<summary>No string in strings.po, no file under docs/ and not the changelog names the properties or the Theme button ids.</summary>"""
        files = [PO, CHANGELOG]
        for base, _dirs, names in os.walk(DOCS):
            files.extend(os.path.join(base, n) for n in names)
        for path in files:
            text = read(path)
            for token in (CODE, PREV, "7333", "7336", "7320"):
                self.assertNotIn(token, text, "%s names %s" % (os.path.basename(path), token))
            self.assertNotRegex(text, r"(?i)left,? right,? left,? right", os.path.basename(path))


class Dedication(unittest.TestCase):
    """<summary>Section 4: the page says who it is for.</summary>"""

    def test_4_string_32257_has_the_exact_msgid(self):
        """<summary>strings.po has msgctxt #32257 with the dedication exactly.</summary>"""
        self.assertEqual(po_strings().get("32257"), DEDICATION)

    def test_4_page_shows_32257_in_a_label_or_textbox(self):
        """<summary>Custom_1152_About.xml shows $LOCALIZE[32257] in a label or textbox.</summary>"""
        root = parse("Custom_1152_About.xml")
        hits = [c for c in root.iter("control")
                if c.get("type") in ("label", "textbox")
                and "$LOCALIZE[32257]" in (c.findtext("label") or "")]
        self.assertGreaterEqual(len(hits), 1)

    def test_4_page_keeps_31025_and_31026(self):
        """<summary>The page still shows $LOCALIZE[31025] and $LOCALIZE[31026].</summary>"""
        text = read(os.path.join(XML, "Custom_1152_About.xml"))
        self.assertIn("$LOCALIZE[31025]", text)
        self.assertIn("$LOCALIZE[31026]", text)

    def test_4_close_button_9000_still_runs_back(self):
        """<summary>The Close button 9000 still runs Back.</summary>"""
        button = control(parse("Custom_1152_About.xml"), "9000")
        self.assertIsNotNone(button)
        self.assertIn("Back", [(e.text or "").strip() for e in button.findall("onclick")])


class NewPageUntouched(unittest.TestCase):
    """<summary>Section 5: the new About page is untouched.</summary>"""

    @classmethod
    def setUpClass(cls):
        """
        <summary>Reads SkinSettings.xml from the main branch with a read only git command.</summary>
        <exception cref="AssertionError">Git could not give the earlier file.</exception>
        """
        out = subprocess.run(["git", "show", "main:skin.functional/xml/SkinSettings.xml"],
                             cwd=ROOT, capture_output=True)
        if out.returncode != 0:
            raise AssertionError("git show main failed: %s" % out.stderr.decode("utf-8", "replace"))
        cls.before = ET.fromstring(out.stdout)

    def test_5_button_7011_is_as_before(self):
        """<summary>Button 7011 serialises the same as on main.</summary>"""
        old = control(self.before, "7011")
        new = control(settings_root(), "7011")
        self.assertIsNotNone(old)
        self.assertIsNotNone(new)
        self.assertEqual(serialise(new), serialise(old))

    def test_5_about_page_group_is_as_before(self):
        """<summary>The About page group serialises the same as on main.</summary>"""
        old = page_group(self.before)
        new = page_group(settings_root())
        self.assertIsNotNone(old)
        self.assertIsNotNone(new)
        self.assertEqual(serialise(new), serialise(old))


if __name__ == "__main__":
    unittest.main()
