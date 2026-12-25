"""The action editor (tut2.txt, tut3.txt, function.txt, menus.txt): the
Actions window, Edit Action and the Functions window, run from the main
window as a user runs them, with clicks and keys in the windows. Each result
is checked in the window, in the saved .action files and settings, and in
the files and the table. Synthetic files, tags and actions.
"""

import importlib
import json
import logging
import os
import shutil
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QBuffer, QIODevice, QPoint, QPointF, QSize, Qt, QTranslator
from PyQt6.QtGui import QImage, QWheelEvent
from PyQt6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionViewItem

from puddlestuff import audioinfo, functions, puddleobjects
from puddlestuff.actiondlg import ActionWindow, CreateAction, CreateFunction
from puddlestuff.constants import ACTIONDIR, PLUGINDIR
from puddlestuff.findfunc import Macro
from puddlestuff.helperwin import ImportTextFile
from puddlestuff.mainwin.action_dialogs import ActionDialog
from puddlestuff.puddleobjects import PuddleConfig

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier


def test_functions_dialog_can_shrink_with_long_history(qtbot, qapp, clean_profile):
    from puddlestuff.actiondlg import CreateFunction
    from puddlestuff.constants import CONFIGDIR
    from puddlestuff.findfunc import Function
    from puddlestuff.puddleobjects import PuddleConfig

    pattern = '%title%' * 100
    PuddleConfig(os.path.join(CONFIGDIR, 'combos')).set('&Format string', 'values', [pattern])

    dialog = CreateFunction(Function('format'))
    qtbot.addWidget(dialog)
    dialog.show()
    qapp.processEvents()

    assert dialog.width() <= dialog.screen().availableGeometry().width()
    dialog.resize(640, dialog.height())
    qapp.processEvents()
    assert dialog.width() == 640
    assert dialog.stack.currentWidget().controls[0].currentText() == pattern


def test_actions_window_lists_the_actions_in_name_order(qtbot, clean_profile, monkeypatch):
    # The docs don't say; users shouldn't see an order that varies by machine.
    # Synthetic: the listing comes back in reverse name order.
    import glob as glob_module

    from puddlestuff.actiondlg import ActionWindow

    real_glob = glob_module.glob
    monkeypatch.setattr(glob_module, 'glob', lambda pattern: sorted(real_glob(pattern), reverse=True))
    window = ActionWindow()
    qtbot.addWidget(window)
    names = [window.listbox.item(row).text() for row in range(window.listbox.count())]
    assert names == ['Case Conversion', 'Standard']


def click_row(user, listbox, row):
    user.click(listbox.viewport(), listbox.visualItemRect(listbox.item(row)).center())


def test_action_steps_can_be_removed_with_no_file_selected(mainwin, user, qtbot):
    # #933: in the Actions dock with no file selected, editing an action and
    # removing a step crashed. The action is the default Case Conversion.
    from PyQt6.QtWidgets import QApplication

    from puddlestuff.actiondlg import CreateAction
    from puddlestuff.mainwin.action_dialogs import ActionDialog

    user.click_menu('Actions')
    [dock] = mainwin.findChildren(ActionDialog)
    qtbot.waitUntil(dock.isVisible)
    assert dock.example is None
    click_row(user, dock.listbox, 0)
    user.click(dock.buttonlist.editButton)
    qtbot.waitUntil(lambda: isinstance(QApplication.activeWindow(), CreateAction))
    editor = QApplication.activeWindow()
    assert editor.listbox.count() == 1
    click_row(user, editor.listbox, 0)
    user.click(editor.buttonlist.removeButton)
    assert editor.listbox.count() == 0
    assert editor.functions == []


DEFAULTS = ['Case Conversion', 'Standard']


def tags(i):
    return {'artist': [f'artist {i}'], 'title': [f'title {i}']}


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    """Two synthetic MP3s, their title cells selected."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, artist=f'artist {i}', title=f'title {i}') for i in (1, 2)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    user.activate()
    table.setFocus()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    return table, paths


def in_files(paths):
    return [audioinfo.usertags(audioinfo.Tag(str(p))) for p in paths]


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


def written(qtbot, user, path, field, value):
    qtbot.waitUntil(lambda: audioinfo.Tag(str(path)).get(field) == value)
    user.activate()


def opened(qtbot, kind):
    """The modal window of this kind."""
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), kind))
    return QApplication.activeModalWidget()


def shown(qtbot, kind):
    """The one visible window of this kind, modal or not: Edit Action opened
    by Edit or Duplicate isn't modal."""
    found = lambda: [w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()]
    qtbot.waitUntil(lambda: len(found()) == 1)
    return found()[0]


def none_shown(kind):
    return not [w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()]


def open_actions(user, qtbot):
    """Actions > Actions "opens the actions dialog" (menus.txt:202)."""
    user.click_menu('&Actions')
    window = opened(qtbot, ActionWindow)
    user.activate(window)
    return window


def close_window(user, qtbot, window):
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()


def names(listbox):
    return [listbox.item(row).text() for row in range(listbox.count())]


def select_row(user, listbox, row, modifier=Qt.KeyboardModifier.NoModifier):
    user.click(listbox.viewport(), listbox.visualItemRect(listbox.item(row)).center(), modifier)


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


def pick(user, qtbot, combo, text):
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


def type_into(user, line_edit, text):
    """Clicks the field, selects what's there and types over it."""
    user.click(line_edit)
    user.press(Key.Key_A, Ctrl)
    if text:
        user.type(text)
    else:
        user.press(Key.Key_Backspace)
    assert line_edit.text() == text


def upper_case(user, qtbot, window, fields):
    """Sets UPPER CASE on the Case Conversion function, with these fields."""
    pick(user, qtbot, window.functions, 'Case Conversion')
    function = window.stack.currentWidget()
    pick(user, qtbot, function.controls[0], 'UPPER CASE')
    user.activate(window)
    type_into(user, function.tagcombo.lineEdit(), fields)


def rename(user, window, row, text):
    """F2 on the row, type the new name, Enter."""
    user.activate(window)
    select_row(user, window.listbox, row)
    user.press(Key.Key_F2)
    user.press(Key.Key_A, Ctrl)
    if text:
        user.type(text)
    else:
        user.press(Key.Key_Backspace)
    user.press(Key.Key_Return)


def action_path(filename):
    return os.path.join(ACTIONDIR, filename)


def write_action(filename, name, functions):
    """A synthetic .action file; functions are (func_name, fields, arguments)."""
    data = {'info': {'name': name}}
    for i, (func_name, fields, arguments) in enumerate(functions):
        data[f'Func{i}'] = {
            'arguments': arguments,
            'fields': fields,
            'func_name': func_name,
            'module': 'puddlestuff.functions',
        }
    with open(action_path(filename), 'w', encoding='utf-8') as f:
        json.dump(data, f)


def steps(filename):
    """The steps the saved action holds, as Edit Action lists them."""
    return [function.description() for function in Macro(action_path(filename)).actions]


def edit_action(user, qtbot, window, row):
    """Selects the action's row and clicks Edit: the Edit Action window."""
    select_row(user, window.listbox, row)
    user.click(window.buttonlist.editButton)
    editor = shown(qtbot, CreateAction)
    user.activate(editor)
    return editor


def test_add_action(loaded, user, qtbot, dialogs):
    # tut2.txt:48 "Actions are just a bunch of functions run one after the
    # other."; tut2.txt:50 "What they do is run previously defined functions
    # on the selected files."
    table, paths = loaded
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', ('Upper', True))
    user.click(window.buttonlist.addButton)
    editor = opened(qtbot, CreateAction)
    assert editor.windowTitle() == 'Add Action: Upper'
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    upper_case(user, qtbot, function, 'title')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: editor.listbox.count() == 1)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    assert names(window.listbox) == DEFAULTS + ['Upper']
    assert Macro(action_path('Upper.action')).name == 'Upper'
    check(user, window, 'Upper')
    user.click(window.okcancel.okButton)
    written(qtbot, user, paths[1], 'title', ['TITLE 2'])
    expected = [{'artist': ['artist 1'], 'title': ['TITLE 1']}, {'artist': ['artist 2'], 'title': ['TITLE 2']}]
    assert in_files(paths) == expected
    assert in_table(table) == expected


