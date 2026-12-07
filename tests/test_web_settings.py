#!/usr/bin/env python3
"""
<summary>
Tests for Skin Settings from a browser, sub item 2 (roadmap item 50): the
read only page. web_settings.py on its own (the public map, the two Kodi
queries, the state of each row, the accent, the token), the routes on a real
phone keyboard server bound to loopback (tokens, 404 while off, the page's
security policy, no empty token ever opening the keyboard), and the switch
in service.py (on and off, the Kids and Adult guard, the idle switch off,
never restored from a backup).
</summary>
<remarks>
No Kodi is needed: the xbmc modules are stubbed for service.py, and the
state is read through a fake JSON-RPC callable. The server binds 127.0.0.1
on a port the OS picks and is stopped after each test. Only loopback and
documentation addresses appear here.

Usage:
    python3 tests/test_web_settings.py
</remarks>
"""
import http.client
import json
import os
import re
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, "skin.functional")
sys.path.insert(0, SKIN)

import phone_keyboard  # noqa: E402
import web_settings  # noqa: E402

with open(os.path.join(SKIN, "settings_map.json"), encoding="utf-8") as _fh:
    # <summary>The shipped map, as service.py loads it.</summary>
    MAP = json.load(_fh)


def fake_rpc(booleans=None, labels=None, fail=False):
    """
    <summary>A stand in for service._jsonrpc that answers from two dicts.</summary>
    <param name="booleans">Condition to bool; anything not named is False.</param>
    <param name="labels">Info label to text; anything not named is "".</param>
    <param name="fail">True to answer as a failed call does, with {}.</param>
    <returns>A callable (method, params) that also records each call in .calls.</returns>
    """
    booleans, labels = booleans or {}, labels or {}

    def rpc(method, params):
        """
        <summary>Answers one call.</summary>
        <param name="method">GetInfoBooleans or GetInfoLabels.</param>
        <param name="params">Its parameters.</param>
        <returns>A JSON-RPC reply dict.</returns>
        """
        rpc.calls.append(method)
        if fail:
            return {}
        if method == "XBMC.GetInfoBooleans":
            return {"result": {b: booleans.get(b, False) for b in params["booleans"]}}
        return {"result": {l: labels.get(l, "") for l in params["labels"]}}

    rpc.calls = []
    return rpc


def row(rid):
    """
    <summary>One row of the shipped map by id.</summary>
    <param name="rid">The control id.</param>
    <returns>The row dict.</returns>
    """
    return next(r for p in MAP["pages"] for r in p["rows"] if r["id"] == rid)


