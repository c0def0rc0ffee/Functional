#!/usr/bin/env python3
"""
<summary>
Tests for Skin Settings from a browser, sub items 2 and 3 (roadmap item
50): the page, and changes to toggle and cycle rows from it. web_settings.py on its own (the public map, the two Kodi
queries, the state of each row, the accent, the token), the routes on a real
phone keyboard server bound to loopback (tokens, 404 while off, the page's
security policy, no empty token ever opening the keyboard), and the switch
in service.py (on and off, the Kids and Adult guard, the idle switch off,
never restored from a backup). Sub item 3: the builtins each change becomes,
checked against the TV's own onclick in SkinSettings.xml; every refusal
(unknown row, wrong value, greyed, value not offered, Kids or Adult
profile, queue full, main loop silent); the read back; and the service's
ticker that applies the queue. Sub item 4: the text rule, text rows, the
write only Radarr key, Back Up Now, Test Connection and the lists download.
Sub item 5: the export file, the import check, the import job and the two
routes.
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
import threading
import time
import types
import unittest
import xml.etree.ElementTree as ET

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
        """<summary>Unwatched films only and Show when last watched are on while their string is set, as the TV's selected says.</summary>"""
        for rid, key in (("7145", "bg_unwatched"), ("7146", "bg_lastplayed")):
            cond = "!String.IsEmpty(Skin.String(%s))" % key
            self.assertTrue(web_settings.SettingsSite(MAP, fake_rpc({cond: True})).state()["rows"][rid]["on"], rid)
            self.assertFalse(web_settings.SettingsSite(MAP, fake_rpc()).state()["rows"][rid]["on"], rid)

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
        """<summary>The rows left to the TV and the actions never report a value; the Radarr key only whether one is set.</summary>"""
        rows = web_settings.SettingsSite(MAP, fake_rpc()).state()["rows"]
        for rid in ("7400", "7314", "7320"):
            self.assertEqual(set(rows[rid]), {"enabled"}, rid)
        self.assertEqual(rows["7401"], {"enabled": True, "set": False})
        hooks = {"secret_state": lambda: {"radarr_key": True}}
        rows = web_settings.SettingsSite(MAP, fake_rpc(), hooks=hooks).state()["rows"]
        self.assertEqual(rows["7401"], {"enabled": True, "set": True})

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

    def test_page_hides_values_until_the_box_answers(self):
        """
        <summary>Until the first state arrives the rows' values and controls are hidden, so no default reads as the TV's value.</summary>
        <remarks>Page text only: the script is not run here. The live walk checks it in a browser.</remarks>
        """
        page = web_settings.PAGE
        self.assertIn('<div id="list" class="waiting" aria-busy="true"></div>', page)
        self.assertIn("#list.waiting .row:not(.move) .ctl,#list.waiting .row:not(.move) .value{visibility:hidden}", page)
        show = page[page.index(" function show(state){"):]
        show = show[:show.index("\n }\n")]
        self.assertIn("list.classList.remove('waiting')", show)
        self.assertIn("removeAttribute('aria-busy')", show)

    def test_search_hides_empty_headings(self):
        """
        <summary>The find box hides a heading inside a page when no row under it is shown.</summary>
        <remarks>Page text only: the script is not run here.</remarks>
        """
        page = web_settings.PAGE
        find = page[page.index("getElementById('find').addEventListener"):]
        self.assertIn("c.tagName==='H3'", find)
        self.assertIn("h3.hidden=!any", find)

    def test_find_box_and_status_are_pinned(self):
        """
        <summary>The find box, the Pages button and the status line sit in one bar that stays at the top of the screen.</summary>
        <remarks>Page text only: the script is not run here.</remarks>
        """
        page = web_settings.PAGE
        bar = page[page.index('<div class="bar" id="bar">'):page.index('<div class="wrap">')]
        for part in ('<label for="find" class="vh">Find a setting</label>',
                     '<input id="find" type="search" autocomplete="off" placeholder="Find a setting">',
                     '<button id="menu" class="act" type="button" aria-expanded="false" aria-controls="pagesnav">',
                     '<p id="status" role="status" aria-live="polite">', '<p id="found" role="status" aria-live="polite">'):
            self.assertIn(part, bar)
        self.assertIn(".bar{position:sticky;top:0;", page)
        # a jump or a focused control stops below the bar, whose height the script measures
        self.assertIn("html{scroll-padding-top:calc(var(--bar) + 8px)}", page)
        self.assertIn("style.setProperty('--bar'", page)
        self.assertIn('<nav id="pagesnav" aria-label="Settings pages">', page)

    def test_narrow_screen_shows_one_page_and_a_menu(self):
        """
        <summary>Below 760 pixels wide, or 520 high for a phone held sideways, the page list is a menu opened by the Pages button and only the chosen page is shown, except while a search is on.</summary>
        <remarks>Page text only: the script is not run here. The wide layout keeps every page in one column, so the rules sit inside the narrow media block.</remarks>
        """
        page = web_settings.PAGE
        block = "@media (max-width:760px),(max-height:520px){"
        wide, narrow = page[:page.index(block)], page[page.index(block):]
        narrow = narrow[:narrow.index("</style>")]
        for rule in ("#menu{display:block}", "nav{display:none;position:fixed;", "nav.open{display:block}",
                     "#list:not(.finding) section.off{display:none}", "#pages li[hidden]{display:block!important}"):
            self.assertIn(rule, narrow)
        self.assertIn("#menu{display:none;", wide)
        self.assertNotIn("section.off", wide)
        self.assertIn("window.matchMedia('(max-width:760px),(max-height:520px)')", page)
        # the all is well line gives its room to the settings on a small screen, and stays for a screen reader
        self.assertIn("#status.quiet{position:absolute;width:1px;height:1px;", narrow)
        self.assertIn("statusEl.classList.toggle('quiet',text==='Up to date.')", page)
        mark = page[page.index(" function mark(){"):]
        mark = mark[:mark.index("\n }\n")]
        self.assertIn("classList.toggle('finding',finding)", mark)
        self.assertIn("narrow.matches&&!finding&&a.parentNode.dataset.page===cur", mark)
        self.assertIn("setAttribute('aria-current','true')", mark)
        pick = page[page.index(" function pick(key,go){"):]
        pick = pick[:pick.index("\n }\n")]
        self.assertIn("sec.classList.toggle('off',sec.id!=='page-'+key)", pick)
        self.assertIn("head.focus({preventScroll:true}); head.scrollIntoView();", pick)
        self.assertIn("foundEl.textContent='Search cleared.'", pick)
        # the heading keeps the page's focus ring, and a wide screen goes to the page a reload names
        self.assertNotIn("h2:focus{outline:none}", page)
        self.assertIn("if(known&&!narrow.matches){document.getElementById('h-'+want).scrollIntoView();}", page)
        menu = page[page.index(" function menu(open){"):]
        menu = menu[:menu.index("\n }\n")]
        self.assertIn("open=!!open&&narrow.matches", menu)
        self.assertIn("setAttribute('aria-expanded',open?'true':'false')", menu)
        self.assertIn("ev.key==='Escape'", page)
        # every page, Export and import included, goes into the list the same way
        self.assertIn("link(nav,page.key,page.label);", page)
        self.assertIn("link(nav,'move','Export and import');", page)
        # WEB-LISTS: Manage Lists is the third page built by hand
        self.assertIn("link(nav,'managelists','Manage Lists');", page)
        self.assertEqual(page.count("h.tabIndex=-1"), 3)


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

    def test_posts_only_to_set(self):
        """<summary>A POST to any settings path but /settings/set is 404.</summary>"""
        site = web_settings.SettingsSite(MAP, fake_rpc())
        server = self.start(site=site)
        body = json.dumps({"t": site.token, "id": "7104", "value": True}).encode("utf-8")
        for path in ("/settings", "/settings/state", "/settings/map"):
            self.assertEqual(self.get(server, path + "?t=" + site.token, "POST", body,
                                      {"Content-Type": "application/json"})[0], 404, path)


