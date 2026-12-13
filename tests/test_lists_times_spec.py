#!/usr/bin/env python3
"""
<summary>
Spec tests for LISTS-TIMES: the per list Show Finish Times switch and the finish time
text built by service.FunctionalHelper._list_item_times.
</summary>
<remarks>
Written from the specification alone. The Kodi stubs, the temporary profile and the
sample items come from tests/test_lists_api.py. The skin's strings.po has no entries
for the short day names (ids 41 to 47) because Kodi supplies them, so this file adds
them to the stub string table, which is what Kodi would answer. Exits non zero when a
check fails.

Usage:
    python3 tests/test_lists_times_spec.py
</remarks>
"""

import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_lists_api as T  # noqa: E402  (installs the Kodi stubs, imports service)

service = T.service
check = T.check

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
for _i, _name in enumerate(DAYS):
    T.STRINGS[41 + _i] = _name


class _File:
    """<summary>xbmcvfs.File over a local path, enough for Import Lists to read.</summary>"""

    def __init__(self, path, _mode="r"):
        """<summary>Open the file for reading.</summary>
        <param name="path">A local path; special:// paths are translated first.</param>
        <param name="_mode">Ignored, reading only.</param>"""
        self._fh = open(T._translate(path), encoding="utf-8")

    def read(self):
        """<summary>The whole file as text.</summary>
        <returns>The text.</returns>"""
        return self._fh.read()

    def close(self):
        """<summary>Close the file.</summary>"""
        self._fh.close()

    def __enter__(self):
        """<summary>Context manager entry.</summary>
        <returns>This file.</returns>"""
        return self

    def __exit__(self, *_exc):
        """<summary>Context manager exit: close.</summary>
        <param name="_exc">Exception details, ignored.</param>"""
        self.close()


T.xbmcvfs.File = _File


def hm(epoch):
    """<summary>HH:MM local time for an epoch.</summary>
    <param name="epoch">Epoch seconds.</param>
    <returns>The 24 hour text.</returns>"""
    return time.strftime("%H:%M", time.localtime(epoch))


def stamp(hour, minute=0):
    """<summary>Epoch for a fixed Monday (2 March 2026) at a local time.</summary>
    <param name="hour">Hour.</param>
    <param name="minute">Minute.</param>
    <returns>Epoch seconds.</returns>"""
    return time.mktime((2026, 3, 2, hour, minute, 0, 0, 0, -1))


def times(items, start):
    """<summary>Call the static method under test.</summary>
    <param name="items">Item dicts.</param>
    <param name="start">Start epoch.</param>
    <returns>The list of strings.</returns>"""
    return service.FunctionalHelper._list_item_times(items, start)


def test_one_string_per_item_in_order():
    """<summary>One string per item, first starting at start, then cumulative.</summary>"""
    start = stamp(10)
    out = times([{"duration": 3600}, {"duration": 1800}], start)
    check(len(out) == 2, "one string per item")
    check(hm(start) in out[0] and hm(start + 3600) in out[0], "first item runs start to start plus duration")
    check(hm(start + 3600) in out[1] and hm(start + 5400) in out[1],
          "second starts where the first finished and adds its own duration")
    check(out[0].index(hm(start)) < out[0].index(hm(start + 3600)), "start before finish in the text")
    check(out[0] == "%s to %s" % (hm(start), hm(start + 3600)), "template 32179 filled with start and finish")


def test_empty_items():
    """<summary>No items gives no strings.</summary>"""
    check(list(times([], stamp(10))) == [], "empty list gives empty result")


def test_no_day_prefix_same_day():
    """<summary>No short day name when everything is on the start's day.</summary>"""
    out = times([{"duration": 3600}], stamp(10))
    check(not any(d in out[0] for d in DAYS), "no day prefix on the same day")


def test_day_prefix_past_midnight():
    """<summary>A time on a later day gets the short day name and a space; earlier times do not.</summary>"""
    start = stamp(22)
    out = times([{"duration": 3600}, {"duration": 7200}], start)
    check(not any(d in out[0] for d in DAYS), "first item still the same day, no prefix")
    check("Tue " + hm(start + 10800) in out[1], "finish after midnight carries Tue and a space")
    check("Tue " + hm(start + 3600) not in out[1] and "Mon" not in out[1],
          "a time still on the start day is not prefixed")


