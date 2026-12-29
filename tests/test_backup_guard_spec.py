#!/usr/bin/env python3
"""
<summary>
Spec tests for the settings snapshot: the copy of the skin's settings file that
the wipe guard protects, the Back Up Now override and the choice counter.
</summary>
<remarks>
Written from the behaviour spec alone. No Kodi is needed: the Kodi modules are
stubbed by tests/test_lists_api.py, which is imported as T, and the real
FunctionalHelper is built. The translatePath stub is replaced here so that every
special:// path lands in a private temporary directory. The worker is called
directly on the calling thread. To make the paths testable the script reads the
attribute names SETTINGS_FILE, WIPE_GUARD_MIN, BACKUP_KEPT_SUFFIX and the
methods _backup_path, _backup_worker and _count_choices at run time. Exits non
zero when a check fails.

Usage:
    python3 tests/test_backup_guard_spec.py
</remarks>
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lists_api as T  # noqa: E402

service = T.service
H = service.FunctionalHelper
TMP = tempfile.mkdtemp(prefix="functional-backup-spec-")
FAILURES = []


def _translate(path):
    """
    <summary>Maps any special:// path into the private temporary directory.</summary>
    <param name="path">A special:// or plain path.</param>
    <returns>The local path, or the path unchanged when it is not special.</returns>
    """
    if path.startswith("special://"):
        rest = path[len("special://"):]
        return os.path.join(TMP, rest)
    return path


T.xbmcvfs.translatePath = _translate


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


def settings_xml(live, blank=0, extra=""):
    """
    <summary>Builds a settings document with a given number of choices.</summary>
    <param name="live">How many string choices carry text.</param>
    <param name="blank">How many further string entries are present but blank.</param>
    <param name="extra">Raw setting elements to add before the closing tag.</param>
    <returns>The document as bytes.</returns>
    """
    rows = ['<setting id="choice_%02d" type="string">value%d</setting>' % (i, i)
            for i in range(1, live + 1)]
    rows += ['<setting id="choice_%02d" type="string"></setting>' % i
             for i in range(live + 1, live + blank + 1)]
    return ('<settings version="2">' + "".join(rows) + extra + "</settings>").encode("utf-8")


def make_helper():
    """
    <summary>Builds a real helper and prepares its settings and snapshot folders.</summary>
    <returns>(helper, settings path, snapshot path).</returns>
    """
    helper = H()
    settings = T.xbmcvfs.translatePath(H.SETTINGS_FILE)
    snap = helper._backup_path()
    for path in (settings, snap):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            os.remove(path)
    for name in os.listdir(os.path.dirname(snap)):
        if name.endswith(H.BACKUP_KEPT_SUFFIX) or name.endswith(".part"):
            os.remove(os.path.join(os.path.dirname(snap), name))
    return helper, settings, snap


def put(path, data):
    """
    <summary>Writes bytes to a file.</summary>
    <param name="path">Where to write.</param>
    <param name="data">The bytes.</param>
    """
    with open(path, "wb") as fh:
        fh.write(data)


def get(path):
    """
    <summary>Reads a file.</summary>
    <param name="path">Where to read.</param>
    <returns>The bytes, or None when the file does not exist.</returns>
    """
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        return fh.read()


def scenario(snapshot, live, announce=False):
    """
    <summary>Sets a snapshot and a live file, then runs the worker once.</summary>
    <param name="snapshot">Snapshot bytes, or None for no snapshot.</param>
    <param name="live">Live settings bytes.</param>
    <param name="announce">True for Back Up Now.</param>
    <returns>(snapshot path, kept path).</returns>
    """
    helper, settings, snap = make_helper()
    if snapshot is not None:
        put(snap, snapshot)
    put(settings, live)
    helper._backup_worker(announce)
    return snap, snap + H.BACKUP_KEPT_SUFFIX


def wrap(body):
    """
    <summary>Wraps setting elements in a root element.</summary>
    <param name="body">The raw setting elements.</param>
    <returns>The document as bytes.</returns>
    """
    return ("<settings>" + body + "</settings>").encode("utf-8")


def main():
    """
    <summary>Runs every check.</summary>
    <returns>The process exit code.</returns>
    """
    full = settings_xml(40)
    wiped = settings_xml(2, blank=38)

    live = settings_xml(5)
    snap, _k = scenario(None, live)
    check("no snapshot yet: the snapshot equals the settings file", get(snap) == live)

    for label, empty in (("empty", b""), ("white space", b"  \n\t ")):
        snap, _k = scenario(full, empty)
        check("settings file %s: the snapshot is left as it was" % label, get(snap) == full)

    snap, _k = scenario(full, wiped)
    check("wipe guard: 40 stored, 2 live, automatic keeps the snapshot", get(snap) == full)

    snap, _k = scenario(full, settings_xml(19, blank=21))
    check("boundary: 19 live of 40 stored is a wipe and is kept", get(snap) == full)
    new = settings_xml(20, blank=20)
    snap, _k = scenario(full, new)
    check("boundary: 20 live of 40 stored is not a wipe and is replaced", get(snap) == new)

    snap, _k = scenario(full, b"<settings><setting id=")
    check("not well formed XML: the snapshot is left as it was", get(snap) == full)

    new = settings_xml(38, blank=2)
    snap, _k = scenario(full, new)
    check("40 stored, 38 live: the snapshot is replaced", get(snap) == new)

    small = settings_xml(H.WIPE_GUARD_MIN - 1)
    new = settings_xml(1, blank=1)
    snap, _k = scenario(small, new)
    check("fewer than WIPE_GUARD_MIN stored: replaced even with fewer live", get(snap) == new)

    snap, kept = scenario(full, wiped, announce=True)
    check("Back Up Now replaces the snapshot with the live bytes", get(snap) == wiped)
    check("Back Up Now keeps the old fuller snapshot at the kept suffix", get(kept) == full)

    when_old = settings_xml(10, extra='<setting id="settings_backup_when" type="string">a</setting>')
    when_new = settings_xml(10, extra='<setting id="settings_backup_when" type="string">b</setting>')
    helper, settings, snap = make_helper()
    put(snap, when_old)
    os.utime(snap, (1000000, 1000000))
    put(settings, when_new)
    helper._backup_worker(False)
    check("only settings_backup_when differs: bytes unchanged", get(snap) == when_old)
    check("only settings_backup_when differs: mtime unchanged",
          int(os.path.getmtime(snap)) == 1000000)

    snap, _k = scenario(full, settings_xml(38, blank=2))
    leftovers = [n for n in os.listdir(os.path.dirname(snap)) if n.endswith(".part")]
    check("no .part file is left after a successful write", not leftovers, repr(leftovers))

    count = H._count_choices
    check("count: a string with text counts",
          count(wrap('<setting id="a" type="string">x</setting>')) == 1)
    check("count: a bool true counts",
          count(wrap('<setting id="a" type="bool">true</setting>')) == 1)
    check("count: a bool false does not count",
          count(wrap('<setting id="a" type="bool">false</setting>')) == 0)
    check("count: a blank string does not count",
          count(wrap('<setting id="a" type="string">  </setting>')) == 0)
    ignored = ("infobar_clearance_top", "infobar_clearance_bottom", "settings_backup_when",
               "stat_plays", "my_command", "my_run")
    for key in ignored:
        check("count: the key %s never counts" % key,
              count(wrap('<setting id="%s" type="string">x</setting>' % key)) == 0)
    check("count: a mix gives the right total",
          count(wrap('<setting id="a" type="string">x</setting>'
                     '<setting id="b" type="bool">true</setting>'
                     '<setting id="c" type="bool">false</setting>'
                     '<setting id="stat_z" type="bool">true</setting>')) == 2)
    check("count: bytes that are not XML give None", count(b"not xml at all <<") is None)

    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    sys.exit(code)
