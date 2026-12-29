#!/usr/bin/env python3
"""
<summary>
Tests for roadmap item 53, Hide Empty Rows on Home, written from the spec
alone: the switch and its settings wiring (section 1), the exact "gone"
expressions (2), the three probes (3), what changes on Home (4), the
behavioural proof that off means no change and that the on cases behave
(5), and the docs (6).
</summary>
<remarks>
No Kodi is needed. The skin's XML is parsed with ElementTree, strings.po and
the docs are read as text, and settings_map.json is parsed as JSON. Paths are
built from this file's own location.

Section 5 is behavioural. A small compiler turns the stated condition grammar
(String.IsEmpty, String.IsEqual, Integer.IsEqual, Integer.IsGreater,
Skin.HasSetting, Container(id).NumItems, Container(id).IsUpdating,
Window(home).Property, the expression call, not, plus, bar and square
brackets) into a function of a state. Expression calls are expanded from the
expressions declared in Includes.xml. The real conditions are read from the
XML and evaluated over every combination the spec names. A token outside the
grammar raises <see cref="GrammarError"/>, which fails the test with a clear
message and is never skipped.

Usage:
    python3 tests/test_hide_empty_rows_spec.py
</remarks>
"""

import itertools
import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
MAP = os.path.join(SKIN, "settings_map.json")
SETTINGS_DOC = os.path.join(ROOT, "docs", "SETTINGS.md")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")

# <summary>The switch.</summary>
SWITCH = "home_hide_empty_rows"
# <summary>Probe ids for rows 1 to 3.</summary>
PROBES = {1: "9272", 2: "9274", 3: "9276"}
# <summary>Each row's own library list id.</summary>
ROW_LISTS = {1: "9252", 2: "9254", 3: "9256"}

# <summary>The three gone expressions, exactly as the spec gives them.</summary>
GONE_TEXT = {
    n: ("Skin.HasSetting(home_hide_empty_rows) + !String.IsEmpty(Skin.String(widget%d)) + "
        "[[!String.IsEqual(Skin.String(widget%d),list) + Integer.IsEqual(Container(%s).NumItems,0) + "
        "!Container(%s).IsUpdating] | [String.IsEqual(Skin.String(widget%d),list) + "
        "!Integer.IsGreater(Window(home).Property(Widget.%d.Count),0)]]"
        % (n, n, PROBES[n], PROBES[n], n, n))
    for n in (1, 2, 3)
}
# <summary>The old text of widgets_on, which becomes widgets_set.</summary>
WIDGETS_SET_TEXT = ("!String.IsEmpty(Skin.String(widget1)) | !String.IsEmpty(Skin.String(widget2)) | "
                    "!String.IsEmpty(Skin.String(widget3))")
# <summary>The new text of widgets_on.</summary>
WIDGETS_ON_TEXT = ("[!String.IsEmpty(Skin.String(widget1)) + !$EXP[widget1_gone]] | "
                   "[!String.IsEmpty(Skin.String(widget2)) + !$EXP[widget2_gone]] | "
                   "[!String.IsEmpty(Skin.String(widget3)) + !$EXP[widget3_gone]]")
# <summary>The msgid of string 32259.</summary>
HELP_TEXT = ("Home rows with nothing to show are left out, and the rows below move up, until there is "
             "something to show again. Off, an empty row stays and says Nothing here yet.[CR]Where: Home.")


class GrammarError(AssertionError):
    """
    <summary>Raised when a condition uses anything outside the stated grammar.</summary>
    <remarks>An AssertionError, so the test that meets it fails with the message.</remarks>
    """


# ---- file helpers ----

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


def parent_map(root):
    """
    <summary>Maps every element to its parent.</summary>
    <param name="root">An XML root.</param>
    <returns>A dict of child to parent.</returns>
    """
    return {child: parent for parent in root.iter() for child in parent}


def find_control(root, cid):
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


def text_of(el, tag):
    """
    <summary>The stripped text of a child element.</summary>
    <param name="el">The parent.</param>
    <param name="tag">The child tag.</param>
    <returns>The text, or None when there is no such child.</returns>
    """
    node = el.find(tag)
    return None if node is None else (node.text or "").strip()


def po_strings():
    """
    <summary>strings.po as a dict, joining continuation lines of a msgid.</summary>
    <returns>Numeric id as text to msgid.</returns>
    """
    out = {}
    current = None
    in_id = False
    for line in read(PO).splitlines():
        m = re.match(r'msgctxt "#(\d+)"', line)
        if m:
            current = m.group(1)
            in_id = False
            continue
        if line.startswith("msgid "):
            if current is not None:
                out[current] = line[len("msgid "):].strip()[1:-1]
                in_id = True
            continue
        if line.startswith("msgstr"):
            in_id = False
            continue
        if in_id and line.strip().startswith('"') and current is not None:
            out[current] += line.strip()[1:-1]
    return out


def expressions():
    """
    <summary>Every expression declared in Includes.xml.</summary>
    <returns>A dict of name to text.</returns>
    """
    return {e.get("name"): (e.text or "").strip() for e in parse("Includes.xml").iter("expression")}


def widget_rows_include():
    """
    <summary>The HomeWidgetRows include definition in Includes_Home.xml.</summary>
    <returns>The definition element.</returns>
    """
    for inc in parse("Includes_Home.xml").iter("include"):
        if inc.get("name") == "HomeWidgetRows" and inc.find("definition") is not None:
            return inc.find("definition")
    raise AssertionError("include HomeWidgetRows not found in Includes_Home.xml")


