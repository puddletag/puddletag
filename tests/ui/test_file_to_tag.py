"""File→Tag (menus.txt: "Convert the selected files to tags using the
pattern in the Pattern Combo"), run as a user runs it: the toolbar button,
the Convert menu and Ctrl+T. Each result is checked in the files and in
the table. The matching rules themselves are in
tests/unit/test_filename_patterns.py. Synthetic files, without tags.
"""

import mutagen.id3
import pytest
from PyQt6.QtCore import Qt

from puddlestuff import audioinfo

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier

# tut1.txt's album, its first file named as in the tutorial. Synthetic
# titles for the others.
TITLES = ['Opening Hush', 'Zero Crossing', 'Room Tone']
NAMES = [f'The Silent Frames - 0{i} - {title}.mp3' for i, title in enumerate(TITLES, 1)]


def load(mainwin, qtbot, user, paths):
    mainwin.openDir(str(paths[0].parent), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == len(paths))
    user.activate()
    table.setFocus()
    return table


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    paths = [make_audio(name, tmp_path / 'The Silent Frames - Nothing to Hear') for name in NAMES]
    return load(mainwin, qtbot, user, paths), paths


def in_file(path, *fields):
    tag = audioinfo.Tag(str(path))
    return [tag.get(field) for field in fields]


def set_pattern(user, pattern):
    """F8 goes to the Pattern Combo, its text selected, and back
    (tut3.txt: "Pressing F8 switches focus between it and the
    file-view")."""
    user.press(Key.Key_F8)
    user.type(pattern)
    user.press(Key.Key_F8)


FILE_TO_TAG = {
    'toolbar': lambda user: user.click_toolbar('&File->Tag'),
    'Convert menu': lambda user: user.click_menu('&File->Tag'),
    'Ctrl+T': lambda user: user.press(Key.Key_T, Ctrl),
}


@pytest.mark.parametrize('file_to_tag', FILE_TO_TAG.values(), ids=FILE_TO_TAG.keys())
def test_tutorial(user, loaded, qtbot, file_to_tag):
    # tut1.txt: "After typing %artist% - %track% - %title% into the Pattern
    # Combo and using File->Tag from the Convert menu", on the first file,
    # then "Just by pressing Ctrl-A to select everything and using
    # File->Tag again".
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - %track% - %title%')
    file_to_tag(user)
    qtbot.waitUntil(lambda: in_file(paths[0], 'title') == [['Opening Hush']])
    assert in_file(paths[0], 'artist', 'track') == [['The Silent Frames'], ['01']]
    assert in_file(paths[1], 'title') == [None]
    user.press(Key.Key_A, Ctrl)
    file_to_tag(user)
    qtbot.waitUntil(lambda: in_file(paths[2], 'title') == [['Room Tone']])
    user.activate()
    assert [in_file(p, 'artist', 'track', 'title') for p in paths] == [
        [['The Silent Frames'], [f'0{i}'], [title]] for i, title in enumerate(TITLES, 1)
    ]
    assert [audio['title'] for audio in table.model().taginfo] == [[title] for title in TITLES]


def test_folder_names(user, mainwin, make_audio, tmp_path, qtbot):
    # menus.txt: "For a file with path '/home/cpuddle/Music/Justin Bieber -
    # Dunno/01 - Kinda Terrible.mp3' you could use a pattern like
    # '%artist% - %album%/%track% - %title%' to retrieve the following tag,
    # artist=Justin Bieber, album=Dunno, track=01, title=Kinda Terrible."
    path = make_audio('01 - Kinda Terrible.mp3', tmp_path / 'Music' / 'Justin Bieber - Dunno')
    load(mainwin, qtbot, user, [path])
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - %album%/%track% - %title%')
    user.press(Key.Key_T, Ctrl)
    qtbot.waitUntil(lambda: in_file(path, 'title') == [['Kinda Terrible']])
    assert in_file(path, 'artist', 'album', 'track') == [['Justin Bieber'], ['Dunno'], ['01']]


def test_mpg_video(user, mainwin, make_audio, tmp_path, qtbot):
    # #213: "mpg video filename>tag for artist + title" failed while saving,
    # where the first tag is put in front of the video. The video itself
    # stays as it was. Synthetic video and name. The report's OverflowError
    # points to a file over 2 GB, too large for a test.
    path = make_audio('Mozart - The Magic Flute.mpg', tmp_path / 'films')
    video = path.read_bytes()
    table = load(mainwin, qtbot, user, [path])
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - %title%')
    user.click_toolbar('&File->Tag')
    qtbot.waitUntil(user.action('&Undo').isEnabled)
    tags = mutagen.id3.ID3(path)
    assert {key: tags[key].text for key in tags} == {'TIT2': ['The Magic Flute'], 'TPE1': ['Mozart']}
    audio = table.model().taginfo[0]
    assert (audio['artist'], audio['title']) == (['Mozart'], ['The Magic Flute'])
    assert path.read_bytes().count(video) == 1


def test_name_the_pattern_does_not_match(user, mainwin, make_audio, tmp_path, qtbot):
    # menus.txt: "A file whose name the pattern doesn't match is left as it
    # is"; the other selected files are written.
    paths = [
        make_audio('Artist - Title.mp3', tmp_path / 'music'),
        make_audio('track01.mp3', tmp_path / 'music', title='Kept'),
    ]
    table = load(mainwin, qtbot, user, paths)
    user.press(Key.Key_A, Ctrl)
    set_pattern(user, '%artist% - %title%')
    user.press(Key.Key_T, Ctrl)
    qtbot.waitUntil(lambda: in_file(paths[0], 'title') == [['Title']])
    user.activate()
    assert in_file(paths[1], 'artist', 'title') == [None, ['Kept']]
    assert table.model().taginfo[1].get('title') == ['Kept']


def test_unmatched_folder_leaves_the_file_as_it_is(user, mainwin, make_audio, tmp_path, qtbot):
    # menus.txt: "A file whose name the pattern doesn't match is left as it
    # is." The folders are discussion 985's; synthetic files.
    first = make_audio('01 - Song.mp3', tmp_path / 'music' / '_acoustic', genre='Pop', title='Old')
    second = make_audio('02 - Tune.mp3', tmp_path / 'music' / 'misc', genre='Pop', title='Old')
    table = mainwin._table
    mainwin.openDir(str(first.parent), False)
    qtbot.waitUntil(lambda: table.model().rowCount() == 1)
    mainwin.openDir(str(second.parent), True)
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    user.activate()
    table.setFocus()
    user.press(Key.Key_A, Ctrl)
    set_pattern(user, '/_%genre%/%title%')
    user.press(Key.Key_T, Ctrl)
    qtbot.waitUntil(lambda: in_file(first, 'title') == [['01 - Song']])
    user.activate()
    assert in_file(first, 'genre') == [['acoustic']]
    assert in_file(second, 'genre', 'title') == [['Pop'], ['Old']]
    assert [audio['title'] for audio in table.model().taginfo] == [['01 - Song'], ['Old']]
