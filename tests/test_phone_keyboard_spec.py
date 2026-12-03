#!/usr/bin/env python3
"""
<summary>
Spec tests for roadmap item 25, Type from a phone: the phone_keyboard module
(QR matrix, PNG writer, address, token and file name helpers, and the small
local web server), the update_phone_keyboard helper method in service.py, the
skin XML and strings wiring, and the rule that the feature is off by default.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: xbmc, xbmcgui, xbmcaddon and
xbmcvfs are stubbed in sys.modules before service.py is imported. The server
is only ever bound to the loopback address on a port the system picks. The zbar
decode checks and the Pillow checks are skipped with a printed note when the
library is absent. Each check prints one PASS, FAIL or SKIP line and the script
exits 1 when any check fails. Only loopback and documentation addresses
(192.0.2.x) appear here.

Usage:
    python3 tests/test_phone_keyboard_spec.py
</remarks>
"""
import ctypes
import ctypes.util
import io
import json
import os
import re
import struct
import sys
import types
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")

COND = {}
INFO = {}
FAILURES = []
VFS = {"mkdirs": [], "writes": []}


def check(name, ok, detail=""):
    """
    <summary>Records and prints the result of one check.</summary>
    <param name="name">What the check is about.</param>
    <param name="ok">True when it holds.</param>
    <param name="detail">Why it failed, shown only on failure.</param>
    <returns>The value of ok.</returns>
    """
    if ok:
        print("PASS: " + name)
    else:
        FAILURES.append(name)
        print("FAIL: %s%s" % (name, (" (" + detail + ")") if detail else ""))
    return bool(ok)


def skip(name, why):
    """
    <summary>Prints a SKIP line for a check that cannot run here.</summary>
    <param name="name">What the check is about.</param>
    <param name="why">Why it was skipped.</param>
    """
    print("SKIP: %s (%s)" % (name, why))


class _Window:
    """<summary>Stand in for xbmcgui.Window with no stored state.</summary>"""

    def __init__(self, _id=0):
        """<summary>Any window id is accepted.</summary>
        <param name="_id">The window id, ignored.</param>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Ignores the property.</summary>
        <param name="key">The property name.</param>
        <param name="value">The value.</param>"""

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Reads nothing.</summary>
        <param name="key">The property name.</param>
        <returns>An empty string.</returns>"""
        return ""


class _VfsFile:
    """<summary>Stand in for xbmcvfs.File, a recording context manager.</summary>"""

    def __init__(self, path, mode="r"):
        """<summary>Remembers the path.</summary>
        <param name="path">The file path.</param>
        <param name="mode">The open mode.</param>"""
        self.path = path

    def __enter__(self):
        """<summary>Enters the context.</summary>
        <returns>This object.</returns>"""
        return self

    def __exit__(self, *_exc):
        """<summary>Leaves the context.</summary>
        <returns>False so nothing is swallowed.</returns>"""
        return False

    def write(self, data):
        """<summary>Records the bytes written.</summary>
        <param name="data">The bytes.</param>
        <returns>True.</returns>"""
        VFS["writes"].append((self.path, data))
        return True

    def close(self):
        """<summary>Does nothing.</summary>"""


def _stub_kodi():
    """
    <summary>Installs the Kodi module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    <remarks>getCondVisibility answers from COND and getInfoLabel from INFO.</remarks>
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
    xbmcvfs.mkdirs = lambda p: VFS["mkdirs"].append(p) or True
    xbmcvfs.File = _VfsFile
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    if SKIN not in sys.path:
        sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


