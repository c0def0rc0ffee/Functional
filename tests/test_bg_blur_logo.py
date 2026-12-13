#!/usr/bin/env python3
"""
<summary>
Tests for three Home additions of 12/12/2026: the clearlogo in the
background caption (BG-LOGO), the blurred background (BG-BLUR) and the
clock and caption in the middle of the screen while decluttered
(DECLUTTER-CENTRE).
</summary>
<remarks>
No Kodi is needed. service.py is loaded with the Kodi stubs
tests/test_lists_api.py installs, and the XML is read as files. The blur
worker is run for real when Pillow is installed on the build host and
skipped, with a note, when it is not. What a logo or a blur looks like
on a television is the live check's job. Exits non zero when a test fails.

Usage:
    python3 tests/test_bg_blur_logo.py
</remarks>
"""

import io
import os
import sys
import time
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
XML = os.path.join(ROOT, "skin.functional", "xml")
sys.path.insert(0, HERE)
import test_lists_api as T  # noqa: E402  (installs the Kodi stubs, imports service)

service = T.service
H = service.FunctionalHelper


def xml_text(name):
    """
    <summary>The text of one skin XML file.</summary>
    <param name="name">File in the xml folder.</param>
    <returns>Its text.</returns>
    """
    with open(os.path.join(XML, name), encoding="utf-8") as f:
        return f.read()


def settings_control(cid):
    """
    <summary>One control of SkinSettings.xml by id.</summary>
    <param name="cid">The control id as a string.</param>
    <returns>The control element.</returns>
    """
    for el in ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot().iter("control"):
        if el.get("id") == cid:
            return el
    raise AssertionError("no control " + cid)


class CaptionLogo(unittest.TestCase):
    """<summary>BG-LOGO: the service publishes each item's clearlogo and the caption swaps its text for it.</summary>"""

    def test_fanart_items_carry_the_logo(self):
        """<summary>A row with a clearlogo gives logo; one without gives "".</summary>"""
        rows = [{"art": {"fanart": "f1", "clearlogo": "logo1"}, "title": "A", "movieid": 1},
                {"art": {"fanart": "f2"}, "title": "B", "movieid": 2}]
        items = H._fanart_items(rows, "movie")
        self.assertEqual([i["logo"] for i in items], ["logo1", ""])

    def test_logo_is_published_and_cleared(self):
        """<summary>home_bg_logo follows the item and goes with a None item.</summary>"""
        T.PROPS.clear()
        H._set_bg_props("f1", "A", "", {"logo": "logo1"})
        self.assertEqual(T.PROPS.get("home_bg_logo"), "logo1")
        H._set_bg_props("", "", "", None)
        self.assertEqual(T.PROPS.get("home_bg_logo", ""), "")

    def test_caption_swaps_text_for_logo(self):
        """<summary>The caption text hides and a spacer and logo show while bg_caption_logo_on.</summary>"""
        text = xml_text("Includes_Home.xml")
        cap = text[text.index('<include name="BgCaption">'):text.index('<include name="BgCaptions">')]
        self.assertIn("<visible>!$EXP[bg_caption_logo_on]</visible>", cap)
        self.assertEqual(cap.count("<visible>$EXP[bg_caption_logo_on]</visible>"), 1, "spacer")
        self.assertIn("$INFO[Window(home).Property(home_bg_logo)]", cap)
        self.assertIn('<expression name="bg_caption_logo_on">Skin.HasSetting(bg_caption_logo) + '
                      '!String.IsEmpty(Window(home).Property(home_bg_logo))</expression>',
                      xml_text("Includes.xml"))

    def test_row(self):
        """<summary>Caption Shows Logo toggles bg_caption_logo.</summary>"""
        row = settings_control("7347")
        self.assertEqual(row.findtext("onclick"), "Skin.ToggleSetting(bg_caption_logo)")


