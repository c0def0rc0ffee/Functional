#!/usr/bin/env python3
"""
<summary>
Tests for roadmap item 51, the About page in Skin Settings, written from the
spec alone: the eleventh page button 7011, the read only page group, its four
headed blocks and their rows, the AboutAddon variables, the helper answer
channel, the help and preview wiring, the settings map staying at ten pages,
the hidden About window staying, and strings 32205 to 32214.
</summary>
<remarks>
No Kodi is needed. The skin's XML is parsed with ElementTree, strings.po and
service.py are read as text, and settings_map.json is parsed as JSON. Paths
are built from this file's own location. Written from the spec before the
feature was built. Exits non zero when a test fails.

Usage:
    python3 tests/test_about_spec.py
</remarks>
"""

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
SERVICE = os.path.join(SKIN, "service.py")

# <summary>The exact visible condition of the About page group.</summary>
PAGE_VISIBLE = "String.IsEqual(Skin.String(settings_category),about)"
# <summary>The condition every page button's onfocus carries.</summary>
FOCUS_CONDITION = "!Skin.HasSetting(settings_reload)"
# <summary>Control types the read only page must not contain.</summary>
FOCUSABLE = {"button", "radiobutton", "list", "panel", "edit", "slider"}
# <summary>The four section headings by string id.</summary>
HEADINGS = {"32207": "SKIN AND BOX", "32208": "ADD-ONS",
            "32209": "HOW IT IS SET UP", "32210": "HEALTH"}
# <summary>The eight add-ons in the order the page lists them: id and variable name.</summary>
ADDONS = [
    ("repository.functional", "AboutAddonRepository"),
    ("service.engage", "AboutAddonEngage"),
    ("script.jellystat", "AboutAddonJellyStat"),
    ("service.jellyrate", "AboutAddonJellyRate"),
    ("plugin.video.jellyfin", "AboutAddonJellyfin"),
    ("resource.images.studios.white", "AboutAddonStudios"),
    ("script.cu.lrclyrics", "AboutAddonLyrics"),
    ("script.module.pil", "AboutAddonPillow"),
]
# <summary>The ten existing pages in the order of tests/test_settings_map.py.</summary>
TEN_PAGES = ["overall", "themes", "mainmenu", "home", "background", "media",
             "lists", "video", "radarr", "addons"]


