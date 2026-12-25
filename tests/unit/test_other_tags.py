"""A second tag in a file, besides the one puddletag reads and writes: an
APEv2 or ID3v1 tag in an MP3, an ID3 tag in a FLAC file. What __tag lists
(tags.txt), what the Stored Tags window reads (menus.txt: "the Tags of the
currently selected files as stored on disk", through
tag_versions.tag_values), and the Update From Tag function (function.txt).

Synthetic files and tags.
"""

import mutagen.apev2
import mutagen.id3
import pytest

from puddlestuff import audioinfo
from puddlestuff.audioinfo import tag_versions
from puddlestuff.findfunc import Function, apply_actions


def ape_with_id3v1(make_audio):
    """A Monkey's Audio file with an ID3v1 tag after its APEv2 one."""
    path = make_audio('song.ape', title='Own title')
    with open(path, 'ab') as f:
        f.write(mutagen.id3.MakeID3v1({'TIT2': mutagen.id3.TIT2(encoding=3, text=['ID3 title'])}))
    return path


def mp3_with_apev2(make_audio):
    """An MP3 with ID3v2.4 and ID3v1 tags, as puddletag saves it, and an
    APEv2 tag before the ID3v1 one, which ends the file."""
    path = make_audio('song.mp3', title='ID3 title', artist='ID3 artist')
    apev2 = mutagen.apev2.APEv2()
    apev2.update({'Title': 'APE title', 'Artist': 'APE artist', 'Album': 'APE album'})
    apev2.save(str(path))
    audioinfo.Tag(str(path)).save()  # adds ID3v1, "Create an ID3v1 tag" (preferences.txt)
    return path


def flac_with_id3(make_audio):
    """A FLAC file with an ID3v2.4 tag before its VorbisComment."""
    path = make_audio('song.flac', title='Vorbis title')
    id3 = mutagen.id3.ID3()
    id3.add(mutagen.id3.TIT2(encoding=3, text=['ID3 title']))
    id3.add(mutagen.id3.TPE1(encoding=3, text=['ID3 artist', 'ID3 other']))
    id3.add(mutagen.id3.TALB(encoding=3, text=['ID3 album']))
    id3.save(str(path))
    return path


def ending_in_apev2(name):
    """Makes a file with its format's own tag and an APEv2 tag at its end."""

    def make(make_audio):
        path = make_audio(name, title='Own title')
        apev2 = mutagen.apev2.APEv2()
        apev2.update({'Title': 'APE title'})
        apev2.save(str(path))
        return path

    return make


FILES = {
    'ape': ape_with_id3v1,
    'flac': flac_with_id3,
    'm4a': ending_in_apev2('song.m4a'),
    'mp3': mp3_with_apev2,
    'wma': ending_in_apev2('song.wma'),
}


@pytest.mark.parametrize(
    'kind, tags',
    [
        ('ape', ['APEv2', 'ID3v1.1']),
        ('flac', ['VorbisComment', 'ID3v2.4']),
        ('m4a', ['MP4', 'APEv2']),
        ('mp3', ['ID3v2.4', 'ID3v1.1', 'APEv2']),
        ('wma', ['ASF', 'APEv2']),
    ],
    ids=['ape', 'flac', 'm4a', 'mp3', 'wma'],
)
def test_tag_lists_every_tag(make_audio, kind, tags):
    # tags.txt: "Comma-Separated list of tags found in file. Eg.
    # VorbisComment, ID3v2.4, ID3v1.1": the tag puddletag reads first.
    listed = audioinfo.Tag(str(FILES[kind](make_audio)))['__tag'].split(', ')
    assert (listed[0], sorted(listed)) == (tags[0], sorted(tags))


