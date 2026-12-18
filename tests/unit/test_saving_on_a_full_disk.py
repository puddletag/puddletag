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


@pytest.mark.parametrize('ext', FORMATS)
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


@pytest.mark.parametrize('ext', FORMATS)
def test_copy_puts_the_file_back(clean_profile, make_audio, monkeypatch, ext):
    # preferences.txt, Keep a copy of each file while its tags are written:
    # "When the write fails, because the disk filled up say, the file gets
    # back what it held and its modification time." and menus.txt: "A file
    # that can't be written is left as it was". The time and the cover are
    # synthetic.
    monkeypatch.setattr(util, 'keep_copies', True)
    path, tag = loaded(make_audio, ext)
    os.utime(path, (1_000_000_000, 1_000_000_000))
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    with disk_full(len(before) + 1000):
        with pytest.raises(EnvironmentError):
            util.write(tag, {'__image': [COVER], 'title': ['New']})
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert copies() == []
    assert tag['title'] == ['Song']


def test_copy_is_kept_while_the_file_is_written(clean_profile, make_audio, monkeypatch):
    # preferences.txt, Keep a copy of each file while its tags are written:
    # "puddletag copies each file into ``~/.local/state/puddletag/backups``
    # before it writes the file's tags […], and deletes the copy once the
    # write is done."
    monkeypatch.setattr(util, 'keep_copies', True)
    path, tag = loaded(make_audio, 'flac')
    before = path.read_bytes()
    seen = []
    real = type(tag).save

    def spy(self, *args, **kwargs):
        [folder] = copies()
        inside = os.path.join(constants.BACKUPDIR, folder)
        with open(os.path.join(inside, 'song.flac'), 'rb') as copy, open(os.path.join(inside, 'path'), 'rb') as named:
            seen.append((sorted(os.listdir(inside)), copy.read(), named.read()))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(tag), 'save', spy)
    util.write(tag, {'title': ['New']})
    assert seen == [(['path', 'song.flac'], before, os.fsencode(str(path)))]
    assert copies() == []
    assert audioinfo.Tag(str(path))['title'] == ['New']


def test_no_copy_when_the_preference_is_off(clean_profile, make_audio, monkeypatch):
    # preferences.txt, Keep a copy of each file while its tags are written:
    # "Off by default".
    path, tag = loaded(make_audio, 'flac')
    seen = []
    real = type(tag).save

    def spy(self, *args, **kwargs):
        seen.append(copies())
        return real(self, *args, **kwargs)

    monkeypatch.setattr(type(tag), 'save', spy)
    util.write(tag, {'title': ['New']})
    assert seen == [[]]


@pytest.mark.parametrize('kind', ['hard', 'symbolic'])
def test_put_back_through_a_link(clean_profile, make_audio, monkeypatch, kind):
    # Docs silent: a file that's a link is put back as the file it points
    # to, its mode kept. The file and its mode are synthetic.
    real, _ = loaded(make_audio, 'mp3', 'real')
    os.chmod(real, 0o640)
    link = real.with_name('link.mp3')
    if kind == 'hard':
        os.link(real, link)
    else:
        os.symlink(real, link)
    tag = audioinfo.Tag(str(link))
    tag.library = None
    tag.preview = {}
    before = real.read_bytes()
    monkeypatch.setattr(util, 'keep_copies', True)
    with disk_full(len(before) + 1000):
        with pytest.raises(EnvironmentError):
            util.write(tag, {'__image': [COVER]})
    assert real.read_bytes() == before
    if kind == 'symbolic':
        assert os.path.islink(link)
        assert os.readlink(link) == str(real)
    else:
        assert os.stat(link).st_ino == os.stat(real).st_ino
    assert os.stat(real).st_mode & 0o777 == 0o640


def test_copy_that_doesnt_fit_refuses_the_write(clean_profile, make_audio, monkeypatch):
    # preferences.txt, Keep a copy of each file while its tags are written:
    # "A write is refused when the disk of the copies hasn't room for the
    # file." The free space is synthetic.
    monkeypatch.setattr(util, 'keep_copies', True)
    monkeypatch.setattr(util, 'free_space', lambda p: 0 if str(p).startswith(constants.BACKUPDIR) else 10 ** 12)
    path, tag = loaded(make_audio, 'flac')
    before = path.read_bytes()
    with pytest.raises(util.NoRoomError) as raised:
        util.write(tag, {'title': ['New']})
    assert path.read_bytes() == before
    assert copies() == []
    assert raised.value.folder == constants.BACKUPDIR
    text = str(util.rename_error_msg(raised.value, str(path)))
    assert text.startswith(f'Not enough free space in {constants.BACKUPDIR} for a copy of {path}: ')
    assert text.endswith(' needed, 0 B free')


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_copy_that_cant_be_made_refuses_the_write(clean_profile, make_audio, monkeypatch):
    # Docs silent: a write whose copy can't be made is refused and says why.
    monkeypatch.setattr(util, 'keep_copies', True)
    path, tag = loaded(make_audio, 'flac')
    before = path.read_bytes()
    os.makedirs(constants.BACKUPDIR)
    os.chmod(constants.BACKUPDIR, 0o555)
    try:
        with pytest.raises(util.CopyError) as raised:
            util.write(tag, {'title': ['New']})
    finally:
        os.chmod(constants.BACKUPDIR, 0o755)
    assert path.read_bytes() == before
    assert str(util.rename_error_msg(raised.value, str(path))) == (
        f"Couldn't keep a copy of {path} in {constants.BACKUPDIR}, so it isn't written: Permission denied")


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_file_that_cant_be_put_back_keeps_its_copy(clean_profile, make_audio, monkeypatch, listed):
    # Docs silent: a file that can't be put back as it was keeps its copy,
    # and the message names it. The failure is synthetic: the save damages
    # the file, makes it read-only and fails.
    monkeypatch.setattr(util, 'keep_copies', True)
    path, tag = loaded(make_audio, 'flac')
    before = path.read_bytes()

    def fail(self, *args, **kwargs):
        with open(self.filepath, 'r+b') as f:
            f.write(b'\0' * 64)
        os.chmod(self.filepath, 0o444)
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), self.filepath)

    monkeypatch.setattr(type(tag), 'save', fail)
    try:
        with pytest.raises(OSError):
            util.write(tag, {'title': ['New']})
    finally:
        os.chmod(path, 0o644)
    [folder] = copies()
    copy = os.path.join(constants.BACKUPDIR, folder, 'song.flac')
    with open(copy, 'rb') as f:
        assert f.read() == before
    assert ('ERROR', f"Couldn't put {path} back as it was before the write: Permission denied. "
                     f"The file as it was is kept as {copy}") in listed()
