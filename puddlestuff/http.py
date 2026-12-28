"""The one place puddletag sends web requests from: fetch. pyacoustid
still sends AcoustID's itself."""

import gzip
import http.client
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from . import version_string
from .translations import translate


class WebServiceError(OSError):
    pass


class RetrievalError(WebServiceError):
    def __init__(self, msg, code=0):
        WebServiceError.__init__(self, msg)
        self.code = code


# MusicBrainz asks for "Application name/<version> ( contact-url )".
DEFAULT_USERAGENT = f'puddletag/{version_string} ( https://github.com/puddletag/puddletag )'
useragent = DEFAULT_USERAGENT
# Seconds a request waits for the server before it gives up.
TIMEOUT = 30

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
        return request


def _send(uri, headers):
    """Sends one request: the reply's bytes, unzipped, and its HTTP code."""
    request = urllib.request.Request(uri)
    request.add_header('Accept-Encoding', 'gzip')
    request.add_header('User-Agent', get_useragent())
    for name, value in headers.items():
        request.add_header(name, value)
    with urllib.request.build_opener(_Redirects).open(request, timeout=TIMEOUT) as page:
        data = page.read()
    zipped = page.headers.get('Content-Encoding', '').lower() in ('gzip', 'x-gzip')
    # A caller that sends its own Accept-Encoding unzips the reply itself.
    if zipped and 'accept-encoding' not in map(str.lower, headers):
        data = gzip.decompress(data)
    return data, page.code


def fetch(url, headers=None, *, code=False, gap=0):
    """The bytes at url, or (bytes, HTTP code) with code=True; a failure is
    a RetrievalError.

    gap: seconds between the starts of two requests to url's host, whoever
    sends them."""
    uri = iri_to_uri(url)
    # Not Request.host: behind a proxy that becomes the proxy's.
    host = urllib.parse.urlsplit(uri).hostname
    try:
        _wait_for_turn(host, gap)
        reply = _send(uri, headers or {})
    except urllib.error.HTTPError as e:
        raise RetrievalError(str(e), e.code) from e
    except urllib.error.URLError as e:
        raise RetrievalError(translate('Defaults', 'Connection Error: {}').format(e.reason)) from e
    except (EOFError, OSError, http.client.HTTPException, zlib.error) as e:
        raise RetrievalError(translate('Defaults', 'Connection Error: {}').format(e)) from e
    return reply if code else reply[0]
