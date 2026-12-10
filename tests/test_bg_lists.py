"""
<summary>
Builder's tests for the background drawn from the skin's own lists
(BG-LISTS, the "lists" background mode). They cover what the spec tests in
test_bg_lists_spec.py leave out: the bg_command wiring, a refresh that finds
the same pool, an edited list keeping its place, an unreachable library,
the save hook and the settings rows' help and preview entries.
</summary>
<remarks>
Reuses the spec file's stubbed xbmc modules, fake library and helper
builder, so both files test the same service the same way. Run from the
project root: python3 tests/test_bg_lists.py
</remarks>
"""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_bg_lists_spec as spec  # noqa: E402

service = spec.service
check = spec.check
XML = spec.XML


def test_command_opens_picker():
    """<summary>bg_command pick_lists hands _pick_bg_lists to the one dialog slot.</summary>"""
    spec.reset()
    h = spec.helper()
    spawned = []
    h._spawn_dialog = spawned.append
    spec.LABELS["Skin.String(bg_command)"] = "pick_lists"
    service._COMMANDS_TAKEN.clear()
    h.update_bg_command()
    check(spawned == [h._pick_bg_lists], "pick_lists opens the lists picker, got %s" % spawned)


def _random_world():
    """
    <summary>A helper on a random lists source with its first round fetched and installed.</summary>
    <returns>(helper, source key).</returns>
    """
    spec.reset()
    h = spec.helper(spec.build_world())
    src = "lists:random:3,1"
    h._bg_source = src
    h._bg_items = h._bg_lists_items(src)
    return h, src


def test_same_pool_keeps_round():
    """<summary>A refresh that finds the same pool gives an equal list, so the worker leaves the round and its place alone.</summary>"""
    h, src = _random_world()
    first = h._bg_items
    check(len(first) == 5, "the world resolves to five pictures, got %d" % len(first))
    again = h._bg_lists_items(src)
    check(again == first, "the same pool keeps the round's order")


def test_caption_change_keeps_round():
    """<summary>Review finding 1: a changed watched date updates the caption but keeps the round's order.</summary>"""
    h, src = _random_world()
    order = [it["fanart"] for it in h._bg_items]
    spec._set_fanart("VideoLibrary.GetMovieDetails", 1, "moviedetails", "fan://m1",
                     {"lastplayed": "2026-12-01 20:00:00"})
    h._bg_lists_memo = {}   # what a library event does
    real_l = service._L
    # the stub strings carry no placeholder; the real "Last watched" one does
    service._L = lambda sid: "Last watched %s" if sid == 31620 else real_l(sid)
    try:
        again = h._bg_lists_items(src)
    finally:
        service._L = real_l
    check([it["fanart"] for it in again] == order, "the order survives a caption change")
    film = next(it for it in again if it["fanart"] == "fan://m1")
    check(film.get("watched"), "the caption is brought up to date")


def test_edit_mid_round_never_repeats():
    """<summary>Review finding 1: a picture added mid round lands among those not yet shown, and none shown comes back.</summary>"""
    for _ in range(40):
        h, src = _random_world()
        shown = []
        for i in range(2):
            h._bg_advance(h._bg_items, 1000.0 + i)
            shown.append(spec.prop("home_bg_fanart"))
        spec._set_fanart("VideoLibrary.GetMovieDetails", 8, "moviedetails", "fan://m8")
        h._bg_fetch_worker(src)
        rest = []
        for i in range(len(h._bg_items) - 2):
            h._bg_advance(h._bg_items, 2000.0 + i)
            rest.append(spec.prop("home_bg_fanart"))
        check(sorted(shown + rest) == sorted(it["fanart"] for it in h._bg_items),
              "the round shows every picture once, got %s then %s" % (shown, rest))


def test_first_shuffle_puts_screen_last():
    """<summary>Review finding 7: a first shuffle puts a picture already on screen last, so it does not show again at once.</summary>"""
    for _ in range(20):
        spec.reset()
        h = spec.helper(spec.build_world())
        spec._Window._props["home_bg_fanart"] = "fan://a50"
        items = h._bg_lists_items("lists:random:3,1")
        check(items[-1]["fanart"] == "fan://a50", "the picture on screen goes last, got %s" % items[-1]["fanart"])


