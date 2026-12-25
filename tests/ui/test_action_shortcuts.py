"""Action shortcuts (tut3.txt): the Actions window's Assign Shortcut
button gives the checked actions a name and a key, as an item on the
Actions menu, and the key runs them on the selected files. Edit
Shortcuts, the same button's menu, changes or removes them. Synthetic
files and tags.
"""

import json
import logging
import os
import shutil

import pytest
from PyQt6.QtCore import QEvent, Qt, QTimer, QTranslator
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStyle,
    QStyleOptionViewItem,
    QToolButton,
)

from puddlestuff import action_shortcuts, audioinfo, constants
from puddlestuff.actiondlg import ActionWindow, CreateAction, CreateFunction, ShortcutDialog, ShortcutName
from puddlestuff.puddleobjects import PuddleConfig

pytestmark = pytest.mark.ui

# The dialog guard patches QDialog.exec for each test.
REAL_EXEC = QDialog.exec

Key = Qt.Key
Alt = Qt.KeyboardModifier.AltModifier
Ctrl = Qt.KeyboardModifier.ControlModifier
Keypad = Qt.KeyboardModifier.KeypadModifier
Meta = Qt.KeyboardModifier.MetaModifier
NoModifier = Qt.KeyboardModifier.NoModifier
Shift = Qt.KeyboardModifier.ShiftModifier
LEFT = Qt.MouseButton.LeftButton

FIELDS = ['album', 'artist', 'title']


def tags(i):
    return {field: [f'{field} {i}'] for field in FIELDS}


def mixed(i):
    # The Case Conversion action "changes the album, title and artist
    # fields to 'Mixed Case'" (tut2.txt:58), which "capitalises each word"
    # (function.txt:41).
    return {field: [f'{field} {i}'.title()] for field in FIELDS}


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    """Two files, the first one selected."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, **{field: f'{field} {i}' for field in FIELDS}) for i in (1, 2)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    return table, paths


def in_files(paths):
    return [audioinfo.usertags(audioinfo.Tag(str(p))) for p in paths]


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


def written(qtbot, path, expected):
    qtbot.waitUntil(lambda: audioinfo.usertags(audioinfo.Tag(str(path))) == expected)


def check(user, window, name):
    """Ticks the action's check box."""
    listbox = window.listbox
    [item] = listbox.findItems(name, Qt.MatchFlag.MatchExactly)
    option = QStyleOptionViewItem()
    listbox.initViewItemOption(option)
    option.rect = listbox.visualItemRect(item)
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    box = listbox.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, listbox)
    user.click(listbox.viewport(), box.center())
    assert item.checkState() == Qt.CheckState.Checked


def click_row(user, listbox, row):
    user.click(listbox.viewport(), listbox.visualItemRect(listbox.item(row)).center())


def open_actions(user, qtbot):
    """Actions > Actions "opens the actions dialog" (menus.txt:202)."""
    user.click_menu('&Actions')
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), ActionWindow))
    return QApplication.activeModalWidget()


def close(user, window):
    """Cancel closes the Actions window; the main window is active again,
    the File-View focused, so a key goes to the main window."""
    user.click(window.okcancel.cancelButton)
    user.activate()
    user.table.setFocus()


def button(window, text):
    """The window's own button with this text, not one of a window it
    opened."""
    [found] = [b for b in window.findChildren(QPushButton) if b.text() == text and b.window() is window]
    return found


def key_text(field):
    """The text the key field shows."""
    return (field if isinstance(field, QLineEdit) else field.findChild(QLineEdit)).text()


def user_shortcut(name):
    """The key saved for the command or shortcut in user_shortcuts; None when none is."""
    saved = PuddleConfig(constants.USER_SHORTCUTS)
    for section in ('action_shortcuts', 'commands'):
        value = saved.get(section, name, None)
        if value is not None:
            return value
    return None


def hold(key, held=NoModifier):
    """Presses a modifier key and keeps it down. As a desktop sends it, the event carries
    the modifiers held before it; QTest can't let go of one modifier and keep another."""
    QApplication.sendEvent(QApplication.focusWidget(), QKeyEvent(QEvent.Type.KeyPress, key.value, held))


def let_go(key, held):
    """Lets go of a modifier key; held still includes it, as a desktop sends it."""
    QApplication.sendEvent(QApplication.focusWidget(), QKeyEvent(QEvent.Type.KeyRelease, key.value, held))


def invalid_labels(dialog):
    """The visible "Invalid shortcut sequence." messages of an Edit Shortcut window."""
    return [
        label.text()
        for label in dialog.findChildren(QLabel)
        if label.isVisible() and label.text() == 'Invalid shortcut sequence.'
    ]


def tool_button(window, tooltip):
    [found] = [b for b in window.findChildren(QToolButton) if b.toolTip() == tooltip and b.window() is window]
    return found


def answer(monkeypatch, user, cls, steps):
    """The name and key dialogs run with exec(), which the dialogs fixture
    stands in for on QDialog. Patched on the dialog's own class, exec()
    shows the real dialog and steps(dialog) types and clicks in it, as a
    user does, before it returns."""

    def exec_(dialog):
        dialog.show()
        user.activate(dialog)
        steps(dialog)
        return 0

    monkeypatch.setattr(cls, 'exec', exec_)


def naming(user, name=None):
    """Answers the name dialog: the name it offers, or the one typed."""

    def steps(dialog):
        if name is not None:
            user.press(Key.Key_A, Ctrl)
            user.type(name)
        user.click(dialog._ok)

    return steps


def pressing(user, key, modifier=Ctrl):
    """Answers the key dialog: presses the key, then OK."""

    def steps(dialog):
        user.press(key, modifier)
        user.click(button(dialog, 'OK'))

    return steps


def no_key(user):
    def steps(dialog):
        user.click(button(dialog, "&Don't assign keyboard shortcut."))

    return steps