def test_day_name_uses_weekday_index():
    """<summary>The prefix is string 41 plus tm_wday, so a Sunday start rolls to Mon (41).</summary>"""
    sunday = time.mktime((2026, 3, 8, 23, 0, 0, 0, 0, -1))
    out = times([{"duration": 7200}], sunday)
    check("Mon " + hm(sunday + 7200) in out[0], "Sunday into Monday gives Mon")


def test_unknown_length_then_blanks():
    """<summary>The first unknown length reads Length unknown; every item after it is blank.</summary>"""
    start = stamp(9)
    out = times([{"duration": 600}, {"duration": 0}, {"duration": 900}, {}], start)
    check(len(out) == 4, "still one string per item")
    check(out[0] != "" and "Length unknown" not in out[0], "known item before the unknown one is timed")
    check(out[1] == "Length unknown", "first unknown length gives string 32180")
    check(out[2] == "" and out[3] == "", "everything after the unknown is blank, even known lengths")


def test_missing_duration_is_unknown():
    """<summary>A missing duration key counts as unknown, same as zero.</summary>"""
    out = times([{}, {"duration": 60}], stamp(9))
    check(out == ["Length unknown", ""], "missing duration is unknown")


def test_times_flag_defaults_false_and_persists():
    """<summary>A list without "times" reads as False; the switch survives save and reload.</summary>"""
    helper = T.seed([{"name": "A", "items": [], "seq": 1}])
    with helper._lists_lock:
        check(not helper._lists[0].get("times", False), "missing times reads as False")
    with helper._lists_lock:
        helper._lists[0]["times"] = True
    helper._lists_save()
    check(T.on_disk()["lists"][0].get("times") is True, "times saved to disk")
    reloaded = T.service.FunctionalHelper()
    reloaded._lists_load()
    with reloaded._lists_lock:
        check(reloaded._lists[0].get("times") is True, "times survives a reload")


def test_worker_times_flips_selected_list():
    """<summary>The times command flips the switch on the selected (1 based) list and saves.</summary>"""
    helper = T.seed([{"name": "A", "items": [], "seq": 1}, {"name": "B", "items": [], "seq": 2}])
    helper._lists_sel = 2
    helper._lists_worker("times")
    saved = T.on_disk()["lists"]
    check(not saved[0].get("times", False) and saved[1].get("times") is True,
          "only the selected list was switched on, and saved")
    helper._lists_worker("times")
    saved = T.on_disk()["lists"]
    check(not saved[1].get("times", False), "a second press switches it off again")
    check(not saved[0].get("times", False), "the other list is untouched")


def test_import_carries_times():
    """<summary>Import Lists keeps the times switch on a new list.</summary>"""
    helper = T.seed([])
    path = os.path.join(T.PROFILE, "incoming_times.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "lists": [{"name": "On", "items": [], "times": True},
                                           {"name": "Off", "items": []}]}, fh)
    helper._lists_import(path)
    by_name = {l["name"]: l for l in T.on_disk()["lists"]}
    check(by_name.get("On", {}).get("times") is True, "imported list keeps times on")
    check(not by_name.get("Off", {}).get("times", False), "imported list without it stays off")


def main():
    """<summary>Run every test, clean up, and exit non zero on any failure.</summary>"""
    tests = [test_one_string_per_item_in_order, test_empty_items, test_no_day_prefix_same_day,
             test_day_prefix_past_midnight, test_day_name_uses_weekday_index,
             test_unknown_length_then_blanks, test_missing_duration_is_unknown,
             test_times_flag_defaults_false_and_persists, test_worker_times_flips_selected_list,
             test_import_carries_times]
    try:
        for test in tests:
            print("running " + test.__name__)
            test()
    finally:
        T.lists_api.stop()
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    if T.FAILURES:
        print("test_lists_times_spec: %d check(s) failed" % len(T.FAILURES))
        sys.exit(1)
    print("test_lists_times_spec: all checks passed")


if __name__ == "__main__":
    main()
