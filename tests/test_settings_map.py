#!/usr/bin/env python3
"""
<summary>
Tests for the settings map (roadmap item 50, sub item 1): the shipped
skin.functional/settings_map.json is exactly what build_settings_map.py makes
from the skin today, every Skin Settings row is in it once, each row's kind
agrees with what OK does on the TV, and nothing that must stay off the
browser page is on it.
</summary>
<remarks>
No Kodi is needed. The row checks read SkinSettings.xml themselves with
ElementTree and regular expressions rather than calling the generator's
own parsing, so a fault in the generator is not repeated in its test. The
one exception is the staleness check, which runs the generator and
compares its output with the shipped file, the way the build would.

Usage:
    python3 tests/test_settings_map.py
</remarks>
"""

import importlib.util
import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XML = os.path.join(ROOT, "skin.functional", "xml")
MAP = os.path.join(ROOT, "skin.functional", "settings_map.json")

# <summary>The rows Rob agreed may run something from the page, 7th December 2026.</summary>
AGREED_ACTIONS = {"7314", "7236", "7404"}
# <summary>The Kids and Adult mode rows, never on the page.</summary>
PROFILE_ROWS = {"7343", "7344", "7345"}
# <summary>Characters that could end one Kodi builtin and start another.</summary>
UNSAFE = re.compile(r'[,()"$\[\]\\;]')


def load_map():
    """
    <summary>The shipped map.</summary>
    <returns>The parsed settings_map.json.</returns>
    """
    with open(MAP, encoding="utf-8") as handle:
        return json.load(handle)


def rows():
    """
    <summary>Every row in the shipped map, in order.</summary>
    <returns>A list of (page key, row dict).</returns>
    """
    return [(p["key"], r) for p in load_map()["pages"] for r in p["rows"]]


def settings_controls():
    """
    <summary>Every button and radiobutton inside a Skin Settings page, read
    straight from SkinSettings.xml.</summary>
    <returns>A dict of control id to (page key, element).</returns>
    """
    out = {}

    def walk(node, page):
        """
        <summary>Visit child controls, tracking which page they are on.</summary>
        <param name="node">The element whose children are visited.</param>
        <param name="page">The page key in force, or None outside any page.</param>
        """
        for c in node.findall("control"):
            m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(settings_category\),(\w+)\)",
                             (c.findtext("visible") or "").strip())
            here = m.group(1) if m else page
            if here and c.get("type") in ("button", "radiobutton"):
                out[c.get("id")] = (here, c)
            walk(c, here)

    walk(ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot().find("controls"), None)
    return out


