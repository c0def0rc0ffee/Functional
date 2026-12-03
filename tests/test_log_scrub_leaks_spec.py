#!/usr/bin/env python3
"""
<summary>
Spec tests for scrub_log leaks: forms of address, secret, name and path that the
sanitised log export must not let through, plus speed and long line limits.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: the Kodi modules are stubbed in
sys.modules and the real service module is imported. The checks assert that the
sensitive text is gone from the output, not on the exact placeholder text, except
where the brief fixes it. Every scrubbed output is scrubbed a second time and must
not change. Each check prints one PASS or FAIL line and the script exits 1 when
any check fails. Every address, host, name and key is invented, and private
addresses are built at run time from parts.

Usage:
    python3 tests/test_log_scrub_leaks_spec.py
</remarks>
"""
import os
import re
import signal
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
FAILURES = []

PRIVATE = ".".join(("192", "168", "7", "42"))
IPV6 = "2001:db8:85a3::8a2e:370:7334"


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


class _Dialog:
    """<summary>A dialog that does nothing.</summary>"""

    def __getattr__(self, _name):
        """<summary>Any dialog method does nothing.</summary>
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


class _Timeout(Exception):
    """<summary>Raised when a scrub runs far past its limit.</summary>"""


def _on_alarm(_sig, _frame):
    """
    <summary>Signal handler that stops a runaway scrub.</summary>
    <param name="_sig">Signal number.</param>
    <param name="_frame">Stack frame.</param>
    <exception cref="_Timeout">Always.</exception>
    """
    raise _Timeout()


signal.signal(signal.SIGALRM, _on_alarm)


def S(text, names=()):
    """
    <summary>Scrubs text, turning any error into None.</summary>
    <param name="text">The text.</param>
    <param name="names">Names to scrub.</param>
    <returns>The scrubbed text, or None when scrub_log raised.</returns>
    """
    try:
        return service.scrub_log(text, names)[0]
    except Exception:  # noqa: BLE001
        return None


def gone(name, text, bad, names=(), words=False):
    """
    <summary>Checks that sensitive substrings are absent, and that a second scrub is a no-op.</summary>
    <param name="name">Check name.</param>
    <param name="text">The input.</param>
    <param name="bad">Substrings that must be gone.</param>
    <param name="names">Names to scrub.</param>
    <param name="words">True to match each as a whole word, ignoring case.</param>
    """
    out = S(text, names)
    if out is None:
        check(name, False, "scrub_log raised")
        check(name + " (idempotent)", False, "scrub_log raised")
        return
    if words:
        left = [b for b in bad if re.search(r"\b%s\b" % re.escape(b), out, re.I)]
    else:
        left = [b for b in bad if b in out]
    check(name, not left, "left %r in %r" % (left, out))
    check(name + " (idempotent)", S(out, names) == out, "second pass gave %r from %r" % (S(out, names), out))


def same(name, text, names=()):
    """
    <summary>Checks that a line comes out exactly as it went in.</summary>
    <param name="name">Check name.</param>
    <param name="text">The input.</param>
    <param name="names">Names to scrub.</param>
    """
    out = S(text, names)
    check(name, out == text, "got %r" % (out,))


def timed(name, text):
    """
    <summary>Checks a scrub finishes in under two seconds.</summary>
    <param name="name">Check name.</param>
    <param name="text">The input.</param>
    """
    signal.alarm(30)
    start = time.monotonic()
    try:
        service.scrub_log(text, ())
        took = time.monotonic() - start
        check(name, took < 2.0, "took %.2f seconds" % took)
    except _Timeout:
        check(name, False, "gave up after 30 seconds")
    except Exception as exc:  # noqa: BLE001
        check(name, False, repr(exc))
    finally:
        signal.alarm(0)


def test_addresses():
    """<summary>Addresses at the end of a sentence, and ones that must stay.</summary>"""
    gone("a. private IPv4 ending a sentence", "connect to %s." % PRIVATE, [PRIVATE])
    gone("a. IPv6 ending a sentence", "connect to %s." % IPV6, [IPV6])
    gone("a. IPv6 followed by colon and up", "iface %s: up" % IPV6, [IPV6])
    for ip in ("192.0.2.7", "198.51.100.8", "203.0.113.9", "127.0.0.1", "123.123.123.4"):
        same("b. %s with a full stop stays" % ip, "connect to %s." % ip)


def test_secrets():
    """<summary>Query string and password forms.</summary>"""
    for key in ("sid", "sessionid", "session_id", "auth_token", "authtoken"):
        gone("c. query value of %s" % key, "GET /x?%s=Zx81Qw77Lm&y=1" % key, ["Zx81Qw77Lm"])
    gone("d. password with comma", "password=hunt,er22", ["hunt", "er22"])
    gone("d. password with semicolon", "password=hunt;er22x", ["hunt", "er22x"])
    gone("d. password with equals", "password=hunt=er22", ["hunt", "er22"])
    gone("d. quoted password with spaces", 'password="correct horse staple"',
         ["correct", "horse", "staple"])
    out = S("pw=ab")
    check("d. two character pw value is gone",
          out is not None and not re.search(r"=\s*ab\b", out) and not re.search(r"\bab\b", out),
          "got %r" % (out,))
    check("d. two character pw value (idempotent)", out is not None and S(out) == out)
    gone("e. settings dump password", "services.webserverpassword=Zx81Qw77", ["Zx81Qw77"])
    gone("e. settings dump user name", "services.webserverusername = alicesmith", ["alicesmith"])


def test_pairs_and_encoding():
    """<summary>Unquoted host pairs and percent encoded values.</summary>"""
    for line in ("host=mediabox", "server=mediabox", "hostname: mediabox", "friendlyName=mediabox"):
        gone("f. %s" % line, line, ["mediabox"])
    gone("g. double encoded image URL",
         "image://http%253a%252f%252fmedia.example.test%253a8096%252fItems/", ["media.example.test"])
    gone("g. encoded URL value", "u=http%3A%2F%2Fmedia.example.test%3A8096%2Fx",
         ["media.example.test"])
    gone("g. encoded home path", "%2Fhome%2Falice%2FVideos", ["alice"])
    gone("g. encoded e-mail", "mail=alice%40example.test", ["alice"])


def test_paths():
    """<summary>Home paths, film titles and Kodi's own paths.</summary>"""
    for path in ("c:\\users\\alice\\x", "C:\\USERS\\alice\\x",
                 "C:\\Documents and Settings\\alice\\x", "/HOME/alice/x"):
        gone("h. user name gone from %s" % path, path, ["alice"])
    for path, word in (("/root/secretdir/x", "secretdir"), ("/sdcard/secretdir/x", "secretdir"),
                       ("/storage/emulated/0/secretdir/x", "secretdir"),
                       ("/data/user/0/secretdir/x", "secretdir")):
        gone("h. %s gone from %s" % (word, path), path, [word])
    titles = (("/home/someone/Videos/Secret Film (2001).mkv", ""),
              ("/opt/media/Secret Film.mkv", " ok"),
              ("D:\\Films\\Secret Film.mkv", ""),
              ("/sdcard/Movies/Secret Film.mkv", " ok"),
              ("smb://nas.example.test/My Films/Secret Film.mkv", ""),
              ("//NAS/share/Secret Film.mkv", " ok"))
    for path, tail in titles:
        line = "VideoPlayer: Opening: %s%s" % (path, tail)
        out = S(line)
        left = [w for w in ("Secret", "Film") if out is not None and re.search(r"\b%s\b" % w, out)]
        check("i. title words gone from %s" % path,
              out is not None and not left and "VideoPlayer" in out, "got %r" % (out,))
        check("i. title (idempotent) %s" % path, out is not None and S(out) == out)
    check("i. NAS gone from the share path",
          "NAS" not in (S("VideoPlayer: Opening: //NAS/share/Secret Film.mkv ok") or "NAS"))
    for path in ("special://profile/addon_data/x.json", "plugin://plugin.video.example/?id=5",
                 "videodb://movies/titles/12", "special://skin/media/logo.png"):
        same("j. Kodi path untouched: %s" % path, path)


