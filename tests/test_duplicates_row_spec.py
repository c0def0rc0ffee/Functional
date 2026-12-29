#!/usr/bin/env python3
"""
<summary>
Tests for the Home row of duplicated films and episodes, written from the spec
alone: the six pure functions, the empty row text, the strings, the picker, what the helper
publishes and when it reads the library again, and what a press on a poster
does. Each check names the spec point it concerns (A1 to E), as revised after
the live check, the owner's answers and a live look.
</summary>
<remarks>
No Kodi is needed. The stubs and rig come from tests/test_watchlist.py and
tests/test_home_widgets.py. The library is a fake put in place of
service._jsonrpc and taken out again after each test. Real threads are used,
and every worker thread (helper._dups_thread and helper._dialog_thread among
them) is joined with a timeout before anything is asserted. Exits non zero when a check fails.

Usage:
    PYTHONDONTWRITEBYTECODE=1 python3 tests/test_duplicates_row_spec.py
</remarks>
"""

import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_home_widgets as H  # noqa: E402  (installs the Kodi stubs, imports service)

W = H.W
T = H.T
service = H.service

REAL_THREAD = threading.Thread
JOIN_TIMEOUT = 60
FAILURES = []
CHECKS = []
THREAD_ERRORS = []
SOURCE_IDS = [31910, 31911, 31912, 31913, 31914, 31915, 31916]


def fail(msg):
    """
    <summary>Records one failed check and prints it.</summary>
    <param name="msg">What went wrong.</param>
    """
    FAILURES.append(msg)
    print("FAIL: " + msg)


def check(cond, what):
    """
    <summary>Records one check, failing when it does not hold.</summary>
    <param name="cond">True when the check passes.</param>
    <param name="what">The spec point and what was being checked.</param>
    <returns>True when it passed, so a caller can stop early.</returns>
    """
    CHECKS.append((bool(cond), what))
    if not cond:
        fail(what)
    return bool(cond)


def thread_error(args):
    """
    <summary>Keeps an exception that escaped a thread, which would otherwise only be printed.</summary>
    <param name="args">What threading.excepthook is given.</param>
    """
    THREAD_ERRORS.append("%s: %s" % (args.exc_type.__name__, args.exc_value))
    traceback.print_exception(args.exc_type, args.exc_value, args.exc_traceback)


def movie(mid, title, year=2000, imdb=None, tmdb=None, imdbnumber="", path=None):
    """
    <summary>One row as VideoLibrary.GetMovies returns it.</summary>
    <param name="mid">movieid.</param>
    <param name="title">The title.</param>
    <param name="year">The year.</param>
    <param name="imdb">uniqueid imdb, or None for none.</param>
    <param name="tmdb">uniqueid tmdb, or None for none.</param>
    <param name="imdbnumber">The imdbnumber field.</param>
    <param name="path">The file; made from the id when None.</param>
    <returns>A dict.</returns>
    """
    ids = {}
    if imdb is not None:
        ids["imdb"] = imdb
    if tmdb is not None:
        ids["tmdb"] = tmdb
    return {"movieid": mid, "label": title, "title": title, "year": year, "uniqueid": ids,
            "imdbnumber": imdbnumber, "file": path or "/media/films/%d.mkv" % mid}


def episode(eid, show, season, number, path=None, title=None):
    """
    <summary>One row as VideoLibrary.GetEpisodes returns it.</summary>
    <param name="eid">episodeid.</param>
    <param name="show">tvshowid.</param>
    <param name="season">Season number.</param>
    <param name="number">Episode number.</param>
    <param name="path">The file; made from the id when None.</param>
    <param name="title">The title; made from show, season and number when None, so copies agree.</param>
    <returns>A dict.</returns>
    """
    if title is None:
        title = "Part %d %d %d" % (show, season, number)
    return {"title": title, "episodeid": eid, "label": "Episode %d" % eid, "tvshowid": show, "season": season,
            "episode": number, "file": path or "/media/tv/%d.mkv" % eid}


class Library:
    """<summary>A fake library answering in place of service._jsonrpc.</summary>"""

    def __init__(self, movies=(), episodes=()):
        """
        <summary>Keep the rows.</summary>
        <param name="movies">Film rows.</param>
        <param name="episodes">Episode rows.</param>
        """
        self.movies = list(movies)
        self.episodes = list(episodes)
        self.art = {}
        self.ep_art = {}
        self.shows = {}
        self.streams = {}
        self.calls = []
        self.dead = False
        self.dead_from = None

    def __call__(self, method, params=None):
        """
        <summary>Answer one call, recording it.</summary>
        <param name="method">JSON-RPC method.</param>
        <param name="params">Its parameters.</param>
        <returns>A reply shaped as Kodi's, or an empty dict when the library is dead.</returns>
        """
        params = params or {}
        self.calls.append((method, params))
        if method in ("VideoLibrary.GetMovies", "VideoLibrary.GetEpisodes"):
            rows, key = (self.movies, "movies") if method.endswith("Movies") else (self.episodes, "episodes")
            limits = params.get("limits") or {}
            start, end = limits.get("start", 0), limits.get("end", len(rows))
            if self.dead or (self.dead_from is not None and start >= self.dead_from):
                return {}
            return {"result": {key: [dict(r) for r in rows[start:end]],
                               "limits": {"start": start, "end": min(end, len(rows)), "total": len(rows)}}}
        if params.get("properties") == ["streamdetails"]:
            film = method == "VideoLibrary.GetMovieDetails"
            ident = params["movieid" if film else "episodeid"]
            video = self.streams.get(ident, [{"width": 1000 + ident, "height": 500, "codec": "hevc"}])
            return {"result": {"moviedetails" if film else "episodedetails": {"streamdetails": {"video": video}}}}
        if method == "VideoLibrary.GetMovieDetails":
            if self.dead:
                return {}
            mid = params["movieid"]
            art = self.art.get(mid, {"poster": "poster%d" % mid})
            return {"result": {"moviedetails": {"movieid": mid, "art": art}}}
        if method == "VideoLibrary.GetEpisodeDetails":
            if self.dead:
                return {}
            eid = params["episodeid"]
            row = next(r for r in self.episodes if r["episodeid"] == eid)
            return {"result": {"episodedetails": {
                "episodeid": eid, "showtitle": self.shows.get(row["tvshowid"], "Show %d" % row["tvshowid"]),
                "art": self.ep_art.get(eid, {"season.poster": "season%d" % eid})}}}
        return {"result": "OK"}

    def of(self, method):
        """
        <summary>The parameters of every call to one method.</summary>
        <param name="method">JSON-RPC method.</param>
        <returns>A list of parameter dicts.</returns>
        """
        return [p for m, p in list(self.calls) if m == method]


