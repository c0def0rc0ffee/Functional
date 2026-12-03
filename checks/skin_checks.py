#!/usr/bin/env python3
"""
<summary>
Static checks for skin.functional: the cross reference checks that found the
September 2026 bugs, kept as a build gate. build_zip.py runs this before
packaging and refuses to build on any finding; it can also be run by hand:
    python3 checks/skin_checks.py
</summary>
<remarks>
Each check_* function returns a list of finding strings and touches no file.
A finding is a defect until an ALLOW_* entry below says otherwise, and every
allowance carries its reason so nobody has to rediscover it. The checks are
deliberately simple text and tree passes, not a Kodi emulator: they catch
the classes of mistake that have shipped before (an include parameter whose
default was written as value=, a navigation target that no longer exists once
includes are expanded, a string id missing from strings.po, a skin setting
whose name drifted between the XML and service.py, a helper call that no
longer resolves after a structural delete, including a helper reached
through an instance or read at module level) and nothing subtler. A short
self test runs first on every run and fails the build if a planted defect is
no longer caught.

Exit status is the number of findings capped at 1, so a shell can gate on it.
</remarks>
"""
import ast
import builtins
import collections
import copy
import fnmatch
import glob
import os
import re
import subprocess
import symtable
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SKIN = os.path.join(REPO, "skin.functional")
XML_DIR = os.path.join(SKIN, "xml")
PO_PATH = os.path.join(SKIN, "language", "resource.language.en_gb", "strings.po")
SERVICE = os.path.join(SKIN, "service.py")
# The add-on API module, judged by the same service checks, plus a check that
# every attribute it reads off the helper the service hands it exists.
API = os.path.join(SKIN, "lists_api.py")
API_HELPER_CLASS = "FunctionalHelper"   # the class whose instance the API is handed
API_HELPER_PARAM = "helper"             # the parameter name it arrives under
COLOURS = os.path.join(SKIN, "colors", "defaults.xml")
MEDIA = os.path.join(SKIN, "media")

# ---------------------------------------------------------------- allowances
# (file, id): DialogSeekBar carries Kodi's progress control id twice on purpose,
# one per position of the bar.
ALLOW_DUPLICATE_IDS = {("DialogSeekBar.xml", "23")}
# Home properties another add-on writes; the skin only reads them.
ALLOW_PROPERTY_PREFIXES = ("JellyStat.", "Engage.")
# Kodi's own "no texture" marker.
ALLOW_TEXTURES = {"-"}
# Focusable controls that may go without disabledcolor: none today. Add
# (file, id) pairs with a reason when one turns up.
ALLOW_NO_DISABLEDCOLOR = set()
# Skin settings the XML reads that only Kodi itself or the user ever sets.
ALLOW_UNSET_SETTINGS = set()
# Members a class inherits from a base class outside this tree, keyed by the
# base class's own name (the last part of xbmc.Monitor is Monitor). Those bases
# cannot be read from the source, so name each member the tree uses here.
ALLOW_INHERITED = {
    "Monitor": {"waitForAbort", "abortRequested"},
    "BaseHTTPRequestHandler": {"headers", "server", "path", "command", "rfile", "wfile",
                               "send_response", "send_header", "end_headers"},
}
# Names every module has without binding them itself.
MODULE_NAMES = {"__file__", "__name__", "__doc__", "__package__", "__spec__",
                "__loader__", "__builtins__", "__path__", "__cached__"}
# Names the compiler supplies inside a class body.
CLASS_SCOPE_NAMES = {"__class__", "__classdict__", "__qualname__", "__module__",
                     "__firstlineno__", "__static_attributes__", "__annotate__",
                     "__conditional_annotations__"}
# File types the house rules leave unread. Everything else that ships must
# be UTF-8 text.
BINARY_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".ttf", ".otf",
               ".zip", ".xbt")

NAV_TAGS = ("onup", "ondown", "onleft", "onright", "onback", "oninfo")
FOCUSABLE = {"button", "radiobutton", "togglebutton", "spincontrol", "spincontrolex",
             "list", "panel", "wraplist", "fixedlist", "edit", "slider", "sliderex",
             "scrollbar", "colorbutton", "textbox", "grouplist"}
NEEDS_DISABLEDCOLOR = {"button", "radiobutton", "togglebutton", "spincontrolex",
                       "spincontrol", "sliderex", "edit", "colorbutton"}
COLOUR_TAGS = ("textcolor", "focusedcolor", "selectedcolor", "disabledcolor",
               "shadowcolor", "invalidcolor", "textcolorfocus", "textcolornofocus")
TEXTURE_TAGS = ("texture", "texturefocus", "texturenofocus", "texturebg", "lefttexture",
                "righttexture", "midtexture", "overlaytexture", "texturesliderbackground",
                "texturesliderbar", "texturesliderbarfocus", "textureslidernib",
                "textureslidernibfocus", "textureradioonfocus", "textureradioonnofocus",
                "textureradioofffocus", "textureradiooffnofocus", "textureradioondisabled",
                "textureradiooffdisabled", "alttexturefocus", "alttexturenofocus",
                "bordertexture", "imagefolder", "imagefolderfocus", "background")


def _read(path):
    """<summary>Read one UTF-8 text file.</summary>
    <param name="path">Absolute path.</param>
    <returns>The file's text.</returns>"""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _xml_files():
    """<summary>Every window and include file in the skin, sorted.</summary>
    <returns>List of absolute paths.</returns>"""
    return sorted(glob.glob(os.path.join(XML_DIR, "*.xml")))


def _trees():
    """<summary>Parse every skin XML file once.</summary>
    <returns>(dict of basename to ElementTree, list of parse error findings).</returns>"""
    trees, findings = {}, []
    for path in _xml_files():
        try:
            trees[os.path.basename(path)] = ET.parse(path)
        except ET.ParseError as exc:
            findings.append("{0}: not well formed: {1}".format(os.path.basename(path), exc))
    return trees, findings


