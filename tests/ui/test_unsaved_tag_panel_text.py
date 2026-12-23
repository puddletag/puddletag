"""Text typed in the Tag Panel and not saved, when other files are
selected or the files leave the table (tut3.txt, Tag Panel): puddletag
asks whether to save it. Each answer is checked in the files, the table
and the panel. Synthetic files.
"""
import os

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QCheckBox, QMessageBox

from puddlestuff import confirmations
from puddlestuff.helperwin import ExTags
from puddlestuff.mainwin.tagpanel import FrameCombo
from puddlestuff.puddleobjects import MoveButtons
from test_filter_panel import enter_filter
from test_tag_panel import (click_row, fill, focused_field, in_file, page_button, preview, saved, settings_page, shown,
                            type_into_editor)
from test_tag_panel import loaded as loaded

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Cancel = QMessageBox.StandardButton.Cancel
Discard = QMessageBox.StandardButton.Discard
Save = QMessageBox.StandardButton.Save
Yes = QMessageBox.StandardButton.Yes

ONE_FILE = 'Save the text typed in the Tag Panel to this file?\n\n01.mp3'
THREE_FILES = 'Save the text typed in the Tag Panel to 3 files?\n\n01.mp3\n02.mp3\n03.mp3'
BEFORE = [['A1'], ['A2'], None]


def questions(dialogs):
    return [args[2] for name, args, kwargs in dialogs.calls if name == 'QMessageBox.question']


def albums(paths):
    return [in_file(path).get('album') for path in paths]


def in_table(user):
    return [audio.get('album') for audio in user.table.model().taginfo]


@pytest.fixture
def typed(user, loaded):
    """The first file selected, with Typed in the panel's Album field and
    not saved."""
    panel, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    fill(user, panel, 'album', 'Typed')
    return panel, paths


ANSWERS = [pytest.param(Cancel, BEFORE, id='Cancel'),
           pytest.param(Discard, BEFORE, id='Discard'),
           pytest.param(Save, [['Typed']] * 3, id='Save')]


def down_key(user):
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_Down)


def select_all(user):
    user.click_menu('Select &All')


def click_second(user):
    user.click_cell(user.cell(1, 'title'))


@pytest.mark.parametrize('select, album', [pytest.param(click_second, 'A2', id='click'),
                                           pytest.param(down_key, 'A2', id='Down key'),
                                           pytest.param(select_all, '<keep>', id='Select All')])
@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_save_when_other_files_are_selected(user, typed, qtbot, dialogs, select, album):
    # "What you type is written when you Save (File->Save). It stays in the
    # fields while the same files stay selected. If you select other files
    # first, puddletag asks whether to save it" (tut3.txt); #878.
    panel, paths = typed
    dialogs.answer('QMessageBox.question', Save)
    select(user)
    qtbot.waitUntil(lambda: questions(dialogs) == [ONE_FILE])
    qtbot.waitUntil(lambda: albums(paths) == [['Typed'], ['A2'], None])
    assert in_table(user) == [['Typed'], ['A2'], None]
    assert shown(panel)['album'] == album

    user.activate()
    user.click_menu('&Undo')
    assert albums(paths) == BEFORE
    assert not user.action('&Undo').isEnabled()


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_save_to_several_files(user, loaded, qtbot, dialogs):
    # "If you select other files first, puddletag asks whether to save it"
    # (tut3.txt); #878.
    panel, paths = loaded
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [THREE_FILES])
    saved(qtbot, paths, 'album', ['Typed'])
    user.activate()
    assert in_table(user) == [['Typed']] * 3
    assert user.table.selectedRows == [1]
    assert shown(panel)['album'] == 'Typed'

    user.click_menu('&Undo')
    assert albums(paths) == BEFORE
    assert not user.action('&Undo').isEnabled()


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_discard(user, typed, qtbot, dialogs):
    # "If you select other files first, puddletag asks whether to save it"
    # (tut3.txt); #878. Discard throws the text away, and it doesn't come
    # back with a later Save.
    panel, paths = typed
    dialogs.answer('QMessageBox.question', Discard)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: len(questions(dialogs)) == 1)
    user.press(Key.Key_S, Ctrl)
    user.click_cell(user.cell(0, 'title'))
    qtbot.wait(200)
    assert shown(panel)['album'] == 'A1'
    assert albums(paths) == BEFORE
    assert len(questions(dialogs)) == 1


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_cancel(user, loaded, qtbot, dialogs):
    # "If you select other files first, puddletag asks whether to save it"
    # (tut3.txt); #878. Cancel selects the files again, with the text in
    # place.
    panel, paths = loaded
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', Cancel)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: len(questions(dialogs)) == 1)
    qtbot.waitUntil(lambda: user.table.selectedRows == [0, 1, 2])
    assert shown(panel) == {'album': 'Typed', 'artist': 'Same', 'comment': '', 'genre': '', 'title': '<keep>',
                            'track': '', 'year': ''}
    assert focused_field(panel) == 'album'
    assert albums(paths) == BEFORE

    user.press(Key.Key_S, Ctrl)
    saved(qtbot, paths, 'album', ['Typed'])
    assert len(questions(dialogs)) == 1


