"""Covers changed in the Artwork window and not saved, when other files are
selected or the files leave the table (tut3.txt, Artwork): puddletag asks
whether to save them, in one question with text typed in the Tag Panel.
Each answer is checked in the files and in the window. Synthetic files and
images.
"""

import os

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QCheckBox, QMessageBox

from puddlestuff import confirmations
from puddlestuff.mainwin.tagpanel import FrameCombo
from tag_values import in_file
from test_artwork import (
    BACK,
    FRONT,
    add_cover,
    artwork,
    describe,
    drag_onto,
    file_urls,
    image,
    pick_type,
    right_click,
    shown_cover,
    stored,
)
from test_artwork import load as load
from test_filter_panel import enter_filter
from test_tag_panel import fill, shown

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Cancel = QMessageBox.StandardButton.Cancel
Discard = QMessageBox.StandardButton.Discard
Save = QMessageBox.StandardButton.Save
Yes = QMessageBox.StandardButton.Yes

COVER = 'Save the changes made in the Artwork window to this file?\n\n01.mp3'
TWO_FILES = 'Save the changes made in the Artwork window to 2 files?\n\n01.mp3\n02.mp3'
BOTH = 'Save the text typed in the Tag Panel and the changes made in the Artwork window to this file?\n\n01.mp3'
EDITED = dict(FRONT, description='Edited')
NEW = {'data': image('PNG', 30), 'description': '', 'imagetype': 3, 'mime': 'image/png'}
BEFORE = [[FRONT], [BACK], []]
SAVED = [[EDITED], [BACK], []]

ANSWERS = [
    pytest.param(Cancel, BEFORE, id='Cancel'),
    pytest.param(Discard, BEFORE, id='Discard'),
    pytest.param(Save, SAVED, id='Save'),
]


def questions(dialogs):
    return [args[2] for name, args, kwargs in dialogs.calls if name == 'QMessageBox.question']


def covers(paths):
    return [stored(path) for path in paths]


@pytest.fixture
def new_cover(tmp_path):
    path = tmp_path / 'new.png'
    path.write_bytes(NEW['data'])
    return path


@pytest.fixture
def edited(user, load, mainwin, qtbot):
    """Three MP3s: a front cover, a back cover, none. The first is selected,
    and its cover's description is changed in Artwork and not saved."""
    paths = load('mp3', [FRONT], [BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    describe(user, pic, 'Edited')
    user.activate()
    return pic, paths


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
def test_other_file_selected_asks(user, edited, qtbot, dialogs, answer, on_disk):
    # "Your changes stay in the window while the same files stay selected. If
    # you select other files first, puddletag asks whether to save them"
    # (tut3.txt, Artwork); #1160.
    pic, paths = edited
    dialogs.answer('QMessageBox.question', answer)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER])
    qtbot.waitUntil(lambda: covers(paths) == on_disk)

    if answer == Save:
        assert user.table.selectedRows == [1]
        assert shown_cover(pic) == ('3/3', 'Back')
        user.activate()
        user.click_menu('&Undo')
        qtbot.waitUntil(lambda: covers(paths) == BEFORE)
    elif answer == Discard:
        user.click_cell(user.cell(0, 'title'))
        assert shown_cover(pic) == ('3/3', 'Front')
        assert len(questions(dialogs)) == 1
    else:
        qtbot.waitUntil(lambda: user.table.selectedRows == [0])
        assert shown_cover(pic) == ('3/3', 'Edited')
        user.activate()
        user.click_menu('&Save')
        qtbot.waitUntil(lambda: covers(paths) == SAVED)
        assert len(questions(dialogs)) == 1


def add(user, qtbot, dialogs, pic, new_cover):
    add_cover(user, dialogs, pic, new_cover)


def blank(user, qtbot, dialogs, pic, new_cover):
    user.click(pic.prev)


def change(user, qtbot, dialogs, pic, new_cover):
    dialogs.answer('QFileDialog.getOpenFileName', (str(new_cover), ''))
    right_click(user, pic, '&Change cover')


