"""What puddletag does at startup with an unusual profile or system: menus
and shortcuts files edited by hand under an older version, or that it
can't read or that name what it lacks, keys set in the menus file, and a
filesystem whose encoding is ASCII. menus.txt describes what an upgrade
keeps and the keys in the menus file; the docs don't describe the rest,
and the tests show what puddletag does, as the maintainer decided.
Synthetic files; the older version's files are 2.5.0's own
(tests/data/v33) with synthetic hand edits.
"""

import json
import os
import re
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QMessageBox

import puddlestuff
from puddlestuff import audioinfo, constants
from puddlestuff import loadshortcuts as ls
from puddlestuff.puddleobjects import PuddleConfig

pytestmark = pytest.mark.ui

Alt = Qt.KeyboardModifier.AltModifier
Ctrl = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
Ok = QMessageBox.StandardButton.Ok
SHIPPED = Path(puddlestuff.__file__).parent / 'data' / 'shortcuts'
V33 = Path(__file__).parents[1] / 'data' / 'v33'


def config_file(name, data):
    """Writes data as the config folder's file called name, as a hand edit
    leaves it."""
    with open(os.path.join(constants.CONFIGDIR, name), 'w', encoding='utf-8') as f:
        json.dump(data, f)
    return data


def version_33(name):
    """The menus or shortcuts file that puddletag 2.3.0 to 2.5.0 installed."""
    return json.loads((V33 / name).read_text(encoding='utf-8'))


def all_cells_selected(mainwin):
    model = mainwin._table.model()
    return len(mainwin._table.selectionModel().selectedIndexes()) == model.rowCount() * model.columnCount()


def shortcuts_with(name, **values):
    """The shipped shortcuts file with these values changed in the action
    called name, as a hand edit leaves it. Synthetic."""
    data = json.loads(SHIPPED.read_text())
    [entry] = [entry for entry in data.values() if entry.get('name') == name]
    entry.update(values)
    with open(ls.shortcut_path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, title=f'Title {i}') for i in (1, 2)]
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)
    user.activate()
    mainwin._table.setFocus()
    return paths


@pytest.fixture
def unreadable_shortcuts(clean_profile):
    """A shortcuts file cut off in the middle, written before mainwin
    builds the window. Synthetic."""
    with open(ls.shortcut_path, 'w', encoding='utf-8') as f:
        f.write('{"info": {"version": "34"}, "shortcut1": {')


@pytest.fixture
def unknown_enable_signal(clean_profile):
    shortcuts_with('Refresh &Selected', enabled='nosuchsignal')


@pytest.fixture
def unknown_command(clean_profile):
    shortcuts_with('Refresh &Selected', command='nosuchcommand')


@pytest.fixture
def ascii_filesystem(monkeypatch):
    monkeypatch.setattr(constants, 'FS_ENC', 'ascii')


def test_unreadable_shortcuts_file_is_replaced(unreadable_shortcuts, mainwin, user):
    # The docs are silent: puddletag replaces a shortcuts file it can't read
    # with the shipped one and starts, with the menus in place.
    with open(ls.shortcut_path, encoding='utf-8') as f:
        assert json.load(f) == json.loads(SHIPPED.read_text())
    assert user.action('Refresh &Selected')


def test_action_whose_enable_signal_is_unknown_stays_greyed_out(unknown_enable_signal, mainwin, user, loaded):
    # The docs are silent: a hand-edited shortcuts entry whose enable signal
    # nothing emits is disabled for good, even with a file selected.
    user.click_cell(user.cell(0, 'title'))

    assert not user.action('Refresh &Selected').isEnabled()


def test_action_whose_command_is_unknown_does_nothing(unknown_command, mainwin, user, loaded):
    # The docs are silent: a hand-edited shortcuts entry whose command its
    # control lacks does nothing when clicked.
    user.click_cell(user.cell(0, 'title'))
    user.click_menu('Refresh &Selected')

    assert [audioinfo.Tag(str(p))['title'] for p in loaded] == [['Title 1'], ['Title 2']]
    assert mainwin._table.model().rowCount() == 2


