"""The Apple Music tag source (puddlestuff/tagsources/apple_music.py): what it
asks Apple for and the fields it returns, as tagsources.txt lists them. A
local web server answers. The albums, tracks and covers are synthetic, in the
form of the iTunes Search API's replies (its documentation's "Understanding
Search Results": https://performance-partners.apple.com/search-api).
"""

import json

import pytest

from puddlestuff.tagsources import RetrievalError, apple_music, fields_to_write

PNG = b'\x89PNG\r\n\x1a\nsynthetic'


def album(number, name, artist='Synthetic Band', tracks=2, **more):
    return {
        'wrapperType': 'collection',
        'collectionType': 'Album',
        'collectionId': number,
        'artistName': artist,
        'collectionName': name,
        'collectionViewUrl': f'https://music.example/album/{number}',
        'trackCount': tracks,
        'releaseDate': '1999-05-04T07:00:00Z',
        'primaryGenreName': 'Rock',
        'copyright': '℗ 1999 Synthetic Records',
        **more,
    }


def song(name, track, disc=1, artist='Synthetic Band', **more):
    return {
        'wrapperType': 'track',
        'kind': 'song',
        'artistName': artist,
        'trackName': name,
        'trackNumber': track,
        'discNumber': disc,
        'trackTimeMillis': 185_900,
        **more,
    }


def reply(*results):
    return json.dumps({'resultCount': len(results), 'results': results})


def files(count=2):
    return [{'title': [str(n)]} for n in range(count)]


def names(albums):
    return [info['album'] for info, tracks in albums]


@pytest.fixture
def source(web_server, monkeypatch, clock):
    """Apple Music as a fresh profile has it, but without covers. Its waits
    take no time."""
    monkeypatch.setattr(apple_music, 'SEARCH_URL', web_server.url + '/search')
    monkeypatch.setattr(apple_music, 'LOOKUP_URL', web_server.url + '/lookup')
    monkeypatch.setattr(apple_music, 'time', clock)
    source = apple_music.AppleMusic()
    source.applyPrefs([500, 0, 0, False, False])
    return source


# Searching -------------------------------------------------------------------


def test_files_are_searched_by_artist_and_album_in_one_request(source, web_server):
    """tagsources.txt: "The selected files are searched by album, with the
    artist's name and the album's title, whatever the number of files." """
    web_server.add('/search', reply(album(7, 'Alpha')))

    [(info, tracks)] = source.search('Alpha', {'Synthetic Band': files(26)})

    [request] = web_server.requests
    assert request.query['term'] == ['Synthetic Band Alpha']
    assert request.query['entity'] == ['album']
    assert request.query['country'] == ['us']
    assert tracks == []
    assert {field: value for field, value in info.items() if not field.startswith('#')} == {
        'album': 'Alpha',
        'artist': 'Synthetic Band',
        'albumartist': 'Synthetic Band',
        'copyright': '℗ 1999 Synthetic Records',
        'genre': 'Rock',
        'itunes_album_id': '7',
        'year': '1999',
    }


def test_compilation_is_searched_by_its_title(source, web_server):
    """tagsources.txt: "Files by several artists are searched by the album's
    title alone." """
    web_server.add('/search', reply())

    assert source.search('Alpha', {'One': files(1), 'Two': files(1)}) == []

    assert web_server.requests[0].query['term'] == ['Alpha']


def test_files_without_album_and_artist_are_not_searched(source, web_server):
    with pytest.raises(RetrievalError, match='Album or Artist required'):
        source.search('', {'': files()})

    assert web_server.requests == []