class Blur(unittest.TestCase):
    """<summary>BG-BLUR: update_bg_blur publishes a blurred copy of the picture on show, and only of that one.</summary>"""

    def setUp(self):
        """<summary>A fresh helper, an empty Home and skin strings by name.</summary>"""
        T.PROPS.clear()
        self.h = object.__new__(H)
        self.strings = {}
        self.saved = service.xbmc.getInfoLabel
        service.xbmc.getInfoLabel = lambda label: (
            self.strings.get(label[len("Skin.String("):-1], "") if label.startswith("Skin.String(") else "")

    def tearDown(self):
        """<summary>Put the stubbed getInfoLabel back.</summary>"""
        service.xbmc.getInfoLabel = self.saved

    def test_off_clears(self):
        """<summary>Blur Off leaves no blurred copy on Home.</summary>"""
        T.PROPS["home_bg_fanart"] = "pic"
        T.PROPS["home_bg_blur"] = "old"
        self.h.update_bg_blur()
        self.assertEqual(T.PROPS.get("home_bg_blur", ""), "")

    def test_known_copy_is_published(self):
        """<summary>A copy already made this run is published without a thread.</summary>"""
        self.strings["bg_blur"] = "medium"
        T.PROPS["home_bg_fanart"] = "pic"
        path = H._blur_path("pic", "medium")
        self.h._blur_done = {path}
        self.h.update_bg_blur()
        self.assertEqual(T.PROPS.get("home_bg_blur"), path)

    def test_paths_differ_by_picture_and_level(self):
        """<summary>Each picture and level has its own file under BLUR_DIR.</summary>"""
        paths = {H._blur_path(p, lv) for p in ("a", "b") for lv in H.BLUR_LEVELS}
        self.assertEqual(len(paths), 2 * len(H.BLUR_LEVELS))
        self.assertTrue(all(p.startswith(H.BLUR_DIR) and p.endswith(".jpg") for p in paths))

    def test_new_picture_clears_the_old_copy(self):
        """<summary>_set_bg_props drops home_bg_blur the moment the picture changes, and not otherwise.</summary>"""
        H._set_bg_props("pic1", "A")
        T.PROPS["home_bg_blur"] = "copy1"
        H._set_bg_props("pic1", "A")
        self.assertEqual(T.PROPS.get("home_bg_blur"), "copy1")
        H._set_bg_props("pic2", "B")
        self.assertEqual(T.PROPS.get("home_bg_blur", ""), "")

    def test_recent_failure_is_not_retried(self):
        """<summary>A failed blur waits BLUR_RETRY_SECS before another thread starts.</summary>"""
        self.strings["bg_blur"] = "light"
        T.PROPS["home_bg_fanart"] = "pic"
        self.h._blur_failed = {("pic", "light"): time.monotonic()}
        self.h.update_bg_blur()
        self.assertIsNone(getattr(self.h, "_blur_thread", None))

    def test_worker_makes_a_blurred_copy(self):
        """<summary>With Pillow, the worker writes a BLUR_SIZE JPEG, no part file, and marks it done.</summary>"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed on this host")
        img = Image.new("RGB", (1920, 1080))
        for x in range(0, 1920, 40):
            for y in range(1080):
                img.putpixel((x, y), (255, 255, 255))
        buf = io.BytesIO()
        img.save(buf, "JPEG")
        self.h._wall_read = lambda source: buf.getvalue()
        self.h._blur_done, self.h._blur_failed = set(), {}
        path = H._blur_path("test-picture", "heavy")
        self.h._blur_worker("test-picture", "heavy", path)
        real = service.xbmcvfs.translatePath(path)
        self.assertIn(path, self.h._blur_done)
        self.assertFalse(os.path.exists(real + ".part"))
        with Image.open(real) as out:
            self.assertEqual(out.size, H.BLUR_SIZE)
            # the white stripes are smeared: no pixel stays pure black or pure white
            row = [out.getpixel((x, 180))[0] for x in range(out.size[0])]
            self.assertGreater(min(row), 0)
            self.assertLess(max(row), 255)

    def test_worker_failure_is_recorded(self):
        """<summary>A picture that cannot be read is logged and timed, never raised.</summary>"""
        self.h._wall_read = lambda source: b""
        self.h._blur_done, self.h._blur_failed = set(), {}
        self.h._blur_worker("missing", "light", H._blur_path("missing", "light"))
        self.assertIn(("missing", "light"), self.h._blur_failed)
        self.assertEqual(self.h._blur_done, set())

    def test_layer_and_rows(self):
        """<summary>The background draws home_bg_blur under the dim, with the declutter choice; the rows cycle and toggle.</summary>"""
        text = xml_text("Includes.xml")
        layer = text.index("$INFO[Window(home).Property(home_bg_blur)]")
        self.assertLess(layer, text.index("<!-- Dim overlay over whichever background is showing -->"))
        self.assertIn("[!Skin.HasSetting(bg_blur_declutter) | $EXP[declutter_home]]", text[layer:layer + 400])
        clicks = [c.text for c in settings_control("7350").findall("onclick")]
        self.assertEqual(clicks[-1], "Skin.Reset(bg_blur)")
        self.assertEqual({c.split(",")[1].rstrip(")") for c in clicks[:-1]}, set(H.BLUR_LEVELS))
        self.assertEqual(settings_control("7351").findtext("onclick"), "Skin.ToggleSetting(bg_blur_declutter)")


class Centre(unittest.TestCase):
    """<summary>DECLUTTER-CENTRE: the corner pieces give way while the centre shows them.</summary>"""

    def test_corner_pieces_give_way(self):
        """<summary>The corner caption and clock fade on the centre expressions.</summary>"""
        home = xml_text("Home.xml")
        self.assertIn("$EXP[declutter_centre_caption]", home)
        self.assertIn('<param name="keep" value="!$EXP[declutter_centre_clock]"/>', home)
        self.assertIn('<include content="DeclutterCentre"/>', home)

    def test_every_size_has_its_controls(self):
        """<summary>Each Centre Text Size value shows one clock, one caption text control and one logo box; "!$EXP" matches the logo count too, hence 2.</summary>"""
        text = xml_text("Includes_Home.xml")
        centre = text[text.index('<include name="DeclutterCentre">'):text.index('<include name="HomeCircleFade">')]
        for size in ("String.IsEmpty(Skin.String(declutter_centre_size))",
                     "String.IsEqual(Skin.String(declutter_centre_size),larger)",
                     "String.IsEqual(Skin.String(declutter_centre_size),largest)"):
            # Large also has its own date line; Larger and Largest share one
            clock_lines = 2 if size.startswith("String.IsEmpty") else 1
            self.assertEqual(centre.count("$EXP[declutter_centre_clock] + " + size), clock_lines, size)
            self.assertEqual(centre.count("!$EXP[bg_caption_logo_on] + " + size), 1, size)
            self.assertEqual(centre.count("$EXP[bg_caption_logo_on] + " + size), 2, size)

    def test_rows_cycle(self):
        """<summary>The two rows walk their values and come back to empty.</summary>"""
        for cid, key, values in (("7348", "declutter_centre", ["caption", "clock", "both"]),
                                 ("7349", "declutter_centre_size", ["larger", "largest"])):
            clicks = [c.text for c in settings_control(cid).findall("onclick")]
            self.assertEqual(clicks, ["Skin.SetString(%s,%s)" % (key, v) for v in values] + ["Skin.Reset(%s)" % key])


if __name__ == "__main__":
    unittest.main()
