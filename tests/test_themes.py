#!/usr/bin/env python3
"""
<summary>
Tests for THEMES: the Themes page's Theme, Font and Text
Size rows (LOOK-PAGE), the font sets build_fonts.py makes from Default, and
the helper that turns the rows into Kodi's font set (LOOK-FONT), and the
selector behind the focused list item (LOOK-SELECTOR).
</summary>
<remarks>
No Kodi is needed. The XML and Font.xml are read as files; service.py is
loaded with the Kodi stubs the other tests use, and its Kodi calls are
replaced per test. What Comic looks like at ten feet is the live check's
job. Exits non zero when a test fails.

Usage:
    python3 tests/test_themes.py
</remarks>
"""

import os
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
sys.path.insert(0, ROOT)
import build_fonts  # noqa: E402

FAMILIES = ("noto", "comic")
SIZES = ("smaller", "normal", "larger", "largest")


def root(file_name):
    """
    <summary>The parsed root of one skin XML file.</summary>
    <param name="file_name">File in the xml folder.</param>
    <returns>The root element.</returns>
    """
    return ET.parse(os.path.join(XML, file_name)).getroot()


def control(cid):
    """
    <summary>One control of SkinSettings.xml by id.</summary>
    <param name="cid">The control id as a string.</param>
    <returns>The control element.</returns>
    """
    for el in root("SkinSettings.xml").iter("control"):
        if el.get("id") == cid:
            return el
    raise AssertionError("no control " + cid)


def cycle(cid, key):
    """
    <summary>The values one cycling row walks through, starting from empty.</summary>
    <param name="cid">The row's id.</param>
    <param name="key">The Skin.String it cycles.</param>
    <returns>The values in order, "" first, ending before the walk is back at "".</returns>
    """
    steps = {}
    for click in control(cid).findall("onclick"):
        cond, act = click.get("condition"), click.text
        start = "" if cond == "String.IsEmpty(Skin.String(%s))" % key else cond.split(",")[1].rstrip(")")
        steps[start] = "" if act == "Skin.Reset(%s)" % key else act.split(",")[1].rstrip(")")
    walk, value = [""], steps[""]
    while value != "":
        walk.append(value)
        value = steps[value]
    return walk


def service_module():
    """
    <summary>service.py with the Kodi stubs in place, loaded the way the other tests load it.</summary>
    <returns>The service module.</returns>
    """
    sys.path.insert(0, HERE)
    import test_lists_api as T  # installs the Kodi stubs, imports service
    return T.service


