"""Move to Trash (menus.txt: "Moves the selected files to the trash, from where
your file manager can restore them"), run as a user runs it: File→Move to
Trash, the right-click menu and Del. Each move is checked in the table, in
the folder and in the trash. Synthetic files.
"""
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from PyQt6.QtCore import Qt, QTranslator
from PyQt6.QtWidgets import QApplication, QCheckBox, QMessageBox

from puddlestuff import audioinfo, confirmations, constants, steps

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Yes = QMessageBox.StandardButton.Yes
No = QMessageBox.StandardButton.No
YesToAll = QMessageBox.StandardButton.YesToAll
QUESTION = ('puddletag', 'Move this file to the trash?\n\n02.mp3')
TRASH = Path(os.environ['XDG_DATA_HOME'], 'Trash')


@pytest.fixture(autouse=True)
def empty_trash():
    """The sandbox's trash outlives each test's profile."""
    shutil.rmtree(TRASH, ignore_errors=True)
    yield
    shutil.rmtree(TRASH, ignore_errors=True)


def trashed(path):
    """The copies of path in the trash, found by the .trashinfo that names
    it (make_audio's names need no percent-encoding). A failed move can
    leave its .trashinfo behind without a copy."""
    copies = [TRASH / 'files' / info.name.removesuffix('.trashinfo')
              for info in (TRASH / 'info').glob('*.trashinfo')
              if f'Path={path}\n' in info.read_text()]
    return [copy for copy in copies if copy.exists()]


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, artist=f'Artist {i}', title=f'Title {i}')
             for i in (1, 2, 3)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 3)
    assert [audio.filepath for audio in table.model().taginfo] == [str(p) for p in paths]
    user.activate()
    table.setFocus()
    return table, paths


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def loaded_paths(table):
    return [audio.filepath for audio in table.model().taginfo]


def questions(dialogs):
    """The Move to Trash question's title and text, each time it was asked."""
    return [args[1:] for name, args, kwargs in dialogs.calls if name == 'QMessageBox.question']


def shown(user, row, field):
    """A cell's text and how it's shown: bold, italic or plain."""
    model = user.table.model()
    index = user.cell(row, field)
    font = model.data(index, Qt.ItemDataRole.FontRole)
    return model.data(index), 'bold' if font.bold() else 'italic' if font.italic() else 'plain'


def edit(user, qtbot, row, field, text):
    """Types text into the row's cell."""
    user.double_click_cell(user.cell(row, field))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: shown(user, row, field)[0] == text)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


# Each way the window offers Move to Trash; its other cases press Del.
TRASH_WAYS = {
    'Del': lambda user, index: user.press(Key.Key_Delete),
    'File menu': lambda user, index: user.click_menu('Move to &Trash'),
    'right-click menu': lambda user, index: user.right_click_cell(index, 'Move to &Trash'),
}


@pytest.mark.parametrize('trash', TRASH_WAYS.values(), ids=TRASH_WAYS.keys())
def test_trash_answered_yes(mainwin, user, loaded, qtbot, dialogs, trash):
    # Moves the selected files to the trash, from where your file manager can
    # restore them. puddletag asks first, saying how many files and naming the
    # first five.
    table, paths = loaded
    index = user.cell(1, 'title')
    user.click_cell(index)
    dialogs.answer('QMessageBox.question', Yes)
    trash(user, index)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert questions(dialogs) == [QUESTION]
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]
    assert paths[0].exists() and paths[2].exists()
    [in_trash] = trashed(paths[1])
    assert in_file(in_trash)['title'] == ['Title 2']


def test_trash_answered_no(mainwin, user, loaded, qtbot, dialogs):
    # preferences.txt: Confirmations "let you know that you're about to do
    # something that can't be reversed": answered No, nothing is moved.
    # puddletag asks first, saying how many files and naming the first five.
    table, paths = loaded
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', No)
    user.press(Key.Key_Delete)
    assert questions(dialogs) == [QUESTION]
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]
    assert all(trashed(p) == [] for p in paths)


