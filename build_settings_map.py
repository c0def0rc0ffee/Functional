#!/usr/bin/env python3
"""
<summary>
Makes the settings map for Skin Settings from a browser (roadmap item 50,
sub item 1): one JSON file, skin.functional/settings_map.json, describing
every row of the Skin Settings window in the TV's order, page by page, with
its label, help text, the condition that greys it, and what the browser page
may do with it. Read by the helper when it serves the page (sub item 2) and
used to check every change the page asks for before it is applied (sub item
3), so the browser never builds a Kodi builtin of its own.
</summary>
<remarks>
Everything comes from the skin's own files, so the page cannot drift from
the TV: SkinSettings.xml for the pages, headings and rows, strings.po for
the words, Includes_SettingsHelp.xml for the help, the label variables in
Includes.xml for what each value of a cycle is called, and
Includes_SettingsPreview.xml for the preview pictures.

Each row gets one kind, worked out from what OK does on the TV:

- toggle: Skin.ToggleSetting(key), or the Skin.SetString(key,1) and
  Skin.Reset(key) pair, with any command the TV fires beside it recorded
  as also_on and also_off.
- cycle: a chain of Skin.SetString(key,value) and Skin.Reset(key) clicks
  on one key. Values in the order the chain first names them, each with
  its label; a value the TV offers only under a condition on something
  else carries that condition as when. Unconditional extra builtins the TV
  runs on every click are kept as also.
- text: Skin.SetString(key) with no value, which opens Kodi's keyboard.
- action: one of the agreed actions in ACTIONS (Rob, 7th December 2026).
- secret: the Radarr key, write only.
- tv: shown on the page greyed, with the reason, and never written.
- hidden: not on the page at all (the Kids and Adult mode rows, and two
  controls that are not settings).

A row whose shape is none of these and that is not named in TV_ONLY,
HIDDEN, ACTIONS or SECRETS stops the build: a new row is not done until it
is in the map. tests/test_settings_map.py runs the same checks and fails
when the shipped file is out of date.

Kodi 21.3 returned an empty string for a $VAR[...] label asked for through
JSON-RPC (XBMC.GetInfoLabels, 7th December 2026), so value labels are worked out
here from the variables rather than read live on the box.

Usage:
    python3 build_settings_map.py           write the map
    python3 build_settings_map.py --check   compare with the shipped map, exit 1 if stale
</remarks>
"""

import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
SKIN = os.path.join(HERE, "skin.functional")
XML = os.path.join(SKIN, "xml")
STRINGS = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
OUT = os.path.join(SKIN, "settings_map.json")

# <summary>Format of the map file; raised when a field changes meaning.</summary>
MAP_FORMAT = 1

# <summary>The only actions the page offers, agreed by Rob 7th December 2026:
# Back Up Now, Export Lists and Test Connection. Everything else that runs
# something stays on the TV.</summary>
ACTIONS = {"7314": "backup", "7236": "export_lists", "7404": "radarr_test"}

# <summary>Write only rows: the page may set a new value and never reads
# the current one back (Rob, 7th December 2026).</summary>
SECRETS = {"7401": "radarr_key"}

# <summary>Not on the page at all, with the reason. The Kids and Adult rows
# are kept off so a browser on the house network is never a way round the
# profile lock (plan section 4).</summary>
HIDDEN = {
    "7343": "Kids mode: never from a browser",
    "7344": "Adult mode: never from a browser",
    "7345": "Kids and Adult setup: never from a browser",
    "7321": "focus relay after the colour picker, not a setting",
    "7900": "the About strip, not a setting",
}

