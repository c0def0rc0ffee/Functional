#!/usr/bin/env python3
"""
<summary>
Tests for the skin switch guard on the seasonal colours (SKIN-SWITCH): a
switch from another skin to Functional in a seasonal month must not change
Kodi's colour set until Functional has been live for THEME_LIVE_SETTLE
seconds, so the reload never cancels Kodi's "keep this skin?" question.
</summary>
<remarks>
Found live on 06/12/2026: on a fresh profile in December the helper set
lookandfeel.skincolors to christmas the moment lookandfeel.skin flipped,
before Kodi loaded the skin, and Kodi fell back to Estuary. No Kodi is
needed here. The xbmc modules are stubbed in sys.modules before the real
service.py is imported, as tests/test_colour_themes.py does it, _jsonrpc
is replaced with a recorder and time.monotonic and time.localtime are
frozen. Each case drives note_live the way the run loop does on its
"live skin is ..." changes, then update_theme. Exits non zero on a failure.
Usage:
    python3 tests/test_theme_skin_switch.py
</remarks>
"""
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
INFO = {}
COND = {}
CALLS = []
FAILURES = []
NOW = [1000.0]
# 6 December 2026, a Sunday, after the first Saturday: Christmas is due
DECEMBER = time.struct_time((2026, 12, 6, 20, 0, 0, 6, 340, -1))


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


class _Window:
    """<summary>Stand in for xbmcgui.Window that keeps Home properties.</summary>"""

    PROPS = {}

    def __init__(self, _id=0):
        """<summary>Any window id is accepted.</summary>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Keeps the value.</summary>"""
        self.PROPS[key] = value

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Drops the value.</summary>"""
        self.PROPS.pop(key, None)

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Returns the kept value or empty.</summary>"""
        return self.PROPS.get(key, "")


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    <remarks>getSkinDir answers skin.functional throughout, as Kodi does from the
    moment lookandfeel.skin flips; that is the trap under test.</remarks>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda text: COND.get(text, False)
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda text, *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
    xbmcgui.Dialog = type("Dialog", (), {})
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

    def jsonrpc(method, params=None):
        """<summary>Stand in for Kodi's JSON-RPC: records the call; the colour
        setting always reads as the skin default, as on a fresh profile.</summary>"""
        CALLS.append((method, params))
        if method == "Settings.GetSettingValue":
            return {"result": {"value": "SKINDEFAULT"}}
        return {"result": True}
    service._jsonrpc = jsonrpc
    return service


def _helper(service):
    """
    <summary>Makes a bare helper with update_theme's state as the constructor
    sets it, and its moving parts stubbed.</summary>
    <param name="service">The imported service module.</param>
    <returns>The instance.</returns>
    """
    h = object.__new__(service.FunctionalHelper)
    h._theme_seen = None
    h._theme_colours_ok = None
    h._theme_colours_at = 0.0
    h._theme_live_since = None
    h._season_seen = False
    h._intro_start = None
    h._theme_intro_check = lambda *a, **k: None
    h._theme_motion = lambda *a, **k: None
    return h


def _note(h, is_live, first):
    """
    <summary>Tells the helper what the run loop saw, as the loop does.</summary>
    <param name="h">The helper.</param>
    <param name="is_live">Whether Functional is the live skin.</param>
    <param name="first">Whether this is the loop's first look.</param>
    """
    if not hasattr(h, "note_live"):
        fail("FunctionalHelper has no note_live for the run loop to call")
        return
    h.note_live(is_live, first)


def _tick(h, at, modal=False):
    """
    <summary>Runs update_theme once in December at a frozen monotonic time.</summary>
    <param name="h">The helper.</param>
    <param name="at">The monotonic time of the tick.</param>
    <param name="modal">When True, System.HasModalDialog is visible.</param>
    <returns>The colour set written to Kodi, or None when nothing was written.</returns>
    """
    INFO.clear()
    COND.clear()
    if modal:
        cond = ("Player.HasMedia | System.HasModalDialog | Window.IsActive(skinsettings)"
                " | Window.IsActive(startup)")
        COND[cond] = True
    CALLS.clear()
    NOW[0] = at
    real_local, real_mono = time.localtime, time.monotonic
    time.localtime = lambda *_a: DECEMBER
    time.monotonic = lambda: NOW[0]
    try:
        h.update_theme()
    finally:
        time.localtime, time.monotonic = real_local, real_mono
    sets = [p["value"] for m, p in CALLS if m == "Settings.SetSettingValue"]
    return sets[0] if sets else None


def test_switch_waits(service):
    """
    <summary>A switch from Estuary in December: nothing is written while the
    switch settles or while Kodi's question is up, then Christmas lands.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_switch_waits")
    settle = getattr(service.FunctionalHelper, "THEME_LIVE_SETTLE", 15.0)
    h = _helper(service)
    _note(h, False, True)          # the service started under Estuary
    NOW[0] = 1000.0
    real_mono = time.monotonic
    time.monotonic = lambda: NOW[0]
    try:
        _note(h, True, False)      # lookandfeel.skin flipped to Functional
    finally:
        time.monotonic = real_mono
    got = _tick(h, 1000.0)
    if got is not None:
        fail("the moment the skin flipped, the service set the colours to %s" % got)
    got = _tick(h, 1000.0 + settle - 1)
    if got is not None:
        fail("one second before the switch settled, the service set %s" % got)
    got = _tick(h, 1000.0 + settle + 1, modal=True)
    if got is not None:
        fail("with Kodi's question up, the service set %s" % got)
    got = _tick(h, 1000.0 + settle + 2)
    if got != "christmas":
        fail("once settled and quiet, wanted christmas, the service set %s" % got)


def test_switch_again(service):
    """
    <summary>Back to Estuary and over to Functional again: the wait starts over.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_switch_again")
    settle = getattr(service.FunctionalHelper, "THEME_LIVE_SETTLE", 15.0)
    h = _helper(service)
    _note(h, True, True)
    _note(h, False, False)         # the viewer went back to Estuary
    NOW[0] = 5000.0
    real_mono = time.monotonic
    time.monotonic = lambda: NOW[0]
    try:
        _note(h, True, False)      # and switched to Functional again
    finally:
        time.monotonic = real_mono
    got = _tick(h, 5000.0 + 1)
    if got is not None:
        fail("a second switch did not wait: the service set %s" % got)
    got = _tick(h, 5000.0 + settle + 1)
    if got != "christmas":
        fail("after the second switch settled, wanted christmas, got %s" % got)


def test_boot_unchanged(service):
    """
    <summary>Kodi started with Functional already live: no switch is in flight,
    so the colours land on the first quiet tick as before.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_boot_unchanged")
    h = _helper(service)
    _note(h, True, True)
    got = _tick(h, 20.0)
    if got != "christmas":
        fail("at boot under Functional, wanted christmas at once, got %s" % got)


def main():
    """<summary>Runs every check and exits non zero on any failure.</summary>"""
    service = _stub_kodi()
    for test in (test_switch_waits, test_switch_again, test_boot_unchanged):
        test(service)
    if FAILURES:
        print("%d failure(s)" % len(FAILURES))
        sys.exit(1)
    print("all skin switch checks passed")


if __name__ == "__main__":
    main()
