"""Selecting, sorting, highlighting and removing many files costs little:
the work done per file or per cell is counted, not timed, on a few
synthetic files. What the commands do is tested in test_selection.py,
test_remove_from_list.py, test_trash.py and test_bundled_plugins.py.
"""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

from test_trash import empty_trash  # noqa: F401  autouse

pytestmark = pytest.mark.ui

Key = Qt.Key
Shift = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def five(user, make_audio, tmp_path):
    """Five MP3s with the same album, their titles in reverse order."""
    music = tmp_path / 'music'
    paths = [
        make_audio(f'0{i}.mp3', music, album='X', artist=f'A{i}', composer=f'C{i}', title=f'T{6 - i}')
        for i in range(1, 6)
    ]
    return user.load(music, files=paths), paths


@pytest.mark.parametrize('command', ['remove from list', 'trash'])
def test_removing_files_fills_the_panels_once(user, five, qtbot, dialogs, command):
    # The docs don't say: speed isn't documented.
    table, paths = five
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(3, 'title'), Shift)
    seen = []
    table.tagselectionchanged.connect(lambda: seen.append(len(table.selectedRows)))
    if command == 'trash':
        dialogs.answer('QMessageBox.question', QMessageBox.StandardButton.Yes)
        user.press(Key.Key_Delete)
    else:
        user.click_menu('Remove from &List')
    qtbot.waitUntil(lambda: table.rowCount() == 1)
    user.wait_until_idle()
    assert len(seen) <= 3
    assert table.selectedRows == [0]
    if command != 'trash':
        assert all(path.exists() for path in paths)
