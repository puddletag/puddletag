"""What a user sees when a write runs out of disk space: the check for
free space before each file's tags are written, and the copy of the file
kept while it's written (Edit > Preferences > General). MP3 files. The
free space puddletag reads is set by the test, and a limit on how big a
file may grow (a write past it fails with "File too large") stands in for
the disk filling up during a write. Synthetic files, texts and covers.
"""
import contextlib
import errno
import os
import resource

import mutagen
import pytest
from PyQt6.QtCore import QBuffer, QIODevice, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QCheckBox, QMessageBox, QStyle, QStyleOptionButton

from puddlestuff import audioinfo, constants, util
from test_artwork import add_cover, artwork, select
from test_bundled_plugins import id3_tools as id3_tools

pytestmark = pytest.mark.ui

Ctrl = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
Shift = Qt.KeyboardModifier.ShiftModifier

LONG = 'x' * 30000  # under a cell editor's limit of 32,767 characters


@contextlib.contextmanager
def disk_full(limit):
    """Inside the block no file can grow past limit bytes, as on a disk
    that fills up during a write: a write past it raises OSError (File too
    large; Python ignores the SIGXFSZ signal). Every file the test process
    writes counts, pytest's captured output too: print nothing inside the
    block, and wait inside it for a write in a thread to end."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def free_space_is(monkeypatch, free):
    """The free space puddletag reads on every disk (synthetic)."""
    monkeypatch.setattr(util, 'free_space', lambda path: free)


def big_cover(tmp_path):
    """A PNG of 160 by 160 random pixels, about 77 KB (synthetic): noise
    doesn't compress."""
    pixels = os.urandom(160 * 160 * 4)
    picture = QImage(pixels, 160, 160, QImage.Format.Format_RGB32).copy()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, 'PNG')
    path = tmp_path / 'cover.png'
    path.write_bytes(bytes(buffer.data()))
    return path


def paste(user, text):
    """Puts text on the clipboard and pastes it over what the open cell
    editor holds."""
    QApplication.clipboard().setText(text)
    user.press(Key.Key_A, Ctrl)
    user.press(Key.Key_V, Ctrl)


def go_on(dialogs):
    """Answers Yes to "Do you want to continue?"."""
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.Yes)


def questions(dialogs):
    return [args[0].text() for name, args, kwargs in dialogs.calls if name == 'QMessageBox.exec']


def title_on_disk(path):
    return mutagen.File(str(path), easy=True)['title']


@pytest.fixture
def mp3s(mainwin, make_audio, tmp_path, qtbot, user):
    """mp3s('One', 'Two') makes 01.mp3, 02.mp3 with those titles in
    music/, loads them and gives (model, paths)."""
    def make(*titles):
        music = tmp_path / 'music'
        paths = [make_audio(f'{n:02d}.mp3', music, title=title) for n, title in enumerate(titles, 1)]
        mainwin.openDir(str(music), False)
        model = mainwin._table.model()
        qtbot.waitUntil(lambda: model.rowCount() == len(paths))
        user.activate()
        mainwin._table.setFocus()
        return model, paths
    return make


def not_enough(path):
    return f'Not enough free space to write {path}: '


def test_cover_saved_without_room_leaves_the_file_as_it_was(mp3s, mainwin, user, qtbot, dialogs, listed, monkeypatch, tmp_path):
    # menus.txt, Write Previews: "A file that can't be written is left as
    # it was"; Messages: "The window opens by itself […] whenever a warning
    # or an error comes"; "puddletag says so in **Messages**, with the
    # space the write needs and the space that's free".
    model, [path] = mp3s('One')
    before = path.read_bytes()
    cover = big_cover(tmp_path)
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, cover)
    free_space_is(monkeypatch, 0)
    with disk_full(len(before) + 1000):
        user.activate()
        user.click_menu('&Save')
        qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'WARNING'
    assert text.startswith(not_enough(path)) and text.endswith(' needed, 0 B free')
    assert path.read_bytes() == before
    assert model.taginfo[0].images == []
    assert questions(dialogs) == []
    assert not user.action('&Undo').isEnabled()
    qtbot.waitUntil(mainwin._messages.isVisible)


