"""The web requests puddletag sends (puddlestuff/http.py): the user agent and
the address they carry, the errors a download ends in, compressed replies and
the gap between requests to a host, redirects and a server that is busy.

The docs' example tag source plugin (docs/source/tagsource_plugin) asks
plugins to "use puddlestuff.tagsources.urlopen instead of the generic urllib
functions ... Pass it your url and it'll return your data", and to "Raise
puddlestuff.tagsources.RetrievalError if an error occurs". Pages come from
the local web server (tests/conftest.py); every page and address here is
synthetic.
"""

import ast
import contextlib
import email.utils
import errno
import gzip
import socket
import threading
import time
from pathlib import Path

import pytest

from puddlestuff import http, tagsources, version_string
from puddlestuff.http import RetrievalError, iri_to_uri
from puddlestuff.tagsources import discogs, musicbrainz

# preferences.txt: "The default names puddletag, its version and its
# address, as MusicBrainz asks of every program" ("Application
# name/<version> ( contact-url )").
DEFAULT_USERAGENT = f'puddletag/{version_string} ( https://github.com/puddletag/puddletag )'


@pytest.fixture
def closed_port():
    """A local address nothing listens on. The port stays bound, so no other
    program takes it during the test."""
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    yield f'http://127.0.0.1:{sock.getsockname()[1]}/'
    sock.close()


@pytest.fixture
def unknown_host(monkeypatch):
    """An address whose host no name server knows (.invalid, RFC 2606). Its
    lookup fails as the system's resolver fails it (glibc's message), before
    the network guard sees it; other hosts go to the guard as before."""
    guarded = socket.getaddrinfo

    def getaddrinfo(host, *args, **kwargs):
        if host == 'unknown.invalid':
            raise socket.gaierror(socket.EAI_NONAME, 'Name or service not known')
        return guarded(host, *args, **kwargs)

    monkeypatch.setattr(socket, 'getaddrinfo', getaddrinfo)
    return 'http://unknown.invalid/'


@pytest.fixture
def silent_server():
    """A local address that takes connections and never answers. Closing it
    at teardown frees any request still waiting."""
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    yield f'http://127.0.0.1:{listener.getsockname()[1]}/'
    listener.close()


