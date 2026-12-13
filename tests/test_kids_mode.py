#!/usr/bin/env python3
"""
<summary>
Tests for kids mode and adult mode (roadmap item 45). First slice: the
helper's profile_mode_flags truth table, update_profile_modes setting and
clearing each profile's flags from the master's settings file, the Home
tiles a child never gets, the master only picker, the XML hide set,
and two leaks across a profile switch: stale Home slots (SLOT-LEAK) and
add-on figures from a profile where the add-on is off (ADDON-ENABLED).
The rest, 07/12/2026: the click and play fence on every window and in the
library (KIDS-FENCE), the kids context menu (KIDS-MENU), Parent mode's
relock (PARENT-MODE), the Profile button and its lockout (PROFILE-MODE)
and the guided setup's checks (KIDS-SETUP).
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
    helper._kids_profiles = []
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
    <summary>Checks a child gets only the Films and TV tiles (KIDS-FENCE), and only while kids mode holds.</summary>
    <param name="service">The imported service module.</param>
    """
    print("running test_tiles")
    STATE["labels"].clear()
    STATE["conds"].clear()
    stats_on = "System.HasAddon(script.jellystat) + System.AddonIsEnabled(script.jellystat)"
    STATE["conds"][stats_on] = True
    for n, kind in enumerate(("movies", "tvshows", "music", "stats"), 1):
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

    check(kinds() == ["movies", "tvshows", "music", "stats"], "kids mode off: every tile shows")
    STATE["conds"][gate] = True
    check(kinds() == ["movies", "tvshows", "", ""], "kids mode on: only Films and TV are left")
    STATE["conds"][gate] = False
    check(kinds() == ["movies", "tvshows", "music", "stats"], "Parent mode (master mode on): every tile shows again")
    STATE["conds"][stats_on] = False
    check(kinds() == ["movies", "tvshows", "music", ""],
          "JellyStat installed but off in this profile: no Stats tile (ADDON-ENABLED)")


class _Dialog:
    """<summary>Stand in for xbmcgui.Dialog: records ok, select and multiselect, answering each with a set value.</summary>"""
    # <summary>Every ok, select and multiselect call, in order, as a tuple led by its kind; see each method for the rest.</summary>
    calls = []
    # <summary>The index select returns; -1 is a cancel.</summary>
    answer = -1
    # <summary>What multiselect returns: a list of indexes, or None for a cancel.</summary>
    multi = None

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

    def multiselect(self, heading, options, preselect=None):
        """
        <summary>Records a tick list.</summary>
        <param name="heading">The heading, ignored.</param>
        <param name="options">The list offered, recorded.</param>
        <param name="preselect">The rows ticked to start with, recorded.</param>
        <returns>The set multi answer.</returns>
        """
        _Dialog.calls.append(("multiselect", list(options), list(preselect or [])))
        return _Dialog.multi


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
    STATE["labels"]["Skin.String(kids_mode_profile)"] = "Guest"
    _Dialog.calls, _Dialog.multi = [], [0, 1]
    helper._profile_mode_pick("kids")
    sel = [c for c in _Dialog.calls if c[0] == "multiselect"]
    check(sel and sel[0][1] == ["Kids", "Guest"] and sel[0][2] == [1],
          "a tick list of every profile but the master and the Adult ones, the current one ticked, got %r" % (sel,))
    check(any(b.startswith('Skin.SetString(kids_mode_profile,"Kids | Guest")') for b in STATE["builtins"]),
          "ticking two stores both as kids_mode_profile")

    STATE["builtins"].clear()
    _Dialog.calls, _Dialog.multi = [], []
    helper._profile_mode_pick("kids")
    check("Skin.Reset(kids_mode_profile)" in STATE["builtins"], "ticking none clears kids_mode_profile")

    STATE["builtins"].clear()
    _Dialog.calls, _Dialog.multi = [], None
    helper._profile_mode_pick("kids")
    check(not STATE["builtins"], "a cancel changes nothing")
    STATE["labels"].pop("Skin.String(kids_mode_profile)", None)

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
    for icon in ("home_stats.png", "home_addons.png", "home_lists.png", "home_favourites.png"):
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


# <summary>The fenced windows' files; the helper sends each back to Home in kids mode.</summary>
FENCED_WINDOW_FILES = ("Settings", "SettingsCategory", "SettingsProfile", "SettingsSystemInfo",
                       "SettingsScreenCalibration", "SkinSettings", "EventLog", "FileManager",
                       "AddonBrowser", "MyPrograms", "MyPics", "MyMusicNav", "MyWeather",
                       "MyFavourites", "MyPlaylist", "Custom_1150_Favourites",
                       "Custom_1151_Lists", "Custom_1152_About", "Custom_1153_Stats",
                       "Custom_1154_Colophon", "Custom_1157_Guide", "SlideShow")
# <summary>The fenced dialogs' files; each closes itself in kids mode.</summary>
FENCED_DIALOG_FILES = ("DialogAddonInfo", "DialogAddonSettings", "DialogMediaSource",
                       "SmartPlaylistEditor", "SmartPlaylistRule", "DialogVideoManager",
                       "DialogGameControllers", "VideoOSDBookmarks", "DialogSubtitles",
                       "FileBrowser", "DialogSettings")
