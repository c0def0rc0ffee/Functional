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
        """<summary>Ten page buttons and their gaps fit the 608 high page list.</summary>"""
        plist = control("7000")
        buttons = plist.findall("control")
        total = sum(int(b.findtext("height")) for b in buttons) + int(plist.findtext("itemgap")) * (len(buttons) - 1)
        self.assertEqual(len(buttons), 10)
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
        self.assertEqual(self.run_update({"look": "comic", "look_font": "noto", "look_size": "largest", "look_selector": "planes"}),
                         ("comic", ["skin:planes", "Noto_Largest"]))

    def test_unknown_theme_publishes_off(self):
        """<summary>A theme the helper does not know publishes as Off.</summary>"""
        self.assertEqual(self.run_update({"look": "zebra"}), ("", ["skin:SKINDEFAULT", "Default"]))

    def test_update_theme_calls_it(self):
        """<summary>update_theme hands its colours to _look_update, which tries the texture theme, then the colours, then the font set.</summary>"""
        with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as f:
            text = f.read()
        body = text[text.index("    def update_theme(self):"):text.index("    def _theme_intro_check(")]
        self.assertIn("self._look_update(colours)", body)
        self.assertNotIn("self._theme_colours(", body)
        look = text[text.index("    def _look_update(self, colours):"):text.index("    def _theme_font(self, fontset):")]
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
        self.assertEqual(c.findtext("visible"), "String.IsEqual(Skin.String(look_selector),own)")
        self.assertEqual(c.findtext("onclick"), "Skin.SetImage(look_selector_file)")
        import build_settings_map
        self.assertIn("7248", build_settings_map.TV_ONLY)
        help_xml = self.text("Includes_SettingsHelp.xml")
        for cid in ("7247", "7248"):
            self.assertIn('<value condition="Control.HasFocus(%s)">' % cid, help_xml)

    def test_preset_art_exists(self):
        """<summary>Every preset the texture variable names is a 160 square RGBA picture with no metadata.</summary>"""
        from PIL import Image
        var = next(v for v in root("Includes.xml").iter("variable") if v.get("name") == "SelectorPresetTexture")
        files = {v.text for v in var.findall("value")}
        self.assertEqual(files, {"selector/%s.png" % p for p in self.PRESETS})
        for f in files:
            im = Image.open(os.path.join(SKIN, "media", f))
            self.assertEqual((im.size, im.mode, im.info), ((160, 160), "RGBA", {}), f)
            self.assertNotEqual(im.getextrema()[:3], ((255, 255),) * 3, "%s is plain white" % f)

    def test_expressions(self):
        """<summary>Theme's Choice is Comic Burst under Comic Book only; own needs a file; Plain is neither.</summary>"""
        exps = {e.get("name"): e.text for e in root("Includes.xml").iter("expression")}
        preset = exps["SelectorPreset"]
        for p in self.PRESETS:
            self.assertIn("String.IsEqual(Skin.String(look_selector),%s)" % p, preset)
        self.assertIn("[String.IsEmpty(Skin.String(look_selector)) + String.IsEqual(Skin.String(look),comic)]", preset)
        self.assertNotIn("plain", preset)
        self.assertEqual(exps["SelectorOwn"], "String.IsEqual(Skin.String(look_selector),own) + !String.IsEmpty(Skin.String(look_selector_file))")
        self.assertEqual(exps["SelectorPicture"], "$EXP[SelectorPreset] | $EXP[SelectorOwn]")

    def test_every_accent_focus_has_a_selector(self):
        """<summary>Every focused layout's accent fill or frame has a SelectorBack in front of it and hides while a picture is on.</summary>"""
        import glob
        import re
        done = 0
        for path in glob.glob(os.path.join(XML, "*.xml")):
            t = open(path, encoding="utf-8").read()
            for m in re.finditer(r"<focusedlayout[^>]*>(.*?)</focusedlayout>", t, re.S):
                body = m.group(1)
                img = re.search(r'<control type="image">(.*?)</control>', body, re.S)
                if not img or not re.search(r'colordiffuse="\$VAR\[AccentColor\]"( border="4")?>(white|border)\.png<', img.group(1)):
                    continue
                where = (os.path.basename(path), t[:m.start()].count("\n") + 1)
                self.assertIn('<include content="SelectorBack">', body[:img.start()], where)
                vis = re.search(r"<visible>([^<]*)</visible>", img.group(1)).group(1)
                self.assertTrue(vis.endswith("!$EXP[SelectorPicture]"), where)
                inc = re.findall(r'<include content="SelectorBack">(.*?)</include>', body[:img.start()])[-1]
                cond = re.search(r'name="visible" value="([^"]*)"', inc).group(1)
                self.assertIn(vis, ("!$EXP[SelectorPicture]", "[%s] + !$EXP[SelectorPicture]" % cond), where)
                if "border.png" in img.group(1):
                    geo = {k: int(re.search(r"<%s>(-?\d+)</%s>" % (k, k), img.group(1)).group(1)) for k in ("left", "top", "width", "height")}
                    got = {k: int(v) for k, v in re.findall(r'name="(left|top|width|height)" value="(-?\d+)"', inc)}
                    self.assertEqual(got, {"left": geo["left"] - 8, "top": geo["top"] - 8,
                                           "width": geo["width"] + 16, "height": geo["height"] + 16}, where)
                done += 1
        self.assertEqual(done, 50)

    def test_gallery(self):
        """<summary>GalleryFocusedBody draws a SelectorBack and hides both fills; every caller passes sel_w and sel_h 16 larger.</summary>"""
        import re
        t = self.text("Includes.xml")
        s = t.index('<include name="GalleryFocusedBody">')
        blk = t[s:t.index("</include>", t.index("</definition>", s))]
        self.assertEqual(blk.count('<include content="SelectorBack">'), 1)
        self.assertEqual(blk.count("+ !$EXP[SelectorPicture]</visible>"), 2)
        calls = re.findall(r'"tile_w" value="(\d+)"/>\s*<param name="bg_h" value="(\d+)"/>\s*'
                           r'<param name="sel_w" value="(\d+)"/>\s*<param name="sel_h" value="(\d+)"/>', self.text("MyVideoNav.xml"))
        self.assertEqual(len(calls), self.text("MyVideoNav.xml").count('<include content="GalleryFocusedBody">'))
        for w, h, sw, sh in calls:
            self.assertEqual((int(sw), int(sh)), (int(w) + 16, int(h) + 16))

    def test_back_include(self):
        """<summary>SelectorBack draws a preset only when no own picture applies, and the own picture stretched.</summary>"""
        t = self.text("Includes.xml")
        s = t.index('<include name="SelectorBack">')
        blk = t[s:t.index("</include>", s)]
        self.assertIn("<visible>[$PARAM[visible]] + $EXP[SelectorPreset] + !$EXP[SelectorOwn]</visible>", blk)
        self.assertIn("<visible>[$PARAM[visible]] + $EXP[SelectorOwn]</visible>", blk)
        self.assertIn("<aspectratio>stretch</aspectratio>", blk)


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
        """<summary>No button keeps the old accent white.png focus; 481 use selector.png with SelectorDiffuse, border 20, or 16 on the six 36 pixel Home buttons.</summary>"""
        texts = "".join(self.files().values())
        self.assertNotIn('<texturefocus colordiffuse="$VAR[AccentColor]">white.png</texturefocus>', texts)
        self.assertEqual(texts.count('<texturefocus colordiffuse="$VAR[SelectorDiffuse]" border="20">selector.png</texturefocus>'), 475)
        self.assertEqual(self.files()["Includes_Home.xml"].count(
            '<texturefocus colordiffuse="$VAR[SelectorDiffuse]" border="16">selector.png</texturefocus>'), 6)
        self.assertEqual(texts.count("selector.png</texturefocus>"), 481)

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
                         [("$EXP[SelectorPreset] + !$EXP[SelectorOwn]", "FF141418"), (None, "$VAR[AccentTextColor]")])

    def test_art_files(self):
        """<summary>selector.png is plain white and larger than the border; each texture theme exists and holds selector.png.</summary>"""
        from PIL import Image
        im = Image.open(os.path.join(SKIN, "media", "selector.png")).convert("RGBA")
        self.assertEqual(im.size, (64, 64))
        self.assertEqual(im.getextrema(), ((255, 255),) * 4)
        for name in service_module().FunctionalHelper.LOOK_SKINTHEMES:
            with open(os.path.join(SKIN, "media", name + ".xbt"), "rb") as f:
                data = f.read()
            self.assertTrue(data.startswith(b"XBTF"), name)
            self.assertIn(b"selector.png", data, name)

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


if __name__ == "__main__":
    unittest.main()