class FontSets(unittest.TestCase):
    """<summary>Eight font sets, each defining every name Default does, Default untouched.</summary>"""

    def test_font_xml_is_current(self):
        """<summary>build_fonts.py --check finds Font.xml up to date.</summary>"""
        out = subprocess.run([sys.executable, os.path.join(ROOT, "build_fonts.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_every_set_defines_every_name(self):
        """<summary>A missing name falls back silently to a small font in Kodi, so every set has Default's names in Default's order.</summary>"""
        sets = root("Font.xml").findall("fontset")
        names = [[f.find("name").text for f in s.findall("font")] for s in sets]
        self.assertEqual(len(sets), 8)
        for s, n in zip(sets, names):
            self.assertEqual(n, names[0], s.get("id"))

    def test_set_ids_match_the_helper(self):
        """<summary>The sets in Font.xml are exactly the ones service.py can ask for.</summary>"""
        ids = {s.get("id") for s in root("Font.xml").findall("fontset")}
        self.assertEqual(ids, service_module().FunctionalHelper._look_fontsets())

    def test_sizes_scale_from_default(self):
        """<summary>Each set's sizes are Default's times its factor, rounded; a CAPPED name stops at its cap and a Bangers heading is also fitted.</summary>"""
        sets = {s.get("id"): {f.find("name").text: (f.findtext("filename"), int(f.find("size").text)) for f in s.findall("font")}
                for s in root("Font.xml").findall("fontset")}
        for family in ("Noto", "Comic"):
            for size, factor in build_fonts.SIZES:
                sid = build_fonts.set_id(family, size)
                for name, (_, px) in sets["Default"].items():
                    filename, got = sets[sid][name]
                    scale = min(factor, build_fonts.CAPPED.get(name, factor))
                    if filename == build_fonts.COMIC_HEADING_FILE:
                        scale *= build_fonts.COMIC_HEADING_FIT
                    self.assertEqual(got, int(round(px * scale)), (sid, name))

    def test_heading_fit_matches_the_fonts(self):
        """<summary>COMIC_HEADING_FIT is Noto Sans' tallest glyph per em over Bangers', read from the head tables, where Kodi takes a label's baseline from.</summary>"""
        import struct

        def top_per_em(name):
            """<summary>yMax over unitsPerEm from a font's head table.</summary><param name="name">File in fonts/.</param><returns>The ratio.</returns>"""
            with open(os.path.join(SKIN, "fonts", name), "rb") as f:
                data = f.read()
            for i in range(struct.unpack(">H", data[4:6])[0]):
                tag, _, off, _ = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
                if tag == b"head":
                    upm = struct.unpack(">H", data[off + 18:off + 20])[0]
                    return struct.unpack(">h", data[off + 42:off + 44])[0] / upm
            self.fail("no head table in " + name)

        want = top_per_em("NotoSans-Regular.ttf") / top_per_em(build_fonts.COMIC_HEADING_FILE)
        self.assertAlmostEqual(build_fonts.COMIC_HEADING_FIT, want, places=6)

    def test_stats_column_uses_capped_fonts(self):
        """<summary>The Home stats column draws only the two capped fonts, which match font_reg and font_med in Default, so Off looks as before.</summary>"""
        with open(os.path.join(XML, "Includes_Home.xml"), encoding="utf-8") as f:
            text = f.read()
        a = text.index('<include name="HomeStatsColumn">')
        body = text[a:text.index("</include>", a)]
        import re
        self.assertEqual(set(re.findall(r"<font>(\w+)</font>", body)), set(build_fonts.CAPPED))
        default = {f.find("name").text: int(f.find("size").text) for f in root("Font.xml").findall("fontset")[0].findall("font")}
        self.assertEqual(default["font_stat"], default["font_reg"])
        self.assertEqual(default["font_stat_head"], default["font_med"])

    def test_comic_files(self):
        """<summary>Comic sets use Bangers for headings, Comic Neue for the rest, and keep Creepster; Noto sets keep Default's files.</summary>"""
        default = {f.find("name").text: f.find("filename").text for f in root("Font.xml").find("fontset").findall("font")}
        for s in root("Font.xml").findall("fontset"):
            for f in s.findall("font"):
                name, filename = f.find("name").text, f.find("filename").text
                if s.get("id").startswith("Comic") and name != "font_creepy" and not name.endswith("_sym"):
                    want = "Bangers-Regular.ttf" if name in build_fonts.COMIC_HEADINGS else "ComicNeue-Regular.ttf"
                    self.assertEqual(filename, want, (s.get("id"), name))
                else:
                    self.assertEqual(filename, default[name], (s.get("id"), name))

    def test_fonts_and_licences_ship(self):
        """<summary>Both comic fonts are in the skin with their licence files.</summary>"""
        for name in ("Bangers-Regular.ttf", "ComicNeue-Regular.ttf", "bangers_license.txt", "comicneue_license.txt"):
            self.assertTrue(os.path.isfile(os.path.join(SKIN, "fonts", name)), name)
        for name in ("bangers_license.txt", "comicneue_license.txt"):
            with open(os.path.join(SKIN, "fonts", name), encoding="utf-8") as f:
                self.assertIn("SIL Open Font License, Version 1.1", f.read())


class Resolver(unittest.TestCase):
    """<summary>A row wins over the theme unless it is Theme's Choice.</summary>"""

    def setUp(self):
        """<summary>The helper class.</summary>"""
        self.H = service_module().FunctionalHelper

    def test_off_and_empty_is_default(self):
        """<summary>Theme Off with every row on Theme's Choice is Default, today's look.</summary>"""
        self.assertEqual(self.H._look_fontset("", "", ""), "Default")

    def test_comic_book_defaults(self):
        """<summary>Comic Book alone gives Comic at Normal.</summary>"""
        self.assertEqual(self.H._look_fontset("comic", "", ""), "Comic_Normal")

    def test_rows_override_the_theme(self):
        """<summary>Each row overrides its part of the theme on its own.</summary>"""
        self.assertEqual(self.H._look_fontset("comic", "noto", ""), "Default")
        self.assertEqual(self.H._look_fontset("comic", "", "largest"), "Comic_Largest")
        self.assertEqual(self.H._look_fontset("", "comic", "smaller"), "Comic_Smaller")
        self.assertEqual(self.H._look_fontset("", "", "larger"), "Noto_Larger")

    def test_unknown_values_fall_back(self):
        """<summary>An unknown theme counts as Off and an unknown row value as Theme's Choice.</summary>"""
        self.assertEqual(self.H._look_fontset("zebra", "wingdings", "huge"), "Default")
        self.assertEqual(self.H._look_fontset("comic", "wingdings", "huge"), "Comic_Normal")


class Rows(unittest.TestCase):
    """<summary>The Themes page's rows offer exactly what the helper reads.</summary>"""

    def test_theme_cycle(self):
        """<summary>7244 cycles Off and every theme the helper knows.</summary>"""
        H = service_module().FunctionalHelper
        self.assertEqual(cycle("7244", "look"), [""] + sorted(k for k in H.LOOKS if k))

    def test_font_cycle(self):
        """<summary>7245 cycles Theme's Choice, Noto Sans and Comic.</summary>"""
        self.assertEqual(cycle("7245", "look_font"), [""] + list(FAMILIES))
        self.assertEqual(set(FAMILIES), set(service_module().FunctionalHelper.LOOK_FONTS))

    def test_size_cycle(self):
        """<summary>7246 cycles Theme's Choice and the four sizes, smallest first.</summary>"""
        self.assertEqual(cycle("7246", "look_size"), [""] + list(SIZES))
        self.assertEqual(set(SIZES), set(service_module().FunctionalHelper.LOOK_SIZES))

    def test_labels_name_every_value(self):
        """<summary>Each row's label variable has a value per stored value and one fallback.</summary>"""
        variables = {v.get("name"): v for v in root("Includes.xml").iter("variable")}
        for var, key, values in (("LookLabel", "look", ("comic",)),
                                 ("LookFontLabel", "look_font", FAMILIES),
                                 ("LookSizeLabel", "look_size", SIZES)):
            # Theme's Choice shows what it gives in brackets: a line for the
            # Comic Book theme where it differs, then the Off fallback.
            got = [(v.get("condition"), v.text) for v in variables[var].findall("value")]
            conds = [c for c, _ in got if var == "LookLabel" or c != "String.IsEqual(Skin.String(look),comic)"]
            self.assertEqual(conds[:-1], ["String.IsEqual(Skin.String(%s),%s)" % (key, x) for x in values], var)
            self.assertIsNone(conds[-1], var)
            if var != "LookLabel":
                self.assertTrue(got[-1][1].startswith("$LOCALIZE[32102] ("), var)

    def test_page_button_and_help(self):
        """<summary>Page button 7010 opens the themes page, which exists, and every new control has help.</summary>"""
        self.assertIn("Skin.SetString(settings_category,themes)", [c.text for c in control("7010").findall("onclick")])
        groups = [g for g in root("SkinSettings.xml").iter("control")
                  if (g.findtext("visible") or "") == "String.IsEqual(Skin.String(settings_category),themes)"]
        self.assertEqual(len(groups), 1)
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            help_xml = f.read()
        for cid in ("7010", "7244", "7245", "7246"):
            self.assertIn('<value condition="Control.HasFocus(%s)">' % cid, help_xml)

    def test_ten_page_buttons_fit(self):
        """<summary>Eleven page buttons (About since ABOUT-PAGE-51) and their gaps fit the 608 high page list.</summary>"""
        plist = control("7000")
        buttons = plist.findall("control")
        total = sum(int(b.findtext("height")) for b in buttons) + int(plist.findtext("itemgap")) * (len(buttons) - 1)
        self.assertEqual(len(buttons), 11)
        self.assertLessEqual(total, int(plist.findtext("height")))


class FontWriter(unittest.TestCase):
    """<summary>_theme_font sets Kodi's font set only when it is safe, only when it differs, and not again too soon.</summary>"""

    def setUp(self):
        """<summary>A helper with every guard settled: live long enough, nothing confirmed.</summary>"""
        self.service = service_module()
        self.h = object.__new__(self.service.FunctionalHelper)
        self.h._theme_live_since = self.service.time.monotonic() - 1000.0
        self.calls = []
        self.conds = []
        self.current = "Default"
        self.reply_ok = True

    def rpc(self, method, params=None):
        """
        <summary>The stubbed JSON-RPC.</summary>
        <param name="method">Method.</param>
        <param name="params">Params.</param>
        <returns>A reply in Kodi's shape, None for a failed read.</returns>
        """
        self.calls.append((method, params))
        if method == "Settings.GetSettingValue":
            return None if self.current is None else {"result": {"value": self.current}}
        return {"result": True} if self.reply_ok else {"error": {"code": -32602}}

    def run_writer(self, want, busy=False):
        """
        <summary>Run _theme_font once against the stubbed Kodi.</summary>
        <param name="want">The set asked for.</param>
        <param name="busy">What the guard condition reads.</param>
        <returns>The methods called, in order.</returns>
        """
        saved = (self.service._jsonrpc, self.service.xbmc.getCondVisibility)
        try:
            self.service._jsonrpc = self.rpc
            self.service.xbmc.getCondVisibility = lambda cond: self.conds.append(cond) or busy
            del self.calls[:]
            self.h._theme_font(want)
        finally:
            self.service._jsonrpc, self.service.xbmc.getCondVisibility = saved
        return [c[0] for c in self.calls]

    def test_sets_a_different_set(self):
        """<summary>Comic_Normal asked, Default in force: one write of Comic_Normal.</summary>"""
        self.run_writer("Comic_Normal")
        self.assertIn(("Settings.SetSettingValue", {"setting": "lookandfeel.font", "value": "Comic_Normal"}), self.calls)

    def test_leaves_a_matching_set(self):
        """<summary>Already in force: read only.</summary>"""
        self.current = "Comic_Normal"
        self.assertEqual(self.run_writer("Comic_Normal"), ["Settings.GetSettingValue"])

    def test_guard_names_every_busy_state(self):
        """<summary>Playing, a dialog, Skin Settings and the start up window each hold the write.</summary>"""
        self.assertEqual(self.run_writer("Comic_Normal", busy=True), ["Settings.GetSettingValue"])
        guard = self.conds[-1]
        for part in ("Player.HasMedia", "System.HasModalDialog", "Window.IsActive(skinsettings)", "Window.IsActive(startup)"):
            self.assertIn(part, guard)

    def test_foreign_set_kept_for_default(self):
        """<summary>A set somebody picked in Kodi's own settings is left be while the rows ask for Default.</summary>"""
        self.current = "Arial"
        self.assertEqual(self.run_writer("Default"), ["Settings.GetSettingValue"])

    def test_back_to_default_from_ours(self):
        """<summary>From one of our own sets, Default is written back.</summary>"""
        self.current = "Noto_Larger"
        self.run_writer("Default")
        self.assertIn(("Settings.SetSettingValue", {"setting": "lookandfeel.font", "value": "Default"}), self.calls)

    def test_waits_until_live_long_enough(self):
        """<summary>Another skin live (None) or live for less than THEME_LIVE_SETTLE: nothing at all, not even a read.</summary>"""
        self.h._theme_live_since = None
        self.assertEqual(self.run_writer("Comic_Normal"), [])
        self.h._theme_live_since = self.service.time.monotonic()
        self.assertEqual(self.run_writer("Comic_Normal"), [])

    def test_confirmed_set_is_not_read_again_soon(self):
        """<summary>Once a match is confirmed, the setting is not read again inside THEME_LOOK_EVERY.</summary>"""
        self.current = "Comic_Normal"
        self.run_writer("Comic_Normal")
        self.assertEqual(self.run_writer("Comic_Normal"), [])
        self.h._theme_font_at -= self.service.FunctionalHelper.THEME_LOOK_EVERY + 1
        self.assertEqual(self.run_writer("Comic_Normal"), ["Settings.GetSettingValue"])

    def test_a_write_clears_the_confirmation(self):
        """<summary>After a write the set counts as unconfirmed, so the next round reads it back.</summary>"""
        self.h._theme_font_ok = "Comic_Normal"
        self.h._theme_font_at = 0.0
        self.run_writer("Comic_Normal")
        self.assertIsNone(self.h._theme_font_ok)

    def test_failed_read_writes_nothing(self):
        """<summary>No answer from Kodi: no write, tried again later.</summary>"""
        self.current = None
        self.assertEqual(self.run_writer("Comic_Normal"), ["Settings.GetSettingValue"])

    def test_failed_write_is_logged(self):
        """<summary>Kodi refusing the set is logged as a warning and not taken as done.</summary>"""
        self.reply_ok = False
        logged = []
        saved = self.service._dlog
        try:
            self.service._dlog = lambda msg, level=None: logged.append((msg, level))
            self.run_writer("Comic_Normal")
        finally:
            self.service._dlog = saved
        self.assertTrue(any("failed" in m and lv == self.service.xbmc.LOGWARNING for m, lv in logged), logged)
        self.assertIsNone(self.h._theme_font_ok)


class LookUpdate(unittest.TestCase):
    """<summary>_look_update reads the theme rows, publishes look_name and asks _theme_skintheme and _theme_font for the right texture theme and set.</summary>"""

    def run_update(self, strings):
        """
        <summary>Run _look_update against stubbed skin strings.</summary>
        <param name="strings">Skin.String values by name; missing ones read empty.</param>
        <returns>The look_name published and the set asked for.</returns>
        """
        service = service_module()
        h = object.__new__(service.FunctionalHelper)
        props, asked = {}, []
        h._theme_prop = lambda key, value: props.__setitem__(key, value)
        h._theme_font = asked.append
        h._theme_skintheme = lambda name: asked.append("skin:" + name)
        h._theme_colours = lambda colours: None
        saved = service.xbmc.getInfoLabel
        try:
            service.xbmc.getInfoLabel = lambda label: strings.get(label[len("Skin.String("):-1], "") if label.startswith("Skin.String(") else ""
            h._look_update("SKINDEFAULT")
        finally:
            service.xbmc.getInfoLabel = saved
        return props.get("look_name"), asked

    def test_off(self):
        """<summary>Nothing set: look_name empty, Default and SKINDEFAULT asked.</summary>"""
        self.assertEqual(self.run_update({}), ("", ["skin:SKINDEFAULT", "Default"]))

    def test_comic_with_each_row(self):
        """<summary>Font and Text Size go to the right arguments.</summary>"""
        self.assertEqual(self.run_update({"look": "comic"}), ("comic", ["skin:burst", "Comic_Normal"]))
        self.assertEqual(self.run_update({"look": "comic", "look_size": "smaller"}), ("comic", ["skin:burst", "Comic_Smaller"]))
        self.assertEqual(self.run_update({"look": "comic", "look_font": "noto", "look_size": "largest", "look_sel_sub": "planes"}),
                         ("comic", ["skin:planes", "Noto_Largest"]))

    def test_only_sub_menu_moves_the_texture_theme(self):
        """<summary>LOOK-SPLIT: the gallery, list and main menu rows never change the buttons' texture theme.</summary>"""
        for key in ("look_selector", "look_sel_list", "look_sel_main"):
            self.assertEqual(self.run_update({"look": "comic", key: "planes"})[1][0], "skin:burst", key)

    def test_unknown_theme_publishes_off(self):
        """<summary>A theme the helper does not know publishes as Off.</summary>"""
        self.assertEqual(self.run_update({"look": "zebra"}), ("", ["skin:SKINDEFAULT", "Default"]))

    def test_update_theme_calls_it(self):
        """<summary>update_theme hands its colours to _look_update, which tries the texture theme, then the colours, then the font set.</summary>"""
        with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("    def update_theme(self):"):text.index("    def _theme_intro_check(")]
        self.assertIn("self._look_update(colours, picks)", body)
        self.assertNotIn("self._theme_colours(", body)
        look = text[text.index("    def _look_update(self, colours, picks=()):"):text.index("    def _theme_font(self, fontset):")]
        self.assertLess(look.index("self._theme_skintheme("), look.index("self._theme_colours(colours)"))
        self.assertLess(look.index("self._theme_colours(colours)"), look.index("self._theme_font("))


class Styles(unittest.TestCase):
    """<summary>Bold is kept where Default has it, except on Bangers, which is heavy already.</summary>"""

    def test_styles(self):
        """<summary>Every set's style per name: Default's, or none for a Bangers heading.</summary>"""
        sets = root("Font.xml").findall("fontset")
        default = {f.find("name").text: f.findtext("style") for f in sets[0].findall("font")}
        self.assertTrue(any(default.values()), "Default should have bold names")
        for s in sets:
            for f in s.findall("font"):
                name = f.find("name").text
                want = None if (s.get("id").startswith("Comic") and name in build_fonts.COMIC_HEADINGS) else default[name]
                self.assertEqual(f.findtext("style"), want, (s.get("id"), name))

    def test_known_sizes(self):
        """<summary>Spot checks against hand worked sizes, so a factor changed in both places is caught.</summary>"""
        sizes = {s.get("id"): {f.find("name").text: int(f.find("size").text) for f in s.findall("font")}
                 for s in root("Font.xml").findall("fontset")}
        self.assertEqual(sizes["Default"]["font_reg"], 26)
        self.assertEqual(sizes["Noto_Smaller"]["font_reg"], 22)
        self.assertEqual(sizes["Comic_Larger"]["font_reg"], 30)
        self.assertEqual(sizes["Comic_Largest"]["font_huge"], 72)
        self.assertEqual(sizes["Comic_Normal"]["font_big"], 34)
        self.assertEqual(sizes["Noto_Largest"]["font_stat"], 30)
        self.assertEqual(sizes["Comic_Largest"]["font_stat_head"], 37)


class Symbols(unittest.TestCase):
    """<summary>LOOK-SYMBOLS: labels that can show a symbol the comic fonts lack use a _sym font, which stays Noto Sans in every set.</summary>"""

    SYMS = "★←→↑↓◄►↔≈"

    def test_sym_fonts_stay_noto(self):
        """<summary>Every _sym name is Noto Sans in all eight sets.</summary>"""
        for s in root("Font.xml").findall("fontset"):
            syms = [f for f in s.findall("font") if f.find("name").text.endswith("_sym")]
            self.assertEqual(len(syms), 5, s.get("id"))
            for f in syms:
                self.assertEqual(f.find("filename").text, "NotoSans-Regular.ttf", (s.get("id"), f.find("name").text))

    def test_symbol_labels_use_sym_fonts(self):
        """<summary>Every control whose label, or a variable or string it shows, holds a missing symbol names a _sym font.</summary>"""
        import glob
        import re
        files = {p: open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(XML, "*.xml"))}
        with open(os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po"), encoding="utf-8") as f:
            po = f.read()
        sym_strings = {m.group(1) for m in re.finditer(r'msgctxt "#(\d+)"\nmsgid "([^"]*)"', po)
                       if any(s in m.group(2) for s in self.SYMS)}
        sym_vars = set()
        for t in files.values():
            for m in re.finditer(r'<variable name="([^"]+)">(.*?)</variable>', t, re.S):
                body = m.group(2)
                if any(s in body for s in self.SYMS) or any("$LOCALIZE[%s]" % i in body for i in sym_strings):
                    sym_vars.add(m.group(1))
        needles = ["$VAR[%s]" % v for v in sym_vars] + ["$LOCALIZE[%s]" % i for i in sym_strings] + list(self.SYMS)
        found = 0
        for path, t in files.items():
            for m in re.finditer(r'<control type="\w+"[^>]*>(?:(?!<control ).)*?</control>', t, re.S):
                blk = m.group(0)
                labels = re.findall(r"<label>([^<]*)</label>", blk)
                params = dict(re.findall(r'name="(\w+)" value="([^"]*)"', blk))
                if not any(n in l for l in labels + [params.get("label", "")] for n in needles):
                    continue
                found += 1
                font = re.search(r"<font>([^<]*)</font>", blk)
                font = params.get("font") if params.get("font") else (font.group(1) if font else "")
                where = (os.path.basename(path), t[:m.start()].count("\n") + 1, font)
                if font == "$PARAM[font]":
                    # inside an include: every call must pass a _sym font
                    name = re.findall(r'<include name="([^"]+)">', t[:m.start()])[-1]
                    calls = [c for tx in files.values()
                             for c in re.findall(r'<include content="%s">(.*?)</include>' % re.escape(name), tx, re.S)]
                    self.assertTrue(calls, where)
                    for c in calls:
                        self.assertRegex(c, r'name="font" value="\w+_sym"', where)
                    continue
                self.assertTrue(font.endswith("_sym"), where)
        self.assertGreaterEqual(found, 10)


class Selector(unittest.TestCase):
    """<summary>LOOK-SELECTOR: the Selector rows, the picture behind every focused list item, and Plain left as it was.</summary>"""

    PRESETS = ("burst", "hearts", "planes")

    @staticmethod
    def text(name):
        """
        <summary>One skin XML file as text.</summary>
        <param name="name">File in the xml folder.</param>
        <returns>Its text.</returns>
        """
        with open(os.path.join(XML, name), encoding="utf-8") as f:
            return f.read()

    def test_selector_cycle(self):
        """<summary>7247 cycles Theme's Choice, Plain, the three presets and Your Own Picture.</summary>"""
        self.assertEqual(cycle("7247", "look_selector"), ["", "plain"] + list(self.PRESETS) + ["own"])

    def test_label_names_every_value(self):
        """<summary>LookSelectorLabel has a value per stored value and a Theme's Choice fallback.</summary>"""
        var = next(v for v in root("Includes.xml").iter("variable") if v.get("name") == "LookSelectorLabel")
        got = [(v.get("condition"), v.text) for v in var.findall("value")]
        conds = [c for c, _ in got]
        self.assertEqual(conds[:-2], ["String.IsEqual(Skin.String(look_selector),%s)" % x
                                      for x in ("plain",) + self.PRESETS + ("own",)])
        # Theme's Choice in brackets: Comic Burst under Comic Book, Plain otherwise.
        self.assertEqual(got[-2], ("String.IsEqual(Skin.String(look),comic)", "$LOCALIZE[32102] ($LOCALIZE[32116])"))
        self.assertEqual(got[-1], (None, "$LOCALIZE[32102] ($LOCALIZE[32115])"))

    def test_picture_row(self):
        """<summary>7248 shows only for Your Own Picture, picks with the TV's browser, is TV only in the map, and both rows have help.</summary>"""
        c = control("7248")
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_sel_main),own) | String.IsEqual(Skin.String(look_selector),own) | String.IsEqual(Skin.String(look_sel_list),own) | String.IsEqual(Skin.String(look_sel_round),own)")
        self.assertIsNone(c.find("visible"))
        self.assertEqual(c.findtext("onclick"), "Skin.SetImage(look_selector_file)")
        import build_settings_map
        self.assertIn("7248", build_settings_map.TV_ONLY)
        help_xml = self.text("Includes_SettingsHelp.xml")
        for cid in ("7247", "7248"):
            self.assertIn('<value condition="Control.HasFocus(%s)">' % cid, help_xml)

    def test_preset_art_exists(self):
        """<summary>Every preset the list's texture variable names is a 160 square RGBA picture with no metadata. LOOK-SHAPE: posters and the Home menu no longer have one; theirs are the whole shapes.</summary>"""
        from PIL import Image
        variables = {v.get("name"): v for v in root("Includes.xml").iter("variable")}
        self.assertNotIn("GalleryPresetTexture", variables)
        self.assertNotIn("MainPresetTexture", variables)
        files = set()
        for kind, key in (("List", "look_sel_list"),):
            var = variables[kind + "PresetTexture"]
            got = [(v.get("condition"), v.text) for v in var.findall("value")]
            self.assertEqual(got, [("String.IsEqual(Skin.String(%s),hearts)" % key, "selector/hearts.png"),
                                   ("String.IsEqual(Skin.String(%s),planes)" % key, "selector/planes.png"),
                                   (None, "selector/burst.png")], kind)
            files |= {v for _, v in got}
        self.assertEqual(files, {"selector/%s.png" % p for p in self.PRESETS})
        for f in files:
            im = Image.open(os.path.join(SKIN, "media", f))
            self.assertEqual((im.size, im.mode, im.info), ((160, 160), "RGBA", {}), f)
            self.assertNotEqual(im.getextrema()[:3], ((255, 255),) * 3, "%s is plain white" % f)

    def test_expressions(self):
        """<summary>LOOK-SPLIT: per kind, Theme's Choice is Comic Burst under Comic Book only (the Flash on the main menu, so no preset there); own needs the one shared file; Plain is neither; the old shared names are gone.</summary>"""
        exps = {e.get("name"): e.text for e in root("Includes.xml").iter("expression")}
        for kind, key in (("Gallery", "look_selector"), ("List", "look_sel_list"), ("Main", "look_sel_main")):
            preset = exps[kind + "Preset"]
            for p in self.PRESETS:
                self.assertIn("String.IsEqual(Skin.String(%s),%s)" % (key, p), preset)
            self.assertNotIn("plain", preset)
            comic = "[String.IsEmpty(Skin.String(%s)) + String.IsEqual(Skin.String(look),comic)]" % key
            if kind == "Main":
                self.assertNotIn(comic, preset)
                self.assertEqual(exps["MainFlash"], "String.IsEqual(Skin.String(look_sel_main),flash) | " + comic)
                self.assertEqual(exps["MainGlow"], "String.IsEqual(Skin.String(look_sel_main),glow)")
            else:
                self.assertIn(comic, preset)
                self.assertEqual(exps[kind + "Picture"], "$EXP[%sPreset] | $EXP[%sOwn]" % (kind, kind))
            self.assertEqual(exps[kind + "Own"], "String.IsEqual(Skin.String(%s),own) + !String.IsEmpty(Skin.String(look_selector_file))" % key)
        for gone in ("SelectorPreset", "SelectorOwn", "SelectorPicture", "MenuFlashFlash", "MenuFlashGlow"):
            self.assertNotIn(gone, exps)
        import glob
        for path in glob.glob(os.path.join(XML, "*.xml")):
            text = open(path, encoding="utf-8").read()
            for gone in ("$EXP[SelectorPreset]", "$EXP[SelectorOwn]", "$EXP[SelectorPicture]", "MenuFlash", "look_menuflash", "SelectorPresetTexture"):
                self.assertNotIn(gone, text, (os.path.basename(path), gone))

    def test_every_accent_focus_has_a_selector(self):
        """<summary>Every focused layout's accent fill or frame has a SelectorBack in front of it and hides while a picture is on; on a thin list row (LOOK-BADGE) only while a preset is on.</summary>"""
        import glob
        import re
        done = 0
        for path in glob.glob(os.path.join(XML, "*.xml")):
            t = open(path, encoding="utf-8").read()
            # The tag needs an attribute, so the word in a comment is not taken for a layout.
            for m in re.finditer(r"<focusedlayout\s[^>]*>(.*?)</focusedlayout>", t, re.S):
                body = m.group(1)
                img = re.search(r'<control type="image">(.*?)</control>', body, re.S)
                if not img or not re.search(r'colordiffuse="\$VAR\[AccentColor\]"( border="4")?>(white|border)\.png<', img.group(1)):
                    continue
                where = (os.path.basename(path), t[:m.start()].count("\n") + 1)
                self.assertIn('<include content="SelectorBack">', body[:img.start()], where)
                vis = re.search(r"<visible>([^<]*)</visible>", img.group(1)).group(1)
                inc = re.findall(r'<include content="SelectorBack">(.*?)</include>', body[:img.start()])[-1]
                thin = 'name="own" value="false"' in inc
                hide = "!$EXP[ListPreset]" if thin else "!$EXP[GalleryPicture]"
                # LOOK-SPLIT: a list row draws the list's preset, a poster the gallery's.
                if thin:
                    self.assertIn('name="preset" value="$EXP[ListPreset]"', inc, where)
                    self.assertIn('name="texture" value="$VAR[ListPresetTexture]"', inc, where)
                else:
                    self.assertNotIn('name="preset"', inc, where)
                self.assertTrue(vis.endswith(hide), where)
                cond = re.search(r'name="visible" value="([^"]*)"', inc).group(1)
                self.assertIn(vis, (hide, "[%s] + %s" % (cond, hide)), where)
                if "border.png" in img.group(1):
                    geo = {k: int(re.search(r"<%s>(-?\d+)</%s>" % (k, k), img.group(1)).group(1)) for k in ("left", "top", "width", "height")}
                    got = {k: int(v) for k, v in re.findall(r'name="(left|top|width|height)" value="(-?\d+)"', inc)}
                    self.assertEqual(got, {"left": geo["left"] - 8, "top": geo["top"] - 8,
                                           "width": geo["width"] + 16, "height": geo["height"] + 16}, where)
                done += 1
        # LIBRARY-VIEWS: 52 with Poster and Plot, list 54 in MyVideoNav.xml.
        self.assertEqual(done, 52)

    def test_gallery(self):
        """<summary>GalleryFocusedBody draws a SelectorBack and hides both fills; every caller passes sel_w and sel_h 16 larger.</summary>"""
        import re
        t = self.text("Includes.xml")
        s = t.index('<include name="GalleryFocusedBody">')
        blk = t[s:t.index("</include>", t.index("</definition>", s))]
        self.assertEqual(blk.count('<include content="SelectorBack">'), 1)
        self.assertEqual(blk.count("+ !$EXP[GalleryPicture]</visible>"), 2)
        calls = re.findall(r'"tile_w" value="(\d+)"/>\s*<param name="bg_h" value="(\d+)"/>\s*'
                           r'<param name="sel_w" value="(\d+)"/>\s*<param name="sel_h" value="(\d+)"/>', self.text("MyVideoNav.xml"))
        self.assertEqual(len(calls), self.text("MyVideoNav.xml").count('<include content="GalleryFocusedBody">'))
        for w, h, sw, sh in calls:
            self.assertEqual((int(sw), int(sh)), (int(w) + 16, int(h) + 16))

    def test_back_include(self):
        """<summary>SelectorBack draws a preset only when no own picture applies, and the own picture stretched unless the row passes own false.</summary>"""
        t = self.text("Includes.xml")
        s = t.index('<include name="SelectorBack">')
        blk = t[s:t.index("</include>", s)]
        self.assertIn('<param name="preset" default="$EXP[GalleryPreset]"/>', blk)
        self.assertIn('<param name="texture" default="$VAR[ListPresetTexture]"/>', blk)
        self.assertIn('<texture border="$PARAM[border]">$PARAM[texture]</texture>', blk)
        # LOOK-SHAPE: the nine sliced preset is for list rows only.
        self.assertIn("<visible>[$PARAM[visible]] + [$PARAM[preset]] + ![$PARAM[shape]]</visible>", blk)
        self.assertIn('<param name="own" default="true"/>', blk)
        self.assertIn("<visible>[$PARAM[visible]] + [$PARAM[own]] + $EXP[GalleryOwn] + ![[$PARAM[big]] + String.IsEqual(Skin.String(look_gallerysel),big) + !String.IsEmpty(Skin.String(look_galleryshape))]</visible>", blk)
        self.assertIn("<aspectratio>stretch</aspectratio>", blk)


