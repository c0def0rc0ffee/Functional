#!/usr/bin/env python3
"""
<summary>
Spec tests for sub item 5 of the Settings From a Browser plan: export of the
live value of every toggle, cycle and text row, and import that takes only
what the page itself can change, each entry checked as a change made by hand
on the page would be.
</summary>
<remarks>
Written from the decision of 7th December 2026 and the public interface alone. No
Kodi is needed: the box is an in memory fake store that answers the two
JSON-RPC info methods and runs the builtins the service would run. The server
is bound to 127.0.0.1 on a free port. Each check prints one PASS or FAIL line
and the script exits 1 when any check fails.

Usage:
    python3 tests/test_web_settings_transfer_spec.py
</remarks>
"""
import copy
import http.client
import json
import os
import re
import sys
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
sys.path.insert(0, SKIN)

import phone_keyboard  # noqa: E402
import web_settings  # noqa: E402

with open(os.path.join(SKIN, "settings_map.json"), encoding="utf-8") as _fh:
    MAP = json.load(_fh)

ROWS = [row for page in MAP["pages"] for row in page["rows"]]
EXPORTED = [r for r in ROWS if r["kind"] in ("toggle", "cycle", "text") and not r.get("off_only")]
TOGGLES = [r for r in EXPORTED if r["kind"] == "toggle"]
CYCLES = [r for r in EXPORTED if r["kind"] == "cycle"]
TEXTS = [r for r in EXPORTED if r["kind"] == "text"]
OFF_ONLY = [r for r in ROWS if r.get("off_only")][0]
NOT_ON_PAGE = "not on the page"
BAD_VALUE = "value"
FAILURES = []


class Box:
    """
    <summary>An in memory stand in for the Kodi skin store.</summary>
    <remarks>Holds the set of bool skin settings, the skin strings and every
    builtin run, so a test can read what was written and in what order.</remarks>
    """

    def __init__(self):
        """<summary>Start with an empty store, no profile lock and no builtins run.</summary>"""
        self.lock = threading.Lock()
        self.bools = set()
        self.strings = {}
        self.runs = []
        self.blocked = False

    def run(self, builtin):
        """
        <summary>Run one builtin against the store and record it.</summary>
        <param name="builtin">The builtin text, for example Skin.SetBool(key).</param>
        """
        with self.lock:
            self.runs.append(builtin)
            m = re.fullmatch(r"Skin\.(SetBool|Reset|SetString)\((.*)\)", builtin, re.S)
            if not m:
                return
            verb, args = m.groups()
            if verb == "SetBool":
                self.bools.add(args)
            elif verb == "Reset":
                self.bools.discard(args)
                self.strings.pop(args, None)
            else:
                key, _, val = args.partition(",")
                if val == "":
                    self.strings.pop(key, None)
                else:
                    self.strings[key] = val

    def rpc(self, method, params):
        """
        <summary>Answer XBMC.GetInfoBooleans and XBMC.GetInfoLabels from the store.</summary>
        <param name="method">The JSON-RPC method name.</param>
        <param name="params">The parameters, with booleans or labels.</param>
        <returns>A dict with a result member, as Kodi answers.</returns>
        <remarks>Conditions that are not plain reads of a skin value answer true,
        so no row is ever greyed by the fake.</remarks>
        """
        with self.lock:
            if method == "XBMC.GetInfoBooleans":
                out = {}
                for cond in params["booleans"]:
                    m = re.fullmatch(r"Skin\.HasSetting\(([^()]+)\)", cond)
                    n = re.fullmatch(r"!String\.IsEmpty\(Skin\.String\(([^()]+)\)\)", cond)
                    if m:
                        out[cond] = m.group(1) in self.bools
                    elif n:
                        out[cond] = bool(self.strings.get(n.group(1), ""))
                    else:
                        out[cond] = True
                return {"result": out}
            if method == "XBMC.GetInfoLabels":
                out = {}
                for label in params["labels"]:
                    m = re.fullmatch(r"Skin\.String\(([^()]+)\)", label)
                    out[label] = self.strings.get(m.group(1), "") if m else ""
                return {"result": out}
        return {"error": "unknown method"}

    def set_shown(self, row, on):
        """
        <summary>Put a toggle row into the state the TV shows as on or off.</summary>
        <param name="row">The toggle row from the map.</param>
        <param name="on">True for on as the TV shows it.</param>
        """
        raw = on if row.get("shown_on_when_set", True) else not on
        with self.lock:
            if row.get("store") == "string":
                if raw:
                    self.strings[row["key"]] = "on"
                else:
                    self.strings.pop(row["key"], None)
            elif raw:
                self.bools.add(row["key"])
            else:
                self.bools.discard(row["key"])

    def set_string(self, key, value):
        """
        <summary>Set a skin string directly, an empty value clearing it.</summary>
        <param name="key">The skin string name.</param>
        <param name="value">The text to hold.</param>
        """
        with self.lock:
            if value:
                self.strings[key] = value
            else:
                self.strings.pop(key, None)

    def snapshot(self):
        """
        <summary>Copy the store so two moments can be compared.</summary>
        <returns>A tuple of the bool set and the string dict.</returns>
        """
        with self.lock:
            return (frozenset(self.bools), dict(self.strings))


