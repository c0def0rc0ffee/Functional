#!/usr/bin/env python3
"""
<summary>
Tests for the sanitised log export (roadmap item 27) beyond the spec test:
Kodi's own virtual paths survive the scrub, a clock time with
milliseconds and a commit id are left alone, a real looking Kodi log
built here comes out with no address, host, home path, login name or key
in it, the placeholders are never counted twice, and the worker's copy
opens with the header and the counts it claims.
</summary>
<remarks>
No Kodi is needed. The xbmc modules are stubbed before the real service.py
is imported, so scrub_log and _export_log_worker are the shipped code.
Every value in this file is invented or from the documentation ranges.
Exits non zero when a check fails.
Usage:
    python3 tests/test_log_export.py
</remarks>
"""
import os
import re
import sys
import types

# private and carrier grade addresses the scrubber must remove, built at run
# time from their parts so no such address is written into this file
PRIVATE_A = ".".join(("10", "1", "2", "3"))
PRIVATE_B = ".".join(("172", "16", "5", "6"))
PRIVATE_C = ".".join(("192", "168", "0", "9"))
CGNAT_A = ".".join(("100", "64", "0", "1"))
LINK_LOCAL_6 = ":".join(("fe80", "", "1a2b", "3c4d", "5e6f", "7a8b"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []
FILES = {}
WRITTEN = {}


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


class _File:
    """<summary>Stand in for xbmcvfs.File over FILES (reads) and WRITTEN (writes).</summary>"""

    def __init__(self, path, mode="r"):
        """<summary>Remembers the path and mode.</summary>"""
        self.path, self.mode = path, mode

    def __enter__(self):
        """<summary>Returns itself.</summary>"""
        return self

    def __exit__(self, *_a):
        """<summary>Nothing to close.</summary>"""

    def readBytes(self, _cap):  # noqa: N802 (Kodi API)
        """<summary>The stored bytes, or raises OSError for an unknown path.</summary>"""
        if self.path not in FILES:
            raise OSError("no such file")
        return bytearray(FILES[self.path])

    def write(self, data):
        """<summary>Keeps what was written.</summary>"""
        WRITTEN[self.path] = WRITTEN.get(self.path, b"") + (data if isinstance(data, bytes) else data.encode("utf-8"))
        return True


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda _text: False
    xbmc.getInfoLabel = lambda _label: ""
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, _id=0: None,
                                         "getProperty": lambda self, _k: "",
                                         "setProperty": lambda self, _k, _v: None,
                                         "clearProperty": lambda self, _k: None})
    xbmcgui.Dialog = type("Dialog", (), {"notification": lambda self, *a, **k: None})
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
    xbmcvfs.File = _File
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


SAMPLE_LOG = """2026-12-03 18:03:34.384 T:268392    info <general>: Kodi compiled 2026-11-01 by GCC 14.2.0 for Linux x86 64-bit
2026-12-03 18:03:34.385 T:268392    info <general>: Running on Linux Mint 22.1, kernel: Linux x86 64-bit version 6.8.0
2026-12-03 18:03:34.386 T:268392    info <general>: Host CPU: 13th Gen, 8 cores available
2026-12-03 18:03:34.390 T:268392    info <general>: special://home/ is mapped to: /home/someone/.kodi/
2026-12-03 18:03:34.391 T:268392    info <general>: special://logpath/ is mapped to: /home/someone/.kodi/temp/
2026-12-03 18:03:35.100 T:268401    info <general>: EventServer: listening on 0.0.0.0:9777
2026-12-03 18:03:36.200 T:268410    info <general>: [plugin.video.jellyfin] server http://media.example.test:8096 user someone token 0123456789abcdef0123456789abcdef
2026-12-03 18:03:36.300 T:268410    info <general>: [plugin.video.jellyfin] {"ServerName":"somebox","LocalAddress":"http://@PRIVATE_A@:8096","Id":"123e4567e89b12d3a456426614174000"}
2026-12-03 18:03:37.000 T:268392    info <general>: Loading skin file: Home.xml, load type: KEEP_IN_MEMORY
2026-12-03 18:03:37.500 T:268392    info <general>: [functional/helper] service start, skin.functional 0.23.40, Python 3.14.4
2026-12-03 18:03:38.000 T:268392    info <general>: CSkinInfo: image://https%3a%2f%2fmedia.example.test%3a8096%2fItems%2fabc%2fImages%2fBackdrop/ cached as special://thumbnails/a/abc.jpg
2026-12-03 18:03:39.000 T:268392    info <general>: VideoPlayer: Opening: smb://nas.example.test/films/Some Film (2001)/film.mkv
2026-12-03 18:03:40.000 T:268392    info <general>: Interface @LINK_LOCAL_6@%eth0 and 2001:db8::1 up, mac 02:00:5e:00:53:01
2026-12-03 18:03:41.000 T:268392    info <general>: git:20261101-abc1234 commit abc1234
""".replace("@PRIVATE_A@", PRIVATE_A).replace("@LINK_LOCAL_6@", LINK_LOCAL_6)


def test_virtual_paths_and_times_stay(service):
    """<summary>special://, image://, plugin://, a clock time with milliseconds, a version and a commit id are left as they are.</summary>"""
    print("running test_virtual_paths_and_times_stay")
    out, counts = service.scrub_log(SAMPLE_LOG, ["somebox", "someone"])
    for keep in ("special://home/", "special://logpath/", "special://thumbnails/a/abc.jpg", "image://",
                 "18:03:34.384", "Python 3.14.4", "commit abc1234", "0.0.0.0:9777", "Home.xml"):
        if keep not in out:
            fail("%r should have survived the scrub" % keep)