def _include_defs(trees):
    """<summary>Named include definitions across all files.</summary>
    <param name="trees">Parsed files from _trees().</param>
    <returns>dict of name to (file, element); duplicates keep the first and are reported by check_includes.</returns>"""
    defs = {}
    for name, tree in trees.items():
        for el in tree.iter("include"):
            if el.get("name") and el.get("name") not in defs:
                defs[el.get("name")] = (name, el)
    return defs


def _subst(text, params):
    """<summary>Replace $PARAM[x] in text with the caller's values.</summary>
    <param name="text">Attribute or text content, may be None.</param>
    <param name="params">dict of parameter name to value.</param>
    <returns>The substituted text, empty for None.</returns>"""
    return re.sub(r"\$PARAM\[([A-Za-z0-9_]+)\]",
                  lambda m: params.get(m.group(1), ""), text or "")


def _expand(el, defs, params, depth=0, skip_conditional=False):
    """<summary>Copy of el with every include inlined and parameters substituted.</summary>
    <param name="el">Element to expand.</param>
    <param name="defs">Include definitions from _include_defs().</param>
    <param name="params">Parameters in force for this element.</param>
    <param name="depth">Recursion guard.</param>
    <returns>A new element tree; the original is untouched.</returns>
    <remarks>Defaults declared on the definition apply first, then the
    caller's param elements, then attribute style parameters, which is
    the order Kodi resolves them in.</remarks>"""
    if depth > 12:
        return el
    new = ET.Element(el.tag, {k: _subst(v, params) for k, v in el.attrib.items()})
    new.text = _subst(el.text, params)
    for child in el:
        if child.tag == "include" and not child.get("name") and not child.get("file"):
            if skip_conditional and child.get("condition"):
                continue
            name = child.get("content") or (child.text or "").strip()
            if name not in defs:
                continue
            definition = defs[name][1]
            merged = {p.get("name"): p.get("default") for p in definition.findall("param")
                      if p.get("default") is not None}
            for p in child.findall("param"):
                merged[p.get("name")] = _subst(p.get("value"), params)
            for key, value in child.attrib.items():
                if key not in ("content", "condition"):
                    merged[key] = _subst(value, params)
            for grandchild in _expand(definition, defs, merged, depth + 1, skip_conditional):
                if grandchild.tag != "param":
                    new.append(grandchild)
        elif child.tag != "param":
            new.append(_expand(child, defs, params, depth, skip_conditional))
    return new


def _variants(root, defs):
    """<summary>The expanded forms a window can take once Kodi picks its conditional includes.</summary>
    <param name="root">The window element.</param>
    <param name="defs">Include definitions.</param>
    <returns>List of (label, expanded element): the window with every
    conditional include left out, then one variant per conditional include
    with that include added, since Kodi resolves those at load time and a
    window such as DialogGameControllers is only ever one of them.</returns>"""
    base = _expand(root, defs, {}, skip_conditional=True)
    out = []
    for child in list(root.iter("include")):
        if child.get("condition") and not child.get("name") and not child.get("file"):
            name = child.get("content") or (child.text or "").strip()
            if name in defs:
                variant = ET.Element("window")
                for c in base:
                    variant.append(c)
                for c in _expand(defs[name][1], defs, {}):
                    if c.tag != "param":
                        variant.append(c)
                out.append((" [" + name + "]", variant))
    # A window with no conditional include is its own only variant; one that
    # is nothing but conditional includes has no bare form worth judging.
    return out or [("", base)]


# ------------------------------------------------------------------- checks
def check_includes(trees):
    """<summary>Include, parameter and variable cross references.</summary>
    <param name="trees">Parsed files.</param>
    <returns>Findings: unresolved or duplicate includes, value= on a definition
    parameter, duplicate parameters, parameters used without a default that a
    caller does not pass, unresolved or unused $VAR names.</returns>"""
    findings = []
    seen = collections.Counter()
    for name, tree in trees.items():
        for el in tree.iter("include"):
            if el.get("name"):
                seen[el.get("name")] += 1
    for inc, count in seen.items():
        if count > 1:
            findings.append("include {0} defined {1} times".format(inc, count))
    defs = _include_defs(trees)
    uses = collections.defaultdict(list)
    for name, tree in trees.items():
        for el in tree.iter("include"):
            if el.get("name") or el.get("file"):
                continue
            uses[el.get("content") or (el.text or "").strip()].append((name, el))
    for inc, callers in uses.items():
        if inc not in defs:
            findings.append("include {0} used in {1} but never defined".format(
                inc, sorted({c for c, _ in callers})))
    for inc in defs:
        if inc not in uses:
            findings.append("include {0} is defined but never used".format(inc))
    for inc, (where, el) in defs.items():
        declared, names = {}, []
        for p in el.findall("param"):
            names.append(p.get("name"))
            declared[p.get("name")] = p.get("default")
            if p.get("value") is not None:
                findings.append("include {0} declares param {1} with value=; a "
                                "definition default is default=".format(inc, p.get("name")))
        for dup, count in collections.Counter(names).items():
            if count > 1:
                findings.append("include {0} declares param {1} {2} times".format(inc, dup, count))
        used = set(re.findall(r"\$PARAM\[([A-Za-z0-9_]+)\]", ET.tostring(el, encoding="unicode")))
        for caller_file, caller in uses.get(inc, []):
            passed = {p.get("name") for p in caller.findall("param")}
            passed |= {k for k in caller.attrib if k not in ("content", "condition")}
            for param in used:
                if param not in passed and declared.get(param) is None:
                    findings.append("include {0}: $PARAM[{1}] has no default and {2} "
                                    "does not pass it".format(inc, param, caller_file))
    variables = set()
    for tree in trees.values():
        for el in tree.iter("variable"):
            if el.get("name"):
                variables.add(el.get("name"))
    var_uses = set()
    for path in _xml_files():
        var_uses |= set(re.findall(r"\$VAR\[([A-Za-z0-9_]+)", _read(path)))
    for var in sorted(var_uses - variables):
        findings.append("$VAR[{0}] is used but never defined".format(var))
    for var in sorted(variables - var_uses):
        findings.append("variable {0} is defined but never used".format(var))
    return findings


