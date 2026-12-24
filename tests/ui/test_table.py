"""The File-View itself, used as a user uses it: the header's right-click
Select Columns, moving a column by dragging its header, dropping files
and folders on it, the tooltip over a cell, Page Down and Page Up, the
status bar, and adding a folder over loaded ones (preferences.txt,
menus.txt). Synthetic files.
"""

import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QDrag,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFontMetrics,
    QHelpEvent,
    QMouseEvent,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QMenu,
    QMessageBox,
    QStyle,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QToolButton,
    QToolTip,
)

from puddlestuff import audioinfo, tagmodel
from puddlestuff.puddleobjects import PuddleDock
from puddlestuff.tagmodel import ColumnSettings
from test_folder_renames import set_pattern

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
LEFT = Qt.MouseButton.LeftButton
Meta = Qt.KeyboardModifier.MetaModifier
NO_MODIFIER = Qt.KeyboardModifier.NoModifier
Shift = Qt.KeyboardModifier.ShiftModifier

# A fresh profile's columns, left to right.
COLUMNS = [
    '__filename',
    'artist',
    'title',
    'album',
    'track',
    '__length',
    'year',
    '__bitrate',
    'genre',
    'comment',
    '__dirpath',
]


def load(mainwin, qtbot, user, folder):
    """Opens the folder (and its subfolders) and gives the File-View the focus."""
    table = mainwin._table
    count = sum(1 for path in folder.rglob('*') if path.is_file())
    mainwin.openDir(str(folder), False)
    qtbot.waitUntil(lambda: table.model().rowCount() == count)
    user.activate()
    table.setFocus()
    return table


def names(table):
    return [audio['__filename'] for audio in table.model().taginfo]


def stamps(paths):
    """Each file's tags and modification time, to show nothing wrote it."""
    return {path: (audioinfo.usertags(audioinfo.Tag(str(path))), path.stat().st_mtime_ns) for path in paths}


def untouched(before):
    assert stamps(before) == before


def fields(table):
    return [field for title, field in table.model().headerdata]


def visual_columns(table):
    header = table.horizontalHeader()
    return [c for c in sorted(range(header.count()), key=header.visualIndex) if not header.isSectionHidden(c)]


def shown(table):
    """The fields of the columns the File-View shows, left to right."""
    return [fields(table)[c] for c in visual_columns(table)]


def titles(table):
    """The header's texts, left to right."""
    model = table.model()
    return [model.headerData(c, Qt.Orientation.Horizontal) for c in visual_columns(table)]


def section_center(table, field):
    header = table.horizontalHeader()
    column = fields(table).index(field)
    return QPoint(header.sectionViewportPosition(column) + header.sectionSize(column) // 2, header.height() // 2)


def column_windows():
    """The visible Select Columns windows."""
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, ColumnSettings) and w.isVisible()]


def select_columns(mainwin, qtbot, user, field='title'):
    """Right-clicks the column's header and clicks Select Columns. The header
    builds its menu at each right-click, so the item is found in the open
    menu; the menu runs its own event loop, so the pick waits on a timer
    (as user.right_click's). Returns the window that opens, activated."""
    menus = []

    def pick(tries=100):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: pick(tries - 1))
            return
        menus.append([a.text() for a in menu.actions()])
        items = [a for a in menu.actions() if a.text() == '&Select Columns']
        if items:
            user.click(menu, menu.actionGeometry(items[0]).center())
        else:
            menu.close()

    header = mainwin._table.horizontalHeader()
    QTimer.singleShot(0, pick)
    # The pointer stays where the last test left it (see user.right_click).
    qtbot.mouseMove(mainwin.windowHandle(), QPoint(5, 5))
    qtbot.mouseClick(
        mainwin.windowHandle(),
        Qt.MouseButton.RightButton,
        NO_MODIFIER,
        header.viewport().mapTo(mainwin, section_center(mainwin._table, field)),
    )
    assert menus == [['&Select Columns']]
    qtbot.waitUntil(lambda: bool(column_windows()))
    [window] = column_windows()
    user.activate(window)
    return window


def column_item(window, title):
    [item] = window.listbox.findItems(title, Qt.MatchFlag.MatchExactly)
    return item


def click_check_box(user, window, title):
    """Clicks the column's check box in the Select Columns list."""
    listbox = window.listbox
    option = QStyleOptionViewItem()
    listbox.initViewItemOption(option)
    option.rect = listbox.visualItemRect(column_item(window, title))
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    box = listbox.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, listbox)
    user.click(listbox.viewport(), box.center())


def click_column_title(user, window, title):
    """Clicks the column's name in the list, to edit its Title and Field."""
    listbox = window.listbox
    user.click(listbox.viewport(), listbox.visualItemRect(column_item(window, title)).center())


def replace_text(user, widget, text):
    user.click(widget)
    user.press(Key.Key_A, Ctrl)
    user.type(text)


