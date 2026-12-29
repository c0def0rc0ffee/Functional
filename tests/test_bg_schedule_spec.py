#!/usr/bin/env python3
"""
<summary>
Spec tests for the time of day background schedule: which slot is live at a
given clock time, how its stored values reach the live skin strings, and when
nothing is written.
</summary>
<remarks>
Written from the behaviour spec alone. No Kodi is needed: the stubs come from
tests/test_lists_api.py, imported as T, and the real FunctionalHelper is built.
The skin string store applies Skin.SetString and Skin.Reset builtins at once,
the clock is a replacement for the service module's time module whose
localtime answers a chosen hour and minute, and the original is restored in a
finally block. The names BG_SCHED_MAX_SLOTS and BG_SCHED_LIVE are read from
the class at run time. Exits non zero when a check fails.

Usage:
    python3 tests/test_bg_schedule_spec.py
</remarks>
"""
import os
import re
import shutil
import sys
import time as real_time
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lists_api as T  # noqa: E402

service = T.service
H = service.FunctionalHelper
FAILURES = []
STRINGS = {}
BUILTINS = []
CLOCK = [12, 0]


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


def builtin(text, *_a, **_k):
    """
    <summary>Records a builtin and applies Skin.SetString and Skin.Reset at once.</summary>
    <remarks>A value wrapped in double quotes, as Kodi's builtin syntax allows, is unwrapped.</remarks>
    <param name="text">The builtin text.</param>
    """
    BUILTINS.append(text)
    match = re.match(r"Skin\.SetString\(([^,]+),(.*)\)$", text)
    if match:
        text_value = match.group(2)
        if len(text_value) >= 2 and text_value[0] == '"' and text_value[-1] == '"':
            text_value = text_value[1:-1].replace('""', '"')
        STRINGS[match.group(1)] = text_value
        return
    match = re.match(r"Skin\.Reset\(([^)]+)\)$", text)
    if match:
        STRINGS.pop(match.group(1), None)


def info_label(label):
    """
    <summary>Answers Skin.String reads from the store.</summary>
    <param name="label">The info label.</param>
    <returns>The stored text, or an empty string.</returns>
    """
    match = re.match(r"Skin\.String\((.+)\)$", label)
    return STRINGS.get(match.group(1), "") if match else ""


def fake_localtime(*_a):
    """
    <summary>Answers the chosen clock time in place of time.localtime.</summary>
    <param name="_a">An optional timestamp, ignored.</param>
    <returns>A struct_time at the hour and minute held in CLOCK.</returns>
    """
    return real_time.struct_time((2030, 1, 2, CLOCK[0], CLOCK[1], 0, 2, 2, 0))


def make_fake_time():
    """
    <summary>Builds a copy of the time module whose localtime is the fake.</summary>
    <returns>A module like time with localtime replaced.</returns>
    """
    fake = types.ModuleType("time")
    fake.__dict__.update(real_time.__dict__)
    fake.localtime = fake_localtime
    return fake


def set_clock(hour, minute=0):
    """
    <summary>Moves the fake clock.</summary>
    <param name="hour">Hour, 0 to 23.</param>
    <param name="minute">Minute, 0 to 59.</param>
    """
    CLOCK[:] = [hour, minute]


def setup(starts, stored):
    """
    <summary>Clears the world and lays out a schedule.</summary>
    <param name="starts">The start text of each slot, in slot order.</param>
    <param name="stored">A dict of slot number to a dict of key to stored value.</param>
    <returns>A fresh helper.</returns>
    """
    STRINGS.clear()
    BUILTINS[:] = []
    T.CONDS.clear()
    T.SKIN_SETTINGS.clear()
    STRINGS["bg_schedule_slots"] = str(len(starts))
    for n, start in enumerate(starts, 1):
        STRINGS["bg_slot%d_start" % n] = start
        STRINGS["bg_slot%d_seeded" % n] = "1"
        for key in H.BG_SCHED_LIVE:
            STRINGS["bg_slot%d_%s" % (n, key)] = stored.get(n, {}).get(key, "")
    return H()


def values(n, blank=None):
    """
    <summary>Makes distinct stored values for one slot.</summary>
    <param name="n">The slot number.</param>
    <param name="blank">A key to store as empty, or None.</param>
    <returns>A dict of key to value.</returns>
    """
    return {key: ("" if key == blank else "v%d_%s" % (n, key)) for key in H.BG_SCHED_LIVE}


def live_is(n, blank=None):
    """
    <summary>Tests that every live string holds slot n's stored value.</summary>
    <param name="n">The slot number.</param>
    <param name="blank">The key stored empty, which must read empty.</param>
    <returns>True when every live string matches.</returns>
    """
    want = values(n, blank)
    return all(STRINGS.get(live, "") == want[key] for key, live in H.BG_SCHED_LIVE.items())