class Badge(unittest.TestCase):
    """<summary>LOOK-BADGE: Your Own Picture as a small badge at the start of a focused list row, Square or Round.</summary>"""

    def layouts(self):
        """
        <summary>Every focused layout with a SelectorBack, with whether it is a thin row.</summary>
        <returns>(file, line, body, thin) tuples.</returns>
        """
        import glob
        import re
        out = []
        for path in sorted(glob.glob(os.path.join(XML, "*.xml"))):
            t = open(path, encoding="utf-8").read()
            for m in re.finditer(r"<focusedlayout\s[^>]*>(.*?)</focusedlayout>", t, re.S):
                body = m.group(1)
                if 'content="SelectorBack"' in body:
                    out.append((os.path.basename(path), t[:m.start()].count("\n") + 1, body,
                                'name="own" value="false"' in body))
        return out

    def test_thin_rows_have_a_badge(self):
        """<summary>27 thin rows carry exactly one SelectorBadge after their fill and inside it, square, at least 34 pixels; posters and tiles carry none.</summary>"""
        import re
        thin = 0
        for name, line, body, is_thin in self.layouts():
            badges = re.findall(r'<include content="SelectorBadge">(.*?)</include>', body)
            if not is_thin:
                self.assertEqual(badges, [], (name, line))
                continue
            thin += 1
            self.assertEqual(len(badges), 1, (name, line))
            p = dict(re.findall(r'name="(\w+)" value="([^"]*)"', badges[0]))
            self.assertGreaterEqual(int(p["size"]), 34, (name, line))
            self.assertLessEqual(int(p["size"]), 56, (name, line))
            fill = body.index("!$EXP[ListPreset]</visible>")
            self.assertGreater(body.index('<include content="SelectorBadge">'), fill, (name, line))
        # LIBRARY-VIEWS: 27 with Poster and Plot, list 54 in MyVideoNav.xml.
        self.assertEqual(thin, 27)

    def test_moved_items_have_twins(self):
        """<summary>On a thin row every item that moves for the badge is a pair: as it was while the badge is off, and starting clear of the badge while it is on, both under the badge's own condition.</summary>"""
        import re
        for name, line, body, is_thin in self.layouts():
            if not is_thin:
                continue
            p = dict(re.findall(r'name="(\w+)" value="([^"]*)"', re.search(r'<include content="SelectorBadge">(.*?)</include>', body).group(1)))
            on = "$EXP[ListOwn]" if p["visible"] == "true" else "[$EXP[ListOwn] + %s]" % p["visible"]
            end = int(p["left"]) + int(p["size"])
            ctrls = re.findall(r'<control type="(?:image|label|textbox)">(.*?)</control>', body, re.S)
            offs = [c for c in ctrls if re.search(r"<visible>(\[.*\] \+ )?!%s</visible>" % re.escape(on), c)]
            ons = [c for c in ctrls if re.search(r"<visible>(\[.*\] \+ )?%s</visible>" % re.escape(on), c)]
            self.assertTrue(offs, (name, line))
            self.assertEqual(len(offs), len(ons), (name, line))
            for a, b in zip(offs, ons):
                la, lb = (int(re.search(r"<left>(-?\d+)</left>", x).group(1)) for x in (a, b))
                self.assertGreater(lb, la, (name, line))
                self.assertGreaterEqual(lb, end, (name, line))
                strip = lambda x: re.sub(r"<(left|width|visible)>[^<]*</\1>", "", x)
                self.assertEqual(strip(a), strip(b), (name, line))

    def test_include_and_art(self):
        """<summary>SelectorBadge cuts the picture with the square or round mask by look_badge and rings it in the text on accent colour; the four art files are 128 square.</summary>"""
        from PIL import Image
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="SelectorBadge">')
        blk = t[s:t.index("</include>", s)]
        for shape in ("square", "round"):
            self.assertIn('diffuse="selector/badge_%s.png">$INFO[Skin.String(look_selector_file)]' % shape, blk)
            self.assertIn('<texture colordiffuse="$VAR[AccentTextColor]">selector/badge_%s_ring.png</texture>' % shape, blk)
            for kind in ("", "_ring"):
                im = Image.open(os.path.join(SKIN, "media", "selector", "badge_%s%s.png" % (shape, kind)))
                self.assertEqual(im.size, (128, 128))
        self.assertEqual(blk.count("String.IsEqual(Skin.String(look_badge),round)</visible>"), 4)

    def test_row(self):
        """<summary>7249 shows only for Your Own Picture, cycles Square and Round, has help and no preview.</summary>"""
        c = control("7249")
        self.assertIsNone(c.find("visible"))
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_sel_list),own) | [String.IsEqual(Skin.String(look_sel_main),own) + [String.IsEqual(Skin.String(look_menusel),above) | String.IsEqual(Skin.String(look_menusel),below)]]")
        self.assertEqual([x.text for x in c.findall("onclick")], ["Skin.SetString(look_badge,round)", "Skin.Reset(look_badge)"])
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7249)">$LOCALIZE[32126]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7249) | ", f.read())