def test_cancel_a_new_action(loaded, user, qtbot, dialogs):
    # Docs silent: cancelling a new action leaves no trace.
    table, paths = loaded
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', ('Upper', True))
    user.click(window.buttonlist.addButton)
    editor = opened(qtbot, CreateAction)
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert names(window.listbox) == DEFAULTS
    assert not os.path.exists(action_path('Upper.action'))
    close_window(user, qtbot, window)
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_duplicate_action(loaded, user, qtbot, dialogs):
    # tut2.txt:58 Case Conversion "changes the album, title and artist
    # fields"; Duplicate itself is docs-silent: the copy has the same steps.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 0)
    dialogs.answer('QInputDialog.getText', ('Mixed', True))
    user.click(window.buttonlist.duplicateButton)
    editor = shown(qtbot, CreateAction)
    assert editor.windowTitle() == 'Edit Action: Mixed'
    assert names(editor.listbox) == steps('caseconversion.action')
    [(name, args, kwargs)] = dialogs.calls
    assert args[1] == 'Copy Case Conversion action'
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert names(window.listbox) == DEFAULTS + ['Mixed']
    assert steps('Mixed.action') == steps('caseconversion.action')
    assert Macro(action_path('Mixed.action')).name == 'Mixed'
    close_window(user, qtbot, window)


def test_duplicate_with_two_actions_selected_does_nothing(loaded, user, qtbot, dialogs):
    # Docs silent: Duplicate needs exactly one selected action.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 0)
    select_row(user, window.listbox, 1, Ctrl)
    user.click(window.buttonlist.duplicateButton)
    qtbot.wait(100)
    assert dialogs.calls == []
    assert none_shown(CreateAction)
    assert names(window.listbox) == DEFAULTS
    assert sorted(os.listdir(ACTIONDIR)) == ['caseconversion.action', 'standard.action']
    close_window(user, qtbot, window)


def test_rename_action_with_f2(loaded, user, qtbot):
    # Docs silent: F2 renames the action and the file keeps its name.
    window = open_actions(user, qtbot)
    rename(user, window, 0, 'Mixed')
    qtbot.waitUntil(lambda: window.listbox.item(0).text() == 'Mixed')
    assert Macro(action_path('caseconversion.action')).name == 'Mixed'
    close_window(user, qtbot, window)
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Mixed', 'Standard']
    close_window(user, qtbot, window)


def test_remove_one_action(loaded, mainwin, user, qtbot):
    # Docs silent: Remove sets the action's file aside as .deleted.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 1)
    user.click(window.buttonlist.removeButton)
    assert names(window.listbox) == ['Case Conversion']
    assert sorted(os.listdir(ACTIONDIR)) == ['caseconversion.action', 'standard.action.deleted']
    close_window(user, qtbot, window)
    [dock] = mainwin.findChildren(ActionDialog)
    assert names(dock.listbox) == ['Case Conversion']
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Case Conversion']
    close_window(user, qtbot, window)


def test_action_order_kept_on_reopen(loaded, mainwin, user, qtbot):
    # Docs silent: Move Up and Move Down order is kept after closing.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 0)
    user.click(window.buttonlist.movedownButton)
    assert names(window.listbox) == ['Standard', 'Case Conversion']
    select_row(user, window.listbox, 1)
    user.click(window.buttonlist.moveupButton)
    assert names(window.listbox) == DEFAULTS
    select_row(user, window.listbox, 0)
    user.click(window.buttonlist.movedownButton)
    close_window(user, qtbot, window)
    assert PuddleConfig().get('puddleactions', 'order', []) == [
        action_path('standard.action'),
        action_path('caseconversion.action'),
    ]
    [dock] = mainwin.findChildren(ActionDialog)
    assert names(dock.listbox) == ['Standard', 'Case Conversion']
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Standard', 'Case Conversion']
    close_window(user, qtbot, window)


def test_checked_actions_kept_on_reopen(loaded, mainwin, user, qtbot):
    # tut2.txt:50 "What they do is run previously defined functions on the
    # selected files."; keeping the checked state is docs-silent.
    table, paths = loaded
    window = open_actions(user, qtbot)
    check(user, window, 'Standard')
    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()
    assert PuddleConfig().get('actions', 'checked', []) == ['Standard']
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]
    [dock] = mainwin.findChildren(ActionDialog)
    [item] = dock.listbox.findItems('Standard', Qt.MatchFlag.MatchExactly)
    assert item.checkState() == Qt.CheckState.Checked
    window = open_actions(user, qtbot)
    [standard] = window.listbox.findItems('Standard', Qt.MatchFlag.MatchExactly)
    [case] = window.listbox.findItems('Case Conversion', Qt.MatchFlag.MatchExactly)
    assert standard.checkState() == Qt.CheckState.Checked
    assert case.checkState() == Qt.CheckState.Unchecked
    close_window(user, qtbot, window)


class SyntheticTranslation(QTranslator):
    def __init__(self, texts):
        super().__init__()
        self._texts = texts

    def translate(self, context, source, disambiguation=None, n=-1):
        return self._texts.get((context, source))


@pytest.mark.parametrize('kind', ['window', 'dock'])
def test_edit_and_duplicate_need_a_selected_action(kind, loaded, mainwin, user, qtbot, dialogs):
    # The docs don't say; with no action selected there is nothing to edit,
    # duplicate, remove or move, so those buttons are off (Edit used to raise
    # KeyError -1).
    if kind == 'window':
        # Not activated, as offscreen: no row is current.
        user.click_menu('&Actions')
        window = opened(qtbot, ActionWindow)
    else:
        user.click_menu('Actions')
        [window] = mainwin.findChildren(ActionDialog)
        qtbot.waitUntil(window.isVisible)
    buttons = window.buttonlist
    assert window.listbox.currentRow() == -1
    assert not buttons.editButton.isEnabled()
    assert not buttons.duplicateButton.isEnabled()
    assert not buttons.removeButton.isEnabled()
    assert not buttons.moveupButton.isEnabled()
    assert not buttons.movedownButton.isEnabled()
    assert buttons.addButton.isEnabled()
    user.click(buttons.editButton)
    user.click(buttons.duplicateButton)
    qtbot.wait(100)
    assert none_shown(CreateAction)
    assert dialogs.calls == []
    select_row(user, window.listbox, 0)
    assert buttons.editButton.isEnabled()
    assert buttons.duplicateButton.isEnabled()


def test_remove_two_actions_then_edit(loaded, user, qtbot):
    # The docs don't say; removing two actions at once must leave the list and
    # the actions it stands for in step. The three actions are synthetic.
    for filename, name in (('u.action', 'U'), ('v.action', 'V'), ('w.action', 'W')):
        write_action(filename, name, [('titleCase', ['title'], ['UPPER CASE', '., !'])])
    window = open_actions(user, qtbot)
    assert names(window.listbox) == DEFAULTS + ['U', 'V', 'W']
    select_row(user, window.listbox, 1)
    select_row(user, window.listbox, 2, Ctrl)
    user.click(window.buttonlist.removeButton)
    assert names(window.listbox) == ['Case Conversion', 'V', 'W']
    assert sorted(f for f in os.listdir(ACTIONDIR) if f.endswith('.deleted')) == [
        'standard.action.deleted',
        'u.action.deleted',
    ]
    editor = edit_action(user, qtbot, window, 1)
    assert editor.windowTitle() == 'Edit Action: V'
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: none_shown(CreateAction))
    user.activate(window)
    close_window(user, qtbot, window)


def refused(window, listed, text):
    """The window says text in its refusal label and nothing is listed: the
    refusal is only logged, at debug."""
    assert window.refusal.isVisible()
    assert window.refusal.text() == text
    assert listed() == []
    assert ('DEBUG', f'Refused: {text}') in listed(logging.DEBUG)


def test_rename_to_an_empty_name_is_refused(loaded, user, qtbot, listed):
    # The docs don't say; an action with no name can't be told apart in the
    # list, so the old name comes back with a warning.
    window = open_actions(user, qtbot)
    rename(user, window, 0, '')
    qtbot.waitUntil(window.refusal.isVisible)
    refused(window, listed, 'An action needs a name.')
    assert window.isVisible()
    assert window.listbox.item(0).text() == 'Case Conversion'
    assert Macro(action_path('caseconversion.action')).name == 'Case Conversion'
    close_window(user, qtbot, window)


def test_rename_to_a_taken_name_says_so(loaded, user, qtbot, listed):
    # The docs don't say; two actions can't share a name, and the program
    # says why the old name came back.
    window = open_actions(user, qtbot)
    rename(user, window, 0, 'Standard')
    qtbot.waitUntil(window.refusal.isVisible)
    refused(window, listed, 'An action named <b>Standard</b> already exists.')
    assert window.isVisible()
    assert names(window.listbox) == DEFAULTS
    assert Macro(action_path('caseconversion.action')).name == 'Case Conversion'
    assert Macro(action_path('standard.action')).name == 'Standard'
    close_window(user, qtbot, window)


