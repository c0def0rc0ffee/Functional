"""
<summary>
WEB-SETTINGS (roadmap item 50, sub items 2 and 3): Skin Settings from a
browser. The page, the map it is drawn from, the state of every row, and
changes to toggle and cycle rows, served by the phone keyboard's server
(phone_keyboard.py) under /settings while Settings From a Browser is on.
</summary>
<remarks>
SettingsSite holds one switch on's worth of the page: its token, made fresh
each time the switch goes on and kept only in memory (never in a skin
string, so never in settings.xml, a backup or an export), the map from
settings_map.json with the hidden rows taken out, and the time of the last
request, which service.py reads to switch the page off after IDLE_SECS.

The state of every row is read in two JSON-RPC calls, XBMC.GetInfoBooleans
and XBMC.GetInfoLabels, through the rpc callable service.py passes in, so a
poll is two calls however many rows there are, and the tests can drive it
with no Kodi. Kodi does not evaluate $EXP in those calls, which is why the
map carries enable_check, the condition written out in full.

Writes (sub items 3 and 4) take two steps on two threads. The server's handler
calls submit, which checks the shape of the change against the map and
queues a Job; the handler then waits on the job. service.py's main loop
calls run_pending every tick, which checks the row's enable condition and
any condition on the chosen value on the box, then runs the same builtins
the TV's own onclick would, built only from the map's keys and values,
or for a text row from text held to TEXT_EXTRA. The handler reads the row
back and only then says saved. The Radarr key (a secret row) goes to a
hook service.py passes in and is never read back, only whether one is
set. Of the three actions, Back Up Now is queued like a change; Test
Connection and Export Lists call hooks on the handler's thread, one at a
time, refused in a Kids or Adult profile.

Export and import (sub item 5, Rob's choices 7th December 2026): the export is a
small JSON file of the live value of every toggle, cycle and text row, by
key, read from Kodi; the import takes such a file and checks each entry
exactly as a change by hand would be checked (known row, value from its
list, text held to text_ok). Anything else is skipped and listed, never
written: the Kids and Adult rows, the Radarr key, the rows left to the TV
and the page's own switch are not in the file and are refused if they
appear. The changes go to the main loop as one job.

The page draws every value with textContent, never as HTML, since a tile
label is whatever someone typed on the TV. Nothing here logs a row, a value
or an address.
</remarks>
"""
import json
import queue
import re
import secrets
import threading
import time

# <summary>Seconds with no request before the page switches itself off
# (Rob, 7th December 2026: 30 minutes).</summary>
IDLE_SECS = 30 * 60

# <summary>The kinds of row the page shows a value for.</summary>
VALUE_KINDS = ("toggle", "cycle", "text")

# <summary>The kinds of row the page may change (sub items 3 and 4).</summary>
WRITE_KINDS = ("toggle", "cycle", "text", "secret")

# <summary>Longest text a text row takes from the page.</summary>
TEXT_MAX = 200

# <summary>What a text row takes besides letters and digits (any script):
# the plan's set plus the apostrophe and the hyphen (Rob, 7th December 2026).
# None of these is special to Kodi's builtin parser or label formatting;
# a comma, bracket, quote, dollar, backslash or square bracket would be.</summary>
TEXT_EXTRA = " .:/_@?=&%+'-"

# <summary>A key the page may send for a secret row: letters and digits
# only, as Radarr's API keys are.</summary>
_SECRET_RE = re.compile(r"[A-Za-z0-9]{8,64}")   # used with fullmatch: $ would let a trailing newline through

# <summary>The actions the page may run (Rob, 7th December 2026), by map name.</summary>
ACTIONS = ("backup", "radarr_test", "export_lists")

# <summary>The kinds of row an export carries and an import may set.</summary>
TRANSFER_KINDS = ("toggle", "cycle", "text")

# <summary>What an export file says it is; an import refuses any other.</summary>
TRANSFER_FORMAT = "functional-skin-settings"
TRANSFER_VERSION = 1

# <summary>Most entries an import file may hold, and most skipped keys named back.</summary>
IMPORT_ENTRIES_MAX = 1000

# <summary>The builtin behind Back Up Now, as on the TV (row 7314).</summary>
BACKUP_BUILTIN = "Skin.SetString(settings_command,backup)"

# <summary>Changes that may wait for the main loop at once; more are refused
# as too many rather than queued without end.</summary>
QUEUE_MAX = 4

# <summary>What the TV stores in a string toggle when it turns on
# (SkinSettings.xml rows 7145 and 7146: Skin.SetString(key,1)).</summary>
STRING_ON = "1"

_HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")
# a key or cycle value goes inside a builtin's brackets, so only these:
# a comma, bracket, quote, dollar or square bracket could end the builtin
# or start another, and the map is held to this when it is loaded
_SAFE_KEY = re.compile(r"^[A-Za-z0-9_]+$")
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9_.]*$")


def new_token():
    """
    <summary>A fresh token for the settings page address.</summary>
    <returns>Twenty two URL safe characters: longer than the keyboard's,
    since this page shows every setting on the box.</returns>
    """
    return secrets.token_urlsafe(16)


def public_map(data):
    """
    <summary>The map as the page may see it: hidden rows taken out.</summary>
    <param name="data">The parsed settings_map.json.</param>
    <returns>A new dict with the same pages and only the rows not hidden.</returns>
    """
    pages = []
    for page in data.get("pages", []):
        copy = dict(page)
        copy["rows"] = [r for r in page.get("rows", []) if r.get("kind") != "hidden"]
        pages.append(copy)
    return {"format": data.get("format"), "accents": data.get("accents", {}), "pages": pages}


def queries(data):
    """
    <summary>What to ask Kodi for one poll of every row.</summary>
    <param name="data">The public map.</param>
    <returns>(booleans, labels): the two lists of info strings, each once.</returns>
    """
    booleans, labels = [], ["Skin.String(accent_color)", "Skin.String(accent_custom)",
                            "Window(home).Property(accent_wallpaper)"]
    for page in data["pages"]:
        for row in page["rows"]:
            cond = row.get("enable_check") or row.get("enable")
            if cond:
                booleans.append(cond)
            if row["kind"] == "toggle":
                booleans.append(toggle_condition(row))
            elif row["kind"] in ("cycle", "text"):
                labels.append("Skin.String(%s)" % row["key"])
            if row["kind"] == "cycle":
                booleans.extend(v["when"] for v in row["values"] if v.get("when"))
    return list(dict.fromkeys(booleans)), list(dict.fromkeys(labels))


def toggle_condition(row):
    """
    <summary>The condition that is true while a toggle's key is set.</summary>
    <param name="row">A toggle row from the map.</param>
    <returns>Skin.HasSetting for a bool, a not empty test for a string.</returns>
    """
    if row.get("store") == "string":
        return "!String.IsEmpty(Skin.String(%s))" % row["key"]
    return "Skin.HasSetting(%s)" % row["key"]


def accent(data, labels):
    """
    <summary>The colour the page wears: the user's accent, as near as it can be read.</summary>
    <param name="data">The public map, with its accents table.</param>
    <param name="labels">The GetInfoLabels answer.</param>
    <returns>#RRGGBB.</returns>
    <remarks>A custom or wallpaper accent is a Kodi colour, AARRGGBB; the
    seasonal themes that override the accent on the TV are not followed.</remarks>
    """
    table = data.get("accents", {})
    name = labels.get("Skin.String(accent_color)", "")
    for source in (("custom", "Skin.String(accent_custom)"),
                   ("wallpaper", "Window(home).Property(accent_wallpaper)")):
        if name == source[0] and _HEX8.match(labels.get(source[1], "")):
            return "#" + labels[source[1]][2:].upper()
    return table.get(name) or table.get("", "#1E88E5")


def build_state(data, booleans, labels):
    """
    <summary>Every row's current value and whether it is greyed, from Kodi's two answers.</summary>
    <param name="data">The public map.</param>
    <param name="booleans">The GetInfoBooleans answer, condition to bool.</param>
    <param name="labels">The GetInfoLabels answer, info string to text.</param>
    <returns>{"accent": "#RRGGBB", "rows": {id: {"enabled": bool, and "on" or "value"}}};
    a cycle with a value offered only under a condition also carries
    "offered", the values that may be chosen now.</returns>
    """
    rows = {}
    for page in data["pages"]:
        for row in page["rows"]:
            cond = row.get("enable_check") or row.get("enable")
            entry = {"enabled": bool(booleans.get(cond, False)) if cond else True}
            if row["kind"] == "toggle":
                is_set = bool(booleans.get(toggle_condition(row), False))
                entry["on"] = is_set == row.get("shown_on_when_set", True)
            elif row["kind"] in ("cycle", "text"):
                entry["value"] = labels.get("Skin.String(%s)" % row["key"], "")
            if row["kind"] == "cycle" and any(v.get("when") for v in row["values"]):
                entry["offered"] = [v["value"] for v in row["values"]
                                    if not v.get("when") or booleans.get(v["when"], False)]
            rows[row["id"]] = entry
    return {"accent": accent(data, labels), "rows": rows}


def text_ok(value):
    """
    <summary>Whether text from the page may go into a text row.</summary>
    <param name="value">What the page sent.</param>
    <returns>True for a string of at most TEXT_MAX characters, each a letter
    or digit or in TEXT_EXTRA, with no space at either end (Kodi would trim
    it, and text is refused whole, never trimmed).</returns>
    """
    return (isinstance(value, str) and len(value) <= TEXT_MAX and value == value.strip()
            and all(c.isalnum() or c in TEXT_EXTRA for c in value))


def writable(row):
    """
    <summary>Whether the page may change a row, and the map's text for it is safe to put in a builtin.</summary>
    <param name="row">A row from the public map.</param>
    <returns>True for a toggle, cycle or text row whose key and every value
    pass _SAFE_KEY and _SAFE_VALUE, and for a secret row by name; False for
    anything else, which is then refused as if it were not on the page.</returns>
    """
    if row.get("kind") == "secret":
        return bool(_SAFE_KEY.match(row.get("name") or ""))
    if row.get("kind") not in WRITE_KINDS or not _SAFE_KEY.match(row.get("key") or ""):
        return False
    if row["kind"] == "cycle":
        return all(isinstance(v.get("value"), str) and _SAFE_VALUE.match(v["value"])
                   for v in row.get("values", []))
    return True