def check_strings():
    """<summary>strings.po against every string id the skin and service use.</summary>
    <returns>Findings: duplicate ids, 31xxx ids used but missing, orphan
    entries, and em or en dashes or a hyphen used as punctuation in an msgid.</returns>"""
    findings = []
    po = _read(PO_PATH)
    ids = {}
    for m in re.finditer(r'msgctxt "#(\d+)"\nmsgid "(.*)"\nmsgstr "(.*)"', po):
        number = int(m.group(1))
        if number in ids:
            findings.append("strings.po: id {0} appears twice".format(number))
        ids[number] = m.group(2)
    dash_chars = (chr(0x2014), chr(0x2013))
    for number, text in ids.items():
        if any(ch in text for ch in dash_chars):
            findings.append("strings.po {0}: contains an em or en dash: {1!r}".format(number, text))
        elif re.search(r"\S +- +\S", text):
            findings.append("strings.po {0}: hyphen used as punctuation: {1!r}".format(number, text))
    used = collections.defaultdict(set)
    for path in _xml_files():
        text = _read(path)
        base = os.path.basename(path)
        for m in re.finditer(r"\$LOCALIZE\[(\d+)\]", text):
            used[int(m.group(1))].add(base)
        for m in re.finditer(r"<(label|label2|description|altlabel|heading|hinttext)>\s*(\d+)\s*</\1>", text):
            used[int(m.group(2))].add(base)
        for m in re.finditer(r'\b(?:label|idloc)="(\d+)"', text):
            used[int(m.group(1))].add(base)
        for m in re.finditer(r"Skin\.SetColor\([^,)]+,(\d+)", text):
            used[int(m.group(1))].add(base)
    service = _read(SERVICE)
    # the skin's ids crossed 32000 with item 24 (03/12/2026), so both blocks count
    for m in re.finditer(r"\b(3[12]\d{3})\b", service):
        used[int(m.group(1))].add("service.py")
    for number in sorted(used):
        if 31000 <= number <= 32999 and number not in ids:
            findings.append("string {0} is used in {1} but missing from strings.po".format(
                number, sorted(used[number])))
    for number in sorted(ids):
        if number not in used:
            findings.append("strings.po {0} ({1!r}) is used nowhere".format(number, ids[number][:40]))
    return findings


# HOLD-MENU-FOCUS, 15/11/2026: ids Kodi itself creates in a window when it
# opens, which no skin file declares. The context menu clones its rows from
# template 1000 as ids 1001 upward (GUIDialogContextMenu BUTTON_START), and
# 1001, its first entry, is a navigation and focus target there.
RUNTIME_IDS = {"DialogContextMenu.xml": ("1001",)}


def check_navigation(trees):
    """<summary>Every navigation target and id reference resolves once includes are expanded.</summary>
    <param name="trees">Parsed files.</param>
    <returns>Findings per window: duplicate ids outside the allowance, onup and
    friends pointing at missing ids, SetFocus and defaultcontrol targets that
    do not exist, and Control() or Container() references to missing ids.</returns>
    <remarks>A window with conditional includes is checked once per variant,
    since Kodi resolves those includes when the window loads and only one
    of them is ever present.</remarks>"""
    findings = []
    defs = _include_defs(trees)
    for fname, tree in trees.items():
        root = tree.getroot()
        if root.tag != "window":
            continue
        for suffix, expanded in _variants(root, defs):
            name = fname + suffix
            ids = collections.Counter()
            for control in expanded.iter("control"):
                if control.get("id") and control.get("id").strip():
                    ids[control.get("id").strip()] += 1
            for cid in RUNTIME_IDS.get(fname, ()):
                ids.setdefault(cid, 0)  # present, but never counted as a duplicate
            for cid, count in ids.items():
                if count > 1 and (fname, cid) not in ALLOW_DUPLICATE_IDS:
                    findings.append("{0}: control id {1} appears {2} times".format(name, cid, count))
            # A group whose description starts "display only" is drawn and
            # never focused (the settings preview stage draws Home's pieces
            # inside Skin Settings), so its buttons' targets are not this
            # window's and are not checked here.
            display_only = set()
            for group in expanded.iter("control"):
                desc = group.find("description")
                if desc is not None and (desc.text or "").strip().lower().startswith("display only"):
                    display_only.update(group.iter())
            for control in expanded.iter("control"):
                if control in display_only:
                    continue
                label = "{0} {1}".format(control.get("type"), control.get("id") or "(no id)")
                for node in control:
                    if node.tag in NAV_TAGS:
                        target = (node.text or "").strip()
                        if re.fullmatch(r"\d+", target) and target not in ids:
                            findings.append("{0}: {1} <{2}> points at missing id {3}".format(
                                name, label, node.tag, target))
                for node in control.iter():
                    if node in display_only:
                        continue
                    if node.tag.startswith("on") and node.text:
                        for m in re.finditer(r"SetFocus\((\d+)", node.text):
                            if m.group(1) not in ids:
                                findings.append("{0}: {1} SetFocus({2}) targets a missing id".format(
                                    name, label, m.group(1)))
            for node in expanded.iter():
                if node.tag in ("onload", "onunload") and node.text:
                    for m in re.finditer(r"SetFocus\((\d+)", node.text):
                        if m.group(1) not in ids:
                            findings.append("{0}: <{1}> SetFocus({2}) targets a missing id".format(
                                name, node.tag, m.group(1)))
                if node.tag == "defaultcontrol" and node.text and node.text.strip() not in ids:
                    findings.append("{0}: defaultcontrol {1} does not exist".format(name, node.text.strip()))
            # The reference search also leaves display only groups out.
            pruned = copy.deepcopy(expanded)
            for parent in pruned.iter():
                for group in list(parent):
                    desc = group.find("description") if group.tag == "control" else None
                    if desc is not None and (desc.text or "").strip().lower().startswith("display only"):
                        parent.remove(group)
            text = ET.tostring(pruned, encoding="unicode")
            refs = set(re.findall(r"Control\.(?:HasFocus|IsVisible|IsEnabled|GetLabel)\((\d+)\)", text))
            refs |= set(re.findall(r"Container\((\d+)\)", text))
            for ref in sorted(refs - set(ids)):
                findings.append("{0}: Control() or Container() reference to missing id {1}".format(name, ref))
    return findings


