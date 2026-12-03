#!/usr/bin/env python3
"""
<summary>
Tests for the faults a review before 1.0.0 found in the helper service and
the phone page, one test per fault, so none of them can come back unseen.
</summary>
<remarks>
Run on its own, as build_zip.py runs it:

    python3 tests/test_review_fixes.py

It exits 1 when any check fails. Kodi is stubbed; the two tests that use a
socket bind the loopback address on a port the system picks.

What is covered: the phone page posts what the server accepts; a connection
to the phone page has a total time limit; a port the server will not use is
cleared from its settings row; the page's Home properties are put back
after a skin reload; a wallpaper that could not be sampled is tried again
after the wait and not before; a failure inside the sampler counts as one;
the clearance defaults are written only into this skin's strings; a Radarr
request refuses a redirect, so its key reaches no other host; a live Radarr
removal sends the one request it should and a dry run sends none; and an
over long log gives its newest part.
</remarks>
"""

import ast
import http.server
import os
import re
import socket
import sys
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []
COND = {}
INFO = {}
PROPS = {}
BUILTINS = []
SKIN_DIR = ["skin.functional"]


def check(name, ok, detail=""):
    """
    <summary>Records one check; the run carries on so every miss is listed.</summary>
    <param name="name">What is being checked.</param>
    <param name="ok">True when it held.</param>
    <param name="detail">What was seen, shown on a failure.</param>
    """
    if ok:
        print("PASS: " + name)
    else:
        FAILURES.append(name)
        print("FAIL: %s (%s)" % (name, detail))


def stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda text: COND.get(text, False)
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda text, *a, **k: BUILTINS.append(text)
    xbmc.getSkinDir = lambda: SKIN_DIR[0]
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, _id=0: None,
                                         "getProperty": lambda self, k: PROPS.get(k, ""),
                                         "setProperty": lambda self, k, v: PROPS.__setitem__(k, v),
                                         "clearProperty": lambda self, k: PROPS.pop(k, None)})
    xbmcgui.Dialog = type("Dialog", (), {"notification": lambda self, *a, **k: None})
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
        "info", "warning", "error")
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
        getLocalizedString=lambda _sid: "", getAddonInfo=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p
    xbmcvfs.exists = lambda p: True
    xbmcvfs.mkdirs = lambda _p: True
    xbmcvfs.File = None
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    service._dlog = lambda *a, **k: None
    return service


def helper_class(service):
    """
    <summary>The helper class, found by a method only it has.</summary>
    <param name="service">The imported service module.</param>
    <returns>The class.</returns>
    """
    return next(c for c in vars(service).values() if isinstance(c, type) and "update_phone_keyboard" in vars(c))


def bare(service):
    """
    <summary>A helper made without its __init__, for a test to give only the state it needs.</summary>
    <param name="service">The imported service module.</param>
    <returns>The instance.</returns>
    """
    return object.__new__(helper_class(service))


class FakeServer:
    """<summary>Stand in for PhoneServer that records its life and binds nothing.</summary>"""

    made = []

    def __init__(self, address, port, token, field_open, deliver):
        """
        <summary>Records the construction.</summary>
        <param name="address">The address it would bind.</param>
        <param name="port">The port it would bind.</param>
        <param name="token">The page token.</param>
        <param name="field_open">Unused here.</param>
        <param name="deliver">Unused here.</param>
        """
        self.address, self.port, self.token = address, port, token
        FakeServer.made.append(self)

    @property
    def url(self):
        """<summary>The address the code carries.</summary>"""
        return "http://%s:%d/?t=%s" % (self.address, self.port, self.token)

    def stop(self):
        """<summary>Nothing to stop.</summary>"""


def test_page_posts_what_the_server_takes(pk):
    """
    <summary>The page's script posts JSON to /type with the token, the text and the done flag.</summary>
    <param name="pk">The phone_keyboard module.</param>
    <remarks>The server answers 404 to any other path, 415 to any other
    content type and 403 without the token, so a slip in any of the three
    would make every send from a phone fail.</remarks>
    """
    page = pk.PAGE
    call = re.search(r"fetch\(\s*'([^']*)'\s*,\s*\{(.*?)\}\s*\)\s*\}?\s*\)", page, re.S)
    check("the page calls fetch", call is not None)
    if call is None:
        return
    check("the page posts to /type", call.group(1) == "/type", call.group(1))
    whole = page[call.start():call.start() + 400]
    check("the page posts with the POST method", re.search(r"method\s*:\s*'POST'", whole) is not None, whole)
    check("the page says its body is JSON",
          re.search(r"'Content-Type'\s*:\s*'application/json'", whole) is not None, whole)
    body = re.search(r"JSON\.stringify\(\{(.*?)\}\)", whole, re.S)
    check("the page sends a JSON object", body is not None, whole)
    if body is not None:
        fields = body.group(1)
        check("the body carries the token as t", re.search(r"\bt\s*:\s*token\b", fields) is not None, fields)
        check("the body carries the text", re.search(r"\btext\s*:", fields) is not None, fields)
        check("the body carries the done flag", re.search(r"\bdone\s*:", fields) is not None, fields)


