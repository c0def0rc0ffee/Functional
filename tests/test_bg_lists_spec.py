"""
<summary>
Spec tests for backgrounds drawn from the skin's own lists (background mode
"lists"): the settings XML wiring, the off by default rule, the pure helpers
that parse and label the ticked lists, the pool built from list items through
JSON-RPC, the order and random rotation, the source key and the picker.
</summary>
<remarks>
Written from the written contract only, without reading the implementation.
No Kodi is needed: the xbmc modules are stubbed in sys.modules before the
real service.py is imported, as tests/test_focus_background.py does it, and
the helper is built without its constructor. The module level _jsonrpc
function is replaced with a stub that dispatches on the method name and the
id in the params. Rotation is tested by calling _bg_advance directly and
reading home_bg_fanart, and the empty selection and the source key are driven
through update_home_bg with the fetch thread stood in as always busy.
Deliberately not covered: contract point 12 (saving lists forcing a refetch),
because the lists file path is not named in the contract and a safe stub of
it cannot be written blind; and the bg_command dispatch to the picker, whose
dispatcher is not named, so the picker is called directly. A standalone
script: run with python3 tests/test_bg_lists_spec.py from the project root.
</remarks>
"""
import os
import re
import sys
import threading
import types
import xml.etree.ElementTree as ET
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
XML = os.path.join(SKIN, "xml")

# What the stubs answer and record.
LABELS = {}
CALLS = []
RPC_LOG = []
PICKS = []
PICK_RESULT = [None]
FAKE_API = {}


class _Window:
    """<summary>xbmcgui.Window with a property store shared by every window.</summary>"""
    _props = {}

    def __init__(self, *_a):
        """<summary>Every window shares the one store.</summary>"""

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>The stored value or the empty string.</summary>"""
        return self._props.get(key, "")

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """<summary>Store the value.</summary>"""
        self._props[key] = value

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """<summary>Forget the value.</summary>"""
        self._props.pop(key, None)


class _Dialog:
    """<summary>xbmcgui.Dialog that records multiselect and declines everything else.</summary>"""
    def multiselect(self, heading, options, *args, **kwargs):
        """<summary>Record the call and return the answer set up by the test.</summary>
        <param name="heading">The dialog heading.</param>
        <param name="options">The names offered.</param>
        <returns>PICK_RESULT[0]: None for cancel or a list of indices.</returns>"""
        pre = kwargs.get("preselect", args[0] if args else None)
        PICKS.append({"heading": heading, "options": list(options), "preselect": pre})
        return PICK_RESULT[0]

    def __getattr__(self, _name):
        """<summary>Any other method: no, nothing, cancelled.</summary>"""
        return lambda *a, **k: None


class _Monitor:
    """<summary>xbmc.Monitor, as FunctionalHelper's base class.</summary>"""
    def abortRequested(self):  # noqa: N802 (Kodi API)
        """<summary>Kodi is never shutting down here.</summary>"""
        return False

    def waitForAbort(self, _timeout=0):  # noqa: N802 (Kodi API)
        """<summary>Never aborted, and no waiting either.</summary>"""
        return False


def _raw_rpc(text):
    """<summary>Record any raw JSON-RPC text the service sends directly.</summary>
    <param name="text">The request.</param>
    <returns>An empty object as text.</returns>"""
    RPC_LOG.append(("raw", text))
    return "{}"


xbmc = types.ModuleType("xbmc")
xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
xbmc.log = lambda *a, **k: None
xbmc.executeJSONRPC = _raw_rpc
xbmc.getCondVisibility = lambda text: text in TRUE
xbmc.getInfoLabel = lambda label: LABELS.get(label, "")
xbmc.getLocalizedString = lambda _sid: ""
xbmc.executebuiltin = lambda text, *a, **k: CALLS.append(text)
xbmc.getSkinDir = lambda: "skin.functional"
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
    getLocalizedString=lambda _sid: "", getAddonInfo=lambda _k: "")
xbmcvfs = types.ModuleType("xbmcvfs")
xbmcvfs.translatePath = lambda p: p
xbmcvfs.exists = lambda _p: False
xbmcvfs.mkdirs = lambda _p: True
TRUE = set()
for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon),
                  ("xbmcvfs", xbmcvfs)):
    sys.modules[name] = mod
