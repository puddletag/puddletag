"""Opening Preferences, the Actions window and the Music Library from the
main window as a user does (menus.txt, tut2.txt, preferences.txt): each
window shows and is the right one, and Cancel closes it without changing
the files, the table or the saved settings. What's inside each window is
tested elsewhere. Synthetic files and keys.
"""

import importlib.util
import logging
import os
import sys
import time
import types

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDockWidget,
    QPushButton,
    QStyle,
    QStyleOptionButton,
    QStyleOptionViewItem,
)

from puddlestuff import audioinfo, libraries
from puddlestuff.actiondlg import ActionWindow
from puddlestuff.constants import CONFIGDIR, USER_SHORTCUTS
from puddlestuff.musiclib import LibChooseDialog
from puddlestuff.puddleobjects import PuddleConfig
from puddlestuff.puddlesettings import SettingsDialog
from tag_values import in_table

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

FIELDS = ['album', 'artist', 'title']


def tags(i):
    return {field: [f'{field} {i}'] for field in FIELDS}


@pytest.fixture
def loaded(user, make_audio, tmp_path):
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, **tags(i)) for i in (1, 2)]
    return user.load(music, files=paths), paths


def in_files(paths):
    return [audioinfo.usertags(audioinfo.Tag(str(p))) for p in paths]


def docks(win):
    return sorted(dock.objectName() for dock in win.findChildren(QDockWidget))


def preferences_windows(mainwin):
    """The Preferences windows showing. Edit > Preferences raises the open
    one; a closed one stays, hidden, until the next one replaces it."""
    return [w for w in mainwin.findChildren(SettingsDialog) if w.isVisible()]


def modal(qtbot, kind):
    """The modal window of this kind the last click opened."""
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), kind))
    return QApplication.activeModalWidget()


def button(window, text):
    """The window's own button with this text."""
    [found] = [b for b in window.findChildren(QPushButton) if b.text() == text and b.window() is window]
    return found


def check_box(window, text):
    [box] = [c for c in window.findChildren(QCheckBox) if c.text() == text]
    return box


def click_check_box(user, box):
    """Clicks the box's indicator: the box stretches across the page, and
    a click at its center misses the label."""
    option = QStyleOptionButton()
    box.initStyleOption(option)
    user.click(box, box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box).center())


def check(user, listbox, name):
    """Ticks the list item's check box."""
    [item] = listbox.findItems(name, Qt.MatchFlag.MatchExactly)
    option = QStyleOptionViewItem()
    listbox.initViewItemOption(option)
    option.rect = listbox.visualItemRect(item)
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    box = listbox.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, listbox)
    user.click(listbox.viewport(), box.center())
    assert item.checkState() == Qt.CheckState.Checked


# Preferences


@pytest.fixture
def preferences_key(clean_profile):
    """A key for Preferences, set in Preferences > Shortcuts in an earlier
    session."""
    saved = PuddleConfig(USER_SHORTCUTS)
    saved.set('info', 'version', 1)
    saved.set('commands', '&Preferences', 'Ctrl+L')


def test_preferences_opens_from_the_edit_menu(mainwin, qtbot, user):
    # menus.txt (Edit): "Preferences ... Opens the Preferences dialog."
    # preferences.txt describes the General page first.
    assert user.action('&Preferences').isEnabled()
    window = user.open_preferences()
    shown = [title for title, widget, control in window._widgets.values() if widget is window.stack.currentWidget()]
    assert {
        'modal': QApplication.activeModalWidget() is not None,
        'page': shown,
        'parent': window.parent() is mainwin,
        'title': window.windowTitle(),
        'window': window.isWindow(),
    } == {'modal': False, 'page': ['General'], 'parent': True, 'title': 'puddletag settings', 'window': True}
    user.close_preferences(window, 'Cancel')
    assert not window.isVisible()


def test_key_set_for_preferences_opens_it(preferences_key, mainwin, qtbot, user):
    # preferences.txt (Shortcuts): "With this panel you can edit the keyboard
    # shortcuts of any menu item in puddletag." Ctrl+L is synthetic: no
    # command uses it.
    user.activate()
    mainwin._table.setFocus()
    user.press(Key.Key_L, Ctrl)
    qtbot.waitUntil(lambda: len(preferences_windows(mainwin)) == 1)
    [window] = preferences_windows(mainwin)
    assert window.windowTitle() == 'puddletag settings'
    user.activate(window)
    user.close_preferences(window, 'Cancel')


def test_preferences_cancel_saves_nothing(mainwin, qtbot, user):
    # preferences.txt (General): "Show gridlines: Shows/Hides the gridlines
    # in the file view depending on whether it checked/unchecked."
    settings = os.path.join(CONFIGDIR, 'gensettings')
    assert mainwin._table.showGrid()
    assert not os.path.exists(settings)
    window = user.open_preferences()
    box = check_box(window, 'Show &gridlines')
    assert box.isChecked()
    click_check_box(user, box)
    assert not box.isChecked()
    user.close_preferences(window, 'Cancel')
    assert mainwin._table.showGrid()
    assert not os.path.exists(settings)
    window = user.open_preferences()
    assert check_box(window, 'Show &gridlines').isChecked()
    user.close_preferences(window, 'Cancel')


