#!/usr/bin/env python3
"""
<summary>
Spec tests for the settings page's write route, POST /settings/set, as set out
in PLAN-web-settings.md section 3 (Applying a change), section 4 (Left out on
purpose) and sub item 3 (Writing toggles and cycles).
</summary>
<remarks>
Written from the plan, the shipped settings map and the TV's own rows in
SkinSettings.xml alone. No Kodi is needed: the box is a small in memory store
that answers the two info calls the site makes and runs the builtins it is
handed. A background thread stands in for the service's main loop and calls
run_pending every 50 ms. Only 127.0.0.1 is bound. Each check prints one PASS or
FAIL line and the script exits 1 when any check fails.

Usage:
    python3 tests/test_web_settings_spec.py
</remarks>
"""
import http.client
import io
import json
import logging
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
sys.path.insert(0, SKIN)

import phone_keyboard  # noqa: E402
import web_settings  # noqa: E402

MAP_PATH = os.path.join(SKIN, "settings_map.json")
XML_PATH = os.path.join(SKIN, "xml", "SkinSettings.xml")
FAILURES = []

HAS = re.compile(r"^Skin\.HasSetting\((\w+)\)$")
NOT_EMPTY = re.compile(r"^!String\.IsEmpty\(Skin\.String\((\w+)\)\)$")
STR_LABEL = re.compile(r"^Skin\.String\((\w+)\)$")
SET_STRING = re.compile(r"^Skin\.SetString\((\w+),(.*)\)$")
SET_BOOL = re.compile(r"^Skin\.SetBool\((\w+)\)$")
RESET = re.compile(r"^Skin\.Reset\((\w+)\)$")

EVIL = [",", ")", "(", '"', "$", "[", "]", "red,x", "red)", 'red"', "red$", "red[",
        "Skin.SetString(a,b)", "Skin.Reset(accent_color)", "ReloadSkin()",
        "RunScript(x)", "Quit", "red) Quit(", "", " ", "red ", " red", "RED", "Red"]


def check(name, ok, detail=""):
    """
    <summary>Records and prints the result of one check.</summary>
    <param name="name">The requirement being checked.</param>
    <param name="ok">True when it holds.</param>
    <param name="detail">What was observed, shown only on failure.</param>
    <returns>The truth of ok.</returns>
    """
    if ok:
        print("PASS: " + name)
    else:
        FAILURES.append(name)
        print("FAIL: %s%s" % (name, (" (" + detail + ")") if detail else ""))
    return bool(ok)