def test_trash_several_files(mainwin, user, loaded, qtbot, dialogs):
    # Moves the selected files to the trash, from where your file manager can
    # restore them. puddletag asks first, saying how many files and naming the
    # first five.
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not any(p.exists() for p in paths) and table.model().rowCount() == 0)
    user.activate()  # the progress window took the activation when it closed
    assert questions(dialogs) == [('puddletag', 'Move 3 files to the trash?\n\n01.mp3\n02.mp3\n03.mp3')]
    assert table.model().taginfo == []
    assert not user.action('Move to &Trash').isEnabled()
    in_trash = [trashed(p) for p in paths]
    assert all(len(found) == 1 for found in in_trash)
    assert [in_file(found[0])['title'] for found in in_trash] == [['Title 1'], ['Title 2'], ['Title 3']]


def test_trash_files_selected_apart(mainwin, user, loaded, qtbot, dialogs):
    # Moves the selected files to the trash, from where your file manager can
    # restore them; the one between them stays. puddletag asks first, saying
    # how many files and naming the first five.
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Ctrl)
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[0].exists() and not paths[2].exists()
                    and table.model().rowCount() == 1)
    assert questions(dialogs) == [('puddletag', 'Move 2 files to the trash?\n\n01.mp3\n03.mp3')]
    user.activate()
    assert loaded_paths(table) == [str(paths[1])]
    assert paths[1].exists()
    assert in_file(paths[1])['title'] == ['Title 2']
    assert [len(trashed(p)) for p in paths] == [1, 0, 1]


def test_shift_del_asks_too(loaded, user, dialogs):
    # "Moves the selected files to the trash, from where your file manager can
    # restore them. puddletag asks first, saying how many files and naming the
    # first five, unless that confirmation is turned off in
    # Edit->Preferences->Confirmations."
    # Shift+Del is the same command as Del: the separate Delete Without
    # Confirmation command was removed (issue #399).
    table, paths = loaded
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', No)
    user.press(Key.Key_Delete, Shift)
    assert questions(dialogs) == [QUESTION]
    assert all(path.exists() for path in paths)
    assert loaded_paths(table) == [str(path) for path in paths]
    assert all(trashed(p) == [] for p in paths)


@pytest.fixture
def restore_confirmations(monkeypatch):
    """The choice is kept in a module-level dict that outlives the window
    and this test's empty profile."""
    monkeypatch.setitem(confirmations._confirmations, 'trash_files',
                        list(confirmations._confirmations['trash_files']))


def test_confirmation_turned_off(mainwin, user, loaded, qtbot, dialogs, restore_confirmations):
    # preferences.txt: "Confirmations let you know that you're about to do
    # something that can't be reversed. Turn off the ones that you find grating."
    table, paths = loaded
    window = user.open_preferences('Confirmations')
    [box] = [c for c in window.findChildren(QCheckBox) if c.text() == 'Confirm when moving files to the trash.']
    assert box.isChecked()
    user.click(box)
    assert not box.isChecked()
    user.click(window.okbuttons.okButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()

    user.click_cell(user.cell(1, 'title'))
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())

    assert dialogs.calls == []
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]
    assert len(trashed(paths[1])) == 1
    with open(confirmations._filename) as f:
        saved = {c['name']: c['value'] for c in json.load(f).values()}
    assert saved == {'trash_files': False, 'preview_mode': True}


@pytest.fixture
def old_confirmation_choice(clean_profile, monkeypatch):
    """A profile that saved the confirmation under its old name, before
    Delete became Move to Trash. The file is synthetic: it holds the entry
    as that release wrote it."""
    monkeypatch.setattr(confirmations, '_confirmations', dict(confirmations._confirmations))
    confirmations.save(confirmations._filename,
                       {'delete_files': [False, 'Confirm when deleting files.']})


