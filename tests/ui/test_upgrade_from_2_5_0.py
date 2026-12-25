"""Starting this version on a profile puddletag 2.5.0 left: what a 2.5.0
user set (settings, menus and keys, an action with a key, mappings, a
Mass Tagging profile, tag source settings, the window's layout) is there
after the upgrade, or changed only as menus.txt and the CHANGELOG say an
upgrade changes it: puddletag.conf converted, the menus and shortcuts
files merged, each kept as .bak. The profiles are the real 2.5.0's,
made by tests/data/make_2_5_0_profile.py (tests/data/README.md says
how); their values, the music files and the damaged window state are
synthetic.
"""

import json
import os
import re
import shutil
from copy import deepcopy
from pathlib import Path

import mutagen.id3
import pytest
from PyQt6.QtCore import QPoint, QRect, QSettings, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QCheckBox, QDockWidget, QMenu, QMessageBox, QToolBar, QToolButton

import puddlestuff
from puddlestuff import audioinfo, confirmations, constants, puddleobjects, settings_upgrade
from puddlestuff import loadshortcuts as ls
from puddlestuff.helperwin import AutonumberDialog
from puddlestuff.mainwin.tagsources import SimpleDialog
from puddlestuff.masstag.dialogs import MassTagEdit, MassTagWindow, MTProfileEdit, TSProfileEdit
from test_extended_tags import add_field, colour, edit_field, row_of
from test_extended_tags import opened as opened_window
from test_launcher import session_log, start
from test_mass_tagging import button, click_item
from test_mass_tagging import opened as opened_modal
from test_preferences import buddy, edit_cell, find_box

pytestmark = pytest.mark.ui

Alt = Qt.KeyboardModifier.AltModifier
Area = Qt.DockWidgetArea
Ctrl = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
No = QMessageBox.StandardButton.No
Shift = Qt.KeyboardModifier.ShiftModifier
DATA = Path(puddlestuff.__file__).parent / 'data'
PROFILES = Path(__file__).parents[1] / 'data' / 'profile-2.5.0'
# The home folder 2.5.0 ran in (synthetic): paths under it are the test's own.
HOME_2_5_0 = b'/home/tester'
USER_SHORTCUTS = os.path.join(constants.CONFIGDIR, 'user_shortcuts')


def copy_profile(name):
    """Copies tests/data/profile-2.5.0/<name> into the config and data
    folders, with 2.5.0's home folder in each file replaced by the test's,
    as the same account finds them after an upgrade; returns {path: the
    bytes copied there}. The window sizes' settings are one object for the
    whole session: what it holds goes to the old folder first, and it
    reads the copied file once told to."""
    sizes = puddleobjects.winsettings.__defaults__[0]
    sizes.sync()
    home = os.environ['HOME'].encode()
    copied = {}
    for part, folder in (('config', constants.CONFIGDIR), ('data', constants.SAVEDIR)):
        shutil.rmtree(folder)
        shutil.copytree(PROFILES / name / part, folder)
        for path in sorted(Path(folder).rglob('*')):
            if path.is_file():
                data = path.read_bytes().replace(HOME_2_5_0, home)
                path.write_bytes(data)
                copied[str(path)] = data
    sizes.sync()
    return copied


def docks(win):
    """{tool window: (its area, whether it's shown, the windows sharing
    its place as tabs)}."""
    found = {dock.objectName(): dock for dock in win.findChildren(QDockWidget)}
    return {
        name: (
            win.dockWidgetArea(dock),
            dock.isVisible(),
            sorted(other.objectName() for other in win.tabifiedDockWidgets(dock)),
        )
        for name, dock in sorted(found.items())
    }


def load(mainwin, qtbot, user, folder, count):
    """Opens the folder, waits for its count files and selects the first
    row by its artist: the Title column 2.5.0 left is wider than the part
    of the File-View this layout shows."""
    mainwin.openDir(str(folder), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == count)
    user.activate()
    user.click_cell(user.cell(0, 'artist'))


def shipped(name):
    """This version's default menus or shortcuts file."""
    return json.loads((DATA / name).read_text(encoding='utf-8'))


def shown_window(qtbot, kind):
    """The visible window of this kind once it shows; closed ones stay
    among the top-level widgets."""

    def visible():
        return [w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()]

    qtbot.waitUntil(lambda: len(visible()) == 1)
    return visible()[0]


def keys(user, name):
    """The command's keys, as its menu item has them."""
    return [k.toString() for k in user.action(name).shortcuts()]


@pytest.fixture(autouse=True)
def restored_state(monkeypatch):
    """Starting on the profile sets state that outlives the test: the ID3
    options, the confirmations, the mappings, the User-Agent, Discogs'
    preferences and the window sizes. The test puts them back.
    puddletag.py registers its confirmations when first imported, which
    must not happen inside the copy."""
    import puddlestuff.puddletag  # noqa: F401
    from puddlestuff import tagsources
    from puddlestuff.tagsources import discogs

    monkeypatch.setattr(audioinfo.id3, 'v1_option', audioinfo.id3.v1_option)
    monkeypatch.setattr(audioinfo.id3, 'v2_option', audioinfo.id3.v2_option)
    monkeypatch.setattr(
        confirmations, '_confirmations', {name: list(entry) for name, entry in confirmations._confirmations.items()}
    )
    monkeypatch.setattr(audioinfo, 'mapping', audioinfo.mapping)
    monkeypatch.setattr(audioinfo, 'revmapping', deepcopy(audioinfo.revmapping))
    for cls in {kind[1] for kind in audioinfo.extensions.values()}:
        monkeypatch.setattr(cls, 'mapping', deepcopy(cls.mapping))
        monkeypatch.setattr(cls, 'revmapping', deepcopy(cls.revmapping))
    monkeypatch.setattr(discogs, 'API_KEY', discogs.API_KEY)
    monkeypatch.setattr(discogs, 'R_ID', discogs.R_ID)
    monkeypatch.setattr(tagsources, 'useragent', tagsources.useragent)
    yield
    sizes = puddleobjects.winsettings.__defaults__[0]
    sizes.clear()
    sizes.sync()


