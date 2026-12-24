"""The Keyboard shortcuts page and the keys in the Menus page's headings
(shortcuts.txt, menus.txt), as docs/default_keys.py makes them, when the
docs are built, from the files puddletag makes its commands and menus
from: puddlestuff/data/shortcuts and puddlestuff/data/menus. Inputs other
than those two files are synthetic.
"""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('default_keys', ROOT / 'docs' / 'default_keys.py')
default_keys = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(default_keys)
SHORTCUTS = default_keys.load('shortcuts')
MENUS = default_keys.load('menus')
# The Menus page's commands: the headings underlined with ^.
HEADINGS = re.findall(r'^(.+)\n\^{3,}$', (ROOT / 'docs' / 'source' / 'menus.txt').read_text(encoding='utf-8'), re.M)


def command(name, key=None):
    """A data/shortcuts entry (synthetic)."""
    entry = {'command': 'synthetic', 'control': 'mainwin', 'name': name}
    if key is not None:
        entry['shortcut'] = key
    return entry


def shortcuts(*entries):
    """A data/shortcuts file holding the entries (synthetic)."""
    return {'info': {'version': '1'}, **{f'shortcut{i}': entry for i, entry in enumerate(entries, 1)}}


def menus(menu, order=None, **sections):
    """A data/menus file with these menus, in the order given or else in
    menu's, and any other sections (synthetic)."""
    return {'menu': menu, 'menuattrs': {'order': order or list(menu)}, **sections}


def menu_entries():
    """The names the shipped menus list."""
    return {name for title in MENUS['menuattrs']['order'] for name in MENUS['menu'][title]}


# Each menu's commands with a key, in menu order: what the page lists.
# menus.txt's headings ("Open Folder (Ctrl+O)", "Save (Ctrl+S)", ... "Filter
# (F3)"); its bodies ("Meta+Alt+C does it too", "Ctrl+Shift++ does it too");
# faq.txt ("**Edit->Extended Tags** (Ctrl+E)"); filter.txt
# ("**Windows->Filter** or **F3**"). Move Selected Up and Down: the
# maintainer's answer, the menu's Ctrl++ and Ctrl+- (either + or -). The docs
# are silent on Paste's Shift+Ins, Ctrl+K, Ctrl+H and the Preview Mode keys:
# the menus' keys, as decided. Names are the menus' (the page's): "Select
# Next Directory" where menus.txt's heading says "Select Next Dir".
EXPECTED = [
    (
        'File',
        [
            ('Open Folder', ['Ctrl+O']),
            ('Save', ['Ctrl+S']),
            ('Play', ['Ctrl+P']),
            ('Move to Trash', ['Del']),
            ('Refresh', ['F5']),
            ('Exit', ['Ctrl+Q']),
        ],
    ),
    (
        'Edit',
        [
            ('Undo', ['Ctrl+Z']),
            ('Extended Tags', ['Ctrl+E']),
            ('Cut', ['Ctrl+X']),
            ('Copy Selection', ['Ctrl+C']),
            ('Copy All Fields', ['Ctrl+Shift+C']),
            ('Paste', ['Ctrl+V', 'Shift+Ins']),
            ('Remove Tag', ['Ctrl+R']),
            ('Select Next Directory', ['Ctrl+N']),
            ('Select Previous Directory', ['Ctrl+Shift+N']),
            ('Invert Selection', ['Ctrl+Shift+A']),
            ('Select Column', ['Alt+Shift+C', 'Meta+Alt+C']),
            ('Select All', ['Ctrl+A']),
            ('Move Selected Up', ['Ctrl++']),
            ('Move Selected Down', ['Ctrl+-']),
            ('Increase Font', ['Ctrl+=', 'Ctrl+Shift++']),
            ('Decrease Font', ['Ctrl+Shift+-']),
        ],
    ),
    ('Convert', [('File->Tag', ['Ctrl+T']), ('Tag->File', ['Ctrl+F'])]),
    ('Tools', [('Autonumbering Wizard...', ['Ctrl+K']), ('Replace...', ['Ctrl+H'])]),
    (
        'Preview Mode',
        [
            ('Enable Preview Mode', ['Ctrl+Shift+P']),
            ('Undo Last Clear', ['Ctrl+Shift+Z']),
            ('Write Previews', ['Ctrl+W']),
            ('Clear Selected Files', ['Ctrl+Shift+F']),
        ],
    ),
    ('Windows', [('Filter', ['F3'])]),
]

