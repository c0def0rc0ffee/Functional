#!/usr/bin/env python3
"""
<summary>
Spec tests for skin.functional/settings_map.json, the machine readable
description of every row in the Skin Settings window.
</summary>
<remarks>
Written from the brief alone. Every expectation is derived here, by this
file's own parsing of SkinSettings.xml, Includes.xml, Includes_SettingsHelp.xml
and strings.po, and the shipped JSON is then checked against it. No Kodi is
needed.

Usage:
    python3 tests/test_settings_map_spec.py
</remarks>
"""

import json
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
MAP = os.path.join(SKIN, "settings_map.json")

# <summary>Page keys in the order the category buttons appear, as the spec names them.</summary>
EXPECTED_PAGE_COUNT = 10  # Themes added 08/12/2026 (LOOK-PAGE)
# <summary>ABOUT-PAGE-51: page buttons with no rows. About is on the TV's
# page list and left out of the map.</summary>
ROWLESS_PAGES = ("about",)

# <summary>Characters that could break out of a Kodi builtin string.</summary>
UNSAFE_CHARS = set(",()[]{}'\"$\\;")

# <summary>Markup that must never reach a label or help text.</summary>
MARKUP = ("$LOCALIZE", "$VAR", "$INFO", "[CR]", "[B]", "[COLOR")

# <summary>Controls that are not settings and that the map may only list as hidden.</summary>
NON_SETTINGS = {"7321"}

# <summary>Cycle shaped rows that hold where the TV's own editing has got to
# rather than a choice, and so are left to the TV on purpose: 7131 picks which
# background time slot the rows below it edit (decided when the map was
# built, 7th December 2026; PLAN-web-settings.md).
# A row is added here only by a decision, never to make a failure go away.</summary>
EDITING_STATE = {"7131"}

# <summary>The profile mode rows that must be hidden.</summary>
PROFILE_ROWS = {"7343", "7344", "7345"}

# <summary>Loaded once by setUpModule.</summary>
DATA = {}