def check_settings_drift():
    """<summary>Skin setting and Home property names agree between the XML and service.py.</summary>
    <returns>Findings: a bool read but never set, toggled or reset anywhere; a
    string read but never written anywhere; a Home property the XML reads that
    service.py never mentions and no allowance covers.</returns>
    <remarks>service.py builds some names at run time, so "mentions" means the
    exact name appears as a literal anywhere in the file, or its first dotted
    segment does (the numbered families such as Fav.N.Label).</remarks>"""
    findings = []
    xml_text = {os.path.basename(p): _read(p) for p in _xml_files()}
    service = _read(SERVICE)
    # Every string literal in service.py. Ones with format placeholders
    # ({0}, {n}, {}, %s, %d) become patterns, so "bg_slot{0}_start" or
    # "%s.%d.Name" count as writing bg_slot1_start or Cast.1.Name.
    exact, patterns = set(), []
    for node in ast.walk(ast.parse(service)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            literal = node.value
            if re.search(r"\{[^}]*\}|%[sd]", literal):
                patterns.append(re.compile(
                    "".join(".+?" if part in ("", None) or part.startswith("{") or part.startswith("%")
                            else re.escape(part)
                            for part in re.split(r"(\{[^}]*\}|%[sd])", literal)) + "$"))
            else:
                exact.add(literal)

    def names(pattern):
        """<summary>Every capture of a pattern across the skin's XML, and where it was seen.</summary>
        <param name="pattern">A regex with one group, the name to collect.</param>
        <returns>dict of captured name to the set of file basenames it appears in.</returns>"""
        found = collections.defaultdict(set)
        for fname, text in xml_text.items():
            for m in re.finditer(pattern, text):
                found[m.group(1)].add(fname)
        return found

    def mentioned(name):
        """<summary>Whether service.py writes or names a setting or property.</summary>
        <param name="name">The setting or property name as the XML reads it.</param>
        <returns>True when it is allowed, appears as an exact literal, or matches a
        format pattern such as Cast.%d.Name.</returns>"""
        if name in ALLOW_UNSET_SETTINGS or name in exact:
            return True
        return any(p.match(name) for p in patterns)

    bool_read = names(r"Skin\.HasSetting\(([A-Za-z0-9_]+)\)")
    bool_set = names(r"Skin\.(?:SetBool|ToggleSetting|Reset)\(([A-Za-z0-9_]+)")
    for key in sorted(bool_read):
        if key not in bool_set and not mentioned(key):
            findings.append("setting {0} is read in {1} but never set anywhere".format(
                key, sorted(bool_read[key])))
    str_read = names(r"Skin\.String\(([A-Za-z0-9_]+)\)")
    str_set = names(r"Skin\.(?:SetString|SetImage|SetPath|SetNumeric|SetColor|Reset)\(([A-Za-z0-9_]+)")
    for key in sorted(str_read):
        if key not in str_set and not mentioned(key):
            findings.append("skin string {0} is read in {1} but never written anywhere".format(
                key, sorted(str_read[key])))
    prop_read = names(r"Window\((?:home|10000|Home)\)\.Property\(([A-Za-z0-9_.]+)\)")
    xml_set = set(re.findall(r"SetProperty\(([A-Za-z0-9_.]+),", "\n".join(xml_text.values())))
    for key in sorted(prop_read):
        if key.startswith(ALLOW_PROPERTY_PREFIXES) or key in xml_set:
            continue
        if mentioned(key):
            continue
        findings.append("Home property {0} is read in {1} but service.py never writes it".format(
            key, sorted(prop_read[key])))
    return findings


def check_visual(trees):
    """<summary>Colours, fonts, textures and disabledcolor.</summary>
    <param name="trees">Parsed files.</param>
    <returns>Findings: a colour name not in colors/defaults.xml, a font not in
    Font.xml, a texture file not under media/, and a focusable control that
    can be disabled but carries no disabledcolor (Kodi then draws no text).</returns>"""
    findings = []
    colours = set(re.findall(r'<color name="([^"]+)"', _read(COLOURS)))
    fonts = set(re.findall(r"<name>([^<]+)</name>", _read(os.path.join(XML_DIR, "Font.xml"))))
    media = set()
    for root, _dirs, files in os.walk(MEDIA):
        for fname in files:
            media.add(os.path.relpath(os.path.join(root, fname), MEDIA))
    for path in _xml_files():
        text = _read(path)
        base = os.path.basename(path)
        for m in re.finditer(r"<(%s)>([^<]*)</\1>" % "|".join(COLOUR_TAGS), text):
            value = m.group(2).strip()
            if value and not value.startswith("$") and not re.fullmatch(r"[0-9A-Fa-f]{8}", value) and value not in colours:
                findings.append("{0}: colour {1} is not defined".format(base, value))
        for m in re.finditer(r'colordiffuse="([^"]*)"', text):
            value = m.group(1).strip()
            if value and not value.startswith("$") and not re.fullmatch(r"[0-9A-Fa-f]{8}", value) and value not in colours:
                findings.append("{0}: colordiffuse {1} is not defined".format(base, value))
        for m in re.finditer(r"<font>([^<]*)</font>", text):
            value = m.group(1).strip()
            if value and not value.startswith("$") and value not in fonts:
                findings.append("{0}: font {1} is not defined".format(base, value))
        for m in re.finditer(r"<(%s)[^>]*>([^<$]*)</\1>" % "|".join(TEXTURE_TAGS), text):
            value = m.group(2).strip()
            if (value and value not in ALLOW_TEXTURES and "://" not in value
                    and not value.startswith("Default") and value not in media):
                findings.append("{0}: texture {1} is not under media/".format(base, value))
    defs = _include_defs(trees)
    for name, tree in trees.items():
        root = tree.getroot()
        if root.tag != "window":
            continue
        for control in _expand(root, defs, {}).iter("control"):
            if control.get("type") in NEEDS_DISABLEDCOLOR and control.find("disabledcolor") is None:
                if (name, control.get("id") or "") not in ALLOW_NO_DISABLEDCOLOR:
                    findings.append("{0}: {1} {2} has no disabledcolor".format(
                        name, control.get("type"), control.get("id") or "(no id)"))
    return findings


def _class_members(classes, name, seen=()):
    """<summary>Every attribute an instance of one module class can answer for.</summary>
    <param name="classes">dict of class name to its ast.ClassDef, module level classes only.</param>
    <param name="name">Class to describe.</param>
    <param name="seen">Classes already visited, so a base class cycle cannot recurse for ever.</param>
    <returns>Set of names: methods, class level assignments, every self attribute
    the class's own methods store, the same for each base class defined in this
    module, and that base's ALLOW_INHERITED entry when a base class lives outside it.</returns>
    <remarks>A base such as xbmc.Monitor or BaseHTTPRequestHandler is not in this
    tree, so its members cannot be read from source; the allowance names the few
    that are used, per base class.</remarks>"""
    node = classes[name]
    found = set()
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.add(item.name)
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    found.add(target.id)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            found.add(item.target.id)
    for n in ast.walk(node):
        if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id == "self" and isinstance(n.ctx, ast.Store)):
            found.add(n.attr)
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id in classes and base.id not in seen:
            found |= _class_members(classes, base.id, seen + (name,))
        elif not (isinstance(base, ast.Name) and base.id == "object"):
            short = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
            found |= ALLOW_INHERITED.get(short, set())
    return found