def test_old_confirmation_choice(old_confirmation_choice, mainwin, user, loaded, qtbot, dialogs):
    # preferences.txt: "Confirmations let you know that you're about to do
    # something that can't be reversed." The choice saved under the old name
    # doesn't carry over: puddletag asks (saying how many files and naming the
    # first five), and Preferences->Confirmations offers the new checkbox,
    # checked, and not the old one.
    table, paths = loaded
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', No)
    user.press(Key.Key_Delete)
    assert questions(dialogs) == [QUESTION]
    assert all(p.exists() for p in paths)

    window = user.open_preferences('Confirmations')
    texts = [c.text() for c in window.findChildren(QCheckBox)]
    assert 'Confirm when deleting files.' not in texts
    [box] = [c for c in window.findChildren(QCheckBox) if c.text() == 'Confirm when moving files to the trash.']
    assert box.isChecked()


def test_undo_greyed_out_after_trash(user, loaded, qtbot, dialogs):
    # "some things like moving files to the trash cannot be undone (restore
    # them from the trash with your file manager). When there's nothing left
    # to undo, Undo is greyed out." (menus.txt)
    table, paths = loaded
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert len(trashed(paths[1])) == 1
    assert not user.action('&Undo').isEnabled()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_Z, Ctrl)
    assert not paths[1].exists()
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]


def test_undo_after_editing_the_trashed_file(user, loaded, qtbot, dialogs):
    # "some things like moving files to the trash cannot be undone (restore
    # them from the trash with your file manager). When there's nothing left
    # to undo, Undo is greyed out." (menus.txt)
    table, paths = loaded
    edit(user, qtbot, 1, 'title', 'New')
    qtbot.waitUntil(lambda: in_file(paths[1])['title'] == ['New'])
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert len(trashed(paths[1])) == 1
    assert not user.action('&Undo').isEnabled()
    user.press(Key.Key_Z, Ctrl)
    assert not paths[1].exists()
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]
    assert [in_file(p)['title'] for p in (paths[0], paths[2])] == [['Title 1'], ['Title 3']]
    assert not user.action('&Undo').isEnabled()


def test_undo_after_editing_two_files_and_trashing_one(user, loaded, qtbot, dialogs):
    # "some things like moving files to the trash cannot be undone (restore
    # them from the trash with your file manager). When there's nothing left
    # to undo, Undo is greyed out." (menus.txt): what is left to undo is the
    # edit of the file that is still there.
    table, paths = loaded
    edit(user, qtbot, 0, 'title', 'New 1')
    qtbot.waitUntil(lambda: in_file(paths[0])['title'] == ['New 1'])
    edit(user, qtbot, 1, 'title', 'New 2')
    qtbot.waitUntil(lambda: in_file(paths[1])['title'] == ['New 2'])
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert len(trashed(paths[1])) == 1
    assert user.action('&Undo').isEnabled()
    user.press(Key.Key_Z, Ctrl)
    assert shown(user, 0, 'title')[0] == 'Title 1'
    qtbot.waitUntil(lambda: in_file(paths[0])['title'] == ['Title 1'])
    assert not user.action('&Undo').isEnabled()


def test_undo_greyed_out_after_trashing_a_previewed_file(user, loaded, qtbot, dialogs):
    # "some things like moving files to the trash cannot be undone (restore
    # them from the trash with your file manager). When there's nothing left
    # to undo, Undo is greyed out." (menus.txt)
    table, paths = loaded
    user.press(Key.Key_P, Ctrl | Shift)
    edit(user, qtbot, 1, 'title', 'New')
    assert in_file(paths[1])['title'] == ['Title 2']
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert len(trashed(paths[1])) == 1
    assert not user.action('&Undo').isEnabled()
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]


