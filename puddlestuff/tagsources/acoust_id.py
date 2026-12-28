import json
import logging
import os
from itertools import chain, product, starmap

# Only to run fpcalc: AcoustID's requests go through fetch.
from acoustid import FingerprintGenerationError, NoBackendError
from acoustid import fingerprint_file as run_fpcalc
from PyQt6.QtCore import QT_TRANSLATE_NOOP

from puddlestuff import audioinfo
from puddlestuff.constants import SPINBOX, TEXT
from puddlestuff.messages import Text, log_text
from puddlestuff.tagsources import MissingProgramError, RetrievalError, SubmissionError, fetch, set_status, write_log
from puddlestuff.tagsources.musicbrainz import retrieve_album
from puddlestuff.translations import translate
from puddlestuff.util import escape_html, isempty, to_string

RETRIEVE_MSG = translate('AcoustID', 'Retrieving AcoustID data: {} of {}.')
RETRIEVE_MB_MSG = translate('AcoustID', 'Retrieving MB album data: {}')
WEB_ERROR_MSG = translate('AcoustID', 'Error retrieving data: {}')
SUBMIT_ERROR_MSG = translate('AcoustID', 'Error submitting data: {}')
SUBMIT_MSG = translate('AcoustID', 'Submitting data to AcoustID: {} to {} of {}.')
NOTHING_SENT_MSG = translate('AcoustID', 'No files were submitted.')

# fpcalc isn't a Python package, so the text names the system's package.
FPCALC_MISSING = QT_TRANSLATE_NOOP(
    'Messages',
    "AcoustID needs fpcalc, Chromaprint's fingerprinting program, and puddletag can't "
    "find it. pip and uv can't install it: on Debian, Ubuntu and Mint install the "
    'libchromaprint-tools package; elsewhere, get fpcalc from '
    'https://acoustid.org/chromaprint.',
)

API_KEY = 'gT8GJxhO'
SERVER = 'https://api.acoustid.org/v2/'
# Seconds between two requests: AcoustID asks for no more than 3 a second.
GAP = 1 / 3


def album_hash(d):
    h = ''
    if 'album' in d:
        h = d['album']

    if 'year' in d:
        h += d['year']

    return hash(h)


def best_match(albums, tracks):
    hashed = {}
    data = (product(a, [t]) for a, t in zip(albums, tracks))

    for album, track in chain(*data):
        key = album_hash(album)
        if key not in hashed:
            hashed[key] = [album, 1, [track]]
        else:
            hashed[key][1] += 1
            hashed[key][2].append(track)

    matched_tracks = []
    ret = []

    for key in sorted(hashed, key=lambda i: hashed[i][1], reverse=True):
        album, count, tracks = hashed[key]
        new_tracks = []

        for t in tracks:
            if t['#exact'] not in matched_tracks:
                new_tracks.append(t)
                matched_tracks.append(t['#exact'])
        if not new_tracks:
            continue
        ret.append([album, new_tracks])

    return ret


def convert_for_submit(tags):
    cipher = {
        '__bitrate': 'bitrate',
        'album': 'album',
        'artist': 'artist',
        'discnumber': 'discno',
        'mbrainz_track_id': 'mbid',
        'musicip_puid': 'puid',
        'title': 'track',
        'track': 'trackno',
        'year': 'year',
    }
    joined = ('album', 'artist', 'track')

    ret = {}
    for field, value in tags.items():
        if field not in cipher:
            continue
        values = [value] if isinstance(value, str) else [v for v in value if v]
        if any(values):
            name = cipher[field]
            ret[name] = '; '.join(values) if name in joined else values[0]

    bitrate = ret.pop('bitrate', '').split(' ')[0]
    if bitrate not in ('', '0'):
        ret['bitrate'] = bitrate

    # The service reads these as whole numbers.
    numbers = {
        'discno': ret.pop('discno', '').split('/')[0],
        'trackno': ret.pop('trackno', '').split('/')[0],
        'year': ret.pop('year', '')[:4],
    }
    ret.update((name, text) for name, text in numbers.items() if text.isdecimal())

    return ret


def fpcalc_missing():
    """Logs the missing fpcalc once and returns its message, translated."""
    return log_text(Text(FPCALC_MISSING))


def fingerprint_file(fn):
    duration, fingerprint = run_fpcalc(fn, force_fpcalc=True)
    return duration, to_string(fingerprint)


def id_in_tag(tag):
    # Older versions wrote a fingerprint as one value a byte. Picard's field
    # reads as Acoustid Fingerprint in an MP3.
    for field in ('acoustid_fingerprint', 'Acoustid Fingerprint'):
        if field in tag and len(tag[field]) == 1:
            fp = to_string(tag[field])
            break
    else:
        return

    if '__length' in tag:
        duration = audioinfo.lnglength(tag['__length'])
    else:
        return

    # A format whose length puddletag can't read shows 00:00, and the service
    # refuses a length of 0.
    if duration:
        return (duration, fp)


def bad_reply():
    return RetrievalError(translate('AcoustID', "The server's reply isn't an AcoustID reply."))


