"""Shared test setup.

puddlestuff fixes its config locations at import time (constants.py,
tagsources/__init__.py, the default argument of puddleobjects.winsettings), so
HOME and the XDG dirs are redirected here, when pytest imports this conftest
and before any test module imports puddlestuff.
"""

import atexit
import http.server
import importlib
import logging
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
from collections import defaultdict, deque
from copy import deepcopy
from dataclasses import dataclass
from email.message import Message
from functools import cache
from pathlib import Path

import mutagen
import mutagen.apev2
import pytest
from mutagen.easyid3 import EasyID3

_SANDBOX = os.path.realpath(tempfile.mkdtemp(prefix='puddletag-tests-'))
# atexit rather than a pytest hook, so the dir also goes when this conftest
# fails to import.
atexit.register(shutil.rmtree, _SANDBOX, ignore_errors=True)
_HOME = os.path.join(_SANDBOX, 'home')
os.environ['HOME'] = _HOME
os.environ['XDG_CONFIG_HOME'] = os.path.join(_HOME, '.config')
os.environ['XDG_DATA_HOME'] = os.path.join(_HOME, '.local', 'share')
os.environ['XDG_STATE_HOME'] = os.path.join(_HOME, '.local', 'state')
os.environ['XDG_CACHE_HOME'] = os.path.join(_HOME, '.cache')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt6.QtCore import QEvent, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox  # noqa: E402

import puddlestuff.resource  # noqa: E402,F401  registers the data:/icons: search paths
from puddlestuff import constants  # noqa: E402

for _path in (constants.CONFIGDIR, constants.LOGDIR, constants.SAVEDIR):
    if not _path.startswith(_SANDBOX + os.sep):
        raise RuntimeError(f'refusing to run: {_path} is outside the test sandbox')


# Slow threads ----------------------------------------------------------------


def pytest_addoption(parser):
    parser.addoption(
        '--slow-threads',
        choices=('start', 'end'),
        help='make every PuddleThread start, or end, 0.3 seconds late, to find the tests that do not wait for one',
    )


def pytest_configure(config):
    late = config.getoption('slow_threads')
    if late is None:
        return
    from puddlestuff.puddleobjects import PuddleThread

    run = PuddleThread.run

    def slow_run(self):
        if late == 'start':
            time.sleep(0.3)
        try:
            run(self)
        finally:
            if late == 'end':
                time.sleep(0.3)

    PuddleThread.run = slow_run


@pytest.fixture(scope='session')
def sandbox_root():
    return _SANDBOX


# Modal dialogs ---------------------------------------------------------------

_MODAL_FUNCTIONS = {
    QMessageBox: ('question', 'warning', 'critical', 'information', 'about', 'exec'),
    QDialog: ('exec',),
    QFileDialog: ('getOpenFileName', 'getOpenFileNames', 'getSaveFileName', 'getExistingDirectory'),
    QInputDialog: ('getText', 'getMultiLineText', 'getItem', 'getInt', 'getDouble'),
}