def cycle_values(row):
    """
    <summary>The plain listed values of a cycle, leaving out conditional ones.</summary>
    <param name="row">A cycle row from the map.</param>
    <returns>A list of value strings.</returns>
    """
    return [v["value"] for v in row["values"] if "when" not in v]


def seed(box, phase):
    """
    <summary>Put every exported row into one of two varied, reproducible states.</summary>
    <param name="box">The fake store.</param>
    <param name="phase">0 or 1; the two phases differ on every row.</param>
    """
    for i, row in enumerate(TOGGLES):
        box.set_shown(row, (i + phase) % 2 == 0)
    for i, row in enumerate(CYCLES):
        options = cycle_values(row)
        if "" not in options:
            options = options + [""]
        box.set_string(row["key"], options[(i + phase) % len(options)])
    for i, row in enumerate(TEXTS):
        box.set_string(row["key"], "Tile %d" % i if (i + phase) % 2 == 0 else "")


class Rig:
    """
    <summary>A settings site, a phone server on loopback and a pump thread.</summary>
    <remarks>Use as a context manager so the server and thread are always stopped.</remarks>
    """

    def __init__(self, data=None, with_site=True):
        """
        <summary>Build the box, site and server and start the pump.</summary>
        <param name="data">Map data to use; the shipped map when omitted.</param>
        <param name="with_site">False builds a server with no settings site.</param>
        """
        self.box = Box()
        self.site = web_settings.SettingsSite(
            copy.deepcopy(data if data is not None else MAP), self.box.rpc,
            hooks={"blocked": lambda: self.box.blocked})
        self.server = phone_keyboard.PhoneServer(
            "127.0.0.1", 0, "", lambda: False, lambda t, d: None,
            settings=self.site if with_site else None)
        self.port = self.server.port
        self.token = self.site.token
        self.alive = True
        self.thread = threading.Thread(target=self._pump, daemon=True)
        self.thread.start()

    def _pump(self):
        """<summary>Drain the pending writes every 50 ms, as the service loop does.</summary>"""
        while self.alive:
            try:
                self.site.run_pending(lambda *a, **k: True, self.box.run, blocked=False)
            except Exception:
                traceback.print_exc()
            time.sleep(0.05)

    def __enter__(self):
        """<summary>Enter the context.</summary>"""
        return self

    def __exit__(self, *exc):
        """<summary>Stop the pump and the server.</summary>"""
        self.alive = False
        self.thread.join(2)
        self.server.stop()

    def request(self, method, path, body=None, raw=None, headers=None):
        """
        <summary>Make one HTTP request to the server.</summary>
        <param name="method">GET, HEAD or POST.</param>
        <param name="path">The path and query.</param>
        <param name="body">A value to send as JSON.</param>
        <param name="raw">Bytes to send instead of JSON.</param>
        <param name="headers">Extra headers.</param>
        <returns>A tuple of status, headers dict (lower case) and body bytes.</returns>
        """
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            hdrs = dict(headers or {})
            data = raw
            if body is not None:
                data = json.dumps(body).encode("utf-8")
            if data is not None:
                hdrs.setdefault("Content-Type", "application/json")
            conn.request(method, path, body=data, headers=hdrs)
            resp = conn.getresponse()
            payload = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, payload
        finally:
            conn.close()

    def export(self):
        """
        <summary>Fetch the export with the right token.</summary>
        <returns>The parsed JSON document.</returns>
        """
        status, _, payload = self.request("GET", "/settings/export?t=" + self.token)
        assert status == 200, "export status %s" % status
        return json.loads(payload.decode("utf-8"))

    def do_import(self, doc, apply=False, token=None):
        """
        <summary>Post an import.</summary>
        <param name="doc">The file content.</param>
        <param name="apply">Whether to write the changes.</param>
        <param name="token">Override for the token.</param>
        <returns>A tuple of status and parsed answer, or None when not JSON.</returns>
        """
        status, _, payload = self.request(
            "POST", "/settings/import",
            {"t": self.token if token is None else token, "doc": doc, "apply": apply})
        try:
            return status, json.loads(payload.decode("utf-8"))
        except ValueError:
            return status, None


