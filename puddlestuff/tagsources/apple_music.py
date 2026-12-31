"""Apple Music, through the iTunes Search API, which needs no account or key:
https://performance-partners.apple.com/search-api"""

import json
import re
import time
import urllib.parse

from PyQt6.QtCore import QT_TRANSLATE_NOOP, QLocale

from puddlestuff.audioinfo import get_mime, strlength
from puddlestuff.constants import CHECKBOX, COMBO, SPINBOX
from puddlestuff.tagsources import RetrievalError, fetch, parse_searchstring, write_log
from puddlestuff.util import translate

SEARCH_URL = 'https://itunes.apple.com/search'
LOOKUP_URL = 'https://itunes.apple.com/lookup'
# Seconds between two requests: Apple allows about 20 a minute, and answers
# 403 without a Retry-After to more.
GAP = 3
BUSY_WAIT = 5
MAX_ALBUMS = 25
MAX_TRACKS = 200  # The most a lookup gives; without a limit it's 50.
FRONT_COVER = 3

FORMATS = ['jpg', 'png']
# The stores, by country code. Preferences saves a country's place in this
# list, so new ones go at the end.
COUNTRIES = (
    'us pl gb de fr it es pt nl be lu at ch ie dk se no fi is ee lv lt cz sk hu si hr ro bg gr cy mt ua md tr il '
    'ae sa eg za ng ca mx br ar cl co pe jp kr cn hk tw sg my th id ph vn in au nz'
).split()


def country_labels():
    """The stores as Preferences lists them. Qt has the countries' names in
    English only."""
    return [f'{code} – {QLocale.territoryToString(QLocale.codeToTerritory(code))}' for code in COUNTRIES]


def request(url, params):
    """The results Apple sends. When it says it gets too many requests it's
    asked once more."""
    url = f'{url}?{urllib.parse.urlencode(params)}'
    try:
        try:
            data = fetch(url, gap=GAP)
        except RetrievalError as e:
            if e.code != 403:
                raise
            write_log(QT_TRANSLATE_NOOP('Messages', 'Apple Music is busy: trying once more in a few seconds.'))
            time.sleep(BUSY_WAIT)
            data = fetch(url, gap=GAP)
    except RetrievalError as e:
        if e.code != 403:
            raise
        raise RetrievalError(
            translate('Apple Music', 'Apple Music gets too many requests. Try again in a minute.'), e.code
        ) from e
    try:
        return json.loads(data)['results']
    except (ValueError, KeyError, TypeError) as e:
        raise RetrievalError(translate('Apple Music', "Apple Music's reply couldn't be read.")) from e


def cover_url(url, size, ext):
    """Apple scales a cover to the size its address ends with, and never
    beyond the original's."""
    return re.sub(r'/\d+x\d+[^/]*$', f'/{size}x{size}bb.{ext}', url)


def without_empty(fields):
    return {field: value for field, value in fields.items() if value}


def album_info(item):
    page = item.get('collectionViewUrl')
    return without_empty(
        {
            'album': item.get('collectionName'),
            'artist': item.get('artistName'),
            'albumartist': item.get('artistName'),
            'year': item.get('releaseDate', '')[:4],
            'genre': item.get('primaryGenreName'),
            'copyright': item.get('copyright'),
            'itunes_album_id': str(item['collectionId']),
            '#album_id': item['collectionId'],
            '#artwork': item.get('artworkUrl100'),
            '#tracks': item.get('trackCount'),
            '#extrainfo': ('Apple Music', page) if page else None,
        }
    )