def test_edit_keeps_place():
    """<summary>The fetch worker carries an edited ordered list on from the live picture, even while Back is walking the history.</summary>"""
    spec.reset()
    h = spec.helper(spec.build_world())
    src = "lists:order:3,1"
    h._bg_source = src
    h._bg_items = h._bg_lists_items(src)
    h._bg_history.append({"fanart": "fan://a50"})
    spec._Window._props["home_bg_fanart"] = "fan://m1"   # an older picture, walked back to
    h._lists[0]["items"].insert(0, {"dbtype": "musicvideo", "dbid": 4})
    h._lists[1]["items"].append({"dbtype": "movie", "dbid": 8})
    spec._set_fanart("VideoLibrary.GetMovieDetails", 8, "moviedetails", "fan://m8")
    h._bg_fetch_worker(src)
    shown = [it["fanart"] for it in h._bg_items]
    check(0 <= h._bg_idx < len(shown) and shown[h._bg_idx] == "fan://a50",
          "the place is the live picture, got index %d of %s" % (h._bg_idx, shown))


def test_new_list_never_takes_a_ticked_number():
    """<summary>Review finding 2: a seq still named by bg_lists or a slot copy is never handed to a new list.</summary>"""
    spec.reset()
    lists = [{"seq": 1}, {"seq": 2}]
    spec.LABELS["Skin.String(bg_lists)"] = "3"
    check(service.FunctionalHelper._lists_next_seq(lists) == 4, "a ticked deleted list's number is skipped")
    spec.LABELS.clear()
    spec.LABELS["Skin.String(bg_slot2_lists)"] = "1,7"
    check(service.FunctionalHelper._lists_next_seq(lists) == 8, "a slot copy's number is skipped")
    spec.LABELS.clear()
    check(service.FunctionalHelper._lists_next_seq(lists) == 3, "with nothing ticked it is max plus one")


def test_empty_pool_backs_off():
    """<summary>Review finding 3: an empty answered pool waits BG_LIST_REFRESH, an unanswered one BG_LISTS_ERROR_RETRY, not BG_EMPTY_RETRY.</summary>"""
    H = service.FunctionalHelper
    for answered, wait in ((True, H.BG_LIST_REFRESH), (False, H.BG_LISTS_ERROR_RETRY)):
        spec.reset()
        h = spec.helper([{"name": "Films", "seq": 3, "items": []}])
        spec.LABELS.update({"Skin.String(bg_mode)": "lists", "Skin.String(bg_lists)": "3"})
        h._bg_thread = None
        h._bg_source = "lists:order:3"
        h._bg_lists_state = ("lists:order:3", answered)
        started = []
        real = service.threading.Thread

        class Fake:
            """<summary>A thread that records being started and never runs.</summary>"""
            def __init__(self, *a, **k):
                """<summary>Ignore the target.</summary>"""
            def start(self):
                """<summary>Record the start.</summary>"""
                started.append(1)
            def is_alive(self):
                """<summary>Never running.</summary>"""
                return False
        service.threading.Thread = Fake
        try:
            now = service.time.time()
            h._bg_last_fetch = now - (wait - 5)
            h.update_home_bg()
            check(not started, "answered=%s: no refetch before %d s" % (answered, wait))
            h._bg_last_fetch = now - (wait + 5)
            h.update_home_bg()
            check(started, "answered=%s: a refetch after %d s" % (answered, wait))
        finally:
            service.threading.Thread = real


def test_long_lists_share_the_cap():
    """<summary>Review finding 4: each ticked list gives its share of BG_LISTS_MAX_ROWS, so a long first list cannot crowd out the next.</summary>"""
    spec.reset()
    cap = service.FunctionalHelper.BG_LISTS_MAX_ROWS
    for n in range(1, cap + 1):
        spec._set_fanart("VideoLibrary.GetMovieDetails", n, "moviedetails", "fan://big%d" % n)
    spec._set_fanart("VideoLibrary.GetMovieDetails", 99999, "moviedetails", "fan://small")
    h = spec.helper([
        {"name": "Big", "seq": 1, "items": [{"dbtype": "movie", "dbid": n} for n in range(1, cap + 1)]},
        {"name": "Small", "seq": 2, "items": [{"dbtype": "movie", "dbid": 99999}]}])
    pool = [it["fanart"] for it in h._fetch_list_pool([1, 2])]
    check("fan://small" in pool, "the second list is in the pool")
    check(len(pool) <= cap + 1, "the cap still holds, got %d" % len(pool))