@pytest.fixture
def two_folders(mainwin, make_audio, tmp_path, qtbot, user):
    """a1 and a2 in a read-only folder, b1 and b2 in another."""
    a = [make_audio(f'a{i}.mp3', tmp_path / 'a', title=f'A{i}') for i in (1, 2)]
    b = [make_audio(f'b{i}.mp3', tmp_path / 'b', title=f'B{i}') for i in (1, 2)]
    table = mainwin._table
    mainwin.openDir(str(tmp_path / 'a'), False)
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    mainwin.openDir(str(tmp_path / 'b'), True)  # Add Folder
    qtbot.waitUntil(lambda: table.model().rowCount() == 4)
    assert loaded_paths(table) == [str(p) for p in a + b]
    user.activate()
    table.setFocus()
    os.chmod(tmp_path / 'a', 0o555)
    yield table, a, b
    os.chmod(tmp_path / 'a', 0o755)


def couldnt_trash(path, reason='Permission denied'):
    return f"Couldn't move {path} to the trash: {reason}"


@pytest.mark.skipif(os.geteuid() == 0, reason='root can trash from a read-only folder')
def test_file_that_cannot_be_trashed(user, loaded, dialogs, qtbot, listed):
    # Move to Trash: "A file that can't be moved to the trash stays where it
    # is, and puddletag says why." Here the folder's permissions keep it: the
    # user is told why, and the row and the file stay.
    table, paths = loaded
    os.chmod(paths[1].parent, 0o555)
    try:
        user.click_cell(user.cell(1, 'title'))
        dialogs.answer('QMessageBox.question', Yes)
        user.press(Key.Key_Delete)
        qtbot.waitUntil(lambda: listed() == [('ERROR', couldnt_trash(paths[1]))])
    finally:
        os.chmod(paths[1].parent, 0o755)
    assert 'Answered "move to the trash": Yes' in steps.recent()
    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.question']
    assert [m.details().splitlines()[-1].split(':')[0] for m in listed.messages(logging.ERROR)] == ['PermissionError']
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]
    assert not list((TRASH / 'files').glob(paths[1].name + '*'))


@pytest.mark.skipif(os.geteuid() == 0, reason='root can trash a read-only file')
def test_read_only_file_cannot_be_trashed(user, loaded, dialogs, qtbot, listed):
    # Move to Trash: "A file that can't be moved to the trash stays where it
    # is, and puddletag says why." Here the file is read-only (synthetic: 0444)
    # in a folder that can be written to.
    table, paths = loaded
    os.chmod(paths[1], 0o444)
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: listed() == [('ERROR', couldnt_trash(paths[1], f'Permission denied: {paths[1]}'))])
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]
    assert not list((TRASH / 'files').glob(paths[1].name + '*'))


@pytest.mark.skipif(os.geteuid() == 0, reason='root can trash from a read-only folder')
@pytest.mark.parametrize('answers, asked_about, trashed_files, rows', [
    ((No,), ['a1'], [], ['a1', 'a2', 'b1', 'b2']),
    ((Yes, Yes), ['a1', 'a2'], ['b1', 'b2'], ['a1', 'a2']),
    ((YesToAll,), ['a1'], ['b1', 'b2'], ['a1', 'a2']),
], ids=['No', 'Yes', 'Yes to All'])
def test_error_with_several_files(user, two_folders, dialogs, qtbot, answers, asked_about, trashed_files, rows):
    # Move to Trash: "A file that can't be moved to the trash stays where it
    # is, and puddletag says why." With several files selected and one that
    # can't be moved, as the program behaves (the docs are silent): it asks
    # whether to go on. Yes goes on and asks again at the next failing file,
    # No stops, Yes to All asks no more.
    table, a, b = two_folders
    named = {'a1': a[0], 'a2': a[1], 'b1': b[0], 'b2': b[1]}
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(3, 'title'), Shift)
    dialogs.answer('QMessageBox.question', Yes)
    dialogs.answer('QMessageBox.exec', *answers)
    user.press(Key.Key_Delete)
    if trashed_files:
        qtbot.waitUntil(lambda: not b[1].exists() and table.model().rowCount() == 2)
    user.activate()
    assert [args[0].text() for name, args, kwargs in dialogs.calls if name == 'QMessageBox.exec'] \
        == [couldnt_trash(named[name]) + '<br /> Do you want to continue?' for name in asked_about]
    assert [name for name, path in named.items() if not path.exists()] == trashed_files
    assert [name for name, path in named.items() if trashed(path)] == trashed_files
    assert loaded_paths(table) == [str(named[name]) for name in rows]