def test_connection_has_a_total_time_limit(pk):
    """
    <summary>A client that sends a byte now and then is cut off after CONNECTION_MAX.</summary>
    <param name="pk">The phone_keyboard module.</param>
    <remarks>The socket timeout is per read, so without a total limit such
    a client holds its request slot for ever, and eight of them hold every
    slot with no token needed.</remarks>
    """
    check("CONNECTION_MAX is a sensible number of seconds", 5 <= pk.CONNECTION_MAX <= 60, repr(pk.CONNECTION_MAX))
    kept = pk.CONNECTION_MAX
    pk.CONNECTION_MAX = 1.0
    server = pk.PhoneServer("127.0.0.1", 0, "tokentokentok", lambda: True, lambda _t, _d: None)
    closed_after = None
    try:
        sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
        sock.settimeout(0.2)
        start = time.monotonic()
        sock.sendall(b"GET / HT")
        while time.monotonic() - start < 6:
            try:
                if sock.recv(64) == b"":
                    closed_after = time.monotonic() - start
                    break
            except socket.timeout:
                pass
            except OSError:
                closed_after = time.monotonic() - start
                break
            try:
                sock.sendall(b"T")
            except OSError:
                closed_after = time.monotonic() - start
                break
        sock.close()
    finally:
        server.stop()
        pk.CONNECTION_MAX = kept
    check("a trickling client is cut off", closed_after is not None, "still connected after 6 s")
    if closed_after is not None:
        check("it is cut off soon after the limit", closed_after < 4, "%.1f s" % closed_after)


def phone_helper(service):
    """
    <summary>A bare helper with the phone state set, its property writes going to PROPS as the real ones do.</summary>
    <param name="service">The imported service module.</param>
    <returns>(helper, skin strings written): the list holds (key, value) pairs.</returns>
    """
    h = bare(service)
    h._phone_server = None
    h._phone_url = ""
    h._phone_retry_at = 0.0
    h._phone_said = ""
    h._phone_announce = lambda server: (PROPS.__setitem__("phone_keyboard_qr", "code.png"),
                                        PROPS.__setitem__("phone_keyboard_address", "%s:%d" % (server.address, server.port)),
                                        setattr(h, "_phone_code", "code.png"), setattr(h, "_phone_url", server.url))
    writes = []

    def skin_string(key, value=""):
        """
        <summary>Records a skin string write and makes it readable back.</summary>
        <param name="key">The name.</param>
        <param name="value">The value.</param>
        """
        writes.append((key, value))
        INFO["Skin.String(%s)" % key] = value

    service._set_skin_string = skin_string
    service.phone_keyboard.PhoneServer = FakeServer
    service.phone_keyboard.lan_address = lambda: "192.0.2.10"
    COND["Skin.HasSetting(phone_keyboard)"] = True
    return h, writes


def test_port_out_of_range_is_cleared(service):
    """
    <summary>A stored port the server will not use is cleared, so the settings row shows the port in use.</summary>
    <param name="service">The imported service module.</param>
    """
    for stored in ("80", "70000", "words"):
        PROPS.clear()
        FakeServer.made.clear()
        h, writes = phone_helper(service)
        INFO["Skin.String(phone_port)"] = stored
        INFO["Skin.String(phone_token)"] = "tokentokentok"
        h.update_phone_keyboard()
        check("port %s: the server uses the default port" % stored,
              FakeServer.made and FakeServer.made[-1].port == service.phone_keyboard.DEFAULT_PORT,
              repr([s.port for s in FakeServer.made]))
        check("port %s: the stored value is cleared" % stored, ("phone_port", "") in writes, repr(writes))
    PROPS.clear()
    FakeServer.made.clear()
    h, writes = phone_helper(service)
    INFO["Skin.String(phone_port)"] = "9000"
    h.update_phone_keyboard()
    check("port 9000 is used as it is", FakeServer.made and FakeServer.made[-1].port == 9000)
    check("port 9000 is not rewritten", not [w for w in writes if w[0] == "phone_port"], repr(writes))


