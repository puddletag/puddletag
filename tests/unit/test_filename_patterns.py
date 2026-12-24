"""File->Tag and Tag->File, called the way mainwin/funcs.py calls them.

Expected results come from docs/source/menus.txt (File->Tag),
function.txt ("Tag to filename") and tut1.txt with its screenshots, or from
the linked reports. Folders and tag values that a source doesn't give are
synthetic.
"""

import os
import re

import pytest

from puddlestuff import audioinfo, functions
from puddlestuff.findfunc import ParseError, filenametotag


def file_to_tag(pattern, path):
    # The extension is left out of the match (checkext).
    return filenametotag(pattern, path, True)


@pytest.fixture
def tag_to_file(make_audio, tmp_path):
    """Run Tag->File on a new file at path (under tmp_path) with these tags.

    Returns the new path, relative to tmp_path if it's inside it.
    """

    def run(pattern, path, **tags):
        native = {('tracknumber' if key == 'track' else key): value for key, value in tags.items()}
        audio = audioinfo.Tag(str(make_audio(os.path.basename(path), tmp_path / os.path.dirname(path), **native)))
        new_path = functions.move(audio, pattern, audio, state={'__counter': '1', '__total_files': '1'})['__path']
        return new_path.removeprefix(str(tmp_path) + os.sep)

    return run


@pytest.mark.parametrize(
    'pattern, path, expected',
    [
        # menus.txt
        (
            '%artist% - %title%',
            '/music/Indie Artist - No Autotune.mp3',
            {'artist': 'Indie Artist', 'title': 'No Autotune'},
        ),
        (
            '%artist%#%title%#%track%',
            '/music/Wanton_character_#_something_irreligious#01',
            {'artist': 'Wanton_character_', 'title': '_something_irreligious', 'track': '01'},
        ),
        ('%title% - %dummy%', "/music/I love autotune - Artist Doesn't Matter.mp3", {'title': 'I love autotune'}),
        # "A field ends where the text after it first appears" (#442).
        ('%artist% - %title%', '/music/Artist - Song - Live.mp3', {'artist': 'Artist', 'title': 'Song - Live'}),
        (
            '%title% (%artist%)',
            '/music/some (t)itle (someartist).mp3',
            {'title': 'some', 'artist': 't)itle (someartist'},
        ),
        # "A file whose name the pattern doesn't match is left as it is."
        ('%artist% - %title%', '/music/track01.mp3', {}),
        (
            '%artist% - %album%/%track% - %title%',
            '/home/cpuddle/Music/Justin Bieber - Dunno/01 - Kinda Terrible.mp3',
            {'artist': 'Justin Bieber', 'album': 'Dunno', 'track': '01', 'title': 'Kinda Terrible'},
        ),
        (
            '%artist%/%album%/%track% - %title%',
            "/home/cpuddle/Music/Freshlyground/Nomvula/06 - I'd Like.mp3",
            {'artist': 'Freshlyground', 'album': 'Nomvula', 'track': '06', 'title': "I'd Like"},
        ),
        (
            '%artist% - %album%/%dummy%',
            '/home/cpuddle/Music/Justin Bieber - Dunno/01 - Kinda Terrible.mp3',
            {'artist': 'Justin Bieber', 'album': 'Dunno'},
        ),
        # A function with one field sets it. The pattern is the first of the
        # Pattern Combo's defaults (mainwin/patterncombo.py), #210's case.
        (
            '%artist% - $num(%track%,2) - %title%',
            '/music/The Silent Frames - 01 - Opening Hush.mp3',
            {'artist': 'The Silent Frames', 'track': '01', 'title': 'Opening Hush'},
        ),
        # tut1.txt
        (
            '%artist% - %track% - %title%',
            '/music/The Silent Frames - Nothing to Hear/The Silent Frames - 01 - Opening Hush.mp3',
            {'artist': 'The Silent Frames', 'track': '01', 'title': 'Opening Hush'},
        ),
    ],
)
def test_documented_file_to_tag(pattern, path, expected):
    assert file_to_tag(pattern, path) == expected