@pytest.fixture
def upgraded(clean_profile):
    """The customized 2.5.0 profile with this version's settings upgrades
    run on it, as the launcher runs them before it builds the window
    (tagsources.conf's once the language is loaded: English here);
    returns {path: bytes} as copied. List it before mainwin."""
    copied = copy_profile('customized')
    settings_upgrade.upgrade()
    settings_upgrade.upgrade_tag_sources()
    return copied


# The layout 2.5.0 left: the Filesystem window moved to the bottom and
# Mass Tagging shown, no tool windows sharing a place as tabs.
LAYOUT_2_5_0 = {
    'Actions': (Area.RightDockWidgetArea, False, []),
    'Artwork': (Area.RightDockWidgetArea, False, []),
    'Filesystem': (Area.BottomDockWidgetArea, True, []),
    'Filter': (Area.BottomDockWidgetArea, True, []),
    'Functions': (Area.RightDockWidgetArea, False, []),
    'Mass Tagging': (Area.RightDockWidgetArea, True, []),
    'Stored Tags': (Area.LeftDockWidgetArea, False, []),
    'Tag Panel': (Area.LeftDockWidgetArea, True, []),
    'Tag Sources': (Area.RightDockWidgetArea, False, []),
}
# What a first start shows (probed; the docs don't list it): the Tag Panel and the
# Filesystem on the left, the Filter at the bottom, the rest hidden.
FIRST_START = {
    'Actions': (Area.RightDockWidgetArea, False, []),
    'Artwork': (Area.RightDockWidgetArea, False, []),
    'Filesystem': (Area.LeftDockWidgetArea, True, []),
    'Filter': (Area.BottomDockWidgetArea, True, []),
    'Functions': (Area.RightDockWidgetArea, False, []),
    'Mass Tagging': (Area.RightDockWidgetArea, False, []),
    'Stored Tags': (Area.LeftDockWidgetArea, False, []),
    'Tag Panel': (Area.LeftDockWidgetArea, True, []),
    'Tag Sources': (Area.RightDockWidgetArea, False, []),
}


def test_starts_on_the_2_5_0_profile_with_notices_only(clean_profile, tmp_path):
    # menus.txt: "When a new version of puddletag keeps a setting in
    # ``puddletag.conf`` differently, its first start converts what you
    # saved, once, keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**." and "Your file as it was is kept beside it
    # as ``menus.bak`` or ``shortcuts.bak``, and **Messages** says what was
    # merged". And: "``tagsources.conf``, where the Tag Sources window keeps
    # its settings, is converted the same way, its old version kept as
    # ``tagsources.conf.bak``." The same holds for ``user_shortcuts``, where
    # the keys set in Preferences are kept.
    copy_profile('customized')
    shown, stdout = start(tmp_path)
    assert shown['title'] == 'puddletag'
    assert not [level for level, text in shown['messages'] if level in ('ERROR', 'WARNING')]
    notices = [text for level, text in shown['messages'] if level == 'NOTICE']
    assert len(notices) == 5
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when there's a notice, a warning or an error among its
    # messages": these are notices.
    assert shown['messages_open']
    assert [text for text in notices if text.startswith(f'Upgraded {constants.CONFIG} from version 0')]
    assert [text for text in notices if text.startswith(f'Upgraded {settings_upgrade.TAGSOURCE_CONFIG} from version 0')]
    assert [text for text in notices if text.startswith(f'Upgraded {USER_SHORTCUTS} from version 0')]
    assert [text for text in notices if text.startswith(f'Merged your changes to {ls.menu_path} ')]
    assert [text for text in notices if text.startswith(f'Merged your changes to {ls.shortcut_path} ')]
    log = session_log().splitlines()
    assert [line for line in log if constants.CONFIG + '.bak' in line and 'version 0' in line]
    assert [line for line in log if settings_upgrade.TAGSOURCE_CONFIG + '.bak' in line and 'version 0' in line]
    assert [line for line in log if USER_SHORTCUTS + '.bak' in line and 'version 0' in line]
    assert [line for line in log if ls.menu_path + '.bak' in line]
    assert [line for line in log if ls.shortcut_path + '.bak' in line]


def test_only_the_converted_and_merged_files_change_at_start(upgraded, mainwin):
    # menus.txt: the quotes above; what isn't converted or merged stays as
    # the user left it.
    changed = sorted(path for path, data in upgraded.items() if Path(path).read_bytes() != data)
    added = sorted(
        str(p)
        for folder in (constants.CONFIGDIR, constants.SAVEDIR)
        for p in Path(folder).rglob('*')
        if p.is_file() and str(p) not in upgraded
    )
    assert changed == sorted(
        [constants.CONFIG, ls.menu_path, ls.shortcut_path, settings_upgrade.TAGSOURCE_CONFIG, USER_SHORTCUTS]
    )
    assert added == sorted(path + '.bak' for path in changed)
    for path in changed:
        assert Path(path + '.bak').read_bytes() == upgraded[path]


def test_keys_2_5_0_saved_unchanged_follow_this_versions(upgraded, mainwin, user):
    # menus.txt: "Increase Font Size (Ctrl+=) ... Ctrl+Shift++ does it too",
    # "Paste (Ctrl+V)"; the CHANGELOG: "Increase Font now also answers to
    # Ctrl+=". 2.5.0 saved their first keys, which were their own, so they
    # follow this version's. Today only the first key is left.
    assert {name: keys(user, name) for name in ('&Increase Font', '&Paste')} == {
        '&Increase Font': ['Ctrl+=', 'Ctrl+Shift++'],
        '&Paste': ['Ctrl+V', 'Shift+Ins'],
    }