@pytest.mark.parametrize('how', ['add', 'duplicate', 'rename'])
def test_name_with_nothing_for_a_file_name_is_refused(how, loaded, user, qtbot, dialogs, listed):
    # The docs don't say; the name '***' is synthetic. The name is the action's
    # file name, so one with nothing left of it is refused and nothing changes.
    window = open_actions(user, qtbot)
    files = sorted(os.listdir(ACTIONDIR))
    if how == 'rename':
        rename(user, window, 0, '***')
    else:
        select_row(user, window.listbox, 0)
        dialogs.answer('QInputDialog.getText', ('***', True))
        user.click(window.buttonlist.addButton if how == 'add' else window.buttonlist.duplicateButton)
    qtbot.waitUntil(window.refusal.isVisible)
    refused(window, listed, "An action's name can't be only spaces, dots or the characters / \\ * ? \" | :")
    assert window.isVisible()
    assert none_shown(CreateAction)
    assert names(window.listbox) == DEFAULTS
    assert sorted(os.listdir(ACTIONDIR)) == files
    close_window(user, qtbot, window)


def test_name_starting_with_a_dot_kept_on_reopen(loaded, user, qtbot, dialogs):
    # The docs don't say; the name '.mp3 fix' is synthetic. An action must
    # still be listed after the window is reopened.
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', ('.mp3 fix', True))
    user.click(window.buttonlist.addButton)
    editor = opened(qtbot, CreateAction)
    user.activate(editor)
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    user.activate(function)
    upper_case(user, qtbot, function, 'title')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: none_shown(CreateFunction))
    user.activate(editor)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: none_shown(CreateAction))
    user.activate(window)
    assert names(window.listbox) == DEFAULTS + ['.mp3 fix']
    assert os.path.exists(action_path('mp3 fix.action'))
    close_window(user, qtbot, window)
    window = open_actions(user, qtbot)
    assert names(window.listbox) == DEFAULTS + ['.mp3 fix']
    close_window(user, qtbot, window)


def test_duplicate_window_title_is_translated(loaded, user, qtbot, dialogs):
    # "puddletag's texts can be translated" (translate.txt). The translation
    # is synthetic.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 0)
    translator = SyntheticTranslation({('Actions', 'Copy {} action'): 'Synthetic copy of {}'})
    QApplication.installTranslator(translator)
    try:
        dialogs.answer('QInputDialog.getText', ('', False))
        user.click(window.buttonlist.duplicateButton)
    finally:
        QApplication.removeTranslator(translator)
    assert dialogs.calls[0][1][1] == 'Synthetic copy of Case Conversion'
    assert none_shown(CreateAction)
    close_window(user, qtbot, window)


def test_escape_keeps_the_action_order(loaded, mainwin, user, qtbot):
    # The docs don't say; Cancel keeps the new order, so Esc and the close
    # button do too, and the Actions dock shows the new order at once.
    window = open_actions(user, qtbot)
    select_row(user, window.listbox, 0)
    user.click(window.buttonlist.movedownButton)
    user.activate(window)
    user.press(Key.Key_Escape)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()
    [dock] = mainwin.findChildren(ActionDialog)
    assert names(dock.listbox) == ['Standard', 'Case Conversion']
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Standard', 'Case Conversion']
    close_window(user, qtbot, window)


def test_edit_action_moves_steps(loaded, user, qtbot):
    # tut2.txt:48 "Actions are just a bunch of functions run one after the other."
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 1)
    before = names(editor.listbox)
    assert len(before) > 1
    select_row(user, editor.listbox, 0)
    user.click(editor.buttonlist.movedownButton)
    assert names(editor.listbox) == [before[1], before[0], *before[2:]]
    select_row(user, editor.listbox, 1)
    user.click(editor.buttonlist.moveupButton)
    assert names(editor.listbox) == before
    select_row(user, editor.listbox, 0)
    user.click(editor.buttonlist.movedownButton)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert steps('standard.action') == [before[1], before[0], *before[2:]]
    close_window(user, qtbot, window)


def test_edit_action_duplicates_a_step(loaded, user, qtbot):
    # tut2.txt:52-58: the steps of an action can be duplicated.
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 0)
    [step] = names(editor.listbox)
    select_row(user, editor.listbox, 0)
    user.click(editor.buttonlist.duplicateButton)
    function = opened(qtbot, CreateFunction)
    assert function.stack.currentWidget().tagcombo.currentText() == 'artist, album, title'
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    assert names(editor.listbox) == [step, step]
    user.activate(editor)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert steps('caseconversion.action') == [step, step]
    close_window(user, qtbot, window)


def test_selected_field_refused_in_an_action(loaded, user, qtbot, listed):
    # The Fields tooltip: "But using __selected in Actions is not."; tut3.txt:90.
    window = open_actions(user, qtbot)
    before = steps('caseconversion.action')
    editor = edit_action(user, qtbot, window, 0)
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Case Conversion')
    assert function.stack.currentWidget().tagcombo.currentText() == '__selected'
    user.click(function.okcancel.okButton)
    refused(function, listed, 'Error: Using <b>__selected</b> in Actions is not allowed.')
    assert function.isVisible()
    assert editor.listbox.count() == 1
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate(editor)
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    close_window(user, qtbot, window)
    assert steps('caseconversion.action') == before


def test_edit_action_cancel_keeps_the_action(loaded, user, qtbot):
    # Synthetic: the docs are silent on what Cancel does to a step removed in
    # Edit Action; the program leaves the saved action as it was.
    window = open_actions(user, qtbot)
    with open(action_path('caseconversion.action'), 'rb') as f:
        before = f.read()
    editor = edit_action(user, qtbot, window, 0)
    select_row(user, editor.listbox, 0)
    user.click(editor.buttonlist.removeButton)
    assert editor.listbox.count() == 0
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    with open(action_path('caseconversion.action'), 'rb') as f:
        assert f.read() == before
    user.activate(window)
    editor = edit_action(user, qtbot, window, 0)
    assert editor.listbox.count() == 1
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    close_window(user, qtbot, window)


def test_empty_fields_refused(loaded, user, qtbot, listed):
    # tut3.txt:88-93 (the Fields list). Synthetic: the docs are silent on the
    # refusal of an empty list.
    table, paths = loaded
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Case Conversion')
    user.activate(function)
    type_into(user, function.stack.currentWidget().tagcombo.lineEdit(), '')
    user.click(function.okcancel.okButton)
    refused(function, listed, 'Please enter some fields to write to.')
    assert function.isVisible()
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_function_without_fields_hides_them(loaded, user, qtbot, dialogs):
    # function.txt:252 "Removes all the fields in the file (including cover
    # art) except the ones you specify."
    table, paths = loaded
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Remove all fields except')
    widget = function.stack.currentWidget()
    assert not widget.tagcombo.isVisible()
    user.activate(function)
    type_into(user, widget.controls[0].combo.lineEdit(), 'title')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: 'artist' not in audioinfo.Tag(str(paths[1])))
    user.activate()
    assert dialogs.calls == []
    expected = [{'title': ['title 1']}, {'title': ['title 2']}]
    assert in_files(paths) == expected
    assert in_table(table) == expected


def test_edit_action_preview_no_change(loaded, user, qtbot):
    # Synthetic: the docs are silent on the preview of an action that changes
    # nothing. The files have no genre.
    write_action('blank.action', 'Blank', [('formatValue', ['genre'], [''])])
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 0)
    assert editor._examplelabel.text() == '<b>No change.</b>'
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    close_window(user, qtbot, window)