def first_toggle(store="bool", shown=True):
    """
    <summary>The first writable toggle in the shipped map of a given store and sense.</summary>
    <param name="store">"bool" or "string".</param>
    <param name="shown">The row's shown_on_when_set.</param>
    <returns>The row.</returns>
    """
    return next(r for p in MAP["pages"] for r in p["rows"]
                if r["kind"] == "toggle" and r.get("store") == store
                and r.get("shown_on_when_set") == shown and not r.get("enable") and not r.get("off_only"))


class FakeBox:
    """
    <summary>A skin settings store the fake builtins write and the fake JSON-RPC reads.</summary>
    <remarks>Understands Skin.SetBool, Skin.SetString and Skin.Reset, the
    only writes the page makes; every builtin run is kept in .ran.</remarks>
    """

    def __init__(self):
        """<summary>An empty store.</summary>"""
        self.bools, self.strings, self.ran = set(), {}, []
        self.greyed = set()

    def run(self, builtin):
        """
        <summary>Runs one builtin against the store.</summary>
        <param name="builtin">The builtin text.</param>
        """
        self.ran.append(builtin)
        m = re.match(r"^Skin\.(SetBool|SetString|Reset)\(([A-Za-z0-9_]+)(?:,(.*))?\)$", builtin)
        if not m:
            return
        kind, key, value = m.groups()
        if kind == "SetBool":
            self.bools.add(key)
        elif kind == "SetString":
            self.strings[key] = value
        else:
            self.bools.discard(key)
            self.strings.pop(key, None)

    def check(self, cond):
        """
        <summary>Evaluates a condition: false only for those put in .greyed.</summary>
        <param name="cond">The condition text.</param>
        <returns>A bool.</returns>
        """
        return cond not in self.greyed

    def rpc(self, method, params):
        """
        <summary>Answers the two state calls from the store.</summary>
        <param name="method">GetInfoBooleans or GetInfoLabels.</param>
        <param name="params">Its parameters.</param>
        <returns>A JSON-RPC reply dict.</returns>
        """
        if method == "XBMC.GetInfoBooleans":
            out = {}
            for b in params["booleans"]:
                m = re.match(r"^Skin\.HasSetting\((\w+)\)$", b)
                n = re.match(r"^!String\.IsEmpty\(Skin\.String\((\w+)\)\)$", b)
                out[b] = (m.group(1) in self.bools) if m else bool(self.strings.get(n.group(1))) if n \
                    else b not in self.greyed
            return {"result": out}
        return {"result": {l: self.strings.get(l[12:-1], "") if l.startswith("Skin.String(") else ""
                           for l in params["labels"]}}


def tv_onclicks():
    """
    <summary>Every onclick builtin on each control in SkinSettings.xml, by id.</summary>
    <returns>{id: [builtin text]}.</returns>
    """
    tree = ET.parse(os.path.join(SKIN, "xml", "SkinSettings.xml"))
    return {c.get("id"): [(o.text or "").strip() for o in c.findall("onclick")]
            for c in tree.iter("control") if c.get("id")}