def grouplist():
    """
    <summary>The grouplist 9250 inside HomeWidgetRows.</summary>
    <returns>The element.</returns>
    """
    for c in widget_rows_include().iter("control"):
        if c.get("id") == "9250":
            return c
    raise AssertionError("grouplist 9250 not found in HomeWidgetRows")


def row_groups():
    """
    <summary>The three row groups, the direct group children of grouplist 9250 in order.</summary>
    <returns>A dict of row number to element.</returns>
    """
    groups = [c for c in grouplist().findall("control") if c.get("type") == "group"]
    if len(groups) < 3:
        raise AssertionError("grouplist 9250 has %d direct group children, expected three" % len(groups))
    return {1: groups[0], 2: groups[1], 3: groups[2]}


def probe_controls():
    """
    <summary>The probe controls, found by id inside HomeWidgetRows but outside grouplist 9250.</summary>
    <returns>A dict of row number to element, or to None when absent.</returns>
    """
    definition = widget_rows_include()
    parents = parent_map(definition)
    out = {}
    for n, pid in PROBES.items():
        out[n] = None
        for c in definition.iter("control"):
            if c.get("id") != pid:
                continue
            node = c
            inside = False
            while node in parents:
                node = parents[node]
                if node.tag == "control" and node.get("id") == "9250":
                    inside = True
            if not inside:
                out[n] = c
    return out


# ---- the condition compiler ----

ATOM_NAMES = ("Skin.HasSetting", "String.IsEmpty", "String.IsEqual", "Integer.IsEqual",
              "Integer.IsGreater", "Container")


def expand(text, exps, depth=0):
    """
    <summary>Expands every expression call in a condition, wrapping each in square brackets.</summary>
    <param name="text">The condition.</param>
    <param name="exps">The expression table.</param>
    <param name="depth">Recursion guard.</param>
    <returns>The expanded condition.</returns>
    <exception cref="GrammarError">An unknown expression, or a loop.</exception>
    """
    if depth > 20:
        raise GrammarError("expression expansion too deep in %r" % text)

    def sub(m):
        """
        <summary>Replaces one expression call.</summary>
        <param name="m">The regex match.</param>
        <returns>The bracketed expansion.</returns>
        """
        name = m.group(1)
        if name not in exps:
            raise GrammarError("unknown expression %r used in %r" % (name, text))
        return "[" + expand(exps[name], exps, depth + 1) + "]"

    return re.sub(r"\$EXP\[(\w+)\]", sub, text)


def split_args(inner):
    """
    <summary>Splits an argument list at top level commas.</summary>
    <param name="inner">The text between the outer parentheses.</param>
    <returns>The list of argument strings.</returns>
    """
    args, depth, cur = [], 0, ""
    for ch in inner:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            args.append(cur)
            cur = ""
        else:
            cur += ch
    args.append(cur)
    return args


def skin_string_name(arg, whole):
    """
    <summary>Reads Skin.String(name).</summary>
    <param name="arg">The argument text.</param>
    <param name="whole">The whole condition, for messages.</param>
    <returns>The setting name.</returns>
    <exception cref="GrammarError">Anything else.</exception>
    """
    m = re.fullmatch(r"Skin\.String\((\w+)\)", arg.strip())
    if not m:
        raise GrammarError("unknown token %r in condition %r" % (arg, whole))
    return m.group(1)


def compile_atom(atom, whole):
    """
    <summary>Compiles one atom into a function of the state.</summary>
    <param name="atom">The atom text, such as String.IsEmpty(Skin.String(widget1)).</param>
    <param name="whole">The whole condition, for messages.</param>
    <returns>A function taking a state and giving a bool.</returns>
    <exception cref="GrammarError">The atom is outside the grammar.</exception>
    """
    m = re.fullmatch(r"([\w.]+)\((.*)\)", atom)
    if m and m.group(1) == "Skin.HasSetting":
        name = m.group(2).strip()
        return lambda s: bool(s["settings"].get(name, False))
    if m and m.group(1) == "String.IsEmpty":
        name = skin_string_name(m.group(2), whole)
        return lambda s: s["strings"].get(name, "") == ""
    if m and m.group(1) == "String.IsEqual":
        args = split_args(m.group(2))
        if len(args) != 2:
            raise GrammarError("unknown token %r in condition %r" % (atom, whole))
        name = skin_string_name(args[0], whole)
        want = args[1].strip()
        return lambda s: s["strings"].get(name, "") == want
    if m and m.group(1) in ("Integer.IsEqual", "Integer.IsGreater"):
        args = split_args(m.group(2))
        if len(args) != 2 or not re.fullmatch(r"-?\d+", args[1].strip()):
            raise GrammarError("unknown token %r in condition %r" % (atom, whole))
        limit = int(args[1].strip())
        left = args[0].strip()
        op = (lambda a, b: a == b) if m.group(1) == "Integer.IsEqual" else (lambda a, b: a > b)
        mc = re.fullmatch(r"Container\((\d+)\)\.NumItems", left)
        if mc:
            cid = mc.group(1)
            return lambda s: op(int(s["items"].get(cid, 0)), limit)
        mp = re.fullmatch(r"Window\(home\)\.Property\(([\w.]+)\)", left)
        if mp:
            prop = mp.group(1).lower()

            def prop_value(s):
                """
                <summary>The property as an integer, empty or unset reading as zero.</summary>
                <param name="s">The state.</param>
                <returns>An int.</returns>
                """
                raw = str(s["props"].get(prop, "")).strip()
                return int(raw) if re.fullmatch(r"-?\d+", raw) else 0

            return lambda s: op(prop_value(s), limit)
        raise GrammarError("unknown token %r in condition %r" % (left, whole))
    mu = re.fullmatch(r"Container\((\d+)\)\.IsUpdating", atom)
    if mu:
        cid = mu.group(1)
        return lambda s: bool(s["updating"].get(cid, False))
    raise GrammarError("unknown token %r in condition %r" % (atom, whole))