def test_previews_show_a_parse_error(loaded, user, qtbot):
    # Synthetic: the docs are silent on the preview of an action whose format
    # string doesn't parse.
    table, paths = loaded
    write_action('broken.action', 'Broken', [('formatValue', ['title'], ['$upper(%title%'])])
    window = open_actions(user, qtbot)
    check(user, window, 'Broken')
    message = 'SYNTAX ERROR in $upper: No closing bracket found.'
    assert window._examplelabel.text() == message
    editor = edit_action(user, qtbot, window, 0)
    assert editor._examplelabel.text() == message
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    close_window(user, qtbot, window)
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_action_with_an_unknown_encoding(loaded, user, qtbot, dialogs, listed):
    # function.txt, Convert from non-standard encoding: "If your files were
    # written using non-standard encoding (eg cp1251 on Windows) you can use
    # this Function to fix 'em." Synthetic: the docs are silent on an encoding
    # that doesn't exist. The window's Encoding list has no such name; a
    # hand-edited action file can.
    table, paths = loaded
    write_action('broken.action', 'Broken', [('enconvert', ['title'], ['cp-1251'])])
    window = open_actions(user, qtbot)
    check(user, window, 'Broken')
    message = 'Unknown encoding: "cp-1251"'
    assert window._examplelabel.text() == message
    editor = edit_action(user, qtbot, window, 0)
    assert editor._examplelabel.text() == message
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: listed() == [('WARNING', message)])
    user.activate()
    assert dialogs.calls == []
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_ticked_match_case_reopens_ticked(loaded, user, qtbot):
    # function.txt:289-299 (Replace with RegExp's arguments). Synthetic: the
    # docs are silent on the window keeping the last settings.
    from PyQt6.QtWidgets import QStyleOptionButton

    table, paths = loaded
    user.click_toolbar('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Replace with RegExp')
    widget = function.stack.currentWidget()
    user.activate(function)
    type_into(user, widget.tagcombo.lineEdit(), 'title')
    type_into(user, widget.controls[0].combo.lineEdit(), 'zzz')
    # The box is as wide as the window: the middle of it isn't on the box.
    box = widget.controls[2]
    option = QStyleOptionButton()
    box.initStyleOption(option)
    user.click(box, box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box).center())
    assert widget.controls[2].isChecked()
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    assert function.functions.currentText() == 'Replace with RegExp'
    assert function.stack.currentWidget().controls[2].isChecked()
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_action_holding_autonumbering(loaded, user, qtbot):
    # function.txt:21 "Numbers tracks sequentially beginning with Start."
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 0)
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Autonumbering')
    widget = function.stack.currentWidget()
    user.activate(function)
    type_into(user, widget.tagcombo.lineEdit(), 'track')
    user.click(widget.widget._start)
    user.press(Key.Key_A, Ctrl)
    user.type('5')
    assert widget.widget._start.value() == 5
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    assert editor.listbox.count() == 2
    user.activate(editor)
    select_row(user, editor.listbox, 1)
    user.click(editor.buttonlist.editButton)
    again = opened(qtbot, CreateFunction)
    assert again.stack.currentWidget().widget._start.value() == 5
    user.click(again.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not again.isVisible())
    user.activate(editor)
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    close_window(user, qtbot, window)


def test_plugin_function_with_a_check_box(loaded, user, qtbot, monkeypatch):
    # Synthetic plugin function: the docs are silent on check box arguments.
    from puddlestuff import functions
    from puddlestuff.util import PluginFunction

    def exclaim(text, loud):
        return text + '!' if loud else text

    monkeypatch.setitem(
        functions.functions,
        'synthetic_exclaim',
        PluginFunction('Synthetic exclaim', exclaim, 'Exclaim $0, loud: $1', args=[('&Loud', 'check', True)]),
    )
    table, paths = loaded
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Synthetic exclaim')
    widget = function.stack.currentWidget()
    assert widget.controls[0].isChecked()
    assert widget.controls[0].text() == '&Loud'
    user.activate(function)
    type_into(user, widget.tagcombo.lineEdit(), 'title')
    user.click(function.okcancel.okButton)
    written(qtbot, user, paths[1], 'title', ['title 2!'])
    expected = [{'artist': ['artist 1'], 'title': ['title 1!']}, {'artist': ['artist 2'], 'title': ['title 2!']}]
    assert in_files(paths) == expected
    assert in_table(table) == expected
    # Docs-silent: the function used last is selected again.
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    assert function.functions.currentText() == 'Synthetic exclaim'
    assert function.stack.currentWidget().controls[0].text() == '&Loud'
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()


def test_wheel_scrolls_a_wide_preview_sideways(mainwin, make_audio, tmp_path, qtbot, user):
    # Synthetic: the docs are silent on a preview wider than the window.
    music = tmp_path / 'wide'
    make_audio('01.mp3', music, title='x' * 400)
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    upper_case(user, qtbot, function, 'title')
    label = function.exlabel
    qtbot.waitUntil(lambda: label.horizontalScrollBar().isVisible())
    event = QWheelEvent(
        QPointF(5, 5),
        QPointF(label.mapToGlobal(QPoint(5, 5))),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(label.viewport(), event)
    assert label.horizontalScrollBar().value() > 0
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()


# function.txt: "Matches a regular expression."; tut3.txt: "Multiple-valued
# fields are shown like value1\\value2."; #642: "When applying a Replace with
# Regexp Action on a multi-value field, even if there is no match, the
# double-slash is replaced by a single slash, joining all values together
# awkwardly."
@pytest.mark.parametrize(
    'regexp, replacement, expected',
    [
        ('B', 'A', ['A']),
        ('B', 'C', ['A', 'C']),
        ('zzz', '', ['A', 'B']),
    ],
    ids=['values become equal', 'match', 'no match'],
)
def test_replace_with_regexp_keeps_multiple_values(
    mainwin, make_audio, tmp_path, qtbot, user, regexp, replacement, expected
):
    path = make_audio('01.mp3', tmp_path / 'multi', artist=['A', 'B'], title='title 1')
    mainwin.openDir(str(path.parent), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'artist'))
    user.click_toolbar('&Functions')
    window = opened(qtbot, CreateFunction)
    pick(user, qtbot, window.functions, 'Replace with RegExp')
    function = window.stack.currentWidget()
    user.activate(window)
    type_into(user, function.tagcombo.lineEdit(), 'artist')
    type_into(user, function.controls[0].combo.lineEdit(), regexp)
    type_into(user, function.controls[1].combo.lineEdit(), replacement)
    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: audioinfo.Tag(str(path)).get('artist') == expected)
    user.activate()
    assert table.model().taginfo[0]['artist'] == expected
    assert table.model().data(user.cell(0, 'artist')) == '\\\\'.join(expected)


def open_edit_action(user, qtbot):
    window = open_actions(user, qtbot)
    return edit_action(user, qtbot, window, 0)


def open_import(user, qtbot):
    user.click_menu('&Clipboard->Tag')
    window = opened(qtbot, ImportTextFile)
    user.activate(window)
    return window


def cancel_button(window):
    return window.okcancel.cancelButton if isinstance(window, CreateAction) else window.cancel


def leave(user, qtbot, window, close):
    """Closes the window with `close`, then the Actions window behind Edit
    Action."""
    close(window)
    qtbot.waitUntil(lambda: not window.isVisible())
    for actions in [w for w in QApplication.topLevelWidgets() if isinstance(w, ActionWindow) and w.isVisible()]:
        close_window(user, qtbot, actions)
    user.activate()


def click_cancel(user):
    return lambda window: user.click(cancel_button(window))


def press_escape(user):
    def close(window):
        user.activate(window)
        user.press(Key.Key_Escape)

    return close


@pytest.fixture(autouse=True)
def forget_sizes():
    """The window sizes' settings are shared by the whole session."""
    yield
    settings = puddleobjects.winsettings.__defaults__[0]
    settings.remove('editaction')
    settings.remove('importwin')


WINDOWS = pytest.mark.parametrize(
    'open_window', [open_edit_action, open_import], ids=['Edit Action', 'Import tags from text']
)


@WINDOWS
def test_window_keeps_its_size(loaded, user, qtbot, open_window):
    # #379: "Instead of maximizing, just enlarge them. If they are enlarged,
    # but not maximized, puddletag correctly preserves their size".
    window = open_window(user, qtbot)
    window.resize(700, 500)
    qtbot.waitUntil(lambda: window.size() == QSize(700, 500))
    leave(user, qtbot, window, click_cancel(user))

    window = open_window(user, qtbot)
    assert window.size() == QSize(700, 500)
    leave(user, qtbot, window, click_cancel(user))


@WINDOWS
def test_maximized_window_reopens_maximized(loaded, user, qtbot, open_window):
    # #379: "The size (maximized) should be preserved".
    window = open_window(user, qtbot)
    window.showMaximized()
    qtbot.waitUntil(window.isMaximized)
    leave(user, qtbot, window, click_cancel(user))

    window = open_window(user, qtbot)
    assert window.isMaximized()
    leave(user, qtbot, window, click_cancel(user))


@WINDOWS
def test_escape_keeps_the_window_size(loaded, user, qtbot, open_window):
    # As #379's enlarged window, closed with Esc: it comes back as it was
    # left, as it does after Cancel.
    window = open_window(user, qtbot)
    window.resize(700, 500)
    qtbot.waitUntil(lambda: window.size() == QSize(700, 500))
    leave(user, qtbot, window, press_escape(user))

    window = open_window(user, qtbot)
    assert window.size() == QSize(700, 500)
    leave(user, qtbot, window, click_cancel(user))


def test_case_conversion_offers_sentence_case(loaded, user, qtbot):
    # #1120: make the existing sentence-case operation available without a script.
    user.click_menu('&Functions')
    window = opened(qtbot, CreateFunction)
    pick(user, qtbot, window.functions, 'Case Conversion')
    mode = window.stack.currentWidget().controls[0]
    pick(user, qtbot, mode, 'Sentence case')
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not window.isVisible())