def assign(user, monkeypatch, window, key_steps, name=None):
    """Clicks Assign Shortcut and answers its two dialogs."""
    answer(monkeypatch, user, ShortcutName, naming(user, name))
    answer(monkeypatch, user, ShortcutDialog, key_steps)
    user.click(window.shortcutButton)


def assign_for_real(user, monkeypatch, window, key_steps, name=None):
    """Clicks Assign Shortcut with its name and key windows modal, as puddletag runs them
    (exec()), so their buttons' Alt+letters work: answer()'s show() leaves them blocked
    under the Actions window. Each window's steps run inside its own event loop; the
    click returns once both have closed. A failing step still closes its window, so the
    test fails instead of hanging."""
    monkeypatch.setattr(QDialog, 'exec', lambda self: REAL_EXEC(self))
    handlers = [(ShortcutName, naming(user, name)), (ShortcutDialog, key_steps)]

    def pick(tries=400):
        current = QApplication.activeModalWidget()
        if isinstance(current, handlers[0][0]) and current.isVisible():
            steps = handlers.pop(0)[1]
            try:
                user.activate(current)
                steps(current)
            except BaseException:
                current.reject()
                raise
        elif not tries:
            if current is not None:
                current.reject()
            return
        if handlers:
            QTimer.singleShot(10, lambda: pick(tries - 1))

    QTimer.singleShot(0, pick)
    user.click(window.shortcutButton)


def assigned(user, qtbot, monkeypatch):
    """Opens the Actions window, ticks Case Conversion, assigns it Ctrl+1
    and closes the window."""
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    close(user, window)


def actions_menu(win):
    [menu] = [m for m in win.menuBar().findChildren(QMenu) if m.title() == '&Actions']
    return menu


def shortcuts_on_menu(win):
    """The (name, key) of each item after the Actions menu's separator."""
    items = actions_menu(win).actions()
    last = max(i for i, item in enumerate(items) if item.isSeparator())
    return [(item.text(), item.shortcut().toString()) for item in items[last + 1 :]]


def menu_item(win, name):
    """Edit Shortcuts makes new items with no parent, which User.action
    (a search of the window's children) can't find."""
    [item] = [a for a in actions_menu(win).actions() if a.text() == name]
    return item


def shown(cls):
    found = [w for w in QApplication.topLevelWidgets() if isinstance(w, cls) and w.isVisible()]
    return found[0] if found else None


def edit_shortcuts(user, qtbot, window):
    """Edit Shortcuts is the Assign Shortcut button's menu, "found by
    pressing down on this button" (its tooltip). The menu runs its own
    event loop, so the pick waits on a timer, as User.right_click does."""
    picked = []

    def pick(tries=200):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: pick(tries - 1))
            return
        [item] = [a for a in menu.actions() if a.text() == 'Edit Shortcuts']
        picked.append(item)
        user.click(menu, menu.actionGeometry(item).center())

    QTimer.singleShot(0, pick)
    qtbot.mousePress(window.shortcutButton, LEFT)
    qtbot.waitUntil(lambda: bool(picked))
    qtbot.mouseRelease(window.shortcutButton, LEFT)
    qtbot.waitUntil(lambda: shown(action_shortcuts.ShortcutEditor) is not None)
    editor = shown(action_shortcuts.ShortcutEditor)
    user.activate(editor)
    return editor


def edit_item(user, qtbot, editor, row):
    """Double-clicking a shortcut opens its Edit Shortcut window."""
    listbox = editor._listbox
    user.double_click(listbox.viewport(), listbox.visualItemRect(listbox.item(row)).center())
    qtbot.waitUntil(lambda: shown(action_shortcuts.Editor) is not None)
    dialog = shown(action_shortcuts.Editor)
    user.activate(dialog)
    return dialog


def nothing_ran(qtbot, user, paths):
    """A key that runs nothing: after a moment the files are as made, and
    Undo is greyed out, "when there's nothing left to undo" (menus.txt:62)."""
    qtbot.wait(500)
    assert in_files(paths) == [tags(1), tags(2)]
    assert not user.action('&Undo').isEnabled()


def test_assigned_key_runs_the_action(mainwin, loaded, user, qtbot, monkeypatch):
    # "I recommend you assign shortcuts to your favourite actions like
    # Ctrl+1, Ctrl+2 etc. Use the Assign Shortcut button on the Actions
    # Dialog." (tut3.txt:100). Actions "run previously defined functions
    # on the selected files" (tut2.txt:50); Case Conversion "changes the
    # album, title and artist fields to 'Mixed Case'" (tut2.txt:58).
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    user.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]
    assert in_table(table) == [mixed(1), tags(2)]


def test_shortcut_menu_item_runs_the_action(mainwin, loaded, user, qtbot, monkeypatch):
    # As the key: the shortcut's menu item is the command's other way in
    # (tut2.txt:50, tut2.txt:58).
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    user.click_menu('Case Conversion')
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]
    assert in_table(table) == [mixed(1), tags(2)]


def test_key_in_preview_mode(mainwin, loaded, user, qtbot, monkeypatch):
    # "When enabled any changes you make will not get written. Instead any
    # values you change that differ from the original will be shown as
    # emboldened text in the File-View" (menus.txt:262).
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    user.click_menu('Enabl&e Preview Mode')
    user.activate()
    user.table.setFocus()
    user.press(Key.Key_1, Ctrl)
    qtbot.waitUntil(lambda: in_table(table) == [mixed(1), tags(2)])
    assert in_files(paths) == [tags(1), tags(2)]
    assert table.model().data(user.cell(0, 'title'), Qt.ItemDataRole.FontRole).bold()


def test_undo_after_the_key(mainwin, loaded, user, qtbot, monkeypatch):
    # "Undo (Ctrl+Z) ... Undoes the last edit." (menus.txt:60-62).
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    user.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    user.activate()
    user.press(Key.Key_Z, Ctrl)
    written(qtbot, paths[0], tags(1))
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def restarted(qtbot, user, restart):
    """Quits and starts puddletag again: the new window and its user."""
    win = restart()
    return win, type(user)(qtbot, win)


