"""puddletag's log files and terminal output, as menus.txt's Help > Messages
describes them. Synthetic messages and files, in a folder of the test's own."""

import io
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QT_TRANSLATE_NOOP, QTranslator
from PyQt6.QtWidgets import QApplication

from puddlestuff import logger, messages

ROOT = Path(__file__).resolve().parents[2]
DAY = 24 * 60 * 60
MB = 1024 * 1024
CAP_LINE = "This session's log reached 10 MB: the rest isn't written to it"


class Translator(QTranslator):
    """A synthetic translation of one message."""

    def translate(self, context, source, disambiguation=None, n=-1):
        if context == messages.CONTEXT and source == 'Synthetic notice %s':
            return 'Avis synthétique %s'
        return None

    def isEmpty(self):
        return False


@pytest.fixture
def french(qapp):
    translator = Translator()
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


@pytest.fixture(autouse=True)
def root(monkeypatch):
    """The root logger's handlers and level back as they were, and the
    session's file closed."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    monkeypatch.setattr(logger, 'session_path', None)
    yield root
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


@pytest.fixture
def folder(tmp_path):
    return tmp_path / 'logs'


def make_log(folder, name, age_days=0, size=10):
    """A log file of that size (sparse), last changed that many days ago."""
    folder.mkdir(exist_ok=True)
    path = folder / name
    with open(path, 'wb') as f:
        f.truncate(size)
    modified = time.time() - age_days * DAY
    os.utime(path, (modified, modified))
    return str(path)


def finished_pid():
    """The process number of a process that has ended."""
    process = subprocess.Popen([sys.executable, '-c', 'pass'])
    process.wait()
    return process.pid


def test_each_start_writes_a_file_of_its_own(folder):
    # menus.txt, Help, Messages: "puddletag also writes everything to a log
    # file, a new one each time it starts, in ``~/.local/state/puddletag``
    # (``puddletag-20261201-153000-12345.log``: when it started, and its
    # process number)."
    path = logger.init_logger(folder)

    assert path == logger.session_path
    assert Path(path).parent == folder
    assert re.fullmatch(rf'puddletag-\d{{8}}-\d{{6}}-{os.getpid()}\.log', Path(path).name)
    assert Path(path).exists()


def test_the_file_holds_every_level_in_english(folder, french):
    # menus.txt, Help, Messages: "puddletag also writes everything to a log
    # file". The file keeps English, in the format earlier versions wrote.
    path = logger.init_logger(folder)
    logging.debug('d')
    logging.info('i')
    messages.notice('n')
    logging.warning(QT_TRANSLATE_NOOP('Messages', 'Synthetic notice %s'), 'a.mp3')

    lines = Path(path).read_text(encoding='utf-8').splitlines()
    assert [re.fullmatch(r'\[[^\]]+\](\w+):(.*)', line).groups() for line in lines] == [
        ('DEBUG', 'd'),
        ('INFO', 'i'),
        ('NOTICE', 'n'),
        ('WARNING', 'Synthetic notice a.mp3'),
    ]


def test_the_terminal_shows_information_and_up_translated(french):
    # menus.txt, Help, Messages: "Started from a terminal, puddletag writes
    # there what the window lists."
    stream = io.StringIO()
    terminal = logger.Terminal(stream)
    logging.getLogger().addHandler(terminal)
    logging.debug('d')
    logging.info('x')
    logging.warning(QT_TRANSLATE_NOOP('Messages', 'Synthetic notice %s'), 'a.mp3')
    try:
        raise ValueError('synthetic')
    except ValueError:
        logging.error('failed', exc_info=True, extra={'details': 'one'})

    lines = stream.getvalue().splitlines()
    assert lines[:3] == ['INFO: x', 'WARNING: Avis synthétique a.mp3', 'ERROR: failed']
    assert lines[3] == 'one'
    assert lines[4] == 'Traceback (most recent call last):'
    assert lines[-1] == 'ValueError: synthetic'
    assert 'DEBUG' not in stream.getvalue()


def test_an_expected_failures_traceback_is_only_in_the_file(folder):
    # menus.txt, Help, Messages: "Started from a terminal, puddletag writes
    # there what the window lists." The window lists a failure you can put
    # right in one line, "and its traceback is only in the log file."
    path = logger.init_logger(folder)
    stream = io.StringIO()
    logging.getLogger().addHandler(logger.Terminal(stream))
    try:
        os.stat(folder / 'missing')
    except OSError as e:
        logging.warning('failed', exc_info=e, extra={'expected': True})

    assert stream.getvalue() == 'WARNING: failed\n'
    lines = Path(path).read_text(encoding='utf-8').splitlines()
    assert lines[0].endswith(']WARNING:failed')
    assert lines[1] == 'Traceback (most recent call last):'
    assert lines[-1].startswith('FileNotFoundError: ')


def test_files_older_than_30_days_go(folder):
    # menus.txt, Help, Messages: "When it starts, it removes the files older
    # than 30 days". Pids of processes that have ended.
    pid = finished_pid()
    old = make_log(folder, f'puddletag-20260101-000000-{pid}.log', age_days=31)
    recent = make_log(folder, f'puddletag-20260102-000000-{pid}.log', age_days=29)
    other = make_log(folder, 'notes.log', age_days=90)

    assert logger.prune(folder) == [old]
    assert sorted(os.listdir(folder)) == sorted([Path(recent).name, Path(other).name])


def test_the_oldest_go_beyond_50_mb_in_all(folder):
    # menus.txt, Help, Messages: "then the oldest ones while they total more
    # than 50 MB". Three files of 30 MB, the newest stays.
    pid = finished_pid()
    names = [f'puddletag-2026010{n}-000000-{pid}.log' for n in (1, 2, 3)]
    paths = [make_log(folder, name, age_days=age, size=30 * MB) for name, age in zip(names, (3, 2, 1))]

    assert logger.prune(folder) == paths[:2]
    assert os.listdir(folder) == [names[2]]


@pytest.mark.skipif(os.name != 'posix', reason="prune can't tell a running process on Windows")
def test_a_running_puddletags_file_stays(folder):
    # menus.txt, Help, Messages: "When it starts, it removes the files older
    # than 30 days": a file whose puddletag is still running, such as one
    # left open for weeks, isn't removed. Its own process stands in.
    path = make_log(folder, logger.file_name(pid=os.getpid()), age_days=40)

    assert logger.prune(folder) == []
    assert os.path.exists(path)


def test_a_file_stops_at_10_mb(folder, monkeypatch, listed):
    # menus.txt, Help, Messages: "a file stops growing at 10 MB." The limit
    # is lowered to 200 bytes; what comes after is still listed.
    monkeypatch.setattr(logger, 'MAX_SESSION_BYTES', 200)
    path = logger.init_logger(folder)
    for _ in range(10):
        logging.warning('x' * 60)
    logging.warning('late')

    lines = Path(path).read_text(encoding='utf-8').splitlines()
    assert lines[-1] == CAP_LINE
    assert lines.count(CAP_LINE) == 1
    assert not [line for line in lines if line.endswith('late')]
    assert listed()[-1] == ('WARNING', 'late')


def test_a_log_folder_that_cant_be_written(tmp_path, listed):
    # menus.txt, Help, Messages: the log is kept "in ``~/.local/state/
    # puddletag``". Where it can't be (here the folder is a file), puddletag
    # says so in its list of messages and goes on. Synthetic.
    blocked = tmp_path / 'logs'
    blocked.write_text('in the way')

    assert logger.init_logger(blocked) is None
    logging.warning('still works')

    assert logger.session_path is None
    texts = [text for _, text in listed()]
    assert texts[0].startswith(f"Can't write puddletag's log in {blocked}: ")
    assert texts[1:] == ['still works']


def test_two_puddletags_write_two_files(tmp_path):
    # menus.txt, Help, Messages: "a new one each time it starts": two
    # puddletags running together don't share one.
    code = 'import logging\nfrom puddlestuff import logger\nlogger.init_logger()\nlogging.warning("x")'
    env = dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM='offscreen', XDG_STATE_HOME=str(tmp_path / 'state'))
    processes = [
        subprocess.Popen([sys.executable, '-c', code], env=env, cwd=tmp_path, stderr=subprocess.DEVNULL)
        for _ in range(2)
    ]
    for process in processes:
        assert process.wait(timeout=60) == 0

    names = os.listdir(tmp_path / 'state' / 'puddletag')
    assert sorted(re.fullmatch(r'puddletag-\d{8}-\d{6}-(\d+)\.log', name).group(1) for name in names) == sorted(
        str(process.pid) for process in processes
    )
