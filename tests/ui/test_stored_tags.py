"""The Stored Tags window (menus.txt: "The Stored Tags dialog displays the
Tags of the currently selected files as stored on disk"), shown from the
Windows menu as a user shows it. Synthetic files.
"""

import logging
import os

import mutagen.apev2
import mutagen.id3
import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication, QLabel

from puddlestuff.mainwin.storedtags import StoredTags

pytestmark = pytest.mark.ui

Key = Qt.Key


@pytest.fixture
def loaded(mainwin, make_audio, tmp_path, qtbot, user):
    """Two MP3s titled One and Two, listed, with Stored Tags shown and the
    first file selected."""
    music = tmp_path / 'music'
    paths = [make_audio('01.mp3', music, title='One'), make_audio('02.mp3', music, title='Two')]
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 2)
    user.activate()
    user.click_menu('Stored Tags')
    [dock] = mainwin.findChildren(StoredTags)
    qtbot.waitUntil(dock.isVisible)
    user.click_cell(user.cell(0, 'title'))
    qtbot.waitUntil(lambda: labels(dock) == ['ID3v2.4', 'title:', 'One'])
    return dock, paths


def labels(dock):
    """The dock's text, in the order it's laid out: each tag's name, then its
    fields and values."""
    return [label.text() for label in dock.findChildren(QLabel)]


def bold(dock):
    return [label.text() for label in dock.findChildren(QLabel) if label.font().bold()]


def with_damaged_ape(path, damage):
    """The MP3 with an APEv2 tag (title Ape) added, then damaged."""
    ape = mutagen.apev2.APEv2()
    ape['Title'] = 'Ape'
    ape.save(str(path))
    path.write_bytes(damage(path.read_bytes()))