def test_functions_preview_no_change(loaded, user, qtbot):
    # Synthetic: the docs are silent on the preview of a function that changes
    # nothing; Edit Action shows "No change." for it. The files have no genre.
    table, paths = loaded
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Format value')
    user.activate(function)
    widget = function.stack.currentWidget()
    type_into(user, widget.tagcombo.lineEdit(), 'genre')
    type_into(user, widget.controls[0].combo.lineEdit(), '')
    assert function.exlabel.text() == '<b>No change.</b>'
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_functions_window_says_when_a_function_has_no_preview(loaded, user, qtbot):
    # function.txt:8 lists Autonumbering. Synthetic: the docs are silent on the
    # preview of a function that can't show one.
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Autonumbering')
    assert function.exlabel.text() == 'No preview is shown for this function.'
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()


def test_add_action_prints_no_parse_error(loaded, user, qtbot, dialogs, capsys):
    # Synthetic: the docs are silent on the program's console output.
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', ('Upper', True))
    user.click(window.buttonlist.addButton)
    editor = opened(qtbot, CreateAction)
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    upper_case(user, qtbot, function, 'title')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: editor.listbox.count() == 1)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    assert Macro(action_path('Upper.action')).name == 'Upper'
    assert 'Error parsing' not in capsys.readouterr().out
    close_window(user, qtbot, window)


def test_edit_action_lists_the_steps(loaded, user, qtbot):
    # tut2.txt:52-58 "Select Case Conversion and click on Edit"; its screenshot
    # (tut1/caseaction.png) lists the step as "Convert Case: artist, album,
    # title: Mixed Case".
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 0)
    assert names(editor.listbox) == ['Convert Case: artist, album, title: Mixed Case']
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    close_window(user, qtbot, window)


def test_action_with_an_unknown_function(loaded, user, qtbot):
    # Synthetic action: menus.txt, Actions: "Edit Action lists such a step as
    # **Unknown function:** and the function's name ... Running the action
    # skips them."
    table, paths = loaded
    write_action(
        'mixed.action', 'Mixed up', [('nosuch', ['title'], ['x']), ('titleCase', ['title'], ['UPPER CASE', '., !'])]
    )
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Case Conversion', 'Mixed up', 'Standard']
    editor = edit_action(user, qtbot, window, 1)
    assert names(editor.listbox) == ['Unknown function: nosuch', 'Convert Case: title: UPPER CASE']
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    check(user, window, 'Mixed up')
    user.click(window.okcancel.okButton)
    written(qtbot, user, paths[1], 'title', ['TITLE 2'])
    expected = [{'artist': ['artist 1'], 'title': ['TITLE 1']}, {'artist': ['artist 2'], 'title': ['TITLE 2']}]
    assert in_files(paths) == expected
    qtbot.waitUntil(lambda: in_table(table) == expected)


def test_action_with_a_bad_saved_number(loaded, user, qtbot):
    # Synthetic action: the docs are silent on a saved number that isn't one;
    # the decision: the control's default, 1.
    write_action('count.action', 'Count', [('autonumbering', ['track'], ['abc', False, 1])])
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Case Conversion', 'Count', 'Standard']
    editor = edit_action(user, qtbot, window, 1)
    assert names(editor.listbox) == ['Autonumbering: track, Start: 1, Restart for dir: No, Padding: 1']
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    close_window(user, qtbot, window)


def test_bad_saved_number_doesnt_stop_startup(loaded, qtbot, restart):
    # Synthetic action: puddletag loads every saved action at start; the docs
    # are silent on a bad saved number, but the program must still start.
    write_action('count.action', 'Count', [('autonumbering', ['track'], ['abc', False, 1])])
    win = restart()
    assert win.isVisible()
    [menu] = [m for m in win.menuBar().findChildren(QMenu) if m.title() == '&Actions']
    assert '&Actions' in [item.text() for item in menu.actions()]


# tut2.txt:48 "Actions are just a bunch of functions run one after the other."
# The docs are silent: cancelling the name prompt, or OK with no name, adds
# nothing (the name is synthetic).
@pytest.mark.parametrize('answer', [('Upper', False), ('', True)], ids=['cancelled', 'no name'])
def test_new_action_cancelled_adds_nothing(answer, loaded, user, qtbot, dialogs):
    table, paths = loaded
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', answer)
    user.click(window.buttonlist.addButton)
    qtbot.wait(100)
    assert [name for name, args, kwargs in dialogs.calls] == ['QInputDialog.getText']
    assert none_shown(CreateAction)
    assert names(window.listbox) == DEFAULTS
    assert sorted(os.listdir(ACTIONDIR)) == ['caseconversion.action', 'standard.action']
    close_window(user, qtbot, window)
    assert in_files(paths) == [tags(1), tags(2)]
    assert in_table(table) == [tags(1), tags(2)]


def test_new_action_named_like_another_actions_file_keeps_that_file(loaded, user, qtbot, dialogs):
    # tut2.txt:48 "Actions are just a bunch of functions run one after the
    # other." The docs are silent: an action's file is named after it, and the
    # Standard action's is standard.action, so a new action named "standard"
    # (synthetic) gets a file of its own and Standard keeps its steps.
    before = steps('standard.action')
    window = open_actions(user, qtbot)
    dialogs.answer('QInputDialog.getText', ('standard', True))
    user.click(window.buttonlist.addButton)
    editor = opened(qtbot, CreateAction)
    user.click(editor.buttonlist.addButton)
    function = opened(qtbot, CreateFunction)
    upper_case(user, qtbot, function, 'title')
    user.click(function.okcancel.okButton)
    qtbot.waitUntil(lambda: editor.listbox.count() == 1)
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: not editor.isVisible())
    user.activate(window)
    assert names(window.listbox) == DEFAULTS + ['standard']
    assert sorted(os.listdir(ACTIONDIR)) == ['caseconversion.action', 'standard.action', 'standard_0.action']
    assert Macro(action_path('standard.action')).name == 'Standard'
    assert steps('standard.action') == before
    assert Macro(action_path('standard_0.action')).name == 'standard'
    assert steps('standard_0.action') == ['Convert Case: title: UPPER CASE']
    close_window(user, qtbot, window)
    window = open_actions(user, qtbot)
    assert names(window.listbox) == DEFAULTS + ['standard']
    close_window(user, qtbot, window)


