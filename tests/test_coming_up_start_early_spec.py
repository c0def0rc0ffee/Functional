#!/usr/bin/env python3
"""
<summary>
Spec tests for the optional Start early button in the Home window's Coming up
panel, the skin setting that shows it and its row on the settings page.
</summary>
<remarks>
Written from the brief alone, before the feature was built. It reads the skin's
XML with xml.etree and the language file as text, so no Kodi is needed. Kodi
text such as $EXP[...] and $PARAM[...] is plain text to the parser. Exits non
zero when a check fails.

Usage:
    python3 tests/test_coming_up_start_early_spec.py
</remarks>
"""

import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIN = os.path.join(ROOT, 'skin.functional')
XML_DIR = os.path.join(SKIN, 'xml')
HOME = os.path.join(XML_DIR, 'Home.xml')
SETTINGS_XML = os.path.join(XML_DIR, 'SkinSettings.xml')
STRINGS = os.path.join(SKIN, 'language', 'resource.language.en_gb', 'strings.po')
DOCS = os.path.join(ROOT, 'docs', 'SETTINGS.md')

BUTTON_ID = '9397'
SETTING = 'coming_up_start_early'
FAILURES = []


def fail(message):
    """
    <summary>Record and print one failure.</summary>
    <param name="message">What went wrong.</param>
    """
    FAILURES.append(message)
    print('FAIL: {}'.format(message))


def equal(got, want, what):
    """
    <summary>Record a failure when got differs from want.</summary>
    <param name="got">The value produced.</param>
    <param name="want">The value expected.</param>
    <param name="what">The requirement being checked.</param>
    """
    if got != want:
        fail('{}: got {!r}, want {!r}'.format(what, got, want))


def read_text(path):
    """
    <summary>Read a file as UTF-8 text, or an empty string when it is missing.</summary>
    <param name="path">The file to read.</param>
    <returns>The text.</returns>
    """
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return ''


def parse(path):
    """
    <summary>Parse an XML file.</summary>
    <param name="path">The file to parse.</param>
    <returns>The root element, or None when it cannot be parsed.</returns>
    """
    try:
        return ET.parse(path).getroot()
    except (OSError, ET.ParseError) as err:
        fail('cannot parse {}: {}'.format(os.path.basename(path), err))
        return None


def child_text(control, tag):
    """
    <summary>Text of the first direct child with the given tag.</summary>
    <param name="control">The element to look in.</param>
    <param name="tag">The child tag.</param>
    <returns>The stripped text, or None when there is no such child.</returns>
    """
    node = control.find(tag)
    if node is None:
        return None
    return (node.text or '').strip()


def find_control(root, control_id):
    """
    <summary>Find the first control with the given id attribute.</summary>
    <param name="root">The element to search.</param>
    <param name="control_id">The id as a string.</param>
    <returns>The element, or None.</returns>
    """
    for node in root.iter('control'):
        if node.get('id') == control_id:
            return node
    return None


def coming_up_group(root):
    """
    <summary>The Coming up group: the one holding the 9396 catch button directly.</summary>
    <param name="root">The Home.xml root.</param>
    <returns>The group element, or None.</returns>
    """
    for group in root.iter('control'):
        if group.get('type') != 'group':
            continue
        for node in group.findall('control'):
            if node.get('id') == '9396':
                return group
    return None