class SettingsMapTest(unittest.TestCase):
    """<summary>The settings map against the skin it was made from.</summary>"""

    def test_shipped_map_is_current(self):
        """<summary>Running the generator now gives the shipped file byte for byte.</summary>"""
        spec = importlib.util.spec_from_file_location("bsm", os.path.join(ROOT, "build_settings_map.py"))
        bsm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bsm)
        with open(MAP, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), bsm.render(bsm.build()),
                             "settings_map.json is stale: run python3 build_settings_map.py")

    def test_every_row_once_on_its_page(self):
        """<summary>Each settings control is in the map once, on the page it sits on.</summary>"""
        controls = settings_controls()
        mapped = [(page, r["id"]) for page, r in rows()]
        ids = [cid for _, cid in mapped]
        self.assertEqual(len(ids), len(set(ids)), "a row is in the map twice")
        self.assertEqual(set(ids), set(controls))
        for page, cid in mapped:
            self.assertEqual(page, controls[cid][0], cid)

    def test_pages_in_tv_order(self):
        """<summary>The ten pages come in the order of the category buttons.</summary>"""
        self.assertEqual([p["key"] for p in load_map()["pages"]],
                         ["overall", "themes", "mainmenu", "home", "background", "media",
                          "lists", "video", "radarr", "addons"])

    def test_toggles_match_the_tv(self):
        """<summary>A toggle row names the key OK toggles, and its on sense
        follows the row's selected condition.</summary>"""
        controls = settings_controls()
        for _, r in rows():
            if r["kind"] != "toggle":
                continue
            c = controls[r["id"]][1]
            builtins = [(o.text or "").strip() for o in c.findall("onclick")]
            selected = (c.findtext("selected") or "").strip()
            if r["store"] == "bool":
                self.assertIn("Skin.ToggleSetting(%s)" % r["key"], builtins, r["id"])
            else:
                self.assertIn("Skin.SetString(%s,1)" % r["key"], builtins, r["id"])
                self.assertIn("Skin.Reset(%s)" % r["key"], builtins, r["id"])
            self.assertIn(r["key"], selected, r["id"])
            # a bool is on when set unless negated; for a string the ! negates
            # IsEmpty, so "!String.IsEmpty" is on while the string is set
            on_when_set = (not selected.startswith("!") if r["store"] == "bool"
                           else selected.startswith("!String.IsEmpty"))
            self.assertEqual(r["shown_on_when_set"], on_when_set, r["id"])

    def test_cycles_offer_exactly_the_tv_values(self):
        """<summary>A cycle row offers every value the TV's chain can set on
        its key and nothing else, each with a label.</summary>"""
        controls = settings_controls()
        for _, r in rows():
            if r["kind"] != "cycle":
                continue
            c = controls[r["id"]][1]
            tv = set()
            for o in c.findall("onclick"):
                text = (o.text or "").strip()
                m = re.fullmatch(r"Skin\.SetString\(%s,(.*)\)" % re.escape(r["key"]), text)
                if m:
                    tv.add(m.group(1))
                elif text == "Skin.Reset(%s)" % r["key"]:
                    tv.add("")
            values = [v["value"] for v in r["values"]]
            self.assertEqual(len(values), len(set(values)), r["id"])
            self.assertEqual(set(values), tv, r["id"])
            for v in r["values"]:
                self.assertTrue(v["label"], "%s value %r has no label" % (r["id"], v["value"]))

    def test_values_and_keys_are_safe_in_a_builtin(self):
        """<summary>No key or offered value could break out of a builtin.</summary>"""
        for _, r in rows():
            if "key" in r:
                self.assertRegex(r["key"], r"^[A-Za-z0-9_]+$", r["id"])
            for v in r.get("values", []):
                self.assertIsNone(UNSAFE.search(v["value"]), "%s value %r" % (r["id"], v["value"]))

    def test_command_channels_are_not_settings(self):
        """<summary>No toggle, cycle or text row writes a _command or _run
        channel as its value; those fire only as a toggle's also_on or also_off.</summary>"""
        for _, r in rows():
            if r["kind"] in ("toggle", "cycle", "text"):
                self.assertFalse(r["key"].endswith(("_command", "_run")), r["id"])

    def test_actions_are_only_the_agreed_three(self):
        """<summary>Back Up Now, Export Lists and Test Connection, and nothing else.</summary>"""
        self.assertEqual({r["id"] for _, r in rows() if r["kind"] == "action"}, AGREED_ACTIONS)

    def test_radarr_key_is_write_only(self):
        """<summary>The Radarr key is the one secret row and carries no value.</summary>"""
        secrets = [r for _, r in rows() if r["kind"] == "secret"]
        self.assertEqual([r["id"] for r in secrets], ["7401"])
        self.assertNotIn("key", secrets[0])
        self.assertNotIn("values", secrets[0])

    def test_profile_rows_are_hidden(self):
        """<summary>The Kids and Adult rows are hidden, and no row anywhere
        touches a profile mode key.</summary>"""
        kinds = {r["id"]: r["kind"] for _, r in rows()}
        for cid in PROFILE_ROWS:
            self.assertEqual(kinds[cid], "hidden", cid)
        self.assertNotIn("profile_mode", json.dumps(load_map()))

    def test_no_tokens_in_the_map(self):
        """<summary>Neither the phone token nor any settings token is named.</summary>"""
        text = json.dumps(load_map())
        for word in ("phone_token", "settings_token", "web_token"):
            self.assertNotIn(word, text)

    def test_shown_rows_have_words(self):
        """<summary>Every row the page shows has a label and help text.</summary>"""
        for _, r in rows():
            if r["kind"] == "hidden":
                continue
            self.assertTrue(r["label"], r["id"])
            self.assertTrue(r["help"], r["id"])
            self.assertNotIn("$LOCALIZE", r["label"] + r["help"], r["id"])

    def test_tv_rows_give_a_reason(self):
        """<summary>A row left to the TV says why.</summary>"""
        for _, r in rows():
            if r["kind"] in ("tv", "hidden"):
                self.assertTrue(r.get("reason"), r["id"])


if __name__ == "__main__":
    unittest.main()