def tokenise(text):
    """
    <summary>Splits a condition into operators and atom strings.</summary>
    <param name="text">The condition, expressions already expanded.</param>
    <returns>A list of tokens.</returns>
    <exception cref="GrammarError">Unbalanced parentheses or stray characters.</exception>
    """
    tokens, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
        elif ch in "!+|[]":
            tokens.append(ch)
            i += 1
        else:
            j, depth = i, 0
            while j < len(text):
                c = text[j]
                if c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                    if depth == 0 and text[j + 1:j + 2] != ".":
                        j += 1
                        break
                elif depth == 0 and (c in "!+|[]" or c.isspace()):
                    break
                j += 1
            if depth != 0 or j == i:
                raise GrammarError("unbalanced or unknown text at %d in condition %r" % (i, text))
            tokens.append(("atom", text[i:j]))
            i = j
    return tokens


class Parser:
    """
    <summary>A recursive descent compiler: not binds tightest, then plus, then bar.</summary>
    """

    def __init__(self, text):
        """
        <summary>Tokenises a condition.</summary>
        <param name="text">The expanded condition.</param>
        """
        self.text = text
        self.tokens = tokenise(text)
        self.pos = 0

    def compile(self):
        """
        <summary>Compiles the whole condition.</summary>
        <returns>A function taking a state and giving a bool.</returns>
        <exception cref="GrammarError">A malformed condition.</exception>
        """
        fn = self._or()
        if self.pos != len(self.tokens):
            raise GrammarError("unexpected token at the end of condition %r" % self.text)
        return fn

    def _peek(self):
        """<summary>The next token, or None.</summary><returns>A token.</returns>"""
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _or(self):
        """<summary>Terms joined by bar.</summary><returns>A function.</returns>"""
        parts = [self._and()]
        while self._peek() == "|":
            self.pos += 1
            parts.append(self._and())
        return lambda s: any(p(s) for p in parts)

    def _and(self):
        """<summary>Terms joined by plus.</summary><returns>A function.</returns>"""
        parts = [self._not()]
        while self._peek() == "+":
            self.pos += 1
            parts.append(self._not())
        return lambda s: all(p(s) for p in parts)

    def _not(self):
        """<summary>A negation, a bracket group or an atom.</summary><returns>A function.</returns>"""
        tok = self._peek()
        if tok == "!":
            self.pos += 1
            inner = self._not()
            return lambda s: not inner(s)
        if tok == "[":
            self.pos += 1
            inner = self._or()
            if self._peek() != "]":
                raise GrammarError("unbalanced brackets in condition %r" % self.text)
            self.pos += 1
            return inner
        if isinstance(tok, tuple):
            self.pos += 1
            return compile_atom(tok[1], self.text)
        raise GrammarError("unexpected token %r in condition %r" % (tok, self.text))


def compile_condition(text, exps=None):
    """
    <summary>Expands and compiles a condition.</summary>
    <param name="text">The condition as written in the XML.</param>
    <param name="exps">The expression table, read from Includes.xml when omitted.</param>
    <returns>A function taking a state and giving a bool.</returns>
    <exception cref="GrammarError">Anything outside the grammar.</exception>
    """
    exps = expressions() if exps is None else exps
    return Parser(expand(text, exps)).compile()


def make_state(setting, widgets, rows):
    """
    <summary>Builds a state.</summary>
    <param name="setting">Whether the switch is on.</param>
    <param name="widgets">The three widget strings.</param>
    <param name="rows">Three tuples of (NumItems of the probe, IsUpdating of the probe, Widget.N.Count text).</param>
    <returns>A state dict.</returns>
    """
    state = {"settings": {SWITCH: setting}, "strings": {}, "items": {}, "updating": {}, "props": {}}
    for n in (1, 2, 3):
        items, updating, count = rows[n - 1]
        state["strings"]["widget%d" % n] = widgets[n - 1]
        state["items"][PROBES[n]] = items
        state["items"][ROW_LISTS[n]] = items
        state["updating"][PROBES[n]] = updating
        state["updating"][ROW_LISTS[n]] = updating
        state["props"]["widget.%d.count" % n] = count
    return state


# <summary>The three kinds of widget string: empty, the skin's own list, a library source.</summary>
WIDGET_KINDS = ("", "list", "library")
# <summary>Per row facts: item count, loading, published count.</summary>
ROW_FACTS = list(itertools.product((0, 3), (False, True), ("", "0", "4")))


def all_states(setting):
    """
    <summary>Every combination the spec names, for one value of the switch.</summary>
    <param name="setting">Whether the switch is on.</param>
    <returns>A generator of state dicts.</returns>
    """
    for widgets in itertools.product(WIDGET_KINDS, repeat=3):
        for rows in itertools.product(ROW_FACTS, repeat=3):
            yield make_state(setting, widgets, rows)