def make_doc(settings):
    """
    <summary>Wrap a settings object in the export envelope.</summary>
    <param name="settings">The key to value object.</param>
    <returns>A document dict.</returns>
    """
    return {"format": web_settings.TRANSFER_FORMAT, "version": web_settings.TRANSFER_VERSION,
            "settings": settings}


def shown_keys(answer):
    """
    <summary>Map the named skipped keys to their reasons.</summary>
    <param name="answer">A parsed import answer.</param>
    <returns>A dict of key to why.</returns>
    """
    return {s["key"]: s["why"] for s in answer.get("skipped_shown", [])}


def check(cond, message):
    """
    <summary>Fail the running test when a condition is false.</summary>
    <param name="cond">The condition.</param>
    <param name="message">What was expected.</param>
    """
    if not cond:
        raise AssertionError(message)


def expected_shown(box, row):
    """
    <summary>The value the TV shows for a row, read straight from the fake store.</summary>
    <param name="box">The fake store.</param>
    <param name="row">An exported row.</param>
    <returns>A bool for toggles, otherwise the string.</returns>
    """
    if row["kind"] == "toggle":
        raw = (row["key"] in box.bools) if row.get("store") != "string" else bool(box.strings.get(row["key"], ""))
        return raw if row.get("shown_on_when_set", True) else not raw
    return box.strings.get(row["key"], "")


# ---------------------------------------------------------------- export

def test_export_is_an_attachment_in_the_agreed_envelope():
    """<summary>Export answers 200 as functional-settings.json with the format and version.</summary>"""
    with Rig() as rig:
        status, hdrs, payload = rig.request("GET", "/settings/export?t=" + rig.token)
        check(status == 200, "status %s" % status)
        disp = hdrs.get("content-disposition", "")
        check("attachment" in disp and "functional-settings.json" in disp, "disposition %r" % disp)
        doc = json.loads(payload.decode("utf-8"))
        check(doc.get("format") == web_settings.TRANSFER_FORMAT, "format")
        check(doc.get("version") == web_settings.TRANSFER_VERSION, "version")
        check(isinstance(doc.get("settings"), dict), "settings is an object")


def test_export_holds_every_toggle_cycle_and_text_row_and_nothing_else():
    """<summary>The export keys are exactly the toggle, cycle and text keys, without the off_only row.</summary>"""
    with Rig() as rig:
        keys = set(rig.export()["settings"])
        check(keys == {r["key"] for r in EXPORTED}, "key set differs: extra %s missing %s" % (
            sorted(keys - {r["key"] for r in EXPORTED})[:5], sorted({r["key"] for r in EXPORTED} - keys)[:5]))
        check(OFF_ONLY["key"] not in keys, "the page's own switch must not be exported")


def test_export_never_carries_the_radarr_key():
    """<summary>The Radarr key and its secret never appear in an export, even when set in the store.</summary>"""
    secret = "Zq9RadarrSecretValue1234"
    with Rig() as rig:
        rig.box.set_string("radarr_key", secret)
        rig.box.set_string("radarr_api_key", secret)
        text = json.dumps(rig.export())
        check(secret not in text, "the secret value leaked")
        check("radarr_key" not in rig.export()["settings"], "radarr_key present")
        check("token" not in " ".join(rig.export()["settings"]).lower(), "a token key is present")


