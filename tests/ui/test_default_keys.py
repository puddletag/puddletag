"""The keys puddletag comes with, as a user presses them: Increase Font
and Decrease Font change the File-View's text size, Move Selected Up and
Down keep their keys, no two commands share a key, and an upgrade brings
the new keys (menus.txt). The Keyboard shortcuts page lists the keys the
menus show. The keys are pressed as Qt's test platform sends
them, without a keyboard layout; what a US keyboard sends for each is in
the comments. Synthetic files.
"""

import importlib.util
import json
import os

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

import puddlestuff
from puddlestuff import audioinfo, constants
from puddlestuff import loadshortcuts as ls
from puddlestuff.puddletag import status

pytestmark = pytest.mark.ui

Alt = Qt.KeyboardModifier.AltModifier
Ctrl = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
Keypad = Qt.KeyboardModifier.KeypadModifier
Meta = Qt.KeyboardModifier.MetaModifier
Shift = Qt.KeyboardModifier.ShiftModifier
DATA = os.path.join(os.path.dirname(puddlestuff.__file__), 'data')
SPEC = importlib.util.spec_from_file_location(
    'default_keys', os.path.join(os.path.dirname(__file__), os.pardir, os.pardir, 'docs', 'default_keys.py')
)
default_keys = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(default_keys)

# The keys these commands come with, the one the Edit menu shows first.
KEYS = {
    '&Decrease Font': ['Ctrl+Shift+-'],
    '&Increase Font': ['Ctrl+=', 'Ctrl+Shift++'],
    'Move Selected &Up': ['Ctrl++'],
    'Move Selected Do&wn': ['Ctrl+-'],
}
ORDER = ['01.mp3', '02.mp3', '03.mp3']
TITLES = [['Title 1'], ['Title 2'], ['Title 3']]


def keys(user, name):
    """The command's keys, as its menu item has them."""
    return [k.toString() for k in user.action(name).shortcuts()]


def shown_keys(window):
    """Each menu of the menu bar that has a command with a key: its name,
    and those commands' names and keys, as the menu shows them."""
    result = []
    for item in window.menuBar().actions():
        rows = [
            (default_keys.plain(action.text()), [key.toString() for key in action.shortcuts()])
            for action in item.menu().actions()
            if action.shortcuts()
        ]
        if rows:
            result.append((default_keys.plain(item.text()), rows))
    return result


def order(table):
    """The File-View's files, top to bottom."""
    return [os.path.basename(audio.filepath) for audio in table.model().taginfo]


def font_size(table):
    """The point size of the File-View's text, as its first cell has it."""
    model = table.model()
    return model.data(model.index(0, 0), Qt.ItemDataRole.FontRole).pointSize()


def titles_on_disk(paths):
    return [audioinfo.Tag(str(path))['title'] for path in paths]


