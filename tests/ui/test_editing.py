"""Editing tags in the File-View, the main window's table, as a user does:
double-click a cell (or press F2, or start typing), type, press Enter
(tut3.txt, "The File-View"). Each edit is checked in the table and in the
file. Synthetic files.
"""

import errno
import logging
import os

import mutagen.id3
import pytest
from mutagen import MutagenError
from mutagen.id3 import CHAP, CTOC, PRIV, TIT2, CTOCFlags
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QApplication

from puddlestuff import audioinfo
from puddlestuff.util import RenameError

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Keypad = Qt.KeyboardModifier.KeypadModifier
Shift = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    """Three MP3s in the table, in this order, with the window active and
    the table focused, as after clicking into it."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, artist=f'Artist {i}', title=f'Title {i}') for i in (1, 2, 3)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]
    user.activate()
    table.setFocus()
    return table, paths


def open_editor(table, index):
    """The editor open on index, which has the keyboard focus."""
    editor = table.indexWidget(index)
    assert editor is not None and QApplication.focusWidget() is editor
    return editor


def edit(user, index, text):
    user.double_click_cell(index)
    open_editor(user.table, index).selectAll()
    user.type(text)


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


def case_insensitive(monkeypatch, folder):
    """Makes folder look like one on a case-insensitive filesystem (#966's
    reporter's network share; macOS and Windows by default), where two names
    that differ only in case are the same file. CI has no such filesystem."""
    exists, samefile = os.path.exists, os.path.samefile

    def find(path):
        parent, name = os.path.split(os.fspath(path))
        if os.path.realpath(parent) != os.path.realpath(folder) or not os.path.isdir(parent):
            return None
        for entry in os.listdir(parent):
            if entry.casefold() == name.casefold():
                return os.path.join(parent, entry)
        return None

    monkeypatch.setattr(os.path, 'exists', lambda path: exists(find(path) or path))
    monkeypatch.setattr(os.path, 'samefile', lambda a, b: samefile(find(a) or a, find(b) or b))


def written(qtbot, path, field, value):
    """Enter writes once Qt's event loop runs again (the delegate commits
    the edit through a queued call)."""
    qtbot.waitUntil(lambda: in_file(path).get(field) == value)


# "You can write to multiple files at once. Just select the files. Choose
# the field you want to write to and write as normal. All selected files
# will be updated." Writing to one cell is writing as normal, started in
# each way the table offers: a double-click, F2, or typing.


def start_with_double_click(user, index):
    user.double_click_cell(index)
    open_editor(user.table, index).selectAll()


def start_with_f2(user, index):
    user.click_cell(index)
    user.press(Key.Key_F2)
    assert open_editor(user.table, index).selectedText() == user.table.model().data(index)


def start_by_typing(user, index):
    user.click_cell(index)


@pytest.mark.parametrize('start', [start_with_double_click, start_with_f2, start_by_typing])
def test_edit_one_cell(user, loaded, qtbot, start):
    table, paths = loaded
    start(user, user.cell(0, 'title'))
    user.type('New')
    user.press(Key.Key_Return)
    written(qtbot, paths[0], 'title', ['New'])
    expected = [
        {'artist': ['Artist 1'], 'title': ['New']},
        {'artist': ['Artist 2'], 'title': ['Title 2']},
        {'artist': ['Artist 3'], 'title': ['Title 3']},
    ]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected
    assert table.model().data(user.cell(0, 'title')) == 'New'


# "With several files selected, the cell stays where it is instead",
# whichever key ends the edit, as since puddletag 1.0.0-RC2 (moving on
# opened the next cell with its value from before the write). The edited
# cell is in the middle row, with a cell to go to each way.


@pytest.mark.parametrize(
    'key, modifier',
    [(Key.Key_Return, None), (Key.Key_Return, Shift), (Key.Key_Tab, None), (Key.Key_Backtab, Shift)],
    ids=['Enter', 'Shift+Enter', 'Tab', 'Shift+Tab'],
)
def test_edit_several_files(user, loaded, qtbot, key, modifier):
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    user.press(Key.Key_F2)
    open_editor(table, user.cell(1, 'title')).selectAll()
    user.type('Same')
    user.press(key, modifier or Qt.KeyboardModifier.NoModifier)
    for path in paths[:2]:
        written(qtbot, path, 'title', ['Same'])
    expected = [
        {'artist': ['Artist 1'], 'title': ['Same']},
        {'artist': ['Artist 2'], 'title': ['Same']},
        {'artist': ['Artist 3'], 'title': ['Title 3']},
    ]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected
    user.activate()
    qtbot.wait(50)  # where the next cell would open
    assert table.state() == QAbstractItemView.State.NoState
    assert table.currentIndex() == user.cell(1, 'title')
    assert table.selectedRows == [0, 1]


def test_edit_several_files_undone_in_one_step(user, loaded, qtbot):
    # "All selected files will be updated, and Edit→Undo puts them all
    # back at once", here with its shortcut, Ctrl+Z.
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    assert table.selectedRows == [0, 1, 2]
    user.press(Key.Key_F2)
    user.type('Same')
    user.press(Key.Key_Return)
    for path in paths:
        written(qtbot, path, 'title', ['Same'])
    user.activate()
    user.press(Key.Key_Z, Ctrl)
    expected = [
        {'artist': ['Artist 1'], 'title': ['Title 1']},
        {'artist': ['Artist 2'], 'title': ['Title 2']},
        {'artist': ['Artist 3'], 'title': ['Title 3']},
    ]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected
    assert not user.action('&Undo').isEnabled()


def test_selected_files_get_the_edited_field(user, loaded, qtbot):
    # "Just select the files. Choose the field you want to write to": the
    # value goes to the field of the cell being edited, in every file with
    # a cell selected, whichever column that cell is in.
    table, paths = loaded
    user.click_cell(user.cell(0, 'artist'))
    user.click_cell(user.cell(2, 'title'), Ctrl)
    user.type('New')
    user.press(Key.Key_Return)
    written(qtbot, paths[2], 'title', ['New'])
    expected = [
        {'artist': ['Artist 1'], 'title': ['New']},
        {'artist': ['Artist 2'], 'title': ['Title 2']},
        {'artist': ['Artist 3'], 'title': ['New']},
    ]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected


def test_multiple_values(user, loaded, qtbot):
    # "Multiple-valued fields are shown like value1\\value2. Enter a value
    # like that and puddletag will assume you want some multiple values."
    table, paths = loaded
    edit(user, user.cell(0, 'artist'), 'One\\\\Two')
    user.press(Key.Key_Return)
    written(qtbot, paths[0], 'artist', ['One', 'Two'])
    assert table.model().taginfo[0]['artist'] == ['One', 'Two']
    assert table.model().data(user.cell(0, 'artist')) == 'One\\\\Two'


# "When you press Enter after editing a cell, puddletag opens the one just
# be below it for editing. Shift+Enter will open the one directly above,
# Tab the one to the right and Shift+Tab the one on the left." A keyboard
# sends Shift+Tab as Backtab. In a fresh profile's columns, Artist is left
# of Title and Album right of it.


@pytest.mark.parametrize(
    'key, modifier, row, field',
    [
        (Key.Key_Return, None, 2, 'title'),
        (Key.Key_Return, Shift, 0, 'title'),
        (Key.Key_Tab, None, 1, 'album'),
        (Key.Key_Backtab, Shift, 1, 'artist'),
        (Key.Key_Enter, Keypad, 2, 'title'),
        (Key.Key_Enter, Shift | Keypad, 0, 'title'),
    ],
    ids=['Enter', 'Shift+Enter', 'Tab', 'Shift+Tab', 'keypad Enter', 'keypad Shift+Enter'],
)
def test_next_cell_opens(user, loaded, qtbot, key, modifier, row, field):
    table, paths = loaded
    edit(user, user.cell(1, 'title'), 'New')
    user.press(key, modifier or Qt.KeyboardModifier.NoModifier)
    written(qtbot, paths[1], 'title', ['New'])
    qtbot.waitUntil(lambda: table.indexWidget(user.cell(row, field)) is not None)
    editor = open_editor(table, user.cell(row, field))
    assert editor.text() == (table.model().data(user.cell(row, field)) or '')
    assert table.model().taginfo[1]['title'] == ['New']


# What happens at the ends of the table: the docs don't say; this is what
# puddletag does. Enter on the last row and Shift+Enter on the first write
# and close the editor; Tab on the last column opens the next row's first
# cell, as anywhere in Qt.


@pytest.mark.parametrize(
    'key, modifier, row',
    [(Key.Key_Return, None, 2), (Key.Key_Return, Shift, 0)],
    ids=['Enter on the last row', 'Shift+Enter on the first row'],
)
def test_no_cell_past_the_end(user, loaded, qtbot, key, modifier, row):
    table, paths = loaded
    edit(user, user.cell(row, 'title'), 'New')
    user.press(key, modifier or Qt.KeyboardModifier.NoModifier)
    written(qtbot, paths[row], 'title', ['New'])
    qtbot.waitUntil(lambda: table.state() == QAbstractItemView.State.NoState)
    assert table.currentIndex() == user.cell(row, 'title')


def test_tab_on_the_last_column(user, loaded, qtbot):
    table, paths = loaded
    model = table.model()
    user.double_click_cell(model.index(0, model.columnCount() - 1))
    user.press(Key.Key_Tab)
    qtbot.waitUntil(lambda: table.indexWidget(model.index(1, 0)) is not None)
    open_editor(table, model.index(1, 0))


def test_escape_writes_nothing(user, loaded, qtbot):
    # The docs don't say; this is what puddletag does.
    table, paths = loaded
    edit(user, user.cell(0, 'title'), 'New')
    user.press(Key.Key_Escape)
    qtbot.waitUntil(lambda: table.state() == QAbstractItemView.State.NoState)
    qtbot.wait(50)  # where a commit would come, as with Enter
    assert in_file(paths[0]) == {'artist': ['Artist 1'], 'title': ['Title 1']}
    assert in_table(table)[0] == {'artist': ['Artist 1'], 'title': ['Title 1']}
    assert not user.action('&Undo').isEnabled()


def test_emptying_a_cell_removes_the_field(user, loaded, qtbot):
    # "Empty a cell to remove that field from the file."
    table, paths = loaded
    user.double_click_cell(user.cell(0, 'artist'))
    open_editor(table, user.cell(0, 'artist')).selectAll()
    user.press(Key.Key_Delete)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: 'artist' not in in_file(paths[0]))
    assert in_file(paths[0]) == {'title': ['Title 1']}
    assert in_table(table)[0] == {'title': ['Title 1']}


def test_same_value_writes_nothing(user, loaded, qtbot):
    # The docs don't say; this is what puddletag does: the file isn't
    # saved again, and there's nothing to undo.
    table, paths = loaded
    os.utime(paths[0], (1000000000, 1000000000))
    user.double_click_cell(user.cell(0, 'title'))
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: table.indexWidget(user.cell(1, 'title')) is not None)
    assert os.stat(paths[0]).st_mtime == 1000000000
    assert not user.action('&Undo').isEnabled()


@pytest.mark.parametrize('field, text', [('__bitrate', '1 kb/s'), ('__dirpath', '/elsewhere'), ('__length', '09:59')])
def test_file_information_cells_drop_the_text(user, loaded, qtbot, field, text):
    # "Some cells show file information that can't be changed, such as
    # Length, Bitrate and Dirpath: what you type in them is dropped." The
    # cell still opens for editing, and Enter moves on as usual.
    table, paths = loaded
    before = table.model().taginfo[0][field]
    edit(user, user.cell(0, field), text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: table.indexWidget(user.cell(1, field)) is not None)
    assert table.model().taginfo[0][field] == before
    assert audioinfo.Tag(str(paths[0]))[field] == before
    assert sorted(os.listdir(paths[0].parent)) == ['01.mp3', '02.mp3', '03.mp3']


# "Editing the Filename cell renames the file. The name includes the
# extension: leave it out and the file is renamed without one."


def test_filename_renames_the_file(user, loaded, qtbot):
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), 'Renamed.mp3')
    user.press(Key.Key_Return)
    renamed = paths[0].with_name('Renamed.mp3')
    qtbot.waitUntil(renamed.exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Renamed.mp3']
    assert in_file(renamed) == {'artist': ['Artist 1'], 'title': ['Title 1']}
    assert table.model().taginfo[0].filepath == str(renamed)
    assert table.model().data(user.cell(0, '__filename')) == 'Renamed.mp3'


def test_filename_without_extension(user, loaded, qtbot):
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), 'Bare')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('Bare').exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Bare']
    assert table.model().taginfo[0].filepath == str(paths[0].with_name('Bare'))


# "When its editor opens (F2, a double-click, or moving into it from
# another cell with Enter, Shift+Enter, Tab or Shift+Tab), the name is
# selected up to the extension, so a name you type keeps it." (#293) A
# name without an extension is selected whole, and an edit started by
# typing replaces the whole name, as before.


@pytest.mark.parametrize('start', ['F2', 'double-click'])
def test_filename_editor_selects_the_name_before_the_extension(user, loaded, qtbot, start):
    table, paths = loaded
    index = user.cell(0, '__filename')
    if start == 'F2':
        user.click_cell(index)
        user.press(Key.Key_F2)
    else:
        user.double_click_cell(index)
    editor = open_editor(table, index)
    assert (editor.text(), editor.selectedText()) == ('01.mp3', '01')
    user.type('Renamed')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('Renamed.mp3').exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Renamed.mp3']


def test_enter_opens_the_next_filename_with_its_name_selected(user, loaded, qtbot):
    table, paths = loaded
    user.click_cell(user.cell(0, '__filename'))
    user.press(Key.Key_F2)
    user.type('X')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('X.mp3').exists)
    assert open_editor(table, user.cell(1, '__filename')).selectedText() == '02'


# Filename is the first column, so Shift+Tab from Artist moves into it;
# Tab reaches it only from the end of the row above.
@pytest.mark.parametrize(
    'start, key',
    [
        ((1, '__filename'), Key.Key_Return),
        ((0, 'artist'), Key.Key_Backtab),
    ],
    ids=['Shift+Enter', 'Shift+Tab'],
)
def test_moving_back_into_a_filename_selects_its_name(user, loaded, qtbot, start, key):
    table, paths = loaded
    user.click_cell(user.cell(*start))
    user.press(Key.Key_F2)
    user.press(key, Shift)
    index = user.cell(0, '__filename')
    qtbot.waitUntil(lambda: table.indexWidget(index) is not None)
    assert open_editor(table, index).selectedText() == '01'


def test_filename_editor_selects_a_name_without_extension_whole(user, loaded, qtbot):
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), 'Bare')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('Bare').exists)
    index = user.cell(0, '__filename')
    user.click_cell(index)
    user.press(Key.Key_F2)
    assert open_editor(table, index).selectedText() == 'Bare'


def test_filename_edit_started_by_typing_replaces_the_whole_name(user, loaded, qtbot):
    table, paths = loaded
    user.click_cell(user.cell(0, '__filename'))
    user.type('Typed')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('Typed').exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Typed']


# "__filename_no_ext: The file's filename without extension. Can be written
# to: the file is renamed and keeps its extension."


def test_filename_no_ext_cell_typed(user, loaded, qtbot):
    table, paths = loaded
    table.setHeaderTags(table.model().headerdata + [('__filename_no_ext', '__filename_no_ext')])
    edit(user, user.cell(0, '__filename_no_ext'), 'Renamed')
    user.press(Key.Key_Return)
    renamed = paths[0].with_name('Renamed.mp3')
    qtbot.waitUntil(renamed.exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Renamed.mp3']
    assert table.model().taginfo[0].filepath == str(renamed)


def test_filename_no_ext_of_a_file_without_extension(user, loaded, qtbot):
    table, paths = loaded
    table.setHeaderTags(table.model().headerdata + [('__filename_no_ext', '__filename_no_ext')])
    edit(user, user.cell(0, '__filename'), 'Bare')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('Bare').exists)
    edit(user, user.cell(0, '__filename_no_ext'), 'X')
    user.press(Key.Key_Return)
    qtbot.waitUntil(paths[0].with_name('X').exists)
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'X']
    assert table.model().taginfo[0].filepath == str(paths[0].with_name('X'))


def test_several_files_one_name(user, loaded, qtbot, dialogs, listed):
    # The docs don't say; this is what puddletag does: the first file is
    # renamed, the second, the last, can't be (the name is taken) and is
    # listed as an error, and nothing is overwritten.
    table, paths = loaded
    user.click_cell(user.cell(0, '__filename'))
    user.click_cell(user.cell(1, '__filename'), Shift)
    user.press(Key.Key_F2)
    user.type('Same')  # F2 selects the name up to .mp3 (#293)
    user.press(Key.Key_Return)
    same = paths[0].with_name('Same.mp3')
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't rename {paths[1]} to {same}: File exists")])
    assert dialogs.calls == []
    assert sorted(os.listdir(paths[0].parent)) == ['02.mp3', '03.mp3', 'Same.mp3']
    assert in_file(paths[0].with_name('Same.mp3')) == {'artist': ['Artist 1'], 'title': ['Title 1']}
    assert in_file(paths[1]) == {'artist': ['Artist 2'], 'title': ['Title 2']}
    assert [os.path.basename(a.filepath) for a in table.model().taginfo] == ['Same.mp3', '02.mp3', '03.mp3']


def test_rename_error_restores_the_cursor(user, loaded, qtbot, listed):
    # A name another file has lists "File exists", and the cursor is back
    # to normal after it. Before, the wait cursor stayed for good (#1074).
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), '02.mp3')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't rename {paths[0]} to {paths[1]}: File exists")])
    assert QApplication.overrideCursor() is None
    assert sorted(os.listdir(paths[0].parent)) == ['01.mp3', '02.mp3', '03.mp3']
    assert in_file(paths[0]) == {'artist': ['Artist 1'], 'title': ['Title 1']}


def test_case_only_rename(mainwin, make_audio, tmp_path, qtbot, user, monkeypatch, dialogs):
    # tut3.txt: "Editing the Filename cell renames the file." Changing only
    # the case of the name does too, on a filesystem that ignores case (#966).
    music = tmp_path / 'music'
    make_audio('filename.mp3', music, title='Title')
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    user.activate()
    table.setFocus()
    case_insensitive(monkeypatch, music)
    edit(user, user.cell(0, '__filename'), 'fileNAME.mp3')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: os.listdir(music) == ['fileNAME.mp3'])
    assert dialogs.calls == []
    assert table.model().taginfo[0].filepath == str(music / 'fileNAME.mp3')
    assert in_file(music / 'fileNAME.mp3') == {'title': ['Title']}


def test_rename_onto_another_name_of_the_same_file(user, loaded, qtbot, listed):
    # A name that is another name of the file (a hard link, synthetic) is
    # taken, not a case change: it says "File exists" and nothing moves.
    table, paths = loaded
    linked = paths[0].with_name('linked.mp3')
    os.link(paths[0], linked)
    edit(user, user.cell(0, '__filename'), 'linked.mp3')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't rename {paths[0]} to {linked}: File exists")])
    assert sorted(os.listdir(paths[0].parent)) == ['01.mp3', '02.mp3', '03.mp3', 'linked.mp3']
    assert table.model().taginfo[0].filepath == str(paths[0])


def test_filename_drops_reserved_characters(user, loaded, qtbot):
    # function.txt, Tag to filename: "If the filename contains any of the
    # characters, \*?"|:/, then they will be removed." Editing the Filename
    # cell follows the same rule (#386 reports the " going); the single
    # quotes aren't on the list and stay. Synthetic name.
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), 'a "b" \'c\' \\*?|:/d.mp3')
    user.press(Key.Key_Return)
    new = paths[0].with_name("a b 'c' d.mp3")
    qtbot.waitUntil(new.exists)
    assert sorted(os.listdir(paths[0].parent)) == sorted(['02.mp3', '03.mp3', new.name])
    assert table.model().taginfo[0].filepath == str(new)
    assert table.model().data(user.cell(0, '__filename')) == new.name


def test_edit_keeps_frames_puddletag_does_not_list(mainwin, make_audio, tmp_path, qtbot, user):
    # CHANGELOG.md, 0.4.5: "There was a pretty nasty bug where puddletag
    # would remove any unsupported tags." Decided on 2026-11-10: what puddletag doesn't
    # show is kept when it saves. A chapter, its table of contents and a
    # private frame, as podcast tools and Picard write them. Synthetic values.
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music, artist='Artist 1', title='Title 1')
    tag = mutagen.id3.ID3(str(path))
    tag.add(CHAP(element_id='c1', start_time=0, end_time=500, sub_frames=[TIT2(encoding=3, text=['Intro'])]))
    tag.add(
        CTOC(element_id='toc', flags=CTOCFlags.TOP_LEVEL | CTOCFlags.ORDERED, child_element_ids=['c1'], sub_frames=[])
    )
    tag.add(PRIV(owner='example.org', data=b'private'))
    tag.save()
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    user.activate()
    table.setFocus()

    edit(user, user.cell(0, 'title'), 'New')
    user.press(Key.Key_Return)
    written(qtbot, path, 'title', ['New'])

    assert sorted(mutagen.id3.ID3(str(path)).keys()) == [
        'CHAP:c1',
        'CTOC:toc',
        'PRIV:example.org:private',
        'TIT2',
        'TPE1',
    ]
    assert in_table(table) == [{'artist': ['Artist 1'], 'title': ['New']}]


def test_rename_error_is_logged(user, loaded, qtbot, listed, caplog, capfd):
    # A rename that fails says why in one line; its traceback is only in the
    # log file, as for a failed write (the maintainer's decision).
    table, paths = loaded
    edit(user, user.cell(0, '__filename'), '02.mp3')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't rename {paths[0]} to {paths[1]}: File exists")])
    [record] = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert isinstance(record.exc_info[1], RenameError)
    assert record.exc_info[1].strerror == 'File exists'
    [message] = listed.messages(logging.ERROR)
    assert message.details() == ''
    assert 'RenameError' in message.line
    assert 'NoneType: None' not in capfd.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_write_error_is_logged_once(user, loaded, qtbot, listed, caplog, capfd):
    # A file that can't be written is listed once, with its traceback only in
    # the log file and nothing empty on stderr.
    table, paths = loaded
    os.chmod(paths[2], 0o444)
    edit(user, user.cell(2, 'title'), 'New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {paths[2]}: Permission denied")])
    [record] = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert 'Permission denied' in record.getMessage()
    [message] = listed.messages(logging.ERROR)
    assert message.details() == ''
    assert 'PermissionError' in message.line
    assert 'NoneType: None' not in capfd.readouterr().err


def test_os_error_on_write_is_logged(user, loaded, qtbot, listed, caplog, monkeypatch):
    # A file that can't be written is listed with the error behind it.
    # Synthetic: a disk that is full.
    table, paths = loaded
    full = OSError(errno.ENOSPC, 'No space left on device')

    def save(self, *args, **kwargs):
        raise full

    monkeypatch.setattr(audioinfo.id3.Tag, 'save', save)
    edit(user, user.cell(2, 'title'), 'New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {paths[2]}: No space left on device")])
    [record] = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert record.exc_info[1] is full
    [message] = listed.messages(logging.ERROR)
    assert message.details() == ''
    assert 'OSError' in message.line


@pytest.mark.parametrize(
    'error',
    [MutagenError('synthetic damage'), KeyError('synthetic')],
    ids=['damaged', 'unexpected'],
)
def test_a_write_error_nobody_expected_has_its_traceback_in_the_details(
    user, loaded, qtbot, listed, monkeypatch, error
):
    # menus.txt, Messages: "A failure you can put right, such as a file you
    # have no permission to write to, says why in its line, and its traceback
    # is only in the log file." Any other error keeps its traceback in the
    # details. Synthetic: a damaged file, and a mistake.
    table, paths = loaded

    def save(self, *args, **kwargs):
        raise error

    monkeypatch.setattr(audioinfo.id3.Tag, 'save', save)
    edit(user, user.cell(2, 'title'), 'New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {paths[2]}: {type(error).__name__}: {error}")])
    [message] = listed.messages(logging.ERROR)
    assert 'Traceback' in message.details()
