"""Writing tags on a disk that's full, in every format puddletag
registers, through util.write, the table's per-file write: the check for
free space before a write, the reason a write that runs out of space
gives, and the copy kept while a file is written. A limit on how big a
file may grow stands in for the disk filling up during a write (a write
past it fails with "File too large"), and the free space puddletag reads
is set by the test. Synthetic files and covers.
"""
import errno
import os

import pytest

from puddlestuff import audioinfo, constants, util
from test_saving_settings import disk_full

APEV2 = ['ape', 'apl', 'mpc', 'tta', 'wv']
ID3 = ['aiff', 'dff', 'dsf', 'mp3']
VORBIS = ['flac', 'ogg', 'opus']
FORMATS = sorted(APEV2 + ID3 + VORBIS + ['m4a', 'wma'])

# A JPEG's first bytes, then 64 KiB: no format checks the picture itself.
COVER = {'data': b'\xff\xd8\xff\xe0' + bytes(65536), 'description': 'Front', 'imagetype': 3,
         'mime': 'image/jpeg'}


def loaded(make_audio, ext, name='song'):
    """A file with the title Song, read as the table reads it."""
    path = make_audio(f'{name}.{ext}', title='Song')
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {}
    return path, tag


def no_room(monkeypatch):
    """The disk reports no free space (synthetic)."""
    monkeypatch.setattr(util, 'free_space', lambda path: 0)


def copies():
    """What the folder of the copies kept while files are written holds;
    [] when there is no such folder."""
    try:
        return sorted(os.listdir(constants.BACKUPDIR))
    except (AttributeError, FileNotFoundError):
        return []


@pytest.mark.parametrize('ext', FORMATS)
def test_write_that_doesnt_fit_is_refused(make_audio, monkeypatch, ext):
    # menus.txt, Write Previews: "A file that can't be written is left as
    # it was, its name included, and keeps its previews." and, in "When
    # something goes wrong": "when it hasn't, the file isn't written and
    # stays as it was".
    path, tag = loaded(make_audio, ext)
    before = path.read_bytes()
    names = sorted(os.listdir(path.parent))
    no_room(monkeypatch)
    with disk_full(len(before) + 1000):
        with pytest.raises(EnvironmentError) as raised:
            util.write(tag, {'__image': [COVER], 'title': ['New']})
    assert path.read_bytes() == before
    assert isinstance(raised.value, util.NoRoomError)
    assert (raised.value.errno, raised.value.free) == (errno.ENOSPC, 0)
    text = str(util.rename_error_msg(raised.value, str(path)))
    assert text.startswith(f'Not enough free space to write {path}: ') and text.endswith(' needed, 0 B free')
    assert (tag['title'], tag.images) == (['Song'], [])
    assert sorted(os.listdir(path.parent)) == names


BIGGER = dict(COVER, data=COVER['data'] + bytes(65536))
CHANGES = {
    'bigger_cover': ({'__image': [COVER]}, {'__image': [BIGGER]}),
    'cover': (None, {'__image': [COVER]}),
    'fields': (None, {f'field{n:03d}': ['v'] for n in range(200)}),
    'text': (None, {'comment': ['é' * 5000]}),
}


@pytest.mark.parametrize('change', sorted(CHANGES))
@pytest.mark.parametrize('ext', FORMATS)
def test_estimate_covers_what_the_write_adds(make_audio, ext, change):
    # "it checks that the file's disk has room for what the write adds"
    # (the growth can be 0: a FLAC's padding absorbs it).
    first, second = CHANGES[change]
    path, tag = loaded(make_audio, ext)
    if first is not None:
        util.write(tag, first)
    needed = util.room_needed(tag, second)
    size = path.stat().st_size
    util.write(tag, second)
    assert needed > 0
    assert path.stat().st_size - size <= needed


@pytest.mark.parametrize('ext', FORMATS)
def test_write_that_doesnt_grow_is_never_refused(make_audio, monkeypatch, ext):
    # "A write that doesn't make the tags bigger […] is never refused."
    path, tag = loaded(make_audio, ext)
    no_room(monkeypatch)
    util.write(tag, {'title': ['S']})
    assert audioinfo.Tag(str(path))['title'] == ['S']


def test_rename_alone_needs_no_room(make_audio, monkeypatch):
    # "A write that […] only renames the file, is never refused."
    path, tag = loaded(make_audio, 'mp3')
    before = path.read_bytes()
    no_room(monkeypatch)
    util.write(tag, {'__filename': 'new.mp3'})
    assert not path.exists()
    assert (path.parent / 'new.mp3').read_bytes() == before


def test_free_space_not_told_doesnt_stop_the_write(make_audio, monkeypatch):
    # A disk that can't tell its free space (synthetic).
    path, tag = loaded(make_audio, 'flac')
    monkeypatch.setattr(util, 'free_space', lambda path: None)
    util.write(tag, {'__image': [COVER]})
    assert len(audioinfo.Tag(str(path)).images) == 1


@pytest.mark.parametrize('case', ['answers', 'fails', 'no_size'])
def test_free_space_of_a_file_system(monkeypatch, tmp_path, case):
    # Synthetic answers from the file system.
    real = util.shutil.disk_usage(str(tmp_path))

    def fail(path):
        raise OSError(errno.EIO, os.strerror(errno.EIO))

    fake, expected = {
        'answers': (lambda path: real._replace(free=12345), 12345),
        'fails': (fail, None),
        'no_size': (lambda path: real._replace(total=0, free=0), None),
    }[case]
    monkeypatch.setattr(util.shutil, 'disk_usage', fake)
    assert util.free_space(str(tmp_path)) == expected


WRAPPED = {'aiff', 'dff', 'dsf', 'flac', 'mp3', 'wma'}


@pytest.mark.parametrize('ext', [
    pytest.param(ext, marks=pytest.mark.xfail(
        strict=True, reason='the reason reads error: [Errno 27] File too large, as mutagen wraps the OSError'))
    if ext in WRAPPED else ext
    for ext in FORMATS])
def test_disk_filling_during_the_write_gives_its_reason(make_audio, ext):
    # menus.txt Messages: "what it couldn't do, such as a file it couldn't
    # write […], and why". The limit is synthetic.
    path, tag = loaded(make_audio, ext)

    with disk_full(path.stat().st_size + 1000):
        with pytest.raises(OSError) as raised:
            util.write(tag, {'__image': [COVER]})

    assert (raised.value.errno, raised.value.strerror) == (errno.EFBIG, 'File too large')
    assert str(util.rename_error_msg(raised.value, str(path))) == f"Couldn't write {path}: File too large"
    assert tag['title'] == ['Song']