def test_cell_edit_without_room_keeps_the_file(mp3s, user, qtbot, listed, monkeypatch):
    # "when it hasn't, the file isn't written and stays as it was:
    # puddletag says so in **Messages**".
    model, [path] = mp3s('One')
    before = path.read_bytes()
    free_space_is(monkeypatch, 0)
    with disk_full(len(before) + 1000):
        user.double_click_cell(user.cell(0, 'title'))
        paste(user, LONG)
        user.press(Key.Key_Return)
        qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'WARNING'
    assert text.startswith(not_enough(path)) and text.endswith(' needed, 0 B free')
    assert path.read_bytes() == before
    assert model.taginfo[0]['title'] == ['One']
    assert not user.action('&Undo').isEnabled()
    assert QApplication.overrideCursor() is None


def test_write_previews_without_room_keeps_the_previews(mp3s, user, qtbot, dialogs, listed, monkeypatch):
    # menus.txt, Write Previews: "A file that can't be written is left as
    # it was, its name included, and keeps its previews."; "goes on as it
    # does after any file it can't write" and "Make room on the disk and
    # write again: in Preview Mode, the files that weren't written keep
    # their previews."
    model, paths = mp3s('One', 'Two')
    user.press(Key.Key_P, Ctrl | Shift)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Shift)
    user.press(Key.Key_F2)
    paste(user, LONG)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: all(audio.preview for audio in model.taginfo))
    before = [path.read_bytes() for path in paths]
    free_space_is(monkeypatch, 0)
    go_on(dialogs)
    with disk_full(max(len(data) for data in before) + 1000):
        user.press(Key.Key_W, Ctrl)
        qtbot.waitUntil(lambda: len(listed()) == 2)
        qtbot.waitUntil(lambda: model.previewMode)
    user.activate()
    assert [level for level, text in listed()] == ['WARNING', 'WARNING']
    assert [text.startswith(not_enough(path)) for (level, text), path in zip(listed(), paths)] == [True, True]
    [question] = questions(dialogs)
    assert str(paths[0]) in question and 'Do you want to continue?' in question
    assert [path.read_bytes() for path in paths] == before
    assert [audio.preview.get('title') for audio in model.taginfo] == [[LONG], [LONG]]
    free_space_is(monkeypatch, 10 ** 12)
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: [title_on_disk(path) for path in paths] == [[LONG], [LONG]])
    qtbot.waitUntil(lambda: not model.previewMode)
    user.activate()


def test_undo_without_room_stays_available(mp3s, user, qtbot, listed, monkeypatch):
    # menus.txt, Undo: "If a file can't be written, puddletag says so as it
    # does for any write and goes on with the other files; the files it
    # couldn't restore stay in the undo history, so Undo stays available:
    # fix the file (its permissions, say) and undo again."
    model, [path] = mp3s(LONG)
    user.double_click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    user.type('Short')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: title_on_disk(path) == ['Short'])
    user.activate()
    before = path.read_bytes()
    free_space_is(monkeypatch, 0)
    with disk_full(len(before) + 1000):
        user.press(Key.Key_Z, Ctrl)
        qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'WARNING'
    assert text.startswith(not_enough(path))
    assert path.read_bytes() == before
    assert model.taginfo[0]['title'] == ['Short']
    assert user.action('&Undo').isEnabled()
    free_space_is(monkeypatch, 10 ** 12)
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: title_on_disk(path) == [LONG])
    assert not user.action('&Undo').isEnabled()


def test_disk_filling_during_a_save_gives_its_reason(mp3s, mainwin, user, qtbot, dialogs, tmp_path, listed):
    # menus.txt Messages: "what it couldn't do, such as a file it couldn't
    # write […], and why". The limit is synthetic.
    model, [path] = mp3s('One')
    before = path.read_bytes()
    cover = big_cover(tmp_path)
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, cover)

    with disk_full(len(before) + 1000):
        user.activate()
        user.click_menu('&Save')
        qtbot.waitUntil(lambda: len(listed()) == 1)

    assert listed() == [('ERROR', f"Couldn't write {path}: File too large")]
    assert model.taginfo[0].images == []
    assert questions(dialogs) == []


