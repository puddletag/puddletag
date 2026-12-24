"""Tag→File (menus.txt: "Uses the pattern in the Pattern Combo to carry out
the Tag to File function"), run as a user runs it: the toolbar button, the
Convert menu and Ctrl+F. Each rename is checked on disk and in the table.
The pattern rules themselves are in tests/unit/test_filename_patterns.py.
Synthetic files.
"""

import os
import shutil
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

# tut1.txt's album: The Silent Frames, track numbers with a leading
# zero. Synthetic titles.
TITLES = ['Opening Hush', 'Zero Crossing', 'Room Tone']


def load(mainwin, qtbot, user, paths):
    mainwin.openDir(str(paths[0].parent), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == len(paths))
    user.activate()
    table.setFocus()
    return table


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'The Silent Frames - Nothing to Hear'
    paths = [
        make_audio(
            f'The Silent Frames - 0{i} - {title}.mp3',
            music,
            artist='The Silent Frames',
            tracknumber=f'0{i}',
            title=title,
        )
        for i, title in enumerate(TITLES, 1)
    ]
    return load(mainwin, qtbot, user, paths), paths


def set_pattern(user, pattern):
    """F8 goes to the Pattern Combo, its text selected, and back
    (tut3.txt: "Pressing F8 switches focus between it and the
    file-view")."""
    user.press(Key.Key_F8)
    user.type(pattern)
    user.press(Key.Key_F8)


def select_all_rows(user, rows):
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(rows - 1, 'title'), Shift)


def renamed(user, qtbot, folder, names):
    """Several files are renamed in a thread, behind a progress window."""
    qtbot.waitUntil(lambda: sorted(os.listdir(folder)) == sorted(names))
    user.activate()


TAG_TO_FILE = {
    'toolbar': lambda user: user.click_toolbar('&Tag->File'),
    'Convert menu': lambda user: user.click_menu('&Tag->File'),
    'Ctrl+F': lambda user: user.press(Key.Key_F, Ctrl),
}


@pytest.mark.parametrize('tag_to_file', TAG_TO_FILE.values(), ids=TAG_TO_FILE.keys())
def test_tutorial_renames(user, loaded, qtbot, tag_to_file):
    # tut1.txt: "some people like their filenames in a %track% - %title%
    # format. This can be done by entering it in the pattern combo and
    # using Tag-File", then "I don't want any [leading zeroes] so I'll use
    # $num(%track%, 1) and rename the files again using Tag->File."
    table, paths = loaded
    folder = paths[0].parent
    select_all_rows(user, 3)
    set_pattern(user, '%track% - %title%')
    tag_to_file(user)
    first = [f'0{i} - {title}.mp3' for i, title in enumerate(TITLES, 1)]
    renamed(user, qtbot, folder, first)
    assert [audio.filepath for audio in table.model().taginfo] == [str(folder / name) for name in first]
    set_pattern(user, '$num(%track%, 1) - %title%')
    tag_to_file(user)
    second = [f'{i} - {title}.mp3' for i, title in enumerate(TITLES, 1)]
    renamed(user, qtbot, folder, second)
    assert [audio.filepath for audio in table.model().taginfo] == [str(folder / name) for name in second]


def test_non_ascii_names(user, mainwin, make_audio, tmp_path, qtbot):
    # #131: renaming with accented letters in the tags froze; #398: no
    # name with a Λ. Synthetic tags.
    path = make_audio('song.mp3', tmp_path / 'music', artist='Café Λ', title='Ünïcode 藏經')
    table = load(mainwin, qtbot, user, [path])
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - %title%')
    user.press(Key.Key_F, Ctrl)
    qtbot.waitUntil(lambda: os.listdir(path.parent) == ['Café Λ - Ünïcode 藏經.mp3'])
    assert table.model().taginfo[0].filepath == str(path.parent / 'Café Λ - Ünïcode 藏經.mp3')