def test_phone_properties_come_back_after_a_reload(service):
    """
    <summary>The page's two Home properties are put back on the next tick when a skin reload has dropped them.</summary>
    <param name="service">The imported service module.</param>
    """
    PROPS.clear()
    FakeServer.made.clear()
    h, _writes = phone_helper(service)
    h._theme_prop = helper_class(service)._theme_prop
    INFO["Skin.String(phone_port)"] = ""
    INFO["Skin.String(phone_token)"] = "tokentokentok"
    h.update_phone_keyboard()
    check("the first tick publishes the address", PROPS.get("phone_keyboard_address", "").startswith("192.0.2.10:"),
          repr(PROPS))
    PROPS.clear()   # what a skin reload does
    h.update_phone_keyboard()
    check("the address is back after a reload", PROPS.get("phone_keyboard_address", "").startswith("192.0.2.10:"),
          repr(PROPS))
    check("the code is back after a reload", PROPS.get("phone_keyboard_qr") == "code.png", repr(PROPS))
    check("no second server was made", len(FakeServer.made) == 1, repr(len(FakeServer.made)))


def test_wallpaper_is_tried_again_after_the_wait(service):
    """
    <summary>A picture that could not be sampled is sampled again once WALL_RETRY_SECS has passed, and not before, while it stays on show.</summary>
    <param name="service">The imported service module.</param>
    """
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("SKIP: Pillow is not on this machine, the wallpaper tests need it")
        return
    PROPS.clear()
    h = bare(service)
    h._wall_pick = "wallpaper"
    h._wall_source = None
    h._wall_thread = None
    h._wall_cache = {}
    h._wall_failed = {}
    h._theme_prop = lambda key, value: PROPS.__setitem__(key, value)
    calls = []

    def worker(source):
        """
        <summary>Stands in for the sampler: notes the call and fails, as an unreadable picture does.</summary>
        <param name="source">The picture asked for.</param>
        """
        calls.append(source)
        h._wall_failed[source] = time.monotonic()

    h._wall_worker = worker
    INFO["Skin.String(accent_color)"] = "wallpaper"
    PROPS["home_bg_fanart"] = "image://picture-one/"

    def tick():
        """<summary>One pass of the ticker, waiting for any sampler thread it started.</summary>"""
        h.update_wallpaper_accent()
        if h._wall_thread is not None:
            h._wall_thread.join(5)

    tick()
    check("the picture is sampled when it first shows", calls == ["image://picture-one/"], repr(calls))
    tick()
    tick()
    check("a failed picture is not sampled again at once", len(calls) == 1, repr(calls))
    h._wall_failed["image://picture-one/"] = time.monotonic() - h.WALL_RETRY_SECS - 1
    tick()
    check("a failed picture still on show is sampled again after the wait", len(calls) == 2, repr(calls))
    h._wall_cache["image://picture-one/"] = "FF336699"
    published = []
    h._wall_publish = published.append
    tick()
    check("a sampled picture is published without another sample",
          published == ["FF336699"] and len(calls) == 2, repr((published, calls)))


def test_sampler_failure_counts_as_a_failure(service):
    """
    <summary>An exception inside the sampler is noted in _wall_failed, so the ticker waits before the next try.</summary>
    <param name="service">The imported service module.</param>
    """
    try:
        import PIL  # noqa: F401
    except ImportError:
        return
    h = bare(service)
    h._wall_pick = "wallpaper"
    h._wall_source = "image://picture-two/"
    h._wall_cache = {}
    h._wall_failed = {}

    def read(_source):
        """<summary>Stands in for the reader and raises, as a broken file layer would.</summary>"""
        raise RuntimeError("no such picture")

    h._wall_read = read
    h._wall_worker("image://picture-two/")
    check("a sampler that raised is noted as failed", "image://picture-two/" in h._wall_failed, repr(h._wall_failed))
    check("a non JPEG pixel limit is set", 1000 * 1000 <= h.WALL_PIXELS_MAX <= 100 * 1000 * 1000,
          repr(h.WALL_PIXELS_MAX))


