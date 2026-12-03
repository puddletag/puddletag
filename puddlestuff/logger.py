import logging
import os
import re
import sys
import time
from datetime import datetime

from PyQt6.QtCore import QT_TRANSLATE_NOOP

from . import constants, messages

LOG_PREFIX = 'puddletag-'
MAX_AGE_DAYS = 30
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_SESSION_BYTES = 10 * 1024 * 1024

# This session's file, once init_logger made it.
session_path = None

_NAME = re.compile(re.escape(LOG_PREFIX) + r'\d{8}-\d{6}-(\d+)\.log')


def file_name(now=None, pid=None):
    """The name of a session's file: when it started (local time) and its
    process number."""
    now = now or datetime.now()
    pid = os.getpid() if pid is None else pid
    return f'{LOG_PREFIX}{now:%Y%m%d-%H%M%S}-{pid}.log'


def _running(pid):
    # On Windows os.kill(pid, 0) sends CTRL_C_EVENT.
    if os.name != 'posix':
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # PermissionError: it exists
        return True
    return True


def prune(folder, now=None):
    """Removes, from folder, the puddletag-*.log files older than
    MAX_AGE_DAYS (by mtime), then the oldest until the rest total at most
    MAX_TOTAL_BYTES. Never a file whose process is still running. Returns
    the removed paths."""
    now = time.time() if now is None else now
    files = []
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    for name in names:
        match = _NAME.fullmatch(name)
        if not match:
            continue
        path = os.path.join(folder, name)
        try:
            stat = os.stat(path)
        except OSError:
            continue
        files.append((stat.st_mtime, stat.st_size, path, int(match.group(1))))
    files.sort()
    total = sum(size for _, size, _, _ in files)
    limit = now - MAX_AGE_DAYS * 24 * 60 * 60
    removed = []
    for mtime, size, path, pid in files:
        if mtime >= limit and total <= MAX_TOTAL_BYTES:
            break
        if _running(pid):
            continue
        try:
            os.remove(path)
        except OSError:
            continue
        removed.append(path)
        total -= size
    return removed


class SessionFile(logging.FileHandler):
    """Writes every level with messages.FileFormatter; once the file
    reaches MAX_SESSION_BYTES it writes one last line and nothing more."""

    def __init__(self, filename):
        super().__init__(filename, encoding='utf-8')
        self.setLevel(logging.DEBUG)
        self.setFormatter(messages.FileFormatter())
        self._capped = False

    def emit(self, record):
        if self._capped:
            return
        if self.stream is not None and self.stream.tell() >= MAX_SESSION_BYTES:
            self._capped = True
            self.stream.write("This session's log reached 10 MB: the rest isn't written to it\n")
            self.flush()
            return
        super().emit(record)


class Terminal(logging.StreamHandler):
    """What the window lists, on the terminal: INFO and above as
    'LEVELNAME: text' in the translation, then the details lines."""

    def __init__(self, stream=None):
        super().__init__(stream)
        self.setLevel(logging.INFO)

    def format(self, record):
        text = f'{record.levelname}: {messages.translated(record.msg, record.args)}'
        details = messages.record_details(record)
        return text + '\n' + details if details else text


def init_logger(folder=None):
    """Called once by the launcher: this session's file and the terminal.
    A folder that can't be made or written leaves no file and a warning
    listed. Returns session_path (None without a file)."""
    global session_path
    messages.install()
    root = logging.getLogger()
    session_path = None
    folder = folder or constants.LOGDIR
    try:
        os.makedirs(folder, exist_ok=True)
        prune(folder)
        path = os.path.join(folder, file_name())
        handler = SessionFile(path)
    except OSError as e:
        handler = None
        error = e
    terminal = Terminal(sys.stderr)
    terminal.addFilter(messages.LibraryFilter())
    root.addHandler(terminal)
    if handler is None:
        logging.warning(QT_TRANSLATE_NOOP('Messages', "Can't write puddletag's log in %s: %s"),
                        folder, error)
    else:
        handler.addFilter(messages.LibraryFilter())
        root.addHandler(handler)
        session_path = path
    return session_path