def load_rows():
    """
    <summary>Reads the shipped settings map.</summary>
    <returns>A tuple of the parsed map and a dict of row id string to row.</returns>
    """
    with open(MAP_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    rows = {r["id"]: r for p in data["pages"] for r in p["rows"]}
    return data, rows


def tv_builtins(row_id):
    """
    <summary>Lists the onclick builtins the TV's row runs, from SkinSettings.xml.</summary>
    <param name="row_id">The control id as a string.</param>
    <returns>The text of every onclick of that control.</returns>
    </summary>
    """
    root = ET.parse(XML_PATH).getroot()
    for el in root.iter("control"):
        if el.get("id") == row_id:
            return [(o.text or "").strip() for o in el.findall("onclick")]
    return []


class Box:
    """
    <summary>A fake Kodi: skin settings in memory, plus the two ways the site reads them.</summary>
    <remarks>
    Conditions that name a plain toggle read the store. Any other condition is
    true unless it is in grey, which is how a test greys a row. Every builtin
    handed to run is recorded in order, then applied if it is a skin setting
    write and the box is not set to ignore writes.
    </remarks>
    """

    def __init__(self):
        """
        <summary>Starts an empty box.</summary>
        """
        self.strings = {}
        self.bools = set()
        self.ran = []
        self.grey = set()
        self.ignore_writes = False
        self.lock = threading.Lock()

    def cond(self, text):
        """
        <summary>Evaluates one condition string as Kodi would on this box.</summary>
        <param name="text">The condition.</param>
        <returns>True or False.</returns>
        """
        if text in self.grey:
            return False
        m = HAS.match(text)
        if m:
            return m.group(1) in self.bools or bool(self.strings.get(m.group(1)))
        m = NOT_EMPTY.match(text)
        if m:
            return bool(self.strings.get(m.group(1)))
        return True

    def rpc(self, method, params):
        """
        <summary>Answers XBMC.GetInfoBooleans and XBMC.GetInfoLabels.</summary>
        <param name="method">The JSON-RPC method.</param>
        <param name="params">Its parameters.</param>
        <returns>A dict with a result member.</returns>
        """
        with self.lock:
            if method == "XBMC.GetInfoBooleans":
                return {"result": {c: self.cond(c) for c in params["booleans"]}}
            if method == "XBMC.GetInfoLabels":
                out = {}
                for lab in params["labels"]:
                    m = STR_LABEL.match(lab)
                    out[lab] = self.strings.get(m.group(1), "") if m else ""
                return {"result": out}
        return {"result": {}}

    def check(self, text):
        """
        <summary>The check callable the main loop passes to run_pending.</summary>
        <param name="text">The condition.</param>
        <returns>True or False.</returns>
        """
        with self.lock:
            return self.cond(text)

    def run(self, builtin):
        """
        <summary>The run callable: records a builtin and applies skin setting writes.</summary>
        <param name="builtin">One Kodi builtin string.</param>
        """
        with self.lock:
            self.ran.append(builtin)
            if self.ignore_writes:
                return
            m = SET_STRING.match(builtin)
            if m:
                self.strings[m.group(1)] = m.group(2)
                return
            m = SET_BOOL.match(builtin)
            if m:
                self.bools.add(m.group(1))
                return
            m = RESET.match(builtin)
            if m:
                self.bools.discard(m.group(1))
                self.strings.pop(m.group(1), None)

    def count(self):
        """
        <summary>How many builtins have run.</summary>
        <returns>The number.</returns>
        """
        with self.lock:
            return len(self.ran)


class Rig:
    """
    <summary>A site, a server on loopback and a stand in main loop over one Box.</summary>
    """

    def __init__(self, pump=True, with_site=True):
        """
        <summary>Builds and starts everything.</summary>
        <param name="pump">False leaves the main loop stopped, so nothing is applied.</param>
        <param name="with_site">False starts the server with no settings site.</param>
        """
        self.data, self.rows = load_rows()
        self.box = Box()
        self.site = web_settings.SettingsSite(self.data, self.box.rpc) if with_site else None
        self.server = phone_keyboard.PhoneServer(
            "127.0.0.1", 0, "", lambda: False, lambda t, d: None, settings=self.site)
        self.blocked = False
        self.stop_flag = threading.Event()
        self.errors = []
        self.thread = None
        if pump:
            self.start_pump()

    def start_pump(self):
        """
        <summary>Starts the stand in main loop, calling run_pending every 50 ms.</summary>
        """
        self.stop_flag.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        """
        <summary>The body of the stand in main loop.</summary>
        """
        while not self.stop_flag.is_set():
            try:
                self.site.run_pending(self.box.check, self.box.run, blocked=self.blocked)
            except Exception as exc:  # recorded, never printed
                self.errors.append(repr(exc))
            time.sleep(0.05)

    def post(self, body, token="default", content_type="application/json", raw=None):
        """
        <summary>Posts to /settings/set.</summary>
        <param name="body">The JSON body as a dict, or None when raw is used.</param>
        <param name="token">The token to send, or "default" for the site's own, or None to omit.</param>
        <param name="content_type">The Content-Type header.</param>
        <param name="raw">Bytes to send instead of the JSON body.</param>
        <returns>A tuple of status and parsed JSON, or None when the body is not JSON.</returns>
        """
        if isinstance(body, dict):
            body = dict(body)
            if token == "default":
                body["t"] = self.site.token
            elif token is not None:
                body["t"] = token
        payload = raw if raw is not None else json.dumps(body).encode()
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        try:
            conn.request("POST", "/settings/set", payload, {"Content-Type": content_type})
            resp = conn.getresponse()
            text = resp.read()
            try:
                return resp.status, json.loads(text)
            except ValueError:
                return resp.status, None
        finally:
            conn.close()

    def set(self, row_id, value, **kw):
        """
        <summary>Posts one change with the right token.</summary>
        <param name="row_id">The row id as a string.</param>
        <param name="value">The value.</param>
        <returns>The status and parsed JSON.</returns>
        """
        time.sleep(0.25)
        return self.post({"id": row_id, "value": value}, **kw)

    def close(self):
        """
        <summary>Stops the loop and the server.</summary>
        """
        self.stop_flag.set()
        if self.thread:
            self.thread.join(2)
        self.server.stop()


def first(rows, kind, pred=lambda r: True):
    """
    <summary>Finds a row of one kind.</summary>
    <param name="rows">The id to row dict.</param>
    <param name="kind">The kind.</param>
    <param name="pred">An extra filter.</param>
    <returns>The first matching row.</returns>
    """
    return next(r for r in rows.values() if r["kind"] == kind and pred(r))


def test_refuses_unwritable_rows():
    """
    <summary>Unknown ids and every row the page may not change answer 404, and run nothing.</summary>
    <remarks>Text rows left this list in sub item 4, which lets the page
    write them; the secret row stays refused here because this rig gives
    the site no hook to store it.</remarks>
    """
    rig = Rig()
    try:
        ids = ["99999", "0", "-1", "abc", "", "7300 ", "7300; Quit"]
        for kind in ("hidden", "secret", "tv", "action"):
            ids.append(next(r["id"] for r in rig.rows.values() if r["kind"] == kind))
        for i in ids:
            status, _ = rig.set(i, "red")
            check("refuses id %r with 404" % i, status == 404, "status %s" % status)
        check("refused ids ran no builtin", rig.box.count() == 0, str(rig.box.ran))
        secret = first(rig.rows, "secret")
        status, _ = rig.set(secret["id"], "abcdef")
        check("the secret row cannot be written from the page", status == 404, str(status))
        status, _ = rig.set(7300, "red")
        check("a numeric id that is not a string is not an unchecked way in",
              status in (404, 422), "status %s" % status)
        check("still nothing ran after a numeric id", rig.box.count() == 0, str(rig.box.ran))
    finally:
        rig.close()


def test_no_site_is_404():
    """
    <summary>While there is no site the route answers 404.</summary>
    """
    rig = Rig(pump=False, with_site=False)
    try:
        status, _ = rig.post({"id": "7300", "value": "red", "t": "x"}, token=None)
        check("no settings site answers 404", status == 404, "status %s" % status)
    finally:
        rig.close()


def test_token_and_content_type():
    """
    <summary>A wrong or missing token is 403, a body that is not JSON is 415.</summary>
    """
    rig = Rig()
    try:
        status, _ = rig.post({"id": "7300", "value": "red"}, token="wrong")
        check("wrong token answers 403", status == 403, "status %s" % status)
        status, _ = rig.post({"id": "7300", "value": "red"}, token=None)
        check("missing token answers 403", status == 403, "status %s" % status)
        status, _ = rig.post({"id": "7300", "value": "red"}, token="")
        check("empty token answers 403", status == 403, "status %s" % status)
        time.sleep(0.25)
        status, _ = rig.post(None, raw=b"t=x&id=7300&value=red",
                             content_type="application/x-www-form-urlencoded")
        check("form encoded body answers 415", status == 415, "status %s" % status)
        time.sleep(0.25)
        status, _ = rig.post(None, raw=b"{}", content_type="text/plain")
        check("text/plain body answers 415", status == 415, "status %s" % status)
        check("refused requests ran no builtin", rig.box.count() == 0, str(rig.box.ran))
    finally:
        rig.close()


def test_cycle_values_refused():
    """
    <summary>A cycle value outside the map's list, or of the wrong type, answers 422 and runs nothing.</summary>
    """
    rig = Rig()
    try:
        row = rig.rows["7300"]
        listed = {v["value"] for v in row["values"]}
        for bad in EVIL:
            if bad in listed:
                continue
            status, _ = rig.set("7300", bad)
            check("cycle refuses %r with 422" % bad, status == 422, "status %s" % status)
        for bad in (1, 0, 1.5, None, True, False, ["red"], {"v": "red"}):
            status, _ = rig.set("7300", bad)
            check("cycle refuses type %s with 422" % type(bad).__name__, status == 422,
                  "status %s" % status)
        check("refused cycle values ran no builtin", rig.box.count() == 0, str(rig.box.ran))
        check("refused cycle values changed nothing", rig.box.strings == {}, str(rig.box.strings))
    finally:
        rig.close()


def test_toggle_values_refused():
    """
    <summary>A toggle takes only true or false.</summary>
    """
    rig = Rig()
    try:
        for bad in ("true", "false", "on", "1", 1, 0, None, [], {}, "", "Skin.SetBool(x)"):
            status, _ = rig.set("7104", bad)
            check("toggle refuses %r with 422" % (bad,), status == 422, "status %s" % status)
        status, _ = rig.set("7300", True)
        check("cycle refuses a boolean", status == 422, "status %s" % status)
        check("refused toggle values ran no builtin", rig.box.count() == 0, str(rig.box.ran))
    finally:
        rig.close()


def test_bad_bodies():
    """
    <summary>A body missing its id or value, or not an object, is refused and runs nothing.</summary>
    """
    rig = Rig()
    try:
        for body in ({"value": "red"}, {"id": "7300"}, {}):
            time.sleep(0.25)
            status, _ = rig.post(body)
            check("incomplete body %s is refused" % sorted(body), status in (404, 422),
                  "status %s" % status)
        time.sleep(0.25)
        status, _ = rig.post(None, raw=b"[1,2]")
        check("a JSON array body is refused", 400 <= status < 500, "status %s" % status)
        time.sleep(0.25)
        status, _ = rig.post(None, raw=b"{not json")
        check("broken JSON is refused", 400 <= status < 500, "status %s" % status)
        check("bad bodies ran no builtin", rig.box.count() == 0, str(rig.box.ran))
    finally:
        rig.close()


def test_greyed_rows():
    """
    <summary>A row whose enable condition is false on the box cannot be set, and runs nothing.</summary>
    """
    rig = Rig()
    try:
        done = 0
        for rid, row in rig.rows.items():
            if row["kind"] not in ("toggle", "cycle") or row.get("off_only"):
                continue
            cond = row.get("enable_check") or row.get("enable")
            if not cond or done >= 4:
                continue
            rig.box.grey = {cond}
            value = True if row["kind"] == "toggle" else row["values"][0]["value"]
            status, _ = rig.set(rid, value)
            check("greyed %s row %s answers 409" % (row["kind"], rid), status == 409,
                  "status %s" % status)
            done += 1
        check("some greyed rows were tried", done >= 2, str(done))
        time.sleep(0.4)
        check("greyed rows ran nothing", rig.box.count() == 0, str(rig.box.ran))
        rig.box.grey = set()
        check("rows are settable again once enabled", rig.set("7300", "red")[0] == 200)
    finally:
        rig.close()


def test_kids_and_adult_block():
    """
    <summary>While a Kids or Adult profile is active every change answers 409 and nothing runs.</summary>
    """
    rig = Rig()
    try:
        rig.blocked = True
        time.sleep(0.2)
        for rid, value in (("7300", "red"), ("7104", True), ("7125", "both")):
            status, _ = rig.set(rid, value)
            check("blocked profile refuses row %s with 409" % rid, status == 409,
                  "status %s" % status)
        time.sleep(0.4)
        check("blocked profile ran nothing", rig.box.count() == 0, str(rig.box.ran))
        rig.blocked = False
        time.sleep(0.2)
        check("changes work again once the profile is lifted", rig.set("7300", "red")[0] == 200)
    finally:
        rig.close()


def test_unapplied_is_503_and_never_late():
    """
    <summary>When the main loop does not apply a change in time it answers 503 and never applies it later.</summary>
    """
    rig = Rig(pump=False)
    try:
        start = time.time()
        status, _ = rig.set("7300", "red")
        check("unapplied change answers 503", status == 503, "status %s" % status)
        check("the 503 comes within a few seconds", time.time() - start < 6,
              "%.1fs" % (time.time() - start))
        rig.start_pump()
        time.sleep(1.0)
        check("a change that timed out is never applied later", rig.box.count() == 0,
              str(rig.box.ran))
        check("the stored value is unchanged", rig.box.strings == {}, str(rig.box.strings))
    finally:
        rig.close()


def test_builtins_match_the_tv():
    """
    <summary>The builtins run for a cycle or toggle are the ones the TV row runs.</summary>
    """
    rig = Rig()
    try:
        for rid in ("7300", "7125", "7302", "7336"):
            row = rig.rows[rid]
            tv = tv_builtins(rid)
            for v in row["values"]:
                rig.box.ran.clear()
                rig.box.strings.clear()
                status, _ = rig.set(rid, v["value"])
                if v.get("when"):
                    continue
                key = row["key"]
                main = ("Skin.Reset(%s)" % key) if v["value"] == "" else \
                    "Skin.SetString(%s,%s)" % (key, v["value"])
                expect = [main] + list(row.get("also", []))
                check("cycle %s value %r answers 200" % (rid, v["value"]), status == 200,
                      "status %s" % status)
                check("cycle %s value %r runs %s" % (rid, v["value"], expect),
                      rig.box.ran == expect, str(rig.box.ran))
                if v["value"] != "" and v["value"] in [t for t in re.findall(r",([^)]*)\)", " ".join(tv))]:
                    check("cycle %s %r is a builtin the TV row also runs" % (rid, v["value"]),
                          main in tv, str(tv))
                if v["value"] == "":
                    check("cycle %s empty value is a Skin.Reset the TV row also runs" % rid,
                          main in tv, str(tv))
    finally:
        rig.close()


def test_toggle_builtins():
    """
    <summary>Toggles write the value shown, not a flip, with the TV's extra builtins after.</summary>
    """
    rig = Rig()
    try:
        cases = {
            # row, value, expected builtins
            "7104": [(True, ["Skin.Reset(hide_logo)"]), (False, ["Skin.SetBool(hide_logo)"])],
            # the TV sets the command channel before it toggles (SkinSettings.xml, studio logo row)
            "7213": [(True, ["Skin.SetString(studio_command,on)", "Skin.SetBool(show_studio_logo)"]),
                     (False, ["Skin.SetString(studio_command,off)", "Skin.Reset(show_studio_logo)"])],
            # shown on while the string is set: <selected> is !String.IsEmpty(Skin.String(bg_unwatched))
            "7145": [(True, ["Skin.SetString(bg_unwatched,1)"]), (False, ["Skin.Reset(bg_unwatched)"])],
        }
        for rid, items in cases.items():
            tv = tv_builtins(rid)
            for value, expect in items:
                rig.box.ran.clear()
                status, body = rig.set(rid, value)
                check("toggle %s set %s answers 200" % (rid, value), status == 200, "status %s" % status)
                check("toggle %s set %s runs %s" % (rid, value, expect), rig.box.ran == expect,
                      str(rig.box.ran))
            key = rig.rows[rid]["key"]
            check("TV row %s also toggles %s" % (rid, key),
                  any(key in t for t in tv), str(tv))
        for t in tv_builtins("7213"):
            if "studio_command" in t:
                check("TV row 7213 extra builtin %s is in the map" % t,
                      t in rig.rows["7213"]["also_on"] + rig.rows["7213"]["also_off"], t)
    finally:
        rig.close()


def test_state_reflects_change():
    """
    <summary>After a change, saved is true once the box shows it, and the box state follows.</summary>
    """
    rig = Rig()
    try:
        status, body = rig.set("7300", "teal")
        check("cycle change answers 200", status == 200, "status %s" % status)
        check("cycle change says saved true", bool(body) and body.get("saved") is True, str(body))
        check("cycle change carries a state object", bool(body) and isinstance(body.get("state"), dict),
              str(body))
        check("the box holds the new cycle value", rig.box.strings.get("accent_color") == "teal",
              str(rig.box.strings))
        status, body = rig.set("7300", "pink")
        check("second cycle change saved", status == 200 and body.get("saved") is True, str(body))
        check("the box holds the second value", rig.box.strings.get("accent_color") == "pink")
        status, body = rig.set("7104", False)
        check("toggle off answers saved true", status == 200 and body.get("saved") is True, str(body))
        check("hide_logo is set when Show Logo is shown off", "hide_logo" in rig.box.bools)
        status, body = rig.set("7104", True)
        check("toggle on answers saved true", status == 200 and body.get("saved") is True, str(body))
        check("hide_logo is cleared when Show Logo is shown on", "hide_logo" not in rig.box.bools)
        status, body = rig.set("7145", True)
        check("string toggle on saved", status == 200 and body.get("saved") is True, str(body))
        check("string toggle on stores 1", rig.box.strings.get("bg_unwatched") == "1")
        status, body = rig.set("7145", False)
        check("string toggle off saved", status == 200 and body.get("saved") is True, str(body))
        check("string toggle off clears the string", not rig.box.strings.get("bg_unwatched"))
        status, body = rig.set("7125", "")
        check("empty cycle value is a reset and saved", status == 200 and body.get("saved") is True,
              str(body))
    finally:
        rig.close()


def test_saved_false_when_box_disagrees():
    """
    <summary>When a read of the box does not show the new value, saved is false, never true.</summary>
    """
    rig = Rig()
    try:
        rig.box.strings["accent_color"] = "red"
        rig.box.ignore_writes = True
        status, body = rig.set("7300", "teal")
        check("an ignored write answers 200 with saved false",
              status == 200 and body is not None and body.get("saved") is False, "%s %s" % (status, body))
    finally:
        rig.close()


def test_own_switch_off_only():
    """
    <summary>The page's own switch may be set to false only, and then the page is closing.</summary>
    """
    rig = Rig()
    try:
        status, _ = rig.set("7346", True)
        check("the page cannot switch itself on", status == 422, "status %s" % status)
        check("refused switch on ran nothing", rig.box.count() == 0, str(rig.box.ran))
        rig.box.bools.add("web_settings")
        status, body = rig.set("7346", False)
        check("the page can switch itself off", status == 200, "status %s" % status)
        check("switching off answers saved and closing", body == {"saved": True, "closing": True},
              str(body))
        check("switching off runs Skin.Reset(web_settings)", rig.box.ran == ["Skin.Reset(web_settings)"],
              str(rig.box.ran))
    finally:
        rig.close()


def test_nothing_logged():
    """
    <summary>Nothing is logged or printed on any path: success, refusal or timeout.</summary>
    """
    rig = Rig()
    records = []
    old = (sys.stdout, sys.stderr, logging.Logger.handle)
    out, err = io.StringIO(), io.StringIO()

    def spy(self, record):
        """
        <summary>Replaces Logger.handle to note any record.</summary>
        <param name="record">The log record.</param>
        """
        records.append(record.getMessage())

    try:
        logging.Logger.handle = spy
        sys.stdout, sys.stderr = out, err
        try:
            rig.set("7300", "teal")
            rig.set("7104", False)
            rig.set("7300", "bad,value")
            rig.set("99999", "x")
            rig.set("7401", "secretvalue")
            rig.post({"id": "7300", "value": "red"}, token="wrong")
            rig.set("7300", "red", content_type="text/plain")
            rig.box.grey = {"!Skin.HasSetting(hide_continue)"}
            rig.set("7143", True)
            rig.blocked = True
            time.sleep(0.2)
            rig.set("7300", "red")
        finally:
            sys.stdout, sys.stderr, logging.Logger.handle = old
    finally:
        rig.close()
    check("nothing written to stdout", out.getvalue() == "", out.getvalue()[:200])
    check("nothing written to stderr", err.getvalue() == "", err.getvalue()[:200])
    check("nothing sent to the logging module", records == [], str(records[:3]))


def main():
    """
    <summary>Runs every check and exits 1 if any failed.</summary>
    """
    tests = [test_refuses_unwritable_rows, test_no_site_is_404, test_token_and_content_type,
             test_cycle_values_refused, test_toggle_values_refused, test_bad_bodies,
             test_greyed_rows, test_kids_and_adult_block, test_unapplied_is_503_and_never_late,
             test_builtins_match_the_tv, test_toggle_builtins, test_state_reflects_change,
             test_saved_false_when_box_disagrees, test_own_switch_off_only, test_nothing_logged]
    for t in tests:
        try:
            t()
        except Exception as exc:
            check(t.__name__ + " ran without an error", False, repr(exc))
    if FAILURES:
        print("test_web_settings_spec: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_web_settings_spec: all checks passed")


if __name__ == "__main__":
    main()