@pytest.fixture
def three(mainwin, make_audio, tmp_path, qtbot, user):
    """01.mp3 to 03.mp3, titled Title 1 to Title 3, the second one selected
    with a click and the File-View holding the keyboard focus; returns
    their paths."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, title=f'Title {i}') for i in (1, 2, 3)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    assert order(table) == ORDER
    user.activate()
    user.click_cell(user.cell(1, 'title'))
    assert table.selectedRows == [1]
    assert QApplication.focusWidget() is table
    return paths


DECREASE = [
    pytest.param(Key.Key_Minus, Ctrl | Shift, id='ctrl-shift-minus'),
    pytest.param(Key.Key_Minus, Ctrl | Shift | Keypad, id='ctrl-shift-keypad-minus'),
]
DOWN = [
    pytest.param(Key.Key_Minus, Ctrl, id='ctrl-minus'),
    pytest.param(Key.Key_Minus, Ctrl | Keypad, id='ctrl-keypad-minus'),
]
INCREASE = [
    pytest.param(Key.Key_Equal, Ctrl, id='ctrl-equals'),
    pytest.param(Key.Key_Plus, Ctrl | Shift, id='ctrl-shift-plus'),
    pytest.param(Key.Key_Plus, Ctrl | Shift | Keypad, id='ctrl-shift-keypad-plus'),
]
UP = [
    pytest.param(Key.Key_Plus, Ctrl, id='ctrl-plus'),
    pytest.param(Key.Key_Plus, Ctrl | Keypad, id='ctrl-keypad-plus'),
]
# What a US keyboard types with Shift.
US_SHIFTED = set('!"#$%&()*+:<>?@^_{|}~')


@pytest.fixture(
    params=[(33, False), (33, True), (36, False), (36, True)],
    ids=['2.5.0', '2.5.0 edited', '3.0.0b1', '3.0.0b1 edited'],
)
def earlier_profile(request, clean_profile):
    """The menus and shortcuts files of 2.5.0 (version 33) or 3.0.0b1 (36), as
    installed or with Select All's key changed to Ctrl+Alt+A by hand
    (synthetic edit). List it before mainwin."""
    version, edited = request.param
    files = {}
    for name in ('menus', 'shortcuts'):
        with open(os.path.join(DATA, f'{name}-{version}'), encoding='utf-8') as f:
            files[name] = json.load(f)
    if edited:
        [entry] = [e for e in files['shortcuts'].values() if isinstance(e, dict) and e.get('name') == 'Select &All']
        entry['shortcut'] = 'Ctrl+Alt+A'
    for name, data in files.items():
        with open(os.path.join(constants.CONFIGDIR, name), 'w', encoding='utf-8') as f:
            json.dump(data, f)
    return edited


def names_shift_on_shifted_symbol(key):
    """Whether the key names Shift together with a symbol a US keyboard
    types with Shift."""
    combination = key[0]
    value = combination.key().value
    return bool(combination.keyboardModifiers() & Shift) and value < 128 and chr(value) in US_SHIFTED


@pytest.mark.parametrize('key, modifier', INCREASE)
def test_increase_font_key_makes_the_text_one_point_bigger(three, mainwin, user, key, modifier):
    # "Increase Font Size (Ctrl+=)": "Makes the File-View's text one point
    # bigger. Ctrl+Shift++ does it too: on a keyboard where + needs Shift
    # (US, French), press it with the + of the numeric keypad."
    # A US keyboard sends Ctrl+= as Ctrl and its = key, a German one as
    # Ctrl+Shift+0.
    table = mainwin._table
    before = font_size(table)
    user.press(key, modifier)
    assert font_size(table) == before + 1
    assert order(table) == ORDER
    assert table.selectedRows == [1]
    assert titles_on_disk(three) == TITLES


@pytest.mark.parametrize('key, modifier', DECREASE)
def test_decrease_font_key_makes_the_text_one_point_smaller(three, mainwin, user, key, modifier):
    # "Decrease Font (Ctrl+Shift+-)": "Makes the File-View's text one point
    # smaller."
    table = mainwin._table
    before = font_size(table)
    user.press(key, modifier)
    assert font_size(table) == before - 1
    assert order(table) == ORDER
    assert table.selectedRows == [1]
    assert titles_on_disk(three) == TITLES


def test_increase_font_from_the_edit_menu(three, mainwin, user):
    # "Increase Font Size (Ctrl+=)": "Makes the File-View's text one point
    # bigger."
    table = mainwin._table
    before = font_size(table)
    user.click_menu('&Increase Font')
    assert font_size(table) == before + 1
    assert order(table) == ORDER


def test_decrease_font_from_the_edit_menu(three, mainwin, user):
    # "Decrease Font (Ctrl+Shift+-)": "Makes the File-View's text one point
    # smaller."
    table = mainwin._table
    before = font_size(table)
    user.click_menu('&Decrease Font')
    assert font_size(table) == before - 1


def test_font_commands_keys(mainwin, user):
    # "Increase Font Size (Ctrl+=)" and "Decrease Font (Ctrl+Shift+-)": the
    # first key is the one the Edit menu shows.
    assert keys(user, '&Increase Font') == KEYS['&Increase Font']
    assert keys(user, '&Decrease Font') == KEYS['&Decrease Font']


@pytest.mark.parametrize('key, modifier', UP)
def test_move_selected_up_key_moves_the_selected_file_up(three, mainwin, user, key, modifier):
    # "Move Selected Up (Ctrl++)": "Moves the selected files up
    # one row in the File-View."
    # A US keyboard sends Ctrl++ as Ctrl+Shift+=.
    table = mainwin._table
    before = font_size(table)
    user.press(key, modifier)
    assert order(table) == ['02.mp3', '01.mp3', '03.mp3']
    assert table.selectedRows == [0]
    assert font_size(table) == before
    assert titles_on_disk(three) == TITLES


@pytest.mark.parametrize('key, modifier', DOWN)
def test_move_selected_down_key_moves_the_selected_file_down(three, mainwin, user, key, modifier):
    # "Move Selected Down (Ctrl+-)": "Moves the selected files down one row
    # in the File-View."
    table = mainwin._table
    before = font_size(table)
    user.press(key, modifier)
    assert order(table) == ['01.mp3', '03.mp3', '02.mp3']
    assert table.selectedRows == [2]
    assert font_size(table) == before
    assert titles_on_disk(three) == TITLES


def test_move_commands_keys(mainwin, user):
    # "Move Selected Up (Ctrl++)" and "Move Selected Down (Ctrl+-)".
    for name in ('Move Selected &Up', 'Move Selected Do&wn'):
        assert keys(user, name) == KEYS[name]


def test_no_two_commands_share_a_key(mainwin):
    # The docs are silent. A key on two commands runs neither: in #1090 a
    # user gave a second command Ctrl+P and it "doesn't always work". So no
    # key ships on two.
    held = {}
    for action in status['actions']:
        for key in action.shortcuts():
            held.setdefault(key.toString(), []).append(action.text())
    assert {key: names for key, names in held.items() if len(names) > 1} == {}


def test_no_two_commands_save_their_keys_under_one_name(mainwin):
    # The docs are silent. Two commands saved under one name would share their keys.
    names = [ls.command_name(a) for a in status['actions']]
    assert sorted({n for n in names if names.count(n) > 1}) == []


def test_every_command_with_a_key_has_one_a_us_keyboard_types(mainwin):
    # The docs are silent. #1105's report: "Ctrl+Shift+- decreases font size,
    # Ctrl+Shift++ does nothing". On a US keyboard + is Shift+=, and Qt reads
    # Ctrl+Shift+= as Ctrl++, so a key that names Shift with a symbol typed
    # with Shift can't be pressed. A key that names the symbol without Shift
    # (Ctrl++) can: Qt adds the Shift.
    assert (
        sorted(
            a.text()
            for a in status['actions']
            if a.shortcuts() and all(names_shift_on_shifted_symbol(k) for k in a.shortcuts())
        )
        == []
    )


def test_new_key_reaches_a_profile_of_an_earlier_version(earlier_profile, mainwin, user):
    # menus.txt: "When a new version of puddletag changes these files, it keeps
    # your changes: what you added, removed, moved or changed stays as you left
    # it, and the new version's new commands go in next to the entries they
    # followed."
    assert {name: keys(user, name) for name in KEYS} == KEYS
    if earlier_profile:
        assert keys(user, 'Select &All') == ['Ctrl+Alt+A']


SELECT_COLUMN = [
    pytest.param(Alt | Shift, id='alt-shift-c'),
    pytest.param(Alt | Meta, id='meta-alt-c'),
]


@pytest.mark.parametrize('modifier', SELECT_COLUMN)
def test_select_column_keys_select_the_column(mainwin, user, make_audio, tmp_path, qtbot, modifier):
    # menus.txt: "Select Column (Alt+Shift+C) ... Selects the column of whichever
    # cell you last selected. Meta+Alt+C does it too." #273: the old key needs
    # a Meta key, which many keyboards lack.
    music = tmp_path / 'music'
    for name in ('01.mp3', '02.mp3'):
        make_audio(name, music, title=name)
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_C, modifier)
    col = user.cell(0, 'title').column()
    selected = {(i.row(), i.column()) for i in mainwin._table.selectionModel().selectedIndexes()}
    assert selected == {(0, col), (1, col)}


def test_select_column_key_reaches_a_profile_of_an_earlier_version(earlier_profile, mainwin, user):
    # menus.txt: "Select Column (Alt+Shift+C) ... Meta+Alt+C does it too." and
    # "When a new version of puddletag changes these files, it keeps your
    # changes ...". #273: the old key needs a Meta key.
    assert keys(user, '&Select Column') == ['Alt+Shift+C', 'Meta+Alt+C']


def test_shortcuts_page_lists_the_keys_the_menus_show(mainwin):
    # shortcuts.txt: "These are the keys each command comes with, menu by
    # menu. A command that isn't listed has no key until you give it one."
    # The page is made from the shipped files and lists the Preview Mode
    # keys the code gives; a key given anywhere else, or shown otherwise
    # than the files write it, differs here.
    page = default_keys.menu_keys(default_keys.load('shortcuts'), default_keys.load('menus'))
    assert shown_keys(mainwin) == page
