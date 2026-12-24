import logging
import os

from PyQt6.QtCore import QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication

from .. import status
from ... import audioinfo, messages
from ...puddleobjects import progress
from ... import puddletag
from ...translations import translate


def init(parent=None):
    action = QAction(translate('Menus', 'Add 2 seconds to modified time'), parent)
    action.setObjectName('Add 2 seconds to modified time')
    action.triggered.connect(lambda: add_seconds(parent))
    action.setShortcut('Ctrl+M')

    def sep():
        k = QAction(parent)
        k.setSeparator(True)
        return k

    puddletag.add_shortcuts(QT_TRANSLATE_NOOP('Menus', '&Plugins'), [sep(), action, sep()])


def add_seconds(parent=None):
    if status['previewmode']:
        logging.warning(QT_TRANSLATE_NOOP('Messages', 'You need to disable preview mode first.'))
        return

    files = status['selectedfiles']
    rows = status['selectedrows']

    def func():
        for row, f in zip(rows, files):
            try:
                stat = os.stat(f.filepath)
                os.utime(f.filepath, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
            except (IOError, OSError) as e:
                filename = f[audioinfo.PATH]
                m = messages.Text(
                    QT_TRANSLATE_NOOP('Messages', "Couldn't change the modification time of %s: %s"),
                    filename,
                    e.strerror,
                    exc_info=e,
                )
                if row == rows[-1]:
                    yield m, 1
                else:
                    yield m, len(rows)

    s = progress(
        func, QApplication.translate('Adding 2 seconds to mod times...', 'Setting modification time '), len(files)
    )
    s(parent)