def test_sample_log_comes_out_clean(service):
    """<summary>The invented Kodi log comes out with no host, address, home path, login name, key or id in it.</summary>"""
    print("running test_sample_log_comes_out_clean")
    out, counts = service.scrub_log(SAMPLE_LOG, ["somebox", "someone"])
    for gone in ("media.example.test", "nas.example.test", "/home/someone", "someone", "somebox", PRIVATE_A,
                 LINK_LOCAL_6[:10], "2001:db8::1", "02:00:5e:00:53:01", "0123456789abcdef0123456789abcdef",
                 "123e4567e89b12d3a456426614174000", "Some Film"):
        if re.search(r"(?<![\w-])" + re.escape(gone) + r"(?![\w-])", out):
            fail("%r is still in the scrubbed log" % gone)
    for kind in ("address", "host", "path", "name", "key", "id"):
        if counts[kind] <= 0:
            fail("the sample should have counted at least one %s, got %d" % (kind, counts[kind]))


def test_placeholders_are_never_counted_twice(service):
    """<summary>Scrubbing a scrubbed log changes nothing and counts nothing.</summary>"""
    print("running test_placeholders_are_never_counted_twice")
    out, _ = service.scrub_log(SAMPLE_LOG, ["somebox", "someone"])
    again, counts = service.scrub_log(out, ["somebox", "someone"])
    if again != out:
        fail("a second scrub changed the text")
    if any(counts.values()):
        fail("a second scrub counted replacements: %r" % counts)


def test_worker_writes_header_and_counts(service):
    """<summary>The worker's copy opens with the header line and its counts match what scrub_log reports, and the folder is never logged.</summary>"""
    print("running test_worker_writes_header_and_counts")
    cls = next(c for c in vars(service).values() if isinstance(c, type) and "_export_log_worker" in vars(c))
    h = object.__new__(cls)
    toasts = []
    h._export_notify = lambda text, error=False: toasts.append((text, error))
    logged = []
    service._dlog = lambda msg, *a, **k: logged.append(msg)
    service._L = lambda sid: {32033: "Sanitised copy made on {0}. Removed: {1} addresses, {2} hosts, {3} paths, {4} names, {5} keys, {6} ids.",
                              32031: "written, {0} removed", 32032: "could not"}.get(sid, str(sid))
    service.socket.gethostname = lambda: "somebox"
    saved = dict(os.environ)
    os.environ["USER"] = "someone"
    FILES.clear()
    WRITTEN.clear()
    FILES[cls.LOG_SOURCE] = SAMPLE_LOG.encode("utf-8")
    try:
        h._export_log_worker("/exports/here")
    finally:
        os.environ.clear()
        os.environ.update(saved)
    if len(WRITTEN) != 1:
        fail("expected one file written, got %r" % list(WRITTEN))
        return
    path, data = next(iter(WRITTEN.items()))
    if not path.startswith("/exports/here/kodi-sanitised-") or not path.endswith(".log"):
        fail("unexpected file name %r" % path)
    text = data.decode("utf-8")
    head, body = text.split("\n\n", 1)
    expected, counts = service.scrub_log(SAMPLE_LOG, ["somebox", "someone"])
    if body != expected:
        fail("the body is not scrub_log's output")
    for kind in ("address", "host", "path", "name", "key", "id"):
        if " %d " % counts[kind] not in head + " ":
            fail("the header does not carry the %s count %d: %r" % (kind, counts[kind], head))
    if not toasts or toasts[0][1]:
        fail("the success toast was not shown: %r" % toasts)
    if any("/exports/here" in m for m in logged):
        fail("the folder was written to the log")


def test_short_write_and_network_question(service):
    """<summary>A write that returns False is a failure toast, and a share destination is asked about first and honoured when declined.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_short_write_and_network_question")
    cls = next(c for c in vars(service).values() if isinstance(c, type) and "_export_log_worker" in vars(c))
    h = object.__new__(cls)
    toasts = []
    h._export_notify = lambda text, error=False: toasts.append((text, error))
    service._dlog = lambda msg, *a, **k: None
    service._L = lambda sid: str(sid)
    FILES.clear(); WRITTEN.clear(); FILES[cls.LOG_SOURCE] = b"a line\n"
    real_write = _File.write
    _File.write = lambda self, data: False
    try:
        h._export_log_worker("/exports/")
    finally:
        _File.write = real_write
    if not toasts or not toasts[0][1]:
        fail("a False from write should toast an error: %r" % toasts)
    asked = []
    service.xbmcgui.Dialog = type("Dialog", (), {"yesno": lambda self, *a: asked.append(a) or False,
                                                  "notification": lambda self, *a, **k: None})
    toasts.clear(); WRITTEN.clear()
    h._export_log_worker("smb://nas.example.test/share/")
    if not asked:
        fail("a share destination was not asked about")
    if WRITTEN or toasts:
        fail("a declined share question still wrote or toasted: %r %r" % (list(WRITTEN), toasts))
    h._export_log_worker("special://home/")
    if len(asked) != 1:
        fail("a special:// folder should not be asked about")


if __name__ == "__main__":
    svc = _stub_kodi()
    test_virtual_paths_and_times_stay(svc)
    test_sample_log_comes_out_clean(svc)
    test_placeholders_are_never_counted_twice(svc)
    test_worker_writes_header_and_counts(svc)
    test_short_write_and_network_question(svc)
    if FAILURES:
        print("test_log_export: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_log_export: all checks passed")