def parse(name):
    """
    <summary>Parses one file of the skin's xml folder.</summary>
    <param name="name">The file name.</param>
    <returns>The XML root.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def read(path):
    """
    <summary>Reads a text file.</summary>
    <param name="path">The absolute path.</param>
    <returns>The text.</returns>
    """
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def all_xml_roots():
    """
    <summary>Every XML file of the skin's xml folder, parsed.</summary>
    <returns>A list of roots.</returns>
    """
    return [parse(n) for n in sorted(os.listdir(XML)) if n.endswith(".xml")]


def variable(name):
    """
    <summary>A named variable from any of the skin's XML files.</summary>
    <param name="name">The variable name.</param>
    <returns>The element, or None when it is not defined.</returns>
    """
    for root in all_xml_roots():
        for var in root.iter("variable"):
            if var.get("name") == name:
                return var
    return None


def expression(root, name):
    """
    <summary>The text of a named expression.</summary>
    <param name="root">An XML root.</param>
    <param name="name">The expression name.</param>
    <returns>The text, or None when it is not defined.</returns>
    """
    for exp in root.iter("expression"):
        if exp.get("name") == name:
            return (exp.text or "").strip()
    return None


def page_list():
    """
    <summary>The page list grouplist 7000 of SkinSettings.xml.</summary>
    <returns>The element, or None.</returns>
    """
    for c in parse("SkinSettings.xml").iter("control"):
        if c.get("id") == "7000":
            return c
    return None


def button(cid):
    """
    <summary>A control of SkinSettings.xml by id.</summary>
    <param name="cid">The id as text.</param>
    <returns>The first such element, or None.</returns>
    """
    for c in parse("SkinSettings.xml").iter("control"):
        if c.get("id") == cid:
            return c
    return None


def page_groups():
    """
    <summary>Every control whose visible is exactly the About page condition.</summary>
    <returns>A list of elements.</returns>
    """
    return [c for c in parse("SkinSettings.xml").iter("control")
            if (c.findtext("visible") or "").strip() == PAGE_VISIBLE]


def page_group():
    """
    <summary>The About page group.</summary>
    <returns>The element, or None when there is not one.</returns>
    """
    found = page_groups()
    return found[0] if found else None


def params(include):
    """
    <summary>The params of one include use as a dict.</summary>
    <param name="include">An include element.</param>
    <returns>Param name to value, taken from the value attribute or the text.</returns>
    """
    out = {}
    for p in include.findall("param"):
        out[p.get("name")] = p.get("value") if p.get("value") is not None else (p.text or "").strip()
    return out


def sections():
    """
    <summary>The AboutInfoRow uses in the page group, by the heading before them.</summary>
    <returns>A dict of heading string id to a list of param dicts, in document order.</returns>
    """
    group = page_group()
    out = {k: [] for k in HEADINGS}
    if group is None:
        return out
    current = None
    for el in group.iter():
        if el.tag == "control" and el.get("type") == "label":
            text = (el.findtext("label") or "").strip()
            if text in HEADINGS:
                current = text
        elif el.tag == "include" and el.get("content") == "AboutInfoRow" and current:
            out[current].append(params(el))
    return out


def po_strings():
    """
    <summary>strings.po as a dict.</summary>
    <returns>Numeric id as text to msgid.</returns>
    """
    text = read(PO)
    return {m.group(1): m.group(2) for m in
            re.finditer(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"', text)}


class AboutSpec(unittest.TestCase):
    """<summary>One test per stated requirement of the About page spec.</summary>"""

    # ---- 1. page list ----

    def test_1_button_7011_is_last_child_after_7009(self):
        """<summary>Button 7011 is the last child of grouplist 7000, directly after 7009.</summary>"""
        kids = [c.get("id") for c in page_list().findall("control")]
        self.assertIn("7011", kids)
        self.assertEqual(kids[-1], "7011")
        self.assertEqual(kids[-2], "7009")

    def test_1_button_7011_label_is_bare_string_32205(self):
        """<summary>The label of 7011 is the bare string id 32205.</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        self.assertEqual(b.get("type"), "button")
        self.assertEqual((b.findtext("label") or "").strip(), "32205")

    def test_1_onfocus_sets_category_with_the_shared_condition(self):
        """<summary>7011's onfocus carries !Skin.HasSetting(settings_reload) and sets the category to about.</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        hits = [e for e in b.findall("onfocus")
                if (e.text or "").strip() == "Skin.SetString(settings_category,about)"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].get("condition"), FOCUS_CONDITION)

    def test_1_onclick_sets_category_to_about(self):
        """<summary>7011 has an onclick that runs Skin.SetString(settings_category,about).</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        self.assertIn("Skin.SetString(settings_category,about)",
                      [(e.text or "").strip() for e in b.findall("onclick")])

    def test_1_no_onright_on_7011(self):
        """<summary>7011 has no onright, the page having nothing to focus.</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        self.assertEqual(b.findall("onright"), [])

    def test_1_eleven_page_buttons_all_51_high(self):
        """<summary>Grouplist 7000 holds eleven buttons, every one 51 high.</summary>"""
        buttons = [c for c in page_list().findall("control") if c.get("type") == "button"]
        self.assertEqual(len(buttons), 11)
        self.assertEqual([(b.findtext("height") or "").strip() for b in buttons], ["51"] * 11)

    def test_1_list_is_608_high_with_gap_4(self):
        """<summary>The list stays 608 high with an item gap of 4, which eleven 51 high buttons fit.</summary>"""
        lst = page_list()
        self.assertEqual((lst.findtext("height") or "").strip(), "608")
        self.assertEqual((lst.findtext("itemgap") or "").strip(), "4")

    # ---- 2. the page ----

    def test_2_exactly_one_page_group_with_exact_visible(self):
        """<summary>One group has exactly the About visible condition.</summary>"""
        found = page_groups()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("type"), "group")

    def test_2_page_holds_no_focusable_control(self):
        """<summary>Inside the page group there is no button, radiobutton, list, panel, edit or slider.</summary>"""
        group = page_group()
        self.assertIsNotNone(group)
        bad = [c.get("type") for c in group.iter("control") if c.get("type") in FOCUSABLE]
        self.assertEqual(bad, [])

    def test_2_row_include_holds_no_focusable_control(self):
        """<summary>The AboutInfoRow include the page uses holds no focusable control either.</summary>"""
        defs = [i for i in parse("Includes.xml").iter("include") if i.get("name") == "AboutInfoRow"]
        self.assertEqual(len(defs), 1)
        bad = [c.get("type") for c in defs[0].iter("control") if c.get("type") in FOCUSABLE]
        self.assertEqual(bad, [])

    def test_2_title_is_label_with_string_32205(self):
        """<summary>The page title is a label control with the bare string id 32205.</summary>"""
        group = page_group()
        self.assertIsNotNone(group)
        titles = [c for c in group.iter("control") if c.get("type") == "label"
                  and (c.findtext("label") or "").strip() == "32205"]
        self.assertGreaterEqual(len(titles), 1)

    # ---- 3. headings ----

    def test_3_four_headings_with_bare_string_ids(self):
        """<summary>Labels 32207 to 32210 each appear in the page group.</summary>"""
        group = page_group()
        self.assertIsNotNone(group)
        labels = [(c.findtext("label") or "").strip() for c in group.iter("control")
                  if c.get("type") == "label"]
        for sid in HEADINGS:
            self.assertEqual(labels.count(sid), 1, sid)

    # ---- 4. rows ----

    def test_4_row_include_defined_with_key_value_and_position(self):
        """<summary>AboutInfoRow is defined once in Includes.xml with key, value and a third param.</summary>"""
        defs = [i for i in parse("Includes.xml").iter("include") if i.get("name") == "AboutInfoRow"]
        self.assertEqual(len(defs), 1)
        names = [p.get("name") for p in defs[0].findall("param")]
        self.assertIn("key", names)
        self.assertIn("value", names)
        self.assertGreaterEqual(len(names), 3)

    def test_4_every_row_key_is_localize_and_value_is_info_or_var(self):
        """<summary>Each row's key is a $LOCALIZE string and its value an $INFO or $VAR.</summary>"""
        total = 0
        for rows in sections().values():
            for p in rows:
                total += 1
                self.assertTrue(p.get("key", "").startswith("$LOCALIZE["), p)
                self.assertRegex(p.get("value", ""), r"^\$(INFO|VAR)\[", p)
                self.assertGreaterEqual(len(p), 3, p)
        self.assertGreater(total, 0)

    def test_4_skin_and_box_has_the_nine_values(self):
        """<summary>SKIN AND BOX shows at least the nine named values.</summary>"""
        values = " ".join(p.get("value", "") for p in sections()["32207"])
        for label in ("System.AddonVersion(skin.functional)", "System.BuildVersion",
                      "System.OSVersionInfo", "System.FriendlyName",
                      "System.ScreenResolution", "AboutMemoryLabel", "System.Uptime",
                      "System.ProfileName", "System.Language"):
            self.assertIn(label, values)
        self.assertGreaterEqual(len(sections()["32207"]), 9)

    def test_4_addons_eight_rows_in_order(self):
        """<summary>ADD-ONS has exactly eight rows, each an AboutAddon variable, in the given order.</summary>"""
        values = [p.get("value", "") for p in sections()["32208"]]
        self.assertEqual(values, ["$VAR[%s]" % name for _, name in ADDONS])

    def test_4_each_addon_variable_has_three_values_in_order(self):
        """<summary>Each AboutAddon variable has three values: enabled, switched off, not installed.</summary>"""
        for addon, name in ADDONS:
            var = variable(name)
            self.assertIsNotNone(var, name)
            vals = var.findall("value")
            self.assertEqual(len(vals), 3, name)
            self.assertEqual(vals[0].get("condition"),
                             "System.HasAddon(%s) + System.AddonIsEnabled(%s)" % (addon, addon), name)
            self.assertEqual((vals[0].text or "").strip(), "v$INFO[System.AddonVersion(%s)]" % addon, name)
            self.assertEqual(vals[1].get("condition"), "System.HasAddon(%s)" % addon, name)
            self.assertEqual((vals[1].text or "").strip(), "$LOCALIZE[32211]", name)
            self.assertIsNone(vals[2].get("condition"), name)
            self.assertEqual((vals[2].text or "").strip(), "$LOCALIZE[32212]", name)

    def test_4_setup_rows_use_the_named_variables(self):
        """<summary>HOW IT IS SET UP reads Theme, Season, Colours, Accent and Background through their variables.</summary>"""
        values = [p.get("value", "") for p in sections()["32209"]]
        # Amended 13/12/2026 after the live check: ThemeLabel names the picked
        # season only, so the page has AboutSeasonLabel for the one showing.
        for var in ("LookLabel", "AboutSeasonLabel", "ColourThemeLabel", "AccentColorLabel", "BgModeLabel"):
            self.assertIn("$VAR[%s]" % var, values)

    def test_4_setup_has_five_about_setup_rows_each_defined(self):
        """<summary>Five further rows read through variables whose names start with AboutSetup, and each is defined.</summary>"""
        used = []
        for p in sections()["32209"]:
            m = re.fullmatch(r"\$VAR\[(AboutSetup\w*)\]", p.get("value", ""))
            if m:
                used.append(m.group(1))
        self.assertGreaterEqual(len(set(used)), 5)
        for name in used:
            self.assertIsNotNone(variable(name), name)

    def test_4_health_rows(self):
        """<summary>HEALTH has the helper, backup and free space rows, and at least three library count rows.</summary>"""
        values = [p.get("value", "") for p in sections()["32210"]]
        self.assertIn("$VAR[AboutHelperLabel]", values)
        # Amended 13/12/2026 after the review: SettingsBackupLabel is a sentence
        # too long for the row, so the page has a short variable of its own.
        self.assertIn("$VAR[AboutBackupLabel]", values)
        # Amended 13/12/2026 after the user test: sizes go through variables
        # that show GB or TB once the helper answers, Kodi's figure until then.
        self.assertIn("$VAR[AboutDiskLabel]", values)
        for name, label in (("AboutDiskLabel", "System.FreeSpace"), ("AboutMemoryLabel", "System.FreeMemory")):
            vals = variable(name).findall("value")
            self.assertEqual((vals[-1].text or "").strip(), "$INFO[%s]" % label)
            self.assertIsNone(vals[-1].get("condition"))
            self.assertIn("About.Helper", vals[0].get("condition") or "")
        self.assertGreaterEqual(len(values), 6)

    # ---- 5. helper answer ----

    def test_5_7011_clears_property_then_sets_command_in_order(self):
        """<summary>7011's onfocus and onclick each run ClearProperty(About.Helper,home) then Skin.SetString(about_command,refresh).</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        for tag in ("onfocus", "onclick"):
            texts = [(e.text or "").strip() for e in b.findall(tag)]
            self.assertIn("ClearProperty(About.Helper,home)", texts, tag)
            self.assertIn("Skin.SetString(about_command,refresh)", texts, tag)
            self.assertLess(texts.index("ClearProperty(About.Helper,home)"),
                            texts.index("Skin.SetString(about_command,refresh)"), tag)

    def test_5_service_takes_the_about_command_and_sets_the_properties(self):
        """<summary>service.py takes about_command and sets About.Helper to ok and About.Since.</summary>"""
        text = read(SERVICE)
        self.assertIn('self._take_command("about_command")', text)
        self.assertIn("About.Helper", text)
        self.assertIn("About.Since", text)
        self.assertRegex(text, r"""['"]refresh['"]""")

    def test_5_helper_label_variable_has_two_values(self):
        """<summary>AboutHelperLabel has a Running value with the since time, then a Not answering fallback.</summary>"""
        var = variable("AboutHelperLabel")
        self.assertIsNotNone(var)
        vals = var.findall("value")
        self.assertEqual(len(vals), 2)
        self.assertEqual(vals[0].get("condition"),
                         "!String.IsEmpty(Window(home).Property(About.Helper))")
        first = (vals[0].text or "")
        self.assertIn("$LOCALIZE[32213]", first)
        self.assertIn("$INFO[Window(home).Property(About.Since)]", first)
        self.assertIsNone(vals[1].get("condition"))
        self.assertEqual((vals[1].text or "").strip(), "$LOCALIZE[32214]")

    def test_5_channel_name_ends_in_command(self):
        """<summary>The channel is named about_command, so the settings backup skips it.</summary>"""
        b = button("7011")
        self.assertIsNotNone(b)
        used = " ".join((e.text or "") for e in b.iter() if e.tag in ("onfocus", "onclick"))
        self.assertRegex(used, r"Skin\.SetString\((\w+_command),refresh\)")

    # ---- 6. help and preview ----

    def test_6_help_entry_for_7011(self):
        """<summary>SettingsHelp has the 7011 value with $LOCALIZE[32206], and settings_help_shown names 7011.</summary>"""
        root = parse("Includes_SettingsHelp.xml")
        hits = [v for v in root.iter("value")
                if v.get("condition") == "Control.HasFocus(7011)"]
        self.assertEqual(len(hits), 1)
        self.assertEqual((hits[0].text or "").strip(), "$LOCALIZE[32206]")
        self.assertIn("Control.HasFocus(7011)", expression(root, "settings_help_shown") or "")

    def test_6_7011_is_in_no_preview_expression(self):
        """
        <summary>No expression of Includes_SettingsPreview.xml mentions 7011.</summary>
        <remarks>
        The spec first put 7011 in settings_preview_none. The preview map
        holds settings rows only, and tests/test_settings_preview.py fails on
        any other id, so the spec was amended on 13/12/2026: like the other
        ten page buttons, 7011 is in no preview expression at all.
        </remarks>
        """
        root = parse("Includes_SettingsPreview.xml")
        others = [e.get("name") for e in root.iter("expression") if "7011" in (e.text or "")]
        self.assertEqual(others, [])
        for name in ("settings_preview_shown", "settings_preview_image"):
            self.assertIsNotNone(expression(root, name), name)

    # ---- 7. settings map ----

    def test_7_map_has_no_about_page_and_keeps_ten_in_order(self):
        """<summary>settings_map.json has no about page and the ten pages in their order.</summary>"""
        with open(MAP, encoding="utf-8") as handle:
            keys = [p["key"] for p in json.load(handle)["pages"]]
        self.assertNotIn("about", keys)
        self.assertEqual(keys, TEN_PAGES)

    # ---- 8. hidden page stays ----

    def test_8_hidden_about_window_still_exists(self):
        """<summary>Custom_1152_About.xml still exists.</summary>"""
        self.assertTrue(os.path.isfile(os.path.join(XML, "Custom_1152_About.xml")))

    def test_8_control_7900_opens_it_on_the_fifth_click(self):
        """<summary>Control 7900 still runs ActivateWindow(1152) when about_taps is 4.</summary>"""
        b = button("7900")
        self.assertIsNotNone(b)
        hits = [e for e in b.findall("onclick") if (e.text or "").strip() == "ActivateWindow(1152)"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].get("condition"), "String.IsEqual(Skin.String(about_taps),4)")

    def test_8_about_taps_still_reset_on_load(self):
        """<summary>Skin.Reset(about_taps) is still an onload of SkinSettings.xml.</summary>"""
        loads = [(e.text or "").strip() for e in parse("SkinSettings.xml").findall("onload")]
        self.assertIn("Skin.Reset(about_taps)", loads)

    # ---- 9. strings ----

    def test_9_strings_32205_to_32214_exist_with_given_msgids(self):
        """<summary>Strings 32205 to 32214 exist, and the ones the spec quotes have those msgids.</summary>"""
        po = po_strings()
        for n in range(32205, 32215):
            self.assertIn(str(n), po)
        self.assertEqual(po.get("32205"), "About")
        self.assertEqual(po.get("32207"), "SKIN AND BOX")
        self.assertEqual(po.get("32208"), "ADD-ONS")
        self.assertEqual(po.get("32209"), "HOW IT IS SET UP")
        self.assertEqual(po.get("32210"), "HEALTH")
        self.assertEqual(po.get("32211"), "Switched off")
        self.assertEqual(po.get("32212"), "Not installed")
        self.assertEqual(po.get("32213"), "Running")
        self.assertEqual(po.get("32214"), "Not answering")

    def test_9_help_text_says_the_page_changes_nothing(self):
        """<summary>String 32206 is help text that mentions the page changes nothing.</summary>"""
        text = po_strings().get("32206", "")
        self.assertIn("changes nothing", text.lower())


