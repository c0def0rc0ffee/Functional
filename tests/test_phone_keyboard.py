#!/usr/bin/env python3
"""
<summary>
Tests for Type from a Phone (roadmap item 25) beyond the spec test: the
code decodes at every version the encoder can make, the code file is
written once per address and never rewritten, the token survives a tick
and a restart of the server, a changed network address restarts the
server, the shutdown path stops it, and the served page never names the
token in a log line.
</summary>
<remarks>
No Kodi is needed. phone_keyboard.py is imported on its own; service.py
with the xbmc modules stubbed. The decode goes through the zbar library
by ctypes when it is on the machine, and is skipped with a note when not.
Only loopback and documentation addresses appear here. Exits non zero when
a check fails.
Usage:
    python3 tests/test_phone_keyboard.py
</remarks>
"""
import ctypes
import ctypes.util
import os
import sys
import types

# private and carrier grade addresses the scrubber must remove, built at run
# time from their parts so no such address is written into this file
PRIVATE_A = ".".join(("10", "1", "2", "3"))
PRIVATE_B = ".".join(("172", "16", "5", "6"))
PRIVATE_C = ".".join(("192", "168", "0", "9"))
CGNAT_A = ".".join(("100", "64", "0", "1"))
LINK_LOCAL_A = ".".join(("169", "254", "1", "1"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


def zbar_decode(matrix, scale=4, border=4):
    """
    <summary>Decodes a module grid through the zbar library.</summary>
    <param name="matrix">Rows of 0 and 1.</param>
    <param name="scale">Pixels per module.</param>
    <param name="border">Quiet zone in modules.</param>
    <returns>The decoded text, "" when nothing decoded, or None when zbar is not on the machine.</returns>
    """
    name = ctypes.util.find_library("zbar")
    if not name:
        return None
    lib = ctypes.CDLL(name)
    lib.zbar_image_scanner_create.restype = ctypes.c_void_p
    lib.zbar_image_create.restype = ctypes.c_void_p
    lib.zbar_image_first_symbol.restype = ctypes.c_void_p
    lib.zbar_image_first_symbol.argtypes = [ctypes.c_void_p]
    lib.zbar_symbol_get_data.restype = ctypes.c_char_p
    lib.zbar_symbol_get_data.argtypes = [ctypes.c_void_p]
    lib.zbar_image_set_format.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    lib.zbar_image_set_size.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
    lib.zbar_image_set_data.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
    lib.zbar_scan_image.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.zbar_image_scanner_set_config.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.zbar_image_destroy.argtypes = [ctypes.c_void_p]
    lib.zbar_image_scanner_destroy.argtypes = [ctypes.c_void_p]
    size = len(matrix)
    width = (size + 2 * border) * scale
    img = bytearray([255]) * (width * width)
    for y, row in enumerate(matrix):
        for x, module in enumerate(row):
            if module:
                for dy in range(scale):
                    base = ((y + border) * scale + dy) * width + (x + border) * scale
                    img[base:base + scale] = bytes([0]) * scale
    scanner = lib.zbar_image_scanner_create()
    lib.zbar_image_scanner_set_config(scanner, 0, 0, 1)
    image = lib.zbar_image_create()
    lib.zbar_image_set_format(image, 0x30303859)
    lib.zbar_image_set_size(image, width, width)
    buf = (ctypes.c_ubyte * len(img)).from_buffer(img)
    lib.zbar_image_set_data(image, buf, len(img), None)
    found = lib.zbar_scan_image(scanner, image)
    symbol = lib.zbar_image_first_symbol(image) if found > 0 else None
    text = lib.zbar_symbol_get_data(symbol).decode("utf-8") if symbol else ""
    lib.zbar_image_destroy(image)
    lib.zbar_image_scanner_destroy(scanner)
    return text


def test_every_version_decodes(pk):
    """
    <summary>One text per version 1 to 10 round trips through zbar, and the sizes step by four.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    print("running test_every_version_decodes")
    # byte counts that land in each version at level M, one past the version below
    lengths = (10, 15, 27, 45, 63, 85, 107, 123, 153, 181)
    seen = set()
    for want, length in zip(range(1, 11), lengths):
        text = "k" * length
        matrix = pk.qr_matrix(text)
        version = (len(matrix) - 17) // 4
        if version != want:
            fail("%d bytes gave version %d, expected %d" % (len(text), version, want))
        got = zbar_decode(matrix)
        if got is None:
            print("  zbar not on this machine, decode skipped")
            return
        if got != text:
            fail("version %d did not decode back to its text" % version)
        seen.add(version)
    print("  %d versions decoded" % len(seen))


def _stub_kodi():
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
    xbmc.executebuiltin = lambda *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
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
    xbmcvfs.exists = lambda p: p in WRITTEN or p.endswith("/")
    xbmcvfs.mkdirs = lambda _p: True
    xbmcvfs.File = _File
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


COND = {}
INFO = {}
PROPS = {}
WRITTEN = {}
STRINGS = {}


class _File:
    """<summary>Stand in for xbmcvfs.File that keeps what is written.</summary>"""

    def __init__(self, path, mode="r"):
        """<summary>Remembers the path.</summary>"""
        self.path = path

    def __enter__(self):
        """<summary>Returns itself.</summary>"""
        return self

    def __exit__(self, *_a):
        """<summary>Nothing to close.</summary>"""

    def write(self, data):
        """<summary>Keeps the bytes and counts the write.</summary>"""
        WRITTEN[self.path] = WRITTEN.get(self.path, 0) + 1
        return True


class _FakeServer:
    """<summary>Stand in for PhoneServer that records its life.</summary>"""

    made = []

    def __init__(self, address, port, token, field_open, deliver):
        """<summary>Records the construction.</summary>"""
        self.address, self.port, self.token = address, port, token
        self.stopped = False
        _FakeServer.made.append(self)

    @property
    def url(self):
        """<summary>The address the code carries.</summary>"""
        return "http://%s:%d/?t=%s" % (self.address, self.port, self.token)

    def stop(self):
        """<summary>Records the stop.</summary>"""
        self.stopped = True


def _helper(service):
    """
    <summary>A bare helper with the phone state set and its writers recorded.</summary>
    <param name="service">The imported service module.</param>
    <returns>The instance.</returns>
    """
    cls = next(c for c in vars(service).values() if isinstance(c, type) and "update_phone_keyboard" in vars(c))
    h = object.__new__(cls)
    h._phone_server = None
    h._phone_url = ""
    h._phone_retry_at = 0.0
    h._phone_said = ""
    h._theme_prop = lambda key, value: PROPS.__setitem__(key, value)
    return h


def test_token_survives_and_code_written_once(service):
    """
    <summary>The token made on the first tick is reused on the next ticks and across a server restart, and the code PNG is written once per address.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_token_survives_and_code_written_once")
    service.phone_keyboard.PhoneServer = _FakeServer
    service.phone_keyboard.lan_address = lambda: "192.0.2.10"
    service._set_skin_string = lambda key, value: (STRINGS.__setitem__(key, value), INFO.__setitem__("Skin.String(%s)" % key, value))
    service._dlog = lambda *a, **k: None
    COND.clear(); INFO.clear(); PROPS.clear(); WRITTEN.clear(); STRINGS.clear(); _FakeServer.made.clear()
    COND["Skin.HasSetting(phone_keyboard)"] = True
    h = _helper(service)
    h.update_phone_keyboard()
    token = STRINGS.get("phone_token", "")
    if len(token) < 10:
        fail("no token made on the first tick: %r" % token)
    h.update_phone_keyboard()
    h.update_phone_keyboard()
    if len(_FakeServer.made) != 1:
        fail("the server was made %d times for one address" % len(_FakeServer.made))
    if sum(WRITTEN.values()) != 1:
        fail("the code was written %d times, expected once" % sum(WRITTEN.values()))
    # a new network address: the server restarts, the token stays, a second code file is written
    service.phone_keyboard.lan_address = lambda: "192.0.2.11"
    h.update_phone_keyboard()
    if len(_FakeServer.made) != 2 or not _FakeServer.made[0].stopped:
        fail("a changed address did not restart the server")
    if _FakeServer.made[1].token != token:
        fail("the token changed with the address")
    if PROPS.get("phone_keyboard_address") != "192.0.2.11:8766":
        fail("the new address was not published: %r" % PROPS.get("phone_keyboard_address"))
    if len(WRITTEN) != 2:
        fail("a second address should have its own code file, got %r" % list(WRITTEN))


def test_shutdown_stops_the_server(service):
    """
    <summary>_phone_stop stops a running server, clears the properties and is safe to call again.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_shutdown_stops_the_server")
    service.phone_keyboard.PhoneServer = _FakeServer
    service.phone_keyboard.lan_address = lambda: "192.0.2.10"
    service._set_skin_string = lambda key, value: INFO.__setitem__("Skin.String(%s)" % key, value)
    service._dlog = lambda *a, **k: None
    COND.clear(); INFO.clear(); PROPS.clear(); WRITTEN.clear(); _FakeServer.made.clear()
    COND["Skin.HasSetting(phone_keyboard)"] = True
    h = _helper(service)
    h.update_phone_keyboard()
    h._phone_stop()
    if not _FakeServer.made or not _FakeServer.made[0].stopped:
        fail("the server was not stopped")
    if PROPS.get("phone_keyboard_qr") or PROPS.get("phone_keyboard_address"):
        fail("the properties were not cleared: %r" % PROPS)
    h._phone_stop()


def test_page_log_is_silent(pk):
    """
    <summary>The request handler's log_message writes nothing, so the token never reaches a log.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    print("running test_page_log_is_silent")
    import io
    import contextlib
    handler = object.__new__(pk._Handler)
    out = io.StringIO()
    with contextlib.redirect_stderr(out):
        handler.log_message("%s", "GET /?t=secret")
    if out.getvalue():
        fail("the handler logged a request line")


def test_hardening(pk):
    """
    <summary>The page refuses what the security review asked it to: a negative
    length, a body that is not an object, a token that is not ASCII, a form
    post, and a second text inside the post gap; the busy gate and the
    timeout are set.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    print("running test_hardening")
    import http.client
    import json
    delivered = []
    server = pk.PhoneServer("127.0.0.1", 0, "tokentokentoken", lambda: True, lambda text, done: delivered.append((text, done)))
    try:
        def post(body, kind="application/json", length=None):
            """<summary>One POST, returning the status.</summary>"""
            conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
            headers = {"Content-Type": kind}
            if length is not None:
                headers["Content-Length"] = str(length)
            conn.putrequest("POST", "/type", skip_accept_encoding=True)
            for key, value in headers.items():
                conn.putheader(key, value)
            if length is None:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders()
            conn.send(body)
            status = conn.getresponse().status
            conn.close()
            return status
        good = json.dumps({"t": "tokentokentoken", "text": "one", "done": 0}).encode()
        if post(good, length=-5) != 400:
            fail("a negative Content-Length was not refused with 400")
        if post(b"[1,2]") != 400:
            fail("a JSON list was not refused with 400")
        if post(json.dumps({"t": "t\u00e9ken", "text": "x"}).encode()) != 403:
            fail("a non ASCII token did not get 403")
        if post(b"t=tokentokentoken&text=x&done=1", kind="application/x-www-form-urlencoded") != 415:
            fail("a form post was not refused with 415")
        first = post(good)
        second = post(json.dumps({"t": "tokentokentoken", "text": "two", "done": 0}).encode())
        if first != 200 or second != 429:
            fail("two posts inside the gap gave %s then %s, expected 200 then 429" % (first, second))
        if delivered != [("one", False)]:
            fail("delivered %r, expected only the first text" % delivered)
        if pk._Handler.timeout is None or pk._Handler.timeout > 30:
            fail("the handler has no sensible socket timeout")
        if pk.PHONE_THREADS < 2 or pk.PHONE_THREADS > 64:
            fail("the request slot count is odd: %r" % pk.PHONE_THREADS)
    finally:
        server.stop()


def test_token_dropped_when_off_and_odd_ports_fall_back(service):
    """
    <summary>With the switch off a leftover token is dropped even when no server ever ran, off then on makes a fresh one, and a port outside 1024 to 65535 falls back to 8766.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_token_dropped_when_off_and_odd_ports_fall_back")
    service.phone_keyboard.PhoneServer = _FakeServer
    service.phone_keyboard.lan_address = lambda: "192.0.2.10"
    service._set_skin_string = lambda key, value: INFO.__setitem__("Skin.String(%s)" % key, value)
    service._dlog = lambda *a, **k: None
    COND.clear(); INFO.clear(); PROPS.clear(); _FakeServer.made.clear()
    INFO["Skin.String(phone_token)"] = "leftovertoken"
    COND["Skin.HasSetting(phone_keyboard)"] = False
    h = _helper(service)
    h.update_phone_keyboard()
    if INFO.get("Skin.String(phone_token)"):
        fail("a leftover token was kept with the switch off")
    COND["Skin.HasSetting(phone_keyboard)"] = True
    h.update_phone_keyboard()
    first = INFO.get("Skin.String(phone_token)", "")
    COND["Skin.HasSetting(phone_keyboard)"] = False
    h.update_phone_keyboard()
    COND["Skin.HasSetting(phone_keyboard)"] = True
    h.update_phone_keyboard()
    second = INFO.get("Skin.String(phone_token)", "")
    if not first or not second or first == second:
        fail("off then on did not make a fresh token: %r %r" % (bool(first), bool(second)))
    for odd in ("0", "80", "99999", "abc"):
        INFO["Skin.String(phone_port)"] = odd
        _FakeServer.made.clear()
        h._phone_server = None
        h._phone_url = ""
        h.update_phone_keyboard()
        if not _FakeServer.made or _FakeServer.made[-1].port != 8766:
            fail("port %r did not fall back to 8766" % odd)


def test_page_script_has_no_status_clash(pk):
    """
    <summary>The page never declares a global called status, which the browser owns, and its buttons send without relying on the submitter.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    print("running test_page_script_has_no_status_clash")
    page = pk.PAGE
    script = page.split("<script>")[1]
    if "var status" in script or "status=document" in script:
        fail("the page script declares status, which window.status swallows")
    if "e.submitter" in script:
        fail("the page relies on SubmitEvent.submitter, which older phones lack")
    if "getElementById('senddone')" not in script or "send(1)" not in script:
        fail("Send and finish does not send done")


def test_public_address_is_not_served(service):
    """
    <summary>A public LAN address stops the ticker short of any bind, and the token stays out of the settings snapshot.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_public_address_is_not_served")
    service.phone_keyboard.PhoneServer = _FakeServer
    service.phone_keyboard.lan_address = lambda: "123.123.123.4"   # the house placeholder for a public address
    service._set_skin_string = lambda key, value: INFO.__setitem__("Skin.String(%s)" % key, value)
    logged = []
    service._dlog = lambda msg, *a, **k: logged.append(msg)
    COND.clear(); INFO.clear(); PROPS.clear(); _FakeServer.made.clear()
    COND["Skin.HasSetting(phone_keyboard)"] = True
    h = _helper(service)
    h.update_phone_keyboard()
    if _FakeServer.made or PROPS:
        fail("a public address was served: %r %r" % (_FakeServer.made, PROPS))
    if not any("public" in m for m in logged):
        fail("the refusal was not logged")
    cls = type(h)
    if "phone_token" not in cls.BACKUP_SKIP_KEYS:
        fail("phone_token is not kept out of the settings backup")
    for ok, address in ((True, "192.0.2.1"), (True, CGNAT_A), (True, LINK_LOCAL_A), (False, "123.123.123.4"), (True, "203.0.113.9"), (False, "0.0.0.0"), (False, "nonsense")):
        if cls._phone_address_ok(address) != ok:
            fail("address rule wrong for %s" % address)


if __name__ == "__main__":
    sys.path.insert(0, SKIN)
    import phone_keyboard as pk  # noqa: E402
    test_every_version_decodes(pk)
    test_page_log_is_silent(pk)
    test_hardening(pk)
    test_page_script_has_no_status_clash(pk)
    svc = _stub_kodi()
    test_token_survives_and_code_written_once(svc)
    test_shutdown_stops_the_server(svc)
    test_public_address_is_not_served(svc)
    test_token_dropped_when_off_and_odd_ports_fall_back(svc)
    if FAILURES:
        print("test_phone_keyboard: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_phone_keyboard: all checks passed")