class ModalDialogs:
    """Stands in for every modal Qt dialog during a test.

    A test queues the answer a dialog should return, e.g.
    ``dialogs.answer('QMessageBox.question', QMessageBox.StandardButton.Yes)``.
    A dialog with no queued answer raises, and is also recorded in
    ``unexpected`` so the test still fails if puddletag swallows the exception
    in one of its ``except Exception`` blocks.
    """

    def __init__(self):
        self.calls = []
        self.unexpected = []
        self._answers = defaultdict(deque)

    def answer(self, name, *values):
        self._answers[name].extend(values)

    def unused_answers(self):
        return {name: list(values) for name, values in self._answers.items() if values}

    def _stub(self, name):
        def stub(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if not self._answers[name]:
                self.unexpected.append((name, args))
                raise AssertionError(f'unexpected modal dialog {name}{args!r}')
            return self._answers[name].popleft()

        return stub


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    # Read before the xfail plugin rewrites the report.
    if call.when == 'call':
        item._call_failed = call.excinfo is not None
    return (yield)


@pytest.fixture(autouse=True)
def dialogs(monkeypatch, request):
    guard = ModalDialogs()
    for cls, names in _MODAL_FUNCTIONS.items():
        for name in names:
            monkeypatch.setattr(cls, name, guard._stub(f'{cls.__name__}.{name}'))
    yield guard
    if guard.unexpected:
        pytest.fail(f'unexpected modal dialogs: {guard.unexpected!r}')
    # A test that failed before the dialog came up leaves its answers unused.
    if guard.unused_answers() and not getattr(request.node, '_call_failed', False):
        pytest.fail(f'queued dialog answers never used: {guard.unused_answers()!r}')


# Network ---------------------------------------------------------------------


class NetworkBlockedError(OSError):
    pass


_LOCAL_HOSTS = {None, 'localhost', '127.0.0.1', '::1'}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Blocks DNS lookups and connections to anything but local sockets.

    Attempts raise NetworkBlockedError, an OSError, so puddletag takes its
    usual network-failure path, and are recorded in the returned list so the
    test fails even when that path swallows the error.
    """
    attempts = []
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def getaddrinfo(host, *args, **kwargs):
        if host not in _LOCAL_HOSTS:
            attempts.append(('getaddrinfo', host))
            raise NetworkBlockedError(f'network access blocked in tests: {host!r}')
        return real_getaddrinfo(host, *args, **kwargs)

    def guard(real):
        def connect(sock, address):
            if sock.family == socket.AF_UNIX or address[0] in _LOCAL_HOSTS:
                return real(sock, address)
            attempts.append(('connect', address))
            raise NetworkBlockedError(f'network access blocked in tests: {address!r}')

        return connect

    monkeypatch.setattr(socket, 'getaddrinfo', getaddrinfo)
    monkeypatch.setattr(socket.socket, 'connect', guard(real_connect))
    monkeypatch.setattr(socket.socket, 'connect_ex', guard(real_connect_ex))
    yield attempts
    if attempts:
        pytest.fail(f'network access attempted: {attempts!r}')


# Local web server ------------------------------------------------------------


@dataclass
class ServedRequest:
    """A request the local web server answered: ``path`` unquoted, without
    the query; ``query`` as ``urllib.parse.parse_qs`` gives it."""

    method: str
    path: str
    query: dict
    raw_query: str
    headers: Message
    body: bytes

    @property
    def form(self):
        """A POST's form fields, as ``urllib.parse.parse_qs`` gives them."""
        return urllib.parse.parse_qs(self.body.decode('utf-8'), keep_blank_values=True)


@dataclass
class Answer:
    """What the local web server sends for a path (WebServer.add)."""

    path: str
    query: dict
    form: dict
    status: int
    body: bytes
    headers: dict
    times: int | None


class WebServer:
    """Canned web responses on 127.0.0.1, for the tag sources' tests.

    ``add(path, body)`` answers every request for ``path``, whatever its
    query, unless ``query`` names parameters the request must have, each
    with exactly that value. ``form`` asks the same of a POST's form fields.
    The last matching ``add`` wins, so a test can
    replace one of a fixture's answers. A request nothing matches gets a
    404, and is recorded in ``unmatched`` so the test fails at teardown
    even when puddletag swallows the error; a test that expects one clears
    ``unmatched``. Every request, matched or not, is kept in ``requests``.
    Point a source at ``url`` through its base address.
    """

    def __init__(self):
        self.requests = []
        self.unmatched = []
        self._routes = []
        self._lock = threading.Lock()
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def serve(self):
                split = urllib.parse.urlsplit(self.path)
                length = int(self.headers.get('Content-Length') or 0)
                request = ServedRequest(
                    self.command,
                    urllib.parse.unquote(split.path),
                    urllib.parse.parse_qs(split.query, keep_blank_values=True),
                    split.query,
                    self.headers,
                    self.rfile.read(length),
                )
                answer = server._answer(request)
                self.send_response(answer.status)
                for name, value in {'Content-Length': str(len(answer.body)), **answer.headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(answer.body)

            do_GET = do_POST = serve

        self._httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self._httpd.server_port}'
        # The same server under another host name, for a source that asks two hosts.
        self.other_url = self.url.replace('127.0.0.1', 'localhost')
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self._thread.start()

    def add(
        self,
        path,
        body=b'',
        status=200,
        content_type='application/octet-stream',
        query=None,
        form=None,
        headers=None,
        times=None,
    ):
        """``body``: bytes, str (sent as UTF-8) or a Path (its bytes).
        ``headers``: a dict of headers sent with the answer, eg. Retry-After;
        one given here replaces the server's own. ``times``: how many
        requests it answers; the answers added before it then take over."""
        if isinstance(body, Path):
            body = body.read_bytes()
        elif isinstance(body, str):
            body = body.encode('utf-8')
        with self._lock:
            self._routes.append(
                Answer(
                    path,
                    query or {},
                    form or {},
                    status,
                    body,
                    {'Content-Type': content_type, **(headers or {})},
                    times,
                )
            )

    def _answer(self, request):
        with self._lock:
            self.requests.append(request)
            for answer in reversed(self._routes):
                if (
                    answer.times != 0
                    and answer.path == request.path
                    and all(request.query.get(name) == [value] for name, value in answer.query.items())
                    and all(request.form.get(name) == [value] for name, value in answer.form.items())
                ):
                    if answer.times is not None:
                        answer.times -= 1
                    return answer
            self.unmatched.append(f'{request.method} {request.path}?{request.raw_query}')
            body = f'no canned response for {request.method} {request.path}'.encode()
            return Answer(request.path, {}, {}, 404, body, {'Content-Type': 'text/plain'}, None)

    def close(self):
        self._httpd.shutdown()
        self._httpd.server_close()


@pytest.fixture
def web_server(monkeypatch):
    # A proxy from the environment would send 127.0.0.1's requests elsewhere.
    monkeypatch.setenv('NO_PROXY', '127.0.0.1,localhost')
    monkeypatch.setenv('no_proxy', '127.0.0.1,localhost')
    server = WebServer()
    yield server
    server.close()
    if server.unmatched:
        pytest.fail(f'requests the web server had no answer for: {server.unmatched!r}')


# Synthetic audio -------------------------------------------------------------

_CODECS = {
    'aiff': 'pcm_s16be',
    'flac': 'flac',
    'm4a': 'aac',
    'mp3': 'libmp3lame',
    'ogg': 'libvorbis',
    'opus': 'libopus',
    'tta': 'tta',
    'wav': 'pcm_s16le',
    'wma': 'wmav2',
    'wv': 'wavpack',
}

# mutagen's "easy" interface takes the plain field names for MP3, MP4, FLAC
# and Ogg; ASF and APEv2 need their native keys.
_APEV2_KEYS = {'album': 'Album', 'artist': 'Artist', 'title': 'Title', 'tracknumber': 'Track'}
_NATIVE_KEYS = {
    'ape': _APEV2_KEYS,
    'mpc': _APEV2_KEYS,
    'wma': {'album': 'WM/AlbumTitle', 'artist': 'Author', 'title': 'Title', 'tracknumber': 'WM/TrackNumber'},
    'wv': _APEV2_KEYS,
}
# Formats with an ID3 tag inside their own container: mutagen has no "easy"
# interface for them, so the plain field names go through EasyID3's setters.
_ID3_INSIDE = {'aiff', 'dff', 'dsf', 'wav'}
# Formats puddletag reads only an APEv2 tag of, which mutagen would open
# as something else (TrueAudio with an ID3 tag): the tag is written as is.
_APEV2_ONLY = {'apl', 'tta'}


def _missing(reason):
    if os.environ.get('CI'):  # set by GitHub Actions; CI must not skip these
        pytest.fail(reason)
    pytest.skip(reason)


@cache
def _ffmpeg_encoders(ffmpeg):
    """Names of the encoders this ffmpeg was built with. Builds differ: some
    leave out libvorbis or libmp3lame. Read once per ffmpeg in a test
    process, not once per file made; a test that puts another ffmpeg first
    on PATH gets that one's list."""
    listing = subprocess.run([ffmpeg, '-hide_banner', '-encoders'], capture_output=True, text=True, check=True).stdout
    # A legend, a "------" line, then one encoder per line:
    # " A....D flac                 FLAC (Free Lossless Audio Codec)"
    encoders = listing.split('------', 1)[1]
    return {line.split()[1] for line in encoders.splitlines() if line.strip()}


def _encode_silence(path, codec, seconds=1):
    if codec not in _ffmpeg_encoders(shutil.which('ffmpeg')):
        _missing(f'ffmpeg has no {codec} encoder')
    subprocess.run(
        [
            'ffmpeg',
            '-nostdin',
            '-loglevel',
            'error',
            '-f',
            'lavfi',
            '-i',
            'anullsrc=r=44100:cl=mono',
            '-t',
            str(seconds),
            '-map_metadata',
            '-1',
            '-fflags',
            '+bitexact',
            '-flags:a',
            '+bitexact',
            '-c:a',
            codec,
            str(path),
        ],
        check=True,
    )


def _encode_video(path, seconds=1):
    """An MPEG-1 video (.mpg): a black picture and silence. ffmpeg 6.1 and
    8.1 write the same bytes, every time."""
    for codec in ('mp2', 'mpeg1video'):
        if codec not in _ffmpeg_encoders(shutil.which('ffmpeg')):
            _missing(f'ffmpeg has no {codec} encoder')
    subprocess.run(
        [
            'ffmpeg',
            '-nostdin',
            '-loglevel',
            'error',
            '-f',
            'lavfi',
            '-i',
            'color=c=black:s=64x48:r=25',
            '-f',
            'lavfi',
            '-i',
            'anullsrc=r=44100:cl=mono',
            '-t',
            str(seconds),
            '-map_metadata',
            '-1',
            '-fflags',
            '+bitexact',
            '-flags:v',
            '+bitexact',
            '-flags:a',
            '+bitexact',
            '-c:v',
            'mpeg1video',
            '-c:a',
            'mp2',
            str(path),
        ],
        check=True,
    )


_encoded = {}


def _encode(path, ext, seconds):
    """Write silence in ext's format, encoded once per format and length in
    a test process: running an encoder for every file a test makes slows
    the tests down."""
    key = shutil.which('ffmpeg'), ext, seconds
    if key in _encoded:
        path.write_bytes(_encoded[key])
        return
    if ext == 'mpc':
        if shutil.which('mpcenc') is None:
            _missing('mpcenc (musepack-tools) is not installed')
        wav = path.with_name(path.name + '.wav')
        _encode_silence(wav, 'pcm_s16le', seconds)
        subprocess.run(['mpcenc', '--silent', str(wav), str(path)], check=True, capture_output=True)
        wav.unlink()
    elif ext == 'mpg':
        _encode_video(path, seconds)
    else:
        _encode_silence(path, _CODECS[ext], seconds)
    _encoded[key] = path.read_bytes()


def _write_ape_header(path):
    """A Monkey's Audio 3.99 file with no audio: only the descriptor and the
    header of one second of mono 16-bit sound at 44.1 kHz (one frame of
    44100 blocks), which with the APEv2 tag is all mutagen reads."""
    # Descriptor: version, padding, then the byte counts of the descriptor,
    # header, seek table, WAV header, audio (low and high words) and WAV
    # tail, then the audio's MD5.
    descriptor = b'MAC ' + struct.pack('<HHIIIIIII', 3990, 0, 52, 24, 0, 0, 0, 0, 0) + bytes(16)
    # Header: compression level (normal), format flags, blocks per frame,
    # blocks in the final frame, frames, bits per sample, channels, rate.
    header = struct.pack('<HHIIIHHI', 2000, 0, 73728 * 4, 44100, 1, 16, 1, 44100)
    path.write_bytes(descriptor + header)


DSD_RATE = 2822400  # DSD64: 64 times 44.1 kHz, one bit per sample


def _write_dff(path):
    """A DSDIFF file: one second of mono, uncompressed DSD (all zero bits)."""

    def chunk(id_, data):
        # A big-endian 8-byte size, and a pad byte after odd-sized data.
        return id_ + struct.pack('>Q', len(data)) + data + b'\0' * (len(data) % 2)

    name = b'not compressed'
    sound = (
        b'SND '
        + chunk(b'FS  ', struct.pack('>L', DSD_RATE))
        + chunk(b'CHNL', struct.pack('>H', 1) + b'C   ')
        + chunk(b'CMPR', b'DSD ' + bytes([len(name)]) + name + b'\0')
    )
    form = (
        b'DSD '
        + chunk(b'FVER', struct.pack('>L', 0x01050000))
        + chunk(b'PROP', sound)
        + chunk(b'DSD ', bytes(DSD_RATE // 8))
    )
    path.write_bytes(chunk(b'FRM8', form))


def _write_apl(path):
    """A Monkey's Audio link file: text pointing at a stretch of an .ape
    image (the lines Monkey's Audio's APELink.cpp looks for), no audio."""
    path.write_bytes(
        b"[Monkey's Audio Image Link File]\r\nImage File=CD.ape\r\nStart Block=0\r\nFinish Block=44100\r\n"
    )


def _write_dsf(path):
    """A DSF file: one second of mono DSD (all zero bits), padded to whole
    4096-byte blocks."""
    data = bytes(-(-DSD_RATE // 8 // 4096) * 4096)
    # Format version, format ID (raw DSD), channel type (mono), channels,
    # sampling rate, bits per sample, samples, block size, reserved.
    fmt = struct.pack('<IIIIIIQII', 1, 0, 1, 1, DSD_RATE, 1, DSD_RATE, 4096, 0)
    chunks = b'fmt ' + struct.pack('<Q', 12 + len(fmt)) + fmt + b'data' + struct.pack('<Q', 12 + len(data)) + data
    # File size, and no metadata yet: mutagen adds the ID3 tag at the end.
    path.write_bytes(b'DSD ' + struct.pack('<QQQ', 28, 28 + len(chunks), 0) + chunks)


@pytest.fixture
def make_audio(tmp_path):
    """Return a factory for synthetic audio files.

    Synthetic: one second of silence encoded by ffmpeg, carrying only the
    tags the test passes. ``seconds`` makes the silence longer, for the
    formats ffmpeg or mpcenc encode. The tags are written with mutagen
    rather than ffmpeg's -metadata, because ffmpeg's ASF muxer writes Author
    twice and adds a second, lowercase title. ffmpeg has no encoder for
    Musepack (.mpc), so mpcenc encodes ffmpeg's WAV; nothing in Ubuntu encodes
    Monkey's Audio (.ape), so an .ape file is a header and no audio; and
    ffmpeg can't write DSDIFF (.dff) or DSF (.dsf), so the fixture writes
    them. A Monkey's Audio link file (.apl) is the fixture's text and an
    APEv2 tag. .apl and .tta files get only an APEv2 tag, which is all
    puddletag reads in them. An .mpg file is a video with a black picture;
    without tags it has no ID3 tag at all, as a video from elsewhere.
    """
    if shutil.which('ffmpeg') is None:
        _missing('ffmpeg is not installed')

    def make(name, directory=None, *, seconds=1, **tags):
        path = (directory or tmp_path) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        ext = path.suffix[1:]
        if ext == 'ape':
            _write_ape_header(path)
        elif ext == 'apl':
            _write_apl(path)
        elif ext == 'dff':
            _write_dff(path)
        elif ext == 'dsf':
            _write_dsf(path)
        else:
            _encode(path, ext, seconds)
        if ext == 'mpg' and not tags:
            return path

        if ext in _APEV2_ONLY:
            apev2 = mutagen.apev2.APEv2()
            for key, value in tags.items():
                apev2[_APEV2_KEYS.get(key, key)] = value
            apev2.save(path)
            return path
        audio = mutagen.File(path, easy=True)
        if audio.tags is None:
            audio.add_tags()
        audio.tags.clear()  # libvorbis adds an encoder tag even with +bitexact
        keys = _NATIVE_KEYS.get(ext, {})
        for key, value in tags.items():
            if ext in _ID3_INSIDE:
                EasyID3.Set[key](audio.tags, key, value if isinstance(value, list) else [value])
            else:
                audio[keys.get(key, key)] = value
        audio.save()
        return path

    return make


# AcoustID --------------------------------------------------------------------


class StubFpcalc:
    """Stands in for chromaprint's fpcalc, first on PATH: a shell script that
    prints what the real one prints and keeps the path of each file it's
    given in ``files``. Its fingerprint is synthetic."""

    def __init__(self, directory):
        self._calls = directory / 'calls'
        self._script = directory / 'fpcalc'
        self.directory = directory
        self.answer()

    def _write(self, body):
        self._script.write_text(f'#!/bin/sh\necho "$3" >> \'{self._calls}\'\n{body}\n')
        self._script.chmod(0o755)

    def answer(self, duration=42, fingerprint='AQABsynthetic'):
        self._write(f'echo DURATION={duration}\necho FINGERPRINT={fingerprint}')

    def fail(self):
        """As the real one ends on audio too short for a fingerprint."""
        self._write('echo "ERROR: Empty fingerprint" >&2\nexit 2')

    @property
    def files(self):
        return self._calls.read_text().splitlines() if self._calls.exists() else []


@pytest.fixture
def fpcalc(tmp_path_factory, monkeypatch):
    directory = tmp_path_factory.mktemp('fpcalc')
    monkeypatch.setenv('PATH', f'{directory}{os.pathsep}{os.environ["PATH"]}')
    # pyacoustid runs what this names instead of looking on PATH.
    monkeypatch.delenv('FPCALC', raising=False)
    return StubFpcalc(directory)


class NoFpcalc:
    """A computer without chromaprint's fpcalc: hide() leaves PATH only the
    folders that hold no fpcalc (the stub's and the system's both go) and
    unsets FPCALC. Call it once the test's files are made: make_audio runs
    ffmpeg, which sits beside the system's fpcalc. MESSAGE is what
    puddletag says then, the maintainer's text."""

    MESSAGE = (
        "AcoustID needs fpcalc, Chromaprint's fingerprinting program, and puddletag can't "
        "find it. pip and uv can't install it: on Debian, Ubuntu and Mint install the "
        'libchromaprint-tools package; elsewhere, get fpcalc from '
        'https://acoustid.org/chromaprint.'
    )

    def __init__(self, monkeypatch):
        self._monkeypatch = monkeypatch

    def hide(self):
        folders = os.environ['PATH'].split(os.pathsep)
        self._monkeypatch.setenv(
            'PATH', os.pathsep.join(folder for folder in folders if not os.path.exists(os.path.join(folder, 'fpcalc')))
        )
        self._monkeypatch.delenv('FPCALC', raising=False)


@pytest.fixture
def no_fpcalc(monkeypatch):
    return NoFpcalc(monkeypatch)


@pytest.fixture
def acoust_id(fpcalc):
    """The AcoustID tag source's module, with the stub fpcalc first on PATH."""
    return importlib.import_module('puddlestuff.tagsources.acoust_id')


@pytest.fixture
def real_fpcalc():
    """The AcoustID tag source's module, on the fpcalc that's installed."""
    if shutil.which('fpcalc') is None:
        _missing('fpcalc (libchromaprint-tools) is not installed')
    return importlib.import_module('puddlestuff.tagsources.acoust_id')


@pytest.fixture
def x_server():
    """The DISPLAY of a private X server, for Qt's own X11 platform."""
    xvfb = shutil.which('Xvfb')
    if xvfb is None:
        _missing('Xvfb is not installed')
    # -displayfd: the server picks a free display and writes its number once it takes clients.
    with subprocess.Popen(
        [xvfb, '-displayfd', '1', '-nolisten', 'tcp'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    ) as server:
        yield ':' + server.stdout.readline().strip()
        server.terminate()


class FakeClock:
    """The time module as the tag sources see it: time moves only when
    something waits, each wait kept in ``sleeps``, or when a test advances
    it. set_back moves the wall clock (``time()``) back, as a clock change
    does, which leaves ``monotonic()`` alone."""

    def __init__(self):
        self.now = 1_000_000.0
        self.sleeps = []
        self.wall_offset = 0

    def advance(self, seconds):
        self.now += seconds

    def monotonic(self):
        return self.now

    def set_back(self, seconds):
        self.wall_offset -= seconds

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def time(self):
        return self.now + self.wall_offset


@pytest.fixture
def clock(monkeypatch):
    """A clock that makes the tag sources' waits take no time, with no host
    asked yet."""
    from puddlestuff import http

    fake = FakeClock()
    monkeypatch.setattr(http, 'time', fake)
    monkeypatch.setattr(http, '_free_at', {})
    return fake


@pytest.fixture
def acoustid_service(acoust_id, clock, monkeypatch, web_server):
    """The local server in place of AcoustID's and MusicBrainz's, and a
    clock that makes the sources' waits take no time."""
    from puddlestuff.tagsources import musicbrainz

    monkeypatch.setattr(acoust_id, 'SERVER', web_server.url + '/v2/')
    monkeypatch.setattr(musicbrainz, 'SERVER', web_server.url + '/ws/2/')
    return web_server


# Main window -----------------------------------------------------------------


@pytest.fixture(scope='session')
def qapp(qapp):
    """The desktop's double-click time, 400 ms, set to 0: a drop-down list
    ignores a click that soon after it opens, and nothing tells when that
    is over (see User.pick). Two clicks sent to a window (windowHandle())
    then never make a double-click: send one to a widget."""
    qapp.setDoubleClickInterval(0)
    return qapp


@pytest.fixture(scope='session')
def _translated_strings():
    from puddlestuff import puddleobjects

    constants.trans_strings()
    puddleobjects.trans_imagetypes()


@pytest.fixture
def clean_profile():
    """Empty config and data dirs, as on a fresh install, with no damaged
    settings files waiting to be named.

    In the app the launcher's migrate_settings() creates these dirs, and
    MainWin fails without them.
    """
    from puddlestuff import puddleobjects, util

    for path in (constants.CONFIGDIR, constants.LOGDIR, constants.SAVEDIR):
        shutil.rmtree(path, ignore_errors=True)
        os.makedirs(path)
    puddleobjects.damaged_configs.clear()
    puddleobjects.unsaved_folders.clear()
    util.mtime_folders.clear()


class Listed:
    """What puddletag's Messages window lists (puddlestuff.messages.session):
    listed() gives (level name, text) pairs at info and above, oldest
    first; listed(logging.DEBUG) every level; listed.messages(level) the
    entries themselves (english, details(), shown)."""

    def __call__(self, level=logging.INFO):
        from puddlestuff import messages

        return [(m.levelname, m.text()) for m in messages.session.messages(level)]

    def messages(self, level=logging.INFO):
        from puddlestuff import messages

        return messages.session.messages(level)


@pytest.fixture(autouse=True)
def listed():
    """The session's list of messages, emptied before each test: every
    test starts as a new puddletag does."""
    from puddlestuff import messages

    messages.install()
    messages.session.clear()
    return Listed()


def _module_emitters():
    """QObjects created at import time that MainWin wires to its own widgets.

    The app only ever builds one MainWin, so it never disconnects them. A
    second MainWin in the same test process would leave them calling into
    the first window's deleted QActions (mainwin/funcs.py connect_status).
    """
    from puddlestuff import messages, tagsources
    from puddlestuff.mainwin import funcs, previews
    from puddlestuff.masstag import dialogs as masstag_dialogs

    return [funcs.obj, previews.obj, masstag_dialogs.status_obj, tagsources.status_obj, messages.session.signals]


def _disconnect_all(qobject):
    for name, attr in vars(type(qobject)).items():
        if isinstance(attr, pyqtSignal):
            try:
                getattr(qobject, name).disconnect()
            except TypeError:  # nothing connected
                pass


@pytest.fixture
def mainwin(qtbot, clean_profile, _translated_strings, dialogs):
    from puddlestuff import audioinfo, functions, puddlesettings
    from puddlestuff.mainwin import previews
    from puddlestuff.puddletag import MainWin, status

    tag = audioinfo.Tag
    scripting, no_preview = dict(functions.functions), list(functions.no_preview)
    win = MainWin()

    def exit_without_writing(win):
        # Closing the window with previews not written asks whether to
        # exit without writing them, as a test that ends in Preview Mode
        # does; before that, with edits not saved in the Tag Panel or the
        # Extended Tags dock, whether to save them.
        if not win.isVisible():
            return
        for control in status['dialogs'].values():
            if hasattr(control, 'askToSave') and control.unsaved():
                dialogs.answer('QMessageBox.question', QMessageBox.StandardButton.Discard)
        if any(audio.preview for audio in win._table.model().taginfo):
            dialogs.answer('QMessageBox.question', QMessageBox.StandardButton.Yes)

    qtbot.addWidget(win, before_close_func=exit_without_writing)
    win.show()
    # QTest's Ctrl+A never lets go of Ctrl: if the last test ended with one,
    # Qt would take this window's first clicks for Ctrl+clicks.
    qtbot.keyRelease(win, Qt.Key.Key_Control)
    yield win
    for emitter in _module_emitters():
        _disconnect_all(emitter)
    # Each MainWin adds its Preview Mode menu's receiver to this list.
    previews.obj.receives.clear()
    # A plugin adds its Preferences page to this list each time a MainWin
    # starts it (View All Fields does).
    puddlesettings.config_widgets.clear()
    # MainWin adds a ticked plugin's functions to this module-level dict
    # and list: a later test in this process would find them in the
    # Functions window.
    functions.functions.clear()
    functions.functions.update(scripting)
    functions.no_preview[:] = no_preview
    # The Functions window opens on the last function run, kept in this
    # module-level dict.
    status['prevfunc'] = None
    # A later window starts without an imported music library.
    status['library'] = None
    # The File-View replaces audioinfo.Tag with its own (tagmodel.py), which
    # saves into its previews while it's in Preview Mode: a later test in
    # this process would read and save files through it.
    audioinfo.Tag = tag
    # MainWin sets the field names its profile's mappings file gives.
    audioinfo.setmapping(deepcopy(audioinfo.DEFAULT_MAPPING))
    # pytest-qt has closed the window and called deleteLater, which would
    # run in the next test's first wait: delete it now, with the Filesystem
    # dock's folder model, so they can't answer that test's events.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def restart(qtbot, mainwin):
    """Quits puddletag and starts it again on the same profile: closing the
    window saves the layout, as quitting does. The module-level emitters
    the first window was wired to are disconnected first, as mainwin's
    teardown does, or they'd call into its deleted actions. Returns the
    new window."""
    from puddlestuff import messages, puddleobjects, util
    from puddlestuff.mainwin import previews
    from puddlestuff.puddletag import MainWin

    def start_again():
        mainwin.close()
        for emitter in _module_emitters():
            _disconnect_all(emitter)
        previews.obj.receives.clear()
        # A restart is a new process, with a new list.
        messages.session.clear()
        puddleobjects.unsaved_folders.clear()
        util.mtime_folders.clear()
        win = MainWin()
        qtbot.addWidget(win)
        win.show()
        return win

    return start_again
