"""Checks that the shared test setup in conftest.py does its job."""

import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QMessageBox

from puddlestuff import constants


def test_config_and_data_dirs_are_in_the_sandbox(sandbox_root):
    for path in (constants.CONFIGDIR, constants.SAVEDIR, constants.HOMEDIR):
        assert path.startswith(sandbox_root + os.sep)


def test_network_access_is_blocked_and_recorded(no_network):
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen('http://musicbrainz.org/', timeout=5)
    assert no_network == [('getaddrinfo', 'musicbrainz.org')]
    no_network.clear()


def test_queued_dialog_answer_is_returned(dialogs):
    dialogs.answer('QMessageBox.question', QMessageBox.StandardButton.No)
    assert QMessageBox.question(None, 'puddletag', 'Sure?') == QMessageBox.StandardButton.No
    assert dialogs.calls == [('QMessageBox.question', (None, 'puddletag', 'Sure?'), {})]


def test_unexpected_dialog_raises_and_is_recorded(dialogs):
    with pytest.raises(AssertionError, match='unexpected modal dialog QMessageBox.warning'):
        QMessageBox.warning(None, 'puddletag', 'Oops')
    assert dialogs.unexpected == [('QMessageBox.warning', (None, 'puddletag', 'Oops'))]
    dialogs.unexpected.clear()


@pytest.mark.parametrize('name', ['a.mp3', 'a.m4a', 'a.ogg', 'a.flac', 'a.wv', 'a.wma'])
def test_make_audio_writes_tags_puddletag_can_read(make_audio, name):
    from puddlestuff import audioinfo

    path = make_audio(name, artist='Synthetic Artist', title='Synthetic Title')
    tag = audioinfo.Tag(str(path))
    fields = {key: tag[key] for key in tag if not key.startswith('__')}
    assert fields == {'artist': ['Synthetic Artist'], 'title': ['Synthetic Title']}


# Synthetic: an ffmpeg built without libvorbis, as in PR #1100's report
# ("Unknown encoder 'libvorbis'"). Its listing is ffmpeg 6.1's, cut down.
_FFMPEG_WITHOUT_LIBVORBIS = """#!/bin/sh
cat <<'EOF'
Encoders:
 A..... = Audio
 ------
 A....D flac                 FLAC (Free Lossless Audio Codec)
EOF
"""


@pytest.mark.parametrize(
    'ci, outcome',
    [
        (None, pytest.skip.Exception),  # a contributor's machine: skip
        ('true', pytest.fail.Exception),  # CI must not skip
    ],
)
def test_make_audio_without_the_encoder(make_audio, monkeypatch, tmp_path, ci, outcome):
    ffmpeg = tmp_path / 'bin' / 'ffmpeg'
    ffmpeg.parent.mkdir()
    ffmpeg.write_text(_FFMPEG_WITHOUT_LIBVORBIS)
    ffmpeg.chmod(0o755)
    monkeypatch.setenv('PATH', str(ffmpeg.parent), prepend=os.pathsep)
    if ci:
        monkeypatch.setenv('CI', ci)
    else:
        monkeypatch.delenv('CI', raising=False)
    with pytest.raises(outcome, match='ffmpeg has no libvorbis encoder'):
        make_audio('a.ogg')


def test_web_server_answers_by_path_and_records_the_request(web_server):
    web_server.add('/a', 'one', content_type='text/plain')
    request = urllib.request.Request(web_server.url + '/a?x=1&y=2', headers={'User-Agent': 'tester'})
    with urllib.request.urlopen(request, timeout=5) as response:
        assert (response.status, response.read()) == (200, b'one')
    [served] = web_server.requests
    assert (served.method, served.path, served.query) == ('GET', '/a', {'x': ['1'], 'y': ['2']})
    assert served.headers['User-Agent'] == 'tester'


def test_web_server_matches_a_query_and_the_last_answer_wins(web_server):
    web_server.add('/a', 'any')
    web_server.add('/a', 'first', query={'cmd': 'go'})
    web_server.add('/a', 'second', query={'cmd': 'go'})
    with urllib.request.urlopen(web_server.url + '/a?cmd=go', timeout=5) as response:
        assert response.read() == b'second'
    with urllib.request.urlopen(web_server.url + '/a?cmd=stop', timeout=5) as response:
        assert response.read() == b'any'


def test_web_server_answers_an_error_status(web_server):
    web_server.add('/busy', status=503)
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(web_server.url + '/busy', timeout=5)
    assert error.value.code == 503


def test_web_server_answers_404_to_anything_else_and_records_it(web_server):
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(web_server.url + '/nothing?q=1', timeout=5)
    assert error.value.code == 404
    assert web_server.unmatched == ['GET /nothing?q=1']
    web_server.unmatched.clear()


def test_web_server_sends_the_headers_a_test_gives(web_server):
    web_server.add('/a', 'one', headers={'Retry-After': '3'})
    with urllib.request.urlopen(web_server.url + '/a', timeout=5) as response:
        assert response.headers['Retry-After'] == '3'


def test_web_server_answers_a_number_of_times(web_server):
    web_server.add('/a', 'later')
    web_server.add('/a', 'first', times=1)
    answers = []
    for _ in range(2):
        with urllib.request.urlopen(web_server.url + '/a', timeout=5) as response:
            answers.append(response.read())
    assert answers == [b'first', b'later']


# Synthetic: a thread whose command notes when it runs, then fails.
_LATE_THREAD = """
import time

from puddlestuff.puddleobjects import PuddleThread


def test_late_thread(qapp, monkeypatch):
    monkeypatch.setattr('sys.excepthook', lambda *error: None)
    ran = []

    def command():
        ran.append(time.monotonic())
        raise ValueError('synthetic')

    thread = PuddleThread(command)
    begun = time.monotonic()
    thread.start()
    assert thread.wait(5000)
    assert {late} >= 0.3
"""


# RELEASING.md: "with every thread of puddletag's starting 0.3 seconds late, and with every one
# ending 0.3 seconds late."
@pytest.mark.parametrize(
    ('when', 'late'), [('start', 'ran[0] - begun'), ('end', 'time.monotonic() - ran[0]')], ids=['start', 'end']
)
def test_slow_threads(tmp_path, when, late):
    test = tmp_path / 'test_late_thread.py'
    test.write_text(_LATE_THREAD.replace('{late}', late))
    tests = Path(__file__).parent
    result = subprocess.run(
        [sys.executable, '-m', 'pytest', '-p', 'no:cacheprovider', '-p', 'conftest', f'--slow-threads={when}', test],
        cwd=tests.parent,
        env={**os.environ, 'PYTHONPATH': str(tests)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert '1 passed' in result.stdout