class MenuSelector(unittest.TestCase):
    """<summary>LOOK-MENU: Your Own Picture on the Home menu, drawn by two shadow rows that mirror the tile row.</summary>"""

    def menu(self):
        """
        <summary>The HomeMenu include's text.</summary>
        <returns>From its opening tag to its closing one.</returns>
        """
        with open(os.path.join(XML, "Includes_Home.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="HomeMenu">')
        return t[s:t.index("\t</include>", s)]

    def rows(self):
        """
        <summary>The four grouplists of HomeMenu, in drawing order: flash, back, tiles, front.</summary>
        <returns>Each grouplist's text up to its first slot.</returns>
        """
        import re
        return re.findall(r'<control type="grouplist"[^>]*>(.*?)<include content="HomeTile', self.menu(), re.S)

    def test_rows_mirror_the_tiles(self):
        """<summary>Flash row, back row, tiles, front row: the same slides, width, gap, alignment and slots, each shadow slot with its tile's n, id, width and when, and the shadow band centred on the tiles'.</summary>"""
        import re
        m = self.menu()
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertNotIn("<animation", m)
        for r in rows:
            self.assertIn("<include>HomeMenuSlides</include>", r)
            for tag in ("<left>0</left>", "<width>1920</width>", "<itemgap>20</itemgap>", "<orientation>horizontal</orientation>", "<align>center</align>"):
                self.assertIn(tag, r)
        top = lambda r: int(re.search(r"<top>(\d+)</top>", r).group(1))
        height = lambda r: int(re.search(r"<height>(\d+)</height>", r).group(1))
        for r in (rows[0], rows[1], rows[3]):
            self.assertEqual(top(r) + height(r) / 2, top(rows[2]) + height(rows[2]) / 2)
        key = lambda body: {k: v for k, v in re.findall(r'name="(\w+)" value="([^"]*)"', body) if k in ("n", "id", "width", "when")}
        tiles = [key(b) for b in re.findall(r'<include content="HomeTile">(.*?)</include>', m)]
        self.assertEqual(len(tiles), 24)
        for kind in ("Back", "Front"):
            self.assertEqual([key(b) for b in re.findall(r'<include content="HomeTileSelector%s">(.*?)</include>' % kind, m)], tiles)
        self.assertEqual([key(b) for b in re.findall(r'<include content="HomeTileFlash">(.*?)</include>', m)], tiles)
        self.assertLess(m.index("HomeTileFlash"), m.index("HomeTileSelectorBack"))
        self.assertLess(m.index("HomeTileSelectorBack"), m.index('<include content="HomeTile">'))
        self.assertGreater(m.index("HomeTileSelectorFront"), m.rindex('<include content="HomeTile">'))

    def test_rows_show_only_for_own(self):
        """<summary>The back row only for Picture Fill, the front only for the other three, both only with Your Own Picture.</summary>"""
        rows = self.rows()
        self.assertIn("<visible>$EXP[MainFlash] | $EXP[MainGlow] | $EXP[MainPreset]</visible>", rows[0])
        self.assertIn("<visible>$EXP[MainOwn] + String.IsEmpty(Skin.String(look_menusel))</visible>", rows[1])
        self.assertIn("<visible>$EXP[MainOwn] + !String.IsEmpty(Skin.String(look_menusel))</visible>", rows[3])

    def test_back_slot_draws_the_presets(self):
        """<summary>The back slot draws its own picture pieces only under Your Own Picture. LOOK-SHAPE: it no longer draws the presets, which are whole shapes in the flash slot.</summary>"""
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="HomeTileSelectorBack">')
        blk = t[s:t.index("\t</include>", s)]
        self.assertNotIn("MainPreset", blk)
        for part in ("<top>80</top>", "<width>$PARAM[width]</width>", "<height>120</height>",
                     "<visible>Control.HasFocus($PARAM[id]) + $EXP[MainOwn] + String.IsEmpty(Skin.String(look_menushape))</visible>",
                     '<param name="visible" value="Control.HasFocus($PARAM[id]) + $EXP[MainOwn]"/>'):
            self.assertIn(part, blk)

    def test_front_values_follow_the_width(self):
        """<summary>Big Picture is 1.5 times the tile (rounded to keep it centred) and centred; both badges are centred.</summary>"""
        import re
        for body in re.findall(r'<include content="HomeTileSelectorFront">(.*?)</include>', self.menu()):
            p = dict(re.findall(r'name="(\w+)" value="([^"]*)"', body))
            w = int(p.get("width", "220"))
            self.assertLessEqual(abs(int(p["big_width"]) - w * 1.5), 1, p)
            self.assertEqual(-2 * int(p["big_left"]), int(p["big_width"]) - w, p)
            self.assertEqual(int(p["badge_left"]), (w - 64) // 2, p)
            self.assertEqual(int(p["edge_left"]), (w - 48) // 2, p)

    def test_slot_includes(self):
        """<summary>Each slot shows on its tile's own condition; Big Picture has the picture, the accent outline and the label again; the three badges cover every menu position without overlap.</summary>"""
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        shown = "<visible>!String.IsEmpty(Window(home).Property(Tile.$PARAM[n].Kind)) + [$PARAM[when]]</visible>"
        for name in ("HomeTileSelectorBack", "HomeTileSelectorFront"):
            s = t.index('<include name="%s">' % name)
            blk = t[s:t.index("\t</include>", s)]
            self.assertIn(shown, blk)
        s = t.index('<include name="HomeTileSelectorFront">')
        blk = t[s:t.index("\t</include>", s)]
        big = "String.IsEqual(Skin.String(look_menusel),big)"
        self.assertEqual(blk.count(big + " + String.IsEmpty(Skin.String(look_menushape))</visible>"), 1)
        self.assertEqual(blk.count(big + " + String.IsEmpty(Skin.String(look_menushape)) + !String.IsEqual(Skin.String(look_menuborder),off)</visible>"), 1)
        self.assertEqual(blk.count(big + "</visible>"), 1)
        self.assertIn("selector_tile.png", blk)
        self.assertIn("<label>$INFO[Window(home).Property(Tile.$PARAM[n].Label)]</label>", blk)
        self.assertEqual(blk.count('<include content="SelectorBadge">'), 3)
        self.assertIn("look_menusel),above) + !$EXP[menu_top]", blk)
        self.assertIn("look_menusel),below) + !$EXP[menu_top] + !$EXP[menu_bottom]", blk)
        self.assertIn("[[String.IsEqual(Skin.String(look_menusel),above) + $EXP[menu_top]] | [String.IsEqual(Skin.String(look_menusel),below) + [$EXP[menu_top] | $EXP[menu_bottom]]]]", blk)

    def test_shape_values_follow_the_width(self):
        """<summary>LOOK-MENU-SHAPE: the 120 pixel Fill shape and the 180 pixel Big Picture shape are centred on the tile.</summary>"""
        import re
        m = self.menu()
        for kind, key, size in (("Back", "fill_left", 120), ("Front", "shape_left", 180)):
            bodies = re.findall(r'<include content="HomeTileSelector%s">(.*?)</include>' % kind, m)
            self.assertEqual(len(bodies), 24)
            for body in bodies:
                p = dict(re.findall(r'name="(\w+)" value="([^"]*)"', body))
                self.assertEqual(int(p[key]), (int(p.get("width", "220")) - size) // 2, p)

    def test_shapes(self):
        """<summary>Rectangle pictures only while the shape is empty; HomeShapedPicture cuts by look_menushape, Fill without a ring and Big Picture with one.</summary>"""
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        rect = "String.IsEmpty(Skin.String(look_menushape))</visible>"
        for name, count in (("HomeTileSelectorBack", 1), ("HomeTileSelectorFront", 1)):
            s = t.index('<include name="%s">' % name)
            blk = t[s:t.index("\t</include>", s)]
            self.assertEqual(blk.count(rect), count, name)
            self.assertEqual(blk.count('<include content="HomeShapedPicture">'), 1, name)
            self.assertEqual(blk.count('name="ring" value="!String.IsEqual(Skin.String(look_menuborder),off)"'), 1 if name.endswith("Front") else 0, name)
        s = t.index('<include name="HomeShapedPicture">')
        blk = t[s:t.index("\t</include>", s)]
        for shape in ("square", "round"):
            self.assertIn('diffuse="selector/badge_%s.png">$INFO[Skin.String(look_selector_file)]' % shape, blk)
            self.assertIn("selector/badge_%s_ring.png" % shape, blk)
            self.assertEqual(blk.count("String.IsEqual(Skin.String($PARAM[shape]),%s)</visible>" % shape), 2)
        self.assertIn('<param name="shape" default="look_menushape"/>', blk)
        self.assertEqual(blk.count("[$PARAM[ring]]"), 2)

    def test_flash(self):
        """<summary>LOOK-FLASH: each glow is the tile plus 24 a side, nine sliced at 32, accent coloured, pulsing unless Reduce Motion; the art is 96 square, full on the edge, clear in the middle and at the corners.</summary>"""
        import re
        from PIL import Image
        for body in re.findall(r'<include content="HomeTileFlash">(.*?)</include>', self.menu()):
            p = dict(re.findall(r'name="(\w+)" value="([^"]*)"', body))
            w = int(p.get("width", "220"))
            self.assertEqual(int(p["glow_width"]), w + 48, p)
            self.assertLessEqual(abs(int(p["flash_width"]) - w * 1.5), 1, p)
            self.assertEqual(-2 * int(p["flash_left"]), int(p["flash_width"]) - w, p)
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="HomeTileFlash">')
        blk = t[s:t.index("\t</include>", s)]
        for part in ("<left>-24</left>", "<top>56</top>", "<height>168</height>",
                     '<texture colordiffuse="$VAR[AccentColor]" border="32">selector/glow.png</texture>',
                     "<visible>Control.HasFocus($PARAM[id]) + $EXP[MainGlow]</visible>",
                     "<visible>Control.HasFocus($PARAM[id]) + $EXP[MainFlash]</visible>",
                     '<texture colordiffuse="$VAR[AccentColor]">selector/flash.png</texture>',
                     'tween="back" easing="out" condition="!Skin.HasSetting(reduce_motion)">Visible</animation>',
                     'pulse="true" condition="!Skin.HasSetting(reduce_motion)"',
                     'time="500" tween="sine"',
                     "<visible>!String.IsEmpty(Window(home).Property(Tile.$PARAM[n].Kind)) + [$PARAM[when]]</visible>"):
            self.assertIn(part, blk)
        im = Image.open(os.path.join(SKIN, "media", "selector", "glow.png")).convert("RGBA")
        self.assertEqual(im.size, (96, 96))
        self.assertGreater(im.getpixel((24, 48))[3], 230)
        self.assertEqual(im.getpixel((48, 48))[3], 0)
        self.assertEqual(im.getpixel((0, 0))[3], 0)
        self.assertEqual(im.getpixel((0, 48))[3], 0)
        import build_selector_art
        fl = Image.open(os.path.join(SKIN, "media", "selector", "flash.png")).convert("RGBA")
        self.assertEqual(fl.size, (build_selector_art.FLASH_W, build_selector_art.FLASH_H))
        self.assertEqual(fl.getpixel((330, 180)), (255, 255, 255, 255))
        self.assertEqual(fl.getpixel((0, 0))[3], 0)
        self.assertEqual(fl.getpixel((659, 359))[3], 0)

    def test_main_row(self):
        """<summary>LOOK-SPLIT: 7253, Main Menu Selector, always shows and cycles Theme's Choice, Plain, the presets, Flash, Glow and Your Own Picture; its label names each, with Theme's Choice the Flash under Comic Book; it has help and no preview.</summary>"""
        c = control("7253")
        self.assertIsNone(c.find("visible"))
        self.assertEqual(cycle("7253", "look_sel_main"), ["", "plain", "burst", "hearts", "planes", "flash", "glow", "own"])
        self.assertEqual(c.findtext("label"), "$LOCALIZE[32140] $VAR[LookMainSelLabel]")
        var = next(v for v in root("Includes.xml").iter("variable") if v.get("name") == "LookMainSelLabel")
        got = [(v.get("condition"), v.text) for v in var.findall("value")]
        self.assertEqual(got[-2], ("String.IsEqual(Skin.String(look),comic)", "$LOCALIZE[32102] ($LOCALIZE[32142])"))
        self.assertEqual(got[-1], (None, "$LOCALIZE[32102] ($LOCALIZE[32115])"))
        self.assertEqual(len(got), 9)
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7253)">$LOCALIZE[32141]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7253) | ", f.read())

    def test_sub_and_list_rows(self):
        """<summary>LOOK-SPLIT: 7254, Sub Menu Selector, cycles Plain and the presets only (a button has one focus picture); 7255, Library List Selector, adds Your Own Picture; both always show, with help and no preview.</summary>"""
        for cid, key, label, want, helpid in (
                ("7254", "look_sel_sub", "$LOCALIZE[32144] $VAR[LookSubSelLabel]", ["", "plain", "burst", "hearts", "planes"], "32147"),
                ("7255", "look_sel_list", "$LOCALIZE[32146] $VAR[LookListSelLabel]", ["", "plain", "burst", "hearts", "planes", "own"], "32148")):
            c = control(cid)
            self.assertIsNone(c.find("visible"), cid)
            self.assertEqual(cycle(cid, key), want, cid)
            self.assertEqual(c.findtext("label"), label, cid)
            with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
                self.assertIn('<value condition="Control.HasFocus(%s)">$LOCALIZE[%s]</value>' % (cid, helpid), f.read())
            with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
                self.assertIn("Control.HasFocus(%s) | " % cid, f.read())
        self.assertEqual(control("7247").findtext("label"), "$LOCALIZE[32114] $VAR[LookSelectorLabel]")

    def test_page_order(self):
        """<summary>LOOK-GROUP: two columns. Left: THEME (Theme, Font, Text Size) then SELECTORS (Main Menu, Sub Menu, Library Gallery, Library List). Right: YOUR OWN PICTURE with its hint and Selector Picture, HOME MENU PICTURE (Picture Style, Picture Shape, Border), BADGE (Badge Shape); ROUND-SELECTOR: Round Buttons ends SELECTORS and its Picture Style row ends the right column, with no heading or hint of its own for want of room. Every row links left and right across the columns, and no right column row hides.</summary>"""
        import xml.etree.ElementTree as ET
        page = next(g for g in ET.parse(os.path.join(XML, "SkinSettings.xml")).iter("control") if g.get("id") == "9012")
        cols = {g.get("id"): g for g in page.iter("control") if g.get("type") == "grouplist"}
        self.assertEqual(sorted(cols), ["7028", "7029"])
        ids = lambda g: [c.get("id") for c in g.findall("control")]
        self.assertEqual(ids(cols["7028"]), ["7075", "7244", "7245", "7246", "7076", "7253", "7254", "7247", "7255", "7354", "7079", "7083", "7249"])
        self.assertEqual(ids(cols["7029"]), ["7077", "7080", "7248", "7078", "7081", "7250", "7082", "7251", "7252", "7084", "7085", "7256", "7086", "7257", "7087", "7258", "7355"])
        self.assertEqual([control(i).findtext("label") for i in ("7076", "7077", "7078", "7079", "7080")],
                         ["32145", "32149", "32150", "32151", "32152"])
        self.assertEqual(cols["7029"].findtext("left"), "1160")
        self.assertEqual((cols["7028"].findtext("onright"), cols["7029"].findtext("onleft")), ("7029", "7028"))
        for c in cols["7028"].findall("control[@type='button']"):
            self.assertEqual((c.findtext("onleft"), c.findtext("onright")), ("7000", "7029"), c.get("id"))
            if c.get("id") == "7249":
                self.assertIsNone(c.find("visible"))
                self.assertIsNotNone(c.find("enable"))
        for c in cols["7029"].findall("control[@type='button']"):
            self.assertEqual((c.findtext("onleft"), c.findtext("onright")), ("7028", "7059"), c.get("id"))
            self.assertIsNone(c.find("visible"), c.get("id"))
            self.assertIsNotNone(c.find("enable"), c.get("id"))
        self.assertEqual(control("7080").findtext("visible"),
                         "!String.IsEqual(Skin.String(look_sel_main),own) + !String.IsEqual(Skin.String(look_selector),own) + !String.IsEqual(Skin.String(look_sel_list),own) + !String.IsEqual(Skin.String(look_sel_round),own)")
        self.assertEqual([control(i).findtext("left") for i in ("7058", "7059")], ["1132", "1852"])
        # Every greyed out case has a hint saying why, and each hint shows only while its row is greyed.
        self.assertEqual([control(i).findtext("label") for i in ("7081", "7082", "7083")], ["32153", "32154", "32155"])
        import itertools
        import re

        def holds(cond, state):
            """
            <summary>Evaluate a Kodi condition built from String.IsEqual and String.IsEmpty of Skin.Strings.</summary>
            <param name="cond">The condition.</param>
            <param name="state">Skin.String values by name.</param>
            <returns>Whether it holds.</returns>
            """
            py = re.sub(r"String\.IsEqual\(Skin\.String\((\w+)\),(\w+)\)", lambda m: repr(state.get(m.group(1), "") == m.group(2)), cond)
            py = re.sub(r"String\.IsEmpty\(Skin\.String\((\w+)\)\)", lambda m: repr(state.get(m.group(1), "") == ""), py)
            py = py.replace("[", "(").replace("]", ")").replace("!", " not ").replace("+", " and ").replace("|", " or ")
            return eval(py)

        hints = {"7080": ["7248"], "7081": ["7250"], "7082": ["7251", "7252"], "7085": ["7256", "7257", "7258"], "7086": ["7257", "7258"], "7087": ["7258"], "7083": ["7249"]}
        for main, gal, lst, rnd, menusel, gsel, gshape in itertools.product(("", "own"), ("", "own"), ("", "own"), ("", "own"), ("", "above", "below", "big"), ("", "big"), ("", "round")):
            state = {"look_sel_round": rnd, "look_sel_main": main, "look_selector": gal, "look_sel_list": lst, "look_menusel": menusel, "look_gallerysel": gsel, "look_galleryshape": gshape}
            shown = {h for h in hints if holds(control(h).findtext("visible"), state)}
            greyed = {r for rows in hints.values() for r in rows if not holds(control(r).findtext("enable"), state)}
            # At most one hint per section, never a hint over a usable row, and a greyed row always has a hint in its section or the column hint.
            for h in shown:
                self.assertTrue(all(r in greyed for r in hints[h]), (h, state))
            sections = ({"7080"}, {"7081", "7082"}, {"7085", "7086", "7087"}, {"7083"})
            for r in greyed:
                section = next(s for s in sections if any(r in hints[h] for h in s))
                self.assertTrue(section & shown or "7080" in shown, (r, state))

    def test_gallery_picture_style(self):
        """<summary>LOOK-GALLERY: 7256 cycles Border (empty) and Big Picture over look_gallerysel, greyed until Library Gallery is own, with help and no preview; under Big Picture SelectorBack's own picture zooms to 1.5 times about its centre and pops in on focus unless Reduce Motion, and the preset picture never zooms.</summary>"""
        c = control("7256")
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_selector),own)")
        self.assertEqual(cycle("7256", "look_gallerysel"), ["", "big"])
        self.assertEqual(c.findtext("label"), "$LOCALIZE[32127] $VAR[LookGallerySelLabel]")
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7256)">$LOCALIZE[32158]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7256) | ", f.read())
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="SelectorBack">')
        blk = t[s:t.index("\t</include>", s)]
        big = "String.IsEqual(Skin.String(look_gallerysel),big)"
        own = blk[blk.index("$INFO[Skin.String(look_selector_file)]"):]
        self.assertIn('<animation effect="zoom" end="150" center="auto" time="0" condition="[$PARAM[big]] + %s">Conditional</animation>' % big, own)
        self.assertIn('<animation effect="zoom" start="67" end="100" center="auto" time="250" tween="back" easing="out" condition="[$PARAM[big]] + %s + !Skin.HasSetting(reduce_motion)">Focus</animation>' % big, own)
        self.assertEqual(own.count("<animation"), 2)
        self.assertIn('<param name="big" default="false"/>', blk)
        # Only the library poster galleries have room for it.
        import glob
        import re
        users = []
        for path in glob.glob(os.path.join(XML, "*.xml")):
            for call in re.findall(r'<include content="SelectorBack">(.*?)</include>', open(path, encoding="utf-8").read()):
                if 'name="big"' in call:
                    users.append((os.path.basename(path), call))
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0][0], "Includes.xml")
        self.assertIn('<param name="sel_w"', t[t.index('<include name="GalleryFocusedBody">'):t.index('<include name="GalleryFocusedBody">') + 600])
        self.assertIn('<param name="big" value="true"/>', users[0][1])

    def test_gallery_picture_shape(self):
        """<summary>LOOK-GALLERY-SHAPE: 7257 cycles Rectangle, Square and Round over look_galleryshape, usable only with Big Picture; every gallery call passes a square centred on the border box, 1.5 times sel_h on the grid and sel_h across in Showcase and Fanart Strip; the shape group shows only with a shape and Big Picture, ringed, popping in on focus unless Reduce Motion.</summary>"""
        import re
        c = control("7257")
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_selector),own) + String.IsEqual(Skin.String(look_gallerysel),big)")
        self.assertEqual(cycle("7257", "look_galleryshape"), ["", "square", "round"])
        self.assertEqual(c.findtext("label"), "$LOCALIZE[32133] $VAR[LookGalleryShapeLabel]")
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7257)">$LOCALIZE[32160]</value>', f.read())
        nav = open(os.path.join(XML, "MyVideoNav.xml"), encoding="utf-8").read()
        calls = re.findall(r'<include content="GalleryFocusedBody">(.*?)</include>', nav, re.S)
        # LIBRARY-VIEWS: 12 with Showcase (list 52) and Fanart Strip (list 53).
        self.assertEqual(len(calls), 12)
        # LIBRARY-VIEWS: on the grid (panel 51) the square is 1.5 times sel_h;
        # in the two single row views it is sel_h across, since a wider one
        # would cover the posters either side (the comments at each call).
        views = [re.findall(r'<control type="(?:panel|list|fixedlist)" id="(\d+)"', nav[:m.start()])[-1]
                 for m in re.finditer(r'<include content="GalleryFocusedBody">', nav)]
        self.assertEqual(sorted(set(views)), ["51", "52", "53"])
        self.assertEqual((views.count("51"), views.count("52"), views.count("53")), (10, 1, 1))
        for view, call in zip(views, calls):
            p = {k: int(v) for k, v in re.findall(r'name="(\w+)" value="(-?\d+)"', call)}
            times = 1.5 if view == "51" else 1.0
            self.assertLessEqual(abs(p["sq_size"] - times * p["sel_h"]), 1.5, (view, p))
            self.assertLessEqual(abs(2 * (p["sq_left"] + 8) + p["sq_size"] - p["sel_w"]), 1, p)
            self.assertLessEqual(abs(2 * (p["sq_top"] + 8) + p["sq_size"] - p["sel_h"]), 1, p)
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="GalleryFocusedBody">')
        blk = t[s:t.index("\t</include>", s)]
        self.assertIn("<visible>$EXP[GalleryOwn] + String.IsEqual(Skin.String(look_gallerysel),big) + !String.IsEmpty(Skin.String(look_galleryshape))</visible>", blk)
        self.assertIn('<param name="ring" value="!String.IsEqual(Skin.String(look_galleryborder),off)"/><param name="shape" value="look_galleryshape"/>', blk)
        # LOOK-GALLERY-BORDER: 7258 turns the ring off, only with Square or Round.
        b = control("7258")
        self.assertEqual(b.findtext("enable"), c.findtext("enable") + " + !String.IsEmpty(Skin.String(look_galleryshape))")
        self.assertEqual(cycle("7258", "look_galleryborder"), ["", "off"])
        self.assertEqual(b.findtext("label"), "$LOCALIZE[32136] $VAR[LookGalleryBorderLabel]")
        self.assertIn('condition="!Skin.HasSetting(reduce_motion)">Focus</animation>', blk)

    def test_short_labels(self):
        """<summary>LOOK-GROUP: under the SELECTORS heading the rows drop the word Selector.</summary>"""
        with open(os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po"), encoding="utf-8") as f:
            po = f.read()
        import re
        got = {n: re.search(r'msgctxt "#%s"\nmsgid "([^"]*)"' % n, po).group(1) for n in ("32140", "32144", "32114", "32146", "32145")}
        self.assertEqual(got, {"32140": "Main Menu:", "32144": "Sub Menu:", "32114": "Library Gallery:", "32146": "Library List:", "32145": "SELECTORS"})

    def test_home_menu_badges_follow_the_main_menu(self):
        """<summary>LOOK-GROUP fix: the Home menu's three badge placements pass $EXP[MainOwn], so Badge Above and Below follow the Main Menu selector, while list rows keep the ListOwn default.</summary>"""
        import re
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="SelectorBadge">')
        blk = t[s:t.index("\t</include>", s)]
        self.assertIn('<param name="own" default="$EXP[ListOwn]"/>', blk)
        self.assertEqual(blk.count("+ [$PARAM[own]] +"), 4)
        self.assertNotIn("$EXP[ListOwn] +", blk)
        s = t.index('<include name="HomeTileSelectorFront">')
        front = t[s:t.index("\t</include>", s)]
        self.assertEqual(front.count('<include content="SelectorBadge"><param name="own" value="$EXP[MainOwn]"/>'), 3)
        import glob
        for path in glob.glob(os.path.join(XML, "*.xml")):
            if path.endswith("Includes.xml"):
                continue
            for call in re.findall(r'<include content="SelectorBadge">(.*?)</include>', open(path, encoding="utf-8").read()):
                self.assertNotIn('name="own"', call, path)

    def test_border_row(self):
        """<summary>LOOK-MENU-BORDER: 7252 shows with Picture Shape, cycles On and Off, has help and no preview.</summary>"""
        c = control("7252")
        self.assertEqual(c.findtext("enable"), control("7251").findtext("enable"))
        self.assertEqual([x.text for x in c.findall("onclick")], ["Skin.SetString(look_menuborder,off)", "Skin.Reset(look_menuborder)"])
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7252)">$LOCALIZE[32139]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7252) | ", f.read())

    def test_shape_row(self):
        """<summary>7251 shows for Your Own Picture with Picture Fill or Big Picture, cycles Rectangle, Square and Round, has help and no preview.</summary>"""
        c = control("7251")
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_sel_main),own) + [String.IsEmpty(Skin.String(look_menusel)) | String.IsEqual(Skin.String(look_menusel),big)]")
        self.assertEqual([x.text for x in c.findall("onclick")], ["Skin.SetString(look_menushape,square)", "Skin.SetString(look_menushape,round)", "Skin.Reset(look_menushape)"])
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7251)">$LOCALIZE[32135]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7251) | ", f.read())

    def test_row(self):
        """<summary>7250 shows only for Your Own Picture, cycles the four styles, has help and no preview.</summary>"""
        c = control("7250")
        self.assertEqual(c.findtext("enable"), "String.IsEqual(Skin.String(look_sel_main),own)")
        self.assertEqual([x.text for x in c.findall("onclick")], ["Skin.SetString(look_menusel,above)", "Skin.SetString(look_menusel,below)", "Skin.SetString(look_menusel,big)", "Skin.Reset(look_menusel)"])
        with open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8") as f:
            self.assertIn('<value condition="Control.HasFocus(7250)">$LOCALIZE[32132]</value>', f.read())
        with open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8") as f:
            self.assertIn("Control.HasFocus(7250) | ", f.read())