def test_select_column_key_reaches_the_2_5_0_profile(upgraded, mainwin, user):
    # menus.txt: "Select Column (Alt+Shift+C) ... Meta+Alt+C does it too."; #273:
    # the old key needs a Meta key. 2.5.0 saved Select Column's default, which
    # follows this version's.
    assert keys(user, '&Select Column') == ['Alt+Shift+C', 'Meta+Alt+C']


def test_keys_2_5_0_saved_are_converted_once_and_kept_as_bak(upgraded, mainwin, restart, listed):
    # menus.txt: "When a new version of puddletag keeps a setting in
    # ``puddletag.conf`` differently, its first start converts what you
    # saved, once, keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**." The same holds for ``user_shortcuts``. What
    # the customized profile's README records: Play's Ctrl+P cleared,
    # Ctrl+Shift+R for Refresh Selected, Ctrl+Shift+U for an action given
    # with Assign Shortcut; every other entry was a command's own key.
    assert json.loads(Path(USER_SHORTCUTS).read_text(encoding='utf-8')) == {
        'info': {'version': 1},
        'commands': {'&Play': '', 'Refresh &Selected': 'Ctrl+Shift+R'},
        'action_shortcuts': {'Synthetic Upper Title': 'Ctrl+Shift+U'},
    }
    assert Path(USER_SHORTCUTS + '.bak').read_bytes() == upgraded[USER_SHORTCUTS]
    assert [
        t
        for level, t in listed()
        if level == 'NOTICE' and t.startswith(f'Upgraded {USER_SHORTCUTS} from version 0 to 1')
    ]
    converted = Path(USER_SHORTCUTS).read_bytes()
    restart()
    assert Path(USER_SHORTCUTS).read_bytes() == converted
    assert not [t for level, t in listed() if USER_SHORTCUTS in t]


def test_playlist_check_boxes_2_5_0_saved_as_numbers_show_as_saved(upgraded, mainwin, user):
    # menus.txt: the conversion quote above. preferences.txt, Playlist:
    # "Write extended info: When enabled, the pattern below it is used to
    # write extended info for M3U playlists.", "Entries relative to the
    # playlist's folder: When enabled, ...", "Use windows path separator:
    # When enabled, ...". 2.5.0 saved the three boxes as 0 and 1.
    window = user.open_preferences('Playlist')
    page = window.stack.currentWidget()
    boxes = {
        text: find_box(page, text).isChecked()
        for text in (
            '&Write extended info',
            "Entries &relative to the playlist's folder",
            'Use windows path separator (\\)',
        )
    }
    extpattern = page.extpattern.text()
    filename = page.filename.text()
    user.close_preferences(window, 'Cancel')
    assert boxes == {
        '&Write extended info': False,
        "Entries &relative to the playlist's folder": True,
        'Use windows path separator (\\)': True,
    }
    assert extpattern == '%title% (synthetic)'
    assert filename == 'synthetic %album%.m3u'
    settings = json.loads(Path(constants.CONFIG).read_text(encoding='utf-8'))
    before = json.loads(upgraded[constants.CONFIG])
    assert next(iter(settings)) == 'info'
    assert settings['info'] == {'version': 1}
    # Compared as text: True == 1 in Python.
    assert json.dumps(settings['playlist'], sort_keys=True) == (
        '{"extinfo": false, "extpattern": "%title% (synthetic)", '
        '"filepattern": "synthetic %album%.m3u", "reldir": true, "windows_separator": true}'
    )
    assert json.dumps(settings['autonumbering'], sort_keys=True) == (
        '{"count_by_group": false, "grouping": "%__dirpath%", "numtracks": 3, '
        '"output_field": "track", "padlength": 2, "restart": true, "separator": true, "start": 3}'
    )
    for section in sorted(set(before) - {'autonumbering', 'playlist'}):
        assert json.dumps(settings[section], sort_keys=True) == json.dumps(before[section], sort_keys=True)


def test_autonumbering_wizard_opens_as_2_5_0_left_it(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # menus.txt, Autonumbering Wizard: "Restart numbering at each directory
    # group: Off by default. If checked, the numbering restarts for each
    # group of tracks." (2.5.0 saved it ticked) and "Increase counter only
    # on group change: If checked, ...". CHANGELOG: "every window that
    # remembers its size now does so after Esc too (#379)".
    make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='One')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)
    user.press(Key.Key_K, Ctrl)
    wizard = shown_window(qtbot, AutonumberDialog)
    start_value = buddy(wizard, '&Start').value()
    padding = buddy(wizard, 'Max length').value()
    boxes = {box.text(): box.isChecked() for box in wizard.findChildren(QCheckBox)}
    geometry = wizard.geometry()
    user.click(button(wizard, 'Cancel'))
    assert start_value == 3
    assert padding == 2
    # The separator box drops its ": Number of tracks" while restart is ticked.
    assert boxes == {
        '&Restart numbering at each directory group.': True,
        "Add track &separator ['/']": True,
        'Increase counter only on group change': False,
    }
    assert geometry == QRect(60, 70, 530, 310)


def test_window_layout_is_as_2_5_0_left_it(upgraded, mainwin):
    # CHANGELOG: "On a fresh profile, Tag Sources and Mass Tagging share
    # their place as tabs, and so do Functions and Actions (#768; saved
    # layouts are kept)". The main window's size isn't asserted: its saved
    # 865 px is clamped to the test screen.
    assert docks(mainwin) == LAYOUT_2_5_0
    assert not mainwin.isMaximized()
    fields = [field for title, field in mainwin._table.model().headerdata]
    header = mainwin._table.horizontalHeader()
    assert header.sectionSize(fields.index('title')) == 333
    assert header.isSectionHidden(fields.index('comment'))