def _unresolved_names(source, tree, label="service.py"):
    """<summary>Every name the module reads that nothing binds.</summary>
    <param name="source">Module source text.</param>
    <param name="tree">The same source parsed by ast, used only for line numbers.</param>
    <param name="label">The file name, for the symbol table only.</param>
    <returns>Sorted list of (line, scope name, name).</returns>
    <remarks>Uses the compiler's own symbol table rather than a hand kept walk,
    so comprehension variables, closures, except and with targets, lambdas and
    global declarations are scoped exactly as Python scopes them. A name read
    in a scope is resolved when that scope binds it, an enclosing function
    does, the module binds it anywhere, or it is a builtin. That covers a
    call, a thread target, a table entry and a plain read alike, at module
    level as well as inside functions. It does not prove the order things are
    defined in, only that a definition exists.</remarks>"""
    top = symtable.symtable(source, label, "exec")
    known = set(dir(builtins)) | MODULE_NAMES

    def bound_here(sym):
        """<summary>Whether a scope binds a name itself: by assignment, import,
        parameter, or a def or class statement.</summary>
        <param name="sym">A symtable Symbol.</param>
        <returns>True when the scope binds it.</returns>"""
        return sym.is_assigned() or sym.is_imported() or sym.is_parameter() or sym.is_namespace()

    tables, stack = [], [top]
    while stack:
        table = stack.pop()
        tables.append(table)
        stack.extend(table.get_children())
    for sym in top.get_symbols():
        if bound_here(sym):
            known.add(sym.get_name())
    for table in tables:
        for sym in table.get_symbols():
            # "global x" inside a function, then "x = ...", binds a module name
            # that the module body itself never mentions.
            if sym.is_declared_global() and sym.is_assigned():
                known.add(sym.get_name())
    # Where each name is read, for the line shown in a finding: reads at
    # module level apart from the rest, and the last line of every scope, so
    # a finding points inside the scope it belongs to.
    loads = collections.defaultdict(list)
    top_loads = collections.defaultdict(list)
    ends = {}
    scoped = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            loads[n.id].append(n.lineno)
        elif isinstance(n, scoped):
            ends[(n.lineno, getattr(n, "name", "lambda"))] = n.end_lineno
    stack = list(ast.iter_child_nodes(tree))
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            top_loads[n.id].append(n.lineno)
        if not isinstance(n, scoped):
            stack.extend(ast.iter_child_nodes(n))
    found = set()
    for table in tables:
        for sym in table.get_symbols():
            name = sym.get_name()
            if (not sym.is_referenced() or name in known or name in CLASS_SCOPE_NAMES
                    or name.startswith(".")):
                continue
            if table is not top and (bound_here(sym) or sym.is_free()):
                continue
            start = 0 if table is top else table.get_lineno()
            end = ends.get((start, table.get_name()), None)
            if table is top:
                lines = sorted(top_loads.get(name, [])) or sorted(loads.get(name, [])) or [1]
            else:
                lines = sorted(l for l in loads.get(name, [])
                               if l >= start and (end is None or l <= end)) or [start or 1]
            scope = "module level" if table is top else table.get_name() + "()"
            found.add((lines[0], scope, name))
    return sorted(found)


