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

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

FIELDS = ['album', 'artist', 'title']


def tags(i):
    return {field: [f'{field} {i}'] for field in FIELDS}


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, **tags(i)) for i in (1, 2)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]
    user.activate()
    table.setFocus()
    return table, paths


def in_files(paths):
    return [audioinfo.usertags(audioinfo.Tag(str(p))) for p in paths]


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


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
    qtbot.wait(200)  # nothing should be written: give a wrong write its time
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
    # Synthetic: the docs (menus.txt, Tools) don't say what happens when a
    # library can't be loaded; no library can be loaded in the tests, so
    # the library's load returns an error text. The window says it above its
    # buttons and stays open.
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
