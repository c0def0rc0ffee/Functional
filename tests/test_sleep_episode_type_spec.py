#!/usr/bin/env python3
"""
<summary>
Spec tests for the sleep timer's episode count: which kinds of item that end
by themselves count towards "stop after N episodes".
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: the Kodi modules are stubbed in
sys.modules and the real service module is imported. The helper is built without
running its constructor, with only the sleep state the method needs. Each check
prints one PASS or FAIL line and the script exits 1 when any check fails.

Usage:
    python3 tests/test_sleep_episode_type_spec.py
</remarks>
"""
import json
import os
import sys
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []


def check(name, ok, detail=""):
    """
    <summary>Records and prints one check.</summary>
    <param name="name">What is being checked.</param>
    <param name="ok">True when it holds.</param>
    <param name="detail">Extra text shown on failure.</param>
    <returns>The truth of ok.</returns>
    """
    if ok:
        print("PASS: " + name)
    else:
        FAILURES.append(name)
        print("FAIL: %s%s" % (name, (" (" + detail + ")") if detail else ""))
    return bool(ok)


class _Window:
    """<summary>A window with no stored properties.</summary>"""

    def __init__(self, _wid=0):
        """<summary>Accepts any window id.</summary>
        <param name="_wid">Ignored.</param>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Ignores a write.</summary>
        <param name="key">Name.</param>
        <param name="value">Value.</param>"""

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Reads nothing.</summary>
        <param name="key">Name.</param>
        <returns>An empty string.</returns>"""
        return ""

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Ignores a clear.</summary>
        <param name="key">Name.</param>"""


class _Dialog:
    """<summary>A dialog that does nothing.</summary>"""

    def __getattr__(self, _name):
        """<summary>Any dialog method does nothing and answers False.</summary>
        <param name="_name">Method name.</param>
        <returns>A callable returning False.</returns>"""
        return lambda *a, **k: False


class _Monitor:
    """<summary>xbmc.Monitor stand in that never aborts.</summary>"""

    def abortRequested(self):  # noqa: N802 (Kodi API)
        """<summary>Never shutting down.</summary>
        <returns>False.</returns>"""
        return False

    def waitForAbort(self, _t=0):  # noqa: N802 (Kodi API)
        """<summary>Returns at once.</summary>
        <param name="_t">Ignored.</param>
        <returns>False.</returns>"""
        return False


def _install():
    """
    <summary>Installs the Kodi stubs and imports service.</summary>
    <returns>The service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _t: "{}"
    xbmc.getCondVisibility = lambda _t: False
    xbmc.getInfoLabel = lambda _l: ""
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.getLocalizedString = lambda _i: ""
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.Monitor = _Monitor
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
    xbmcgui.Dialog = _Dialog
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
        "info", "warning", "error")
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
        getLocalizedString=lambda _i: "", getAddonInfo=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p
    xbmcvfs.exists = lambda _p: False
    xbmcvfs.mkdirs = lambda _p: True
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


service = _install()


def fresh(episodes):
    """
    <summary>Builds a helper with the episode count armed.</summary>
    <param name="episodes">How many episodes are still to go.</param>
    <returns>A FunctionalHelper made without its constructor.</returns>
    """
    helper = service.FunctionalHelper.__new__(service.FunctionalHelper)
    helper._sleep_lock = threading.Lock()
    helper._sleep_queue = False
    helper._sleep_episodes = episodes
    helper._sleep_fire_pending = False
    return helper


def stop(episodes, data):
    """
    <summary>Sends one Player.OnStop payload to a fresh helper.</summary>
    <param name="episodes">The starting count.</param>
    <param name="data">The payload text, or None.</param>
    <returns>(helper, error) where error is the exception or None.</returns>
    """
    helper = fresh(episodes)
    try:
        helper._sleep_on_stop(data)
    except Exception as exc:  # noqa: BLE001
        return helper, exc
    return helper, None


def payload(end, kind):
    """
    <summary>Builds the JSON text of an OnStop notification.</summary>
    <param name="end">The end flag.</param>
    <param name="kind">The item type, or None for no item at all.</param>
    <returns>JSON text.</returns>
    """
    body = {"end": end}
    if kind is not None:
        body["item"] = {"id": 5, "type": kind}
    return json.dumps(body)


def main():
    """
    <summary>Runs every check.</summary>
    <returns>The process exit code.</returns>
    """
    for kind in ("episode", "movie", "musicvideo", "unknown", None):
        label = kind if kind else "no item"
        helper, err = stop(1, payload(True, kind))
        check("an ended %s counts down to 0" % label,
              err is None and helper._sleep_episodes == 0, "err=%r count=%r" % (err, helper._sleep_episodes))
        check("an ended %s sets fire pending" % label,
              err is None and helper._sleep_fire_pending is True)
    for kind in ("song", "picture"):
        helper, err = stop(1, payload(True, kind))
        check("an ended %s leaves the count at 1" % kind,
              err is None and helper._sleep_episodes == 1, "err=%r count=%r" % (err, helper._sleep_episodes))
        check("an ended %s does not fire" % kind, err is None and not helper._sleep_fire_pending)
    for kind in ("episode", "movie", "musicvideo", "unknown", "song", "picture", None):
        helper, err = stop(1, payload(False, kind))
        check("a stop by hand (%s) never counts" % (kind or "no item"),
              err is None and helper._sleep_episodes == 1 and not helper._sleep_fire_pending)
    helper, err = stop(2, payload(True, "episode"))
    check("with 2 to go an episode end gives 1",
          err is None and helper._sleep_episodes == 1)
    check("and does not fire", err is None and not helper._sleep_fire_pending)
    for label, data in (("malformed JSON", "{not json"), ("an empty string", ""),
                        ("None", None)):
        helper, err = stop(1, data)
        check("%s never raises" % label, err is None, repr(err))
        check("%s never counts" % label,
              helper._sleep_episodes == 1 and not helper._sleep_fire_pending)
    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