sys.path.insert(0, SKIN)
import service  # noqa: E402

FAILURES = []
H = service.FunctionalHelper


def check(cond, what):
    """<summary>Record a failed expectation instead of stopping at it.</summary>
    <param name="cond">The expectation.</param>
    <param name="what">What was expected, for the report.</param>"""
    if not cond:
        FAILURES.append(what)
        print("  FAILED: " + what)


def prop(name):
    """<summary>A Home property as the skin would read it.</summary>
    <param name="name">The property name.</param>
    <returns>Its value or the empty string.</returns>"""
    return _Window._props.get(name, "")


def fake_jsonrpc(method, params=None):
    """
    <summary>Stand in for service._jsonrpc: dispatch on the method and the id in params.</summary>
    <param name="method">The JSON-RPC method.</param>
    <param name="params">The parameters; keys other than the id are ignored.</param>
    <returns>Kodi's reply dict from FAKE_API, or an empty dict when unknown.</returns>
    """
    RPC_LOG.append((method, dict(params or {})))
    idkey = {"VideoLibrary.GetMovieDetails": "movieid",
             "VideoLibrary.GetTVShowDetails": "tvshowid",
             "VideoLibrary.GetEpisodeDetails": "episodeid",
             "VideoLibrary.GetSeasonDetails": "seasonid",
             "VideoLibrary.GetMusicVideoDetails": "musicvideoid",
             "AudioLibrary.GetSongDetails": "songid",
             "AudioLibrary.GetArtistDetails": "artistid"}.get(method)
    if idkey is None or idkey not in (params or {}):
        return {}
    return FAKE_API.get((method, params[idkey]), {})


class _Busy:
    """<summary>A fetch thread that is always running, so update_home_bg never starts one.</summary>"""
    def is_alive(self):  # noqa: D401 (threading API)
        """<summary>Always busy.</summary>"""
        return True


def reset():
    """<summary>Clear every stub record and the Home properties.</summary>"""
    LABELS.clear()
    TRUE.clear()
    del CALLS[:]
    del RPC_LOG[:]
    del PICKS[:]
    PICK_RESULT[0] = None
    FAKE_API.clear()
    _Window._props.clear()
    service._jsonrpc = fake_jsonrpc


def helper(lists=None):
    """
    <summary>A FunctionalHelper without its constructor, holding only slideshow state.</summary>
    <param name="lists">What self._lists holds.</param>
    <returns>The helper; library fetchers record that they were asked.</returns>
    """
    h = object.__new__(H)
    h._lists = lists if lists is not None else []
    h._lists_lock = threading.Lock()   # every real helper has one
    h._bg_seed_pending = False
    h._bg_source = ""
    h._bg_items = []
    h._bg_idx = -1
    h._bg_last_change = 0.0
    h._bg_last_fetch = 0.0
    h._bg_recent_fallback = False
    h._bg_history = deque(maxlen=H.BG_HISTORY)
    h._bg_hist_pos = 0
    h._bg_thread = _Busy()
    h._bg_cache = {}
    h._bg_follow_empty = {}
    h._bg_follow_last = ""
    h.library_asked = []
    h._fetch_recent_movies = lambda: h.library_asked.append("recent") or []
    h._fetch_random_library = lambda *a, **k: h.library_asked.append("random") or []
    return h


def _set_fanart(method, ident, key, url, extra=None):
    """<summary>Add a details reply to FAKE_API.</summary>
    <param name="method">JSON-RPC method.</param>
    <param name="ident">The id asked for.</param>
    <param name="key">The result key, such as moviedetails.</param>
    <param name="url">Fanart URL, or None for a reply with no fanart.</param>
    <param name="extra">Further fields to put in the details dict.</param>"""
    d = dict(extra or {})
    if url is not None:
        d["art"] = {"fanart": url}
    FAKE_API[(method, ident)] = {"result": {key: d}}


