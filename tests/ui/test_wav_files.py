"""WAV files in the main window: a folder lists them, a cell edit saves an
ID3 tag in them, and a WAV whose tag can't be saved is named in Messages.
Synthetic files: WAVs from make_audio, and small ones laid out by hand as
the RIFF specification says (a chunk is a four-character id, a 32-bit
little-endian size and the data; the RIFF chunk holds the form type and
the others).
"""

import struct
import wave

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from puddlestuff import audioinfo

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier

SOUND = bytes(range(1, 251)) * 32  # one second of 8-bit mono at 8 kHz
UNKNOWN = 0xFFFFFFFF  # the size ffmpeg gives when it writes to a pipe


def chunk(name, data, size=None):
    """A chunk of even-sized data; size is what its header says where that
    is wrong."""
    return name + struct.pack('<I', len(data) if size is None else size) + data


def riff(form, *chunks, size=None, name=b'RIFF'):
    body = form + b''.join(chunks)
    return name + struct.pack('<I', len(body) if size is None else size) + body


# PCM, one channel, 8000 a second, 8000 bytes a second, 1 byte a frame, 8 bits.
FMT = chunk(b'fmt ', struct.pack('<HHIIHH', 1, 1, 8000, 8000, 1, 8))


def load(mainwin, qtbot, user, folder, names):
    """Opens the folder and waits for its rows."""
    mainwin.openDir(str(folder), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: [audio.filename for audio in table.model().taginfo] == names)
    user.activate()
    table.setFocus()
    return table


def edit(user, qtbot, row, field, text, done):
    """Types text into the row's cell, presses Enter and waits until done()."""
    user.double_click_cell(user.cell(row, field))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(done)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def in_table(table, row=0):
    return audioinfo.usertags(table.model().taginfo[row])


def sound(path):
    with wave.open(str(path)) as file:
        return file.readframes(file.getnframes())


def test_folder_lists_its_wav_files(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Open Folder: "An audio file puddletag can't read [...] isn't
    # listed: Messages names it" and "A file of another kind, such as a cover
    # [...], is left out without a message". tags.txt: "WAV files over 4 GB
    # (RF64 and BW64) aren't opened." Synthetic files: other RIFF files
    # (a video and a picture) and an RF64 WAV.
    music = tmp_path / 'music'
    make_audio('01.wav', music, title='Song')
    make_audio('02.mp3', music, title='Other')
    (music / 'clip.avi').write_bytes(riff(b'AVI ', chunk(b'LIST', b'hdrl' + bytes(100))))
    (music / 'cover.webp').write_bytes(riff(b'WEBP', chunk(b'VP8 ', bytes(100))))
    long = riff(b'WAVE', chunk(b'ds64', bytes(28)), FMT, chunk(b'data', SOUND, UNKNOWN), size=UNKNOWN, name=b'RF64')
    (music / 'long.wav').write_bytes(long)
    table = load(mainwin, qtbot, user, music, ['01.wav', '02.mp3'])
    assert in_table(table) == {'title': ['Song']}
    [(level, text)] = listed()
    assert level == 'WARNING'
    assert text.startswith(f"Couldn't read {music / 'long.wav'}, so it isn't loaded: ")


@pytest.mark.parametrize(
    'data',
    [
        riff(b'WAVE', FMT, chunk(b'data', SOUND, UNKNOWN), size=UNKNOWN),
        riff(b'WAVE', FMT, chunk(b'data', SOUND)),
    ],
    ids=['written to a pipe', 'whole'],
)
def test_edit_a_wav_file(mainwin, tmp_path, qtbot, user, listed, data):
    # tags.txt: "In WAV files, puddletag reads and writes an ID3 tag, in a
    # chunk of its own, as in AIFF files. [...] When the sizes in a WAV
    # file's header are wrong, as ffmpeg leaves them when it writes to a pipe
    # or as in a recording cut short, saving corrects them". menus.txt, Undo:
    # "Undoes the last edit." Synthetic files: a WAV written to a pipe, with
    # no sizes, and a whole one.
    music = tmp_path / 'music'
    music.mkdir()
    path = music / '01.wav'
    path.write_bytes(data)
    table = load(mainwin, qtbot, user, music, ['01.wav'])
    assert table.model().taginfo[0]['__length'] == '00:01'
    edit(user, qtbot, 0, 'title', 'Song', lambda: in_file(path) == {'title': ['Song']})
    assert in_table(table) == {'title': ['Song']}
    assert sound(path) == SOUND
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: in_file(path) == {})
    assert in_table(table) == {}
    assert sound(path) == SOUND
    assert listed() == []


def test_a_wav_file_that_cant_be_tagged_is_named(mainwin, tmp_path, qtbot, user, listed):
    # tags.txt: "a file whose header gives less sound than it holds isn't
    # saved, and Messages says why". menus.txt, Write Previews: "A file that
    # can't be written is left as it was". Synthetic file: a data chunk of
    # size 0 followed by the sound.
    music = tmp_path / 'music'
    music.mkdir()
    path = music / '01.wav'
    data = riff(b'WAVE', FMT, chunk(b'data', SOUND, 0), size=36)
    path.write_bytes(data)
    table = load(mainwin, qtbot, user, music, ['01.wav'])
    edit(user, qtbot, 0, 'title', 'Song', lambda: listed() != [])
    assert listed() == [
        ('ERROR', f"Couldn't write {path}: its header gives wrong sizes, so the tag would land in its sound")
    ]
    assert in_table(table) == {}
    assert path.read_bytes() == data
    assert not user.action('&Undo').isEnabled()


def test_rename_a_wav_file(mainwin, tmp_path, qtbot, user, listed):
    # tut3.txt: "Editing the **Filename** cell renames the file." A WAV that
    # can't be tagged can still be renamed (#644: a user only wants to load
    # and rename WAV files). Synthetic file, as in the test above.
    music = tmp_path / 'music'
    music.mkdir()
    path = music / '01.wav'
    data = riff(b'WAVE', FMT, chunk(b'data', SOUND, 0), size=36)
    path.write_bytes(data)
    table = load(mainwin, qtbot, user, music, ['01.wav'])
    edit(user, qtbot, 0, '__filename', 'Song.wav', lambda: not path.exists())
    assert (music / 'Song.wav').read_bytes() == data
    assert table.model().taginfo[0].filename == 'Song.wav'
    assert listed() == []