@pytest.mark.parametrize(
    'kind, tag, values',
    [
        ('mp3', 'APEv2', {'title': ['APE title'], 'artist': ['APE artist'], 'album': ['APE album']}),
        ('mp3', 'ID3v1.1', {'title': ['ID3 title'], 'artist': ['ID3 artist']}),
        ('mp3', 'ID3v2.4', {'title': ['ID3 title'], 'artist': ['ID3 artist']}),
        ('flac', 'ID3v2.4', {'title': ['ID3 title'], 'artist': ['ID3 artist', 'ID3 other'], 'album': ['ID3 album']}),
    ],
    ids=['mp3-APEv2', 'mp3-ID3v1.1', 'mp3-ID3v2.4', 'flac-ID3v2.4'],
)
def test_stored_tags(make_audio, kind, tag, values):
    # tags.txt and id3.txt name the fields: TIT2 is title, and so on.
    assert dict(tag_versions.tag_values(str(FILES[kind](make_audio)), tag)) == values


def test_remove_tag_leaves_the_apev2_tag(make_audio):
    # menus.txt, Remove Tag: "For MP3, AIFF, DSF, DSDIFF and WAV files those
    # are the ID3 tags (ID3v2 and ID3v1); an APEv2 tag in an MP3 stays".
    path = mp3_with_apev2(make_audio)
    audioinfo.Tag(str(path)).delete()
    assert tag_versions.tags_in_file(str(path)) == ['APEv2']
    assert dict(tag_versions.tag_values(str(path), 'APEv2')) == {
        'album': ['APE album'],
        'artist': ['APE artist'],
        'title': ['APE title'],
    }
    assert audioinfo.Tag(str(path))['__tag'] == 'APEv2'


def test_broken_id3v2_header(make_audio):
    # tags.txt: "Comma-Separated list of tags found in file". Synthetic: an
    # ID3v2.4 header whose size isn't synchsafe is still listed, and reading it
    # says what is wrong.
    path = make_audio('song.mp3', title='Song')
    data = path.read_bytes()
    path.write_bytes(data[:3] + b'\x04\x00\xff\xff\xff\xff' + data[9:])
    assert tag_versions.tags_in_file(str(path)) == ['ID3v2.4']
    with pytest.raises(mutagen.id3.error, match='^Header size not synchsafe$'):
        tag_versions.tag_values(str(path), 'ID3v2.4')


def test_file_without_an_id3v2_tag_has_no_values(make_audio):
    # tags.txt: "Comma-Separated list of tags found in file": a file without
    # an ID3v2 tag has no values to read. Synthetic file.
    assert tag_versions.tag_values(str(make_audio('song.flac', title='Song')), 'ID3v2.4') is None


def update_from_tag(path, fields, tag_type):
    action = Function('update_from_tag')
    action.setTag(['__all'])
    action.setArgs([fields, tag_type])
    return apply_actions([action], audioinfo.Tag(str(path)))


@pytest.mark.parametrize(
    'kind, tag_type, fields, expected',
    [
        # "Updates the fields specified with the values found in Tag type."
        ('mp3', 'APEv2', 'title;artist', {'title': ['APE title'], 'artist': ['APE artist']}),
        # function.txt's own case: "If your FLAC file has an ID3 tag ... update
        # the FLAC tag with the ID3 tag's contents".
        ('flac', 'ID3', 'title;artist', {'title': ['ID3 title'], 'artist': ['ID3 artist', 'ID3 other']}),
        # "Start the list with the tilde (~) character to update all the fields
        # except the ones in the list."
        ('mp3', 'APEv2', '~title;artist', {'album': ['APE album']}),
    ],
    ids=['mp3-APEv2-title;artist', 'flac-ID3-title;artist', 'mp3-APEv2-~title;artist'],
)
def test_update_from_tag(make_audio, kind, tag_type, fields, expected):
    assert update_from_tag(FILES[kind](make_audio), fields, tag_type) == expected


def test_musicbrainz_ids_in_an_id3_tag(make_audio):
    # tags.txt names the MusicBrainz ids in ID3 as Picard writes them, and
    # an MP3 shows them as mbrainz_album_id and mbrainz_track_id: so does
    # the ID3 tag of a FLAC file, in Stored Tags and for Update From Tag,
    # which saves them where a VorbisComment keeps them. Synthetic ids.
    path = make_audio('song.flac', title='Vorbis title')
    id3 = mutagen.id3.ID3()
    id3.add(mutagen.id3.TXXX(encoding=3, desc='MusicBrainz Album Id', text=['album-id']))
    id3.add(mutagen.id3.UFID(owner='http://musicbrainz.org', data=b'track-id'))
    id3.save(str(path))
    ids = {'mbrainz_album_id': ['album-id'], 'mbrainz_track_id': ['track-id']}
    assert dict(tag_versions.tag_values(str(path), 'ID3v2.4')) == ids
    tag = audioinfo.Tag(str(path))
    tag.update(update_from_tag(path, 'mbrainz_album_id;mbrainz_track_id', 'ID3'))
    tag.save()
    tags = mutagen.File(str(path)).tags
    assert (tags['MUSICBRAINZ_ALBUMID'], tags['MUSICBRAINZ_TRACKID']) == (['album-id'], ['track-id'])