def track_info(item):
    length = item.get('trackTimeMillis')
    return without_empty(
        {
            'title': item.get('trackName'),
            'artist': item.get('artistName'),
            'track': str(item.get('trackNumber', '')),
            'discnumber': str(item.get('discNumber', '')),
            '__length': strlength(length // 1000) if length else None,
        }
    )


def same_text(a, b):
    return a.casefold().split() == b.casefold().split()


def best_matches(albums, album, artist, files):
    """Apple also returns the artist's other albums (live, deluxe, singles).
    When some have exactly the searched name, only the best of them is kept:
    the first with as many tracks as there are files, else the first."""
    same = [a for a in albums if same_text(a[0].get('album', ''), album)]
    if artist:
        same = [a for a in same if same_text(a[0].get('artist', ''), artist)] or same
    if not same:
        return albums
    return ([a for a in same if a[0].get('#tracks') == files] or same)[:1]


class AppleMusic:
    name = 'Apple Music'
    group_by = ['album', 'artist']
    tooltip = translate(
        'Apple Music',
        """<p>Enter search parameters here. If empty, the selected files are used.</p>
        <ul><li><b>artist;album</b> searches for a specific artist/album pair.</li>
        <li>Anything else is searched as words from the artist's name and the album's title.</li></ul>""",
    )

    def __init__(self):
        self.applyPrefs([500, 0, 0, True, False])
        self.preferences = [
            [
                translate('Apple Music', 'Cover size in pixels (10000 gives the largest Apple has):'),
                SPINBOX,
                [100, 10000, 500],
                'Cover size',
            ],
            [translate('Apple Music', "Store's country:"), COMBO, [country_labels(), 0], 'Store country'],
            [
                translate('Apple Music', 'Cover format (PNG files are about 3 times larger):'),
                COMBO,
                [['JPEG', 'PNG'], 0],
                'Cover format',
            ],
            [translate('Apple Music', 'Retrieve Cover'), CHECKBOX, True, 'Retrieve cover'],
            [translate('Apple Music', 'Retrieve only the cover, no tags'), CHECKBOX, False, 'Cover only'],
        ]

    def applyPrefs(self, args):
        self._size = args[0]
        self._country = COUNTRIES[args[1]]
        self._format = FORMATS[args[2]]
        cover_only = args[4]
        self._get_cover = args[3] or cover_only
        # The album and its tracks keep their tags, which match them to files.
        self.only_fields = ['__image'] if cover_only else []

    def _find(self, words):
        write_log(QT_TRANSLATE_NOOP('Messages', 'Searching for %s'), words)
        params = {'term': words, 'entity': 'album', 'country': self._country, 'limit': MAX_ALBUMS}
        return [(album_info(item), []) for item in request(SEARCH_URL, params) if 'collectionId' in item]

    def keyword_search(self, text):
        try:
            pairs = parse_searchstring(text)
        except RetrievalError:
            pairs = None
        return self._find(' '.join(pairs[0]).strip() if pairs else text.strip())

    def search(self, album, artists):
        """artists: the album's files, by artist. Files by several artists
        are a compilation, searched by its title alone."""
        artist = next(iter(artists)) if len(artists) == 1 else ''
        words = f'{artist} {album}'.strip()
        if not words:
            raise RetrievalError(translate('Apple Music', 'Album or Artist required.'))
        return best_matches(self._find(words), album, artist, sum(map(len, artists.values())))

    def retrieve(self, info):
        params = {'id': info['#album_id'], 'entity': 'song', 'country': self._country, 'limit': MAX_TRACKS}
        # The first result is the album itself.
        tracks = [track_info(item) for item in request(LOOKUP_URL, params) if item.get('wrapperType') == 'track']
        tracks.sort(key=lambda track: (int(track.get('discnumber', 1)), int(track.get('track', 0))))
        info = dict(info)
        if self._get_cover and '#artwork' in info:
            url = cover_url(info['#artwork'], self._size, self._format)
            write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving cover: %s'), url)
            try:
                data = fetch(url)
                info['__image'] = [{'data': data, 'mime': get_mime(data), 'imagetype': FRONT_COVER}]
            except RetrievalError as e:
                write_log(QT_TRANSLATE_NOOP('Messages', 'Error retrieving image: %s'), e)
        return info, tracks


info = AppleMusic