def test_window_layout_is_kept_after_quitting(upgraded, mainwin, restart):
    # CHANGELOG (an old release): "The main window's layout in addition to
    # its size is now saved."
    win = restart()
    assert docks(win) == LAYOUT_2_5_0
    assert not win.isMaximized()
    fields = [field for title, field in win._table.model().headerdata]
    header = win._table.horizontalHeader()
    assert header.sectionSize(fields.index('title')) == 333
    assert header.isSectionHidden(fields.index('comment'))


@pytest.fixture
def damaged_state(clean_profile):
    """The customized profile with the window's state in qt.conf
    replaced by bytes no Qt can read, as a file damaged on disk leaves
    it, with this version's settings upgrades run on it as in upgraded.
    Synthetic. List it before mainwin."""
    copy_profile('customized')
    qt = Path(constants.QT_CONFIG)
    qt.write_text(
        re.sub(
            r'(?m)^state=@ByteArray\(.*\)$', 'state=@ByteArray(synthetic damaged state)', qt.read_text(encoding='utf-8')
        ),
        encoding='utf-8',
    )
    settings_upgrade.upgrade()
    settings_upgrade.upgrade_tag_sources()


def test_window_state_it_cannot_restore_keeps_the_windows_where_they_were_built(damaged_state, mainwin):
    # Synthetic: the docs say nothing on a damaged state. The windows stay
    # where MainWin built them, and the header is restored from its own key.
    layout = docks(mainwin)
    assert layout['Filesystem'][:2] == (Area.LeftDockWidgetArea, True)
    assert layout['Mass Tagging'][1] is False
    model = mainwin._table.model()
    title = [field for _, field in model.headerdata].index('title')
    assert mainwin._table.horizontalHeader().sectionSize(title) == 333


def test_window_state_it_cannot_restore_falls_back_to_the_built_in_layout(damaged_state, mainwin, user, qtbot):
    # CHANGELOG, #768: on a fresh profile the right-hand tool windows are
    # tabbed ("Tag Sources" with "Mass Tagging", "Functions" with
    # "Actions"). Synthetic damaged state. Qt reports a tab only between
    # shown windows.
    user.activate()
    for name in ['Actions', 'Functions', 'Mass Tagging', 'Tag Sources']:
        if not docks(mainwin)[name][1]:
            user.click_menu(name)
        qtbot.waitUntil(lambda name=name: docks(mainwin)[name][1])
    layout = docks(mainwin)
    assert layout['Tag Sources'][2] == ['Mass Tagging']
    assert layout['Functions'][2] == ['Actions']


def test_reset_layout_turns_the_2_5_0_layout_into_a_first_starts(upgraded, mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." and "It leaves the
    # window's size and the File-View's columns as they are." CHANGELOG,
    # #768: "On a fresh profile, Tag Sources and Mass Tagging share their
    # place as tabs, and so do Functions and Actions". Real 2.5.0 profile,
    # synthetic values.
    assert docks(mainwin) == LAYOUT_2_5_0

    user.activate()
    user.click_menu('&Reset Layout')
    qtbot.waitUntil(lambda: docks(mainwin) == FIRST_START)

    assert docks(mainwin) == FIRST_START
    assert not mainwin.isMaximized()
    fields = [field for title, field in mainwin._table.model().headerdata]
    header = mainwin._table.horizontalHeader()
    assert header.sectionSize(fields.index('title')) == 333
    settings = QSettings(constants.QT_CONFIG, QSettings.Format.IniFormat)
    assert not settings.contains('main/state')
    assert settings.contains('table/header')
    for name in ['Actions', 'Functions', 'Mass Tagging', 'Tag Sources']:
        if not docks(mainwin)[name][1]:
            user.click_menu(name)
        qtbot.waitUntil(lambda name=name: docks(mainwin)[name][1])
    assert docks(mainwin)['Tag Sources'][2] == ['Mass Tagging']
    assert docks(mainwin)['Functions'][2] == ['Actions']


@pytest.fixture
def first_start(clean_profile):
    """The profile 2.5.0 left after one start and quit, with this version's
    settings upgrades run on it as in upgraded. List it before mainwin."""
    copy_profile('first-start')
    settings_upgrade.upgrade()
    settings_upgrade.upgrade_tag_sources()


def test_first_start_raises_no_warning_about_the_default_actions(first_start, mainwin, dialogs):
    # The docs are silent on the two default actions 2.5.0's first start
    # copied in the format it shipped them in, which only its next start
    # converts: they're replaced with this version's, with no warning.
    # menus.txt, for a file puddletag can't read: "is renamed with
    # ``.bad-`` ... and names the files it found while starting once its
    # window is up."
    assert dialogs.calls == []


def test_first_start_lists_the_default_actions(first_start, mainwin, user, qtbot, make_audio, tmp_path):
    # menus.txt, Actions: "Opens the actions dialog, with which you can
    # edit actions." The two default actions are Case Conversion and
    # Standard. Synthetic file.
    from puddlestuff.actiondlg import ActionWindow

    make_audio('01.mp3', tmp_path / 'music', artist='Artist')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)
    user.click_menu('&Actions')
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), ActionWindow))
    window = QApplication.activeModalWidget()
    listed = [window.listbox.item(row).text() for row in range(window.listbox.count())]
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not window.isVisible())

    assert sorted(listed) == ['Case Conversion', 'Standard']


@pytest.mark.parametrize('name', ['caseconversion', 'standard'])
def test_first_start_has_this_versions_default_actions(first_start, mainwin, name):
    # The docs are silent: the files 2.5.0 copied are replaced with this
    # version's default actions, byte for byte.
    path = Path(constants.ACTIONDIR) / f'{name}.action'

    assert path.read_bytes() == (DATA / f'{name}.action').read_bytes()


@pytest.mark.parametrize('name', ['menus', 'shortcuts'])
def test_first_start_menus_and_keys_are_this_versions(first_start, mainwin, name):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes: what you added, removed, moved or changed stays
    # as you left it, and the new version's new commands go in next to the
    # entries they followed." 2.5.0's files, never changed, become this
    # version's.
    path = Path(constants.CONFIGDIR) / name

    assert json.loads(path.read_text(encoding='utf-8')) == shipped(name)


