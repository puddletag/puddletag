import os
import traceback

import mutagen
import pickle
from PyQt6.QtCore import QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QFileDialog

from .. import status
from ... import puddletag
from ...translations import translate

last_fn = {'fn': '~'}


def save_tags(files, fn):
    tags = []
    for f in files:
        try:
            tags.append(mutagen.File(f))
        except:
            traceback.print_exc()
            pass
    output = open(fn, 'wb')
    pickle.dump(tags, output)
    output.close()


def export_tags():
    selectedFile = QFileDialog.getSaveFileName(None, translate('Export Tags', 'Save tags'), last_fn['fn'], '*.*')
    fn = selectedFile[0]
    if fn:
        save_tags((f.filepath for f in status['selectedfiles']), fn)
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