class Session:
    """<summary>A rig, a helper and a fake library, put together and taken apart as one.</summary>"""

    def __init__(self, library=None, lists=()):
        """
        <summary>Install everything.</summary>
        <param name="library">The fake library; an empty one when None.</param>
        <param name="lists">Named lists for the helper.</param>
        """
        self.lib = library or Library()
        self.lists = list(lists)

    def __enter__(self):
        """
        <summary>Install the stubs, then put real threads and the fake library in place.</summary>
        <returns>The session.</returns>
        """
        self.rig = H.WRig()
        self.saved_rpc = service._jsonrpc
        service.threading.Thread = REAL_THREAD
        service._jsonrpc = self.lib
        self.helper = W.helper_with(self.lists)
        return self

    def __exit__(self, *_exc):
        """
        <summary>Put every stub back.</summary>
        <returns>False, so an exception still travels.</returns>
        """
        self.join()
        service._jsonrpc = self.saved_rpc
        self.rig.restore()
        return False

    def join(self):
        """
        <summary>Wait for every worker thread, failing if one does not end.</summary>
        <remarks>One worker may start another (a pop-up started from the pass
        that reads the command), so the list is read again until it is empty.
        This covers helper._dups_thread and helper._dialog_thread.</remarks>
        """
        for _round in range(10):
            workers = [t for t in threading.enumerate() if t is not threading.current_thread()]
            if not workers:
                return
            for thread in workers:
                thread.join(JOIN_TIMEOUT)
                if thread.is_alive():
                    fail("thread %s did not end within %d seconds" % (thread.name, JOIN_TIMEOUT))
                    return
        fail("worker threads kept starting new ones")

    def step(self, seconds=11):
        """
        <summary>One helper pass, then the threads are joined.</summary>
        <param name="seconds">How far the clock moves first.</param>
        """
        H.step(self.helper, self.rig, seconds)
        self.join()

    def scan(self):
        """<summary>A step that may start a scan, then the step that publishes it.</summary>"""
        self.step()
        self.step()

    def command(self, text):
        """
        <summary>Send a widget command and let the helper handle it.</summary>
        <param name="text">The command.</param>
        """
        self.rig.set_skin("widget_command", text)
        self.step()

    def duplicates(self, row, kind):
        """
        <summary>Set a row's skin strings to a duplicates row.</summary>
        <param name="row">1 to 3.</param>
        <param name="kind">movies or episodes.</param>
        """
        self.rig.set_skin("widget%d" % row, "list")
        self.rig.labels.pop("Skin.String(widget%d_list)" % row, None)
        self.rig.set_skin("widget%d_dups" % row, kind)

    def string(self, name):
        """
        <summary>A Skin.String as the rig holds it.</summary>
        <param name="name">The string's name.</param>
        <returns>Its value, or the empty text.</returns>
        """
        return self.rig.labels.get("Skin.String(%s)" % name, "")

    def scans(self):
        """
        <summary>How many times either library list has been asked for.</summary>
        <returns>The count of GetMovies and GetEpisodes calls.</returns>
        """
        return len(self.lib.of("VideoLibrary.GetMovies")) + len(self.lib.of("VideoLibrary.GetEpisodes"))


def prop(name, row=1):
    """
    <summary>One Home property of a row.</summary>
    <param name="name">The part after Widget.N.</param>
    <param name="row">The row.</param>
    <returns>The value, or None.</returns>
    """
    return T.PROPS.get("Widget.%d.%s" % (row, name))


def slot_labels(row=1):
    """
    <summary>The labels of a row's filled slots, in slot order.</summary>
    <param name="row">The row.</param>
    <returns>A list of texts.</returns>
    """
    return [prop("%d.Label" % m, row) for m in range(1, 14) if prop("%d.Label" % m, row)]


def ids_of(groups, key="movieid"):
    """
    <summary>Groups as sorted id lists, keeping the order of the groups.</summary>
    <param name="groups">What a grouping function returned.</param>
    <param name="key">The id field.</param>
    <returns>A list of lists.</returns>
    """
    return [sorted(r[key] for r in g) for g in groups]


def led(n, title, code=None):
    """
    <summary>The label a duplicates slot should carry, the count leading it.</summary>
    <param name="n">The number of copies.</param>
    <param name="title">The film or show title.</param>
    <param name="code">The S01E02 text of an episode, or None for a film.</param>
    <returns>The label text.</returns>
    """
    return " ".join(["%d\u00d7" % n] + ([code] if code else []) + [title])


def two_films():
    """
    <summary>A small library: Alpha twice, Beta three times and one single film.</summary>
    <returns>A Library.</returns>
    """
    return Library(movies=[
        movie(1, "Alpha", path="smb://user:pw@192.0.2.10/films/Alpha.mkv"),
        movie(2, "Beta", path="/media/films/Beta.mkv"),
        movie(3, "Alpha", path="/media/more/Alpha.mkv"),
        movie(4, "Beta", path="nfs://192.0.2.10/films/Beta.mkv"),
        movie(5, "Gamma"),
        movie(6, "Beta", path="smb://user@192.0.2.10/more/Beta.mkv")])


# ---- A. Pure functions --------------------------------------------------------

def test_a1_movie_ids():
    """<summary>A1: dup_movie_ids reads imdb and tmdb, strips and lowers them, and falls back to imdbnumber.</summary>"""
    f = service.dup_movie_ids
    for row, want, what in (
            ({"uniqueid": {"imdb": "  TT0000001 ", "tmdb": " 55 "}, "imdbnumber": ""},
             {"imdb": "tt0000001", "tmdb": "55"}, "both ids stripped and lower case"),
            ({"uniqueid": {"imdb": "", "tmdb": "  "}, "imdbnumber": ""}, {}, "empty values left out"),
            ({"uniqueid": {}, "imdbnumber": ""}, {}, "nothing to give"),
            ({"imdbnumber": "tt0000002"}, {"imdb": "tt0000002"}, "uniqueid missing, imdbnumber used"),
            ({"uniqueid": {"tmdb": "7"}, "imdbnumber": "tt0000003"},
             {"imdb": "tt0000003", "tmdb": "7"}, "imdbnumber fills a missing imdb"),
            ({"uniqueid": {"imdb": "tt0000004"}, "imdbnumber": "tt0000005"},
             {"imdb": "tt0000004"}, "uniqueid imdb wins over imdbnumber"),
            ({"uniqueid": {"imdb": ""}, "imdbnumber": "tt0000006"},
             {"imdb": "tt0000006"}, "an empty uniqueid imdb counts as none"),
            ({"uniqueid": {}, "imdbnumber": "550"}, {}, "imdbnumber without tt is not imdb"),
            ({"uniqueid": {"tvdb": "9", "unknown": "8"}, "imdbnumber": ""}, {}, "other id kinds ignored")):
        got = f(row)
        check(got == want, "A1 %s: wanted %r, got %r" % (what, want, got))