def hand_edited_menus():
    """This version's menus file with the hand edits the 2.5.0 profile
    carries (tests/data/README.md): Play out of the File-View's
    right-click menu, Refresh Selected after Refresh on the toolbar."""
    menus = shipped('menus')
    menus['table']['order'].remove('&Play')
    group = menus['toolbar']['&File']
    group.insert(group.index('&Refresh') + 1, 'Refresh &Selected')
    return menus


def menu_texts(mainwin, title):
    """The texts in the menu bar's menu called title, a line as ''."""
    [menu] = [a.menu() for a in mainwin.menuBar().actions() if a.text() == title and a.menu()]
    return [action.text() for action in menu.actions()]


def right_click_menu(user, qtbot, index):
    """Right-clicks the File-View's cell at index, as conftest's
    right_click does, and returns the texts of the menu that opens (a
    line as ''), closing it without picking anything."""
    seen = []

    def look(tries=100):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: look(tries - 1))
            return
        seen.append([action.text() for action in menu.actions()])
        menu.close()

    table = user.table
    table.scrollTo(index)
    window = table.window()
    QTimer.singleShot(0, look)
    qtbot.mouseMove(window.windowHandle(), QPoint(5, 5))
    qtbot.mouseClick(
        window.windowHandle(),
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
        table.viewport().mapTo(window, table.visualRect(index).center()),
    )
    user.activate()
    assert seen, 'no right-click menu opened'
    return seen[0]


def test_menus_keep_the_hand_edits_and_get_the_new_commands(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes: what you added, removed, moved or changed stays as
    # you left it, and the new version's new commands go in next to the
    # entries they followed." and "Your file as it was is kept beside it as
    # ``menus.bak``". CHANGELOG: "Delete is now Move to Trash (Del, the File
    # menu and the right-click menu)" and "File -> Remove from List (also in
    # the right-click menu, with no key)". Synthetic file and tags.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='One')
    load(mainwin, qtbot, user, music, 1)
    # A right-click on the Title cell misses the File-View: Artist's does not.
    right_click = right_click_menu(user, qtbot, user.cell(0, 'artist'))
    toolbar = [a.text() for bar in mainwin.findChildren(QToolBar) for a in bar.actions()]

    assert right_click == ['' if name == 'separator' else name for name in hand_edited_menus()['table']['order']]
    assert {'&Play', 'Move to &Trash', 'Remove from &List'} <= set(menu_texts(mainwin, '&File'))
    assert toolbar[toolbar.index('&Refresh') + 1] == 'Refresh &Selected'
    assert json.loads(Path(ls.menu_path).read_text(encoding='utf-8')) == hand_edited_menus()
    assert Path(ls.menu_path + '.bak').read_bytes() == upgraded[ls.menu_path]


def test_toolbar_button_added_by_hand_refreshes_the_selected_folder(
    upgraded, mainwin, user, make_audio, tmp_path, qtbot
):
    # menus.txt, Refresh Selected: "Re-reads the folders of the selected
    # files: new files in them are added and deleted ones are removed."; the
    # button is in the toolbar because the user's menus file says so ("what
    # you added ... stays as you left it"). Synthetic files and tags.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='One')
    load(mainwin, qtbot, user, music, 1)
    make_audio('02.mp3', music, artist='Artist', title='Two')

    user.click_toolbar('Refresh &Selected')

    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)


def test_key_set_in_2_5_0_preferences_refreshes_the_selected_folder(
    upgraded, mainwin, user, make_audio, tmp_path, qtbot
):
    # menus.txt: "A key set in Preferences (Shortcuts) wins over the one in
    # these files."; Refresh Selected: "Re-reads the folders of the selected
    # files: new files in them are added and deleted ones are removed."
    # Synthetic files and tags.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='One')
    load(mainwin, qtbot, user, music, 1)
    make_audio('02.mp3', music, artist='Artist', title='Two')

    user.press(Key.Key_R, Ctrl | Shift)

    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)


def test_key_changed_by_hand_opens_extended_tags(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes: what you added, removed, moved or changed stays as
    # you left it" and, for Extended Tags, "Open's the Extended Tags
    # Dialog." The key Ctrl+Alt+E is a synthetic hand edit.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='One')
    load(mainwin, qtbot, user, music, 1)

    user.press(Key.Key_E, Ctrl | Alt)
    window = opened_window(qtbot)
    user.activate(window)
    user.click(window.okcancel.cancelButton)

    expected = shipped('shortcuts')
    [entry] = [e for e in expected.values() if isinstance(e, dict) and e.get('name') == 'E&xtended Tags']
    entry['shortcut'] = 'Ctrl+Alt+E'
    assert json.loads(Path(ls.shortcut_path).read_text(encoding='utf-8')) == expected
    assert Path(ls.shortcut_path + '.bak').read_bytes() == upgraded[ls.shortcut_path]


def test_shortcuts_page_shows_the_keys_2_5_0_left(upgraded, mainwin, user):
    # CHANGELOG: "A shortcut cleared in Preferences > Shortcuts stays
    # cleared after a restart instead of coming back (#255)"; "Delete is
    # now Move to Trash (Del, ...)". menus.txt: "A key set in Preferences
    # (Shortcuts) wins over the one in these files." The keys are synthetic.
    window = user.open_preferences('Shortcuts')
    table = window.stack.currentWidget().actionTable
    keys = {table.item(r, 0).text(): table.item(r, 1).text() for r in range(table.rowCount())}
    user.close_preferences(window, 'Cancel')

    assert {
        name: keys[name]
        for name in ('&Play', 'E&xtended Tags', 'Move to &Trash', 'Refresh &Selected', 'Synthetic Upper Title')
    } == {
        '&Play': '',
        'E&xtended Tags': 'Ctrl+Alt+E',
        'Move to &Trash': 'Del',
        'Refresh &Selected': 'Ctrl+Shift+R',
        'Synthetic Upper Title': 'Ctrl+Shift+U',
    }
    assert user.action('&Play').shortcut().isEmpty()


def test_move_to_trash_asks_though_2_5_0_had_the_delete_question_off(
    upgraded, mainwin, user, make_audio, tmp_path, qtbot, dialogs
):
    # CHANGELOG: "Delete is now Move to Trash ... The question before it is
    # asked again, even if you had turned it off." menus.txt, Move to Trash:
    # "puddletag asks first, unless that confirmation is turned off".
    # Synthetic file and tags.
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='One')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)
    dialogs.answer('QMessageBox.question', No)

    user.press(Key.Key_Delete)

    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.question']
    assert os.path.exists(path)
    assert mainwin._table.model().rowCount() == 1


