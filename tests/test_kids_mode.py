#!/usr/bin/env python3
"""
<summary>
Tests for kids mode and adult mode, first slice (roadmap item 45): the
helper's profile_mode_flags truth table, update_profile_modes setting and
clearing each profile's flags from the master's settings file, the Home
tiles a child never gets, the master only picker, the XML hide set,
and two leaks across a profile switch: stale Home slots (SLOT-LEAK) and
add-on figures from a profile where the add-on is off (ADDON-ENABLED).
</summary>
<remarks>
No Kodi is needed. The xbmc modules are stubbed in sys.modules before the
real service.py is imported, so the functions under test are the shipped
code. The master's settings file is written to a temporary folder. Exits
non zero when a check fails.

Usage:
    python3 tests/test_kids_mode.py
</remarks>
"""

import os
import re
import sys
import tempfile
import types
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")
PO = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")

# <summary>Messages of the checks that failed; the run exits 1 when any are here.</summary>
FAILURES = []
# <summary>Home window properties the stubbed helper set, by name.</summary>
PUBLISHED = {}
# <summary>What the xbmc stubs answer and record.</summary> <remarks>labels: InfoLabel
# answers by label; conds: getCondVisibility answers by condition; builtins: every
# executebuiltin call in order; paths: translatePath answers by special path.</remarks>
STATE = {"labels": {}, "conds": {}, "builtins": [], "paths": {}}


class _Window:
    """<summary>Stand in for xbmcgui.Window: records properties set on it.</summary>"""

    def __init__(self, _id=0):
        """
        <summary>Any window id is accepted.</summary>
        <param name="_id">The window id, ignored.</param>
        """

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """
        <summary>Records the property.</summary>
        <param name="key">The property name.</param>
        <param name="value">Its value.</param>
        """
        PUBLISHED[key] = value

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """
        <summary>Forgets a recorded property.</summary>
        <param name="key">The property name.</param>
        """
        PUBLISHED.pop(key, None)

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """
        <summary>Returns a recorded property or an empty string.</summary>
        <param name="key">The property name.</param>
        <returns>The value, or "".</returns>
        """
        return PUBLISHED.get(key, "")


def _builtin(command):
    """
    <summary>Records a builtin and applies Skin.SetBool and Skin.Reset to the fake skin store.</summary>
    <param name="command">The builtin text.</param>
    """
    STATE["builtins"].append(command)
    found = re.match(r"Skin\.(SetBool|Reset)\((\w+)\)$", command)
    if found:
        STATE["conds"]["Skin.HasSetting(%s)" % found.group(2)] = found.group(1) == "SetBool"


def _stub_kodi():
    """
    <summary>Installs the xbmc module stubs service.py imports, then imports it.</summary>
    <returns>The imported service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda text: STATE["conds"].get(text, False)
    xbmc.getInfoLabel = lambda label: STATE["labels"].get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = _builtin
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
    xbmcvfs.translatePath = lambda p: STATE["paths"].get(p, p)
    xbmcvfs.exists = lambda _p: False
    xbmcvfs.mkdirs = lambda _p: True
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                      ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    sys.path.insert(0, SKIN)
    import service  # noqa: E402
    return service


def fail(msg):
    """
    <summary>Records one failure; the run carries on so every miss is listed.</summary>
    <param name="msg">What failed.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


def check(ok, msg):
    """
    <summary>Records a failure when a condition is false.</summary>
    <param name="ok">The condition.</param>
    <param name="msg">What was being checked.</param>
    """
    if not ok:
        fail(msg)


def settings_xml(kids="", adult=""):
    """
    <summary>Builds a master skin settings file naming the chosen profiles.</summary>
    <param name="kids">The Kids profile name, or "" for none.</param>
    <param name="adult">The Adult profile name, or "" for none.</param>
    <returns>The file's text.</returns>
    """
    rows = ['    <setting id="infobar_top" type="bool">true</setting>']
    if kids:
        rows.append('    <setting id="kids_mode_profile" type="string">%s</setting>' % kids)
    if adult:
        rows.append('    <setting id="adult_mode_profile" type="string">%s</setting>' % adult)
    return "<settings>\n%s\n</settings>\n" % "\n".join(rows)