class Buttons(unittest.TestCase):
    """<summary>LOOK-SELECTOR on buttons: selector.png everywhere the accent focus fill was, swapped by a texture theme.</summary>"""

    def files(self):
        """
        <summary>Every skin XML file's text.</summary>
        <returns>A dict of file name to text.</returns>
        """
        import glob
        return {os.path.basename(p): open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(XML, "*.xml"))}

    def test_no_accent_fill_left(self):
        """<summary>No button keeps the old accent white.png focus; 508 use selector.png with SelectorDiffuse, border 20, or 16 on the six 36 pixel Home buttons.</summary>"""
        texts = "".join(self.files().values())
        self.assertNotIn('<texturefocus colordiffuse="$VAR[AccentColor]">white.png</texturefocus>', texts)
        self.assertEqual(texts.count('<texturefocus colordiffuse="$VAR[SelectorDiffuse]" border="20">selector.png</texturefocus>'), 502)  # ROUND-SELECTOR added rows 7354 and 7355; DECLUTTER-WEATHER added row 7353; ABOUT-PAGE-51 added page button 7011; ABOUT-CODE-52 removed the Colophon's Close button; HIDE-EMPTY-53 added row 7408; DECLUTTER-YEAR added row 7352
        self.assertEqual(self.files()["Includes_Home.xml"].count(
            '<texturefocus colordiffuse="$VAR[SelectorDiffuse]" border="16">selector.png</texturefocus>'), 6)
        self.assertEqual(texts.count("selector.png</texturefocus>"), 508)  # ROUND-SELECTOR added rows 7354 and 7355; DECLUTTER-WEATHER added row 7353; ABOUT-PAGE-51 added page button 7011; ABOUT-CODE-52 removed the Colophon's Close button; HIDE-EMPTY-53 added row 7408; DECLUTTER-YEAR added row 7352

    def test_border_fits_every_button(self):
        """<summary>Two borders always fit inside the button's height, so a preset's corners never overlap.</summary>"""
        import re
        for name, t in self.files().items():
            for m in re.finditer(r'<control type="\w+"[^>]*>(?:(?!<control ).)*?</control>', t, re.S):
                blk = m.group(0)
                b = re.search(r'border="(\d+)">selector\.png</texturefocus>', blk)
                h = re.search(r"<height>(\d+)</height>", blk)
                if b and h:
                    self.assertLessEqual(2 * int(b.group(1)), int(h.group(1)), (name, t[:m.start()].count("\n") + 1))

    def test_focused_text_follows_the_theme(self):
        """<summary>Every control focusing on selector.png takes SelectorTextColor, never the plain text on accent.</summary>"""
        import re
        for name, t in self.files().items():
            for m in re.finditer(r'<control type="\w+"[^>]*>(?:(?!<control ).)*?</control>', t, re.S):
                blk = m.group(0)
                if "selector.png" in blk and "<focusedcolor>" in blk:
                    self.assertNotIn("<focusedcolor>$VAR[AccentTextColor]</focusedcolor>", blk, name)

    def test_variables_name_the_themes(self):
        """<summary>SelectorDiffuse and SelectorTextColor switch on exactly the texture themes the helper writes, and fall back to the accent.</summary>"""
        H = service_module().FunctionalHelper
        want = " | ".join("String.IsEqual(Skin.CurrentTheme,%s)" % n for n in H.LOOK_SKINTHEMES)
        variables = {v.get("name"): [(x.get("condition"), x.text) for x in v.findall("value")] for v in root("Includes.xml").iter("variable")}
        self.assertEqual(variables["SelectorDiffuse"], [(want, "FFFFFFFF"), (None, "$VAR[AccentColor]")])
        self.assertEqual(variables["SelectorTextColor"], [(want, "FF141418"), (None, "$VAR[AccentTextColor]")])
        self.assertEqual(variables["SelectorListTextColor"],
                         [("$EXP[ListPreset]", "FF141418"), (None, "$VAR[AccentTextColor]")])

    def test_art_files(self):
        """<summary>selector.png is plain white and larger than the border; each texture theme exists and holds selector.png but not selector_tile.png, so the Home menu never follows the buttons (LOOK-SPLIT).</summary>"""
        from PIL import Image
        im = Image.open(os.path.join(SKIN, "media", "selector.png")).convert("RGBA")
        self.assertEqual(im.size, (64, 64))
        self.assertEqual(im.getextrema(), ((255, 255),) * 4)
        for name in service_module().FunctionalHelper.LOOK_SKINTHEMES:
            with open(os.path.join(SKIN, "media", name + ".xbt"), "rb") as f:
                data = f.read()
            self.assertTrue(data.startswith(b"XBTF"), name)
            self.assertIn(b"selector.png", data, name)
            self.assertNotIn(b"selector_tile.png", data, name)

    def test_home_tile(self):
        """<summary>LOOK-TILE: the Home menu tile focuses on selector_tile.png with SelectorTileDiffuse (the accent, clear under a preset, the Flash or a shaped Big Picture; LOOK-SPLIT) at border 20 and SelectorTileTextColor, and the plain picture is border.png's 4 pixel outline, so Plain draws as before.</summary>"""
        from PIL import Image
        t = self.files()["Includes.xml"]
        s = t.index('<include name="HomeTile">')
        blk = t[s:t.index("</include>", s)]
        self.assertIn('<texturefocus colordiffuse="$VAR[SelectorTileDiffuse]" border="20">selector_tile.png</texturefocus>', blk)
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<variable name="SelectorTileDiffuse">')
        var = t[s:t.index("</variable>", s)]
        self.assertIn('<value condition="$EXP[MainOwn] + String.IsEqual(Skin.String(look_menusel),big) + !String.IsEmpty(Skin.String(look_menushape))">00FFFFFF</value>', var)
        self.assertIn("<value>$VAR[AccentColor]</value>", var)
        self.assertIn('<value condition="$EXP[MainPreset] | $EXP[MainFlash]">00FFFFFF</value>', var)
        self.assertIn('<value condition="$EXP[MainOwn] + String.IsEqual(Skin.String(look_menuborder),off) + [String.IsEmpty(Skin.String(look_menusel)) | String.IsEqual(Skin.String(look_menusel),big)]">00FFFFFF</value>', var)
        self.assertIn("<focusedcolor>$VAR[SelectorTileTextColor]</focusedcolor>", blk)
        self.assertNotIn("border.png</texturefocus>", "".join(self.files().values()))
        variables = {v.get("name"): [(x.get("condition"), x.text) for x in v.findall("value")] for v in root("Includes.xml").iter("variable")}
        # LOOK-SHAPE: a preset is see through now, so its label stays white.
        self.assertEqual(variables["SelectorTileTextColor"], [
            ("$EXP[MainFlash]", "$VAR[AccentTextColor]"),
            (None, "white")])
        tile = Image.open(os.path.join(SKIN, "media", "selector_tile.png")).convert("RGBA")
        border = Image.open(os.path.join(SKIN, "media", "border.png")).convert("RGBA")
        self.assertEqual(tile.size, (64, 64))
        for img in (tile, border):
            w = img.size[0]
            row = [img.getpixel((x, w // 2))[3] for x in range(w)]
            self.assertEqual(row, [255] * 4 + [0] * (w - 8) + [255] * 4)
            self.assertEqual(img.getpixel((0, 0)), (255, 255, 255, 255))

    def test_resolver(self):
        """<summary>The row wins unless Theme's Choice; Comic Book means burst; Plain, own and unknown give SKINDEFAULT.</summary>"""
        H = service_module().FunctionalHelper
        self.assertEqual(H._look_skintheme("", ""), "SKINDEFAULT")
        self.assertEqual(H._look_skintheme("comic", ""), "burst")
        self.assertEqual(H._look_skintheme("comic", "plain"), "SKINDEFAULT")
        self.assertEqual(H._look_skintheme("comic", "own"), "SKINDEFAULT")
        self.assertEqual(H._look_skintheme("", "hearts"), "hearts")
        self.assertEqual(H._look_skintheme("comic", "planes"), "planes")
        self.assertEqual(H._look_skintheme("comic", "zebra"), "burst")
        self.assertEqual(H._look_skintheme("zebra", ""), "SKINDEFAULT")


class SkinWriter(FontWriter):
    """<summary>_theme_skintheme keeps to the font writer's rules for lookandfeel.skintheme.</summary>"""

    def setUp(self):
        """<summary>As FontWriter, with SKINDEFAULT in force.</summary>"""
        super().setUp()
        self.current = "SKINDEFAULT"

    def run_writer(self, want, busy=False):
        """
        <summary>Run _theme_skintheme once against the stubbed Kodi.</summary>
        <param name="want">The texture theme asked for.</param>
        <param name="busy">What the guard condition reads.</param>
        <returns>The methods called, in order.</returns>
        """
        saved = (self.service._jsonrpc, self.service.xbmc.getCondVisibility)
        try:
            self.service._jsonrpc = self.rpc
            self.service.xbmc.getCondVisibility = lambda cond: self.conds.append(cond) or busy
            del self.calls[:]
            self.result = self.h._theme_skintheme(want)
        finally:
            self.service._jsonrpc, self.service.xbmc.getCondVisibility = saved
        return [c[0] for c in self.calls]

    def test_sets_a_different_set(self):
        """<summary>burst asked, SKINDEFAULT in force: one write of burst, reported as written.</summary>"""
        self.run_writer("burst")
        self.assertIn(("Settings.SetSettingValue", {"setting": "lookandfeel.skintheme", "value": "burst"}), self.calls)
        self.assertIs(self.result, True)

    def test_leaves_a_matching_set(self):
        """<summary>Already in force: read only, not written.</summary>"""
        self.current = "burst"
        self.assertEqual(self.run_writer("burst"), ["Settings.GetSettingValue"])
        self.assertIs(self.result, False)

    def test_guard_names_every_busy_state(self):
        """<summary>Playing, a dialog, Skin Settings and the start up window each hold the write.</summary>"""
        self.assertEqual(self.run_writer("burst", busy=True), ["Settings.GetSettingValue"])
        for part in ("Player.HasMedia", "System.HasModalDialog", "Window.IsActive(skinsettings)", "Window.IsActive(startup)"):
            self.assertIn(part, self.conds[-1])

    def test_foreign_set_kept_for_default(self):
        """<summary>A texture theme somebody picked in Kodi's settings is left be while the rows ask for SKINDEFAULT.</summary>"""
        self.current = "Dark"
        self.assertEqual(self.run_writer("SKINDEFAULT"), ["Settings.GetSettingValue"])

    def test_back_to_default_from_ours(self):
        """<summary>From one of our presets, SKINDEFAULT is written back.</summary>"""
        self.current = "hearts"
        self.run_writer("SKINDEFAULT")
        self.assertIn(("Settings.SetSettingValue", {"setting": "lookandfeel.skintheme", "value": "SKINDEFAULT"}), self.calls)

    def test_waits_until_live_long_enough(self):
        """<summary>Not live long enough: nothing at all.</summary>"""
        self.h._theme_live_since = None
        self.assertEqual(self.run_writer("burst"), [])

    def test_confirmed_set_is_not_read_again_soon(self):
        """<summary>Once confirmed, not read again inside THEME_LOOK_EVERY.</summary>"""
        self.current = "burst"
        self.run_writer("burst")
        self.assertEqual(self.run_writer("burst"), [])
        self.h._theme_skin_at -= self.service.FunctionalHelper.THEME_LOOK_EVERY + 1
        self.assertEqual(self.run_writer("burst"), ["Settings.GetSettingValue"])

    def test_a_write_clears_the_confirmation(self):
        """<summary>After a write the theme counts as unconfirmed.</summary>"""
        self.h._theme_skin_ok = "burst"
        self.h._theme_skin_at = 0.0
        self.run_writer("burst")
        self.assertIsNone(self.h._theme_skin_ok)

    def test_failed_write_is_logged(self):
        """<summary>Kodi refusing the theme is logged as a warning and not taken as done.</summary>"""
        self.reply_ok = False
        logged = []
        saved = self.service._dlog
        try:
            self.service._dlog = lambda msg, level=None: logged.append((msg, level))
            self.run_writer("burst")
        finally:
            self.service._dlog = saved
        self.assertTrue(any("failed" in m and lv == self.service.xbmc.LOGWARNING for m, lv in logged), logged)
        self.assertIsNone(self.h._theme_skin_ok)


class ReloadGap(unittest.TestCase):
    """<summary>LOOK-RELOAD: the colour, font set and texture theme writers share one gap, and Kodi's copied names count as ours.</summary>"""

    def setUp(self):
        """<summary>A settled helper whose Kodi has the texture theme name burst copied into colours and font.</summary>"""
        self.service = service_module()
        self.h = object.__new__(self.service.FunctionalHelper)
        self.h._theme_live_since = self.service.time.monotonic() - 1000.0
        self.h._theme_colours_ok, self.h._theme_colours_at = None, 0.0
        self.values = {"lookandfeel.skintheme": "SKINDEFAULT", "lookandfeel.skincolors": "burst", "lookandfeel.font": "burst"}
        self.writes = []

    def rpc(self, method, params=None):
        """
        <summary>Stubbed JSON-RPC over self.values, recording writes.</summary>
        <param name="method">Method.</param>
        <param name="params">Params.</param>
        <returns>A reply in Kodi's shape.</returns>
        """
        if method == "Settings.GetSettingValue":
            return {"result": {"value": self.values[params["setting"]]}}
        self.writes.append((params["setting"], params["value"]))
        self.values[params["setting"]] = params["value"]
        return {"result": True}

    def run_calls(self, calls):
        """
        <summary>Run writer calls against the stubbed Kodi with nothing busy.</summary>
        <param name="calls">(method name, argument) pairs.</param>
        <returns>What each call returned.</returns>
        """
        saved = (self.service._jsonrpc, self.service.xbmc.getCondVisibility)
        try:
            self.service._jsonrpc = self.rpc
            self.service.xbmc.getCondVisibility = lambda cond: False
            return [getattr(self.h, name)(arg) for name, arg in calls]
        finally:
            self.service._jsonrpc, self.service.xbmc.getCondVisibility = saved

    def tick(self):
        """<summary>One round of the three writers in _look_update's order, Theme Off.</summary>"""
        self.run_calls([("_theme_skintheme", "SKINDEFAULT"), ("_theme_colours", "SKINDEFAULT"), ("_theme_font", "Default")])

    def test_one_write_per_gap_and_copied_names_put_right(self):
        """<summary>A round writes at most one setting; after the gap the next is put right; burst counts as ours for colours and font.</summary>"""
        H = self.service.FunctionalHelper
        self.tick()
        self.assertEqual(self.writes, [("lookandfeel.skincolors", "SKINDEFAULT")])
        self.tick()
        self.assertEqual(len(self.writes), 1, "a second write inside the gap")
        self.h._theme_reload_at -= H.THEME_RELOAD_GAP + 1
        self.h._theme_font_at = self.h._theme_colours_at = 0.0
        self.tick()
        self.assertEqual(self.writes, [("lookandfeel.skincolors", "SKINDEFAULT"), ("lookandfeel.font", "Default")])

    def test_skin_write_clears_confirmations(self):
        """<summary>A texture theme write drops the colour and font confirmations, so Kodi's copied names are read again on the next free round.</summary>"""
        self.h._theme_colours_ok = "christmas"
        self.h._theme_font_ok = "Comic_Normal"
        self.assertEqual(self.run_calls([("_theme_skintheme", "burst")]), [True])
        self.assertIsNone(self.h._theme_colours_ok)
        self.assertIsNone(self.h._theme_font_ok)

    def test_font_write_holds_colours(self):
        """<summary>The gap is set by the font writer too: a font write holds a colour write that is due.</summary>"""
        self.values["lookandfeel.skincolors"] = "christmas"
        self.assertEqual(self.run_calls([("_theme_font", "Comic_Normal"), ("_theme_colours", "SKINDEFAULT")]), [True, False])
        self.assertEqual(self.writes, [("lookandfeel.font", "Comic_Normal")])

    def test_gap_is_shared(self):
        """<summary>A texture theme write holds a colour write that is also due.</summary>"""
        self.values["lookandfeel.skincolors"] = "christmas"
        self.assertEqual(self.run_calls([("_theme_skintheme", "burst"), ("_theme_colours", "SKINDEFAULT")]), [True, False])
        self.assertEqual(self.writes, [("lookandfeel.skintheme", "burst")])



class LookNotice(unittest.TestCase):
    """<summary>LOOK-NOTICE: a notice when a new look starts after Skin Settings closes, another once it is in place, none for the calendar.</summary>"""

    WANT_OLD = ("SKINDEFAULT", "SKINDEFAULT", "Default")
    WANT_NEW = ("burst", "SKINDEFAULT", "Comic_Normal")

    def setUp(self):
        """<summary>A helper settled on the old look, with Kodi's conditions and notifications stubbed.</summary>"""
        self.service = service_module()
        self.h = object.__new__(self.service.FunctionalHelper)
        self.h._theme_skin_ok, self.h._theme_colours_ok, self.h._theme_font_ok = self.WANT_OLD
        self.cond = {"Window.IsActive(skinsettings)": False, "Player.HasMedia": False}
        self.notes = []

    def round(self, want, picks):
        """
        <summary>One _look_notice round.</summary>
        <param name="want">(texture theme, colours, font set).</param>
        <param name="picks">The user's picks.</param>
        """
        svc = self.service
        saved = (svc.xbmc.getCondVisibility, svc.xbmcgui.Dialog, svc._L)
        notes = self.notes

        class Dialog(object):
            """<summary>Records notifications.</summary>"""

            def notification(self, heading, message, icon=None, time=0):
                """<summary>Record one notification.</summary>"""
                notes.append(message)

        try:
            svc.xbmc.getCondVisibility = lambda c: self.cond.get(c, False)
            svc.xbmcgui.Dialog = Dialog
            svc._L = lambda sid: sid
            self.h._look_notice(want, picks)
        finally:
            svc.xbmc.getCondVisibility, svc.xbmcgui.Dialog, svc._L = saved

    def test_first_round_is_quiet(self):
        """<summary>The first round after a start only remembers what it saw.</summary>"""
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [])

    def test_change_notices_after_leaving_then_in_place(self):
        """<summary>Nothing while Skin Settings is open; the start notice on leaving holds the first reload; the done notice after the gap once settled.</summary>"""
        H = self.service.FunctionalHelper
        self.round(self.WANT_OLD, ("",))
        self.cond["Window.IsActive(skinsettings)"] = True
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [])
        self.cond["Window.IsActive(skinsettings)"] = False
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [32182])
        self.assertFalse(self.h._theme_reload_free(self.service.time.monotonic()), "first reload not held back")
        self.h._theme_skin_ok, self.h._theme_colours_ok, self.h._theme_font_ok = self.WANT_NEW
        self.h._theme_reload_at = self.service.time.monotonic()
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [32182], "done notice inside the reload gap")
        self.h._theme_reload_at -= H.THEME_RELOAD_GAP + 1
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [32182, 32184])
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [32182, 32184])

    def test_playing_says_after_playback(self):
        """<summary>With media playing the start notice says the look waits for playback to stop.</summary>"""
        self.round(self.WANT_OLD, ("",))
        self.cond["Player.HasMedia"] = True
        self.round(self.WANT_NEW, ("comic",))
        self.assertEqual(self.notes, [32183])

    def test_calendar_change_is_quiet(self):
        """<summary>The colours changing with the picks unchanged (a season starting) gives no notice.</summary>"""
        self.round(self.WANT_OLD, ("",))
        self.round(("SKINDEFAULT", "christmas", "Default"), ("",))
        self.assertEqual(self.notes, [])

    def test_change_put_back_is_quiet(self):
        """<summary>A change undone before leaving Skin Settings says nothing.</summary>"""
        self.round(self.WANT_OLD, ("",))
        self.cond["Window.IsActive(skinsettings)"] = True
        self.round(self.WANT_NEW, ("comic",))
        self.round(self.WANT_OLD, ("",))
        self.cond["Window.IsActive(skinsettings)"] = False
        self.round(self.WANT_OLD, ("",))
        self.assertEqual(self.notes, [])