def shown_stored_tags(mainwin, folder, qtbot, user):
    """The folder's one file listed and selected, with Stored Tags shown."""
    mainwin.openDir(str(folder), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_menu('Stored Tags')
    [dock] = mainwin.findChildren(StoredTags)
    qtbot.waitUntil(dock.isVisible)
    user.click_cell(user.cell(0, 'title'))
    return dock


def item_too_long(data):
    # The item's size, 4 bytes little-endian, 8 bytes before its key.
    item = data.rindex(b'Title\0Ape') - 8
    return data[:item] + b'\xff\xff\xff\x7f' + data[item + 4 :]


def tag_too_short(data):
    # The tag's size in its footer, 20 bytes before the file's end: 5 is less
    # than the footer itself. mutagen raises a ValueError of Python's own.
    return data[:-20] + b'\x05\x00\x00\x00' + data[-16:]


def title_not_utf8(data):
    return data.replace(b'Title\0Ape', b'Title\0\xe9pe')


def test_every_tag_in_the_file_is_listed(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt: "displays the Tags of the currently selected files as stored
    # on disk". The order is the docs' silence: the tag puddletag reads first,
    # then the others as the file holds them. Synthetic file.
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music, artist='V2 artist', title='V2 title')
    # APEv2 first: saved the other way round, mutagen leaves the ID3v1 tag
    # where it can no longer be found.
    ape = mutagen.apev2.APEv2()
    ape['Artist'] = 'Ape artist'
    ape['Title'] = 'Ape title'
    ape.save(str(path))
    mutagen.id3.ID3(str(path)).save(v1=2, v2_version=3)
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_menu('Stored Tags')
    [dock] = mainwin.findChildren(StoredTags)
    qtbot.waitUntil(dock.isVisible)
    user.click_cell(user.cell(0, 'title'))
    expected = [
        'ID3v2.3',
        'artist:',
        'V2 artist',
        'title:',
        'V2 title',
        'ID3v1.1',
        'artist:',
        'V2 artist',
        'title:',
        'V2 title',
        'APEv2',
        'artist:',
        'Ape artist',
        'title:',
        'Ape title',
    ]
    qtbot.waitUntil(lambda: labels(dock) == expected)
    assert bold(dock) == ['ID3v2.3', 'ID3v1.1', 'APEv2']


@pytest.mark.parametrize(
    'damage, reason',
    [
        (item_too_long, 'APEBadItemError'),
        (tag_too_short, 'read length must be non-negative or -1'),
        (title_not_utf8, "'utf-8' codec can't decode byte 0xe9 in position 0: invalid continuation byte"),
    ],
    ids=['item-too-long', 'tag-too-short', 'title-not-utf8'],
)
def test_damaged_tag_is_shown_with_the_reason(mainwin, make_audio, tmp_path, qtbot, user, listed, damage, reason):
    # menus.txt: "displays the Tags of the currently selected files as stored
    # on disk". The docs are silent about a tag that can't be read: the
    # window names it and says why, and Messages only keeps a debug line (a
    # warning would open it at each selection). Synthetic: a damaged APEv2 tag.
    path = make_audio('01.mp3', tmp_path / 'music', title='V2')
    with_damaged_ape(path, damage)
    dock = shown_stored_tags(mainwin, path.parent, qtbot, user)
    qtbot.waitUntil(lambda: labels(dock) == ['ID3v2.4', 'title:', 'V2', 'APEv2', reason])
    assert bold(dock) == ['ID3v2.4', 'APEv2']
    assert [m for m in listed() if m[0] == 'WARNING' or m[0] == 'ERROR'] == []
    assert ('DEBUG', f"Couldn't read the APEv2 tag of {path}") in listed(logging.DEBUG)


def test_broken_id3v2_header_is_shown_with_the_reason(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs are silent about a tag that can't be read, as above. Synthetic:
    # an ID3v2.4 header whose size isn't synchsafe in front of a .wv file's
    # APEv2 tag.
    path = make_audio('01.wv', tmp_path / 'music', title='Ape')
    path.write_bytes(b'ID3\x04\x00\x00\xff\xff\xff\xff' + bytes(10) + path.read_bytes())
    dock = shown_stored_tags(mainwin, path.parent, qtbot, user)
    qtbot.waitUntil(lambda: labels(dock) == ['APEv2', 'title:', 'Ape', 'ID3v2.4', 'Header size not synchsafe'])
    assert bold(dock) == ['APEv2', 'ID3v2.4']


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read a file without permissions')
def test_file_that_cant_be_read(loaded, qtbot, user):
    # The docs are silent about a file puddletag can't read; this is what the
    # dock should show instead of failing: the error, in bold.
    dock, paths = loaded
    os.chmod(paths[1], 0)
    try:
        user.click_cell(user.cell(1, 'title'))
        qtbot.waitUntil(lambda: labels(dock) == ['Error', 'Permission denied'])
    finally:
        os.chmod(paths[1], 0o644)
    assert bold(dock) == ['Error']


def test_file_that_isnt_audio_any_more(loaded, qtbot, user):
    # The docs are silent about a listed file that was overwritten; the dock
    # should show the error, in bold. Synthetic: 4096 zero bytes.
    dock, paths = loaded
    paths[1].write_bytes(b'\0' * 4096)
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: labels(dock) == ['Error', "can't sync to MPEG frame"])
    assert bold(dock) == ['Error']


def test_m4a_that_isnt_audio_any_more(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs are silent about a listed file that was emptied, as for the
    # MP3 above; the dock should show the error, in bold. Synthetic: the file
    # is emptied.
    path = make_audio('01.m4a', tmp_path / 'music', title='One')
    mainwin.openDir(str(path.parent), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_menu('Stored Tags')
    [dock] = mainwin.findChildren(StoredTags)
    qtbot.waitUntil(dock.isVisible)
    path.write_bytes(b'')
    user.click_cell(user.cell(0, 'title'))
    qtbot.waitUntil(lambda: labels(dock) == ['Error', 'not a MP4 file'])
    assert bold(dock) == ['Error']


def test_file_removed_after_it_was_listed(loaded, qtbot, user):
    # The docs are silent about a listed file deleted behind puddletag's
    # back; the dock empties, with no dialog (the guard fails the test on one).
    dock, paths = loaded
    paths[1].unlink()
    user.click_cell(user.cell(1, 'title'))
    qtbot.waitUntil(lambda: labels(dock) == [])


def test_wheel_scrolls_sideways_without_a_vertical_bar(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does: with the contents wider
    # than the dock and no vertical bar, a wheel notch scrolls sideways,
    # 120 // 5 pixels. Synthetic: a 2000-character album.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, title='One', album='x' * 2000)
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_menu('Stored Tags')
    [dock] = mainwin.findChildren(StoredTags)
    qtbot.waitUntil(dock.isVisible)
    dock.resize(150, 600)
    user.click_cell(user.cell(0, 'title'))
    h, v = dock.horizontalScrollBar(), dock.verticalScrollBar()
    qtbot.waitUntil(lambda: h.isVisible() and not v.isVisible())
    before = h.value()
    # qtbot can't make a QWheelEvent, so it goes straight to the viewport.
    pos = QPointF(dock.viewport().rect().center())
    QApplication.sendEvent(
        dock.viewport(),
        QWheelEvent(
            pos,
            QPointF(dock.viewport().mapToGlobal(pos.toPoint())),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )
    assert h.value() == before + 24