def build_world():
    """
    <summary>Two lists and the library replies their items resolve through.</summary>
    <returns>The value for self._lists: list seq 3 first, then list seq 1.</returns>
    """
    _set_fanart("VideoLibrary.GetMovieDetails", 1, "moviedetails", "fan://m1")
    _set_fanart("VideoLibrary.GetMovieDetails", 2, "moviedetails", None)
    FAKE_API[("VideoLibrary.GetEpisodeDetails", 11)] = {
        "result": {"episodedetails": {"tvshowid": 100}}}
    _set_fanart("VideoLibrary.GetTVShowDetails", 100, "tvshowdetails", "fan://s100")
    FAKE_API[("AudioLibrary.GetSongDetails", 5)] = {
        "result": {"songdetails": {"artistid": [50, 51]}}}
    FAKE_API[("AudioLibrary.GetArtistDetails", 50)] = {
        "result": {"artistdetails": {"fanart": "fan://a50"}}}
    FAKE_API[("VideoLibrary.GetSeasonDetails", 7)] = {
        "result": {"seasondetails": {"tvshowid": 200}}}
    _set_fanart("VideoLibrary.GetTVShowDetails", 200, "tvshowdetails", "fan://s200")
    _set_fanart("VideoLibrary.GetMusicVideoDetails", 4, "musicvideodetails", "fan://mv4")
    films = {"name": "Films", "seq": 3, "items": [
        {"dbtype": "movie", "dbid": 1},
        {"dbtype": "episode", "dbid": 11},
        {"dbtype": "movie", "dbid": 2},
        {"dbtype": "movie", "dbid": 0}]}
    mixed = {"name": "Mixed", "seq": 1, "items": [
        {"dbtype": "tvshow", "dbid": 100},
        {"dbtype": "song", "dbid": 5},
        {"dbtype": "season", "dbid": 7},
        {"dbtype": "musicvideo", "dbid": 4},
        {"dbtype": "bogus", "dbid": 9},
        {"dbtype": "", "dbid": 0},
        {"dbtype": "movie", "dbid": 8}]}
    return [films, mixed]


def pictures(n):
    """<summary>Build a slideshow list.</summary>
    <param name="n">How many pictures.</param>
    <returns>A list of dicts with fanart p0 to p(n-1).</returns>"""
    return [{"fanart": "p%d" % i, "label": "Picture %d" % i} for i in range(n)]


def advance_and_read(h, items, count):
    """
    <summary>Call _bg_advance repeatedly and record which fanart showed each time.</summary>
    <param name="h">The helper, with its source already set.</param>
    <param name="items">The pool.</param>
    <param name="count">How many advances.</param>
    <returns>The list of home_bg_fanart values after each advance.</returns>
    """
    seen = []
    h._bg_items = items
    for i in range(count):
        h._bg_advance(items, 1000.0 + i * 100)
        seen.append(prop("home_bg_fanart"))
    return seen


def test_xml_cycle_goes_genre_lists_off():
    """<summary>Contract 1: genre goes to lists, and lists goes back to off.</summary>"""
    reset()
    root = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    btn = next(c for c in root.iter("control") if c.get("id") == "7116")
    clicks = [((o.get("condition") or ""), (o.text or "").strip()) for o in btn.findall("onclick")]
    to_lists = [c for c in clicks if c[1] == "Skin.SetString(bg_mode,lists)"]
    check(len(to_lists) == 1 and "bg_mode),genre)" in to_lists[0][0],
          "genre advances to lists, got %s" % to_lists)
    resets = [c for c in clicks if c[1] == "Skin.Reset(bg_mode)"]
    check(len(resets) == 1 and "bg_mode),lists)" in resets[0][0],
          "lists is the step that returns to off, got %s" % resets)


def _visible_when_lists(root, ctl):
    """<summary>Whether a control or an ancestor is visible only when bg_mode is lists.</summary>
    <param name="root">The XML root.</param>
    <param name="ctl">The control element.</param>
    <returns>True when a visible tag on it or a parent holds the condition.</returns>"""
    parents = {c: p for p in root.iter() for c in p}
    want = "String.IsEqual(Skin.String(bg_mode),lists)"
    node = ctl
    while node is not None:
        if any(want in (v.text or "") for v in node.findall("visible")):
            return True
        node = parents.get(node)
    return False