def test_flags(service):
    """
    <summary>Checks profile_mode_flags over every case that matters.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_flags")
    f = service.profile_mode_flags
    off = {"kids_mode_active": False, "adult_mode_active": False}
    check(f(None, "Kids", False) == off, "no master file means every flag off")
    check(f(settings_xml("Kids"), "Kids", True) == off, "the master profile never carries a flag")
    check(f(settings_xml("Kids"), "Kids", False) == {"kids_mode_active": True, "adult_mode_active": False},
          "the chosen Kids profile gets kids_mode_active")
    check(f(settings_xml("", "Grown"), "Grown", False) == {"kids_mode_active": False, "adult_mode_active": True},
          "the chosen Adult profile gets adult_mode_active")
    check(f(settings_xml("Kids", "Grown"), "Other", False) == off, "a profile chosen for neither gets nothing")
    check(f(settings_xml("Kids", "Kids"), "Kids", False) == {"kids_mode_active": True, "adult_mode_active": False},
          "one profile named for both is Kids, the safe side")
    check(f(settings_xml("Kids"), "", False) == off, "an unknown profile name gets nothing")
    check(f("<settings><setting id=", "Kids", False) is None, "a half written file answers None")
    check(f(settings_xml("Kids Test"), "Kids", False) == off, "a near miss on the name is no match")


def _helper(service):
    """
    <summary>Builds a FunctionalHelper without running its constructor.</summary>
    <param name="service">The imported service module.</param>
    <returns>The helper with the kids mode state set.</returns>
    """
    helper = object.__new__(service.FunctionalHelper)
    helper._profile_mode_seen = None
    return helper


def test_update(service):
    """
    <summary>Checks update_profile_modes sets, clears, holds and rereads as designed.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_update")
    tmp = tempfile.mkdtemp(prefix="kids-mode-test-")
    master_dir = os.path.join(tmp, "master")
    kids_dir = os.path.join(tmp, "profiles", "Kids")
    os.makedirs(master_dir)
    os.makedirs(kids_dir)
    path = os.path.join(master_dir, "settings.xml")
    STATE["paths"].update({
        service.FunctionalHelper.MASTER_SETTINGS_FILE: path,
        "special://masterprofile": master_dir,
        "special://profile": kids_dir,
    })
    STATE["labels"]["System.ProfileName"] = "Kids"
    STATE["conds"].clear()
    helper = _helper(service)

    def kids_on():
        """
        <summary>Reads the fake store's kids flag.</summary>
        <returns>True when kids_mode_active is set.</returns>
        """
        return STATE["conds"].get("Skin.HasSetting(kids_mode_active)", False)

    helper.update_profile_modes()
    check(not kids_on(), "no master file: kids flag stays off")
    check(PUBLISHED.get("profile_is_master") == "", "a non master profile publishes profile_is_master empty")

    with open(path, "w") as handle:
        handle.write(settings_xml("Kids"))
    helper.update_profile_modes()
    check(kids_on(), "chosen in the master file: kids flag set")

    STATE["builtins"].clear()
    helper.update_profile_modes()
    check(not STATE["builtins"], "an unchanged file is not acted on again")

    with open(path, "w") as handle:
        handle.write("<settings><setting id=")
    helper.update_profile_modes()
    check(kids_on(), "a half written file leaves the flag as it was")

    with open(path, "w") as handle:
        handle.write(settings_xml("Someone else"))
    helper.update_profile_modes()
    check(not kids_on(), "chosen for another profile: kids flag cleared")

    with open(path, "w") as handle:
        handle.write(settings_xml("Kids"))
    helper.update_profile_modes()
    os.remove(path)
    helper.update_profile_modes()
    check(not kids_on(), "the master file gone: kids flag cleared")

    with open(path, "w") as handle:
        handle.write(settings_xml("Kids"))
    STATE["paths"]["special://profile"] = master_dir
    STATE["conds"]["Skin.HasSetting(kids_mode_active)"] = True
    helper._profile_mode_seen = None
    helper.update_profile_modes()
    check(not kids_on(), "in the master profile any stale kids flag is cleared")
    check(PUBLISHED.get("profile_is_master") == "1", "the master profile publishes profile_is_master 1")


