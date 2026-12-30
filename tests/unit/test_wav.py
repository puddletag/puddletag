"""WAV files: a save adds an ID3 tag in a chunk of its own and leaves every
other chunk as it was, the sizes in a header that were wrong are corrected,
and a file whose sound the tag would land in is refused.

The files are synthetic, laid out by hand as the RIFF specification says
(Multimedia Programming Interface and Data Specifications 1.0, "Resource
Interchange File Format"): a chunk is a four-character id, a 32-bit
little-endian size, the data and, after odd-sized data, a zero byte the
size doesn't count; the RIFF chunk holds the form type, WAVE, and the
others. One test uses what ffmpeg writes to a pipe. Python's wave module
reads the sound back.
"""

import struct
import subprocess
import wave
from io import BytesIO

import mutagen.id3
import pytest

from puddlestuff import audioinfo

RATE = 8000
SOUND = bytes(range(1, 251)) * 32  # one second of 8-bit mono at 8 kHz
TILDES = b'~' * len(SOUND)  # a sound whose bytes also read as chunk ids
UNKNOWN = 0xFFFFFFFF  # the size ffmpeg gives when it can't go back to fill it in


def chunk(name, data, size=None):
    """A chunk; size is what its header says where that is wrong, and such
    a chunk gets no zero byte."""
    if size is not None:
        return name + struct.pack('<I', size) + data
    return name + struct.pack('<I', len(data)) + data + b'\0' * (len(data) % 2)


def riff(*chunks, size=None):
    body = b'WAVE' + b''.join(chunks)
    return b'RIFF' + struct.pack('<I', len(body) if size is None else size) + body


# PCM, one channel, the rate, bytes a second, bytes a frame, bits.
FMT = chunk(b'fmt ', struct.pack('<HHIIHH', 1, 1, RATE, RATE, 1, 8))
INFO = chunk(b'LIST', b'INFO' + chunk(b'INAM', b'Info title\0'))


def chunks(path):
    """The file's chunks, id and data, in order; fails unless the sizes fill
    the file exactly."""
    data = path.read_bytes()
    assert (data[:4], data[8:12]) == (b'RIFF', b'WAVE')
    assert struct.unpack('<I', data[4:8])[0] == len(data) - 8
    found = []
    at = 12
    while at < len(data):
        name, size = struct.unpack('<4sI', data[at : at + 8])
        assert at + 8 + size <= len(data)
        found.append((name, data[at + 8 : at + 8 + size]))
        at += 8 + size + size % 2
    assert at == len(data)
    return found


def make(tmp_path, data):
    path = tmp_path / 'song.wav'
    path.write_bytes(data)
    return path


def save(path, v2=4, **fields):
    tag = audioinfo.Tag(str(path))
    tag.update(fields)
    tag.save(v2=v2)