def _service_findings(source, label="service.py"):
    """<summary>Every finding for one service module's source text.</summary>
    <param name="source">The module source.</param>
    <param name="label">The file name shown in each finding.</param>
    <returns>Findings: a name that resolves to nothing (a call, a thread target,
    a table entry or a plain read, inside a function or at module level), an
    attribute of self, of an instance or of a class that the class never
    defines, a bare except:, a function without a summary tag, a mutable
    default argument.</returns>
    <remarks>Split from check_service() so the self test can feed it planted
    sources. Instances are followed where the source says what they are: a
    name assigned straight from a call to a class defined in this module, in
    the same function or at module level. That is how the service's run loop
    reaches every update method (helper = TheClass(), then helper.method()
    called outright or listed in a tuple of bound methods for a module level
    runner to call), and those calls sit behind a blanket except Exception,
    so a method removed by a range delete would otherwise fail on every tick
    in silence. Every read of an attribute counts, not only a call. A helper
    handed in as a parameter cannot be typed from the source and is not
    checked; neither is getattr() with a computed name.</remarks>"""
    findings = []
    tree = ast.parse(source)
    for line, scope, name in _unresolved_names(source, tree, label):
        findings.append("{0}:{1} {2}: {3} resolves to nothing".format(label, line, scope, name))

    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    members = {name: _class_members(classes, name) for name in classes}
    every_member = set().union(*members.values()) if members else set()
    reported = set()

    def missing(node, owner, what):
        """<summary>Record one undefined attribute, once per owner and name.</summary>
        <param name="node">The ast.Attribute that reads it.</param>
        <param name="owner">Class the attribute was looked for on.</param>
        <param name="what">The name written before the dot, for the message.</param>"""
        key = (owner, node.attr)
        if key not in reported:
            reported.add(key)
            findings.append("{0}:{1} {2}.{3} is never defined".format(label, node.lineno, what, node.attr))

    def class_of(node):
        """<summary>The module class a call expression constructs, or None.</summary>
        <param name="node">Any ast node; only a Call to a module class name counts.</param>
        <returns>The class name, or None.</returns>"""
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in classes):
            return node.func.id
        return None

    def own_nodes(scope):
        """<summary>Every node that belongs to one scope and to no scope nested in it.</summary>
        <param name="scope">The module or a function node.</param>
        <returns>Yields each node in turn.</returns>
        <remarks>The bodies of nested functions and classes are left out, so
        an instance name never leaks between scopes. Lambdas are walked into:
        they read the enclosing scope's names and have none of their own
        worth tracking.</remarks>"""
        stack = list(ast.iter_child_nodes(scope))
        while stack:
            n = stack.pop()
            yield n
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                stack.extend(ast.iter_child_nodes(n))

    def instances(scope):
        """<summary>Names a scope assigns straight from a module class's constructor.</summary>
        <param name="scope">The module or a function node.</param>
        <returns>dict of name to class name. A name the scope also assigns
        from anything else is left out, since its type is then unknown.</returns>"""
        found, rebound = {}, set()
        for n in own_nodes(scope):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                cls = class_of(n.value)
                if cls:
                    found[n.targets[0].id] = cls
                else:
                    rebound.add(n.targets[0].id)
        return {k: v for k, v in found.items() if k not in rebound}

    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    module_instances = instances(tree)
    method_owner = {}
    for cname, cnode in classes.items():
        for item in cnode.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_owner[item] = cname

    for scope in [tree] + funcs:
        local = instances(scope)
        if scope is not tree:
            stored = {n.id for n in ast.walk(scope)
                      if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            stored |= {a.arg for a in ast.walk(scope) if isinstance(a, ast.arg)}
            for name, cls in module_instances.items():
                if name not in stored:
                    local.setdefault(name, cls)
        owner = method_owner.get(scope)
        for n in own_nodes(scope):
            if not (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)):
                continue
            if isinstance(n.ctx, ast.Store):
                continue
            base = n.value.id
            if base == "self" and scope is not tree:
                allowed = members[owner] if owner else every_member
                if n.attr not in allowed:
                    missing(n, owner or "self", "self")
            elif base in local:
                if n.attr not in members[local[base]]:
                    missing(n, local[base], base)
            elif base in classes:
                if n.attr not in members[base]:
                    missing(n, base, base)

    for func in funcs:
        docstring = ast.get_docstring(func)
        if not docstring or "<summary>" not in docstring:
            findings.append("{0}:{1} {2}(): no <summary> doc comment".format(label, func.lineno, func.name))
        for default in func.args.defaults + func.args.kw_defaults:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                findings.append("{0}:{1} {2}(): mutable default argument".format(label, func.lineno, func.name))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            findings.append("{0}:{1} bare except:".format(label, node.lineno))
    return findings


def _api_findings(api_source, service_source, api_label="lists_api.py",
                  cls_name=API_HELPER_CLASS, param=API_HELPER_PARAM):
    """<summary>Every attribute the API module reads off the helper it is handed
    that the helper's class never defines.</summary>
    <param name="api_source">The API module's source.</param>
    <param name="service_source">The service module's source, which defines the helper class.</param>
    <param name="api_label">The API file name shown in each finding.</param>
    <param name="cls_name">The helper class, as named in the service module.</param>
    <param name="param">The name the helper arrives under in the API module.</param>
    <returns>Findings, one per attribute name, with the line it is first read on.</returns>
    <remarks>_service_findings cannot type a helper handed in as a parameter, so
    without this a method renamed or range deleted in service.py would only show
    as a 500 behind the API's blanket except, the same silence the service
    check exists to break. A missing helper class is itself a finding.</remarks>"""
    classes = {n.name: n for n in ast.parse(service_source).body if isinstance(n, ast.ClassDef)}
    if cls_name not in classes:
        return ["{0}: the service defines no class {1} for the API's {2}".format(
            api_label, cls_name, param)]
    members = _class_members(classes, cls_name)
    findings, reported = [], set()
    for node in ast.walk(ast.parse(api_source)):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == param and isinstance(node.ctx, ast.Load)
                and node.attr not in members and node.attr not in reported):
            reported.add(node.attr)
            findings.append("{0}:{1} {2}.{3} is not defined on {4}".format(
                api_label, node.lineno, param, node.attr, cls_name))
    return findings