def click_ok(qtbot, user, window):
    user.click(window.okbuttons.okButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()


def drag_header(qtbot, table, field, before):
    """Drags the column's header onto the left edge of another's, as a user
    moves a column: press, a move past the drag distance, a move to the
    target, release."""
    header = table.horizontalHeader()
    start = section_center(table, field)
    column = fields(table).index(before)
    end = QPoint(header.sectionViewportPosition(column) + 3, header.height() // 2)
    qtbot.mousePress(header.viewport(), LEFT, pos=start)
    qtbot.mouseMove(header.viewport(), QPoint(start.x() - 20, start.y()))
    qtbot.mouseMove(header.viewport(), end)
    qtbot.mouseRelease(header.viewport(), LEFT, pos=end)


def set_preference(mainwin, qtbot, user, name, on):
    """Ticks or clears the box in Preferences' general page and clicks OK.
    The box stretches across the page, so a click at its center misses it:
    the click goes to its indicator."""
    window = user.open_preferences()
    [box] = [c for c in window.findChildren(QCheckBox) if c.text() == name]
    if box.isChecked() != on:
        option = QStyleOptionButton()
        box.initStyleOption(option)
        rect = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
        user.click(box, rect.center())
    assert box.isChecked() == on
    user.close_preferences(window)


def drop(table, *paths):
    """Drops the files and folders on the File-View as a file manager does:
    the drag enters it, moves over it and drops, carrying the paths as URLs.
    QDrag.exec can't run on the offscreen platform, so the three events go
    straight to the viewport."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    viewport = table.viewport()
    pos = viewport.rect().center()
    actions = Qt.DropAction.CopyAction | Qt.DropAction.LinkAction | Qt.DropAction.MoveAction
    enter = QDragEnterEvent(pos, actions, mime, LEFT, NO_MODIFIER)
    QApplication.sendEvent(viewport, enter)
    assert enter.isAccepted()
    move = QDragMoveEvent(pos, actions, mime, LEFT, NO_MODIFIER)
    QApplication.sendEvent(viewport, move)
    assert move.isAccepted()
    QApplication.sendEvent(viewport, QDropEvent(QPointF(pos), actions, mime, LEFT, NO_MODIFIER))


def titles_loaded(table):
    return sorted(audio['title'][0] for audio in table.model().taginfo)


def hover(qtbot, table, index):
    """Rests the pointer on the cell: Qt sends the view a ToolTip help
    event there. Returns the tooltip shown, or None. A tooltip hides only
    after a timer, so the last one is waited away first."""
    QToolTip.hideText()
    qtbot.waitUntil(lambda: not QToolTip.isVisible())
    viewport = table.viewport()
    pos = table.visualRect(index).center()
    QApplication.sendEvent(viewport, QHelpEvent(QEvent.Type.ToolTip, pos, viewport.mapToGlobal(pos)))
    return QToolTip.text() if QToolTip.isVisible() else None


def preview_label(mainwin):
    [label] = [w for w in mainwin.statusBar().findChildren(QLabel) if 'Preview Mode' in w.text()]
    return label


def counter(paths):
    """What the status bar shows for these 1-second files: count, total
    length, total size in whole KB."""
    size = sum(path.stat().st_size for path in paths)
    return f'{len(paths)} (00:{len(paths):02} | {size // 1024} KB)'


@pytest.fixture
def music(mainwin, make_audio, tmp_path, qtbot, user):
    """Three synthetic MP3s in one folder, loaded."""
    folder = tmp_path / 'music'
    paths = [
        make_audio('01.mp3', folder, album='Album A', artist='Artist A', composer='Composer A', title='one'),
        make_audio('02.mp3', folder, album='Album B', artist='Artist B', title='two'),
        make_audio('03.mp3', folder, album='Album C', artist='Artist C', title='three'),
    ]
    table = load(mainwin, qtbot, user, folder)
    assert names(table) == ['01.mp3', '02.mp3', '03.mp3']
    return table, paths


def edit_title(qtbot, user, table, text):
    """Types the text into row 0's title cell and waits for it to land."""
    user.double_click_cell(user.cell(0, 'title'))
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: table.model().taginfo[0]['title'] == [text])


# preferences.txt: "By default tooltips will be shown in the file view
# showing the value of a cell on which the mouse is hovered."
def test_tooltip_shows_the_cell_value(mainwin, qtbot, user, music):
    table, paths = music
    assert hover(qtbot, table, user.cell(1, 'title')) == 'two'
    assert hover(qtbot, table, user.cell(0, 'artist')) == 'Artist A'


# preferences.txt: "When in Preview Mode the tooltip will show both the
# Preview and value as stored in the file, when they differ."
def test_tooltip_in_preview_mode_shows_both_values(mainwin, qtbot, user, music):
    table, paths = music
    user.press(Key.Key_P, Ctrl | Shift)
    assert table.model().previewMode
    edit_title(qtbot, user, table, 'uno')
    assert hover(qtbot, table, user.cell(0, 'title')) == 'Preview: uno\nReal: one'
    assert hover(qtbot, table, user.cell(1, 'title')) == 'two'
    assert audioinfo.Tag(str(paths[0]))['title'] == ['one']


# preferences.txt: "... both the Preview and value as stored in the file,
# when they differ." Back to the stored value, they don't.
def test_tooltip_in_preview_mode_with_the_stored_value(mainwin, qtbot, user, music):
    table, paths = music
    user.press(Key.Key_P, Ctrl | Shift)
    assert table.model().previewMode
    edit_title(qtbot, user, table, 'uno')
    edit_title(qtbot, user, table, 'one')
    assert hover(qtbot, table, user.cell(0, 'title')) == 'one'
    assert audioinfo.Tag(str(paths[0]))['title'] == ['one']


# preferences.txt: "When in Preview Mode the tooltip will show both the
# Preview and value as stored in the file, when they differ." The docs don't
# say what the stored value of a field the file lacks reads; this is what
# puddletag does.
def test_tooltip_of_a_field_the_file_lacks(mainwin, qtbot, user, music):
    table, paths = music
    user.press(Key.Key_P, Ctrl | Shift)
    assert table.model().previewMode
    user.double_click_cell(user.cell(0, 'comment'))
    user.type('note')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: table.model().taginfo[0].get('comment') == ['note'])
    user.press(Key.Key_Escape)
    assert hover(qtbot, table, user.cell(0, 'comment')) == 'Preview: note\nReal: <blank>'
    assert 'comment' not in audioinfo.Tag(str(paths[0]))


# preferences.txt: "Uncheck this box to disable it."
def test_tooltips_turned_off(mainwin, qtbot, user, music):
    table, paths = music
    set_preference(mainwin, qtbot, user, 'Show tooltips in file-view:', False)
    table.setFocus()
    assert hover(qtbot, table, user.cell(1, 'title')) is None


# preferences.txt, Columns: "In this panel you can modify the columns listed
# in the file-view. Any unchecked columns will not be shown. Title is the
# title that'll be displayed on the file-view's header. Data will be
# retrieved from the Field you specify." The header's right-click Select
# Columns opens this same panel.
def test_select_columns_hides_an_unchecked_column(mainwin, qtbot, user, music):
    table, paths = music
    before = stamps(paths)
    assert shown(table) == COLUMNS
    window = select_columns(mainwin, qtbot, user, 'album')
    # In column order, not sorted.
    assert [
        (window.listbox.item(i).text(), window.listbox.item(i).checkState()) for i in range(window.listbox.count())
    ] == [
        (title, Qt.CheckState.Checked)
        for title in [
            'Filename',
            'Artist',
            'Title',
            'Album',
            'Track',
            'Length',
            'Year',
            'Bitrate',
            'Genre',
            'Comment',
            'Dirpath',
        ]
    ]
    click_check_box(user, window, 'Album')
    assert column_item(window, 'Album').checkState() == Qt.CheckState.Unchecked
    click_ok(qtbot, user, window)
    assert shown(table) == [f for f in COLUMNS if f != 'album']
    untouched(before)


# preferences.txt, Columns: "Title is the title that'll be displayed on the
# file-view's header."
def test_select_columns_renames_a_column(mainwin, qtbot, user, music):
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Album')
    replace_text(user, window.textname, 'Record')
    # The list follows the typing.
    assert column_item(window, 'Record')
    click_ok(qtbot, user, window)
    assert titles(table) == [
        'Filename',
        'Artist',
        'Title',
        'Record',
        'Track',
        'Length',
        'Year',
        'Bitrate',
        'Genre',
        'Comment',
        'Dirpath',
    ]
    # Same field, so the same data.
    assert table.model().data(user.cell(0, 'album')) == 'Album A'
    untouched(before)