class WriteTests(unittest.TestCase):
    """<summary>Sub item 3 in web_settings.py: what a change becomes and when it is refused.</summary>"""

    def site(self, box=None):
        """
        <summary>A site over a fake box.</summary>
        <param name="box">A FakeBox, or None for a fresh one.</param>
        <returns>(site, box).</returns>
        """
        box = box or FakeBox()
        return web_settings.SettingsSite(MAP, box.rpc), box

    def test_every_toggle_and_cycle_is_writable(self):
        """<summary>Every toggle, cycle, text and secret row on the page passes the safe text check.</summary>"""
        rows = [r for p in web_settings.public_map(MAP)["pages"] for r in p["rows"]]
        want = [r["id"] for r in rows if r["kind"] in ("toggle", "cycle", "text", "secret")]
        self.assertGreater(len(want), 100)
        self.assertEqual([r["id"] for r in rows if web_settings.writable(r)], want)

    def test_unsafe_map_text_is_never_writable(self):
        """<summary>A key or value that could end a builtin makes the row unwritable.</summary>"""
        for bad in ("red),Quit(", "a,b", 'a"', "$INFO[x]", "a[b]", "a b"):
            cyc = {"kind": "cycle", "key": "accent_color", "values": [{"value": bad}]}
            self.assertFalse(web_settings.writable(cyc), bad)
            self.assertFalse(web_settings.writable({"kind": "toggle", "key": bad}), bad)
        for kind in ("tv", "action", "hidden"):
            self.assertFalse(web_settings.writable({"kind": kind, "key": "abc"}), kind)
        self.assertFalse(web_settings.writable({"kind": "text", "key": "a,b"}))
        self.assertFalse(web_settings.writable({"kind": "secret", "name": "a)b"}))

    def test_builtins_match_the_tv(self):
        """<summary>Every write a cycle or string toggle makes is one the TV's own row makes.</summary>"""
        clicks = tv_onclicks()
        checked = 0
        for page in web_settings.public_map(MAP)["pages"]:
            for r in page["rows"]:
                if r["kind"] == "cycle":
                    for v in r["values"]:
                        first = web_settings.builtins_for(r, v["value"])[0]
                        self.assertIn(first, clicks[r["id"]], (r["id"], v["value"]))
                        checked += 1
                elif r["kind"] == "toggle" and r.get("store") == "string":
                    for on in (True, False):
                        self.assertIn(web_settings.builtins_for(r, on)[0], clicks[r["id"]], r["id"])
                        checked += 1
                elif r["kind"] == "toggle":
                    self.assertIn("Skin.ToggleSetting(%s)" % r["key"], clicks[r["id"]], r["id"])
                if r["kind"] in ("toggle", "cycle"):
                    # the whole sequence, in the TV's order, with its one write swapped for ToggleSetting
                    tv = clicks[r["id"]]
                    for value in ([True, False] if r["kind"] == "toggle" else [v["value"] for v in r["values"]]):
                        ours = web_settings.builtins_for(r, value)
                        extras = [b for b in ours if not re.match(r"^Skin\.(SetBool|Reset|SetString)\(%s[,)]" % r["key"], b)]
                        write_at = len(extras) if r["kind"] == "toggle" else 0
                        self.assertEqual(ours[:write_at] + ours[write_at + 1:], extras, (r["id"], value))
                        positions = [tv.index(b) for b in extras]
                        self.assertEqual(positions, sorted(positions), (r["id"], value))
                        if extras and r["kind"] == "toggle":
                            self.assertLess(max(positions), tv.index("Skin.ToggleSetting(%s)" % r["key"]), r["id"])
        self.assertGreater(checked, 100)

    def test_string_toggle_sense_matches_selected(self):
        """<summary>Every toggle's sense agrees with its row's selected condition on the TV.</summary>"""
        tree = ET.parse(os.path.join(SKIN, "xml", "SkinSettings.xml"))
        selected = {c.get("id"): (c.findtext("selected") or "").replace(" ", "") for c in tree.iter("control")}
        for page in MAP["pages"]:
            for r in page["rows"]:
                if r["kind"] != "toggle":
                    continue
                on_when_set = {"Skin.HasSetting(%s)" % r["key"]: True, "!Skin.HasSetting(%s)" % r["key"]: False,
                               "!String.IsEmpty(Skin.String(%s))" % r["key"]: True,
                               "String.IsEmpty(Skin.String(%s))" % r["key"]: False}.get(selected[r["id"]])
                self.assertIsNotNone(on_when_set, r["id"])
                self.assertEqual(r["shown_on_when_set"], on_when_set, r["id"])

    def test_toggle_sense_and_side_effects(self):
        """<summary>On and off follow shown_on_when_set; also_on and also_off follow the key.</summary>"""
        plain = first_toggle()
        self.assertEqual(web_settings.builtins_for(plain, True), ["Skin.SetBool(%s)" % plain["key"]])
        self.assertEqual(web_settings.builtins_for(plain, False), ["Skin.Reset(%s)" % plain["key"]])
        inverse = first_toggle(shown=False)
        self.assertEqual(web_settings.builtins_for(inverse, True), ["Skin.Reset(%s)" % inverse["key"]])
        self.assertEqual(web_settings.builtins_for(inverse, False), ["Skin.SetBool(%s)" % inverse["key"]])
        lyrics = row("7407")
        self.assertEqual(web_settings.builtins_for(lyrics, True),
                         ["Skin.SetString(lyrics_command,on)", "Skin.SetBool(music_lyrics)"])
        self.assertEqual(web_settings.builtins_for(lyrics, False),
                         ["Skin.SetString(lyrics_command,off)", "Skin.Reset(music_lyrics)"])
        self.assertEqual(web_settings.builtins_for(row("7145"), True), ["Skin.SetString(bg_unwatched,1)"])
        self.assertEqual(web_settings.builtins_for(row("7145"), False), ["Skin.Reset(bg_unwatched)"])

    def test_cycle_side_effects(self):
        """<summary>A cycle's also runs after the write; an empty value is a reset.</summary>"""
        self.assertEqual(web_settings.builtins_for(row("7302"), "top"),
                         ["Skin.SetString(osd_position,top)", "Skin.SetBool(settings_reload)", "ReloadSkin()"])
        self.assertEqual(web_settings.builtins_for(row("7125"), ""),
                         ["Skin.Reset(bg_genre_type)", "Skin.Reset(bg_genre)"])

    def test_submit_refusals(self):
        """<summary>Anything but a known writable row with a value it takes is refused before it is queued.</summary>"""
        site, _box = self.site()
        tv = next(r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "tv")
        hidden = next(r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "hidden")
        secret = next(r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "secret")
        action = next(r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "action")
        # the secret is unknown here because this site has no hook to store it
        for rid in ("9999", 7300, None, tv["id"], hidden["id"], secret["id"], action["id"]):
            self.assertEqual(site.submit(rid, "red"), (None, "unknown"), rid)
        tog = first_toggle()["id"]
        for value in ("true", 1, None, "on"):
            self.assertEqual(site.submit(tog, value), (None, "value"), value)
        for value in ("Red", "red),Quit()", "red,1", None, True, " red"):
            self.assertEqual(site.submit("7300", value), (None, "value"), value)
        self.assertEqual(site.submit("7346", True), (None, "value"), "the page can never switch itself on")
        self.assertIsNotNone(site.submit("7346", False)[0])

    def test_queue_is_bounded(self):
        """<summary>QUEUE_MAX changes may wait; the next is refused as busy.</summary>"""
        site, _box = self.site()
        tog = first_toggle()["id"]
        for _ in range(web_settings.QUEUE_MAX):
            self.assertIsNotNone(site.submit(tog, True)[0])
        self.assertEqual(site.submit(tog, True), (None, "busy"))

    def test_run_pending_applies_and_checks_on_the_box(self):
        """<summary>Applied in order; greyed, not offered and profile locked changes are refused and run nothing.</summary>"""
        site, box = self.site()
        job, _ = site.submit("7302", "top")
        self.assertEqual(site.run_pending(box.check, box.run), 1)
        self.assertEqual(job.result, "applied")
        self.assertTrue(job.done.is_set())
        self.assertEqual(box.strings.get("osd_position"), "top")

        box.ran.clear()
        greyed = row("7113")
        box.greyed.add(greyed["enable_check"])
        job, _ = site.submit("7113", greyed["values"][0]["value"] if greyed["kind"] == "cycle" else True)
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "greyed")
        self.assertEqual(box.ran, [])

        custom = next(v for v in row("7300")["values"] if v["value"] == "custom")
        box.greyed.add(custom["when"])
        job, _ = site.submit("7300", "custom")
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "value")
        self.assertEqual(box.ran, [])

        job, _ = site.submit("7300", "red")
        site.run_pending(box.check, box.run, blocked=True)
        self.assertEqual(job.result, "blocked")
        self.assertEqual(box.ran, [])

    def test_failed_builtin_still_answers(self):
        """<summary>A builtin that raises leaves its job failed and done, so the handler is not left waiting.</summary>"""
        site, box = self.site()
        job, _ = site.submit("7300", "red")

        def boom(_builtin):
            """<summary>Raises as a broken builtin call would.</summary><param name="_builtin">Ignored.</param>"""
            raise RuntimeError("no")

        with self.assertRaises(RuntimeError):
            site.run_pending(box.check, boom)
        self.assertTrue(job.done.is_set())
        self.assertEqual(job.result, "failed")

    def test_dropped_job_never_runs(self):
        """<summary>A change the handler gave up on is not applied later.</summary>"""
        site, box = self.site()
        job, _ = site.submit("7300", "red")
        self.assertTrue(site.drop(job))
        self.assertEqual(site.run_pending(box.check, box.run), 0)
        self.assertEqual(box.ran, [])
        job, _ = site.submit("7300", "red")
        site.run_pending(box.check, box.run)
        self.assertFalse(site.drop(job), "too late to drop once run")

    def test_offered_values(self):
        """<summary>A cycle with a conditional value reports what may be chosen now.</summary>"""
        site, box = self.site()
        box.strings["accent_custom"] = "FF336699"
        self.assertIn("custom", site.state()["rows"]["7300"]["offered"])
        del box.strings["accent_custom"]
        self.assertNotIn("custom", site.state()["rows"]["7300"]["offered"])
        self.assertNotIn("offered", site.state()["rows"]["7302"])

    def test_nothing_logged(self):
        """<summary>web_settings.py has no way to log a row, a value or an address.</summary>"""
        with open(os.path.join(SKIN, "web_settings.py"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotRegex(text, r"\b(xbmc\.log|_dlog|print|logging)\b")


class SetRouteTests(ServerTests):
    """<summary>POST /settings/set on a real server, with a thread standing in for the main loop.</summary>"""

    def loop(self, site, box, blocked=False):
        """
        <summary>Runs run_pending every 50 ms until the test ends, as the service's ticker does.</summary>
        <param name="site">The SettingsSite.</param>
        <param name="box">The FakeBox.</param>
        <param name="blocked">Passed to run_pending.</param>
        """
        stop = threading.Event()

        def run():
            """<summary>The stand in main loop.</summary>"""
            while not stop.wait(0.05):
                site.run_pending(box.check, box.run, blocked)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        self.addCleanup(stop.set)

    def post(self, server, site, rid, value, token=None, kind="application/json"):
        """
        <summary>Posts one change.</summary>
        <param name="server">The PhoneServer.</param>
        <param name="site">The SettingsSite, for its token.</param>
        <param name="rid">The row id.</param>
        <param name="value">The value.</param>
        <param name="token">The token to send; the site's when None.</param>
        <param name="kind">The Content-Type.</param>
        <returns>(status, decoded body).</returns>
        """
        body = json.dumps({"t": site.token if token is None else token, "id": rid, "value": value})
        status, _h, raw = self.get(server, "/settings/set", "POST", body.encode("utf-8"), {"Content-Type": kind})
        return status, json.loads(raw.decode("utf-8") or "{}")

    def test_off_and_tokens(self):
        """<summary>404 while the page is off; 403 for a wrong or keyboard token; 415 for a form post.</summary>"""
        box = FakeBox()
        site = web_settings.SettingsSite(MAP, box.rpc)
        off = self.start(keyboard_token="kbtoken1234")
        self.assertEqual(self.post(off, site, "7300", "red")[0], 404)
        server = self.start(keyboard_token="kbtoken1234", site=site)
        self.assertEqual(self.post(server, site, "7300", "red", token="kbtoken1234")[0], 403)
        self.assertEqual(self.post(server, site, "7300", "red", token="")[0], 403)
        self.assertEqual(self.post(server, site, "7300", "red", kind="application/x-www-form-urlencoded")[0], 415)
        self.assertEqual(self.post(server, site, "7300", "red", kind="text/plain")[0], 415)
        self.assertEqual(box.ran, [])

    def test_saved_once_read_back(self):
        """<summary>A change is applied by the loop and answered saved with the fresh state.</summary>"""
        box = FakeBox()
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        self.loop(site, box)
        site.last_used -= 100
        status, body = self.post(server, site, "7302", "top")
        self.assertEqual(status, 200)
        self.assertTrue(body["saved"])
        self.assertEqual(body["state"]["rows"]["7302"]["value"], "top")
        self.assertLess(site.idle_for(), 50, "a change counts as use")
        tog = first_toggle(shown=False)
        status, body = self.post(server, site, tog["id"], False)
        self.assertTrue(body["saved"])
        self.assertIn(tog["key"], box.bools)
        self.assertFalse(body["state"]["rows"][tog["id"]]["on"])

    def test_not_confirmed_is_not_saved(self):
        """<summary>When the box does not show the new value, the answer says not saved.</summary>"""
        box = FakeBox()
        box.run = lambda builtin: box.ran.append(builtin)   # runs, but nothing changes
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        self.loop(site, box)
        old = phone_keyboard.SET_READ_WAIT
        phone_keyboard.SET_READ_WAIT = 0.3
        self.addCleanup(setattr, phone_keyboard, "SET_READ_WAIT", old)
        status, body = self.post(server, site, "7302", "top")
        self.assertEqual(status, 200)
        self.assertFalse(body["saved"])

    def test_refusals(self):
        """<summary>Unknown row 404, wrong value 422, greyed and profile locked 409, nothing run for any.</summary>"""
        box = FakeBox()
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        self.loop(site, box)
        action = next(r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "action")
        self.assertEqual(self.post(server, site, action["id"], "x")[0], 404)
        self.assertEqual(self.post(server, site, "7401", "abcdefgh12345678")[0], 404, "no hook, no key")
        self.assertEqual(self.post(server, site, "9999", True)[0], 404)
        self.assertEqual(self.post(server, site, "7300", "red),Quit()")[0], 422)
        self.assertEqual(self.post(server, site, "7346", True)[0], 422)
        box.greyed.add(row("7113")["enable_check"])
        value = row("7113")["values"][0]["value"] if row("7113")["kind"] == "cycle" else True
        self.assertEqual(self.post(server, site, "7113", value), (409, {"error": "greyed"}))
        self.assertEqual(box.ran, [])

    def test_profile_lock(self):
        """<summary>With a Kids or Adult profile active the loop refuses every change.</summary>"""
        box = FakeBox()
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        self.loop(site, box, blocked=True)
        self.assertEqual(self.post(server, site, "7300", "red"), (409, {"error": "blocked"}))
        self.assertEqual(box.ran, [])

    def test_silent_loop_is_503_and_never_applied(self):
        """<summary>With no main loop running, the change times out and is not applied later.</summary>"""
        box = FakeBox()
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        old = phone_keyboard.SET_APPLY_WAIT
        phone_keyboard.SET_APPLY_WAIT = 0.2
        self.addCleanup(setattr, phone_keyboard, "SET_APPLY_WAIT", old)
        self.assertEqual(self.post(server, site, "7300", "red")[0], 503)
        site.run_pending(box.check, box.run)
        self.assertEqual(box.ran, [])

    def test_turning_the_page_off(self):
        """<summary>The page may switch itself off, and is answered at once as closing.</summary>"""
        box = FakeBox()
        box.bools.add("web_settings")
        site = web_settings.SettingsSite(MAP, box.rpc)
        server = self.start(site=site)
        self.loop(site, box)
        self.assertEqual(self.post(server, site, "7346", False), (200, {"saved": True, "closing": True}))
        self.assertNotIn("web_settings", box.bools)

    def test_keyboard_post_unchanged(self):
        """<summary>The keyboard's own POST still answers as it did: 403 with the settings token.</summary>"""
        site = web_settings.SettingsSite(MAP, FakeBox().rpc)
        server = self.start(keyboard_token="kbtoken1234", site=site)
        body = json.dumps({"t": site.token, "text": "hi"}).encode("utf-8")
        self.assertEqual(self.get(server, "/type", "POST", body, {"Content-Type": "application/json"})[0], 403)
        body = json.dumps({"t": "kbtoken1234", "text": "hi"}).encode("utf-8")
        self.assertEqual(self.get(server, "/type", "POST", body, {"Content-Type": "application/json"})[0], 409)


KEY = "abcdef0123456789abcdef0123456789"   # a made up key of Radarr's shape


class Hooks:
    """<summary>Stand ins for service.py's hooks, recording what they were asked.</summary>"""

    def __init__(self):
        """<summary>No key set, Radarr answering, a small lists file, no profile lock.</summary>"""
        self.key, self.locked, self.tests = "", False, 0
        self.lists = b'{"version": 1, "lists": []}'

    def as_dict(self):
        """
        <summary>The hooks dict SettingsSite takes.</summary>
        <returns>The dict.</returns>
        """
        return {"secret_set": self.secret_set, "secret_state": lambda: {"radarr_key": bool(self.key)},
                "radarr_test": self.radarr_test, "export_lists": lambda: self.lists,
                "blocked": lambda: self.locked}

    def secret_set(self, name, value):
        """
        <summary>Stores the key.</summary>
        <param name="name">The secret's name.</param>
        <param name="value">The key.</param>
        <returns>True.</returns>
        """
        assert name == "radarr_key"
        self.key = value
        return True

    def radarr_test(self):
        """
        <summary>Answers as a working Radarr would.</summary>
        <returns>(True, text).</returns>
        """
        self.tests += 1
        return True, "Connected to Radarr 5.0"


class TextAndActionTests(unittest.TestCase):
    """<summary>Sub item 4 in web_settings.py: text rows, the key and the actions, without a server.</summary>"""

    def site(self):
        """
        <summary>A site over a fake box with the stand in hooks.</summary>
        <returns>(site, box, hooks).</returns>
        """
        box, hooks = FakeBox(), Hooks()
        return web_settings.SettingsSite(MAP, box.rpc, hooks=hooks.as_dict()), box, hooks

    def test_text_rule(self):
        """<summary>Letters in any script, digits and TEXT_EXTRA pass; anything that could break a builtin does not.</summary>"""
        for good in ("", "Films", "Rob's Sci-Fi & Co", "Café 2", "Ελληνικά", "a.b:c/d_e@f?g=h&i%j+k",
                     "x" * web_settings.TEXT_MAX):
            self.assertTrue(web_settings.text_ok(good), good)
        for bad in ("a,b", "a(b", "a)b", 'a"b', "$INFO[x]", "a[B]", "a\\b", "a;b", "a{b}", "a<b", "a`b",
                    "a!b", "a#b", "a*b", "a|b", "a\nb", "a\tb", " a", "a ", "x" * (web_settings.TEXT_MAX + 1),
                    None, 5, ["a"], "Quit()", "a\u200bb"):
            self.assertFalse(web_settings.text_ok(bad), repr(bad))

    def test_text_builtins(self):
        """<summary>Text is a SetString on the row's key; empty is a reset.</summary>"""
        r = row("7161")
        self.assertEqual(web_settings.builtins_for(r, "Rob's Films"), ["Skin.SetString(tile1_label,Rob's Films)"])
        self.assertEqual(web_settings.builtins_for(r, ""), ["Skin.Reset(tile1_label)"])
        self.assertEqual(web_settings.builtins_for(row("7401"), KEY), [])

    def test_text_row_written_and_greyed(self):
        """<summary>A text row is written by the loop; a greyed one (7184) is refused and nothing runs.</summary>"""
        site, box, _h = self.site()
        job, _ = site.submit("7161", "Sci-Fi")
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "applied")
        self.assertEqual(box.strings["tile1_label"], "Sci-Fi")
        self.assertTrue(site.matches(site.state(), "7161", "Sci-Fi"))
        self.assertEqual(site.submit("7161", "a,b"), (None, "value"))
        box.ran.clear()
        box.greyed.add(row("7184")["enable_check"] if row("7184").get("enable_check") else row("7184")["enable"])
        job, _ = site.submit("7184", "watchlist")
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "greyed")
        self.assertEqual(box.ran, [])

    def test_secret_is_write_only(self):
        """<summary>The key goes to the hook on the main loop and only "set" ever comes back.</summary>"""
        site, box, hooks = self.site()
        for bad in ("short", KEY + "x" * 40, "abc def0123456789", "abcdef01234567,9", 12345678, None,
                    KEY + "\n", "\n" + KEY):
            self.assertEqual(site.submit("7401", bad), (None, "value"), repr(bad))
        job, _ = site.submit("7401", KEY)
        self.assertEqual(hooks.key, "", "not stored before the main loop runs it")
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "applied")
        self.assertEqual(hooks.key, KEY)
        self.assertEqual(box.ran, [], "no builtin carries the key")
        state = site.state()
        self.assertEqual(state["rows"]["7401"], {"enabled": True, "set": True})
        self.assertNotIn(KEY, json.dumps(state))
        self.assertTrue(site.matches(state, "7401", KEY))

    def test_profile_lock_refuses_key_and_backup(self):
        """<summary>A Kids or Adult profile refuses the key and Back Up Now in the loop, and the handler's actions.</summary>"""
        site, box, hooks = self.site()
        key_job, _ = site.submit("7401", KEY)
        backup, _ = site.submit_action("backup")
        site.run_pending(box.check, box.run, blocked=True)
        self.assertEqual((key_job.result, backup.result), ("blocked", "blocked"))
        self.assertEqual((hooks.key, box.ran), ("", []))
        hooks.locked = True
        self.assertEqual(site.call("radarr_test"), ("blocked", None))
        self.assertEqual(site.call("export_lists"), ("blocked", None))
        self.assertEqual(hooks.tests, 0)

    def test_backup_presses_the_tv_button(self):
        """<summary>Back Up Now runs the TV's own builtin, and only that name is queued.</summary>"""
        site, box, _h = self.site()
        job, _ = site.submit_action("backup")
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "applied")
        tv = tv_onclicks()["7314"]
        self.assertEqual(box.ran, [web_settings.BACKUP_BUILTIN])
        self.assertIn(web_settings.BACKUP_BUILTIN, tv)
        for name in ("restore", "radarr_test", "export_lists", "", None):
            self.assertEqual(site.submit_action(name), (None, "unknown"), name)

    def test_handler_actions(self):
        """<summary>Test Connection and the lists come from the hooks, one at a time; unknown without a hook.</summary>"""
        site, _box, hooks = self.site()
        self.assertEqual(site.call("radarr_test"), (None, (True, "Connected to Radarr 5.0")))
        self.assertEqual(site.call("export_lists"), (None, hooks.lists))
        self.assertEqual(site.call("backup"), ("unknown", None))
        self.assertEqual(site.call("restore"), ("unknown", None))
        site._action_lock.acquire()
        try:
            self.assertEqual(site.call("radarr_test"), ("busy", None))
        finally:
            site._action_lock.release()
        bare = web_settings.SettingsSite(MAP, FakeBox().rpc)
        self.assertEqual(bare.call("radarr_test"), ("unknown", None))
        self.assertEqual(bare.call("export_lists"), ("unknown", None))