class SiteTests(unittest.TestCase):
    """<summary>web_settings.py without a server.</summary>"""

    def test_hidden_rows_never_leave_the_box(self):
        """<summary>The served map holds no hidden row and no Kids or Adult row.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        served = json.loads(site.map_bytes().decode("utf-8"))
        ids = {r["id"] for p in served["pages"] for r in p["rows"]}
        for rid in ("7343", "7344", "7345", "7321", "7900"):
            self.assertNotIn(rid, ids)
        self.assertFalse(any(r["kind"] == "hidden" for p in served["pages"] for r in p["rows"]))
        self.assertNotIn("profile_mode", site.map_bytes().decode("utf-8"))

    def test_queries_never_ask_for_exp(self):
        """<summary>Kodi does not evaluate $EXP in a batch, so none is asked.</summary>"""
        booleans, labels = web_settings.queries(web_settings.public_map(MAP))
        self.assertFalse([b for b in booleans if "$EXP[" in b])
        self.assertIn("![!String.IsEmpty(Skin.String(widget1)) | !String.IsEmpty(Skin.String(widget2))"
                      " | !String.IsEmpty(Skin.String(widget3))]", booleans)
        self.assertEqual(len(booleans), len(set(booleans)))
        self.assertEqual(len(labels), len(set(labels)))

    def test_a_poll_is_two_calls(self):
        """<summary>However many rows, one poll asks Kodi twice.</summary>"""
        rpc = fake_rpc()
        web_settings.SettingsSite(MAP, rpc).state()
        self.assertEqual(rpc.calls, ["XBMC.GetInfoBooleans", "XBMC.GetInfoLabels"])

    def test_toggle_sense_follows_the_row(self):
        """<summary>Show Logo is on while hide_logo is not set; Reduce Motion while it is.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc({"Skin.HasSetting(reduce_motion)": True}))
        rows = site.state()["rows"]
        self.assertTrue(rows["7104"]["on"])
        self.assertTrue(rows["7317"]["on"])
        site = web_settings.SettingsSite(MAP, fake_rpc({"Skin.HasSetting(hide_logo)": True}))
        rows = site.state()["rows"]
        self.assertFalse(rows["7104"]["on"])
        self.assertFalse(rows["7317"]["on"])

    def test_string_toggle(self):
        """<summary>Unwatched films only reads its 1 or empty string.</summary>"""
        cond = "!String.IsEmpty(Skin.String(bg_unwatched))"
        self.assertTrue(web_settings.SettingsSite(MAP, fake_rpc({cond: True})).state()["rows"]["7145"]["on"]
                        == row("7145")["shown_on_when_set"])

    def test_cycle_and_text_values(self):
        """<summary>A cycle and a text row carry the raw string, as stored.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc(labels={"Skin.String(menu_position)": "top",
                                                               "Skin.String(tile1_label)": "<b>Films</b>"}))
        rows = site.state()["rows"]
        self.assertEqual(rows["7113"]["value"], "top")
        self.assertEqual(rows["7161"]["value"], "<b>Films</b>")

    def test_greyed_rows(self):
        """<summary>A row is greyed exactly when its condition is false; a row with none never is.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc({"Skin.HasSetting(declutter)": True}))
        rows = site.state()["rows"]
        self.assertTrue(rows["7191"]["enabled"])
        # the fake answers False for any condition not named, so Next Up's
        # !Skin.HasSetting(hide_continue) reads greyed here
        self.assertFalse(rows["7143"]["enabled"])
        self.assertTrue(rows["7104"]["enabled"])
        site = web_settings.SettingsSite(MAP, fake_rpc())
        self.assertFalse(site.state()["rows"]["7191"]["enabled"])

    def test_tv_action_and_secret_rows_carry_no_value(self):
        """<summary>The Radarr key and the rows left to the TV never report a value.</summary>"""
        rows = web_settings.SettingsSite(MAP, fake_rpc()).state()["rows"]
        for rid in ("7401", "7400", "7314", "7320"):
            self.assertEqual(set(rows[rid]), {"enabled"}, rid)

    def test_accent(self):
        """<summary>Named, custom, wallpaper and unknown accents.</summary>"""
        data = web_settings.public_map(MAP)
        self.assertEqual(web_settings.accent(data, {"Skin.String(accent_color)": "teal"}), "#00897B")
        self.assertEqual(web_settings.accent(data, {}), "#1E88E5")
        self.assertEqual(web_settings.accent(data, {"Skin.String(accent_color)": "custom",
                                                    "Skin.String(accent_custom)": "FF123456"}), "#123456")
        self.assertEqual(web_settings.accent(data, {"Skin.String(accent_color)": "custom",
                                                    "Skin.String(accent_custom)": "red;x"}), "#1E88E5")
        self.assertEqual(web_settings.accent(data, {"Skin.String(accent_color)": "wallpaper",
                                                    "Window(home).Property(accent_wallpaper)": "FFABCDEF"}),
                         "#ABCDEF")

    def test_failed_call_is_none(self):
        """<summary>Kodi not answering gives None, never a page of empty values.</summary>"""
        self.assertIsNone(web_settings.SettingsSite(MAP, fake_rpc(fail=True)).state())

    def test_tokens_are_fresh_and_long(self):
        """<summary>Every site gets its own token of at least twenty characters.</summary>"""
        a = web_settings.SettingsSite(MAP, fake_rpc())
        b = web_settings.SettingsSite(MAP, fake_rpc())
        self.assertNotEqual(a.token, b.token)
        self.assertGreaterEqual(len(a.token), 20)
        self.assertRegex(a.token, r"^[A-Za-z0-9_-]+$")

    def test_idle_clock(self):
        """<summary>touch resets the idle time.</summary>"""
        now = [100.0]
        site = web_settings.SettingsSite(MAP, fake_rpc(), clock=lambda: now[0])
        now[0] = 160.0
        self.assertEqual(site.idle_for(), 60.0)
        site.touch()
        self.assertEqual(site.idle_for(), 0.0)
        self.assertEqual(web_settings.IDLE_SECS, 1800)

    def test_page_draws_text_never_html(self):
        """<summary>The page script never parses a value as HTML.</summary>"""
        page = web_settings.PAGE
        for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(bad, page)
        self.assertIn("textContent", page)
        self.assertIn('lang="en-GB"', page)


