"""Writing tags from the main window (MainWin.writeTags, which the Tag Panel,
Extended Tags and the tag sources go through) when a file can't be written.
Synthetic files.
"""
import errno
import logging
import os

import mutagen
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QCheckBox, QMessageBox, QStyle, QStyleOptionButton

from puddlestuff import audioinfo, util

pytestmark = pytest.mark.ui

Ctrl = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
Shift = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot):
    music = tmp_path / 'music'
    paths = [make_audio('01.flac', music, title='One'), make_audio('02.flac', music, title='Two')]
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2)
    return model, paths


@pytest.fixture
def three(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'music'
    paths = [make_audio(name, music, title=title)
             for name, title in [('01.flac', 'One'), ('02.flac', 'Two'), ('03.flac', 'Three')]]
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 3)
    user.activate()
    mainwin._table.setFocus()
    return model, paths


def title_all(user):
    """Types New into the three files' Title cells at once (F2 on the
    selection, tut3.txt)."""
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    user.press(Key.Key_F2)
    user.type('New')
    user.press(Key.Key_Return)


def titles_in_files(paths):
    return [mutagen.File(str(path))['title'] for path in paths]


def questions(dialogs):
    return [args[0].text() for name, args, kwargs in dialogs.calls if name == 'QMessageBox.exec']


def unchanged(model, paths):
    in_table = [audioinfo.usertags(audio) for audio in model.taginfo]
    in_files = [[(key.upper(), value) for key, value in mutagen.File(str(path)).tags] for path in paths]
    return in_table == [{'title': ['One']}, {'title': ['Two']}] and \
        in_files == [[('TITLE', 'One')], [('TITLE', 'Two')]]


# A field the files' format can't store: in a VorbisComment, título isn't a
# valid name. tags.txt: such a field "isn't saved: puddletag reports it as it
# does a file it can't write, and the file keeps its tags". Before, it
# aborted the app when written to several files (an exception nothing
# caught, in the write thread).

def test_one_file(mainwin, loaded, listed, qtbot):
    model, paths = loaded
    mainwin.writeTags(iter([{'título': ['x']}]), [0])
    qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't write {paths[0]}: ") and 'título' in text and 'VorbisComment' in text
    assert unchanged(model, paths)


def test_several_files(mainwin, loaded, dialogs, qtbot):
    model, paths = loaded
    # The error asks whether to go on with the other files: no.
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.No)
    mainwin.writeTags(iter([{'título': ['x']}] * 2), [0, 1])
    qtbot.waitUntil(lambda: len(dialogs.calls) == 1)
    [(name, (box,), kwargs)] = dialogs.calls
    assert 'título' in box.text() and 'VorbisComment' in box.text()
    assert unchanged(model, paths)


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_continue_after_an_error_writes_the_rest(mainwin, loaded, dialogs, qtbot):
    # The error asks "Do you want to continue?": yes writes the files after
    # the one that failed. Before, when the next-to-last file failed, the
    # last one wasn't written: the progress window counts from 1, so it
    # closed itself, which cancels, one file early.
    model, paths = loaded
    os.chmod(paths[0], 0o444)
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.Yes)
    mainwin.writeTags(iter([{'title': ['New']}] * 2), [0, 1])
    qtbot.waitUntil(lambda: mutagen.File(str(paths[1]))['title'] == ['New'])
    assert mutagen.File(str(paths[0]))['title'] == ['One']
    assert [audio['title'] for audio in model.taginfo] == [['One'], ['New']]


# An error other than an EnvironmentError while saving, here from a file
# another program damaged after puddletag loaded it (synthetic): mutagen
# raises its own error. It's reported like any write error, the table
# keeps the file's value and puddletag goes on. Before, it closed
# puddletag (#989, #937, #1060, #1066 and #1086 report such errors).

def damage(path):
    path.write_bytes(b'not a FLAC file any more')