def reopened(qtbot, win, user2, paths):
    """Opens the folder in the new window."""
    win.openDir(str(paths[0].parent), False)
    qtbot.waitUntil(lambda: win._table.model().rowCount() == 2)
    user2.activate()


def test_shortcut_kept_after_a_restart(loaded, qtbot, user, monkeypatch, restart):
    # The docs don't say; this is what puddletag does: the shortcut and its
    # key come back at the next start.
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)

    win, user2 = restarted(qtbot, user, restart)

    assert shortcuts_on_menu(win) == [('Case Conversion', 'Ctrl+1')]
    reopened(qtbot, win, user2, paths)
    user2.click_cell(user2.cell(0, 'title'))
    user2.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]
    qtbot.waitUntil(lambda: in_table(win._table) == [mixed(1), tags(2)])


def test_restarted_shortcut_needs_a_selection(loaded, qtbot, user, monkeypatch, restart):
    # The docs don't say; tut2.txt:50: actions "run previously defined
    # functions on the selected files". After a restart the shortcut is
    # greyed out until files are selected.
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    win, user2 = restarted(qtbot, user, restart)
    enabled = [user2.action('Case Conversion').isEnabled()]

    reopened(qtbot, win, user2, paths)
    user2.click_cell(user2.cell(0, 'title'))
    enabled.append(user2.action('Case Conversion').isEnabled())
    user2.click_cell(user2.cell(0, 'title'), Ctrl)
    assert win._table.selectedRows == []
    enabled.append(user2.action('Case Conversion').isEnabled())

    assert enabled == [False, True, False]