def test_action_key_set_in_2_5_0_runs_the_action(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # tut3.txt: "I recommend you assign shortcuts to your favourite actions
    # like Ctrl+1, Ctrl+2 etc. Use the Assign Shortcut button on the
    # Actions Dialog." The action and its key Ctrl+Shift+U are synthetic.
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='Title One')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)

    user.press(Key.Key_U, Ctrl | Shift)

    assert 'Synthetic Upper Title' in menu_texts(mainwin, '&Actions')
    qtbot.waitUntil(lambda: audioinfo.Tag(str(path))['title'] == ['TITLE ONE'])
    assert mainwin._table.model().taginfo[0]['title'] == ['TITLE ONE']


def test_general_settings_show_as_2_5_0_saved_them(upgraded, mainwin, user):
    # preferences.txt: "Show gridlines: Shows/Hides the gridlines in the
    # file view depending on whether it checked/unchecked.", "Show row
    # numbers.: Check to show row numbers in the file view.", "Program to
    # play files with: Enter the command ...", "Language ...: Default is
    # English". The values are synthetic.
    window = user.open_preferences('General')
    page = window.stack.currentWidget()
    boxes = {box.text(): box.isChecked() for box in page.findChildren(QCheckBox)}
    player = buddy(page, 'Program to').text()
    language = buddy(page, 'Language').currentText()
    user.close_preferences(window, 'Cancel')

    assert boxes == {
        '&Keep a copy of each file while its tags are written': False,
        '&Load last folder at startup': False,
        '&Preserve file modification times (if supported)': False,
        'Automatically resize columns to contents': False,
        'Show &gridlines': False,
        'Show &row numbers': False,
        'Show tooltips in file-view:': True,
        'Su&bfolders': False,
    }
    assert player == 'synthetic-player --enqueue'
    assert language == 'Default'
    assert not mainwin._table.showGrid()
    assert not mainwin._table.verticalHeader().isVisible()


def test_id3_settings_from_2_5_0_apply_on_save(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # preferences.txt, ID3: "puddletag supports writing ID3v2.4 ... and
    # ID3v2.3 ... Choose whichever option you want to use." and "For the
    # ID3v1 tag, choose what saving does: * Remove ID3v1 tag."; Default
    # pattern ...: "The pattern used for the name of an image file when you
    # save artwork." The file and its ID3v1 tag are synthetic.
    window = user.open_preferences('Tags')
    page = window.stack.currentWidget()
    shown = (
        find_box(page, 'Write ID3v2.&3').isChecked(),
        buddy(page, 'puddletag writes').currentText(),
        buddy(page, 'Default &pattern').text(),
    )
    user.close_preferences(window, 'Cancel')
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='One')
    mutagen.id3.ID3(str(path)).save(v1=2)
    load(mainwin, qtbot, user, tmp_path / 'music', 1)

    edit_cell(user, qtbot, 0, 'artist', 'Edited')
    qtbot.waitUntil(lambda: audioinfo.Tag(str(path))['artist'] == ['Edited'])

    assert shown == (True, 'Remove ID3v1 tag.', 'cover-synthetic')
    assert mutagen.id3.ID3(str(path)).version == (2, 3, 0)
    assert not Path(path).read_bytes()[-128:].startswith(b'TAG')


def test_confirmations_from_2_5_0_are_kept(upgraded, mainwin, user, make_audio, tmp_path, qtbot, dialogs):
    # preferences.txt, Confirmations: "Confirmations let you know that
    # you're about to do something that can't be reversed. Turn off the
    # ones that you find grating."; CHANGELOG: the trash question is asked
    # again. The file and the edit are synthetic.
    window = user.open_preferences('Confirmations')
    page = window.stack.currentWidget()
    boxes = {box.text(): box.isChecked() for box in page.findChildren(QCheckBox)}
    user.close_preferences(window, 'Cancel')
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='One')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)

    user.press(Key.Key_P, Ctrl | Shift)
    edit_cell(user, qtbot, 0, 'artist', 'Edited')
    user.press(Key.Key_P, Ctrl | Shift)
    qtbot.waitUntil(lambda: not mainwin._table.model().previewMode)

    assert boxes == {
        'Confirm when exiting preview mode.': False,
        'Confirm when moving files to the trash.': True,
        'Confirm when unsaved changes in the Tag Panel, Artwork or Extended Tags would be lost.': True,
    }
    assert dialogs.calls == []
    assert mainwin._table.model().taginfo[0]['artist'] == ['Artist']
    assert audioinfo.Tag(str(path))['artist'] == ['Artist']


def test_genre_added_in_2_5_0_is_listed(upgraded, mainwin, user):
    # preferences.txt, Genres: "The list of genres as used in the Tag
    # Panel. ... The list is saved to ~/.config/puddletag/genres when
    # puddletag quits." The genre is synthetic.
    window = user.open_preferences('Genres')
    listbox = window.stack.currentWidget().listbox
    last = listbox.item(listbox.count() - 1).text()
    user.close_preferences(window, 'Cancel')

    assert last == 'Synthetic Genre'