def real_conditions():
    """
    <summary>Compiles the real conditions read from the XML.</summary>
    <returns>A dict with the row visibles, the probe visibles, widgets_on and widgets_set.</returns>
    """
    exps = expressions()
    groups = row_groups()
    probes = probe_controls()
    out = {"row": {}, "probe": {}}
    for n in (1, 2, 3):
        out["row"][n] = compile_condition(text_of(groups[n], "visible"), exps)
        if probes[n] is None:
            raise AssertionError("probe %s is missing" % PROBES[n])
        out["probe"][n] = compile_condition(text_of(probes[n], "visible"), exps)
    out["widgets_on"] = compile_condition("$EXP[widgets_on]", exps)
    out["widgets_set"] = compile_condition("$EXP[widgets_set]", exps)
    out["gone"] = {n: compile_condition("$EXP[widget%d_gone]" % n, exps) for n in (1, 2, 3)}
    return out


def oracle_gone(state, n):
    """
    <summary>The spec's meaning of a row being gone, written directly.</summary>
    <param name="state">The state.</param>
    <param name="n">The row number.</param>
    <returns>True when the row counts as gone.</returns>
    """
    if not state["settings"][SWITCH]:
        return False
    value = state["strings"]["widget%d" % n]
    if value == "":
        return False
    if value == "list":
        raw = state["props"]["widget.%d.count" % n]
        return not (raw.isdigit() and int(raw) > 0)
    return state["items"][PROBES[n]] == 0 and not state["updating"][PROBES[n]]


# ---- section 1 ----

class TheSwitch(unittest.TestCase):
    """<summary>Section 1: the switch and its wiring.</summary>"""

    @classmethod
    def setUpClass(cls):
        """<summary>Parses SkinSettings.xml once.</summary>"""
        cls.root = parse("SkinSettings.xml")
        cls.parents = parent_map(cls.root)

    def test_1_radiobutton_7408_exists(self):
        """<summary>SkinSettings.xml has a radiobutton with id 7408.</summary>"""
        c = find_control(self.root, "7408")
        self.assertIsNotNone(c)
        self.assertEqual(c.get("type"), "radiobutton")

    def test_1_7408_directly_follows_7189_in_the_same_grouplist(self):
        """<summary>The control directly after radiobutton 7189 in its grouplist is 7408.</summary>"""
        first = find_control(self.root, "7189")
        self.assertIsNotNone(first)
        parent = self.parents[first]
        self.assertEqual(parent.get("type"), "grouplist")
        siblings = [c for c in parent if c.tag == "control"]
        index = siblings.index(first)
        self.assertLess(index + 1, len(siblings))
        self.assertEqual(siblings[index + 1].get("id"), "7408")

    def test_1_7408_label_and_selected(self):
        """<summary>7408 has label 32258 and selected Skin.HasSetting(home_hide_empty_rows).</summary>"""
        c = find_control(self.root, "7408")
        self.assertEqual(text_of(c, "label"), "32258")
        self.assertEqual(text_of(c, "selected"), "Skin.HasSetting(home_hide_empty_rows)")

    def test_1_7408_has_exactly_one_onclick_toggling_the_setting(self):
        """<summary>7408 has exactly one onclick, Skin.ToggleSetting(home_hide_empty_rows).</summary>"""
        c = find_control(self.root, "7408")
        clicks = [(e.text or "").strip() for e in c.findall("onclick")]
        self.assertEqual(clicks, ["Skin.ToggleSetting(home_hide_empty_rows)"])

    def test_1_7408_navigation(self):
        """<summary>7408 has onleft 7000 and onright 7022.</summary>"""
        c = find_control(self.root, "7408")
        self.assertEqual(text_of(c, "onleft"), "7000")
        self.assertEqual(text_of(c, "onright"), "7022")

    def test_1_off_by_default_only_the_toggle_sets_it(self):
        """
        <summary>Nothing sets the setting except the row's own toggle.</summary>
        <remarks>Every skin action that sets, resets or toggles it must be the onclick of control 7408, and no skin script line sets it.</remarks>
        """
        action = re.compile(r"Skin\.(SetBool|SetTrue|SetFalse|Reset|ToggleSetting|SetString)\(\s*home_hide_empty_rows")
        found = []
        for name in xml_names():
            root = parse(name)
            parents = parent_map(root)
            for el in root.iter():
                if isinstance(el.tag, str) and action.search(el.text or ""):
                    node = el
                    owner = None
                    while node in parents:
                        node = parents[node]
                        if node.tag == "control":
                            owner = node.get("id")
                            break
                    found.append((name, el.tag, owner))
        self.assertEqual(found, [("SkinSettings.xml", "onclick", "7408")])
        for base, _dirs, files in os.walk(SKIN):
            for fname in files:
                if fname.endswith(".py"):
                    for line in read(os.path.join(base, fname)).splitlines():
                        if SWITCH in line and re.search(r"(?i)set|toggle|reset", line):
                            self.fail("%s sets the switch: %s" % (fname, line.strip()))

    def test_1_string_32258_hide_empty_rows(self):
        """<summary>strings.po has #32258 with msgid Hide Empty Rows.</summary>"""
        self.assertEqual(po_strings().get("32258"), "Hide Empty Rows")

    def test_1_string_32259_help_text(self):
        """<summary>strings.po has #32259 with the help text exactly.</summary>"""
        self.assertEqual(po_strings().get("32259"), HELP_TEXT)

    def test_1_settings_help_variable_has_the_value(self):
        """<summary>The SettingsHelp variable has a value with condition Control.HasFocus(7408) and text $LOCALIZE[32259].</summary>"""
        root = parse("Includes_SettingsHelp.xml")
        variables = [v for v in root.iter("variable") if v.get("name") == "SettingsHelp"]
        self.assertEqual(len(variables), 1)
        pairs = [(v.get("condition"), (v.text or "").strip()) for v in variables[0].findall("value")]
        self.assertIn(("Control.HasFocus(7408)", "$LOCALIZE[32259]"), pairs)

    def test_1_settings_help_shown_includes_7408(self):
        """<summary>Control.HasFocus(7408) is in the expression settings_help_shown.</summary>"""
        root = parse("Includes_SettingsHelp.xml")
        exps = [(e.text or "") for e in root.iter("expression") if e.get("name") == "settings_help_shown"]
        self.assertEqual(len(exps), 1)
        self.assertIn("Control.HasFocus(7408)", [t.strip() for t in exps[0].split("|")])

    def test_1_settings_preview_none_includes_7408(self):
        """<summary>Control.HasFocus(7408) is in the expression settings_preview_none.</summary>"""
        root = parse("Includes_SettingsPreview.xml")
        exps = [(e.text or "") for e in root.iter("expression") if e.get("name") == "settings_preview_none"]
        self.assertEqual(len(exps), 1)
        self.assertIn("Control.HasFocus(7408)", [t.strip() for t in exps[0].split("|")])

    def test_1_settings_map_has_the_toggle_row_on_home(self):
        """<summary>settings_map.json has, on the home page, a row id 7408, kind toggle, key home_hide_empty_rows.</summary>"""
        with open(MAP, encoding="utf-8") as handle:
            data = json.load(handle)
        home = [p for p in data["pages"] if p["key"] == "home"]
        self.assertEqual(len(home), 1)
        rows = [r for r in home[0]["rows"] if str(r.get("id")) == "7408"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].get("kind"), "toggle")
        self.assertEqual(rows[0].get("key"), SWITCH)


