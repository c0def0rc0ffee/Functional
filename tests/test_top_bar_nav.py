#!/usr/bin/env python3
"""
<summary>
Tests for TOP-BAR-NAV (04/12/2026): with the corner bar on the top edge above
the menu and a background caption's Add button on the top edge too, the bar
must be reachable. Before the fix the menu's Up went to the caption first and
the caption's Up and Down both led back to the menu, so the bar could never
take focus and its Settings button was out of reach.
</summary>
<remarks>
No Kodi is needed. The condition reader and the navigation helper come from
tests/test_home_widgets.py: the first onup or ondown whose condition is true
wins, and Control.IsVisible holds for the ids the test lists as visible.
Exits non zero when a check fails.

Usage:
    python3 tests/test_top_bar_nav.py
</remarks>
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_home_widgets as H  # noqa: E402  (installs the Kodi stubs and the condition reader)

FAILURES = []
CHECKS = []
BAR_ID = {"tl": "9110", "tc": "9120", "tr": "9100", "bl": "9110", "bc": "9120", "br": "9100"}
CAPS = ("9300", "9301")


def check(cond, what):
    """
    <summary>Records one check and its result, printing it when it fails.</summary>
    <param name="cond">True when the check passes.</param>
    <param name="what">What was being checked.</param>
    """
    CHECKS.append(bool(cond))
    if not cond:
        FAILURES.append(what)
        print("FAIL: " + what)


def env_for(position, menu, cap, focus=(), widgets=False):
    """
    <summary>The Home state for one layout.</summary>
    <param name="position">corner_bar_position: tl, tc, tr, bl, bc or br.</param>
    <param name="menu">menu_position: empty, top or bottom.</param>
    <param name="cap">The visible top caption button id.</param>
    <param name="focus">Ids holding focus.</param>
    <param name="widgets">True with a Home row set up, which forces the menu to the top.</param>
    <returns>An environment the condition reader accepts.</returns>
    """
    strings = {"corner_bar_position": position, "menu_position": menu,
               "widget1": "recent_movies" if widgets else "", "widget2": "", "widget3": ""}
    return H.Env(strings=strings, visible={BAR_ID[position], cap}, focus=set(focus))


def find_controls():
    """
    <summary>The menu row, the corner bar and the caption row from Includes_Home.xml.</summary>
    <returns>(menus, bars, captions), each a list of control elements.</returns>
    """
    inc = H.parse("Includes_Home.xml")
    menus = [c for c in inc.iter("control") if c.get("type") == "grouplist"
             and any((u.text or "").strip() == "9300" for u in c.findall("onup"))
             and any((d.text or "").strip() == "9100" for d in c.findall("ondown"))]
    bars = [c for c in inc.iter("control") if c.get("id") == "$PARAM[id_bar]"]
    caps = [c for c in inc.iter("control") if any("Control.HasFocus(9300)" in (d.get("condition") or "")
                                                     for d in c.findall("ondown"))]
    return menus, bars, caps


def test_top_bar_reachable():
    """
    <summary>A top bar above the menu: menu Up reaches the bar, a top caption's
    Down reaches the bar, and the bar's Up reaches the caption.</summary>
    """
    menus, bars, caps = find_controls()
    check(len(menus) >= 1, "the menu row should be found")
    check(len(bars) == 1, "the corner bar should be found once, got %d" % len(bars))
    check(len(caps) == 1, "the caption row should go down to the bar, got %d rows" % len(caps))
    for position in ("tl", "tc", "tr"):
        for menu in ("", "bottom"):
            for cap in CAPS:
                where = "bar %s, menu %r, caption %s" % (position, menu, cap)
                bar = BAR_ID[position]
                env = env_for(position, menu, cap)
                for m in menus:
                    got = H.first_target(m, "onup", env)
                    check(got == bar, "menu up should reach the bar %s, got %r, %s" % (bar, got, where))
                for b in bars:
                    got = H.first_target(b, "onup", env)
                    check(got == cap, "bar up should reach the caption %s, got %r, %s" % (cap, got, where))
                fenv = env_for(position, menu, cap, focus=(cap,))
                for c in caps:
                    got = H.first_target(c, "ondown", fenv)
                    check(got == bar, "caption down should reach the bar %s, got %r, %s" % (bar, got, where))


def test_other_layouts_unchanged():
    """
    <summary>Where the bar is not above the menu (at the bottom, or under a top
    menu) a top caption is still the menu's Up and goes back down to the menu.</summary>
    """
    menus, _bars, caps = find_controls()
    layouts = [("br", "", False), ("bc", "", False), ("tc", "top", False), ("tl", "", True)]
    for position, menu, widgets in layouts:
        for cap in CAPS:
            where = "bar %s, menu %r, rows %s, caption %s" % (position, menu, widgets, cap)
            env = env_for(position, menu, cap, widgets=widgets)
            for m in menus:
                got = H.first_target(m, "onup", env)
                check(got == cap, "menu up should reach the caption %s, got %r, %s" % (cap, got, where))
            fenv = env_for(position, menu, cap, focus=(cap,), widgets=widgets)
            for c in caps:
                got = H.first_target(c, "ondown", fenv)
                check(got == "9000", "caption down should reach the menu, got %r, %s" % (got, where))


def main():
    """<summary>Runs every test and exits non zero on a failure.</summary>"""
    for fn in (test_top_bar_reachable, test_other_layouts_unchanged):
        try:
            fn()
        except Exception as exc:  # a crash is a finding, reported rather than hidden
            check(False, "%s raised %s: %s" % (fn.__name__, type(exc).__name__, exc))
    print("test_top_bar_nav: %d of %d checks passed" % (sum(CHECKS), len(CHECKS)))
    if FAILURES:
        print("test_top_bar_nav: %d check(s) failed" % len(FAILURES))
        sys.exit(1)
    print("test_top_bar_nav: all checks passed")


if __name__ == "__main__":
    main()
