#!/usr/bin/env python3
"""
<summary>
Spec tests for WEB-LISTS: lists_api.phone_view and lists_api.phone_change, the phone
page's view of the lists and the small set of changes it may make.
</summary>
<remarks>
Written from the specification alone. The Kodi stubs, temporary profile and sample
items come from tests/test_lists_api.py. Every saved change is also read back from
disk. Exits non zero when a check fails.

Usage:
    python3 tests/test_web_lists_spec.py
</remarks>
"""

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_lists_api as T  # noqa: E402  (installs the Kodi stubs, imports service)

api = T.lists_api
service = T.service
check = T.check


def movie(n):
    """<summary>A sample film record.</summary>
    <param name="n">A number making it unique.</param>
    <returns>The item dict.</returns>"""
    return {"label": "Film %d" % n, "dbtype": "movie", "dbid": 1000 + n, "duration": 6000,
            "file": "/m/film%d.mkv" % n}


def lst(name, seq, items=None, **extra):
    """<summary>A stored list dict.</summary>
    <param name="name">List name.</param>
    <param name="seq">Its id.</param>
    <param name="items">Item dicts.</param>
    <param name="extra">Further fields.</param>
    <returns>The list dict.</returns>"""
    return dict({"name": name, "seq": seq, "items": list(items or [])}, **extra)


def go(helper, op, version=None, **fields):
    """<summary>Run one phone_change at the current version unless one is given.</summary>
    <param name="helper">The helper.</param>
    <param name="op">The operation.</param>
    <param name="version">An explicit version, or None for the current one.</param>
    <param name="fields">The op fields.</param>
    <returns>(refusal, view).</returns>"""
    if version is None:
        version = api.phone_view(helper)["version"]
    return api.phone_change(helper, dict(fields, op=op, version=version))


def code(refusal):
    """<summary>The refusal's code, or None when there is none.</summary>
    <param name="refusal">The refusal or None.</param>
    <returns>The code.</returns>"""
    return getattr(refusal, "code", None) if refusal is not None else None


def view_list(helper, lid):
    """<summary>One list from a fresh view.</summary>
    <param name="helper">The helper.</param>
    <param name="lid">The list id.</param>
    <returns>The view's list dict or None.</returns>"""
    return next((l for l in api.phone_view(helper)["lists"] if l["id"] == lid), None)


def test_view_shape():
    """<summary>The view carries the named fields and no path or plugin URL.</summary>"""
    song = dict(T.SONG)
    helper = T.seed([lst("A", 4, [movie(1), song], times=True, fill=90)], last="A")
    view = api.phone_view(helper)
    for key in ("version", "sort", "sorts", "max_lists", "max_items", "fill_default", "lists"):
        check(key in view, "view has " + key)
    check(view["max_lists"] == service.FunctionalHelper.LISTS_MAX, "max_lists is the service cap")
    check(view["max_items"] == service.FunctionalHelper.LIST_ITEMS_MAX, "max_items is the service cap")
    one = view["lists"][0]
    for key in ("id", "name", "autoremove", "times", "fill", "radarr", "items"):
        check(key in one, "list has " + key)
    check(one["id"] == 4 and one["name"] == "A", "id is the seq")
    check(one["times"] is True and one["fill"] == 90, "times and fill reported")
    check(len(one["items"]) == 2 and all({"key", "label", "sub"} <= set(i) for i in one["items"]),
          "items carry key, label and sub")
    text = json.dumps(view)
    check("/m/film1.mkv" not in text and "plugin://" not in text and "token=abc" not in text,
          "no file path or plugin URL in the view")


def test_view_fill_default_when_unset():
    """<summary>An unset fill reads as the default.</summary>"""
    helper = T.seed([lst("A", 1)])
    view = api.phone_view(helper)
    check(view["lists"][0]["fill"] == view["fill_default"], "unset fill is the default")
    check(view["lists"][0]["times"] is False, "missing times reads False")


def test_version_changes_with_content():
    """<summary>The version moves when a list changes.</summary>"""
    helper = T.seed([lst("A", 1)])
    before = api.phone_view(helper)["version"]
    go(helper, "rename", id=1, name="B")
    check(api.phone_view(helper)["version"] != before, "version changes after a change")


def test_stale_version_changes_nothing():
    """<summary>A wrong version is refused "stale" and nothing is saved.</summary>"""
    helper = T.seed([lst("A", 1)])
    view = api.phone_view(helper)
    refusal, after = api.phone_change(helper, {"op": "rename", "version": "nope", "id": 1, "name": "Z"})
    check(code(refusal) == "stale", "stale code")
    check(refusal is not None and refusal.message, "refusal has a message")
    check(after["version"] == view["version"] and T.on_disk()["lists"][0]["name"] == "A",
          "nothing changed")