def test_a2_movie_groups():
    """<summary>A2: which films count as the same, chaining, order, and what is ignored.</summary>"""
    f = service.dup_movie_groups

    def expect(rows, want, what):
        """
        <summary>Check the groups of some rows, group order included.</summary>
        <param name="rows">The rows.</param>
        <param name="want">Sorted id lists in group order.</param>
        <param name="what">The rule.</param>
        """
        got = ids_of(f(rows))
        check(got == want, "A2 %s: wanted %r, got %r" % (what, want, got))

    expect([], [], "empty input")
    expect([movie(1, "Solo")], [], "one film alone")
    expect([movie(1, "A", imdb="tt1"), movie(2, "B", year=1990, imdb="TT1 ")], [[1, 2]], "shared imdb, titles differ")
    expect([movie(1, "A", tmdb="9"), movie(2, "B", year=1990, tmdb="9")], [[1, 2]], "shared tmdb, titles differ")
    expect([movie(1, "A", imdbnumber="tt5"), movie(2, "B", imdb="tt5")], [[1, 2]], "imdbnumber matches uniqueid imdb")
    expect([movie(1, "The  Big   Film"), movie(2, " the big film ")], [[1, 2]], "title ignores case and extra spaces")
    expect([movie(1, "A", year=1999), movie(2, "A", year=2000)], [], "different years")
    expect([movie(1, "A", imdb="tt1"), movie(2, "A", imdb="tt2")], [], "same name, different imdb")
    expect([movie(1, "A", tmdb="1"), movie(2, "A", tmdb="2")], [], "same name, different tmdb")
    expect([movie(1, "A", imdb="tt1"), movie(2, "A", tmdb="2")], [[1, 2]], "same name, ids of different kinds")
    expect([movie(1, "A", imdb="tt1"), movie(2, "A")], [[1, 2]], "same name, one without ids")
    expect([movie(1, "A", imdb="tt1", tmdb="3"), movie(2, "A", imdb="tt2", tmdb="3")], [[1, 2]], "a shared tmdb wins over differing imdb")
    expect([movie(1, ""), movie(2, "")], [], "empty titles do not match by name")
    expect([movie(1, "", imdb="tt1"), movie(2, "", imdb="tt1")], [[1, 2]], "empty titles match by id")
    expect([movie(1, "A", imdb="tt1"), movie(2, "B", imdb="tt1", tmdb="4"), movie(3, "C", tmdb="4")], [[1, 2, 3]], "ids chain")
    heat = lambda mid, **kw: movie(mid, "Heat", year=1995, **kw)
    expect([heat(1, imdb="tt1"), heat(2), heat(3, imdb="tt9")], [], "a row with no id does not join two films that clash")
    expect([heat(1, tmdb="1"), heat(2), heat(3, tmdb="9")], [], "the same with a tmdb clash")
    expect([heat(1, imdb="tt1"), heat(2, tmdb="5"), heat(3, imdb="tt9")], [], "a tmdb only row between clashing imdb rows")
    expect([heat(1, imdb="tt1"), heat(2), heat(3), heat(4, imdb="tt9")], [[2, 3]], "rows with the same id set still match by name")
    expect([heat(1, imdb="tt1"), heat(2, tmdb="5"), heat(3, tmdb="5"), heat(4, imdb="tt9")], [[2, 3]], "equal tmdb only rows between a clash")
    expect([heat(1, imdb="tt1"), heat(2, imdb="tt1"), heat(3), heat(4, imdb="tt9")], [[1, 2]], "id matches are unaffected by a clash")
    expect([heat(1, imdb="tt1"), heat(2), movie(3, "Heat", year=1996, imdb="tt9")], [[1, 2]], "a different year is no clash")
    expect([movie(1, "zulu"), movie(2, "zulu"), movie(3, "Mike", year=2005), movie(4, "Mike", year=2005),
            movie(5, "mike", year=1980), movie(6, "mike", year=1980), movie(7, "Alpha"), movie(8, "Alpha"),
            movie(9, "Yankee"), movie(10, "Yankee"), movie(11, "Yankee")],
           [[9, 10, 11], [7, 8], [5, 6], [3, 4], [1, 2]], "order: copies, title ignoring case, year")
    rows = [movie(1, "A"), movie(2, "A")]
    got = f([None, "x", 5, rows[0], [], rows[1]])
    check(ids_of(got) == [[1, 2]], "A2 non dict entries are ignored, got %r" % (got,))
    check(len(got) == 1 and all(any(g == r for r in rows) for g in got[0]), "A2 groups hold the original rows, got %r" % (got,))


def test_a3_episode_groups():
    """<summary>A3: episodes group by show, season and number, from any iterable, in the stated order.</summary>"""
    f = service.dup_episode_groups
    rows = [episode(1, 2, 1, 1), episode(2, 2, 1, 1), episode(3, 1, 2, 1), episode(4, 1, 2, 1),
            episode(5, 1, 1, 2), episode(6, 1, 1, 2), episode(7, 1, 1, 1), episode(8, 1, 1, 1),
            episode(9, 3, 4, 5), episode(10, 3, 4, 5), episode(11, 3, 4, 5),
            episode(12, 1, 0, 3), episode(13, 1, 0, 3),
            episode(14, 0, 1, 1), episode(15, 0, 1, 1), episode(16, -1, 1, 1), episode(17, -1, 1, 1),
            episode(18, 1, 1, 0), episode(19, 1, 1, 0), episode(20, 1, 1, -1), episode(21, 1, 1, -1),
            episode(22, 5, 1, 1)]
    want = [[9, 10, 11], [12, 13], [7, 8], [5, 6], [3, 4], [1, 2]]
    got = ids_of(f(r for r in rows), "episodeid")
    check(got == want, "A3 generator input, order and exclusions: wanted %r, got %r" % (want, got))
    check(ids_of(f(rows), "episodeid") == want, "A3 a list input gives the same groups")
    check(f([]) == [], "A3 empty input gives [], got %r" % (f([]),))

    def titled(*titles):
        """
        <summary>Copies of one episode number with the given titles.</summary>
        <param name="titles">One title each; None leaves the field out.</param>
        <returns>The sorted id lists of the groups.</returns>
        """
        made = []
        for eid, title in enumerate(titles, 1):
            row = episode(eid, 1, 1, 1, title=title or "")
            if title is None:
                del row["title"]
            made.append(row)
        return ids_of(f(made), "episodeid")

    for titles, expected, what in (
            (("Pilot", "Finale"), [], "different titles are not copies"),
            (("The  Pilot", " the pilot "), [[1, 2]], "title ignores case and extra spaces"),
            ((None, None), [[1, 2]], "a missing title on every row"),
            (("", ""), [[1, 2]], "an empty title on every row"),
            ((None, ""), [[1, 2]], "missing and empty titles"),
            (("", "Pilot"), [], "empty against a title"),
            (("Beta", "Alpha", "Beta", "Alpha"), [[2, 4], [1, 3]], "order by title last")):
        got = titled(*titles)
        check(got == expected, "A3 %s: wanted %r, got %r" % (what, expected, got))


def test_a4_where():
    """<summary>A4: dup_where drops credentials after every scheme and leaves everything else alone.</summary>"""
    for given, want in (
            ("smb://user:pw@192.0.2.10/share/f.mkv", "smb://192.0.2.10/share/f.mkv"),
            ("smb://user@192.0.2.10/share/f.mkv", "smb://192.0.2.10/share/f.mkv"),
            ("ftp://user:pw@nas.example:21/f.mkv", "ftp://nas.example:21/f.mkv"),
            ("smb://192.0.2.10/share/f.mkv", "smb://192.0.2.10/share/f.mkv"),
            ("smb://192.0.2.10/share/a@b.mkv", "smb://192.0.2.10/share/a@b.mkv"),
            ("/media/films/a@b.mkv", "/media/films/a@b.mkv"),
            ("/media/films/f.mkv", "/media/films/f.mkv"),
            ("smb://user:p@ss@192.0.2.10/share/f.mkv", "smb://192.0.2.10/share/f.mkv"),
            ("smb://user:pw@192.0.2.10/a@b/c@d.mkv", "smb://192.0.2.10/a@b/c@d.mkv"),
            ("smb://user:pw@192.0.2.10", "smb://192.0.2.10"),
            ("stack://smb://u:pw@192.0.2.10/a cd1.mkv , smb://u:pw@192.0.2.10/a cd2.mkv",
             "stack://smb://192.0.2.10/a cd1.mkv , smb://192.0.2.10/a cd2.mkv"),
            ("zip://smb%3a%2f%2fsomeone%3amadeup%40host%2fx.zip/a.mkv", "zip://smb%3a%2f%2fhost%2fx.zip/a.mkv"),
            ("zip://smb%3A%2F%2Fsomeone%3Amadeup%40host%2Fx.zip/a.mkv", "zip://smb%3A%2F%2Fhost%2Fx.zip/a.mkv"),
            ("zip://smb%3a%2f%2fsomeone%3amade%40up%40host%2fx.zip/a.mkv", "zip://smb%3a%2f%2fhost%2fx.zip/a.mkv"),
            ("zip://smb%3A%2F%2Fhost%2Fa%40b.zip/a.mkv", "zip://smb%3A%2F%2Fhost%2Fa%40b.zip/a.mkv"),
            (None, ""), ("", "")):
        got = service.dup_where(given)
        check(got == want, "A4 dup_where(%r) should be %r, got %r" % (given, want, got))


