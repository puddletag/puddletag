"""Edits made in the Extended Tags dock and not saved, when other files are
selected or the files leave the table (plugins.txt, Extended Tags):
puddletag asks whether to save them. Each answer is checked in the files,
the table and the dock. Synthetic files.
"""
import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QMessageBox

from puddlestuff.helperwin import ExTags
from puddlestuff.mainwin.tagpanel import FrameCombo
from puddlestuff.puddleobjects import MoveButtons
from test_extended_tags import (click_row, double_click_row, edit_field, fill_field, in_file, row_of, rows,
                                show_dock)
from test_extended_tags import dock as dock
from test_extended_tags import load as load
from test_filter_panel import enter_filter
from test_tag_panel import fill
from test_tag_panel import shown as panel_shown

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Cancel = QMessageBox.StandardButton.Cancel
Discard = QMessageBox.StandardButton.Discard
No = QMessageBox.StandardButton.No
Save = QMessageBox.StandardButton.Save

DOCK = 'Save the changes made in Extended Tags to this file?\n\n01.mp3'
PANEL = 'Save the text typed in the Tag Panel to this file?\n\n01.mp3'
EDITED = [('album', 'A1'), ('genre', 'Rock'), ('title', 'T1')]
UNEDITED = [('album', 'A1'), ('title', 'T1')]


def questions(dialogs):
    return [args[2] for name, args, kwargs in dialogs.calls if name == 'QMessageBox.question']


def genres(paths):
    return [in_file(path).get('genre') for path in paths]


def add_genre(user, qtbot, widget):
    user.click(widget.listbuttons.addButton)
    fill_field(user, qtbot, 'genre', 'Rock')
    user.activate()


def sort_by_title(user):
    header = user.table.horizontalHeader()
    user.click(header.viewport(), QPoint(header.sectionViewportPosition(user.cell(0, 'title').column()) + 20, 5))


@pytest.fixture
def edited(dock, mainwin, load, user, qtbot):
    """Two files, the first selected, with genre Rock added in the dock and
    not saved."""
    paths = load({'album': 'A1', 'title': 'T1'}, {'album': 'A2', 'title': 'T2'})
    widget = show_dock(user, qtbot, mainwin)
    user.click_cell(user.cell(0, 'title'))
    add_genre(user, qtbot, widget)
    return widget, paths


def statuses(widget):
    return [widget.table.item(row, 0).status for row in range(widget.table.rowCount())]


LOST = pytest.mark.xfail(strict=True, reason="the dock's unsaved edits are lost without a question")


@LOST
@pytest.mark.parametrize('answer', [pytest.param(Cancel, id='Cancel'),
                                    pytest.param(Discard, id='Discard'),
                                    pytest.param(Save, id='Save')])
def test_other_row_asks(edited, mainwin, user, qtbot, dialogs, answer):
    # plugins.txt: "If you select other files, [...] puddletag asks whether
    # to save them". Docs silent on the answers' effects; the maintainer's
    # call: those of the Tag Panel's question.
    widget, paths = edited
    dialogs.answer('QMessageBox.question', answer)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [DOCK])
    if answer == Save:
        qtbot.waitUntil(lambda: genres(paths) == [['Rock'], None])
        user.activate()
        assert rows(widget) == [('album', 'A2'), ('title', 'T2')]
        user.click_cell(user.cell(0, 'title'))
        assert rows(widget) == EDITED
        user.click_menu('&Undo')
        qtbot.waitUntil(lambda: genres(paths) == [None, None])
        assert not user.action('&Undo').isEnabled()
    elif answer == Discard:
        assert genres(paths) == [None, None]
        user.click_cell(user.cell(0, 'title'))
        assert rows(widget) == UNEDITED
    else:
        qtbot.waitUntil(lambda: user.table.selectedRows == [0])
        assert rows(widget) == EDITED
        assert genres(paths) == [None, None]
        user.activate()
        user.click_menu('Save Extended')
        qtbot.waitUntil(lambda: genres(paths) == [['Rock'], None])
        assert questions(dialogs) == [DOCK]