@pytest.mark.parametrize(
    'pattern, path, expected',
    [
        pytest.param(  # the reporter's single-disc layout
            '%genre%/%artist%/%year% - %album%/%track% - %title%',
            '/audio/genre/artist/Year - Album/01 - The First Song.mp3',
            {
                'genre': 'genre',
                'artist': 'artist',
                'year': 'Year',
                'album': 'Album',
                'track': '01',
                'title': 'The First Song',
            },
            id='I460-single-disc',
        ),
        pytest.param(  # and their multi-disc one
            '%genre%/%artist%/%year% - %album%/%discnumber%_%track% - %title%',
            '/audio/genre/artist/Year - Album/1_01 - The First Song on CD1.mp3',
            {
                'genre': 'genre',
                'artist': 'artist',
                'year': 'Year',
                'album': 'Album',
                'discnumber': '1',
                'track': '01',
                'title': 'The First Song on CD1',
            },
            id='I460-multi-disc',
        ),
        pytest.param(  # a saved pattern in github.com/xeruf/dotfiles .config/puddletag/puddletag.conf; synthetic filename
            '%track% %artist% - %title%',
            '/music/01 Some Artist - Title.mp3',
            {'track': '01', 'artist': 'Some Artist', 'title': 'Title'},
            id='xeruf-dotfiles',
        ),
    ],
)
def test_shared_file_to_tag(pattern, path, expected):
    assert file_to_tag(pattern, path) == expected


@pytest.mark.parametrize(
    'pattern, path, expected',
    [
        # menus.txt: "Any other function is treated like %dummy%", here one with
        # two fields.
        (
            '%artist% - $upper(%album% %year%) - %title%',
            '/music/Artist - ALBUM 1999 - Title.mp3',
            {'artist': 'Artist', 'title': 'Title'},
        ),
        # A slash inside a function doesn't start a new folder.
        (
            '%artist%/$replace(%title%,/,-)',
            '/music/Artist/Song - Live.mp3',
            {'artist': 'Artist', 'title': 'Song - Live'},
        ),
        # Text that only looks like a call to a function that doesn't exist.
        ('$nosuch(x) %title%', '/music/$nosuch(x) Title.mp3', {'title': 'Title'}),
    ],
)
def test_file_to_tag_with_functions(pattern, path, expected):
    # Synthetic filenames.
    assert file_to_tag(pattern, path) == expected


@pytest.mark.parametrize(
    'pattern, path, expected',
    [
        # tut1.txt: "In patterns a field of any name can be specified using the
        # %field% notation. You can use any field listed here", which lists
        # mbrainz_track_id (tags.txt).
        (
            '%mbrainz_track_id% - %title%',
            '/music/track-id - Song.mp3',
            {'mbrainz_track_id': 'track-id', 'title': 'Song'},
        ),
        ('%custom2% - %title%', '/music/value - Song.mp3', {'custom2': 'value', 'title': 'Song'}),
        ('%_custom% - %title%', '/music/value - Song.mp3', {'_custom': 'value', 'title': 'Song'}),
        ('$upper(%album_artist%) - %title%', '/music/ARTIST - Song.mp3', {'album_artist': 'ARTIST', 'title': 'Song'}),
        ('$num(%custom2%,2) - %title%', '/music/01 - Song.mp3', {'custom2': '01', 'title': 'Song'}),
    ],
)
def test_file_to_tag_fields_with_underscores_and_digits(pattern, path, expected):
    # Synthetic patterns and filenames.
    assert file_to_tag(pattern, path) == expected


def test_file_to_tag_writes_musicbrainz_track_id(make_audio):
    # tags.txt lists mbrainz_track_id; a synthetic id and filename.
    track_id = '123e4567-e89b-12d3-a456-426614174000'
    path = make_audio(track_id + ' - Song.flac')
    tag = audioinfo.Tag(str(path))
    tag.update(file_to_tag('%mbrainz_track_id% - %title%', str(path)))
    tag.save()
    saved = audioinfo.Tag(str(path))
    assert saved['mbrainz_track_id'] == [track_id]
    assert saved['title'] == ['Song']


def test_file_to_tag_unmatched_folder_leaves_the_file_alone():
    # menus.txt: "A file whose name the pattern doesn't match is left as it
    # is." Folders and file name as in discussion 985's layout.
    assert file_to_tag('/_%genre%/%title%', '/music/misc/02 - Tune.mp3') == {}


def test_file_to_tag_unmatched_plain_text_folder_leaves_the_file_alone():
    # menus.txt: "A file whose name the pattern doesn't match is left as it
    # is." Synthetic folders.
    assert file_to_tag('/mnt/music/%artist%/%album%/%dummy%', '/home/me/Music/Band/Album/01.mp3') == {}


def test_file_to_tag_matching_plain_text_folder_reads_the_fields():
    # Synthetic folders.
    assert file_to_tag('/mnt/music/%artist%/%album%/%dummy%', '/mnt/music/Band/Album/01.mp3') == {
        'artist': 'Band',
        'album': 'Album',
    }


