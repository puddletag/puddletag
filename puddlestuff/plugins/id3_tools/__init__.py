import logging
from functools import partial

from mutagen import MutagenError
from PyQt6.QtCore import QObject, QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication

from .. import connect_shortcut, status
from ... import audioinfo, messages
from ...constants import FILESSELECTED
from ...puddleobjects import progress
from ... import puddletag
from ...translations import translate
from ...util import kept_copy, separator

obj = QObject()
id3_tag = audioinfo.id3.Tag


def _save(save):
    """Runs save, raising the OSError a mutagen error wraps."""
    try:
        save()
    except MutagenError as e:
        if e.args and isinstance(e.args[0], OSError):
            raise e.args[0] from e
        raise


def to_utf8(parent=None):
    if status['previewmode']:
        logging.warning(QT_TRANSLATE_NOOP('Messages', 'You need to disable preview mode first.'))
        return
    files = status['selectedfiles']
    rows = status['selectedrows']

    def func():
        for row, f in zip(rows, files):
            try:
                if isinstance(f, id3_tag):
                    with kept_copy(f.filepath):
                        _save(lambda: f.to_encoding(3))
                    f.link(f.filepath)
                yield None
            except (IOError, OSError) as e:
                filename = f[audioinfo.PATH]
                m = messages.Text(QT_TRANSLATE_NOOP('Messages', "Couldn't convert %s: %s"),
                                  filename, e.strerror, exc_info=e)
                if row == rows[-1]:
                    yield m, 1
                else:
                    yield m, len(rows)

    s = progress(func, QApplication.translate("ID3 Plugin",
                                              'Converting '), len(files))
    s(parent)


def update_to_24(parent=None):
    if status['previewmode']:
        logging.warning(QT_TRANSLATE_NOOP('Messages', 'You need to disable preview mode first.'))
        return
    files = status['selectedfiles']
    rows = status['selectedrows']

    def func():
        for row, f in zip(rows, files):
            try:
                if isinstance(f, id3_tag):
                    with kept_copy(f.filepath):
                        _save(lambda: f.save(v1=1, v2=4))
                    f.link(f.filepath)
                yield None
            except (IOError, OSError) as e:
                filename = f[audioinfo.PATH]
                m = messages.Text(QT_TRANSLATE_NOOP('Messages', "Couldn't convert %s: %s"),
                                  filename, e.strerror, exc_info=e)
                if row == rows[-1]:
                    yield m, 1
                else:
                    yield m, len(rows)

    s = progress(func, QApplication.translate("ID3 Plugin",
                                              'Updating '), len(files))
    s(parent)


def init(parent=None):
    action = QAction(translate('Menus', '&Update to ID3v2.4'), parent)
    action.setObjectName('&Update to ID3v2.4')
    connect_shortcut(action, FILESSELECTED)
    action.triggered.connect(partial(update_to_24, parent))

    convert = QAction(translate('Menus', '&Convert to UTF-8'), parent)
    convert.setObjectName('&Convert to UTF-8')
    connect_shortcut(convert, FILESSELECTED)
    convert.triggered.connect(partial(to_utf8, parent))

    puddletag.add_shortcuts('Ta&g Tools', [separator(), action, convert, separator()])