class ActionRouteTests(SetRouteTests):
    """<summary>Sub item 4 on a real server: text and the key through /settings/set, the actions and the lists.</summary>"""

    def rig(self):
        """
        <summary>A server with a site, a box, hooks and a stand in main loop.</summary>
        <returns>(server, site, box, hooks).</returns>
        """
        box, hooks = FakeBox(), Hooks()
        site = web_settings.SettingsSite(MAP, box.rpc, hooks=hooks.as_dict())
        server = self.start(site=site)
        self.loop(site, box)
        return server, site, box, hooks

    def action(self, server, site, name, token=None):
        """
        <summary>Posts one action.</summary>
        <param name="server">The PhoneServer.</param>
        <param name="site">The SettingsSite.</param>
        <param name="name">The action's name.</param>
        <param name="token">The token to send; the site's when None.</param>
        <returns>(status, decoded body).</returns>
        """
        body = json.dumps({"t": site.token if token is None else token, "name": name}).encode("utf-8")
        status, _h, raw = self.get(server, "/settings/action", "POST", body, {"Content-Type": "application/json"})
        return status, json.loads(raw.decode("utf-8") or "{}")

    def test_text_saved_and_refused(self):
        """<summary>A text row is saved and read back; bad text is 422 and nothing runs.</summary>"""
        server, site, box, _h = self.rig()
        status, body = self.post(server, site, "7161", "Rob's Sci-Fi & Co")
        self.assertEqual((status, body["saved"]), (200, True))
        self.assertEqual(body["state"]["rows"]["7161"]["value"], "Rob's Sci-Fi & Co")
        box.ran.clear()
        for bad in ("a,b", "Quit()", "$INFO[System.Time]", " padded", "x" * 201):
            self.assertEqual(self.post(server, site, "7161", bad), (422, {"error": "value"}), bad)
        self.assertEqual(box.ran, [])

    def test_key_never_comes_back(self):
        """<summary>The key is saved, the answer says set, and the key is in no reply.</summary>"""
        server, site, _box, hooks = self.rig()
        body = json.dumps({"t": site.token, "id": "7401", "value": KEY}).encode("utf-8")
        status, _h, raw = self.get(server, "/settings/set", "POST", body, {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["saved"])
        self.assertEqual(hooks.key, KEY)
        self.assertNotIn(KEY.encode(), raw)
        state = self.get(server, "/settings/state?t=" + site.token)[2]
        self.assertNotIn(KEY.encode(), state)
        self.assertEqual(self.post(server, site, "7401", "bad key!")[0], 422)

    def test_actions(self):
        """<summary>Back Up Now and Test Connection answer done; anything else 404; a wrong token 403.</summary>"""
        server, site, box, hooks = self.rig()
        self.assertEqual(self.action(server, site, "backup"), (200, {"done": True, "ok": True}))
        self.assertEqual(box.ran, [web_settings.BACKUP_BUILTIN])
        self.assertEqual(self.action(server, site, "radarr_test"),
                         (200, {"done": True, "ok": True, "text": "Connected to Radarr 5.0"}))
        for name in ("restore", "export_lists", "", 5):
            self.assertEqual(self.action(server, site, name)[0], 404, name)
        self.assertEqual(self.action(server, site, "backup", token="wrong")[0], 403)
        hooks.locked = True
        self.assertEqual(self.action(server, site, "radarr_test"), (409, {"error": "blocked"}))

    def test_lists_download(self):
        """<summary>The lists come back as a file to save; refused with a wrong token, in a profile, or with the page off.</summary>"""
        server, site, _box, hooks = self.rig()
        status, headers, body = self.get(server, "/settings/lists?t=" + site.token)
        self.assertEqual((status, body), (200, hooks.lists))
        self.assertIn("attachment", headers["content-disposition"])
        self.assertEqual(self.get(server, "/settings/lists?t=wrong")[0], 403)
        hooks.lists = None
        self.assertEqual(self.get(server, "/settings/lists?t=" + site.token)[0], 503)
        hooks.locked = True
        self.assertEqual(self.get(server, "/settings/lists?t=" + site.token)[0], 409)
        off = self.start()
        self.assertEqual(self.get(off, "/settings/lists?t=" + site.token)[0], 404)

    def test_head_never_runs_the_export(self):
        """<summary>A HEAD of the lists, as a prefetcher sends, is refused without making the file.</summary>"""
        server, site, _box, hooks = self.rig()
        made = []
        hooks.lists = None
        site._hooks["export_lists"] = lambda: made.append(1) or b"{}"
        self.assertEqual(self.get(server, "/settings/lists?t=" + site.token, "HEAD")[0], 405)
        self.assertEqual(made, [])


class TransferTests(unittest.TestCase):
    """<summary>Sub item 5 in web_settings.py: export and import without a server.</summary>"""

    def site(self):
        """
        <summary>A site over a fake box with the stand in hooks.</summary>
        <returns>(site, box, hooks).</returns>
        """
        box, hooks = FakeBox(), Hooks()
        return web_settings.SettingsSite(MAP, box.rpc, hooks=hooks.as_dict()), box, hooks

    def export(self, site):
        """
        <summary>The decoded export.</summary>
        <param name="site">The site.</param>
        <returns>The dict.</returns>
        """
        reason, body = site.export()
        self.assertIsNone(reason)
        return json.loads(body)

    def test_export_holds_exactly_the_page_rows(self):
        """<summary>Every toggle, cycle and text row by key; never the key, the page switch, Kids or Adult, or a TV only row.</summary>"""
        site, box, hooks = self.site()
        hooks.key = KEY
        box.strings["tile1_label"] = "Films"
        doc = self.export(site)
        self.assertEqual((doc["format"], doc["version"]), (web_settings.TRANSFER_FORMAT, web_settings.TRANSFER_VERSION))
        rows = [r for p in web_settings.public_map(MAP)["pages"] for r in p["rows"]]
        want = {r["key"] for r in rows if r["kind"] in ("toggle", "cycle", "text") and not r.get("off_only")}
        self.assertEqual(set(doc["settings"]), want)
        self.assertNotIn("web_settings", doc["settings"])
        self.assertNotIn(KEY, json.dumps(doc))
        for hidden in (r for p in MAP["pages"] for r in p["rows"] if r["kind"] == "hidden"):
            self.assertNotIn(hidden.get("key", "-"), doc["settings"])
        self.assertFalse(any("kids" in k or "adult" in k for k in doc["settings"]))
        self.assertEqual(doc["settings"]["tile1_label"], "Films")
        self.assertIs(doc["settings"][row("7407")["key"]], False)

    def test_export_refused_in_a_profile_or_silent_kodi(self):
        """<summary>A Kids or Adult profile is refused; a silent Kodi is busy.</summary>"""
        site, _box, hooks = self.site()
        hooks.locked = True
        self.assertEqual(site.export(), ("blocked", None))
        silent = web_settings.SettingsSite(MAP, fake_rpc(fail=True))
        self.assertEqual(silent.export(), ("busy", None))

    def test_round_trip(self):
        """<summary>An export, changed on the box and imported back, puts every value back with ReloadSkin last and once.</summary>"""
        site, box, _h = self.site()
        doc = self.export(site)
        box.run("Skin.SetString(osd_position,top)")
        box.run("Skin.SetString(accent_color,teal)")
        box.run("Skin.SetString(tile1_label,Other)")
        box.run("Skin.SetBool(music_lyrics)")
        reason, plan = site.plan_import(doc)
        self.assertIsNone(reason)
        self.assertEqual(sorted(r["id"] for r, _v in plan["changes"]), ["7161", "7300", "7302", "7407"])
        self.assertEqual(plan["skipped"], [])
        box.ran.clear()
        job, _ = site.submit_import(plan["changes"])
        site.run_pending(box.check, box.run)
        self.assertEqual(job.result, "applied")
        self.assertEqual(box.ran.count("ReloadSkin()"), 1)
        self.assertEqual(box.ran[-1], "ReloadSkin()")
        self.assertEqual(self.export(site), doc)

    def test_import_checks_every_entry(self):
        """<summary>Unknown keys and bad values are skipped and never written; matching ones are counted.</summary>"""
        site, box, _h = self.site()
        settings = {"accent_color": "red", "tile1_label": "Rob's Films",
                    "kids_mode_active": True, "adult_mode_active": True, "web_settings": True,
                    "phone_token": "x", "radarr_key": KEY, "nonsense": 1,
                    "osd_position": "middle", "music_lyrics": "true", "tile2_label": "a,b",
                    "tile3_label": "$INFO[System.Time]", row("7104")["key"]: True}
        reason, plan = site.plan_import({"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": settings})
        self.assertIsNone(reason)
        self.assertEqual(sorted(r["key"] for r, _v in plan["changes"]), ["accent_color", "tile1_label"])
        skipped = dict(plan["skipped"])
        for key in ("kids_mode_active", "adult_mode_active", "web_settings", "phone_token", "radarr_key", "nonsense"):
            self.assertEqual(skipped[key], "not on the page", key)
        for key in ("osd_position", "music_lyrics", "tile2_label", "tile3_label"):
            self.assertEqual(skipped[key], "value", key)
        self.assertEqual(plan["unchanged"], 1, "Show Logo already on")
        self.assertEqual(box.ran, [], "checking writes nothing")

    def test_import_refuses_what_is_not_an_export(self):
        """<summary>Anything but an export file of this format and version is refused whole.</summary>"""
        site, _box, hooks = self.site()
        f = web_settings.TRANSFER_FORMAT
        for doc in (None, [], "x", {}, {"format": "other", "version": 1, "settings": {}},
                    {"format": f, "version": 2, "settings": {}}, {"format": f, "version": "1", "settings": {}},
                    {"format": f, "version": 1, "settings": []},
                    {"format": f, "version": 1, "settings": {str(i): 1 for i in range(web_settings.IMPORT_ENTRIES_MAX + 1)}}):
            self.assertEqual(site.plan_import(doc), ("format", None), repr(doc)[:60])
        hooks.locked = True
        self.assertEqual(site.plan_import({"format": f, "version": 1, "settings": {}}), ("blocked", None))

    def test_empty_default_only_for_an_import(self):
        """<summary>An empty accent is a reset to Blue in an import, but not a value the page may send.</summary>"""
        site, box, _h = self.site()
        self.assertEqual(site.submit("7300", ""), (None, "value"))
        box.run("Skin.SetString(accent_color,teal)")
        doc = {"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": {"accent_color": ""}}
        _reason, plan = site.plan_import(doc)
        self.assertEqual([(r["id"], v) for r, v in plan["changes"]], [("7300", "")])
        doc["settings"]["osd_position"] = "nowhere"
        self.assertIn(("osd_position", "value"), site.plan_import(doc)[1]["skipped"])

    def test_same_box_round_trip_with_tv_only_text(self):
        """<summary>A label typed on the TV with a comma comes back as unchanged on the same box, and skipped on another.</summary>"""
        site, box, _h = self.site()
        box.strings["tile2_label"] = "Films, new"
        box.strings["osd_position"] = "oldvalue"
        doc = self.export(site)
        _r, plan = site.plan_import(doc)
        self.assertEqual((plan["changes"], plan["skipped"]), ([], []))
        other, _b, _h2 = self.site()
        _r, plan = other.plan_import(doc)
        self.assertEqual(sorted(k for k, _why in plan["skipped"]), ["osd_position", "tile2_label"])

    def test_custom_accent_needs_a_custom_colour(self):
        """<summary>An import cannot pick a value the page would not offer now (Custom with no custom colour).</summary>"""
        site, box, _h = self.site()
        doc = {"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": {"accent_color": "custom"}}
        self.assertIn(("accent_color", "value"), site.plan_import(doc)[1]["skipped"])
        box.strings["accent_custom"] = "FF336699"
        self.assertEqual([r["id"] for r, _v in site.plan_import(doc)[1]["changes"]], ["7300"])

    def test_import_job_blocked(self):
        """<summary>A Kids or Adult profile refuses a queued import and nothing runs.</summary>"""
        site, box, _h = self.site()
        job, _ = site.submit_import([(row("7300"), "red")])
        site.run_pending(box.check, box.run, blocked=True)
        self.assertEqual((job.result, box.ran), ("blocked", []))


class TransferRouteTests(ActionRouteTests):
    """<summary>Sub item 5 on a real server: GET /settings/export and POST /settings/import.</summary>"""

    def imp(self, server, site, doc, apply, token=None):
        """
        <summary>Posts an import.</summary>
        <param name="server">The PhoneServer.</param>
        <param name="site">The site.</param>
        <param name="doc">The file.</param>
        <param name="apply">The apply flag.</param>
        <param name="token">The token; the site's when None.</param>
        <returns>(status, decoded body).</returns>
        """
        body = json.dumps({"t": site.token if token is None else token, "doc": doc, "apply": apply}).encode("utf-8")
        status, _h, raw = self.get(server, "/settings/import", "POST", body, {"Content-Type": "application/json"})
        return status, json.loads(raw.decode("utf-8") or "{}")

    def test_export_route(self):
        """<summary>The export comes as an attachment; HEAD and a wrong token are refused.</summary>"""
        server, site, _box, hooks = self.rig()
        hooks.key = KEY
        status, headers, body = self.get(server, "/settings/export?t=" + site.token)
        self.assertEqual(status, 200)
        self.assertIn("functional-settings.json", headers["content-disposition"])
        self.assertEqual(json.loads(body)["format"], web_settings.TRANSFER_FORMAT)
        self.assertNotIn(KEY.encode(), body)
        self.assertEqual(self.get(server, "/settings/export?t=" + site.token, "HEAD")[0], 405)
        self.assertEqual(self.get(server, "/settings/export?t=wrong")[0], 403)
        hooks.locked = True
        self.assertEqual(self.get(server, "/settings/export?t=" + site.token)[0], 409)

    def test_check_then_apply(self):
        """<summary>Without apply nothing is written; with it the changes land and are confirmed.</summary>"""
        server, site, box, _h = self.rig()
        doc = json.loads(self.get(server, "/settings/export?t=" + site.token)[2])
        doc["settings"]["accent_color"] = "teal"
        doc["settings"]["tile1_label"] = "Sci-Fi"
        doc["settings"]["kids_mode_active"] = True
        status, body = self.imp(server, site, doc, False)
        self.assertEqual(status, 200)
        self.assertEqual((body["changes"], body["skipped"], body["applied"]), (2, 1, False))
        self.assertEqual(body["skipped_shown"], [{"key": "kids_mode_active", "why": "not on the page"}])
        self.assertEqual(box.ran, [])
        status, body = self.imp(server, site, doc, True)
        self.assertEqual((status, body["applied"], body["confirmed"]), (200, True, 2))
        self.assertEqual((box.strings["accent_color"], box.strings["tile1_label"]), ("teal", "Sci-Fi"))
        self.assertNotIn("kids_mode_active", box.bools)
        status, body = self.imp(server, site, doc, True)
        self.assertEqual((body["changes"], body["applied"]), (0, False), "a second apply has nothing to do")

    def test_import_refusals(self):
        """<summary>Not an export 422, wrong token 403, profile 409, over the size limit 413; nothing runs.</summary>"""
        server, site, box, hooks = self.rig()
        self.assertEqual(self.imp(server, site, {"format": "x"}, True), (422, {"error": "format"}))
        doc = {"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": {"accent_color": "red"}}
        self.assertEqual(self.imp(server, site, doc, True, token="wrong")[0], 403)
        big = dict(doc, pad="x" * (phone_keyboard.IMPORT_BODY_MAX + 10))
        self.assertEqual(self.imp(server, site, big, True)[0], 413)
        hooks.locked = True
        self.assertEqual(self.imp(server, site, doc, True), (409, {"error": "blocked"}))
        self.assertEqual(box.ran, [])

    def test_skipped_keys_are_cut_and_capped(self):
        """<summary>At most IMPORT_SKIPPED_SHOWN skipped keys are named back, each cut to 60 characters.</summary>"""
        server, site, _box, _h = self.rig()
        settings = {("k%03d" % i) + "x" * 100: 1 for i in range(80)}
        doc = {"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": settings}
        status, body = self.imp(server, site, doc, False)
        self.assertEqual((status, body["skipped"]), (200, 80))
        self.assertEqual(len(body["skipped_shown"]), phone_keyboard.IMPORT_SKIPPED_SHOWN)
        self.assertTrue(all(len(s["key"]) <= 60 for s in body["skipped_shown"]))

    def test_skipped_keys_lose_control_characters(self):
        """<summary>New lines and bidi marks in a key from the file are not drawn back.</summary>"""
        server, site, _box, _h = self.rig()
        doc = {"format": web_settings.TRANSFER_FORMAT, "version": 1, "settings": {"ab\ncd\u202eef\u200bgh": 1}}
        status, body = self.imp(server, site, doc, False)
        self.assertEqual((status, body["skipped_shown"][0]["key"]), (200, "abcdefgh"))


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

    def test_ticker_applies_the_queue(self):
        """<summary>apply_web_settings runs queued changes as builtins, and refuses them under a profile.</summary>"""
        h = self.helper()
        COND["Skin.HasSetting(web_settings)"] = True
        h._web_wanted()
        job, _ = h._web_site.submit("7300", "red")
        h.apply_web_settings()
        self.assertEqual(job.result, "applied")
        self.assertEqual(BUILTINS, ["Skin.SetString(accent_color,red)"])
        BUILTINS.clear()
        COND[h.WEB_PROFILE_GUARD] = True
        job, _ = h._web_site.submit("7300", "red")
        h.apply_web_settings()
        self.assertEqual(job.result, "blocked")
        self.assertEqual(BUILTINS, [])

    def test_ticker_is_fast_and_off_is_quiet(self):
        """<summary>The ticker is in the fast list, and does nothing with the page off.</summary>"""
        with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as fh:
            text = fh.read()
        fast = text[text.index("    fast = ("):text.index("    failures = {}")]
        self.assertIn("helper.apply_web_settings,", fast)
        h = self.helper()
        h.apply_web_settings()
        self.assertEqual(BUILTINS, [])

    def test_hooks(self):
        """<summary>The site gets every hook; the key hook writes radarr.json's dict and nothing else.</summary>"""
        h = self.helper()
        hooks = h._web_hooks()
        self.assertEqual(set(hooks), {"secret_set", "secret_state", "radarr_test", "export_lists",
                                      "lists_view", "lists_change", "blocked"})
        h._radarr = {"url": "http://192.0.2.1:7878", "key": "", "dry_run": True}
        saved = []
        h._radarr_save = lambda: saved.append(dict(h._radarr)) or True
        self.assertFalse(hooks["secret_state"]()["radarr_key"])
        self.assertTrue(h._web_secret_set("radarr_key", KEY))
        self.assertEqual(saved[-1]["key"], KEY)
        self.assertTrue(hooks["secret_state"]()["radarr_key"])
        self.assertFalse(h._web_secret_set("other", KEY))
        COND[h.WEB_PROFILE_GUARD] = True
        self.assertTrue(hooks["blocked"]())

    def test_failed_key_save_is_rolled_back(self):
        """<summary>A key radarr.json could not take does not stay in memory.</summary>"""
        h = self.helper()
        h._radarr = {"url": "", "key": "old0key0old0key0", "dry_run": True}
        h._radarr_save = lambda: False
        self.assertFalse(h._web_secret_set("radarr_key", KEY))
        self.assertEqual(h._radarr["key"], "old0key0old0key0")

    def test_export_reads_without_saving(self):
        """<summary>The download reads lists.json as it is and never saves from the server thread.</summary>"""
        import tempfile
        h = self.helper()
        with tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False) as fh:
            fh.write(b'{"version": 1}')
        self.addCleanup(os.unlink, fh.name)
        h._lists_path = lambda: fh.name
        h._lists_io_lock = threading.Lock()
        h._lists_frozen = False
        h._lists_save = lambda: self.fail("saved from the server thread")
        self.assertEqual(h._web_export_lists(), b'{"version": 1}')
        h._lists_frozen = True
        self.assertIsNone(h._web_export_lists())

    def test_bad_key_never_in_the_error(self):
        """<summary>A stored key Python's HTTP client refuses is not repeated in Test Connection's words.</summary>"""
        h = self.helper()
        words = self.service._L
        self.service._L = lambda _sid: "Radarr %s"
        self.addCleanup(setattr, self.service, "_L", words)
        secret = "abc\nsecretpart"
        h._radarr = {"url": "http://192.0.2.1:9", "key": secret, "dry_run": True}
        ok, text = h._radarr_check(1)
        self.assertFalse(ok)
        self.assertNotIn("secretpart", text)

    def test_radarr_check_shares_the_tv_words(self):
        """<summary>Test Connection from the page uses the TV's check, with the shorter wait, and never the key.</summary>"""
        h = self.helper()
        h._radarr = {"url": "http://192.0.2.1:7878", "key": KEY, "dry_run": True}
        asked = []

        def request(cfg, method, path, query=None, timeout=None):
            """<summary>Stands in for Radarr.</summary><returns>A status reply.</returns>"""
            asked.append(timeout)
            return {"version": "5.0"}

        h._radarr_request = request
        words = self.service._L
        # the stubs have no strings: give each one a place for its value
        self.service._L = lambda _sid: "Radarr %s"
        self.addCleanup(setattr, self.service, "_L", words)
        ok, text = h._web_hooks()["radarr_test"]()
        self.assertTrue(ok)
        self.assertEqual(asked, [h.WEB_RADARR_TIMEOUT])
        self.assertNotIn(KEY, text)
        h._radarr = {"url": "", "key": "", "dry_run": True}
        self.assertFalse(h._radarr_check()[0])

    def test_token_never_stored(self):
        """<summary>The settings token is never written to a skin string or a property by name.</summary>"""
        with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotRegex(text, r'_set_skin_string\("web_settings_token"')
        self.assertNotIn("Skin.String(web_settings_token)", text)


if __name__ == "__main__":
    unittest.main()