def another_cell(user, mainwin, dialogs, tmp_path):
    user.click_cell(user.cell(2, 'artist'))


def cell_edited(user, mainwin, dialogs, tmp_path):
    user.double_click_cell(user.cell(2, 'artist'))
    user.press(Key.Key_A, Ctrl)
    user.type('Zed')
    user.press(Key.Key_Return)


def filter_shows_the_file(user, mainwin, dialogs, tmp_path):
    enter_filter(user, mainwin, 'T3')


def folder_added(user, mainwin, dialogs, tmp_path):
    dialogs.answer('QFileDialog.getExistingDirectory', str(tmp_path / 'other'))
    user.click_menu('&Add Folder')


def sorted_by_title(user, mainwin, dialogs, tmp_path):
    header = user.table.horizontalHeader()
    user.click(header.viewport(), QPoint(header.sectionViewportPosition(user.cell(0, 'title').column()) + 20, 5))


@pytest.mark.parametrize('command', [pytest.param(another_cell, id='another cell of the row'),
                                     pytest.param(cell_edited, id='cell edited'),
                                     pytest.param(filter_shows_the_file, id='Filter shows the file'),
                                     pytest.param(folder_added, id='folder added'),
                                     pytest.param(sorted_by_title, id='sorted')])
@pytest.mark.xfail(strict=True, reason='#878: the refill overwrites the text even if the same files stay selected')
def test_text_stays_while_the_same_files_are_selected(user, loaded, qtbot, dialogs, mainwin, make_audio, tmp_path,
                                                      command):
    # "What you type is written when you Save (File->Save). It stays in the
    # fields while the same files stay selected" (tut3.txt); #878.
    # Docs-silent: which commands keep the files selected.
    panel, paths = loaded
    make_audio('x.mp3', tmp_path / 'other', title='X')
    user.click_cell(user.cell(2, 'title'))
    fill(user, panel, 'album', 'Typed')
    emitted = []
    user.table.tagselectionchanged.connect(lambda *args: emitted.append(args))
    command(user, mainwin, dialogs, tmp_path)
    qtbot.waitUntil(lambda: bool(emitted))
    qtbot.wait(200)
    assert questions(dialogs) == []
    assert [audio.filepath for audio in user.table.selectedTags] == [str(paths[2])]
    assert shown(panel)['album'] == 'Typed'

    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: albums(paths) == [['A1'], ['A2'], ['Typed']])


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
@pytest.mark.parametrize('command', ['&Open Folder', '&Refresh', 'Refresh &Selected', '&Unload Everything'])
@pytest.mark.xfail(strict=True, reason='#878: the files are taken out without a question')
def test_commands_that_take_the_files_out_ask(user, loaded, qtbot, dialogs, make_audio, tmp_path, command, answer,
                                              on_disk):
    # "Open Folder, Refresh, Refresh Selected, Unload Everything [...] ask
    # whether to save it" (tut3.txt); #878.
    panel, paths = loaded
    make_audio('x.mp3', tmp_path / 'other', title='X')
    fill(user, panel, 'album', 'Typed')
    model = user.table.model()
    before = list(model.taginfo)
    dialogs.answer('QMessageBox.question', answer)
    if command == '&Open Folder':
        dialogs.answer('QFileDialog.getExistingDirectory', str(tmp_path / 'other'))
    user.click_menu(command)

    if answer == Cancel:
        qtbot.wait(200)
        assert questions(dialogs) == [THREE_FILES]
        assert len(model.taginfo) == 3 and all(a is b for a, b in zip(model.taginfo, before))
        assert shown(panel)['album'] == 'Typed'
        assert albums(paths) == BEFORE
        return

    expected = {'&Open Folder': ['x.mp3'], '&Unload Everything': []}.get(command, ['01.mp3', '02.mp3', '03.mp3'])
    names = lambda: [os.path.basename(audio.filepath) for audio in model.taginfo]
    qtbot.waitUntil(lambda: names() == expected and not any(a is b for a in model.taginfo for b in before))
    assert questions(dialogs) == [THREE_FILES]
    assert albums(paths) == on_disk
    if command not in ('&Open Folder', '&Unload Everything'):
        assert in_table(user) == on_disk


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
@pytest.mark.xfail(strict=True, reason='#878: puddletag exits without a question')
def test_exit_asks(user, loaded, qtbot, dialogs, mainwin, answer, on_disk):
    # "Exit [...] ask whether to save it" (tut3.txt); #878. Closing waits
    # until the files are written.
    panel, paths = loaded
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', answer)
    user.click_menu('&Exit')
    assert questions(dialogs) == [THREE_FILES]
    assert mainwin.isVisible() == (answer == Cancel)
    assert albums(paths) == on_disk
    if answer == Cancel:
        assert shown(panel)['album'] == 'Typed'


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.xfail(strict=True, reason='#878: puddletag exits without a question')
def test_exit_stops_when_the_save_fails(user, typed, qtbot, dialogs, mainwin, listed):
    # Synthetic (docs-silent): a file that can't be written keeps puddletag
    # open, and the field shows the file's value again, as after a failed
    # File->Save; #878.
    panel, paths = typed
    paths[0].chmod(0o444)
    dialogs.answer('QMessageBox.question', Save)
    user.click_menu('&Exit')
    assert mainwin.isVisible()
    assert albums(paths) == BEFORE
    assert listed() == [('ERROR', f"Couldn't write {paths[0]}: Permission denied")]
    assert shown(panel)['album'] == 'A1'


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_filter_hiding_the_file_asks_without_cancel(user, typed, qtbot, dialogs, mainwin):
    # Synthetic (docs-silent): a file the Filter hides can't be selected
    # again, so the question has no Cancel; #878.
    panel, paths = typed
    dialogs.answer('QMessageBox.question', Save)
    enter_filter(user, mainwin, 'T2')
    qtbot.waitUntil(lambda: questions(dialogs) == [ONE_FILE])
    assert dialogs.calls[0][1][3] == Discard | Save
    qtbot.waitUntil(lambda: albums(paths) == [['Typed'], ['A2'], None])
    enter_filter(user, mainwin, '')
    qtbot.waitUntil(lambda: in_table(user) == [['Typed'], ['A2'], None])