@pytest.mark.parametrize(
    'kind, tag_type, read',
    [('mp3', 'APEv2', mutagen.apev2.APEv2), ('flac', 'ID3', mutagen.id3.ID3)],
    ids=['mp3', 'flac'],
)
def test_update_from_tag_keeps_that_tag(make_audio, kind, tag_type, read):
    # "The tag will be not be changed in any manner": the APEv2 or ID3 tag
    # is as it was after the update is saved.
    path = FILES[kind](make_audio)
    before = dict(read(str(path)))
    tag = audioinfo.Tag(str(path))
    tag.update(update_from_tag(path, '', tag_type))
    tag.save()
    assert {k: str(v) for k, v in read(str(path)).items()} == {k: str(v) for k, v in before.items()}


@pytest.mark.parametrize('name, tag_type', [('song.mp3', 'APEv2'), ('song.flac', 'ID3')], ids=['mp3-APEv2', 'flac-ID3'])
def test_update_from_tag_without_that_tag(make_audio, name, tag_type):
    # "Updates the fields specified with the values found in Tag type.": the
    # file has no such tag, so nothing is found. Synthetic files.
    path = make_audio(name, title='T')
    assert update_from_tag(path, '', tag_type) == {}


@pytest.mark.parametrize('tag_type', ['APEv2', 'ID3'])
def test_update_from_tag_on_a_file_deleted_since_loading(make_audio, tag_type):
    # "Updates the fields specified with the values found in Tag type.": the
    # file is gone, so nothing is found, as for a file without that tag.
    # Synthetic file.
    path = make_audio('song.flac', title='V')
    tag = audioinfo.Tag(str(path))
    path.unlink()
    action = Function('update_from_tag')
    action.setTag(['__all'])
    action.setArgs(['', tag_type])
    assert apply_actions([action], tag) == {}


def tag_too_short(data):
    # The tag's size in its footer, 20 bytes before the file's end: 5 is less
    # than the footer itself. mutagen raises a ValueError of Python's own.
    return data[:-20] + b'\x05\x00\x00\x00' + data[-16:]


def title_not_utf8(data):
    return data.replace(b'Title\0Ape', b'Title\0\xe9pe')


def mp3_with_damaged_apev2(make_audio, damage):
    path = make_audio('song.mp3', title='V2')
    apev2 = mutagen.apev2.APEv2()
    apev2['Title'] = 'Ape'
    apev2.save(str(path))
    path.write_bytes(damage(path.read_bytes()))
    return path


def wv_with_broken_id3v2_header(make_audio):
    path = make_audio('song.wv', title='Ape')
    path.write_bytes(b'ID3\x04\x00\x00\xff\xff\xff\xff' + bytes(10) + path.read_bytes())
    return path


@pytest.mark.parametrize(
    'make, tag_type',
    [
        (lambda make_audio: mp3_with_damaged_apev2(make_audio, tag_too_short), 'APEv2'),
        (lambda make_audio: mp3_with_damaged_apev2(make_audio, title_not_utf8), 'APEv2'),
        (wv_with_broken_id3v2_header, 'ID3'),
    ],
    ids=['apev2-tag-too-short', 'apev2-title-not-utf8', 'id3-broken-header'],
)
def test_update_from_a_damaged_tag_updates_nothing(make_audio, make, tag_type):
    # "Updates the fields specified with the values found in Tag type." The
    # docs are silent about a tag that can't be read: no values are found, so
    # nothing is updated. Synthetic: the damage.
    assert update_from_tag(make(make_audio), 'title', tag_type) == {}
