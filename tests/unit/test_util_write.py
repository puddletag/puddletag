"""util.write, the table's per-file write, called directly: a file's staged
preview, which no window passes to it. Synthetic files.
"""
import errno
import os

import mutagen
import pytest

from puddlestuff import audioinfo, util


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_failed_write_keeps_the_preview(make_audio, tmp_path):
    path = make_audio('01.flac', tmp_path, title='One')
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {'title': ['Staged']}
    os.chmod(path, 0o444)
    with pytest.raises(PermissionError):
        util.write(tag, {'title': ['New']})
    assert tag.preview == {'title': ['Staged']}
    assert tag['title'] == ['One']
    assert mutagen.File(str(path))['title'] == ['One']


def test_write_over_a_preview(make_audio, tmp_path):
    path = make_audio('01.flac', tmp_path, title='One')
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {'title': ['Staged']}
    util.write(tag, {'title': ['New']})
    assert tag.preview == {}
    assert mutagen.File(str(path))['title'] == ['New']


# A write that moves the file's folder and then fails, at the file's own
# rename or at the save, moves the folder back. Called directly: in the
# window, the Filesystem dock reacts to the folder that vanished, after the
# command, so a strict xfail there ends in an error, not a failure.

# tut3.txt: "Editing a **Dirname** cell renames the file's folder, and every
# file in it moves along." When the file's own new name is taken there,
# nothing is renamed, and the error names the file's path and the one it
# was to get.
@pytest.mark.xfail(strict=True, reason='the folder keeps its new name while the file says the old one')
def test_folder_moved_back_when_the_name_is_taken(make_audio, tmp_path):
    music = tmp_path / 'music'
    path = make_audio('01.flac', music, title='One')
    make_audio('02.flac', music, title='Two')
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {}
    with pytest.raises(util.RenameError) as raised:
        util.write(tag, {'__dirname': 'Other', '__filename': '02.flac'})
    assert raised.value.errno == errno.EEXIST
    assert (raised.value.oldpath, raised.value.newpath) == (str(path), str(tmp_path / 'Other' / '02.flac'))
    assert sorted(os.listdir(tmp_path)) == ['music']
    assert sorted(os.listdir(music)) == ['01.flac', '02.flac']
    assert tag.filepath == str(path)
    assert mutagen.File(str(path))['title'] == ['One']


# tut3.txt: "Editing a **Dirname** cell renames the file's folder, and every
# file in it moves along." Undo: "If a file can't be written, puddletag says
# so as it does for any write": the folder moves back. Synthetic: the file
# is read-only (0444).
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.xfail(strict=True, reason='the folder keeps its new name while the file says the old one')
def test_folder_moved_back_when_the_tags_cant_be_saved(make_audio, tmp_path):
    music = tmp_path / 'music'
    path = make_audio('01.flac', music, title='One')
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {}
    os.chmod(path, 0o444)
    with pytest.raises(PermissionError):
        util.write(tag, {'__dirname': 'Other', 'title': ['New']})
    assert sorted(os.listdir(tmp_path)) == ['music']
    assert tag.filepath == str(path)
    assert tag['title'] == ['One']
    assert mutagen.File(str(path))['title'] == ['One']
