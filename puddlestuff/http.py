"""The one place puddletag sends web requests from: fetch."""

import datetime
import email.utils
import gzip
import http.client
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from PyQt6.QtCore import QT_TRANSLATE_NOOP

from . import version_string
from .translations import translate


class WebServiceError(OSError):
    pass


class RetrievalError(WebServiceError):
    """body: what the server sent with an HTTP error, which may say why."""

    def __init__(self, msg, code=0, body=b''):
        WebServiceError.__init__(self, msg)
        self.code = code
        self.body = body


# MusicBrainz asks for "Application name/<version> ( contact-url )".
DEFAULT_USERAGENT = f'puddletag/{version_string} ( https://github.com/puddletag/puddletag )'
useragent = DEFAULT_USERAGENT
# Seconds a request waits for the server before it gives up.
TIMEOUT = 30
# A server that answers 429 or 503 is asked once more: after the seconds
# its Retry-After gives, or RETRY_WAIT when it gives none. One that asks for
# more than MAX_RETRY_WAIT isn't asked again; quitting waits no longer than
# that for a lookup (puddleobjects.QUIT_WAIT).
RETRY_WAIT = 2
MAX_RETRY_WAIT = 5
# The most bytes fetch takes of a reply, as sent and unzipped: far above any
# real one (MusicBrainz's reply for a box set is 9 MB, and the largest of the
# Cover Art Archive's covers looked at 44 MB).
MAX_REPLY = 100 * 1024 * 1024
# The addresses fetch opens. Not file: the page an Mp3tag script reads gives
# its cover's address, which must not be a file on this computer.
SCHEMES = ('data', 'ftp', 'http', 'https')

# When each host may be asked again, by time.monotonic().
_free_at = {}
_free_at_lock = threading.Lock()


def iri_to_uri(iri):
    """The address as a URI (RFC 3987, 3.1): the host in IDNA; elsewhere
    spaces, control characters and every non-ASCII character as their UTF-8
    bytes, percent-encoded."""
    parts = urllib.parse.urlsplit(iri)
    netloc = parts.netloc.encode('idna').decode('ascii')
    path, query, fragment = (
        re.sub('[^\x21-\x7e]+', lambda m: urllib.parse.quote(m.group()), part)
        for part in (parts.path, parts.query, parts.fragment)
    )
    return urllib.parse.urlunsplit((parts.scheme, netloc, path, query, fragment))


def get_useragent():
    return useragent or DEFAULT_USERAGENT


def current_useragent(agent):
    """DEFAULT_USERAGENT when the text is a default of some version:
    Preferences saves the default of the day, so an older version's is
    the default too."""
    if re.fullmatch(r'puddletag/\S+( \( \S+ \))?', agent):
        return DEFAULT_USERAGENT
    return agent


def set_useragent(agent):
    global useragent
    useragent = current_useragent(agent)


def _wait_for_turn(host, gap):
    """Returns when host may be asked, and keeps the next request to it gap
    seconds away. The lock isn't held during a wait or a request: a server
    that doesn't answer holds up no other lookup."""
    while True:
        with _free_at_lock:
            wait = _free_at.get(host, 0) - time.monotonic()
            if wait <= 0:
                _free_at[host] = time.monotonic() + gap
                return
        time.sleep(wait)


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect without giving a caller's token to another site:
    urllib passes on every header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        # Not Request.host: behind a proxy that becomes the proxy's.
        old, new = (urllib.parse.urlsplit(r.full_url)[:2] for r in (req, request))
        if old != new:
            request.remove_header('Authorization')
        fp.close()  # urllib reads the redirect's own body, whatever its size.
        return request


class _TooLarge(OSError):
    """A reply over MAX_REPLY."""


def _read(page, headers):
    """The bytes of a reply, unzipped. Never more than MAX_REPLY."""
    with page:
        # length: what is still to come, where the server says it.
        if (getattr(page, 'length', None) or 0) > MAX_REPLY:
            raise _TooLarge
        zipped = page.headers.get('Content-Encoding', '').lower() in ('gzip', 'x-gzip')
        # A caller that sends its own Accept-Encoding unzips the reply itself.
        if zipped and 'accept-encoding' not in map(str.lower, headers):
            data = gzip.GzipFile(fileobj=page).read(MAX_REPLY + 1)
        else:
            data = page.read(MAX_REPLY + 1)
        if len(data) > MAX_REPLY:
            raise _TooLarge
        # read(n) says nothing of a reply that breaks off.
        if getattr(page, 'length', None):
            raise http.client.IncompleteRead(data, page.length)
    return data