def test_unexpected_error_one_file(user, loaded, listed, qtbot):
    model, paths = loaded
    damage(paths[0])
    user.activate()
    user.double_click_cell(user.cell(0, 'title'))
    user.type('New')
    user.press(Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't write {paths[0]}: ")
    assert model.taginfo[0]['title'] == ['One']
    assert not user.action('&Undo').isEnabled()
    assert QApplication.overrideCursor() is None


def test_unexpected_error_several_files(user, loaded, dialogs, qtbot):
    # "Do you want to continue?": yes writes the other file.
    model, paths = loaded
    damage(paths[0])
    user.activate()
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.Yes)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'), Qt.KeyboardModifier.ShiftModifier)
    user.press(Qt.Key.Key_F2)
    user.type('New')
    user.press(Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: mutagen.File(str(paths[1]))['title'] == ['New'])
    [(name, (box,), kwargs)] = dialogs.calls
    assert '01.flac' in box.text()
    assert [audio['title'] for audio in model.taginfo] == [['One'], ['New']]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_no_stops_at_the_file_that_failed(three, user, qtbot, dialogs):
    # The question's own words: "Do you want to continue?". No stops. The
    # docs are silent on it.
    model, paths = three
    os.chmod(paths[1], 0o444)
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.No)
    title_all(user)
    qtbot.waitUntil(lambda: len(dialogs.calls) == 1)
    user.activate()
    [question] = questions(dialogs)
    assert str(paths[1]) in question and 'Do you want to continue?' in question
    assert titles_in_files(paths) == [['New'], ['Two'], ['Three']]
    assert [audio['title'] for audio in model.taginfo] == [['New'], ['Two'], ['Three']]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_yes_to_all_asks_once(three, user, qtbot, dialogs):
    # Yes to All carries on and asks no more, though two files fail. The
    # docs are silent on it.
    model, paths = three
    os.chmod(paths[0], 0o444)
    os.chmod(paths[1], 0o444)
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.YesToAll)
    title_all(user)
    qtbot.waitUntil(lambda: titles_in_files(paths)[2] == ['New'])
    user.activate()
    [question] = questions(dialogs)
    assert str(paths[0]) in question
    assert titles_in_files(paths) == [['One'], ['Two'], ['New']]
    assert [audio['title'] for audio in model.taginfo] == [['One'], ['Two'], ['New']]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_the_last_file_gets_a_plain_warning(three, user, qtbot, dialogs, listed):
    # Undo: "If a file can't be written, puddletag says so as it does for
    # any write and goes on with the other files"; nothing is left to go on
    # with after the last file, so no question is asked, as Undo's.
    model, paths = three
    os.chmod(paths[2], 0o444)
    title_all(user)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {paths[2]}: Permission denied")])
    user.activate()
    assert dialogs.calls == []
    assert titles_in_files(paths) == [['New'], ['New'], ['Three']]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_one_read_only_file(user, loaded, listed, qtbot):
    # menus.txt: "If a file can't be written, puddletag says so as it does
    # for any write". Report: #448 (saving hung on files without write
    # rights).
    model, paths = loaded
    os.chmod(paths[0], 0o444)
    user.activate()
    user.double_click_cell(user.cell(0, 'title'))
    user.type('New')
    user.press(Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {paths[0]}: Permission denied")])
    assert unchanged(model, paths)
    assert not user.action('&Undo').isEnabled()
    assert QApplication.overrideCursor() is None


def tick_preserve(user):
    """Preferences > General: Preserve file modification times (off on a new
    profile)."""
    window = user.open_preferences('General')
    [box] = [b for b in window.findChildren(QCheckBox)
             if b.text().replace('&', '').startswith('Preserve file modification times')]
    option = QStyleOptionButton()
    box.initStyleOption(option)
    user.click(box, box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box).center())
    assert box.isChecked()
    user.close_preferences(window, 'OK')


def edit_title(user, row=0, text='New'):
    user.activate()
    user.double_click_cell(user.cell(row, 'title'))
    user.type(text)
    user.press(Qt.Key.Key_Return)