# ---- section 2 ----

class GoneExpressions(unittest.TestCase):
    """<summary>Section 2: when a row counts as gone.</summary>"""

    def test_2_the_three_gone_expressions_are_exact(self):
        """<summary>widget1_gone, widget2_gone and widget3_gone have exactly the stated text.</summary>"""
        exps = expressions()
        for n in (1, 2, 3):
            self.assertEqual(exps.get("widget%d_gone" % n), GONE_TEXT[n], "widget%d_gone" % n)

    def test_2_a_loading_probe_is_not_gone(self):
        """<summary>A library row whose probe is still loading is not gone, whatever it holds.</summary>"""
        gone = real_conditions()["gone"]
        for n in (1, 2, 3):
            for items in (0, 3):
                widgets = ["library"] * 3
                rows = [(items, True, "")] * 3
                self.assertFalse(gone[n](make_state(True, widgets, rows)), "row %d items %d" % (n, items))

    def test_2_with_the_switch_off_nothing_is_gone(self):
        """<summary>With the switch off every widgetN_gone is false, over every combination.</summary>"""
        gone = real_conditions()["gone"]
        for state in all_states(False):
            for n in (1, 2, 3):
                self.assertFalse(gone[n](state), str(state))


# ---- section 3 ----

class Probes(unittest.TestCase):
    """<summary>Section 3: the probes.</summary>"""

    def test_3_three_list_probes_in_the_include_outside_the_grouplist(self):
        """<summary>HomeWidgetRows has list controls 9272, 9274 and 9276, none inside grouplist 9250.</summary>"""
        for n, probe in probe_controls().items():
            self.assertIsNotNone(probe, "probe %s is not in HomeWidgetRows outside grouplist 9250" % PROBES[n])
            self.assertEqual(probe.get("type"), "list")

    def test_3_probe_visibility_is_exact(self):
        """<summary>Each probe is visible exactly when the switch is on and its row is a library source.</summary>"""
        for n, probe in probe_controls().items():
            want = ("Skin.HasSetting(home_hide_empty_rows) + !String.IsEmpty(Skin.String(widget%d)) + "
                    "!String.IsEqual(Skin.String(widget%d),list)" % (n, n))
            self.assertIsNotNone(probe)
            self.assertEqual(text_of(probe, "visible"), want)

    def test_3_probe_content_matches_the_row_list(self):
        """<summary>Each probe's content is $VAR[WidgetRowPathN] with the same target, limit and browse as the row's own library list.</summary>"""
        definition = widget_rows_include()
        for n, probe in probe_controls().items():
            self.assertIsNotNone(probe)
            content = probe.find("content")
            self.assertIsNotNone(content, "probe %s has no content" % PROBES[n])
            self.assertEqual((content.text or "").strip(), "$VAR[WidgetRowPath%d]" % n)
            row = None
            for c in definition.iter("control"):
                if c.get("id") == ROW_LISTS[n]:
                    row = c
                    break
            self.assertIsNotNone(row, "row list %s not found" % ROW_LISTS[n])
            row_content = row.find("content")
            self.assertIsNotNone(row_content)
            for attr in ("target", "limit", "browse"):
                self.assertIsNotNone(row_content.get(attr), "row list %s has no %s" % (ROW_LISTS[n], attr))
                self.assertEqual(content.get(attr), row_content.get(attr), attr)

    def test_3_probe_geometry(self):
        """<summary>Each probe has width 1, height 1 and a left less than 0.</summary>"""
        for n, probe in probe_controls().items():
            self.assertIsNotNone(probe)
            self.assertEqual(float(text_of(probe, "width")), 1.0)
            self.assertEqual(float(text_of(probe, "height")), 1.0)
            self.assertLess(float(text_of(probe, "left")), 0.0)

    def test_3_probe_has_no_actions_or_navigation(self):
        """<summary>No probe has onclick, onfocus, onup, ondown, onleft or onright.</summary>"""
        for n, probe in probe_controls().items():
            self.assertIsNotNone(probe)
            for tag in ("onclick", "onfocus", "onup", "ondown", "onleft", "onright"):
                self.assertIsNone(probe.find(tag), "probe %s has %s" % (PROBES[n], tag))

    def test_3_nothing_navigates_to_a_probe(self):
        """<summary>No control in any XML file points navigation or focus at 9272, 9274 or 9276.</summary>"""
        ids = set(PROBES.values())
        bad = []
        for name in xml_names():
            for el in parse(name).iter():
                if not isinstance(el.tag, str):
                    continue
                if el.tag.startswith("on") or el.tag in ("defaultcontrol", "pagecontrol"):
                    body = (el.text or "").strip()
                    if body in ids or any(re.search(r"\b%s\b" % i, body) for i in ids):
                        bad.append((name, el.tag, body))
        self.assertEqual(bad, [])

    def test_3_no_probe_id_is_used_twice(self):
        """<summary>Each probe id is the id of exactly one control across everything under xml.</summary>"""
        counts = {pid: 0 for pid in PROBES.values()}
        for name in xml_names():
            for c in parse(name).iter("control"):
                if c.get("id") in counts:
                    counts[c.get("id")] += 1
        self.assertEqual(counts, {pid: 1 for pid in PROBES.values()})