# <summary>Shown greyed on the page with the reason, never written from it.
# Rows that need one of the TV's own dialogs, that run something other than
# the agreed actions, that the helper keeps outside the skin's strings, or
# that only make sense on the TV.</summary>
TV_ONLY = {
    "7340": "changing the port would cut off the page itself",
    "7320": "uses the TV's colour picker",
    "7311": "uses the TV's folder browser",
    "7312": "clears the log folder chosen on the TV",
    "7110": "uses the TV's image browser",
    "7248": "uses the TV's image browser",
    "7111": "clears the image chosen on the TV",
    "7120": "uses the TV's folder browser",
    "7337": "opens a window on the TV",
    "7338": "runs on the TV",
    "7315": "restoring a backup is done on the TV",
    "7237": "importing lists is done on the TV",
    "7131": "picks which slot the TV is editing, not a setting",
    "7132": "uses the TV's time picker",
    "7126": "uses the TV's genre picker",
    "7159": "uses the TV's list picker",
    "7185": "uses the TV's list picker",
    "7186": "uses the TV's row picker",
    "7187": "uses the TV's row picker",
    "7188": "uses the TV's row picker",
    "7171": "uses the TV's favourites picker",
    "7172": "uses the TV's favourites picker",
    "7173": "uses the TV's favourites picker",
    "7174": "uses the TV's favourites picker",
    "7175": "uses the TV's favourites picker",
    "7176": "uses the TV's favourites picker",
    "7177": "uses the TV's favourites picker",
    "7178": "uses the TV's favourites picker",
    "7400": "it is kept with the Radarr connection, not in the skin settings",
    "7402": "uses the TV's list picker",
    "7403": "it is kept with the Radarr connection, not in the skin settings",
    "7405": "opens a window on the TV",
    "7306": "uses the TV's cache picker",
    "7307": "uses the TV's cache picker",
    "7308": "uses the TV's cache picker",
    "7309": "runs on the TV",
}

# <summary>Skin strings that must never appear anywhere in the map: tokens,
# and the readouts and command channels the settings backup also skips.</summary>
NEVER_KEYS = ("phone_token", "web_token", "settings_token")

# <summary>Switches the page may turn off but never on: Settings From a
# Browser itself, since the page cannot be reached while it is off and must
# not be able to keep itself open (plan section 4).</summary>
OFF_ONLY = {"7346"}

_SET = re.compile(r"^Skin\.SetString\(([A-Za-z0-9_]+),(.*)\)$")
_SET_ASK = re.compile(r"^Skin\.SetString\(([A-Za-z0-9_]+)\)$")
_RESET = re.compile(r"^Skin\.Reset\(([A-Za-z0-9_]+)\)$")
_TOGGLE = re.compile(r"^Skin\.ToggleSetting\(([A-Za-z0-9_]+)\)$")
_LOCALIZE = re.compile(r"\$LOCALIZE\[(\d+)\]")
_FOCUS = re.compile(r"^Control\.HasFocus\((\d+)\)")


def load_strings(path=STRINGS):
    """
    <summary>Read strings.po into a map of string id to English text.</summary>
    <param name="path">The strings.po file to read.</param>
    <returns>A dict of id (as a string, without the #) to msgid text.</returns>
    """
    strings = {}
    ctx = None
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            m = re.match(r'^msgctxt "#(\d+)"', line)
            if m:
                ctx = m.group(1)
                continue
            m = re.match(r'^msgid "(.*)"$', line)
            if m and ctx:
                strings[ctx] = m.group(1).replace('\\"', '"')
                ctx = None
    return strings