def test_preserve_modification_times_keeps_the_time(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # preferences.txt: "If checked, a file keeps the modification time it
    # had before puddletag wrote its tags, where the file system allows it."
    # The time is a whole second in September 2001 (synthetic), far from a
    # DST change.
    music = tmp_path / 'music'
    path = make_audio('01.flac', music, title='One')
    os.utime(path, (1_000_000_000, 1_000_000_000))
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 1)
    tick_preserve(user)
    edit_title(user)
    qtbot.waitUntil(lambda: mutagen.File(str(path))['title'] == ['New'])
    assert path.stat().st_mtime == 1_000_000_000
    assert model.taginfo[0]['title'] == ['New']
    assert dialogs.calls == []


def test_modification_time_that_cannot_be_set(mainwin, make_audio, tmp_path, qtbot, user, dialogs, monkeypatch, listed):
    # preferences.txt: "If checked, a file keeps the modification time it
    # had before puddletag wrote its tags, where the file system allows it.
    # Where it doesn't, puddletag says so once for the folder in Help >
    # Messages." The tags are written and the message is information.
    music = tmp_path / 'music'
    paths = [make_audio('01.flac', music, title='One'), make_audio('02.flac', music, title='Two')]
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2)
    tick_preserve(user)

    def refuse(*args):
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))

    monkeypatch.setattr('puddlestuff.util.setmodtime', refuse)
    edit_title(user, 0, 'New')
    qtbot.waitUntil(lambda: mutagen.File(str(paths[0]))['title'] == ['New'])
    edit_title(user, 1, 'Newer')
    qtbot.waitUntil(lambda: mutagen.File(str(paths[1]))['title'] == ['Newer'])
    assert dialogs.calls == []
    assert model.taginfo[0]['title'] == ['New']
    assert listed() == [('INFO', f"Couldn't keep the modification time of the files in {music}: "
                                 "Operation not permitted")]
    assert ('DEBUG', f"Couldn't keep the modification time of {paths[1]}") in listed(logging.DEBUG)
    assert not mainwin._messages.isVisible()
    # Help > Messages: the badge "counts the messages that came while the
    # window was closed (debug messages aside)": the one information line.
    qtbot.waitUntil(lambda: mainwin._messages_button.badge() == '1')


def test_folder_time_that_cannot_be_set(mainwin, make_audio, tmp_path, qtbot, user, dialogs, monkeypatch, listed):
    # preferences.txt: "If checked, a file keeps the modification time it
    # had before puddletag wrote its tags, where the file system allows it.
    # Where it doesn't, puddletag says so once for the folder in Help >
    # Messages." With it unchecked, puddletag touches the folder; the tags
    # are written and the message is information. Synthetic: only the
    # folder's time is refused.
    music = tmp_path / 'music'
    paths = [make_audio('01.flac', music, title='One'), make_audio('02.flac', music, title='Two')]
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2)
    real = os.utime

    def refuse(path, *args, **kwargs):
        if os.fspath(path) == str(music):
            raise PermissionError(errno.EPERM, os.strerror(errno.EPERM))
        return real(path, *args, **kwargs)

    monkeypatch.setattr('puddlestuff.util.os.utime', refuse)
    edit_title(user, 0, 'New')
    qtbot.waitUntil(lambda: mutagen.File(str(paths[0]))['title'] == ['New'])
    edit_title(user, 1, 'Newer')
    qtbot.waitUntil(lambda: mutagen.File(str(paths[1]))['title'] == ['Newer'])
    assert dialogs.calls == []
    text = f"Couldn't update the modification time of {music}: Operation not permitted"
    assert listed() == [('INFO', text)]
    assert ('DEBUG', text) in listed(logging.DEBUG)
    assert not mainwin._messages.isVisible()
    # Help > Messages: the badge "counts the messages that came while the
    # window was closed (debug messages aside)": the one information line.
    qtbot.waitUntil(lambda: mainwin._messages_button.badge() == '1')


# A write that renames a file and changes its tags (Write Previews, or an
# Undo of one) renames it first: when the tags then can't be saved, the
# file gets its old name back, so it stays where its row says. Before, it
# kept the new name while its row showed the old one, and every later
# write of it failed with "No such file or directory".

