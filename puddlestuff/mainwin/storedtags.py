import logging
import os

from mutagen import MutagenError
from PyQt6.QtCore import QMutex, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import audioinfo
from ..audioinfo import tag_versions
from ..constants import LEFTDOCK, SELECTIONCHANGED
from ..puddleobjects import PuddleThread, natural_sort_key
from ..translations import translate

mutex = QMutex()


def reason(error):
    """What was wrong with a file or a tag, to show. Some of mutagen's
    errors have no text: their name then."""
    return getattr(error, 'strerror', None) or str(error) or type(error).__name__


def sort_dict(d):
    ret = []
    for key, val in d.items():
        if isinstance(val, str):
            ret.append((key, val))
        else:
            ret.extend((key, v) for v in val)
    ret.sort(key=lambda v: natural_sort_key(v[0]))
    return ret


class StoredTags(QScrollArea):
    def __init__(self, parent=None, status=None):
        QScrollArea.__init__(self, parent)
        self.emits = []
        self.receives = self.receives = [(SELECTIONCHANGED, self.load)]
        self._labels = []
        font = QFont()
        font.setBold(True)
        self._boldfont = font
        self._init()
        self.setWidgetResizable(True)
        self._status = status
        self._lastfilepath = None
        # Numbers the requests, so a slower, older thread's result is dropped.
        self._request = 0

    def _init(self):
        widget = QWidget()
        self._grid = QGridLayout()
        self._grid.setColumnStretch(1, 1)
        self._grid.setContentsMargins(3, 3, 3, 3)
        widget.setLayout(self._grid)
        self.setWidget(widget)
        # widget.wheelEvent.connect(self._hScroll)

    def load(self):
        audios = self._status['selectedfiles']
        if not self.isVisible():
            return
        if audios:
            filepath = audios[0].filepath
            if self._status['previewmode'] and filepath == self._lastfilepath:
                return
            self._lastfilepath = filepath
        else:
            self._request += 1
            self._init()
            return

        def retrieve_tag():
            if not os.path.exists(filepath):
                return
            try:
                audio = audioinfo._Tag(filepath)
                tags = tag_versions.tags_in_file(filepath)
            except (OSError, MutagenError) as e:
                return [(translate('Stored Tags', 'Error'), reason(e))]

            if isinstance(audio, audioinfo.id3.Tag):
                if 'ID3v2.4' in tags:
                    tags.remove('ID3v2.4')
                if 'ID3v2.3' in tags:
                    tags.remove('ID3v2.3')
                if 'ID3v2.2' in tags:
                    tags.remove('ID3v2.2')
            elif hasattr(audio, 'apev2') and audio.apev2:
                if 'APEv2' in tags:
                    tags.remove('APEv2')

            ret = [(audio['__tag_read'], sort_dict(audio.usertags))]

            for tag in tags:
                if not tag == audio['__tag_read']:
                    try:
                        ret.append((tag, sort_dict(tag_versions.tag_values(filepath, tag) or {})))
                    except Exception as e:
                        # mutagen raises any error on a damaged tag.
                        logging.debug("Couldn't read the %s tag of %s", tag, filepath, exc_info=True)
                        ret.append((tag, reason(e)))
            return ret

        def _load(tags):
            if request != self._request:
                return
            # print 'loading', time.time()
            self._init()
            if not tags:
                return

            grid = self._grid

            offset = 1
            for title, values in tags:
                if not values:
                    continue
                t_label = QLabel(title)
                t_label.setFont(self._boldfont)
                grid.addWidget(t_label, offset - 1, 0)
                if isinstance(values, str):
                    # A file that couldn't be read: the reason, under "Error".
                    grid.addWidget(QLabel(values), offset, 0, 1, 2)
                    offset += grid.rowCount() + 1
                    continue
                for row, (tag, value) in enumerate(values):
                    field = QLabel('%s:' % tag)
                    field.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                    grid.addWidget(field, row + offset, 0)
                    vlabel = QLabel(value)
                    grid.addWidget(vlabel, row + offset, 1)
                grid.setRowMinimumHeight(grid.rowCount(), vlabel.sizeHint().height())
                offset += grid.rowCount() + 1
            vbox = QVBoxLayout()
            vbox.addStretch()
            grid.addLayout(vbox, offset + 1 + offset, 0, -1, -1)
            grid.setRowStretch(offset + 1, 1)

        self._request += 1
        request = self._request
        thread = PuddleThread(retrieve_tag, self)
        thread.threadfinished.connect(_load)
        # print 'starting thread', time.time()
        thread.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.load()

    def wheelEvent(self, e):
        h = self.horizontalScrollBar()
        if not self.verticalScrollBar().isVisible() and h.isVisible():
            numsteps = e.angleDelta().y() // 5
            h.setValue(h.value() - numsteps)
            e.accept()
        else:
            QScrollArea.wheelEvent(self, e)


control = ('Stored Tags', StoredTags, LEFTDOCK, False)