# preferences.txt, Columns: "Data will be retrieved from the Field you
# specify."
def test_select_columns_changes_a_columns_field(mainwin, qtbot, user, music):
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Comment')
    replace_text(user, window.tag.lineEdit(), 'composer')
    assert window.tag.currentText() == 'composer'
    click_ok(qtbot, user, window)
    assert shown(table) == [
        '__filename',
        'artist',
        'title',
        'album',
        'track',
        '__length',
        'year',
        '__bitrate',
        'genre',
        'composer',
        '__dirpath',
    ]
    assert titles(table)[9] == 'Comment'
    # data() returns None for a field the file lacks.
    assert [table.model().data(user.cell(row, 'composer')) for row in range(3)] == ['Composer A', None, None]
    untouched(before)


def tool_button(window, tip):
    [button] = [b for b in window.findChildren(QToolButton) if b.toolTip() == tip]
    return button


def test_select_columns_add(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "Add appends an empty column." It's checked,
    # and the Title box has the focus.
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    user.click(tool_button(window, 'Add'))
    user.type('Composer')
    replace_text(user, window.tag.lineEdit(), 'composer')
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS + ['composer']
    assert titles(table)[-1] == 'Composer'
    assert table.model().data(user.cell(0, 'composer')) == 'Composer A'
    untouched(before)


# preferences.txt, Columns: "Data will be retrieved from the Field you
# specify." A name another field starts with (albumartist, albumartistsortorder)
# stays as typed, the matches offered in a popup, as in the Extended Tags
# window's field box.
def test_select_columns_field_keeps_what_is_typed(mainwin, qtbot, user, music):
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    user.click(tool_button(window, 'Add'))
    user.type('Album artist')
    replace_text(user, window.tag.lineEdit(), 'albumartist')
    assert window.tag.currentText() == 'albumartist'
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS + ['albumartist']
    untouched(before)


def test_preferences_columns_field_keeps_what_is_typed(mainwin, qtbot, user, music):
    table, paths = music
    before = stamps(paths)
    window = user.open_preferences('Columns')
    page = window.stack.currentWidget()
    user.click(tool_button(page, 'Add'))
    user.type('Album artist')
    replace_text(user, page.tag.lineEdit(), 'albumartist')
    assert page.tag.currentText() == 'albumartist'
    user.close_preferences(window)
    assert shown(table) == COLUMNS + ['albumartist']
    untouched(before)


# preferences.txt, Columns: "Data will be retrieved from the Field you
# specify." The maintainer's call: a pattern isn't a field, so nothing is
# saved under its name, and Messages says so once for each command.
PATTERN = '$num(%track%,2)'
NOT_SAVED = f"Nothing was saved in the field {PATTERN}: it's a pattern, not the name of a field such as track"


def add_pattern_column(table):
    """As a settings file from before patterns were refused has it."""
    table.setHeaderTags(table.model().headerdata + [('Number', PATTERN)])


def pattern_format(user):
    user.click_cell(user.cell(0, PATTERN))
    set_pattern(user, '%title%')
    user.click_menu('&Format')


def pattern_tag_panel(user):
    panel = PuddleDock._controls['Tag Panel']
    panel.setCombos({0: [('Number', PATTERN)]})
    user.click_cell(user.cell(0, 'title'))
    replace_text(user, panel.combos[PATTERN].lineEdit(), 'x')
    user.click_menu('&Save')


def pattern_typed(user):
    user.click_cell(user.cell(0, PATTERN))
    user.type('x')
    user.press(Key.Key_Return)


def pattern_typed_in_preview_mode(user):
    user.click_menu('Enabl&e Preview Mode')
    pattern_typed(user)


def pattern_typed_in_two_rows(user):
    user.click_cell(user.cell(0, PATTERN))
    user.click_cell(user.cell(1, PATTERN), Shift)
    user.type('x')
    user.press(Key.Key_Return)


PATTERN_WAYS = {
    'Format': pattern_format,
    'Tag Panel': pattern_tag_panel,
    'typed': pattern_typed,
    'typed in Preview Mode': pattern_typed_in_preview_mode,
    'typed in two rows': pattern_typed_in_two_rows,
}


@pytest.mark.parametrize('how', PATTERN_WAYS.values(), ids=PATTERN_WAYS.keys())
def test_nothing_is_saved_under_a_pattern(mainwin, qtbot, user, listed, music, how):
    table, paths = music
    before = stamps(paths)
    add_pattern_column(table)
    how(user)
    previews = lambda: [audio for audio in table.model().taginfo if audio.preview]
    # Whichever comes: the message, or the write or preview it replaces.
    qtbot.waitUntil(lambda: bool(listed() or previews()) or stamps(paths) != before)
    assert listed() == [('WARNING', NOT_SAVED)]
    assert previews() == []
    assert [table.model().data(user.cell(row, PATTERN)) for row in range(3)] == [None] * 3
    assert not user.action('&Undo').isEnabled()
    untouched(before)


@pytest.mark.parametrize('opener', ['Preferences', 'Select Columns'])
def test_a_new_column_refuses_a_pattern(mainwin, qtbot, user, music, opener):
    # preferences.txt: "If the values on a page can't be saved ..., a warning
    # above the buttons names the page, the window stays open and nothing is
    # saved."
    table, paths = music
    before = stamps(paths)
    if opener == 'Preferences':
        window = user.open_preferences('Columns')
        page = window.stack.currentWidget()
    else:
        window = page = select_columns(mainwin, qtbot, user)
    user.click(tool_button(page, 'Add'))
    user.type('Number')
    replace_text(user, page.tag.lineEdit(), PATTERN)
    user.click(window.okbuttons.okButton)
    assert window.isVisible()
    assert window.refusal.isVisible()
    assert window.refusal.text() == (
        'An error occurred while saving the settings of <b>Columns</b>: '
        "A column's Field must be the name of a field, such as track, "
        f'not a pattern: {PATTERN}'
    )
    assert shown(table) == COLUMNS
    replace_text(user, page.tag.lineEdit(), 'composer')
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS + ['composer']
    untouched(before)


def test_a_saved_pattern_column_does_not_block_preferences(mainwin, qtbot, user, music):
    # The maintainer's call: a pattern column saved earlier stays, and
    # Preferences can still be saved.
    table, paths = music
    add_pattern_column(table)
    set_preference(mainwin, qtbot, user, 'Show &gridlines', False)
    assert not table.showGrid()
    assert shown(table) == COLUMNS + [PATTERN]


def test_a_tag_named_by_a_pattern_stays_editable(mainwin, qtbot, user, make_audio, tmp_path, listed):
    # Synthetic: a file that already holds a tag named by a pattern keeps it
    # editable, so nobody is locked out of it.
    path = make_audio('01.flac', tmp_path / 'held', title='one', **{PATTERN: 'junk'})
    table = load(mainwin, qtbot, user, tmp_path / 'held')
    add_pattern_column(table)

    def in_file():
        return audioinfo.usertags(audioinfo.Tag(str(path)))

    cell = user.cell(0, PATTERN)
    assert table.model().data(cell) == 'junk'
    user.double_click_cell(cell)
    user.press(Key.Key_A, Ctrl)
    user.type('new')
    user.press(Key.Key_Return)
    edited = {PATTERN: ['new'], 'title': ['one']}
    qtbot.waitUntil(lambda: in_file() == edited)
    user.press(Key.Key_X, Ctrl)
    qtbot.waitUntil(lambda: in_file() == {'title': ['one']})
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: in_file() == edited)
    assert listed() == []