BEFORE_THE_FAME = {
    'artist': 'Before The Fame',
    'album': 'The Vinyl LP',
    'title': 'Sounds Better Than Anything After',
    'track': '10',
}
UNKNOWN_PATH = 'home/concentricpuddle/multimedia/music/Indie/unsorted/unknown.mp3'
UNKNOWN = {'artist': 'Relatively Unknown', 'title': 'Horrible for everyone else', 'album': 'Fans like it', 'track': '5'}
TUTORIAL_PATH = 'mnt/home/storage/puddle/The Silent Frames - Nothing to Hear/01 - Opening Hush.mp3'
TUTORIAL = {'artist': 'The Silent Frames', 'title': 'Opening Hush', 'track': '01'}


@pytest.mark.parametrize(
    'pattern, path, tags, expected',
    [
        # function.txt, "Tag to filename". It gives the file's name, not its folder.
        (
            '%artist% - %album% - %title%',
            'music/track.mp3',
            BEFORE_THE_FAME,
            'music/Before The Fame - The Vinyl LP - Sounds Better Than Anything After.mp3',
        ),
        (
            '%artist% - $num(%track%, 3) - %title%',
            'music/track.mp3',
            BEFORE_THE_FAME,
            'music/Before The Fame - 010 - Sounds Better Than Anything After.mp3',
        ),
        (
            '%title%_$upper(%album%)-%track%-%artist%',
            'music/track.mp3',
            BEFORE_THE_FAME,
            'music/Sounds Better Than Anything After_THE VINYL LP-10-Before The Fame.mp3',
        ),
        # "For every slash, the file is moved up one directory."
        (
            '%album%/%artist% - %title%',
            UNKNOWN_PATH,
            UNKNOWN,
            'home/concentricpuddle/multimedia/music/Indie/Fans like it/Relatively Unknown - Horrible for everyone else.mp3',
        ),
        (
            '%artist%/%album%/%title%',
            UNKNOWN_PATH,
            UNKNOWN,
            'home/concentricpuddle/multimedia/music/Relatively Unknown/Fans like it/Horrible for everyone else.mp3',
        ),
        ('/mnt/library/%album%/%track%', UNKNOWN_PATH, UNKNOWN, '/mnt/library/Fans like it/5.mp3'),
        # "if the artist is AC/DC, it will not create an AC directory"
        (
            '%artist%/%title%',
            UNKNOWN_PATH,
            dict(UNKNOWN, artist='AC/DC'),
            'home/concentricpuddle/multimedia/music/Indie/ACDC/Horrible for everyone else.mp3',
        ),
        # The characters it removes; synthetic title.
        ('%title%', 'music/track.mp3', {'title': 'a\\b*c?d"e|f:g/h;i'}, 'music/abcdefgh;i.mp3'),
        # "A directory that comes out empty is left out"
        (
            '/mnt/music/%album%/$if(%discnumber%,Disc %discnumber%,)/%title%',
            'music/track.mp3',
            dict(BEFORE_THE_FAME, discnumber='1'),
            '/mnt/music/The Vinyl LP/Disc 1/Sounds Better Than Anything After.mp3',
        ),
        (
            '/mnt/music/%album%/$if(%discnumber%,Disc %discnumber%,)/%title%',
            'music/track.mp3',
            BEFORE_THE_FAME,
            '/mnt/music/The Vinyl LP/Sounds Better Than Anything After.mp3',
        ),
        (
            '/mnt/music/%album%/$if(%discnumber%,Disc %discnumber%,)/%title%',
            'music/track.m4a',
            dict(BEFORE_THE_FAME, discnumber='1'),
            '/mnt/music/The Vinyl LP/Disc 1/Sounds Better Than Anything After.m4a',
        ),
        # tut1.txt, with the patterns and new names in tut1/5full.png and 6full.png
        (
            '$num(%track%,2) - %title%',
            TUTORIAL_PATH,
            TUTORIAL,
            'mnt/home/storage/puddle/The Silent Frames - Nothing to Hear/01 - Opening Hush.mp3',
        ),
        (
            '$num(%track%, 1) - %title%',
            TUTORIAL_PATH,
            TUTORIAL,
            'mnt/home/storage/puddle/The Silent Frames - Nothing to Hear/1 - Opening Hush.mp3',
        ),
    ],
)
def test_documented_tag_to_file(tag_to_file, pattern, path, tags, expected):
    assert tag_to_file(pattern, path, **tags) == expected


