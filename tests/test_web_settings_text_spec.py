#!/usr/bin/env python3
"""
<summary>
Spec tests for sub item 4 of the Settings From a Browser plan: text rows, the
write only Radarr key, the three actions (Back Up Now, Test Connection and
Export Lists) and the profile lock on every one of those paths.
</summary>
<remarks>
Written from the plan and the brief alone, with no sight of the code under
test. The settings site is driven through a real PhoneServer bound to the
loopback address on a port the system picks. A background thread calls
run_pending every 50 ms, standing in for the service's main loop, and a small
fake keeps the Skin strings the builtins would have written. Each check prints
one PASS or FAIL line and the script exits 1 when any check fails. Only
loopback addresses appear here.

Usage:
    python3 tests/test_web_settings_text_spec.py
</remarks>
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
sys.path.insert(0, SKIN)

try:
    import web_settings
    import phone_keyboard
except ImportError:
    for _name in ("xbmc", "xbmcgui", "xbmcaddon", "xbmcvfs"):
        sys.modules.setdefault(_name, mock.MagicMock())
    import web_settings
    import phone_keyboard

with open(os.path.join(SKIN, "settings_map.json"), encoding="utf-8") as _fh:
    DATA = json.load(_fh)

ROWS = {r["id"]: r for p in DATA["pages"] for r in p["rows"]}
TEXT_ROW = "7161"
TEXT_KEY = ROWS[TEXT_ROW]["key"]
GREY_ROW = "7184"
GREY_KEY = ROWS[GREY_ROW]["key"]
GREY_COND = ROWS[GREY_ROW].get("enable_check") or ROWS[GREY_ROW]["enable"]
SECRET_ROW = "7401"
GOOD_KEY = "AbCd1234Efgh5678"
BACKUP_BUILTIN = "Skin.SetString(settings_command,backup)"


class Env:
    """<summary>One site, one server and one fake main loop, with the
    recorded builtins, the fake Skin strings and the hook calls.</summary>"""

    def __init__(self, blocked=False, lists=b'{"a": 1}', test_result=(True, "Connected")):
        """<summary>Build the site and start the server and the loop.</summary>
        <param name="blocked">True to act as a Kids or Adult profile.</param>
        <param name="lists">What the export_lists hook returns.</param>
        <param name="test_result">What the radarr_test hook returns.</param>"""
        self.lock = threading.Lock()
        self.runs = []
        self.store = {}
        self.conds = {}
        self.blocked = blocked
        self.secret = None
        self.secret_calls = []
        self.test_calls = 0
        self.lists = lists
        self.test_result = test_result
        hooks = {
            "secret_set": self._secret_set,
            "secret_state": lambda: {"radarr_key": self.secret is not None},
            "radarr_test": self._radarr_test,
            "export_lists": lambda: self.lists,
            "blocked": lambda: self.blocked,
        }
        self.site = web_settings.SettingsSite(DATA, self._rpc, hooks=hooks)
        self.token = self.site.token
        self.server = phone_keyboard.PhoneServer(
            "127.0.0.1", 0, "", lambda: False, lambda t, d: None, settings=self.site)
        self.base = "http://127.0.0.1:%d" % self.server.port
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _secret_set(self, name, value):
        """<summary>Record and store a new Radarr key.</summary>"""
        self.secret_calls.append((name, value))
        self.secret = value
        return True

    def _radarr_test(self):
        """<summary>Count and answer a connection test.</summary>"""
        self.test_calls += 1
        return self.test_result

    def _rpc(self, method, params):
        """<summary>Answer the two JSON-RPC calls the site makes.</summary>"""
        if method == "XBMC.GetInfoBooleans":
            return {"result": {c: self.conds.get(c, True) for c in params["booleans"]}}
        if method == "XBMC.GetInfoLabels":
            out = {}
            for label in params["labels"]:
                m = re.match(r"^Skin\.String\((.*)\)$", label)
                out[label] = self.store.get(m.group(1), "") if m else ""
            return {"result": out}
        return {"result": {}}

    def _check(self, cond):
        """<summary>Box side condition check for the loop.</summary>"""
        return self.conds.get(cond, True)

    def _run(self, builtin):
        """<summary>Record a builtin and apply Skin strings to the store.</summary>"""
        with self.lock:
            self.runs.append(builtin)
            m = re.match(r"^Skin\.SetString\(([^,]+),(.*)\)$", builtin, re.S)
            if m:
                self.store[m.group(1)] = m.group(2)
            m = re.match(r"^Skin\.Reset\((.*)\)$", builtin)
            if m:
                self.store.pop(m.group(1), None)

    def _loop(self):
        """<summary>Call run_pending every 50 ms until stopped.</summary>"""
        while not self._stop:
            try:
                self.site.run_pending(self._check, self._run, blocked=self.blocked)
            except Exception:
                pass
            time.sleep(0.05)

    def close(self):
        """<summary>Stop the loop and the server.</summary>"""
        self._stop = True
        self._thread.join(2)
        self.server.stop()

    def req(self, method, path, body=None, token="good"):
        """<summary>Make a request and return (status, headers, raw bytes).</summary>
        <param name="token">"good" for the real token, None for none, or a string.</param>"""
        tok = self.token if token == "good" else token
        url = self.base + path
        data = None
        headers = {}
        if method == "POST":
            payload = dict(body or {})
            if tok is not None:
                payload["t"] = tok
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif tok is not None:
            url += ("&" if "?" in url else "?") + "t=" + urllib.parse.quote(tok)
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def set(self, row, value, token="good"):
        """<summary>POST /settings/set and return (status, raw bytes).</summary>"""
        st, _h, raw = self.req("POST", "/settings/set", {"id": row, "value": value}, token)
        return st, raw

    def action(self, name, token="good"):
        """<summary>POST /settings/action and return (status, raw bytes).</summary>"""
        st, _h, raw = self.req("POST", "/settings/action", {"name": name}, token)
        return st, raw

    def settle(self):
        """<summary>Give the loop time to run anything wrongly queued.</summary>"""
        time.sleep(0.4)


RESULTS = []


def case(fn):
    """<summary>Register a test function.</summary>"""
    RESULTS.append(fn)
    return fn


def with_env(**kw):
    """<summary>Run the decorated body with a fresh Env, always closing it.</summary>"""
    def deco(fn):
        """
        <summary>Wraps one check function.</summary>
        <param name="fn">The check, taking an Env.</param>
        <returns>The wrapper.</returns>
        """
        def wrapper():
            """<summary>Runs the check in a fresh Env and stops its server afterwards.</summary>"""
            env = Env(**kw)
            try:
                fn(env)
            finally:
                env.close()
        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        return case(wrapper)
    return deco


def jload(raw):
    """<summary>Parse a JSON reply body.</summary>"""
    return json.loads(raw.decode("utf-8"))


def find_row_state(node, row):
    """<summary>Find the dict for a row id anywhere in a state structure.</summary>"""
    if isinstance(node, dict):
        if str(node.get("id")) == row:
            return node
        if row in node and isinstance(node[row], dict):
            return node[row]
        for v in node.values():
            found = find_row_state(v, row)
            if found is not None:
                return found
    elif isinstance(node, list):
        for v in node:
            found = find_row_state(v, row)
            if found is not None:
                return found
    return None


def expect_saved(env, value, row=TEXT_ROW, key=TEXT_KEY):
    """<summary>Assert that a text value is accepted and written exactly.</summary>"""
    st, raw = env.set(row, value)
    assert st == 200, "status %s for %r, body %r" % (st, value, raw[:200])
    assert jload(raw).get("saved") is True, "not saved for %r: %r" % (value, raw[:200])
    want = "Skin.Reset(%s)" % key if value == "" else "Skin.SetString(%s,%s)" % (key, value)
    assert env.runs == [want], "builtins %r, wanted %r" % (env.runs, [want])


def expect_refused(env, value, row=TEXT_ROW):
    """<summary>Assert that a text value is refused whole with 422 and nothing runs.</summary>"""
    st, _raw = env.set(row, value)
    env.settle()
    assert st == 422, "status %s for %r, wanted 422" % (st, value)
    assert env.runs == [], "builtins ran for %r: %r" % (value, env.runs)
    assert env.store == {}, "store changed for %r" % (value,)


# ---------------------------------------------------------------- text rows

@with_env()
def test_text_plain_saved_as_skin_setstring(env):
    """<summary>Saved text is written as Skin.SetString(key,text).</summary>"""
    expect_saved(env, "Movies")


@with_env()
def test_text_reply_shape_has_saved_and_state(env):
    """<summary>A save answers 200 with saved and a state.</summary>"""
    st, raw = env.set(TEXT_ROW, "Films")
    body = jload(raw)
    assert st == 200 and body["saved"] is True and "state" in body, body


@with_env()
def test_text_state_reports_new_value(env):
    """<summary>The state in the reply carries the text just saved.</summary>"""
    _st, raw = env.set(TEXT_ROW, "Box Sets")
    row = find_row_state(jload(raw)["state"], TEXT_ROW)
    assert row is not None and "Box Sets" in json.dumps(row), row


@with_env()
def test_text_empty_resets_the_string(env):
    """<summary>Empty text is written as Skin.Reset(key).</summary>"""
    expect_saved(env, "")


@with_env()
def test_text_every_allowed_punctuation_mark(env):
    """<summary>Space and . : / _ @ ? = & % + apostrophe hyphen are all allowed.</summary>"""
    expect_saved(env, "a.b:c/d_e@f?g=h&i%j+k'l-m 1")


@with_env()
def test_text_url_with_query_and_port(env):
    """<summary>A URL with a port and a query is allowed.</summary>"""
    expect_saved(env, "http://127.0.0.1:8080/a?b=c&d=e%20f+g")


@with_env()
def test_text_apostrophe_allowed(env):
    """<summary>The apostrophe is allowed (decision of 7th December 2026).</summary>"""
    expect_saved(env, "Rob's Films")


@with_env()
def test_text_hyphen_allowed(env):
    """<summary>The hyphen is allowed (decision of 7th December 2026).</summary>"""
    expect_saved(env, "Sci-Fi")


@with_env()
def test_text_digits_allowed(env):
    """<summary>Digits are allowed.</summary>"""
    expect_saved(env, "Top 10")


def _script_case(name, value):
    """<summary>Register a letters of any script test.</summary>"""
    @with_env()
    def t(env):
        """<summary>Letters of any script are allowed.</summary>"""
        expect_saved(env, value)
    t.__name__ = "test_text_letters_any_script_" + name
    return t


for _n, _v in (("accented", "Café Zoë Ångström"), ("greek", "Ελληνικά"),
               ("cyrillic", "Привет"), ("cjk", "日本語"), ("arabic", "مرحبا"),
               ("hebrew", "שלום")):
    _script_case(_n, _v)


def _forbidden_case(name, ch):
    """<summary>Register a refused character test.</summary>"""
    @with_env()
    def t(env):
        """<summary>A forbidden character anywhere in the text refuses it whole.</summary>"""
        expect_refused(env, "ab" + ch + "cd")
    t.__name__ = "test_text_refuses_" + name
    return t


for _n, _c in (("comma", ","), ("open_paren", "("), ("close_paren", ")"),
               ("double_quote", '"'), ("dollar", "$"), ("open_square", "["),
               ("close_square", "]"), ("semicolon", ";"), ("backslash", "\\"),
               ("open_brace", "{"), ("close_brace", "}"), ("pipe", "|"),
               ("less_than", "<"), ("greater_than", ">"), ("backtick", "`"),
               ("tilde", "~"), ("exclamation", "!"), ("hash", "#"),
               ("caret", "^"), ("asterisk", "*"), ("newline", "\n"),
               ("carriage_return", "\r"), ("tab", "\t"), ("nul", "\x00"),
               ("bell", "\x07"), ("escape", "\x1b"), ("delete", "\x7f"),
               ("c1_control", "\x85"), ("line_separator", " "),
               ("emoji", "\U0001F600")):
    _forbidden_case(_n, _c)


def _trick_case(name, value):
    """<summary>Register a Kodi syntax trick test.</summary>"""
    @with_env()
    def t(env):
        """<summary>Kodi label formatting and builtin calls are refused whole.</summary>"""
        expect_refused(env, value)
    t.__name__ = "test_text_refuses_" + name
    return t


for _n, _v in (("bold_tag", "[B]bold[/B]"), ("colour_tag", "[COLOR red]x[/COLOR]"),
               ("info_label", "$INFO[Window.Property(x)]"),
               ("localize", "$LOCALIZE[31270]"), ("var", "$VAR[AccentColor]"),
               ("builtin_call", "Skin.SetString(settings_command,backup)"),
               ("runscript", "RunScript(special://x/y.py)"),
               ("activate_window", "ActivateWindow(home)"),
               ("quit_call", "Quit()"),
               ("comma_injection", "x,y"),
               ("chained_builtin", "ok) ; Quit")):
    _trick_case(_n, _v)


@with_env()
def test_text_length_200_allowed(env):
    """<summary>Exactly 200 characters is allowed.</summary>"""
    expect_saved(env, "a" * 200)


@with_env()
def test_text_length_201_refused(env):
    """<summary>201 characters is refused whole.</summary>"""
    expect_refused(env, "a" * 201)


@with_env()
def test_text_length_counts_characters_not_bytes(env):
    """<summary>200 accented letters (400 bytes) are allowed.</summary>"""
    expect_saved(env, "é" * 200)


@with_env()
def test_text_length_201_accented_refused(env):
    """<summary>201 accented letters are refused.</summary>"""
    expect_refused(env, "é" * 201)


@with_env()
def test_text_leading_space_refused(env):
    """<summary>A space at the start is refused, not trimmed.</summary>"""
    expect_refused(env, " Films")


@with_env()
def test_text_trailing_space_refused(env):
    """<summary>A space at the end is refused, not trimmed.</summary>"""
    expect_refused(env, "Films ")


@with_env()
def test_text_only_spaces_refused(env):
    """<summary>Text of spaces only has a space at both ends and is refused.</summary>"""
    expect_refused(env, "   ")


@with_env()
def test_text_inner_spaces_allowed(env):
    """<summary>Spaces between words are fine.</summary>"""
    expect_saved(env, "A  B C")


@with_env()
def test_text_wrong_type_number_refused(env):
    """<summary>A number is not text and is refused with 422.</summary>"""
    expect_refused(env, 12345)


@with_env()
def test_text_wrong_type_list_refused(env):
    """<summary>A list is not text and is refused with 422.</summary>"""
    expect_refused(env, ["a"])


@with_env()
def test_text_wrong_token_403_and_nothing_runs(env):
    """<summary>A wrong token gets 403 and nothing runs.</summary>"""
    st, _raw = env.set(TEXT_ROW, "Films", token="wrong")
    env.settle()
    assert st == 403 and env.runs == [], (st, env.runs)


@with_env()
def test_text_missing_token_403(env):
    """<summary>No token gets 403.</summary>"""
    st, _raw = env.set(TEXT_ROW, "Films", token=None)
    assert st == 403, st


@with_env()
def test_text_unknown_row_404(env):
    """<summary>A row id the page does not have gets 404.</summary>"""
    st, _raw = env.set("99999", "Films")
    env.settle()
    assert st == 404 and env.runs == [], (st, env.runs)


@with_env()
def test_greyed_text_row_409_and_nothing_runs(env):
    """<summary>A greyed text row (7184) cannot be set: 409, nothing runs.</summary>"""
    env.conds[GREY_COND] = False
    st, _raw = env.set(GREY_ROW, "Favourites")
    env.settle()
    assert st == 409 and env.runs == [], (st, env.runs)


@with_env()
def test_enabled_text_row_7184_saved(env):
    """<summary>The same row saves once its condition holds.</summary>"""
    env.conds[GREY_COND] = True
    expect_saved(env, "Favourites", GREY_ROW, GREY_KEY)


@with_env()
def test_greyed_row_invalid_value_still_refused(env):
    """<summary>A greyed row never runs anything, whatever it is sent.</summary>"""
    env.conds[GREY_COND] = False
    st, _raw = env.set(GREY_ROW, "bad,value")
    env.settle()
    assert st in (409, 422) and env.runs == [], (st, env.runs)


@with_env(blocked=True)
def test_text_blocked_profile_409(env):
    """<summary>In a Kids or Adult profile a text change gets 409 and nothing runs.</summary>"""
    st, _raw = env.set(TEXT_ROW, "Films")
    env.settle()
    assert st == 409 and env.runs == [], (st, env.runs)


# ---------------------------------------------------------------- Radarr key

@with_env()
def test_key_goes_to_secret_set_hook(env):
    """<summary>A valid key reaches secret_set as ("radarr_key", key) with 200.</summary>"""
    st, raw = env.set(SECRET_ROW, GOOD_KEY)
    assert st == 200, (st, raw[:200])
    assert env.secret_calls == [("radarr_key", GOOD_KEY)], env.secret_calls


@with_env()
def test_key_never_in_a_builtin(env):
    """<summary>The key never appears in any builtin run on the TV.</summary>"""
    env.set(SECRET_ROW, GOOD_KEY)
    env.settle()
    assert not any(GOOD_KEY in r for r in env.runs), env.runs
    assert GOOD_KEY not in json.dumps(env.store)


@with_env()
def test_key_not_in_set_reply(env):
    """<summary>The save reply, state included, never holds the key.</summary>"""
    _st, raw = env.set(SECRET_ROW, GOOD_KEY)
    assert GOOD_KEY.encode() not in raw, raw[:300]


@with_env()
def test_key_state_reports_set_true(env):
    """<summary>After saving, the row's state says "set": true.</summary>"""
    _st, raw = env.set(SECRET_ROW, GOOD_KEY)
    row = find_row_state(jload(raw)["state"], SECRET_ROW)
    assert row is not None and row.get("set") is True, row