def description(user, qtbot, dialogs, pic, new_cover):
    describe(user, pic, 'Edited')


def drop(user, qtbot, dialogs, pic, new_cover):
    assert drag_onto(pic.label, file_urls(new_cover))


def paste(user, qtbot, dialogs, pic, new_cover):
    right_click(user, pic, 'C&opy cover')
    right_click(user, pic, '&Paste cover')


def remove(user, qtbot, dialogs, pic, new_cover):
    right_click(user, pic, '&Remove cover')


def type_changed(user, qtbot, dialogs, pic, new_cover):
    pick_type(user, qtbot, pic, '[CB] Cover (back)')


@pytest.mark.parametrize(
    'make_change, expected',
    [
        pytest.param(add, [FRONT, BACK, NEW], id='add'),
        pytest.param(blank, [], id='blank'),
        pytest.param(change, [dict(FRONT, data=NEW['data']), BACK], id='change'),
        pytest.param(description, [EDITED, BACK], id='description'),
        pytest.param(drop, [FRONT, BACK, NEW], id='drop'),
        pytest.param(paste, [FRONT, BACK, dict(FRONT, description='')], id='paste'),
        pytest.param(remove, [BACK], id='remove'),
        pytest.param(type_changed, [dict(FRONT, imagetype=4), BACK], id='type'),
    ],
)
def test_every_kind_of_change_asks(user, load, mainwin, qtbot, dialogs, new_cover, make_change, expected):
    # "right click on the shown picture container to get a menu. With it you
    # can add/remove/edit artwork" and "Your changes stay in the window while
    # the same files stay selected. If you select other files first,
    # puddletag asks whether to save them" (tut3.txt, Artwork); #1160. FLAC
    # keeps the covers' order.
    paths = load('flac', [FRONT, BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    make_change(user, qtbot, dialogs, pic, new_cover)
    user.activate()
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER.replace('.mp3', '.flac')])
    qtbot.waitUntil(lambda: stored(paths[0]) == expected)
    assert stored(paths[1]) == []


def added_then_removed(user, qtbot, dialogs, pic, new_cover):
    add_cover(user, dialogs, pic, new_cover)
    right_click(user, pic, '&Remove cover')


def copied(user, qtbot, dialogs, pic, new_cover):
    right_click(user, pic, 'C&opy cover')


def description_typed_back(user, qtbot, dialogs, pic, new_cover):
    describe(user, pic, 'Edited')
    describe(user, pic, 'Front')


def keep_after_a_change(user, qtbot, dialogs, pic, new_cover):
    describe(user, pic, 'Edited')
    user.click(pic.prev)
    user.click(pic.prev)


def next_cover(user, qtbot, dialogs, pic, new_cover):
    user.click(pic.next)


def type_picked_back(user, qtbot, dialogs, pic, new_cover):
    pick_type(user, qtbot, pic, '[CB] Cover (back)')
    pick_type(user, qtbot, pic, '[CF] Cover (front)')