def read_xml(name):
    """
    <summary>Parse one skin XML file.</summary>
    <param name="name">File name inside skin.functional/xml.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def po_unescape(text):
    """
    <summary>Undo the escapes used inside a strings.po quoted line.</summary>
    <param name="text">The text between the quotes.</param>
    <returns>The plain string.</returns>
    """
    return (text.replace("\\n", "\n").replace('\\"', '"')
            .replace("\\\\", "\\"))


def load_po():
    """
    <summary>Read strings.po into a dictionary of id to English text.</summary>
    <returns>Dictionary mapping the numeric string id (as text) to msgid.</returns>
    <remarks>The skin keeps its English in msgid; continuation lines are joined.</remarks>
    """
    out = {}
    ctx = None
    cur = None
    with open(PO, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            m = re.match(r'^msgctxt "#(\d+)"$', line)
            if m:
                ctx = m.group(1)
                cur = None
                continue
            if line.startswith("msgid ") and ctx:
                out[ctx] = po_unescape(line[7:-1])
                cur = ctx
                continue
            if line.startswith("msgstr"):
                cur = None
                continue
            if line.startswith('"') and cur:
                out[cur] += po_unescape(line[1:-1])
    return out


def plain(text):
    """
    <summary>Strip Kodi markup and normalise line breaks for comparison.</summary>
    <param name="text">A string from strings.po or the JSON.</param>
    <returns>Text with [CR] as a newline and style tags removed, trimmed.</returns>
    """
    text = text.replace("[CR]", "\n")
    text = re.sub(r"\[/?B\]|\[/?I\]|\[/?COLOR[^\]]*\]|\[/?UPPERCASE\]|\[/?LOWERCASE\]", "", text)
    return text.strip()


def localise(text, po):
    """
    <summary>Resolve a skin label such as 31257 or $LOCALIZE[31257] text.</summary>
    <param name="text">The label element text.</param>
    <param name="po">Dictionary from load_po.</param>
    <returns>The first resolved string, or None when it cannot be resolved plainly.</returns>
    """
    text = (text or "").strip()
    if re.fullmatch(r"\d+", text):
        return po.get(text)
    m = re.match(r"\$LOCALIZE\[(\d+)\]", text)
    if m:
        return po.get(m.group(1))
    return None


def strip_colon(text):
    """
    <summary>Remove a trailing colon and ellipsis from a label.</summary>
    <param name="text">Label text.</param>
    <returns>The label without the trailing punctuation the JSON may drop.</returns>
    """
    return re.sub(r"[:….]+$", "", plain(text)).strip()


def eval_condition(cond, state, exps):
    """
    <summary>Evaluate a Kodi boolean condition against a skin string state.</summary>
    <param name="cond">The condition text.</param>
    <param name="state">Dictionary of skin string name to value.</param>
    <param name="exps">Dictionary of expression name to its text.</param>
    <returns>True or False; any term this cannot know is treated as False.</returns>
    """
    for _ in range(10):
        new = re.sub(r"\$EXP\[(\w+)\]", lambda m: "[" + exps.get(m.group(1), "False") + "]", cond)
        if new == cond:
            break
        cond = new
    cond = re.sub(r"String\.IsEqual\(Skin\.String\((\w+)\),([^)]*)\)",
                  lambda m: "(%r==%r)" % (state.get(m.group(1), ""), m.group(2)), cond)
    cond = re.sub(r"String\.IsEmpty\(Skin\.String\((\w+)\)\)",
                  lambda m: "(%r==%r)" % (state.get(m.group(1), ""), ""), cond)
    cond = re.sub(r"Skin\.HasSetting\((\w+)\)",
                  lambda m: "(%r!=%r)" % (state.get(m.group(1), ""), ""), cond)
    cond = re.sub(r"[A-Za-z_]+(\.[A-Za-z_]+)*\([^()]*(\([^()]*\))*[^()]*\)", "False", cond)
    cond = cond.replace("!", " not ").replace("+", " and ").replace("|", " or ")
    cond = cond.replace("[", "(").replace("]", ")")
    try:
        return bool(eval(cond, {"__builtins__": {}}, {}))
    except Exception:
        return False


def eval_variable(var, state, exps, po):
    """
    <summary>Evaluate a skin label variable for a state.</summary>
    <param name="var">The variable element.</param>
    <param name="state">Skin string state.</param>
    <param name="exps">Expression table.</param>
    <param name="po">String table.</param>
    <returns>The first matching value text with $LOCALIZE resolved, or None.</returns>
    """
    for val in var.findall("value"):
        cond = val.get("condition")
        if cond is None or eval_condition(cond, state, exps):
            txt = (val.text or "").strip()
            m = re.fullmatch(r"\$LOCALIZE\[(\d+)\]", txt)
            return po.get(m.group(1)) if m else None
    return None


def parse_onclicks(ctrl):
    """
    <summary>Describe each onclick of a control.</summary>
    <param name="ctrl">A control element.</param>
    <returns>List of (condition or None, builtin text).</returns>
    """
    return [(o.get("condition"), (o.text or "").strip()) for o in ctrl.findall("onclick")]


def load():
    """
    <summary>Load the JSON and derive every expectation from the XML.</summary>
    <returns>Dictionary of the loaded data.</returns>
    """
    d = {"po": load_po()}
    with open(MAP, encoding="utf-8") as fh:
        d["raw"] = fh.read()
    d["json"] = json.loads(d["raw"])
    root = read_xml("SkinSettings.xml")

    # Category buttons, in order.
    cats = []
    for gl in root.iter("control"):
        if gl.get("type") == "grouplist" and gl.get("id") == "7000":
            for b in gl.findall("control"):
                if b.get("type") != "button":
                    continue
                key = None
                for cond, txt in parse_onclicks(b):
                    m = re.match(r"Skin\.SetString\(settings_category,(\w+)\)$", txt)
                    if m and cond is None:
                        key = m.group(1)
                cats.append({"id": b.get("id"), "key": key,
                             "label": (b.findtext("label") or "").strip()})
    d["cats"] = cats

    # Controls per page.
    vis = re.compile(r"^String\.IsEqual\(Skin\.String\(settings_category\),(\w+)\)$")
    pages = {}
    ctrls = {}
    for g in root.iter("control"):
        if g.get("type") != "group":
            continue
        v = g.find("visible")
        m = vis.match((v.text or "").strip()) if v is not None else None
        if not m:
            continue
        for c in g.iter("control"):
            if c.get("type") in ("button", "radiobutton"):
                pages.setdefault(m.group(1), []).append(c.get("id"))
                ctrls[c.get("id")] = c
    d["xml_pages"] = pages
    d["ctrls"] = ctrls

    # Help map.
    hroot = read_xml("Includes_SettingsHelp.xml")
    help_map = {}
    for var in hroot.iter("variable"):
        if var.get("name") == "SettingsHelp":
            for val in var.findall("value"):
                m = re.match(r"Control\.HasFocus\((\d+)\)$", val.get("condition", ""))
                m2 = re.match(r"\$LOCALIZE\[(\d+)\]$", (val.text or "").strip())
                if m and m2:
                    help_map[m.group(1)] = d["po"].get(m2.group(1))
    d["help"] = help_map

    # Includes: expressions and variables.
    iroot = read_xml("Includes.xml")
    d["exps"] = {e.get("name"): (e.text or "").strip() for e in iroot.iter("expression")}
    d["vars"] = {v.get("name"): v for v in iroot.iter("variable")}
    return d


def setUpModule():
    """
    <summary>Load the shared data once for every test.</summary>
    """
    DATA.update(load())


def all_rows():
    """
    <summary>Flatten the JSON pages into (page key, row) pairs.</summary>
    <returns>List of tuples in document order.</returns>
    """
    return [(p["key"], r) for p in DATA["json"]["pages"] for r in p["rows"]]


def rows_by_id():
    """
    <summary>Index the JSON rows by control id.</summary>
    <returns>Dictionary of id to row.</returns>
    """
    return {r["id"]: r for _, r in all_rows()}


def chain_key(ctrl):
    """
    <summary>Find the key a conditional SetString chain writes.</summary>
    <param name="ctrl">A control element.</param>
    <returns>The most common key among conditional SetString(key,value) clicks, or None.</returns>
    """
    counts = {}
    for cond, txt in parse_onclicks(ctrl):
        m = re.match(r"Skin\.SetString\((\w+),([^)]+)\)$", txt)
        if m and cond:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    if not counts:
        return None
    return max(counts, key=counts.get)


def xml_values(ctrl, key):
    """
    <summary>The set of values a chain of clicks can store on a key.</summary>
    <param name="ctrl">A control element.</param>
    <param name="key">The skin string name.</param>
    <returns>Set of values; the empty string stands for Skin.Reset(key).</returns>
    """
    out = set()
    for _cond, txt in parse_onclicks(ctrl):
        m = re.match(r"Skin\.SetString\(%s,([^)]+)\)$" % re.escape(key), txt)
        if m:
            out.add(m.group(1))
        if txt == "Skin.Reset(%s)" % key:
            out.add("")
    return out


def xml_toggle(ctrl):
    """
    <summary>Classify a control as a toggle from its clicks.</summary>
    <param name="ctrl">A control element.</param>
    <returns>(key, store) or None when it is not a toggle.</returns>
    """
    clicks = parse_onclicks(ctrl)
    for _c, txt in clicks:
        m = re.match(r"Skin\.ToggleSetting\((\w+)\)$", txt)
        if m:
            return m.group(1), "bool"
    if ctrl.get("type") == "radiobutton":
        sets = [re.match(r"Skin\.SetString\((\w+),1\)$", t) for _c, t in clicks]
        sets = [m for m in sets if m]
        if sets:
            key = sets[0].group(1)
            if any(t == "Skin.Reset(%s)" % key for _c, t in clicks):
                return key, "string"
    return None


class PageStructureTests(unittest.TestCase):
    """
    <summary>The top level format and the ten pages.</summary>
    """

    def test_format_header(self):
        """
        <summary>The file is format 1, sourced from SkinSettings.xml.</summary>
        """
        j = DATA["json"]
        self.assertEqual(j["format"], 1)
        self.assertEqual(j["source"], "SkinSettings.xml")
        self.assertIsInstance(j["pages"], list)

    def test_ten_pages_in_button_order(self):
        """
        <summary>Pages are the ten category buttons, in on screen order, with their ids.</summary>
        <remarks>About, the eleventh button, has no rows: it must be among the buttons and is left out of the comparison.</remarks>
        """
        self.assertEqual([c["key"] for c in DATA["cats"] if c["key"] in ROWLESS_PAGES], list(ROWLESS_PAGES))
        cats = [c for c in DATA["cats"] if c["key"] not in ROWLESS_PAGES]
        self.assertEqual(len(cats), EXPECTED_PAGE_COUNT)
        pages = DATA["json"]["pages"]
        self.assertEqual([p["key"] for p in pages], [c["key"] for c in cats])
        self.assertEqual([str(p["id"]) for p in pages], [c["id"] for c in cats])

    def test_page_fields(self):
        """
        <summary>Each page carries key, id, label, help and rows.</summary>
        """
        for p in DATA["json"]["pages"]:
            for f in ("key", "id", "label", "help", "rows"):
                self.assertIn(f, p, p.get("key"))
            self.assertTrue(p["label"], p["key"])
            self.assertTrue(p["help"], p["key"])

    def test_page_labels_match_buttons(self):
        """
        <summary>A page label is the category button's string.</summary>
        <remarks>Buttons in ROWLESS_PAGES have no page in the map and are skipped.</remarks>
        """
        for p, c in zip(DATA["json"]["pages"], [c for c in DATA["cats"] if c["key"] not in ROWLESS_PAGES]):
            want = localise(c["label"], DATA["po"])
            self.assertIsNotNone(want, c["id"])
            self.assertEqual(strip_colon(p["label"]), strip_colon(want), p["key"])

    def test_page_help_matches_strings(self):
        """
        <summary>A page help text is the SettingsHelp string for its button.</summary>
        """
        for p in DATA["json"]["pages"]:
            want = DATA["help"].get(str(p["id"]))
            self.assertIsNotNone(want, p["key"])
            self.assertEqual(plain(p["help"]), plain(want), p["key"])


class RowCoverageTests(unittest.TestCase):
    """
    <summary>Every control appears once, on the right page, in document order.</summary>
    """

    def test_every_control_exactly_once(self):
        """
        <summary>The set of row ids equals the set of controls in the page groups, with no repeats.</summary>
        """
        ids = [r["id"] for _, r in all_rows()]
        self.assertEqual(len(ids), len(set(ids)), "duplicate row ids")
        want = set(DATA["ctrls"])
        self.assertEqual(set(ids) - want, set(), "rows with no control")
        self.assertEqual(want - set(ids), set(), "controls with no row")

    def test_controls_on_correct_page_in_order(self):
        """
        <summary>Each page lists its group's controls in document order.</summary>
        """
        for p in DATA["json"]["pages"]:
            want = DATA["xml_pages"][p["key"]]
            self.assertEqual([r["id"] for r in p["rows"]], want, p["key"])


class RowShapeTests(unittest.TestCase):
    """
    <summary>Fields common to every row.</summary>
    """

    KINDS = {"toggle", "cycle", "text", "action", "secret", "tv", "hidden"}

    def test_common_fields_and_kinds(self):
        """
        <summary>Every row has id, label, heading, help, enable and a known kind.</summary>
        """
        for _, r in all_rows():
            for f in ("id", "label", "heading", "help", "enable", "kind"):
                self.assertIn(f, r, r.get("id"))
            self.assertIn(r["kind"], self.KINDS, r["id"])

    def test_visible_rows_have_label_and_help(self):
        """
        <summary>Every row that is not hidden has a non empty label and help.</summary>
        """
        for _, r in all_rows():
            if r["kind"] == "hidden":
                continue
            self.assertTrue(r["label"].strip(), "label " + r["id"])
            self.assertTrue(r["help"].strip(), "help " + r["id"])

    def test_hidden_and_tv_rows_have_reason(self):
        """
        <summary>Hidden and tv rows carry a non empty reason.</summary>
        """
        for _, r in all_rows():
            if r["kind"] in ("hidden", "tv"):
                self.assertTrue(str(r.get("reason", "")).strip(), r["id"])

    def test_enable_copied_faithfully(self):
        """
        <summary>enable is the control's enable text, or null when it has none.</summary>
        """
        bad = []
        for rid, r in rows_by_id().items():
            e = DATA["ctrls"][rid].find("enable")
            want = (e.text or "").strip() if e is not None else None
            if want == "":
                want = None
            if r["enable"] != want:
                bad.append((rid, r["enable"], want))
        self.assertEqual(bad, [])

    def test_enable_known_example(self):
        """
        <summary>Main Menu Position (7113) carries its enable condition verbatim.</summary>
        """
        self.assertEqual(rows_by_id()["7113"]["enable"], "!$EXP[widgets_set]")  # HIDE-EMPTY-53


class ToggleTests(unittest.TestCase):
    """
    <summary>Toggle rows against the XML.</summary>
    """

    def test_toggle_key_store_and_sense(self):
        """
        <summary>Each toggle control is a toggle row with the XML key, store and display sense.</summary>
        """
        rows = rows_by_id()
        bad = []
        count = 0
        for rid, c in DATA["ctrls"].items():
            t = xml_toggle(c)
            if not t:
                continue
            count += 1
            r = rows[rid]
            sel = c.find("selected")
            seltxt = (sel.text or "").strip() if sel is not None else ""
            # for a string toggle the ! negates IsEmpty: shown on while the string is set
            sense = (seltxt.startswith("!String.IsEmpty") if t[1] == "string"
                     else not seltxt.startswith("!"))
            got = (r["kind"], r.get("key"), r.get("store"), r.get("shown_on_when_set"))
            if got != ("toggle", t[0], t[1], sense):
                bad.append((rid, got, ("toggle", t[0], t[1], sense)))
        self.assertGreater(count, 50)
        self.assertEqual(bad, [])

    def test_toggle_rows_are_toggles_in_xml(self):
        """
        <summary>No row is a toggle unless its control toggles in the XML.</summary>
        """
        bad = [rid for rid, r in rows_by_id().items()
               if r["kind"] == "toggle" and not xml_toggle(DATA["ctrls"][rid])]
        self.assertEqual(bad, [])

    def test_also_on_and_also_off(self):
        """
        <summary>Builtins conditioned on the setting being off or on appear in also_on and also_off.</summary>
        """
        rows = rows_by_id()
        bad = []
        for rid, c in DATA["ctrls"].items():
            t = xml_toggle(c)
            if not t or t[1] != "bool":
                continue
            key = t[0]
            on, off = [], []
            for cond, txt in parse_onclicks(c):
                if txt == "Skin.ToggleSetting(%s)" % key:
                    continue
                if cond == "!Skin.HasSetting(%s)" % key:
                    on.append(txt)
                elif cond == "Skin.HasSetting(%s)" % key:
                    off.append(txt)
            r = rows[rid]
            if (r.get("also_on", []), r.get("also_off", [])) != (on, off):
                bad.append((rid, r.get("also_on"), r.get("also_off"), on, off))
        self.assertEqual(bad, [])

    def test_string_store_toggles_exist(self):
        """
        <summary>Radiobuttons using SetString(key,1) and Reset(key) are string store toggles.</summary>
        """
        rows = rows_by_id()
        found = [rid for rid, c in DATA["ctrls"].items()
                 if (xml_toggle(c) or (0, 0))[1] == "string"]
        self.assertTrue(found)
        for rid in found:
            self.assertEqual(rows[rid]["store"], "string", rid)


class CycleTests(unittest.TestCase):
    """
    <summary>Cycle rows against the XML click chains and the label variables.</summary>
    """

    def test_every_chain_is_a_cycle(self):
        """
        <summary>A button with a chain of conditional SetString clicks on one key is a cycle row.</summary>
        """
        rows = rows_by_id()
        bad = []
        for rid, c in DATA["ctrls"].items():
            if rid in NON_SETTINGS or xml_toggle(c):
                continue
            if rid in EDITING_STATE:
                self.assertEqual(rows[rid]["kind"], "tv", rid)
                continue
            key = chain_key(c)
            if key is None:
                continue
            n = sum(1 for cond, t in parse_onclicks(c)
                    if cond and re.match(r"Skin\.SetString\(%s,[^)]+\)$" % key, t))
            if n >= 2 and (rows[rid]["kind"] != "cycle" or rows[rid].get("key") != key):
                bad.append((rid, rows[rid]["kind"], rows[rid].get("key"), key))
        self.assertEqual(bad, [])

    def test_cycle_value_sets_equal_xml(self):
        """
        <summary>A cycle's value set is exactly what its XML chain can set, with no repeats.</summary>
        """
        bad = []
        n = 0
        for rid, r in rows_by_id().items():
            if r["kind"] != "cycle":
                continue
            n += 1
            c = DATA["ctrls"][rid]
            key = chain_key(c)
            vals = [v["value"] for v in r["values"]]
            if r["key"] != key or set(vals) != xml_values(c, key) or len(vals) != len(set(vals)):
                bad.append((rid, r["key"], key, sorted(vals), sorted(xml_values(c, key))))
        self.assertGreater(n, 30)
        self.assertEqual(bad, [])

    def test_every_value_has_a_label(self):
        """
        <summary>Each cycle value has a non empty label.</summary>
        """
        for rid, r in rows_by_id().items():
            if r["kind"] == "cycle":
                for v in r["values"]:
                    self.assertIn("label", v, rid)
                    self.assertTrue(str(v["label"]).strip(), "%s %r" % (rid, v))

    def test_value_labels_match_label_variable(self):
        """
        <summary>Where the label comes from a plain variable, each value label is what the variable shows.</summary>
        """
        po = DATA["po"]
        bad = []
        checked = 0
        for rid, r in rows_by_id().items():
            if r["kind"] != "cycle":
                continue
            lab = DATA["ctrls"][rid].findtext("label") or ""
            m = re.search(r"\$VAR\[(\w+)\]", lab)
            if not m or m.group(1) not in DATA["vars"]:
                continue
            var = DATA["vars"][m.group(1)]
            for v in r["values"]:
                if "when" in v:
                    continue
                want = eval_variable(var, {r["key"]: v["value"]}, DATA["exps"], po)
                if want is None:
                    continue
                checked += 1
                if v["label"] != want:
                    bad.append((rid, v["value"], v["label"], want))
        self.assertGreater(checked, 20)
        self.assertEqual(bad, [])

    def test_main_menu_position_labels(self):
        """
        <summary>Row 7113 offers top, bottom and centre, labelled from strings.po.</summary>
        """
        r = rows_by_id()["7113"]
        self.assertEqual(r["kind"], "cycle")
        self.assertEqual(r["key"], "menu_position")
        got = {v["value"]: v["label"] for v in r["values"]}
        po = DATA["po"]
        self.assertEqual(got["top"], po["31135"])
        self.assertEqual(got["bottom"], po["31136"])
        self.assertEqual(got["centre"], po["31134"])

    def test_snow_speed_labels(self):
        """
        <summary>Row 7342 offers fast, veryslow, slow and the empty Normal value.</summary>
        """
        r = rows_by_id()["7342"]
        self.assertEqual(r["kind"], "cycle")
        self.assertEqual(r["key"], "theme_snow_speed")
        got = {v["value"]: v["label"] for v in r["values"]}
        po = DATA["po"]
        self.assertEqual(got, {"fast": po["32051"], "veryslow": po["32048"],
                               "slow": po["32049"], "": po["32050"]})

    def test_accent_colour_values_and_custom_condition(self):
        """
        <summary>Row 7300 lists every preset, Wallpaper and Blue, and Custom only while a custom colour is set.</summary>
        """
        r = rows_by_id()["7300"]
        self.assertEqual(r["kind"], "cycle")
        self.assertEqual(r["key"], "accent_color")
        po = DATA["po"]
        want = {"red": "31162", "green": "31163", "orange": "31164", "purple": "31165",
                "teal": "31166", "pink": "31167", "amber": "31168", "wallpaper": "32001",
                "custom": "31489", "blue": "31169"}
        got = {v["value"]: v for v in r["values"]}
        self.assertEqual(set(got), set(want))
        for val, sid in want.items():
            self.assertEqual(got[val]["label"], po[sid], val)
        self.assertIn("when", got["custom"])
        self.assertIn("accent_custom", got["custom"]["when"])
        self.assertTrue(got["custom"]["when"].startswith("!"), "custom is offered only when the colour is NOT empty")
        for val in want:
            if val != "custom":
                self.assertNotIn("when", got[val], val)

    def test_empty_label_is_the_variable_default(self):
        """
        <summary>empty_label, where given, is what the variable shows for an empty value.</summary>
        """
        po = DATA["po"]
        bad = []
        for rid, r in rows_by_id().items():
            if r["kind"] != "cycle" or "empty_label" not in r:
                continue
            lab = DATA["ctrls"][rid].findtext("label") or ""
            m = re.search(r"\$VAR\[(\w+)\]", lab)
            if not m or m.group(1) not in DATA["vars"]:
                continue
            want = eval_variable(DATA["vars"][m.group(1)], {}, DATA["exps"], po)
            if want is not None and want != r["empty_label"]:
                bad.append((rid, r["empty_label"], want))
        self.assertEqual(bad, [])

    def test_also_builtins_exist_in_xml(self):
        """
        <summary>Every extra builtin on a cycle is an onclick of that control.</summary>
        """
        bad = []
        for rid, r in rows_by_id().items():
            if r["kind"] != "cycle":
                continue
            texts = {t for _c, t in parse_onclicks(DATA["ctrls"][rid])}
            for b in r.get("also", []):
                if b not in texts:
                    bad.append((rid, b))
        self.assertEqual(bad, [])


class OtherKindTests(unittest.TestCase):
    """
    <summary>Text, action, secret, tv and hidden rows.</summary>
    """

    def test_text_rows_match_keyboard_clicks(self):
        """
        <summary>A lone Skin.SetString(key) with no value is a text row, and only those are.</summary>
        """
        rows = rows_by_id()
        want = {}
        for rid, c in DATA["ctrls"].items():
            clicks = parse_onclicks(c)
            if len(clicks) == 1 and clicks[0][0] is None:
                m = re.match(r"Skin\.SetString\((\w+)\)$", clicks[0][1])
                if m:
                    want[rid] = m.group(1)
        self.assertTrue(want)
        got = {rid: r["key"] for rid, r in rows.items() if r["kind"] == "text"}
        self.assertEqual(got, want)

    def test_exactly_three_actions(self):
        """
        <summary>The actions are Back Up Now, Export Lists and Test Connection, each with a name.</summary>
        """
        acts = {rid: r for rid, r in rows_by_id().items() if r["kind"] == "action"}
        self.assertEqual(set(acts), {"7314", "7236", "7404"})
        for r in acts.values():
            self.assertTrue(str(r.get("name", "")).strip())

    def test_secret_is_only_the_radarr_key(self):
        """
        <summary>Only 7401 is secret.</summary>
        """
        secrets = [rid for rid, r in rows_by_id().items() if r["kind"] == "secret"]
        self.assertEqual(secrets, ["7401"])

    def test_secret_row_carries_no_value_or_key(self):
        """
        <summary>The secret row has no current value, no stored key name and no values list.</summary>
        """
        r = rows_by_id()["7401"]
        for f in ("value", "values", "current", "key", "store", "secret", "text"):
            self.assertNotIn(f, r)
        blob = json.dumps(r)
        for _c, txt in parse_onclicks(DATA["ctrls"]["7401"]):
            m = re.match(r"Skin\.SetString\((\w+),(\w+)\)$", txt)
            if m:
                self.assertNotIn(m.group(2), blob.replace(r["name"], ""), "stored key leaked")

    def test_unwritable_controls_are_not_writable_kinds(self):
        """
        <summary>Controls that set images, paths, numbers, colours or open windows are never toggle, cycle or text.</summary>
        """
        rows = rows_by_id()
        bad = []
        for rid, c in DATA["ctrls"].items():
            texts = [t for _c, t in parse_onclicks(c)]
            if any(re.match(r"Skin\.(SetImage|SetPath|SetNumeric|SetColor)\(", t) for t in texts):
                if rows[rid]["kind"] in ("toggle", "cycle", "text"):
                    bad.append((rid, rows[rid]["kind"]))
        self.assertEqual(bad, [])

    def test_profile_rows_hidden(self):
        """
        <summary>Kids Mode, Adult Mode and Kids/Adult setup (7343, 7344, 7345) are hidden.</summary>
        """
        rows = rows_by_id()
        for rid in PROFILE_ROWS:
            self.assertEqual(rows[rid]["kind"], "hidden", rid)

    def test_no_profile_mode_elsewhere(self):
        """
        <summary>Nothing about profile modes appears outside the three hidden rows.</summary>
        <remarks>A row's greying condition (enable, enable_check) may name the
        kids_mode_active and adult_mode_active flags: it is only read, to grey
        a row in such a profile, and offers nothing to change. Every other
        field of every row is still searched.</remarks>
        """
        needles = ("profile_mode", "kids mode", "adult mode", "kids_mode", "adult_mode")
        for rid, r in rows_by_id().items():
            if rid in PROFILE_ROWS:
                continue
            blob = json.dumps({k: v for k, v in r.items() if k not in ("enable", "enable_check")}).lower()
            for n in needles:
                self.assertNotIn(n, blob, rid)
        top = {k: v for k, v in DATA["json"].items() if k != "pages"}
        for n in needles:
            self.assertNotIn(n, json.dumps(top).lower())
        for p in DATA["json"]["pages"]:
            blob = json.dumps({k: v for k, v in p.items() if k != "rows"}).lower()
            for n in needles:
                self.assertNotIn(n, blob, p["key"])


class SecurityTests(unittest.TestCase):
    """
    <summary>The security requirements.</summary>
    """

    def test_keys_and_values_are_safe(self):
        """
        <summary>No key or offered value contains a builtin breaking character.</summary>
        """
        bad = []
        for _, r in all_rows():
            items = []
            if r["kind"] in ("toggle", "cycle", "text"):
                items.append(r["key"])
            if r["kind"] == "cycle":
                items.extend(v["value"] for v in r["values"])
            for s in items:
                if UNSAFE_CHARS & set(s):
                    bad.append((r["id"], s))
        self.assertEqual(bad, [])

    def test_no_command_or_run_keys_writable(self):
        """
        <summary>No toggle, cycle or text key ends in _command or _run.</summary>
        """
        bad = [(r["id"], r["key"]) for _, r in all_rows()
               if r["kind"] in ("toggle", "cycle", "text")
               and (r["key"].endswith("_command") or r["key"].endswith("_run")
                    or "_command" in r["key"] or "_run" in r["key"])]
        self.assertEqual(bad, [])

    def test_token_names_absent(self):
        """
        <summary>phone_token, settings_token and web_token appear nowhere in the file.</summary>
        """
        for tok in ("phone_token", "settings_token", "web_token"):
            self.assertNotIn(tok, DATA["raw"])

    def test_labels_and_help_are_plain(self):
        """
        <summary>No page or row label, value label or help text holds Kodi markup.</summary>
        """
        texts = []
        for p in DATA["json"]["pages"]:
            texts += [("page " + p["key"], p["label"]), ("page " + p["key"], p["help"])]
        for _, r in all_rows():
            texts += [(r["id"], r["label"]), (r["id"], r["help"])]
            if r["kind"] == "cycle":
                texts += [(r["id"], v["label"]) for v in r["values"]]
                texts.append((r["id"], r.get("empty_label", "")))
        bad = [(w, t) for w, t in texts for m in MARKUP if m in (t or "")]
        self.assertEqual(bad, [])


class HelpAndLabelTests(unittest.TestCase):
    """
    <summary>Help and label text against strings.po.</summary>
    """

    def test_help_matches_settings_help_variable(self):
        """
        <summary>Each non hidden row's help is its SettingsHelp string.</summary>
        """
        bad = []
        for rid, r in rows_by_id().items():
            if r["kind"] == "hidden":
                continue
            want = DATA["help"].get(rid)
            if want is None or plain(r["help"]) != plain(want):
                bad.append((rid, r["help"][:50], (want or "")[:50]))
        self.assertEqual(bad, [])

    def test_help_sample(self):
        """
        <summary>Spot check: rows 7300, 7342 and 7314 carry the strings.po text.</summary>
        """
        rows = rows_by_id()
        for rid in ("7300", "7342", "7314", "7113"):
            want = DATA["help"][rid]
            self.assertEqual(plain(rows[rid]["help"]), plain(want), rid)

    def test_labels_match_xml_strings(self):
        """
        <summary>A row label starts with the first localised string of the control's label, without the trailing colon (a tile number may follow).</summary>
        """
        bad = []
        for rid, r in rows_by_id().items():
            if r["kind"] == "hidden":
                continue
            want = localise(DATA["ctrls"][rid].findtext("label"), DATA["po"])
            if want is None:
                continue
            if not strip_colon(r["label"]).startswith(strip_colon(want)):
                bad.append((rid, r["label"], want))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