def plain(text, strings, bare_ids=True):
    """
    <summary>Turn a Kodi label into plain text for the page.</summary>
    <param name="text">A label as written in the XML: a bare string id, or
    text with $LOCALIZE, $VAR and $INFO parts.</param>
    <param name="strings">The strings.po map from load_strings.</param>
    <param name="bare_ids">Whether a text of digits alone is a string id, as
    in a control's label tag. False for a variable's value, where 11 is 11.</param>
    <returns>The words with $LOCALIZE resolved, live parts dropped, Kodi's
    [B], [I], [COLOR] tags removed, [CR] as a line break, and no trailing
    colon or space.</returns>
    """
    text = (text or "").strip()
    if bare_ids and text.isdigit():
        text = strings.get(text, "")
    text = _LOCALIZE.sub(lambda m: strings.get(m.group(1), ""), text)
    text = re.sub(r"\$(VAR|INFO|ESCINFO|EXP)\[[^\]]*\]", "", text)
    text = text.replace("[CR]", "\n")
    text = re.sub(r"\[/?(B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\]", "", text)
    text = re.sub(r"\[COLOR [^\]]*\]|\[/COLOR\]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    return "\n".join(part.strip() for part in text.split("\n")).strip().rstrip(":").strip()


def load_expressions(path):
    """
    <summary>Read every named expression in an includes file.</summary>
    <param name="path">An includes XML file.</param>
    <returns>A dict of expression name to its condition text.</returns>
    """
    return {e.get("name"): (e.text or "").strip()
            for e in ET.parse(path).getroot().iter("expression")}


def tile_labels(strings):
    """
    <summary>What each main menu tile kind is called, from the helper's own
    TILE_NAMES table, so the page names them as the TV does.</summary>
    <param name="strings">The strings.po map.</param>
    <returns>A dict of tile kind to its name; fav and none as the helper
    shows them, and "" as the slot's built in default.</returns>
    <exception cref="SystemExit">When service.py no longer has TILE_NAMES.</exception>
    """
    with open(os.path.join(SKIN, "service.py"), encoding="utf-8") as handle:
        m = re.search(r"TILE_NAMES = (\{[^}]*\})", handle.read())
    if not m:
        sys.exit("build_settings_map: TILE_NAMES not found in service.py")
    names = json.loads(m.group(1))
    out = {kind: strings.get(str(sid), kind) for kind, sid in names.items()}
    out.update({"fav": strings.get("31495"), "none": strings.get("31494"),
                "": strings.get("31500")})
    return out


def load_variables(path):
    """
    <summary>Read every variable in an includes file.</summary>
    <param name="path">An includes XML file.</param>
    <returns>A dict of variable name to a list of (condition or None, value text).</returns>
    """
    out = {}
    for var in ET.parse(path).getroot().iter("variable"):
        out[var.get("name")] = [(v.get("condition"), (v.text or "").strip())
                                for v in var.findall("value")]
    return out


def help_map(strings):
    """
    <summary>The help text for each settings control, from SettingsHelp.</summary>
    <param name="strings">The strings.po map.</param>
    <returns>A dict of control id to plain help text.</returns>
    """
    out = {}
    variables = load_variables(os.path.join(XML, "Includes_SettingsHelp.xml"))
    for cond, value in variables.get("SettingsHelp", []):
        m = _FOCUS.match(cond or "")
        if m and m.group(1) not in out:
            out[m.group(1)] = plain(value, strings)
    return out


def picture_map():
    """
    <summary>The preview pictures for each row that has them (item 47).</summary>
    <returns>A dict of control id to a sorted list of media paths.</returns>
    """
    out = {}
    variables = load_variables(os.path.join(XML, "Includes_SettingsPreview.xml"))
    for name in ("SettingsPreviewPicture", "SettingsPreviewPictureNow"):
        for cond, value in variables.get(name, []):
            m = _FOCUS.match(cond or "")
            if m and value:
                out.setdefault(m.group(1), set()).add(value)
    return {k: sorted(v) for k, v in out.items()}


def expand(cond, expressions, depth=0):
    """
    <summary>Write a condition out in full, every $EXP[name] replaced by its
    expression in square brackets, so it can be asked of Kodi in one batch.</summary>
    <param name="cond">A Kodi condition.</param>
    <param name="expressions">Every named expression in Includes.xml.</param>
    <param name="depth">How deep the expansion is, to stop a loop.</param>
    <returns>The condition with no $EXP left in it.</returns>
    <remarks>Kodi 21.3 answered false for both $EXP[widgets_on] and its
    negation through XBMC.GetInfoBooleans (7th December 2026), so a condition
    holding $EXP cannot be asked as written.</remarks>
    <exception cref="SystemExit">When an expression is unknown or nests
    more than ten deep.</exception>
    """
    if depth > 10:
        sys.exit("build_settings_map: $EXP nests too deep in %r" % cond)

    def one(m):
        """
        <summary>The bracketed, expanded text of one $EXP reference.</summary>
        <param name="m">The regular expression match for $EXP[name].</param>
        <returns>[expression], itself expanded.</returns>
        """
        if m.group(1) not in expressions:
            sys.exit("build_settings_map: unknown expression %s" % m.group(1))
        return "[%s]" % expand(expressions[m.group(1)], expressions, depth + 1)

    return re.sub(r"\$EXP\[([A-Za-z0-9_]+)\]", one, cond)


def accent_colours(variables):
    """
    <summary>The colour of each named accent and the default, from the
    AccentColor variable, so the page can wear the user's accent.</summary>
    <param name="variables">Every variable in Includes.xml.</param>
    <returns>A dict of accent name to #RRGGBB; "" is the default.</returns>
    """
    out = {}
    for cond, value in variables.get("AccentColor", []):
        if not re.fullmatch(r"[0-9A-Fa-f]{8}", value):
            continue
        if cond is None:
            out[""] = "#" + value[2:].upper()
            continue
        m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(accent_color\),(\w+)\)", cond.strip())
        if m:
            out[m.group(1)] = "#" + value[2:].upper()
    return out