def builtins_for(row, value):
    """
    <summary>The builtins that set a row to a value, as the TV's own onclick would.</summary>
    <param name="row">A writable row.</param>
    <param name="value">For a toggle, True for on as the TV shows it; for a
    cycle, one of the row's values; for a text row, text that passed text_ok.</param>
    <returns>A list of builtin strings in the TV's order: for a toggle the
    row's also_on or also_off first, then the write (SkinSettings.xml sets
    the command channel before Skin.ToggleSetting); for a cycle the write,
    then the row's also.</returns>
    <remarks>A toggle shown on when its key is not set (shown_on_when_set
    false) is turned on by resetting the key. also_on follows the key
    becoming set and also_off its reset, as build_settings_map.py reads
    them from the onclick conditions. An empty cycle value is a reset, as
    on the TV, and so is empty text. A secret row has no builtin.</remarks>
    """
    if row["kind"] == "secret":
        return []
    key = row["key"]
    if row["kind"] == "toggle":
        is_set = bool(value) == row.get("shown_on_when_set", True)
        if is_set:
            first = ("Skin.SetString(%s,%s)" % (key, STRING_ON) if row.get("store") == "string"
                     else "Skin.SetBool(%s)" % key)
            return list(row.get("also_on", [])) + [first]
        return list(row.get("also_off", [])) + ["Skin.Reset(%s)" % key]
    first = "Skin.SetString(%s,%s)" % (key, value) if value else "Skin.Reset(%s)" % key
    return [first] + list(row.get("also", []))


def transferable(row):
    """
    <summary>Whether a row goes into an export and may be set by an import.</summary>
    <param name="row">A row from the public map.</param>
    <returns>True for a writable toggle, cycle or text row other than the
    page's own switch.</returns>
    """
    return row.get("kind") in TRANSFER_KINDS and writable(row) and not row.get("off_only")


def value_ok(row, value, default_ok=False):
    """
    <summary>Whether a value is one a row takes, as a change from the page is checked.</summary>
    <param name="row">A writable row.</param>
    <param name="value">The value.</param>
    <param name="default_ok">True for an import: also take an empty value on
    a cycle with an empty_label. A change from the page never needs it.</param>
    <returns>True for a bool on a toggle (not true on the page's own
    switch), a listed value on a cycle, text passing text_ok on a text row.
    With default_ok, an empty value on a cycle with an empty_label is taken
    too: it is how Kodi stores a choice never made (the accent before one
    is picked), so an export carries it, and setting it is a reset to that
    default.</returns>
    """
    if row["kind"] == "toggle":
        return isinstance(value, bool) and not (row.get("off_only") and value)
    if row["kind"] == "text":
        return text_ok(value)
    if row["kind"] == "cycle":
        return isinstance(value, str) and (value in [v["value"] for v in row["values"]]
                                           or (default_ok and value == "" and bool(row.get("empty_label"))))
    return False


def current_value(entry):
    """
    <summary>A row's value in a state entry, as an export writes it.</summary>
    <param name="entry">One row of a state dict.</param>
    <returns>The bool for a toggle, else the text.</returns>
    """
    return entry["on"] if "on" in entry else entry.get("value", "")


def _same(current, value):
    """
    <summary>Whether a value from a file is the one the box holds, type and all.</summary>
    <param name="current">The box's value.</param>
    <param name="value">The file's value.</param>
    <returns>True only for equal values of the same type: 1 is not True,
    so a toggle sent as a number is still checked and skipped.</returns>
    """
    return type(current) is type(value) and current == value


class Job:
    """
    <summary>One change from the page, waiting for the main loop.</summary>
    <remarks>The handler thread waits on done; run_pending sets result to
    "applied" or a refusal and sets done. A job the handler gave up on is
    marked dropped under the site's lock and is never applied.</remarks>
    """

    def __init__(self, row, value):
        """
        <summary>Holds one checked change.</summary>
        <param name="row">The map row.</param>
        <param name="value">The value, already checked against the row.</param>
        """
        self.row = row
        self.value = value
        self.result = None
        self.dropped = False
        self.done = threading.Event()


