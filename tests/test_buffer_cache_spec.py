#!/usr/bin/env python3
"""
<summary>
Spec tests for the buffer readout (update_buffer_stats) and the cache commands
(update_cache_command): the full file flag, the file details request and the
remote path guard, the preset cycling and reset, and the linkage between them.
</summary>
<remarks>
Written from the behaviour spec alone. No Kodi is needed: the stubs come from
tests/test_lists_api.py, imported as T, and the real FunctionalHelper is built.
Inside this file the JSON-RPC function, the condition and info label stubs and
the builtin handler are replaced: settings live in a dict, every call is
recorded, and Skin.SetString and Skin.Reset builtins are applied at once to a
skin string store. The names CACHE_MEM_PRESETS, CACHE_RF_PRESETS,
CACHE_MODE_PRESETS and CACHE_DEFAULTS are read from the class at run time.
Exits non zero when a check fails.

Usage:
    python3 tests/test_buffer_cache_spec.py
</remarks>
"""
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lists_api as T  # noqa: E402

service = T.service
H = service.FunctionalHelper
FAILURES = []
SETTINGS = {}
CALLS = []
TRUE = set()
STRINGS = {}
MEM, RF, MODE = "filecache.memorysize", "filecache.readfactor", "filecache.buffermode"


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


def fake_jsonrpc(text):
    """
    <summary>Answers the JSON-RPC calls the buffer and cache code makes.</summary>
    <param name="text">The request as JSON text.</param>
    <returns>The reply as JSON text.</returns>
    """
    req = json.loads(text)
    method, params = req["method"], req.get("params") or {}
    CALLS.append((method, params))
    result = {}
    if method == "Settings.GetSettingValue":
        result = {"value": SETTINGS.get(params["setting"])}
    elif method == "Settings.SetSettingValue":
        SETTINGS[params["setting"]] = params["value"]
        result = True
    elif method == "Player.GetActivePlayers":
        result = [{"playerid": 1, "type": "video"}]
    elif method == "Player.GetProperties":
        result = {"percentage": 40.0, "cachepercentage": 60.0,
                  "totaltime": {"hours": 1, "minutes": 30, "seconds": 0, "milliseconds": 0}}
    elif method == "Files.GetFileDetails":
        result = {"filedetails": {"size": 1000000}}
    return json.dumps({"jsonrpc": "2.0", "id": req.get("id", 1), "result": result})


def builtin(text, *_a, **_k):
    """
    <summary>Applies Skin.SetString and Skin.Reset builtins to the string store.</summary>
    <param name="text">The builtin text.</param>
    """
    match = re.match(r"Skin\.SetString\(([^,]+),(.*)\)$", text)
    if match:
        STRINGS[match.group(1)] = match.group(2)
        return
    match = re.match(r"Skin\.Reset\(([^)]+)\)$", text)
    if match:
        STRINGS.pop(match.group(1), None)


def info_label(label):
    """
    <summary>Answers Skin.String and Player.FilenameAndPath reads.</summary>
    <param name="label">The info label.</param>
    <returns>The stored text, or an empty string.</returns>
    """
    match = re.match(r"Skin\.String\((.+)\)$", label)
    if match:
        return STRINGS.get(match.group(1), "")
    return STRINGS.get("__label:" + label, "")


def cond(text):
    """
    <summary>Answers a visibility condition from the TRUE set.</summary>
    <param name="text">The condition text.</param>
    <returns>True when the condition is in TRUE.</returns>
    """
    return text in TRUE


T.xbmc.executeJSONRPC = fake_jsonrpc
T.xbmc.executebuiltin = builtin
T.xbmc.getInfoLabel = info_label
T.xbmc.getCondVisibility = cond


def reset():
    """<summary>Clears every record, setting, string, condition and property.</summary>"""
    SETTINGS.clear()
    CALLS[:] = []
    TRUE.clear()
    STRINGS.clear()
    T.PROPS.clear()
    SETTINGS.update({MEM: H.CACHE_DEFAULTS[MEM] if isinstance(H.CACHE_DEFAULTS, dict) else 0})


def play(path="/media/films/x.mkv", hide=False):
    """
    <summary>Pretends a video is playing.</summary>
    <param name="path">The value of Player.FilenameAndPath.</param>
    <param name="hide">True to switch hide_osd_buffer on.</param>
    """
    TRUE.add("Player.HasVideo")
    STRINGS["__label:Player.FilenameAndPath"] = path
    if hide:
        T.SKIN_SETTINGS.add("hide_osd_buffer")
    else:
        T.SKIN_SETTINGS.discard("hide_osd_buffer")
    TRUE.discard("Skin.HasSetting(hide_osd_buffer)")
    if hide:
        TRUE.add("Skin.HasSetting(hide_osd_buffer)")


def prop(name):
    """
    <summary>Reads a Home window property.</summary>
    <param name="name">The property name.</param>
    <returns>Its text, or an empty string.</returns>
    """
    return T.PROPS.get(name, "")


def detail_calls():
    """
    <summary>Lists the Files.GetFileDetails requests made so far.</summary>
    <returns>A list of parameter dicts.</returns>
    """
    return [p for m, p in list(CALLS) if m == "Files.GetFileDetails"]


def writes():
    """
    <summary>Lists the Settings.SetSettingValue requests made so far.</summary>
    <returns>A list of parameter dicts.</returns>
    """
    return [p for m, p in list(CALLS) if m == "Settings.SetSettingValue"]