def split_and(cond):
    """
    <summary>Split a condition on its top level + (and) operators.</summary>
    <param name="cond">A Kodi condition, or None.</param>
    <returns>The parts, stripped; an empty list for no condition.</returns>
    """
    parts, depth, cur = [], 0, ""
    for ch in cond or "":
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "+" and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def value_labels(label, key, variables, strings, expressions):
    """
    <summary>What each value of a cycle is called, from the label variable
    the row shows.</summary>
    <param name="label">The row's label text, holding $VAR[name].</param>
    <param name="key">The skin string the row cycles.</param>
    <param name="variables">Every variable in Includes.xml.</param>
    <param name="strings">The strings.po map.</param>
    <param name="expressions">Every named expression in Includes.xml, so a
    value condition written as $EXP[name] is read through to its test.</param>
    <returns>A dict of value to label; "" is the variable's default, the
    label shown when the string is empty or holds anything unlisted.</returns>
    """
    out = {}
    for name in re.findall(r"\$VAR\[([A-Za-z0-9_]+)\]", label or ""):
        for cond, text in variables.get(name, []):
            words = plain(text, strings, bare_ids=False)
            exp = re.fullmatch(r"\$EXP\[([A-Za-z0-9_]+)\]", (cond or "").strip())
            if exp:
                cond = expressions.get(exp.group(1), cond)
            if cond is None:
                out.setdefault("", words)
                continue
            # The test on the row's own key may sit beside others joined with +
            # (custom accent: only while a custom colour is chosen).
            for part in split_and(cond):
                m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(%s\),([^)]*)\)" % re.escape(key), part)
                if m:
                    out.setdefault(m.group(1), words)
                    break
                if re.fullmatch(r"String\.IsEmpty\(Skin\.String\(%s\)\)" % re.escape(key), part):
                    out.setdefault("", words)
                    break
    return out