def test_export_values_are_the_live_values_as_the_tv_shows_them():
    """<summary>Toggles export as shown (inverted rows included), string toggles as set or empty, cycles and text raw.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        settings = rig.export()["settings"]
        for row in EXPORTED:
            want = expected_shown(rig.box, row)
            got = settings[row["key"]]
            check(got == want and type(got) is type(want), "%s: wanted %r got %r" % (row["key"], want, got))
        check(any(not r.get("shown_on_when_set", True) for r in TOGGLES), "map has an inverted toggle")
        check(any(r.get("store") == "string" for r in TOGGLES), "map has a string toggle")


def test_export_wrong_or_missing_token_is_403():
    """<summary>A wrong or absent token on export is refused with 403.</summary>"""
    with Rig() as rig:
        check(rig.request("GET", "/settings/export?t=wrong")[0] == 403, "wrong token")
        check(rig.request("GET", "/settings/export")[0] == 403, "missing token")


def test_export_head_is_405():
    """<summary>HEAD of the export is refused with 405.</summary>"""
    with Rig() as rig:
        check(rig.request("HEAD", "/settings/export?t=" + rig.token)[0] == 405, "HEAD status")


def test_export_with_no_site_is_404():
    """<summary>A server with no settings site answers 404 for the export.</summary>"""
    with Rig(with_site=False) as rig:
        check(rig.request("GET", "/settings/export?t=" + rig.token)[0] == 404, "status")


def test_export_is_locked_in_kids_or_adult_profile():
    """<summary>Export answers 409 while a Kids or Adult profile is active.</summary>"""
    with Rig() as rig:
        rig.box.blocked = True
        status, _, payload = rig.request("GET", "/settings/export?t=" + rig.token)
        check(status == 409, "status %s" % status)
        check(b'"settings"' not in payload, "settings leaked under the lock")


# ---------------------------------------------------------------- import: round trips

def test_export_then_import_on_unchanged_box_changes_nothing():
    """<summary>Dry run and apply of a fresh export report no changes and run no builtin.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        before = rig.box.snapshot()
        for apply in (False, True):
            status, ans = rig.do_import(doc, apply)
            check(status == 200, "status %s" % status)
            check(ans["changes"] == 0 and ans["skipped"] == 0, "answer %r" % ans)
            check(ans["unchanged"] == len(doc["settings"]), "unchanged %s" % ans["unchanged"])
        check(rig.box.runs == [], "builtins ran: %r" % rig.box.runs[:5])
        check(rig.box.snapshot() == before, "store changed")


def test_export_change_then_import_puts_every_value_back():
    """<summary>After many values are changed, importing the export restores them all exactly.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        seed(rig.box, 1)
        differing = [k for k, v in doc["settings"].items() if rig.export()["settings"][k] != v]
        check(len(differing) > 20, "setup changed only %d rows" % len(differing))
        status, ans = rig.do_import(doc, True)
        check(status == 200 and ans.get("applied") is True, "answer %r" % ans)
        check(ans["changes"] == len(differing), "changes %s want %s" % (ans["changes"], len(differing)))
        check(ans["confirmed"] == ans["changes"], "confirmed %s of %s" % (ans["confirmed"], ans["changes"]))
        check("state" in ans, "no state in answer")
        check(rig.export()["settings"] == doc["settings"], "values differ after import")


def test_round_trip_covers_empty_defaults_string_toggles_and_inverted_toggles():
    """<summary>Resets to empty, string toggles and shown_on_when_set false rows are each restored.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        empties = [r["key"] for r in CYCLES + TEXTS if doc["settings"][r["key"]] == ""]
        check(empties, "setup has no empty values")
        seed(rig.box, 1)
        rig.do_import(doc, True)
        for key in empties:
            check(rig.box.strings.get(key, "") == "", "%s not reset to empty" % key)
        for row in TOGGLES:
            if row.get("store") == "string" or not row.get("shown_on_when_set", True):
                check(expected_shown(rig.box, row) == doc["settings"][row["key"]], "%s not restored" % row["key"])
        check(any(r.get("store") == "string" for r in TOGGLES), "no string toggle in map")