@pytest.fixture
def one_mp3(mainwin, make_audio, tmp_path, qtbot, user):
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music, title='Title 1')
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 1)
    user.activate()
    mainwin._table.setFocus()
    return model, path


def shown(user, row, field):
    """A cell's text and how it's shown: bold, italic or plain."""
    model = user.table.model()
    index = user.cell(row, field)
    font = model.data(index, Qt.ItemDataRole.FontRole)
    return model.data(index), 'bold' if font.bold() else 'italic' if font.italic() else 'plain'


def type_into(user, qtbot, row, field, text):
    """Types text into the row's cell."""
    user.double_click_cell(user.cell(row, field))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: shown(user, row, field)[0] == text)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


def stage_new_name_and_title(user, qtbot, name='new.mp3'):
    """Preview Mode on (Ctrl+Shift+P), then row 0's Filename typed as name
    and its Title as New: one Write Previews writes both."""
    user.press(Key.Key_P, Ctrl | Shift)
    type_into(user, qtbot, 0, '__filename', name)
    type_into(user, qtbot, 0, 'title', 'New')


def on_disk(tmp_path):
    return sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob('*'))


def title_on_disk(path):
    return mutagen.File(str(path), easy=True)['title']


# Write Previews: "they'll get written to the files, and Preview Mode is
# disabled." Undo: "If a file can't be written, puddletag says so as it
# does for any write". The docs are silent on a file whose rename worked
# and whose tags then couldn't be saved: neither is done, the file keeps
# its previews, as any file that can't be written does, and Write Previews
# writes both once it can. Synthetic: the file is read-only (0444).
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.xfail(strict=True, reason='the file keeps its new name while its row shows the old one')
def test_write_previews_that_cant_save_keeps_the_name(user, one_mp3, qtbot, tmp_path, dialogs, listed):
    model, path = one_mp3
    os.chmod(path, 0o444)
    stage_new_name_and_title(user, qtbot)
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {path}: Permission denied")])
    user.activate()
    assert dialogs.calls == []
    assert on_disk(tmp_path) == ['music', 'music/01.mp3']
    assert title_on_disk(path) == ['Title 1']
    assert model.taginfo[0].filepath == str(path)
    assert model.previewMode
    assert [shown(user, 0, f) for f in ('__filename', 'title')] == [('new.mp3', 'bold'), ('New', 'bold')]
    os.chmod(path, 0o644)
    user.press(Key.Key_W, Ctrl)
    renamed = path.with_name('new.mp3')
    qtbot.waitUntil(lambda: on_disk(tmp_path) == ['music', 'music/new.mp3'])
    user.activate()
    assert title_on_disk(renamed) == ['New']
    assert model.taginfo[0].filepath == str(renamed)
    assert not model.previewMode


# Write Previews: "A single Undo then undoes the whole write." Undo: "If a
# file can't be written, puddletag says so as it does for any write [...];
# the files it couldn't restore stay in the undo history, so Undo stays
# available: fix the file (its permissions, say) and undo again."
# Synthetic: the renamed file is made read-only (0444).
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.xfail(strict=True, reason='the file gets its old name back while its row keeps the new one')
def test_undo_that_cant_save_keeps_the_name(user, one_mp3, qtbot, tmp_path, dialogs, listed):
    model, path = one_mp3
    renamed = path.with_name('new.mp3')
    stage_new_name_and_title(user, qtbot)
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: on_disk(tmp_path) == ['music', 'music/new.mp3'])
    user.activate()
    os.chmod(renamed, 0o444)
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't write {renamed}: Permission denied")])
    assert dialogs.calls == []
    assert on_disk(tmp_path) == ['music', 'music/new.mp3']
    assert title_on_disk(renamed) == ['New']
    assert model.taginfo[0].filepath == str(renamed)
    assert model.taginfo[0]['title'] == ['New']
    assert user.action('&Undo').isEnabled()
    os.chmod(renamed, 0o644)
    user.press(Key.Key_Z, Ctrl)
    assert on_disk(tmp_path) == ['music', 'music/01.mp3']
    assert title_on_disk(path) == ['Title 1']
    assert model.taginfo[0].filepath == str(path)
    assert not user.action('&Undo').isEnabled()