class SettingsSite:
    """
    <summary>One switch on's worth of the settings page.</summary>
    <remarks>Made by service.py when the switch goes on, handed to the
    PhoneServer, and dropped when the switch goes off. Every request the
    token opens calls touch, and service.py switches the page off once
    idle_for passes IDLE_SECS.</remarks>
    """

    def __init__(self, data, rpc, token=None, clock=time.monotonic, hooks=None):
        """
        <summary>Prepares the page for one map and token.</summary>
        <param name="hooks">service.py's callables, each optional: secret_set
        (name, value) to bool, run on the main loop; secret_state () to
        {name: bool}; radarr_test () to (ok, text); export_lists () to bytes
        or None; lists_view () to the Manage Lists view and lists_change
        (body) to (refusal or None, view), both lists_api's (WEB-LISTS);
        blocked () to bool, true in a Kids or Adult profile. A
        secret row or action whose hook is missing is refused as unknown.</param>
        <param name="data">The parsed settings_map.json.</param>
        <param name="rpc">Callable (method, params) returning the decoded
        JSON-RPC reply, or an empty dict on failure.</param>
        <param name="token">The token, or None for a fresh one.</param>
        <param name="clock">Monotonic clock, for the idle switch off.</param>
        """
        self.token = token or new_token()
        self.data = public_map(data)
        self._map_bytes = json.dumps(self.data, ensure_ascii=False).encode("utf-8")
        self._booleans, self._labels = queries(self.data)
        self._rows = {r["id"]: r for p in self.data["pages"] for r in p["rows"]}
        self._jobs = queue.Queue(QUEUE_MAX)
        self._lock = threading.Lock()
        self._action_lock = threading.Lock()
        self._lists_lock = threading.Lock()   # WEB-LISTS: one list call at a time
        self._hooks = dict(hooks or {})
        self._rpc = rpc
        self._clock = clock
        self.last_used = clock()

    def touch(self):
        """<summary>Notes a request, which holds off the idle switch off.</summary>"""
        self.last_used = self._clock()

    def idle_for(self):
        """
        <summary>Seconds since the switch went on or the last request.</summary>
        <returns>A float.</returns>
        """
        return self._clock() - self.last_used

    def map_bytes(self):
        """
        <summary>The public map as served.</summary>
        <returns>UTF-8 JSON.</returns>
        """
        return self._map_bytes

    def state(self):
        """
        <summary>Reads every row from Kodi.</summary>
        <returns>The state dict from build_state, or None when Kodi did not answer.</returns>
        """
        b = self._rpc("XBMC.GetInfoBooleans", {"booleans": self._booleans}).get("result")
        l = self._rpc("XBMC.GetInfoLabels", {"labels": self._labels}).get("result")
        if not isinstance(b, dict) or not isinstance(l, dict):
            return None
        state = build_state(self.data, b, l)
        known = self._hooks["secret_state"]() if "secret_state" in self._hooks else {}
        for rid, row in self._rows.items():
            if row["kind"] == "secret":
                # whether one is set, never the value
                state["rows"][rid]["set"] = bool(known.get(row["name"]))
        return state

    def submit(self, row_id, value):
        """
        <summary>Checks one change from the page against the map and queues it.</summary>
        <param name="row_id">The row's id, as text.</param>
        <param name="value">For a toggle, true or false (on as the TV shows
        it); for a cycle, a string; for a text row, text; for a secret, the
        new key.</param>
        <returns>(Job, None) once queued, or (None, reason) with reason one of
        "unknown" (no such row, or not one the page may change), "value"
        (not a value this row takes) or "busy" (QUEUE_MAX already waiting).</returns>
        <remarks>Only the shape is checked here. Whether the row is greyed,
        and whether a value offered under a condition is offered now, are
        checked on the box by run_pending, next to the write.</remarks>
        """
        row = self._rows.get(row_id) if isinstance(row_id, str) else None
        if row is None or not writable(row):
            return None, "unknown"
        if row["kind"] == "secret" and "secret_set" not in self._hooks:
            return None, "unknown"
        if row["kind"] == "secret":
            if not isinstance(value, str) or not _SECRET_RE.fullmatch(value):
                return None, "value"
        elif not value_ok(row, value):
            return None, "value"
        return self._queue(Job(row, value))

    def export(self):
        """
        <summary>The live value of every transferable row, as a file to save.</summary>
        <returns>(None, bytes) with the JSON file, or (reason, None) with
        reason "blocked" in a Kids or Adult profile or "busy" when Kodi did
        not answer.</returns>
        """
        if self._hooks.get("blocked", lambda: False)():
            return "blocked", None
        state = self.state()
        if state is None:
            return "busy", None
        settings = {}
        for rid, row in self._rows.items():
            if transferable(row) and rid in state["rows"]:
                settings[row["key"]] = current_value(state["rows"][rid])
        doc = {"format": TRANSFER_FORMAT, "version": TRANSFER_VERSION, "settings": settings}
        return None, json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")

    def plan_import(self, doc):
        """
        <summary>Checks an import file against the map and the box, without writing anything.</summary>
        <param name="doc">The decoded file.</param>
        <returns>(None, plan) with plan a dict: "changes" a list of (row,
        value) that differ from the box, "unchanged" a count, "skipped" a
        list of (key, reason) with reason "not on the page" or "value";
        or (reason, None) with reason "format" for anything that is not an
        export file, "blocked" in a Kids or Adult profile, "busy" when Kodi
        did not answer.</returns>
        """
        if (not isinstance(doc, dict) or doc.get("format") != TRANSFER_FORMAT
                or doc.get("version") != TRANSFER_VERSION or not isinstance(doc.get("settings"), dict)
                or len(doc["settings"]) > IMPORT_ENTRIES_MAX):
            return "format", None
        if self._hooks.get("blocked", lambda: False)():
            return "blocked", None
        state = self.state()
        if state is None:
            return "busy", None
        by_key = {r["key"]: r for r in self._rows.values() if transferable(r)}
        changes, skipped, unchanged = [], [], 0
        for key, value in sorted(doc["settings"].items()):
            row = by_key.get(key)
            if row is None:
                skipped.append((key, "not on the page"))
            elif _same(current_value(state["rows"].get(row["id"], {"value": None})), value):
                # already so: nothing to write, even a value the page could not
                # type (a tile label with a comma typed on the TV), so a file
                # this box exported comes back clean
                unchanged += 1
            elif not value_ok(row, value, default_ok=True):
                skipped.append((key, "value"))
            elif value != "" and value not in state["rows"].get(row["id"], {}).get("offered", [value]):
                # offered only under a condition the box does not meet now (Custom
                # accent with no custom colour), as the page would not offer it
                skipped.append((key, "value"))
            else:
                changes.append((row, value))
        return None, {"changes": changes, "unchanged": unchanged, "skipped": skipped}

    def submit_import(self, changes):
        """
        <summary>Queues an import's changes for the main loop as one job.</summary>
        <param name="changes">The (row, value) list from plan_import.</param>
        <returns>(Job, None), or (None, "busy").</returns>
        <remarks>Rows greyed on the TV are written too, as the TV's own
        Restore writes them: another change in the same file may be the
        one that lifts the grey. The Kids and Adult block still applies.</remarks>
        """
        return self._queue(Job({"kind": "import"}, list(changes)))

    def submit_action(self, name):
        """
        <summary>Queues Back Up Now for the main loop.</summary>
        <param name="name">"backup"; anything else is not queued.</param>
        <returns>(Job, None), or (None, "unknown") or (None, "busy").</returns>
        """
        if name != "backup":
            return None, "unknown"
        return self._queue(Job({"kind": "action", "name": name}, None))

    def _queue(self, job):
        """
        <summary>Puts a checked job on the queue.</summary>
        <param name="job">The Job.</param>
        <returns>(job, None), or (None, "busy") with QUEUE_MAX already waiting.</returns>
        """
        try:
            self._jobs.put_nowait(job)
        except queue.Full:
            return None, "busy"
        return job, None

    def drop(self, job):
        """
        <summary>Gives up on a job the main loop has not reached.</summary>
        <param name="job">A job from submit.</param>
        <returns>True when it was dropped and will never be applied; False
        when it had already been run.</returns>
        """
        with self._lock:
            if job.done.is_set():
                return False
            job.dropped = True
            return True

    def run_pending(self, check, run, blocked=False):
        """
        <summary>Applies every queued change, called from service.py's main loop.</summary>
        <param name="check">Callable (condition) to bool, evaluated on the box.</param>
        <param name="run">Callable (builtin) that runs one builtin.</param>
        <param name="blocked">True while a Kids or Adult profile is active:
        every waiting change is refused.</param>
        <exception cref="Exception">Whatever run raises; that job is left
        "failed" and done, the rest stay queued for the next call.</exception>
        <returns>How many changes were applied.</returns>
        <remarks>A row whose enable condition is false is refused as
        "greyed", a value whose when condition is false as "value", exactly
        as the TV would not let either be picked. Nothing is logged.</remarks>
        """
        applied = 0
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                return applied
            with self._lock:
                if job.dropped:
                    continue
                row = job.row
                if row["kind"] == "import":
                    # "failed" stays if a builtin raises part way: some may have run
                    job.result = "blocked" if blocked else "failed"
                    try:
                        if not blocked:
                            builtins = []
                            for change_row, value in job.value:
                                builtins.extend(builtins_for(change_row, value))
                            # a reload once, after every write, rather than once per row
                            reload_skin = "ReloadSkin()" in builtins
                            for builtin in builtins:
                                if builtin != "ReloadSkin()":
                                    run(builtin)
                            if reload_skin:
                                run("ReloadSkin()")
                            job.result = "applied"
                            applied += len(job.value)
                    finally:
                        job.done.set()
                    continue
                if row["kind"] in ("secret", "action"):
                    job.result = "blocked" if blocked else "failed"
                    try:
                        if not blocked:
                            if row["kind"] == "action":
                                run(BACKUP_BUILTIN)
                                ok = True
                            else:
                                ok = self._hooks["secret_set"](row["name"], job.value)
                            job.result = "applied" if ok else "failed"
                            applied += 1 if ok else 0
                    finally:
                        job.done.set()
                    continue
                cond = row.get("enable_check") or row.get("enable")
                when = ""
                if row["kind"] == "cycle":
                    when = next((v.get("when") or "" for v in row["values"] if v["value"] == job.value), "")
                if blocked:
                    job.result = "blocked"
                elif cond and not check(cond):
                    job.result = "greyed"
                elif when and not check(when):
                    job.result = "value"
                else:
                    job.result = "failed"
                    try:
                        for builtin in builtins_for(row, job.value):
                            run(builtin)
                        job.result = "applied"
                        applied += 1
                    finally:
                        # set even if a builtin raised, so the handler answers at once
                        job.done.set()
                job.done.set()

    def matches(self, state, row_id, value):
        """
        <summary>Whether a read of the box shows a row at the value asked for.</summary>
        <param name="state">A state dict from state(), or None.</param>
        <param name="row_id">The row's id.</param>
        <param name="value">The value submitted.</param>
        <returns>True when the box agrees.</returns>
        """
        entry = (state or {}).get("rows", {}).get(row_id)
        if not entry:
            return False
        if "on" in entry:
            return entry["on"] == value
        if "set" in entry:
            return entry["set"]
        return entry.get("value") == value

    def call(self, name):
        """
        <summary>Runs Test Connection or makes the lists file, on the handler's thread.</summary>
        <param name="name">"radarr_test" or "export_lists".</param>
        <returns>(None, result) with the hook's answer: (ok, text) for the
        test, bytes or None for the lists; or (reason, None) with reason
        "unknown" (no such action or no hook), "blocked" (Kids or Adult
        profile) or "busy" (another one running).</returns>
        <remarks>One at a time: the test can wait on Radarr for seconds,
        and a page must not be able to fill the server's slots with them.</remarks>
        """
        if name not in ("radarr_test", "export_lists") or name not in self._hooks:
            return "unknown", None
        if self._hooks.get("blocked", lambda: False)():
            return "blocked", None
        if not self._action_lock.acquire(blocking=False):
            return "busy", None
        try:
            return None, self._hooks[name]()
        finally:
            self._action_lock.release()

    def lists(self, change=None):
        """
        <summary>WEB-LISTS: reads the lists for Manage Lists, or makes one change to them.</summary>
        <param name="change">None to read; else the parsed body of a change, handed to
        the lists_change hook as it is (lists_api.phone_change checks every field).</param>
        <returns>(None, result) with the hook's answer: the view dict for a read, the
        (refusal, view) pair for a change; or (reason, None) with reason "unknown" (no
        hook), "blocked" (Kids or Adult profile) or "busy" (another list call running).</returns>
        <remarks>Runs on the handler's thread, like call, one at a time under its own
        lock so a list change never waits behind a Radarr test. Reads count as use for
        the idle switch off only through the handler's touch, as the map does.</remarks>
        """
        name = "lists_view" if change is None else "lists_change"
        if name not in self._hooks:
            return "unknown", None
        if self._hooks.get("blocked", lambda: False)():
            return "blocked", None
        if not self._lists_lock.acquire(blocking=False):
            return "busy", None
        try:
            if change is None:
                return None, self._hooks[name]()
            return None, self._hooks[name](change)
        finally:
            self._lists_lock.release()

    def page(self, nonce):
        """
        <summary>The page's HTML for one response.</summary>
        <param name="nonce">The script nonce the response's security policy names.</param>
        <returns>UTF-8 HTML bytes.</returns>
        """
        return (PAGE.replace("@@NONCE@@", nonce)
                .replace("@@TOKEN@@", json.dumps(self.token))).encode("utf-8")


PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Functional: Skin Settings</title>
<style nonce="@@NONCE@@">
:root{--accent:#1E88E5;--bg:#101418;--panel:#181c22;--line:#2c323a;--text:#ECEFF1;--dim:#B0B8C0;--bar:110px;--menutop:110px}
html{scroll-padding-top:calc(var(--bar) + 8px)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,sans-serif}
a{color:var(--text)}
:focus-visible{outline:3px solid var(--text);outline-offset:2px}
.skip{position:absolute;left:-999px;top:0;background:var(--panel);padding:8px 12px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.skip:focus{left:8px;top:8px;z-index:4}
header{padding:16px 20px;border-bottom:4px solid var(--accent)}
h1{font-size:1.35em;margin:0}
#notice{margin:6px 0 0;color:var(--dim)}
.bar{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:2px solid var(--line);padding:10px 20px}
.barrow{display:flex;align-items:center;gap:8px 12px}
.barline{display:flex;flex-wrap:wrap;gap:0 16px;font-size:.9em}
#status{margin:6px 0 0;min-height:1.4em}
#menu{display:none;flex:0 1 auto;max-width:55%;padding:6px 12px;line-height:1.2;text-align:left}
#menu::after{content:'';display:inline-block;margin-left:8px;vertical-align:middle;border:6px solid transparent;border-top-color:currentColor;border-bottom-width:0}
#menu[aria-expanded=true]::after{border-top-width:0;border-bottom:6px solid currentColor}
.wrap{display:flex;align-items:flex-start}
nav{position:sticky;top:var(--bar);flex:0 0 230px;padding:16px 12px;max-height:calc(100vh - var(--bar));overflow:auto}
nav ul{list-style:none;margin:0;padding:0}
nav a{display:block;padding:10px 12px;border-radius:8px;text-decoration:none}
nav a:hover{background:var(--panel)}
main{flex:1;min-width:0;padding:16px 20px 60px}
#find{flex:1 1 9em;min-width:0;max-width:520px;min-height:44px;font:inherit;padding:10px 12px;border-radius:8px;border:2px solid var(--dim);background:var(--panel);color:var(--text)}
#find::placeholder{color:var(--dim);opacity:1}
#found{margin:6px 0 0;color:var(--dim)}
h2{font-size:1.25em;margin:28px 0 4px;padding-bottom:6px;border-bottom:2px solid var(--line)}
h3{font-size:.95em;letter-spacing:.04em;color:var(--dim);margin:18px 0 6px}
.pagehelp{color:var(--dim);margin:4px 0 8px}
.row{background:var(--panel);border-radius:10px;padding:12px 14px;margin:8px 0;border-left:6px solid var(--accent)}
.row .top{display:flex;flex-wrap:wrap;gap:6px 16px;justify-content:space-between}
.name{font-weight:600}
.value{font-weight:600;color:var(--text)}
.help{color:var(--dim);margin:6px 0 0;white-space:pre-line}
.note{color:var(--dim);margin:6px 0 0;font-style:italic}
.row.greyed{border-left-color:var(--dim);border-left-style:dashed}
.greyednote{color:var(--dim);margin:6px 0 0;font-weight:600}
.row.greyed .name,.row.greyed .value{color:var(--dim)}
.ctl{display:flex;align-items:center;gap:10px}
.ctl input[type=checkbox]{width:28px;height:28px;margin:8px;accent-color:var(--accent)}
.ctl select{font:inherit;min-height:44px;padding:8px 10px;border-radius:8px;border:2px solid var(--dim);background:var(--bg);color:var(--text)}
.ctl :disabled{opacity:.6}
.msg{margin:6px 0 0;font-weight:600}
form.ctl{flex-wrap:wrap}
.ctl input[type=text],.ctl input[type=password]{font:inherit;min-height:44px;padding:8px 10px;border-radius:8px;border:2px solid var(--dim);background:var(--bg);color:var(--text);width:16em;max-width:100%}
.ctl button,.act{font:inherit;font-weight:600;min-height:44px;padding:8px 16px;border-radius:8px;border:2px solid var(--text);background:var(--panel);color:var(--text);cursor:pointer}
.msg.bad{color:#FFB4A9}
[hidden]{display:none!important}
.litems{list-style:none;margin:0;padding:0}
.iact{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0}
.iact button:disabled{opacity:.45;cursor:default}
.ctl input.num{width:5em;min-height:44px;font:inherit;padding:8px 10px;border-radius:8px;border:2px solid var(--dim);background:var(--bg);color:var(--text)}
.mover{margin:8px 0 0}
#list.waiting .row:not(.move) .ctl,#list.waiting .row:not(.move) .value{visibility:hidden}
@media (max-width:760px),(max-height:520px){.wrap{display:block}header{padding:12px}.bar{padding:8px 12px}main{padding:0 12px 60px}
#menu{display:block}
#status,#found{margin:4px 0 0;min-height:0}
#status.quiet{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
nav{display:none;position:fixed;z-index:3;top:var(--menutop);left:0;right:0;bottom:0;max-height:none;padding:8px 12px;background:var(--bg)}
nav.open{display:block}
nav a{min-height:44px;border-left:6px solid transparent}
nav a[aria-current]{background:var(--panel);border-left-color:var(--accent);font-weight:600}
#pages li[hidden]{display:block!important}
body.menuopen{overflow:hidden}
#list:not(.finding) section.off{display:none}
h2{margin-top:16px}}
</style></head><body>
<a class="skip" href="#settings">Skip to the settings</a>
<header>
<h1>Skin Settings</h1>
<p id="notice">Shown as they are on the TV right now. Switches and choices change on the TV as soon as you pick them; text changes when you press Save.</p>
<p id="saved" class="vh" role="status" aria-live="polite"></p>
</header>
<div class="bar" id="bar">
<div class="barrow">
<label for="find" class="vh">Find a setting</label>
<input id="find" type="search" autocomplete="off" placeholder="Find a setting">
<button id="menu" class="act" type="button" aria-expanded="false" aria-controls="pagesnav">Pages</button>
</div>
<div class="barline">
<p id="status" role="status" aria-live="polite">Loading.</p>
<p id="found" role="status" aria-live="polite"></p>
</div>
</div>
<div class="wrap">
<nav id="pagesnav" aria-label="Settings pages"><ul id="pages"></ul></nav>
<main id="settings" tabindex="-1">
<div id="list" class="waiting" aria-busy="true"></div>
</main>
</div>
<script nonce="@@NONCE@@">
/** <summary>The settings page: loads the map and the state, builds a row per setting, and sends changes back to the box.</summary>
 *  <remarks>Every value goes in with textContent, never as markup, so a label or a stored value cannot run script.</remarks> */
(function(){
 'use strict';
 var token=@@TOKEN@@, map=null, rows={}, timer=null, dead=false, last=null;
 var statusEl=document.getElementById('status'), savedEl=document.getElementById('saved');
 var cur=null, barEl=document.getElementById('bar'), findEl=document.getElementById('find');
 var menuBtn=document.getElementById('menu'), navEl=document.getElementById('pagesnav');
 var narrow=window.matchMedia('(max-width:760px),(max-height:520px)');
 /** <summary>Builds a settings route address carrying the page's token.</summary>
  *  <param name="path">The route under /settings/, such as state.</param>
  *  <returns>The address to fetch.</returns> */
 function q(path){return '/settings/'+path+'?t='+encodeURIComponent(token);}
 /** <summary>Makes an element with an optional class and text, the text set as text only.</summary>
  *  <param name="tag">The element name.</param>
  *  <param name="cls">The class name, or null for none.</param>
  *  <param name="text">The text, or null for none.</param>
  *  <returns>The new element.</returns> */
 function el(tag,cls,text){var e=document.createElement(tag);if(cls){e.className=cls;}if(text!=null){e.textContent=text;}return e;}
 /** <summary>Shows a line in the status bar, only when it differs, so a screen reader is not told it twice.</summary>
  *  <remarks>The line that says all is well is marked quiet: a small screen keeps it for a screen reader and gives its room to the settings.</remarks>
  *  <param name="text">The line to show.</param> */
 function say(text){if(statusEl.textContent!==text){statusEl.textContent=text;}statusEl.classList.toggle('quiet',text==='Up to date.');}
 /** <summary>Stops the page for good: no more polling, every control greyed, and a line saying why.</summary>
  *  <param name="text">The line to show.</param> */
 function stop(text){dead=true;if(timer){clearTimeout(timer);}say(text);
  Object.keys(rows).forEach(function(id){if(rows[id].ctl){rows[id].ctl.disabled=true;}});
  Array.prototype.forEach.call(document.querySelectorAll('#page-managelists button,#page-managelists input,#page-managelists select'),function(c){c.disabled=true;});}
 /** <summary>Fetches a settings route as JSON.</summary>
  *  <param name="path">The route under /settings/.</param>
  *  <returns>A promise of the parsed body; it rejects with gone when the page has closed.</returns> */
 function get(path){
  return fetch(q(path),{cache:'no-store',credentials:'omit'}).then(function(r){
   if(r.status===403||r.status===404){throw 'gone';}
   if(!r.ok){throw 'busy';}
   return r.json();});
 }
 /** <summary>Finds the label the TV shows for a choice's stored value.</summary>
  *  <param name="row">The setting's row from the map.</param>
  *  <param name="value">The stored value.</param>
  *  <returns>The label, the empty choice's label for an empty value, or the value itself when the map has no label for it.</returns> */
 function cycleLabel(row,value){
  for(var i=0;i<row.values.length;i++){if(row.values[i].value===value){return row.values[i].label;}}
  return value===''&&row.empty_label?row.empty_label:value;
 }
 /** <summary>Tells the style sheet how tall the pinned bar is, so a jump or a focused control never lands underneath it.</summary> */
 function measure(){document.documentElement.style.setProperty('--bar',Math.ceil(barEl.getBoundingClientRect().height)+'px');}
 /** <summary>Tells the style sheet where the pinned bar ends on screen, which is where the open page menu starts.</summary> */
 function place(){document.documentElement.style.setProperty('--menutop',Math.round(barEl.getBoundingClientRect().bottom)+'px');}
 /** <summary>Opens or closes the page menu a narrow screen shows in place of the side list.</summary>
  *  <remarks>Open, it covers the page below the bar and the page behind does not scroll. It never opens on a wide screen, where the list is always in view.</remarks>
  *  <param name="open">True to open it.</param> */
 function menu(open){
  open=!!open&&narrow.matches;
  if(open){place();}
  navEl.classList.toggle('open',open); document.body.classList.toggle('menuopen',open);
  menuBtn.setAttribute('aria-expanded',open?'true':'false');
  if(open){var a=navEl.querySelector('a[aria-current]')||navEl.querySelector('a'); if(a){a.focus();}}
 }
 /** <summary>Marks the page in view in the menu and on its button, and tells the list whether a search is on.</summary>
  *  <remarks>Only a narrow or short screen shows one page at a time, so only there is a page marked as the current one. While a search is on every page with a match is shown, so none is.</remarks> */
 function mark(){
  var finding=!!findEl.value.trim(), label=null;
  document.getElementById('list').classList.toggle('finding',finding);
  Array.prototype.forEach.call(document.querySelectorAll('#pages a'),function(a){
   var on=narrow.matches&&!finding&&a.parentNode.dataset.page===cur;
   if(on){a.setAttribute('aria-current','true');label=a.textContent;}else{a.removeAttribute('aria-current');}
  });
  // the button shows the page's name alone, to fit; its spoken name says what it is as well
  var text=label||'Pages';
  if(menuBtn.textContent!==text){menuBtn.textContent=text;menuBtn.setAttribute('aria-label',label?'Pages, showing '+label:'Pages');}
 }
 /** <summary>Makes one page the page in view: on a narrow screen the others are put away.</summary>
  *  <param name="key">The page's key, move for Export and import.</param>
  *  <param name="go">True when someone chose it: the menu closes, a search on a narrow screen is cleared, and the page's heading is scrolled to and focused.</param> */
 function pick(key,go){
  var head=document.getElementById('h-'+key);
  if(!head){return;}
  cur=key;
  Array.prototype.forEach.call(document.querySelectorAll('#list section'),function(sec){sec.classList.toggle('off',sec.id!=='page-'+key);});
  var foundEl=document.getElementById('found'), cleared=go&&narrow.matches&&!!findEl.value;
  if(cleared){findEl.value='';findEl.dispatchEvent(new Event('input'));foundEl.textContent='Search cleared.';}
  else if(foundEl.textContent==='Search cleared.'){foundEl.textContent='';}
  mark();
  if(!go){return;}
  menu(false);
  history.replaceState(null,'','#page-'+key);
  head.focus({preventScroll:true}); head.scrollIntoView();
 }
 /** <summary>Adds one entry to the page list.</summary>
  *  <param name="nav">The page list.</param>
  *  <param name="key">The page's key.</param>
  *  <param name="label">The page's name.</param> */
 function link(nav,key,label){
  var li=el('li'), a=el('a',null,label); li.dataset.page=key; a.href='#page-'+key; li.appendChild(a); nav.appendChild(li);
  a.addEventListener('click',function(ev){ev.preventDefault();pick(key,true);});
 }
 /** <summary>Builds the page list and one row per setting from the map, with the control each kind of setting needs, then the export and import section.</summary> */
 function build(){
  var nav=document.getElementById('pages'), list=document.getElementById('list');
  map.pages.forEach(function(page){
   link(nav,page.key,page.label);
   var sec=el('section'); sec.id='page-'+page.key; sec.setAttribute('aria-labelledby','h-'+page.key);
   var h=el('h2',null,page.label); h.id='h-'+page.key; h.tabIndex=-1; sec.appendChild(h);
   if(page.help){sec.appendChild(el('p','pagehelp',page.help));}
   var heading=null;
   page.rows.forEach(function(row){
    if(row.heading&&row.heading!==heading){heading=row.heading;sec.appendChild(el('h3',null,heading));}
    var box=el('div','row'), top=el('div','top'), ctl=null, val=el('span','value');
    if(row.kind==='toggle'||row.kind==='cycle'){
     var name=el('label','name',row.label); name.htmlFor='c-'+row.id; top.appendChild(name);
     var wrap=el('span','ctl');
     if(row.kind==='toggle'){
      ctl=el('input'); ctl.type='checkbox'; ctl.setAttribute('role','switch');
      val.setAttribute('aria-hidden','true'); wrap.appendChild(val);
     }else{
      ctl=el('select');
      row.values.forEach(function(v){var o=el('option',null,v.label); o.value=v.value; ctl.appendChild(o);});
     }
     ctl.id='c-'+row.id; wrap.appendChild(ctl); top.appendChild(wrap);
     ctl.addEventListener('change',function(){send(row.id);});
    }else if(row.kind==='text'||row.kind==='secret'){
     var tname=el('label','name',row.label); tname.htmlFor='c-'+row.id; top.appendChild(tname);
     var form=el('form','ctl'); form.noValidate=true;
     if(row.kind==='secret'){val.setAttribute('aria-hidden','true'); form.appendChild(val);}
     ctl=el('input'); ctl.id='c-'+row.id;
     if(row.kind==='secret'){ctl.type='password';ctl.autocomplete='new-password';ctl.placeholder='New key';}
     else{ctl.type='text';ctl.autocomplete='off';ctl.maxLength=200;ctl.setAttribute('spellcheck','false');}
     ctl.addEventListener('input',function(){rows[row.id].dirty=true;});
     form.appendChild(ctl); form.appendChild(el('button',null,'Save'));
     form.addEventListener('submit',function(ev){ev.preventDefault();send(row.id);});
     top.appendChild(form);
    }else if(row.kind==='action'){
     ctl=el('button','act',row.label.replace(/\\u2026$/,'')); ctl.type='button';
     ctl.addEventListener('click',function(){act(row.id);});
     top.appendChild(ctl);
    }else{
     top.appendChild(el('span','name',row.label)); top.appendChild(val);
    }
    box.appendChild(top);
    var msg=el('p','msg'); msg.hidden=true; box.appendChild(msg);
    var greyedNote=el('p','greyednote','Greyed out on the TV: it depends on another setting.'); greyedNote.hidden=true; box.appendChild(greyedNote);
    if(row.help){box.appendChild(el('p','help',row.help));}
    if(row.kind==='tv'){box.appendChild(el('p','note','Change this on the TV: '+row.reason+'.'));}
    else if(row.kind==='secret'){box.appendChild(el('p','note','Write only: the key is never shown here, only whether one is set. Letters and digits.'));}
    else if(row.kind==='text'){box.appendChild(el('p','note','Letters, digits, spaces, apostrophes, hyphens and . : / _ @ ? = & % + only, up to 200. Empty puts back the default.'));}
    box.dataset.find=(row.label+' '+(row.help||'')+' '+(row.heading||'')+' '+page.label).toLowerCase();
    rows[row.id]={row:row,box:box,val:val,ctl:ctl,msg:msg,greyed:greyedNote,busy:false};
    sec.appendChild(box);
   });
   list.appendChild(sec);
  });
  buildLists(nav,list);
  buildMove(nav,list);
  // a reload keeps the page that was in view; anything else starts on the first
  var want=location.hash.indexOf('#page-')===0?location.hash.slice(6):'';
  var known=!!document.getElementById('h-'+want);
  pick(known?want:map.pages[0].key,false);
  if(known&&!narrow.matches){document.getElementById('h-'+want).scrollIntoView();}
 }
 /** <summary>Posts a JSON body with the token to a settings route.</summary>
  *  <param name="path">The route.</param>
  *  <param name="body">The fields to send; the token is added.</param>
  *  <returns>A promise of an object with the status code and the parsed body.</returns> */
 function post(path,body){
  return fetch(path,{method:'POST',cache:'no-store',credentials:'omit',headers:{'Content-Type':'application/json'},
   body:JSON.stringify(Object.assign({t:token},body))}).then(function(res){
   return res.json().catch(function(){return {};}).then(function(b){return {code:res.status,body:b};});});
 }
 /** <summary>Fetches a file route and saves the reply on this device under the given name.</summary>
  *  <param name="path">The route under /settings/.</param>
  *  <param name="name">The file name to save as.</param>
  *  <returns>A promise of an object with the status code and, on a refusal, the parsed body.</returns> */
 function download(path,name){
  return fetch(q(path),{cache:'no-store',credentials:'omit'}).then(function(res){
   if(!res.ok){return res.json().catch(function(){return {};}).then(function(b){return {code:res.status,body:b};});}
   return res.blob().then(function(blob){
    var a=el('a'); a.href=URL.createObjectURL(blob); a.download=name; document.body.appendChild(a); a.click();
    setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},1000);
    return {code:200,body:{ok:true}};
   });
  });
 }
 /** <summary>WEB-LISTS: builds the Manage Lists section, where the lists already on the TV are renamed, set up and put in order.</summary>
  *  <remarks>Adding items and removing a whole list stay on the TV. The lists are read when the page opens, after every change and on Read Again, never polled:
  *  every change carries the version it was made against, so one made on the TV meanwhile is refused and the lists read again rather than overwritten.</remarks>
  *  <param name="nav">The page list to add the section's entry to.</param>
  *  <param name="list">The element the sections go in.</param> */
 function buildLists(nav,list){
  link(nav,'managelists','Manage Lists');
  var sec=el('section'); sec.id='page-managelists'; sec.setAttribute('aria-labelledby','h-managelists');
  var h=el('h2',null,'Manage Lists'); h.id='h-managelists'; h.tabIndex=-1; sec.appendChild(h);
  sec.appendChild(el('p','pagehelp','Rename, set up and put in order the lists already on the TV. Adding items and removing a whole list are done on the TV.'));
  var r={row:{label:'Lists',kind:'move'},msg:el('p','msg'),busy:false}; r.msg.hidden=true;
  var view=null, selId=null, body=el('div'); body.id='listsbody';
  var head=el('div','row move');
  var again=el('button','act','Read again'); again.type='button';
  var t1=el('div','top'); t1.appendChild(again); head.appendChild(t1);
  var newForm=el('form','ctl'); newForm.noValidate=true;
  var newLab=el('label','name','New list'); newLab.htmlFor='newlist';
  var newName=el('input'); newName.type='text'; newName.id='newlist'; newName.maxLength=100; newName.autocomplete='off';
  newForm.appendChild(newName); newForm.appendChild(el('button',null,'Make'));
  var t2=el('div','top'); t2.appendChild(newLab); t2.appendChild(newForm); head.appendChild(t2);
  var sortLab=el('label','name','Keep lists in order'); sortLab.htmlFor='listsort';
  var sortSel=el('select'); sortSel.id='listsort'; var sw=el('span','ctl'); sw.appendChild(sortSel);
  var t3=el('div','top'); t3.appendChild(sortLab); t3.appendChild(sw); head.appendChild(t3);
  var pickLab=el('label','name','List'); pickLab.htmlFor='listpick';
  var pickSel=el('select'); pickSel.id='listpick'; var pw=el('span','ctl'); pw.appendChild(pickSel);
  var t4=el('div','top'); t4.appendChild(pickLab); t4.appendChild(pw); head.appendChild(t4);
  head.appendChild(r.msg);
  sec.appendChild(head); sec.appendChild(body); list.appendChild(sec);
  var LWHY={blocked:WHY.blocked,busy:WHY.busy,unknown:'Manage Lists is not offered by this version of the skin'};
  /** <summary>Stops the page when a reply says its code no longer works.</summary>
   *  <param name="a">The reply, with its status code and body.</param>
   *  <returns>True when the page has closed.</returns> */
  function closed(a){if(a.code===403||(a.code===404&&a.body.error!=='unknown')){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');return true;}return false;}
  /** <summary>The chosen list in the view, or null.</summary>
   *  <returns>The list.</returns> */
  function chosen(){
   if(!view){return null;}
   for(var i=0;i<view.lists.length;i++){if(view.lists[i].id===selId){return view.lists[i];}}
   return null;
  }
  /** <summary>Makes a small button for an item and names it for a screen reader with the item's title.</summary>
   *  <param name="text">The button's text.</param>
   *  <param name="spoken">Its full spoken name.</param>
   *  <param name="focus">The key used to put focus back on it after the lists are drawn again.</param>
   *  <returns>The button.</returns> */
  function small(text,spoken,focus){var b=el('button','act',text); b.type='button'; b.setAttribute('aria-label',spoken); b.dataset.focus=focus; return b;}
  /** <summary>Draws the lists from a view: the order, the chooser, and the chosen list's settings and items.</summary>
   *  <param name="v">The view from the box.</param>
   *  <param name="focus">The data-focus key of the control to focus afterwards, or null.</param> */
  function render(v,focus){
   view=v;
   while(sortSel.firstChild){sortSel.removeChild(sortSel.firstChild);}
   v.sorts.forEach(function(s){var o=el('option',null,s.label); o.value=s.value; sortSel.appendChild(o);});
   sortSel.value=v.sort;
   while(pickSel.firstChild){pickSel.removeChild(pickSel.firstChild);}
   if(!chosen()){selId=v.lists.length?v.lists[0].id:null;}
   v.lists.forEach(function(l){var o=el('option',null,l.name+' ('+l.items.length+')'); o.value=String(l.id); pickSel.appendChild(o);});
   pickSel.disabled=!v.lists.length;
   if(selId!==null){pickSel.value=String(selId);}
   while(body.firstChild){body.removeChild(body.firstChild);}
   var l=chosen();
   if(!l){body.appendChild(el('p','pagehelp','There are no lists yet. Make one above, then add items to it on the TV.'));return;}
   var set=el('div','row move');
   var rf=el('form','ctl'); rf.noValidate=true;
   var rl=el('label','name','Name'); rl.htmlFor='listname';
   var rn=el('input'); rn.type='text'; rn.id='listname'; rn.maxLength=100; rn.autocomplete='off'; rn.value=l.name; rn.dataset.focus='name';
   rf.appendChild(rn); rf.appendChild(el('button',null,'Rename'));
   rf.addEventListener('submit',function(ev){ev.preventDefault();var typed=rn.value.trim();change({op:'rename',id:l.id,name:typed},'name','Renamed.',function(){var n=document.getElementById('listname');if(n){n.value=typed;}});});
   var a1=el('div','top'); a1.appendChild(rl); a1.appendChild(rf); set.appendChild(a1);
   [['autoremove','Remove Watched'],['times','Show Finish Times']].forEach(function(p){
    var lab=el('label','name',p[1]); lab.htmlFor='sw-'+p[0];
    var cb=el('input'); cb.type='checkbox'; cb.setAttribute('role','switch'); cb.id='sw-'+p[0]; cb.checked=!!l[p[0]]; cb.dataset.focus='sw-'+p[0];
    cb.addEventListener('change',function(){change({op:'switch',id:l.id,which:p[0],on:cb.checked},'sw-'+p[0],p[1]+(cb.checked?' is now on.':' is now off.'));});
    var w=el('span','ctl'); w.appendChild(cb);
    var tp=el('div','top'); tp.appendChild(lab); tp.appendChild(w); set.appendChild(tp);
   });
   var ff=el('form','ctl'); ff.noValidate=true;
   var fl=el('span','name','Port by Time length'); fl.id='filllab';
   var fh=el('input'); fh.type='number'; fh.min='0'; fh.max='23'; fh.value=String(Math.floor(l.fill/60)); fh.setAttribute('aria-label','Hours'); fh.className='num'; fh.dataset.focus='fill';
   var fm=el('input'); fm.type='number'; fm.min='0'; fm.max='59'; fm.value=String(l.fill%60); fm.setAttribute('aria-label','Minutes'); fm.className='num';
   ff.setAttribute('aria-labelledby','filllab');
   ff.appendChild(fh); ff.appendChild(el('span',null,'h')); ff.appendChild(fm); ff.appendChild(el('span',null,'m')); ff.appendChild(el('button',null,'Save'));
   ff.addEventListener('submit',function(ev){ev.preventDefault();
    var hh=parseInt(fh.value,10), mm=parseInt(fm.value,10);
    if(isNaN(hh)){hh=0;} if(isNaN(mm)){mm=0;}
    var total=hh*60+mm;
    if(hh<0||hh>23||mm<0||mm>59||total<1){note(r,'Not saved: Port by Time takes 1 minute to 23 hours 59 minutes.',true);return;}
    change({op:'fill',id:l.id,minutes:total},'fill','Port by Time length saved.');});
   var a3=el('div','top'); a3.appendChild(fl); a3.appendChild(ff); set.appendChild(a3);
   if(l.radarr){set.appendChild(el('p','note','Remove from Radarr acts on this list. That is chosen on the TV.'));}
   body.appendChild(set);
   var ih=el('h3',null,l.items.length===1?'1 item':l.items.length+' items'); body.appendChild(ih);
   if(!l.items.length){body.appendChild(el('p','pagehelp','Nothing on this list yet. Items are added on the TV.'));}
   var ol=el('ol','litems'), others=v.lists.filter(function(o){return o.id!==l.id;});
   l.items.forEach(function(it,i){
    var li=el('li','row move'), t=el('div');
    t.appendChild(el('span','name',it.label)); if(it.sub){t.appendChild(el('p','help',it.sub));}
    li.appendChild(t);
    var bar=el('div','iact');
    var up=small('Up','Move '+it.label+' up','up:'+i), dn=small('Down','Move '+it.label+' down','down:'+i);
    var rm=small('Remove','Remove '+it.label+' from '+l.name,'rm:'+i), mv=small('Move to…','Move '+it.label+' to another list','mv:'+i);
    up.disabled=i===0; dn.disabled=i===l.items.length-1; mv.disabled=!others.length;
    up.addEventListener('click',function(){change({op:'item_up',id:l.id,index:i,key:it.key},'up:'+Math.max(i-1,0),it.label+' moved up.');});
    dn.addEventListener('click',function(){change({op:'item_down',id:l.id,index:i,key:it.key},'down:'+Math.min(i+1,l.items.length-1),it.label+' moved down.');});
    rm.addEventListener('click',function(){
     if(!window.confirm('Remove '+it.label+' from '+l.name+'?')){return;}
     change({op:'item_remove',id:l.id,index:i,key:it.key},l.items.length>1?'mv:'+Math.min(i,l.items.length-2):'name',it.label+' removed from '+l.name+'.');});
    mv.addEventListener('click',function(){
     var open=li.querySelector('.mover'); if(open){open.remove();mv.setAttribute('aria-expanded','false');return;}
     var mf=el('form','ctl mover'); mf.noValidate=true;
     var ml=el('label','name','Move '+it.label+' to'); ml.htmlFor='moveto-'+i;
     var ms=el('select'); ms.id='moveto-'+i;
     others.forEach(function(o){var op=el('option',null,o.name); op.value=String(o.id); ms.appendChild(op);});
     var mb=el('button',null,'Move'); mb.setAttribute('aria-label','Move '+it.label);
     mf.appendChild(ml); mf.appendChild(ms); mf.appendChild(mb);
     mf.addEventListener('submit',function(ev){ev.preventDefault();
      var target=parseInt(ms.value,10), name=ms.options[ms.selectedIndex].textContent;
      change({op:'item_to',id:l.id,index:i,key:it.key,target:target},l.items.length>1?'mv:'+Math.min(i,l.items.length-2):'name',it.label+' moved to '+name+'.');});
     li.appendChild(mf); mv.setAttribute('aria-expanded','true'); ms.focus();
    });
    mv.setAttribute('aria-expanded','false');
    bar.appendChild(up); bar.appendChild(dn); bar.appendChild(mv); bar.appendChild(rm);
    li.appendChild(bar); ol.appendChild(li);
   });
   body.appendChild(ol);
   if(focus){var f=sec.querySelector('[data-focus="'+focus+'"]'); if(f&&!f.disabled){f.focus();}else if(focus.indexOf('up:')===0||focus.indexOf('down:')===0){var g=sec.querySelector('[data-focus="'+(focus.indexOf('up:')===0?'down:':'up:')+focus.split(':')[1]+'"]');if(g){g.focus();}}}
  }
  /** <summary>Reads the lists from the box and draws them.</summary>
   *  <param name="text">The line to show once read, or null to leave the line as it is.</param> */
  function load(text){
   if(dead||r.busy){return;}
   r.busy=true;
   fetch(q('listview'),{cache:'no-store',credentials:'omit'}).then(function(res){
    return res.json().catch(function(){return {};}).then(function(b){return {code:res.status,body:b};});
   }).then(function(a){
    r.busy=false; if(closed(a)){return;}
    if(a.code!==200){note(r,'Lists not read: '+(LWHY[a.body.error]||WHY.busy)+'.',true);return;}
    render(a.body,null); if(text){note(r,text,false);}
   },function(){r.busy=false;note(r,'Lists not read: could not reach the TV.',true);});
  }
  /** <summary>Sends one change with the version it was made against, then draws the lists the box sends back, saved or not.</summary>
   *  <param name="ch">The change: op and its fields.</param>
   *  <param name="focus">The data-focus key to focus once drawn again.</param>
   *  <param name="okText">The line to show when it is saved.</param>
   *  <param name="keepName">Optional: called after a refusal is drawn, to put back what was typed (keepName for a rename).</param> */
  function change(ch,focus,okText,keepName){
   if(dead||!view){return;}
   if(r.busy){note(r,'Still saving the last change. Try again in a moment.',true);return;}
   r.busy=true; note(r,'Saving.',false);
   ch.version=view.version;
   post('/settings/listop',ch).then(function(a){
    r.busy=false; if(closed(a)){return;}
    if(a.code!==200){note(r,'Not saved: '+(LWHY[a.body.error]||WHY.busy)+'.',true);return;}
    // focus goes back to the same control saved or not, so a keyboard user is never sent to the top
    if(a.body.view){render(a.body.view,focus);}
    if(a.body.saved){note(r,'Saved: '+okText,false);}
    else{if(keepName){keepName();}note(r,'Not saved: '+(a.body.message||WHY.busy),true);}
   },function(){r.busy=false;note(r,'Not saved: could not reach the TV.',true);});
  }
  again.addEventListener('click',function(){load('Lists read again from the TV.');});
  newForm.addEventListener('submit',function(ev){ev.preventDefault();
   var name=newName.value.trim();
   if(!name){note(r,'Not made: give the list a name.',true);return;}
   change({op:'new',name:name},null,name+' made. Add items to it on the TV.');
   newName.value='';
  });
  sortSel.addEventListener('change',function(){change({op:'sort',mode:sortSel.value},null,'Lists kept in this order: '+sortSel.options[sortSel.selectedIndex].textContent+'.');});
  pickSel.addEventListener('change',function(){selId=parseInt(pickSel.value,10);note(r,'',false);render(view,null);});
  load(null);
 }
 var SKIP_WHY={'not on the page':'not changed from this page','value':'a value this setting does not take'};
 /** <summary>Builds the Export and import section: the export button, the file chooser, the summary of what an import would change and its Apply button.</summary>
  *  <param name="nav">The page list to add the section's entry to.</param>
  *  <param name="list">The element the sections go in.</param> */
 function buildMove(nav,list){
  link(nav,'move','Export and import');
  var sec=el('section'); sec.id='page-move'; sec.setAttribute('aria-labelledby','h-move');
  var h=el('h2',null,'Export and import'); h.id='h-move'; h.tabIndex=-1; sec.appendChild(h);
  sec.appendChild(el('p','pagehelp','Save every setting this page can change as a file, then load it on this box or another. The Radarr key, Kids and Adult, and the settings changed only on the TV are never in the file.'));
  // class move: the search neither hides it nor counts it as a setting
  var box=el('div','row move'), r={row:{label:'Import',kind:'move'},msg:el('p','msg'),busy:false}, doc=null, seq=0;
  r.msg.hidden=true;
  var exp=el('button','act','Export settings'); exp.type='button';
  var lab=el('label','name','Settings file to import'); lab.htmlFor='importfile';
  var file=el('input'); file.type='file'; file.id='importfile'; file.accept='.json,application/json';
  var apply=el('button','act','Apply'); apply.type='button'; apply.hidden=true;
  var skipped=el('ul','help'); skipped.hidden=true;
  var top=el('div','top'); top.appendChild(exp); box.appendChild(top);
  var top2=el('div','top'); var w=el('span','ctl'); w.appendChild(file); top2.appendChild(lab); top2.appendChild(w); box.appendChild(top2);
  box.appendChild(apply); box.appendChild(r.msg); box.appendChild(skipped);
  sec.appendChild(box); list.appendChild(sec);
  /** <summary>Turns a refusal code from the box into words for the page.</summary>
   *  <param name="e">The error code.</param>
   *  <returns>The reason, in words.</returns> */
  function why(e){return WHY[e]||(e==='format'?'it is not a settings file exported from this page':e==='too long'?'the file is too large to be a settings file':WHY.busy);}
  /** <summary>Stops the page when a reply says its code no longer works.</summary>
   *  <param name="a">The reply, with its status code and body.</param>
   *  <returns>True when the page has closed.</returns> */
  function closed(a){if(a.code===403||(a.code===404&&a.body.error!=='unknown')){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');return true;}return false;}
  exp.addEventListener('click',function(){
   if(dead||r.busy){return;}
   r.busy=true; note(r,'Working.',false);
   download('export','functional-settings.json').then(function(a){
    r.busy=false; if(closed(a)){return;}
    if(a.code===200){note(r,'Settings saved as functional-settings.json on this device.',false);}
    else{note(r,'Not exported: '+why(a.body.error)+'.',true);}
   },function(){r.busy=false;note(r,'Not exported: could not reach the TV.',true);});
  });
  /** <summary>Puts what an import would do into words: what changes, what already matches, what is skipped.</summary>
   *  <param name="b">The dry run's reply body.</param>
   *  <returns>The summary line.</returns> */
  function summary(b){
   var parts=[b.changes===1?'1 setting would change':b.changes+' settings would change',
    b.unchanged===1?'1 already matches':b.unchanged+' already match'];
   if(b.skipped){parts.push((b.skipped===1?'1 is skipped':b.skipped+' are skipped')+', listed below');}
   return parts.join(', ')+'.';
  }
  /** <summary>Lists the settings an import would skip and why.</summary>
   *  <param name="b">The dry run's reply body.</param> */
  function listSkipped(b){
   while(skipped.firstChild){skipped.removeChild(skipped.firstChild);}
   (b.skipped_shown||[]).forEach(function(s){skipped.appendChild(el('li',null,s.key+': '+(SKIP_WHY[s.why]||s.why)));});
   if(b.skipped>(b.skipped_shown||[]).length){skipped.appendChild(el('li',null,'and '+(b.skipped-b.skipped_shown.length)+' more'));}
   skipped.hidden=!b.skipped;
  }
  file.addEventListener('change',function(){
   apply.hidden=true; doc=null; skipped.hidden=true;
   var f=file.files&&file.files[0], mine=++seq;
   if(!f||dead){return;}
   if(f.size>120*1024){note(r,'Not checked: that file is too large to be a settings file.',true);return;}
   r.busy=true; note(r,'Checking the file.',false);
   f.text().then(function(text){
    if(mine!==seq){return;}
    var parsed=null;
    try{parsed=JSON.parse(text);}catch(e){parsed=null;}
    if(!parsed||typeof parsed!=='object'){r.busy=false;note(r,'Not checked: '+why('format')+'.',true);return;}
    return post('/settings/import',{doc:parsed,apply:false}).then(function(a){
     // a later file chosen meanwhile wins: this answer is for one no longer chosen
     if(mine!==seq){return;}
     r.busy=false; if(closed(a)){return;}
     doc=parsed;
     if(a.code!==200){doc=null;note(r,'Not checked: '+why(a.body.error)+'.',true);return;}
     listSkipped(a.body);
     note(r,summary(a.body)+(a.body.changes?' Nothing has changed yet.':''),false);
     if(a.body.changes){apply.textContent=a.body.changes===1?'Apply 1 change':'Apply '+a.body.changes+' changes';apply.hidden=false;}
    });
   }).catch(function(){r.busy=false;note(r,'Not checked: could not read the file or reach the TV.',true);});
  });
  apply.addEventListener('click',function(){
   if(!doc||dead||r.busy){return;}
   r.busy=true; note(r,'Applying.',false);
   post('/settings/import',{doc:doc,apply:true}).then(function(a){
    r.busy=false; if(closed(a)){return;}
    if(a.code!==200){note(r,'Not applied: '+why(a.body.error)+'.',true);return;}
    apply.hidden=true; doc=null; file.value='';
    if(a.body.state){show(a.body.state);}
    if(!a.body.applied){note(r,'Nothing to apply: '+summary(a.body),false);return;}
    var all=a.body.complete!==false&&a.body.confirmed===a.body.changes;
    note(r,(all?'Applied: ':'Applied, but the TV shows only ')+a.body.confirmed+' of '+a.body.changes+' changes'+(all?'.':' so far. Check them on the TV.'),!all);
   },function(){r.busy=false;note(r,'Not applied: could not reach the TV.',true);});
  });
 }
 /** <summary>Puts a setting's current value into the words the TV would show.</summary>
  *  <param name="r">The row.</param>
  *  <param name="s">The setting's state from the box.</param>
  *  <returns>The value in words.</returns> */
 function valueText(r,s){
  if(r.row.kind==='toggle'){return s.on?'On':'Off';}
  if(r.row.kind==='cycle'){return cycleLabel(r.row,s.value||'')||'(none)';}
  if(r.row.kind==='text'){return s.value?s.value:'(empty)';}
  if(r.row.kind==='secret'){return s.set?'Set':'Not set';}
  return '';
 }
 /** <summary>Brings one row up to date with the box: its value, its control unless it is being edited, and whether it is greyed or hidden.</summary>
  *  <param name="r">The row.</param>
  *  <param name="s">The setting's state from the box.</param> */
 function showRow(r,s){
  var text=valueText(r,s);
  if(r.val.textContent!==text){r.val.textContent=text;}
  var greyed=s.enabled===false;
  r.box.classList.toggle('greyed',greyed);
  r.greyed.hidden=!greyed;
  if(!r.ctl||r.busy||r.row.kind==='action'){return;}
  r.ctl.disabled=greyed;
  if(r.row.kind==='secret'){return;}
  if(r.row.kind==='text'){
   // never overwrite what someone is typing
   if(document.activeElement!==r.ctl&&!r.dirty&&r.ctl.value!==(s.value||'')){r.ctl.value=s.value||'';}
   return;
  }
  if(r.row.kind==='toggle'){
   r.ctl.checked=!!s.on;
   if(r.row.off_only){r.ctl.disabled=greyed||!s.on;}
  }else{
   var v=s.value||'', known=r.row.values.some(function(x){return x.value===v;});
   if(!known&&(v!==''||r.row.empty_label)){
    // nothing stored reads as the row's default, which is also a listed value (accent: Blue);
    // a stored value the list lacks but whose label it has (an old "12" for columns) reads as that one
    var want=v===''?r.row.empty_label:v;
    var same=r.row.values.filter(function(x){return x.label===want;})[0];
    if(same){v=same.value;known=true;}
   }
   if(!known){var o=r.ctl.querySelector('option[data-odd]');if(!o){o=el('option');o.dataset.odd='1';r.ctl.insertBefore(o,r.ctl.firstChild);}o.value=v;o.textContent=text;}
   else{var odd=r.ctl.querySelector('option[data-odd]');if(odd){odd.remove();}}
   Array.prototype.forEach.call(r.ctl.options,function(o){o.disabled=!!(s.offered&&!o.dataset.odd&&s.offered.indexOf(o.value)<0);});
   if(r.ctl.value!==v){r.ctl.value=v;}
  }
 }
 /** <summary>Brings the whole page up to date with a state from the box, the accent colour included.</summary>
  *  <param name="state">The state from /settings/state.</param> */
 function show(state){
  last=state;
  var list=document.getElementById('list');
  if(list.classList.contains('waiting')){list.classList.remove('waiting');list.removeAttribute('aria-busy');}
  document.documentElement.style.setProperty('--accent',state.accent);
  Object.keys(rows).forEach(function(id){showRow(rows[id],state.rows[id]||{});});
 }
 /** <summary>Shows a line under a row and in the page's saved status.</summary>
  *  <param name="r">The row.</param>
  *  <param name="text">The line, empty to clear it.</param>
  *  <param name="bad">True when it reports a refusal.</param> */
 function note(r,text,bad){
  r.msg.textContent=text; r.msg.hidden=!text; r.msg.classList.toggle('bad',!!bad);
  savedEl.textContent=text;
 }
 var WHY={greyed:'it is greyed out on the TV right now',blocked:'a Kids or Adult profile is in use on the TV',
  value:'that choice is not available right now',unknown:'it cannot be changed from here',busy:'the TV was busy, try again'};
 var TEXT_OK=/^[\\p{L}\\p{N} .:\\/_@?=&%+'-]*$/u;
 /** <summary>Sends a row's new value to the box, checking text first as the box will, and reports what the box read back.</summary>
  *  <param name="id">The setting's id.</param> */
 function send(id){
  var r=rows[id], value=r.row.kind==='toggle'?r.ctl.checked:r.ctl.value;
  if(dead){return;}
  if(r.row.kind==='text'){
   value=value.trim(); r.ctl.value=value;
   if(value.length>200||!TEXT_OK.test(value)){note(r,'Not saved: '+r.row.label+' takes only letters, digits, spaces, apostrophes, hyphens and . : / _ @ ? = & % +.',true);return;}
  }
  if(r.row.kind==='secret'&&!/^[A-Za-z0-9]{8,64}$/.test(value)){note(r,'Not saved: the key is 8 to 64 letters and digits.',true);return;}
  if(r.busy){note(r,'Still saving the last change. Try again in a moment.',true);return;}
  // left enabled while saving, so focus stays on it; a second change waits
  r.busy=true; note(r,'Saving.',false);
  fetch('/settings/set',{method:'POST',cache:'no-store',credentials:'omit',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({t:token,id:id,value:value})}).then(function(res){
   return res.json().catch(function(){return {};}).then(function(body){return {code:res.status,body:body};});
  }).then(function(a){
   r.busy=false;
   // only a saved change clears what was typed; a refusal keeps it to correct
   if(a.code===200&&a.body.saved){if(r.row.kind==='secret'){r.ctl.value='';}r.dirty=false;}
   if(a.code===200&&a.body.closing){note(r,'Settings From a Browser is now off.',false);stop('This page is now off. Turn Settings From a Browser on again on the TV and use the new code.');return;}
   if(a.code===403||(a.code===404&&a.body.error!=='unknown')){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');return;}
   if(a.body.state){show(a.body.state);}else if(last){showRow(r,last.rows[id]||{});}
   if(a.code===200&&a.body.saved&&r.row.kind==='secret'){note(r,'Saved: a new '+r.row.label+' is set.',false);}
   else if(a.code===200&&a.body.saved){note(r,'Saved: '+r.row.label+' is now '+valueText(r,(a.body.state.rows||{})[id]||{})+'.',false);}
   else if(a.code===200){note(r,'Sent, but the TV has not shown '+r.row.label+' as changed yet. Check it on the TV.',true);}
   else if(a.body.error==='value'&&r.row.kind==='text'){note(r,'Not saved: '+r.row.label+' takes only letters, digits, spaces, apostrophes, hyphens and . : / _ @ ? = & % +, up to 200.',true);}
   else if(a.body.error==='value'&&r.row.kind==='secret'){note(r,'Not saved: the key is 8 to 64 letters and digits.',true);}
   else{note(r,'Not saved: '+r.row.label+' did not change, because '+(WHY[a.body.error]||WHY.busy)+'.',true);}
  },function(){
   r.busy=false; if(last){showRow(r,last.rows[id]||{});}
   note(r,'Not saved: could not reach the TV.',true);
  });
 }
 /** <summary>Finishes an action button's request and says how it went.</summary>
  *  <param name="r">The action's row.</param>
  *  <param name="a">The reply, with its status code and body.</param>
  *  <param name="okText">The line to show when it worked.</param> */
 function settle(r,a,okText){
  r.busy=false;
  if(a.code===403||(a.code===404&&a.body.error!=='unknown')){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');return;}
  if(a.code===200){note(r,okText(a.body),a.body.ok===false);return;}
  note(r,'Not done: '+(WHY[a.body.error]||WHY.busy)+'.',true);
 }
 /** <summary>Runs one of the actions (Back Up Now, Test Connection, Export Lists) from its button.</summary>
  *  <param name="id">The action's id.</param> */
 function act(id){
  var r=rows[id];
  if(dead){return;}
  if(r.busy){note(r,'Still working on the last one. Try again in a moment.',true);return;}
  r.busy=true; note(r,'Working.',false);
  var failed=function(){r.busy=false;note(r,'Not done: could not reach the TV.',true);};
  var wrap=function(res){return res.json().catch(function(){return {};}).then(function(body){return {code:res.status,body:body};});};
  if(r.row.name==='export_lists'){
   fetch(q('lists'),{cache:'no-store',credentials:'omit'}).then(function(res){
    if(!res.ok){return wrap(res);}
    return res.blob().then(function(blob){
     var a=el('a'); a.href=URL.createObjectURL(blob); a.download='lists.json'; document.body.appendChild(a); a.click();
     setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},1000);
     return {code:200,body:{ok:true}};
    });
   }).then(function(a){settle(r,a,function(){return 'Lists saved as lists.json on this device. Import it from the Lists page on another box.';});},failed);
   return;
  }
  fetch('/settings/action',{method:'POST',cache:'no-store',credentials:'omit',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({t:token,name:r.row.name})}).then(wrap).then(function(a){
   settle(r,a,function(body){return r.row.name==='backup'?'Back Up Now pressed: the TV says when the copy is made.':(body.text||'');});
  },failed);
 }
 /** <summary>Reads the state every few seconds while the page is in view, and slower while it is hidden.</summary> */
 function poll(){
  if(dead){return;}
  if(document.visibilityState==='hidden'){timer=setTimeout(poll,2000);return;}
  get('state').then(function(state){show(state);say('Up to date.');timer=setTimeout(poll,2000);},
   function(e){if(e==='gone'){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');}
    else{say('Could not reach the TV. Trying again.');timer=setTimeout(poll,4000);}});
 }
 /** <summary>Shows only the rows that hold every word typed in the find box, with their pages, and says how many are shown.</summary>
  *  <remarks>A heading inside a page is hidden too when none of the rows under it, up to the next heading, are shown.
  *  A search looks through every page, on a narrow screen too, and the list is brought back up under the pinned bar when it has scrolled behind it.</remarks> */
 document.getElementById('find').addEventListener('input',function(){
  var words=this.value.toLowerCase().split(/\\s+/).filter(Boolean);
  Object.keys(rows).forEach(function(id){
   var b=rows[id].box;
   b.hidden=!words.every(function(w){return b.dataset.find.indexOf(w)>=0;});
  });
  var shown=0;
  document.querySelectorAll('#list section').forEach(function(sec){
   var h3=null, any=false;
   Array.prototype.forEach.call(sec.children,function(c){
    if(c.tagName==='H3'){if(h3){h3.hidden=!any;}h3=c;any=false;}
    else if(c.classList.contains('row')&&!c.hidden){any=true;}
   });
   if(h3){h3.hidden=!any;}
   var n=sec.querySelectorAll('.row:not(.move):not([hidden])').length; shown+=n;
   sec.hidden=words.length>0&&n===0;
   var li=document.querySelector('#pages li[data-page="'+sec.id.slice(5)+'"]'); if(li){li.hidden=sec.hidden;}
  });
  mark();
  var listEl=document.getElementById('list');
  if(listEl.getBoundingClientRect().top<barEl.getBoundingClientRect().bottom){listEl.scrollIntoView();}
  document.getElementById('found').textContent=!words.length?'':(shown===0?'No settings match. Try another word, or clear the box.':(shown===1?'1 setting shown.':shown+' settings shown.'));
 });
 menuBtn.addEventListener('click',function(){menu(!navEl.classList.contains('open'));});
 // Escape closes the menu and hands focus back to its button
 document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&navEl.classList.contains('open')){menu(false);menuBtn.focus();}});
 // focus moving out of the open menu, other than to its button, closes it, so nothing behind it takes focus unseen
 navEl.addEventListener('focusout',function(ev){
  if(navEl.classList.contains('open')&&ev.relatedTarget&&ev.relatedTarget!==menuBtn&&!navEl.contains(ev.relatedTarget)){menu(false);}
 });
 window.addEventListener('scroll',function(){if(navEl.classList.contains('open')){place();}},{passive:true});
 // a page address typed or followed by hand is honoured as a choice from the menu is
 window.addEventListener('hashchange',function(){
  var key=location.hash.indexOf('#page-')===0?location.hash.slice(6):'';
  if(key&&key!==cur){pick(key,true);}
 });
 /** <summary>Follows the screen between narrow and wide: the menu closes, the current page mark is put right, and a wide screen is scrolled to the page that was in view.</summary> */
 function turned(){menu(false);mark();measure();if(!narrow.matches&&cur){document.getElementById('h-'+cur).scrollIntoView();}}
 if(narrow.addEventListener){narrow.addEventListener('change',turned);}else{narrow.addListener(turned);}
 if(window.ResizeObserver){new ResizeObserver(measure).observe(barEl);}else{window.addEventListener('resize',measure);}
 measure();
 get('map').then(function(m){map=m;build();poll();},
  function(e){stop(e==='gone'?'This page has closed. Turn Settings From a Browser on again on the TV and use the new code.':'Could not reach the TV.');});
})();
</script>
</body></html>
"""