def test_lookups_kept_until_library_event():
    """<summary>Review finding 4: a second fetch asks the library nothing new, and a library event clears what was kept.</summary>"""
    spec.reset()
    h = spec.helper(spec.build_world())
    h._fetch_list_pool([3, 1])
    asked = len(spec.RPC_LOG)
    h._fetch_list_pool([3, 1])
    again = [(m, p.get("movieid")) for m, p in spec.RPC_LOG[asked:]]
    # movie 8 is not in the fake library, so it never answered and is asked again
    check(again == [("VideoLibrary.GetMovieDetails", 8)],
          "only the unanswered lookup is asked again, got %s" % again)
    h._lib_event_first = 1.0
    h._lib_event_last = 0.0
    h.apply_library_events()
    check(h._bg_lists_memo == {}, "a library event clears what was kept")


def test_rows_without_id_match_by_title():
    """<summary>Live check finding: a film saved from an add-on stream matches one library film by title and year, an episode its show by name; no match or two matches are left out.</summary>"""
    spec.reset()
    spec._set_fanart("VideoLibrary.GetMovieDetails", 41, "moviedetails", "fan://m41")
    spec._set_fanart("VideoLibrary.GetTVShowDetails", 300, "tvshowdetails", "fan://s300")
    spec._set_fanart("VideoLibrary.GetMovieDetails", 61, "moviedetails", "fan://m61")
    found = {
        "Alpha": [{"movieid": 41, "year": 1990}, {"movieid": 42, "year": 2001}],
        "Twins": [{"movieid": 51, "year": 1985}, {"movieid": 52, "year": 1985}],
        "Lone": [{"movieid": 61, "year": 1999}],
    }
    shows = {"Some Show": [{"tvshowid": 300}], "Two Shows": [{"tvshowid": 1}, {"tvshowid": 2}]}
    plain = service._jsonrpc

    def fake(method, params=None):
        """<summary>The spec fake, plus title lookups.</summary>
        <param name="method">JSON-RPC method.</param><param name="params">Its params.</param>
        <returns>Kodi's reply shape.</returns>"""
        if method == "VideoLibrary.GetMovies":
            spec.RPC_LOG.append((method, dict(params)))
            return {"result": {"movies": found.get(params["filter"]["value"], [])}}
        if method == "VideoLibrary.GetTVShows":
            spec.RPC_LOG.append((method, dict(params)))
            return {"result": {"tvshows": shows.get(params["filter"]["value"], [])}}
        return plain(method, params)
    service._jsonrpc = fake
    try:
        h = spec.helper([{"name": "Streams", "seq": 1, "items": [
            {"dbtype": "movie", "dbid": 0, "label": "Alpha", "year": "1990"},
            {"dbtype": "movie", "dbid": 0, "label": "Alpha", "year": "1977"},
            {"dbtype": "movie", "dbid": 0, "label": "Twins", "year": "1985"},
            {"dbtype": "movie", "dbid": 0, "label": "Nowhere", "year": "2000"},
            {"dbtype": "movie", "dbid": 0, "label": "Lone", "year": ""},
            {"dbtype": "movie", "dbid": 0, "label": "Alpha", "year": "1990"},
            {"dbtype": "episode", "dbid": 0, "show": "Some Show"},
            {"dbtype": "episode", "dbid": 0, "show": "Some Show"},
            {"dbtype": "episode", "dbid": 0, "show": "Two Shows"}]}])
        pool = h._fetch_list_pool([1])
        first = [(m, p) for m, p in spec.RPC_LOG if m in ("VideoLibrary.GetMovies", "VideoLibrary.GetTVShows")]
        del spec.RPC_LOG[:]
        h._fetch_list_pool([1])
        second = [m for m, p in spec.RPC_LOG if m in ("VideoLibrary.GetMovies", "VideoLibrary.GetTVShows")]
    finally:
        service._jsonrpc = plain
    got = [(it["fanart"], it["dbtype"], it["dbid"]) for it in pool]
    check(got == [("fan://m41", "movie", 41), ("fan://m61", "movie", 61), ("fan://s300", "tvshow", 300)],
          "only the single matches join the pool, once each, got %s" % got)
    # quick review findings: the filter Kodi is sent, and one lookup per title
    filters = [p["filter"] for m, p in first]
    check(all(f["field"] == "title" and f["operator"] == "is" for f in filters),
          "every title lookup is an exact title filter, got %s" % filters)
    asked = sorted((m.split(".")[1], p["filter"]["value"]) for m, p in first)
    check(asked == [("GetMovies", "Alpha"), ("GetMovies", "Lone"), ("GetMovies", "Nowhere"),
                    ("GetMovies", "Twins"), ("GetTVShows", "Some Show"), ("GetTVShows", "Two Shows")],
          "each title is asked once, got %s" % asked)
    check(second == [], "a second fetch asks no title again, an empty answer included, got %s" % second)