def test_trash_in_preview_mode(loaded, user, qtbot, dialogs):
    # menus.txt: "Moves the selected files to the trash, from where your file
    # manager can restore them." In Preview Mode the move isn't staged as a
    # preview: the file goes to the trash at once, and the other files'
    # unwritten previews stay.
    table, paths = loaded
    user.press(Key.Key_P, Ctrl | Shift)
    edit(user, qtbot, 0, 'title', 'New 1')
    edit(user, qtbot, 1, 'title', 'New 2')
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]
    assert shown(user, 0, 'title') == ('New 1', 'bold')
    assert in_file(paths[0])['title'] == ['Title 1']
    assert len(trashed(paths[1])) == 1


@pytest.fixture
def version_33_profile(clean_profile):
    """An existing user's config dir: the shortcuts and menus files that
    puddletag 2.3.0 to 2.5.0 installed."""
    for name in ('menus', 'shortcuts'):
        shutil.copyfile(Path(__file__).parent.parent / 'data' / 'v33' / name,
                        Path(constants.CONFIGDIR, name))


def test_version_33_profile(version_33_profile, mainwin, user, loaded, qtbot, dialogs):
    # menus.txt: "Moves the selected files to the trash, from where your file
    # manager can restore them. puddletag asks first, saying how many files
    # and naming the first five." Release 2.5.0's users have the version 33
    # copies of the shortcuts and menus files, where the command was &Delete:
    # the File menu shows Move to Trash all the same, and it works.
    table, paths = loaded
    file_menu = [a for a in mainwin.menuBar().actions() if a.text() == '&File'][0].menu()
    texts = [action.text() for action in file_menu.actions()]
    assert 'Move to &Trash' in texts
    assert '&Delete' not in texts
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.click_menu('Move to &Trash')
    qtbot.waitUntil(lambda: not paths[1].exists())
    assert questions(dialogs) == [QUESTION]
    assert loaded_paths(table) == [str(paths[0]), str(paths[2])]
    assert len(trashed(paths[1])) == 1


@pytest.fixture
def many(mainwin, make_audio, tmp_path, qtbot, user):
    """Seven files, 01.mp3 to 07.mp3, loaded."""
    music = tmp_path / 'many'
    paths = [make_audio(f'0{i}.mp3', music, title=f'Title {i}') for i in range(1, 8)]
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == 7)
    user.activate()
    table.setFocus()
    return table, paths


@pytest.mark.parametrize('count, text', [
    (5, 'Move 5 files to the trash?\n\n01.mp3\n02.mp3\n03.mp3\n04.mp3\n05.mp3'),
    (6, 'Move 6 files to the trash?\n\n01.mp3\n02.mp3\n03.mp3\n04.mp3\n05.mp3\nand 1 more'),
    (7, 'Move 7 files to the trash?\n\n01.mp3\n02.mp3\n03.mp3\n04.mp3\n05.mp3\nand 2 more'),
], ids=['five', 'six', 'seven'])
def test_question_names_the_first_five_files(many, user, dialogs, count, text):
    # menus.txt: "puddletag asks first, saying how many files and naming the
    # first five." Answered No, nothing moves.
    table, paths = many
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(count - 1, 'title'), Shift)
    dialogs.answer('QMessageBox.question', No)
    user.press(Key.Key_Delete)
    assert questions(dialogs) == [('puddletag', text)]
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]