def test_a5_line():
    """<summary>A5: dup_line gives the file name, a middle dot and its folder, without credentials.</summary>"""
    dot = " \u00b7 "
    for given, want in (
            ("smb://bob:pw@nas/f/heat.mkv", "heat.mkv" + dot + "smb://nas/f/"),
            ("/a/b.mkv", "b.mkv" + dot + "/a/"),
            ("heat.mkv", "heat.mkv"),
            ("", ""), (None, ""),
            ("/heat.mkv", "heat.mkv" + dot + "/"),
            ("/a/b/", "/a/b/"),
            ("C:\\films\\heat.mkv", "heat.mkv" + dot + "C:\\films\\"),
            ("C:\\films/more\\heat.mkv", "heat.mkv" + dot + "C:\\films/more\\"),
            ("smb://user:p@ss@192.0.2.10/a@b/heat.mkv", "heat.mkv" + dot + "smb://192.0.2.10/a@b/"),
            ("stack://smb://u:pw@192.0.2.10/f/a cd1.mkv , smb://u:pw@192.0.2.10/f/a cd2.mkv",
             "a cd1.mkv" + dot + "smb://192.0.2.10/f/"),
            ("stack:///media/films/a cd1.mkv , /media/films/a cd2.mkv", "a cd1.mkv" + dot + "/media/films/")):
        got = service.dup_line(given)
        check(got == want, "A5 dup_line(%r) should be %r, got %r" % (given, want, got))


    facts = "1920\u00d71080" + dot + "HEVC" + dot + "4.2 GB"
    for given, want in (
            ("smb://bob:pw@nas/f/heat.mkv", facts + dot + "heat.mkv" + dot + "smb://nas/f/"),
            ("heat.mkv", facts + dot + "heat.mkv"),
            ("/heat.mkv", facts + dot + "heat.mkv" + dot + "/"),
            ("stack:///f/a cd1.mkv , /f/a cd2.mkv", facts + dot + "a cd1.mkv" + dot + "/f/"),
            ("plugin://plugin.video.jellyfin/abc/?filename=Clara+%282018%29.mp4&id=0123&dbid=5&mode=play",
             facts + dot + "Clara (2018).mp4" + dot + "plugin://plugin.video.jellyfin/")):
        got = service.dup_line(given, facts)
        check(got == want, "A5 dup_line(%r, facts) should be %r, got %r" % (given, want, got))
    for given, want in (
            ("plugin://plugin.video.jellyfin/abc/?filename=Clara+%282018%29.mp4&id=0123&dbid=5&mode=play",
             "Clara (2018).mp4" + dot + "plugin://plugin.video.jellyfin/"),
            ("plugin://plugin.video.example/?id=9&filename=Am%C3%A9lie%202.mkv",
             "Am\u00e9lie 2.mkv" + dot + "plugin://plugin.video.example/"),
            ("plugin://plugin.video.example/play/?id=9", "?id=9" + dot + "plugin://plugin.video.example/play/"),
            ("plugin://plugin.video.example/play/?filename=&id=9",
             "?filename=&id=9" + dot + "plugin://plugin.video.example/play/")):
        got = service.dup_line(given)
        check(got == want, "A5 dup_line(%r) should be %r, got %r" % (given, want, got))
    got = service.dup_line("/a/b.mkv", "")
    check(got == "b.mkv" + dot + "/a/", "A5 empty facts add nothing, got %r" % got)


def test_a6_facts():
    """<summary>A6: dup_facts joins the picture size, codec and file size it knows.</summary>"""
    dot = " \u00b7 "
    size = "1920\u00d71080"
    full = {"width": 1920, "height": 1080, "codec": "hevc"}
    for video, megabytes, want in (
            (full, 4300.8, size + dot + "HEVC" + dot + "4.2 GB"),
            (None, 0, ""), (None, None, ""), ({}, 0, ""),
            (None, 512, "512 MB"), ({}, 1, "1 MB"), (None, 0.5, ""),
            (None, 1023, "1023 MB"), (None, 1024, "1.0 GB"), (None, 1536, "1.5 GB"),
            (full, 0, size + dot + "HEVC"), (full, None, size + dot + "HEVC"),
            ({"width": 0, "height": 1080, "codec": "h264"}, 0, "H264"),
            ({"width": 1920, "height": 0, "codec": "h264"}, 0, "H264"),
            ({"codec": "av1"}, 2048, "AV1" + dot + "2.0 GB"),
            ({"width": 1920, "height": 1080, "codec": ""}, 0, size),
            ({"width": 1920, "height": 800, "codec": "h264", "duration": 7080}, 4300.8,
             "1920\u00d7800" + dot + "H264" + dot + "1h 58m" + dot + "4.2 GB"),
            ({"duration": 1500}, 0, "25m"), ({"duration": 7500}, 0, "2h 05m"), ({"duration": 3600}, 0, "1h 00m"),
            ({"duration": 3580}, 0, "1h 00m"), ({"duration": 3540}, 0, "59m"), ({"duration": 1529}, 0, "25m"),
            ({"duration": 1531}, 0, "26m"), ({"duration": 0}, 0, ""), ({"duration": 29}, 0, ""),
            ({"duration": 30}, 0, "1m"), ({"duration": 31}, 512, "1m" + dot + "512 MB"),
            ({"codec": "hevc", "duration": 7080}, 0, "HEVC" + dot + "1h 58m")):
        got = service.dup_facts(video, megabytes)
        check(got == want, "A6 dup_facts(%r, %r) should be %r, got %r" % (video, megabytes, want, got))


# ---- B. Strings ---------------------------------------------------------------

def test_b_strings():
    """<summary>B: strings 32270 to 32273 have the stated texts, once each.</summary>"""
    po = W.read(W.STRINGS)
    for sid, text in ((32270, "Duplicate Films"), (32271, "Duplicate Episodes"),
                      (32272, "%d copies"), (32273, "Copies of %s")):
        check(T.STRINGS.get(sid) == text, "B string %d should be %r, got %r" % (sid, text, T.STRINGS.get(sid)))
        check(po.count('msgctxt "#%d"' % sid) == 1, "B string %d should be defined exactly once" % sid)


