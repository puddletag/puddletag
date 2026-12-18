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
    monkeypatch.setattr(util, 'free_space', lambda path: 0, raising=False)


def copies():
    """What the folder of the copies kept while files are written holds;
    [] when there is no such folder."""
    try:
        return sorted(os.listdir(constants.BACKUPDIR))
    except (AttributeError, FileNotFoundError):
        return []


@pytest.mark.xfail(strict=True, reason="a write that runs out of space changes the file (it grows, or loses its tags) instead of being refused")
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