# The first key each heading shows (menus.txt), by command name.
HEADING_KEYS = {
    '&Paste': '(Ctrl+V)',
    '&Select Column': '(Alt+Shift+C)',
    'Clear Selected &Files': '(Ctrl+Shift+F)',
    'Filter': '(F3)',
}


def test_page_lists_each_menus_keys():
    assert default_keys.menu_keys(SHORTCUTS, MENUS) == EXPECTED


def test_every_command_with_a_key_is_on_a_menu():
    # shortcuts.txt: "A command that isn't listed has no key until you
    # give it one." The page lists the menus' commands only.
    entries = [entry for section, entry in SHORTCUTS.items() if section.startswith('shortcut')]
    assert sorted(e['name'] for e in entries if e.get('shortcut') and e['name'] not in menu_entries()) == []


def test_a_command_with_two_keys_lists_both():
    # menus.txt: "Select Column (Alt+Shift+C) ... Meta+Alt+C does it too."
    found = default_keys.menu_keys(
        shortcuts(command('&Paste', ['Ctrl+V', 'Shift+Ins']), command('&Undo', 'Ctrl+Z')),
        menus({'&Edit': ['&Undo', '&Paste']}),
    )
    assert found == [('Edit', [('Undo', ['Ctrl+Z']), ('Paste', ['Ctrl+V', 'Shift+Ins'])])]


def test_names_lose_the_access_key_mark():
    # The docs are silent. A menu shows "Sa&ve playlist" as "Save playlist"
    # with the v underlined, and "&&" as one "&".
    found = default_keys.menu_keys(
        shortcuts(command('Sa&ve playlist', 'Ctrl+1'), command('Tom && &Jerry', 'Ctrl+2')),
        menus({'Ta&g Tools': ['Sa&ve playlist', 'Tom && &Jerry']}),
    )
    assert found == [('Tag Tools', [('Save playlist', ['Ctrl+1']), ('Tom & Jerry', ['Ctrl+2'])])]


def test_separators_and_commands_without_a_key_are_left_out():
    # shortcuts.txt: "A command that isn't listed has no key until you give
    # it one." Sort &By is a menu entry the shortcuts file doesn't hold; Lock
    # Layout is in no menu (the shipped files have no such command with a
    # key: test_every_command_with_a_key_is_on_a_menu).
    found = default_keys.menu_keys(
        shortcuts(command('&Add Folder'), command('&Lock Layout', 'Ctrl+L'), command('&Open', 'Ctrl+O')),
        menus({'&File': ['&Open', 'separator', '&Add Folder', 'Sort &By']}),
    )
    assert found == [('File', [('Open', ['Ctrl+O'])])]


def test_a_menu_without_a_key_is_left_out():
    # The docs are silent. A menu with no key would be an empty table.
    found = default_keys.menu_keys(
        shortcuts(command('&Open', 'Ctrl+O'), command('Remove &APEv2 Tag')),
        menus({'&File': ['&Open'], 'Ta&g Tools': ['Remove &APEv2 Tag']}),
    )
    assert found == [('File', [('Open', ['Ctrl+O'])])]


def test_menus_come_in_the_menuattrs_order():
    # menus.txt: "menuattrs and toolbarattrs give the order of the menus and
    # of the toolbar's groups". A menu menuattrs doesn't name isn't shown.
    found = default_keys.menu_keys(
        shortcuts(command('&Hidden', 'Ctrl+J'), command('&Open', 'Ctrl+O'), command('&Undo', 'Ctrl+Z')),
        menus({'&Edit': ['&Undo'], '&File': ['&Open'], '&Hidden menu': ['&Hidden']}, order=['&File', '&Edit']),
    )
    assert found == [('File', [('Open', ['Ctrl+O'])]), ('Edit', [('Undo', ['Ctrl+Z'])])]