def check_service():
    """<summary>service.py and lists_api.py resolve: every name each reads and every
    helper each calls exists, every function carries a summary, and every attribute
    the API reads off the helper is one the service's helper class defines.</summary>
    <returns>The findings of _service_findings() for both modules and of
    _api_findings() for the pair.</returns>
    <remarks>This is the check that would have caught the dead service of
    September 2026, where a blanket except hid a removed helper and
    py_compile still passed. Since 0.23.0 the API module calls back into the
    helper under its own blanket except, so it is judged the same way.</remarks>"""
    service, api = _read(SERVICE), _read(API)
    return (_service_findings(service) + _service_findings(api, "lists_api.py")
            + _api_findings(api, service))


def _ignore_basename_patterns():
    """<summary>Filename patterns from the ignore files, for the walk used when git cannot list the tree.</summary>
    <returns>List of fnmatch patterns tested against a bare filename: root
    anchored plain names with the slash dropped, and unanchored patterns that
    hold no slash. Directory rules and negations are left out.</returns>"""
    patterns = []
    for rel in (".gitignore", os.path.join(".git", "info", "exclude")):
        path = os.path.join(REPO, rel)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith(("#", "!")) or line.endswith("/"):
                    continue
                if line.startswith("/"):
                    line = line[1:]
                if "/" not in line:
                    patterns.append(line)
    return patterns


def _shipped_files():
    """<summary>Every file that ships: what git tracks plus anything new that git does not ignore.</summary>
    <returns>Sorted list of paths relative to the repo root.</returns>
    <remarks>The source zip and the publish stage are built from the working
    tree and must equal git's list, so git's list is the file set, with new
    files not yet added counted in so they are judged before they are
    committed. The local only notes and tooling are ignored by git and so are
    never read here, which is also why no local only filename has to be
    written into this file. Without git (a source zip unpacked somewhere)
    the tree is walked instead, dot folders, caches and the output folders
    left out and the ignore file patterns applied by filename.</remarks>"""
    try:
        out = subprocess.run(["git", "-C", REPO, "ls-files", "-z", "--cached", "--others",
                              "--exclude-standard"], capture_output=True, check=True).stdout
        names = {p for p in out.decode("utf-8", "surrogateescape").split("\0") if p}
        return sorted(p for p in names if os.path.isfile(os.path.join(REPO, p)))
    except (OSError, subprocess.CalledProcessError):
        pass
    patterns = _ignore_basename_patterns()
    names = []
    for root, dirs, files in os.walk(REPO):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"
                   and d not in ("Skin Dist", "Skin Git")]
        for fname in files:
            if any(fnmatch.fnmatch(fname, p) for p in patterns):
                continue
            names.append(os.path.relpath(os.path.join(root, fname), REPO))
    return sorted(names)


def _house_patterns():
    """<summary>The compiled patterns of the house rules, assembled at run time.</summary>
    <returns>(literal dash characters, escaped dash regex, attribution regex).</returns>
    <remarks>Nothing here is written out whole, so this file passes its own
    check and the publish scan: the escaped forms are joined from halves and
    the attribution words from fragments.</remarks>"""
    amp, bs = "&", "\\"
    escaped = [amp + "mdash;", amp + "ndash;", amp + "#" + "8212;", amp + "#" + "8211;",
               amp + "#" + "x2014;", amp + "#" + "x2013;", bs + "u2014", bs + "u2013"]
    dash_escaped = re.compile("|".join(re.escape(e) for e in escaped), re.IGNORECASE)
    attribution = re.compile("|".join(("cl" + "aude", "anthr" + "opic", "co-auth" + "ored-by",
                                       "generated " + "with")), re.IGNORECASE)
    return (chr(0x2014), chr(0x2013)), dash_escaped, attribution


def _house_findings(rel, data):
    """<summary>House rule findings for one file's bytes.</summary>
    <param name="rel">Path shown in the findings.</param>
    <param name="data">The file's raw bytes.</param>
    <returns>Findings with file and line: an em or en dash, an escaped form
    of one, an authorship trailer or tool attribution, and a file that is
    not UTF-8 text at all.</returns>
    <remarks>A file that will not decode is a finding, never a skip: until
    02/10/2026 it was passed over in silence, and a text file saved in a
    legacy code page was then invisible to this check and to every grep in
    the publish scan. Known binary types are left out by extension before
    this is called.</remarks>"""
    findings = []
    if b"\0" in data:
        return ["{0}: NUL byte in a text file, so no content check can read it".format(rel)]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return ["{0}: not valid UTF-8 text (byte {1}), so no content check can read it".format(
            rel, exc.start)]
    dashes, dash_escaped, attribution = _house_patterns()
    for number, line in enumerate(text.splitlines(), 1):
        if any(ch in line for ch in dashes):
            findings.append("{0}:{1}: em or en dash".format(rel, number))
        if dash_escaped.search(line):
            findings.append("{0}:{1}: escaped em or en dash".format(rel, number))
        if attribution.search(line):
            findings.append("{0}:{1}: authorship trailer or tool attribution".format(rel, number))
    return findings


def check_house_rules():
    """<summary>No em or en dash, in any spelling, and no authorship trailer or tool attribution in anything that ships.</summary>
    <returns>Findings with file and line.</returns>
    <remarks>Every shipped text file is read whatever its type: scripts,
    markdown at any depth, the dot files, the licence texts. Only the binary
    types in BINARY_EXTS are left out.</remarks>"""
    findings = []
    for rel in _shipped_files():
        if rel.lower().endswith(BINARY_EXTS):
            continue
        with open(os.path.join(REPO, rel), "rb") as handle:
            findings += _house_findings(rel.replace(os.sep, "/"), handle.read())
    return findings


