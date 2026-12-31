"""Synthetic Rhythmbox databases for Tools > Import Music Library (#518)."""

import pytest

from puddlestuff.libraries.rhythmbox import RhythmDB
from puddlestuff.musiclib import MusicLibError


def test_index_only_the_local_songs_once(tmp_path):
    first = tmp_path / 'one #1%.flac'
    second = tmp_path / 'two.flac'
    other = tmp_path / 'ignored.flac'
    for song in (first, second, other):
        song.touch()
    database = tmp_path / 'rhythmdb.xml'
    database.write_text(
        f"""<rhythmdb>
        <entry type="song"><location>{first.as_uri()}</location><artist>A</artist><album>Same</album></entry>
        <entry type="song"><location>{first.as_uri()}</location><artist>Duplicate</artist></entry>
        <entry type="song"><location>file://localhost{second}</location><artist>B</artist><album>Same</album></entry>
        <entry type="iradio"><location>{other.as_uri()}</location></entry>
        <entry type="song"><location>file://remote.invalid{other}</location></entry>
        <entry type="song"><location>https://example.org/song</location></entry>
        <entry type="song"><location>file://[bad</location></entry>
        <entry type="song"><location>{(tmp_path / 'missing.flac').as_uri()}</location></entry>
        <entry type="song"/>
        </rhythmdb>""",
        encoding='utf-8',
    )
    library = RhythmDB(database)
    assert sorted(library.artists) == ['A', 'B']
    for artist, file in [('A', first), ('B', second)]:
        assert library.get_albums(artist) == ['Same']
        [track] = library.get_tracks('artist', artist, 'album', 'Same')
        assert track['__path'] == str(file)


def test_song_without_artist_album_or_title_can_be_found_by_filename(tmp_path):
    song = tmp_path / 'Straße.flac'
    song.touch()
    database = tmp_path / 'rhythmdb.xml'
    database.write_text(
        f'<rhythmdb><entry type="song"><location>{song.as_uri()}</location></entry></rhythmdb>', encoding='utf-8'
    )
    library = RhythmDB(database)
    [artist] = library.artists
    [album] = library.get_albums(artist)
    [track] = library.get_tracks('artist', artist, 'album', album)
    assert track['__path'] == str(song)
    assert library.search('STRASSE') == [track]


@pytest.mark.parametrize('xml', ['<rhythmdb><entry>', '<playlist/>'])
def test_invalid_database_stays_unchanged(tmp_path, xml):
    database = tmp_path / 'rhythmdb.xml'
    database.write_text(xml, encoding='utf-8')
    with pytest.raises(MusicLibError):
        RhythmDB(database)
    assert database.read_text(encoding='utf-8') == xml
