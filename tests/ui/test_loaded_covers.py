"""Covers of the files the File-View lists: what is done to another field
leaves them in the files (tut3.txt, "Artwork"; tags.txt, "Cover Art"). Each
case looks at the listed file and at the file on disk. Synthetic files and
images.
"""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from puddlestuff import puddleobjects
from tag_values import in_file
from test_covers import BACK, FORMATS, FRONT, stored, write

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier


# menus.txt, Preview Mode: "When enabled any changes you make will not get
# written"; Write Previews: "If preview mode has been enabled and some changes
# were made, they'll get written to the files". Only the title is changed, so
# only the title may change on disk. tags.txt, __num_images: "Number of cover
# images found in the file."
@pytest.mark.parametrize(
    'how, ext',
    [('open', ext) for ext in FORMATS] + [(how, ext) for how in ('add', 'leave', 'refresh') for ext in ('flac', 'mp3')],
)
def test_covers_of_files_loaded_in_preview_mode(user, mainwin, qtbot, make_audio, tmp_path, how, ext):
    music = tmp_path / 'music'
    path = make_audio(f'01.{ext}', music, album='Album', title='Title 1')
    write(path, [FRONT, BACK])
    before = stored(path)
    model = mainwin._table.model()
    row = 0

    if how == 'open':
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        user.load(music)
    elif how == 'add':
        other = tmp_path / 'other'
        make_audio(f'01.{ext}', other, album='Album', title='Other')
        user.load(other)
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        mainwin.openDir(str(music), True)
        qtbot.waitUntil(lambda: not puddleobjects._running)
        user.activate()
        user.table.setFocus()
        row = 1
    else:
        user.load(music)
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        user.press(Key.Key_F5)
        user.wait_until_idle()
        user.activate()
        if how == 'leave':
            user.press(Key.Key_P, Ctrl | Shift)
            assert not model.previewMode

    assert model.taginfo[row]['__num_images'] == '2'

    user.click_cell(user.cell(row, 'title'))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type('New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: model.data(user.cell(row, 'title')) == 'New')
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened
    if how != 'leave':
        user.press(Key.Key_W, Ctrl)

    qtbot.waitUntil(lambda: in_file(path)['title'] == ['New'])
    assert stored(path) == before