def _error_body(error, headers):
    """What came with an HTTP error, or b'' when it can't be read."""
    try:
        return _read(error, headers)
    # ValueError: a redirect loop's error holds a reply already closed.
    except EOFError, OSError, ValueError, http.client.HTTPException, zlib.error:
        return b''


def _send(uri, headers, form):
    """Sends one request: the reply's bytes, unzipped, and its HTTP code."""
    request = urllib.request.Request(uri, form)
    request.add_header('Accept-Encoding', 'gzip')
    request.add_header('User-Agent', get_useragent())
    for name, value in headers.items():
        request.add_header(name, value)
    page = urllib.request.build_opener(_Redirects).open(request, timeout=TIMEOUT)
    return _read(page, headers), page.code


def _hold(host, seconds):
    """Keeps every request to host at least seconds away."""
    with _free_at_lock:
        _free_at[host] = max(_free_at.get(host, 0), time.monotonic() + seconds)


def _retry_wait(error):
    """The seconds after which a server that refused a request may be asked
    again (RFC 9110, 10.2.3, Retry-After), or None when it shouldn't be."""
    if error.code not in (429, 503):
        return None
    value = error.headers.get('Retry-After', '')
    try:
        if value.isdecimal():
            seconds = int(value)
        else:
            # An HTTP date is always in UTC; one of its forms doesn't say so.
            date = email.utils.parsedate_to_datetime(value).replace(tzinfo=datetime.UTC)
            seconds = max(0, date.timestamp() - time.time())
    except ValueError:
        seconds = RETRY_WAIT
    return seconds if seconds <= MAX_RETRY_WAIT else None


def fetch(url, headers=None, data=None, *, code=False, gap=0, wait=True, say=logging.info):
    """The bytes at url, or (bytes, HTTP code) with code=True; a failure is
    a RetrievalError.

    data: the fields of a form, a dict, which is then sent with POST.
    gap: seconds between the starts of two requests to url's host, whoever
    sends them. A server that says it's busy is asked once more, which
    say(msg, *args) tells the user. With wait=False neither happens: for
    the window's own thread, where a wait would freeze the window."""
    try:
        uri = iri_to_uri(url)
        parts = urllib.parse.urlsplit(uri)
        # Not Request.host: behind a proxy that becomes the proxy's.
        scheme, host = parts.scheme, parts.hostname
    except ValueError:
        scheme = None
    if scheme not in SCHEMES:
        raise RetrievalError(translate('Defaults', 'Not a web address: {}').format(url))
    headers = headers or {}
    form = None if data is None else urllib.parse.urlencode(data).encode('ascii')
    try:
        if wait:
            _wait_for_turn(host, gap)
        try:
            reply = _send(uri, headers, form)
        except urllib.error.HTTPError as e:
            seconds = _retry_wait(e) if wait else None
            if seconds is None:
                raise
            e.close()
            _hold(host, seconds)
            say(QT_TRANSLATE_NOOP('Messages', '%s is busy (%s): trying once more in a few seconds.'), host, e)
            _wait_for_turn(host, gap)
            reply = _send(uri, headers, form)
    except urllib.error.HTTPError as e:
        raise RetrievalError(str(e), e.code, _error_body(e, headers)) from e
    except urllib.error.URLError as e:
        raise RetrievalError(translate('Defaults', 'Connection Error: {}').format(e.reason)) from e
    except _TooLarge as e:
        raise RetrievalError(
            translate('Defaults', '{} sent more than {} MB, the most puddletag takes.').format(
                host, MAX_REPLY // (1024 * 1024)
            )
        ) from e
    except (EOFError, OSError, http.client.HTTPException, zlib.error) as e:
        raise RetrievalError(translate('Defaults', 'Connection Error: {}').format(e)) from e
    return reply if code else reply[0]