def snapshot_live():
    """
    <summary>Reads every live string.</summary>
    <returns>A dict of live string name to its text.</returns>
    """
    return {live: STRINGS.get(live, "") for live in H.BG_SCHED_LIVE.values()}


def run_tests():
    """<summary>Runs every check with the fake clock installed.</summary>"""
    key0 = sorted(H.BG_SCHED_LIVE)[0]
    two = {1: values(1, blank=key0), 2: values(2)}

    helper = setup(["08:00", "20:00"], two)
    for live in H.BG_SCHED_LIVE.values():
        STRINGS[live] = "old"
    set_clock(12)
    helper.update_bg_schedule()
    check("12:00 applies slot 1 to every live key", live_is(1, blank=key0), repr(snapshot_live()))
    check("a stored empty value clears the live key",
          STRINGS.get(H.BG_SCHED_LIVE[key0], "") == "")
    set_clock(20, 30)
    helper.update_bg_schedule()
    check("20:30 on the same helper applies slot 2", live_is(2), repr(snapshot_live()))

    helper = setup(["08:00", "20:00"], two)
    set_clock(3)
    helper.update_bg_schedule()
    check("before every start the latest slot is live", live_is(2), repr(snapshot_live()))

    # The exact minute a slot starts belongs to that slot, the minute before does not.
    for hour, minute, slot in ((8, 0, 1), (20, 0, 2), (7, 59, 2), (19, 59, 1)):
        helper = setup(["08:00", "20:00"], two)
        set_clock(hour, minute)
        helper.update_bg_schedule()
        check("%02d:%02d applies slot %d" % (hour, minute, slot),
              live_is(slot, blank=key0 if slot == 1 else None), repr(snapshot_live()))

    # Settings opened, slot 2 previewed there, settings closed: the clock's slot comes back.
    helper = setup(["08:00", "20:00"], two)
    set_clock(12)
    helper.update_bg_schedule()
    T.CONDS.add("Window.IsActive(skinsettings)")
    helper.update_bg_schedule()
    helper.update_bg_schedule()
    STRINGS["bg_edit_slot"] = "2"
    helper.update_bg_schedule()
    check("choosing slot 2 in settings previews it on the live keys", live_is(2),
          repr(snapshot_live()))
    T.CONDS.discard("Window.IsActive(skinsettings)")
    helper.update_bg_schedule()
    check("closing settings puts the clock's slot back", live_is(1, blank=key0),
          repr(snapshot_live()))
    check("the previewed slot keeps its own stored values",
          all(STRINGS.get("bg_slot2_%s" % key, "") == value
              for key, value in values(2).items()))

    helper = setup(["", "noon", "08:00"], {1: values(1), 2: values(2), 3: values(3)})
    set_clock(12)
    helper.update_bg_schedule()
    check("blank and invalid starts are ignored at 12:00", live_is(3), repr(snapshot_live()))
    helper = setup(["", "25:99", "08:00"], {1: values(1), 2: values(2), 3: values(3)})
    set_clock(3)
    helper.update_bg_schedule()
    check("blank and invalid starts are ignored at 03:00", live_is(3), repr(snapshot_live()))

    helper = setup(["18:00", "06:00", "12:00"], {1: values(1), 2: values(2), 3: values(3)})
    set_clock(13)
    helper.update_bg_schedule()
    check("starts out of slot order: slot 3 is live at 13:00", live_is(3), repr(snapshot_live()))

    for label, count in (("empty", ""), ("1", "1")):
        helper = setup(["08:00", "20:00"], two)
        STRINGS["bg_schedule_slots"] = count
        for live in H.BG_SCHED_LIVE.values():
            STRINGS[live] = "orig"
        before = dict(STRINGS)
        BUILTINS[:] = []
        set_clock(12)
        helper.update_bg_schedule()
        check("schedule off (%s): live keys are left as they were" % label,
              all(STRINGS.get(live) == "orig" for live in H.BG_SCHED_LIVE.values())
              and STRINGS == before and not BUILTINS, repr(BUILTINS))

    helper = setup(["08:00", "20:00"], two)
    set_clock(12)
    helper.update_bg_schedule()
    BUILTINS[:] = []
    helper.update_bg_schedule()
    helper.update_bg_schedule()
    writes = [b for b in BUILTINS if b.startswith(("Skin.SetString", "Skin.Reset"))]
    check("a second call with the same clock writes nothing", not writes, repr(writes))
    check("the slot cap constant is at least 2", H.BG_SCHED_MAX_SLOTS >= 2)


def main():
    """
    <summary>Installs the stubs and the clock, runs the checks and restores the clock.</summary>
    <returns>The process exit code.</returns>
    """
    T.xbmc.executebuiltin = builtin
    T.xbmc.getInfoLabel = info_label
    T.xbmc.getCondVisibility = T._cond
    original = service.time
    service.time = make_fake_time()
    try:
        run_tests()
    finally:
        service.time = original
    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    sys.exit(code)