def test_new():
    """<summary>new makes an empty list and refuses bad names and a full box.</summary>"""
    helper = T.seed([lst("Films", 1)])
    refusal, view = go(helper, "new", name="Extra")
    check(refusal is None and [l["name"] for l in view["lists"]] == ["Films", "Extra"], "list added")
    check(view["lists"][1]["items"] == [], "new list is empty")
    check([l["name"] for l in T.on_disk()["lists"]] == ["Films", "Extra"], "new list on disk")
    for bad, why in (("", "empty"), ("   ", "blank"), ("x" * 101, "too long"), ("FILMS", "case clash")):
        refusal, _v = go(helper, "new", name=bad)
        check(code(refusal) == "name", "name refused: " + why)
    refusal, _v = go(helper, "new", name="x" * 100)
    check(refusal is None, "100 characters is allowed")
    full = T.seed([lst("L%d" % i, i) for i in range(1, service.FunctionalHelper.LISTS_MAX + 1)])
    refusal, _v = go(full, "new", name="One more")
    check(code(refusal) == "full", "full at LISTS_MAX")
    check(len(T.on_disk()["lists"]) == service.FunctionalHelper.LISTS_MAX, "nothing added when full")


def test_rename():
    """<summary>rename changes the name, follows the Add To List target and checks the name.</summary>"""
    helper = T.seed([lst("Old", 1), lst("Other", 2)], last="Old")
    refusal, _v = go(helper, "rename", id=1, name="New")
    check(refusal is None, "rename accepted")
    saved = T.on_disk()
    check(saved["lists"][0]["name"] == "New" and saved["last"] == "New", "renamed, target follows")
    check(code(go(helper, "rename", id=1, name="other")[0]) == "name", "clash with another list refused")
    check(code(go(helper, "rename", id=1, name="")[0]) == "name", "blank refused")
    check(code(go(helper, "rename", id=1, name="x" * 101)[0]) == "name", "over 100 refused")
    check(code(go(helper, "rename", id=99, name="Q")[0]) == "missing", "unknown id is missing")
    check(T.on_disk()["lists"][0]["name"] == "New", "refusals changed nothing")


def test_switch():
    """<summary>switch sets autoremove or times; anything else is a value refusal.</summary>"""
    helper = T.seed([lst("A", 1)])
    for which in ("autoremove", "times"):
        refusal, view = go(helper, "switch", id=1, which=which, on=True)
        check(refusal is None and view["lists"][0][which] is True, which + " on")
        check(T.on_disk()["lists"][0].get(which) is True, which + " saved")
        refusal, view = go(helper, "switch", id=1, which=which, on=False)
        check(refusal is None and view["lists"][0][which] is False, which + " off")
    check(code(go(helper, "switch", id=1, which="radarr", on=True)[0]) == "value", "other switch refused")
    check(code(go(helper, "switch", id=1, which="times", on="yes")[0]) == "value", "non bool on refused")
    check(code(go(helper, "switch", id=7, which="times", on=True)[0]) == "missing", "unknown list")


def test_fill():
    """<summary>fill takes an integer of 1 to 1439 minutes and refuses booleans and out of range.</summary>"""
    helper = T.seed([lst("A", 1)])
    for minutes in (1, 90, 1439):
        refusal, view = go(helper, "fill", id=1, minutes=minutes)
        check(refusal is None and view["lists"][0]["fill"] == minutes, "fill %d accepted" % minutes)
        check(T.on_disk()["lists"][0]["fill"] == minutes, "fill %d saved" % minutes)
    for bad in (0, 1440, -5, True, False, "30", 1.5, None):
        check(code(go(helper, "fill", id=1, minutes=bad)[0]) == "value", "fill refused: %r" % (bad,))
    check(T.on_disk()["lists"][0]["fill"] == 1439, "refusals left the last good value")


def test_sort():
    """<summary>sort accepts the named modes and saves; an unknown mode is refused.</summary>"""
    helper = T.seed([lst("B", 1), lst("A", 2)])
    for mode in ("name", "newest", "oldest", "most", "fewest", ""):
        refusal, view = go(helper, "sort", mode=mode)
        check(refusal is None and view["sort"] == mode, "sort " + repr(mode))
        check(T.on_disk()["sort"] == mode, "sort saved " + repr(mode))
    refusal, _v = go(helper, "sort", mode="bogus")
    check(refusal is not None, "unknown sort mode refused")
    check(T.on_disk()["sort"] == "", "bad mode left the sort alone")