def another_cell(user, mainwin):
    user.click_cell(user.cell(1, 'artist'))


def cell_edited(user, mainwin):
    user.double_click_cell(user.cell(1, 'artist'))
    user.type('Zed')
    user.press(Key.Key_Return)


def sorted_by_title(user, mainwin):
    sort_by_title(user)


def filter_shows_the_file(user, mainwin):
    enter_filter(user, mainwin, 'T2')


@LOST
@pytest.mark.parametrize('command, artist', [pytest.param(another_cell, None, id='another cell of the row'),
                                             pytest.param(cell_edited, 'Zed', id='cell edited'),
                                             pytest.param(sorted_by_title, None, id='sorted'),
                                             pytest.param(filter_shows_the_file, None, id='Filter shows the file')])
def test_edits_stay_while_the_same_file_is_selected(dock, mainwin, load, user, qtbot, dialogs, command, artist):
    # plugins.txt: "while the same files stay selected, your changes stay in
    # the window". Docs silent: which commands keep the files selected.
    paths = load({'title': 'T1'}, {'title': 'T2'})
    widget = show_dock(user, qtbot, mainwin)
    user.click_cell(user.cell(1, 'title'))
    add_genre(user, qtbot, widget)
    edit_field(user, qtbot, widget, 'title', 'New')
    user.activate()
    command(user, mainwin)
    qtbot.wait(200)
    assert dialogs.calls == []
    expected = [('genre', 'Rock'), ('title', 'New')]
    if artist:
        expected.insert(0, ('artist', artist))
    assert rows(widget) == expected
    assert 'genre' not in in_file(paths[1])
    assert in_file(paths[1])['title'] == ['T2']

    user.activate()
    user.click_menu('Save Extended')
    qtbot.waitUntil(lambda: in_file(paths[1]).get('title') == ['New'])
    assert in_file(paths[1])['genre'] == ['Rock']
    assert in_file(paths[1]).get('artist') == (['Zed'] if artist else None)


@LOST
def test_every_kind_of_edit_is_put_back(dock, mainwin, load, user, qtbot, dialogs):
    # plugins.txt: "while the same files stay selected, your changes stay in
    # the window". Docs silent on which kinds of change; synthetic files.
    paths = load({'album': 'A1', 'title': 'T1'},
                 {'album': 'A2', 'artist': ['One', 'Two'], 'composer': 'C', 'genre': 'Pop', 'title': 'T2'})
    widget = show_dock(user, qtbot, mainwin)
    user.click_cell(user.cell(1, 'title'))
    edit_field(user, qtbot, widget, 'title', 'New')
    user.activate()
    double_click_row(user, widget, row_of(widget, 'artist', 'Two'))
    fill_field(user, qtbot, value='Three', button='E&dit')
    user.activate()
    click_row(user, widget, row_of(widget, 'genre'))
    user.click(widget.listbuttons.removeButton)
    double_click_row(user, widget, row_of(widget, 'composer'))
    fill_field(user, qtbot, field='mood', button='E&dit')
    user.activate()
    before = (rows(widget), statuses(widget))

    sort_by_title(user)
    qtbot.wait(200)
    assert (rows(widget), statuses(widget)) == before
    assert dialogs.calls == []

    for field in ('title', 'composer', 'genre'):
        click_row(user, widget, row_of(widget, field))
        user.click(widget._reset)
    user.activate()
    user.click_menu('Save Extended')
    qtbot.waitUntil(lambda: in_file(paths[1]).get('artist') == ['One', 'Three'])
    assert in_file(paths[1]) == {'album': ['A2'], 'artist': ['One', 'Three'], 'composer': ['C'], 'genre': ['Pop'],
                                 'title': ['T2']}


@LOST
@pytest.mark.parametrize('answer', [pytest.param(Cancel, id='Cancel'),
                                    pytest.param(Discard, id='Discard'),
                                    pytest.param(Save, id='Save')])