# <summary>Windows a child must still reach: the library, playback and the dialogs those use.</summary>
OPEN_FILES = ("Home", "MyVideoNav", "DialogVideoInfo", "VideoFullScreen", "VideoOSD",
              "DialogKeyboard", "DialogNumeric", "DialogSelect", "DialogContextMenu",
              "DialogButtonMenu", "Custom_1156_Actor", "LoginScreen")


def service_names():
    """<summary>Reads KIDS_FENCED_WINDOWS from service.py's text, so this check needs no import.</summary>
    <returns>The window names listed there.</returns>"""
    text = open(os.path.join(SKIN, "service.py")).read()
    block = re.search(r"KIDS_FENCED_WINDOWS = \((.*?)\)", text, re.S)
    return re.findall(r'"([^"]+)"', block.group(1)) if block else []


def test_fence_xml():
    """<summary>Checks the helper fences every fenced window, no window leaves itself from its onload, every fenced dialog closes itself, and the open ones do not.</summary>"""
    print("running test_fence_xml")
    for name in FENCED_WINDOW_FILES:
        # A window leaving itself from its own onload crashed Kodi (07/12/2026):
        # the helper alone fences the windows.
        text = open(os.path.join(XML, name + ".xml")).read()
        check("kids_hide]\">ReplaceWindow" not in text, "%s does not leave itself from its onload" % name)
    names = set(service_names())
    for name in ("settings", "skinsettings", "addonbrowser", "filemanager", "music", "pictures",
                 "programs", "weather", "favouritesbrowser", "videoplaylist", "profiles",
                 "systeminfo", "eventlog", "slideshow", "1150", "1151", "1152", "1153", "1154", "1157"):
        check(name in names, "the helper fences the %s window" % name)
    for name in FENCED_DIALOG_FILES:
        loads = [(n.get("condition"), (n.text or "").strip()) for n in parse(name + ".xml").findall("onload")]
        check(("$EXP[kids_hide]", "Action(Close)") in loads, "%s closes in kids mode" % name)
    for name in OPEN_FILES:
        text = open(os.path.join(XML, name + ".xml")).read()
        check('<onload condition="$EXP[kids_hide]">' not in text, "%s stays open to a child" % name)
    menu = parse("DialogButtonMenu.xml")
    power = [i for i in menu.iter("item") if (i.findtext("onclick") or "").split("(")[0]
             in ("Quit", "Powerdown", "Suspend", "Hibernate", "Reset", "System.LogOff")]
    check(len(power) == 6, "the power menu has its six power rows")
    for item in power:
        check((item.findtext("visible") or "").endswith("+ !$EXP[kids_hide]"),
              "power row %s hides in kids mode" % item.findtext("onclick"))
    home = open(os.path.join(XML, "Includes_Home.xml")).read()
    check('<onclick condition="$EXP[kids_hide]">Mastermode</onclick>' in home,
          "the settings icon is the Parent button in kids mode")
    check("<onclick>Skin.SetString(profile_mode_command,switch)</onclick>" in home
          and "<enable>String.IsEmpty(Window(home).Property(profile_switching))</enable>" in home,
          "the Profile button goes through the helper and is locked out mid switch")
    check("<onclick>System.LogOff</onclick>" not in home, "no Profile button logs off directly")
    info = open(os.path.join(XML, "DialogVideoInfo.xml")).read()
    for cid in ("7", "10", "6", "9352"):
        block = re.search(r'<control type="button" id="%s">.*?</control>' % cid, info, re.S)
        check(block and "!$EXP[kids_hide]" in block.group(0), "info button %s hides in kids mode" % cid)
    for cid in ("8", "9"):
        block = re.search(r'<control type="button" id="%s">.*?</control>' % cid, info, re.S)
        check(block and "kids_hide" not in block.group(0), "info button %s (play) stays for a child" % cid)