def test_apply_twice_is_harmless():
    """<summary>A second apply of the same file changes and writes nothing more.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        seed(rig.box, 1)
        rig.do_import(doc, True)
        after_first = rig.box.snapshot()
        runs_first = len(rig.box.runs)
        status, ans = rig.do_import(doc, True)
        check(status == 200 and ans["changes"] == 0, "second answer %r" % ans)
        check(len(rig.box.runs) == runs_first, "second apply ran builtins")
        check(rig.box.snapshot() == after_first, "store changed again")


def test_dry_run_never_writes():
    """<summary>Without apply, or with apply false, changes are counted and nothing is written.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        seed(rig.box, 1)
        before = rig.box.snapshot()
        status, ans = rig.do_import(doc, False)
        check(status == 200 and ans["applied"] is False and ans["changes"] > 0, "answer %r" % ans)
        check(rig.box.runs == [] and rig.box.snapshot() == before, "dry run wrote")
        status, _, payload = rig.request("POST", "/settings/import", {"t": rig.token, "doc": doc})
        check(status == 200 and json.loads(payload)["applied"] is False, "omitted apply must be a dry run")
        check(rig.box.runs == [], "omitted apply wrote")


def test_reload_skin_is_at_most_once_and_last():
    """<summary>Many changes that each ask for ReloadSkin() run it once, as the last builtin.</summary>"""
    with Rig() as rig:
        seed(rig.box, 0)
        doc = rig.export()
        seed(rig.box, 1)
        doc2 = copy.deepcopy(doc)
        doc2["settings"]["osd_position"] = "top"
        rig.box.set_string("osd_position", "")
        rig.do_import(doc2, True)
        reloads = [i for i, b in enumerate(rig.box.runs) if b == "ReloadSkin()"]
        check(len(reloads) <= 1, "ReloadSkin ran %d times" % len(reloads))
        check(len(reloads) == 1, "the osd_position change should reload the skin")
        check(reloads[0] == len(rig.box.runs) - 1, "ReloadSkin was not last")


def test_a_rows_extra_builtins_run_with_the_change():
    """<summary>Changing a row that has extra builtins runs them, as a change by hand does.</summary>"""
    with Rig() as rig:
        studio = [r for r in TOGGLES if r["key"] == "show_studio_logo"][0]
        genre = [r for r in CYCLES if r["key"] == "bg_genre_type"][0]
        rig.box.set_shown(studio, False)
        rig.box.set_string(genre["key"], "tvshows")
        doc = make_doc({"show_studio_logo": True, "bg_genre_type": ""})
        status, ans = rig.do_import(doc, True)
        check(status == 200 and ans["changes"] == 2, "answer %r" % ans)
        check("Skin.SetString(studio_command,on)" in rig.box.runs, "studio extra missing: %r" % rig.box.runs)
        check("Skin.Reset(bg_genre)" in rig.box.runs, "genre extra missing: %r" % rig.box.runs)
        check("Skin.Reset(bg_genre_type)" in rig.box.runs, "empty cycle not written as Skin.Reset")


def test_good_text_is_written_exactly():
    """<summary>Text within the rule, in any script, with the allowed marks, is written as given.</summary>"""
    cases = ["Films & TV's", "Café-é", "日本語", "a.b:c/d_e@f?g=h&i%j+k'l-m", "x" * 200]
    with Rig() as rig:
        key = TEXTS[0]["key"]
        for value in cases:
            status, ans = rig.do_import(make_doc({key: value}), True)
            check(status == 200 and ans["skipped"] == 0, "%r answer %r" % (value[:20], ans))
            check(rig.box.strings.get(key) == value, "%r not stored" % value[:20])


# ---------------------------------------------------------------- import: skipping

def test_unknown_keys_are_skipped_as_not_on_the_page():
    """<summary>Keys that are not on the map are skipped with the reason not on the page and never written.</summary>"""
    names = ["no_such_key", "phone_token", "web_token", "x),Quit(", "$INFO[Skin.String(a)]", "7101"]
    with Rig() as rig:
        status, ans = rig.do_import(make_doc({n: True for n in names}), True)
        check(status == 200 and ans["skipped"] == len(names) and ans["changes"] == 0, "answer %r" % ans)
        why = shown_keys(ans)
        for n in names:
            check(why.get(n) == NOT_ON_PAGE, "%r reason %r" % (n, why.get(n)))
        check(rig.box.runs == [], "something was written: %r" % rig.box.runs)