@with_env()
def test_key_state_reports_set_false_when_unset(env):
    """<summary>With no key stored the row's state says "set": false.</summary>"""
    _st, raw = env.set(TEXT_ROW, "Films")
    row = find_row_state(jload(raw)["state"], SECRET_ROW)
    assert row is not None and row.get("set") is False, row


@with_env()
def test_key_not_in_any_later_reply_or_state(env):
    """<summary>No later reply or state read carries the key.</summary>"""
    env.set(SECRET_ROW, GOOD_KEY)
    needle = GOOD_KEY.encode()
    _st, raw = env.set(TEXT_ROW, "Films")
    assert needle not in raw
    for path in ("/settings/state", "/settings/map", "/settings/export"):
        st, _h, body = env.req("GET", path)
        assert needle not in body, path
        if st == 200:
            row = find_row_state(jload(body), SECRET_ROW) if path == "/settings/state" else None
            if row is not None:
                assert row.get("set") is True, row
    for name in ("backup", "radarr_test"):
        _s, body = env.action(name)
        assert needle not in body, name


@with_env()
def test_key_bad_value_reply_does_not_echo(env):
    """<summary>A refused key is not echoed back in the error reply.</summary>"""
    bad = "short1!"
    st, raw = env.set(SECRET_ROW, bad)
    assert st == 422 and bad.encode() not in raw, (st, raw[:200])