def test_shortcut_without_a_key(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: "Don't assign
    # keyboard shortcut" makes a menu item with no key, which runs the
    # action.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, no_key(user))
    close(user, window)

    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]
    user.click_menu('Case Conversion')
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_taken_key_is_refused(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: a key another
    # command has (Save's Ctrl+S) is shown but OK stays disabled.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    refused = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_S, Ctrl)  # Save's key
        refused.append((key_text(dialog._text), ok.isEnabled()))
        user.press(Key.Key_1, Ctrl)
        user.click(ok)

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert refused == [('Ctrl+S', False)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    assert user.action('&Save').shortcut().toString() == 'Ctrl+S'


def test_taken_name_is_refused(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: the name another
    # action shortcut has leaves OK disabled, a new name enables it.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    offered = []

    def steps(dialog):
        offered.append((dialog._text.text(), dialog._ok.isEnabled()))
        user.press(Key.Key_A, Ctrl)
        user.type('Title Case')
        offered.append((dialog._text.text(), dialog._ok.isEnabled()))
        user.click(dialog._ok)

    answer(monkeypatch, user, ShortcutName, steps)
    answer(monkeypatch, user, ShortcutDialog, pressing(user, Key.Key_2))
    user.click(window.shortcutButton)
    close(user, window)

    assert offered == [('Case Conversion', False), ('Title Case', True)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1'), ('Title Case', 'Ctrl+2')]


def test_edit_shortcuts_changes_the_key(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Edit Shortcuts, "found
    # by pressing down on this button" (the button's tooltip), changes the
    # key of a shortcut, and only the new key runs it.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    assert [item.text() for item in editor._listbox.items()] == ['Case Conversion']
    dialog = edit_item(user, qtbot, editor, 0)
    assert key_text(dialog._shortcut) == 'Ctrl+1'
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+2')]
    user.press(Key.Key_1, Ctrl)
    nothing_ran(qtbot, user, paths)
    user.press(Key.Key_2, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_edit_shortcuts_removes_a_shortcut(loaded, mainwin, user, qtbot, monkeypatch, restart):
    # The docs don't say; this is what puddletag does: removing a shortcut
    # in Edit Shortcuts takes its item off the Actions menu, its key stops
    # running it, and it stays gone at the next start.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    click_row(user, editor._listbox, 0)
    user.click(tool_button(editor, 'Remove'))
    assert editor._listbox.count() == 0
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == []
    user.press(Key.Key_1, Ctrl)
    nothing_ran(qtbot, user, paths)
    win = restart()
    assert shortcuts_on_menu(win) == []


def pick_text(user, qtbot, combo, text):
    row = combo.findText(text, Qt.MatchFlag.MatchFixedString)
    assert row != -1, text
    user.click(combo)
    view = combo.view()
    qtbot.waitUntil(view.isVisible)
    # A second click inside the double-click interval is read as one.
    qtbot.wait(QApplication.doubleClickInterval() + 10)
    index = combo.model().index(row, 0)
    view.scrollTo(index)
    user.click(view.viewport(), view.visualRect(index).center())
    qtbot.waitUntil(lambda: not view.isVisible())
    assert combo.currentIndex() == row


def test_shortcut_runs_the_edited_action(mainwin, loaded, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: after Case Conversion
    # is edited, as tut2.txt:52-58 describes, to UPPER CASE, the shortcut
    # runs the edited action.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    user.activate(window)
    [item] = window.listbox.findItems('Case Conversion', Qt.MatchFlag.MatchExactly)
    click_row(user, window.listbox, window.listbox.row(item))
    user.click(window.buttonlist.editButton)
    qtbot.waitUntil(lambda: isinstance(QApplication.activeWindow(), CreateAction))
    action = QApplication.activeWindow()
    click_row(user, action.listbox, 0)
    user.click(action.buttonlist.editButton)
    qtbot.waitUntil(lambda: isinstance(QApplication.activeWindow(), CreateFunction))
    function = QApplication.activeWindow()
    pick_text(user, qtbot, function.stack.currentWidget().controls[0], 'UPPER CASE')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate(action)
    user.click(action.okcancel.okButton)
    qtbot.waitUntil(lambda: menu_item(mainwin, 'Case Conversion').funcs[0].args[0] == 'UPPER CASE')
    close(user, window)
    user.press(Key.Key_1, Ctrl)
    upper = {f: [f'{f} 1'.upper()] for f in FIELDS}
    written(qtbot, paths[0], upper)
    assert in_files(paths) == [upper, tags(2)]
    assert in_table(table) == [upper, tags(2)]


def test_editing_a_shortcut_keeps_its_key(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag should do: renaming a
    # shortcut in Edit Shortcuts, leaving its key field as it opened, keeps
    # its key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._name)
    user.press(Key.Key_A, Ctrl)
    user.type('Title Case')
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Title Case', 'Ctrl+1')]
    user.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_removed_shortcut_key_stays_removed(loaded, mainwin, user, qtbot, monkeypatch, restart):
    # The docs don't say; this is what puddletag should do: a shortcut
    # removed in Edit Shortcuts, then assigned again under the same name
    # with "Don't assign keyboard shortcut", has no key after a restart.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    click_row(user, editor._listbox, 0)
    user.click(tool_button(editor, 'Remove'))
    user.click(button(editor, 'OK'))
    assert shortcuts_on_menu(mainwin) == []
    assign(user, monkeypatch, window, no_key(user))
    close(user, window)
    win = restart()
    assert shortcuts_on_menu(win) == [('Case Conversion', '')]


def test_eleven_shortcuts_keep_their_keys(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag should do: pressing OK in
    # Edit Shortcuts without a change leaves every shortcut with its own
    # key.
    keys = [
        Key.Key_1,
        Key.Key_2,
        Key.Key_3,
        Key.Key_4,
        Key.Key_5,
        Key.Key_6,
        Key.Key_7,
        Key.Key_8,
        Key.Key_9,
        Key.Key_0,
        Key.Key_B,
    ]
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    for i, key in enumerate(keys, 1):
        assign(user, monkeypatch, window, pressing(user, key), name=f'Case {i}')
    expected = {f'Case {i}': f'Ctrl+{"B" if i == 11 else i % 10}' for i in range(1, 12)}
    assert dict(shortcuts_on_menu(mainwin)) == expected
    editor = edit_shortcuts(user, qtbot, window)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert dict(shortcuts_on_menu(mainwin)) == expected


def add_shortcut(user, qtbot, editor, button_tip='Add'):
    """Clicks one of Edit Shortcuts' list buttons (Add, Duplicate, Edit) and returns the
    window it opens."""
    user.click(tool_button(editor, button_tip))
    qtbot.waitUntil(lambda: shown(action_shortcuts.Editor) is not None)
    dialog = shown(action_shortcuts.Editor)
    user.activate(dialog)
    return dialog


def name_it(user, dialog, name):
    user.click(dialog._name)
    user.press(Key.Key_A, Ctrl)
    user.type(name)


def pick_action(user, dialog, name):
    """Double-clicks the action in the window's left list, which adds it to the right."""
    listbox = dialog._actionList
    [item] = listbox.findItems(name, Qt.MatchFlag.MatchExactly)
    user.double_click(listbox.viewport(), listbox.visualItemRect(item).center())


def saved_shortcut(section):
    """A shortcut saved in the actions folder's action_shortcuts file."""
    cparser = PuddleConfig(action_shortcuts.FILENAME)
    return cparser.get(section, 'name', None), cparser.get(section, 'filenames', None)


CASE_CONVERSION = os.path.join(constants.ACTIONDIR, 'caseconversion.action')


class SyntheticTranslation(QTranslator):
    def __init__(self, texts):
        super().__init__()
        self._texts = texts

    def translate(self, context, source, disambiguation=None, n=-1):
        return self._texts.get((context, source))


def test_add_by_double_click(loaded, mainwin, user, qtbot, monkeypatch):
    # "I recommend you assign shortcuts to your favourite actions like Ctrl+1,
    # Ctrl+2 etc. Use the Assign Shortcut button on the Actions Dialog."
    # (tut3.txt:100). The docs don't say how Edit Shortcuts' Add works; this
    # is what puddletag does: an action double-clicked in the list on the left
    # is added to the shortcut. The name and Ctrl+2 are synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    editor = edit_shortcuts(user, qtbot, window)
    dialog = add_shortcut(user, qtbot, editor)
    assert dialog.windowTitle() == 'Add Shortcut'
    name_it(user, dialog, 'Title Case')
    pick_action(user, dialog, 'Case Conversion')
    assert dialog._newActionList.count() == 1
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Title Case', 'Ctrl+2')]
    user.press(Key.Key_2, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]
    assert saved_shortcut('Shortcut0') == ('Title Case', [CASE_CONVERSION])


def test_add_by_the_add_button(loaded, mainwin, user, qtbot, monkeypatch):
    # As double-clicking (tut3.txt:100): the Add window's own Add button
    # adds the selected action. The name and Ctrl+2 are synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    editor = edit_shortcuts(user, qtbot, window)
    dialog = add_shortcut(user, qtbot, editor)
    name_it(user, dialog, 'Title Case')
    [item] = dialog._actionList.findItems('Case Conversion', Qt.MatchFlag.MatchExactly)
    click_row(user, dialog._actionList, dialog._actionList.row(item))
    user.click(tool_button(dialog, 'Add'))
    assert dialog._newActionList.count() == 1
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Title Case', 'Ctrl+2')]
    user.press(Key.Key_2, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_duplicate(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Duplicate opens the
    # selected shortcut's actions under its name, with no key, and OK stays
    # disabled until the name is a new one. The name and Ctrl+2 are synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    click_row(user, editor._listbox, 0)
    dialog = add_shortcut(user, qtbot, editor, 'Duplicate')
    assert dialog.windowTitle() == 'Duplicate Shortcut'
    assert dialog._name.text() == 'Case Conversion'
    assert dialog._ok.isEnabled() is False
    assert [dialog._newActionList.item(i).text() for i in range(dialog._newActionList.count())] == ['Case Conversion']
    assert key_text(dialog._shortcut) == ''
    name_it(user, dialog, 'Case Copy')
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1'), ('Case Copy', 'Ctrl+2')]
    user.press(Key.Key_2, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_edit_with_nothing_selected_opens_nothing(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Edit with no shortcut
    # selected opens no window.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    assert editor._listbox.selectedItems() == []
    edit = tool_button(editor, 'Edit')
    assert edit.isEnabled()
    user.click(edit)
    qtbot.wait(300)
    assert shown(action_shortcuts.Editor) is None
    user.click(button(editor, 'OK'))
    close(user, window)


def test_ok_disabled_for_an_empty_or_taken_name(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: OK stays disabled with
    # no name or a name another shortcut has, and a new name enables it.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = add_shortcut(user, qtbot, editor)
    seen = []
    user.click(dialog._name)
    user.press(Key.Key_A, Ctrl)
    user.press(Key.Key_Backspace)
    seen.append((dialog._name.text(), dialog._ok.isEnabled()))
    user.type('Case Conversion')
    seen.append((dialog._name.text(), dialog._ok.isEnabled()))
    user.press(Key.Key_A, Ctrl)
    user.type('Title Case')
    seen.append((dialog._name.text(), dialog._ok.isEnabled()))
    user.click(button(dialog, 'Cancel'))
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert seen == [('', False), ('Case Conversion', False), ('Title Case', True)]


def test_offered_name_already_taken_is_refused(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag should do: Add offers the
    # name "Name"; once a shortcut has it, the next Add offers it again with
    # OK disabled, as for any other name another shortcut has.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    editor = edit_shortcuts(user, qtbot, window)
    dialog = add_shortcut(user, qtbot, editor)
    user.click(dialog._ok)
    user.activate(editor)
    dialog = add_shortcut(user, qtbot, editor)
    offered = (dialog._name.text(), dialog._ok.isEnabled())
    user.click(button(dialog, 'Cancel'))
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert offered == ('Name', False)


def test_missing_actions_folder(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: with the actions folder
    # deleted while it runs, Edit Shortcuts opens with no actions to pick, and
    # still adds a shortcut and saves it, which brings the folder back. The
    # name is synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    shutil.rmtree(constants.ACTIONDIR)
    editor = edit_shortcuts(user, qtbot, window)
    dialog = add_shortcut(user, qtbot, editor)
    assert dialog._actionList.count() == 0
    name_it(user, dialog, 'Nothing')
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Nothing', '')]
    assert os.path.isfile(action_shortcuts.FILENAME)


def test_edit_shortcuts_window_title_is_translated(loaded, mainwin, user, qtbot, monkeypatch):
    # translate.txt: puddletag's texts can be translated. The translation is
    # synthetic. It is installed after the Actions window opens: the Assign
    # Shortcut menu's item has the same context and text.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    translator = SyntheticTranslation({('Actions', 'Edit Shortcuts'): 'Synthetic Edit Shortcuts'})
    QApplication.installTranslator(translator)
    try:
        editor = edit_shortcuts(user, qtbot, window)
        title = editor.windowTitle()
    finally:
        QApplication.removeTranslator(translator)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert title == 'Synthetic Edit Shortcuts'


def test_add_shortcut_window_strings_are_translated(loaded, mainwin, user, qtbot, monkeypatch):
    # translate.txt: puddletag's texts can be translated. The translations are
    # synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    editor = edit_shortcuts(user, qtbot, window)
    translator = SyntheticTranslation(
        {('Shortcuts', 'Add Shortcut'): 'Synthetic Add', ('Shortcuts', 'Shortcut &Name: '): 'Synthetic &Name'}
    )
    QApplication.installTranslator(translator)
    try:
        dialog = add_shortcut(user, qtbot, editor)
        title = dialog.windowTitle()
        labels = [label.text() for label in dialog.findChildren(QLabel) if label.buddy() is dialog._name]
    finally:
        QApplication.removeTranslator(translator)
    user.click(button(dialog, 'Cancel'))
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert title == 'Synthetic Add'
    assert labels == ['Synthetic &Name']


def test_second_key_of_a_command_is_refused(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag should do: a key another
    # command has (Paste's Shift+Ins, from data/shortcuts) is shown but OK
    # stays disabled, as for the command's first key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    refused = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_Insert, Qt.KeyboardModifier.ShiftModifier)
        refused.append((key_text(dialog._text), ok.isEnabled()))
        user.press(Key.Key_1, Ctrl)
        user.click(ok)

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert refused == [('Shift+Ins', False)]


def test_name_a_command_has_is_refused(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag should do: the name of a
    # command (the Filter window's toggle, "Filter") leaves OK disabled, as
    # the name another action shortcut has does.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    offered = []

    def steps(dialog):
        user.press(Key.Key_A, Ctrl)
        user.type('Filter')
        offered.append((dialog._text.text(), dialog._ok.isEnabled()))
        user.press(Key.Key_A, Ctrl)
        user.type('Filter Case')
        offered.append((dialog._text.text(), dialog._ok.isEnabled()))
        user.click(dialog._ok)

    answer(monkeypatch, user, ShortcutName, steps)
    answer(monkeypatch, user, ShortcutDialog, pressing(user, Key.Key_1))
    user.click(window.shortcutButton)
    close(user, window)

    assert offered == [('Filter', False), ('Filter Case', True)]


def test_preferences_ok_after_a_shortcut_assigned_meanwhile(loaded, mainwin, user, qtbot, monkeypatch):
    # "I recommend you assign shortcuts to your favourite actions like Ctrl+1, Ctrl+2
    # etc. Use the Assign Shortcut button on the Actions Dialog." (tut3.txt:100);
    # "Just double-click on the desired shortcut in the shortcut column and enter the
    # desired shortcut." (preferences.txt:155). Ctrl+1 and Ctrl+L are synthetic.
    prefs = user.open_preferences('Shortcuts')
    table = prefs.stack.currentWidget().actionTable
    [row] = [r for r in range(table.rowCount()) if table.item(r, 0).text() == '&Preferences']
    cell = table.item(row, 1)
    table.scrollToItem(cell)
    user.double_click(table.viewport(), table.visualItemRect(cell).center())
    qtbot.waitUntil(lambda: table.state() == QAbstractItemView.State.EditingState)
    user.press(Key.Key_L, Ctrl)
    assigned(user, qtbot, monkeypatch)
    user.activate(prefs)
    user.close_preferences(prefs)
    assert user.action('&Preferences').shortcut().toString() == 'Ctrl+L'
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    saved = PuddleConfig(constants.USER_SHORTCUTS)
    assert saved.get('commands', '&Preferences', None) == 'Ctrl+L'
    assert saved.get('action_shortcuts', 'Case Conversion', None) == 'Ctrl+1'


def test_clear_takes_the_key_off_a_shortcut(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Clear in a shortcut's
    # Edit Shortcut window empties its key field, and the shortcut is left
    # with no key, which no longer runs the action.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    assert key_text(dialog._shortcut) == 'Ctrl+1'
    user.click(button(dialog, '&Clear'))
    assert key_text(dialog._shortcut) == ''
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]
    user.press(Key.Key_1, Ctrl)
    nothing_ran(qtbot, user, paths)


def test_key_without_a_modifier(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: a key pressed with no
    # modifier, F9 (free in data/shortcuts), can be a shortcut's key, and it
    # runs the action.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_F9, Qt.KeyboardModifier.NoModifier))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'F9')]
    user.press(Key.Key_F9)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


KEY_TEXTS = [  # pairs: what is held, and how the menus name it
    (Ctrl | Shift, 'Ctrl+Shift+1'),
    (Ctrl | Alt, 'Ctrl+Alt+1'),
    (Ctrl | Meta, 'Meta+Ctrl+1'),
    (Alt | Shift, 'Alt+Shift+1'),
    (Meta | Shift, 'Meta+Shift+1'),
    (Alt | Meta, 'Meta+Alt+1'),
    (Ctrl | Alt | Shift, 'Ctrl+Alt+Shift+1'),
    (Ctrl | Meta | Shift, 'Meta+Ctrl+Shift+1'),
    (Alt | Ctrl | Meta, 'Meta+Ctrl+Alt+1'),
    (Alt | Meta | Shift, 'Meta+Alt+Shift+1'),
    (Alt | Ctrl | Meta | Shift, 'Meta+Ctrl+Alt+Shift+1'),
]


def test_key_text_names_modifiers_as_the_menus_do(loaded, qtbot, user, monkeypatch, mainwin):
    # menus.txt names keys "Copy All Fields (Ctrl+Shift+C)" and "Meta+Alt+C does
    # it too": the menus show Qt's text, in Qt's order, Meta+Ctrl+Alt+Shift.
    # The editor refuses a key a menu command has, as in test_taken_key_is_refused.
    # All the keys in one test: the order today is random per process, so one key
    # would pass about half the time.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_C, Ctrl | Shift)  # Copy All Fields' key
        seen.append((key_text(dialog._text), ok.isEnabled()))
        for modifier, text in KEY_TEXTS:
            user.press(Key.Key_1, modifier)
            seen.append((key_text(dialog._text), ok.isEnabled()))
        user.press(Key.Key_1, Ctrl)
        user.click(ok)

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == [('Ctrl+Shift+C', False)] + [(text, True) for modifier, text in KEY_TEXTS]


def test_second_key_replaces_the_first(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: a second key pressed in
    # Assign Shortcut's key window replaces the first, and OK saves the second.
    # Ctrl+2 and Ctrl+3 are synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_2, Ctrl)
        user.press(Key.Key_3, Ctrl)
        seen.append((key_text(dialog._text), ok.isEnabled()))
        user.click(ok)

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == [('Ctrl+3', True)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+3')]
    assert user_shortcut('Case Conversion') == 'Ctrl+3'


def test_modifier_alone_disables_ok(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: a modifier pressed alone
    # is not a key, so OK is disabled until a key comes with it. Ctrl+2 is
    # synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    enabled = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_2, Ctrl)
        enabled.append(ok.isEnabled())
        user.press(Key.Key_Control)
        enabled.append(ok.isEnabled())
        user.click(button(dialog, "&Don't assign keyboard shortcut."))

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert enabled == [True, False]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]


@pytest.mark.parametrize(
    'key, modifier, text',
    [
        (Key.Key_5, Keypad, '5'),
        (Key.Key_Backspace, NoModifier, 'Backspace'),
        (Key.Key_Escape, NoModifier, 'Esc'),
        (Key.Key_Return, NoModifier, 'Return'),
    ],
)
def test_unusual_keys_are_keys(loaded, qtbot, user, monkeypatch, mainwin, key, modifier, text):
    # The docs don't say; this is what puddletag does: the keypad's 5, Backspace,
    # Esc and Return pressed alone are keys, shown by their name, that OK saves;
    # the window stays open.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(key, modifier)
        seen.append((key_text(dialog._text), ok.isEnabled(), dialog.isVisible()))
        user.click(ok)

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == [(text, True, True)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', text)]
    assert user_shortcut('Case Conversion') == text


def test_tab_moves_to_the_buttons(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: Tab in Assign
    # Shortcut's key window records no key and moves the focus to a button.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        user.press(Key.Key_Tab)
        seen.append(
            (
                key_text(dialog._text),
                button(dialog, 'OK').isEnabled(),
                isinstance(QApplication.focusWidget(), QPushButton),
            )
        )
        user.click(button(dialog, "&Don't assign keyboard shortcut."))

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == [('', False, True)]


def test_cancel_keeps_the_key(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Cancel in Edit Shortcut
    # throws away a key typed in its field; the shortcut keeps its own and
    # still runs the action. Ctrl+2 is synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    user.click(button(dialog, 'Cancel'))
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    user.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]


def test_esc_in_the_key_field_is_a_key(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Esc pressed in Edit
    # Shortcut's key field is the shortcut's key, not a way to close the window.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    user.press(Key.Key_Escape)
    assert dialog.isVisible()
    assert key_text(dialog._shortcut) == 'Esc'
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Esc')]


def test_alt_letter_of_a_button_runs_the_button(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: Alt+D in Assign
    # Shortcut's key window is the mnemonic of "Don't assign keyboard
    # shortcut", which closes the window with no key instead of being the key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')

    def steps(dialog):
        user.press(Key.Key_D, Alt)
        qtbot.waitUntil(lambda: not dialog.isVisible())

    assign_for_real(user, monkeypatch, window, steps)
    close(user, window)

    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]


def test_f8_is_a_key_in_the_modal_windows(loaded, qtbot, user, monkeypatch, mainwin):
    # "Pressing F8 switches focus between it and the file-view." (tut3.txt:36,
    # about the Pattern Combo). The docs don't say more; this is what puddletag
    # does: Qt doesn't run an application-wide key while a modal window is open,
    # so F8 pressed in Assign Shortcut's key window reaches the field and is
    # recorded as the shortcut's key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        ok = button(dialog, 'OK')
        user.press(Key.Key_F8)
        seen.append((key_text(dialog._text), ok.isEnabled(), dialog.isVisible()))
        user.click(ok)

    assign_for_real(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == [('F8', True, True)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'F8')]


def test_f8_in_edit_shortcut_is_a_key(loaded, mainwin, user, qtbot, monkeypatch):
    # "Pressing F8 switches focus between it and the file-view." (tut3.txt:36).
    # The docs don't say more; this is what puddletag does: Edit Shortcut is
    # modal too, so F8 pressed in its key field is recorded, with no message.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    user.press(Key.Key_F8)
    assert key_text(dialog._shortcut) == 'F8'
    assert invalid_labels(dialog) == []
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'F8')]


def test_alt_c_in_edit_shortcut_clears_the_key(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Alt+C pressed in Edit
    # Shortcut's key field is the mnemonic of its Clear button, which empties
    # the field instead of being the key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    user.press(Key.Key_C, Alt)
    # Qt clicks the button after its animate-click delay
    qtbot.waitUntil(lambda: key_text(dialog._shortcut) == '')
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]


def test_held_modifiers_show_in_qt_order(loaded, qtbot, user, monkeypatch, mainwin):
    # The docs don't say; this is what puddletag does: modifiers held in
    # Assign Shortcut's key window are shown as they come, in Qt's order, and
    # stay shown after they are let go (a second later too); OK stays disabled.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def steps(dialog):
        hold(Key.Key_Shift)
        seen.append(key_text(dialog._text))
        hold(Key.Key_Control, Shift)
        seen.append(key_text(dialog._text))
        let_go(Key.Key_Control, Ctrl | Shift)
        let_go(Key.Key_Shift, Shift)
        qtbot.wait(1200)
        seen.append((key_text(dialog._text), button(dialog, 'OK').isEnabled()))
        user.click(button(dialog, "&Don't assign keyboard shortcut."))

    assign(user, monkeypatch, window, steps)
    close(user, window)

    assert seen == ['Shift', 'Ctrl+Shift', ('Ctrl+Shift', False)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', '')]


def test_modifier_alone_is_invalid_until_cleared(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: a modifier held alone in
    # Edit Shortcut's key field is shown with the message "Invalid shortcut
    # sequence.", also after it is let go, until Clear empties the field;
    # Cancel then leaves the shortcut its key.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    hold(Key.Key_Control)
    assert key_text(dialog._shortcut) == 'Ctrl'
    assert len(invalid_labels(dialog)) == 1
    let_go(Key.Key_Control, Ctrl)
    qtbot.wait(1200)
    assert key_text(dialog._shortcut) == 'Ctrl'
    assert len(invalid_labels(dialog)) == 1
    user.click(button(dialog, '&Clear'))
    assert key_text(dialog._shortcut) == ''
    assert invalid_labels(dialog) == []
    user.click(button(dialog, 'Cancel'))
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]


def test_duplicate_with_nothing_selected_opens_nothing(loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; this is what puddletag does: Duplicate with no shortcut
    # selected opens no window, as Edit does.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    assert editor._listbox.selectedItems() == []
    duplicate = tool_button(editor, 'Duplicate')
    assert duplicate.isEnabled()
    user.click(duplicate)
    qtbot.wait(300)
    assert shown(action_shortcuts.Editor) is None
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]


def test_removed_action_leaves_its_shortcut_doing_nothing(loaded, mainwin, user, qtbot, monkeypatch):
    # "I recommend you assign shortcuts to your favourite actions like Ctrl+1, Ctrl+2
    # etc. Use the Assign Shortcut button on the Actions Dialog." (tut3.txt:100); the
    # docs don't say; this is what puddletag does: removing, in the Actions window,
    # the action a shortcut runs leaves the shortcut on the Actions menu, and its key
    # then runs nothing.
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    shortcut = menu_item(mainwin, 'Case Conversion')
    assert len(shortcut.funcs) == 1
    window = open_actions(user, qtbot)
    [item] = window.listbox.findItems('Case Conversion', Qt.MatchFlag.MatchExactly)
    click_row(user, window.listbox, window.listbox.row(item))
    user.click(window.buttonlist.removeButton)
    # The shortcut learns of the removal from a file watcher, a moment later.
    qtbot.waitUntil(lambda: shortcut.funcs == [])
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+1')]
    user.press(Key.Key_1, Ctrl)
    nothing_ran(qtbot, user, paths)


def test_preferences_ok_after_a_shortcut_removed_meanwhile(loaded, mainwin, user, qtbot, monkeypatch):
    # "I recommend you assign shortcuts to your favourite actions like Ctrl+1, Ctrl+2
    # etc. Use the Assign Shortcut button on the Actions Dialog." (tut3.txt:100);
    # "Just double-click on the desired shortcut in the shortcut column and enter the
    # desired shortcut." (preferences.txt:155); the docs don't say; this is what
    # puddletag does: a shortcut removed in Edit Shortcuts while Preferences is open
    # stays removed when Preferences' OK saves the key typed on its Shortcuts page.
    # Ctrl+1 and Ctrl+L are synthetic.
    table, paths = loaded
    assigned(user, qtbot, monkeypatch)
    prefs = user.open_preferences('Shortcuts')
    keys = prefs.stack.currentWidget().actionTable
    [row] = [r for r in range(keys.rowCount()) if keys.item(r, 0).text() == '&Preferences']
    cell = keys.item(row, 1)
    keys.scrollToItem(cell)
    user.double_click(keys.viewport(), keys.visualItemRect(cell).center())
    qtbot.waitUntil(lambda: keys.state() == QAbstractItemView.State.EditingState)
    user.press(Key.Key_L, Ctrl)
    user.activate()
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    editor = edit_shortcuts(user, qtbot, window)
    click_row(user, editor._listbox, 0)
    user.click(tool_button(editor, 'Remove'))
    user.click(button(editor, 'OK'))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == []
    user.activate(prefs)
    user.close_preferences(prefs)
    assert shortcuts_on_menu(mainwin) == []
    assert user.action('&Preferences').shortcut().toString() == 'Ctrl+L'
    assert user_shortcut('&Preferences') == 'Ctrl+L'


@pytest.mark.parametrize('how', ['modifier alone', 'taken key'])
def test_key_edit_shortcut_cant_save_turns_ok_off(how, loaded, mainwin, user, qtbot, monkeypatch):
    # The docs don't say; Assign Shortcut's key window turns OK off for a key
    # another command has (test_taken_key_is_refused) and for a modifier alone
    # (test_modifier_alone_disables_ok); Edit Shortcut does the same, and a free
    # key turns it on again. Save's Ctrl+S is from data/shortcuts; Ctrl+2 is
    # synthetic.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    editor = edit_shortcuts(user, qtbot, window)
    dialog = edit_item(user, qtbot, editor, 0)
    user.click(dialog._shortcut)
    if how == 'taken key':
        user.press(Key.Key_S, Ctrl)
    else:
        hold(Key.Key_Control)
        let_go(Key.Key_Control, Ctrl)
    seen = [(len(invalid_labels(dialog)), dialog._ok.isEnabled())]
    # Clear takes the focus, so the key field is clicked again.
    user.click(button(dialog, '&Clear'))
    user.click(dialog._shortcut)
    user.press(Key.Key_2, Ctrl)
    seen.append((len(invalid_labels(dialog)), dialog._ok.isEnabled()))
    user.click(dialog._ok)
    user.activate(editor)
    user.click(button(editor, 'OK'))
    close(user, window)
    assert seen == [(1, False), (0, True)]
    assert shortcuts_on_menu(mainwin) == [('Case Conversion', 'Ctrl+2')]
    assert user.action('&Save').shortcut().toString() == 'Ctrl+S'


def write_tidy():
    """A synthetic action, Tidy: the Case Conversion step (tut2.txt:58),
    then a step whose function puddletag doesn't have, as a newer puddletag
    could save it."""
    data = {
        'Func0': {
            'arguments': ['Mixed Case', '., !'],
            'fields': FIELDS,
            'func_name': 'titleCase',
            'module': 'puddlestuff.functions',
        },
        'Func1': {'arguments': ['x'], 'fields': ['genre'], 'func_name': 'nosuch', 'module': 'puddlestuff.functions'},
        'info': {'name': 'Tidy'},
    }
    with open(os.path.join(constants.ACTIONDIR, 'tidy.action'), 'w', encoding='utf-8') as f:
        json.dump(data, f)


def test_shortcut_runs_an_action_with_an_unknown_step(mainwin, loaded, user, qtbot, monkeypatch, listed):
    # "I recommend you assign shortcuts to your favourite actions like
    # Ctrl+1" (tut3.txt:100). menus.txt, Actions: "Running the action skips
    # them and says so in **Messages** (Help menu)". Synthetic action.
    table, paths = loaded
    write_tidy()
    window = open_actions(user, qtbot)
    check(user, window, 'Tidy')
    assign(user, monkeypatch, window, pressing(user, Key.Key_1))
    close(user, window)
    assert shortcuts_on_menu(mainwin) == [('Tidy', 'Ctrl+1')]
    user.press(Key.Key_1, Ctrl)
    written(qtbot, paths[0], mixed(1))
    assert in_files(paths) == [mixed(1), tags(2)]
    assert in_table(table) == [mixed(1), tags(2)]
    [warning] = listed.messages(logging.WARNING)
    assert warning.text() == (
        'Action Tidy skipped step 2, nosuch: puddletag has no such function. '
        'The action may come from a newer version of puddletag.'
    )


def test_assign_shortcut_windows_are_titled_after_the_button(loaded, user, qtbot, monkeypatch):
    # tut3.txt: "Use the Assign Shortcut button on the Actions Dialog." The
    # docs don't name its two windows; the maintainer's call: both are
    # titled after the button and open over the Actions window. The name
    # is synthetic.
    window = open_actions(user, qtbot)
    check(user, window, 'Case Conversion')
    seen = []

    def noting(steps):
        def run(dialog):
            seen.append((dialog.windowTitle(), dialog.parent() is window))
            steps(dialog)

        return run

    answer(monkeypatch, user, ShortcutName, noting(naming(user, 'Synthetic')))
    answer(monkeypatch, user, ShortcutDialog, noting(no_key(user)))
    user.click(window.shortcutButton)
    assert seen == [('Assign Shortcut', True), ('Assign Shortcut', True)]
    close(user, window)