def test_ascii_filesystem_warns_at_startup(ascii_filesystem, mainwin, listed):
    # The docs are silent: when the filesystem's encoding is ASCII, puddletag
    # warns at startup that non-ASCII names can't be handled.
    assert (
        'WARNING',
        "Your filesystem encoding was detected as ASCII. You won't be able to "
        'rename files using accented, Cyrillic or any characters outside the '
        'ASCII alphabet.',
    ) in listed()


@pytest.fixture
def menus_edited_in_2_5_0(clean_profile):
    """A 2.5.0 user's menus with Play taken out of the File menu and Select
    All put on the toolbar. Synthetic edits on the real file."""
    menus = version_33('menus')
    menus['menu']['&File'].remove('&Play')
    menus['toolbar']['&Edit'].append('Select &All')
    config_file('shortcuts', version_33('shortcuts'))
    return config_file('menus', menus)


@pytest.fixture
def key_set_by_hand_in_2_5_0(clean_profile):
    """A 2.5.0 user's shortcuts with Select All's key changed to Ctrl+Alt+A
    by hand. A synthetic edit on the real file."""
    shortcuts = version_33('shortcuts')
    [entry] = [e for e in shortcuts.values() if isinstance(e, dict) and e.get('name') == 'Select &All']
    entry['shortcut'] = 'Ctrl+Alt+A'
    config_file('menus', version_33('menus'))
    return config_file('shortcuts', shortcuts)


def test_menus_edited_by_hand_in_2_5_0_survive_the_upgrade(menus_edited_in_2_5_0, mainwin, user, loaded):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes: what you added, removed, moved or changed stays as
    # you left it, and the new version's new commands go in next to the
    # entries they followed."
    # menus.txt: "Your file as it was is kept beside it as ``menus.bak`` or
    # ``shortcuts.bak``, and **Messages** says what was merged; its details
    # list the changes of yours that couldn't be kept."
    file_menu = [a for a in mainwin.menuBar().actions() if a.text() == '&File'][0].menu()
    texts = [action.text() for action in file_menu.actions()]
    assert '&Play' not in texts
    assert 'Move to &Trash' in texts and 'Remove from &List' in texts
    user.click_toolbar('Select &All')
    assert all_cells_selected(mainwin)
    with open(ls.menu_path + '.bak', encoding='utf-8') as f:
        assert json.load(f) == menus_edited_in_2_5_0


def test_keys_set_by_hand_in_2_5_0_survive_the_upgrade(key_set_by_hand_in_2_5_0, mainwin, user, loaded):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes: what you added, removed, moved or changed stays as
    # you left it, and the new version's new commands go in next to the
    # entries they followed."
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl | Alt)
    assert all_cells_selected(mainwin)
    assert user.action('Move to &Trash').shortcut().toString() == 'Del'
    with open(ls.shortcut_path + '.bak', encoding='utf-8') as f:
        assert json.load(f) == key_set_by_hand_in_2_5_0


def test_menus_merged_at_start_are_a_notice(menus_edited_in_2_5_0, mainwin, listed):
    # menus.txt: "Your file as it was is kept beside it as ``menus.bak`` or
    # ``shortcuts.bak``, and **Messages** says what was merged; its details
    # list the changes of yours that couldn't be kept."
    [message] = [m for m in listed.messages() if m.english.startswith(f'Merged your changes to {ls.menu_path} ')]
    base = ls.without_info(ls.shipped('data:./menus', 33))
    _, notes = ls.merge_defaults(
        base, ls.without_info(menus_edited_in_2_5_0), ls.without_info(ls.shipped('data:./menus'))
    )

    assert (message.levelname, message.text()) == (
        'NOTICE',
        f'Merged your changes to {ls.menu_path} into version {ls.__version__}; the old file is {ls.menu_path}.bak',
    )
    assert message.details() == '\n'.join(notes)