# The Actions window


def test_actions_window_cancel_runs_nothing(loaded, mainwin, qtbot, user):
    # menus.txt (Actions): "Opens the actions dialog, with which you can edit
    # actions." tut2.txt: "It opens up the Actions window" and "What they do
    # is run previously defined functions on the selected files."
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    user.click_menu('&Actions')
    window = modal(qtbot, ActionWindow)
    assert {'parent': window.parent() is mainwin, 'title': window.windowTitle()} == {'parent': True, 'title': 'Actions'}
    check(user, window.listbox, 'Case Conversion')
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is None)
    user.activate()
    user.wait_until_idle()
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]
    assert PuddleConfig().get('actions', 'checked', None) is None
    user.click_menu('&Actions')
    window = modal(qtbot, ActionWindow)
    [item] = window.listbox.findItems('Case Conversion', Qt.MatchFlag.MatchExactly)
    assert item.checkState() == Qt.CheckState.Unchecked
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is None)


# The Music Library


def open_music_library(qtbot, user):
    """Tools > Import Music Library...; returns the window."""
    user.click_menu('&Import Music Library...')
    return modal(qtbot, LibChooseDialog)


def cancel_music_library(qtbot, user, window):
    user.click(button(window, 'Cancel'))
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is None)
    assert not window.isVisible()
    user.activate()


def test_import_music_library_opens_its_window(mainwin, qtbot, user):
    # menus.txt (Tools): "Import Music Library... Open's a dialog to allow you to
    # import a supported Music Library into puddletag to edit its tags."
    assert user.action('&Import Music Library...').isEnabled()
    before = docks(mainwin)
    window = open_music_library(qtbot, user)
    assert {'parent': window.parent() is mainwin, 'title': window.windowTitle()} == {
        'parent': True,
        'title': 'Import Music Library',
    }
    cancel_music_library(qtbot, user, window)
    assert docks(mainwin) == before


def test_music_library_window_picks_its_first_library(mainwin, qtbot, user):
    # Synthetic: menus.txt (Tools) only says the window imports a supported
    # Music Library, so a user expects the library whose page shows to be the
    # one picked.
    window = open_music_library(qtbot, user)
    assert window.listbox.currentRow() == 0
    assert window.listbox.currentItem().isSelected()
    cancel_music_library(qtbot, user, window)


def test_music_library_that_fails_to_load_says_so_in_its_window(mainwin, qtbot, user, monkeypatch, listed):
    # Synthetic: the library's load returns an error text. The window
    # shows it above its buttons and stays open.
    monkeypatch.setattr(LibChooseDialog, '_loadLib', lambda self: 'no such library')
    window = open_music_library(qtbot, user)
    user.click(button(window, 'OK'))
    qtbot.waitUntil(window.refusal.isVisible)
    name = window.currentlib['name']
    text = f'An error occurred while loading the {name} library: <b>no such library</b>'
    assert window.refusal.text() == text
    assert window.isVisible()
    assert [m for m in listed() if m[0] != 'INFO'] == []
    assert ('DEBUG', f'Refused: {text}') in listed(logging.DEBUG)
    cancel_music_library(qtbot, user, window)


@pytest.mark.skipif(importlib.util.find_spec('quodlibet') is not None, reason='Quod Libet is installed')
def test_music_library_missing_its_program_is_listed(mainwin, qtbot, user, listed):
    # Synthetic: the docs (menus.txt, Tools) don't say what happens when a
    # library isn't offered. Quod Libet isn't installed, so its library is
    # left out of the window and listed as plain information, which doesn't
    # open Messages.
    window = open_music_library(qtbot, user)
    cancel_music_library(qtbot, user, window)

    [message] = [m for m in listed.messages() if 'quodlibetlib' in m.text()]
    assert message.levelname == 'INFO'
    assert message.text() == "Music library quodlibetlib could not be loaded: No module named 'quodlibet'"
    assert message.details() == ''
    assert not mainwin._messages.isVisible()


def test_music_library_that_isnt_one_is_listed_with_the_error(mainwin, qtbot, user, monkeypatch, listed):
    # Synthetic: the docs (menus.txt, Tools) don't say what happens when a
    # library isn't offered. This module has no InitWidget, so it isn't one:
    # it is listed as plain information, with its traceback in the details.
    monkeypatch.setitem(
        sys.modules, 'puddlestuff.libraries.synthetic', types.ModuleType('puddlestuff.libraries.synthetic')
    )
    monkeypatch.setattr(libraries, '__all__', ['rhythmbox', 'synthetic'])
    window = open_music_library(qtbot, user)
    cancel_music_library(qtbot, user, window)

    [message] = [m for m in listed.messages() if 'synthetic' in m.text()]
    assert message.levelname == 'INFO'
    assert message.text() == 'Music library synthetic could not be loaded: Invalid library'
    assert 'Traceback' in message.details()