@pytest.mark.xfail(strict=True, reason='#878: Confirmations has no such check box')
def test_confirmation_turned_off(user, typed, qtbot, dialogs, monkeypatch):
    # "With Confirm when unsaved Tag Panel text would be lost off, that text
    # is thrown away without asking" (preferences.txt, Confirmations); #878.
    panel, paths = typed
    monkeypatch.setattr(confirmations, '_confirmations',
                        {name: list(entry) for name, entry in confirmations._confirmations.items()})
    window = user.open_preferences('Confirmations')
    [box] = [c for c in window.findChildren(QCheckBox)
             if c.text() == 'Confirm when unsaved Tag Panel text would be lost.']
    assert box.isChecked()
    user.click(box)
    user.close_preferences(window)
    assert shown(panel)['album'] == 'Typed'

    user.click_cell(user.cell(1, 'title'))
    qtbot.wait(200)
    user.click_cell(user.cell(0, 'title'))
    assert shown(panel)['album'] == 'A1'
    assert dialogs.calls == []
    assert albums(paths) == BEFORE


@pytest.mark.parametrize('field, text', [('album', '<keep>'), ('album', 'A1'), ('comment', '<blank>')])
def test_text_that_is_no_edit_asks_nothing(user, typed, qtbot, dialogs, field, text):
    # Synthetic (docs-silent): <keep>, <blank> in an empty field and text
    # typed back to what it was aren't unsaved changes; #878.
    panel, paths = typed
    fill(user, panel, 'album', 'A1')
    fill(user, panel, field, text)
    assert shown(panel)[field] == text
    user.click_cell(user.cell(1, 'title'))
    qtbot.wait(200)
    assert dialogs.calls == []


