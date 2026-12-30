"""Selecting, sorting, highlighting and removing many files costs little:
the work done per file or per cell is counted, not timed, on a few
synthetic files. What the commands do is tested in test_selection.py,
test_remove_from_list.py, test_trash.py and test_bundled_plugins.py.
"""

import random

import pytest
from PyQt6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PyQt6.QtWidgets import QMessageBox

from puddlestuff.mainwin.patterncombo import PatternCombo
from test_filter_panel import filter_box
from test_selection import click_header
from test_trash import empty_trash  # noqa: F401  autouse

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

COLUMNS = 11  # a fresh profile's File-View columns


@pytest.fixture
def five(user, make_audio, tmp_path):
    """Five MP3s with the same album, their titles in reverse order."""
    music = tmp_path / 'music'
    paths = [
        make_audio(f'0{i}.mp3', music, album='X', artist=f'A{i}', composer=f'C{i}', title=f'T{6 - i}')
        for i in range(1, 6)
    ]
    return user.load(music, files=paths), paths


def spy(monkeypatch, cls, name, seen, what):
    """Records what(*arguments) at each call of the class's method."""
    real = getattr(cls, name)

    def method(self, *args):
        seen.append(what(self, *args))
        return real(self, *args)

    monkeypatch.setattr(cls, name, method)


def ranges(table):
    return len(table.selectionModel().selection())


def test_select_all_asks_no_cell(user, five, monkeypatch):
    # The docs don't say: speed isn't documented.
    table, paths = five
    seen = []
    spy(monkeypatch, type(table.model()), 'flags', seen, lambda model, index: index.row())
    user.press(Key.Key_A, Ctrl)
    assert table.selectedRows == [0, 1, 2, 3, 4]
    assert len(seen) < 5 * COLUMNS


def test_select_all_reads_only_the_fields_shown(user, five, monkeypatch):
    # The docs don't say: speed isn't documented. The first file is asked for
    # everything: its pattern preview needs it.
    table, paths = five
    seen = []
    spy(monkeypatch, type(table.model().taginfo[0]), '__getitem__', seen, lambda audio, key: (audio.filename, key))
    user.press(Key.Key_A, Ctrl)
    assert {name for name, key in seen if key == 'composer'} <= {'01.mp3'}


def test_typing_a_pattern_asks_only_the_first_file(mainwin, user, five, monkeypatch):
    # The docs don't say: speed isn't documented.
    table, paths = five
    user.press(Key.Key_A, Ctrl)
    [box] = mainwin.findChildren(PatternCombo)
    user.click(box.lineEdit())
    user.wait_until_idle()
    seen = []
    spy(monkeypatch, type(table.model().taginfo[0]), '__getitem__', seen, lambda audio, key: audio.filename)
    user.type('x')
    assert set(seen) == {'01.mp3'}


def test_sort_keeps_everything_selected_in_one_range(user, five):
    # The docs don't say: speed isn't documented.
    table, paths = five
    user.press(Key.Key_A, Ctrl)
    click_header(user, 'title')
    assert [audio['__filename'] for audio in table.model().taginfo] == [f'0{i}.mp3' for i in (5, 4, 3, 2, 1)]
    assert table.selectedRows == [0, 1, 2, 3, 4]
    assert ranges(table) == 1


def test_filter_keeps_everything_selected_in_one_range(mainwin, user, five):
    # The docs don't say: speed isn't documented.
    table, paths = five
    user.press(Key.Key_A, Ctrl)
    user.click(filter_box(mainwin).lineEdit())
    user.type('album is X')
    user.press(Key.Key_Return)
    assert ranges(table) == 1
    assert table.selectedRows == [0, 1, 2, 3, 4]


def test_select_next_directory_selects_one_range(user, five):
    # The docs don't say: speed isn't documented.
    table, paths = five
    user.click_cell(user.cell(1, 'title'))
    user.press(Key.Key_N, Ctrl)
    assert table.selectedRows == [0, 1, 2, 3, 4]
    assert ranges(table) == 1


def random_rectangle(rng, table):
    model = table.model()
    top, bottom = sorted(rng.randrange(model.rowCount()) for _ in range(2))
    left, right = sorted(rng.randrange(model.columnCount()) for _ in range(2))
    return model.index(top, left), model.index(bottom, right)


def cells_qt_selects(table):
    """The selected cells, {row: its columns}, in selectedIndexes()'s order."""
    cells = {}
    for index in table.selectedIndexes():
        cells.setdefault(index.row(), []).append(index.column())
    return cells


def test_selected_cells_are_those_qt_selects(user, five):
    # The docs don't say: speed isn't documented. Synthetic selections.
    table, paths = five
    rng = random.Random(0)
    flags = [QItemSelectionModel.SelectionFlag[name] for name in ('Deselect', 'Select', 'Toggle')]
    for _ in range(200):
        # select() appends a rectangle, also one over cells already in the
        # selection, so some cells are selected twice.
        selection = QItemSelection()
        for _ in range(rng.randint(1, 2)):
            selection.select(*random_rectangle(rng, table))
        table.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        for _ in range(rng.randint(0, 2)):
            table.selectionModel().select(QItemSelection(*random_rectangle(rng, table)), rng.choice(flags))
        column = rng.randrange(COLUMNS) if rng.random() < 0.3 else None
        row = rng.randrange(5) if rng.random() < 0.3 else None
        if column is not None:
            table.setColumnHidden(column, True)
        if row is not None:
            table.setRowHidden(row, True)
        table.selectionChanged()  # hiding sends no signal
        expected = cells_qt_selects(table)
        assert table.currentRowSelection() == expected
        assert table.selectedRows == sorted(expected)
        assert table.selectedColumns == sorted({c for columns in expected.values() for c in columns})
        if column is not None:
            table.setColumnHidden(column, False)
        if row is not None:
            table.setRowHidden(row, False)


def test_sort_keeps_each_files_cells(user, five):
    # The docs don't say: speed isn't documented. Synthetic selections.
    table, paths = five
    model = table.model()
    rng = random.Random(1)

    def selected_fields():
        fields = [field for title, field in model.headerdata]
        return {
            model.taginfo[row].filepath: list(dict.fromkeys(fields[c] for c in columns))
            for row, columns in cells_qt_selects(table).items()
        }

    for _ in range(50):
        selection = QItemSelection()
        for _ in range(rng.randint(1, 7)):
            selection.select(*random_rectangle(rng, table))
        table.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        before = selected_fields()
        model.sortByFields([rng.choice(['__filename', 'artist', 'title'])], reverse=rng.random() < 0.5)
        assert selected_fields() == before


def test_highlight_compares_no_two_files(user, five, monkeypatch):
    # The docs don't say: speed isn't documented.
    table, paths = five
    seen = []
    cls = type(table.model().taginfo[0])
    monkeypatch.setattr(cls, '__eq__', lambda a, b: seen.append(1) or a is b, raising=False)
    table.highlight(table.model().taginfo[::-1])  # as the highlight signal does
    user.press(Key.Key_A, Ctrl)
    user.click_cell(user.cell(0, 'title'))
    table.highlight([])
    assert seen == []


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