def _key_refused_case(name, value):
    """<summary>Register a refused key test.</summary>"""
    @with_env()
    def t(env):
        """<summary>A key outside 8 to 64 letters and digits gets 422 and no hook call.</summary>"""
        st, _raw = env.set(SECRET_ROW, value)
        assert st == 422, st
        assert env.secret_calls == [], env.secret_calls
        assert env.runs == [], env.runs
    t.__name__ = "test_key_refuses_" + name
    return t


for _n, _v in (("seven_characters", "A" * 7), ("sixty_five_characters", "A" * 65),
               ("empty", ""), ("symbol", "Abcd1234-efgh"), ("space", "Abcd 1234"),
               ("comma", "Abcd,1234"), ("leading_space", " Abcd1234"),
               ("builtin_text", "Quit()abc"), ("number", 12345678)):
    _key_refused_case(_n, _v)


@with_env()
def test_key_length_8_allowed(env):
    """<summary>An 8 character key is allowed.</summary>"""
    st, _raw = env.set(SECRET_ROW, "Abcd1234")
    assert st == 200 and env.secret_calls == [("radarr_key", "Abcd1234")], (st, env.secret_calls)


@with_env()
def test_key_length_64_allowed(env):
    """<summary>A 64 character key is allowed.</summary>"""
    key = ("Ab12" * 16)
    st, _raw = env.set(SECRET_ROW, key)
    assert st == 200 and env.secret_calls == [("radarr_key", key)], (st, env.secret_calls)