ARTIST_IF_NOT_ALBUMARTIST = (
    r'$if(%discnumber%, %discnumber% - ,)$num(%track%,2) - %title%'
    r'$if($replace(%artist%, %albumartist%,),\ - %artist%,)'
)
DISC_FOLDERS = (
    '/mnt/data/music/%albumartist%/%album%/$if($grtr(%disctotal%,1),Disc %discnumber%,.)/$num(%track%,2) - %title%'
)
ALBUM = {'albumartist': 'Band', 'album': 'Album', 'discnumber': '1', 'track': '3', 'title': 'Song'}


@pytest.mark.parametrize(
    'pattern, path, tags, expected',
    [
        pytest.param(  # the working pattern from the issue's last comment. Its
            # "\ " keeps the space: Tag->File removes the backslash.
            ARTIST_IF_NOT_ALBUMARTIST,
            'music/x.flac',
            dict(ALBUM, artist='Guest'),
            'music/1 - 03 - Song - Guest.flac',
            id='I664-other-artist',
        ),
        pytest.param(
            ARTIST_IF_NOT_ALBUMARTIST,
            'music/x.flac',
            dict(ALBUM, artist='Band'),
            'music/1 - 03 - Song.flac',
            id='I664-same-artist',
        ),
        pytest.param(
            ARTIST_IF_NOT_ALBUMARTIST,
            'music/x.flac',
            {'albumartist': 'Band', 'album': 'Album', 'track': '3', 'title': 'Song', 'artist': 'Guest'},
            'music/03 - Song - Guest.flac',
            id='I664-no-disc',
        ),
        pytest.param(  # the answer's pattern, on an album with two discs
            DISC_FOLDERS,
            'music/x.flac',
            dict(ALBUM, disctotal='2'),
            '/mnt/data/music/Band/Album/Disc 1/03 - Song.flac',
            id='D1028-two-discs',
        ),
        pytest.param(  # another layout posted there
            '/home/carbonjamster/Music/%albumartist%/%album%/$num(%discnumber%,2)-$num(%track%,2) - %title%',
            'music/x.flac',
            ALBUM,
            '/home/carbonjamster/Music/Band/Album/01-03 - Song.flac',
            id='D1028-disc-prefix',
        ),
        pytest.param(  # the first of the Pattern Combo's default patterns (mainwin/patterncombo.py)
            '%artist% - $num(%track%,2) - %title%',
            'music/x.mp3',
            {'artist': 'Artist', 'track': '1', 'title': 'Title'},
            'music/Artist - 01 - Title.mp3',
            id='default-pattern',
        ),
        pytest.param(  # a saved pattern in github.com/xeruf/dotfiles .config/puddletag/puddletag.conf
            '$meta_sep(artist," & ") - %title%',
            'music/x.flac',
            {'artist': ['A', 'B'], 'title': 'Title'},
            'music/A & B - Title.flac',
            id='xeruf-dotfiles',
        ),
    ],
)
def test_shared_tag_to_file(tag_to_file, pattern, path, tags, expected):
    assert tag_to_file(pattern, path, **tags) == expected


def test_dot_folder_is_no_folder(tag_to_file):
    # D1028's answer: "Using a dot as "no-op" between them seems to work."
    new_path = tag_to_file(DISC_FOLDERS, 'music/x.flac', **dict(ALBUM, disctotal='1'))
    assert new_path == '/mnt/data/music/Band/Album/03 - Song.flac'


def test_dot_folder_is_not_counted_in_a_relative_pattern(tag_to_file):
    # discussion 1028's answer: "Using a dot as "no-op" between them seems to work."
    pattern = '%album%/$if(%discnumber%,Disc %discnumber%,.)/%title%'
    assert tag_to_file(pattern, 'library/Album/x.flac', album='Album', title='Song') == 'library/Album/Song.flac'


def test_empty_folder_is_no_folder(tag_to_file):
    # D1028 asks for no disc folder on single-disc albums; its answer:
    # "Multiple path-separators next to each other causes some funny behavior",
    # a folder named "".
    pattern = DISC_FOLDERS.replace(',.)', ',)')
    assert (
        tag_to_file(pattern, 'music/x.flac', **dict(ALBUM, disctotal='1'))
        == '/mnt/data/music/Band/Album/03 - Song.flac'
    )


RELATIVE_DISC_FOLDERS = '%album%/$if(%discnumber%,Disc %discnumber%,)/%title%'