class AboutBehaviour(unittest.TestCase):
    """
    <summary>What the review of 13/12/2026 found the text searches above could not prove.</summary>
    <remarks>
    update_about_command is taken out of service.py by its source and run
    against a stand in helper, so no Kodi module is needed.
    </remarks>
    """

    def _run(self, command):
        """
        <summary>Runs update_about_command once on a stand in helper.</summary>
        <param name="command">What the about_command channel hands over.</param>
        <returns>(the channel keys asked for, the home properties set, in order).</returns>
        """
        import ast
        import textwrap
        tree = ast.parse(read(SERVICE))
        node = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name == "update_about_command")
        source = textwrap.dedent(ast.get_source_segment(read(SERVICE), node))
        asked, props = [], []
        size = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_about_size")
        labels = {"System.FreeMemory": "53116MB", "System.FreeSpace": "1178970 MB Free"}
        space = {"_set_home_property": lambda key, value: props.append((key, value)), "re": re,
                 "xbmc": type("Xbmc", (), {"getInfoLabel": staticmethod(labels.get)})}
        exec(ast.get_source_segment(read(SERVICE), size), space)
        self.size = space["_about_size"]
        exec(source, space)

        class Helper:
            """<summary>A helper with a start time and a command channel that records its callers.</summary>"""
            _about_since = "13/12/2026 10:00"

            def _take_command(self, key):
                """
                <summary>Hands over the test's command.</summary>
                <param name="key">The channel asked for.</param>
                <returns>The command.</returns>
                """
                asked.append(key)
                return command

        space["update_about_command"](Helper())
        return asked, props

    def test_refresh_sets_since_then_helper(self):
        """<summary>A refresh sets About.Since first and About.Helper last, so Running never shows without its time.</summary>"""
        asked, props = self._run("refresh")
        self.assertEqual(asked, ["about_command"])
        self.assertEqual(props, [("About.Since", "13/12/2026 10:00"), ("About.Memory", "51.9 GB"),
                                 ("About.Disk", "1.12 TB"), ("About.Helper", "ok")])

    def test_sizes(self):
        """<summary>_about_size gives MB, GB or TB, and nothing for text with no number.</summary>"""
        self._run("")
        self.assertEqual([self.size(t) for t in ("512MB", "1024MB", "2048 MB Free", "", "none", None)],
                         ["512 MB", "1.0 GB", "2.0 GB", "", "", ""])

    def test_nothing_is_set_without_a_refresh(self):
        """<summary>With no command, or another one, no property is touched.</summary>"""
        for command in ("", "other"):
            self.assertEqual(self._run(command)[1], [], command)

    def test_the_ticker_runs_it(self):
        """<summary>helper.update_about_command is an entry of a tuple or list in service.py, not just a word in it.</summary>"""
        self.assertRegex(read(SERVICE), r"(?m)^\s+helper\.update_about_command,\s*$")

    def test_no_value_can_rest_hidden(self):
        """
        <summary>AboutInfoRow has no Conditional animation, and its two value labels split on the wait param.</summary>
        <remarks>A Conditional fade from 0 rests at 0 while its condition is false, which hid every value in the first build.</remarks>
        """
        inc = next(i for i in parse("Includes.xml").iter("include") if i.get("name") == "AboutInfoRow")
        self.assertEqual([a.text for a in inc.iter("animation") if (a.text or "").strip() == "Conditional"], [])
        values = [c for c in inc.iter("control") if (c.findtext("label") or "").strip() == "$PARAM[value]"]
        self.assertEqual(sorted((c.findtext("visible") or "").strip() for c in values),
                         sorted(["![$PARAM[wait]]", "[$PARAM[wait]]"]))
        late = next(c for c in values if (c.findtext("visible") or "").strip() == "[$PARAM[wait]]")
        fades = late.findall("animation")
        self.assertEqual([(a.text or "").strip() for a in fades], ["Visible"])
        self.assertEqual(fades[0].get("delay"), "1500")
        self.assertIn("!Skin.HasSetting(reduce_motion)", fades[0].get("condition") or "")
        now = next(c for c in values if c is not late)
        self.assertEqual(now.findall("animation"), [])

    def test_the_helper_row_waits_on_the_answer(self):
        """<summary>The Helper row, and only it, passes wait as "About.Helper is empty".</summary>"""
        rows = [params(i) for i in page_group().iter("include") if i.get("content") == "AboutInfoRow"]
        waiting = [r for r in rows if "wait" in r]
        self.assertEqual([r.get("value") for r in waiting], ["$VAR[AboutHelperLabel]"])
        self.assertEqual(waiting[0]["wait"], "String.IsEmpty(Window(home).Property(About.Helper))")


if __name__ == "__main__":
    unittest.main()