@with_env()
def test_key_wrong_token_403(env):
    """<summary>A wrong token gets 403 and the hook is not called.</summary>"""
    st, raw = env.set(SECRET_ROW, GOOD_KEY, token="wrong")
    assert st == 403 and env.secret_calls == [] and GOOD_KEY.encode() not in raw


@with_env(blocked=True)
def test_key_blocked_profile_409(env):
    """<summary>In a Kids or Adult profile the key cannot be set: 409, hook not called.</summary>"""
    st, raw = env.set(SECRET_ROW, GOOD_KEY)
    assert st == 409 and env.secret_calls == [], (st, env.secret_calls)
    assert GOOD_KEY.encode() not in raw


# ---------------------------------------------------------------- actions

@with_env()
def test_action_backup_runs_back_up_now_builtin(env):
    """<summary>backup runs the TV's Back Up Now builtin and answers done and ok.</summary>"""
    st, raw = env.action("backup")
    body = jload(raw)
    assert st == 200 and body.get("done") is True and body.get("ok") is True, (st, body)
    assert env.runs == [BACKUP_BUILTIN], env.runs


@with_env()
def test_action_radarr_test_ok(env):
    """<summary>radarr_test answers the hook's ok and text.</summary>"""
    st, raw = env.action("radarr_test")
    body = jload(raw)
    assert st == 200 and body == {"done": True, "ok": True, "text": "Connected"}, (st, body)
    assert env.test_calls == 1