@pytest.fixture(params=['lacks &Windows', 'names a menu it lacks'])
def menus_puddletag_cannot_start_with(request, clean_profile):
    """This version's menus file, as a hand edit leaves it: without the
    &Windows menu, or with the order naming a menu the file lacks.
    Synthetic."""
    menus = json.loads((SHIPPED.parent / 'menus').read_text(encoding='utf-8'))
    if request.param == 'lacks &Windows':
        menus['menuattrs']['order'].remove('&Windows')
    else:
        menus['menuattrs']['order'].append('&Missing')
    return config_file('menus', menus)


def test_menus_file_puddletag_cant_start_with_is_replaced(menus_puddletag_cannot_start_with, mainwin, listed):
    # menus.txt: "A file puddletag can't read, or one from before puddletag
    # 2.3.0, is replaced with the new version's and kept as ``.bak`` too."
    # The docs are silent on a file of this version that lacks a menu:
    # puddletag can't start with it, so it gets the same treatment, as the
    # maintainer decided.
    [warning] = [text for level, text in listed() if level == 'WARNING']

    assert warning.startswith(f"Replaced {ls.menu_path} with version {ls.__version__}: puddletag can't start with it (")
    assert warning.endswith(f'); the old file is {ls.menu_path}.bak')
    with open(ls.menu_path + '.bak', encoding='utf-8') as f:
        assert json.load(f) == menus_puddletag_cannot_start_with
    assert json.loads(Path(ls.menu_path).read_text(encoding='utf-8')) == json.loads(
        (SHIPPED.parent / 'menus').read_text(encoding='utf-8')
    )


@pytest.fixture
def key_in_the_menus_file(clean_profile):
    """This version's menus with a key for Select All in its shortcuts
    section, as a hand edit leaves it. Synthetic."""
    menus = json.loads((SHIPPED.parent / 'menus').read_text(encoding='utf-8'))
    menus['shortcuts']['Select &All'] = 'Ctrl+Alt+A'
    return config_file('menus', menus)


@pytest.fixture
def preferences_key(key_in_the_menus_file):
    """Select All's key also set in Preferences → Shortcuts. Synthetic."""
    saved = PuddleConfig(constants.USER_SHORTCUTS)
    saved.set('info', 'version', 1)
    saved.set('commands', 'Select &All', 'Ctrl+Alt+B')


def test_key_in_the_menus_file_is_the_commands_key(key_in_the_menus_file, mainwin, user, loaded):
    # menus.txt: "Its ``shortcuts`` section can give a command a key, by the
    # command's name."
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl | Alt)

    assert all_cells_selected(mainwin)


def test_key_set_in_preferences_wins_over_the_menus_file(preferences_key, mainwin, user, loaded):
    # menus.txt: "A key set in Preferences (Shortcuts) wins over the one in
    # these files."
    assert user.action('Select &All').shortcut().toString() == 'Ctrl+Alt+B'

    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_B, Ctrl | Alt)

    assert all_cells_selected(mainwin)


def test_shipped_menus_name_only_commands_the_window_has(mainwin):
    # menus.txt: "puddletag reads its menus, its toolbar and the File-View's
    # right-click menu from ``~/.config/puddletag/menus``, ..."
    from puddlestuff.puddletag import status

    texts = {action.text() for action in status['actions']}
    menus = json.loads((SHIPPED.parent / 'menus').read_text(encoding='utf-8'))
    names = {name for section in ('menu', 'toolbar') for items in menus[section].values() for name in items}
    names |= set(menus['table']['order'])
    # Music Library's entry joins the Windows menu once a library loads.
    assert sorted(names - texts - {'Music Library', 'separator', 'widget-patterncombo'}) == []


SETTINGS_CUT_SHORT = '{"main": {"lastfolder": "/x", "maximized": false}, "tags": {"a": 1'


def kept_copy(name):
    """The copy of the config folder's file called name that puddletag
    kept, renamed, when it couldn't read it."""
    [kept] = [
        entry
        for entry in os.listdir(constants.CONFIGDIR)
        if re.fullmatch(re.escape(name) + r'\.bad-\d{8}-\d{6}', entry)
    ]
    return os.path.join(constants.CONFIGDIR, kept)