class Shape(unittest.TestCase):
    """<summary>LOOK-SHAPE: Comic Burst, Hearts and Planes as one whole see through shape behind a focused Home menu tile or poster, larger than it.</summary>"""

    NAMES = ("burst", "hearts", "planes")

    @staticmethod
    def block(name):
        """
        <summary>One include of Includes.xml as text.</summary>
        <param name="name">The include's name.</param>
        <returns>Its text, up to its closing tag.</returns>
        """
        with open(os.path.join(XML, "Includes.xml"), encoding="utf-8") as f:
            t = f.read()
        s = t.index('<include name="%s">' % name)
        return t[s:t.index("\t</include>", s)]

    def test_art(self):
        """<summary>Six pictures, each preset tall and wide, with no metadata: clear corners, a solid ink edge and an inside that is see through but not clear.</summary>"""
        from PIL import Image
        import build_selector_art as art
        for name in self.NAMES:
            for aspect, size in (("tall", art.SHAPE_TALL), ("wide", art.SHAPE_WIDE)):
                f = "shape_%s_%s.png" % (name, aspect)
                im = Image.open(os.path.join(SKIN, "media", "selector", f))
                self.assertEqual((im.size, im.mode, im.info), (size, "RGBA", {}), f)
                alpha = im.getchannel("A")
                self.assertEqual(alpha.getpixel((0, 0)), 0, f)
                self.assertEqual(alpha.getpixel((size[0] - 1, size[1] - 1)), 0, f)
                self.assertEqual(alpha.getextrema(), (0, 255), f)
                # The inside: a point every shape covers, clear of the band.
                self.assertEqual(alpha.getpixel((size[0] // 2, int(size[1] * 0.62))), art.SHAPE_ALPHA, f)
        self.assertTrue(100 <= art.SHAPE_ALPHA <= 180)

    def test_names(self):
        """<summary>Each kind's name variable follows its own row and falls back to burst, which also covers Theme's Choice.</summary>"""
        variables = {v.get("name"): [(x.get("condition"), x.text) for x in v.findall("value")] for v in root("Includes.xml").iter("variable")}
        for kind, key in (("Gallery", "look_selector"), ("Main", "look_sel_main")):
            self.assertEqual(variables[kind + "ShapeName"], [
                ("String.IsEqual(Skin.String(%s),hearts)" % key, "hearts"),
                ("String.IsEqual(Skin.String(%s),planes)" % key, "planes"),
                (None, "burst")], kind)

    def test_back_include(self):
        """<summary>SelectorBack draws the shape by default, on the preset's condition, zoomed about its centre by the caller's figure and popping in unless Reduce Motion.</summary>"""
        blk = self.block("SelectorBack")
        for part in ('<param name="shape" default="true"/>', '<param name="aspect" default="tall"/>', '<param name="zoom" default="170"/>',
                     "<texture>selector/shape_$VAR[GalleryShapeName]_$PARAM[aspect].png</texture>",
                     "<visible>[$PARAM[visible]] + [$PARAM[preset]] + [$PARAM[shape]]</visible>",
                     '<animation effect="zoom" end="$PARAM[zoom]" center="auto" time="0" condition="true">Conditional</animation>',
                     '<animation effect="zoom" start="60" end="100" center="auto" time="250" tween="back" easing="out" condition="!Skin.HasSetting(reduce_motion)">Focus</animation>'):
            self.assertIn(part, blk)

    def test_outline(self):
        """<summary>LOOK-SHAPE-OUTLINE: SelectorBack draws the plain accent outline over the shape, on the shape's own condition, not zoomed, and before Your Own Picture.</summary>"""
        blk = self.block("SelectorBack")
        shape = blk.index("selector/shape_$VAR[GalleryShapeName]")
        line = blk.index('<texture colordiffuse="$VAR[AccentColor]" border="20">selector_tile.png</texture>')
        own = blk.index("$INFO[Skin.String(look_selector_file)]")
        self.assertLess(shape, line)
        self.assertLess(line, own)
        ctl = blk[line:blk.index("</control>", line)]
        self.assertIn("<visible>[$PARAM[visible]] + [$PARAM[preset]] + [$PARAM[shape]]</visible>", ctl)
        self.assertNotIn("<animation", ctl)

    def test_callers(self):
        """<summary>Every list row turns the shape off and every poster or thumbnail leaves it on; a zoom is one figure or across,down, never smaller than the item, and wide art goes with a wide item.</summary>"""
        import glob
        import re
        rows = shapes = 0
        for path in glob.glob(os.path.join(XML, "*.xml")):
            for call in re.findall(r'<include content="SelectorBack">(.*?)</include>', open(path, encoding="utf-8").read()):
                where = (os.path.basename(path), call[:80])
                if "ListPreset" in call:
                    self.assertIn('<param name="shape" value="false"/>', call, where)
                    rows += 1
                    continue
                self.assertNotIn('name="shape"', call, where)
                shapes += 1
                zoom = re.search(r'name="zoom" value="([^"]*)"', call)
                if zoom and zoom.group(1) == "$PARAM[sel_zoom]":
                    # GalleryFocusedBody hands its callers' figure down; test_gallery_zoom checks those.
                    continue
                for figure in (zoom.group(1).split(",") if zoom else ["170"]):
                    self.assertGreaterEqual(int(figure), 100, where)
                size = dict(re.findall(r'name="(width|height)" value="(\d+)"', call))
                if len(size) == 2:
                    wide = int(size["width"]) > int(size["height"])
                    self.assertEqual('name="aspect" value="wide"' in call, wide, where)
        self.assertGreater(rows, 0)
        self.assertGreater(shapes, 0)

    def test_gallery_zoom(self):
        """<summary>GalleryFocusedBody hands sel_zoom, 230 unless told, to its SelectorBack; only the two single row views, Showcase and Fanart Strip, pass one, sideways only.</summary>"""
        import re
        blk = self.block("GalleryFocusedBody")
        self.assertIn('<param name="sel_zoom" default="230"/>', blk)
        self.assertIn('<param name="zoom" value="$PARAM[sel_zoom]"/></include>', blk)
        with open(os.path.join(XML, "MyVideoNav.xml"), encoding="utf-8") as f:
            nav = f.read()
        calls = re.findall(r'<include content="GalleryFocusedBody">(.*?)</include>', nav, re.S)
        passed = [re.search(r'name="tile_w" value="(\d+)"', c).group(1) for c in calls if 'name="sel_zoom"' in c]
        self.assertEqual(sorted(passed), ["178", "408"])
        self.assertEqual(nav.count('<param name="sel_zoom" value="190,100"/>'), 2)

    def test_landscape_caption(self):
        """<summary>The focused Landscape Wall tile puts a dark strip behind its caption, on a preset only, drawn before the caption and after the tile's picture.</summary>"""
        with open(os.path.join(XML, "MyVideoNav.xml"), encoding="utf-8") as f:
            nav = f.read()
        s = nav.index('<focusedlayout height="310" width="465">')
        body = nav[s:nav.index("</focusedlayout>", s)]
        strip = body.index('<texture colordiffuse="D8000000">white.png</texture>')
        self.assertIn("<visible>$EXP[GalleryPreset]</visible>", body[strip:strip + 120])
        self.assertLess(body.index("$VAR[ItemLandscapeArt]"), strip)
        self.assertLess(strip, body.index("$INFO[ListItem.Label]"))

    def test_home_menu(self):
        """<summary>The flash slot draws the Main Menu shape as wide as the flash, twice the tile's height and centred on it, on a preset only, popping up unless Reduce Motion.</summary>"""
        blk = self.block("HomeTileFlash")
        s = blk.index("selector/shape_$VAR[MainShapeName]_wide.png")
        ctl = blk[blk.rindex('<control type="image">', 0, s):blk.index("</control>", s)]
        for part in ("<left>$PARAM[flash_left]</left>", "<top>20</top>", "<width>$PARAM[flash_width]</width>", "<height>240</height>",
                     "<aspectratio>stretch</aspectratio>",
                     "<visible>Control.HasFocus($PARAM[id]) + $EXP[MainPreset]</visible>",
                     'condition="!Skin.HasSetting(reduce_motion)">Visible</animation>'):
            self.assertIn(part, ctl)
        # The tile band is 80 to 200 of the slot's 300, so 20 to 260 is centred on it.
        self.assertEqual((20 + 260) / 2, (80 + 200) / 2)


if __name__ == "__main__":
    unittest.main()