@with_env(test_result=(False, "Could not connect"))
def test_action_radarr_test_failure(env):
    """<summary>A failed connection test answers ok false with the hook's text.</summary>"""
    st, raw = env.action("radarr_test")
    body = jload(raw)
    assert st == 200 and body.get("done") is True and body.get("ok") is False, (st, body)
    assert body.get("text") == "Could not connect", body


@with_env()
def test_action_unknown_name_404(env):
    """<summary>Any other action name gets 404 and nothing runs.</summary>"""
    for name in ("reboot", "export_lists", "", "BACKUP"):
        st, _raw = env.action(name)
        assert st == 404, (name, st)
    env.settle()
    assert env.runs == [] and env.test_calls == 0


@with_env()
def test_action_wrong_token_403(env):
    """<summary>A wrong token gets 403 on both actions and nothing runs.</summary>"""
    for name in ("backup", "radarr_test"):
        st, _raw = env.action(name, token="wrong")
        assert st == 403, (name, st)
    env.settle()
    assert env.runs == [] and env.test_calls == 0


@with_env()
def test_action_missing_token_403(env):
    """<summary>No token gets 403 on an action.</summary>"""
    st, _raw = env.action("backup", token=None)
    assert st == 403, st


@with_env(blocked=True)
def test_action_backup_blocked_409(env):
    """<summary>In a Kids or Adult profile backup gets 409 and nothing runs.</summary>"""
    st, _raw = env.action("backup")
    env.settle()
    assert st == 409 and env.runs == [], (st, env.runs)