# ---- section 4 ----

class HomeChanges(unittest.TestCase):
    """<summary>Section 4: what changes on Home.</summary>"""

    def test_4_row_groups_visible_is_exact(self):
        """<summary>Each of the three row groups has visible set and not gone, exactly.</summary>"""
        groups = row_groups()
        for n in (1, 2, 3):
            want = "!String.IsEmpty(Skin.String(widget%d)) + !$EXP[widget%d_gone]" % (n, n)
            self.assertEqual(text_of(groups[n], "visible"), want)

    def test_4_widgets_set_is_the_old_widgets_on(self):
        """<summary>The expression widgets_set has exactly the old text of widgets_on.</summary>"""
        self.assertEqual(expressions().get("widgets_set"), WIDGETS_SET_TEXT)

    def test_4_widgets_on_is_the_new_text(self):
        """<summary>The expression widgets_on has exactly the new text.</summary>"""
        self.assertEqual(expressions().get("widgets_on"), WIDGETS_ON_TEXT)

    def test_4_settings_enable_uses_widgets_set(self):
        """<summary>SkinSettings.xml no longer uses $EXP[widgets_on]; its enable is !$EXP[widgets_set].</summary>"""
        text = read(os.path.join(XML, "SkinSettings.xml"))
        self.assertNotIn("$EXP[widgets_on]", text)
        enables = [(e.text or "").strip() for e in parse("SkinSettings.xml").iter("enable")
                   if "widgets_" in (e.text or "")]
        self.assertEqual(enables, ["!$EXP[widgets_set]"])

    def test_4_nothing_here_yet_labels_unchanged(self):
        """<summary>The three 31921 labels keep their old visible conditions.</summary>"""
        pairs = {1: ("9252", "9262"), 2: ("9254", "9264"), 3: ("9256", "9266")}
        labels = [c for c in widget_rows_include().iter("control")
                  if c.get("type") == "label" and text_of(c, "label") in (
                      "$VAR[WidgetRowEmpty1]", "$VAR[WidgetRowEmpty2]", "$VAR[WidgetRowEmpty3]")]  # DUP-ROW-2: 31921 through a variable
        self.assertEqual(len(labels), 3)
        for n, label in enumerate(labels, start=1):
            a, b = pairs[n]
            want = ("[!String.IsEmpty(Skin.String(widget%d)) + !String.IsEqual(Skin.String(widget%d),list) + "
                    "![Control.IsVisible(%s) + Integer.IsGreater(Container(%s).NumItems,0)] + "
                    "![Control.IsVisible(%s) + Integer.IsGreater(Container(%s).NumItems,0)]] | "
                    "[String.IsEqual(Skin.String(widget%d),list) + "
                    "!Integer.IsGreater(Window(home).Property(Widget.%d.Count),0)]" % (n, n, a, a, b, b, n, n))
            self.assertEqual(text_of(label, "visible"), want)

    def test_4_grouplist_itself_still_follows_widgets_on(self):
        """<summary>Grouplist 9250 keeps its visible of $EXP[widgets_on].</summary>"""
        self.assertEqual(text_of(grouplist(), "visible"), "$EXP[widgets_on]")


# ---- section 5 ----
    def test_4_menu_position_follows_widgets_on(self):
        """
        <summary>menu_top and menu_bottom read widgets_on, not widgets_set, so with every set row gone the menu goes back to its own position.</summary>
        <remarks>Added after the fresh review of 13/12/2026: pointing menu_top at widgets_set passed every other test.</remarks>
        """
        exps = expressions()
        self.assertEqual(exps["menu_top"], "String.IsEqual(Skin.String(menu_position),top) | $EXP[widgets_on]")
        self.assertEqual(exps["menu_bottom"], "String.IsEqual(Skin.String(menu_position),bottom) + !$EXP[widgets_on]")

    def test_4_every_row_list_is_hidden_with_its_row(self):
        """
        <summary>Each of the twelve row lists ends its own visible condition with its row's gone term, so focus lines testing the list skip a gone row.</summary>
        <remarks>Added after the fresh review of 13/12/2026: dropping the term from one list passed every other test.</remarks>
        """
        root = parse("Includes_Home.xml")
        lists = {1: ("9252", "9253", "9262", "9263"), 2: ("9254", "9255", "9264", "9265"), 3: ("9256", "9257", "9266", "9267")}
        for n, ids in lists.items():
            for cid in ids:
                control = find_control(root, cid)
                self.assertIsNotNone(control, cid)
                visible = text_of(control, "visible")
                self.assertTrue(visible.endswith(" + !$EXP[widget%d_gone]" % n), "%s: %r" % (cid, visible))
                self.assertEqual(visible.count("_gone]"), 1, cid)


