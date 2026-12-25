"""What puddletag tells the user, kept for the Messages window and the log.

Nothing here draws a widget: a call site logs a message through
``logging`` (``messages.notice`` for what puddletag did for the user), with
its text marked ``QT_TRANSLATE_NOOP('Messages', ...)`` and %-style
placeholders filled by logging's own arguments. The log file keeps the
English text; the window and the terminal show the translation. A caught
exception goes in ``exc_info``: the log file always gets its traceback, the
window's details only when the record has no true ``expected`` extra.
"""

import logging
import threading
from collections import deque

from mutagen import MutagenError
from PyQt6.QtCore import QCoreApplication, QObject, pyqtSignal

NOTICE = 25
CONTEXT = 'Messages'
MAX_MESSAGES = 10000

# A failure for the user to put right, rather than a damaged file or a
# mistake in puddletag.
EXPECTED = (ModuleNotFoundError, OSError)

logging.addLevelName(NOTICE, 'NOTICE')


def notice(msg, *args, **kwargs):
    """What puddletag did for the user: between info and warning."""
    logging.log(NOTICE, msg, *args, **kwargs)


def _system_error(error):
    """The system's error that mutagen wrapped in its own, else error."""
    if isinstance(error, MutagenError) and error.args:
        wrapped = error.args[0]
        if isinstance(wrapped, OSError) and wrapped.errno is not None:
            return wrapped
    return error


def expected(error):
    """Whether error is a failure the user can put right, such as a file
    without write permission or a library that isn't installed. A record
    with this as its `expected` extra shows one line: only the log file has
    its traceback."""
    # util.WriteError is an OSError around an error of any class.
    return isinstance(_system_error(getattr(error, 'wrapped', error)), EXPECTED)


def reason(error):
    """Why something failed, for the end of a message: an OSError's own
    words without its number and path, else the error's text, else its name
    (some of mutagen's have no text)."""
    error = _system_error(error)
    return getattr(error, 'strerror', None) or str(error) or type(error).__name__


def translated(msg, args=()):
    """The translation of msg with args filled in; the English text when
    the translation's placeholders don't fit them."""
    if not isinstance(msg, str):
        msg = str(msg)
        return _fill(msg, msg, args)
    text = QCoreApplication.translate(CONTEXT, msg)
    return _fill(text, msg, args)


def _fill(text, english, args):
    if not args:
        return text
    try:
        return text % args
    except KeyError, TypeError, ValueError:
        try:
            return english % args
        except KeyError, TypeError, ValueError:
            return english


class Text:
    """A message not logged yet, e.g. a file a command couldn't write: msg
    is marked QT_TRANSLATE_NOOP('Messages', ...) with %-style
    placeholders."""

    def __init__(self, msg, *args, level=logging.ERROR, exc_info=None):
        self.msg = msg
        self.args = args
        self.level = level
        self.exc_info = exc_info

    def __str__(self):
        return self.msg % self.args if self.args else self.msg

    def translated(self):
        return translated(self.msg, self.args)


def log_text(text, level=logging.WARNING):
    """Logs a Text at its own level, or a plain str (a plugin's, already
    translated) at level as it is. Returns the text the window shows."""
    if isinstance(text, Text):
        logging.log(
            text.level,
            text.msg,
            *text.args,
            exc_info=text.exc_info,
            extra={'expected': expected(text.exc_info)},
        )
        return text.translated()
    text = str(text)
    logging.log(level, text)
    return text


def record_details(record, log=False):
    """The `details` extra of a record, then its traceback, '\\n'-joined.
    The traceback of an `expected` record is for the log file only (log)."""
    parts = []
    details = getattr(record, 'details', None)
    if details:
        parts.append(str(details))
    if log or not getattr(record, 'expected', False):
        if record.exc_info and record.exc_info[0] is not None:
            parts.append(logging.Formatter().formatException(record.exc_info))
        elif record.exc_text:
            parts.append(record.exc_text)
    return '\n'.join(parts)


class FileFormatter(logging.Formatter):
    """The log file's form of a record: the message in English, the
    record's `details` extra on the next lines, then the traceback."""

    def __init__(self):
        super().__init__('[%(asctime)s]%(levelname)s:%(message)s')

    def format(self, record):
        record.message = record.getMessage()
        record.asctime = self.formatTime(record, self.datefmt)
        text = self.formatMessage(record)
        details = record_details(record, log=True)
        if details:
            text += f'\n{details}'
        if record.stack_info:
            text += f'\n{self.formatStack(record.stack_info)}'
        return text


class LibraryFilter(logging.Filter):
    """Passes puddletag's records at every level, other libraries' at
    WARNING and above."""

    def filter(self, record):
        if record.name == 'root' or record.name == 'puddlestuff' or record.name.startswith('puddlestuff.'):
            return True
        return record.levelno >= logging.WARNING


class Message:
    """One entry of the session list. Keeps no reference to the record or
    its traceback."""

    def __init__(self, record, index):
        self.index = index
        self.levelno = record.levelno
        self.levelname = record.levelname
        self.created = record.created
        self.english = record.getMessage()
        self.shown = getattr(record, 'shown', False)
        self.line = FileFormatter().format(record)
        self._msg = record.msg
        self._args = record.args
        self._details = record_details(record)

    def text(self):
        return translated(self._msg, self._args)

    def details(self):
        return self._details


class _Signals(QObject):
    added = pyqtSignal(object)


class SessionList(logging.Handler):
    """The session's messages, every level, for the window and the
    report."""

    def __init__(self, maximum=MAX_MESSAGES):
        super().__init__(logging.DEBUG)
        self.addFilter(LibraryFilter())
        self.signals = _Signals()
        self._messages = deque(maxlen=maximum)
        self._count = 0

    def emit(self, record):
        message = Message(record, self._count)
        self._count += 1
        self._messages.append(message)
        try:
            self.signals.added.emit(message)
        except RuntimeError:  # the Qt object is gone at exit
            pass

    def messages(self, level=logging.INFO):
        with self.lock:
            return [m for m in self._messages if m.levelno >= level]

    def lines(self):
        with self.lock:
            return '\n'.join(m.line for m in self._messages)

    def clear(self):
        with self.lock:
            self._messages.clear()


session = SessionList()

_install_lock = threading.Lock()


def install():
    """Idempotent: the root logger takes every level and the session list
    listens."""
    with _install_lock:
        root = logging.getLogger()
        root.setLevel(logging.DEBUG)
        if session not in root.handlers:
            root.addHandler(session)