def test_b_empty_row_text():
    """<summary>B: string 32274, the WidgetRowEmpty variables and the labels that use them.</summary>"""
    check(T.STRINGS.get(32274) == "No duplicates", "B string 32274 should be 'No duplicates', got %r" % T.STRINGS.get(32274))
    check(W.read(W.STRINGS).count('msgctxt "#32274"') == 1, "B string 32274 should be defined exactly once")
    includes = H.parse("Includes.xml")
    home = [c for c in H.parse("Includes_Home.xml").iter("control")]
    for n in (1, 2, 3):
        pairs = H.lookup(includes, "WidgetRowEmpty%d" % n)
        if not check(pairs is not None and len(pairs) == 2, "B WidgetRowEmpty%d should have two values, got %r" % (n, pairs)):
            continue
        cond = ("String.IsEqual(Skin.String(widget%d),list) + String.IsEmpty(Skin.String(widget%d_list))"
                " + !String.IsEmpty(Skin.String(widget%d_dups))" % (n, n, n))
        check(pairs[0] == (cond, "$LOCALIZE[32274]"), "B WidgetRowEmpty%d first value, got %r" % (n, pairs[0]))
        check(not pairs[1][0] and pairs[1][1] == "$LOCALIZE[31921]", "B WidgetRowEmpty%d default, got %r" % (n, pairs[1]))
        for src, lst, dups, want in (("list", "", "movies", 32274), ("list", "", "episodes", 32274),
                                     ("list", "Weekend", "movies", 31921), ("list", "", "", 31921),
                                     ("recent_movies", "", "movies", 31921)):
            env = H.Env(strings={"widget%d" % n: src, "widget%d_list" % n: lst, "widget%d_dups" % n: dups})
            got = H.resolve(pairs, env)
            check(got == "$LOCALIZE[%d]" % want, "B WidgetRowEmpty%d for %r %r %r should be %d, got %r" % (n, src, lst, dups, want, got))
        users = [c for c in home if c.get("type") == "label" and (c.findtext("label") or "").strip() == "$VAR[WidgetRowEmpty%d]" % n]
        check(len(users) == 1, "B exactly one label should read $VAR[WidgetRowEmpty%d], got %d" % (n, len(users)))
    bare = [c for c in home if (c.findtext("label") or "").strip() in ("31921", "$LOCALIZE[31921]")]
    check(not bare, "B no control should carry the bare label 31921, got %d" % len(bare))


# ---- C. Picker ----------------------------------------------------------------

def test_c_picker():
    """<summary>C: the lines offered, what each kind of choice sets, and the preselect.</summary>"""
    for names in ((), ("First", "Second")):
        lists = [{"name": n, "items": [W.item("A", "movie", 1)]} for n in names]
        with Session(lists=lists) as s:
            want = [T.STRINGS[31893]] + [T.STRINGS[i] for i in SOURCE_IDS] + \
                   [T.STRINGS[31917] % n for n in names] + [T.STRINGS[32270], T.STRINGS[32271]]
            films, eps = len(want) - 2, len(want) - 1
            for row in (1, 2, 3):
                def pick(index):
                    """
                    <summary>Run the row's picker and choose a line.</summary>
                    <param name="index">The line, or -1 to cancel.</param>
                    """
                    s.rig.dialogs.clear()
                    s.rig.builtins.clear()
                    s.rig.pick = index
                    s.command("pick:%d" % row)

                w, wl, wd = "widget%d" % row, "widget%d_list" % row, "widget%d_dups" % row
                pick(-1)
                if not check(len(s.rig.dialogs) == 1, "C pick:%d should open one dialog, got %d" % (row, len(s.rig.dialogs))):
                    continue
                lines = [str(x) for x in s.rig.dialogs[0][1]]
                check(lines == want, "C pick:%d lines should be %r, got %r" % (row, want, lines))
                for index, kind in ((films, "movies"), (eps, "episodes")):
                    s.rig.set_skin(w, "random_movies")
                    s.rig.set_skin(wl, "First")
                    pick(index)
                    got = (s.string(w), s.string(wd), s.string(wl))
                    check(got == ("list", kind, ""), "C row %d choosing %s should give (list, %s, empty), got %r" % (row, kind, kind, got))
                resets = "Skin.Reset(%s)" % wd
                choices = [(0, "Off"), (1, "a fixed source"), (7, "the last fixed source")]
                if names:
                    choices.append((8, "a named list"))
                for index, what in choices:
                    s.duplicates(row, "movies")
                    pick(index)
                    check(resets in s.rig.builtins, "C row %d choosing %s should issue %s, got %r" % (row, what, resets, s.rig.builtins))
                    check(s.string(wd) == "", "C row %d choosing %s should leave %s empty" % (row, what, wd))
                for index, kind in ((films, "movies"), (eps, "episodes")):
                    s.duplicates(row, kind)
                    pick(-1)
                    got = None
                    if s.rig.dialogs:
                        _h, _l, args, kw = s.rig.dialogs[0]
                        got = kw.get("preselect", args[0] if args and isinstance(args[0], int) else None)
                    check(got == index, "C row %d preselect on %s should be %d, got %r" % (row, kind, index, got))
                    check((s.string(w), s.string(wd)) == ("list", kind), "C row %d a cancelled pick should change nothing" % row)
                s.rig.set_skin(w, "")
                s.rig.labels.pop("Skin.String(%s)" % wd, None)


# ---- D. Publishing ------------------------------------------------------------

def test_d_films_published():
    """<summary>D: the film scan's calls, then count, total, label, sub and thumb of each slot.</summary>"""
    rows, mid = [], 0
    copies = {14: 3, 15: 4}
    for n in range(1, 16):
        for _c in range(copies.get(n, 2)):
            mid += 1
            rows.append(movie(mid, "Film %02d" % n))
    lib = Library(movies=rows + [movie(900, "Single")])
    with Session(lib) as s:
        s.duplicates(1, "movies")
        s.scan()
        calls = lib.of("VideoLibrary.GetMovies")
        if not check(len(calls) == 1, "D one GetMovies call for a small library, got %d" % len(calls)):
            return
        check(calls[0].get("limits") == {"start": 0, "end": 5000}, "D limits should be 0 to 5000, got %r" % calls[0].get("limits"))
        missing = {"title", "year", "imdbnumber", "uniqueid", "file"} - set(calls[0].get("properties") or ())
        check(not missing, "D GetMovies properties lack %r" % sorted(missing))
        groups = service.dup_movie_groups(rows)[:12]
        firsts = [g[0]["movieid"] for g in groups]
        details = lib.of("VideoLibrary.GetMovieDetails")
        check(sorted(p.get("movieid") for p in details) == sorted(firsts),
              "D one GetMovieDetails per shown group, for its first row: wanted %r, got %r" % (firsts, [p.get("movieid") for p in details]))
        check(all(p.get("properties") == ["art"] for p in details), "D GetMovieDetails should ask for art, got %r" % details[:1])
        check(prop("Count") == "12", "D Count should be 12, got %r" % prop("Count"))
        check(prop("Total") == "15", "D Total should be 15, got %r" % prop("Total"))
        titles = ["Film 15", "Film 14"] + ["Film %02d" % n for n in range(1, 11)]
        labels = [led(len(g), t) for t, g in zip(titles, groups)]
        check(slot_labels() == labels, "D labels in group order, wanted %r, got %r" % (labels, slot_labels()))
        for m, (title, group) in enumerate(zip(titles, groups), 1):
            sub = T.STRINGS[32272] % len(group)
            check(prop("%d.Sub" % m) == sub, "D slot %d Sub should be %r, got %r" % (m, sub, prop("%d.Sub" % m)))
            thumb = "poster%d" % group[0]["movieid"]
            check(prop("%d.Thumb" % m) == thumb, "D slot %d Thumb should be %r, got %r" % (m, thumb, prop("%d.Thumb" % m)))
        for field in ("Label", "Sub", "Thumb"):
            check(not prop("13.%s" % field), "D there should be no slot 13 %s" % field)