@pytest.mark.parametrize('command', ['&Refresh', '&Unload Everything', '&Exit'])
def test_commands_that_take_the_files_out_ask(edited, mainwin, user, qtbot, dialogs, command, answer):
    # plugins.txt: "If you [...] load or refresh folders, unload everything
    # or exit before that, puddletag asks whether to save them".
    widget, paths = edited
    model = user.table.model()
    before = list(model.taginfo)
    dialogs.answer('QMessageBox.question', answer)
    user.click_menu(command)
    assert questions(dialogs) == [DOCK]
    assert genres(paths) == ([['Rock'], None] if answer == Save else [None, None])

    if answer == Cancel:
        qtbot.wait(200)
        assert mainwin.isVisible()
        assert len(model.taginfo) == 2 and all(a is b for a, b in zip(model.taginfo, before))
        assert rows(widget) == EDITED
    elif command == '&Exit':
        assert not mainwin.isVisible()
    elif command == '&Unload Everything':
        qtbot.waitUntil(lambda: model.rowCount() == 0)
        assert rows(widget) == []
    else:
        expected = EDITED if answer == Save else UNEDITED
        qtbot.waitUntil(lambda: rows(widget) == expected and not any(a is b for a in model.taginfo for b in before))


def row_clicked(user, qtbot, widget):
    click_row(user, widget, 0)


def title_reset(user, qtbot, widget):
    edit_field(user, qtbot, widget, 'title', 'New')
    user.activate()
    click_row(user, widget, row_of(widget, 'title'))
    user.click(widget._reset)


def title_typed_back(user, qtbot, widget):
    edit_field(user, qtbot, widget, 'title', 'New')
    user.activate()
    edit_field(user, qtbot, widget, 'title', 'T1')


def field_added_then_removed(user, qtbot, widget):
    add_genre(user, qtbot, widget)
    click_row(user, widget, row_of(widget, 'genre'))
    user.click(widget.listbuttons.removeButton)


def title_removed_then_reset(user, qtbot, widget):
    click_row(user, widget, row_of(widget, 'title'))
    user.click(widget.listbuttons.removeButton)
    click_row(user, widget, row_of(widget, 'title'))
    user.click(widget._reset)


@pytest.mark.parametrize('change', [pytest.param(row_clicked, id='click'),
                                    pytest.param(title_reset, id='edited then reset'),
                                    pytest.param(title_typed_back, id='typed back'),
                                    pytest.param(field_added_then_removed, id='added then removed'),
                                    pytest.param(title_removed_then_reset, id='removed then reset')])
def test_no_edit_asks_nothing(dock, mainwin, load, user, qtbot, dialogs, change):
    # Docs silent; a change that leaves every row as the file has it isn't
    # an unsaved edit. Synthetic files.
    load({'title': 'T1'}, {'title': 'T2'})
    widget = show_dock(user, qtbot, mainwin)
    user.click_cell(user.cell(0, 'title'))
    change(user, qtbot, widget)
    user.activate()
    user.click_cell(user.cell(1, 'title'))
    qtbot.wait(200)
    assert dialogs.calls == []


PANEL_TEXT = [pytest.param([Save, Save], [PANEL, DOCK], ['Typed'], ['Rock'], 'Typed', id='Save, Save'),
              pytest.param([Save, Cancel], [PANEL, DOCK], ['Typed'], None, 'Typed', id='Save, Cancel'),
              pytest.param([Cancel], [PANEL], ['A1'], None, 'Typed', id='Cancel'),
              pytest.param([Discard, Cancel], [PANEL, DOCK], ['A1'], None, 'A1', id='Discard, Cancel')]


@pytest.mark.parametrize('how, answers, asked, album, genre, typed', [
    pytest.param(how, *case.values, id=f'{case.id}-{how}',
                 # The Tag Panel's question alone, answered Cancel, stops the exit.
                 marks=[] if (how, case.id) == ('exit', 'Cancel') else LOST)
    for case in PANEL_TEXT for how in ('click', 'exit')])