@pytest.fixture
def hanging_up_server():
    """A local address that reads one request and hangs up without an
    answer."""
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()

    def hang_up():
        try:
            connection, _ = listener.accept()
        except OSError:
            return
        with connection:
            request = b''
            while b'\r\n\r\n' not in request:
                chunk = connection.recv(1024)
                if not chunk:
                    break
                request += chunk

    thread = threading.Thread(target=hang_up, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{listener.getsockname()[1]}/'
    listener.close()
    thread.join(1)


# Downloading a page ----------------------------------------------------------


@pytest.mark.parametrize(
    ('setting', 'sent'),
    [
        pytest.param('', DEFAULT_USERAGENT, id='empty'),
        pytest.param('Synthetic/1.0 ( https://example.org )', 'Synthetic/1.0 ( https://example.org )', id='set'),
    ],
)
def test_urlopen_sends_the_user_agent(web_server, monkeypatch, setting, sent):
    # preferences.txt: "The User-Agent puddletag sends to the web sites its
    # tag sources read (MusicBrainz, AcoustID, Discogs, FreeDB, Mp3tag's tag sources).
    # The default names puddletag, its version and its address, as MusicBrainz
    # asks of every program; leave it empty for the default."
    monkeypatch.setattr(http, 'useragent', http.useragent)
    http.set_useragent(setting)
    web_server.add('/page', b'Synthetic page')
    tagsources.urlopen(web_server.url + '/page')
    assert web_server.requests[-1].headers['User-Agent'] == sent


@pytest.mark.parametrize(
    ('status', 'message'),
    [
        pytest.param(403, 'HTTP Error 403: Forbidden', id='forbidden'),
        pytest.param(404, 'HTTP Error 404: Not Found', id='not-found'),
        pytest.param(500, 'HTTP Error 500: Internal Server Error', id='server-error'),
    ],
)
def test_http_error_becomes_a_retrieval_error(web_server, status, message):
    # Example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
    # occurs." The docs are silent on the message and the code.
    web_server.add('/page', b'Synthetic error page', status=status, content_type='text/html')
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(web_server.url + '/page')
    assert str(error.value) == message
    assert error.value.code == status


# Docs-silent: a form is what a service's submit takes. Synthetic fields.
def test_a_form_is_posted(web_server):
    web_server.add('/form', b'Synthetic page')
    assert http.fetch(web_server.url + '/form', data={'name': 'Dvořák', 'number': 3}) == b'Synthetic page'
    [request] = web_server.requests
    assert request.method == 'POST'
    assert request.form == {'name': ['Dvořák'], 'number': ['3']}
    assert request.headers['Content-Type'] == 'application/x-www-form-urlencoded'


# RFC 9110, 15.5: "the server SHOULD send a representation containing an
# explanation of the error situation". Synthetic reason.
@pytest.mark.parametrize('zipped', [False, True], ids=['plain', 'gzipped'])
def test_an_http_error_keeps_what_the_server_said(web_server, zipped):
    body, headers = (
        (gzip.compress(b'Synthetic reason'), {'Content-Encoding': 'gzip'}) if zipped else (b'Synthetic reason', {})
    )
    web_server.add('/page', body, status=400, headers=headers)
    with pytest.raises(RetrievalError) as error:
        http.fetch(web_server.url + '/page')
    assert error.value.body == b'Synthetic reason'


# Docs-silent: a reply that breaks off is still the HTTP error. Synthetic: the
# body is shorter than its Content-Length says.
def test_an_http_error_whose_body_breaks_off_is_still_the_error(web_server):
    web_server.add('/page', b'Synthetic', status=400, headers={'Content-Length': '100'})
    with pytest.raises(RetrievalError) as error:
        http.fetch(web_server.url + '/page')
    assert str(error.value) == 'HTTP Error 400: Bad Request'
    assert error.value.code == 400
    assert error.value.body == b''


def test_refused_connection_becomes_a_retrieval_error(closed_port):
    # Example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
    # occurs." The docs are silent on the message and the code.
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(closed_port)
    assert str(error.value) == f'Connection Error: [Errno {errno.ECONNREFUSED}] Connection refused'
    assert error.value.code == 0


def test_unknown_host_becomes_a_retrieval_error(unknown_host):
    # Example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
    # occurs." The docs are silent on the message and the code.
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(unknown_host)
    assert str(error.value) == f'Connection Error: [Errno {socket.EAI_NONAME}] Name or service not known'
    assert error.value.code == 0


# Addresses with characters outside ASCII -------------------------------------


# RFC 3987, 3.1: "For each character in 'ucschar' or 'iprivate', apply steps
# 2.1 through 2.3 below." "Convert the character to a sequence of one or more
# octets using UTF-8", "Convert each octet to %HH". The query case is
# synthetic, the same rule.
@pytest.mark.parametrize(
    ('iri', 'uri'),
    [
        pytest.param('http://www.example.org/Dürst', 'http://www.example.org/D%C3%BCrst', id='path'),
        pytest.param(
            'http://www.example.org/red%09rosé#red',
            'http://www.example.org/red%09ros%C3%A9#red',
            id='keeps-percent-escapes',
        ),
        pytest.param('http://example.org/search?q=Björk', 'http://example.org/search?q=Bj%C3%B6rk', id='query'),
        # WHATWG URL standard: the path percent-encode set is "the query
        # percent-encode set and U+003F (?), U+005E (^), U+0060 (`), U+007B ({),
        # and U+007D (})", and the query percent-encode set "the C0 control
        # percent-encode set and U+0020 SPACE, ...": a space and the controls
        # become %XX. Synthetic address.
        pytest.param('http://example.org/a b', 'http://example.org/a%20b', id='space'),
    ],
)
def test_non_ascii_characters_are_percent_encoded_as_utf8(iri, uri):
    assert iri_to_uri(iri) == uri


# RFC 3987, 3.1: "Systems accepting IRIs MAY convert the ireg-name component
# of an IRI as follows (before step 2 above)": "Replace the ireg-name part of
# the IRI by the part converted using the ToASCII operation."
def test_non_ascii_host_is_encoded_in_idna():
    assert iri_to_uri('http://résumé.example.org') == 'http://xn--rsum-bpad.example.org'


# Synthetic: an address with nothing outside ASCII has nothing to encode.
def test_ascii_address_is_unchanged():
    assert (
        iri_to_uri('https://api.discogs.com/releases/249504?a=1&b=2')
        == 'https://api.discogs.com/releases/249504?a=1&b=2'
    )


# Synthetic: a plugin may download another site's page through
# discogs.urlopen, and a result's address may hold any character.
def test_discogs_downloads_a_non_ascii_address(web_server, clock):
    web_server.add('/Björk/cover.jpg', b'synthetic image')
    assert discogs.urlopen(web_server.url + '/Björk/cover.jpg') == b'synthetic image'
    assert web_server.requests[-1].path == '/Björk/cover.jpg'


# The example plugin: "turns every failure into a RetrievalError". Synthetic
# addresses.
@pytest.mark.parametrize(
    'address',
    [
        pytest.param('http://a..b/x', id='bad-host'),
        pytest.param('http://[bad/x', id='bad-ipv6'),
        pytest.param('', id='empty'),
        pytest.param('mailto:a@example.org', id='mail'),
        pytest.param('cover.jpg', id='name-only'),
        pytest.param('/images/cover.jpg', id='no-host'),
        pytest.param('//example.org/cover.jpg', id='no-scheme'),
    ],
)
def test_an_address_fetch_cant_open_is_a_retrieval_error(address):
    with pytest.raises(RetrievalError) as error:
        http.fetch(address)
    assert str(error.value) == f'Not a web address: {address}'
    assert error.value.code == 0


# The maintainer's choice (not a quote): the address of a file on this
# computer is not fetched. Synthetic file.
def test_a_file_on_this_computer_is_not_fetched(tmp_path):
    path = tmp_path / 'secret.txt'
    path.write_text('synthetic')
    with pytest.raises(RetrievalError) as error:
        http.fetch(path.as_uri())
    assert str(error.value) == f'Not a web address: {path.as_uri()}'


# The maintainer's choice (not a quote): a picture held in its own address,
# as a page may give its cover, is still read. Synthetic data.
def test_a_cover_held_in_its_address_is_read():
    assert http.fetch('data:image/png;base64,c3ludGhldGlj') == b'synthetic'


# Failed downloads -------------------------------------------------------------

OPENERS = [
    pytest.param(discogs.urlopen, id='discogs'),
    pytest.param(musicbrainz.mb_urlopen, id='musicbrainz'),
    pytest.param(tagsources.urlopen, id='shared'),
]


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs."
def test_dropped_connection_becomes_a_retrieval_error(hanging_up_server):
    with pytest.raises(RetrievalError, match='^Connection Error: ') as error:
        tagsources.urlopen(hanging_up_server)
    assert error.value.code == 0


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs." A server that never answers is an error, not an endless wait.
@pytest.mark.timeout(10)
def test_silent_server_times_out(silent_server, monkeypatch):
    monkeypatch.setattr(http, 'TIMEOUT', 0.2)
    with pytest.raises(RetrievalError, match='^Connection Error: timed out$') as error:
        tagsources.urlopen(silent_server)
    assert error.value.code == 0


# The example plugin: "Pass it your url and it'll return your data." An
# address may hold any character (an Mp3tag script's cover, for one).
def test_urlopen_downloads_a_non_ascii_address(web_server):
    web_server.add('/Björk/cover.jpg', b'synthetic image')
    assert tagsources.urlopen(web_server.url + '/Björk/cover.jpg') == b'synthetic image'
    assert web_server.requests[-1].path == '/Björk/cover.jpg'


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs." Discogs and MusicBrainz have their own openers, the other sources
# and plugins the shared one: all give the same error the same code.
@pytest.mark.parametrize('opener', OPENERS)
@pytest.mark.parametrize('status', [403, 404, 500], ids=['forbidden', 'not-found', 'server-error'])
def test_every_download_reports_the_http_status(web_server, clock, opener, status):
    web_server.add('/page', b'Synthetic error page', status=status, content_type='text/html')
    with pytest.raises(RetrievalError) as error:
        opener(web_server.url + '/page')
    assert error.value.code == status


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs." The same refused connection reads the same in each.
@pytest.mark.parametrize('opener', OPENERS)
def test_every_download_reports_a_connection_error_alike(closed_port, clock, opener):
    with pytest.raises(RetrievalError) as error:
        opener(closed_port)
    assert str(error.value) == f'Connection Error: [Errno {errno.ECONNREFUSED}] Connection refused'
    assert error.value.code == 0


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs." Discogs' server not answering is an error, not an endless wait.
@pytest.mark.timeout(10)
def test_discogs_download_times_out(silent_server, monkeypatch, clock):
    monkeypatch.setattr(http, 'TIMEOUT', 0.2)
    with pytest.raises(RetrievalError, match='^Connection Error: timed out$') as error:
        discogs.urlopen(silent_server)
    assert error.value.code == 0


# Compressed replies -----------------------------------------------------------

ZIPPED = gzip.compress(b'Synthetic page ' * 20)
# A download that breaks off, one whose bytes changed on the way, and one
# whose checksum is wrong (synthetic).
DAMAGED = {
    'bad-checksum': ZIPPED[:-8] + bytes(8),
    'corrupt': ZIPPED[:12] + bytes(byte ^ 0xFF for byte in ZIPPED[12:]),
    'cut-off': ZIPPED[:-6],
}


# RFC 9110, 12.5.3: "When sent by a user agent in a request, Accept-Encoding
# indicates the content codings acceptable in a response."
@pytest.mark.parametrize('opener', OPENERS)
def test_every_download_accepts_gzip(web_server, clock, opener):
    web_server.add('/page', b'Synthetic page')
    opener(web_server.url + '/page')
    assert web_server.requests[-1].headers['Accept-Encoding'] == 'gzip'


# RFC 9110, 8.4: "what decoding mechanisms have to be applied in order to
# obtain data"; 8.4.1.3: 'A recipient SHOULD consider "x-gzip" to be
# equivalent to "gzip".'
@pytest.mark.parametrize('opener', OPENERS)
@pytest.mark.parametrize('coding', ['gzip', 'x-gzip'])
def test_a_gzipped_reply_is_unzipped(web_server, clock, opener, coding):
    web_server.add('/page', ZIPPED, headers={'Content-Encoding': coding})
    assert opener(web_server.url + '/page') == b'Synthetic page ' * 20


# The example plugin: "turns every failure into a RetrievalError".
@pytest.mark.parametrize('opener', OPENERS)
@pytest.mark.parametrize('damage', sorted(DAMAGED))
def test_a_damaged_gzip_reply_is_a_retrieval_error(web_server, clock, opener, damage):
    web_server.add('/page', DAMAGED[damage], headers={'Content-Encoding': 'gzip'})
    with pytest.raises(RetrievalError, match='^Connection Error: ') as error:
        opener(web_server.url + '/page')
    assert error.value.code == 0


# RFC 9110, 8.4: "the sender that applied the encodings MUST generate a
# Content-Encoding header field". A file that is itself a .gz has none.
@pytest.mark.parametrize('opener', OPENERS)
def test_a_reply_not_marked_as_gzip_is_kept(web_server, clock, opener):
    web_server.add('/page', ZIPPED)
    assert opener(web_server.url + '/page') == ZIPPED


# Docs-silent: a plugin written before puddletag unzipped replies asks for
# gzip itself and unzips what it gets.
def test_a_caller_that_asks_for_gzip_unzips_it_itself(web_server):
    web_server.add('/page', ZIPPED, headers={'Content-Encoding': 'gzip'})
    assert tagsources.urlopen(web_server.url + '/page', headers={'accept-encoding': 'gzip'}) == ZIPPED


# Too large a reply ------------------------------------------------------------

MB = 1024 * 1024
# Synthetic replies of more than 1 MB; the last only announces its size.
TOO_LARGE = {
    'announced': (b'Synthetic', {'Content-Length': str(2 * MB)}),
    'chunked': (b'%x\r\n' % (MB + 1) + b'x' * (MB + 1) + b'\r\n0\r\n\r\n', {'Transfer-Encoding': 'chunked'}),
    'plain': (b'x' * (MB + 1), {}),
    'zipped': (gzip.compress(bytes(MB + 1)), {'Content-Encoding': 'gzip'}),
    'zipped-in-parts': (gzip.compress(bytes(600_000)) * 2, {'Content-Encoding': 'gzip'}),
}


@pytest.fixture
def one_megabyte(monkeypatch):
    """The largest reply fetch takes, 100 MB, set to 1."""
    monkeypatch.setattr(http, 'MAX_REPLY', MB)


# The example plugin: "turns every failure into a RetrievalError". The limit
# is the maintainer's choice (not a quote).
@pytest.mark.parametrize('opener', OPENERS)
@pytest.mark.parametrize('form', sorted(TOO_LARGE))
def test_a_reply_over_the_limit_is_refused(web_server, clock, one_megabyte, opener, form):
    body, headers = TOO_LARGE[form]
    web_server.add('/page', body, headers=headers)
    with pytest.raises(RetrievalError) as error:
        opener(web_server.url + '/page')
    assert str(error.value) == '127.0.0.1 sent more than 1 MB, the most puddletag takes.'
    assert error.value.code == 0


# The limit is the maintainer's choice (not a quote): a reply of just that
# size is within it.
@pytest.mark.parametrize('zipped', [False, True], ids=['plain', 'zipped'])
def test_a_reply_at_the_limit_is_taken(web_server, one_megabyte, zipped):
    body, headers = (gzip.compress(bytes(MB)), {'Content-Encoding': 'gzip'}) if zipped else (bytes(MB), {})
    web_server.add('/page', body, headers=headers)
    assert http.fetch(web_server.url + '/page') == bytes(MB)


# The example plugin: "Raise puddlestuff.tagsources.RetrievalError if an error
# occurs." What the server said over the limit, the maintainer's choice (not a
# quote), is left out. Synthetic page.
def test_an_error_page_over_the_limit_is_still_the_error(web_server, one_megabyte):
    web_server.add('/page', b'x' * (MB + 1), status=404)
    with pytest.raises(RetrievalError) as error:
        http.fetch(web_server.url + '/page')
    assert str(error.value) == 'HTTP Error 404: Not Found'
    assert error.value.code == 404
    assert error.value.body == b''


# The example plugin: "turns every failure into a RetrievalError". Synthetic:
# the body is shorter than its Content-Length says.
def test_a_plain_reply_that_breaks_off_is_a_retrieval_error(web_server):
    web_server.add('/page', b'Synthetic', headers={'Content-Length': '100'})
    with pytest.raises(RetrievalError, match='^Connection Error: ') as error:
        http.fetch(web_server.url + '/page')
    assert error.value.code == 0


# The gap between requests -----------------------------------------------------


# MusicBrainz's rate limiting page: "Your per-IP average must stay at about
# one request per second." Discogs: docs-silent.
@pytest.mark.parametrize('opener', [discogs.urlopen, musicbrainz.mb_urlopen], ids=['discogs', 'musicbrainz'])
def test_two_threads_are_a_second_apart(web_server, clock, monkeypatch, opener):
    read = clock.monotonic

    def slow():
        # Leaves the other thread time to read the same moment.
        now = read()
        time.sleep(0.05)
        return now

    monkeypatch.setattr(clock, 'monotonic', slow)
    web_server.add('/page', b'Synthetic page')
    threads = [threading.Thread(target=opener, args=(web_server.url + '/page',)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert len(web_server.requests) == 2
    assert clock.sleeps == [1]


# Docs-silent: a server that doesn't answer holds up no other lookup.
@pytest.mark.timeout(10)
def test_a_server_that_hangs_holds_up_no_other_request(clock, monkeypatch):
    monkeypatch.setattr(http, 'TIMEOUT', 20)
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    listener.settimeout(3)
    address = f'http://127.0.0.1:{listener.getsockname()[1]}/'

    def ask():
        with contextlib.suppress(RetrievalError):
            musicbrainz.mb_urlopen(address)

    threads = [threading.Thread(target=ask) for _ in range(2)]
    for thread in threads:
        thread.start()
    connections = []
    try:
        connections = [listener.accept()[0] for _ in range(2)]
    finally:
        for connection in connections:
            connection.close()
        listener.close()
        for thread in threads:
            thread.join(5)
    assert len(connections) == 2


# Docs-silent: each host's gap is its own.
def test_two_hosts_do_not_wait_for_each_other(web_server, clock):
    web_server.add('/page', b'Synthetic page')
    musicbrainz.mb_urlopen(web_server.url + '/page')
    discogs.urlopen(web_server.other_url + '/page')
    assert clock.sleeps == []


# MusicBrainz's rate limiting page: "Your per-IP average must stay at about
# one request per second." Per IP, not per caller.
def test_every_caller_keeps_a_hosts_gap(web_server, clock):
    web_server.add('/page', b'Synthetic page')
    musicbrainz.mb_urlopen(web_server.url + '/page')
    tagsources.urlopen(web_server.url + '/page')
    assert clock.sleeps == [1]


# Docs-silent: the shared urlopen has no gap of its own.
def test_a_host_without_a_gap_is_asked_at_once(web_server, clock):
    web_server.add('/page', b'Synthetic page')
    tagsources.urlopen(web_server.url + '/page')
    tagsources.urlopen(web_server.url + '/page')
    assert clock.sleeps == []


# Redirects --------------------------------------------------------------------


# RFC 9110, 15.4: "Consider removing header fields that were not
# automatically generated by the implementation [...] where there are
# security implications; this includes but is not limited to Authorization
# and Cookie." The token and pages are synthetic.
def test_a_redirect_to_another_site_does_not_get_the_token(web_server, clock):
    web_server.add('/page', status=302, headers={'Location': web_server.other_url + '/moved'})
    web_server.add('/moved', b'Synthetic page')
    assert discogs.urlopen(web_server.url + '/page', 'synthetic-token') == b'Synthetic page'
    first, second = web_server.requests
    assert first.headers['Authorization'] == 'Discogs token=synthetic-token'
    assert second.headers['Authorization'] is None


# The same rule: a redirect within the site stays where the token is meant
# for, and Discogs refuses a request without it. The token and pages are
# synthetic.
def test_a_redirect_on_the_same_site_keeps_the_token(web_server, clock):
    web_server.add('/page', status=302, headers={'Location': web_server.url + '/moved'})
    web_server.add('/moved', b'Synthetic page')
    assert discogs.urlopen(web_server.url + '/page', 'synthetic-token') == b'Synthetic page'
    first, second = web_server.requests
    assert first.headers['Authorization'] == second.headers['Authorization'] == 'Discogs token=synthetic-token'


# RFC 9110, 15.4: "the user agent MAY automatically redirect its request to
# the URI referenced by the Location field value". Synthetic: the redirect's
# own body breaks off.
def test_a_redirects_own_body_is_not_read(web_server):
    web_server.add('/page', status=302, headers={'Content-Length': '100', 'Location': web_server.url + '/moved'})
    web_server.add('/moved', b'Synthetic page')
    assert http.fetch(web_server.url + '/page') == b'Synthetic page'


# The example plugin: "turns every failure into a RetrievalError". Synthetic:
# a page that redirects to itself.
def test_a_redirect_loop_is_an_http_error(web_server):
    web_server.add('/loop', b'x' * 10, status=302, headers={'Location': web_server.url + '/loop'})
    with pytest.raises(RetrievalError) as error:
        http.fetch(web_server.url + '/loop')
    assert error.value.code == 302


# A server that is busy --------------------------------------------------------


def refuse(web_server, status=503, times=1, **headers):
    """/page answers status, times times, then the page (synthetic)."""
    web_server.add('/page', b'Synthetic page')
    web_server.add('/page', b'', status=status, headers=headers, times=times)


# RFC 6585, 4: 429 "indicates that the user has sent too many requests in a
# given amount of time"; RFC 9110, 15.6.4: 503 "will likely be alleviated
# after some delay". Without a Retry-After the wait is docs-silent: the
# maintainer's call.
@pytest.mark.parametrize('opener', OPENERS)
@pytest.mark.parametrize('status', [429, 503])
def test_a_busy_server_is_asked_once_more(web_server, clock, opener, status):
    refuse(web_server, status)
    assert opener(web_server.url + '/page') == b'Synthetic page'
    assert len(web_server.requests) == 2
    assert clock.sleeps == [2]


def http_date(seconds):
    return email.utils.formatdate(seconds, usegmt=True)


def rfc850_date(seconds):
    return time.strftime('%A, %d-%b-%y %H:%M:%S GMT', time.gmtime(seconds))


def asctime_date(seconds):
    return time.asctime(time.gmtime(seconds))


# RFC 9110, 10.2.3: Retry-After is "either an HTTP-date or a number of seconds
# to delay after receiving the response"; 5.6.7: "MUST accept all three
# HTTP-date formats". The clock starts at 1,000,000 s, a day in 1970: the
# two-digit year of the second form reads as 1970.
@pytest.mark.parametrize(
    'value, waited',
    [
        ('0', []),
        ('3', [3]),
        ('5', [5]),
        (lambda now: http_date(now + 3), [3]),
        (lambda now: rfc850_date(now + 3), [3]),
        (lambda now: asctime_date(now + 3), [3]),
        (lambda now: http_date(now - 9), []),
    ],
    ids=['zero', 'three', 'five', 'imf-date', 'rfc850-date', 'asctime-date', 'date-in-the-past'],
)
def test_retry_after_is_waited_out(web_server, clock, value, waited):
    refuse(web_server, **{'Retry-After': value(clock.time()) if callable(value) else value})
    assert tagsources.urlopen(web_server.url + '/page') == b'Synthetic page'
    assert clock.sleeps == waited


# RFC 9110, 10.2.3: "delay-seconds = 1*DIGIT". What isn't one is as good as
# no header.
@pytest.mark.parametrize('value', ['', '-1', '1.5', 'soon'])
def test_a_retry_after_that_says_nothing_is_ignored(web_server, clock, value):
    refuse(web_server, **{'Retry-After': value})
    assert tagsources.urlopen(web_server.url + '/page') == b'Synthetic page'
    assert clock.sleeps == [2]


# RFC 9110, 10.2.3: Retry-After says "how long the user agent ought to wait
# before making a follow-up request". Docs-silent: a longer wait than a
# lookup may take isn't made.
@pytest.mark.parametrize(
    'value', ['6', '120', lambda now: http_date(now + 60)], ids=['six-seconds', 'two-minutes', 'a-minute-ahead']
)
def test_a_server_that_asks_for_longer_is_not_asked_again(web_server, clock, value):
    refuse(web_server, 429, None, **{'Retry-After': value(clock.time()) if callable(value) else value})
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(web_server.url + '/page')
    assert str(error.value) == 'HTTP Error 429: Too Many Requests'
    assert error.value.code == 429
    assert len(web_server.requests) == 1
    assert clock.sleeps == []


# RFC 9110, 15.6.4: a 503 "will likely be alleviated after some delay". One
# more request is the limit: the error is then the server's last word.
def test_a_second_refusal_is_the_error(web_server, clock):
    refuse(web_server, 503, None)
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(web_server.url + '/page')
    assert str(error.value) == 'HTTP Error 503: Service Unavailable'
    assert error.value.code == 503
    assert len(web_server.requests) == 2


# Docs-silent: only the two answers that say "later" are asked again.
@pytest.mark.parametrize('status', [404, 500, 502])
def test_other_errors_are_not_asked_again(web_server, clock, status):
    refuse(web_server, status)
    with pytest.raises(RetrievalError) as error:
        tagsources.urlopen(web_server.url + '/page')
    assert error.value.code == status
    assert len(web_server.requests) == 1
    assert clock.sleeps == []


# Docs-silent: a caller in the window's own thread can't wait, as that freezes
# the window.
def test_no_wait_asks_once(web_server, clock):
    refuse(web_server)
    with pytest.raises(RetrievalError):
        http.fetch(web_server.url + '/page', wait=False)
    assert len(web_server.requests) == 1
    assert clock.sleeps == []


# menus.txt, Messages: "what it did for you".
def test_the_wait_is_listed(web_server, clock, listed):
    refuse(web_server, **{'Retry-After': '3'})
    tagsources.urlopen(web_server.url + '/page')
    assert listed() == [
        ('INFO', '127.0.0.1 is busy (HTTP Error 503: Service Unavailable): trying once more in a few seconds.')
    ]


# menus.txt, Messages: "what it did for you". The same from http.fetch, which
# the callers that aren't tag sources use: listed once, not twice.
def test_the_wait_is_listed_for_a_caller_that_is_not_a_tag_source(web_server, clock, listed):
    refuse(web_server, **{'Retry-After': '3'})
    http.fetch(web_server.url + '/page')
    assert listed() == [
        ('INFO', '127.0.0.1 is busy (HTTP Error 503: Service Unavailable): trying once more in a few seconds.')
    ]


# Every way out ----------------------------------------------------------------

SENDERS = (
    'PyQt6.QtNetwork',
    'PyQt6.QtWebEngineCore',
    'PyQt6.QtWebEngineWidgets',
    'acoustid',
    'ftplib',
    'http.client',
    'httpx',
    'requests',
    'urllib.request',
    'urllib3',
)


def imports_of(path):
    """What the file imports, as dotted names: `import a.b` is a.b, and
    `from a import b` and `from a.b import c` are a.b and a.b.c. A relative
    import is puddletag's own."""
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names += [f'{node.module}.{alias.name}' for alias in node.names]
    return names


# AGENTS.md: "Web requests go through `http.fetch` (`puddlestuff/http.py`),
# never through `urllib.request`, `requests` or another client; a test fails
# on any other way out." Of pyacoustid, AcoustID's source takes only the
# fpcalc runner and its errors, which send nothing; rhythmbox only turns a
# file: address into a path.
def test_nothing_else_sends_requests():
    package = Path(http.__file__).parent
    found = set()
    for path in [package.parent / 'puddletag', *package.rglob('*.py')]:
        for name in imports_of(path):
            if any(name == sender or name.startswith(sender + '.') for sender in SENDERS):
                found.add((path.relative_to(package.parent).as_posix(), name))
    assert sorted(found) == [
        ('puddlestuff/http.py', 'http.client'),
        ('puddlestuff/http.py', 'urllib.request'),
        ('puddlestuff/libraries/rhythmbox.py', 'urllib.request.url2pathname'),
        ('puddlestuff/tagsources/acoust_id.py', 'acoustid.FingerprintGenerationError'),
        ('puddlestuff/tagsources/acoust_id.py', 'acoustid.NoBackendError'),
        ('puddlestuff/tagsources/acoust_id.py', 'acoustid.fingerprint_file'),
    ]