def test_clearance_defaults_wait_for_this_skin(service):
    """
    <summary>The clearance defaults are written only once this skin is live, never into another skin's strings.</summary>
    <param name="service">The imported service module.</param>
    """
    cls = helper_class(service)
    tree = ast.parse(open(os.path.join(SKIN, "service.py"), encoding="utf-8").read())
    init = next(node for klass in ast.walk(tree) if isinstance(klass, ast.ClassDef) and klass.name == cls.__name__
                for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    bare_calls = [stmt for stmt in init.body if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
                  and getattr(stmt.value.func, "attr", "") in ("_bootstrap_layout_defaults", "_migrate_bg_mode")]
    check("__init__ does not write the defaults unconditionally", not bare_calls,
          repr([c.value.func.attr for c in bare_calls]))

    h = bare(service)
    h._bg_seed_pending = True
    h._bg_seed_skin = "skin.other"
    h._bg_seed_fresh = False
    h._layout_seed_pending = True
    service._set_skin_string = lambda key, value="": BUILTINS.append("string %s=%s" % (key, value))
    for key in ("infobar_clearance_top", "infobar_clearance_bottom", "bg_mode", "bg_slideshow_source",
                "home_background"):
        INFO["Skin.String(%s)" % key] = ""
    del BUILTINS[:]
    SKIN_DIR[0] = "skin.other"
    h._seed_bg_default()
    check("nothing is written while another skin is live", not BUILTINS, repr(BUILTINS))
    SKIN_DIR[0] = "skin.functional"
    h._seed_bg_default()
    sent = " | ".join(BUILTINS)
    check("the top clearance is seeded once this skin is live",
          "Skin.SetString(infobar_clearance_top,%s)" % cls.LAYOUT_DEFAULT_PX in sent, sent)
    check("the bottom clearance is seeded once this skin is live",
          "Skin.SetString(infobar_clearance_bottom,%s)" % cls.LAYOUT_DEFAULT_PX in sent, sent)
    check("a fresh install still starts on Recently Watched", "string bg_mode=recent" in sent, sent)
    del BUILTINS[:]
    h._seed_bg_default()
    check("the seeding runs once", not BUILTINS, repr(BUILTINS))


def test_radarr_refuses_a_redirect(service):
    """
    <summary>A Radarr address that answers with a redirect gets an error, and the key header is never sent on.</summary>
    <param name="service">The imported service module.</param>
    """
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        """<summary>Answers /api/v3/movie with a redirect to /elsewhere and notes every request.</summary>"""

        def do_GET(self):  # noqa: N802 (http.server API)
            """<summary>Notes the path and the key header, then redirects or answers.</summary>"""
            seen.append((self.path, self.headers.get("X-Api-Key")))
            if self.path.startswith("/api/v3/"):
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                body = b"[]"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, fmt, *args):
            """<summary>Silence.</summary>"""

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    h = bare(service)
    cfg = {"url": "http://127.0.0.1:%d" % server.server_address[1], "key": "key-for-the-test", "dry_run": True}
    error = None
    try:
        h._radarr_request(cfg, "GET", "movie")
    except RuntimeError as exc:
        error = str(exc)
    finally:
        server.shutdown()
        server.server_close()
    check("a redirect is an error", error is not None, "no error raised")
    check("the error names the status", error is not None and "302" in error, repr(error))
    check("the redirect was not followed", [path for path, _key in seen] == ["/api/v3/movie"], repr(seen))
    check("the error does not carry the key", error is not None and "key-for-the-test" not in error, repr(error))


def test_radarr_live_removal_request(service):
    """
    <summary>A live removal sends one DELETE for the film with its files and an exclusion, then checks the film has gone; in dry run it sends nothing.</summary>
    <param name="service">The imported service module.</param>
    <remarks>The request goes to a server on the loopback address that
    stands in for Radarr and keeps one film until it is deleted.</remarks>
    """
    seen = []
    films = {12: {"id": 12, "tmdbId": 603}}

    class Handler(http.server.BaseHTTPRequestHandler):
        """<summary>A Radarr of one film: DELETE removes it, GET lists what is left.</summary>"""

        def _answer(self, body):
            """
            <summary>Sends a 200 with a JSON body.</summary>
            <param name="body">The bytes to send.</param>
            """
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_DELETE(self):  # noqa: N802 (http.server API)
            """<summary>Notes the request and removes the film it names.</summary>"""
            seen.append(("DELETE", self.path, self.headers.get("X-Api-Key")))
            films.pop(int(self.path.split("?")[0].rsplit("/", 1)[1]), None)
            self._answer(b"")

        def do_GET(self):  # noqa: N802 (http.server API)
            """<summary>Notes the request and lists the films still held.</summary>"""
            seen.append(("GET", self.path, self.headers.get("X-Api-Key")))
            self._answer(repr(list(films.values())).replace("'", '"').encode())

        def log_message(self, fmt, *args):
            """<summary>Silence.</summary>"""

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    h = bare(service)
    cfg = {"url": "http://127.0.0.1:%d" % server.server_address[1], "key": "key-for-the-test", "dry_run": True}
    try:
        refused = False
        try:
            h._radarr_remove_movie(cfg, {"id": 12, "tmdbId": 603})
        except RuntimeError:
            refused = True
        check("dry run refuses the removal", refused)
        check("dry run sends nothing", not seen, repr(seen))
        cfg["dry_run"] = False
        gone = h._radarr_remove_movie(cfg, {"id": 12, "tmdbId": 603})
    finally:
        server.shutdown()
        server.server_close()
    deletes = [entry for entry in seen if entry[0] == "DELETE"]
    check("a live removal sends one DELETE", len(deletes) == 1, repr(seen))
    if deletes:
        path = deletes[0][1]
        check("the DELETE names the film", path.startswith("/api/v3/movie/12?"), path)
        check("the DELETE asks for the files to go", "deleteFiles=true" in path, path)
        check("the DELETE asks for an exclusion", "addImportExclusion=true" in path, path)
        check("the DELETE carries the key in its header", deletes[0][2] == "key-for-the-test")
        check("the key is not in the address", "key-for-the-test" not in path, path)
    check("the removal is checked afterwards", seen and seen[-1][0] == "GET" and "tmdbId=603" in seen[-1][1], repr(seen))
    check("a film Radarr no longer lists reads as gone", gone is True, repr(gone))