def classify(control, variables, strings, expressions):
    """
    <summary>Work out a row's kind and the fields that go with it.</summary>
    <param name="control">The button or radiobutton element.</param>
    <param name="variables">Every variable in Includes.xml.</param>
    <param name="strings">The strings.po map.</param>
    <param name="expressions">Every named expression in Includes.xml.</param>
    <returns>A dict of kind specific fields, or None when the row has a
    shape this script does not know.</returns>
    """
    cid = control.get("id")
    clicks = [(o.get("condition"), (o.text or "").strip()) for o in control.findall("onclick")]
    label = control.findtext("label") or ""
    selected = (control.findtext("selected") or "").strip()

    if cid in HIDDEN:
        return {"kind": "hidden", "reason": HIDDEN[cid]}
    if cid in SECRETS:
        return {"kind": "secret", "name": SECRETS[cid]}
    if cid in ACTIONS:
        return {"kind": "action", "name": ACTIONS[cid]}
    if cid in TV_ONLY:
        return {"kind": "tv", "reason": TV_ONLY[cid]}

    toggles = [m.group(1) for _, b in clicks for m in [_TOGGLE.match(b)] if m]
    if len(toggles) == 1:
        key = toggles[0]
        also_on, also_off = [], []
        for cond, builtin in clicks:
            if _TOGGLE.match(builtin):
                continue
            c = (cond or "").strip()
            if c == "!Skin.HasSetting(%s)" % key:
                also_on.append(builtin)
            elif c == "Skin.HasSetting(%s)" % key:
                also_off.append(builtin)
            else:
                return None
        row = {"kind": "toggle", "key": key, "store": "bool",
               "shown_on_when_set": not selected.startswith("!")}
        if cid in OFF_ONLY:
            row["off_only"] = True
        if also_on:
            row["also_on"] = also_on
        if also_off:
            row["also_off"] = also_off
        return row

    if len(clicks) == 1 and _SET_ASK.match(clicks[0][1]):
        return {"kind": "text", "key": _SET_ASK.match(clicks[0][1]).group(1)}

    keys = set()
    for _, b in clicks:
        m = _SET.match(b) or _RESET.match(b)
        if m:
            keys.add(m.group(1))
    # A radiobutton storing 1 or nothing in a string is a toggle.
    if control.get("type") == "radiobutton" and len(keys) == 1:
        key = next(iter(keys))
        builtins = sorted(b for _, b in clicks)
        if builtins == sorted(["Skin.SetString(%s,1)" % key, "Skin.Reset(%s)" % key]):
            # the ! here negates IsEmpty, not the key: "!String.IsEmpty"
            # is shown on while the string is set
            sense = {"!String.IsEmpty(Skin.String(%s))" % key: True,
                     "String.IsEmpty(Skin.String(%s))" % key: False}.get(selected.replace(" ", ""))
            if sense is None:
                return None
            return {"kind": "toggle", "key": key, "store": "string", "shown_on_when_set": sense}
        return None

    # A cycle: conditional clicks on one key, plus unconditional extras.
    chain = [(c, b) for c, b in clicks if c is not None and (_SET.match(b) or _RESET.match(b))]
    chain_keys = {(_SET.match(b) or _RESET.match(b)).group(1) for _, b in chain}
    if len(chain_keys) != 1:
        return None
    key = next(iter(chain_keys))
    if any(k.endswith(("_command", "_run")) for k in chain_keys):
        return None
    also = []
    for cond, b in clicks:
        if cond is None:
            also.append(b)
        elif (cond, b) not in chain:
            return None
    producers = {}
    for cond, b in chain:
        m = _SET.match(b)
        value = m.group(2) if m else ""
        extra = [p for p in split_and(cond) if "Skin.String(%s)" % key not in p]
        producers.setdefault(value, []).append(" + ".join(extra))
    if re.fullmatch(r"tile\d", key):
        labels = tile_labels(strings)
    else:
        labels = value_labels(label, key, variables, strings, expressions)
    values = []
    for value, extras in producers.items():
        # A value the variable does not name shows the variable's default,
        # exactly as on the TV.
        entry = {"value": value, "label": labels.get(value, labels.get(""))}
        if all(extras):
            entry["when"] = extras[0] if len(set(extras)) == 1 else " | ".join(
                "[%s]" % e for e in sorted(set(extras)))
        values.append(entry)
    row = {"kind": "cycle", "key": key, "values": values}
    if "" in labels:
        row["empty_label"] = labels[""]
    if also:
        row["also"] = also
    return row


