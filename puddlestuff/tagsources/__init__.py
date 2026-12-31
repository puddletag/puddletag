import logging
import re
from importlib import import_module

from PyQt6.QtCore import QT_TRANSLATE_NOOP, QObject, pyqtSignal

from .. import http

# get_useragent, iri_to_uri and set_useragent: for the plugins that import them from here.
from ..http import (
    RetrievalError,
    WebServiceError,
    get_useragent,  # noqa: F401
    iri_to_uri,  # noqa: F401
    set_useragent,  # noqa: F401
)
from ..messages import expected, translated
from ..util import translate


class SubmissionError(WebServiceError):
    def __init__(self, msg, code=0):
        WebServiceError.__init__(self, msg)
        self.code = code


class MissingProgramError(RetrievalError):
    """A program the tag source runs isn't installed: every search fails
    the same way until it is."""


class _SignalObject(QObject):
    statusChanged = pyqtSignal(str, name='statusChanged')
    logappend = pyqtSignal(str, name='logappend')


status_obj = _SignalObject()


def get_encoding(page, decode=False, default=None):
    encoding = None
    match = re.search(r'<\?xml(.+?)\?>', page, re.S)
    if match:
        enc = re.search(r"""encoding(?:\s*)=(?:\s*)["'](.+?)['"]""", match.group(), re.I)
        if enc:
            encoding = enc.groups()[0]

    if not encoding and default:
        encoding = default

    return encoding


def find_id(tracks, field):
    if not field:
        return
    for track in tracks:
        value = track.get(field)
        if isinstance(value, str):
            value = [value]
        if value and value[0]:
            return value[0]


def parse_searchstring(text):
    try:
        text = [z.split(';') for z in text.split('|') if z]
        return [(z.strip(), v.strip()) for z, v in text]
    except ValueError:
        raise RetrievalError(translate('Tag Sources', '<b>Error parsing artist/album combinations.</b>')) from None


def retrieve_cover(url):
    write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving cover: %s'), url)
    cover = urlopen(url)
    return {'__image': [{'data': cover}]}


def fields_to_write(source, fields):
    """The fields to write of what source retrieves, listed as in the Fields
    box: those in fields, unless the source's preferences leave it only some
    (its only_fields)."""
    return getattr(source, 'only_fields', None) or fields


def set_status(msg):
    status_obj.statusChanged.emit(msg)


def _say_busy(msg, *args):
    write_log(msg, *args)
    set_status(translated(msg, args))


def fetch(url, headers=None, data=None, *, code=False, gap=0):
    """http.fetch for a tag source: that a server is busy also shows in the
    Tag Sources window and Mass Tagging's log."""
    return http.fetch(url, headers, data, code=code, gap=gap, say=_say_busy)


def urlopen(url, mask=True, code=False, headers=None):
    """fetch() under the name plugins import. mask does nothing: it stays
    for the plugins that pass it."""
    return fetch(url, headers=headers, code=code)


def write_log(msg, *args):
    """Lists msg % args as an INFO message and sends its translation to the
    Mass Tagging window's log. A plugin may pass one translated str."""
    logging.info(msg, *args)
    status_obj.logappend.emit(translated(msg, args))


# The built-in tag sources' modules, with the name the Tag Sources window
# lists, which the warning gives when a module can't be imported.
BUILTIN_SOURCES = {
    'acoust_id': 'AcoustID',
    'apple_music': 'Apple Music',
    'discogs': 'Discogs.com',
    'freedb': 'FreeDB',
    'musicbrainz': 'MusicBrainz',
}


def builtin_sources():
    """The `info` of each built-in source that can be imported."""
    sources = []
    for module, name in BUILTIN_SOURCES.items():
        try:
            sources.append(getattr(import_module(f'puddlestuff.tagsources.{module}'), 'info'))
        except ImportError as ie:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', 'Tag source %s could not be loaded: %s'),
                name,
                ie,
                exc_info=True,
                extra={'expected': expected(ie)},
            )
    return sources


tagsources = builtin_sources()