def test_menu_xml():
    """<summary>Checks the kids mode context menu: Kodi's rows go, only Resume and Play remain.</summary>"""
    print("running test_menu_xml")
    inc = parse("Includes.xml")
    exprs = {e.get("name"): (e.text or "").strip() for e in inc.iter("expression")}
    check(exprs.get("kids_menu") == "$EXP[kids_hide] + ![String.IsEqual(Control.GetLabel(1002),$LOCALIZE[12021]) + !Control.IsVisible(1003)] + !$EXP[continue_menu]",
          "kids_menu leaves only Kodi's two row resume question alone, not the full menu of a part watched film")
    ctx = parse("DialogContextMenu.xml")
    ids = {c.get("id"): c for c in ctx.iter("control") if c.get("id")}
    for cid in ("996", "999"):
        check("!$EXP[kids_menu]" in (ids[cid].findtext("visible") or ""), "Kodi's own rows (%s) hide in a kids menu" % cid)
    loads = [(n.get("condition"), (n.text or "").strip()) for n in ctx.findall("onload")]
    check(("$EXP[kids_menu] + !$EXP[kids_menu_play]", "Action(Close)") in loads,
          "a kids menu with nothing to play closes")
    text = open(os.path.join(XML, "DialogContextMenu.xml")).read()
    for cid, cmd in (("970", "resume"), ("971", "play"), ("972", "play")):
        check(re.search(r'<param name="id" value="%s" />.*?<param name="command" value="%s" />' % (cid, cmd), text, re.S),
              "kids row %s runs %s" % (cid, cmd))
    kids_rows = re.search(r'<include name="KidsContextButton">.*?</include>', open(os.path.join(XML, "Includes.xml")).read(), re.S)
    check(kids_rows and "Skin.SetString(kids_play_command,$PARAM[command]:$INFO[ListItem.DBTYPE]:$INFO[ListItem.DBID])" in kids_rows.group(0),
          "kids rows hand the item to the helper")
    for row in ("watched", "unwatched"):
        check(re.search(r'<param name="command" value="%s" />\s*<param name="shown" value="!\$EXP\[kids_hide\]" />' % row, text),
              "Continue Watching's %s row hides in kids mode" % row)


def test_kids_play(service):
    """<summary>Checks the kids play command is parsed strictly and the library fence allows only the film and TV lists.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_kids_play")
    parse_play = service.parse_kids_play
    check(parse_play("resume:movie:12") == ("resume", "movie", 12), "resume on a film")
    check(parse_play("play:episode:7") == ("play", "episode", 7), "play on an episode")
    for bad in ("", "play:tvshow:3", "delete:movie:1", "play:movie:0", "play:movie:x", "play:movie"):
        check(parse_play(bad) is None, "refused: %r" % bad)
    allowed = service.FunctionalHelper.KIDS_ALLOWED_PATHS
    for good in ("videodb://movies/titles/", "library://video/tvshows/titles.xml/", "special://skin/playlists/x.xsp",
                 "videodb://tvshows/titles/12/1/", "videodb://movies/sets/3/", "videodb://movies/genres/12/",
                 "videodb://movies/titles/?xsp=%7B%22name%22%3A%22age%22%7D", "VIDEODB://TVSHOWS/TITLES/"):
        check(service.kids_path_allowed(good, allowed), "inside the fence: " + good)
    # The walk-through's leak: ".." climbs from the titles to the library roots and the Videos root.
    for bad in ("library://video/", "videodb://tvshows/", "videodb://movies/", "videodb://",
                "videodb://tvshows/actors/", "videodb://movies/studios/", "library://video/movies/",
                "library://video_flat/", "sources://video/", "plugin://plugin.video.jellyfin/", "addons://sources/video/",
                "special://profile/playlists/video/", "special://skin/", "/media/films/", "smb://box/films/"):
        check(not service.kids_path_allowed(bad, allowed), "outside the fence: " + bad)



def test_fence_route(service):
    """<summary>Checks the videos window fence sends a child back to the last film or TV list they were in, not to a library root.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_fence_route")
    STATE["conds"].clear()
    helper = object.__new__(service.FunctionalHelper)
    helper._kids_last_path = ""

    def tick(path):
        """<summary>Runs one fast tick with the videos window on a folder.</summary>
        <param name="path">Container.FolderPath to report.</param> <returns>The builtins it ran.</returns>"""
        STATE["builtins"].clear()
        STATE["labels"]["Container.FolderPath"] = path
        helper.update_kids_fence()
        return list(STATE["builtins"])

    STATE["conds"]["Window.IsActive(videos)"] = True
    check(tick("videodb://tvshows/") == [], "outside Kids the fence stands down")
    STATE["conds"]["Skin.HasSetting(kids_mode_active) + !System.IsMaster"] = True
    check(tick("library://video/") == ["Container.Update(videodb://movies/titles/,replace)"],
          "nothing seen yet: the Videos root goes to the films")
    check(tick("videodb://tvshows/titles/") == [], "the TV list is allowed")
    check(tick("videodb://tvshows/titles/12/1/") == [], "a season is allowed")
    check(tick("videodb://tvshows/titles/12/") == [], "back up to the show")
    check(tick("videodb://tvshows/") == ["Container.Update(videodb://tvshows/titles/12/,replace)"],
          "\"..\" to the TV root goes back to the last list")
    check(tick("library://video/") == ["Container.Update(videodb://tvshows/titles/12/,replace)"],
          "and so does the Videos root")
    check(tick("") == [], "an empty path while loading is left alone")
    STATE["conds"]["Window.IsActive(videos)"] = False
    STATE["labels"].pop("Container.FolderPath", None)