def po_entries(text):
    """
    <summary>Read a strings.po into a list of (id number, English text).</summary>
    <param name="text">The file text.</param>
    <returns>A list of (int, str) pairs, one per entry, duplicates kept.</returns>
    """
    found = []
    for match in re.finditer(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"', text):
        found.append((int(match.group(1)), match.group(2)))
    return found


def label_id(control):
    """
    <summary>The numeric string id used as a control's label.</summary>
    <param name="control">The control element, or None.</param>
    <returns>The id as an int, or None when absent or not purely numeric.</returns>
    """
    if control is None:
        return None
    text = child_text(control, 'label')
    if text is not None and re.fullmatch(r'\d+', text):
        return int(text)
    return None


def test_setting_off_by_default():
    """<summary>Nothing switches the setting on by itself: no Skin.SetBool of it anywhere.</summary>"""
    switched_on = []
    for name in sorted(os.listdir(XML_DIR)):
        if not name.endswith('.xml'):
            continue
        text = read_text(os.path.join(XML_DIR, name))
        if re.search(r'Skin\.SetBool\(\s*' + SETTING + r'\b', text):
            switched_on.append(name)
    equal(switched_on, [], 'no XML file sets {} on by itself'.format(SETTING))
    equal(SETTING in read_text(HOME), True, 'Home.xml refers to {}'.format(SETTING))


def test_button_exists_in_coming_up_group():
    """<summary>A button with id 9397 sits inside the Coming up group.</summary>"""
    root = parse(HOME)
    group = coming_up_group(root) if root is not None else None
    equal(group is not None, True, 'the Coming up group is found')
    if group is None:
        return
    button = None
    for node in group.iter('control'):
        if node.get('id') == BUTTON_ID:
            button = node
    equal(button is not None, True, 'control 9397 is inside the Coming up group')
    if button is not None:
        equal(button.get('type'), 'button', '9397 is a button')


def test_button_visible_onclick():
    """<summary>The visible condition and the onclick are exactly as specified.</summary>"""
    root = parse(HOME)
    button = find_control(root, BUTTON_ID) if root is not None else None
    equal(button is not None, True, '9397 exists')
    if button is None:
        return
    visible = child_text(button, 'visible') or ''
    parts = sorted(part.strip() for part in visible.split('+'))
    # KIDS-FENCE (07/12/2026): hidden in kids mode as well.
    equal(parts, sorted(['Skin.HasSetting({})'.format(SETTING), '$EXP[engage_list_shown]', '!$EXP[kids_hide]']),
          '9397 visible is the two conditions and the kids mode term joined with +')
    equal(child_text(button, 'onclick'), 'RunScript(service.engage,start_early)', '9397 onclick')


def test_button_label_is_string_id():
    """<summary>The label is a numeric string id whose English text is Start early.</summary>"""
    root = parse(HOME)
    button = find_control(root, BUTTON_ID) if root is not None else None
    number = label_id(button)
    equal(number is not None, True, '9397 label is a numeric string id')
    if number is None:
        return
    texts = [text for ident, text in po_entries(read_text(STRINGS)) if ident == number]
    equal(texts, ['Start early'], 'string {} reads Start early'.format(number))


def test_button_sits_in_heading_row():
    """<summary>The button is in the heading row, top 0 to 40, and ends by the rule at top 44.</summary>"""
    root = parse(HOME)
    button = find_control(root, BUTTON_ID) if root is not None else None
    equal(button is not None, True, '9397 exists')
    if button is None:
        return
    top = child_text(button, 'top')
    height = child_text(button, 'height')
    equal(bool(top and re.fullmatch(r'-?\d+', top)), True, '9397 has a numeric top')
    equal(bool(height and re.fullmatch(r'\d+', height)), True, '9397 has a numeric height')
    if top and height and re.fullmatch(r'-?\d+', top) and re.fullmatch(r'\d+', height):
        equal(0 <= int(top) <= 40, True, '9397 top {} is between 0 and 40'.format(top))
        equal(int(top) + int(height) <= 44, True,
              '9397 bottom {} does not reach the rule at 44'.format(int(top) + int(height)))


def test_button_focus_map():
    """<summary>The button's four focus targets match the list's own buttons.</summary>"""
    root = parse(HOME)
    button = find_control(root, BUTTON_ID) if root is not None else None
    equal(button is not None, True, '9397 exists')
    if button is None:
        return
    for tag, want in (('onup', '9000'), ('ondown', '9341'), ('onleft', '9028'), ('onright', '9310')):
        equal(child_text(button, tag), want, '9397 {}'.format(tag))


def test_catch_buttons():
    """<summary>9396 now goes up to 9397 and down to 9000; 9395 is unchanged.</summary>"""
    root = parse(HOME)
    if root is None:
        return
    catch_six = find_control(root, '9396')
    catch_five = find_control(root, '9395')
    equal(catch_six is not None and child_text(catch_six, 'onup'), '9397', '9396 onup')
    equal(catch_six is not None and child_text(catch_six, 'ondown'), '9000', '9396 ondown')
    equal(catch_five is not None and child_text(catch_five, 'onup'), '9000', '9395 onup')
    equal(catch_five is not None and child_text(catch_five, 'ondown'), '9000', '9395 ondown')


def test_first_line_tallup():
    """<summary>The first ComingUpLine include still passes tallup 9396.</summary>"""
    root = parse(HOME)
    if root is None:
        return
    includes = [inc for inc in root.iter('include') if inc.get('content') == 'ComingUpLine']
    equal(len(includes) > 0, True, 'ComingUpLine includes exist')
    if includes:
        params = {p.get('name'): p.get('value') for p in includes[0].findall('param')}
        equal(params.get('line'), '1', 'the first include is line 1')
        equal(params.get('tallup'), '9396', 'line 1 tallup')


def test_id_unique():
    """<summary>No other control in Home.xml, and no control in any other XML file, uses id 9397.</summary>"""
    pattern = re.compile(r'<control\b[^>]*\bid="' + BUTTON_ID + '"')
    for name in sorted(os.listdir(XML_DIR)):
        if not name.endswith('.xml'):
            continue
        text = re.sub(r'<!--.*?-->', '', read_text(os.path.join(XML_DIR, name)), flags=re.S)
        count = len(pattern.findall(text))
        if name == 'Home.xml':
            equal(count, 1, 'Home.xml defines 9397 exactly once')
        else:
            equal(count, 0, '{} defines no control 9397'.format(name))


def test_settings_row():
    """<summary>SkinSettings.xml has the radiobutton, with the right conditions, after the scroll row.</summary>"""
    root = parse(SETTINGS_XML)
    if root is None:
        return
    rows = [c for c in root.iter('control') if c.get('type') == 'radiobutton']
    scroll = [i for i, c in enumerate(rows)
              if child_text(c, 'onclick') == 'Skin.ToggleSetting(coming_up_scroll)']
    mine = [i for i, c in enumerate(rows)
            if child_text(c, 'onclick') == 'Skin.ToggleSetting({})'.format(SETTING)]
    equal(len(mine), 1, 'one radiobutton toggles {}'.format(SETTING))
    equal(len(scroll), 1, 'one radiobutton toggles coming_up_scroll')
    if len(mine) != 1 or len(scroll) != 1:
        return
    row = rows[mine[0]]
    equal(mine[0] > scroll[0], True, 'the new row comes after the coming_up_scroll row')
    equal(child_text(row, 'selected'), 'Skin.HasSetting({})'.format(SETTING), 'selected')
    equal(child_text(row, 'visible'), 'System.HasAddon(service.engage)', 'visible')
    equal(child_text(row, 'enable'), 'Skin.HasSetting(show_engage_list)', 'enable')
    equal(label_id(row) is not None, True, 'label is a numeric string id')
    ids = [c.get('id') for c in root.iter() if c.get('id') is not None]
    equal(row.get('id') is not None and ids.count(row.get('id')) == 1, True,
          'the row control id {!r} is unique in the file'.format(row.get('id')))
    number = label_id(row)
    if number is not None:
        texts = [text for ident, text in po_entries(read_text(STRINGS)) if ident == number]
        equal(texts, ['Coming up: Start early button'], 'string {} text'.format(number))


def test_strings_exist_once_and_differ():
    """<summary>Both new texts exist exactly once in strings.po, under different ids.</summary>"""
    entries = po_entries(read_text(STRINGS))
    short = [ident for ident, text in entries if text == 'Start early']
    row = [ident for ident, text in entries if text == 'Coming up: Start early button']
    equal(len(short), 1, 'Start early appears once')
    equal(len(row), 1, 'Coming up: Start early button appears once')
    if short and row:
        equal(short[0] != row[0], True, 'the two string ids differ')
    root = parse(HOME)
    button = find_control(root, BUTTON_ID) if root is not None else None
    equal(label_id(button), short[0] if len(short) == 1 else None, 'the button uses the Start early id')


def test_docs_mention():
    """<summary>docs/SETTINGS.md mentions the switch by the words Start early.</summary>"""
    equal('Start early' in read_text(DOCS), True, 'SETTINGS.md mentions Start early')


def test_setting_off_changes_nothing_else():
    """<summary>The heading 31634 and all 22 ComingUpLine includes remain, markers 9471 to 9492 in order.</summary>"""
    root = parse(HOME)
    group = coming_up_group(root) if root is not None else None
    equal(group is not None, True, 'the Coming up group is found')
    if group is None:
        return
    labels = [child_text(c, 'label') for c in group.iter('control') if c.get('type') == 'label']
    equal('31634' in labels, True, 'the heading label 31634 is present')
    includes = [inc for inc in group.iter('include') if inc.get('content') == 'ComingUpLine']
    markers = [{p.get('name'): p.get('value') for p in inc.findall('param')}.get('marker')
               for inc in includes]
    equal(markers, [str(n) for n in range(9471, 9493)], 'markers 9471 to 9492')


if __name__ == '__main__':
    for test in (test_setting_off_by_default, test_button_exists_in_coming_up_group,
                 test_button_visible_onclick, test_button_label_is_string_id,
                 test_button_sits_in_heading_row, test_button_focus_map, test_catch_buttons,
                 test_first_line_tallup, test_id_unique, test_settings_row,
                 test_strings_exist_once_and_differ, test_docs_mention,
                 test_setting_off_changes_nothing_else):
        print('running ' + test.__name__)
        test()
    if FAILURES:
        print('{} check(s) failed'.format(len(FAILURES)))
        sys.exit(1)
    print('test_coming_up_start_early_spec: all checks passed')