def read_reply(data):
    """AcoustID's reply as a dict, or None when it isn't one."""
    try:
        reply = json.loads(data)
    except ValueError:
        return None
    return reply if isinstance(reply, dict) and 'status' in reply else None


def ask(method, fields):
    """AcoustID's reply to a form sent to method, lookup or submit."""
    try:
        reply = read_reply(fetch(SERVER + method, data={'format': 'json', **fields}, gap=GAP))
    except RetrievalError as e:
        # AcoustID's own refusals come as an HTTP error, whose body says why.
        reply = read_reply(e.body)
        if reply is None:
            raise
    if reply is None:
        raise bad_reply()
    return reply


def send_fingerprints(userkey, tracks):
    """Submits up to ten files' fields; a RetrievalError when AcoustID refuses."""
    fields = {'client': API_KEY, 'user': userkey}
    for i, track in enumerate(tracks):
        fields.update((f'{name}.{i}', value) for name, value in track.items())
        fields[f'duration.{i}'] = int(track['duration'])
    reply = ask('submit', fields)
    if reply['status'] != 'ok':
        error = reply.get('error', {})
        raise RetrievalError(translate('AcoustID', 'error {}: {}').format(error.get('code'), error.get('message')))


def match(apikey, path, fp=None, dur=None, meta='releases recordings tracks'):
    """Look up the metadata for an audio file. If ``parse`` is true,
    then ``parse_lookup_result`` is used to return an iterator over
    small tuple of relevant information; otherwise, the full parsed JSON
    response is returned.
    """
    path = os.path.abspath(os.path.expanduser(path))
    if None in (fp, dur):
        dur, fp = fingerprint_file(path)
    response = ask('lookup', {'client': apikey, 'duration': int(dur), 'fingerprint': fp, 'meta': meta})
    return response, fp


def parse_release_data(rel):
    info = {}
    info['__numtracks'] = str(rel.get('track_count', ''))
    info['album'] = rel.get('title', '')

    if 'date' in rel:
        date = rel['date']
        info['year'] = '-'.join(str(z).zfill(2) for z in map(date.get, ('year', 'month', 'day')) if z)
    info['country'] = rel.get('country', '')
    info['discs'] = str(rel.get('medium_count', ''))
    info['#album_id'] = rel['id']
    info['mbrainz_album_id'] = rel['id']
    if 'mediums' in rel:
        info['track'] = str(rel['mediums'][0]['tracks'][0].get('position', ''))
    return dict((k, v) for k, v in info.items() if not isempty(v))


def parse_lookup_result(data, albums=False, fp=None):
    if data['status'] != 'ok':
        message = data.get('error', {}).get('message', f'status: {data["status"]}')
        raise RetrievalError(message)
    if 'results' not in data:
        raise bad_reply()

    if not data['results']:
        return None
    result = next((r for r in data['results'] if r.get('recordings')), data['results'][0])
    info = {}
    info['#score'] = result['score']
    info['acoustid_id'] = result['id']
    if not result.get('recordings'):
        # No recording attached. This result is not very useful.
        return {
            'acoustid_id': result['id'],
            '#score': result['score'],
            'acoustid_fingerprint': fp,
        }

    if fp:
        info['acoustid_fingerprint'] = fp

    tracks = [parse_recording_data(r, info) for r in result['recordings']]

    return tracks


def parse_recording_data(data, info=None):
    track = {} if info is None else info.copy()

    try:
        track['title'] = data['title']
    except KeyError:
        track['mbrainz_track_id'] = data['id']
        return {}, track
    if 'duration' in data:
        track['__length'] = audioinfo.strlength(data['duration'])
    track['mbrainz_track_id'] = data['id']

    artists = data.get('artists') or [{'name': ''}]
    track['artist'] = artists[0]['name']
    if track['artist']:
        track['mbrainz_artist_id'] = artists[0]['id']

    if 'releases' in data:
        album_info = list(map(parse_release_data, data['releases']))
    else:
        album_info = []

    track = dict((k, v) for k, v in track.items() if not isempty(v))

    if 'artist' in track:
        for album in album_info:
            if 'artist' not in album:
                album['artist'] = track['artist']

    return album_info, track


def find_track(track, release_tracks):
    """The position of the release's track this match is: by recording id,
    which AcoustID and MusicBrainz share, or else by title. A track already
    given to a file isn't given to a second one. None if there's none."""
    free = [(index, t) for index, t in enumerate(release_tracks) if '#exact' not in t]
    recording_id = track.get('mbrainz_track_id')
    for index, t in free:
        if recording_id and t.get('mbrainz_track_id') == recording_id:
            return index
    for index, t in free:
        if t['title'] == track['title']:
            return index


def retrieve_album_info(album, tracks):
    if not album:
        return album, tracks
    artist, title = album.get('artist', ''), album['album']
    msg = f'<b>{escape_html(artist)} - {escape_html(title)}</b>'
    write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving MB album data: %s'), f'{artist} - {title}')
    set_status(RETRIEVE_MB_MSG.format(msg))

    info, new_tracks = retrieve_album(album['mbrainz_album_id'])
    for t in tracks:
        index = find_track(t, new_tracks)
        if index is None:
            new_tracks.append(t)
        else:
            t.update(new_tracks[index])
            new_tracks[index] = t

    return info, new_tracks