@with_env(blocked=True)
def test_action_radarr_test_blocked_409(env):
    """<summary>In a Kids or Adult profile radarr_test gets 409.</summary>"""
    st, _raw = env.action("radarr_test")
    assert st == 409, st


# ---------------------------------------------------------------- Export Lists

@with_env(lists=b'{"lists": [1, 2, 3]}')
def test_lists_download_bytes_and_attachment_name(env):
    """<summary>Export Lists sends the hook's bytes as an attachment named lists.json.</summary>"""
    st, headers, raw = env.req("GET", "/settings/lists")
    assert st == 200, st
    assert raw == b'{"lists": [1, 2, 3]}', raw
    disp = headers.get("Content-Disposition", "")
    assert "attachment" in disp.lower() and "lists.json" in disp, disp


@with_env(lists=b"\x00\x01\xff binary")
def test_lists_bytes_unaltered(env):
    """<summary>The bytes arrive exactly as the hook gave them.</summary>"""
    st, _h, raw = env.req("GET", "/settings/lists")
    assert st == 200 and raw == b"\x00\x01\xff binary", (st, raw)


@with_env(lists=None)
def test_lists_none_gives_503(env):
    """<summary>When the hook gives None the answer is 503.</summary>"""
    st, _h, _raw = env.req("GET", "/settings/lists")
    assert st == 503, st