_SELF_TEST_SERVICE = '''
import threading
TABLE = {"a": 1}
def _worker():
    """<summary>w</summary>"""
class Helper(object):
    """<summary>h</summary>"""
    LIMIT = 3
    def tick(self):
        """<summary>t</summary>"""
        self.count = self.LIMIT
        return self.count
def run():
    """<summary>r</summary>"""
    helper = Helper()
    handlers = (helper.tick,)
    try:
        helper.tick()
        for handler in handlers:
            handler()
    except Exception:
        pass
    threading.Thread(target=_worker).start()
    return TABLE["a"] + Helper.LIMIT
if __name__ == "__main__":
    run()
'''

# An API module handed an instance of the sample's Helper, as lists_api.py is
# handed the service's FunctionalHelper.
_SELF_TEST_API = '''
def handle(helper):
    """<summary>h</summary>"""
    return helper.tick() + helper.LIMIT
'''


def check_self_test():
    """<summary>Prove the service and house rule checks still catch what they exist to catch.</summary>
    <returns>Findings: one per planted defect that was NOT reported, or a
    clean sample that was.</returns>
    <remarks>A check that quietly stopped seeing a class of mistake is worse
    than no check, and both of these have done so before (helper calls made
    through an instance, escaped dashes, files in a legacy code page). The
    cases are tiny and run on every build. Each planted source differs from
    the clean one by a single rename.</remarks>"""
    findings = []
    if _service_findings(_SELF_TEST_SERVICE):
        findings.append("self test: the clean service sample was reported: {0}".format(
            _service_findings(_SELF_TEST_SERVICE)[:2]))
    planted = (
        ("a method removed, still called through the instance", "helper.tick()", "helper.gone()"),
        ("a handler removed, still listed in a tuple of bound methods",
         "(helper.tick,)", "(helper.gone,)"),
        ("the module level call target removed", "def run():", "def run_gone():"),
        ("a thread target that no longer exists", "target=_worker", "target=_gone"),
        ("a table that no longer exists", 'TABLE["a"]', 'GONE["a"]'),
        ("a self attribute that is never defined", "return self.count", "return self.gone"),
        ("a class attribute that is never defined", "Helper.LIMIT\n", "Helper.GONE\n"),
    )
    for label, old, new in planted:
        source = _SELF_TEST_SERVICE.replace(old, new)
        if source == _SELF_TEST_SERVICE or not _service_findings(source):
            findings.append("self test: service check missed {0}".format(label))
    # The same checks over a second module, and the helper attribute check
    # between the two.
    if _service_findings(_SELF_TEST_API, "api.py"):
        findings.append("self test: the clean API sample was reported: {0}".format(
            _service_findings(_SELF_TEST_API, "api.py")[:2]))
    if _api_findings(_SELF_TEST_API, _SELF_TEST_SERVICE, "api.py", "Helper", "helper"):
        findings.append("self test: the clean API sample's helper reads were reported")
    planted_api = (
        ("a helper method removed, still called from the API module",
         "helper.tick()", "helper.gone()"),
        ("a helper class attribute removed, still read from the API module",
         "helper.LIMIT", "helper.GONE"),
    )
    for label, old, new in planted_api:
        source = _SELF_TEST_API.replace(old, new)
        if source == _SELF_TEST_API or not _api_findings(
                source, _SELF_TEST_SERVICE, "api.py", "Helper", "helper"):
            findings.append("self test: API helper check missed {0}".format(label))
    source = _SELF_TEST_API.replace('"""<summary>h</summary>"""', '"""h"""')
    found = _service_findings(source, "api.py")
    if not found or not found[0].startswith("api.py:"):
        findings.append("self test: service check over a second module missed a "
                        "function without a summary, or did not name that file")
    amp, bs = "&", "\\"
    house = (
        ("an em dash", ("a " + chr(0x2014) + " b").encode("utf-8")),
        ("an en dash", ("a " + chr(0x2013) + " b").encode("utf-8")),
        ("a named dash entity", ("a " + amp + "mdash; b").encode("utf-8")),
        ("a decimal dash entity", ("a " + amp + "#" + "8211; b").encode("utf-8")),
        ("a hex dash entity", ("a " + amp + "#" + "x2014; b").encode("utf-8")),
        ("a backslash escaped dash", ("a " + bs + "u2013 b").encode("utf-8")),
        ("an authorship trailer", ("Co-Auth" + "ored-By: someone").encode("utf-8")),
        ("a legacy code page file", b"plain text \x97 more"),
        ("a NUL byte", b"plain text \x00 more"),
    )
    for label, data in house:
        if not _house_findings("self-test", data):
            findings.append("self test: house rules missed {0}".format(label))
    if _house_findings("self-test", "plain text, nothing to see here\n".encode("utf-8")):
        findings.append("self test: house rules reported a clean line")
    return findings


def main():
    """<summary>Run every check, print the findings, exit 1 if there were any.</summary>
    <returns>Process exit status: 0 clean, 1 findings.</returns>
    <remarks>The self test runs first and on every run, so a gate that has
    lost its teeth fails the build before its verdict is trusted.</remarks>"""
    trees, findings = _trees()
    results = [("self test", check_self_test()), ("well formed", findings)]
    if not findings:
        results += [("includes", check_includes(trees)),
                    ("strings", check_strings()),
                    ("navigation", check_navigation(trees)),
                    ("settings drift", check_settings_drift()),
                    ("visual", check_visual(trees)),
                    ("service", check_service()),
                    ("house rules", check_house_rules())]
    total = 0
    for name, found in results:
        print("{0:15s} {1}".format(name, "clean" if not found else "{0} finding(s)".format(len(found))))
        for item in found:
            print("    " + item)
        total += len(found)
    print("checks: {0}".format("all clean" if not total else "{0} finding(s)".format(total)))
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