def test_side_menu_xml():
    """<summary>Checks the library window's View, Sort and Direction rows hide in Kids, and left from the list lands on Filter there.</summary>"""
    print("running test_side_menu_xml")
    nav = parse("MyVideoNav.xml")
    ids = {c.get("id"): c for c in nav.iter("control") if c.get("id")}
    for cid in ("8001", "8002", "8003"):
        check((ids[cid].findtext("visible") or "") == "!$EXP[kids_hide]", "side menu row %s hides in kids mode" % cid)
    subs = [c for c in nav.iter("control") if re.search(r"(view|sort)_menu_open", c.findtext("visible") or "")]
    # LIBRARY-VIEWS: 12 since the four new View rows, 8023 to 8026 (Showcase,
    # Fanart Strip, Poster and Plot, Landscape Wall), joined the eight.
    check(len(subs) == 12 and all("!$EXP[kids_hide]" in c.findtext("visible") for c in subs),
          "View and Sort sub-rows stay hidden in kids mode even if left open")
    for cid in ("50", "51"):
        lefts = [(n.get("condition"), n.text) for n in ids[cid].findall("onleft")]
        check(lefts == [("!$EXP[kids_hide]", "8001"), ("$EXP[kids_hide]", "8004")],
              "list %s goes left to View, or to Filter in kids mode" % cid)

def test_parent_mode(service):
    """<summary>Checks Parent mode locks again on leaving Skin Settings and after ten minutes, and only in Kids.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_parent_mode")
    STATE["conds"].clear()
    helper = object.__new__(service.FunctionalHelper)
    helper._parent_since = None
    helper._parent_saw_settings = False
    helper._parent_seen_locked = False
    clock = [1000.0]
    real_time = service.time.time
    service.time.time = lambda: clock[0]
    try:
        def tick():
            """<summary>Runs one slow tick.</summary> <returns>The builtins it ran.</returns>"""
            STATE["builtins"].clear()
            helper.update_parent_mode()
            return list(STATE["builtins"])

        STATE["conds"]["System.IsMaster"] = True
        check(tick() == [], "master mode outside Kids is left alone")
        STATE["conds"]["Skin.HasSetting(kids_mode_active)"] = True
        check(tick() == ["Mastermode"], "master mode carried into Kids by a switch is locked at once")
        STATE["conds"]["System.IsMaster"] = False
        check(tick() == [], "Kids locked")
        STATE["conds"]["System.IsMaster"] = True
        check(tick() == [], "Parent mode starts from the Parent button")
        STATE["conds"]["Window.IsActive(skinsettings)"] = True
        check(tick() == [], "in Skin Settings: still on")
        STATE["conds"]["Window.IsActive(skinsettings)"] = False
        ran = tick()
        check(ran[:1] == ["Mastermode"] and "ReplaceWindow(home)" in ran, "leaving Skin Settings locks it and goes Home")
        STATE["conds"]["System.IsMaster"] = False
        check(tick() == [], "locked: nothing more")
        STATE["conds"]["System.IsMaster"] = True
        check(tick() == [], "Parent mode again, Kodi's own settings only")
        clock[0] += 599
        check(tick() == [], "nine minutes and more: still on")
        clock[0] += 1
        check(tick()[:1] == ["Mastermode"], "ten minutes: locked")
    finally:
        service.time.time = real_time


def test_profile_button(service):
    """<summary>Checks the Profile button's targets and its lockout.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_profile_button")
    STATE["conds"].clear()
    PUBLISHED.clear()
    helper = object.__new__(service.FunctionalHelper)
    helper._profile_switch_at = None
    helper._kids_profiles = []
    is_master = [True]
    helper._is_master_profile = lambda: is_master[0]
    real_rpc = service._jsonrpc
    service._jsonrpc = lambda method, params=None: {"result": {"profiles": [{"label": "Main"}, {"label": "Kids"}]}}

    def press():
        """<summary>Presses the button once.</summary> <returns>The builtins it ran.</returns>"""
        STATE["builtins"].clear()
        helper._profile_switch()
        return list(STATE["builtins"])

    check(press() == ["System.LogOff"], "master profile: log off to the picker")
    check(press() == [], "a second press while switching does nothing")
    PUBLISHED.clear()
    is_master[0] = False
    STATE["conds"]["Skin.HasSetting(kids_mode_active) | Skin.HasSetting(adult_mode_active)"] = True
    check(press() == ['LoadProfile("Main",prompt)'], "Kids or Adult: load the master with its code prompt")
    clock = [5000.0]
    real_time = service.time.time
    service.time.time = lambda: clock[0]
    try:
        helper._profile_switch_at = None
        helper.update_profile_switch_lock()
        check(PUBLISHED.get("profile_switching") == "1", "the lockout holds at first sight")
        clock[0] += 9
        helper.update_profile_switch_lock()
        check(PUBLISHED.get("profile_switching") == "1", "still locked after nine seconds")
        clock[0] += 1
        helper.update_profile_switch_lock()
        check("profile_switching" not in PUBLISHED, "lifted after ten seconds")
    finally:
        service.time.time = real_time
        service._jsonrpc = real_rpc


