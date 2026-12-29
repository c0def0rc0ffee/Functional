#!/usr/bin/env python3
"""
<summary>
Spec tests for the lists API method table: each path offers only certain
methods, and any other method is refused with a 405 and an Allow header
without changing anything.
</summary>
<remarks>
Written from the behaviour spec alone. No Kodi is needed: the stubs, the
seeding helper and the lists file helpers come from tests/test_lists_api.py,
imported as T. Requests go straight to lists_api.handle so the ApiError
attributes can be read. Exits non zero when a check fails.

Usage:
    python3 tests/test_lists_api_methods_spec.py
</remarks>
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_lists_api as T  # noqa: E402

lists_api = T.lists_api
FAILURES = []
ALL = ("GET", "POST", "PUT", "DELETE")
OFFERED = {"/info": ("GET",), "/schema": ("GET",), "/lists": ("GET", "POST"),
           "/lists/new": ("GET",), "/lists/1": ("GET", "PUT", "DELETE")}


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


def refusal(helper, method, path):
    """
    <summary>Sends one request and captures the ApiError it raises.</summary>
    <param name="helper">The helper from seed.</param>
    <param name="method">The HTTP method.</param>
    <param name="path">The URL path.</param>
    <returns>The ApiError, or None when nothing was raised.</returns>
    """
    try:
        lists_api.handle(helper, method, path, {}, {}, None)
    except lists_api.ApiError as err:
        return err
    return None


def main():
    """
    <summary>Runs every check.</summary>
    <returns>The process exit code.</returns>
    """
    helper = T.seed([{"name": "Old", "items": [], "seq": 1}])
    for path, offered in OFFERED.items():
        allow = ", ".join(offered)
        for method in ALL:
            if method in offered:
                continue
            before = T.on_disk()
            err = refusal(helper, method, path)
            label = "%s %s" % (method, path)
            check(label + " changes nothing on disk", T.on_disk() == before)
            check(label + " is refused with 405", err is not None and err.status == 405,
                  "got %r" % (None if err is None else err.status))
            check(label + " has the code method_not_allowed",
                  err is not None and err.code == "method_not_allowed")
            got = (err.headers or {}).get("Allow") if err is not None else None
            check(label + " lists Allow as %r" % allow, got == allow, "got %r" % (got,))

    before = T.on_disk()
    refusal(helper, "POST", "/schema")
    refusal(helper, "POST", "/lists/1")
    check("refused methods change nothing on disk", T.on_disk() == before)

    status, _body, _h = T.call(helper, "GET", "/schema")
    check("GET /schema still answers 200", status == 200)
    status, _body, _h = T.call(helper, "GET", "/info")
    check("GET /info still answers 200", status == 200)

    print("%d check(s) failed" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(T.PROFILE, ignore_errors=True)
    sys.exit(code)