def test_xml_new_controls():
    """<summary>Contract 2: a pick button and an order cycle button, both shown only in lists mode.</summary>"""
    reset()
    root = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()
    pick = [c for c in root.iter("control")
            if any((o.text or "").strip() == "Skin.SetString(bg_command,pick_lists)"
                   for o in c.findall("onclick"))]
    check(len(pick) == 1, "exactly one pick_lists button, found %d" % len(pick))
    if pick:
        check(_visible_when_lists(root, pick[0]), "the pick button shows only when bg_mode is lists")
    order = [c for c in root.iter("control") if c.get("type") == "button"
             and any("bg_lists_order" in (o.text or "") for o in c.findall("onclick"))]
    check(len(order) == 1, "exactly one order button, found %d" % len(order))
    if order:
        texts = [(o.text or "").strip() for o in order[0].findall("onclick")]
        check("Skin.SetString(bg_lists_order,random)" in texts, "the order button can set random")
        check(any(t in ("Skin.Reset(bg_lists_order)", "Skin.SetString(bg_lists_order,)") for t in texts),
              "the order button can return to In Order, got %s" % texts)
        check(_visible_when_lists(root, order[0]), "the order button shows only when bg_mode is lists")


def test_xml_only_controls_write_lists_strings():
    """<summary>Contract 3: no XML file writes bg_lists, and bg_lists_order is written in SkinSettings.xml only.</summary>"""
    reset()
    pattern = re.compile(r"Skin\.(?:SetString|Reset|SetBool|ToggleSetting)\(\s*(bg_lists_order|bg_lists)\b")
    found = {}
    for fname in sorted(os.listdir(XML)):
        if fname.endswith(".xml"):
            text = open(os.path.join(XML, fname), encoding="utf-8").read()
            for m in pattern.finditer(text):
                found.setdefault(m.group(1), set()).add(fname)
    check("bg_lists" not in found, "no XML writes bg_lists, the picker does: %s" % found.get("bg_lists"))
    check(found.get("bg_lists_order", {"SkinSettings.xml"}) == {"SkinSettings.xml"},
          "bg_lists_order is written in SkinSettings.xml only, found %s" % found.get("bg_lists_order"))


def test_seed_stays_recent():
    """<summary>Contract 3: the fresh install seed is still recent and touches no lists string.</summary>"""
    reset()
    h = helper()
    h._bg_seed_pending = True
    h._bg_seed_fresh = True
    h._bg_seed_skin = "skin.functional"
    h._seed_bg_default()
    sets = [c for c in CALLS if "bg_mode" in c]
    check(len(sets) == 1 and "recent" in sets[0] and "lists" not in sets[0], "seed is recent, got %s" % sets)
    check(not any("bg_lists" in c for c in CALLS), "the seed writes no bg_lists string")


def test_sched_live_keys():
    """<summary>Contract 5: each schedule slot keeps its own lists and order.</summary>"""
    live = H.BG_SCHED_LIVE
    check(live.get("lists") == "bg_lists", "BG_SCHED_LIVE lists maps to bg_lists, got %r" % live.get("lists"))
    check(live.get("lists_order") == "bg_lists_order",
          "BG_SCHED_LIVE lists_order maps to bg_lists_order, got %r" % live.get("lists_order"))


def test_lists_seqs_parser():
    """<summary>Contract 6: order kept, duplicates dropped, junk and blanks ignored.</summary>"""
    check(H._bg_lists_seqs("3, 1,x,3,,") == [3, 1], "3, 1,x,3,, gives [3, 1]")
    check(H._bg_lists_seqs("") == [], "empty gives []")
    check(H._bg_lists_seqs("2,10,2,7") == [2, 10, 7], "ints keep first seen order")
    check(H._bg_lists_seqs(" , ,x") == [], "only junk gives []")


def test_lists_label():
    """<summary>Contract 7: names of ticked lists that exist, in lists order, comma joined.</summary>"""
    lists = [{"name": "A", "seq": 3}, {"name": "B", "seq": 1}, {"name": "C", "seq": 2}]
    check(H._bg_lists_label(lists, [1, 3, 9]) == "A, B", "lists order, missing seq ignored")
    check(H._bg_lists_label(lists, [2]) == "C", "single list")
    check(H._bg_lists_label(lists, []) == "", "no seqs gives empty")
    check(H._bg_lists_label(lists, [9]) == "", "no existing list gives empty")