def test_names_and_tokens():
    """<summary>Given names, e-mail, tokens and MAC addresses.</summary>"""
    for text in ("somebox-1", "my-somebox", "somebox_backup", "SOMEBOX"):
        out = S(text, ["somebox"])
        check("k. name gone from %s" % text, out is not None and "somebox" not in out.lower(),
              "got %r" % (out,))
        check("k. name (idempotent) %s" % text, out is not None and S(out, ["somebox"]) == out)
    out = S("seen somebody here", ["somebox"])
    check("k. somebody stays", out is not None and "somebody" in out, "got %r" % (out,))
    same("k. a two character name is ignored", "lab abc cab", names=["ab"])
    gone("l. e-mail alice@localhost", "mail alice@localhost ok", ["alice"])
    jwt = ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiJ0ZXN0MTIzNDU2Nzg5MCJ9",
                    "c2lnbmF0dXJlMTIzNDU2Nzg5MA"))
    gone("l. bare JWT", "header %s end" % jwt, [jwt, "eyJzdWIi", "c2lnbmF0dXJl"])
    gone("l. cookie value", '{"cookie":"sessionvalue123"}', ["sessionvalue123"])
    gone("l. MAC with dots", "mac 0200.5e00.5301", ["0200.5e00.5301"])
    gone("l. MAC without separators", "mac 02005e005301", ["02005e005301"])


def test_speed():
    """<summary>Hostile lines finish quickly.</summary>"""
    timed("m. 200000 characters of a-", "a-" * 100000)
    timed("m. five lines of key, 20000 spaces, x", "\n".join(("key" + " " * 20000 + "x",) * 5))
    timed("m. 200000 characters of 1.", "1." * 100000)


def test_long_lines():
    """<summary>The line length cap.</summary>"""
    cap = getattr(service, "LOG_LINE_MAX", None)
    check("n. LOG_LINE_MAX is an int between 1000 and 20000",
          isinstance(cap, int) and not isinstance(cap, bool) and 1000 <= cap <= 20000, repr(cap))
    if not isinstance(cap, int):
        return
    long_line = "x" * (cap + 500)
    out = S(long_line)
    check("n. a long line is cut to the cap plus 20 and ends with <cut>",
          out is not None and len(out) <= cap + 20 and out.endswith("<cut>"),
          "len=%r tail=%r" % (None if out is None else len(out), None if out is None else out[-10:]))
    out = S("first\n" + long_line + "\nlast")
    check("n. the line count is kept",
          out is not None and len(out.split("\n")) == 3, "got %r lines" % (None if out is None else len(out.split("\n"))))
    check("n. neighbouring lines are intact",
          out is not None and out.split("\n")[0] == "first" and out.split("\n")[-1] == "last")
    exact = ("a b " * cap)[:cap]
    out = S(exact)
    check("n. a line of exactly the cap is not cut",
          out is not None and "<cut>" not in out and len(out) == cap,
          "got length %r" % (None if out is None else len(out)))
    check("n. a cut line is stable on a second scrub", S(S(long_line)) == S(long_line))


def main():
    """
    <summary>Runs every group.</summary>
    <returns>The process exit code.</returns>
    """
    for fn in (test_addresses, test_secrets, test_pairs_and_encoding, test_paths,
               test_names_and_tokens, test_speed, test_long_lines):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            check("%s ran to the end" % fn.__name__, False, repr(exc))
    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