def test_select_columns_add_a_total_column(mainwin, qtbot, user, make_audio, tmp_path):
    # tags.txt: "__total reads and writes the number of tracks on its own: to
    # see it in a column of its own, add a column whose Field is __total
    # (Preferences, Columns)." preferences.txt, Columns: "Add appends an empty
    # column." Synthetic files: a total, none, and an MP4's.
    folder = tmp_path / 'music'
    paths = [
        make_audio('01.mp3', folder, title='one', tracknumber='3/12'),
        make_audio('02.mp3', folder, title='two', tracknumber='4'),
        make_audio('03.m4a', folder, title='three', tracknumber='5/9'),
    ]
    table = load(mainwin, qtbot, user, folder)
    assert names(table) == ['01.mp3', '02.mp3', '03.m4a']
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    user.click(tool_button(window, 'Add'))
    user.type('Total')
    replace_text(user, window.tag.lineEdit(), '__total')
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS + ['__total']
    assert titles(table)[-1] == 'Total'
    model = table.model()
    assert [model.data(user.cell(row, '__total')) for row in range(3)] == ['12', None, '9']
    assert [model.data(user.cell(row, 'track')) for row in range(3)] == ['3/12', '4', '5']
    untouched(before)


def test_select_columns_duplicate(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "Duplicate appends a copy of the selected
    # column, ticked or not as the original; the file-view shows it once its
    # Title or Field differs from the original's." A copy whose Title and
    # Field both match another column isn't shown.
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Title')
    user.click(tool_button(window, 'Duplicate'))
    # The copy is the selected item.
    replace_text(user, window.textname, 'Title 2')
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS + ['title']
    assert titles(table)[-1] == 'Title 2'
    first, last = [c for c in visual_columns(table) if fields(table)[c] == 'title']
    model = table.model()
    assert [model.data(model.index(0, c)) for c in (first, last)] == ['one', 'one']
    untouched(before)


def test_select_columns_duplicate_keeps_the_check_box(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "Duplicate appends a copy of the selected
    # column, ticked or not as the original; the file-view shows it once its
    # Title or Field differs from the original's." A ticked copy would show
    # Album again.
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_check_box(user, window, 'Album')
    click_column_title(user, window, 'Album')
    user.click(tool_button(window, 'Duplicate'))
    replace_text(user, window.textname, 'Album 2')
    click_ok(qtbot, user, window)
    assert shown(table) == [f for f in COLUMNS if f != 'album']
    window = select_columns(mainwin, qtbot, user)
    assert column_item(window, 'Album 2').checkState() == Qt.CheckState.Unchecked
    window.close()
    untouched(before)


def column_titles(window):
    listbox = window.listbox
    return [listbox.item(i).text() for i in range(listbox.count())]


def test_select_columns_remove(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "In this panel you can modify the columns
    # listed in the file-view." The docs don't say what Remove does or which
    # row is current afterwards; this is what puddletag does (synthetic).
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Album')
    user.click(tool_button(window, 'Remove'))
    assert column_titles(window) == [
        'Filename',
        'Artist',
        'Title',
        'Track',
        'Length',
        'Year',
        'Bitrate',
        'Genre',
        'Comment',
        'Dirpath',
    ]
    assert (window.listbox.currentRow(), window.textname.text()) == (3, 'Track')
    click_ok(qtbot, user, window)
    assert shown(table) == [f for f in COLUMNS if f != 'album']
    assert 'Album' not in titles(table)
    untouched(before)


def test_select_columns_remove_the_last_column(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "In this panel you can modify the columns
    # listed in the file-view." The docs don't say which row is current
    # after Remove; this is what puddletag does (synthetic).
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Dirpath')
    user.click(tool_button(window, 'Remove'))
    assert window.listbox.currentItem().text() == 'Comment'
    assert window.textname.text() == 'Comment'
    click_ok(qtbot, user, window)
    assert shown(table) == COLUMNS[:-1]
    untouched(before)


def test_select_columns_move_up(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "In this panel you can modify the columns
    # listed in the file-view." The docs don't describe the Move buttons;
    # this is what puddletag does (synthetic).
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Album')
    user.click(tool_button(window, 'Move Up'))
    assert column_titles(window) == [
        'Filename',
        'Artist',
        'Album',
        'Title',
        'Track',
        'Length',
        'Year',
        'Bitrate',
        'Genre',
        'Comment',
        'Dirpath',
    ]
    click_ok(qtbot, user, window)
    assert shown(table) == [
        '__filename',
        'artist',
        'album',
        'title',
        'track',
        '__length',
        'year',
        '__bitrate',
        'genre',
        'comment',
        '__dirpath',
    ]
    untouched(before)


def test_select_columns_move_down_two_apart(mainwin, qtbot, user, music):
    # preferences.txt, Columns: "In this panel you can modify the columns
    # listed in the file-view." The docs don't describe the Move buttons or
    # selecting several columns; this is what puddletag does (synthetic).
    table, paths = music
    before = stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    click_column_title(user, window, 'Artist')
    listbox = window.listbox
    user.click(listbox.viewport(), listbox.visualItemRect(column_item(window, 'Album')).center(), Ctrl)
    # Title and Field belong to one column.
    assert not window.textname.isEnabled()
    assert not window.tag.isEnabled()
    user.click(tool_button(window, 'Move Down'))
    assert column_titles(window) == [
        'Filename',
        'Title',
        'Artist',
        'Track',
        'Album',
        'Length',
        'Year',
        'Bitrate',
        'Genre',
        'Comment',
        'Dirpath',
    ]
    click_ok(qtbot, user, window)
    assert shown(table) == [
        '__filename',
        'title',
        'artist',
        'track',
        'album',
        '__length',
        'year',
        '__bitrate',
        'genre',
        'comment',
        '__dirpath',
    ]
    untouched(before)


def test_hidden_column_stays_hidden_after_a_restart(mainwin, qtbot, user, music, restart):
    # The docs don't cover keeping columns across sessions (synthetic
    # expectation: preferences.txt: "Any unchecked columns will not be
    # shown.").
    table, paths = music
    window = select_columns(mainwin, qtbot, user, 'album')
    click_check_box(user, window, 'Album')
    assert column_item(window, 'Album').checkState() == Qt.CheckState.Unchecked
    click_ok(qtbot, user, window)
    assert shown(table) == [f for f in COLUMNS if f != 'album']

    win = restart()

    assert shown(win._table) == [f for f in COLUMNS if f != 'album']


def test_renamed_column_keeps_its_title_after_a_restart(mainwin, qtbot, user, music, restart):
    # The docs don't cover keeping columns across sessions (synthetic
    # expectation: preferences.txt: "Title is the title that'll be
    # displayed on the file-view's header.").
    table, paths = music
    window = select_columns(mainwin, qtbot, user, 'album')
    click_column_title(user, window, 'Album')
    replace_text(user, window.textname, 'Record')
    click_ok(qtbot, user, window)
    assert titles(table)[3] == 'Record'

    win = restart()

    assert titles(win._table)[3] == 'Record'


def test_drag_a_header_to_move_its_column(mainwin, qtbot, user, music):
    # The docs don't cover moving columns (synthetic expectation: the
    # column moves and the rows keep their order).
    table, paths = music
    before = stamps(paths)

    drag_header(qtbot, table, 'title', before='artist')

    assert shown(table) == [
        '__filename',
        'title',
        'artist',
        'album',
        'track',
        '__length',
        'year',
        '__bitrate',
        'genre',
        'comment',
        '__dirpath',
    ]
    # By title the rows would be one, three, two: the drag didn't sort.
    assert names(table) == ['01.mp3', '02.mp3', '03.mp3']
    untouched(before)


def test_moved_column_stays_after_a_restart(mainwin, qtbot, user, music, restart):
    # The docs don't cover moving columns or keeping them across sessions
    # (synthetic expectation: a moved column stays where it was put).
    table, paths = music
    drag_header(qtbot, table, 'title', before='artist')

    win = restart()

    assert shown(win._table)[:3] == ['__filename', 'title', 'artist']
    win.openDir(str(paths[0].parent), False)
    qtbot.waitUntil(lambda: win._table.model().rowCount() == 3)
    # The restarted table works.
    assert win._table.model().taginfo[0]['title'] == ['one']


AUTORESIZE = 'Automatically resize columns to contents'


def title_width(table):
    return table.horizontalHeader().sectionSize(fields(table).index('title'))


@pytest.fixture
def long_title(make_audio, tmp_path):
    """A folder with one MP3 whose title is 80 characters long. Synthetic."""
    folder = tmp_path / 'long'
    make_audio('01.mp3', folder, title='x' * 80)
    return folder


# preferences.txt: "If checked, the columns will be resized to the so that
# all text is visible upon loading folders. They will not be resize during
# editing."
def test_autoresize_on_loading(mainwin, qtbot, user, long_title):
    table = mainwin._table
    set_preference(mainwin, qtbot, user, AUTORESIZE, True)
    load(mainwin, qtbot, user, long_title)
    assert title_width(table) >= QFontMetrics(table.font()).horizontalAdvance('x' * 80)


# preferences.txt: "... They will not be resize during editing."
def test_autoresize_not_while_editing(mainwin, qtbot, user, long_title):
    table = mainwin._table
    set_preference(mainwin, qtbot, user, AUTORESIZE, True)
    load(mainwin, qtbot, user, long_title)
    width = title_width(table)
    edit_title(qtbot, user, table, 'y' * 160)
    assert title_width(table) == width


# preferences.txt: "If checked, the columns will be resized ..." Unchecked
# again, loading leaves the width alone, also after the box was OKed checked
# twice.
def test_autoresize_turned_off(mainwin, qtbot, user, long_title):
    table = mainwin._table
    set_preference(mainwin, qtbot, user, AUTORESIZE, True)
    set_preference(mainwin, qtbot, user, AUTORESIZE, True)
    set_preference(mainwin, qtbot, user, AUTORESIZE, False)
    load(mainwin, qtbot, user, long_title)
    assert title_width(table) < QFontMetrics(table.font()).horizontalAdvance('x' * 80)


@pytest.fixture
def five(mainwin, make_audio, tmp_path, qtbot, user):
    """Five synthetic MP3s in one folder, loaded."""
    folder = tmp_path / 'five'
    for n in range(5):
        make_audio(f'{n:02}.mp3', folder, title=f't{n}')
    return load(mainwin, qtbot, user, folder)


def drag_row_border(qtbot, table):
    """Drags the bottom border of row 0 down 15 pixels, as a user resizes
    a row. Returns the height the rows should have."""
    header = table.verticalHeader()
    old = header.sectionSize(0)
    x = header.width() // 2
    y = header.sectionViewportPosition(0) + old - 1
    qtbot.mousePress(header.viewport(), LEFT, pos=QPoint(x, y))
    qtbot.mouseMove(header.viewport(), QPoint(x, y + 15))
    qtbot.mouseRelease(header.viewport(), LEFT, pos=QPoint(x, y + 15))
    return old + 15


# The docs don't say; the program means every row to take the new height.
def test_dragging_a_row_border_sets_every_row(qtbot, five):
    table = five
    height = drag_row_border(qtbot, table)
    assert [table.rowHeight(row) for row in range(5)] == [height] * 5


def test_row_height_after_a_restart(qtbot, five, restart):
    # The docs don't say; this is what puddletag does: the dragged height
    # is saved and every row has it at the next start.
    table = five
    folder = Path(table.model().taginfo[0]['__path']).parent
    height = drag_row_border(qtbot, table)

    win = restart()

    win.openDir(str(folder), False)
    qtbot.waitUntil(lambda: win._table.model().rowCount() == 5)
    assert [win._table.rowHeight(row) for row in range(5)] == [height] * 5


@pytest.fixture
def folders(mainwin, make_audio, tmp_path, qtbot, user):
    """Folder b loaded; a (with a subfolder), c and loose not. Synthetic."""
    paths = [
        make_audio('a1.mp3', tmp_path / 'a', title='a1'),
        make_audio('a2.mp3', tmp_path / 'a' / 'sub', title='a2'),
        make_audio('b1.mp3', tmp_path / 'b', title='b1'),
        make_audio('c1.mp3', tmp_path / 'c', title='c1'),
        make_audio('100% #1.mp3', tmp_path / 'loose', title='odd name'),
        make_audio('plain.mp3', tmp_path / 'loose', title='plain'),
    ]
    table = load(mainwin, qtbot, user, tmp_path / 'b')
    return table, tmp_path, paths


def dropped(qtbot, user, table, count, *paths):
    """Drops the paths and waits for the rows they load; the loading
    progress window takes the activation."""
    drop(table, *paths)
    qtbot.waitUntil(lambda: table.model().rowCount() == count)
    user.activate()


def test_drop_files_adds_them(mainwin, qtbot, user, folders):
    # The docs are silent on dropping; the paths are synthetic.
    table, tmp_path, paths = folders
    before = stamps(paths)
    dropped(qtbot, user, table, 3, tmp_path / 'loose' / 'plain.mp3', tmp_path / 'loose' / '100% #1.mp3')
    assert titles_loaded(table) == ['b1', 'odd name', 'plain']
    untouched(before)
    assert all(path.exists() for path in paths)


def test_drop_a_folder_adds_it(mainwin, qtbot, user, folders):
    # The docs are silent on dropping; the folders are synthetic.
    table, tmp_path, paths = folders
    dropped(qtbot, user, table, 2, tmp_path / 'c')
    assert titles_loaded(table) == ['b1', 'c1']


def test_drop_several_folders_adds_them(mainwin, qtbot, user, folders):
    # The docs are silent on dropping; the folders are synthetic.
    table, tmp_path, paths = folders
    dropped(qtbot, user, table, 4, tmp_path / 'c', tmp_path / 'loose')
    assert titles_loaded(table) == ['b1', 'c1', 'odd name', 'plain']


def test_drop_files_and_folders_together(mainwin, qtbot, user, folders):
    # The docs are silent on dropping; the paths are synthetic. A file inside
    # a dropped folder is listed once.
    table, tmp_path, paths = folders
    dropped(qtbot, user, table, 4, tmp_path / 'c', tmp_path / 'loose', tmp_path / 'loose' / 'plain.mp3')
    assert titles_loaded(table) == ['b1', 'c1', 'odd name', 'plain']


SUBFOLDERS = {'off': (False, ['a1', 'b1']), 'on': (True, ['a1', 'a2', 'b1'])}


@pytest.mark.parametrize('subfolders, expected', SUBFOLDERS.values(), ids=SUBFOLDERS.keys())
def test_drop_a_folder_with_subfolders(mainwin, qtbot, user, folders, subfolders, expected):
    # "If checked, Subfolders of directories selected for import will be
    # checked for supported files (which'll then be loaded). Otherwise, just
    # files residing in the selected directories will be loaded." The docs
    # don't mention drops: this tests what the program does.
    table, tmp_path, paths = folders
    set_preference(mainwin, qtbot, user, 'Su&bfolders', subfolders)
    dropped(qtbot, user, table, len(expected), tmp_path / 'a')
    assert titles_loaded(table) == expected


TRASH = Path(os.environ['XDG_DATA_HOME'], 'Trash')
Yes = QMessageBox.StandardButton.Yes


@pytest.fixture
def empty_trash():
    """The sandbox's trash outlives each test's profile."""
    shutil.rmtree(TRASH, ignore_errors=True)
    yield
    shutil.rmtree(TRASH, ignore_errors=True)


def test_status_bar_counts_loaded_files(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. Loading counts the files, their length
    # and their size; the first row is selected after a load.
    table, paths = music
    assert mainwin._totalstats.text() == counter(paths)
    assert mainwin._selectedstats.text() == counter(paths[:1])


def test_status_bar_counts_selected_files(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. The selected-files counter follows the
    # selection and the all-files counter doesn't.
    table, paths = music
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    assert mainwin._selectedstats.text() == counter(paths)
    user.click_cell(user.cell(1, 'title'))
    assert mainwin._selectedstats.text() == counter(paths[1:2])
    assert mainwin._totalstats.text() == counter(paths)


def test_status_bar_shows_preview_mode(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. Ctrl+Shift+P toggles Preview Mode and
    # the status bar's label follows it.
    table, paths = music
    assert preview_label(mainwin).text() == 'Preview Mode: Off'
    assert not table.model().previewMode
    user.press(Key.Key_P, Ctrl | Shift)
    assert preview_label(mainwin).text() == '<b>Preview Mode: On</b>'
    assert table.model().previewMode
    user.press(Key.Key_P, Ctrl | Shift)
    assert preview_label(mainwin).text() == 'Preview Mode: Off'
    assert not table.model().previewMode


def test_double_click_preview_label_toggles_preview_mode(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. Double-clicking the status bar's
    # Preview Mode label toggles Preview Mode.
    table, paths = music
    label = preview_label(mainwin)
    user.double_click(label, label.rect().center())
    assert table.model().previewMode
    assert label.text() == '<b>Preview Mode: On</b>'
    user.double_click(label, label.rect().center())
    assert not table.model().previewMode
    assert label.text() == 'Preview Mode: Off'


def test_status_bar_after_unload_everything(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. Unload Everything empties both
    # counters.
    table, paths = music
    user.click_menu('&Unload Everything')
    qtbot.waitUntil(lambda: table.model().rowCount() == 0)
    assert mainwin._totalstats.text() == '00 (00:00:00 | 00 KB)'
    assert mainwin._selectedstats.text() == '00 (00:00:00 | 00 KB)'


def test_status_bar_after_remove_from_list(mainwin, qtbot, user, music):
    # Not in the docs; synthetic files. Remove from List takes the file out of
    # the all-files counter.
    table, paths = music
    user.click_cell(user.cell(1, 'title'))
    user.click_menu('Remove from &List')
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    user.activate()
    assert mainwin._totalstats.text() == counter([paths[0], paths[2]])


def test_status_bar_after_move_to_trash(mainwin, qtbot, user, music, dialogs, empty_trash):
    # Not in the docs; synthetic files. Move to Trash takes the file out of
    # the all-files counter.
    table, paths = music
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.click_menu('Move to &Trash')
    qtbot.waitUntil(lambda: not paths[1].exists() and table.model().rowCount() == 2)
    user.activate()
    assert mainwin._totalstats.text() == counter([paths[0], paths[2]])


@pytest.fixture
def sixty(mainwin, make_audio, tmp_path, qtbot, user):
    """Sixty synthetic MP3s in one folder, loaded: more rows than the viewport shows."""
    folder = tmp_path / 'sixty'
    for n in range(60):
        make_audio(f'{n:02}.mp3', folder, title=f't{n}')
    return load(mainwin, qtbot, user, folder)


def fully_shown(table):
    """The first and last rows shown whole in the viewport."""
    height = table.viewport().height()
    top, bottom = table.rowAt(0), table.rowAt(height - 1)
    if table.visualRect(table.model().index(top, 0)).top() < 0:
        top += 1
    if table.visualRect(table.model().index(bottom, 0)).bottom() >= height:
        bottom -= 1
    return top, bottom


def test_page_down_skips_no_row(user, sixty):
    # "Hit page down and top row will be two rows from where cursor focus
    # started ... Missing row 60." (#347) Expected, the reporter's: the row
    # after the last fully shown row becomes the top row.
    table = sixty
    bottom = fully_shown(table)[1]
    user.click_cell(table.model().index(bottom, 2))
    user.press(Key.Key_PageDown)
    assert fully_shown(table)[0] == bottom + 1


def test_page_up_skips_no_row(user, sixty):
    # "Hit page down and top row will be two rows from where cursor focus
    # started ... Missing row 60." (#347) Page Up is Page Down's mirror: the
    # row before the first fully shown row becomes the bottom row.
    table = sixty
    user.press(Key.Key_End, Ctrl)
    top = fully_shown(table)[0]
    user.click_cell(table.model().index(top, 2))
    user.press(Key.Key_PageUp)
    assert fully_shown(table)[1] == top - 1


def test_wheel_scrolls_sideways_when_every_row_fits(user, music):
    # The docs don't say; this is what puddletag does: with every row shown
    # and the columns wider than the table, a vertical wheel notch scrolls
    # sideways, 120 // 5 pixels.
    table, paths = music
    h, v = table.horizontalScrollBar(), table.verticalScrollBar()
    assert h.isVisible() and not v.isVisible()
    # qtbot can't make a QWheelEvent, so it goes straight to the viewport,
    # as drop's events do.
    pos = QPointF(table.viewport().rect().center())
    QApplication.sendEvent(
        table.viewport(),
        QWheelEvent(
            pos,
            QPointF(table.viewport().mapToGlobal(pos.toPoint())),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            NO_MODIFIER,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )
    assert h.value() == 24


GET_DIRECTORY = 'QFileDialog.getExistingDirectory'

# The two ways to add a folder to what's loaded.
ADD_A_FOLDER = {
    'Add Folder': lambda user, dialogs, table, folder: add_folder(user, dialogs, folder),
    'drop': lambda user, dialogs, table, folder: drop(table, folder),
}


def add_folder(user, dialogs, folder):
    dialogs.answer(GET_DIRECTORY, str(folder))
    user.click_menu('&Add Folder')


def loaded_over(mainwin, qtbot, user, folders):
    """Loads the first folder, then adds the others, as setup. Returns the
    table, with Subfolders on."""
    set_preference(mainwin, qtbot, user, 'Su&bfolders', True)
    table = mainwin._table
    count = 0
    for i, folder in enumerate(folders):
        count += sum(1 for path in folder.rglob('*') if path.is_file())
        mainwin.openDir(str(folder), bool(i))
        qtbot.waitUntil(lambda: table.model().rowCount() == count)
    user.activate()
    table.setFocus()
    return table


@pytest.mark.parametrize('add', ADD_A_FOLDER.values(), ids=ADD_A_FOLDER.keys())
def test_add_folder_holding_a_loaded_folder_keeps_the_others(mainwin, make_audio, tmp_path, qtbot, user, dialogs, add):
    # Add Folder: "Works as Open Folder, but instead of replacing the
    # File-View's contents, appends the newly loaded files." (synthetic folders)
    m = tmp_path / 'm'
    make_audio('a1.mp3', m / 'a', title='a1')
    make_audio('a2.mp3', m / 'a' / 'sub', title='a2')
    make_audio('b1.mp3', m / 'b', title='b1')
    table = loaded_over(mainwin, qtbot, user, [m / 'a' / 'sub', m / 'b'])
    add(user, dialogs, table, m / 'a')
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    user.activate()
    assert titles_loaded(table) == ['a1', 'a2', 'b1']


@pytest.mark.parametrize('add', ADD_A_FOLDER.values(), ids=ADD_A_FOLDER.keys())
def test_add_folder_named_like_a_loaded_one(mainwin, make_audio, tmp_path, qtbot, user, dialogs, add):
    # Add Folder: "Works as Open Folder, but instead of replacing the
    # File-View's contents, appends the newly loaded files." (synthetic folders)
    m = tmp_path / 'm'
    make_audio('x.mp3', m / 'Beatles', title='x')
    make_audio('y.mp3', m / 'Beatles Live', title='y')
    table = loaded_over(mainwin, qtbot, user, [m / 'Beatles'])
    add(user, dialogs, table, m / 'Beatles Live')
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    user.activate()
    assert titles_loaded(table) == ['x', 'y']


@pytest.mark.parametrize('add', ADD_A_FOLDER.values(), ids=ADD_A_FOLDER.keys())
def test_add_folder_named_like_the_start_of_a_loaded_one(mainwin, make_audio, tmp_path, qtbot, user, dialogs, add):
    # Add Folder: "Works as Open Folder, but instead of replacing the
    # File-View's contents, appends the newly loaded files." (synthetic folders)
    m = tmp_path / 'm'
    make_audio('x.mp3', m / 'Beatles', title='x')
    make_audio('y.mp3', m / 'Beatles Live', title='y')
    make_audio('z.mp3', m / 'other', title='z')
    table = loaded_over(mainwin, qtbot, user, [m / 'Beatles Live', m / 'other'])
    add(user, dialogs, table, m / 'Beatles')
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    user.activate()
    assert titles_loaded(table) == ['x', 'y', 'z']


def drag(qtbot, table, user, start, end, modifier=NO_MODIFIER):
    """Presses the left button on the start row's Title cell and moves
    to the end row's, as a user starts a drag. QTest's mouseMove carries
    the held button but no modifier, so a modifier's move is sent as the
    windowing system sends it."""
    viewport = table.viewport()
    begin = table.visualRect(user.cell(start, 'title')).center()
    finish = table.visualRect(user.cell(end, 'title')).center()
    qtbot.mousePress(viewport, LEFT, modifier, begin)
    if modifier == NO_MODIFIER:
        qtbot.mouseMove(viewport, finish)
    else:
        QApplication.sendEvent(
            viewport,
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(finish),
                viewport.mapToGlobal(QPointF(finish)),
                Qt.MouseButton.NoButton,
                LEFT,
                modifier,
            ),
        )
    qtbot.mouseRelease(viewport, LEFT, modifier, finish)


@pytest.fixture
def drop_target(monkeypatch):
    """Stands in for the program the files are dropped on. The offscreen
    platform's drag ends at once with no target, so QDrag.exec is
    replaced: the target gets the dragged files' paths, may move some of
    them (as a file manager does on a move), and answers with an action.
    Set `target.move` (the paths to move away) and `target.action`."""
    target = SimpleNamespace(action=Qt.DropAction.IgnoreAction, dragged=[], move=[], moved_to=None)

    class Drag(QDrag):
        def exec(self, *args):
            target.dragged.append([url.toLocalFile() for url in self.mimeData().urls()])
            for path in target.move:
                shutil.move(path, target.moved_to)
            return target.action

    monkeypatch.setattr(tagmodel, 'QDrag', Drag)
    return target


class FromTable:
    """Mixed into Qt's drag events: the drag started in this table."""

    table = None

    def source(self):
        return self.table


class Enter(FromTable, QDragEnterEvent):
    pass


class Move(FromTable, QDragMoveEvent):
    pass


class Drop(FromTable, QDropEvent):
    pass


def trashed_anything():
    return (TRASH / 'files').exists() and any((TRASH / 'files').iterdir())


# No drag and drop in the docs. A drop that moves the files elsewhere takes
# them off the list, as Remove from List does: "Removes the selected files
# from the list without asking, and leaves them as they are on disk."
def test_drag_carries_the_selected_files(mainwin, qtbot, user, music, drop_target):
    table, paths = music
    before = stamps(paths)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    drag(qtbot, table, user, 1, 2)
    assert drop_target.dragged == [[str(paths[0]), str(paths[1])]]
    assert names(table) == ['01.mp3', '02.mp3', '03.mp3']
    untouched(before)


def test_short_move_starts_no_drag(mainwin, qtbot, user, music, drop_target):
    # Synthetic: a move shorter than the drag distance is no drag.
    table, paths = music
    viewport = table.viewport()
    start = table.visualRect(user.cell(0, 'title')).center()
    assert QPoint(1, 0).manhattanLength() < QApplication.startDragDistance()
    qtbot.mousePress(viewport, LEFT, NO_MODIFIER, start)
    qtbot.mouseMove(viewport, start + QPoint(1, 0))
    qtbot.mouseRelease(viewport, LEFT, NO_MODIFIER, start + QPoint(1, 0))
    assert drop_target.dragged == []


def test_refused_drop_keeps_the_files(mainwin, qtbot, user, music, drop_target, empty_trash):
    # A drop nobody accepted moves nothing, so the files stay listed and on disk.
    table, paths = music
    before = stamps(paths)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    drag(qtbot, table, user, 1, 2)
    assert names(table) == ['01.mp3', '02.mp3', '03.mp3']
    assert all(path.exists() for path in paths)
    assert not trashed_anything()
    untouched(before)


def test_moved_files_leave_the_list(mainwin, qtbot, user, music, drop_target, dialogs, tmp_path, empty_trash):
    table, paths = music
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    drop_target.move = [str(paths[0]), str(paths[1])]
    drop_target.moved_to = str(elsewhere)
    drop_target.action = Qt.DropAction.MoveAction
    drag(qtbot, table, user, 1, 2)
    assert names(table) == ['03.mp3']
    assert sorted(p.name for p in elsewhere.iterdir()) == ['01.mp3', '02.mp3']
    assert paths[2].exists()
    assert not trashed_anything()
    assert dialogs.calls == []


def test_files_left_in_place_stay(mainwin, qtbot, user, music, drop_target, dialogs, tmp_path, empty_trash):
    table, paths = music
    before = stamps(paths[1:])
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    drop_target.move = [str(paths[0])]
    drop_target.moved_to = str(elsewhere)
    drop_target.action = Qt.DropAction.MoveAction
    drag(qtbot, table, user, 1, 2)
    assert names(table) == ['02.mp3', '03.mp3']
    assert paths[1].exists() and paths[2].exists()
    assert not trashed_anything()
    assert dialogs.calls == []
    untouched(before)


def test_moved_files_edits_leave_undo(mainwin, qtbot, user, music, drop_target, dialogs, tmp_path, empty_trash):
    table, paths = music
    elsewhere = tmp_path / 'elsewhere'
    elsewhere.mkdir()
    edit_title(qtbot, user, table, 'Edited')
    user.click_cell(user.cell(0, 'title'))
    drop_target.move = [str(paths[0])]
    drop_target.moved_to = str(elsewhere)
    drop_target.action = Qt.DropAction.MoveAction
    drag(qtbot, table, user, 0, 2)
    assert not user.action('&Undo').isEnabled()
    assert names(table) == ['02.mp3', '03.mp3']
    assert dialogs.calls == []


# menus.txt, Move Selected Down: "Dragging the selected files onto another
# row while holding Meta (the Windows key; Control on macOS) moves them
# there: dragged onto a row below them they land after it, onto a row above
# them they land before it."
@pytest.mark.parametrize(
    'start, end, expected',
    [
        (0, 2, ['02.mp3', '03.mp3', '01.mp3']),
        (2, 0, ['03.mp3', '01.mp3', '02.mp3']),
    ],
)
def test_meta_drag_reorders_rows(mainwin, qtbot, user, music, monkeypatch, start, end, expected):
    table, paths = music
    before = stamps(paths)
    viewport = table.viewport()

    class Drag(QDrag):
        def exec(self, *args):
            pos = table.visualRect(user.cell(end, 'title')).center()
            mime = self.mimeData()
            actions = Qt.DropAction.MoveAction
            for event in (
                Enter(pos, actions, mime, LEFT, Meta),
                Move(pos, actions, mime, LEFT, Meta),
                Drop(QPointF(pos), actions, mime, LEFT, Meta),
            ):
                event.table = table
                QApplication.sendEvent(viewport, event)
            return Qt.DropAction.MoveAction

    monkeypatch.setattr(tagmodel, 'QDrag', Drag)
    user.click_cell(user.cell(start, 'title'))
    drag(qtbot, table, user, start, end, Meta)
    assert names(table) == expected
    assert table.model().rowCount() == 3
    untouched(before)


def test_select_columns_window_has_a_title_over_the_main_window(mainwin, qtbot, user):
    # preferences.txt, Columns: "In this panel you can modify the columns
    # listed in the file-view." The header's Select Columns opens the same
    # list in a window; the docs don't name it. The maintainer's call: it is
    # titled after the command and opens over the main window, as
    # Preferences and Actions do.
    window = select_columns(mainwin, qtbot, user)
    assert {'parent': window.parent() is mainwin, 'title': window.windowTitle(), 'window': window.isWindow()} == {
        'parent': True,
        'title': 'Select Columns',
        'window': True,
    }
    user.click(window.okbuttons.cancelButton)
    qtbot.waitUntil(lambda: not window.isVisible())