def test_tiles(service):
    """
    <summary>Checks the Home tiles hide Add-ons, Settings and Stats from a child, and only then.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_tiles")
    STATE["labels"].clear()
    STATE["conds"].clear()
    stats_on = "System.HasAddon(script.jellystat) + System.AddonIsEnabled(script.jellystat)"
    STATE["conds"][stats_on] = True
    for n, kind in enumerate(("movies", "addons", "settings", "stats"), 1):
        STATE["labels"]["Skin.String(tile%d)" % n] = kind
    helper = object.__new__(service.FunctionalHelper)
    helper._tiles_seen = None
    service._L = lambda _sid: "x"
    gate = "Skin.HasSetting(kids_mode_active) + !System.IsMaster"

    def kinds():
        """
        <summary>Publishes the tiles.</summary>
        <returns>Slots 1 to 4's published kinds.</returns>
        """
        helper.update_tiles()
        return [PUBLISHED.get("Tile.%d.Kind" % n) for n in range(1, 5)]

    check(kinds() == ["movies", "addons", "settings", "stats"], "kids mode off: every tile shows")
    STATE["conds"][gate] = True
    check(kinds() == ["movies", "", "", ""], "kids mode on: Add-ons, Settings and Stats hidden, Movies kept")
    STATE["conds"][gate] = False
    check(kinds() == ["movies", "addons", "settings", "stats"], "Parent mode (master mode on): every tile shows again")
    STATE["conds"][stats_on] = False
    check(kinds() == ["movies", "addons", "settings", ""],
          "JellyStat installed but off in this profile: no Stats tile (ADDON-ENABLED)")


class _Dialog:
    """<summary>Stand in for xbmcgui.Dialog: records ok and select, answers select with a set value.</summary>"""
    # <summary>Every ok and select call, in order, as (kind, heading, payload).</summary>
    calls = []
    # <summary>The index select returns; -1 is a cancel.</summary>
    answer = -1

    def ok(self, heading, text):
        """
        <summary>Records an ok box.</summary>
        <param name="heading">The heading, ignored.</param>
        <param name="text">The message, recorded.</param>
        <returns>True, as Kodi does.</returns>
        """
        _Dialog.calls.append(("ok", text))
        return True

    def select(self, heading, options, preselect=0):
        """
        <summary>Records a select.</summary>
        <param name="heading">The heading, ignored.</param>
        <param name="options">The list offered, recorded.</param>
        <param name="preselect">The row preselected, recorded.</param>
        <returns>The set answer, an index or -1.</returns>
        """
        _Dialog.calls.append(("select", list(options), preselect))
        return _Dialog.answer


def test_picker(service):
    """
    <summary>Checks the picker refuses without locks or outside master, and lists the right profiles.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_picker")
    service.xbmcgui.Dialog = _Dialog
    service._L = lambda sid: "s%d" % sid
    tmp = tempfile.mkdtemp(prefix="kids-mode-pick-")
    STATE["paths"].update({"special://masterprofile": tmp, "special://profile": tmp})
    STATE["labels"].clear()
    STATE["conds"].clear()
    STATE["builtins"].clear()
    STATE["labels"]["System.ProfileName"] = "Master user"
    STATE["labels"]["Skin.String(adult_mode_profile)"] = "Grown"
    rows = {"result": {"profiles": [{"label": "Master user"}, {"label": "Kids"},
                                    {"label": "Grown"}, {"label": "Guest"}]}}
    service._jsonrpc = lambda method, params=None: rows if method == "Profiles.GetProfiles" else {}
    helper = _helper(service)

    _Dialog.calls = []
    helper._profile_mode_pick("kids")
    check(_Dialog.calls == [("ok", "s32060")], "no master lock: the picker refuses with the lock message")
    check(not STATE["builtins"], "no master lock: nothing is stored")

    STATE["conds"]["System.HasLocks"] = True
    _Dialog.calls, _Dialog.answer = [], 1
    helper._profile_mode_pick("kids")
    sel = [c for c in _Dialog.calls if c[0] == "select"]
    check(sel and sel[0][1] == ["s32062", "Kids", "Guest"],
          "the list is Off then every profile but the master and the Adult one, got %r" % (sel,))
    check(any(b.startswith('Skin.SetString(kids_mode_profile,"Kids")') for b in STATE["builtins"]),
          "picking a profile stores it as kids_mode_profile")

    STATE["builtins"].clear()
    _Dialog.calls, _Dialog.answer = [], 0
    helper._profile_mode_pick("kids")
    check("Skin.Reset(kids_mode_profile)" in STATE["builtins"], "picking Off clears kids_mode_profile")

    STATE["builtins"].clear()
    _Dialog.calls = []
    STATE["paths"]["special://profile"] = os.path.join(tmp, "profiles", "Kids")
    helper._profile_mode_pick("kids")
    check(not _Dialog.calls and not STATE["builtins"], "outside the master profile the picker does nothing")


