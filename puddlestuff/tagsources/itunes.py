import json
import urllib.parse

from ..constants import SPINBOX
from ..util import translate
from . import RetrievalError, retrieve_cover, urlopen

ITUNES_API = 'https://itunes.apple.com/search'


def _query(primary, files):
    if isinstance(primary, str) and primary.strip():
        return primary.strip()
    if files:
        f = files[0]
        artist = f.get('artist', '')
        title = f.get('title', '') or f.get('album', '')
        if isinstance(artist, list):
            artist = artist[0] if artist else ''
        if isinstance(title, list):
            title = title[0] if title else ''
        return f'{artist} {title}'.strip()
    return ''


class ItunesSource:
    name = 'iTunes / Apple Music'
    tooltip = 'Search song metadata and cover art via iTunes / Apple Music'
    group_by = ['title']
    preferences = [
        [translate('Discogs', 'Cover size to retrieve'), SPINBOX, [100, 3000, 600], 'Cover size to retrieve'],
    ]

    def __init__(self):
        self.cover_size = 600

    def applyPrefs(self, prefs):
        if prefs:
            self.cover_size = prefs[0]

    def keyword_search(self, text):
        return self.search(text)

    def search(self, primary, files=None):
        q = _query(primary, files)
        if not q:
            return []
        try:
            params = urllib.parse.urlencode({'term': q, 'entity': 'song', 'limit': 20})
            raw = urlopen(f'{ITUNES_API}?{params}')
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8')
            items = json.loads(raw).get('results', [])
        except Exception as e:  # noqa: BLE001
            raise RetrievalError(str(e)) from e

        size_str = f'{self.cover_size}x{self.cover_size}bb'
        res = []
        for idx, t in enumerate(items):
            artist = str(t.get('artistName', ''))
            album = str(t.get('collectionName', ''))
            title = str(t.get('trackName', ''))
            year = str(t.get('releaseDate', ''))[:4] if t.get('releaseDate') else ''
            genre = str(t.get('primaryGenreName', ''))
            art = str(t.get('artworkUrl100', '')).replace('100x100bb', size_str)

            ai = {
                'artist': artist,
                'album': f'{title} — {album}' if album else title,
                '__numtracks': '1',
                '#exact': True,
            }
            ti = {'title': title, 'artist': artist, 'album': album}
            if year:
                ai['year'] = ti['year'] = year
            if genre:
                ai['genre'] = ti['genre'] = genre
            if t.get('trackNumber'):
                ti['track'] = str(t['trackNumber'])
            if idx < 3 and art and self.cover_size > 0:
                try:
                    ti.update(retrieve_cover(art))
                except Exception:  # noqa: BLE001
                    pass
            res.append((ai, [ti]))
        return res

    def retrieve(self, info):
        return info, [dict(info)]


info = ItunesSource