class ServerTests(unittest.TestCase):
    """<summary>The routes on a real server bound to loopback.</summary>"""

    def start(self, keyboard_token="", site=None):
        """
        <summary>Starts a server for one test and stops it afterwards.</summary>
        <param name="keyboard_token">The keyboard page token, empty while that page is off.</param>
        <param name="site">The SettingsSite, or None while the settings page is off.</param>
        <returns>The PhoneServer.</returns>
        """
        server = phone_keyboard.PhoneServer("127.0.0.1", 0, keyboard_token, lambda: False,
                                            lambda _t, _d: None, settings=site)
        self.addCleanup(server.stop)
        return server

    def get(self, server, path, method="GET", body=None, headers=None):
        """
        <summary>One request to the server.</summary>
        <param name="server">The PhoneServer.</param>
        <param name="path">Path with query.</param>
        <param name="method">HTTP method.</param>
        <param name="body">Request body, or None.</param>
        <param name="headers">Request headers.</param>
        <returns>(status, headers dict with lower case names, body bytes).</returns>
        """
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
        finally:
            conn.close()

    def test_off_is_404(self):
        """<summary>With the settings page off, every settings path is 404, token or not.</summary>"""
        server = self.start(keyboard_token="kb-token-123")
        for path in ("/settings", "/settings?t=x", "/settings/map?t=", "/settings/state"):
            self.assertEqual(self.get(server, path)[0], 404, path)
        self.assertEqual(server.settings_url, "")

    def test_tokens(self):
        """<summary>Wrong, empty and missing tokens are 403; the right one opens each path.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(site=site)
        for bad in ("", "?t=", "?t=wrong", "?t=" + site.token + "x", "?t=%C3%A9"):
            for path in ("/settings", "/settings/map", "/settings/state"):
                self.assertEqual(self.get(server, path + bad)[0], 403, path + bad)
        good = "?t=" + site.token
        self.assertEqual(self.get(server, "/settings/map" + good)[0], 200)
        self.assertEqual(self.get(server, "/settings/state" + good)[0], 200)
        self.assertEqual(server.settings_url, "http://127.0.0.1:%d/settings?t=%s" % (server.port, site.token))

    def test_page_policy(self):
        """<summary>The page carries a nonce policy that matches its own script and style, and refuses framing.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(site=site)
        status, headers, body = self.get(server, "/settings?t=" + site.token)
        self.assertEqual(status, 200)
        policy = headers["content-security-policy"]
        nonce = re.search(r"script-src 'nonce-([^']+)'", policy).group(1)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("connect-src 'self'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertNotIn("unsafe-inline", policy)
        text = body.decode("utf-8")
        self.assertIn('<script nonce="%s">' % nonce, text)
        self.assertIn('<style nonce="%s">' % nonce, text)
        self.assertIn(json.dumps(site.token), text)
        self.assertEqual(headers["x-frame-options"], "DENY")
        self.assertEqual(headers["cache-control"], "no-store")
        second = self.get(server, "/settings?t=" + site.token)[1]["content-security-policy"]
        self.assertNotEqual(policy, second, "the nonce must change per response")

    def test_state_503_when_kodi_silent(self):
        """<summary>A failed state read is 503, not an empty page.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc(fail=True))
        server = self.start(site=site)
        self.assertEqual(self.get(server, "/settings/state?t=" + site.token)[0], 503)

    def test_requests_touch_the_site(self):
        """<summary>An opened request holds off the idle switch off; a refused one does not.</summary>"""
        now = [0.0]
        site = web_settings.SettingsSite(MAP, fake_rpc(), clock=lambda: now[0])
        server = self.start(site=site)
        now[0] = 500.0
        self.get(server, "/settings/map?t=wrong")
        self.assertEqual(site.idle_for(), 500.0)
        self.get(server, "/settings/map?t=" + site.token)
        self.assertEqual(site.idle_for(), 0.0)

    def test_polling_is_not_use(self):
        """<summary>The two second state poll does not hold the page open, so a
        forgotten tab still lets it close after the idle time.</summary>"""
        now = [0.0]
        site = web_settings.SettingsSite(MAP, fake_rpc(), clock=lambda: now[0])
        server = self.start(site=site)
        now[0] = 900.0
        self.assertEqual(self.get(server, "/settings/state?t=" + site.token)[0], 200)
        self.assertEqual(site.idle_for(), 900.0)
        self.get(server, "/settings?t=" + site.token)
        self.assertEqual(site.idle_for(), 0.0)

    def test_empty_keyboard_token_opens_nothing(self):
        """<summary>With only the settings page on, the keyboard page and its post refuse an empty token.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(keyboard_token="", site=site)
        self.assertEqual(self.get(server, "/?t=")[0], 403)
        self.assertEqual(self.get(server, "/")[0], 403)
        body = json.dumps({"t": "", "text": "hi"}).encode("utf-8")
        self.assertEqual(self.get(server, "/type", "POST", body, {"Content-Type": "application/json"})[0], 403)
        self.assertEqual(self.get(server, "/?t=" + site.token)[0], 403, "the settings token must not open the keyboard")

    def test_settings_token_is_not_the_keyboard_token(self):
        """<summary>The keyboard token does not open the settings page.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(keyboard_token="kb-token-123", site=site)
        self.assertEqual(self.get(server, "/settings?t=kb-token-123")[0], 403)
        self.assertEqual(self.get(server, "/?t=kb-token-123")[0], 200)

    def test_no_writes(self):
        """<summary>Sub item 2 is read only: a POST to any settings path is 404.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(site=site)
        body = json.dumps({"t": site.token, "id": "7104", "value": True}).encode("utf-8")
        for path in ("/settings", "/settings/set", "/settings/state"):
            self.assertEqual(self.get(server, path + "?t=" + site.token, "POST", body,
                                      {"Content-Type": "application/json"})[0], 404, path)


COND, INFO, PROPS, BUILTINS = {}, {}, {}, []


def load_service():
    """
    <summary>Imports service.py with the xbmc modules stubbed.</summary>
    <returns>The service module.</returns>
    """
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = 0, 1, 2, 4
    xbmc.log = lambda *a, **k: None
    xbmc.executeJSONRPC = lambda _text: "{}"
    xbmc.getCondVisibility = lambda text: COND.get(text, False)
    xbmc.getInfoLabel = lambda label: INFO.get(label, "")
    xbmc.getLocalizedString = lambda _sid: ""
    xbmc.executebuiltin = lambda text, *a: BUILTINS.append(text)
    xbmc.getSkinDir = lambda: "skin.functional"
    xbmc.Monitor = type("Monitor", (), {"abortRequested": lambda self: False,
                                        "waitForAbort": lambda self, _t=0: False})
    xbmc.Player = type("Player", (), {"isPlaying": lambda self: False})
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, _id=0: None,
                                         "getProperty": lambda self, k: PROPS.get(k, ""),
                                         "setProperty": lambda self, k, v: PROPS.__setitem__(k, v),
                                         "clearProperty": lambda self, k: PROPS.pop(k, None)})
    xbmcgui.Dialog = type("Dialog", (), {"notification": lambda self, *a, **k: None})
    xbmcgui.NOTIFICATION_INFO = xbmcgui.NOTIFICATION_WARNING = xbmcgui.NOTIFICATION_ERROR = "n"
    xbmcgui.INPUT_ALPHANUM = 0
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda *_a: types.SimpleNamespace(getLocalizedString=lambda _sid: "",
                                                        getAddonInfo=lambda _k: "")
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = lambda p: p
    xbmcvfs.exists = lambda p: True
    xbmcvfs.mkdirs = lambda _p: True
    for name, mod in (("xbmc", xbmc), ("xbmcgui", xbmcgui), ("xbmcaddon", xbmcaddon), ("xbmcvfs", xbmcvfs)):
        sys.modules[name] = mod
    import service  # noqa: E402
    return service