@pytest.mark.xfail(strict=True, reason='#878: Preview Mode makes no preview of the text')
def test_preview_mode_turned_on_makes_a_preview(user, typed, qtbot, dialogs):
    # "Text typed in the Tag Panel and not saved becomes a preview when
    # it's enabled" (menus.txt, Enable Preview Mode); #878.
    panel, paths = typed
    preview(user)
    taginfo = user.table.model().taginfo
    assert [dict(audio.preview) for audio in taginfo] == [{'album': ['Typed']}, {}, {}]

    user.click_cell(user.cell(1, 'title'))
    qtbot.wait(200)
    assert dialogs.calls == []
    assert [dict(audio.preview) for audio in taginfo] == [{'album': ['Typed']}, {}, {}]
    assert albums(paths) == BEFORE


@pytest.mark.parametrize('command, question', [('Remove from &List', []),
                                               ('Move to &Trash', ['Move this file to the trash?\n\n01.mp3'])])
def test_files_removed_take_the_text_with_them(user, typed, qtbot, dialogs, command, question):
    # "Text typed for them in the Tag Panel and not saved is dropped too"
    # (menus.txt, Remove from List); Move to Trash asks only its own
    # question; #878.
    panel, paths = typed
    if question:
        dialogs.answer('QMessageBox.question', Yes)
    user.click_menu(command)
    qtbot.waitUntil(lambda: user.table.model().rowCount() == 2)
    qtbot.wait(200)
    assert questions(dialogs) == question
    assert shown(panel)['album'] == 'A2'
    if not question:
        assert albums(paths) == BEFORE


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_question_waits_for_the_mouse_button(user, typed, qtbot, dialogs, mainwin):
    # Synthetic (docs-silent): the question comes once the mouse button is
    # up, so it doesn't stop the click; #878.
    panel, paths = typed
    dialogs.answer('QMessageBox.question', Save)
    popup = QApplication.activePopupWidget()
    if popup:
        popup.close()
    cell = user.table.visualRect(user.cell(1, 'title')).center()
    pos = user.table.viewport().mapTo(mainwin, cell)
    qtbot.mousePress(mainwin.windowHandle(), Qt.MouseButton.LeftButton, pos=pos)
    qtbot.waitUntil(lambda: user.table.selectedRows == [1])
    qtbot.wait(200)
    assert questions(dialogs) == []
    qtbot.mouseRelease(mainwin.windowHandle(), Qt.MouseButton.LeftButton, pos=pos)
    qtbot.waitUntil(lambda: questions(dialogs) == [ONE_FILE])
    qtbot.waitUntil(lambda: albums(paths) == [['Typed'], ['A2'], None])


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_question_waits_for_the_extended_tags_window(user, typed, qtbot, dialogs, mainwin):
    # Synthetic (docs-silent): the question doesn't open over the Extended
    # Tags window; it comes once the window is closed; #878.
    panel, paths = typed
    dialogs.answer('QMessageBox.question', Save)
    user.click_menu('E&xtended Tags')
    [win] = [w for w in mainwin.findChildren(ExTags) if w.isVisible()]
    user.activate(win)
    user.click(win.findChild(MoveButtons).next)
    qtbot.waitUntil(lambda: user.table.selectedRows == [1])
    qtbot.wait(200)
    assert questions(dialogs) == []
    user.click(win.okcancel.cancelButton)
    qtbot.waitUntil(lambda: questions(dialogs) == [ONE_FILE])
    qtbot.waitUntil(lambda: albums(paths) == [['Typed'], ['A2'], None])