def test_unreachable_library():
    """<summary>When not one lookup answers the pool is a LookupError, so the worker keeps the list on screen.</summary>"""
    spec.reset()
    h = spec.helper(spec.build_world())
    spec.FAKE_API.clear()
    try:
        h._fetch_list_pool([3, 1])
        check(False, "an unreachable library raises LookupError")
    except LookupError:
        pass
    spec.reset()
    h = spec.helper([{"name": "Files", "seq": 2, "items": [{"dbtype": "", "dbid": 0}]}])
    check(h._fetch_list_pool([2]) == [], "a list of plain files is an empty pool, not an error")


def test_save_refetches():
    """<summary>Saving the lists tells a lists background to fetch again, and leaves other sources alone.</summary>"""
    for source, want_zero in (("lists:order:3", True), ("random", False)):
        spec.reset()
        h = spec.helper(spec.build_world())
        tmp = tempfile.mkdtemp()
        h._lists_path = lambda: os.path.join(tmp, "lists.json")
        h._lists_io_lock = threading.Lock()
        h._lists_frozen = False
        h._lists_last = ""
        h._lists_sort_mode = ""
        h._lists_order_locked = lambda: None
        h._lists_publish = lambda: None
        h._bg_source = source
        h._bg_last_fetch = 123.0
        h._lists_save()
        check((h._bg_last_fetch == 0.0) == want_zero,
              "source %s: last fetch %s after a save" % (source, h._bg_last_fetch))


def test_rows_have_help_and_no_preview_reason():
    """<summary>Both new rows have a help line, are in the help shown list and are named as having no preview.</summary>"""
    helptext = open(os.path.join(XML, "Includes_SettingsHelp.xml"), encoding="utf-8").read()
    preview = open(os.path.join(XML, "Includes_SettingsPreview.xml"), encoding="utf-8").read()
    none_line = next(l for l in preview.splitlines() if 'name="settings_preview_none"' in l)
    shown_line = next(l for l in helptext.splitlines() if 'name="settings_help_shown"' in l)
    for rid in ("7159", "7160"):
        check('<value condition="Control.HasFocus(%s)">' % rid in helptext, "%s has a help line" % rid)
        check("Control.HasFocus(%s)" % rid in shown_line, "%s shows the help panel" % rid)
        check("Control.HasFocus(%s)" % rid in none_line, "%s is named as having no preview" % rid)


def main():
    """<summary>Run every test and exit non zero on any failure.</summary>
    <returns>Nothing; exits the process.</returns>"""
    tests = [test_command_opens_picker, test_same_pool_keeps_round,
             test_caption_change_keeps_round, test_edit_mid_round_never_repeats,
             test_first_shuffle_puts_screen_last, test_edit_keeps_place,
             test_new_list_never_takes_a_ticked_number, test_empty_pool_backs_off,
             test_long_lists_share_the_cap, test_lookups_kept_until_library_event,
             test_rows_without_id_match_by_title,
             test_unreachable_library, test_save_refetches,
             test_rows_have_help_and_no_preview_reason]
    for test in tests:
        print("running " + test.__name__)
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            check(False, "%s raised %s: %s" % (test.__name__, type(exc).__name__, exc))
    if spec.FAILURES:
        print("test_bg_lists: %d check(s) failed of %d tests" % (len(spec.FAILURES), len(tests)))
        sys.exit(1)
    print("test_bg_lists: all %d tests passed" % len(tests))


if __name__ == "__main__":
    main()