def test_wheel_scrolls_a_tall_preview_down(loaded, user, qtbot):
    # function.txt (Format value) "Formats whatever is passed to it using the
    # Format string." Synthetic: the docs are silent on a preview taller than
    # its window; twelve synthetic fields make twelve lines, more than the
    # preview shows.
    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Format value')
    user.activate(function)
    widget = function.stack.currentWidget()
    type_into(user, widget.tagcombo.lineEdit(), 'a, b, c, d, e, f, g, h, i, j, k, l')
    type_into(user, widget.controls[0].combo.lineEdit(), 'x')
    label = function.exlabel
    qtbot.waitUntil(lambda: label.verticalScrollBar().isVisible())
    assert not label.horizontalScrollBar().isVisible()
    assert label.verticalScrollBar().value() == 0
    event = QWheelEvent(
        QPointF(5, 5),
        QPointF(label.mapToGlobal(QPoint(5, 5))),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(label.viewport(), event)
    assert label.verticalScrollBar().value() > 0
    user.click(function.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not function.isVisible())
    user.activate()


def test_option_saved_translated_opens_selected_and_saves_english(loaded, user, qtbot):
    # function.txt:41 "There are three types of case conversion: UPPER CASE,
    # ..."; #230: in French, UPPER CASE gave Mixed Case; puddletag up to 2.5.0
    # saved an option under its translated name. The docs are silent: the step
    # opens on that option and OK saves its English name. The action and the
    # translation are synthetic.
    write_action('upper.action', 'Upper', [('titleCase', ['title'], ['Synthetic upper', '., !'])])
    translator = SyntheticTranslation({('Functions', 'UPPER CASE'): 'Synthetic upper'})
    QApplication.installTranslator(translator)
    try:
        window = open_actions(user, qtbot)
        assert names(window.listbox) == DEFAULTS + ['Upper']
        editor = edit_action(user, qtbot, window, 2)
        select_row(user, editor.listbox, 0)
        user.click(editor.buttonlist.editButton)
        function = opened(qtbot, CreateFunction)
        combo = function.stack.currentWidget().controls[0]
        assert combo.currentText() == 'Synthetic upper'
        assert combo.currentData() == 'UPPER CASE'
        user.click(function.okcancel.okButton)
        qtbot.waitUntil(lambda: not function.isVisible())
        user.activate(editor)
        user.click(editor.okcancel.okButton)
        qtbot.waitUntil(lambda: not editor.isVisible())
        user.activate(window)
        close_window(user, qtbot, window)
    finally:
        QApplication.removeTranslator(translator)
    with open(action_path('upper.action'), encoding='utf-8') as f:
        assert json.load(f)['Func0']['arguments'] == ['UPPER CASE', '., !']


@pytest.fixture
def plugin_function(monkeypatch):
    """A synthetic plugin's function, loaded when puddletag starts, so the
    Functions dock lists it: list this fixture before loaded."""
    from puddlestuff import functions
    from puddlestuff.util import PluginFunction

    def exclaim(text, loud):
        return text + '!' if loud else text

    monkeypatch.setitem(
        functions.functions,
        'synthetic_exclaim',
        PluginFunction('Synthetic exclaim', exclaim, 'Exclaim $0, loud: $1', args=[('&Loud', 'check', True)]),
    )


def test_functions_dock_opens_on_the_first_function_once_the_last_is_gone(
    plugin_function, loaded, mainwin, user, qtbot, restart, monkeypatch
):
    # menus.txt (Windows > Functions) "Shows the Functions dialog as a tool
    # window. Click Apply to apply changes to the selected files." The docs
    # say nothing more. The dock opens on the function it showed when
    # puddletag quit. If that function is gone at the next start (a synthetic
    # plugin function whose plugin was turned off), the dock opens on the
    # first function of its list, Autonumbering, as on a first start.
    from PyQt6.QtWidgets import QPushButton

    from puddlestuff import functions, puddletag
    from puddlestuff.mainwin.action_dialogs import FunctionDialog

    table, paths = loaded
    user.click_menu('Functions')
    [dock] = mainwin.findChildren(FunctionDialog)
    qtbot.waitUntil(dock.isVisible)
    pick(user, qtbot, dock.functions, 'Synthetic exclaim')
    user.activate()
    type_into(user, dock.stack.currentWidget().tagcombo.lineEdit(), 'title')
    [apply] = [b for b in dock.findChildren(QPushButton) if b.text() == 'Appl&y']
    user.click(apply)
    written(qtbot, user, paths[1], 'title', ['title 2!'])
    # The next start loads no plugin function: the old window's close, in
    # restart(), still finds the function and saves it as the one used last.
    real_load_plugins = puddletag.load_plugins

    def without_the_plugin():
        functions.functions.pop('synthetic_exclaim', None)
        return real_load_plugins()

    monkeypatch.setattr(puddletag, 'load_plugins', without_the_plugin)
    win = restart()
    assert PuddleConfig().get('functions', 'last_used', '') == 'synthetic_exclaim'
    [dock] = win.findChildren(FunctionDialog)
    # Open when puddletag quit, the dock comes back open.
    qtbot.waitUntil(dock.isVisible)
    assert 'Synthetic exclaim' not in [dock.functions.itemText(i) for i in range(dock.functions.count())]
    assert dock.functions.currentText() == 'Autonumbering'
    assert dock.stack.currentWidget().func.funcname == 'Autonumbering'


# The docs don't say; two actions can't share a name, as Rename refuses one
# (test_rename_to_a_taken_name_says_so): they're ticked by name, so ticking
# one ticks both next time.
@pytest.mark.parametrize('how', ['add', 'duplicate'])
def test_taken_name_is_refused_for_a_new_action(how, loaded, user, qtbot, dialogs, listed):
    window = open_actions(user, qtbot)
    files = sorted(os.listdir(ACTIONDIR))
    select_row(user, window.listbox, 0)
    dialogs.answer('QInputDialog.getText', ('Standard', True))
    user.click(window.buttonlist.addButton if how == 'add' else window.buttonlist.duplicateButton)
    qtbot.waitUntil(lambda: window.refusal.isVisible() or not none_shown(CreateAction))
    refused(window, listed, 'An action named <b>Standard</b> already exists.')
    assert window.isVisible()
    assert none_shown(CreateAction)
    assert names(window.listbox) == DEFAULTS
    assert sorted(os.listdir(ACTIONDIR)) == files
    close_window(user, qtbot, window)


# Steps puddletag doesn't know: a function of a plugin that is off or
# didn't load, or of a newer puddletag, and a step it can't read.

DOCS = Path(__file__).parents[2] / 'docs'
FUNCTION_EXAMPLE = DOCS / 'source' / 'functionplugin'

# Synthetic steps, each as puddletag saves one: a function a newer
# puddletag could have; the docs' Function plugin example, "Append text to
# artist" (plugins.txt), on the genre; Case Conversion with its arguments
# changed by hand to a number; Case Conversion to UPPER CASE on the title.
NEWER_STEP = {'arguments': ['x'], 'fields': ['genre'], 'func_name': 'nosuch', 'module': 'puddlestuff.functions'}
PLUGIN_STEP = {
    'arguments': ['_live', 'One', False],
    'fields': ['genre'],
    'func_name': 'append_text',
    'module': 'puddlestuff.plugins.functionplugin',
}
UNREADABLE_STEP = {'arguments': 5, 'fields': ['title'], 'func_name': 'titleCase', 'module': 'puddlestuff.functions'}
UPPER_TITLE = {
    'arguments': ['UPPER CASE', '., !'],
    'fields': ['title'],
    'func_name': 'titleCase',
    'module': 'puddlestuff.functions',
}


def upper(i):
    """Synthetic file i once UPPER_TITLE ran on it."""
    return {'artist': [f'artist {i}'], 'title': [f'TITLE {i}']}


def write_steps(filename, name, *sections):
    """A synthetic .action file holding these steps, in order, as written.
    Returns what it wrote."""
    data = {'info': {'name': name}}
    data.update((f'Func{i}', section) for i, section in enumerate(sections))
    with open(action_path(filename), 'w', encoding='utf-8') as f:
        json.dump(data, f)
    return data


def saved(filename):
    """The .action file, as JSON."""
    with open(action_path(filename), encoding='utf-8') as f:
        return json.load(f)


def forget_plugins():
    """As a new puddletag process: no plugin's function among the scripting
    functions, no plugin module imported from the user's plugin folder.
    MainWin adds a ticked plugin's functions to module-level lists and
    Python keeps the module, so a test that ticked one would leave them to
    the next test in the process."""

    def from_plugin(function):
        # A PluginFunction wraps the plugin's own function.
        return getattr(function, 'function', function).__module__.startswith('puddlestuff.plugins.')

    for key in [key for key, function in functions.functions.items() if from_plugin(function)]:
        del functions.functions[key]
    functions.no_preview[:] = [function for function in functions.no_preview if not from_plugin(function)]
    for name in [
        name
        for name, module in sys.modules.items()
        if name.startswith('puddlestuff.plugins.') and (getattr(module, '__file__', None) or '').startswith(PLUGINDIR)
    ]:
        del sys.modules[name]
    importlib.invalidate_caches()


@pytest.fixture
def no_plugin_functions():
    forget_plugins()
    yield
    forget_plugins()


def tick(*folders):
    """The profile as ticking these plugins on the Plugins page in an
    earlier session leaves it."""
    PuddleConfig().set('plugins', 'to_load', list(folders))


@pytest.fixture
def example_plugin(clean_profile, no_plugin_functions):
    """The docs' Function plugin example saved in the user's plugin
    folder, as plugins.txt says, not ticked. Plugins load when puddletag
    starts: list this fixture before loaded."""
    shutil.copytree(FUNCTION_EXAMPLE, Path(PLUGINDIR) / FUNCTION_EXAMPLE.name)


@pytest.fixture
def example_plugin_on(example_plugin):
    tick('functionplugin')


def write_failing_plugin(code):
    """A synthetic plugin, ticked, whose __init__.py is code."""
    folder = Path(PLUGINDIR) / 'brokenfuncs'
    folder.mkdir(parents=True)
    (folder / 'info').write_text(
        '[info]\nauthor = Synthetic Author\ndescription = A synthetic plugin\n'
        'name = Broken Functions\npuddletag_version = 2.5.0\nversion = 1.0\n'
    )
    (folder / '__init__.py').write_text(code)
    tick('brokenfuncs')


@pytest.fixture
def broken_plugin(clean_profile, no_plugin_functions):
    """A synthetic plugin, ticked, that fails to import: list this fixture
    before loaded."""
    write_failing_plugin("raise RuntimeError('synthetic import failure')\n")


@pytest.fixture
def plugin_missing_a_library(clean_profile, no_plugin_functions):
    """A synthetic plugin, ticked, that needs a library that isn't
    installed: list this fixture before loaded."""
    write_failing_plugin('import nosuch_library\n')


def tick_plugin(user, page, name):
    """Clicks the plugin's check box on the Plugins page of Preferences, at
    the style's check indicator rect."""
    listbox = page._listbox
    [item] = listbox.findItems(name, Qt.MatchFlag.MatchExactly)
    option = QStyleOptionViewItem()
    listbox.initViewItemOption(option)
    option.rect = listbox.visualItemRect(item)
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    box = listbox.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, listbox)
    user.click(listbox.viewport(), box.center())
    assert item.checkState() == Qt.CheckState.Checked


