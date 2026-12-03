#!/usr/bin/env python3
"""
<summary>
Spec tests for roadmap item 27, Sanitised log export: the scrub_log function,
the _export_log_worker helper method, the Export Log button wiring in the skin
XML and strings, and the rule that the feature never opens a network connection.
</summary>
<remarks>
Written from the brief alone. No Kodi is needed: xbmc, xbmcgui, xbmcaddon and
xbmcvfs are stubbed in sys.modules before service.py is imported. Localised
strings are read from strings.po so the header line can be checked. Each check
prints one PASS or FAIL line and the script exits 1 when any check fails. Every
address, host, name and key used here is invented.

Usage:
    python3 tests/test_log_export_spec.py
</remarks>
"""
import inspect
import os
import re
import socket
import sys
import types
import xml.etree.ElementTree as ET

# private and carrier grade addresses the scrubber must remove, built at run
# time from their parts so no such address is written into this file
PRIVATE_A = ".".join(("10", "1", "2", "3"))
PRIVATE_B = ".".join(("172", "16", "5", "6"))
PRIVATE_C = ".".join(("192", "168", "0", "9"))
CGNAT_A = ".".join(("100", "64", "0", "1"))
LINK_LOCAL_6 = ":".join(("fe80", "", "1a2b", "3c4d", "5e6f", "7a8b"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
SERVICE = os.path.join(SKIN, "service.py")

FAILURES = []
FILES = {}       # path -> bytes the stub can read
WRITTEN = {}     # path -> text written by the stub
FAIL = {"read": set(), "write": False}
BROWSE = {"result": "", "calls": []}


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


def parse_po(path):
    """
    <summary>Reads a strings.po file into a dictionary.</summary>
    <param name="path">The file to read.</param>
    <returns>A dict of string id (int) to the joined msgid text.</returns>
    <remarks>Handles continuation lines and simple escapes.</remarks>
    """
    out, cur, collecting = {}, None, False
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\n")
            m = re.match(r'msgctxt "#(\d+)"', line)
            if m:
                cur, collecting = int(m.group(1)), False
                continue
            if line.startswith("msgid ") and cur is not None:
                out[cur] = line[6:].strip()[1:-1]
                collecting = True
                continue
            if line.startswith("msgstr"):
                collecting = False
                continue
            if collecting and line.startswith('"'):
                out[cur] += line.strip()[1:-1]
    return {k: v.replace('\\"', '"').replace("\\n", "\n") for k, v in out.items()}


STRINGS = parse_po(PO)


class _Window:
    """<summary>Stand in for xbmcgui.Window with no state.</summary>"""

    def __init__(self, _id=0):
        """<summary>Any window id is accepted.</summary>
        <param name="_id">The window id, ignored.</param>"""

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Ignores a property write.</summary>
        <param name="key">The property name.</param>
        <param name="value">The value.</param>"""

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Reads a property.</summary>
        <param name="key">The property name.</param>
        <returns>An empty string.</returns>"""
        return ""


class _Dialog:
    """<summary>Stand in for xbmcgui.Dialog whose browse result is set by BROWSE.</summary>"""

    def browse(self, *args, **kwargs):
        """<summary>Records the call and returns the canned result.</summary>
        <param name="args">Positional arguments.</param>
        <param name="kwargs">Keyword arguments.</param>
        <returns>BROWSE["result"].</returns>"""
        BROWSE["calls"].append(args)
        return BROWSE["result"]

    def notification(self, *a, **k):
        """<summary>Ignores a notification.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>"""

    def ok(self, *a, **k):
        """<summary>Ignores an ok dialog.</summary>
        <param name="a">Positional arguments.</param>
        <param name="k">Keyword arguments.</param>
        <returns>True.</returns>"""
        return True


class _File:
    """<summary>Stand in for xbmcvfs.File backed by the FILES and WRITTEN dicts.</summary>"""

    def __init__(self, path, mode="r"):
        """<summary>Opens a stub file, raising OSError when the case says so.</summary>
        <param name="path">The path.</param>
        <param name="mode">The mode, r or w.</param>
        <exception cref="OSError">For a path in FAIL["read"] or a write when FAIL["write"].</exception>"""
        self.path, self.mode = path, mode
        if "w" in mode:
            if FAIL["write"]:
                raise OSError("write refused")
            WRITTEN.setdefault(path, "")
        elif path in FAIL["read"]:
            raise OSError("read refused")

    def __enter__(self):
        """<summary>Context manager entry.</summary>
        <returns>The file.</returns>"""
        return self

    def __exit__(self, *exc):
        """<summary>Context manager exit.</summary>
        <param name="exc">Exception details, ignored.</param>
        <returns>False.</returns>"""
        return False

    def readBytes(self, cap=0):  # noqa: N802 (Kodi API)
        """<summary>Returns the stored bytes for the path.</summary>
        <param name="cap">Maximum size, honoured.</param>
        <returns>The bytes.</returns>"""
        data = FILES.get(self.path, b"")
        return data[:cap] if cap else data

    def read(self, cap=0):
        """<summary>Returns the stored text for the path.</summary>
        <param name="cap">Maximum size, honoured.</param>
        <returns>The text.</returns>"""
        return self.readBytes(cap).decode("utf-8", "replace")

    def write(self, data):
        """<summary>Appends data to the written text for the path.</summary>
        <param name="data">Text or bytes.</param>
        <returns>True.</returns>"""
        if isinstance(data, (bytes, bytearray)):
            data = bytes(data).decode("utf-8", "replace")
        WRITTEN[self.path] = WRITTEN.get(self.path, "") + data
        return True

    def close(self):
        """<summary>Does nothing.</summary>"""


def _stub_kodi():
    """
    <summary>Installs the Kodi module stubs, then imports service.py.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _t: "{}"
    xbmc.getCondVisibility = lambda _t: False
    xbmc.getInfoLabel = lambda _l: ""
    xbmc.getLocalizedString = lambda sid: STRINGS.get(sid, "")
    xbmc.executebuiltin = lambda text, *a, **k: None
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = _Window
    xbmcgui.Dialog = _Dialog
    xbmcgui.NOTIFICATION_INFO, xbmcgui.NOTIFICATION_WARNING, xbmcgui.NOTIFICATION_ERROR = (
        "info", "warning", "error")
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(
        getLocalizedString=lambda sid: STRINGS.get(sid, ""), getAddonInfo=lambda _k: "")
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


def run_scrub_checks(service):
    """
    <summary>Checks every scrub_log rule from the brief.</summary>
    <param name="service">The imported service module.</param>
    <remarks>Deterministic rules compare exact strings.</remarks>
    """
    scrub = service.scrub_log

    def eq(name, line, want, names=()):
        """<summary>Asserts an exact output line.</summary>
        <param name="name">Check name.</param>
        <param name="line">Input.</param>
        <param name="want">Expected output.</param>
        <param name="names">Names to scrub.</param>"""
        got = scrub(line, names)[0]
        check(name, got == want, "got %r want %r" % (got, want))

    def has(name, line, gone, present):
        """<summary>Asserts a value is absent and placeholders present.</summary>
        <param name="name">Check name.</param>
        <param name="line">Input.</param>
        <param name="gone">Values that must be absent.</param>
        <param name="present">Placeholders or words that must be present.</param>"""
        got = scrub(line)[0]
        bad = [g for g in gone if g in got] + [p for p in present if p not in got]
        check(name, not bad, "got %r problems %r" % (got, bad))

    # a. IPv4
    for ip in (PRIVATE_A, PRIVATE_B, PRIVATE_C):
        eq("1a IPv4 %s becomes address" % ip, "ip %s end" % ip, "ip <address> end")
    for ip in ("127.0.0.1", "0.0.0.0", "192.0.2.7", "198.51.100.8", "203.0.113.9",
               "123.123.123.4"):
        eq("1a IPv4 %s stays" % ip, "ip %s end" % ip, "ip %s end" % ip)
    check("1a version string 21.2.0.1 is replaced",
          "21.2.0.1" not in scrub("Kodi 21.2.0.1 started")[0])
    # b. IPv6 and times
    for ip in (LINK_LOCAL_6, "2001:db8:85a3::8a2e:370:7334"):
        eq("1b IPv6 %s becomes address" % ip, "addr %s end" % ip, "addr <address> end")
    eq("1b ::1 stays", "loop ::1 end", "loop ::1 end")
    eq("1b clock time stays", "18:03:34 T:1 INFO start", "18:03:34 T:1 INFO start")
    eq("1b clock time with milliseconds stays", "18:03:34.384 T:1 INFO start",
       "18:03:34.384 T:1 INFO start")
    # c. URLs
    eq("1c URL host replaced, scheme, port and path kept",
       "http://media.example.test:8096/Items/abc", "http://<host>:8096/Items/abc")
    eq("1c URL user info goes with the host",
       "https://user:pw@media.example.test/x", "https://<host>/x")
    # d. shares
    for scheme, tail in (("smb", "share/film.mkv"), ("nfs", "export/film.mkv"),
                         ("sftp", "home/film.mkv")):
        eq("1d %s share becomes path" % scheme,
           "%s://nas.example.test/%s" % (scheme, tail), "%s://<path>" % scheme)
    # e. home paths
    eq("1e unix home path", "/home/someone/.kodi/temp", "/home/<path>/.kodi/temp")
    eq("1e mac home path", "/Users/someone/Library", "/Users/<path>/Library")
    eq("1e windows home path", "C:\\Users\\Someone\\AppData", "C:\\Users\\<path>\\AppData")
    # f. e-mail and MAC
    eq("1f e-mail becomes name", "mail someone@example.test ok", "mail <name> ok")
    eq("1f MAC becomes address", "mac AA:BB:CC:DD:EE:FF ok", "mac <address> ok")
    # g. keys
    eq("1g api_key value", "api_key=ABCDEF123456", "api_key=<key>")
    eq("1g token with colon", "token: abcdef", "token: <key>")
    has("1g json password value", '{"password":"hunter22"}', ["hunter22"],
        ["password", "<key>"])
    eq("1g X-Emby-Token value", "X-Emby-Token=deadbeefcafe", "X-Emby-Token=<key>")
    has("1g Authorization Bearer value", "Authorization: Bearer abc.def.ghi",
        ["abc.def.ghi"], ["Authorization:", "<key>"])
    # h. user words
    eq("1h User: value", "User: someone", "User: <name>")
    has("1h json UserName value", '{"UserName":"someone"}', ["someone"],
        ["UserName", "<name>"])
    eq("1h userdata alone untouched", "the userdata folder", "the userdata folder")
    eq("1h phrase User wanted to stop untouched", "User wanted to stop",
       "User wanted to stop")
    # i. ids
    eq("1i 32 hex digits", "id 0123456789abcdef0123456789abcdef ok", "id <id> ok")
    eq("1i UUID", "id 123e4567-e89b-12d3-a456-426614174000 ok", "id <id> ok")
    eq("1i short hex stays", "commit abc1234 ok", "commit abc1234 ok")
    # j. names
    eq("1j names whole word, case insensitive",
       "box mybox and MYBOX and myboxes", "box <name> and <name> and myboxes", ["mybox"])
    eq("1j name under three characters ignored", "an ab here", "an ab here", ["ab"])
    eq("1j empty names ignored", "box mybox and more", "box <name> and more", ["", "mybox"])
    # k. counts
    text, counts = scrub("a " + PRIVATE_A + " b " + PRIVATE_C + " c http://media.example.test:8096/x")
    want = {"address": 2, "host": 1, "path": 0, "name": 0, "key": 0, "id": 0}
    check("1k counts for two addresses and one URL", counts == want, repr(counts))
    check("1k counts keys are exactly the six",
          sorted(counts) == sorted(want), repr(sorted(counts)))
    plain = "18:03:34.384 T:1 INFO nothing to see here"
    text, counts = scrub(plain)
    check("1k clean line unchanged with all counts 0",
          text == plain and counts == dict.fromkeys(want, 0), repr((text, counts)))
    # l. idempotence
    sample = (PRIVATE_A + " " + LINK_LOCAL_6 + " http://media.example.test:8096/x "
              "smb://nas.example.test/a /home/someone/x someone@example.test "
              "api_key=ABCDEF123456 User: someone 0123456789abcdef0123456789abcdef")
    once = scrub(sample)[0]
    twice, counts = scrub(once)
    check("1l scrubbing the output again changes nothing",
          once == twice and sum(counts.values()) == 0, repr((once, twice, counts)))


def find_helper(service):
    """
    <summary>Finds the class that defines _export_log_worker.</summary>
    <param name="service">The imported service module.</param>
    <returns>The class, or None.</returns>
    """
    for _name, obj in vars(service).items():
        if inspect.isclass(obj) and "_export_log_worker" in vars(obj):
            return obj
    return None


def run_worker_checks(service):
    """
    <summary>Checks the _export_log_worker cases from the brief.</summary>
    <param name="service">The imported service module.</param>
    <remarks>Saves and restores os.environ, socket.gethostname and service._dlog.</remarks>
    """
    cls = find_helper(service)
    if not check("2 a class defining _export_log_worker exists", cls is not None):
        return
    src = "special://logpath/kodi.log"
    log = ("start " + PRIVATE_A + " up\n"
           "url http://testhost:8096/Items/abc\n"
           "hello someone here\n"
           "file /home/someone/x ok\n").encode()
    notes, dlogs = [], []
    saved_env = dict(os.environ)
    saved_host = getattr(service.socket, "gethostname", None) if hasattr(service, "socket") else None
    saved_dlog = getattr(service, "_dlog", None)
    saved_global_host = socket.gethostname
    try:
        os.environ["USER"] = "someone"
        socket.gethostname = lambda: "testhost"
        if hasattr(service, "socket"):
            service.socket.gethostname = lambda: "testhost"
        service._dlog = lambda *a, **k: dlogs.append(" ".join(str(x) for x in a))

        def run(folder, label):
            """<summary>Runs one worker call from a clean state.</summary>
            <param name="folder">The folder argument.</param>
            <param name="label">Unused, for reading.</param>
            <returns>None.</returns>"""
            notes.clear()
            dlogs.clear()
            WRITTEN.clear()
            BROWSE["calls"].clear()
            obj = object.__new__(cls)
            obj._export_notify = lambda text, error=False, *a, **k: notes.append((text, error))
            obj._export_log_worker(folder) if folder != "" else obj._export_log_worker()

        FILES.clear()
        FILES[src] = log
        FAIL["read"].clear()
        FAIL["write"] = False

        # a. cancelled browse
        BROWSE["result"] = ""
        run("", "cancel")
        check("2a cancelled browse writes nothing", not WRITTEN, repr(list(WRITTEN)))
        check("2a cancelled browse notifies nothing", not notes, repr(notes))
        check("2a browse called with 3 first",
              len(BROWSE["calls"]) == 1 and BROWSE["calls"][0] and BROWSE["calls"][0][0] == 3,
              repr(BROWSE["calls"]))

        # b. normal run
        run("/exports/", "b")
        paths = list(WRITTEN)
        ok = len(paths) == 1
        check("2b exactly one file written", ok, repr(paths))
        if ok:
            path = paths[0]
            name = os.path.basename(path)
            body = WRITTEN[path]
            first = body.split("\n", 1)[0]
            check("2b file lands under /exports/", path.startswith("/exports/"), path)
            check("2b name starts kodi-sanitised- and ends .log",
                  name.startswith("kodi-sanitised-") and name.endswith(".log"), name)
            check("2b first line mentions Removed: and counts",
                  "Removed:" in first and re.search(r"\d", first) is not None, first)
            rest = body.split("\n", 1)[1] if "\n" in body else ""
            check("2b body has no private address", PRIVATE_A not in rest)
            check("2b body has no host name", "testhost" not in rest)
            check("2b body has no user name", "someone" not in rest)
            check("2b body has no home path", "/home/someone" not in rest)
            check("2b body has all four placeholders",
                  all(p in rest for p in ("<address>", "<host>", "<name>", "<path>")), rest)
            check("2b header itself leaks nothing",
                  not any(s in first for s in (PRIVATE_A, "testhost", "someone")), first)
        check("2b notified once with error False",
              len(notes) == 1 and notes[0][1] is False, repr(notes))
        check("2b debug log never contains the folder path",
              not any("/exports/" in d for d in dlogs), repr(dlogs))

        # c. no trailing slash
        run("/exports", "c")
        paths = list(WRITTEN)
        check("2c folder without trailing slash lands under /exports/",
              len(paths) == 1 and paths[0].startswith("/exports/")
              and "/exports//" not in paths[0], repr(paths))

        # d. unreadable source
        FAIL["read"].add(src)
        run("/exports/", "d")
        FAIL["read"].clear()
        check("2d unreadable source writes nothing", not WRITTEN, repr(list(WRITTEN)))
        check("2d unreadable source notifies once with error True",
              len(notes) == 1 and notes[0][1] is True, repr(notes))
        check("2d unreadable source records a debug warning", len(dlogs) >= 1, repr(dlogs))

        # e. unwritable destination
        FAIL["write"] = True
        run("/exports/", "e")
        FAIL["write"] = False
        check("2e unwritable destination notifies once with error True",
              len(notes) == 1 and notes[0][1] is True, repr(notes))
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
        socket.gethostname = saved_global_host
        if saved_host is not None:
            service.socket.gethostname = saved_host
        if saved_dlog is not None:
            service._dlog = saved_dlog


def own_text(el):
    """
    <summary>Reads the trimmed text of an element.</summary>
    <param name="el">An element or None.</param>
    <returns>The text, or an empty string.</returns>
    """
    return (el.text or "").strip() if el is not None else ""


def num(el, tag):
    """
    <summary>Reads a numeric child of a control.</summary>
    <param name="el">The control.</param>
    <param name="tag">The child tag.</param>
    <returns>An int, or None when absent or not a plain number.</returns>
    """
    text = own_text(el.find(tag))
    return int(text) if re.fullmatch(r"-?\d+", text) else None


def run_xml_checks():
    """
    <summary>Checks the XML, strings and footprint requirements.</summary>
    <remarks>Geometry is compared against sibling controls that carry a label.</remarks>
    """
    tree = ET.parse(os.path.join(XML, "SkinSettings.xml"))
    parent = {c: p for p in tree.iter() for c in p}
    byid = {}
    for el in tree.iter("control"):
        if el.get("id"):
            byid[el.get("id")] = el
    btn = byid.get("7338")
    if not check("3 button 7338 exists", btn is not None):
        return
    anc, group = parent.get(btn), None
    while anc is not None:
        vis = own_text(anc.find("visible"))
        if "settings_category),overall)" in vis:
            group = anc
            break
        anc = parent.get(anc)
    check("3 button is inside the Overall page group", group is not None)
    check("3 label is 32027", own_text(btn.find("label")) == "32027")
    check("3 onclick sets settings_command to exportlog",
          own_text(btn.find("onclick")) == "Skin.SetString(settings_command,exportlog)")
    check("3 has a disabledcolor", btn.find("disabledcolor") is not None)

    def nav(cid, tag):
        """<summary>Reads a navigation target.</summary>
        <param name="cid">Control id.</param>
        <param name="tag">onup, ondown or onleft.</param>
        <returns>The target text.</returns>"""
        el = byid.get(cid)
        return own_text(el.find(tag)) if el is not None else None

    check("3 7208 ondown is 7338", nav("7208", "ondown") == "7338")
    check("3 7338 onup is 7208", nav("7338", "onup") == "7208")
    check("3 7338 ondown is 7314", nav("7338", "ondown") == "7314")
    check("3 7314 onup is 7338", nav("7314", "onup") == "7338")
    check("3 7338 onleft is 7330", nav("7338", "onleft") == "7330")

    geo = [num(btn, t) for t in ("left", "top", "width", "height")]
    clashes = []
    if None not in geo:
        l, t, w, h = geo
        for sib in parent[btn]:
            if sib is btn or sib.tag != "control" or sib.find("label") is None:
                continue
            sg = [num(sib, x) for x in ("left", "top", "width", "height")]
            if None in sg:
                continue
            sl, st, sw, sh = sg
            if l < sl + sw and sl < l + w and t < st + sh and st < t + h:
                clashes.append((sib.get("id"), own_text(sib.find("label")), sg))
    check("3 button has numeric geometry", None not in geo, repr(geo))
    check("3 button overlaps no other labelled control", not clashes, repr(clashes))

    def read(name):
        """<summary>Reads an XML file as text.</summary>
        <param name="name">File name in the xml folder.</param>
        <returns>The text.</returns>"""
        with open(os.path.join(XML, name), encoding="utf-8") as fh:
            return fh.read()

    helptext = read("Includes_SettingsHelp.xml")
    htree = ET.fromstring(helptext)
    shown = [own_text(e) for e in htree.iter("expression")
             if e.get("name") == "settings_help_shown"]
    check("3 settings_help_shown contains Control.HasFocus(7338)",
          bool(shown) and "Control.HasFocus(7338)" in shown[0])
    mapped = [own_text(v) for v in htree.iter("value")
              if v.get("condition") == "Control.HasFocus(7338)"]
    check("3 SettingsHelp maps 7338 to LOCALIZE 32028", mapped == ["$LOCALIZE[32028]"],
          repr(mapped))
    ptree = ET.fromstring(read("Includes_SettingsPreview.xml"))
    none = [own_text(e) for e in ptree.iter("expression")
            if e.get("name") == "settings_preview_none"]
    check("3 settings_preview_none contains Control.HasFocus(7338)",
          bool(none) and "Control.HasFocus(7338)" in none[0])

    missing = [i for i in range(32027, 32034) if i not in STRINGS]
    check("3 strings 32027 to 32033 exist", not missing, repr(missing))
    s28 = STRINGS.get(32028, "")
    check("3 string 32028 contains [CR]Where:", "[CR]Where:" in s28, s28)
    check("3 string 32028 says sent nowhere else", "sent nowhere else" in s28.lower(), s28)
    s33 = STRINGS.get(32033, "")
    check("3 string 32033 has fields {0} to {6}",
          all("{%d}" % i in s33 for i in range(7)), s33)

    # 4. footprint
    allowed = {"SkinSettings.xml", "Includes_SettingsHelp.xml", "Includes_SettingsPreview.xml"}
    leaks = []
    for dirpath, _dirs, names in os.walk(XML):
        for fname in names:
            if fname.endswith(".xml") and fname not in allowed:
                with open(os.path.join(dirpath, fname), encoding="utf-8", errors="replace") as fh:
                    body = fh.read()
                if "exportlog" in body or "7338" in body:
                    leaks.append(fname)
    check("4 no other XML file mentions exportlog or 7338", not leaks, repr(leaks))

    with open(SERVICE, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    idx = [i for i, line in enumerate(lines) if "def _export_log_worker" in line]
    if check("4 _export_log_worker is defined in service.py", bool(idx)):
        lo, hi = max(0, idx[0] - 60), idx[0] + 61
        check("4 no urllib reference within 60 lines of _export_log_worker",
              not any("urllib" in line for line in lines[lo:hi]))


def main():
    """
    <summary>Runs every check and exits 1 when any failed.</summary>
    <returns>None.</returns>
    """
    service = _stub_kodi()
    if check("1 scrub_log exists in service.py", callable(getattr(service, "scrub_log", None))):
        run_scrub_checks(service)
    run_worker_checks(service)
    run_xml_checks()
    print("\n%d failure(s)" % len(FAILURES))
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