# "A field whose name its file's format can't take isn't saved: puddletag
# reports it as it does a file it can't write, and the file keeps its
# tags." The file keeps its name too: the rename written with it is
# undone. In a VorbisComment, título isn't a valid name.
@pytest.mark.xfail(strict=True, reason='the file keeps its new name while its row shows the old one')
def test_field_the_format_cant_store_keeps_the_name(mainwin, make_audio, tmp_path, qtbot, user, listed):
    music = tmp_path / 'music'
    path = make_audio('01.flac', music, title='One')
    mainwin.openDir(str(music), False)
    table = mainwin._table
    model = table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 1)
    table.setHeaderTags(model.headerdata + [('Título', 'título')])
    user.activate()
    table.setFocus()
    user.press(Key.Key_P, Ctrl | Shift)
    type_into(user, qtbot, 0, '__filename', 'new.flac')
    type_into(user, qtbot, 0, 'título', 'x')
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: len(listed()) == 1)
    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't write {path}: ") and 'título' in text and 'VorbisComment' in text
    assert on_disk(tmp_path) == ['music', 'music/01.flac']
    assert [(key.upper(), value) for key, value in mutagen.File(str(path)).tags] == [('TITLE', 'One')]
    assert model.taginfo[0].filepath == str(path)


# The docs are silent on a file whose tags couldn't be saved and whose new
# name then couldn't be undone: the row shows the name the file has and
# the tags it has, keeps its previews, and Messages says both. Synthetic:
# the file is read-only (0444), and renaming it back is refused.
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.xfail(strict=True, reason='the row shows a name the file no longer has')
def test_name_that_cant_be_put_back_is_shown(user, one_mp3, qtbot, tmp_path, monkeypatch, listed):
    model, path = one_mp3
    renamed = path.with_name('new.mp3')
    real = util.rename

    def refuse_back(oldpath, newpath):
        if newpath == str(path):
            raise util.RenameError(PermissionError(errno.EACCES, os.strerror(errno.EACCES), newpath),
                                   oldpath, newpath)
        return real(oldpath, newpath)

    monkeypatch.setattr('puddlestuff.util.rename', refuse_back)
    os.chmod(path, 0o444)
    stage_new_name_and_title(user, qtbot)
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: len(listed()) >= 1)
    user.activate()
    assert listed() == [('ERROR', f"Couldn't rename {renamed} back to {path}: Permission denied"),
                        ('ERROR', f"Couldn't write {renamed}: Permission denied")]
    assert on_disk(tmp_path) == ['music', 'music/new.mp3']
    assert title_on_disk(renamed) == ['Title 1']
    assert model.taginfo[0].filepath == str(renamed)
    assert model.previewMode
    assert [shown(user, 0, f) for f in ('__filename', 'title')] == [('new.mp3', 'italic'), ('New', 'bold')]


# tut3.txt: "Editing the **Filename** cell renames the file." The docs are
# silent on a name another file has: nothing is written, the title with it
# included, and puddletag says why.
def test_name_taken_writes_nothing(mainwin, make_audio, tmp_path, qtbot, user, listed):
    music = tmp_path / 'music'
    paths = [make_audio('01.mp3', music, title='Title 1'), make_audio('02.mp3', music, title='Title 2')]
    mainwin.openDir(str(music), False)
    model = mainwin._table.model()
    qtbot.waitUntil(lambda: model.rowCount() == 2)
    user.activate()
    mainwin._table.setFocus()
    stage_new_name_and_title(user, qtbot, '02.mp3')
    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: listed() == [('ERROR', f"Couldn't rename {paths[0]} to {paths[1]}: File exists")])
    user.activate()
    assert on_disk(tmp_path) == ['music', 'music/01.mp3', 'music/02.mp3']
    assert [title_on_disk(p) for p in paths] == [['Title 1'], ['Title 2']]
    assert [audio.filepath for audio in model.taginfo] == [str(p) for p in paths]
    assert model.previewMode