def test_d_paging():
    """<summary>D: more than 5000 films or episodes are read in pages until all are in.</summary>"""
    for kind in ("movies", "episodes"):
        if kind == "movies":
            rows = [movie(i, "Unique %d" % i) for i in range(1, 12001)]
            for i in (1, 6001, 11999):
                rows[i - 1] = movie(i, "Twin")
            lib, method = Library(movies=rows), "VideoLibrary.GetMovies"
        else:
            rows = [episode(i, 1, 1, i) for i in range(1, 12001)]
            for i in (1, 6001, 11999):
                rows[i - 1] = episode(i, 2, 1, 1)
            lib, method = Library(episodes=rows), "VideoLibrary.GetEpisodes"
        with Session(lib) as s:
            s.duplicates(1, kind)
            s.scan()
            limits = [p.get("limits") for p in lib.of(method)]
            want = [{"start": a, "end": a + 5000} for a in (0, 5000, 10000)]
            check(limits == want, "D %s paging should ask %r, got %r" % (kind, want, limits))
            check(prop("Count") == "1" and prop("Total") == "1", "D %s across pages: Count and Total should be 1, got %r %r" % (kind, prop("Count"), prop("Total")))
            suffix = T.STRINGS[32272] % 3
            check((prop("1.Sub") or "").endswith(suffix), "D %s copies on all three pages should be counted, got %r" % (kind, prop("1.Sub")))
    lib = Library(movies=[movie(i, "Unique %d" % i) for i in range(1, 5001)])
    with Session(lib) as s:
        s.duplicates(1, "movies")
        s.scan()
        check(len(lib.of("VideoLibrary.GetMovies")) == 1, "D exactly 5000 films need one page, got %d" % len(lib.of("VideoLibrary.GetMovies")))


def test_d_episodes_published():
    """<summary>D: the episode scan's calls, labels, sub texts and the order of preference for the thumb.</summary>"""
    rows = [episode(1, 1, 1, 2), episode(2, 1, 1, 2), episode(3, 2, 0, 3), episode(4, 2, 0, 3),
            episode(5, 3, 12, 10), episode(6, 3, 12, 10), episode(7, 3, 12, 10), episode(8, 4, 1, 1)]
    lib = Library(episodes=rows)
    lib.shows = {1: "First Show", 2: "Second Show", 3: "Third Show"}
    art = {"season.poster": "sp", "tvshow.poster": "tp", "thumb": "th"}
    groups = service.dup_episode_groups(rows)
    firsts = [g[0]["episodeid"] for g in groups]
    lib.ep_art = {firsts[0]: art, firsts[1]: {"tvshow.poster": "tp", "thumb": "th"}, firsts[2]: {"thumb": "th"}}
    with Session(lib) as s:
        s.duplicates(1, "episodes")
        s.scan()
        calls = lib.of("VideoLibrary.GetEpisodes")
        if not check(len(calls) == 1, "D one GetEpisodes call, got %d" % len(calls)):
            return
        check(calls[0].get("limits") == {"start": 0, "end": 5000}, "D episode limits, got %r" % calls[0].get("limits"))
        missing = {"tvshowid", "season", "episode", "title", "file"} - set(calls[0].get("properties") or ())
        check(not missing, "D GetEpisodes properties lack %r" % sorted(missing))
        details = lib.of("VideoLibrary.GetEpisodeDetails")
        check(sorted(p.get("episodeid") for p in details) == sorted(firsts), "D one GetEpisodeDetails per group, got %r" % details)
        check(all(set(p.get("properties") or ()) == {"showtitle", "art"} for p in details), "D details should ask showtitle and art, got %r" % details[:1])
        check(prop("Count") == "3" and prop("Total") == "3", "D episode Count and Total should be 3, got %r %r" % (prop("Count"), prop("Total")))
        dot = " \u00b7 "
        for m, (label, code, n, thumb) in enumerate((("Third Show", "S12E10", 3, "sp"), ("First Show", "S01E02", 2, "tp"),
                                                     ("Second Show", "S00E03", 2, "th")), 1):
            sub = code + dot + T.STRINGS[32272] % n
            got = (prop("%d.Label" % m), prop("%d.Sub" % m), prop("%d.Thumb" % m))
            want = (led(n, label, code), sub, thumb)
            check(got == want, "D episode slot %d should be %r, got %r" % (m, want, got))


def test_d_no_duplicates():
    """<summary>D: with nothing duplicated the count is "0", with no total and no slot labels.</summary>"""
    for kind, lib in (("movies", Library(movies=[movie(1, "A"), movie(2, "B")])), ("movies", Library()),
                      ("episodes", Library(episodes=[episode(1, 1, 1, 1)])), ("episodes", Library())):
        with Session(lib) as s:
            s.duplicates(1, kind)
            T.PROPS["Widget.1.Total"] = "9"
            s.scan()
            what = "%s, %d rows" % (kind, len(lib.movies) + len(lib.episodes))
            check(prop("Count") == "0", "D no duplicates (%s): Count should be '0', got %r" % (what, prop("Count")))
            check(prop("Total") is None or prop("Total") == "", "D no duplicates (%s): no Total, got %r" % (what, prop("Total")))
            check(not slot_labels(), "D no duplicates (%s): no slot labels, got %r" % (what, slot_labels()))


def test_d_list_row_wins():
    """<summary>D: a row with a list name is an ordinary list row, resets its dups string and has no total.</summary>"""
    lib = two_films()
    with Session(lib, lists=[{"name": "Weekend", "items": [W.item("Listed", "movie", 7)]}]) as s:
        for row in (1, 2, 3):
            s.duplicates(row, "movies" if row != 2 else "episodes")
            s.rig.set_skin("widget%d_list" % row, "Weekend")
            T.PROPS["Widget.%d.Total" % row] = "9"
        s.scan()
        for row in (1, 2, 3):
            check("Skin.Reset(widget%d_dups)" % row in s.rig.builtins, "D row %d with a list should issue Skin.Reset(widget%d_dups)" % (row, row))
            check(slot_labels(row) == ["Listed"] and prop("Count", row) == "1", "D row %d should show its list, got %r" % (row, slot_labels(row)))
            check(not prop("Total", row), "D a list row %d has no Total, got %r" % (row, prop("Total", row)))
        check(s.scans() == 0, "D with no duplicates row the library lists are never read, got %d calls" % s.scans())


def test_d_no_duplicates_row_no_reads():
    """<summary>D: with no row on duplicates GetMovies and GetEpisodes are never called.</summary>"""
    lib = two_films()
    with Session(lib) as s:
        for _i in range(3):
            s.step()
        s.rig.set_skin("widget1", "random_movies")
        s.rig.set_skin("widget2", "list")
        s.helper.onNotification("xbmc", "VideoLibrary.OnScanFinished", "{}")
        for _i in range(3):
            s.step()
        check(s.scans() == 0, "D no duplicates row: no library list reads, got %d" % s.scans())


def test_d_row_leaves_duplicates():
    """<summary>D: a row switched from duplicates to a source loses its total.</summary>"""
    with Session(two_films()) as s:
        s.duplicates(1, "movies")
        s.scan()
        check(prop("Total") == "2", "D before the switch Total should be 2, got %r" % prop("Total"))
        s.rig.set_skin("widget1", "recent_movies")
        s.rig.labels.pop("Skin.String(widget1_dups)", None)
        s.step()
        check(not prop("Total"), "D a source row has no Total, got %r" % prop("Total"))