class Evaluator(unittest.TestCase):
    """<summary>Section 5 groundwork: the evaluator itself and its refusal of unknown tokens.</summary>"""

    def test_5_unknown_token_fails_clearly(self):
        """<summary>A token outside the grammar raises GrammarError naming the token.</summary>"""
        with self.assertRaises(GrammarError) as ctx:
            compile_condition("Control.IsVisible(9252)", {})
        self.assertIn("Control.IsVisible(9252)", str(ctx.exception))

    def test_5_unknown_expression_fails_clearly(self):
        """<summary>An expression call to an undeclared name raises GrammarError.</summary>"""
        with self.assertRaises(GrammarError):
            compile_condition("$EXP[no_such_thing]", {})

    def test_5_operators_follow_kodi_precedence(self):
        """<summary>Not binds tightest, plus binds tighter than bar, brackets group.</summary>"""
        state = make_state(True, ["", "", ""], [(0, False, "")] * 3)
        self.assertTrue(compile_condition("Skin.HasSetting(home_hide_empty_rows) | Skin.HasSetting(x) + Skin.HasSetting(y)", {})(state))
        self.assertFalse(compile_condition("[Skin.HasSetting(home_hide_empty_rows) | Skin.HasSetting(x)] + Skin.HasSetting(y)", {})(state))
        self.assertFalse(compile_condition("!Skin.HasSetting(home_hide_empty_rows)", {})(state))
        self.assertTrue(compile_condition("!$EXP[a]", {"a": "Skin.HasSetting(x) | Skin.HasSetting(y)"})(state))

    def test_5_every_real_condition_is_within_the_grammar(self):
        """<summary>The real row, probe and widgets conditions all compile; an unknown token would fail here.</summary>"""
        conds = real_conditions()
        self.assertEqual(set(conds["row"]), {1, 2, 3})


class OffMeansNoChange(unittest.TestCase):
    """<summary>Section 5: with the switch off, Home behaves as it did.</summary>"""

    @classmethod
    def setUpClass(cls):
        """<summary>Compiles the real conditions once.</summary>"""
        cls.conds = real_conditions()

    def test_5_off_row_visible_equals_the_old_condition(self):
        """<summary>Switch off: each row group is visible exactly when its widget string is not empty.</summary>"""
        for state in all_states(False):
            for n in (1, 2, 3):
                old = state["strings"]["widget%d" % n] != ""
                self.assertEqual(self.conds["row"][n](state), old, str(state))

    def test_5_off_widgets_on_equals_widgets_set(self):
        """<summary>Switch off: widgets_on equals widgets_set, and both equal any row being set.</summary>"""
        for state in all_states(False):
            old = any(state["strings"]["widget%d" % n] != "" for n in (1, 2, 3))
            self.assertEqual(self.conds["widgets_set"](state), old)
            self.assertEqual(self.conds["widgets_on"](state), old, str(state))

    def test_5_off_no_probe_is_visible(self):
        """<summary>Switch off: no probe is visible, whatever the rows hold.</summary>"""
        for state in all_states(False):
            for n in (1, 2, 3):
                self.assertFalse(self.conds["probe"][n](state), str(state))