@pytest.fixture(params=['confirmations', 'puddletag.conf'])
def damaged_settings(request, clean_profile):
    """A settings file cut off in the middle, as a crash during a save
    leaves it, written before mainwin builds the window: puddletag.conf
    is read first at start-up, confirmations near the end, after the
    warning about an ASCII filesystem. Synthetic."""
    with open(os.path.join(constants.CONFIGDIR, request.param), 'w', encoding='utf-8') as f:
        f.write(SETTINGS_CUT_SHORT)
    return request.param


def test_settings_file_it_cannot_read_is_kept_and_named(damaged_settings, mainwin, listed, qtbot):
    # menus.txt: "One it can't read, cut short by a crash or broken by a hand
    # edit, is renamed with ``.bad-`` and the date and time added to its name
    # (``puddletag.conf.bad-20261129-164500``), so nothing saves over it:
    # puddletag goes on without what the file held, and, once its window is
    # up, names the file and what was wrong in **Messages**."
    kept = kept_copy(damaged_settings)
    [(level, text)] = [m for m in listed() if m[0] == 'WARNING']

    assert os.path.join(constants.CONFIGDIR, damaged_settings) in text
    assert kept in text
    assert Path(kept).read_text(encoding='utf-8') == SETTINGS_CUT_SHORT
    qtbot.waitUntil(mainwin._messages.isVisible)


def test_settings_file_it_cannot_read_is_named_once(damaged_settings, mainwin, listed, restart):
    # The docs are silent: once the file is renamed, the next start finds
    # nothing damaged and names nothing, as the maintainer decided.
    restart()

    assert [m for m in listed() if m[0] == 'WARNING'] == []


NOT_UTF8 = b'Caf\xe9,x,y\nPop\n'


@pytest.fixture(params=['genres', 'mappings', 'masstagging/order', 'usertags'])
def settings_not_utf8(request, clean_profile):
    """A settings file saved in Latin-1, as an editor set to it leaves it.
    Synthetic."""
    path = Path(constants.CONFIGDIR) / request.param
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(NOT_UTF8)
    return path


def test_settings_file_not_in_utf8_is_kept_and_named(settings_not_utf8, mainwin, listed, qtbot):
    # menus.txt: "One it can't read, cut short by a crash or broken by a hand
    # edit, is renamed with ``.bad-`` and the date and time added to its name
    # (``puddletag.conf.bad-20261129-164500``), so nothing saves over it:
    # puddletag goes on without what the file held, and, once its window is
    # up, names the file and what was wrong in **Messages**."
    assert mainwin.isVisible()
    [kept] = settings_not_utf8.parent.glob(settings_not_utf8.name + '.bad-*')
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING']

    assert kept.read_bytes() == NOT_UTF8
    assert message.text() == (
        f"Couldn't read {settings_not_utf8}, so puddletag goes on without the settings it holds; it is kept as {kept}"
    )
    assert "can't decode byte 0xe9" in message.details()
    qtbot.waitUntil(mainwin._messages.isVisible)


@pytest.fixture
def id3v1_choice_saved_as_text(clean_profile):
    """The ID3v1 choice saved as text where a number goes, as a hand edit
    leaves it. Synthetic."""
    config_file('puddletag.conf', {'id3tags': {'v1_option': 'big'}})


def test_choice_saved_as_text_starts_with_the_default(id3v1_choice_saved_as_text, mainwin, user):
    # preferences.txt, ID3: "Create an ID3v1 tag if it's not present.
    # Otherwise update it. This is the default." The docs are silent on a
    # saved choice that isn't one: puddletag starts with the default, as
    # the maintainer decided.
    window = user.open_preferences('Tags')
    [combo] = window.stack.currentWidget().findChildren(QComboBox)
    user.close_preferences(window, 'Cancel')

    assert combo.currentText() == "Create an ID3v1 tag if it's not present. Otherwise update it."
    assert audioinfo.id3.v1_option == 2