def test_d_two_rows():
    """<summary>D: a film row and an episode row publish side by side.</summary>"""
    lib = two_films()
    lib.episodes = [episode(1, 1, 1, 1), episode(2, 1, 1, 1)]
    with Session(lib) as s:
        s.duplicates(2, "movies")
        s.duplicates(3, "episodes")
        for _i in range(3):
            s.step()
        check(slot_labels(2) == [led(3, "Beta"), led(2, "Alpha")], "D row 2 films, got %r" % slot_labels(2))
        check(slot_labels(3) == [led(2, "Show 1", "S01E01")], "D row 3 episodes, got %r" % slot_labels(3))


def test_d_rescan():
    """<summary>D: no rereading while nothing changes; the four library notices cause one; a plain update does not.</summary>"""
    for method, data, again in (
            ("VideoLibrary.OnScanFinished", "{}", True),
            ("VideoLibrary.OnCleanFinished", "{}", True),
            ("VideoLibrary.OnRemove", '{"id": 3, "type": "movie"}', True),
            ("VideoLibrary.OnUpdate", '{"added": true, "item": {"id": 9, "type": "movie"}}', True),
            ("VideoLibrary.OnUpdate", '{"item": {"id": 1, "type": "movie"}, "playcount": 1}', False)):
        lib = two_films()
        with Session(lib) as s:
            s.duplicates(1, "movies")
            s.scan()
            for _i in range(5):
                s.step()
            check(s.scans() == 1, "D nothing changed: one library read, got %d" % s.scans())
            lib.movies = [movie(20, "Delta"), movie(21, "Delta")]
            s.helper.onNotification("xbmc", method, data)
            s.step(6)
            s.step(1)
            s.step()
            if again:
                check(s.scans() == 2, "D %s should cause one more read, got %d reads in all" % (method, s.scans()))
                check(slot_labels() == [led(2, "Delta")] and prop("Count") == "1" and prop("Total") == "1",
                      "D after %s the row should show the new result, got %r %r %r" % (method, slot_labels(), prop("Count"), prop("Total")))
                check(not prop("2.Sub") and not prop("2.Thumb"), "D after %s the unused slot should be cleared" % method)
                lib.movies = [movie(22, "Lonely")]
                s.helper.onNotification("xbmc", method, data)
                s.step()
                s.step()
                check(prop("Count") == "0" and not prop("Total") and not slot_labels(),
                      "D after %s with no duplicates left, got %r %r %r" % (method, prop("Count"), prop("Total"), slot_labels()))
            else:
                check(s.scans() == 1, "D %s without 'added' should not cause a read, got %d" % (method, s.scans()))


def test_d_library_fails():
    """<summary>D: an empty reply leaves the row as it was, or empty, and raises nothing.</summary>"""
    for kind in ("movies", "episodes"):
        lib = two_films()
        lib.episodes = [episode(1, 1, 1, 1), episode(2, 1, 1, 1)]
        lib.dead = True
        with Session(lib) as s:
            s.duplicates(1, kind)
            for _i in range(3):
                s.step()
            check(prop("Count") in (None, "", "0") and not slot_labels() and not prop("Total"),
                  "D dead library from the start (%s): row should stay empty, got %r %r %r" % (kind, prop("Count"), slot_labels(), prop("Total")))
        lib.dead = False
        with Session(lib) as s:
            s.duplicates(1, kind)
            s.scan()
            before = (prop("Count"), prop("Total"), prop("1.Label"), prop("1.Sub"), prop("1.Thumb"))
            check(prop("Count") not in (None, "", "0"), "D (%s) the row should be filled before the failure" % kind)
            lib.dead = True
            s.helper.onNotification("xbmc", "VideoLibrary.OnScanFinished", "{}")
            s.scan()
            s.step()
            after = (prop("Count"), prop("Total"), prop("1.Label"), prop("1.Sub"), prop("1.Thumb"))
            check(after == before, "D dead rescan (%s) should keep %r, got %r" % (kind, before, after))
    lib = Library(movies=[movie(i, "Unique %d" % i) for i in range(1, 6001)])
    lib.movies[0], lib.movies[1] = movie(1, "Twin"), movie(2, "Twin")
    with Session(lib) as s:
        s.duplicates(1, "movies")
        s.scan()
        lib.dead_from = 5000
        lib.movies[1] = movie(2, "Other")
        s.helper.onNotification("xbmc", "VideoLibrary.OnScanFinished", "{}")
        s.scan()
        check(slot_labels() == [led(2, "Twin")], "D a failed second page should keep what the row had, got %r" % slot_labels())


def test_d_waits_for_library_scan():
    """<summary>D: no scan starts while Library.IsScanningVideo is true; it starts once that is false.</summary>"""
    for kind, method in (("movies", "VideoLibrary.GetMovies"), ("episodes", "VideoLibrary.GetEpisodes")):
        lib = two_films()
        lib.episodes = [episode(1, 1, 1, 1), episode(2, 1, 1, 1)]
        with Session(lib) as s:
            scanning = [True]

            def cond(text):
                """
                <summary>The rig's conditions, with the library scan flag added.</summary>
                <param name="text">The condition.</param>
                <returns>True or False.</returns>
                """
                if text == "Library.IsScanningVideo":
                    return scanning[0]
                return s.rig.cond(text)

            service.xbmc.getCondVisibility = cond
            s.duplicates(1, kind)
            for _i in range(4):
                s.step()
            check(not lib.of(method), "D %s: no scan while Kodi scans, got %d calls" % (kind, len(lib.of(method))))
            scanning[0] = False
            s.scan()
            check(len(lib.of(method)) == 1, "D %s: the scan should start once Kodi stops, got %d calls" % (kind, len(lib.of(method))))
            check(prop("Count") not in (None, "", "0"), "D %s: the row should fill then, got %r" % (kind, prop("Count")))
            scanning[0] = True
            s.helper.onNotification("xbmc", "VideoLibrary.OnUpdate", '{"added": true}')
            for _i in range(4):
                s.step()
            check(len(lib.of(method)) == 1, "D %s: no rescan while Kodi scans, got %d calls" % (kind, len(lib.of(method))))
            scanning[0] = False
            s.scan()
            check(len(lib.of(method)) == 2, "D %s: the rescan should follow once Kodi stops, got %d calls" % (kind, len(lib.of(method))))


# ---- E. Pressing a poster -----------------------------------------------------

def facts_of(ident):
    """
    <summary>The facts text for the fake library's default stream of one id, with no size.</summary>
    <param name="ident">movieid or episodeid.</param>
    <returns>The text.</returns>
    """
    return "%d\u00d7500 \u00b7 HEVC" % (1000 + ident)


class FakeStat:
    """<summary>Stands in for xbmcvfs.Stat, recording the paths looked at.</summary>"""

    sizes = {}
    seen = []
    broken = False

    def __init__(self, path):
        """
        <summary>Record the path.</summary>
        <param name="path">The file.</param>
        <exception cref="OSError">When the class is set to be broken.</exception>
        """
        FakeStat.seen.append(path)
        if FakeStat.broken:
            raise OSError("no such file")
        self.path = path

    def st_size(self):
        """<summary>The size set for the path.</summary><returns>Bytes, 0 when unknown.</returns>"""
        return FakeStat.sizes.get(self.path, 0)