def cache_step(setting, command, current):
    """
    <summary>Runs one cache command from a given current value.</summary>
    <param name="setting">The Kodi setting id.</param>
    <param name="command">The cache_command text.</param>
    <param name="current">The value the setting holds beforehand.</param>
    <returns>The value the setting holds afterwards.</returns>
    """
    reset()
    helper = H()
    SETTINGS.update({MEM: H.CACHE_MEM_PRESETS[0], RF: H.CACHE_RF_PRESETS[0],
                     MODE: H.CACHE_MODE_PRESETS[0]})
    SETTINGS[setting] = current
    helper.update_cache_command()
    STRINGS["cache_command"] = command
    helper.update_cache_command()
    return SETTINGS[setting]


def stats_once(memory):
    """
    <summary>Runs update_buffer_stats once on a fresh helper during playback.</summary>
    <param name="memory">The filecache.memorysize value.</param>
    """
    reset()
    SETTINGS[MEM] = memory
    play()
    H().update_buffer_stats()


def main():
    """
    <summary>Runs every check.</summary>
    <returns>The process exit code.</returns>
    """
    for value, want in ((0, "1"), (20, ""), (1, "")):
        stats_once(value)
        check("memorysize %s gives buffer_fullfile %r" % (value, want),
              prop("buffer_fullfile") == want, repr(prop("buffer_fullfile")))

    reset()
    play()
    helper = H()
    helper.update_buffer_stats()
    end = time.time() + 2
    while time.time() < end and not detail_calls():
        time.sleep(0.05)
    check("a local path makes a Files.GetFileDetails request for that path",
          any(p.get("file") == "/media/films/x.mkv" for p in detail_calls()), repr(detail_calls()))

    for prefix in ("http://", "https://", "plugin://", "pvr://", "rtsp://", "rtmp://",
                   "udp://", "ftp://"):
        for variant in (prefix, prefix.upper(), prefix.capitalize()):
            reset()
            play(variant + "example.test/stream")
            helper = H()
            for _i in range(4):
                helper.update_buffer_stats()
            time.sleep(0.5)
            check("%s never triggers Files.GetFileDetails" % variant, not detail_calls())

    reset()
    # memorysize 0, so the flag is up before the stop and the clear can be seen
    SETTINGS[MEM] = 0
    play()
    helper = H()
    helper.update_buffer_stats()
    time.sleep(0.2)
    check("buffer_fullfile is up before the video stops", prop("buffer_fullfile") == "1",
          repr(prop("buffer_fullfile")))
    T.PROPS.setdefault("buffer_detail", "x")
    TRUE.discard("Player.HasVideo")
    helper.update_buffer_stats()
    check("buffer_fullfile is cleared when the video stops", prop("buffer_fullfile") == "")
    check("buffer_detail is cleared when the video stops", prop("buffer_detail") == "")

    for setting, presets, command in ((MEM, H.CACHE_MEM_PRESETS, "mem"),
                                      (RF, H.CACHE_RF_PRESETS, "readfactor"),
                                      (MODE, H.CACHE_MODE_PRESETS, "mode")):
        for i, current in enumerate(presets):
            want = presets[(i + 1) % len(presets)]
            got = cache_step(setting, command, current)
            check("%s moves %s from %r to %r" % (command, setting, current, want), got == want,
                  "got %r" % (got,))
        odd = 333
        got = cache_step(setting, command, odd)
        check("%s from a value not in the presets sets the first preset" % command,
              got == presets[0], "got %r" % (got,))

    reset()
    helper = H()
    SETTINGS.update({MEM: 333, RF: 333, MODE: 333})
    helper.update_cache_command()
    STRINGS["cache_command"] = "reset"
    helper.update_cache_command()
    defaults = H.CACHE_DEFAULTS
    got = {k: SETTINGS[k] for k in (MEM, RF, MODE)}
    if isinstance(defaults, dict):
        want = {k: defaults[k] for k in (MEM, RF, MODE)}
    else:
        want = dict(zip((MEM, RF, MODE), defaults))
    check("reset puts all three settings back to CACHE_DEFAULTS", got == want,
          "got %r want %r" % (got, want))

    reset()
    helper = H()
    for _i in range(3):
        helper.update_cache_command()
    check("with no command nothing is written", not writes(), repr(writes()))

    reset()
    zero_at = H.CACHE_MEM_PRESETS.index(0)
    before = H.CACHE_MEM_PRESETS[zero_at - 1]
    play()
    helper = H()
    SETTINGS[MEM] = before
    helper.update_buffer_stats()
    helper.update_cache_command()
    check("linkage start: the preset before 0 publishes an empty flag", prop("buffer_fullfile") == "")
    STRINGS["cache_command"] = "mem"
    helper.update_cache_command()
    helper.update_cache_command()
    helper.update_buffer_stats()
    check("linkage: a mem command to 0 shows in the next stats call",
          SETTINGS[MEM] == 0 and prop("buffer_fullfile") == "1",
          "mem=%r flag=%r" % (SETTINGS[MEM], prop("buffer_fullfile")))
    STRINGS["cache_command"] = "mem"
    helper.update_cache_command()
    helper.update_cache_command()
    helper.update_buffer_stats()
    check("linkage: a mem command away from 0 clears the flag next call",
          SETTINGS[MEM] == H.CACHE_MEM_PRESETS[(zero_at + 1) % len(H.CACHE_MEM_PRESETS)]
          and prop("buffer_fullfile") == "",
          "mem=%r flag=%r" % (SETTINGS[MEM], prop("buffer_fullfile")))

    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    sys.exit(code)