class CountingTranslation(QTranslator):
    """A synthetic translation of the question's counted texts; records
    the count each was asked with."""

    TEXTS = {
        ('Table', 'Move %n files to the trash?'): '%n Dateien in den Papierkorb verschieben?',
        ('Table', 'and %n more'): 'und %n weitere',
    }

    def __init__(self):
        super().__init__()
        self.counts = {}

    def translate(self, context, source, disambiguation=None, n=-1):
        if (context, source) in self.TEXTS:
            self.counts[source] = n
        return self.TEXTS.get((context, source))


@pytest.fixture
def counting_translation():
    translator = CountingTranslation()
    QApplication.installTranslator(translator)
    yield translator
    QApplication.removeTranslator(translator)


def test_question_count_reaches_the_translation(many, user, dialogs, counting_translation):
    # translate.txt: "Open this file in Qt Linguist and translate to your
    # heart's content": a translation gets the count, so it can say one file
    # and seven files each in its language's own way. The translation is
    # synthetic.
    table, paths = many
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(6, 'title'), Shift)
    dialogs.answer('QMessageBox.question', No)
    user.press(Key.Key_Delete)
    assert questions(dialogs) == [('puddletag', '7 Dateien in den Papierkorb verschieben?'
                                   '\n\n01.mp3\n02.mp3\n03.mp3\n04.mp3\n05.mp3\nund 2 weitere')]
    assert counting_translation.counts == {'Move %n files to the trash?': 7, 'and %n more': 2}


NO_TRASH = ("Couldn't move the selected files on %s to the trash: that disk has no trash "
            "puddletag can use, so they stay where they are.")


def mount_point(path):
    """The top folder of the disk path is on."""
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def unavailable(reason):
    """A missing environment skips locally and fails in CI, where it must exist."""
    if os.environ.get('CI'):
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture
def home_elsewhere(mainwin, monkeypatch, tmp_path):
    """The home folder moved to /dev/shm, another disk than tmp_path's,
    whose top folder can't be written to: a file in tmp_path then has no
    trash, as music on a share or a second disk mounted by root
    (synthetic). Request it after the fixture that loads the files."""
    if not os.path.isdir('/dev/shm') or os.stat('/dev/shm').st_dev == os.stat(tmp_path).st_dev:
        unavailable('/dev/shm is on the same disk as the test folder')
    if os.access(mount_point(tmp_path), os.W_OK):
        unavailable(f"{mount_point(tmp_path)}, the top of the test folder's disk, can be written to")
    home = Path(tempfile.mkdtemp(dir='/dev/shm'))
    monkeypatch.setenv('HOME', str(home))
    yield home
    shutil.rmtree(home)


@pytest.mark.xfail(strict=True, reason='A disk without a trash is reported once, as a warning')
def test_disk_without_a_trash(user, loaded, qtbot, dialogs, listed, home_elsewhere):
    # Move to Trash: "A file on another disk than your home folder goes to
    # that disk's own trash ... Where it can't, because you can't write to
    # the top of that disk (a network share, say), the selected files on that
    # disk stay where they are, and **Messages** says so once for the disk.
    # puddletag never deletes a file instead."
    table, paths = loaded
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: listed() != [])
    assert listed() == [('WARNING', NO_TRASH % mount_point(paths[1]))]
    [message] = listed.messages()
    details = message.details().splitlines()
    assert details[0] == str(paths[1])
    assert details[-1].startswith('send2trash.exceptions.TrashPermissionError')
    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.question']
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]
    assert trashed(paths[1]) == []


@pytest.mark.xfail(strict=True, reason='A disk without a trash is reported once, as a warning')
def test_several_files_on_a_disk_without_a_trash(user, loaded, qtbot, dialogs, listed, home_elsewhere):
    # Move to Trash: "Where it can't, because you can't write to the top of
    # that disk (a network share, say), the selected files on that disk stay
    # where they are, and **Messages** says so once for the disk." Docs
    # silent on the selection; the maintainer's call: the files that stayed
    # stay selected.
    table, paths = loaded
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: listed() != [])
    user.activate()
    assert listed() == [('WARNING', NO_TRASH % mount_point(paths[0]))]
    [message] = listed.messages()
    assert message.details().splitlines()[:3] == [str(p) for p in paths]
    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.question']
    assert all(p.exists() for p in paths)
    assert loaded_paths(table) == [str(p) for p in paths]
    assert table.selectedRows == [0, 1, 2]