class OnCases(unittest.TestCase):
    """<summary>Section 5: with the switch on, rows go and return as the spec says.</summary>"""

    @classmethod
    def setUpClass(cls):
        """<summary>Compiles the real conditions once.</summary>"""
        cls.conds = real_conditions()

    def one_row(self, n, widget, items, updating, count):
        """
        <summary>A state with row n as given and the other rows off, the switch on.</summary>
        <param name="n">The row number.</param>
        <param name="widget">The row's widget string.</param>
        <param name="items">The probe's NumItems.</param>
        <param name="updating">Whether the probe is loading.</param>
        <param name="count">The Widget.N.Count text.</param>
        <returns>A state dict.</returns>
        """
        widgets = ["", "", ""]
        widgets[n - 1] = widget
        rows = [(0, False, "")] * 3
        rows[n - 1] = (items, updating, count)
        return make_state(True, widgets, rows)

    def test_5_empty_library_row_is_gone(self):
        """<summary>On: a library row with no items and not loading is gone and its group hidden.</summary>"""
        for n in (1, 2, 3):
            state = self.one_row(n, "library", 0, False, "")
            self.assertTrue(self.conds["gone"][n](state))
            self.assertFalse(self.conds["row"][n](state))

    def test_5_loading_library_row_is_not_gone(self):
        """<summary>On: a library row that is still loading is not gone, even with no items yet.</summary>"""
        for n in (1, 2, 3):
            state = self.one_row(n, "library", 0, True, "")
            self.assertFalse(self.conds["gone"][n](state))
            self.assertTrue(self.conds["row"][n](state))

    def test_5_filled_library_row_is_not_gone(self):
        """<summary>On: a library row with items is not gone, loading or not.</summary>"""
        for n in (1, 2, 3):
            for updating in (False, True):
                state = self.one_row(n, "library", 3, updating, "")
                self.assertFalse(self.conds["gone"][n](state))
                self.assertTrue(self.conds["row"][n](state))

    def test_5_list_row_follows_the_published_count(self):
        """<summary>On: a list row is gone when Widget.N.Count is empty or 0, and shown when it is above 0.</summary>"""
        for n in (1, 2, 3):
            for count, gone in (("", True), ("0", True), ("1", False), ("4", False)):
                state = self.one_row(n, "list", 0, False, count)
                self.assertEqual(self.conds["gone"][n](state), gone, "row %d count %r" % (n, count))
                self.assertEqual(self.conds["row"][n](state), not gone)

    def test_5_list_row_ignores_probe_items_and_loading(self):
        """<summary>On: a list row depends on the count only, not on NumItems or IsUpdating.</summary>"""
        for n in (1, 2, 3):
            for items, updating in itertools.product((0, 3), (False, True)):
                self.assertTrue(self.conds["gone"][n](self.one_row(n, "list", items, updating, "0")))
                self.assertFalse(self.conds["gone"][n](self.one_row(n, "list", items, updating, "2")))

    def test_5_a_row_that_is_off_is_never_gone(self):
        """<summary>On: an empty widget string is never gone, and its group stays hidden.</summary>"""
        for n in (1, 2, 3):
            for items, updating, count in ROW_FACTS:
                state = self.one_row(n, "", items, updating, count)
                self.assertFalse(self.conds["gone"][n](state))
                self.assertFalse(self.conds["row"][n](state))

    def test_5_probe_visible_only_for_a_set_library_row(self):
        """<summary>On: a probe is visible exactly for a library row, never for an empty or list row.</summary>"""
        for n in (1, 2, 3):
            for kind, want in (("", False), ("list", False), ("library", True)):
                state = self.one_row(n, kind, 0, False, "")
                self.assertEqual(self.conds["probe"][n](state), want, "row %d kind %r" % (n, kind))

    def test_5_all_set_rows_gone_makes_widgets_on_false(self):
        """<summary>On: with every set row gone, widgets_on is false while widgets_set stays true.</summary>"""
        state = make_state(True, ["library", "list", "library"],
                           [(0, False, ""), (0, False, "0"), (0, False, "")])
        for n in (1, 2, 3):
            self.assertTrue(self.conds["gone"][n](state))
        self.assertFalse(self.conds["widgets_on"](state))
        self.assertTrue(self.conds["widgets_set"](state))

    def test_5_one_surviving_row_keeps_widgets_on_true(self):
        """<summary>On: with one set row not gone, widgets_on is true.</summary>"""
        state = make_state(True, ["library", "list", "library"],
                           [(0, False, ""), (0, False, "5"), (0, False, "")])
        self.assertTrue(self.conds["widgets_on"](state))

    def test_5_widgets_on_with_nothing_set_is_false(self):
        """<summary>On: with no row set at all, widgets_on is false.</summary>"""
        self.assertFalse(self.conds["widgets_on"](make_state(True, ["", "", ""], [(0, False, "")] * 3)))

    def test_5_every_combination_matches_the_spec_meaning(self):
        """
        <summary>On, over every combination: gone, row visibility and widgets_on equal the spec's own meaning.</summary>
        <remarks>The meaning is written directly in oracle_gone, independent of the XML conditions.</remarks>
        """
        for state in all_states(True):
            visible_any = False
            for n in (1, 2, 3):
                is_set = state["strings"]["widget%d" % n] != ""
                gone = oracle_gone(state, n)
                self.assertEqual(self.conds["gone"][n](state), gone, str(state))
                shown = is_set and not gone
                self.assertEqual(self.conds["row"][n](state), shown, str(state))
                visible_any = visible_any or shown
                probe = is_set and state["strings"]["widget%d" % n] != "list"
                self.assertEqual(self.conds["probe"][n](state), probe, str(state))
            self.assertEqual(self.conds["widgets_on"](state), visible_any, str(state))
            self.assertTrue(self.conds["widgets_set"](state) or not any(
                state["strings"]["widget%d" % n] for n in (1, 2, 3)))


# ---- section 6 ----

class Docs(unittest.TestCase):
    """<summary>Section 6: the docs.</summary>"""

    def test_6_settings_doc_names_the_row_under_home_screen(self):
        """<summary>docs/SETTINGS.md mentions **Hide Empty Rows** under the Home Screen heading.</summary>"""
        text = read(SETTINGS_DOC)
        m = re.search(r"^#{1,6} Home Screen\s*$", text, re.M)
        self.assertIsNotNone(m, "no Home Screen heading")
        level = len(m.group(0).split()[0])
        rest = text[m.end():]
        nxt = re.search(r"^#{1,%d} \S" % level, rest, re.M)
        section = rest[:nxt.start()] if nxt else rest
        self.assertIn("**Hide Empty Rows**", section)

    def test_6_changelog_unreleased_names_it(self):
        """<summary>CHANGELOG.md names Hide Empty Rows under Unreleased or,
        since it shipped, under 1.0.2.</summary>
        <remarks>RELEASE-1.0.2, 29/12/2026: the Unreleased section became
        the 1.0.2 section at the version bump.</remarks>"""
        text = read(CHANGELOG)
        m = re.search(r"^## (?:Unreleased|1\.0\.2 \(29/12/2026\))\s*$", text, re.M)
        self.assertIsNotNone(m, "no Unreleased or 1.0.2 heading")
        rest = text[m.end():]
        nxt = re.search(r"^## ", rest, re.M)
        section = rest[:nxt.start()] if nxt else rest
        self.assertIn("Hide Empty Rows", section)


if __name__ == "__main__":
    unittest.main()