def test_forbidden_kinds_of_key_are_skipped_and_never_written():
    """<summary>Kids and Adult, the Radarr key, tv rows, actions and the page's own switch are all skipped, never written.</summary>"""
    forbidden = {"kids_mode_active": True, "adult_mode_active": True, "radarr_key": "Zq9RadarrSecretValue1234",
                 "radarr_url": "http://127.0.0.1:7878", "backup": True, "export_lists": True,
                 "radarr_test": True, "accent_custom": "FF00FF00"}
    for row in ROWS:
        if row["kind"] in ("tv", "hidden", "action", "secret") and row.get("name"):
            forbidden[row["name"]] = True
    forbidden[OFF_ONLY["key"]] = False
    row_ids = {row["id"]: True for row in ROWS if row["kind"] in ("tv", "hidden", "action", "secret")}
    with Rig() as rig:
        status, ans = rig.do_import(make_doc(forbidden), True)
        check(status == 200, "status %s" % status)
        check(ans["changes"] == 0, "changes %s" % ans["changes"])
        check(ans["skipped"] == len(forbidden), "skipped %s of %s" % (ans["skipped"], len(forbidden)))
        check(rig.box.runs == [], "something was written: %r" % rig.box.runs)
        check(rig.box.snapshot() == (frozenset(), {}), "store changed")
        why = shown_keys(ans)
        for key in ("kids_mode_active", "adult_mode_active", "radarr_key"):
            check(why.get(key) == NOT_ON_PAGE, "%s reason %r" % (key, why.get(key)))
        check(OFF_ONLY["key"] in why and why[OFF_ONLY["key"]] in (NOT_ON_PAGE, BAD_VALUE),
              "the page's own switch is not listed as skipped")
        status, ans = rig.do_import(make_doc(row_ids), True)
        check(status == 200 and ans["changes"] == 0 and ans["skipped"] == len(row_ids), "ids answer %r" % ans)
        check(rig.box.runs == [], "a row id was written: %r" % rig.box.runs)


def test_page_switch_cannot_be_turned_on_or_off_by_import():
    """<summary>The off_only row is skipped for true and for false and no builtin names it.</summary>"""
    with Rig() as rig:
        for value in (True, False):
            status, ans = rig.do_import(make_doc({OFF_ONLY["key"]: value}), True)
            check(status == 200 and ans["skipped"] == 1 and ans["changes"] == 0, "answer %r" % ans)
        check(not any(OFF_ONLY["key"] in b for b in rig.box.runs), "switch written")


def test_bad_toggle_values_are_skipped_with_reason_value():
    """<summary>Only true and false are taken for a toggle; anything else is skipped as value.</summary>"""
    key = [r for r in TOGGLES if r.get("store") == "bool"][0]["key"]
    bad = ["true", "false", "on", 1, 0, None, [], {}, 1.5, ""]
    with Rig() as rig:
        for value in bad:
            status, ans = rig.do_import(make_doc({key: value}), True)
            check(status == 200 and ans["skipped"] == 1 and ans["changes"] == 0, "%r answer %r" % (value, ans))
            check(shown_keys(ans).get(key) == BAD_VALUE, "%r reason %r" % (value, shown_keys(ans)))
        check(rig.box.runs == [], "bad toggle written")


def test_bad_cycle_values_are_skipped_with_reason_value():
    """<summary>A cycle takes only a listed value or the empty reset; anything else is skipped as value.</summary>"""
    row = [r for r in CYCLES if r["key"] == "accent_color"][0]
    bad = ["not_a_value", "RED", " red", "red ", "red,blue", True, 3, None, ["red"], "custom"]
    with Rig() as rig:
        for value in bad:
            status, ans = rig.do_import(make_doc({row["key"]: value}), True)
            check(status == 200 and ans["skipped"] == 1 and ans["changes"] == 0, "%r answer %r" % (value, ans))
            check(shown_keys(ans).get(row["key"]) == BAD_VALUE, "%r reason %r" % (value, shown_keys(ans)))
        check(rig.box.runs == [], "bad cycle written")


