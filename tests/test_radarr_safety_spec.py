#!/usr/bin/env python3
"""
<summary>
Spec tests for the Radarr safety rules: the configuration defaults to a dry
run, a dry run never removes anything, and the Remove button handler asks first
and only removes what Radarr holds.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: the Kodi modules are stubbed in
sys.modules and the real service module is imported. The helper is built without
its constructor and every collaborator is replaced on the instance with a
recorder. The Radarr file lives in a temporary folder. Each check prints one
PASS or FAIL line and the script exits 1 when any check fails. Every host, key
and title is invented.

Usage:
    python3 tests/test_radarr_safety_spec.py
</remarks>
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
TMP = tempfile.mkdtemp(prefix="functional-radarr-spec-")
CONFIG_PATH = os.path.join(TMP, "radarr.json")
FAILURES = []

# What the dialogs were asked, newest last, and how the confirm is answered.
ORDER = []
DIALOG = {"yes": True}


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
    """<summary>A dialog that records the confirm and the final message.</summary>"""

    def yesno(self, *a, **k):
        """<summary>Records the question and answers as DIALOG says.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>
        <returns>DIALOG["yes"].</returns>"""
        ORDER.append("yesno")
        return DIALOG["yes"]

    def ok(self, *a, **k):
        """<summary>Records the closing message.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>
        <returns>True.</returns>"""
        ORDER.append("ok")
        return True

    def notification(self, *a, **k):
        """<summary>Ignores a toast.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>"""


class _Progress:
    """<summary>A progress dialog that is never cancelled.</summary>"""

    def create(self, *a, **k):
        """<summary>Opens it.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>"""
        ORDER.append("progress")

    def update(self, *a, **k):
        """<summary>Updates it.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>"""

    def iscanceled(self):
        """<summary>Never cancelled.</summary>
        <returns>False.</returns>"""
        return False

    def close(self):
        """<summary>Closes it.</summary>"""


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


class _File:
    """<summary>xbmcvfs.File over a real file.</summary>"""

    def __init__(self, path, mode="r"):
        """<summary>Opens the real file.</summary>
        <param name="path">The path.</param>
        <param name="mode">r or w.</param>
        <exception cref="OSError">When the file cannot be opened.</exception>"""
        self._fh = open(path, "rb" if "r" in mode else "wb")

    def __enter__(self):
        """<summary>Context entry.</summary>
        <returns>The file.</returns>"""
        return self

    def __exit__(self, *exc):
        """<summary>Context exit.</summary>
        <param name="exc">Ignored.</param>
        <returns>False.</returns>"""
        self.close()
        return False

    def read(self, cap=0):
        """<summary>Reads text.</summary>
        <param name="cap">Maximum size, 0 for all.</param>
        <returns>The text.</returns>"""
        return self.readBytes(cap).decode("utf-8", "replace")

    def readBytes(self, cap=0):  # noqa: N802 (Kodi API)
        """<summary>Reads bytes.</summary>
        <param name="cap">Maximum size, 0 for all.</param>
        <returns>The bytes.</returns>"""
        return self._fh.read(cap) if cap else self._fh.read()

    def write(self, data):
        """<summary>Writes data.</summary>
        <param name="data">Text or bytes.</param>
        <returns>True.</returns>"""
        self._fh.write(data.encode("utf-8") if isinstance(data, str) else data)
        return True

    def close(self):
        """<summary>Closes the file.</summary>"""
        self._fh.close()


def _load_strings():
    """
    <summary>Reads the skin's English strings, some of which are format templates.</summary>
    <returns>A dict of string id to text.</returns>
    """
    table, sid = {}, None
    path = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith('msgctxt "#'):
                sid = int(line.split("#", 1)[1].split('"', 1)[0])
            elif line.startswith("msgid ") and sid is not None:
                table[sid] = json.loads(line[len("msgid "):])
                sid = None
    return table


STRINGS = _load_strings()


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
    xbmc.getLocalizedString = lambda sid: STRINGS.get(sid, "")
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.Monitor = _Monitor
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
    xbmcgui.Dialog = _Dialog
    xbmcgui.DialogProgress = _Progress
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
        "info", "warning", "error")
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
        getLocalizedString=lambda sid: STRINGS.get(sid, ""), getAddonInfo=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda _p: CONFIG_PATH
    xbmcvfs.exists = lambda p: os.path.exists(p)
    xbmcvfs.mkdirs = lambda _p: True
    xbmcvfs.File = _File
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


service = _install()
URL = "http://radarr.example.test:7878"


def bare():
    """
    <summary>Builds a helper without running its constructor.</summary>
    <returns>A FunctionalHelper with an empty Radarr cache.</returns>
    """
    helper = service.FunctionalHelper.__new__(service.FunctionalHelper)
    helper._radarr = None
    return helper


def clear_config():
    """
    <summary>Removes whatever sits at the Radarr file path, file or folder.</summary>
    """
    if os.path.isdir(CONFIG_PATH):
        shutil.rmtree(CONFIG_PATH)
    elif os.path.exists(CONFIG_PATH):
        os.remove(CONFIG_PATH)


def config_with(text):
    """
    <summary>Writes the Radarr file, reads it through the helper.</summary>
    <param name="text">The file text, or None for no file, or "DIR" for an unreadable one.</param>
    <returns>(config or None, error or None).</returns>
    """
    clear_config()
    if text == "DIR":
        os.mkdir(CONFIG_PATH)
    elif text is not None:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            fh.write(text)
    helper = bare()
    try:
        return helper._radarr_config(), None
    except Exception as exc:  # noqa: BLE001
        return None, exc


def test_config():
    """
    <summary>Only the JSON literal false turns the dry run off.</summary>
    """
    def doc(dry):
        """<summary>A config file body with the given dry_run text.</summary>
        <param name="dry">The raw JSON text for dry_run.</param>
        <returns>The file text.</returns>"""
        return '{"url": "%s", "key": "abc123", "dry_run": %s}' % (URL, dry)

    cases = (("a missing file", None), ("an unreadable file", "DIR"),
             ("invalid JSON", "{nope"), ("an empty file", ""),
             ("a JSON list", "[]"), ("a JSON number", "5"), ("a JSON string", '"x"'),
             ("a JSON null", "null"),
             ("a missing dry_run", '{"url": "%s", "key": "abc123"}' % URL),
             ("dry_run null", doc("null")), ("dry_run 0", doc("0")),
             ("dry_run \"false\"", doc('"false"')), ("dry_run \"no\"", doc('"no"')),
             ("dry_run true", doc("true")))
    for label, text in cases:
        cfg, err = config_with(text)
        check("%s gives dry_run True" % label,
              err is None and isinstance(cfg, dict) and cfg.get("dry_run") is True,
              "err=%r cfg=%r" % (err, cfg))
    cfg, err = config_with(doc("false"))
    check("dry_run false gives dry_run False",
          err is None and isinstance(cfg, dict) and cfg.get("dry_run") is False,
          "err=%r cfg=%r" % (err, cfg))
    check("a good file gives its url and key",
          bool(cfg) and cfg.get("url") == URL and cfg.get("key") == "abc123", repr(cfg))
    helper = bare()
    clear_config()
    try:
        cfg = helper._radarr_config()
        check("the result carries url, key and dry_run",
              all(k in cfg for k in ("url", "key", "dry_run")), repr(cfg))
    except Exception as exc:  # noqa: BLE001
        check("the result carries url, key and dry_run", False, repr(exc))
    clear_config()


def test_remove_movie():
    """
    <summary>A dry run removal raises and sends nothing.</summary>
    """
    helper = bare()
    requests = []
    helper._radarr_request = lambda *a, **k: requests.append((a, k)) or {}
    cfg = {"url": URL, "key": "abc123", "dry_run": True}
    raised = None
    try:
        helper._radarr_remove_movie(cfg, {"id": 10, "tmdbId": 1, "sizeOnDisk": 5})
    except RuntimeError as exc:
        raised = exc
    except Exception as exc:  # noqa: BLE001
        raised = exc
    check("_radarr_remove_movie raises RuntimeError in a dry run",
          isinstance(raised, RuntimeError), repr(raised))
    check("_radarr_remove_movie makes no request in a dry run", not requests, repr(requests))


class Rig:
    """<summary>A helper wired to recorders for one run of the button handler.</summary>"""

    def __init__(self, dry, radarr=True, url=URL, key="abc123", tmdbs=(1, 2, 3),
                 held=None, outcome=None, identify_none=()):
        """
        <summary>Builds the helper, the list and the recorders.</summary>
        <param name="dry">The dry_run flag.</param>
        <param name="radarr">Whether the list is tied to Radarr.</param>
        <param name="url">The configured url.</param>
        <param name="key">The configured key.</param>
        <param name="tmdbs">The TMDB id of each list item, in order.</param>
        <param name="held">The TMDB ids Radarr holds, default all of tmdbs.</param>
        <param name="outcome">TMDB id to True, False or "raise" for the removal.</param>
        <param name="identify_none">TMDB ids whose item cannot be identified.</param>
        """
        self.items = [{"dbtype": "movie", "dbid": 100 + t, "file": "/media/f%d.mkv" % t,
                       "label": "Film %d" % t} for t in tmdbs]
        self.original = copy.deepcopy(self.items)
        self.lst = {"name": "Tidy", "radarr": radarr, "items": self.items}
        held = tmdbs if held is None else held
        outcome = outcome or {}
        self.removed, self.requests, self.saves, self.movies_calls = [], [], [], []
        h = bare()
        self.helper = h
        h._lists_lock = threading.RLock()
        h._lists_selected = lambda: (0, self.lst)
        h._radarr_config = lambda force=False: {"url": url, "key": key, "dry_run": dry}
        by_dbid = {100 + t: t for t in tmdbs}

        def identify(item):
            """<summary>Maps an item to its film.</summary>
            <param name="item">The list item.</param>
            <returns>(film, reason).</returns>"""
            t = by_dbid[item["dbid"]]
            if t in identify_none:
                return None, "unknown"
            return {"title": "Film %d" % t, "tmdb": t, "imdb": "tt%07d" % t}, ""

        def movies(cfg):
            """<summary>Radarr's films.</summary>
            <param name="cfg">The config.</param>
            <returns>(by_tmdb, by_imdb).</returns>"""
            ORDER.append("movies")
            self.movies_calls.append(cfg)
            return ({t: {"id": 10 + t, "tmdbId": t, "sizeOnDisk": 1000} for t in held}, {})

        def remove(cfg, movie):
            """<summary>Records and answers one removal.</summary>
            <param name="cfg">The config.</param>
            <param name="movie">The Radarr record.</param>
            <returns>True when gone.</returns>
            <exception cref="RuntimeError">When the case says the removal fails.</exception>"""
            ORDER.append("remove")
            self.removed.append(movie["tmdbId"])
            what = outcome.get(movie["tmdbId"], True)
            if what == "raise":
                raise RuntimeError("refused")
            return what

        h._radarr_identify = identify
        h._radarr_movies = movies
        h._radarr_remove_movie = remove
        h._radarr_request = lambda cfg, method, path, query=None: self.requests.append(
            (method, path)) or {}
        h._radarr_log = lambda *a, **k: None
        h._lists_save = lambda *a, **k: self.saves.append(1) or True
        h._lists_notify = lambda *a, **k: None

    def run(self, yes):
        """
        <summary>Presses the button.</summary>
        <param name="yes">The answer to the confirm.</param>
        <returns>The exception raised, or None.</returns>
        """
        del ORDER[:]
        DIALOG["yes"] = yes
        try:
            self.helper._radarr_remove_list()
        except Exception as exc:  # noqa: BLE001
            return exc
        return None

    def deletes(self):
        """<summary>The DELETE requests sent.</summary>
        <returns>A list of (method, path).</returns>"""
        return [r for r in self.requests if str(r[0]).upper() == "DELETE"]


def test_button():
    """
    <summary>The Remove button handler contract.</summary>
    """
    rig = Rig(dry=True)
    err = rig.run(True)
    check("dry run, confirmed: no removal and no DELETE",
          err is None and not rig.removed and not rig.deletes(), "err=%r removed=%r" % (err, rig.removed))
    check("dry run, confirmed: the list's items are unchanged", rig.lst["items"] == rig.original)
    check("dry run, confirmed: nothing is saved", not rig.saves)

    rig = Rig(dry=False)
    err = rig.run(False)
    check("live, answered No: Radarr's films are never read",
          err is None and not rig.movies_calls, repr(err))
    check("live, answered No: nothing is removed", not rig.removed and not rig.deletes())
    check("live, answered No: items unchanged", rig.lst["items"] == rig.original)

    rig = Rig(dry=False, outcome={2: False, 3: "raise"})
    err = rig.run(True)
    check("live, Yes: one removal per matched film",
          err is None and sorted(rig.removed) == [1, 2, 3], "err=%r removed=%r" % (err, rig.removed))
    left = [i["dbid"] for i in rig.lst["items"]]
    check("live, Yes: the film that was removed leaves the list", 101 not in left, repr(left))
    check("live, Yes: a film whose removal returned False stays", 102 in left, repr(left))
    check("live, Yes: a film whose removal raised stays", 103 in left, repr(left))

    rig = Rig(dry=False, radarr=False)
    del ORDER[:]
    err = rig.run(True)
    check("a list not tied to Radarr: no dialog at all",
          err is None and "yesno" not in ORDER and "progress" not in ORDER and "ok" not in ORDER,
          "err=%r order=%r" % (err, ORDER))
    check("a list not tied to Radarr: no read, no removal, no change",
          not rig.movies_calls and not rig.removed and rig.lst["items"] == rig.original and not rig.saves)

    for label, kw in (("no url", {"url": ""}), ("no key", {"key": ""})):
        rig = Rig(dry=False, **kw)
        err = rig.run(True)
        check("%s: no confirm" % label, err is None and "yesno" not in ORDER,
              "err=%r order=%r" % (err, ORDER))
        check("%s: no removal" % label, not rig.removed and not rig.deletes())

    rig = Rig(dry=False, held=(1, 3))
    err = rig.run(True)
    left = [i["dbid"] for i in rig.lst["items"]]
    check("a film Radarr does not hold is not removed", err is None and 2 not in rig.removed,
          "err=%r removed=%r" % (err, rig.removed))
    check("a film Radarr does not hold stays on the list", 102 in left, repr(left))

    rig = Rig(dry=False, identify_none=(2,))
    err = rig.run(True)
    check("an item that cannot be identified is not removed and stays",
          err is None and 2 not in rig.removed and 102 in [i["dbid"] for i in rig.lst["items"]],
          "err=%r removed=%r" % (err, rig.removed))

    rig = Rig(dry=False)
    err = rig.run(True)
    check("live: the confirm comes before Radarr's films are read",
          err is None and "yesno" in ORDER and "movies" in ORDER
          and ORDER.index("yesno") < ORDER.index("movies"), "order=%r" % ORDER)
    check("live: the confirm comes before any removal",
          "remove" in ORDER and ORDER.index("yesno") < ORDER.index("remove"), "order=%r" % ORDER)
    check("live: the handler ends with an ok dialog", ORDER and ORDER[-1] == "ok", "order=%r" % ORDER)


def main():
    """
    <summary>Runs every test group.</summary>
    <returns>The process exit code.</returns>
    """
    for fn in (test_config, test_remove_movie, test_button):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            check("%s ran to the end" % fn.__name__, False, repr(exc))
    shutil.rmtree(TMP, ignore_errors=True)
    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