@pytest.mark.parametrize(
    'make_change',
    [
        pytest.param(added_then_removed, id='added then removed'),
        pytest.param(copied, id='copy only'),
        pytest.param(description_typed_back, id='description typed back'),
        pytest.param(keep_after_a_change, id='keep after a change'),
        pytest.param(next_cover, id='next cover'),
        pytest.param(type_picked_back, id='type picked back'),
    ],
)
def test_no_change_asks_nothing(user, load, mainwin, qtbot, dialogs, new_cover, make_change):
    # Synthetic (docs-silent): <keep> "will leave artwork unmodified for each
    # file" (tut3.txt, Artwork), so it and whatever puts the covers back as
    # they were isn't a change; #1160.
    paths = load('flac', [FRONT, BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    make_change(user, qtbot, dialogs, pic, new_cover)
    user.activate()
    user.click_cell(user.cell(1, 'title'))
    user.wait_until_idle()
    assert questions(dialogs) == []
    assert stored(paths[0]) == [FRONT, BACK]


def test_arrow_past_an_unreadable_cover_asks_nothing(user, load, mainwin, qtbot, dialogs):
    # Synthetic (docs-silent): the arrow takes a cover that can't be shown
    # out of the window's list, which isn't a change of the user's; #1160.
    broken = dict(FRONT, data=b'not an image', description='Broken')
    paths = load('mp3', [FRONT, broken, BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click(pic.next)
    user.click_cell(user.cell(1, 'title'))
    user.wait_until_idle()
    assert questions(dialogs) == []
    assert [cover['description'] for cover in stored(paths[0])] == ['Front', 'Broken', 'Back']


def test_browsing_asks_nothing(user, load, mainwin, qtbot, dialogs):
    # Synthetic (docs-silent): moving between files and between a file's
    # covers changes nothing, so there's nothing to ask; #1160.
    paths = load('mp3', [FRONT, BACK], [NEW], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    for row in (1, 2, 0):
        user.click_cell(user.cell(row, 'title'))
    user.click(pic.next)
    for row in (2, 1):
        user.click_cell(user.cell(row, 'title'))
    user.click_menu('Select &All')
    user.click_cell(user.cell(0, 'title'))
    user.wait_until_idle()
    assert dialogs.calls == []
    assert covers(paths) == [[FRONT, BACK], [NEW], []]


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
@pytest.mark.parametrize('how', ['click', 'exit'])
def test_text_and_cover_share_one_question(user, edited, qtbot, dialogs, mainwin, how, answer, on_disk):
    # "Your changes stay in the window while the same files stay selected. If
    # you select other files first, puddletag asks whether to save them [...]
    # Changes made in both share one question" (tut3.txt, Artwork); #1160.
    pic, paths = edited
    [panel] = mainwin.findChildren(FrameCombo)
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', answer)
    if how == 'click':
        user.click_cell(user.cell(1, 'title'))
    else:
        user.click_menu('&Exit')
    qtbot.waitUntil(lambda: questions(dialogs) == [BOTH])
    qtbot.waitUntil(lambda: covers(paths) == on_disk)
    qtbot.waitUntil(lambda: in_file(paths[0]).get('album') == (['Typed'] if answer == Save else ['Album']))

    if answer == Cancel:
        qtbot.waitUntil(lambda: user.table.selectedRows == [0])
        assert mainwin.isVisible()
        assert shown(panel)['album'] == 'Typed'
        assert shown_cover(pic) == ('3/3', 'Edited')


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
@pytest.mark.parametrize('command', ['&Exit', '&Open Folder', '&Refresh', 'Refresh &Selected', '&Unload Everything'])
def test_commands_that_take_the_files_out_ask(
    user, edited, qtbot, dialogs, mainwin, make_audio, tmp_path, command, answer, on_disk
):
    # "so do the commands that ask about text typed in the Tag Panel"
    # (tut3.txt, Artwork): "Open Folder, Refresh, Refresh Selected, Unload
    # Everything and Exit" (Tag Panel); #1160.
    pic, paths = edited
    make_audio('x.mp3', tmp_path / 'other', title='X')
    model = user.table.model()
    before = list(model.taginfo)
    dialogs.answer('QMessageBox.question', answer)
    if command == '&Open Folder':
        dialogs.answer('QFileDialog.getExistingDirectory', str(tmp_path / 'other'))
    user.click_menu(command)
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER])

    if command == '&Exit':
        assert mainwin.isVisible() == (answer == Cancel)
    elif answer == Cancel:
        user.wait_until_idle()
        assert len(model.taginfo) == 3 and all(a is b for a, b in zip(model.taginfo, before))
    else:
        expected = {'&Open Folder': ['x.mp3'], '&Unload Everything': []}.get(command, ['01.mp3', '02.mp3', '03.mp3'])
        names = lambda: [os.path.basename(audio.filepath) for audio in model.taginfo]
        qtbot.waitUntil(lambda: names() == expected and not any(a is b for a in model.taginfo for b in before))
    qtbot.waitUntil(lambda: covers(paths) == on_disk)
    assert questions(dialogs) == [COVER]
    if answer == Cancel and command != '&Exit':
        assert shown_cover(pic) == ('3/3', 'Edited')


def another_cell(user, mainwin, dialogs, tmp_path):
    user.click_cell(user.cell(2, 'artist'))


def cell_edited(user, mainwin, dialogs, tmp_path):
    user.double_click_cell(user.cell(2, 'artist'))
    user.press(Key.Key_A, Ctrl)
    user.type('Zed')
    user.press(Key.Key_Return)


def filter_shows_the_file(user, mainwin, dialogs, tmp_path):
    enter_filter(user, mainwin, 'title HAS 3')


def folder_added(user, mainwin, dialogs, tmp_path):
    dialogs.answer('QFileDialog.getExistingDirectory', str(tmp_path / 'other'))
    user.click_menu('&Add Folder')


def sorted_by_title(user, mainwin, dialogs, tmp_path):
    header = user.table.horizontalHeader()
    user.click(header.viewport(), QPoint(header.sectionViewportPosition(user.cell(0, 'title').column()) + 20, 5))


@pytest.mark.parametrize(
    'command',
    [
        pytest.param(another_cell, id='another cell of the row'),
        pytest.param(cell_edited, id='cell edited'),
        pytest.param(filter_shows_the_file, id='Filter shows the file'),
        pytest.param(folder_added, id='folder added'),
        pytest.param(sorted_by_title, id='sorted'),
    ],
)
def test_change_stays_while_the_same_files_are_selected(
    user, load, mainwin, qtbot, dialogs, make_audio, tmp_path, new_cover, command
):
    # "Your changes stay in the window while the same files stay selected"
    # (tut3.txt, Artwork); #1160. Docs-silent: which commands keep the files
    # selected. The last row is the one selected, so Enter after a cell edit
    # doesn't move on.
    paths = load('mp3', [FRONT], [BACK], [])
    make_audio('x.mp3', tmp_path / 'other', title='X')
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(2, 'title'))
    add_cover(user, dialogs, pic, new_cover)
    user.activate()
    emitted = []
    user.table.tagselectionchanged.connect(lambda *args: emitted.append(args))
    command(user, mainwin, dialogs, tmp_path)
    qtbot.waitUntil(lambda: bool(emitted))
    user.wait_until_idle()
    assert questions(dialogs) == []
    assert shown_cover(pic) == ('3/3', '')

    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: stored(paths[2]) == [NEW])


@pytest.mark.parametrize('answer, on_disk', ANSWERS)
def test_artwork_window_hidden(user, edited, qtbot, dialogs, answer, on_disk):
    # Synthetic (docs-silent), as for the Extended Tags window: changes made
    # in the Artwork window are asked about after it's closed too, and never
    # written to the files selected next; #1160.
    pic, paths = edited
    user.click_menu('Artwork')
    qtbot.waitUntil(lambda: not pic.isVisible())
    dialogs.answer('QMessageBox.question', answer)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER])
    qtbot.waitUntil(lambda: covers(paths) == on_disk)

    user.activate()
    user.click_menu('Artwork')
    qtbot.waitUntil(pic.isVisible)
    if answer == Cancel:
        qtbot.waitUntil(lambda: user.table.selectedRows == [0])
        assert shown_cover(pic) == ('3/3', 'Edited')
    else:
        assert shown_cover(pic) == ('3/3', 'Back')
    user.activate()
    user.click_menu('&Save')
    user.wait_until_idle()
    assert stored(paths[1]) == [BACK]
    if answer == Cancel:
        qtbot.waitUntil(lambda: covers(paths) == SAVED)