def fields(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


WHOLE = {
    'broadcast': [
        chunk(b'JUNK', bytes(28)),
        FMT,
        chunk(b'bext', b'Recorder' + bytes(594)),
        chunk(b'cue ', bytes(4)),
        chunk(b'data', SOUND),
        INFO,
    ],
    'odd': [FMT, chunk(b'data', SOUND[:-1]), chunk(b'xyz ', b'odd')],
    'plain': [FMT, chunk(b'data', SOUND)],
}
DATA = chunk(b'data', SOUND)
ODD = SOUND[:-1]
# The file, and the sound it holds.
WRONG = {
    'RIFF size too big': (riff(FMT, DATA, size=99999), SOUND),
    'RIFF size too small': (riff(FMT, DATA, size=36), SOUND),
    'cut short': (riff(FMT, chunk(b'data', SOUND[:5000], len(SOUND)), size=len(SOUND) + 36), SOUND[:5000]),
    'cut short, odd': (riff(FMT, chunk(b'data', SOUND[:4999], len(SOUND)), size=len(SOUND) + 36), SOUND[:4999]),
    'data size unknown': (riff(FMT, chunk(b'data', SOUND, UNKNOWN)), SOUND),
    'no zero byte': (riff(FMT, chunk(b'data', ODD, len(ODD))), ODD),
    'no zero byte, counted': (riff(FMT, chunk(b'data', ODD, len(ODD)), size=len(ODD) + 37), ODD),
    'sizes unknown': (riff(FMT, chunk(b'data', SOUND, UNKNOWN), size=UNKNOWN), SOUND),
}
REFUSED = {
    'data size 0': riff(FMT, chunk(b'data', SOUND, 0)),
    'data size 0, tildes': riff(FMT, chunk(b'data', TILDES, 0)),
    'data size too small': riff(FMT, chunk(b'data', SOUND, 4000)),
    'data size too small, tildes': riff(FMT, chunk(b'data', TILDES, 4000)),
    'never filled in': riff(FMT, chunk(b'data', SOUND, 0), size=36),
}


@pytest.mark.parametrize('v2', [3, 4])
@pytest.mark.parametrize('name', sorted(WHOLE))
def test_save_adds_only_the_tag(tmp_path, name, v2):
    # tags.txt: "In WAV files, puddletag reads and writes an ID3 tag, in a
    # chunk of its own, as in AIFF files." and "saving keeps them as they
    # are". Synthetic files and values. The ID3 spec's version byte follows
    # "ID3"; ID3v2.3 keeps the year in TYER, ID3v2.4 in TDRC.
    path = make(tmp_path, riff(*WHOLE[name]))
    before = chunks(path)
    save(path, v2=v2, title=['Söng'], year=['1999'])
    *others, (last, tag) = chunks(path)
    frames = mutagen.id3.ID3(BytesIO(tag), translate=False)
    assert (others, last, tag[:4]) == (before, b'id3 ', b'ID3' + bytes([v2]))
    assert (frames['TIT2'].text, str(frames['TYER' if v2 == 3 else 'TDRC'])) == (['Söng'], '1999')
    assert fields(path) == {'title': ['Söng'], 'year': ['1999']}
    save(path, v2=v2, title=['New'])
    again = chunks(path)
    assert (again[:-1], [name for name, data in again].count(b'id3 ')) == (before, 1)


@pytest.mark.parametrize('name', sorted(WHOLE))
def test_remove_tag_gives_back_the_file(tmp_path, name):
    # menus.txt, Remove Tag: "Removes the tags of selected files." Synthetic
    # files: the file is as it was before the tag.
    path = make(tmp_path, riff(*WHOLE[name]))
    save(path, title=['New'])
    audioinfo.Tag(str(path)).delete()
    assert (path.read_bytes(), fields(path)) == (riff(*WHOLE[name]), {})


def test_info_fields_arent_shown(tmp_path):
    # tags.txt: "The fields of a WAV file's LIST INFO chunk (INAM, IART and so
    # on), which some programs write instead, aren't shown". Synthetic file.
    path = make(tmp_path, riff(FMT, DATA, INFO))
    assert fields(path) == {}


def test_tag_chunk_in_capitals(tmp_path):
    # The docs are silent: some programs name the tag's chunk "ID3 " in
    # capitals. It is read, and a save keeps its name. Synthetic file.
    tag = BytesIO()
    frames = mutagen.id3.ID3()
    frames.add(mutagen.id3.TIT2(encoding=3, text=['Capitals']))
    frames.save(tag)
    path = make(tmp_path, riff(FMT, DATA, chunk(b'ID3 ', tag.getvalue())))
    assert fields(path) == {'title': ['Capitals']}
    save(path, title=['New'])
    assert ([name for name, data in chunks(path)], fields(path)) == ([b'fmt ', b'data', b'ID3 '], {'title': ['New']})


@pytest.mark.parametrize('v2', [3, 4])
@pytest.mark.parametrize('name', sorted(WRONG))
def test_wrong_sizes_are_corrected(tmp_path, name, v2):
    # tags.txt: "When the sizes in a WAV file's header are wrong, as ffmpeg
    # leaves them when it writes to a pipe or as in a recording cut short,
    # saving corrects them". Synthetic files. Before, each save added a tag.
    data, sound = WRONG[name]
    path = make(tmp_path, data)
    save(path, v2=v2, title=['One'])
    save(path, v2=v2, title=['Two'])
    found = chunks(path)
    assert [name for name, data in found] == [b'fmt ', b'data', b'id3 ']
    assert (found[1], fields(path)) == ((b'data', sound), {'title': ['Two']})
    with wave.open(str(path)) as audio:
        assert audio.readframes(audio.getnframes()) == sound


@pytest.mark.parametrize('name', sorted(REFUSED))
def test_tag_that_would_land_in_the_sound_is_refused(tmp_path, name):
    # tags.txt: "a file whose header gives less sound than it holds isn't
    # saved, and Messages says why". Synthetic files.
    path = make(tmp_path, REFUSED[name])
    with pytest.raises(OSError) as raised:
        save(path, title=['New'])
    assert (raised.value.strerror, raised.value.filename) == (
        'its header gives wrong sizes, so the tag would land in its sound',
        str(path),
    )
    assert path.read_bytes() == REFUSED[name]


@pytest.mark.parametrize('name', ['data size unknown', 'sizes unknown'])
def test_length_when_the_header_gives_no_size(tmp_path, name):
    # tags.txt, __length: the length "in MM:SS format". The file holds 8000
    # bytes at 8000 a second. Synthetic files.
    path = make(tmp_path, WRONG[name][0])
    assert audioinfo.Tag(str(path))['__length'] == '00:01'


def test_wav_ffmpeg_wrote_to_a_pipe(tmp_path, make_audio):
    # tags.txt: the sizes in a WAV file's header are wrong "as ffmpeg leaves
    # them when it writes to a pipe", and saving corrects them. make_audio
    # comes first: it skips the test when ffmpeg isn't installed.
    whole = make_audio('whole.wav', seconds=2)
    out = subprocess.run(
        ['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', str(whole), '-f', 'wav', '-'],
        check=True,
        capture_output=True,
    ).stdout
    piped = tmp_path / 'piped.wav'
    piped.write_bytes(out)
    assert piped.read_bytes()[4:8] == b'\xff' * 4  # the test means nothing without it
    assert audioinfo.Tag(str(piped))['__length'] == '00:02'
    save(piped, title=['New'])
    assert fields(piped) == {'title': ['New']}
    with wave.open(str(whole)) as expected, wave.open(str(piped)) as got:
        assert (got.getparams(), got.readframes(got.getnframes())) == (
            expected.getparams(),
            expected.readframes(expected.getnframes()),
        )


def test_list_info_fields_read_when_no_id3_tag_and_saved_to_id3(tmp_path):
    info_chunk = chunk(
        b'LIST',
        b'INFO'
        + chunk(b'INAM', b'Info Title\0')
        + chunk(b'IART', b'Info Artist\0')
        + chunk(b'IPRD', b'Info Album\0')
        + chunk(b'ICRD', b'2024\0')
        + chunk(b'IGNR', b'Jazz\0')
        + chunk(b'ITRK', b'3\0')
        + chunk(b'ICMT', b'Info Comment\0'),
    )
    path = make(tmp_path, riff(FMT, chunk(b'data', SOUND), info_chunk))
    tag = audioinfo.Tag(str(path))
    expected = {
        'title': ['Info Title'],
        'artist': ['Info Artist'],
        'album': ['Info Album'],
        'year': ['2024'],
        'genre': ['Jazz'],
        'track': ['3'],
        'comment': ['Info Comment'],
    }
    assert {k: tag[k] for k in expected} == expected

    tag.save()
    assert fields(path) == expected
    assert any(name == b'LIST' and data.startswith(b'INFO') for name, data in chunks(path))


def test_list_info_ignored_when_id3_tag_exists(tmp_path):
    info_chunk = chunk(b'LIST', b'INFO' + chunk(b'INAM', b'Info Title\0') + chunk(b'IART', b'Info Artist\0'))
    path = make(tmp_path, riff(FMT, chunk(b'data', SOUND), info_chunk))
    save(path, title=['ID3 Title'])
    assert fields(path) == {'title': ['ID3 Title']}