def test_empty_string_resets_a_cycle_with_an_empty_label():
    """<summary>An empty string for a cycle with an empty_label is a reset to default.</summary>"""
    with Rig() as rig:
        rig.box.set_string("accent_color", "red")
        status, ans = rig.do_import(make_doc({"accent_color": ""}), True)
        check(status == 200 and ans["changes"] == 1 and ans["skipped"] == 0, "answer %r" % ans)
        check("accent_color" not in rig.box.strings, "not reset")
        check(rig.export()["settings"]["accent_color"] == "", "export after reset")


def test_empty_string_is_refused_for_a_cycle_without_an_empty_label():
    """<summary>When a cycle has no empty_label, an empty string is a bad value.</summary>"""
    data = copy.deepcopy(MAP)
    for page in data["pages"]:
        for row in page["rows"]:
            if row.get("key") == "accent_color":
                row.pop("empty_label", None)
    with Rig(data) as rig:
        rig.box.set_string("accent_color", "red")
        status, ans = rig.do_import(make_doc({"accent_color": ""}), True)
        check(status == 200 and ans["skipped"] == 1 and ans["changes"] == 0, "answer %r" % ans)
        check(shown_keys(ans).get("accent_color") == BAD_VALUE, "reason %r" % shown_keys(ans))
        check(rig.box.strings.get("accent_color") == "red", "value was reset")


def test_bad_text_values_are_skipped_with_reason_value():
    """<summary>Text breaking the rule is skipped whole and never written, trimmed or otherwise.</summary>"""
    key = TEXTS[0]["key"]
    bad = [" lead", "trail ", "a,b", "a(b)", 'a"b', "a$b", "a[b]", "a;b", "a\nb", "a\\b", "a<b>",
           "x" * 201, 5, True, None, ["a"], {"a": 1}]
    with Rig() as rig:
        for value in bad:
            status, ans = rig.do_import(make_doc({key: value}), True)
            check(status == 200 and ans["skipped"] == 1 and ans["changes"] == 0, "%r answer %r" % (value, ans))
            check(shown_keys(ans).get(key) == BAD_VALUE, "%r reason %r" % (value, shown_keys(ans)))
        check(rig.box.runs == [] and key not in rig.box.strings, "bad text written")


def test_good_entries_apply_while_bad_ones_beside_them_are_skipped():
    """<summary>A mixed file writes only the valid entries and lists the rest.</summary>"""
    with Rig() as rig:
        tog = [r for r in TOGGLES if r.get("store") == "bool" and r.get("shown_on_when_set", True)
               and not r.get("also_on")][0]["key"]
        doc = make_doc({tog: True, "accent_color": "bogus", "tile1_label": "Kids", "kids_mode_active": True})
        status, ans = rig.do_import(doc, True)
        check(status == 200 and ans["changes"] == 2 and ans["skipped"] == 2, "answer %r" % ans)
        check(tog in rig.box.bools and rig.box.strings.get("tile1_label") == "Kids", "valid entries missing")
        check("accent_color" not in rig.box.strings and "kids_mode_active" not in rig.box.bools, "bad entry written")
        check(ans["confirmed"] == 2, "confirmed %s" % ans["confirmed"])


def test_skipped_keys_are_cut_to_60_and_named_at_most_50():
    """<summary>Reflected skipped keys are cut to 60 characters and no more than 50 are named, with the true count kept.</summary>"""
    with Rig() as rig:
        long_key = "k" * 300
        settings = {long_key: True}
        for i in range(79):
            settings["unknown_%03d" % i] = True
        status, ans = rig.do_import(make_doc(settings), False)
        check(status == 200 and ans["skipped"] == 80, "answer skipped %s" % ans.get("skipped"))
        shown = ans["skipped_shown"]
        check(len(shown) <= 50, "named %d" % len(shown))
        check(all(len(s["key"]) <= 60 for s in shown), "a key was not cut")
        settings2 = {long_key: True}
        _, ans2 = rig.do_import(make_doc(settings2), False)
        check([s["key"] for s in ans2["skipped_shown"]] == ["k" * 60], "cut form %r" % ans2["skipped_shown"])