def test_mapping_from_2_5_0_renames_the_field(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # preferences.txt, Mappings: "Now any files that contained the
    # performer field before the mapping will instead show it as
    # albumartist." and "Tag can be one of ID3, MP4, APEv2 (...) or
    # VorbisComment (for FLAC and Ogg Vorbis)." The mapping and the file
    # are synthetic.
    window = user.open_preferences('Mappings')
    table = window.stack.currentWidget()._table
    rows = [[table.item(r, c).text() for c in range(3)] for r in range(table.rowCount())]
    user.close_preferences(window, 'Cancel')
    saved = [line.split(',') for line in upgraded[os.path.join(constants.CONFIGDIR, 'mappings')].decode().splitlines()]
    make_audio('01.flac', tmp_path / 'music', title='One', organization='Label X')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)

    assert sorted(rows) == sorted(saved)
    assert ['VorbisComment', 'organization', 'publisher'] in rows
    assert mainwin._table.model().taginfo[0]['publisher'] == ['Label X']


def test_preview_colour_from_2_5_0_reaches_the_table(upgraded, mainwin, user, make_audio, tmp_path, qtbot):
    # preferences.txt, Colours: "in the File-View, the rows of files with
    # previews". The colours and the file are synthetic.
    window = user.open_preferences('Colours')
    listbox = window.stack.currentWidget().listbox
    shown = {listbox.item(r, 0).text(): listbox.item(r, 0).background().color().getRgb()[:3] for r in range(1, 5)}
    user.close_preferences(window, 'Cancel')
    make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='One')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)

    user.press(Key.Key_P, Ctrl | Shift)
    edit_cell(user, qtbot, 0, 'artist', 'Edited')
    # A selected row shows the selection colour instead.
    user.click_cell(user.cell(0, 'artist'), Ctrl)
    qtbot.waitUntil(lambda: not user.table.selectedIndexes())
    background = user.table.model().data(user.cell(0, 'artist'), Qt.ItemDataRole.BackgroundRole).getRgb()[:3]
    user.press(Key.Key_P, Ctrl | Shift)
    qtbot.waitUntil(lambda: not mainwin._table.model().previewMode)

    # 2.5.0 saved added green and edited yellow without anyone picking them:
    # they count as not saved, so the page shows the theme's.
    assert shown == {
        'Field added in Extended Tags.': (255, 255, 0),
        'Field edited in Extended Tags.': (0, 255, 0),
        'Field removed in Extended Tags.': (255, 0, 0),
        'Row colour for files with previews.': (255, 192, 203),
    }
    assert background == (255, 192, 203)


def tag_sources_window(user, qtbot):
    """Windows → Tag Sources, which 2.5.0 left hidden: the window, shown."""
    from puddlestuff.puddletag import status

    user.click_menu('Tag Sources')
    window = status['dialogs']['Tag Sources']
    qtbot.waitUntil(window.isVisible)
    return window


def test_extended_tags_colours_2_5_0_saved_by_default_follow_the_theme(
    upgraded, mainwin, user, make_audio, tmp_path, qtbot
):
    # preferences.txt, Colours: "Until you pick one, each comes from your
    # desktop's theme, light or dark, with its text kept readable, and
    # changes when the theme does." ... "Only the colours you pick are
    # saved." 2.5.0's OK saved its own (swapped) defaults, added green and
    # edited yellow, which count as not picked: the window paints its own,
    # added yellow and edited green. The file is left as it was.
    make_audio('01.mp3', tmp_path / 'music', album='Album', artist='Artist', title='T1')
    load(mainwin, qtbot, user, tmp_path / 'music', 1)
    user.press(Key.Key_E, Ctrl | Alt)
    window = opened_window(qtbot)
    user.activate(window)
    add_field(user, qtbot, window, 'genre', 'Rock')
    edit_field(user, qtbot, window, 'album', 'New')
    colours = (colour(window, row_of(window, 'genre')), colour(window, row_of(window, 'album')))
    user.activate(window)
    user.click(window.okcancel.cancelButton)

    assert colours == ((255, 255, 0), (0, 255, 0))
    saved = json.loads(Path(constants.CONFIG).read_text(encoding='utf-8'))
    assert saved['extendedtags'] == {'add': [0, 255, 0], 'edit': [255, 255, 0], 'remove': [255, 0, 0]}


def test_mass_tagging_profile_from_2_5_0_keeps_its_options(upgraded, mainwin, user, qtbot):
    # tut5.txt: "A tag source puddletag doesn't have (one removed in an
    # update, say) is listed with (not found) after its name. It's kept when
    # the profile is saved, and searches skip it."; "Pattern to match
    # filenames against."; "If no results found: ... Continue ... or Stop".
    # CHANGELOG: "The Amazon and AllMusic tag sources are removed ... A Mass
    # Tagging profile that uses one skips it".
    [window] = mainwin.findChildren(MassTagWindow)
    profiles_listed = [window.profileCombo.itemText(i) for i in range(window.profileCombo.count())]
    user.click(button(window, '&Configure Profiles'))
    profiles = opened_modal(qtbot, MassTagEdit)
    click_item(user, profiles.listbox, 0)
    user.click(profiles.buttonlist.editButton)
    editor = opened_modal(qtbot, MTProfileEdit)
    shown = (
        editor._name.text(),
        editor._desc.text(),
        editor.pattern.text(),
        editor.albumBound.value(),
        editor.matchFields.text(),
        editor.trackBound.value(),
        editor.jfdi.isChecked(),
        editor.existing.isChecked(),
        [editor.listbox.item(i).text() for i in range(editor.listbox.count())],
    )
    click_item(user, editor.listbox, 0)
    user.click(editor.buttonlist.editButton)
    source = opened_modal(qtbot, TSProfileEdit)
    amazon = (source.no_match.currentText(), source.fields.text())
    user.click(button(source, 'Cancel'))
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is editor)
    user.click(button(editor, 'Cancel'))
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is profiles)
    user.click(button(profiles, 'Cancel'))

    assert window.isVisible()
    assert profiles_listed == ['Synthetic Profile']
    assert shown == (
        'Synthetic Profile',
        'A synthetic profile',
        '%artist%/%album%/%track%. %title%',
        60,
        'title',
        75,
        True,
        True,
        ['Amazon (not found)', 'MusicBrainz'],
    )
    assert amazon == ('Stop', 'album, artist')