def test_slot_leak(service):
    """
    <summary>Checks a newly started helper clears the Lists, list item and
    Favourites slots an earlier profile's helper left on Home (SLOT-LEAK).</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_slot_leak")
    STATE["labels"].clear()
    STATE["conds"].clear()
    service._L = lambda _sid: "x"
    helper = service.FunctionalHelper()
    stale = {"Lists.60.Name": "an old list", "Lists.1.Sub": "x", "LI.200.Label": "an old item",
             "LI.1.Kind": "video", "Fav.150.Label": "an old favourite", "Fav.1.Thumb": "x"}
    PUBLISHED.update(stale)
    helper._lists = []
    helper._lists_publish()
    helper._fav_all = []
    helper._populate_favourites("all")
    left = sorted(k for k in stale if k in PUBLISHED)
    check(not left, "the first publish clears every stale slot, left: %r" % left)
    check(PUBLISHED.get("Lists.Count") == "0", "the empty profile publishes Lists.Count 0")


def parse(name):
    """
    <summary>Parses one XML file from the skin's xml folder.</summary>
    <param name="name">The file name.</param>
    <returns>Its root element.</returns>
    """
    return ET.parse(os.path.join(XML, name)).getroot()


def test_xml():
    """<summary>Checks the hide expression, where it is applied, the settings rows and the strings.</summary>"""
    print("running test_xml")
    inc = parse("Includes.xml")
    exprs = {e.get("name"): (e.text or "").strip() for e in inc.iter("expression")}
    check(exprs.get("kids_hide") == "Skin.HasSetting(kids_mode_active) + !System.IsMaster",
          "kids_hide is the kids flag with master mode off")
    check(exprs.get("jellystat_block_shown", "").endswith("+ !$EXP[kids_hide]"),
          "the JellyStat block test leaves it out in kids mode")
    home = open(os.path.join(XML, "Includes_Home.xml")).read()
    for icon in ("home_stats.png", "home_addons.png", "home_settings.png"):
        found = re.search(r'<control type="button" id="\$PARAM\[id_\w+\]">(?:(?!</control>).)*?icons/%s(?:(?!</control>).)*?</control>' % re.escape(icon),
                          home, re.S)
        check(found and "!$EXP[kids_hide]" in found.group(0), "the %s corner button is hidden in kids mode" % icon)
    check(home.count("JellyStat.AllTime.Hours)) + !$EXP[kids_hide]</visible>") == 1,
          "the Home JellyStat figures are hidden in kids mode")
    settings = parse("SkinSettings.xml")
    rows = {c.get("id"): c for c in settings.iter("control") if c.get("id") in ("7343", "7344")}
    for cid, cmd in (("7343", "kids"), ("7344", "adult")):
        row = rows.get(cid)
        if row is None:
            fail("settings row %s is missing" % cid)
            continue
        check((row.findtext("visible") or "") == "String.IsEqual(Window(home).Property(profile_is_master),1)",
              "row %s shows only in the master profile" % cid)
        check((row.findtext("onclick") or "") == "Skin.SetString(profile_mode_command,%s)" % cmd,
              "row %s asks the helper for the %s picker" % (cid, cmd))
    for name in ("jellystat_block_shown", "engage_block_shown", "engage_list_shown"):
        addon = "script.jellystat" if "jellystat" in name else "service.engage"
        check("System.AddonIsEnabled(%s)" % addon in exprs.get(name, ""),
              "%s needs %s enabled in this profile, not only installed" % (name, addon))
    check(home.count("System.AddonIsEnabled(script.jellystat)") == 2,
          "both Home JellyStat tests need the add-on enabled")
    po = open(PO).read()
    for sid in range(32056, 32064):
        check('msgctxt "#%d"' % sid in po, "string %d is in strings.po" % sid)


def main():
    """<summary>Runs every test and exits non zero on any failure.</summary>"""
    service = _stub_kodi()
    test_flags(service)
    test_update(service)
    test_tiles(service)
    test_picker(service)
    test_slot_leak(service)
    test_xml()
    if FAILURES:
        print("test_kids_mode: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_kids_mode: all checks passed")


if __name__ == "__main__":
    main()