def test_both_docks_edited(edited, mainwin, user, qtbot, dialogs, how, answers, asked, album, genre, typed):
    # plugins.txt: "puddletag asks whether to save them", for the dock; the
    # Tag Panel's text is asked first. Docs silent on both being edited; the
    # first answer stands if the second is Cancel.
    widget, paths = edited
    [panel] = mainwin.findChildren(FrameCombo)
    fill(user, panel, 'album', 'Typed')
    for answer in answers:
        dialogs.answer('QMessageBox.question', answer)
    if how == 'click':
        user.click_cell(user.cell(1, 'title'))
    else:
        user.click_menu('&Exit')
    qtbot.waitUntil(lambda: questions(dialogs) == asked)
    qtbot.waitUntil(lambda: in_file(paths[0]).get('album') == album and in_file(paths[0]).get('genre') == genre)
    qtbot.wait(200)
    assert questions(dialogs) == asked

    if answers[-1] != Cancel:
        if how == 'click':
            qtbot.waitUntil(lambda: user.table.selectedRows == [1])
        else:
            assert not mainwin.isVisible()
        return
    assert mainwin.isVisible()
    qtbot.waitUntil(lambda: user.table.selectedRows == [0])
    if answers == [Save, Cancel]:
        assert ('genre', 'Rock') in rows(widget)
    else:
        assert rows(widget) == EDITED
    assert panel_shown(panel)['album'] == typed


@pytest.fixture
def preview_edited(dock, mainwin, load, user, qtbot):
    """Preview Mode on, two files, the first selected, with genre Rock added
    in the dock and not saved."""
    paths = load({'title': 'T1'}, {'title': 'T2'})
    user.press(Key.Key_P, Ctrl | Shift)
    widget = show_dock(user, qtbot, mainwin)
    user.click_cell(user.cell(0, 'title'))
    add_genre(user, qtbot, widget)
    assert [dict(audio.preview) for audio in user.table.model().taginfo] == [{}, {}]
    return widget, paths


@LOST
def test_preview_mode_makes_a_preview_of_what_is_saved(preview_edited, mainwin, user, qtbot, dialogs):
    # menus.txt: "When enabled any changes you make will not get written."
    # plugins.txt: "In Preview Mode, saving makes them a preview."
    widget, paths = preview_edited
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [DOCK])
    taginfo = user.table.model().taginfo
    qtbot.waitUntil(lambda: [dict(audio.preview) for audio in taginfo] == [{'genre': ['Rock']}, {}])
    assert genres(paths) == [None, None]


@LOST
def test_exit_in_preview_mode_asks_about_the_previews_too(preview_edited, mainwin, user, qtbot, dialogs):
    # menus.txt: "When enabled any changes you make will not get written."
    # What the dock saves is a preview, so the question about previews
    # follows.
    widget, paths = preview_edited
    dialogs.answer('QMessageBox.question', Save)
    dialogs.answer('QMessageBox.question', No)
    user.click_menu('&Exit')
    asked = questions(dialogs)
    assert len(asked) == 2
    assert asked[0] == DOCK
    assert asked[1].startswith('Some files have uncommitted previews.')
    assert mainwin.isVisible()
    assert [dict(audio.preview) for audio in user.table.model().taginfo] == [{'genre': ['Rock']}, {}]


@LOST
def test_dock_closed_asks_all_the_same(edited, mainwin, user, qtbot, dialogs):
    # Docs silent; closing the dock only hides it, so its edits are asked
    # about too, and Cancel brings them back when it's shown again.
    widget, paths = edited
    user.click_menu('Extended Tags')
    assert not widget.isVisible()
    dialogs.answer('QMessageBox.question', Cancel)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [DOCK])
    qtbot.waitUntil(lambda: user.table.selectedRows == [0])
    user.activate()
    user.click_menu('Extended Tags')
    qtbot.waitUntil(widget.isVisible)
    assert rows(widget) == EDITED


RENAMED = [{'mood': 'M1', 'title': 'T'}, {'mood': 'M2', 'title': 'T'}]
MOODS_RENAMED = [{'grouping': ['M1'], 'title': ['T']}, {'grouping': ['M2'], 'title': ['T']}]