class TailFile:
    """<summary>Stand in for an open xbmcvfs.File over bytes held in memory.</summary>"""

    def __init__(self, data):
        """
        <summary>Keeps the bytes.</summary>
        <param name="data">The file's contents.</param>
        """
        self.data, self.at = data, 0

    def size(self):
        """<summary>The length of the file.</summary>"""
        return len(self.data)

    def seek(self, position, _whence=0):
        """
        <summary>Moves the read position.</summary>
        <param name="position">Bytes from the start.</param>
        """
        self.at = position

    def readBytes(self, count):  # noqa: N802 (Kodi API)
        """
        <summary>Reads from the position.</summary>
        <param name="count">The most bytes to return.</param>
        <returns>The bytes.</returns>
        """
        out = self.data[self.at:self.at + count]
        self.at += len(out)
        return bytearray(out)


def test_long_log_gives_its_newest_part(service):
    """
    <summary>A log over LOG_EXPORT_MAX is read from its end, from a whole line, and says so in its first line.</summary>
    <param name="service">The imported service module.</param>
    """
    cls = helper_class(service)
    kept = cls.LOG_EXPORT_MAX
    cls.LOG_EXPORT_MAX = 100
    try:
        lines = [("line %03d " % n).encode() + b"x" * 11 for n in range(30)]   # 20 bytes each with the newline
        data = b"\n".join(lines) + b"\n"
        raw = cls._export_read(TailFile(data))
        first, rest = raw.split(b"\n", 1)
        check("the first line says the log was cut", first.startswith(service.LOG_CUT.encode()), repr(first))
        check("the newest line is kept", rest.endswith(lines[-1] + b"\n"), repr(rest[-30:]))
        check("the oldest line is left out", lines[0] not in rest)
        check("the kept part starts at a whole line", rest.startswith(b"line "), repr(rest[:20]))
        check("no more than the limit is kept", len(rest) <= 100, repr(len(rest)))
        small = b"line one\nline two\n"
        check("a short log is read whole", cls._export_read(TailFile(small)) == small)
    finally:
        cls.LOG_EXPORT_MAX = kept


def main():
    """
    <summary>Runs every test and reports.</summary>
    <returns>1 when any check failed, otherwise 0.</returns>
    """
    service = stub_kodi()
    pk = service.phone_keyboard
    real_server, real_lan = pk.PhoneServer, pk.lan_address
    test_page_posts_what_the_server_takes(pk)
    test_connection_has_a_total_time_limit(pk)
    test_port_out_of_range_is_cleared(service)
    test_phone_properties_come_back_after_a_reload(service)
    pk.PhoneServer, pk.lan_address = real_server, real_lan
    test_wallpaper_is_tried_again_after_the_wait(service)
    test_sampler_failure_counts_as_a_failure(service)
    test_clearance_defaults_wait_for_this_skin(service)
    test_radarr_refuses_a_redirect(service)
    test_radarr_live_removal_request(service)
    test_long_log_gives_its_newest_part(service)
    if FAILURES:
        print("test_review_fixes: %d check(s) failed" % len(FAILURES))
        return 1
    print("test_review_fixes: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