def test_setup(service):
    """<summary>Checks the guided setup's reading of profiles.xml and its per profile checks.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_setup")
    xml_text = ("<profiles><lastloaded>0</lastloaded>"
                "<profile><name>Main</name><directory pathversion=\"1\">special://masterprofile/</directory>"
                "<lockcode>SECRET</lockcode><lockmode>1</lockmode><locksettings>0</locksettings>"
                "<lockaddonmanager>false</lockaddonmanager><lockfiles>false</lockfiles></profile>"
                "<profile><name>Kids</name><directory pathversion=\"1\">profiles/Kids/</directory>"
                "<lockmode>0</lockmode><locksettings>1</locksettings>"
                "<lockaddonmanager>true</lockaddonmanager><lockfiles>true</lockfiles></profile>"
                "<profile><name>Grown</name><directory pathversion=\"1\">profiles/Grown</directory>"
                "<lockcode>SECRET</lockcode><lockmode>1</lockmode></profile></profiles>")
    entries = service.profile_entries(xml_text)
    check([e["name"] for e in entries] == ["Main", "Kids", "Grown"], "every profile read, master first")
    check(entries[1]["directory"] == "special://masterprofile/profiles/Kids/", "a relative folder is under the master")
    check(entries[2]["directory"].endswith("/"), "a folder always ends in a slash")
    check(all("SECRET" not in str(e) for e in entries), "the lock code is never read")
    check(service.profile_entries("<profiles>") is None and service.profile_entries(None) is None,
          "an unreadable file is None")
    folder = entries[1]["directory"]
    files = {
        folder + "guisettings.xml": '<settings version="2"><setting id="lookandfeel.skin">skin.functional</setting></settings>',
        folder + "addon_data/plugin.video.jellyfin/settings.xml": '<settings version="2"><setting id="useDirectPaths">0</setting></settings>',
    }
    states = dict(service.profile_checks(entries[1], True, files.get, lambda _f, _a: True))
    check(states == {32070: "ok", 32071: "ok", 32072: "ok", 32073: "ok", 32074: "ok"}, "a ready Kids profile: all ok")
    files[folder + "addon_data/plugin.video.jellyfin/settings.xml"] = '<settings version="2"><setting id="useDirectPaths">1</setting></settings>'
    files[folder + "addon_data/skin.functional/radarr.json"] = '{"url": "x", "key": "abc"}'
    states = dict(service.profile_checks(entries[1], True, files.get, lambda _f, _a: None))
    check(states[32072] == "missing" and states[32073] == "missing" and states[32071] == "unknown",
          "Native paths, a Radarr key and an unreadable add-on database are reported")
    states = dict(service.profile_checks(entries[2], False, {}.get, lambda _f, _a: False))
    check(states[32075] == "ok" and states[32070] == "unknown" and states[32071] == "missing",
          "Adult: its own code ok, missing files unknown, Jellyfin off missing")
    check(dict(service.profile_checks(None, True, {}.get, lambda _f, _a: True)).get(32074) == "unknown",
          "a profile not found is all unknown")
    po = open(PO).read()
    for sid in range(32064, 32087):
        check('msgctxt "#%d"' % sid in po, "string %d is in strings.po" % sid)



def test_profile_clean(service):
    """<summary>Checks nothing a helper writes on Home outlives its profile: every write is noted, and both the stop and the next start wipe it, sparing only the Profile button's lockout.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_profile_clean")

    def reset():
        """<summary>Fresh recorder state and an empty Home.</summary>"""
        PUBLISHED.clear()
        service._PUBLISHED.clear()
        service._PUBLISHED_STATE.update({"dirty": False, "retired": False})

    reset()
    home = service._home_window()
    home.setProperty("Tile.1.Label", "Films")
    home.setProperty("Radarr.Url", "http://example.invalid")
    service._set_home_property("home_bg_fanart", "art.jpg")
    check(service.PUBLISHED_LIST_PROP not in PUBLISHED, "the list is not rewritten on every new name")
    service.flush_published_list()
    listed = PUBLISHED.get(service.PUBLISHED_LIST_PROP, "").splitlines()
    check(listed == ["Radarr.Url", "Tile.1.Label", "home_bg_fanart"], "one flush lists every name written")
    # A name a race kept off the list is still wiped, and so are the XML's own hand overs.
    service._PUBLISHED.add("NextCard.Title")
    PUBLISHED.update({"NextCard.Title": "x", "list_item_label": "x", "show_play_title": "x", "profile_switching": "1"})
    service.clear_own_published()
    check(sorted(PUBLISHED) == ["profile_switching"], "the stop wipe leaves only the lockout")
    check(not service._PUBLISHED and service._PUBLISHED_STATE["retired"], "and forgets its names and retires")
    home.setProperty("Tile.1.Label", "late")
    service.flush_published_list()
    check(sorted(PUBLISHED) == ["profile_switching"], "a retired helper writes nothing more, late threads included")
    # A helper stopped before it could wipe: the next one wipes at its start.
    reset()
    PUBLISHED.update({"NextUp.Count": "3", "Watchlist.1.Label": "x", "profile_switching": "1", "list_item_file": "x"})
    service._LEFT_BEHIND = "\n".join(["NextUp.Count", "Watchlist.1.Label", "profile_switching", ""])
    home.setProperty("NextUp.Count", "1")
    service.clear_left_behind()
    check(PUBLISHED.get("NextUp.Count") == "1", "a name this helper already wrote is spared")
    check("Watchlist.1.Label" not in PUBLISHED and "list_item_file" not in PUBLISHED
          and PUBLISHED.get("profile_switching") == "1",
          "the rest left from before goes, the XML's hand overs with it, the lockout stays")
    check(PUBLISHED.get(service.PUBLISHED_LIST_PROP) == "NextUp.Count\nfunctional_ready",
          "the list is this helper's own again, the ready flag on it so the stop wipe takes it too")
    check(PUBLISHED.get(service.READY_PROP) == "1", "the start wipe raises the ready flag")
    check(PUBLISHED.get(service.OWNER_PROP) == service._OWN_TOKEN, "the start wipe claims Home with this helper's token")
    # Kodi blocked the old helper until the new one had claimed Home: its late stop wipe must do nothing.
    reset()
    PUBLISHED.update({service.OWNER_PROP: "newer", "Tile.1.Label": "theirs",
                      service.PUBLISHED_LIST_PROP: "Tile.1.Label", "list_item_label": "theirs"})
    service._PUBLISHED.add("Tile.1.Label")
    service.clear_own_published()
    check(PUBLISHED.get("Tile.1.Label") == "theirs" and PUBLISHED.get("list_item_label") == "theirs"
          and PUBLISHED.get(service.PUBLISHED_LIST_PROP) == "Tile.1.Label",
          "a late stop wipe leaves the newer helper's values alone")
    check(service._PUBLISHED_STATE["retired"], "and still retires")
    # Names the old helper listed after this one loaded are caught from the list on Home.
    reset()
    service._LEFT_BEHIND = ""
    PUBLISHED.update({service.PUBLISHED_LIST_PROP: "Widget.1.1.Label", "Widget.1.1.Label": "late"})
    service.clear_left_behind()
    check("Widget.1.1.Label" not in PUBLISHED, "a name listed after the import is wiped too")
    check(service.published_names("a\n\nfunctional_published\nprofile_switching\nb") == ["a", "b"],
          "blanks, the list itself and the lockout are never wiped")
    PUBLISHED.clear()
    service._PUBLISHED.clear()
    text = open(os.path.join(os.path.dirname(XML), "service.py")).read()
    check(text.count("xbmcgui.Window(HOME_WINDOW_ID)") == 5,
          "every other Home write goes through the recorder")
    run_body = text[text.index("\ndef run():"):]
    check(run_body.index("clear_left_behind()") < run_body.index("helper.write_dedication()"),
          "the start wipe comes before anything is published")
    tail = run_body[run_body.index("    if not retired:\n        lists_api.stop()"):]
    check(tail.index("clear_own_published()") < tail.index('_dlog("service shutting down")'),
          "the stop wipe runs as the service ends, and only if the helper never retired")
    check(run_body.index("clear_own_published()") < run_body.index("retired = True"),
          "the profile change wipes and retires before anything else runs")
    start = parse("Startup.xml")
    loads = [(n.text or "").strip() for n in start.findall("onload")]
    check(loads[:3] == ["ClearProperty(functional_ready,home)", "ClearProperty(home_bg_fanart,home)",
                        "ClearProperty(home_bg_label,home)"],
          "Startup clears the ready flag and the background picture before handing over")
    check(service.profile_changed("A", "B") and not service.profile_changed("A", "A")
          and not service.profile_changed("A", "") and not service.profile_changed("", "B"),
          "only a known, different profile name counts as a change")
    check(run_body.index("profile_changed(own_profile") < run_body.index("_run_handlers(fast, failures)"),
          "the change is checked before any handler runs")
    reset()
    inc = parse("Includes.xml")
    exprs = {e.get("name"): (e.text or "").strip() for e in inc.iter("expression")}
    check(exprs.get("helper_ready") == "!String.IsEmpty(Window(home).Property(functional_ready))", "helper_ready expression")
    home_xml = open(os.path.join(XML, "Home.xml")).read()
    check(home_xml.count("<visible>$EXP[helper_ready]</visible>") == 6
          and "<visible>$EXP[engage_list_shown] + $EXP[helper_ready]</visible>" in home_xml,
          "captions, step buttons, hero, menu with its rows, the Continue tabs, the declutter centre and Coming Up wait for the helper")


