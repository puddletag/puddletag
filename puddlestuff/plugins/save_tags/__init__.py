import logging
import os
import pickle

import mutagen
from PyQt6.QtCore import QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QFileDialog

from ... import messages, puddletag
from ...translations import translate
from .. import status

last_fn = {'fn': '~'}


def save_tags(files, fn):
    tags = []
    for f in files:
        try:
            tags.append(mutagen.File(f))
        except Exception as e:
            # mutagen raises any error on a damaged file.
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', "Couldn't read %s, so its tags aren't exported: %s"),
                f,
                messages.reason(e),
                exc_info=e,
                extra={'expected': messages.expected(e)},
            )
    with open(fn, 'wb') as output:
        pickle.dump(tags, output)


def export_tags():
    selectedFile = QFileDialog.getSaveFileName(None, translate('Export Tags', 'Save tags'), last_fn['fn'], '*.*')
    fn = selectedFile[0]
    if fn:
        try:
            save_tags((f.filepath for f in status['selectedfiles']), fn)
        except OSError as e:
            logging.error(
                QT_TRANSLATE_NOOP('Messages', "Couldn't write %s: %s"),
                fn,
                e.strerror,
                exc_info=e,
                extra={'expected': True},
            )
            return
        last_fn['fn'] = os.path.dirname(fn)


def init(parent=None):
    def sep():
        k = QAction(parent)
        k.setSeparator(True)
        return k

    action = QAction(translate('Menus', 'Export tags'), parent)
    action.setObjectName('Export tags')
    action.triggered.connect(export_tags)
    puddletag.add_shortcuts(QT_TRANSLATE_NOOP('Menus', '&Plugins'), [sep(), action, sep()])