def zbar_decode(matrix):
    """
    <summary>Decodes a QR matrix through the zbar library.</summary>
    <param name="matrix">The list of rows of 0 and 1.</param>
    <returns>The decoded text, or None when nothing was found.</returns>
    <remarks>The matrix is drawn at 4 pixels per module with a 4 module quiet
    zone, as a Y800 greyscale buffer.</remarks>
    """
    lib = ctypes.CDLL(ctypes.util.find_library("zbar"))
    vp = ctypes.c_void_p
    lib.zbar_image_scanner_create.restype = vp
    lib.zbar_image_scanner_create.argtypes = []
    lib.zbar_image_scanner_set_config.restype = ctypes.c_int
    lib.zbar_image_scanner_set_config.argtypes = [vp, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    lib.zbar_image_create.restype = vp
    lib.zbar_image_create.argtypes = []
    lib.zbar_image_set_format.restype = None
    lib.zbar_image_set_format.argtypes = [vp, ctypes.c_ulong]
    lib.zbar_image_set_size.restype = None
    lib.zbar_image_set_size.argtypes = [vp, ctypes.c_uint, ctypes.c_uint]
    lib.zbar_image_set_data.restype = None
    lib.zbar_image_set_data.argtypes = [vp, vp, ctypes.c_ulong, vp]
    lib.zbar_scan_image.restype = ctypes.c_int
    lib.zbar_scan_image.argtypes = [vp, vp]
    lib.zbar_image_first_symbol.restype = vp
    lib.zbar_image_first_symbol.argtypes = [vp]
    lib.zbar_symbol_get_data.restype = ctypes.c_char_p
    lib.zbar_symbol_get_data.argtypes = [vp]
    lib.zbar_image_destroy.restype = None
    lib.zbar_image_destroy.argtypes = [vp]
    lib.zbar_image_scanner_destroy.restype = None
    lib.zbar_image_scanner_destroy.argtypes = [vp]

    scale, quiet = 4, 4
    side = (len(matrix) + 2 * quiet) * scale
    pixels = bytearray(b"\xff" * (side * side))
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            if val:
                for dy in range(scale):
                    y = (r + quiet) * scale + dy
                    x0 = (c + quiet) * scale
                    pixels[y * side + x0:y * side + x0 + scale] = b"\x00" * scale
    buf = ctypes.create_string_buffer(bytes(pixels), len(pixels))
    scanner = lib.zbar_image_scanner_create()
    lib.zbar_image_scanner_set_config(scanner, 0, 0, 1)
    image = lib.zbar_image_create()
    lib.zbar_image_set_format(image, 0x30303859)
    lib.zbar_image_set_size(image, side, side)
    lib.zbar_image_set_data(image, ctypes.cast(buf, vp), len(pixels), None)
    result = None
    if lib.zbar_scan_image(scanner, image) > 0:
        sym = lib.zbar_image_first_symbol(image)
        if sym:
            result = lib.zbar_symbol_get_data(sym)
    lib.zbar_image_destroy(image)
    lib.zbar_image_scanner_destroy(scanner)
    if result is None:
        return None
    return result.decode("utf-8", "replace")


def test_qr_matrix(pk):
    """
    <summary>Checks the QR matrix shape, finder, timing and dark module rules,
    the size limits, and a real decode when zbar is available.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    m = pk.qr_matrix("hello")
    size = len(m)
    check("qr_matrix of a short text is 21 modules square", size == 21)
    check("qr_matrix rows are equal length lists of 0 and 1",
          all(len(r) == size and all(v in (0, 1) for v in r) for r in m))
    check("qr_matrix size is 17 + 4 * version for a version 1 to 10",
          (size - 17) % 4 == 0 and 1 <= (size - 17) // 4 <= 10)

    for name, (r0, c0) in (("top left", (0, 0)), ("top right", (0, size - 7)),
                           ("bottom left", (size - 7, 0))):
        centre = m[r0 + 3][c0 + 3]
        corners = [m[r0][c0], m[r0][c0 + 6], m[r0 + 6][c0], m[r0 + 6][c0 + 6]]
        check("finder pattern %s has a dark centre and four dark corners" % name,
              centre == 1 and all(v == 1 for v in corners))
        check("finder pattern %s has a light ring inside the dark ring" % name,
              m[r0 + 1][c0 + 1] == 0)

    timing_ok = all(m[6][c] == (1 if c % 2 == 0 else 0) for c in range(8, size - 8)) and \
        all(m[r][6] == (1 if r % 2 == 0 else 0) for r in range(8, size - 8))
    check("timing patterns alternate along row 6 and column 6", timing_ok)
    version = (size - 17) // 4
    check("the dark module at row 4 * version + 9, column 8 is dark",
          m[4 * version + 9][8] == 1)

    big = pk.qr_matrix("x" * 213)
    check("213 characters still encode at size 57", len(big) == 57)
    try:
        pk.qr_matrix("x" * 214)
        check("214 characters raise ValueError", False, "no exception")
    except ValueError:
        check("214 characters raise ValueError", True)
    except Exception as exc:  # noqa: BLE001
        check("214 characters raise ValueError", False, "raised %r" % exc)

    if not ctypes.util.find_library("zbar"):
        for label in ("url", "100 character text", "non ASCII text"):
            skip("zbar decodes the %s back to the input" % label, "zbar library absent")
        return
    samples = (("url", "http://192.0.2.10:8766/?t=abcDEF123xyz"),
               ("100 character text", ("0123456789abcdefghij" * 5)[:100]),
               ("non ASCII text", "Ünïcödé ✓"))
    for label, text in samples:
        try:
            got = zbar_decode(pk.qr_matrix(text))
        except Exception as exc:  # noqa: BLE001
            got = "raised %r" % exc
        check("zbar decodes the %s back to the input" % label, got == text, repr(got))


def png_header(data):
    """
    <summary>Reads the IHDR fields from PNG bytes.</summary>
    <param name="data">The PNG file bytes.</param>
    <returns>(width, height, bit depth, colour type) or None when absent.</returns>
    """
    if data[12:16] != b"IHDR":
        return None
    w, h, depth, ctype = struct.unpack(">IIBB", data[16:26])
    return w, h, depth, ctype


def test_png(pk):
    """
    <summary>Checks png_bytes: signature, IHDR fields, and a Pillow round trip.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    m = pk.qr_matrix("hello")
    size = len(m)
    data = pk.png_bytes(m, scale=8, border=4)
    check("png_bytes starts with the PNG signature",
          isinstance(data, bytes) and data[:8] == b"\x89PNG\r\n\x1a\n")
    side = (size + 8) * 8
    check("png_bytes IHDR is the full size, 8 bit, greyscale",
          png_header(data) == (side, side, 8, 0), repr(png_header(data)))
    default = pk.png_bytes(m)
    check("png_bytes defaults to scale 8 and border 4", png_header(default)[:2] == (side, side))
    try:
        from PIL import Image
    except ImportError:
        skip("Pillow opens the PNG as mode L", "Pillow absent")
        return
    img = Image.open(io.BytesIO(data))
    img.load()
    check("Pillow opens the PNG as mode L at the expected size",
          img.mode == "L" and img.size == (side, side), "%s %s" % (img.mode, img.size))
    check("the top left pixel is white", img.getpixel((0, 0)) == 255)
    centre = (4 + 3) * 8 + 4
    check("the centre of the top left finder is dark", img.getpixel((centre, centre)) == 0)


def test_helpers(pk):
    """
    <summary>Checks lan_address, new_token and code_name.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    addr = pk.lan_address()
    ok = addr == "" or (re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", addr) is not None
                        and not addr.startswith("127."))
    check("lan_address is empty or a dotted IPv4 that is not loopback", ok, repr(addr))
    t1, t2 = pk.new_token(), pk.new_token()
    check("new_token is at least 10 URL safe characters",
          isinstance(t1, str) and len(t1) >= 10 and re.fullmatch(r"[A-Za-z0-9_\-~.]+", t1) is not None,
          repr(t1))
    check("new_token differs between two calls", t1 != t2)
    url = "http://192.0.2.10:8766/?t=abc"
    name = pk.code_name(url)
    check("code_name is phone-qr- plus eight lower case hex digits plus .png",
          re.fullmatch(r"phone-qr-[0-9a-f]{8}\.png", name) is not None, repr(name))
    check("code_name is stable for the same url", name == pk.code_name(url))
    check("code_name differs for a different url",
          name != pk.code_name("http://192.0.2.11:8766/?t=abc"))


def http(method, url, body=None, headers=None):
    """
    <summary>Makes one request with no proxy and a short timeout.</summary>
    <param name="method">The HTTP verb.</param>
    <param name="url">The full URL.</param>
    <param name="body">Request body bytes, or None.</param>
    <param name="headers">Extra request headers.</param>
    <returns>(status, response headers, body bytes).</returns>
    """
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=3) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.headers, err.read()


def test_server(pk):
    """
    <summary>Checks PhoneServer on the loopback address with a system picked
    port: routes, token rules, delivery, limits, headers and stop.</summary>
    <param name="pk">The phone_keyboard module.</param>
    """
    state = {"open": True}
    calls = []
    token = "tok" + pk.new_token()
    srv = pk.PhoneServer("127.0.0.1", 0, token, lambda: state["open"],
                         lambda text, done: calls.append((text, done)))
    try:
        base = "http://127.0.0.1:%d" % srv.port
        check("PhoneServer exposes address, port and token",
              srv.address == "127.0.0.1" and isinstance(srv.port, int) and srv.port > 0
              and srv.token == token)
        check("PhoneServer.url is http://address:port/?t=token",
              srv.url == "http://127.0.0.1:%d/?t=%s" % (srv.port, token), srv.url)
        seen = []

        st, hd, body = http("GET", base + "/?t=" + token)
        seen.append(hd)
        check("GET / with the token returns 200", st == 200, str(st))
        text = body.decode("utf-8", "replace")
        check("the page has a textarea and the token", "<textarea" in text and token in text)

        st, hd, _ = http("GET", base + "/?t=wrong")
        seen.append(hd)
        check("GET / with a wrong token returns 403", st == 403, str(st))
        st, hd, _ = http("GET", base + "/")
        seen.append(hd)
        check("GET / with no token returns 403", st == 403, str(st))
        st, hd, _ = http("GET", base + "/other?t=" + token)
        seen.append(hd)
        check("GET /other returns 404", st == 404, str(st))

        def post(payload, ctype="application/json", raw=None):
            """<summary>Post a body to the phone page after the server's wait between texts, and return the reply.</summary>"""

            import time as _time

            _time.sleep(0.3)   # the server takes one text per quarter second, after the security review
            data = raw if raw is not None else json.dumps(payload).encode("utf-8")
            return http("POST", base + "/type", data, {"Content-Type": ctype})

        st, hd, _ = post({"t": token, "text": "hello", "done": 0})
        seen.append(hd)
        check("POST /type with the token while a field is open returns 200", st == 200, str(st))
        check("deliver was called once with ('hello', False)",
              calls == [("hello", False)], repr(calls))
        del calls[:]
        st, hd, _ = post({"t": token, "text": "hello", "done": 1})
        seen.append(hd)
        check("done 1 calls deliver with ('hello', True)",
              st == 200 and calls == [("hello", True)], "%s %r" % (st, calls))
        del calls[:]

        st, hd, _ = post({"t": "wrong", "text": "hello", "done": 0})
        seen.append(hd)
        check("POST with the wrong token returns 403 and does not deliver",
              st == 403 and not calls, "%s %r" % (st, calls))

        state["open"] = False
        st, hd, _ = post({"t": token, "text": "hello", "done": 0})
        seen.append(hd)
        check("POST while no field is open returns 409 and does not deliver",
              st == 409 and not calls, "%s %r" % (st, calls))
        state["open"] = True

        form = urllib.parse.urlencode({"t": token, "text": "hello", "done": 1}).encode("ascii")
        st, hd, _ = post(None, "application/x-www-form-urlencoded", form)
        seen.append(hd)
        # refined after the security review: JSON only, so a form post from a
        # page elsewhere, which needs no preflight, is refused and delivers nothing
        check("a form encoded POST is refused with 415 and does not deliver",
              st == 415 and not calls, "%s %r" % (st, calls))
        del calls[:]

        st, hd, _ = post({"t": token, "text": "a" * 4001, "done": 0})
        seen.append(hd)
        check("text longer than 4000 characters returns 413 and does not deliver",
              st == 413 and not calls, "%s %r" % (st, calls))

        st, hd, body = http("HEAD", base + "/?t=" + token)
        seen.append(hd)
        check("HEAD / with the token returns 200 and no body", st == 200 and body == b"",
              "%s %r" % (st, body[:20]))

        check("every response carries Cache-Control: no-store",
              all((h.get("Cache-Control") or "").lower() == "no-store" for h in seen),
              repr([h.get("Cache-Control") for h in seen]))
    finally:
        srv.stop()
    try:
        http("GET", base + "/?t=" + token)
        check("after stop() a connection is refused", False, "request succeeded")
    except (urllib.error.URLError, OSError):
        check("after stop() a connection is refused", True)


class FakeServer:
    """<summary>Stand in for PhoneServer that records constructions and stops.</summary>"""

    made = []

    def __init__(self, address, port, token, field_open, deliver):
        """<summary>Records the construction.</summary>
        <param name="address">The bind address.</param>
        <param name="port">The port.</param>
        <param name="token">The token.</param>
        <param name="field_open">The field open callable.</param>
        <param name="deliver">The delivery callable.</param>"""
        self.address, self.port, self.token = address, port, token
        self.url = "http://%s:%s/?t=%s" % (address, port, token)
        self.stopped = 0
        FakeServer.made.append(self)

    def stop(self):
        """<summary>Records a stop.</summary>"""
        self.stopped += 1


class FailingServer:
    """<summary>Stand in for PhoneServer whose bind fails.</summary>"""

    attempts = []

    def __init__(self, address, port, token, field_open, deliver):
        """<summary>Records the attempt then fails.</summary>
        <param name="address">The bind address.</param>
        <param name="port">The port.</param>
        <param name="token">The token.</param>
        <param name="field_open">The field open callable.</param>
        <param name="deliver">The delivery callable.</param>
        <exception cref="OSError">Always.</exception>"""
        FailingServer.attempts.append(port)
        raise OSError("address in use")


def make_helper(service, server_class, lan):
    """
    <summary>Builds a bare helper instance with every recorder attached.</summary>
    <param name="service">The imported service module.</param>
    <param name="server_class">The class to use for service.phone_keyboard.PhoneServer.</param>
    <param name="lan">What lan_address returns.</param>
    <returns>(instance, props dict, props call list, skin dict, skin call list, log list).</returns>
    """
    cls = next(v for v in vars(service).values()
               if isinstance(v, type) and hasattr(v, "update_phone_keyboard"))
    inst = object.__new__(cls)
    inst._phone_server = None
    inst._phone_url = ""
    inst._phone_retry_at = 0.0

    inst._phone_said = ""
    props, pcalls, skin, scalls, log = {}, [], {}, [], []

    def prop(key, value=""):
        """<summary>Records a Home property write.</summary>
        <param name="key">The name.</param>
        <param name="value">The value.</param>
        <remarks>As the real _theme_prop, a value already there is not
        written again, so a tick that repeats itself records nothing.</remarks>"""
        if props.get(key, "") == value:
            return
        props[key] = value
        pcalls.append((key, value))

    def skin_string(key, value=""):
        """<summary>Records a skin string write.</summary>
        <param name="key">The name.</param>
        <param name="value">The value.</param>"""
        skin[key] = value
        scalls.append((key, value))

    inst._theme_prop = prop
    service._set_skin_string = skin_string
    service._dlog = lambda *a, **k: log.append(" ".join(str(x) for x in a))
    service.phone_keyboard.PhoneServer = server_class
    service.phone_keyboard.lan_address = lambda: lan
    return inst, props, pcalls, skin, scalls, log


def set_state(switch, port_string="", token="", label="8766"):
    """
    <summary>Sets what the Kodi stubs answer for the phone settings.</summary>
    <param name="switch">Whether Skin.HasSetting(phone_keyboard) is true.</param>
    <param name="port_string">The Skin.String(phone_port) value.</param>
    <param name="token">The Skin.String(phone_token) value.</param>
    <param name="label">The resolved port label.</param>
    """
    COND.clear()
    COND["Skin.HasSetting(phone_keyboard)"] = switch
    INFO["Skin.String(phone_port)"] = port_string
    INFO["Skin.String(phone_token)"] = token
    INFO["$VAR[PhonePortLabel]"] = label


def test_service(service):
    """
    <summary>Checks update_phone_keyboard through its on, port change, off,
    failure and no address paths, and the two static callbacks.</summary>
    <param name="service">The imported service module.</param>
    """
    FakeServer.made = []
    set_state(False)
    inst, props, pcalls, skin, scalls, log = make_helper(service, FakeServer, "192.0.2.10")
    inst.update_phone_keyboard()
    check("switch off: one tick writes no property and starts nothing",
          not FakeServer.made and not pcalls, repr(pcalls))

    set_state(True)
    VFS["mkdirs"], VFS["writes"] = [], []
    inst.update_phone_keyboard()
    first = FakeServer.made[0] if FakeServer.made else None
    check("switch on: one tick constructs the server once on port 8766 with a token",
          len(FakeServer.made) == 1 and first.port == 8766 and len(first.token) >= 10,
          repr([(s.port, s.token) for s in FakeServer.made]))
    check("switch on: the token is written to Skin.String phone_token",
          first is not None and skin.get("phone_token") == first.token, repr(skin))
    check("switch on: phone_keyboard_address is 192.0.2.10:8766",
          props.get("phone_keyboard_address") == "192.0.2.10:8766", repr(props))
    check("switch on: phone_keyboard_qr ends in .png",
          str(props.get("phone_keyboard_qr", "")).endswith(".png"), repr(props))
    check("switch on: the QR image bytes are written as a PNG",
          any(isinstance(d, (bytes, bytearray)) and d[:8] == b"\x89PNG\r\n\x1a\n"
              for _p, d in VFS["writes"]), repr([p for p, _d in VFS["writes"]]))

    if first is not None:
        INFO["Skin.String(phone_token)"] = first.token
    n_made, n_props, n_skin = len(FakeServer.made), len(pcalls), len(scalls)
    inst.update_phone_keyboard()
    check("a second tick with the same state constructs nothing more",
          len(FakeServer.made) == n_made)
    check("a second tick with the same state writes nothing new",
          len(pcalls) == n_props and len(scalls) == n_skin,
          repr((pcalls[n_props:], scalls[n_skin:])))

    INFO["Skin.String(phone_port)"] = "9000"
    INFO["$VAR[PhonePortLabel]"] = "9000"
    inst.update_phone_keyboard()
    check("a port change stops the first server",
          first is not None and first.stopped >= 1)
    check("a port change constructs a new server on port 9000",
          len(FakeServer.made) == n_made + 1 and FakeServer.made[-1].port == 9000,
          repr([s.port for s in FakeServer.made]))

    set_state(False, "9000", FakeServer.made[-1].token, "9000")
    inst.update_phone_keyboard()
    check("switch turned off stops the running server",
          FakeServer.made[-1].stopped >= 1)
    check("switch turned off clears both Home properties",
          props.get("phone_keyboard_address") == "" and props.get("phone_keyboard_qr") == "",
          repr(props))
    check("switch turned off drops phone_token", skin.get("phone_token") == "", repr(skin))

    FailingServer.attempts = []
    set_state(True)
    inst, props, pcalls, skin, scalls, log = make_helper(service, FailingServer, "192.0.2.10")
    inst.update_phone_keyboard()
    check("a failed bind writes no Home property", not pcalls, repr(pcalls))
    check("a failed bind logs a line mentioning the port",
          any("8766" in line or "port" in line.lower() for line in log), repr(log))
    inst.update_phone_keyboard()
    check("a second tick straight after a failed bind constructs nothing",
          len(FailingServer.attempts) == 1, repr(FailingServer.attempts))
    secs = getattr(type(inst), "PHONE_RETRY_SECS", None)
    check("PHONE_RETRY_SECS exists and is a number",
          isinstance(secs, (int, float)) and not isinstance(secs, bool), repr(secs))

    FakeServer.made = []
    set_state(True)
    inst, props, pcalls, skin, scalls, log = make_helper(service, FakeServer, "")
    inst.update_phone_keyboard()
    check("no LAN address: nothing constructed and nothing published",
          not FakeServer.made and not any(v for _k, v in pcalls), repr(pcalls))

    cls = type(inst)
    COND.clear()
    COND["Window.IsActive(virtualkeyboard)"] = True
    check("_phone_field_open is True while the virtual keyboard is active",
          cls._phone_field_open() is True)
    COND["Window.IsActive(virtualkeyboard)"] = False
    check("_phone_field_open is False otherwise", cls._phone_field_open() is False)
    rpc = []
    service._jsonrpc = lambda *a, **k: rpc.append((a, k))
    cls._phone_deliver("abc", True)
    check("_phone_deliver sends Input.SendText with the text and done flag",
          len(rpc) == 1 and rpc[0][0] == ("Input.SendText", {"text": "abc", "done": True}),
          repr(rpc))


def child_texts(el, tag):
    """
    <summary>Gets the text of every direct child with a tag.</summary>
    <param name="el">The parent element.</param>
    <param name="tag">The child tag name.</param>
    <returns>A list of stripped texts.</returns>
    """
    return [(c.text or "").strip() for c in el if c.tag == tag]


def control_by_id(root, cid):
    """
    <summary>Finds a control by its id attribute.</summary>
    <param name="root">The element to search under.</param>
    <param name="cid">The id as a string.</param>
    <returns>The element or None.</returns>
    """
    return next((e for e in root.iter("control") if e.get("id") == cid), None)


def test_xml_wiring():
    """
    <summary>Checks the keyboard card, the settings rows, the variable, the help
    and preview lists, and the strings.</summary>
    """
    kb = ET.parse(os.path.join(XML, "DialogKeyboard.xml")).getroot()
    card = None
    for g in kb.iter("control"):
        if g.get("type") == "group" and any(
                "Window(home).Property(phone_keyboard_address)" in t
                for t in child_texts(g, "visible")):
            card = g
    check("DialogKeyboard has a group visible on phone_keyboard_address", card is not None)
    if card is not None:
        img = [i for i in card.iter("control") if i.get("type") == "image" and any(
            (t.text or "").strip() == "$INFO[Window(home).Property(phone_keyboard_qr)]"
            for t in i if t.tag == "texture")]
        check("the card holds the QR image from phone_keyboard_qr", bool(img))
        labels = [t for i in card.iter("control") for t in child_texts(i, "label")]
        check("the card carries labels 32036 and 32037", "32036" in labels and "32037" in labels,
              repr(labels))
        left = child_texts(card, "left")
        check("the card sits at left 1200 or more, outside the 1180 wide panel",
              bool(left) and float(left[0]) >= 1200, repr(left))

    ss = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    page = None
    for g in ss.iter("control"):
        if any("settings_category),addons)" in t for t in child_texts(g, "visible")):
            if control_by_id(g, "7339") is not None:
                page = g
    check("the Add-ons page grouplist contains control 7339", page is not None)
    if page is not None:
        order = [e.get("id") for e in page.iter("control")]
        radio = control_by_id(page, "7339")
        button = control_by_id(page, "7340")
        check("7339 is a radiobutton labelled 32038 selected by Skin.HasSetting(phone_keyboard)",
              radio.get("type") == "radiobutton" and "32038" in child_texts(radio, "label")
              and "Skin.HasSetting(phone_keyboard)" in child_texts(radio, "selected"))
        check("7339 toggles phone_keyboard on click",
              "Skin.ToggleSetting(phone_keyboard)" in child_texts(radio, "onclick"))
        check("7340 is a button with $LOCALIZE[32039] in its label",
              button is not None and button.get("type") == "button"
              and any("$LOCALIZE[32039]" in t for t in child_texts(button, "label")))
        check("7340 sets phone_port numerically on click",
              button is not None and any("Skin.SetNumeric(phone_port)" in t
                                         for t in child_texts(button, "onclick")))
        check("7340 is enabled only with Skin.HasSetting(phone_keyboard)",
              button is not None and any("Skin.HasSetting(phone_keyboard)" in t
                                         for t in child_texts(button, "enable")))
        check("both rows carry disabledcolor",
              bool(child_texts(radio, "disabledcolor")) and button is not None
              and bool(child_texts(button, "disabledcolor")))
        check("the pair sits after the lyrics switch 7407 in document order",
              "7407" in order and order.index("7407") < order.index("7339") < order.index("7340"),
              repr(order[-6:]))

    inc = ET.parse(os.path.join(XML, "Includes.xml")).getroot()
    var = next((v for v in inc.iter("variable") if v.get("name") == "PhonePortLabel"), None)
    vals = list(var.iter("value")) if var is not None else []
    check("Includes.xml has PhonePortLabel whose last value is unconditional 8766",
          bool(vals) and vals[-1].get("condition") is None and (vals[-1].text or "").strip() == "8766")

    helpx = ET.parse(os.path.join(XML, "Includes_SettingsHelp.xml")).getroot()
    shown = next((e for e in helpx.iter("expression") if e.get("name") == "settings_help_shown"), None)
    body = (shown.text or "") if shown is not None else ""
    check("settings_help_shown contains 7339 and 7340",
          "Control.HasFocus(7339)" in body and "Control.HasFocus(7340)" in body)
    mapping = next((v for v in helpx.iter("variable") if v.get("name") == "SettingsHelp"), None)
    pairs = {(v.get("condition") or "").strip(): (v.text or "").strip()
             for v in (mapping.iter("value") if mapping is not None else [])}
    check("SettingsHelp maps 7339 to 32041",
          pairs.get("Control.HasFocus(7339)") == "$LOCALIZE[32041]")
    check("SettingsHelp maps 7340 to 32042",
          pairs.get("Control.HasFocus(7340)") == "$LOCALIZE[32042]")

    prev = ET.parse(os.path.join(XML, "Includes_SettingsPreview.xml")).getroot()
    none = next((e for e in prev.iter("expression") if e.get("name") == "settings_preview_none"), None)
    body = (none.text or "") if none is not None else ""
    check("settings_preview_none contains 7339 and 7340",
          "Control.HasFocus(7339)" in body and "Control.HasFocus(7340)" in body)

    with open(PO, encoding="utf-8") as fh:
        po = fh.read()
    entries = dict(re.findall(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"', po))
    check("strings 32035 to 32042 exist",
          all(str(i) in entries for i in range(32035, 32043)),
          repr([i for i in range(32035, 32043) if str(i) not in entries]))
    check("strings 32041 and 32042 contain [CR]Where:",
          "[CR]Where:" in entries.get("32041", "") and "[CR]Where:" in entries.get("32042", ""))
    check("string 32041 contains Off by default", "Off by default" in entries.get("32041", ""))


def test_footprint():
    """
    <summary>Checks the feature is confined to its files and that the module
    only serves, never fetches, and never touches Kodi.</summary>
    """
    allowed = {"DialogKeyboard.xml", "SkinSettings.xml", "Includes.xml",
               "Includes_SettingsHelp.xml", "Includes_SettingsPreview.xml"}
    leaks = []
    for fname in sorted(os.listdir(XML)):
        if not fname.endswith(".xml") or fname in allowed:
            continue
        with open(os.path.join(XML, fname), encoding="utf-8") as fh:
            body = fh.read()
        if "phone_keyboard" in body or "phone_port" in body or "7339" in body:
            leaks.append(fname)
    check("no other XML file mentions phone_keyboard, phone_port or 7339", not leaks, repr(leaks))
    with open(os.path.join(SKIN, "phone_keyboard.py"), encoding="utf-8") as fh:
        src = fh.read()
    check("phone_keyboard.py never references urllib.request", "urllib.request" not in src)
    check("phone_keyboard.py never references xbmc", "xbmc" not in src)


if __name__ == "__main__":
    SERVICE_MODULE = _stub_kodi()
    import phone_keyboard as PK  # noqa: E402
    test_qr_matrix(PK)
    test_png(PK)
    test_helpers(PK)
    test_server(PK)
    test_service(SERVICE_MODULE)
    test_xml_wiring()
    test_footprint()
    if FAILURES:
        print("test_phone_keyboard_spec: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_phone_keyboard_spec: all checks passed")