@pytest.mark.parametrize(
    'pattern, path, tags, expected',
    [
        (RELATIVE_DISC_FOLDERS, 'library/Album/x.flac', {'album': 'Album', 'title': 'Song'}, 'library/Album/Song.flac'),
        (
            RELATIVE_DISC_FOLDERS,
            'library/Album/Disc 1/x.flac',
            {'album': 'Album', 'title': 'Song', 'discnumber': '1'},
            'library/Album/Disc 1/Song.flac',
        ),
        (
            '%genre%/%album%/%title%',
            'library/Album/x.flac',
            {'album': 'Album', 'title': 'Song'},
            'library/Album/Song.flac',
        ),
    ],
)
def test_relative_pattern_counts_only_folders_it_makes(tag_to_file, pattern, path, tags, expected):
    # A file already laid out by the pattern stays in its folder, also when
    # a folder comes out empty: function.txt, "a directory that comes out
    # empty doesn't count". Synthetic layouts, the first one D1028's.
    assert tag_to_file(pattern, path, **tags) == expected


NESTED_FOLDERS = '/mnt/music/$if(%albumartist%,%albumartist%/$if(%album%,%album%/,Unknown Album/),)%title%'


@pytest.mark.parametrize(
    'pattern, path, tags, expected',
    [
        # #475: a folder only when a field is set, as in Mp3tag.
        ('$if(%album%,%album%/,)%title%', 'music/x.mp3', {'album': 'Album', 'title': 'Song'}, 'Album/Song.mp3'),
        ('$if(%album%,%album%/,)%title%', 'music/x.mp3', {'title': 'Song'}, 'music/Song.mp3'),
        # JoeJoeTV's layout on #475, shortened: a function inside a function.
        (
            NESTED_FOLDERS,
            'music/x.mp3',
            {'albumartist': 'Band', 'album': 'Album', 'title': 'Song'},
            '/mnt/music/Band/Album/Song.mp3',
        ),
        (
            NESTED_FOLDERS,
            'music/x.mp3',
            {'albumartist': 'Band', 'title': 'Song'},
            '/mnt/music/Band/Unknown Album/Song.mp3',
        ),
        (NESTED_FOLDERS, 'music/x.mp3', {'title': 'Song'}, '/mnt/music/Song.mp3'),
        # A slash in a field's value is still dropped ("if the artist is
        # AC/DC, it will not create an AC directory").
        ('$if(%artist%,%artist%/,)%title%', 'music/x.mp3', {'artist': 'AC/DC', 'title': 'Song'}, 'ACDC/Song.mp3'),
        # and a function reads it as before: $num leaves out a track's total.
        ('$num(%track%,2) - %title%', 'music/x.mp3', {'track': '3/12', 'title': 'Song'}, 'music/03 - Song.mp3'),
    ],
)
def test_slash_written_in_a_function_makes_a_folder(tag_to_file, pattern, path, tags, expected):
    # function.txt: "Files can also be moved, by specifying '/' as a
    # directory delimiter", inside a function too. Synthetic tags.
    assert tag_to_file(pattern, path, **tags) == expected


@pytest.mark.parametrize(
    'pattern, message',
    [
        ('$enconvert(%title%,a/b)', 'SYNTAX ERROR in $enconvert: Unknown encoding: "a/b"'),
        ('$left(%title%,1/2)', 'SYNTAX ERROR in $left: Integer expected, got "1/2"'),
    ],
)
def test_error_quotes_a_slash_as_typed(tag_to_file, pattern, message):
    # function.txt: "Files can also be moved, by specifying '/' as a
    # directory delimiter." Silent on a slash inside a function's argument in
    # an error message: it should read as typed. Synthetic patterns and tags.
    with pytest.raises(ParseError, match=re.escape(message)):
        tag_to_file(pattern, 'music/x.mp3', title='Song')


@pytest.mark.parametrize(
    'pattern, expected',
    [
        ('./%title%', 'music/album/Song.mp3'),
        ('../%title%', 'music/Song.mp3'),
    ],
)
def test_tag_to_file_dot_paths(tag_to_file, pattern, expected):
    # function.txt: "A pattern that starts with ./ or ../ is relative to the
    # file's folder: ./%title% keeps the file where it is, ../%title% moves it
    # to the parent." Synthetic folders and tags.
    assert tag_to_file(pattern, 'music/album/x.mp3', title='Song') == expected


def test_tag_to_file_stops_at_the_root(tag_to_file, tmp_path):
    # function.txt: "For every slash, the file is moved up one directory".
    # More slashes than the file has folders stop at the root. Synthetic.
    levels = len(tmp_path.parts) + 2
    pattern = '/'.join(['%artist%'] * levels) + '/%title%'
    assert tag_to_file(pattern, 'music/x.mp3', artist='A', title='Song') == (
        '/' + '/'.join(['A'] * levels) + '/Song.mp3'
    )