class AcoustID:
    name = 'AcoustID'
    group_by = ['album', None]

    def __init__(self):
        object.__init__(self)
        self.min_score = 0.80
        self.preferences = [
            [translate('AcoustID', 'Minimum Score'), SPINBOX, [0, 100, 80], 'Minimum Score'],
            [translate('AcoustID', 'AcoustID Key'), TEXT, '', 'AcoustID Key'],
        ]
        self.__user_key = ''

    def search(self, artist, fns=None):

        tracks = []
        albums = []

        # Mass Tagging's recheck passes copies of another source's data, not files.
        fns = [fn for fn in fns if hasattr(fn, 'filepath')]
        fns_len = len(fns)
        for i, fn in enumerate(fns):
            disp_fn = audioinfo.decode_fn(fn.filepath)
            write_log('%s', disp_fn)
            try:
                fp = id_in_tag(fn)
                if fp:
                    write_log(QT_TRANSLATE_NOOP('Messages', 'Found AcoustID in file.'))
                    dur, fp = fp
                else:
                    write_log(QT_TRANSLATE_NOOP('Messages', 'Calculating ID'))
                    dur, fp = (None, None)

                write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving AcoustID data: %s of %s.'), i + 1, fns_len)
                set_status(RETRIEVE_MSG.format(i + 1, fns_len))

                data, fp = match(API_KEY, fn.filepath, fp, dur)
                write_log(QT_TRANSLATE_NOOP('Messages', 'Parsing Data'))

                info = parse_lookup_result(data, fp=fp)
            except NoBackendError:
                raise MissingProgramError(fpcalc_missing()) from None
            except FingerprintGenerationError as e:
                write_log(QT_TRANSLATE_NOOP('Messages', 'Error generating fingerprint: %s'), e)
                continue
            except RetrievalError as e:
                set_status(WEB_ERROR_MSG.format(str(e)))
                write_log(QT_TRANSLATE_NOOP('Messages', 'Error retrieving data: %s'), e)
                if not tracks:
                    raise RetrievalError(WEB_ERROR_MSG.format(str(e)), e.code) from e
                break

            if hasattr(info, 'items'):
                if info['#score'] >= self.min_score:
                    albums.append([{}])
                    info['#exact'] = fn
                    tracks.append(info)
            elif info is not None:
                for album, track in info:
                    if track and track['#score'] >= self.min_score:
                        track['#exact'] = fn
                        tracks.append(track)
                        albums.append(album if album else [{}])

        return starmap(retrieve_album_info, best_match(albums, tracks))

    def submit(self, fns):
        if not self.__user_key:
            raise SubmissionError(translate('AcoustID', 'Please enter AcoustID user key in settings.'))

        fns_len = len(fns)
        data = []
        numbers = []
        sent = False
        for i, fn in enumerate(fns):
            try:
                disp_fn = audioinfo.decode_fn(fn.filepath)
            except AttributeError:
                disp_fn = fn['__path']
            write_log(QT_TRANSLATE_NOOP('Messages', 'File #%s: %s'), i + 1, disp_fn)

            try:
                fp = id_in_tag(fn)
                if fp:
                    write_log(QT_TRANSLATE_NOOP('Messages', 'Found AcoustID in file.'))
                    dur, fp = fp
                else:
                    write_log(QT_TRANSLATE_NOOP('Messages', 'Calculating ID'))
                    dur, fp = fingerprint_file(fn.filepath)
            except NoBackendError:
                raise SubmissionError(fpcalc_missing()) from None
            except FingerprintGenerationError as e:
                logging.debug('Fingerprint failed: %s', disp_fn, exc_info=True)
                write_log(QT_TRANSLATE_NOOP('Messages', 'Error generating fingerprint: %s'), e)
                continue

            info = {
                'duration': str(int(dur)),
                'fingerprint': str(fp),
            }

            info.update(convert_for_submit(fn))
            data.append(info)
            numbers.append(i + 1)

            if len(data) > 9:
                self.__send(data, numbers, fns_len)
                sent = True
                data, numbers = [], []

        if data:
            self.__send(data, numbers, fns_len)
            sent = True

        if not sent:
            return NOTHING_SENT_MSG

    def __send(self, data, numbers, total):
        msg = SUBMIT_MSG.format(numbers[0], numbers[-1], total)
        write_log(
            QT_TRANSLATE_NOOP('Messages', 'Submitting data to AcoustID: %s to %s of %s.'),
            numbers[0],
            numbers[-1],
            total,
        )
        set_status(msg)
        try:
            send_fingerprints(self.__user_key, data)
        except RetrievalError as e:
            logging.debug('Submit failed', exc_info=True)
            message = SUBMIT_ERROR_MSG.format(str(e))
            write_log(QT_TRANSLATE_NOOP('Messages', 'Error submitting data: %s'), e)
            raise SubmissionError(message) from e

    def retrieve(self, info):
        return None

    def applyPrefs(self, args):
        self.min_score = args[0] / 100.0
        self.__user_key = args[1]


info = AcoustID