def test_pool_order_and_resolution():
    """<summary>Contract 8: lists in screen order, own item order, each type resolved, skips and de-duplication.</summary>"""
    reset()
    h = helper(build_world())
    pool = h._fetch_list_pool([1, 3, 99])
    got = [(p.get("fanart"), p.get("dbtype"), p.get("dbid")) for p in pool]
    want = [("fan://m1", "movie", 1), ("fan://s100", "tvshow", 100), ("fan://a50", "artist", 50),
            ("fan://s200", "tvshow", 200), ("fan://mv4", "musicvideo", 4)]
    check(got == want, "pool is screen order, resolved and de-duplicated; got %s" % got)
    check(all("label" in p for p in pool), "every pool item has a label")
    only = [p["fanart"] for p in h._fetch_list_pool([3])]
    check(only == ["fan://m1", "fan://s100"], "only the ticked list is used, got %s" % only)
    check(h._fetch_list_pool([]) == [] and h._fetch_list_pool([99]) == [],
          "no seqs or unknown seqs give an empty pool")
    askedsong = [p for m, p in RPC_LOG if m == "AudioLibrary.GetArtistDetails"]
    check(all(p.get("artistid") == 50 for p in askedsong), "the first artist id of a song is used")


def test_empty_selection_shows_nothing():
    """<summary>Contract 9: mode lists with bg_lists empty shows nothing and queries no library.</summary>"""
    reset()
    h = helper(build_world())
    LABELS["Skin.String(bg_mode)"] = "lists"
    LABELS["Skin.String(bg_lists)"] = ""
    LABELS["Skin.String(bg_slideshow_interval)"] = "999"
    TRUE.add("Window.IsActive(home)")
    _Window._props["home_bg_fanart"] = "stale"
    h.update_home_bg()
    if h._bg_source and not h._bg_items:
        h._bg_last_fetch = service.time.time()
        h._bg_fetch_worker(h._bg_source)
        h.update_home_bg()
    check(prop("home_bg_fanart") == "", "home_bg_fanart is empty, got %r" % prop("home_bg_fanart"))
    check(not h.library_asked, "no library fallback fetch, asked %s" % h.library_asked)
    check(not [r for r in RPC_LOG if r[0] != "raw"], "no JSON-RPC lookups, got %s" % RPC_LOG)


def test_in_order_rotation_wraps():
    """<summary>Contract 10: with In Order the pictures follow pool order and wrap.</summary>"""
    reset()
    h = helper()
    h._bg_source = "lists:order:3,1"
    items = pictures(4)
    seen = advance_and_read(h, items, 10)
    idx = [int(s[1:]) if s.startswith("p") else -1 for s in seen]
    check(-1 not in idx, "every advance shows a pool picture, got %s" % seen)
    check(all(idx[i + 1] == (idx[i] + 1) % 4 for i in range(len(idx) - 1)),
          "pictures come in pool order and wrap, got %s" % seen)
    check(set(idx) == {0, 1, 2, 3}, "all four pictures appear")


def test_random_rotation_rounds():
    """<summary>Contract 10: random shows each picture once per round, reshuffles, and never repeats across the join.</summary>"""
    reset()
    h = helper()
    h._bg_source = "lists:random:3,1"
    n, rounds = 6, 30
    seen = advance_and_read(h, pictures(n), n * rounds)
    chunks = [seen[i * n:(i + 1) * n] for i in range(rounds)]
    check(all(sorted(c) == sorted(p["fanart"] for p in pictures(n)) for c in chunks),
          "every round shows each picture exactly once")
    check(all(chunks[i][-1] != chunks[i + 1][0] for i in range(rounds - 1)),
          "the first of a round is never the last of the one before")
    check(len({tuple(c) for c in chunks}) > 1, "later rounds are reshuffled, not repeated")
    reset()
    h = helper()
    h._bg_source = "lists:random:1"
    seen = advance_and_read(h, pictures(2), 100)
    check(all(seen[i] != seen[i + 1] for i in range(99)),
          "two pictures alternate, never the same twice running")