def test_filter_hiding_the_file_asks_without_cancel(user, edited, qtbot, dialogs, mainwin):
    # Synthetic (docs-silent): a file the Filter hides can't be selected
    # again, so the question has no Cancel; #1160.
    pic, paths = edited
    dialogs.answer('QMessageBox.question', Save)
    enter_filter(user, mainwin, 'title HAS 2')
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER])
    assert dialogs.calls[0][1][3] == Discard | Save
    qtbot.waitUntil(lambda: covers(paths) == SAVED)


def test_two_files(user, load, mainwin, qtbot, dialogs):
    # "If you select other files first, puddletag asks whether to save them"
    # (tut3.txt, Artwork); #1160. The question counts the files.
    paths = load('mp3', [FRONT], [FRONT], [BACK])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    describe(user, pic, 'Edited')
    user.activate()
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(2, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [TWO_FILES])
    qtbot.waitUntil(lambda: covers(paths[:2]) == [[EDITED], [EDITED]])
    user.activate()
    assert stored(paths[2]) == [BACK]


def test_blank_for_covers_that_differ(user, load, mainwin, qtbot, dialogs):
    # "If the picture should <blank> artwork will be removed upon saving"
    # (tut3.txt, Artwork); #1160. Several files whose covers differ show
    # <keep>, and the arrow to <blank> is a change.
    paths = load('mp3', [FRONT], [BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    assert pic.context == 'Cover Varies'
    user.click(pic.next)
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(2, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [TWO_FILES])
    qtbot.waitUntil(lambda: covers(paths[:2]) == [[], []])


def test_confirmation_turned_off(user, edited, qtbot, dialogs, monkeypatch):
    # "With Confirm when unsaved changes in the Tag Panel, Artwork or Extended
    # Tags would be lost off, text typed in the Tag Panel and changes made in
    # the Artwork and Extended Tags tool windows are thrown away without
    # asking" (preferences.txt, Confirmations); #1160.
    pic, paths = edited
    monkeypatch.setattr(
        confirmations, '_confirmations', {name: list(entry) for name, entry in confirmations._confirmations.items()}
    )
    window = user.open_preferences('Confirmations')
    [box] = [
        c
        for c in window.findChildren(QCheckBox)
        if c.text() == 'Confirm when unsaved changes in the Tag Panel, Artwork or Extended Tags would be lost.'
    ]
    assert box.isChecked()
    user.click(box)
    user.close_preferences(window)
    assert shown_cover(pic) == ('3/3', 'Edited')

    user.click_cell(user.cell(1, 'title'))
    user.wait_until_idle()
    user.click_cell(user.cell(0, 'title'))
    assert shown_cover(pic) == ('3/3', 'Front')
    assert dialogs.calls == []
    assert covers(paths) == BEFORE


@pytest.mark.parametrize(
    'command, question', [('Remove from &List', []), ('Move to &Trash', ['Move this file to the trash?\n\n01.mp3'])]
)
def test_files_removed_take_the_change_with_them(user, edited, qtbot, dialogs, command, question):
    # "Text typed for them in the Tag Panel and changes made in the Artwork
    # and Extended Tags tool windows, if not saved, are dropped too"
    # (menus.txt, Remove from List); Move to Trash asks only its own
    # question; #1160.
    pic, paths = edited
    if question:
        dialogs.answer('QMessageBox.question', Yes)
    user.click_menu(command)
    qtbot.waitUntil(lambda: user.table.model().rowCount() == 2)
    user.wait_until_idle()
    assert questions(dialogs) == question
    assert shown_cover(pic) == ('3/3', 'Back')
    if not question:
        assert covers(paths) == BEFORE


def test_preview_mode_turned_on_makes_a_preview(user, edited, qtbot, dialogs):
    # "Text typed in the Tag Panel and not saved becomes a preview when it's
    # enabled, and so does a cover changed in the Artwork window"
    # (menus.txt, Enable Preview Mode); #1160.
    pic, paths = edited
    user.press(Key.Key_P, Ctrl | Shift)
    taginfo = user.table.model().taginfo
    assert [sorted(audio.preview) for audio in taginfo] == [['__image'], [], []]

    user.click_cell(user.cell(1, 'title'))
    user.wait_until_idle()
    assert dialogs.calls == []
    assert covers(paths) == BEFORE


def test_change_made_in_preview_mode_asks(user, load, mainwin, qtbot, dialogs):
    # "A cover changed there while it's enabled becomes one when you Save"
    # (menus.txt, Enable Preview Mode), and "If you select other files first,
    # puddletag asks whether to save them" (tut3.txt, Artwork); #1160.
    paths = load('mp3', [FRONT], [BACK], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    user.click_cell(user.cell(0, 'title'))
    describe(user, pic, 'Edited')
    user.activate()
    dialogs.answer('QMessageBox.question', Save)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: questions(dialogs) == [COVER])
    taginfo = user.table.model().taginfo
    qtbot.waitUntil(lambda: '__image' in taginfo[0].preview)
    assert taginfo[0].preview['__image'][0]['description'] == 'Edited'
    assert covers(paths) == BEFORE


@pytest.mark.parametrize('make_change', [pytest.param(remove, id='Remove cover'), pytest.param(blank, id='blank')])
def test_cover_removed_after_a_file_without_one(user, load, mainwin, qtbot, dialogs, new_cover, make_change):
    # "right click on the shown picture container to get a menu. With it you
    # can add/remove/edit artwork" and "If the picture should <blank> artwork
    # will be removed upon saving" (tut3.txt, Artwork); #1160. Synthetic: the
    # file selected before has no cover.
    paths = load('mp3', [], [FRONT])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'))
    make_change(user, qtbot, dialogs, pic, new_cover)
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: stored(paths[1]) == [])


def test_same_cover_for_two_files_in_preview_mode(user, load, mainwin, qtbot, dialogs, new_cover):
    # "Be aware if previews have been enabled [...] then nothing will get
    # written. Only the preview will get updated." (menus.txt, Save); #1160.
    # Synthetic: the same cover added to two files in turn.
    load('mp3', [], [])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    for row in (0, 1):
        user.click_cell(user.cell(row, 'title'))
        add_cover(user, dialogs, pic, new_cover)
        user.activate()
        user.click_menu('&Save')
        user.activate()
    taginfo = user.table.model().taginfo
    qtbot.waitUntil(lambda: all('__image' in audio.preview for audio in taginfo))


def test_unchanged_cover_isnt_saved(user, load, mainwin, qtbot, dialogs):
    # Synthetic (docs-silent): saving an album in Preview Mode previews the
    # album and nothing else; #1160.
    load('mp3', [FRONT], [BACK], [])
    artwork(user, mainwin, qtbot)
    [panel] = mainwin.findChildren(FrameCombo)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'))
    fill(user, panel, 'album', 'Typed')
    user.activate()
    user.click_menu('&Save')
    taginfo = user.table.model().taginfo
    qtbot.waitUntil(lambda: 'album' in taginfo[1].preview)
    assert [sorted(audio.preview) for audio in taginfo] == [[], ['album'], []]


def test_cover_added_then_removed_leaves_covers_that_differ(user, load, mainwin, qtbot, dialogs, new_cover):
    # "<keep> will leave artwork unmodified for each file" (tut3.txt,
    # Artwork); #1160. Adding a cover to files whose covers differ and
    # removing it again is back to <keep>, not <blank>.
    paths = load('mp3', [FRONT], [BACK])
    pic = artwork(user, mainwin, qtbot)
    [panel] = mainwin.findChildren(FrameCombo)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    add_cover(user, dialogs, pic, new_cover)
    right_click(user, pic, '&Remove cover')
    assert pic.currentImage == 0

    fill(user, panel, 'album', 'Typed')
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: all(in_file(path).get('album') == ['Typed'] for path in paths))
    assert covers(paths) == [[FRONT], [BACK]]