def run_checked(user, qtbot, window, name):
    """Ticks the action and clicks OK: it runs on the selected files."""
    check(user, window, name)
    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: not window.isVisible())


def skipped_steps(listed):
    """The warnings about skipped steps that Messages lists: (text, details)."""
    return [(m.text(), m.details()) for m in listed.messages(logging.WARNING) if m.text().startswith('Action ')]


@pytest.mark.parametrize('how', ['duplicate', 'editor ok', 'rename'])
def test_unknown_step_kept_when_the_action_is_saved(how, no_plugin_functions, loaded, user, qtbot, dialogs):
    # menus.txt, Actions: "puddletag keeps both as the action's file holds
    # them when you edit, rename or duplicate the action". Synthetic action:
    # the docs' Function plugin example's step, its plugin not installed.
    original = write_steps('tidy.action', 'Tidy', UPPER_TITLE, PLUGIN_STEP)
    window = open_actions(user, qtbot)
    assert names(window.listbox) == DEFAULTS + ['Tidy']
    if how == 'editor ok':
        editor = edit_action(user, qtbot, window, 2)
        user.click(editor.okcancel.okButton)
        qtbot.waitUntil(lambda: none_shown(CreateAction))
        expected = {'tidy.action': original}
    elif how == 'rename':
        rename(user, window, 2, 'Tidy up')
        qtbot.waitUntil(lambda: window.listbox.item(2).text() == 'Tidy up')
        expected = {'tidy.action': dict(original, info={'name': 'Tidy up'})}
    else:
        select_row(user, window.listbox, 2)
        dialogs.answer('QInputDialog.getText', ('Copy', True))
        user.click(window.buttonlist.duplicateButton)
        editor = shown(qtbot, CreateAction)
        user.click(editor.okcancel.okButton)
        qtbot.waitUntil(lambda: none_shown(CreateAction))
        expected = {'Copy.action': dict(original, info={'name': 'Copy'}), 'tidy.action': original}
    for filename, data in expected.items():
        assert saved(filename) == data
    user.activate(window)
    close_window(user, qtbot, window)


def test_unknown_step_listed_in_edit_action(no_plugin_functions, loaded, user, qtbot):
    # menus.txt, Actions: "Edit Action lists such a step as **Unknown
    # function:** and the function's name ... you can move or remove them,
    # but not edit them." Synthetic action.
    write_steps('tidy.action', 'Tidy', UPPER_TITLE, PLUGIN_STEP)
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 2)
    assert names(editor.listbox) == ['Convert Case: title: UPPER CASE', 'Unknown function: append_text']
    select_row(user, editor.listbox, 1)
    buttons = editor.buttonlist
    assert not buttons.editButton.isEnabled()
    assert not buttons.duplicateButton.isEnabled()
    assert buttons.removeButton.isEnabled()
    assert buttons.moveupButton.isEnabled()
    user.double_click(editor.listbox.viewport(), editor.listbox.visualItemRect(editor.listbox.item(1)).center())
    qtbot.wait(100)
    assert none_shown(CreateFunction)
    select_row(user, editor.listbox, 0)
    assert buttons.editButton.isEnabled()
    user.click(editor.okcancel.cancelButton)
    qtbot.waitUntil(lambda: none_shown(CreateAction))
    user.activate(window)
    close_window(user, qtbot, window)


@pytest.mark.parametrize(
    'button, expected',
    [('moveupButton', [PLUGIN_STEP, UPPER_TITLE]), ('removeButton', [UPPER_TITLE])],
    ids=['move up', 'remove'],
)
def test_unknown_step_moved_or_removed(button, expected, no_plugin_functions, loaded, user, qtbot):
    # menus.txt, Actions: "you can move or remove them". Synthetic action.
    write_steps('tidy.action', 'Tidy', UPPER_TITLE, PLUGIN_STEP)
    window = open_actions(user, qtbot)
    editor = edit_action(user, qtbot, window, 2)
    assert names(editor.listbox)[1] == 'Unknown function: append_text'
    select_row(user, editor.listbox, 1)
    user.click(getattr(editor.buttonlist, button))
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: none_shown(CreateAction))
    assert saved('tidy.action') == {'info': {'name': 'Tidy'}, **{f'Func{i}': step for i, step in enumerate(expected)}}
    user.activate(window)
    close_window(user, qtbot, window)


def test_puddletag_starts_with_a_step_it_cant_read(mainwin, user, qtbot, restart):
    # menus.txt, Actions: "a step puddletag can't read, one changed by hand
    # say, as **Unreadable step:**. puddletag keeps both as the action's file
    # holds them when you edit ... the action". Synthetic action.
    original = write_steps('tidy.action', 'Tidy', UNREADABLE_STEP, UPPER_TITLE)
    win = restart()
    user = type(user)(qtbot, win)
    user.click_menu('Actions')
    [dock] = win.findChildren(ActionDialog)
    qtbot.waitUntil(dock.isVisible)
    assert names(dock.listbox) == DEFAULTS + ['Tidy']
    editor = edit_action(user, qtbot, dock, 2)
    assert names(editor.listbox) == ['Unreadable step: titleCase', 'Convert Case: title: UPPER CASE']
    user.click(editor.okcancel.okButton)
    qtbot.waitUntil(lambda: none_shown(CreateAction))
    assert saved('tidy.action') == original


def test_kept_step_runs_once_its_plugin_is_on(example_plugin, loaded, user, qtbot, restart, tmp_path):
    # plugins.txt: "To use a plugin, tick it on the Plugins page of
    # Edit->Preferences, then restart puddletag." menus.txt, Actions:
    # "puddletag keeps both ... when you edit, rename or duplicate the
    # action ... Once the plugin is back, the step runs again." The example
    # returns the artist followed by its text. Synthetic action and files.
    table, paths = loaded
    write_steps('tidy.action', 'Tidy', UPPER_TITLE, PLUGIN_STEP)
    window = open_actions(user, qtbot)
    rename(user, window, 2, 'Tidy up')
    qtbot.waitUntil(lambda: window.listbox.item(2).text() == 'Tidy up')
    close_window(user, qtbot, window)
    dialog = user.open_preferences('Plugins')
    tick_plugin(user, dialog.stack.currentWidget(), 'Example Functions')
    user.close_preferences(dialog)
    win = restart()
    user = type(user)(qtbot, win)
    win.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: win._table.model().rowCount() == 2)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    window = open_actions(user, qtbot)
    run_checked(user, qtbot, window, 'Tidy up')
    written(qtbot, user, paths[1], 'genre', ['artist 2_live'])
    expected = [dict(upper(i), genre=[f'artist {i}_live']) for i in (1, 2)]
    assert in_files(paths) == expected
    assert in_table(win._table) == expected


def skipped_once(loaded, user, qtbot, listed, *sections, quick=False):
    """Runs the synthetic action Tidy, whose second step puddletag skips,
    from the Actions window (or Quick Actions) on the two files, and
    returns the one warning that Messages lists: (text, details)."""
    table, paths = loaded
    write_steps('tidy.action', 'Tidy', *sections)
    if quick:
        user.click_menu('&QuickActions')
        window = opened(qtbot, ActionWindow)
        user.activate(window)
    else:
        window = open_actions(user, qtbot)
    run_checked(user, qtbot, window, 'Tidy')
    written(qtbot, user, paths[1], 'title', ['TITLE 2'])
    [(text, details)] = skipped_steps(listed)
    assert details.startswith(f'{action_path("tidy.action")}, Func1:\n')
    qtbot.waitUntil(lambda: in_table(table) == [upper(1), upper(2)])
    assert in_files(paths) == [upper(1), upper(2)]
    return text, details


# menus.txt, Actions: "Running the action skips them and says so in
# **Messages** (Help menu): which step, and why, such as the plugin to tick
# on the Plugins page of Edit->Preferences." The texts themselves are
# docs-silent; the actions and files are synthetic.
@pytest.mark.parametrize('module', ['nosuch.module', 'puddlestuff.functions'])
def test_running_an_action_says_which_step_it_skipped(module, loaded, user, qtbot, listed):
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, dict(NEWER_STEP, module=module))
    assert text == (
        'Action Tidy skipped step 2, nosuch: puddletag has no such function. '
        'The action may come from a newer version of puddletag.'
    )
    assert f'"module": "{module}"' in details
    assert 'Traceback' not in details
    assert [m.levelname for m in listed.messages(logging.WARNING)] == ['WARNING']