@pytest.mark.xfail(strict=True, reason='#878: the new panel starts empty and the text is lost')
def test_new_panel_layout_keeps_the_text(user, typed, qtbot, dialogs, mainwin):
    # Synthetic (docs-silent): OK in the Tag Panel's settings builds the
    # panel again and keeps the typed text without a question; #878.
    panel, paths = typed
    window, page = settings_page(user)
    click_row(user, page, 0)
    user.click(page_button(page, 'Edit'))
    type_into_editor(user, 'Band')
    user.close_preferences(window)
    qtbot.wait(100)
    [panel] = mainwin.findChildren(FrameCombo)
    assert panel.labels['artist'].text() == 'Band'
    assert shown(panel)['album'] == 'Typed'
    assert dialogs.calls == []


@pytest.fixture
def covered(mainwin, make_audio, tmp_path, qtbot, user):
    """Three MP3s with albums A1, A2 and none; the first has a front cover,
    the second a back cover (the images are synthetic), the third none.
    The Artwork window is open."""
    from test_artwork import BACK, FRONT, artwork, put
    music = tmp_path / 'music'
    paths = [make_audio('01.mp3', music, artist='Same', title='T1', album='A1'),
             make_audio('02.mp3', music, artist='Same', title='T2', album='A2'),
             make_audio('03.mp3', music, artist='Same', title='T3')]
    put(paths[0], FRONT)
    put(paths[1], BACK)
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 3)
    user.activate()
    artwork(user, mainwin, qtbot)
    user.activate()
    return paths, {'01.mp3': [FRONT], '02.mp3': [BACK], '03.mp3': []}


def covers(paths):
    from test_artwork import stored
    return {path.name: stored(path) for path in paths}


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_each_file_keeps_its_own_cover_one_file(user, covered, qtbot, dialogs, mainwin):
    # "If you select other files first, puddletag asks whether to save it"
    # (tut3.txt); #878. The covers aren't touched by saving the text.
    paths, own = covered
    [panel] = mainwin.findChildren(FrameCombo)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'))
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(0, 'title'))
    qtbot.waitUntil(lambda: albums(paths) == [['A1'], ['Typed'], None])
    qtbot.wait(200)
    assert covers(paths) == own


@pytest.mark.xfail(strict=True, reason='#878: the text is thrown away, no question')
def test_each_file_keeps_its_own_cover_two_files(user, covered, qtbot, dialogs, mainwin):
    # "If you select other files first, puddletag asks whether to save it"
    # (tut3.txt); #878. The covers aren't touched by saving the text.
    paths, own = covered
    [panel] = mainwin.findChildren(FrameCombo)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Qt.KeyboardModifier.ShiftModifier)
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(2, 'title'))
    qtbot.waitUntil(lambda: albums(paths) == [['Typed'], ['Typed'], None])
    user.activate()
    qtbot.wait(200)
    assert covers(paths) == own