@pytest.mark.parametrize(
    ('count', 'number'), [(2, '1'), (3, '2'), (9, '1')], ids=['first', 'as many tracks', 'no such number']
)
def test_only_the_best_album_with_the_searched_name_is_listed(source, web_server, count, number):
    """tagsources.txt: "When Apple Music has albums with exactly the files'
    album name, only one is listed: one by the same artist if there is one,
    with as many tracks as there are files if there is one." """
    results = [
        album(3, 'Alpha', artist='Another Band', tracks=3),
        album(1, 'Alpha', tracks=2),
        album(4, 'Alpha (Live)', tracks=3),
        album(2, 'ALPHA', tracks=3),
    ]
    web_server.add('/search', reply(*results))

    [(info, _)] = source.search('Alpha', {'Synthetic Band': files(count)})

    assert info['itunes_album_id'] == number


def test_every_album_is_listed_when_none_has_the_searched_name(source, web_server):
    """tagsources.txt: "Otherwise all the albums found are listed." """
    web_server.add('/search', reply(album(1, 'Alpha (Live)'), album(2, 'Beta')))

    assert names(source.search('Alpha', {'Synthetic Band': files()})) == ['Alpha (Live)', 'Beta']


@pytest.mark.parametrize(
    ('text', 'words'),
    [
        ('Synthetic Band;Alpha', 'Synthetic Band Alpha'),
        ('Synthetic Band;', 'Synthetic Band'),
        (';Alpha', 'Alpha'),
        ('  alpha band ', 'alpha band'),
        ('Björk & Co', 'Björk & Co'),
    ],
)
def test_text_search_lists_every_album(source, web_server, text, words):
    """tagsources.txt: "enter **artist;album**, or any words"; "A textual
    search lists all the albums found." """
    web_server.add('/search', reply(album(1, 'Alpha'), album(2, 'Alpha')))

    assert names(source.keyword_search(text)) == ['Alpha', 'Alpha']

    assert web_server.requests[0].query['term'] == [words]


# Retrieving ------------------------------------------------------------------


def test_retrieved_tracks_are_in_the_albums_order(source, web_server):
    """The fields are tagsources.txt's list. The order of the songs in the
    reply is synthetic."""
    songs = [song('Three', 1, disc=2, artist='Guest'), song('Two', 2), song('One', 1)]
    web_server.add('/search', reply(album(7, 'Alpha')))
    web_server.add('/lookup', reply(album(7, 'Alpha'), *songs))

    [(found, _)] = source.search('Alpha', {'Synthetic Band': files(3)})
    info, tracks = source.retrieve(found)

    assert info == found
    assert [(t['title'], t['artist'], t['track'], t['discnumber'], t['__length']) for t in tracks] == [
        ('One', 'Synthetic Band', '1', '1', '03:05'),
        ('Two', 'Synthetic Band', '2', '1', '03:05'),
        ('Three', 'Guest', '1', '2', '03:05'),
    ]
    lookup = web_server.requests[-1].query
    # The API's documentation: limit goes from 1 to 200 and is 50 by default.
    assert (lookup['id'], lookup['entity'], lookup['limit']) == (['7'], ['song'], ['200'])


def test_what_apple_leaves_out_is_no_field(source, web_server):
    web_server.add('/lookup', reply({'wrapperType': 'track', 'trackName': 'One'}))
    bare = apple_music.album_info({'collectionId': 7, 'collectionName': 'Alpha'})

    info, tracks = source.retrieve(bare)

    assert info == {'album': 'Alpha', 'itunes_album_id': '7', '#album_id': 7}
    assert tracks == [{'title': 'One'}]


@pytest.mark.parametrize(
    ('prefs', 'path', 'country'),
    [
        ([500, 0, 0, True, False], '/cover.jpg/500x500bb.jpg', 'us'),
        ([10000, apple_music.COUNTRIES.index('pl'), 1, True, False], '/cover.jpg/10000x10000bb.png', 'pl'),
    ],
)
def test_preferences_choose_the_cover_and_the_store(source, web_server, prefs, path, country):
    """tagsources.txt: "**Retrieve Cover**", "**Cover size in pixels**",
    "**Store's country**" and "**Cover format**"."""
    source.applyPrefs(prefs)
    web_server.add('/lookup', reply(song('One', 1)))
    web_server.add(path, PNG)
    artwork = web_server.url + '/cover.jpg/100x100bb.jpg'

    info, _ = source.retrieve(apple_music.album_info(album(7, 'Alpha', artworkUrl100=artwork)))

    assert info['__image'] == [{'data': PNG, 'mime': 'image/png', 'imagetype': 3}]
    assert web_server.requests[0].query['country'] == [country]