def test_item_up_down_remove():
    """<summary>Item moves and removal need index and key to match.</summary>"""
    helper = T.seed([lst("A", 1, [movie(1), movie(2), movie(3)])])
    keys = [i["key"] for i in view_list(helper, 1)["items"]]
    labels = lambda: [i["label"] for i in T.on_disk()["lists"][0]["items"]]  # noqa: E731
    refusal, _v = go(helper, "item_up", id=1, index=1, key=keys[1])
    check(refusal is None and labels() == ["Film 2", "Film 1", "Film 3"], "item_up swaps with previous")
    keys = [i["key"] for i in view_list(helper, 1)["items"]]
    refusal, _v = go(helper, "item_down", id=1, index=0, key=keys[0])
    check(refusal is None and labels() == ["Film 1", "Film 2", "Film 3"], "item_down swaps with next")
    keys = [i["key"] for i in view_list(helper, 1)["items"]]
    check(code(go(helper, "item_remove", id=1, index=0, key=keys[1])[0]) == "missing",
          "key not matching the index is missing")
    check(code(go(helper, "item_remove", id=1, index=5, key=keys[0])[0]) == "missing",
          "index out of range is missing")
    check(code(go(helper, "item_up", id=1, index=1, key="nope")[0]) == "missing", "bad key missing")
    check(code(go(helper, "item_remove", id=9, index=0, key=keys[0])[0]) == "missing", "unknown list")
    check(labels() == ["Film 1", "Film 2", "Film 3"], "refusals changed nothing")
    refusal, view = go(helper, "item_remove", id=1, index=1, key=keys[1])
    check(refusal is None and labels() == ["Film 1", "Film 3"], "item removed")
    check(len(view["lists"][0]["items"]) == 2, "view shows the removal")


def test_item_to():
    """<summary>item_to moves the stored record unchanged to the end of the target.</summary>"""
    first = movie(1)
    helper = T.seed([lst("A", 1, [first, movie(2)]), lst("B", 2, [movie(3)])])
    key = view_list(helper, 1)["items"][0]["key"]
    with helper._lists_lock:
        first = dict(helper._lists[0]["items"][0])  # as loaded, after the file's own tidying
    refusal, _v = go(helper, "item_to", id=1, index=0, key=key, target=2)
    check(refusal is None, "move accepted")
    saved = T.on_disk()["lists"]
    check([i["label"] for i in saved[0]["items"]] == ["Film 2"], "removed from the source")
    check(saved[1]["items"][-1] == first and len(saved[1]["items"]) == 2,
          "stored record arrives unchanged at the end")


def test_item_to_refusals():
    """<summary>item_to refuses a duplicate, a full target, the same list and bad targets.</summary>"""
    helper = T.seed([lst("A", 1, [movie(1)]), lst("B", 2, [movie(1)])])
    key = view_list(helper, 1)["items"][0]["key"]
    check(code(go(helper, "item_to", id=1, index=0, key=key, target=2)[0]) == "duplicate",
          "already in the target is a duplicate")
    check(code(go(helper, "item_to", id=1, index=0, key=key, target=1)[0]) == "value",
          "same list is a value refusal")
    check(code(go(helper, "item_to", id=1, index=0, key=key, target=99)[0]) in ("missing", "value"),
          "unknown target refused")
    check(len(T.on_disk()["lists"][0]["items"]) == 1, "nothing moved")
    cap = service.FunctionalHelper.LIST_ITEMS_MAX
    helper = T.seed([lst("A", 1, [movie(100000)]),
                     lst("B", 2, [movie(i) for i in range(1, cap + 1)])])
    key = view_list(helper, 1)["items"][0]["key"]
    check(code(go(helper, "item_to", id=1, index=0, key=key, target=2)[0]) == "full",
          "full at LIST_ITEMS_MAX")
    saved = T.on_disk()["lists"]
    check(len(saved[0]["items"]) == 1 and len(saved[1]["items"]) == cap, "nothing moved when full")


def test_unknown_ops_and_delete():
    """<summary>Any other op, delete included, is refused "unknown" and deletes nothing.</summary>"""
    helper = T.seed([lst("A", 1, [movie(1)])])
    for op in ("delete", "remove", "", "drop_all", "restore"):
        refusal, _v = go(helper, op, id=1)
        check(code(refusal) == "unknown", "op %r is unknown" % op)
    saved = T.on_disk()["lists"]
    check(len(saved) == 1 and len(saved[0]["items"]) == 1, "nothing deleted")


def test_refusal_shape():
    """<summary>A refusal has code and message and the view is still returned.</summary>"""
    helper = T.seed([lst("A", 1)])
    refusal, view = go(helper, "new", name="")
    check(refusal.code == "name" and isinstance(refusal.message, str) and refusal.message,
          "code and message")
    check("lists" in view, "view returned with a refusal")


def main():
    """<summary>Run every test, clean up, and exit non zero on any failure.</summary>"""
    tests = [test_view_shape, test_view_fill_default_when_unset, test_version_changes_with_content,
             test_stale_version_changes_nothing, test_new, test_rename, test_switch, test_fill,
             test_sort, test_item_up_down_remove, test_item_to, test_item_to_refusals,
             test_unknown_ops_and_delete, test_refusal_shape]
    try:
        for test in tests:
            print("running " + test.__name__)
            test()
    finally:
        T.lists_api.stop()
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    if T.FAILURES:
        print("test_web_lists_spec: %d check(s) failed" % len(T.FAILURES))
        sys.exit(1)
    print("test_web_lists_spec: all checks passed")


if __name__ == "__main__":
    main()
