"""util.write, the table's per-file write, called directly: a file's staged
preview, which no window passes to it, and what it returns for Undo, for
every field name that sets another field. Synthetic files.
"""

import errno
import os

import mutagen
import pytest

from puddlestuff import audioinfo, util
from test_covers import ID3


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


def loaded(make_audio, ext, fields):
    """A file with these fields, saved by puddletag, and its tag."""
    path = make_audio('song.' + ext, title='One')
    tag = audioinfo.Tag(str(path))
    tag.update(fields)
    tag.save()
    tag = audioinfo.Tag(str(path))
    tag.library = None
    tag.preview = {}
    return path, tag


# Names whose edit changes a field of another name (tags.txt): the old names
# MP4, WMA and APEv2 fields had ("writing those still sets them"), "writing
# track as 3/12, or discnumber as 1/2, sets both" in MP4, and __total, "what
# follows the slash in the track field". Synthetic values.
SETS_ANOTHER_FIELD = [
    ('ape', {'albumartist': ['Old']}, {'album artist': ['New']}),
    ('ape', {'discnumber': ['1']}, {'disc': ['2']}),
    ('flac', {'track': ['3/12', '4/12']}, {'__total': '15'}),
    ('m4a', {'discnumber': ['1'], 'totaldiscs': ['2']}, {'discnumber': ['2/3']}),
    ('m4a', {'discnumber': ['1']}, {'disc': ['2']}),
    ('m4a', {'itunescompilationflag': ['1']}, {'partofcompilation': ['0']}),
    ('m4a', {'itunescomposersortorder': ['Old']}, {'composersortorder': ['New']}),
    ('m4a', {'performersortorder': ['Old']}, {'artistsortorder': ['New']}),
    ('m4a', {'track': ['3'], 'totaltracks': ['12']}, {'track': ['5/9']}),
    ('m4a', {'track': ['3']}, {'track': ['5/9']}),
    ('m4a', {'unsyncedlyrics': ['Old']}, {'lyrics': ['New']}),
    ('wma', {'arranger': ['Old']}, {'remixer': ['New']}),
    ('wma', {'author': ['Old']}, {'originallyricist': ['New']}),
    ('wma', {'comment': ['Old']}, {'comment:': ['New']}),
    ('wma', {'encodingsettings': ['Old']}, {'encodersettings': ['New']}),
    ('wma', {'filename': ['Old']}, {'originalfilename': ['New']}),
    ('wma', {'organization': ['Old']}, {'label': ['New']}),
    ('wma', {'producer': ['Old']}, {'engineer': ['New']}),
    ('wma', {'setsubtitle': ['Old']}, {'album_subtitle': ['New']}),
    ('wma', {'unsyncedlyrics': ['Old']}, {'lyrics': ['New']}),
    ('wma', {'version': ['Old']}, {'subtitle': ['New']}),
    ('wma', {'wwwsource': ['Old']}, {'wwwaudiosource': ['New']}),
]
IDS = [f'{ext}-{"+".join(fields)}-{"+".join(edit)}' for ext, fields, edit in SETS_ANOTHER_FIELD]


@pytest.mark.parametrize('ext, fields, edit', SETS_ANOTHER_FIELD, ids=IDS)
def test_undo_puts_back_a_field_set_under_another_name(make_audio, ext, fields, edit):
    # "Undoes the last edit" (menus.txt).
    path, tag = loaded(make_audio, ext, fields)
    before = {'title': ['One'], **fields}
    assert audioinfo.usertags(tag) == before
    undo = util.write(tag, edit)
    assert audioinfo.usertags(audioinfo.Tag(str(path))) != before
    util.write(tag, undo)
    assert audioinfo.usertags(audioinfo.Tag(str(path))) == before
    assert audioinfo.usertags(tag) == before


def test_undo_removes_a_field_added_under_another_name(make_audio):
    path, tag = loaded(make_audio, 'm4a', {})
    undo = util.write(tag, {'disc': ['2']})
    assert audioinfo.Tag(str(path))['discnumber'] == ['2']
    util.write(tag, undo)
    assert audioinfo.usertags(audioinfo.Tag(str(path))) == {'title': ['One']}
    assert audioinfo.usertags(tag) == {'title': ['One']}


# menus.txt, Write Previews: "A file that can't be written is left as it
# was". The table shows what the tag holds, so that stays too.
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_failed_write_keeps_a_field_set_under_another_name(make_audio):
    path, tag = loaded(make_audio, 'm4a', {'discnumber': ['1']})
    os.chmod(path, 0o444)
    with pytest.raises(PermissionError):
        util.write(tag, {'disc': ['2']})
    assert audioinfo.usertags(tag) == {'title': ['One'], 'discnumber': ['1']}
    assert audioinfo.usertags(audioinfo.Tag(str(path))) == {'title': ['One'], 'discnumber': ['1']}


# menus.txt, Write Previews: "A file that can't be written is left as it
# was", so what failed to be written doesn't come with the next write.
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.parametrize('ext', sorted([*ID3, 'flac', 'm4a']))
def test_failed_save_leaves_nothing_for_the_next(make_audio, ext):
    path, tag = loaded(make_audio, ext, {})
    os.chmod(path, 0o444)
    with pytest.raises(PermissionError):
        util.write(tag, {'genre': ['Rock'], 'mood': ['Added']})
    os.chmod(path, 0o644)
    util.write(tag, {'title': ['Next']})
    assert audioinfo.usertags(audioinfo.Tag(str(path))) == {'title': ['Next']}


# A write that moves the file's folder and then fails, at the file's own
# rename or at the save, moves the folder back. Called directly: in the
# window, the Filesystem dock reacts to the folder that vanished, after the
# command, so a strict xfail there ends in an error, not a failure.


# tut3.txt: "Editing a **Dirname** cell renames the file's folder, and every
# file in it moves along." When the file's own new name is taken there,
# nothing is renamed, and the error names the file's path and the one it
# was to get.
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