def test_source_key():
    """<summary>Contract 11: the source is lists:order or lists:random with the comma joined seqs.</summary>"""
    for order, want in (("", "lists:order:3,1"), ("random", "lists:random:3,1")):
        reset()
        h = helper(build_world())
        LABELS.update({"Skin.String(bg_mode)": "lists", "Skin.String(bg_lists)": "3,1",
                       "Skin.String(bg_lists_order)": order,
                       "Skin.String(bg_slideshow_interval)": "999"})
        TRUE.add("Window.IsActive(home)")
        h.update_home_bg()
        check(h._bg_source == want, "source is %r, got %r" % (want, h._bg_source))
    LABELS["Skin.String(bg_lists)"] = "1,3"
    h.update_home_bg()
    check(h._bg_source == "lists:random:1,3", "a different ticked order changes the key, got %r" % h._bg_source)


def test_picker_cancel_leaves_alone():
    """<summary>Contract 13: cancel writes nothing and the dialog gets names in list order and the ticked indices.</summary>"""
    reset()
    h = helper(build_world())
    LABELS["Skin.String(bg_lists)"] = "1"
    PICK_RESULT[0] = None
    h._pick_bg_lists()
    check(len(PICKS) == 1, "the multiselect dialog opens once")
    if PICKS:
        check(PICKS[0]["options"] == ["Films", "Mixed"], "names are in self._lists order, got %s" % PICKS[0]["options"])
        check(list(PICKS[0]["preselect"] or []) == [1], "ticked list is preselected, got %s" % PICKS[0]["preselect"])
    check(not [c for c in CALLS if "bg_lists" in c], "cancel leaves bg_lists alone, got %s" % CALLS)


def test_picker_writes_and_resets():
    """<summary>Contract 13: indices become seqs in list order; an empty list resets.</summary>"""
    reset()
    h = helper(build_world())
    PICK_RESULT[0] = [1, 0]
    h._pick_bg_lists()
    # The skin quotes every skin string it writes (Kodi cuts an unquoted
    # builtin argument at its first comma), so both forms are read as one.
    written = [c.replace('"', "") for c in CALLS]
    check("Skin.SetString(bg_lists,3,1)" in written, "both lists written as 3,1 in list order, got %s" % CALLS)
    LABELS["Skin.String(bg_lists)"] = "3,1"
    del CALLS[:]
    PICK_RESULT[0] = [1]
    h._pick_bg_lists()
    written = [c.replace('"', "") for c in CALLS]
    check("Skin.SetString(bg_lists,1)" in written, "one list written as 1, got %s" % CALLS)
    LABELS["Skin.String(bg_lists)"] = "1"
    del CALLS[:]
    PICK_RESULT[0] = []
    h._pick_bg_lists()
    check("Skin.Reset(bg_lists)" in CALLS and not [c for c in CALLS if "SetString(bg_lists" in c],
          "an empty tick list resets bg_lists, got %s" % CALLS)


def main():
    """<summary>Run every test and exit non zero on any failure.</summary>
    <returns>Nothing; exits the process.</returns>"""
    tests = [test_xml_cycle_goes_genre_lists_off, test_xml_new_controls,
             test_xml_only_controls_write_lists_strings, test_seed_stays_recent,
             test_sched_live_keys, test_lists_seqs_parser, test_lists_label,
             test_pool_order_and_resolution, test_empty_selection_shows_nothing,
             test_in_order_rotation_wraps, test_random_rotation_rounds, test_source_key,
             test_picker_cancel_leaves_alone, test_picker_writes_and_resets]
    for test in tests:
        print("running " + test.__name__)
        try:
            test()
        except Exception as exc:  # a missing feature raises; report it as this test's failure
            FAILURES.append("%s raised %s: %s" % (test.__name__, type(exc).__name__, exc))
            print("  FAILED: %s raised %s: %s" % (test.__name__, type(exc).__name__, exc))
    if FAILURES:
        print("test_bg_lists_spec: %d check(s) failed of %d tests" % (len(FAILURES), len(tests)))
        sys.exit(1)
    print("test_bg_lists_spec: all %d tests passed" % len(tests))


if __name__ == "__main__":
    main()