def test_tag_sources_window_keeps_2_5_0_settings(upgraded, mainwin, user, qtbot):
    # tagsources.txt: "5. Enter a list of comma-separated fields to write
    # here, ...", "6. Check this box and only fields that aren't already in
    # the file will get updated.", "7. If checked, the album that best
    # matches the retrieved albums will be automatically retrieved."
    # CHANGELOG: "The Amazon and AllMusic tag sources are removed".
    window = tag_sources_window(user, qtbot)
    sources = [window.sourcelist.itemText(i) for i in range(window.sourcelist.count())]
    boxes = {
        text: [b for b in window.findChildren(QCheckBox) if b.text() == text][0].isChecked()
        for text in ('Automatically retrieve matches.', 'Update empty fields only.')
    }

    assert window.sourcelist.currentText() == 'Discogs.com'
    assert 'Amazon' not in sources and 'AllMusic.com' not in sources
    assert buddy(window, '&Fields').text() == 'album, artist, year'
    assert boxes == {'Automatically retrieve matches.': True, 'Update empty fields only.': True}


def test_tag_sources_preferences_keep_2_5_0_settings(upgraded, mainwin, user):
    # preferences.txt, Tag Sources: "Display format for individual tracks:
    # Enter a pattern to be used to display the metadata for individual
    # tracks ...", "Display format for retrieved albums: As above but for
    # the album.", Automatic Retrieval options. CHANGELOG: "If you entered
    # your own AWS keys in Amazon's settings, they are still in
    # `~/.config/puddletag/tagsources.conf`, in plain text: delete its
    # `Amazon` section."
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    shown = (
        buddy(page, '&Display format for individual').text(),
        buddy(page, 'Display format for &retrieved').text(),
        buddy(page, 'Minimum &percentage').value(),
        buddy(page, 'Match tracks using').text(),
        buddy(page, 'Minimum percentage required for track').value(),
        find_box(page, 'Brute force unmatched files.').isChecked(),
    )
    user.close_preferences(dialog, 'Cancel')
    saved = json.loads(Path(constants.CONFIGDIR, 'tagsources.conf').read_text(encoding='utf-8'))

    assert shown == (
        '%track%. %title% [synthetic]',
        '%artist% - %album% $if(%__numtracks%, [%__numtracks%], "")',
        55,
        'title, artist',
        65,
        False,
    )
    assert saved['Amazon'] == {
        'Access Key (Stored as plain-text. Leave empty for default.)': 'synthetic-access-key',
        'Cover size to retrieve': 1,
        'Retrieve Cover': True,
        'Secret Key (Stored as plain-text. Leave empty for default.)': 'synthetic-secret-key',
    }


def test_discogs_preferences_from_2_5_0(upgraded, mainwin, user, qtbot):
    # tagsources.txt: "With Retrieve Cover checked (the default), ... at the
    # size the tag source's Cover size to retrieve preference picks: Large
    # (the default) or Small." and "in the field the tag source's Field to
    # use for discogs_id preference names (discogs_id unless changed)".
    window = tag_sources_window(user, qtbot)
    [configure] = [b for b in window.findChildren(QToolButton) if b.toolTip() == 'Configure']
    user.click(configure)
    dialog = opened_modal(qtbot, SimpleDialog)
    retrieve, size, field, key = dialog._controls
    shown = (retrieve.isChecked(), size.currentText(), field.text())
    user.click(button(dialog, 'Cancel'))

    assert shown == (False, 'Small', 'synthetic_discogs_id')


def test_discogs_api_key_of_2_5_0_is_sent(upgraded, mainwin, user, qtbot):
    # tagsources.txt: "paste it into the tag source's **API Key**
    # preference: puddletag sends it with each request to Discogs' API."
    # CHANGELOG: "one entered there in 2.5.0 is used." The upgrade moves the
    # token to the preference's name, and no copy stays under the old label.
    # Synthetic key.
    from puddlestuff.tagsources import discogs

    window = tag_sources_window(user, qtbot)
    [configure] = [b for b in window.findChildren(QToolButton) if b.toolTip() == 'Configure']
    user.click(configure)
    dialog = opened_modal(qtbot, SimpleDialog)
    retrieve, size, field, key = dialog._controls
    shown = key.text()
    user.click(button(dialog, 'Cancel'))

    saved = json.loads(Path(constants.CONFIGDIR, 'tagsources.conf').read_text(encoding='utf-8'))

    assert shown == 'synthetic-discogs-token'
    assert discogs.API_KEY == 'synthetic-discogs-token'
    assert saved['Discogs.com'] == {
        'API Key': 'synthetic-discogs-token',
        'Cover size to retrieve': 0,
        'Field to use for discogs_id': 'synthetic_discogs_id',
        'Retrieve Cover': False,
    }


def test_user_agent_box_shows_the_default_puddletag_sends(upgraded, mainwin, user):
    # preferences.txt, User-Agent: "The default names puddletag, its version
    # and its address, as MusicBrainz asks of every program; leave it empty for
    # the default." 2.5.0 saved its own default, puddletag/2.5.0, in the box.
    from puddlestuff import tagsources

    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    shown = page._ua.toPlainText()
    user.close_preferences(dialog, 'Cancel')

    assert tagsources.get_useragent() == tagsources.DEFAULT_USERAGENT
    assert shown == tagsources.DEFAULT_USERAGENT