def test_skipped_step_of_a_plugin_that_is_off(example_plugin, loaded, user, qtbot, listed):
    # Also plugins.txt: "To use a plugin, tick it on the Plugins page of
    # Edit->Preferences, then restart puddletag."
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, PLUGIN_STEP)
    assert text == (
        'Action Tidy skipped step 2, append_text: its plugin, Example Functions, is off. '
        'Tick it on the Plugins page of Edit->Preferences, then restart puddletag.'
    )
    assert 'Traceback' not in details


def test_skipped_step_of_a_plugin_that_didnt_load(broken_plugin, loaded, user, qtbot, listed):
    # Also plugins.txt: "A plugin that can't be loaded is left out, and the
    # reason is listed in **Messages** (Help menu)."
    step = {'arguments': [], 'fields': ['genre'], 'func_name': 'tidy_up', 'module': 'puddlestuff.plugins.brokenfuncs'}
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, step)
    assert (
        text == "Action Tidy skipped step 2, tidy_up: its plugin, Broken Functions, didn't load when puddletag started."
    )
    assert 'RuntimeError: synthetic import failure' in details


def test_skipped_step_of_a_plugin_missing_a_library(plugin_missing_a_library, loaded, user, qtbot, listed):
    # Also plugins.txt: "A plugin that can't be loaded is left out, and the
    # reason is listed in **Messages** (Help menu)." A library that isn't
    # installed is a failure you can put right: the details say which, with
    # no traceback.
    step = {'arguments': [], 'fields': ['genre'], 'func_name': 'tidy_up', 'module': 'puddlestuff.plugins.brokenfuncs'}
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, step)
    assert (
        text == "Action Tidy skipped step 2, tidy_up: its plugin, Broken Functions, didn't load when puddletag started."
    )
    assert details.endswith("No module named 'nosuch_library'")
    assert 'Traceback' not in details


def test_skipped_step_of_a_plugin_that_isnt_installed(no_plugin_functions, loaded, user, qtbot, listed):
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, PLUGIN_STEP)
    assert text == (
        'Action Tidy skipped step 2, append_text: it needs the plugin in the folder functionplugin, '
        f"which isn't installed. Put that folder in {PLUGINDIR}, tick the plugin on the Plugins page "
        'of Edit->Preferences, then restart puddletag.'
    )
    assert 'Traceback' not in details


def test_skipped_step_its_plugin_doesnt_have(example_plugin_on, loaded, user, qtbot, listed):
    step = {
        'arguments': ['x'],
        'fields': ['genre'],
        'func_name': 'nosuch',
        'module': 'puddlestuff.plugins.functionplugin',
    }
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, step)
    assert text == 'Action Tidy skipped step 2, nosuch: its plugin, Example Functions, has no such function.'
    assert 'Traceback' not in details


def test_skipped_step_puddletag_cant_read(loaded, user, qtbot, listed):
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, UNREADABLE_STEP)
    assert text == (
        "Action Tidy skipped step 2, titleCase: puddletag couldn't read the step "
        "(TypeError: 'int' object is not iterable)."
    )
    assert 'Traceback (most recent call last)' in details
    assert "TypeError: 'int' object is not iterable" in details


def test_quick_action_says_which_step_it_skipped(loaded, user, qtbot, listed):
    # Also menus.txt, Quick Actions: "all the functions in an action is
    # applied to the selected cells".
    text, details = skipped_once(loaded, user, qtbot, listed, UPPER_TITLE, NEWER_STEP, quick=True)
    assert text == (
        'Action Tidy skipped step 2, nosuch: puddletag has no such function. '
        'The action may come from a newer version of puddletag.'
    )


def test_apply_with_no_file_selected_says_nothing(mainwin, user, qtbot, restart, listed):
    # Docs silent; the decision: nothing ran, so nothing was skipped.
    # Synthetic action.
    write_steps('tidy.action', 'Tidy', UPPER_TITLE, NEWER_STEP)
    win = restart()
    user = type(user)(qtbot, win)
    user.click_menu('Actions')
    [dock] = win.findChildren(ActionDialog)
    qtbot.waitUntil(dock.isVisible)
    check(user, dock, 'Tidy')
    from PyQt6.QtWidgets import QPushButton

    [apply] = [b for b in dock.findChildren(QPushButton) if b.text() == 'Appl&y']
    user.click(apply)
    qtbot.wait(200)
    assert skipped_steps(listed) == []


def png(width):
    """A synthetic PNG picture, width pixels wide."""
    picture = QImage(width, 1, QImage.Format.Format_RGB32)
    picture.fill(0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, 'PNG')
    return bytes(buffer.data())


@pytest.fixture
def artwork_action(mainwin, make_audio, tmp_path, qtbot, user):
    """One synthetic MP3, art/01.mp3 (artist 'artist 1', title 'title 1'),
    with a.png and b.png beside it, loaded and selected; and a function
    that saves the synthetic action Art, one Load Artwork step with these
    file names, as a hand-written .action file. Returns (path, save)."""
    path = make_audio('01.mp3', tmp_path / 'art', artist='artist 1', title='title 1')
    (path.parent / 'a.png').write_bytes(png(10))
    (path.parent / 'b.png').write_bytes(png(20))
    mainwin.openDir(str(path.parent), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))

    def save(names):
        write_action('art.action', 'Art', [('load_images', ['__all'], [names, '', False])])

    return path, save


def preview_of_artwork(user, window):
    """The Actions window's preview of the ticked Art action."""
    check(user, window, 'Art')
    return window._examplelabel.text()


@pytest.mark.parametrize(
    'names, expected',
    [
        pytest.param('a.png', '<b>__image</b>: 1 image', id='one'),
        pytest.param('a.png;b.png', '<b>__image</b>: 2 images', id='two'),
    ],
)
def test_action_preview_counts_the_images(artwork_action, mainwin, user, qtbot, names, expected):
    # function.txt, Load Artwork: "Loads the artwork in filenames to the
    # specified file." The preview's wording is the maintainer's call.
    # Synthetic file, pictures and action.
    path, save = artwork_action
    save(names)
    window = open_actions(user, qtbot)
    assert preview_of_artwork(user, window) == expected
    close_window(user, qtbot, window)
    assert audioinfo.Tag(str(path)).images == []
    assert mainwin._table.model().taginfo[0].images == []


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read any file')
def test_action_names_a_cover_it_cant_read(artwork_action, mainwin, make_audio, user, qtbot, listed):
    # menus.txt, Messages: "what it couldn't do ..., and why." The docs are
    # silent on a cover it can't read, or a folder a wildcard matches: a run
    # names each once, however many files it covers, and the action's preview
    # says nothing. Synthetic file, pictures and action.
    path, save = artwork_action
    second = make_audio('02.mp3', path.parent, artist='artist 2', title='title 2')
    folder = path.parent / 'covers'
    folder.mkdir()
    save('a.png;b.png;cover*')
    mainwin.openDir(str(path.parent), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)
    # Once the folder is open: opening it would name the cover too.
    locked = path.parent / 'a.png'
    locked.chmod(0)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Qt.KeyboardModifier.ShiftModifier)
    window = open_actions(user, qtbot)
    assert preview_of_artwork(user, window) == '<b>__image</b>: 1 image'
    assert listed(logging.WARNING) == []

    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    written(qtbot, user, second, '__num_images', '1')

    assert audioinfo.Tag(str(path))['__num_images'] == '1'
    assert listed(logging.WARNING) == [
        ('WARNING', f"Couldn't read the cover {locked}: Permission denied"),
        ('WARNING', f"Couldn't read the cover {folder}: Is a directory"),
    ]
    message = listed.messages(logging.WARNING)[0]
    assert message.details() == ''
    assert 'PermissionError' in message.line


@pytest.mark.parametrize(
    'names, expected',
    [
        pytest.param('a.png', '<b>__image</b>: 1 Bild', id='one'),
        pytest.param('a.png;b.png', '<b>__image</b>: 2 Bilder', id='two'),
    ],
)
def test_action_preview_image_count_is_translated(artwork_action, mainwin, user, qtbot, names, expected):
    # translate.txt: "Open this file in Qt Linguist and translate to your
    # heart's content."; function.txt, Load Artwork: "Loads the artwork in
    # filenames to the specified file." Synthetic file, pictures, action and
    # translation. Qt fills %n only when the code passes the count.
    path, save = artwork_action
    save(names)
    translator = SyntheticTranslation({('Defaults', '%n images'): '%n Bilder', ('Defaults', '1 image'): '1 Bild'})
    QApplication.installTranslator(translator)
    try:
        window = open_actions(user, qtbot)
        assert preview_of_artwork(user, window) == expected
        close_window(user, qtbot, window)
    finally:
        QApplication.removeTranslator(translator)
    assert audioinfo.Tag(str(path)).images == []
    assert mainwin._table.model().taginfo[0].images == []