def keep_copies(user):
    """Preferences > General: Keep a copy of each file while its tags are
    written (off on a new profile), ticked and OK."""
    window = user.open_preferences('General')
    [box] = [b for b in window.findChildren(QCheckBox)
             if b.text().replace('&', '').startswith('Keep a copy')]
    option = QStyleOptionButton()
    box.initStyleOption(option)
    user.click(box, box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box).center())
    assert box.isChecked()
    user.close_preferences(window, 'OK')


def kept_copies():
    return os.listdir(constants.BACKUPDIR) if os.path.isdir(constants.BACKUPDIR) else []


def fail_after_damage(monkeypatch, cls, name):
    """Makes cls.name damage the file and fail as a full disk does
    (synthetic)."""
    def fail(self, *args, **kwargs):
        with open(self.filepath, 'r+b') as f:
            f.write(b'\0' * 64)
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), self.filepath)

    monkeypatch.setattr(cls, name, fail)


def test_kept_copy_puts_the_file_back_after_a_failed_save(mp3s, mainwin, user, qtbot, dialogs, tmp_path, listed, monkeypatch):
    # preferences.txt (new): "When the write fails, because the disk filled
    # up say, the file gets back what it held and its modification time."
    # The time is a whole second in September 2001 (synthetic).
    monkeypatch.setattr(util, 'keep_copies', util.keep_copies)
    model, [path] = mp3s('One')
    os.utime(path, (1_000_000_000, 1_000_000_000))
    before = path.read_bytes()
    keep_copies(user)
    cover = big_cover(tmp_path)
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, cover)
    with disk_full(len(before) + 1000):
        user.activate()
        user.click_menu('&Save')
        qtbot.waitUntil(lambda: len(listed()) == 1)
    assert listed() == [('ERROR', f"Couldn't write {path}: File too large")]
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == 1_000_000_000 * 10 ** 9
    assert kept_copies() == []


def test_keep_a_copy_is_off_at_first(mainwin, user):
    # preferences.txt (new): "Off by default".
    window = user.open_preferences('General')
    [box] = [b for b in window.findChildren(QCheckBox)
             if b.text().replace('&', '').startswith('Keep a copy')]
    assert not box.isChecked()
    user.close_preferences(window, 'Cancel')


def test_remove_tag_failing_part_way_is_put_back(mp3s, user, qtbot, listed, monkeypatch):
    # menus.txt, Remove Tag: "Removes the tags of selected files."; and
    # (new) "before it writes the file's tags or removes one of its tags".
    # The failure is synthetic.
    monkeypatch.setattr(util, 'keep_copies', util.keep_copies)
    model, [path] = mp3s('One')
    assert audioinfo.id3.Tag in type(model.taginfo[0]).__mro__
    before = path.read_bytes()
    fail_after_damage(monkeypatch, audioinfo.id3.Tag, 'delete')
    keep_copies(user)
    select(user, 1)
    user.press(Key.Key_R, Ctrl)
    qtbot.waitUntil(lambda: len(listed()) == 1)
    assert listed() == [('ERROR', f"Couldn't remove the tag of {path}: No space left on device")]
    assert path.read_bytes() == before


def test_id3_tools_update_failing_part_way_is_put_back(id3_tools, mp3s, user, qtbot, listed, monkeypatch):
    # plugins.txt, ID3 Tools: "**Update to ID3v2.4** saves their tags as
    # ID3v2.4"; and (new) "before it writes the file's tags or removes one
    # of its tags". The failure is synthetic.
    monkeypatch.setattr(util, 'keep_copies', util.keep_copies)
    model, [path] = mp3s('One')
    before = path.read_bytes()
    fail_after_damage(monkeypatch, audioinfo.id3.Tag, 'save')
    keep_copies(user)
    select(user, 1)
    user.click_menu('&Update to ID3v2.4')
    qtbot.waitUntil(lambda: len(listed()) == 1)
    assert listed() == [('ERROR', f"Couldn't convert {path}: No space left on device")]
    assert path.read_bytes() == before