def test_a_window_takes_its_key_from_winshortcuts():
    # menus.txt: "Filter (F3)": a tool window's key is in the menus file's
    # winshortcuts, by the window's name.
    found = default_keys.menu_keys(
        shortcuts(command('&Open', 'Ctrl+O')),
        menus({'&Windows': ['Filter', 'Tag Panel']}, winshortcuts={'Filter': 'F3'}),
    )
    assert found == [('Windows', [('Filter', ['F3'])])]


def test_the_menus_shortcuts_section_gives_a_command_its_key():
    # menus.txt: "Its shortcuts section can give a command a key, by the
    # command's name, the same in every language." The docs are silent on a
    # command that has a key already: the section's key replaces it, as
    # decided.
    found = default_keys.menu_keys(
        shortcuts(command('&Open', 'Ctrl+O'), command('&Play')),
        menus({'&File': ['&Open', '&Play']}, shortcuts={'&Open': 'Ctrl+Alt+O', '&Play': 'Ctrl+P'}),
    )
    assert found == [('File', [('Open', ['Ctrl+Alt+O']), ('Play', ['Ctrl+P'])])]


def test_page_writes_a_table_per_menu():
    # The docs are silent: the page's layout, as decided. A table per menu,
    # each key as :kbd:, markup characters in a name escaped.
    lines = default_keys.page(
        shortcuts(
            command('&Open', 'Ctrl+O'),
            command('Copy *&All*', 'Ctrl+Shift+C'),
            command('Fi&le->Tag', ['Ctrl+T', 'Shift+Ins']),
        ),
        menus({'&File': ['&Open', 'separator', 'Fi&le->Tag', 'Copy *&All*']}),
    )
    assert lines == [
        'File',
        '----',
        '',
        '.. list-table::',
        '   :header-rows: 1',
        '',
        '   * - Command',
        '     - Keys',
        '   * - Open',
        '     - :kbd:`Ctrl+O`',
        '   * - File->Tag',
        '     - :kbd:`Ctrl+T` or :kbd:`Shift+Ins`',
        '   * - Copy \\*All\\*',
        '     - :kbd:`Ctrl+Shift+C`',
        '',
    ]


def test_heading_key_is_the_commands_first_key():
    # menus.txt: "Paste (Ctrl+V)", "Select Column (Alt+Shift+C)", "Filter
    # (F3)": the key the menu shows next to the command. Clear Selected
    # Files: the docs are silent; its menu's key, as decided.
    assert {name: default_keys.heading_key(SHORTCUTS, MENUS, name) for name in HEADING_KEYS} == HEADING_KEYS


@pytest.mark.parametrize('name', ['&Lock Layout', 'Synthetic command'])
def test_heading_key_of_a_command_without_a_key_stops_the_build(name):
    # The docs are silent. A heading can't show a key a command doesn't
    # have: the role reports this error, which -W makes fatal.
    with pytest.raises(ValueError, match=f'{re.escape(repr(name))} has no key'):
        default_keys.heading_key(SHORTCUTS, MENUS, name)


def test_each_menus_heading_shows_its_commands_key():
    # Each heading of a command with a key shows it, from the shipped
    # files (menus.txt's :key: role): "Each heading gives the command's key,
    # when it has one".
    keyed = sorted(name for name in default_keys.keys(SHORTCUTS, MENUS) if name in menu_entries())
    shown = sorted(name for heading in HEADINGS for name in re.findall(r':key:`([^`]+)`', heading))
    assert shown == keyed


def test_no_menus_heading_carries_a_key_by_hand():
    # A key typed into a heading goes stale when the shipped files change:
    # the headings take theirs from the files.
    typed = re.compile(r'\((?:Alt|Ctrl|Del|F\d|Meta|Shift)')
    assert [heading for heading in HEADINGS if typed.search(heading)] == []