def test_e_sizes():
    """<summary>E: the size is bytes / 1048576; plugin and stack files are not looked at; missing facts are left out.</summary>"""
    big = "smb://user:pw@192.0.2.10/f/big.mkv"
    small = "/media/films/small.mkv"
    stack = "stack:///media/films/two cd1.mkv , /media/films/two cd2.mkv"
    plugin = "plugin://plugin.video.example/play/?id=9"
    lib = Library(movies=[movie(i, "Delta", path=path) for i, path in enumerate((big, small, stack, plugin), 1)])
    lib.streams = {1: [{"width": 1920, "height": 1080, "codec": "hevc", "duration": 7080}, {"width": 1, "height": 1, "codec": "no"}],
                   2: [], 3: [{"width": 720, "height": 576, "codec": "h264"}], 4: []}
    had = getattr(T.xbmcvfs, "Stat", None)
    T.xbmcvfs.Stat = FakeStat
    try:
        with Session(lib) as s:
            s.duplicates(1, "movies")
            s.scan()
            group = service.dup_movie_groups(lib.movies)[0]
            dot = " \u00b7 "
            for broken in (False, True):
                FakeStat.broken = broken
                FakeStat.seen = []
                FakeStat.sizes = {big: int(4300.8 * 1048576), small: 512 * 1048576, stack: 999999999, plugin: 999999999}
                facts = {1: "1920\u00d71080" + dot + "HEVC" + dot + "1h 58m" + ("" if broken else dot + "4.2 GB"),
                         2: "" if broken else "512 MB", 3: "720\u00d7576" + dot + "H264", 4: ""}
                want = [service.dup_line(r["file"], facts[r["movieid"]]) for r in group]
                s.rig.dialogs.clear()
                s.rig.pick = -1
                s.command("play:1:1")
                got = [str(x) for x in s.rig.dialogs[0][1]] if s.rig.dialogs else None
                lead = facts[1] + dot + "big.mkv" + dot + "smb://192.0.2.10/f/"
                check(lead in (got or []), "E the first file's line should be %r, got %r" % (lead, got))
                check(got == want, "E sizes (stat %s): wanted %r, got %r" % ("failing" if broken else "working", want, got))
                check(sorted(FakeStat.seen) == sorted([big, small]), "E only plain files should be looked at, got %r" % FakeStat.seen)
    finally:
        if had is None:
            del T.xbmcvfs.Stat
        else:
            T.xbmcvfs.Stat = had


def test_e_press():
    """<summary>E: the dialog's heading and lines, what a choice opens, and that cancel opens nothing.</summary>"""
    for kind, row in (("movies", 1), ("episodes", 3)):
        lib = two_films()
        lib.episodes = [episode(31, 1, 1, 1, "smb://user:pw@192.0.2.10/tv/a.mkv"), episode(32, 2, 1, 1),
                        episode(33, 1, 1, 1, "/media/tv/a again.mkv"), episode(34, 2, 0, 12, "smb://user@192.0.2.10/tv/b.mkv")]
        lib.episodes[1] = episode(32, 2, 0, 12)
        key = "movieid" if kind == "movies" else "episodeid"
        rows = lib.movies if kind == "movies" else lib.episodes
        groups = (service.dup_movie_groups if kind == "movies" else service.dup_episode_groups)(rows)
        with Session(lib) as s:
            s.duplicates(row, kind)
            s.scan()
            for slot, group in enumerate(groups, 1):
                first = group[0]
                title = first["title"] if kind == "movies" else "Show %d S%02dE%02d" % (
                    first["tvshowid"], first["season"], first["episode"])
                want = [service.dup_line(r["file"], facts_of(r[key])) for r in group]
                for index in list(range(len(group))) + [-1]:
                    del lib.calls[:]
                    s.rig.dialogs.clear()
                    s.rig.builtins.clear()
                    s.rig.pick = index
                    s.command("play:%d:%d" % (row, slot))
                    where = "E %s slot %d pick %d" % (kind, slot, index)
                    if not check(len(s.rig.dialogs) == 1, "%s: one dialog, got %d" % (where, len(s.rig.dialogs))):
                        continue
                    heading, lines = s.rig.dialogs[0][0], [str(x) for x in s.rig.dialogs[0][1]]
                    check(heading == T.STRINGS[32273] % title, "%s: heading should be %r, got %r" % (where, T.STRINGS[32273] % title, heading))
                    check(lines == want, "%s: lines should be %r, got %r" % (where, want, lines))
                    check(not any("user" in line for line in lines), "%s: no credentials in the lines, got %r" % (where, lines))
                    method = "VideoLibrary.Get%sDetails" % ("Movie" if kind == "movies" else "Episode")
                    asked = [p for p in lib.of(method) if p.get("properties") == ["streamdetails"]]
                    check(sorted(p.get(key) for p in asked) == sorted(r[key] for r in group),
                          "%s: one stream details call per copy, got %r" % (where, asked))
                    opened = lib.of("Player.Open")
                    if index < 0:
                        check(not opened, "%s: cancel should play nothing, got %r" % (where, opened))
                    else:
                        expected = [{"item": {key: group[index][key]}, "options": {"resume": True}}]
                        check(opened == expected, "%s: should open %r, got %r" % (where, expected, opened))
            del lib.calls[:]
            s.rig.dialogs.clear()
            s.rig.pick = -1
            s.command("play:%d:1" % row)
            dot = " \u00b7 "

            def line(name, ident, folder):
                """
                <summary>One expected pop-up line with no file size.</summary>
                <param name="name">The file name.</param>
                <param name="ident">The library id, which sets the fake picture width.</param>
                <param name="folder">The folder.</param>
                <returns>The line.</returns>
                """
                return facts_of(ident) + dot + name + dot + folder

            if kind == "movies":
                literal = [line("Beta.mkv", 2, "/media/films/"), line("Beta.mkv", 4, "nfs://192.0.2.10/films/"),
                           line("Beta.mkv", 6, "smb://192.0.2.10/more/")]
                head = "Copies of Beta"
            else:
                literal = [line("a.mkv", 31, "smb://192.0.2.10/tv/"), line("a again.mkv", 33, "/media/tv/")]
                head = "Copies of Show 1 S01E01"
            shown = [(d[0], sorted(str(x) for x in d[1])) for d in s.rig.dialogs]
            check(shown == [(head, sorted(literal))], "E %s slot 1 should show %r, got %r" % (kind, (head, literal), shown))
            s.rig.dialogs.clear()
            s.rig.pick = 0
            s.command("play:%d:9" % row)
            check(not s.rig.dialogs and not lib.of("Player.Open"), "E %s: an empty slot should do nothing" % kind)


def main():
    """<summary>Runs every test and exits non zero on a failure.</summary>"""
    threading.excepthook = thread_error
    for name, fn in [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]:
        print("running " + name)
        before = len(THREAD_ERRORS)
        try:
            fn()
        except Exception as exc:  # a crash is a finding, reported rather than hidden
            traceback.print_exc()
            fail("%s raised %s: %s" % (name, type(exc).__name__, exc))
        for err in THREAD_ERRORS[before:]:
            fail("%s: an exception escaped a thread, %s" % (name, err))
    passed = sum(1 for ok, _ in CHECKS if ok)
    print("test_duplicates_row_spec: %d of %d checks passed" % (passed, len(CHECKS)))
    if FAILURES:
        print("test_duplicates_row_spec: %d failure(s)" % len(FAILURES))
        sys.exit(1)
    print("test_duplicates_row_spec: all checks passed")


if __name__ == "__main__":
    main()