def test_cover_only_retrieves_the_cover_and_leaves_the_tags_out(source, web_server):
    """tagsources.txt: "**Retrieve only the cover, no tags**: writes the
    cover and leaves the files' tags as they are"."""
    source.applyPrefs([500, 0, 0, False, True])
    web_server.add('/lookup', reply(song('One', 1)))
    web_server.add('/500x500bb.jpg', PNG)
    artwork = web_server.url + '/100x100bb.jpg'

    info, [track] = source.retrieve(apple_music.album_info(album(7, 'Alpha', artworkUrl100=artwork)))

    assert fields_to_write(source, ['~genre']) == ['__image']
    assert info['__image'][0]['data'] == PNG
    # Matching the tracks to the files needs them.
    assert (track['artist'], track['title']) == ('Synthetic Band', 'One')

    source.applyPrefs([500, 0, 0, True, False])
    assert fields_to_write(source, ['~genre']) == ['~genre']


def test_album_arrives_without_a_cover_that_fails(source, web_server, listed):
    source.applyPrefs([500, 0, 0, True, False])
    web_server.add('/lookup', reply(song('One', 1)))
    web_server.add('/500x500bb.jpg', status=404)
    artwork = web_server.url + '/100x100bb.jpg'

    info, tracks = source.retrieve(apple_music.album_info(album(7, 'Alpha', artworkUrl100=artwork)))

    assert '__image' not in info
    assert [t['title'] for t in tracks] == ['One']
    assert any('HTTP Error 404' in m.text() for m in listed.messages())


def test_every_store_has_a_name():
    labels = apple_music.country_labels()

    assert len(set(labels)) == len(apple_music.COUNTRIES)
    assert labels[:2] == ['us – United States', 'pl – Poland']
    assert not [label for label in labels if label.endswith(('– ', 'Any territory', 'Default'))]


# Apple's limit ---------------------------------------------------------------


def test_requests_keep_to_apples_limit(source, web_server, clock):
    """The API's documentation allows about 20 calls a minute."""
    web_server.add('/search', reply())
    start = clock.now

    for n in range(21):
        source.keyword_search(f'synthetic {n}')

    assert clock.now - start >= 60


def test_apple_is_asked_once_more_after_a_403(source, web_server, clock):
    """tagsources.txt: "puddletag then waits a few seconds and asks once
    more". Apple answers too many requests with 403."""
    web_server.add('/search', reply(album(1, 'Alpha')))
    web_server.add('/search', status=403, times=1)

    assert names(source.keyword_search('alpha')) == ['Alpha']

    assert len(web_server.requests) == 2
    assert sum(clock.sleeps) >= 5


def test_second_403_says_to_try_later(source, web_server):
    web_server.add('/search', status=403)

    with pytest.raises(RetrievalError, match='too many requests. Try again in a minute'):
        source.keyword_search('alpha')

    assert len(web_server.requests) == 2


def test_other_error_is_not_asked_again(source, web_server):
    web_server.add('/search', status=400)

    with pytest.raises(RetrievalError, match='HTTP Error 400'):
        source.keyword_search('alpha')

    assert len(web_server.requests) == 1


@pytest.mark.parametrize('body', ['<html>', '{}', '[]'])
def test_unreadable_reply_is_an_error(source, web_server, body):
    web_server.add('/search', body)

    with pytest.raises(RetrievalError, match="reply couldn't be read"):
        source.keyword_search('alpha')