@pytest.mark.skipif(os.geteuid() == 0, reason='root can rename in a read-only folder')
def test_read_only_folder(user, loaded, qtbot, dialogs, listed):
    # A file Tag->File can't rename is reported, with the question whether
    # to go on with the others (the last one is only listed), and it keeps
    # its name, on disk and in the table.
    table, paths = loaded
    folder = paths[0].parent
    names = sorted(os.listdir(folder))
    dialogs.answer('QMessageBox.exec', *[QMessageBox.StandardButton.Yes] * 2)
    os.chmod(folder, 0o555)
    try:
        select_all_rows(user, 3)
        set_pattern(user, '%track% - %title%')
        user.press(Key.Key_F, Ctrl)
        qtbot.waitUntil(lambda: len(listed()) == 3)
    finally:
        os.chmod(folder, 0o755)
    questions = [args[0].text() for name, args, kwargs in dialogs.calls]
    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.exec'] * 2
    assert len(questions) == 2
    assert all('Permission denied' in m and 'Do you want to continue?' in m for m in questions)
    for (level, text), path in zip(listed(), paths):
        assert level == 'ERROR'
        assert text.startswith(f"Couldn't rename {path} to ") and text.endswith(': Permission denied')
    assert sorted(os.listdir(folder)) == names
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can create folders in a read-only folder')
def test_folder_that_cannot_be_created(mainwin, make_audio, tmp_path, qtbot, user, dialogs, listed):
    # function.txt, Tag to filename: "Intermediate directories will be
    # created if they don't exist." When one can't be, the error says which,
    # and nothing is moved.
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music / 'unsorted', album='Fans like it', title='t')
    table = load(mainwin, qtbot, user, [path])
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%album%/%title%')
    os.chmod(music, 0o555)
    try:
        user.press(Key.Key_F, Ctrl)
        qtbot.waitUntil(lambda: len(listed()) == 1)
    finally:
        os.chmod(music, 0o755)
    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't rename {path} to ")
    assert "Couldn't create intermediate directory: " + str(music / 'Fans like it') in text
    assert dialogs.calls == []
    assert os.listdir(music) == ['unsorted']
    assert os.listdir(path.parent) == ['01.mp3']
    assert table.model().taginfo[0].filepath == str(path)


@pytest.mark.skipif(os.geteuid() == 0, reason='root can rename in a read-only folder')
def test_move_out_of_a_read_only_folder_leaves_no_copy(mainwin, make_audio, tmp_path, qtbot, user, dialogs, listed):
    # The docs are silent; a move that fails must not leave the file in
    # both places. The destination folder is writable, the source's isn't.
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music, album='Fans like it', title='t')
    table = load(mainwin, qtbot, user, [path])
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%album%/%title%')
    os.chmod(music, 0o555)
    try:
        user.press(Key.Key_F, Ctrl)
        qtbot.waitUntil(lambda: len(listed()) == 1)
    finally:
        os.chmod(music, 0o755)
    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't rename {path} to ") and text.endswith('Permission denied')
    assert dialogs.calls == []
    assert path.exists()
    assert not (tmp_path / 'Fans like it' / 't.mp3').exists()
    assert table.model().taginfo[0].filepath == str(path)


def test_tag_to_file_with_a_syntax_error(user, loaded, mainwin, dialogs, qtbot, listed):
    # A pattern's syntax error is listed as a warning and no file is renamed.
    # Synthetic pattern, missing its closing bracket.
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '$upper(abc')
    user.click_toolbar('&Tag->File')
    qtbot.waitUntil(lambda: listed() == [('WARNING', 'SYNTAX ERROR in $upper: No closing bracket found.')])
    assert dialogs.calls == []
    assert all(p.exists() for p in paths)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]


def test_tag_to_file_with_an_unknown_encoding(user, mainwin, make_audio, tmp_path, dialogs, qtbot, listed):
    # function.txt, Convert from non-standard encoding: "If your files were
    # written using non-standard encoding (eg cp1251 on Windows) you can use
    # this Function to fix 'em." Silent on an encoding that doesn't exist: the
    # message is the maintainer's choice. Synthetic pattern and titles, the
    # first beyond Latin-1.
    paths = [
        make_audio(name, tmp_path / 'music', title=title)
        for name, title in [('1.mp3', 'Группа крови'), ('2.mp3', 'Song')]
    ]
    table = load(mainwin, qtbot, user, paths)
    select_all_rows(user, 2)
    set_pattern(user, '$enconvert(%title%,cp-1251)')
    message = 'SYNTAX ERROR in $enconvert: Unknown encoding: "cp-1251"'
    assert user.action('&Tag->File').statusTip() == f'<b>{message}</b>'
    user.press(Key.Key_F, Ctrl)
    qtbot.waitUntil(lambda: listed() == [('WARNING', message)])
    user.activate()
    assert dialogs.calls == []
    assert all(p.exists() for p in paths)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]


def test_rename_to_another_filesystem(user, loaded, qtbot):
    # #252 reports "link between devices" when Tag->File moves a file to
    # another filesystem. function.txt: "Files can also be moved, by
    # specifying '/' as a directory delimiter." Synthetic folder in
    # /dev/shm, another device than tmp_path in the CI container.
    table, paths = loaded
    target = Path('/dev/shm') / f'puddletag-{os.getpid()}'
    if not os.path.isdir('/dev/shm') or os.stat('/dev/shm').st_dev == os.stat(paths[0].parent).st_dev:
        pytest.skip('/dev/shm is on the same device as the test folder')
    try:
        user.click_cell(user.cell(0, 'title'))
        set_pattern(user, f'{target}/%title%')
        user.press(Key.Key_F, Ctrl)
        moved = target / 'Opening Hush.mp3'
        qtbot.waitUntil(moved.exists)
        assert not paths[0].exists()
        assert table.model().taginfo[0].filepath == str(moved)
        assert table.model().data(user.cell(0, '__filename')) == moved.name
    finally:
        shutil.rmtree(target, ignore_errors=True)
