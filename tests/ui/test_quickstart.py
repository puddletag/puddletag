"""The Quick start page (quickstart.txt), followed step by step as a user
follows it: the menu items and keys it names, on a synthetic album of
three MP3s."""
import pytest
from PyQt6.QtCore import Qt

from puddlestuff import audioinfo
from puddlestuff.mainwin.patterncombo import PatternCombo
from puddlestuff.mainwin.tagpanel import FrameCombo
from test_editing import open_editor
from test_file_menu import GET_DIRECTORY
from test_folder_renames import set_pattern
from test_table import titles

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier

# tut1.txt's album, The Silent Frames' Nothing to Hear, its files named
# by track. The second title is wrong, for the page's "Fix a tag".
# Synthetic.
TITLES = ['Opening Hush', 'Zero', 'Room Tone']


@pytest.fixture
def album(make_audio, tmp_path):
    folder = tmp_path / 'Nothing to Hear'
    paths = [make_audio(f'track{i}.mp3', folder, artist='The Silent Frames', title=title,
                        tracknumber=str(i))
             for i, title in enumerate(TITLES, 1)]
    return folder, paths


@pytest.fixture
def opened_album(mainwin, qtbot, user, dialogs, album):
    """The page's first step, with Ctrl+O; the File-View has the focus."""
    folder, paths = album
    table = mainwin._table
    user.activate()
    table.setFocus()
    dialogs.answer(GET_DIRECTORY, str(folder))
    user.press(Key.Key_O, Ctrl)
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    user.activate()
    table.setFocus()
    return table, folder, paths


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


def names(folder):
    """The MP3s directly in the folder."""
    return sorted(path.name for path in folder.glob('*.mp3'))


def paths_in_table(table):
    return [audio.filepath for audio in table.model().taginfo]


UNDO = {
    'Ctrl+Z': lambda user: user.press(Key.Key_Z, Ctrl),
    'Edit menu': lambda user: user.click_menu('&Undo'),
}

OPEN = {
    'Ctrl+O': lambda user: user.press(Key.Key_O, Ctrl),
    'File menu': lambda user: user.click_menu('&Open Folder'),
}

SAVE = {
    'Ctrl+S': lambda user: user.press(Key.Key_S, Ctrl),
    'File menu': lambda user: user.click_menu('&Save'),
}

TAG_TO_FILE = {
    'Convert menu': lambda user: user.click_menu('&Tag->File'),
    'Ctrl+F': lambda user: user.press(Key.Key_F, Ctrl),
    'toolbar': lambda user: user.click_toolbar('&Tag->File'),
}


RENAMED = ['01 - Opening Hush.mp3', '02 - Zero.mp3', '03 - Room Tone.mp3']


def edit_second_title(user, qtbot, table, paths):
    """The page's edit: double-click, type, Enter, then Esc on the cell
    that opens below."""
    index = user.cell(1, 'title')
    user.double_click_cell(index)
    open_editor(table, index).selectAll()
    user.type('Zero Crossing')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: in_file(paths[1]).get('title') == ['Zero Crossing'])
    open_editor(table, user.cell(2, 'title'))
    user.press(Key.Key_Escape)


def select_all(user, table):
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    assert table.selectedRows == [0, 1, 2]


def rename_all(user, qtbot, table, folder):
    """Select every file, type the page's pattern and run Tag->File with Ctrl+F."""
    select_all(user, table)
    set_pattern(user, '$num(%track%,2) - %title%')
    user.press(Key.Key_F, Ctrl)
    qtbot.waitUntil(lambda: names(folder) == RENAMED)
    user.activate()


@pytest.mark.parametrize('open_folder', OPEN.values(), ids=OPEN.keys())
def test_open_folder_lists_the_album(mainwin, qtbot, user, dialogs, album, make_audio, open_folder):
    # "Choose **File->Open Folder** (Ctrl+O) and pick the folder that holds
    # your album. Each audio file in it gets a row in the big table, the
    # File-View, with its tags in the columns: Artist, Title, Album, Track
    # and more. The folders inside it are read too, unless you turn off
    # Subfolders in the preferences." Synthetic album.
    folder, paths = album
    bonus = make_audio('bonus.mp3', folder / 'Bonus', artist='The Silent Frames', title='Bonus')
    table = mainwin._table
    user.activate()
    table.setFocus()
    dialogs.answer(GET_DIRECTORY, str(folder))
    open_folder(user)
    qtbot.waitUntil(lambda: table.model().rowCount() == 4)
    assert sorted(paths_in_table(table)) == sorted(str(path) for path in [*paths, bonus])
    assert titles(table)[1:5] == ['Artist', 'Title', 'Album', 'Track']
    row = paths_in_table(table).index(str(paths[0]))
    assert table.model().data(user.cell(row, 'title')) == 'Opening Hush'
    assert in_file(paths[0])['title'] == ['Opening Hush']