@with_env()
def test_lists_wrong_token_403(env):
    """<summary>A wrong token gets 403 and no lists bytes.</summary>"""
    st, _h, raw = env.req("GET", "/settings/lists", token="wrong")
    assert st == 403 and b"lists" not in raw, (st, raw)


@with_env()
def test_lists_missing_token_403(env):
    """<summary>No token gets 403.</summary>"""
    st, _h, _raw = env.req("GET", "/settings/lists", token=None)
    assert st == 403, st


@with_env(blocked=True)
def test_lists_blocked_409_and_no_bytes(env):
    """<summary>In a Kids or Adult profile the export gets 409 with no lists bytes.</summary>"""
    st, _h, raw = env.req("GET", "/settings/lists")
    assert st == 409 and b'"a"' not in raw, (st, raw)


def test_lists_404_with_no_site():
    """<summary>A server with no settings site answers 404 for the export.</summary>"""
    server = phone_keyboard.PhoneServer("127.0.0.1", 0, "", lambda: False, lambda t, d: None)
    try:
        url = "http://127.0.0.1:%d/settings/lists?t=anything" % server.port
        try:
            urllib.request.urlopen(url, timeout=10)
            status = 200
        except urllib.error.HTTPError as err:
            status = err.code
        assert status == 404, status
    finally:
        server.stop()


RESULTS.append(test_lists_404_with_no_site)


def main():
    """<summary>Run every registered check and print one line each.</summary>
    <returns>0 when all pass, 1 otherwise.</returns>"""
    failed = 0
    for fn in RESULTS:
        try:
            fn()
            print("PASS %s" % fn.__name__)
        except Exception as exc:
            failed += 1
            print("FAIL %s: %s: %s" % (fn.__name__, type(exc).__name__, str(exc)[:300]))
    print("%d checks, %d failed" % (len(RESULTS), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
