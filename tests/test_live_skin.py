"""
<summary>
Checks for the live skin guard (LIVE-SKIN): the main menu tiles are not
published while another skin is on screen, and are published, with this
skin's own names, once Functional is the live skin.
</summary>
<remarks>
No Kodi is needed. The xbmc modules are stubbed in sys.modules before the
real service.py is imported, as tests/test_bg_default.py does it, and the
helper is built without its constructor so only the tile state under test
exists. The string stubs answer with the id, which is what _L falls back
to, so a published name is checked by id. A standalone script: build_zip.py
runs it and stops on a non zero exit.
</remarks>
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")

# The live skin's folder name, swapped by the tests below.
SKIN_DIR = ["skin.estuary"]


class _Window:
    """<summary>xbmcgui.Window with a property store and nothing else.</summary>"""
    _props = {}

    def __init__(self, *_a):
        """<summary>Every window shares the one store.</summary>"""

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>The stored value or the empty string.</summary>"""
        return self._props.get(key, "")

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Store the value.</summary>"""
        self._props[key] = value

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Forget the value.</summary>"""
        self._props.pop(key, None)


class _Monitor:
    """<summary>xbmc.Monitor, as FunctionalHelper's base class.</summary>"""
    def abortRequested(self):  # noqa: N802 (Kodi API)
        """<summary>Kodi is never shutting down here.</summary>"""
        return False

    def waitForAbort(self, _timeout=0):  # noqa: N802 (Kodi API)
        """<summary>Never aborted, and no waiting either.</summary>"""
        return False


xbmc = types.ModuleType("xbmc")
xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
xbmc.log = lambda *a, **k: None
xbmc.executeJSONRPC = lambda _text: "{}"
xbmc.getCondVisibility = lambda _text: False
xbmc.getInfoLabel = lambda _label: ""
xbmc.getLocalizedString = lambda _sid: ""
xbmc.executebuiltin = lambda *a, **k: None
xbmc.getSkinDir = lambda: SKIN_DIR[0]
xbmc.Monitor = _Monitor
xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
xbmcgui = types.ModuleType("xbmcgui")
xbmcgui.Window = _Window
xbmcgui.Dialog = type("Dialog", (), {"__getattr__": lambda self, _n: (lambda *a, **k: None)})
xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
    "info", "warning", "error")
xbmcgui.INPUT_ALPHANUM = 0
xbmcaddon = types.ModuleType("xbmcaddon")
xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
    getLocalizedString=lambda _sid: "", getAddonInfo=lambda _k: "")
xbmcvfs = types.ModuleType("xbmcvfs")
xbmcvfs.translatePath = lambda p: p
xbmcvfs.exists = lambda _p: False
xbmcvfs.mkdirs = lambda _p: True
for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                  ("xbmcvfs", xbmcvfs)):
    sys.modules[name] = mod
sys.path.insert(0, SKIN)
import service  # noqa: E402

FAILURES = []


def check(cond, what):
    """<summary>Record a failed expectation instead of stopping at it.</summary>
    <param name="cond">The expectation.</param>
    <param name="what">What was expected, for the report.</param>"""
    if not cond:
        FAILURES.append(what)
        print("  FAILED: " + what)


def _helper():
    """
    <summary>A FunctionalHelper with only the tile state, no constructor.</summary>
    <returns>The helper, with nothing published yet.</returns>
    """
    h = object.__new__(service.FunctionalHelper)
    h._tiles_seen = None
    h._tiles_shown = 0
    h._home_focus_checks = 0
    return h


def test_other_skin_publishes_nothing():
    """<summary>Estuary on screen: no tile property is written at all.</summary>"""
    _Window._props.clear()
    SKIN_DIR[0] = "skin.estuary"
    h = _helper()
    h.update_tiles()
    check(_Window._props == {}, "no Tile property while another skin is live")
    check(h._tiles_seen is None, "nothing cached while another skin is live")


def test_live_skin_publishes_defaults():
    """<summary>Functional live: the default slots appear, named by this skin's ids.</summary>"""
    _Window._props.clear()
    SKIN_DIR[0] = "skin.estuary"
    h = _helper()
    h.update_tiles()
    SKIN_DIR[0] = "skin.functional"
    h.update_tiles()
    props = _Window._props
    check(props.get("Tile.Count") == "5",
          "Movies, TV Shows, Music, Pictures and Lists on a fresh box, got %r" % props.get("Tile.Count"))
    check(props.get("Tile.1.Kind") == "movies", "slot 1 is Movies")
    check(props.get("Tile.1.Label") == str(service.FunctionalHelper.TILE_NAMES["movies"]),
          "slot 1 is named from this skin's Movies id, got %r" % props.get("Tile.1.Label"))
    check(props.get("Tile.4.Label") == str(service.FunctionalHelper.TILE_NAMES["pictures"]),
          "slot 4 is named from this skin's Pictures id")
    check(props.get("Tile.5.Kind") == "", "Weather stays off without Show Weather")
    check(props.get("Tile.7.Kind") == "", "Stats stays off without JellyStat")


def main():
    """<summary>Run every check and exit non zero on any failure.</summary>"""
    for test in (test_other_skin_publishes_nothing, test_live_skin_publishes_defaults):
        print(test.__name__)
        test()
    if FAILURES:
        print("%d failure(s)" % len(FAILURES))
        sys.exit(1)
    print("all live skin checks passed")


if __name__ == "__main__":
    main()