# ---------------------------------------------------------------- import: refusals

def test_a_file_that_is_not_an_export_is_422():
    """<summary>Wrong format, wrong version, settings not an object, or a non object file is 422.</summary>"""
    good = {"format": web_settings.TRANSFER_FORMAT, "version": web_settings.TRANSFER_VERSION, "settings": {}}
    docs = [
        dict(good, format="something-else"),
        dict(good, version=web_settings.TRANSFER_VERSION + 1),
        dict(good, version=str(web_settings.TRANSFER_VERSION)),
        dict(good, settings=[]),
        dict(good, settings="text"),
        dict(good, settings=None),
        {k: v for k, v in good.items() if k != "settings"},
        {k: v for k, v in good.items() if k != "format"},
        {k: v for k, v in good.items() if k != "version"},
        [], "text", 5, None,
    ]
    with Rig() as rig:
        for doc in docs:
            status, _ = rig.do_import(doc, True)
            check(status == 422, "%r gave %s" % (str(doc)[:60], status))
        check(rig.box.runs == [], "a refused file wrote")


def test_more_than_the_entry_limit_is_422():
    """<summary>A settings object over IMPORT_ENTRIES_MAX entries is refused with 422, one at the limit is not.</summary>"""
    limit = web_settings.IMPORT_ENTRIES_MAX
    with Rig() as rig:
        over = {"k%d" % i: True for i in range(limit + 1)}
        body = len(json.dumps({"t": rig.token, "doc": make_doc(over), "apply": False}))
        check(body < phone_keyboard.IMPORT_BODY_MAX, "test file would also exceed the body limit")
        status, _ = rig.do_import(make_doc(over), True)
        check(status == 422, "over limit gave %s" % status)
        at = {"k%d" % i: True for i in range(limit)}
        status, ans = rig.do_import(make_doc(at), False)
        check(status == 200 and ans["skipped"] == limit, "at limit gave %s" % status)


def test_import_wrong_or_missing_token_is_403():
    """<summary>A wrong or missing token on import is 403 and nothing is written.</summary>"""
    with Rig() as rig:
        doc = make_doc({"tile1_label": "Nope"})
        check(rig.do_import(doc, True, token="wrong")[0] == 403, "wrong token")
        status, _, _ = rig.request("POST", "/settings/import", {"doc": doc, "apply": True})
        check(status == 403, "missing token gave %s" % status)
        check(rig.box.runs == [], "refused import wrote")


def test_import_is_locked_in_kids_or_adult_profile():
    """<summary>Import answers 409 under a Kids or Adult profile, for dry run and apply, and writes nothing.</summary>"""
    with Rig() as rig:
        rig.box.blocked = True
        doc = make_doc({"tile1_label": "Nope"})
        for apply in (False, True):
            check(rig.do_import(doc, apply)[0] == 409, "apply=%s not 409" % apply)
        time.sleep(0.2)
        check(rig.box.runs == [], "locked import wrote")


def test_body_over_the_import_limit_is_413():
    """<summary>A body larger than IMPORT_BODY_MAX is refused with 413.</summary>"""
    with Rig() as rig:
        pad = "x" * (phone_keyboard.IMPORT_BODY_MAX + 10)
        raw = json.dumps({"t": rig.token, "doc": make_doc({"a": pad}), "apply": True}).encode("utf-8")
        conn = http.client.HTTPConnection("127.0.0.1", rig.port, timeout=15)
        try:
            conn.putrequest("POST", "/settings/import")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(len(raw)))
            conn.endheaders()
            try:
                conn.send(raw)
            except OSError:
                pass
            status = conn.getresponse().status
        finally:
            conn.close()
        check(status == 413, "status %s" % status)
        check(rig.box.runs == [], "oversize body wrote")


def run_all():
    """
    <summary>Run every test function in this file and report.</summary>
    <returns>The number of failures.</returns>
    """
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print("PASS %s" % name)
        except Exception as exc:
            FAILURES.append(name)
            print("FAIL %s: %s: %s" % (name, type(exc).__name__, str(exc)[:300]))
    print("%d checks, %d failed" % (len(tests), len(FAILURES)))
    return len(FAILURES)


if __name__ == "__main__":
    sys.exit(1 if run_all() else 0)