def build():
    """
    <summary>Build the whole map from the skin's XML and strings.</summary>
    <remarks>A page with no rows, such as the read only About page, is left out:
    there is nothing on it a browser could change.</remarks>
    <returns>The map as a dict, ready to write as JSON.</returns>
    <exception cref="SystemExit">When a row has a shape no rule covers and
    is not named in any table, or a table names a row that is gone.</exception>
    """
    strings = load_strings()
    variables = load_variables(os.path.join(XML, "Includes.xml"))
    expressions = load_expressions(os.path.join(XML, "Includes.xml"))
    helps = help_map(strings)
    pictures = picture_map()
    root = ET.parse(os.path.join(XML, "SkinSettings.xml")).getroot()

    pages, by_key, problems, seen = [], {}, [], set()
    for button in root.find("controls").iter("control"):
        if button.get("type") != "button":
            continue
        for o in button.findall("onclick"):
            m = re.fullmatch(r"Skin\.SetString\(settings_category,(\w+)\)", (o.text or "").strip())
            if m and m.group(1) not in by_key:
                page = {"key": m.group(1), "id": button.get("id"),
                        "label": plain(button.findtext("label"), strings),
                        "help": helps.get(button.get("id"), ""), "rows": []}
                by_key[m.group(1)] = page
                pages.append(page)

    def walk(node, page, heading):
        """
        <summary>Visit controls in document order, tracking the page and the
        last section heading, and add each row to its page.</summary>
        <param name="node">The element whose child controls are visited.</param>
        <param name="page">The page dict the controls belong to, or None.</param>
        <param name="heading">The section heading in force, or None.</param>
        <returns>The heading in force after the last child.</returns>
        """
        for c in node.findall("control"):
            vis = c.findtext("visible") or ""
            m = re.fullmatch(r"String\.IsEqual\(Skin\.String\(settings_category\),(\w+)\)", vis.strip())
            if m:
                walk(c, by_key[m.group(1)], None)
                continue
            kind = c.get("type")
            if page is not None and kind == "label":
                # A section heading is a short label from a bare string id,
                # narrower than the page title; notes and readouts are not.
                raw = (c.findtext("label") or "").strip()
                words = plain(raw, strings)
                if (raw.isdigit() and c.findtext("width") != "1400" and words
                        and len(words) <= 30 and "." not in words and not words.startswith("(")):
                    heading = words
            elif page is not None and kind in ("button", "radiobutton"):
                cid = c.get("id")
                seen.add(cid)
                fields = classify(c, variables, strings, expressions)
                if fields is None:
                    problems.append("row %s on %s has a shape no rule covers; "
                                    "add a rule or name it in a table" % (cid, page["key"]))
                    continue
                row = {"id": cid, "label": plain(c.findtext("label"), strings),
                       "heading": heading, "help": helps.get(cid, "")}
                enable = (c.findtext("enable") or "").strip()
                row["enable"] = enable or None
                if enable and "$EXP[" in enable:
                    row["enable_check"] = expand(enable, expressions)
                row.update(fields)
                if cid in pictures:
                    row["pictures"] = pictures[cid]
                page["rows"].append(row)
            else:
                heading = walk(c, page, heading)
        return heading

    walk(root.find("controls"), None, None)

    for table_name, table in (("ACTIONS", ACTIONS), ("SECRETS", SECRETS),
                              ("HIDDEN", HIDDEN), ("TV_ONLY", TV_ONLY)):
        for cid in table:
            if cid not in seen:
                problems.append("%s names row %s, which is no longer in SkinSettings.xml"
                                % (table_name, cid))
    # ABOUT-PAGE-51: see the remarks above.
    for p in pages:
        if not p["rows"]:
            print("left out of the map, no rows: %s" % p["key"])
    pages = [p for p in pages if p["rows"]]
    text = json.dumps(pages)
    for key in NEVER_KEYS:
        if key in text:
            problems.append("the map mentions %s, which must never reach the page" % key)
    if problems:
        sys.exit("build_settings_map: " + "\n  ".join([""] + problems))
    return {"format": MAP_FORMAT, "source": "SkinSettings.xml",
            "accents": accent_colours(variables), "pages": pages}


def render(data):
    """
    <summary>The map as the exact text written to disk.</summary>
    <param name="data">The map from build().</param>
    <returns>Indented JSON with a final newline, keys in a fixed order.</returns>
    """
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main(argv):
    """
    <summary>Write the map, or with --check compare it with the shipped file.</summary>
    <param name="argv">Command line arguments after the script name.</param>
    <returns>0 when written or up to date, 1 when --check finds it stale.</returns>
    """
    text = render(build())
    if "--check" in argv:
        try:
            with open(OUT, encoding="utf-8") as handle:
                current = handle.read()
        except FileNotFoundError:
            current = None
        if current != text:
            print("settings_map.json is out of date: run python3 build_settings_map.py")
            return 1
        print("settings_map.json is up to date")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    rows = sum(len(p["rows"]) for p in json.loads(text)["pages"])
    print("wrote %s: %d pages, %d rows" % (os.path.relpath(OUT, HERE), len(json.loads(text)["pages"]), rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