def test_setup_login(service):
    """<summary>Checks the guided setup marks Adult not ready while Kodi's login screen is off.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_setup_login")
    checks = lambda entry, is_kids: [(32070, "ok")]
    entries = [{"name": "Kids"}, {"name": "Grown"}]
    rows, ready = service.setup_rows(entries, ["Kids"], ["Grown"], True, False, checks)
    check(not ready and (("check", 32086), "missing") in rows, "Adult with the login screen off: a missing row, not ready")
    rows, ready = service.setup_rows(entries, ["Kids"], ["Grown"], True, True, checks)
    check(ready and (("check", 32086), "ok") in rows, "with it on: ready")
    rows, ready = service.setup_rows(entries, ["Kids"], [], True, False, checks)
    check(ready and all(r[0] != ("check", 32086) for r in rows), "only for Adult: Kids alone never asks for it")


def test_kids_multi(service):
    """<summary>Checks several profiles per mode (KIDS-MULTI): the stored list, the flags, the tick list's offer, the setup rows, and the Kids Profile button offering only the other Kids profiles and Grown Ups.</summary>
    <param name="service">The imported service module.</param>"""
    print("running test_kids_multi")
    check(service.profile_list("A | B |  | A|C") == ["A", "B", "C"], "the stored list reads trimmed, in order, without repeats")
    check(service.profile_list("Kids") == ["Kids"] and service.profile_list("") == [], "a value from before is a list of one")
    check(service.join_profiles(["A", "B"]) == "A | B" and service.join_profiles([]) == "", "names join with the bar")
    xml_text = ('<settings version="2"><setting id="kids_mode_profile">Ann | Ben</setting>'
                '<setting id="adult_mode_profile">Grown | Ben</setting></settings>')
    flags = lambda who: service.profile_mode_flags(xml_text, who, False)
    check(flags("Ann") == {"kids_mode_active": True, "adult_mode_active": False}, "a second listed Kids profile is Kids")
    check(flags("Grown") == {"kids_mode_active": False, "adult_mode_active": True}, "a listed Adult profile is Adult")
    check(flags("Ben")["kids_mode_active"] and not flags("Ben")["adult_mode_active"], "on both lists, Kids wins")
    check(not any(flags("Guest").values()), "a profile on neither list is neither")
    check(not any(service.profile_mode_flags(xml_text, "Ann", True).values()), "the master never carries a flag")
    check(service.profile_mode_flags("<settings", "Ann", False) is None, "a half written file leaves the flags alone")
    check(service.pickable_profiles(["Main", "Ann", 'A"B', " Ben", "Cal "], "Main", []) == ["Ann"],
          "a name with a quote or an end space is not offered, since it would be stored as another")
    check(service.pickable_profiles(["Main", "Ann", "", "A|B", "Grown"], "Main", ["Grown"]) == ["Ann"],
          "the tick list leaves out the master, blanks, the other mode's profiles and names with a bar")
    check(service.kids_siblings(["Ann", "Ben"], "Ann") == ["Ben"] and service.kids_siblings(["Ann"], "Ann") == [],
          "the Kids Profile button offers only the other Kids profiles")

    # The setup: every chosen profile gets its own line and checks, and the login row comes once.
    entries = [{"name": "Ann"}, {"name": "Ben"}, {"name": "Grown"}]
    ok_checks = lambda entry, is_kids: [(32070, "ok")]
    rows, ready = service.setup_rows(entries, ["Ann", "Ben"], ["Grown"], True, True, ok_checks)
    labels = [r[0] for r in rows]
    check(((32088, "Ann"), "ok") in rows and ((32088, "Ben"), "ok") in rows and ((32089, "Grown"), "ok") in rows,
          "each Kids and Adult profile has its own line")
    check(labels.count(("check", 32086)) == 1 and ready, "one login screen row, and ready")
    rows, ready = service.setup_rows(entries, ["Ann", "Ben"], [], True, False,
                                     lambda entry, is_kids: [(32070, "missing" if entry["name"] == "Ben" else "ok")])
    check(not ready and (32069, "off") in rows, "one Kids profile not ready makes the box not ready; no Adult is off")
    rows, ready = service.setup_rows(entries, [], [], True, True, ok_checks)
    check(not ready and (32068, "missing") in rows, "no Kids profile is missing")
    rows, ready = service.setup_rows(entries, ["Ann"], ["Grown"], True, False, ok_checks)
    check(not ready, "an Adult profile with the login screen off is not ready")

    # The Kids Profile button.
    service.xbmcgui.Dialog = _Dialog
    service._L = lambda sid: "s%d" % sid
    STATE["labels"].clear()
    STATE["conds"].clear()
    STATE["builtins"].clear()
    PUBLISHED.clear()
    service._PUBLISHED_STATE.update({"dirty": False, "retired": False})
    rows_rpc = {"result": {"profiles": [{"label": "Main"}, {"label": "Ann"}, {"label": "Ben"}, {"label": "Grown"}]}}
    service._jsonrpc = lambda method, params=None: rows_rpc if method == "Profiles.GetProfiles" else {}
    helper = _helper(service)
    helper._kids_profiles = ["Ann", "Ben"]
    STATE["labels"]["System.ProfileName"] = "Ann"
    STATE["conds"]["Skin.HasSetting(kids_mode_active)"] = True
    STATE["conds"]["Skin.HasSetting(kids_mode_active) | Skin.HasSetting(adult_mode_active)"] = True
    helper._is_master_profile = lambda: False
    spawned = []
    helper._spawn_dialog = spawned.append
    helper._profile_switch()
    check(len(spawned) == 1 and not STATE["builtins"] and not PUBLISHED.get("profile_switching"),
          "with another Kids profile the press asks first, with no lockout yet")
    _Dialog.calls, _Dialog.answer = [], 0
    spawned[0]()
    sel = [c for c in _Dialog.calls if c[0] == "select"]
    check(sel and sel[0][1] == ["Ben", "s32090"], "the list is the other Kids profiles then Grown Ups, nothing else, got %r" % (sel,))
    check(STATE["builtins"] == ['LoadProfile("Ben",prompt)'] and PUBLISHED.get("profile_switching") == "1",
          "a Kids profile loads with its own prompt, and the lockout goes on")
    STATE["builtins"].clear()
    PUBLISHED.clear()
    _Dialog.answer = 1
    helper._kids_switch_pick(["Ben"])
    check(STATE["builtins"] == ['LoadProfile("Main",prompt)'], "Grown Ups loads the master, which asks its code")
    STATE["builtins"].clear()
    PUBLISHED.clear()
    _Dialog.answer = -1
    helper._kids_switch_pick(["Ben"])
    check(not STATE["builtins"] and not PUBLISHED.get("profile_switching"), "a cancel changes nothing and leaves no lockout")
    helper._kids_profiles = ["Ann"]
    spawned.clear()
    helper._profile_switch()
    check(not spawned and STATE["builtins"] == ['LoadProfile("Main",prompt)'],
          "the only Kids profile goes straight to Grown Ups, as before")
    STATE["builtins"].clear()
    STATE["conds"].clear()
    PUBLISHED.clear()

    po = open(PO).read()
    for sid in range(32087, 32092):
        check('msgctxt "#%d"' % sid in po, "string %d is in strings.po" % sid)


def test_setup_worker(service):
    """
    <summary>Runs the guided setup worker itself with Kodi faked: a name on
    both lists is checked as Kids only, and with several Kids profiles the end
    asks which one to switch into (KIDS-MULTI).</summary>
    <param name="service">The loaded service module with Kodi stubbed.</param>
    """
    print("running test_setup_worker")
    seen = {}

    def fake_rows(entries, kids, adult, has_locks, login, checks):
        """<summary>Records the lists the worker passes on.</summary>
        <returns>No rows, ready.</returns>"""
        seen["kids"], seen["adult"] = list(kids), list(adult)
        return [], True

    class _SetupDialog(_Dialog):
        """<summary>The dialog stub plus the text viewer and yes or no the setup uses.</summary>"""

        def textviewer(self, heading, text):
            """<summary>Accepts the report.</summary> <param name="heading">Ignored.</param>
            <param name="text">Ignored.</param>"""

        def yesno(self, heading, text):
            """<summary>Records the question and says yes.</summary> <param name="heading">Ignored.</param>
            <param name="text">The question.</param> <returns>True.</returns>"""
            _Dialog.calls.append(("yesno", text))
            return True

    real_rows, real_read = service.setup_rows, service._read_text
    service.setup_rows, service._read_text = fake_rows, (lambda path: None)
    service.xbmcgui.Dialog = _SetupDialog
    service._L = lambda sid: "s%d" % sid
    helper = _helper(service)
    helper._is_master_profile = lambda: True
    try:
        STATE["builtins"].clear()
        STATE["labels"]["Skin.String(kids_mode_profile)"] = "Ann | Ben"
        STATE["labels"]["Skin.String(adult_mode_profile)"] = "Ben | Grown"
        _Dialog.calls, _Dialog.answer = [], 1
        helper._profile_setup()
        check(seen.get("kids") == ["Ann", "Ben"] and seen.get("adult") == ["Grown"],
              "a name on both lists is reported as Kids only, got %r" % (seen,))
        sel = [c for c in _Dialog.calls if c[0] == "select"]
        check(sel and sel[0][1] == ["Ann", "Ben"], "several Kids profiles: asks which, got %r" % (sel,))
        check(STATE["builtins"] == ['LoadProfile("Ben",prompt)'], "and switches to the one picked")
        STATE["builtins"].clear()
        _Dialog.calls, _Dialog.answer = [], -1
        helper._profile_setup()
        check(not STATE["builtins"], "a cancel at the pick switches nowhere")
        STATE["labels"]["Skin.String(kids_mode_profile)"] = "Ann"
        _Dialog.calls = []
        helper._profile_setup()
        check([c[0] for c in _Dialog.calls] == ["yesno"] and STATE["builtins"] == ['LoadProfile("Ann",prompt)'],
              "one Kids profile: a yes or no, then that profile, as before")
    finally:
        service.setup_rows, service._read_text = real_rows, real_read
        STATE["builtins"].clear()
        STATE["labels"].pop("Skin.String(kids_mode_profile)", None)
        STATE["labels"].pop("Skin.String(adult_mode_profile)", None)


def main():
    """<summary>Runs every test and exits non zero on any failure.</summary>"""
    service = _stub_kodi()
    test_flags(service)
    test_update(service)
    test_tiles(service)
    test_picker(service)
    test_slot_leak(service)
    test_xml()
    test_fence_xml()
    test_menu_xml()
    test_kids_play(service)
    test_fence_route(service)
    test_side_menu_xml()
    test_parent_mode(service)
    test_profile_button(service)
    test_setup(service)
    test_profile_clean(service)
    test_setup_login(service)
    test_kids_multi(service)
    test_setup_worker(service)
    if FAILURES:
        print("test_kids_mode: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_kids_mode: all checks passed")


if __name__ == "__main__":
    main()