@pytest.fixture
def two_disks(mainwin, make_audio, tmp_path, qtbot, user, home_elsewhere):
    """a1 and a2 on a disk without a trash, h1 and h2 on the home folder's disk."""
    a = [make_audio(f'a{i}.mp3', tmp_path / 'a', title=f'A{i}') for i in (1, 2)]
    h = [make_audio(f'h{i}.mp3', home_elsewhere / 'music', title=f'H{i}') for i in (1, 2)]
    table = mainwin._table
    mainwin.openDir(str(tmp_path / 'a'), False)
    qtbot.waitUntil(lambda: table.model().rowCount() == 2)
    mainwin.openDir(str(home_elsewhere / 'music'), True)  # Add Folder
    qtbot.waitUntil(lambda: table.model().rowCount() == 4)
    assert loaded_paths(table) == [str(p) for p in a + h]
    user.activate()
    table.setFocus()
    return table, a, h


@pytest.mark.xfail(strict=True, reason='A disk without a trash is reported once, as a warning')
def test_files_on_two_disks(user, two_disks, qtbot, dialogs, listed):
    # Move to Trash: "A file on another disk than your home folder goes to
    # that disk's own trash ... Where it can't, because you can't write to
    # the top of that disk (a network share, say), the selected files on that
    # disk stay where they are, and **Messages** says so once for the disk."
    # The files on the other disk still go to the trash.
    table, a, h = two_disks
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(3, 'title'), Shift)
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: not h[1].exists() and table.model().rowCount() == 2)
    user.activate()
    assert listed() == [('WARNING', NO_TRASH % mount_point(a[0]))]
    [message] = listed.messages()
    assert message.details().splitlines()[:2] == [str(p) for p in a]
    assert [name for name, args, kwargs in dialogs.calls] == ['QMessageBox.question']
    assert loaded_paths(table) == [str(p) for p in a]
    assert all(p.exists() for p in a)
    assert [len(trashed(p)) for p in h] == [1, 1]
    assert [in_file(trashed(p)[0])['title'] for p in h] == [['H1'], ['H2']]
    assert table.selectedRows == [0, 1]


def test_undo_after_editing_a_file_on_a_disk_without_a_trash(user, loaded, qtbot, dialogs, listed,
                                                              home_elsewhere):
    # "some things like moving files to the trash cannot be undone (restore
    # them from the trash with your file manager). When there's nothing left
    # to undo, Undo is greyed out." (menus.txt) A file that stays on a disk
    # without a trash keeps its undo history.
    table, paths = loaded
    edit(user, qtbot, 1, 'title', 'New')
    qtbot.waitUntil(lambda: in_file(paths[1])['title'] == ['New'])
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: listed() != [])
    user.activate()
    assert user.action('&Undo').isEnabled()
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: in_file(paths[1])['title'] == ['Title 2'])
    assert shown(user, 1, 'title')[0] == 'Title 2'
    assert paths[1].exists()


def test_preview_of_a_file_on_a_disk_without_a_trash_stays(user, loaded, qtbot, dialogs, listed,
                                                            home_elsewhere):
    # menus.txt: the file that can't be moved stays where it is, so its
    # unwritten preview stays too: shown in bold, the file unchanged.
    table, paths = loaded
    user.press(Key.Key_P, Ctrl | Shift)
    edit(user, qtbot, 1, 'title', 'New')
    user.click_cell(user.cell(1, 'title'))
    dialogs.answer('QMessageBox.question', Yes)
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: listed() != [])
    assert shown(user, 1, 'title') == ('New', 'bold')
    assert in_file(paths[1])['title'] == ['Title 2']
    assert paths[1].exists()