class ServiceTests(unittest.TestCase):
    """<summary>The switch in service.py.</summary>"""

    @classmethod
    def setUpClass(cls):
        """<summary>Imports the service once.</summary>"""
        cls.service = load_service()
        cls.service._dlog = lambda *a, **k: None

    def helper(self):
        """
        <summary>A bare helper, made without __init__ as the other phone tests make it.</summary>
        <returns>The instance.</returns>
        """
        COND.clear(); INFO.clear(); PROPS.clear(); BUILTINS.clear()
        cls = next(c for c in vars(self.service).values()
                   if isinstance(c, type) and "update_phone_keyboard" in vars(c))
        h = object.__new__(cls)
        h._phone_server, h._phone_url, h._phone_retry_at, h._phone_said = None, "", 0.0, ""
        return h

    def test_off_by_default(self):
        """<summary>Nothing set: no site.</summary>"""
        h = self.helper()
        self.assertFalse(h._web_wanted())
        self.assertIsNone(h._web_site)

    def test_on_makes_one_site(self):
        """<summary>Switch on: one site, kept across ticks.</summary>"""
        h = self.helper()
        COND["Skin.HasSetting(web_settings)"] = True
        self.assertTrue(h._web_wanted())
        site = h._web_site
        self.assertIsNotNone(site)
        self.assertTrue(h._web_wanted())
        self.assertIs(h._web_site, site)
        COND["Skin.HasSetting(web_settings)"] = False
        self.assertFalse(h._web_wanted())
        self.assertIsNone(h._web_site)
        COND["Skin.HasSetting(web_settings)"] = True
        h._web_wanted()
        self.assertNotEqual(h._web_site.token, site.token, "a new switch on needs a new token")

    def test_kids_and_adult_profiles_never_serve(self):
        """<summary>The guard wins over the switch.</summary>"""
        h = self.helper()
        COND["Skin.HasSetting(web_settings)"] = True
        COND[h.WEB_PROFILE_GUARD] = True
        self.assertFalse(h._web_wanted())
        self.assertIsNone(h._web_site)
        self.assertEqual(BUILTINS, ["Skin.Reset(web_settings)"], "the switch itself goes off")
        COND[h.WEB_PROFILE_GUARD] = False
        self.assertFalse(h._web_wanted(), "the page must not come back by itself when the flag clears")
        self.assertIn("kids_mode_active", h.WEB_PROFILE_GUARD)
        self.assertIn("adult_mode_active", h.WEB_PROFILE_GUARD)

    def test_idle_switches_off_once(self):
        """<summary>Past the idle time the switch is reset once and the page stays off until it reads off.</summary>"""
        h = self.helper()
        COND["Skin.HasSetting(web_settings)"] = True
        h._web_wanted()
        h._web_site.last_used -= web_settings.IDLE_SECS + 1
        self.assertFalse(h._web_wanted())
        self.assertEqual(BUILTINS, ["Skin.Reset(web_settings)"])
        self.assertFalse(h._web_wanted(), "still on while the reset is in flight: must stay off")
        self.assertIsNone(h._web_site)
        self.assertEqual(BUILTINS, ["Skin.Reset(web_settings)"])
        COND["Skin.HasSetting(web_settings)"] = False
        h._web_wanted()
        COND["Skin.HasSetting(web_settings)"] = True
        self.assertTrue(h._web_wanted(), "turned on again by hand, it serves again")

    def test_never_restored_from_a_backup(self):
        """<summary>A settings restore does not switch the page on.</summary>"""
        cls = next(c for c in vars(self.service).values()
                   if isinstance(c, type) and "update_phone_keyboard" in vars(c))
        self.assertIn("web_settings", cls.BACKUP_SKIP_KEYS)

    def test_token_never_stored(self):
        """<summary>The settings token is never written to a skin string or a property by name.</summary>"""
        with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotRegex(text, r'_set_skin_string\("web_settings_token"')
        self.assertNotIn("Skin.String(web_settings_token)", text)


if __name__ == "__main__":
    unittest.main()