def test_music_library_load_waits_without_using_the_cpu(mainwin, qtbot, user, monkeypatch):
    # menus.txt (Tools): "Import Music Library... Open's a dialog to allow
    # you to import a supported Music Library". The docs are silent on how
    # the window waits for a load; it waits without spinning: puddletag uses
    # under a quarter of the time in CPU. Synthetic: the library's load
    # takes a second, then fails as in the test above.
    def slow_load(self):
        time.sleep(1)
        return 'no such library'

    monkeypatch.setattr(LibChooseDialog, '_loadLib', slow_load)
    window = open_music_library(qtbot, user)
    cpu, wall = time.process_time(), time.monotonic()
    user.click(button(window, 'OK'))
    qtbot.waitUntil(window.refusal.isVisible)
    cpu, wall = time.process_time() - cpu, time.monotonic() - wall
    assert wall > 0.5
    assert cpu < wall / 4
    cancel_music_library(qtbot, user, window)


def load_rhythmbox(mainwin, qtbot, user, dialogs, database):
    window = open_music_library(qtbot, user)
    user.activate(window)
    [item] = window.listbox.findItems('Rhythmbox', Qt.MatchFlag.MatchExactly)
    user.click(window.listbox.viewport(), window.listbox.visualItemRect(item).center())
    dialogs.answer('QFileDialog.getOpenFileName', (str(database), ''))
    user.click(button(window, '&Browse...'))
    user.click(button(window, 'OK'))
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()
    [dock] = [d for d in mainwin.findChildren(QDockWidget) if d.objectName() == 'Music Library']
    assert dock.isVisible()
    return dock.widget()


def test_import_rhythmbox_to_edit_the_files(mainwin, qtbot, user, make_audio, tmp_path, dialogs):
    # Issue #518 and menus.txt (Tools): import a library to edit its files.
    # Synthetic database with an outdated title.
    first = make_audio('Café #1 %.flac', artist='A & B', album='One', title='On disk')
    second = make_audio('02.mp3', artist='A & B', album='Two', title='Second')
    database = tmp_path / 'rhythmdb.xml'
    xml = f"""<rhythmdb version="2.0">
        <entry type="song"><artist>A &amp; B</artist><album>One</album>
            <title>In library</title><location>{first.as_uri()}</location></entry>
        <entry type="song"><artist>A &amp; B</artist><album>Two</album>
            <title>Second</title><location>{second.as_uri()}</location></entry>
    </rhythmdb>"""
    database.write_text(xml, encoding='utf-8')
    modified = database.stat().st_mtime_ns
    library = load_rhythmbox(mainwin, qtbot, user, dialogs, database)
    tree = library.tree
    artist = tree.topLevelItem(0)
    assert artist.text(0) == 'A & B'
    user.click(tree.viewport(), tree.visualItemRect(artist).center())
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2)
    assert {audio.filepath for audio in model.taginfo} == {str(first), str(second)}

    user.activate()
    tree.setFocus()
    user.press(Key.Key_Right)
    qtbot.waitUntil(artist.isExpanded)
    album = artist.child(0)
    assert album.text(0) == 'One'
    user.click(tree.viewport(), tree.visualItemRect(album).center())
    qtbot.waitUntil(lambda: model.rowCount() == 1)
    assert model.taginfo[0]['title'] == ['On disk']
    user.activate()
    user.double_click_cell(user.cell(0, 'title'))
    user.type('New title')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: audioinfo.Tag(str(first))['title'] == ['New title'])
    assert audioinfo.Tag(str(second))['title'] == ['Second']

    user.click(library.searchtext)
    user.type('second')
    user.press(Key.Key_Return)
    result = tree.topLevelItem(0)
    assert [result.child(i).text(0) for i in range(result.childCount())] == ['Two']
    user.click(tree.viewport(), tree.visualItemRect(result).center())
    qtbot.waitUntil(lambda: [audio.filepath for audio in model.taginfo] == [str(second)])
    user.activate()
    assert mainwin.close()
    assert database.read_text(encoding='utf-8') == xml
    assert database.stat().st_mtime_ns == modified


def test_import_rhythmbox_again_reuses_the_window(mainwin, qtbot, user, make_audio, tmp_path, dialogs):
    # Synthetic: reopen a hidden library with a search in it.
    song = make_audio('song.flac')
    database = tmp_path / 'rhythmdb.xml'

    def load(artist):
        database.write_text(
            f'<rhythmdb><entry type="song"><artist>{artist}</artist><location>{song.as_uri()}</location></entry></rhythmdb>',
            encoding='utf-8',
        )
        return load_rhythmbox(mainwin, qtbot, user, dialogs, database)

    library = load('First')
    user.click(library.searchtext)
    user.type('First')
    user.press(Key.Key_Return)
    user.click_menu('Music Library')
    qtbot.waitUntil(lambda: not library.isVisible())
    assert load('Second') is library
    assert library.searchtext.text() == ''
    assert library.tree.topLevelItemCount() == 1
    artist = library.tree.topLevelItem(0)
    assert artist.text(0) == 'Second'
    user.click(library.tree.viewport(), library.tree.visualItemRect(artist).center())
    qtbot.waitUntil(lambda: [tag.filepath for tag in user.table.model().taginfo] == [str(song)])