@LOST
@pytest.mark.parametrize('how', ['question', 'sorted'])
def test_renamed_keep_field_keeps_each_value(dock, mainwin, load, user, qtbot, dialogs, how):
    # plugins.txt: "Plugins->Save Extended (Ctrl+Shift+S) writes your changes
    # to them". Docs silent about a renamed <keep> row; the window keeps each
    # file's value. Synthetic files.
    paths = load(*RENAMED)
    widget = show_dock(user, qtbot, mainwin)
    double_click_row(user, widget, row_of(widget, 'mood'))
    fill_field(user, qtbot, field='grouping', button='E&dit')
    user.activate()
    if how == 'question':
        dialogs.answer('QMessageBox.question', Save)
        user.click_cell(user.cell(0, 'title'))
        qtbot.waitUntil(lambda: questions(dialogs) == [
            'Save the changes made in Extended Tags to 2 files?\n\n01.mp3\n02.mp3'])
    else:
        sort_by_title(user)
        qtbot.wait(200)
        assert dialogs.calls == []
        user.activate()
        user.click_menu('Save Extended')
    qtbot.waitUntil(lambda: [in_file(p) for p in paths] == MOODS_RENAMED)


@LOST
@pytest.mark.parametrize('how', ['OK', 'Next'])
def test_extended_tags_window_over_the_dock(edited, mainwin, user, qtbot, dialogs, how):
    # Docs silent; the Extended Tags window writes as it always did, and the
    # dock's question waits until the window closes. Synthetic files.
    widget, paths = edited
    user.click_menu('E&xtended Tags')
    qtbot.waitUntil(lambda: any(w.isVisible() and w is not widget for w in mainwin.findChildren(ExTags)))
    [win] = [w for w in mainwin.findChildren(ExTags) if w.isVisible() and w is not widget]
    user.activate(win)
    edit_field(user, qtbot, win, 'title', 'Win')
    user.activate(win)
    if how == 'OK':
        user.click(win.okcancel.okButton)
        qtbot.waitUntil(lambda: in_file(paths[0]).get('title') == ['Win'])
        qtbot.wait(200)
        assert dialogs.calls == []
        assert 'genre' not in in_file(paths[0])
        assert ('genre', 'Rock') in rows(widget)
        return
    dialogs.answer('QMessageBox.question', Save)
    user.click(win.findChild(MoveButtons).next)
    qtbot.waitUntil(lambda: in_file(paths[0]).get('title') == ['Win'])
    qtbot.wait(200)
    assert questions(dialogs) == []
    user.click(win.okcancel.cancelButton)
    qtbot.waitUntil(lambda: questions(dialogs) == [DOCK])
    qtbot.waitUntil(lambda: genres(paths) == [['Rock'], None])


@LOST
def test_confirmation_turned_off(edited, mainwin, user, qtbot, dialogs, monkeypatch):
    # preferences.txt, Confirmations: with the confirmation off, changes made
    # in the Extended Tags tool window are thrown away without asking.
    from PyQt6.QtWidgets import QCheckBox
    from puddlestuff import confirmations
    widget, paths = edited
    monkeypatch.setattr(confirmations, '_confirmations',
                        {name: list(entry) for name, entry in confirmations._confirmations.items()})
    window = user.open_preferences('Confirmations')
    [box] = [c for c in window.findChildren(QCheckBox)
             if c.text() == 'Confirm when unsaved changes in the Tag Panel or Extended Tags would be lost.']
    assert box.isChecked()
    user.click(box)
    user.close_preferences(window)
    assert rows(widget) == EDITED

    user.click_cell(user.cell(1, 'title'))
    qtbot.wait(200)
    user.click_cell(user.cell(0, 'title'))
    assert rows(widget) == UNEDITED
    assert dialogs.calls == []
    assert genres(paths) == [None, None]


def test_files_removed_take_the_edits_with_them(edited, mainwin, user, qtbot, dialogs):
    # menus.txt, Remove from List: removes the selected files "without
    # asking"; the edits made for them in the dock go too.
    widget, paths = edited
    user.click_menu('Remove from &List')
    qtbot.waitUntil(lambda: user.table.model().rowCount() == 1)
    qtbot.wait(200)
    assert dialogs.calls == []
    assert genres(paths) == [None, None]