def test_edit_a_cell_writes_the_file(opened_album, qtbot, user):
    # "Double-click a cell, type the new text and press Enter: puddletag
    # writes it to the file straight away. It then opens the cell below, so
    # you can go on down the column: press Esc to stop." Synthetic album.
    table, folder, paths = opened_album
    edit_second_title(user, qtbot, table, paths)
    expected = ['Opening Hush', 'Zero Crossing', 'Room Tone']
    assert [in_file(path)['title'] for path in paths] == [[title] for title in expected]
    assert [tags['title'] for tags in in_table(table)] == [[title] for title in expected]
    assert table.indexWidget(user.cell(2, 'title')) is None


@pytest.mark.parametrize('undo', UNDO.values(), ids=UNDO.keys())
def test_undo_takes_an_edit_back(opened_album, qtbot, user, undo):
    # "**Edit->Undo** (Ctrl+Z) takes the change back." Synthetic album.
    table, folder, paths = opened_album
    edit_second_title(user, qtbot, table, paths)
    # Ctrl+Z in a text box undoes typing instead.
    table.setFocus()
    undo(user)
    qtbot.waitUntil(lambda: in_file(paths[1]).get('title') == ['Zero'])
    assert in_table(table)[1]['title'] == ['Zero']


@pytest.mark.parametrize('save', SAVE.values(), ids=SAVE.keys())
def test_tag_panel_gives_every_file_the_album(mainwin, opened_album, qtbot, user, save):
    # "Choose **Edit->Select All** (Ctrl+A) to select every file. The Tag
    # Panel on the left shows the values the selected files share, and
    # **<keep>** where they differ. Type the album's name in its **Album**
    # box and choose **File->Save** (Ctrl+S): each selected file gets it. A
    # box left at **<keep>** leaves each file's own value as it is."
    # Synthetic album.
    table, folder, paths = opened_album
    select_all(user, table)
    [panel] = mainwin.findChildren(FrameCombo)
    assert panel.combos['artist'].currentText() == 'The Silent Frames'
    assert panel.combos['title'].currentText() == '<keep>'
    user.click(panel.combos['album'].lineEdit())
    user.press(Key.Key_A, Ctrl)
    user.type('Nothing to Hear')
    save(user)
    qtbot.waitUntil(lambda: all(in_file(path).get('album') == ['Nothing to Hear'] for path in paths))
    user.activate()
    expected = [{'album': ['Nothing to Hear'], 'artist': ['The Silent Frames'], 'title': [title],
                 'track': [str(number)]}
                for number, title in enumerate(TITLES, 1)]
    assert [in_file(path) for path in paths] == expected
    assert in_table(table) == expected


@pytest.mark.parametrize('tag_to_file', TAG_TO_FILE.values(), ids=TAG_TO_FILE.keys())
def test_tag_to_file_renames_the_album(opened_album, qtbot, user, tag_to_file):
    # "With every file still selected, click in the Pattern Combo (1 in the
    # picture), or press F8, and type **$num(%track%,2) - %title%**. Then
    # choose **Tag->File** from the **Convert** menu (Ctrl+F, or the button
    # marked 3). Each file is renamed from its own tags: the album's third
    # track, *Room Tone*, becomes *03 - Room Tone.mp3*." and "puddletag adds
    # the extension itself." Synthetic album.
    table, folder, paths = opened_album
    select_all(user, table)
    set_pattern(user, '$num(%track%,2) - %title%')
    tag_to_file(user)
    qtbot.waitUntil(lambda: names(folder) == RENAMED)
    user.activate()
    assert [audio['__filename'] for audio in table.model().taginfo] == RENAMED
    assert [in_file(folder / name)['title'] for name in RENAMED] == [[title] for title in TITLES]
    assert [tags['title'] for tags in in_table(table)] == [[title] for title in TITLES]


@pytest.mark.parametrize('undo', UNDO.values(), ids=UNDO.keys())
def test_undo_gives_the_old_names_back(opened_album, qtbot, user, undo):
    # "**Edit->Undo** (Ctrl+Z) gives the files back their old names."
    # Synthetic album.
    table, folder, paths = opened_album
    rename_all(user, qtbot, table, folder)
    undo(user)
    qtbot.waitUntil(lambda: names(folder) == ['track1.mp3', 'track2.mp3', 'track3.mp3'])
    assert paths_in_table(table) == [str(path) for path in paths]
    assert not user.action('&Undo').isEnabled()


def test_delete_keeps_only_what_was_typed(mainwin, opened_album, user):
    # "As you type, the Pattern Combo fills in the first saved pattern that
    # starts the same way: press Delete to keep only what you typed."
    # Synthetic album.
    table, folder, paths = opened_album
    before = [in_file(path) for path in paths]
    combo = mainwin.findChild(PatternCombo)
    saved = [combo.itemText(i) for i in range(combo.count())]
    typed = '%artist% - %album%'
    user.press(Key.Key_F8)
    user.type(typed)
    first = next(pattern for pattern in saved if pattern.startswith(typed))
    assert first != typed
    assert combo.currentText() == first
    user.press(Key.Key_Delete)
    assert combo.currentText() == typed
    assert [in_file(path) for path in paths] == before
