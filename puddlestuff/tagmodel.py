import html
import logging
import os
import sys
import threading
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from copy import copy, deepcopy
from itertools import groupby
from os import path
from subprocess import Popen

from mutagen import MutagenError
from PyQt6.QtCore import (
    Q_ARG,
    QT_TRANSLATE_NOOP,
    QAbstractTableModel,
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QMetaObject,
    QMimeData,
    QModelIndex,
    QPoint,
    QStorageInfo,
    Qt,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QDesktopServices, QDrag, QFont, QStandardItemModel
from PyQt6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
)
from send2trash import TrashPermissionError, send2trash

from . import audioinfo, colours, confirmations, findfunc, messages, steps, util
from .audio_filter import parse as filter_audio
from .audioinfo import (
    DIRNAME,
    DIRPATH,
    EXTENSION,
    FILENAME,
    FILENAME_NO_EXT,
    FILETAGS,
    INFOTAGS,
    PATH,
    READONLY,
    CaselessDict,
    decode_fn,
    encode_fn,
    get_filename_tags,
)
from .constants import BLANK, SELECTIONCHANGED, SEPARATOR
from .helperwin import RefusalLabel
from .puddleobjects import (
    HeaderSetting,
    PuddleConfig,
    errormsg,
    fnmatch,
    getfiles,
    gettag,
    issubfolder,
    natural_sort_key,
    partial,
    progress,
    singleerror,
    winsettings,
)
from .puddlesettings import SettingsError
from .translations import translate
from .util import kept_copy, rename_error_msg, to_string, write

# File-info fields shown in mixed units, and the field holding the value they show.
_SORT_FIELDS = {'__file_size': '__size', '__length': '__length_seconds'}


def sort_key(field):
    field = _SORT_FIELDS.get(field, field)

    def key(audio):
        value = audio.get(field, '')
        return natural_sort_key(value if isinstance(value, (list, str)) else str(value))

    return key


status = {}

SHIFT_RETURN = 2
RETURN_ONLY = 1


def _default_audio_player():
    if sys.platform.startswith('linux'):
        return 'xdg-open'
    elif sys.platform == 'darwin':
        return 'open -a iTunes'
    return 'clementine -p'


def not_in_dirs(files, dirs, subfolders=True):
    if not dirs:
        return files
    if not subfolders:
        folders = set(map(encode_fn, dirs))
        return [z for z in files if os.path.dirname(z) not in folders]
    prefixes = tuple(os.path.join(encode_fn(d), '') for d in dirs)
    return [z for z in files if not z.startswith(prefixes)]


def loadsettings():
    settings = PuddleConfig()
    titles = settings.get(
        'tableheader',
        'titles',
        [
            translate('Fields', 'Filename'),
            translate('Fields', 'Artist'),
            translate('Fields', 'Title'),
            translate('Fields', 'Album'),
            translate('Fields', 'Track'),
            translate('Fields', 'Length'),
            translate('Fields', 'Year'),
            translate('Fields', 'Bitrate'),
            translate('Fields', 'Genre'),
            translate('Fields', 'Comment'),
            translate('Fields', 'Dirpath'),
        ],
    )
    tags = settings.get(
        'tableheader',
        'tags',
        [
            '__filename',
            'artist',
            'title',
            'album',
            'track',
            '__length',
            'year',
            '__bitrate',
            'genre',
            'comment',
            '__dirpath',
        ],
    )
    # checked = settings.get('tableheader', 'enabled', range(len(tags)), True)
    # checked = []
    fontsize = settings.get('table', 'fontsize', 0, True)
    rowsize = settings.get('table', 'rowsize', -1, True)
    v1_option = settings.get('id3tags', 'v1_option', 2)
    v2_option = settings.get('id3tags', 'v2_option', 4)
    audioinfo.id3.v1_option = v1_option
    audioinfo.id3.v2_option = v2_option
    filespec = ';'.join(settings.get('table', 'filespec', []))

    return (list(zip(titles, tags)), fontsize, rowsize, filespec)


def has_previews(tags=None, parent=None, msg=None):
    """Returns True if the caller should stop: files have previews and the
    user didn't answer Yes; False otherwise.

    Displays a confirmation to the user (message box) asking if they want
    to exit Preview Mode if any files contain previews. Preview Mode is not
    changed.

    tags is a list of audioinfo.Tag object with the preview attribute.
        If preview not empty, the file will be considered to have a preview.
        If not specified, the shown and the hidden files are used.
    parent => A window to have as the parent for the message box.
    msg => Message to show in message box.
    """

    if msg is None:
        msg = translate('Previews', 'Do you want to exit Preview Mode? Unsaved changes will be discarded')

    if tags is None:
        tags = status['model'].taginfo + status['model']._filtered

    previews = False
    for z in tags:
        if z.preview:
            previews = True
            break

    if previews and confirmations.should_show('preview_mode'):
        ret = QMessageBox.question(parent, 'puddletag', msg)
        if ret != QMessageBox.StandardButton.Yes:
            steps.record('Answered "unwritten previews": No')
            return True
        steps.record('Answered "unwritten previews": Yes')
    return False


def has_typed_text(files=None):
    """Returns True if the caller should stop: text typed for files (every
    file by default) and not saved would be lost, and the user cancelled or
    it couldn't be saved. False otherwise.

    For a command that takes the files out of the table, before has_previews:
    what's saved in Preview Mode becomes a preview. The docks asked are those
    that have an askToSave method (UnsavedEdits)."""
    return not all(control.askToSave(files) for control in status['dialogs'].values() if hasattr(control, 'askToSave'))


def model_tag(model, base=audioinfo.AbstractTag):
    class ModelTag(base):
        _linking = False

        def __init__(self, *args, **kwargs):
            self.preview = CaselessDict()
            self.edited = None
            super().__init__(*args, **kwargs)

        def link(self, filename):
            # What the file has is no preview.
            self._linking = True
            try:
                ret = super().link(filename)
            finally:
                self._linking = False
            if self._digests is not None:
                self.release_covers()
            return ret

        def save(self, *args, **kwargs):
            super().save(*args, **kwargs)
            if self._digests is not None:
                self.release_covers()

        def _file_class(self):
            return base

        def image_digests(self):
            if model.previewMode and '__image' in self.preview:
                return self.preview['__image']
            return super().image_digests()

        def read_images(self):
            if model.previewMode and '__image' in self.preview:
                return self.preview['__image']
            return super().read_images()

        @property
        def images(self):
            if not self.IMAGETAGS:
                return []
            if model.previewMode and '__image' in self.preview:
                return self.preview['__image']
            else:
                return base.images.fget(self)

        @images.setter
        def images(self, value):
            if not self.IMAGETAGS:
                return
            if model.previewMode and not self._linking:
                self.preview['__image'] = value
            else:
                base.images.fset(self, value)

        def __contains__(self, key):
            if model.previewMode:
                if key in self.preview:
                    return True
            return base.__contains__(self, key)

        def stored(self, key):
            """Whether the file itself has key, whatever the previews hold."""
            return base.__contains__(self, key)

        def clear(self):
            self.preview.clear()
            super().clear()

        def __delitem__(self, key):
            if key in INFOTAGS:
                return
            if model.previewMode and key in self.preview:
                del self.preview[key]
            else:
                super().__delitem__(key)

        def delete(self):
            if model.previewMode:
                return
            base.delete(self)

        def equal_fields(self):
            if not (model.previewMode and self.preview):
                return []
            ret = []
            for k, v in self.preview.items():
                if k == '__image':
                    continue
                real = self.realvalue(k, '')
                if not isinstance(real, str):
                    real = ''.join(real)

                if not isinstance(v, str):
                    v = ''.join(v)

                if real == v:
                    ret.append(k)
            return ret

        def __getitem__(self, key):
            if model.previewMode and key in self.preview:
                return self.preview[key]
            else:
                return super().__getitem__(key)

        def keys(self):
            keys = list(super().keys())
            if model.previewMode and self.preview:
                [keys.append(key) for key in self.preview if key not in keys]
            return keys

        def __len__(self):
            return len(list(self.keys()))

        def realvalue(self, key, default=None):
            try:
                return base.__getitem__(self, key)
            except KeyError:
                if default is not None:
                    return default
                raise

        def __setitem__(self, key, value):
            if model.previewMode:
                if key in FILETAGS:
                    value = to_string(value)

                if key not in READONLY:
                    if not value and key in self.preview and not self.stored(key):
                        del self.preview[key]
                    else:
                        self.preview[key] = value
                    if key in FILETAGS:
                        self.update_file_fields_in_preview(key)
            else:
                super().__setitem__(key, value)

        def update_file_fields_in_preview(self, changed_key):
            """Reimplements the setter-logic of the matching properties in MockTag, but for the preview."""
            if not changed_key or changed_key == PATH:
                filepath = self[PATH]
            elif changed_key in (DIRPATH, FILENAME):
                filepath = path.join(self[DIRPATH], self[FILENAME])
            elif changed_key in (FILENAME_NO_EXT, EXTENSION):
                filepath = path.join(self[DIRPATH], self[FILENAME_NO_EXT])
                if self[EXTENSION]:
                    filepath += f'{os.path.extsep}{self[EXTENSION]}'
            elif changed_key == DIRNAME:
                filepath = path.join(path.dirname(self[DIRPATH]), self[DIRNAME], self[FILENAME])
            else:
                return

            typed = self.preview.get(changed_key)
            # clear all file fields from the preview
            for k in FILETAGS:
                if k in self.preview:
                    del self.preview[k]
            # and then write only those that actually are different
            for k, v in get_filename_tags(filepath).items():
                if self[k] != v:
                    self.preview[k] = v
            # a value set back to the file's own stays, to be shown in italics
            if typed is not None and changed_key not in self.preview:
                self.preview[changed_key] = typed

        def update(self, dictionary=None):
            if not dictionary:
                return
            if model.previewMode:
                for k, v in dictionary.items():
                    self[k] = v
            else:
                super().update(dictionary)

    return ModelTag


def _load_tag(filename):
    """gettag for the table, which keeps no covers in memory."""
    tag = gettag(filename)
    if tag is not None:
        tag.release_covers()
    return tag


def _Tag(model):
    wrapped = dict((Kind[0], model_tag(model, Kind[1])) for Kind in audioinfo.options)

    def ReplacementTag(filename):
        try:
            return audioinfo.open_tag(filename, lambda Kind: wrapped[Kind[0]])
        except OSError as e:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', "Couldn't read %s, so it isn't loaded: %s"),
                filename,
                messages.reason(e),
                exc_info=e,
                extra={'expected': True},
            )
            return None

    return ReplacementTag


# The titles and labels of the `info` of audioinfo's formats. They stay
# English there, so that Properties alone translates what it shows.
PROPERTY_TEXTS = (
    QT_TRANSLATE_NOOP('Properties', 'APEv2 Info'),
    QT_TRANSLATE_NOOP('Properties', 'ASF Info'),
    QT_TRANSLATE_NOOP('Properties', 'Bitrate'),
    QT_TRANSLATE_NOOP('Properties', 'Bits per sample'),
    QT_TRANSLATE_NOOP('Properties', 'Channels'),
    QT_TRANSLATE_NOOP('Properties', 'File'),
    QT_TRANSLATE_NOOP('Properties', 'Filename'),
    QT_TRANSLATE_NOOP('Properties', 'FLAC Info'),
    QT_TRANSLATE_NOOP('Properties', 'Frequency'),
    QT_TRANSLATE_NOOP('Properties', 'ID3 Version'),
    QT_TRANSLATE_NOOP('Properties', 'Length'),
    QT_TRANSLATE_NOOP('Properties', 'Mode'),
    QT_TRANSLATE_NOOP('Properties', 'Modified'),
    QT_TRANSLATE_NOOP('Properties', "Monkey's Audio"),
    QT_TRANSLATE_NOOP('Properties', 'MP4 Info'),
    QT_TRANSLATE_NOOP('Properties', 'Musepack Info'),
    QT_TRANSLATE_NOOP('Properties', 'Ogg Info'),
    QT_TRANSLATE_NOOP('Properties', 'Opus Info'),
    QT_TRANSLATE_NOOP('Properties', 'Path'),
    QT_TRANSLATE_NOOP('Properties', 'Size'),
    QT_TRANSLATE_NOOP('Properties', 'Stream Version'),
    QT_TRANSLATE_NOOP('Properties', 'Type'),
    QT_TRANSLATE_NOOP('Properties', 'Version'),
    QT_TRANSLATE_NOOP('Properties', 'WavPack Info'),
)


class Properties(QDialog):
    def __init__(self, info, parent=None):
        """Shows a window with the properties in info.

        info should be a list of 2-entry tuples. These tuples should consists
        of a string in the 0-th index to be used as the title of a group.
        The first index (the properties) should also be a list length 2 tuples.
        Both indexes containing strings. Where the 0-th is used as the description
        and the other as the value.

        .e.g
        [('File', [('Filename', '/Hip Hop Songs/Nas-These Are Our Heroes .mp3'),
                  ('Size', '6151 kB'),
                  ('Path', 'Nas - These Are Our Heroes .mp3'),
                  ('Modified', '2009-07-28 14:04:05'),
                  ('ID3 Version', 'ID3v2.4')]),
        ('Version', [('Version', 'MPEG 1 Layer 3'),
                    ('Bitrate', '192 kb/s'),
                    ('Frequency', '44.1 kHz'),
                    ('Mode', 'Stereo'),
                    ('Length', '4:22')])]
        """
        QDialog.__init__(self, parent)
        winsettings('fileinfo', self)
        self.setWindowTitle(translate('Properties', 'File Properties'))
        self._load(info)

    def _load(self, info):
        vbox = QVBoxLayout()
        interaction = Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        for title, items in info:
            frame = QGroupBox(translate('Properties', title))
            framegrid = QGridLayout()
            framegrid.setColumnStretch(1, 1)
            for row, value in enumerate(items):
                name = translate('Properties', value[0])
                prop = QLabel(f'{name}:')
                prop.setTextInteractionFlags(interaction)
                framegrid.addWidget(prop, row, 0)
                propvalue = QLabel(f'<b>{html.escape(value[1])}</b>')

                propvalue.setTextInteractionFlags(interaction)
                framegrid.addWidget(propvalue, row, 1)
            frame.setLayout(framegrid)
            vbox.addWidget(frame)
        close = QPushButton(translate('QPlatformTheme', 'Close'))
        close.clicked.connect(self.close)
        hbox = QHBoxLayout()
        hbox.addStretch()
        hbox.addWidget(close)
        vbox.addLayout(hbox)
        self.setLayout(vbox)


class ColumnSettings(HeaderSetting):
    """A dialog that allows you to edit the header of a TagTable widget."""

    title = translate('Column Settings', 'Columns')

    def __init__(self, parent=None, showok=False, status=None, table=None):

        self.tags, fontsize, rowsize, filespec = loadsettings()

        checked = []

        if table is None and status is not None:
            table = status['table']

        if table is not None:
            tags, hd = table.columns()

            tags = ([hd.visualIndex(i), z, hd.isSectionHidden(i)] for i, z in enumerate(tags))
            tags = sorted(tags)
            checked = [i for i, t in enumerate(tags) if not t[2]]
            tags = [tuple(z[1]) for z in tags]
            [tags.append(z) for z in self.tags if z not in tags]
            self.tags = tags

        HeaderSetting.__init__(self, self.tags, parent, showok, True)
        # A pattern saved as a Field before they were refused stays: it
        # mustn't keep the rest of Preferences from being saved.
        self._saved_fields = {field for title, field in self.tags}

        if showok:
            winsettings('columnsettings', self)
            self.setWindowTitle(translate('Column Settings', 'Select Columns'))
            self.refusal = RefusalLabel()
            self.grid.addWidget(self.refusal, 2, 0, 1, 2)
        else:
            self.setWindowFlags(Qt.WindowType.Widget)
        label = QLabel(translate('Column Settings', 'Adjust visibility of columns.'))
        self.grid.addWidget(label, 0, 0)
        items = [self.listbox.item(z) for z in range(self.listbox.count())]

        if not checked:
            checked = list(range(len(tags)))
        [
            z.setCheckState(Qt.CheckState.Checked) if i in checked else z.setCheckState(Qt.CheckState.Unchecked)
            for i, z in enumerate(items)
        ]

    def _keepEdits(self):
        """Keeps what the Title and Field boxes hold for the current column."""
        row = self.listbox.currentRow()
        if row > -1:
            self.tags[row][0] = str(self.textname.text())
            self.tags[row][1] = str(self.tag.currentText())

    def validateSettings(self, control=None):
        self._keepEdits()
        for title, field in self.tags:
            if field not in self._saved_fields and findfunc.is_pattern(field):
                raise SettingsError(
                    translate(
                        'Column Settings',
                        "A column's Field must be the name of a field, such as track, not a pattern: {}",
                    ).format(html.escape(field))
                )

    def okClicked(self):
        self.refusal.clear()
        try:
            self.validateSettings()
        except SettingsError as e:
            self.refusal.refuse(
                'Settings',
                QT_TRANSLATE_NOOP('Settings', 'An error occurred while saving the settings of <b>{}</b>: {}'),
                self.title,
                str(e),
            )
            return
        self.applySettings()
        self.close()

    def applySettings(self, control=None):
        self._keepEdits()
        checked = [z for z in range(self.listbox.count()) if self.listbox.item(z).checkState() == Qt.CheckState.Checked]
        titles = [z[0] for z in self.tags]
        tags = [z[1] for z in self.tags]
        cparser = PuddleConfig()
        cparser.set('tableheader', 'titles', titles)
        cparser.set('tableheader', 'tags', tags)

        hidden = [i for i, z in enumerate(self.tags) if i not in checked]

        if control:
            header = control.horizontalHeader()
            shown_hidden = [i for i in range(len(self.tags)) if header.isSectionHidden(i)]
            if [tuple(z) for z in control.model().headerdata] == [
                tuple(z) for z in self.tags
            ] and shown_hidden == hidden:
                # Rebuilding the columns would drop the selection.
                return
            control.horizontalHeader().reset()
            control.setHeaderTags(self.tags, hidden)
            control.restoreSelection()
            control.horizontalHeader().reset()
        else:
            self.headerChanged.emit(self.tags, hidden)

    def add(self):
        HeaderSetting.add(self)
        self.listbox.currentItem().setCheckState(Qt.CheckState.Checked)

    def duplicate(self):
        item = self.listbox.currentItem()
        checked = item.checkState()
        HeaderSetting.duplicate(self)
        self.listbox.currentItem().setCheckState(checked)


class TagModel(QAbstractTableModel):
    """The model used in TableShit
    Methods you should take note of are(read docstrings for more):

    setData -> As per the usual model, can only write one tag at a time.
    setRowData -> Writes a row's tags at once.
    undo -> undo's changes
    setTestData and unSetTestData -> Used to display temporary values in the table.
    """

    fileChanged = pyqtSignal(name='fileChanged')
    aboutToSort = pyqtSignal(name='aboutToSort')
    sorted = pyqtSignal(name='sorted')
    previewModeChanged = pyqtSignal(bool, name='previewModeChanged')
    dirsmoved = pyqtSignal(list, name='dirsmoved')
    libfilesedited = pyqtSignal(list, name='libfilesedited')
    setDataError = pyqtSignal(object, name='setDataError')
    enableUndo = pyqtSignal(bool, name='enableUndo')

    def __init__(self, headerdata):
        """Load tags.

        headerdata must be a list of tuples
        where the first item is the displayrole and the second
        the tag to be used as in [("Artist", "artist"), ("Title", title")]."""

        QAbstractTableModel.__init__(self)
        self.alternateAlbumColors = True
        self._headerData = []
        self.headerdata = headerdata
        self.colorRows = []
        self.sortOrder = (0, Qt.SortOrder.AscendingOrder)
        self.saveModification = True
        self._filtered = []
        self._filterPattern = None
        self._previewMode = False
        self._prevhighlight = []
        self._permaColor = None
        self._colored = []
        audioinfo.Tag = _Tag(self)
        audioinfo.model_tag = partial(model_tag, self)
        self.showToolTip = True
        status['previewmode'] = False
        self._palette = QApplication.palette()
        self._previewBackground = None
        self._selectionBackground = None
        self._undo = defaultdict(lambda: {})
        self._previewUndo = defaultdict(lambda: {})
        self.sortFields = []
        self.reverseSort = True
        self._savedundolevel = None
        self._refused = set()  # fields setRowData left out of this edit

        with self.reset_context():
            self.taginfo = []
        self.undolevel = 0
        self._fontSize = QFont().pointSize()

    @property
    def fontSize(self):
        return self._fontSize

    @fontSize.setter
    def fontSize(self, size):
        self._fontSize = size
        top = self.index(0, 0)
        bottom = self.index(self.rowCount() - 1, self.columnCount() - 1)
        self.dataChanged.emit(top, bottom)

    @property
    def headerdata(self):
        return self._headerData

    @headerdata.setter
    def headerdata(self, tags):

        new_tags = []
        indexes = {}

        for i, t in enumerate(tags):
            t = tuple(t)
            if t not in indexes:
                indexes[t] = i
                new_tags.append(t)

        self._headerData = new_tags

    @property
    def columns(self) -> dict[int, str]:
        """Return a mapping from column index to tag field of that column."""
        return {idx: field for idx, (title, field) in enumerate(self.headerdata)}

    @property
    def palette(self):
        """The palette the colours the user hasn't picked come from."""
        return self._palette

    @palette.setter
    def palette(self, val):
        self._palette = val
        if self.taginfo:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.taginfo) - 1, self.columnCount() - 1))

    @property
    def permaColor(self):
        """The colour of the rows the highlight signal names."""
        return self._permaColor or colours.derived('highlight', self._palette)

    @permaColor.setter
    def permaColor(self, val):
        """val is a QColor, or None to follow the theme."""
        self._permaColor = val

    @property
    def previewBackground(self):
        """The colour of the rows with previews."""
        return self._previewBackground or colours.derived('preview', self._palette)

    @previewBackground.setter
    def previewBackground(self, val):
        """val is a QColor, or None to follow the theme."""
        self._previewBackground = val
        rows = [i for i, z in enumerate(self.taginfo) if z.preview]
        if rows:
            top = self.index(min(rows), 0)
            bottom = self.index(max(rows), self.columnCount() - 1)
            self.dataChanged.emit(top, bottom)

    def _rowColour(self, audio):
        """The colour a file's row is painted in, or None. A row's color
        names its kind, so a change of palette reaches it."""
        if audio.color == 'highlight':
            return self.permaColor
        if audio.color:
            return self.selectionBackground
        if self.previewMode and audio.preview:
            return self.previewBackground
        return None

    @property
    def previewMode(self):
        return self._previewMode

    @previewMode.setter
    def previewMode(self, value):
        if not value and self._previewMode:
            rows = []
            for row, audio in enumerate(self.taginfo):
                if audio.preview:
                    audio.preview = {}
                    rows.append(row)
            if rows:
                top = self.index(min(rows), 0)
                bottom = self.index(max(rows), self.columnCount() - 1)
                self.dataChanged.emit(top, bottom)
            for audio in self._filtered:
                audio.preview = {}

            self.undolevel = self._savedundolevel
            self._previewUndo.clear()
        else:
            self._savedundolevel = self.undolevel
        self._previewMode = value
        status['previewmode'] = value
        self.previewModeChanged.emit(value)

    @property
    def selectionBackground(self):
        """The colour of the rest of a row with a selected cell."""
        return self._selectionBackground or colours.derived('selection', self._palette)

    @selectionBackground.setter
    def selectionBackground(self, val):
        """val is a QColor, or None to follow the theme."""
        self._selectionBackground = val
        rows = [i for i, z in enumerate(self.taginfo) if z.color]
        if rows:
            top = self.index(min(rows), 0)
            bottom = self.index(max(rows), self.columnCount() - 1)
            self.dataChanged.emit(top, bottom)

    @property
    def undolevel(self):
        return self._undolevel

    @undolevel.setter
    def undolevel(self, value):
        if value == 0:
            self.enableUndo.emit(False)
            if self.previewMode:
                self._previewUndo.clear()
            else:
                self._undo.clear()
        else:
            self.enableUndo.emit(True)
        self._undolevel = value

    def endEdit(self):
        """Ends the edit's undo step, if a file recorded one: an edit that
        changed no file leaves nothing for Undo to stop at. Then says which
        fields setRowData left out, once for all the edit's files."""
        undo = self._previewUndo if self.previewMode else self._undo
        if self.undolevel in undo:
            self.undolevel += 1
        for field in sorted(self._refused):
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages',
                    "Nothing was saved in the field %s: it's a pattern, not the name of a field such as track",
                ),
                field,
            )
        self._refused.clear()

    def _addUndo(self, audio, undo):
        if self.previewMode:
            self._previewUndo[self.undolevel][audio] = undo
        else:
            self._undo[self.undolevel][audio] = undo

    def _splitFiltered(self, audios):
        """Returns the audios the applied filter shows, and the ones it hides."""
        if not self._filterPattern:
            return audios, []
        results = [(filter_audio(a, self._filterPattern), a) for a in audios]
        return [a for shown, a in results if shown], [a for shown, a in results if not shown]

    def applyFilter(self, pattern=None, matchcase=True):
        self._filterPattern = pattern
        with self.reset_context():
            self.taginfo = self.taginfo + self._filtered
            hidden = self._filtered
            self._filtered = []
            if hidden:
                for field in self.sortFields:
                    self.taginfo.sort(key=sort_key(field), reverse=self.reverseSort)
            if not pattern:
                return

            filtered = [(filter_audio(a, pattern), a) for a in self.taginfo]
            self._filtered = [z[1] for z in filtered if not z[0]]
            self.taginfo = [z[1] for z in filtered if z[0]]

    def changeFolder(self, olddir, newdir):
        """Used for changing the directory of all the files in olddir to newdir.
        i.e. All children of olddir will now become children of newdir

        No actual moving is done though."""

        olddir = encode_fn(olddir)

        def inside(dirpath):
            return dirpath == olddir or dirpath.startswith(f'{olddir}{os.sep}')

        rows = [i for i, audio in enumerate(self.taginfo) if inside(audio.dirpath)]
        for audio in self.taginfo + self._filtered:
            if inside(audio.dirpath):
                audio.dirpath = f'{newdir}{audio.dirpath[len(olddir) :]}'
                if audio.library:
                    audio.save(True)
        if rows:
            self.dataChanged.emit(self.index(min(rows), 0), self.index(max(rows), self.columnCount() - 1))

    def columnCount(self, index=QModelIndex()):
        return len(self.headerdata)

    def _toString(self, val):
        if isinstance(val, str):
            return val.replace('\n', ' ')
        else:
            try:
                return '\\\\'.join(val).replace('\n', ' ')
            except TypeError:
                return str(val)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = index.row()
        if not index.isValid() or not (0 <= row < len(self.taginfo)):
            return None

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.EditRole):
            try:
                audio = self.taginfo[row]
                tag = self.headerdata[index.column()][1]
                val = self._toString(audio[tag])
            except KeyError, IndexError, OSError:
                return None

            if role == Qt.ItemDataRole.ToolTipRole:
                if not self.showToolTip:
                    return None
                if self.previewMode and audio.preview and tag in audio.preview:
                    try:
                        real = self._toString(audio.realvalue(tag))
                        if not real:
                            real = BLANK
                    except KeyError:
                        real = BLANK
                    if real != val:
                        tooltip = translate('Table', 'Preview: {}\nReal: {}').format(val, self._toString(real))
                    else:
                        tooltip = val
                else:
                    tooltip = val
                return tooltip
            return val
        elif role == Qt.ItemDataRole.BackgroundRole:
            return self._rowColour(self.taginfo[row])
        elif role == Qt.ItemDataRole.ForegroundRole:
            background = self._rowColour(self.taginfo[row])
            if background is not None:
                return colours.readable_text(background, self._palette)
        elif role == Qt.ItemDataRole.FontRole:
            field = self.headerdata[index.column()][1]
            f = QFont()
            if f.pointSize() != self.fontSize:
                f.setPointSize(self.fontSize)
            audio = self.taginfo[row]
            if field in audio.preview:
                real = audio.realvalue(field, '')
                if self._toString(audio[field]) != self._toString(real):
                    f.setBold(True)
                else:
                    f.setItalic(True)
            return f
        return None

    def deleteTag(self, row=None, audio=None, delete=True):
        if row is not None:
            audio = self.taginfo[row]
        tags = audio.usertags
        try:
            tags['__image'] = audio['__image']
        except KeyError:
            pass
        # What the undo writes differs from the file, then, even when the
        # fields and the covers stayed (an ID3v1 tag removed).
        tags['__tag'] = audio.get('__tag', '')
        if delete:
            with kept_copy(audio.filepath):
                (audio.delete if delete is True else delete)()
        self._addUndo(audio, tags)

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.ItemIsEnabled
        return Qt.ItemFlag(
            QAbstractTableModel.flags(self, index) | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDropEnabled
        )

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if orientation == Qt.Orientation.Horizontal:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            try:
                return str(self.headerdata[section][0])
            except IndexError:
                return None
        return int(section + 1)

    def highlight(self, rows):
        rows = rows[::]
        nolight = set(self._prevhighlight).difference(rows)
        self._prevhighlight = rows[::]
        rows.extend(nolight)
        taginfo = self.taginfo
        colored = set(map(id, self._colored))

        def set_color(row):
            if row < len(taginfo):
                if row in nolight:
                    if id(taginfo[row]) in colored:
                        taginfo[row].color = 'highlight'
                    else:
                        taginfo[row].color = None
                else:
                    taginfo[row].color = 'selection'

        [set_color(row) for row in rows]
        if rows:
            top = self.index(min(rows), 0)
            bottom = self.index(max(rows), self.columnCount() - 1)
            self.dataChanged.emit(top, bottom)

    def reloadTags(self, tags):
        for z in tags:
            z.preview = {}
            z.undo = {}
            z.previewundo = {}
            z.color = None
            z._temp = {}
            if not hasattr(z, 'library'):
                z.library = None

        files = self.taginfo + self._filtered
        fns = dict((f.filepath, i) for i, f in enumerate(files))

        for t in tags:
            if t.filepath in fns:
                files[fns[t.filepath]] = t
            else:
                files.append(t)

        self.taginfo, self._filtered = self._splitFiltered(files)

    def load(self, taginfo, append=False):
        """Loads tags as in __init__.
        If append is true, then the tags are just appended."""
        for z in taginfo:
            z.preview = {}
            z.undo = {}
            z.previewundo = {}
            z.color = None
            z._temp = {}
            if not hasattr(z, 'library'):
                z.library = None

        if append:
            for field in self.sortFields:
                taginfo.sort(key=sort_key(field), reverse=self.reverseSort)

            loaded_filenames = set(z.filepath for z in self.taginfo + self._filtered)
            new_tags = [z for z in taginfo if z.filepath not in loaded_filenames]
            new_tags, hidden = self._splitFiltered(new_tags)
            self._filtered.extend(hidden)

            if not new_tags:
                return

            first = self.rowCount()
            self.beginInsertRows(QModelIndex(), first, first + len(new_tags) - 1)
            self.taginfo.extend(new_tags)
            self.endInsertRows()

            top = self.index(first, 0)
            bottom = self.index(self.rowCount() - 1, self.columnCount() - 1)
            self.dataChanged.emit(top, bottom)
        else:
            with self.reset_context():
                self.taginfo, self._filtered = self._splitFiltered(taginfo)
            self.sortByFields(self.sortFields, reverse=self.reverseSort)
            [setattr(z, 'color', None) for z in self.taginfo if z.color]
            self.undolevel = 0

    def moveRows(self, rows, row):

        taginfo = self.taginfo
        rows = sorted(rows)

        tags = [taginfo[i] for i in rows]

        first = min(rows)
        first = first if first < row else row

        last = max(rows)
        last = last if last > row else row

        top = self.index(first, 0)
        bottom = self.index(last, self.columnCount() - 1)

        while rows:
            del taginfo[rows[0]]
            rows = [i - 1 for i in rows[1:]]

        if row >= len(taginfo):
            taginfo.extend(tags)
        else:
            [taginfo.insert(row, z) for z in reversed(tags)]

        self.dataChanged.emit(top, bottom)

    def setColors(self, tags):
        for f in self._colored:
            f.color = None
        for tag in tags:
            tag.color = 'highlight'
        # A file the Filter hides, or no longer listed, has no row.
        changed = set(map(id, tags + self._colored))
        rows = [row for row, audio in enumerate(self.taginfo) if id(audio) in changed]
        if rows:
            self.updateTable(rows)
        self._colored = tags

    def removeFolders(self, folders, v=True):
        if v:
            f = [i for i, tag in enumerate(self.taginfo) if tag.dirpath not in folders and not tag.library]
        else:
            f = [i for i, tag in enumerate(self.taginfo) if tag.dirpath in folders and not tag.library]
        for row in reversed(f):
            self.removeRows(row)

    @pyqtSlot(int, result=bool)
    def removeRows(self, position, rows=1, index=QModelIndex()):
        """Please, only use this function to remove one row at a time. For some reason, it doesn't work
        too well on debian if more than one row is removed at a time."""
        self.beginRemoveRows(QModelIndex(), position, position + rows - 1)
        del self.taginfo[position]
        self.endRemoveRows()
        return True

    @contextmanager
    def reset_context(self):
        self.beginResetModel()
        try:
            yield None
        finally:
            self.endResetModel()

    def rowCount(self, index=QModelIndex()):
        return len(self.taginfo)

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole, dontwrite=False):
        """Sets the data of the currently edited cell as expected.
        Also writes tags and increases the undolevel."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        if index.isValid() and 0 <= index.row() < len(self.taginfo):
            column = index.column()
            tag = self.headerdata[column][1]
            currentfile = self.taginfo[index.row()]
            newvalue = str(value)
            realtag = currentfile.mapping.get(tag, tag)
            if realtag in FILETAGS and tag not in [FILENAME, FILENAME_NO_EXT, EXTENSION, DIRNAME]:
                QApplication.restoreOverrideCursor()
                return False

            if tag not in FILETAGS:
                newvalue = [_f for _f in newvalue.split(SEPARATOR) if _f]
            if newvalue == currentfile.get(tag, '') and not dontwrite:
                QApplication.restoreOverrideCursor()
                return False
            if dontwrite:
                QApplication.restoreOverrideCursor()
                return {tag: newvalue}, index.row()
            try:
                ret = self.setRowData(index.row(), {tag: newvalue}, undo=True)
            except Exception:
                QApplication.restoreOverrideCursor()
                raise
            if ret and not self.previewMode and currentfile.library:
                self.libfilesedited.emit([ret])
            self.endEdit()
            self.fileChanged.emit()
            QApplication.restoreOverrideCursor()
            return True
        return False

    def setHeader(self, tags):
        with self.reset_context():
            self.headerdata = tags
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.headerdata))

    def setRowData(self, row, tags, undo=False, justrename=False, temp=False, audio=None):
        """A function to update one row.
        row is the row, tags is a dictionary of tags.

        If undo`is True, then an undo level is created for this file.
        If justrename is True, then (if tags contain a PATH or EXTENSION key)
        the file is just renamed i.e not tags are written.
        audio is the file to update instead of row's, for a file without a
        row (one the Filter hides).
        """
        if audio is None:
            audio = self.taginfo[row]

        if undo or temp:
            # Not when undo() calls: it puts back what the file held.
            patterns = [field for field in tags if findfunc.is_pattern(field) and not audio.stored(field)]
            if patterns:
                if undo:
                    self._refused.update(field for field in patterns if tags[field])
                tags = {field: value for field, value in tags.items() if field not in patterns}
                if not tags:
                    return None

        temporary = temp
        ret = None
        oldpath = audio.dirpath

        if self.previewMode:
            # Covers: None is "the file's own", which aren't read for this.
            if temporary:
                for field in tags:
                    if field not in audio._temp:
                        audio._temp[field] = audio.preview.get(field) if field == '__image' else audio.get(field, '')
            undo_val = dict(
                [(tag, copy(audio[tag])) if tag in audio else (tag, []) for tag in tags if tag != '__image']
            )
            if '__image' in tags:
                undo_val['__image'] = copy(audio.preview.get('__image'))
            audio.update(tags)
            if undo:
                if audio._temp:
                    undo_val.update(audio._temp)
                    audio._temp = {}
                self._addUndo(audio, undo_val)
            return
        else:
            artist = audio.get('artist', '')
            try:
                undo_val = write(audio, tags, self.saveModification, justrename)
            except PermissionError as e:
                raise e
            if undo and undo_val:
                self._addUndo(audio, undo_val)

            if DIRNAME in tags or DIRPATH in tags:
                self.changeFolder(oldpath, audio.dirpath)
                self.dirsmoved.emit([[oldpath, audio.dirpath]])
            if justrename and audio.library:
                audio.save(True)
            ret = (artist, tags)

        return ret

    def setTestData(self, rows, previews=None):
        """A method that allows you to change the visible data of
        the model without writing tags.

        rows is the rows that you want to change
        previews -> is the tags that are to be shown."""
        if not rows or not self.previewMode:
            return
        taginfo = self.taginfo
        if previews:
            unsetrows = rows[len(previews) :]
            if unsetrows:
                self.unSetTestData(rows=unsetrows)
            changes = zip([taginfo[row] for row in rows], previews)
        else:
            # Hidden by the Filter, loaded again or gone since: see undo().
            loaded = {audio.filepath: audio for audio in taginfo + self._filtered}
            changes = [(loaded[key.filepath], preview) for key, preview in rows.items() if key.filepath in loaded]
            changed = {id(audio) for audio, preview in changes}
            rows = [row for row, audio in enumerate(taginfo) if id(audio) in changed]
        for audio, preview in changes:
            audio.preview.clear()
            audio.update(preview)
        if rows:
            firstindex = self.index(min(rows), 0)
            lastindex = self.index(max(rows), self.columnCount() - 1)
            self.dataChanged.emit(firstindex, lastindex)
        self.fileChanged.emit()

    def sort(self, column, order=Qt.SortOrder.DescendingOrder):
        try:
            field = self.headerdata[column][1]
        except IndexError:
            if len(self.headerdata) >= 1:
                field = self.headerdata[0][1]
            else:
                return
        if order == Qt.SortOrder.DescendingOrder:
            self.sortByFields([field], reverse=True)
        else:
            self.sortByFields([field], reverse=False)

    def sortByFields(self, fields, files=None, rows=None, reverse=None):

        self.aboutToSort.emit()

        if reverse is None and fields == self.sortFields:
            reverse = not self.reverseSort
        elif reverse is None:
            reverse = False

        with self.reset_context():
            if files and rows:
                for field in fields:
                    files.sort(key=sort_key(field), reverse=reverse)
                for index, row in enumerate(rows):
                    self.taginfo[row] = files[index]
            else:
                for field in fields:
                    self.taginfo.sort(key=sort_key(field), reverse=reverse)

            self.reverseSort = reverse
            self.sortFields = fields

        self.sorted.emit()

    def undo(self, on_error=None):
        """Undos the last action.

        on_error(error, audio, last) is called for a file that can't be
        written; the file stays in the step. If it returns False, the
        files not yet reached stay in the step too and undo stops.

        Basically, if a tag has a key which is = self.undolevel - 1,
        then the tag is updated with the dictionary in that key.

        setRowData does not modify the undolevel unless you explicitly tell
        it, but setData does modify the undolevel.

        It is recommended that you use consecutive indexes for self.undolevel."""
        if self.undolevel <= 0:
            self.undolevel = 0
            return
        level = self.undolevel - 1
        oldfiles = []
        rows = []
        edited = []
        if self.previewMode:
            undo = self._previewUndo
        else:
            undo = self._undo
        if level not in undo:
            return

        # The edit's files may have left the table since: hidden by the
        # Filter, loaded again by Refresh Selected (as new objects for the
        # same paths), deleted or unloaded. Those still loaded are restored,
        # hidden or not; the others are skipped.
        loaded = {audio.filepath: audio for audio in self.taginfo + self._filtered}
        row_of = {id(audio): row for row, audio in enumerate(self.taginfo)}

        # The files that can't be written stay in the step.
        failed = {}
        steps = list(undo[level].items())
        for i, (key, undo_tags) in enumerate(steps):
            audio = loaded.get(key.filepath)
            if audio is None:
                continue
            row = row_of.get(id(audio))
            if row is not None:
                rows.append(row)
            if self.previewMode:
                audio.update(undo_tags)
                for k, v in undo_tags.items():
                    # Nothing was staged: [] for a field, None for covers, where [] is their staged removal.
                    if v == (None if k == '__image' else []) and k in audio.preview:
                        del audio.preview[k]
            else:
                try:
                    old = deepcopy(audio.tags) if audio.library else None
                    edited.append(self.setRowData(row, undo_tags, False, audio=audio))
                except OSError as e:
                    failed[key] = undo_tags
                    if on_error is not None and on_error(e, audio, i == len(steps) - 1) is False:
                        failed.update(steps[i + 1 :])
                        break
                else:
                    if old is not None:
                        oldfiles.append(old)

        if failed:
            undo[level] = failed
        else:
            del undo[level]
        if rows:
            self.updateTable(rows)
            if edited:
                self.libfilesedited.emit(edited)
        if not failed and self.undolevel > 0:
            self.undolevel -= 1

    def removeFromUndo(self, files):
        """Forgets the undo steps of deleted files.

        Steps must stay numbered 0..n-1: undo() stops at a missing level, and
        a step whose files are all gone would undo nothing yet keep Undo on."""
        paths = {audio.filepath for audio in files}

        def compact(undo):
            steps = [
                {audio: tags for audio, tags in undo[level].items() if audio.filepath not in paths}
                for level in sorted(undo)
            ]
            steps = [step for step in steps if step]
            undo.clear()
            for level, step in enumerate(steps):
                undo[level] = step
            return len(steps)

        if self.previewMode:
            self.undolevel = compact(self._previewUndo)
            self._savedundolevel = compact(self._undo)
        else:
            self.undolevel = compact(self._undo)

    def unSetTestData(self, rows=None):
        taginfo = self.taginfo
        if not rows:
            rows = [i for i, z in enumerate(taginfo) if z.preview]
            if not rows:
                return
        for row in rows:
            taginfo[row].preview = {}

        if rows:
            firstindex = self.index(min(rows), 0)
            lastindex = self.index(max(rows), self.columnCount() - 1)
            self.dataChanged.emit(firstindex, lastindex)

    def updateTable(self, rows):
        firstindex = self.index(min(rows), 0)
        lastindex = self.index(max(rows), self.columnCount() - 1)
        self.dataChanged.emit(firstindex, lastindex)


class TagDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        # logging.debug('Creating editor')
        editor = QLineEdit(parent)
        editor.returnPressed = False
        editor.writeError = False
        editor.setFrame(False)
        font = editor.font()
        font.setPointSize(index.model().fontSize)
        editor.setFont(font)

        # logging.debug('Closing editor.')
        return editor

    def eventFilter(self, editor, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if event.key() == Qt.Key.Key_Return:
                    shift_pressed = event.modifiers() == Qt.KeyboardModifier.ShiftModifier
                else:
                    shift_pressed = (
                        event.modifiers() == Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
                    )
                if shift_pressed:
                    editor.returnPressed = SHIFT_RETURN
                else:
                    editor.returnPressed = RETURN_ONLY
        return QStyledItemDelegate.eventFilter(self, editor, event)

    def setModelData(self, editor, model, index):
        try:
            model.setData(index, editor.text())
        except OSError as e:
            editor.writeError = e


class TableHeader(QHeaderView):
    """A headerview put here simply to enable the contextMenuEvent
    so that I can show the edit columns menu.

    Call it with tags in the usual form, to set the top header."""

    saveSelection = pyqtSignal(name='saveSelection')
    headerChanged = pyqtSignal([list, list], name='headerChanged')

    def __init__(self, orientation, parent=None):
        QHeaderView.__init__(self, orientation, parent)
        self.setVisible(True)
        self.setSectionsClickable(True)
        self.setHighlightSections(True)
        self.setSectionsMovable(True)
        self.setSortIndicatorShown(True)
        self.setSortIndicator(0, Qt.SortOrder.AscendingOrder)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        settings = menu.addAction(translate('Column Settings', '&Select Columns'))
        settings.triggered.connect(self.setTitles)

        menu.exec(event.globalPos())

    def setTitles(self):
        if getattr(self, 'win', None) is not None:
            self.win.deleteLater()
        self.win = ColumnSettings(self.window(), showok=True, table=self.parent())
        self.win.setModal(True)
        self.win.show()
        self.win.headerChanged.connect(self.headerChanged)


class VerticalHeader(QHeaderView):
    def __init__(self, orientation, parent=None):
        QHeaderView.__init__(self, orientation, parent)
        self.setDefaultSectionSize(self.minimumSectionSize() + 3)
        self.setMinimumSectionSize(1)

        self.sectionResized.connect(self._resize)

    def _resize(self, row, oldsize, newsize):
        self.setDefaultSectionSize(newsize)
        # Signals are blocked so the loop doesn't call this again for every row.
        self.blockSignals(True)
        for section in range(self.count()):
            self.resizeSection(section, newsize)
        self.blockSignals(False)


class TagTable(QTableView):
    """I need a more descriptive name for this.

    This table is the table that handles all my tags for me.
    The main functions and properties are:

    rowTags(row) -> Returns the tags from a row.
    updateRow(row, tags) - > Updates a row with the tags specified
    selectedRows -> A list of currently selected rows
    remRows() -> Removes the selected rows.
    playcommand -> Command to run to play files.
    """

    dirschanged = pyqtSignal(list, name='dirschanged')
    tagselectionchanged = pyqtSignal(name='tagselectionchanged')
    filesloaded = pyqtSignal(bool, name='filesloaded')
    viewfilled = pyqtSignal(bool, name='viewfilled')
    filesselected = pyqtSignal(bool, name='filesselected')
    enableUndo = pyqtSignal(bool, name='enableUndo')
    playlistchanged = pyqtSignal(str, name='playlistchanged')
    deletedfromlib = pyqtSignal(list, name='deletedfromlib')
    libfilesedited = pyqtSignal(list, name='libfilesedited')
    previewModeChanged = pyqtSignal(bool, name='previewModeChanged')
    onetomany = pyqtSignal(dict, name='onetomany')
    setDataError = pyqtSignal(object, name='setDataError')
    dirsmoved = pyqtSignal(list, name='dirsmoved')
    itemSelectionChanged = pyqtSignal(name='itemSelectionChanged')

    def __init__(self, headerdata=None, parent=None):
        QTableView.__init__(self, parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.settingsdialog = ColumnSettings
        # While a plugin shows other columns (View All Fields), the user's
        # own: the header data and the header's saved state. The Columns
        # settings and quitting use these, not the columns shown.
        self.user_columns = None
        if not headerdata:
            headerdata = []
        header = TableHeader(Qt.Orientation.Horizontal, self)
        self.setSortingEnabled(True)
        self._savedSelection = False

        self.setVerticalHeader(VerticalHeader(Qt.Orientation.Vertical))
        self.setHorizontalHeader(header)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.showmsg = True
        self._currentcol = {}
        self._currentrow = {}
        self._currenttags = []
        self.dirs = []
        self._resize = False
        self._restore = False
        self._loaded_file = None
        self._selectedRows = []
        self._selectedColumns = []
        self._select = True
        self.filespec = ''
        self.contextMenu = None
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        model = TagModel(headerdata)
        self.setModel(model)

        def emitundo(val):
            self.enableUndo.emit(val)
            self.selectionChanged()

        model.enableUndo.connect(emitundo)
        model.libfilesedited.connect(self.libfilesedited)

        self.closeEditor = self._closeEditor
        delegate = TagDelegate(self)
        self.setItemDelegate(delegate)

        self.subFolders = False

        self.emits = [
            'dirschanged',
            SELECTIONCHANGED,
            'filesloaded',
            'viewfilled',
            'filesselected',
            'enableUndo',
            'playlistchanged',
            'deletedfromlib',
            'libfilesedited',
            'previewModeChanged',
            'onetomany',
        ]
        self.receives = [
            ('loadFiles', self.loadFiles),
            ('removeFolders', self.removeFolders),
            ('filter', self.applyFilter),
            ('setpreview', self.setTestData),
            ('loadtags', self.load_tags),
            ('highlight', self.highlight),
            ('enable_preview_mode', partial(self.previewMode, True)),
            ('disable_preview_mode', partial(self.previewMode, False)),
        ]

        self.gensettings = [
            (QT_TRANSLATE_NOOP('GenSettings', 'Su&bfolders'), True),
            (QT_TRANSLATE_NOOP('GenSettings', 'Show &gridlines'), True),
            (QT_TRANSLATE_NOOP('GenSettings', 'Show tooltips in file-view:'), True),
            (QT_TRANSLATE_NOOP('GenSettings', 'Show &row numbers'), True),
            (QT_TRANSLATE_NOOP('GenSettings', 'Automatically resize columns to contents'), False),
            (QT_TRANSLATE_NOOP('GenSettings', '&Preserve file modification times (if supported)'), False),
            (QT_TRANSLATE_NOOP('GenSettings', '&Keep a copy of each file while its tags are written'), False),
            (QT_TRANSLATE_NOOP('GenSettings', 'Program to &play files with:'), _default_audio_player()),
        ]

        status['selectedrows'] = lambda: self.selectedRows
        status['selectedfiles'] = lambda: self.selectedTags
        status['firstselection'] = self._firstSelection
        status['selectedcolumns'] = lambda: self.selectedColumns
        status['selectedtags'] = self._getSelectedTags
        status['alltags'] = lambda: self.model().taginfo
        status['allfiles'] = lambda: self.model().taginfo
        status['table'] = self

    @property
    def fontSize(self):
        return self.model().fontSize

    @fontSize.setter
    def fontSize(self, size):
        self.model().fontSize = size

    def increaseFont(self):
        self.fontSize += 1

    def decreaseFont(self):
        self.fontSize = max(self.fontSize - 1, 1)

    @property
    def autoresize(self):
        return self._resize

    @autoresize.setter
    def autoresize(self, value):
        self._resize = value
        if value:
            self.resizeColumnsToContents()
            self.model().modelReset.connect(self.resizeColumnsToContents)
        else:
            try:
                self.model().modelReset.disconnect(self.resizeColumnsToContents)
            except TypeError:
                logging.debug('Tried to disconnect un-connected Resize-Slot')

    def _getSelectedTags(self):
        columns = self.model().columns
        rows = self.currentRowSelection()
        audios = self.selectedTags

        def get_selected(f, row):
            selected = (columns[column] for column in rows[row])

            return ((field, f.get(field, '')) for field in selected)

        return list(map(dict, (get_selected(*z) for z in zip(audios, sorted(rows)))))

    def _firstSelection(self):
        if not self.selectedRows:
            raise IndexError

        field_mapping = self.model().columns
        row = min(self.selectedRows)
        fields = [field_mapping[c] for rows, columns in self._selectedRanges() if row in rows for c in columns]

        audio = self.model().taginfo[row]

        return audio, dict((field, audio.get(field, '')) for field in fields)

    def applyGenSettings(self, d, startlevel=None):
        self.saveSelection()
        if not startlevel:
            self.subFolders = d['Su&bfolders']
            self.setShowGrid(d['Show &gridlines'])
            self.verticalHeader().setVisible(d['Show &row numbers'])
            self.autoresize = d['Automatically resize columns to contents']
            self.model().saveModification = d['&Preserve file modification times (if supported)']
            util.keep_copies = d['&Keep a copy of each file while its tags are written']
            self.playcommand = d['Program to &play files with:'].split(' ')
            self.model().showToolTip = d['Show tooltips in file-view:']

    def applyFilter(self, pattern=None, matchcase=True):
        self.saveSelection()
        self.clearSelection()
        self.model().applyFilter(pattern, matchcase)
        self.restoreSelection()

    def changeFolder(self, olddir, newdir):
        try:
            for i, d in enumerate(self.dirs[::]):
                if d == olddir:
                    self.dirs[i] = newdir
                elif d.startswith(f'{olddir}{os.sep}'):
                    self.dirs[i] = f'{newdir}{d[len(olddir) :]}'
        except IndexError:
            pass

    def clearAll(self):
        msg = translate(
            'Previews',
            'Some files have uncommitted previews. '
            'Changes will be lost once you unload them. <br />'
            'Do you still want to unload everything?<br />',
        )
        if has_typed_text() or has_previews(parent=self, msg=msg):
            return
        with self.model().reset_context():
            self.model().taginfo = []
            self.model()._filtered = []
        self.model().undolevel = 0
        self.dirs = []
        self.dirschanged.emit([])
        self.filesloaded.emit(False)
        self.viewfilled.emit(False)

    def _closeEditor(self, editor, hint=QAbstractItemDelegate.EndEditHint.NoHint):
        if editor.writeError:
            model = self.model()
            currentfile = model.taginfo[self.currentIndex().row()]
            QTableView.closeEditor(self, editor, QAbstractItemDelegate.EndEditHint.NoHint)
            model.setDataError.emit(rename_error_msg(editor.writeError, currentfile.filepath))
            return

        if len(self.selectedRows) > 1:
            QTableView.closeEditor(self, editor, QAbstractItemDelegate.EndEditHint.NoHint)
        elif not editor.returnPressed:
            QTableView.closeEditor(self, editor, hint)
        else:
            index = self.currentIndex()
            newindex = None

            if editor.returnPressed == RETURN_ONLY:
                if index.row() < self.rowCount() - 1:
                    newindex = self.model().index(index.row() + 1, index.column())
            elif editor.returnPressed == SHIFT_RETURN:
                if index.row() > 0:
                    newindex = self.model().index(index.row() - 1, index.column())

            if newindex:
                QTableView.closeEditor(self, editor, QAbstractItemDelegate.EndEditHint.NoHint)
                self.setCurrentIndex(newindex)
                self.edit(newindex)
            else:
                QTableView.closeEditor(self, editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def removeTags(self):
        if self.model().previewMode:
            logging.warning(QT_TRANSLATE_NOOP('Messages', 'Disable Preview Mode first to enable tag deletion.'))
            return
        deltag = self.model().deleteTag

        removed = []

        def func():
            rows = self.selectedRows
            for i, row in enumerate(rows):
                # 1 marks the last file: nothing is left to go on with.
                count = 1 if i == len(rows) - 1 else len(rows)
                try:
                    try:
                        deltag(row)
                    except MutagenError as e:
                        if e.args and isinstance(e.args[0], OSError):
                            raise e.args[0] from e
                        raise
                    removed.append(row)
                    yield None
                except OSError as e:
                    msg = messages.Text(
                        QT_TRANSLATE_NOOP('Messages', "Couldn't remove the tag of %s: %s"),
                        e.filename,
                        e.strerror,
                        exc_info=e,
                    )
                    yield msg, count
                except NotImplementedError:
                    f = self.model().taginfo[row]
                    filename = f[PATH]
                    ext = f[EXTENSION]
                    yield (
                        messages.Text(
                            QT_TRANSLATE_NOOP(
                                'Messages', "Can't remove the tag of %s: tag removal isn't supported for %s files"
                            ),
                            filename,
                            ext,
                            level=logging.WARNING,
                        ),
                        count,
                    )

        def fin():
            self.selectionChanged()
            if removed:
                self.model().undolevel += 1

        f = progress(func, translate('Table', 'Deleting tag... '), len(self.selectedRows), fin)
        f(self)

    def columnCount(self):
        return self.model().columnCount()

    def rowCount(self):
        return self.model().rowCount()

    def contextMenuEvent(self, event):
        if self.contextMenu:
            self.contextMenu.exec(event.globalPos())

    def unloadSelected(self):
        self._unload(self.selectedRows)

    def openFolder(self):
        """Opens the topmost selected file's folder in the desktop's file manager."""
        if self.selectedRows:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.selectedTags[0].dirpath))

    def _unload(self, rows):
        selected = [self.model().taginfo[row] for row in rows]
        curindex = self.currentIndex()
        last = max(rows) - len(rows) + 1, curindex.column()
        self.clearSelection()  # or each row removed would be a change of selection
        for row in sorted(rows, reverse=True):
            self.model().removeRows(row)
        self.model().removeFromUndo(selected)
        index = self.model().index(*last)
        if index.isValid():
            self.setCurrentIndex(index)
        else:
            self.selectionChanged()
        self.filesloaded.emit(bool(self.model().taginfo))

    def trashSelected(self):
        if confirmations.should_show('trash_files'):
            # The names go after a line break: Qt reads what comes before it
            # to tell rich text from plain text.
            names = [os.path.basename(audio.filepath) for audio in self.selectedTags]
            count = len(names)
            if count == 1:
                text = translate('Table', 'Move this file to the trash?')
            else:
                text = translate('Table', 'Move %n files to the trash?', None, count)
            lines = [text, ''] + names[:5]
            if count > 5:
                lines.append(translate('Table', 'and %n more', None, count - 5))
            result = QMessageBox.question(self, 'puddletag', '\n'.join(lines))
            answer = 'Yes' if result == QMessageBox.StandardButton.Yes else 'No'
            steps.record(f'Answered "move to the trash": {answer}')
        else:
            result = QMessageBox.StandardButton.Yes
        if result != QMessageBox.StandardButton.Yes:
            return
        selected = self.selectedTags
        selectedRows = self.selectedRows
        curindex = self.currentIndex()
        last = max(selectedRows) - len(selectedRows) + 1, curindex.column()
        saved = self.saveSelection()
        self.clearSelection()  # or each row removed would be a change of selection
        libtags = []
        deleted = []
        no_trash = {}  # disk -> [the first file's error, its files in table order]

        def func():
            temprows = sorted(selectedRows[::])
            for (i, row), audio in zip(enumerate(selectedRows), selected):
                try:
                    filename = audio.filepath
                    disk = os.lstat(filename).st_dev
                    if disk in no_trash:
                        no_trash[disk][1].append(filename)
                        yield None
                        continue
                    send2trash(filename)
                    deleted.append(audio)
                    if audio.library:
                        audio.remove()
                        libtags.append(audio)
                    # Cross-thread call
                    QMetaObject.invokeMethod(
                        self.model(),
                        'removeRows',
                        Q_ARG(int, temprows[i]),
                    )
                    temprows = [z - 1 for z in temprows]
                    yield None
                except TrashPermissionError as error:
                    no_trash[disk] = [error, [filename]]
                    yield None
                except OSError as detail:
                    msg = messages.Text(
                        QT_TRANSLATE_NOOP('Messages', "Couldn't move %s to the trash: %s"),
                        filename,
                        detail.strerror or str(detail),
                        exc_info=detail,
                    )
                    if i == len(selectedRows) - 1:
                        yield msg, 1
                    else:
                        yield msg, len(selectedRows)

        def fin():
            if deleted:
                self.model().removeFromUndo(deleted)
            for error, files in no_trash.values():
                logging.warning(
                    QT_TRANSLATE_NOOP(
                        'Messages',
                        "Couldn't move the selected files on %s to the trash: that disk has no trash "
                        'puddletag can use, so they stay where they are.',
                    ),
                    QStorageInfo(files[0]).rootPath(),
                    exc_info=error,
                    extra={'details': '\n'.join(files), 'expected': True},
                )
            index = self.model().index(*last)
            if libtags:
                self.deletedfromlib.emit(libtags)
            if len(deleted) < len(selected):
                # `last` assumes every selected row went
                self.restoreSelection(saved)
            elif index.isValid():
                self.setCurrentIndex(index)
            else:
                self.selectionChanged()
            self.filesloaded.emit(bool(self.model().taginfo))

        s = progress(func, translate('Table', 'Moving to the trash '), len(selectedRows), fin)
        if self.parentWidget():
            s(self.parentWidget())
        else:
            s(self)

    def dragEnterEvent(self, event):
        event.accept()
        event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        if event.source() == self and hasattr(mime, 'draggedRows') and mime.draggedRows:
            row = self.rowAt(event.position().toPoint().y())
            if row == -1:
                row = self.rowCount() - 1
            self.saveSelection()
            self.model().moveRows(mime.draggedRows, row)
            self.restoreSelection()
        else:
            filenames = [z.path() for z in event.mimeData().urls()]

            dirs = []
            files = []

            for f in filenames:
                if not f:
                    continue
                if os.path.isdir(f):
                    dirs.append(f)
                else:
                    files.append(f)

            if not dirs and not files:
                return

            self.loadFiles(files, dirs, append=True)

    def dragMoveEvent(self, event):
        mime = event.mimeData()
        if event.source() == self:
            if hasattr(mime, 'draggedRows') and mime.draggedRows:
                event.accept()
            else:
                event.ignore()
            return

        if mime.hasUrls():
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):

        if event.buttons() != Qt.MouseButton.LeftButton:
            return
        try:
            pnt = QPoint(*self.StartPosition)
        except AttributeError:
            return
        if (event.pos() - pnt).manhattanLength() < QApplication.startDragDistance():
            return
        filenames = [z.filepath for z in self.selectedTags]
        urls = list(map(QUrl.fromLocalFile, list(map(decode_fn, filenames))))
        mimeData = QMimeData()
        mimeData.setUrls(urls)
        if event.modifiers() == Qt.KeyboardModifier.MetaModifier:
            mimeData.draggedRows = self.selectedRows[::]
        else:
            mimeData.draggedRows = None

        rows = self.selectedRows[::]
        files = self.selectedTags

        drag = QDrag(self)
        drag.setMimeData(mimeData)
        drag.setHotSpot(event.pos() - self.rect().topLeft())
        dropaction = drag.exec()
        if dropaction == Qt.DropAction.MoveAction:
            gone = [row for row, audio in zip(rows, files) if not os.path.exists(audio.filepath)]
            if gone:
                self._unload(gone)

    def mousePressEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.StartPosition = [event.pos().x(), event.pos().y()]
        self._loaded_file = None  # a click on the cell a load selected changes no selection
        QTableView.mousePressEvent(self, event)

    def fillTable(self, tags, append=False):
        """Clears the table and fills it with metadata in tags.

        tags are a list of audioinfo.Tag objects.
        If append is True then the tags are just appended.
        """
        self.selectedRows = []
        self.selectedColumns = []
        if append is None:
            self.model().reloadTags(tags)
        else:
            self.model().load(tags, append=append)

        QApplication.processEvents()
        if append or append is None:
            self.restoreSelection()
        else:
            self.selectCorner()
            self._loaded_file = self.model().taginfo[0].filepath if self.model().taginfo else None

        if self.autoresize:
            self.resizeColumnsToContents()
        if self.model().taginfo:
            self.viewfilled.emit(True)
        else:
            self.viewfilled.emit(False)

    def edit(self, index, trigger=QAbstractItemView.EditTrigger.AllEditTriggers, event=None):
        """Opens the editor as Qt does, which selects the cell's whole text.
        A Filename cell's editor then selects the name up to its extension
        (#293), so a typed name keeps the extension. An edit started by
        typing is left alone: Qt has already passed it the key, which
        replaced the selected text."""
        opened = QTableView.edit(self, index, trigger, event)
        if opened and self.model().headerdata[index.column()][1] == FILENAME:
            editor = self.indexWidget(index)
            if isinstance(editor, QLineEdit) and editor.selectedText() == editor.text():
                name = path.splitext(editor.text())[0]
                if name:
                    editor.setSelection(0, len(name))
        return opened

    def highlight(self, rows):
        self.model().setColors(rows)

    def invertSelection(self):
        model = self.model()
        topLeft = model.index(0, 0)
        bottomRight = model.index(model.rowCount() - 1, model.columnCount() - 1)

        selection = QItemSelection(topLeft, bottomRight)
        self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.Toggle)

    def selectionCommand(self, index, event=None):
        # Qt moves the current cell on Ctrl+Shift+Home/End without selecting
        # (Ctrl alone means "move, don't select"); select as Shift alone does.
        if (
            event is not None
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End)
            and event.modifiers() == Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            return QItemSelectionModel.SelectionFlag.SelectCurrent
        return QTableView.selectionCommand(self, index, event)

    def keyPressEvent(self, event):
        event.accept()
        # You might think that this is redundant since a delete
        # action is defined in contextMenuEvent, but if this isn't
        # done then the delegate is entered.

        has_modifier = event.modifiers() in [
            Qt.KeyboardModifier.ControlModifier,
            Qt.KeyboardModifier.ShiftModifier,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        ]
        if event.key() == Qt.Key.Key_Delete and self.selectedRows:
            self.trashSelected()
            return
        # This is so that an item isn't edited when the user's holding the shift or
        # control key.
        elif event.key() == Qt.Key.Key_Space and (has_modifier):
            trigger = self.editTriggers()
            self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            ret = QTableView.keyPressEvent(self, event)
            self.setEditTriggers(trigger)
            return ret
        return QTableView.keyPressEvent(self, event)

    def loadFiles(self, files=None, dirs=None, append=False, subfolders=None, filepath=None, post_process=None):
        assert files or dirs, 'Either files or dirs (or both) must be specified.'

        if subfolders is None:
            subfolders = self.subFolders

        if not files:
            files = []
        if not dirs:
            dirs = []
        elif isinstance(dirs, str):
            dirs = [dirs]

        dirs = list(map(encode_fn, dirs))

        files = not_in_dirs(files, dirs, subfolders)
        if append:
            files = not_in_dirs(files, self.dirs, subfolders)

        if subfolders:
            new_dirs = []
            for i, d in enumerate(dirs):
                if not [z for z in dirs if issubfolder(z, d, None)]:
                    new_dirs.append(d)

            dirs = new_dirs

        if append:
            self.saveSelection()
            if subfolders:
                # Remove all subfolders if the parent's already loaded.
                for d in self.dirs:
                    dirs = [z for z in dirs if z != d and not issubfolder(d, z, None)]
                toremove = set()
                for d in dirs:
                    toremove = toremove.union([z for z in self.dirs if issubfolder(d, z, None)])
                self.removeFolders(toremove, False)
            else:
                self.removeFolders([z for z in dirs if z in self.dirs], False)
            self.dirs.extend(dirs)
        elif append is not None:
            self.dirs = dirs

        if not files and not dirs:
            # All loaded already. The Filesystem dock waits for every load's
            # dirschanged.
            self.dirschanged.emit(self.dirs[::])
            return

        tags = []
        if len(dirs) == 1:
            reading_dir = translate('Defaults', 'Reading Directory: {}').format(dirs[0])
        elif dirs:
            reading_dir = translate('Defaults', 'Reading Directory: {} + others').format(dirs[0])
        else:
            reading_dir = translate('Defaults', 'Reading Dir')

        cancel_event = threading.Event()

        def load_dir():
            if files:
                filenames = files
            else:
                filenames = []
            for fname in getfiles(dirs, subfolders):
                if cancel_event.is_set():
                    break
                filenames.append(fname)
                yield reading_dir

            if cancel_event.is_set():
                return

            if self.filespec and self.filespec.strip():
                filenames = fnmatch(self.filespec, filenames)

            num_files = len(filenames)
            yield num_files

            if num_files <= 1:
                for fname in filenames:
                    if cancel_event.is_set():
                        break
                    tag = _load_tag(fname)
                    if tag is not None:
                        tags.append(tag)
                    yield None
            else:
                max_workers = min(16, max(4, (os.cpu_count() or 2) * 2))
                window_size = max_workers * 2

                executor = ThreadPoolExecutor(max_workers=max_workers)
                item_iter = iter(enumerate(filenames))
                pending = {}
                loaded_tags = [None] * num_files

                def _read_tag(filename):
                    if cancel_event.is_set():
                        return None
                    return _load_tag(filename)

                try:
                    for _ in range(min(window_size, num_files)):
                        idx, fname = next(item_iter)
                        pending[executor.submit(_read_tag, fname)] = idx

                    while pending and not cancel_event.is_set():
                        done, _ = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
                        for fut in done:
                            idx = pending.pop(fut)
                            try:
                                tag = fut.result()
                                if tag is not None:
                                    loaded_tags[idx] = tag
                            except Exception as e:
                                # gettag has caught what a file can raise: this is puddletag's own.
                                logging.warning(
                                    QT_TRANSLATE_NOOP('Messages', "Couldn't read %s, so it isn't loaded: %s"),
                                    filenames[idx],
                                    messages.reason(e),
                                    exc_info=e,
                                )

                            if not cancel_event.is_set():
                                try:
                                    next_idx, next_fname = next(item_iter)
                                    pending[executor.submit(_read_tag, next_fname)] = next_idx
                                except StopIteration:
                                    pass

                            yield None
                finally:
                    for fut in pending:
                        fut.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                    tags.extend([t for t in loaded_tags if t is not None])

        if post_process:
            s = progress(
                load_dir,
                translate('Defaults', 'Loading '),
                20,
                lambda: post_process(tags, append, filepath),
                on_cancel=cancel_event.set,
            )
        else:
            s = progress(
                load_dir,
                translate('Defaults', 'Loading '),
                20,
                lambda: self._loadFilesDone(tags, append, filepath),
                on_cancel=cancel_event.set,
            )
        s(self.parentWidget())

    def _loadFilesDone(self, tags, append, filepath):
        steps.record_loaded([(tag[EXTENSION], tag[DIRPATH]) for tag in tags])
        loaded_file = self._loaded_file
        self.fillTable(tags, append)
        if not filepath:
            self.dirschanged.emit(self.dirs[::])
        else:
            self.playlistchanged.emit(filepath)
            self.dirschanged.emit([])
        self.filesloaded.emit(True)
        if self._restore:
            self._loaded_file = loaded_file
            self.restoreSelection(self._restore)

        model = self.model()
        if model.rowCount():
            start_index = model.index(0, 0)
            end_index = model.index(model.rowCount() - 1, model.columnCount() - 1)
            model.dataChanged.emit(start_index, end_index)
        self.selectionChanged()

    def load_tags(self, tags):
        if has_typed_text():
            return
        self.fillTable(tags, False)
        self.dirs = []
        self.dirschanged.emit(self.dirs[::])
        self.filesloaded.emit(True)
        sortcolumn = self.horizontalHeader().sortIndicatorSection()
        QTableView.sortByColumn(self, sortcolumn, Qt.SortOrder.AscendingOrder)

    def loadSettings(self):
        (tags, fontsize, rowsize, self.filespec) = loadsettings()
        self.setHeaderTags(tags)
        if fontsize:
            self.fontSize = fontsize
        if rowsize > -1:
            self.verticalHeader().setDefaultSectionSize(rowsize)

        cparser = PuddleConfig()
        model = self.model()
        model.palette = self.palette()
        model.previewBackground = colours.saved(cparser, 'table', 'preview_color')
        model.selectionBackground = colours.saved(cparser, 'table', 'selected_color')

        sort_fields = cparser.get('table', 'sort_fields', [])
        reverse = cparser.get('table', 'sort_reverse', False, True)

        # print sort_fields, model.sortFields

        if sort_fields:
            model.sortByFields(sort_fields, reverse=reverse)
        else:
            h = self.horizontalHeader()
            model.sort(h.sortIndicatorSection(), h.sortIndicatorOrder())

    def moveDown(self, rows=None):
        if rows is None:
            rows = self.selectedRows[::]
        if not rows:
            return
        elif max(rows) >= self.rowCount() - 1:
            return

        taginfo = self.model().taginfo

        self.saveSelection()
        self._select = False

        for row in reversed(rows):
            if row >= self.rowCount() - 1:
                continue
            old = taginfo[row]
            new = taginfo[row + 1]
            taginfo[row + 1] = old
            taginfo[row] = new

        getindex = self.model().index
        self.model().dataChanged.emit(getindex(min(rows), 0), getindex(max(rows) + 1, self.columnCount() - 1))

        self.restoreSelection()
        self._select = True

    def moveUp(self, rows=None):
        if rows is None:
            rows = self.selectedRows[::]

        if not rows:
            return
        elif min(rows) <= 0:
            return

        taginfo = self.model().taginfo

        self.saveSelection()
        self._select = False

        for i, row in enumerate(rows):
            if row <= 0:
                continue
            old = taginfo[row]
            new = taginfo[row - 1]
            taginfo[row] = new
            taginfo[row - 1] = old

        getindex = self.model().index
        self.model().dataChanged.emit(getindex(min(rows) - 1, 0), getindex(max(rows), self.columnCount() - 1))

        self.restoreSelection()
        self._select = True

    def playFiles(self):
        """Play the selected files using the player specified in self.playcommand"""
        if not self.selectedRows:
            return
        if hasattr(self, 'playcommand'):
            li = list(map(encode_fn, self.playcommand))

            li.extend([z.filepath for z in self.selectedTags])

            try:
                Popen(li)
            except OSError as detail:
                if detail.errno != 2:
                    logging.error(
                        QT_TRANSLATE_NOOP(
                            'Messages',
                            "Couldn't play the selected files: %s. Does the music player you set, %s, exist?",
                        ),
                        detail.strerror,
                        ' '.join(self.playcommand),
                    )
                else:
                    logging.error(
                        QT_TRANSLATE_NOOP(
                            'Messages', "Couldn't play the selected files: the music player you set, %s, doesn't exist"
                        ),
                        ' '.join(self.playcommand),
                    )

    def previewMode(self, value):
        if not value:
            if has_previews(self.model().taginfo + self.model()._filtered, self):
                return False
        self.model().previewMode = value
        return value

    def reloadSelected(self, files=None):
        self._restore = self.saveSelection()

        if files is None:
            files = self.model().taginfo + self.model()._filtered

        taginfo = self.model().taginfo
        dirs = set([taginfo[i].dirpath for i in self.selectedRows])

        is_sub = lambda fn: [_f for _f in [issubfolder(z, fn) for z in dirs] if _f]

        sub_files = []
        for f in files:
            if f.dirpath in dirs or is_sub(f.dirpath):
                sub_files.append(f)

        msg = translate('Previews', 'There are unsaved changes pending. Do you want to discard and reload?')
        if has_typed_text(sub_files) or has_previews(sub_files, self, msg):
            return

        kept_dirs = self.dirs[::]
        self.loadFiles(
            None,
            dirs,
            False,
            self.subFolders,
            None,
            lambda t, a, f: self.__processReload(t, a, f, sub_files, kept_dirs),
        )

    def __processReload(self, tags, append, filepath, sub_files, kept_dirs):
        self.dirs = kept_dirs
        new_fns = set(z.filepath for z in tags)
        to_remove = set(z for z in sub_files if z.filepath not in new_fns)
        with self.model().reset_context():
            self.model().taginfo = [z for z in self.model().taginfo if z not in to_remove]
            self.model()._filtered = [z for z in self.model()._filtered if z not in to_remove]
            self.fillTable(tags, None)

        self.filesloaded.emit(True)
        if self._restore:
            self.restoreSelection(self._restore)

        self.selectionChanged()

    def reloadFiles(self, files=None):
        msg = translate('Previews', 'There are unsaved changes pending. Do you want to discard and reload?')
        if has_typed_text() or has_previews(self.model().taginfo + self.model()._filtered, self, msg):
            return

        self._restore = self.saveSelection()
        dirs = list(map(encode_fn, self.dirs))
        files = [z.filepath for z in self.model().taginfo if z.dirpath not in dirs]
        libfiles = [z for z in self.model().taginfo if '__library' in z]
        self.loadFiles(files, dirs, False, self.subFolders)
        self.model().load(libfiles, append=True)

    def rowTags(self, row):
        """Returns all the tags pertinent to the file at row."""
        return self.model().taginfo[row]

    def selectCurrentColumn(self):
        if self.selectedRows:
            col = self.currentIndex().column()
            model = self.model()
            topLeft = model.index(0, col)
            bottomRight = model.index(model.rowCount() - 1, col)

            selection = QItemSelection(topLeft, bottomRight)
            self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.Select)

    def selectCorner(self):
        topLeft = self.model().index(0, 0)
        selection = QItemSelection(topLeft, topLeft)
        self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.Select)
        self.setCurrentIndex(topLeft)

    def changeEvent(self, event):
        QTableView.changeEvent(self, event)
        if event.type() == QEvent.Type.PaletteChange and self.model() is not None:
            self.model().palette = self.palette()

    def setModel(self, model):
        QTableView.setModel(self, model)
        model.palette = self.palette()
        self.updateRow = model.setRowData
        model.modelReset.connect(self.selectionChanged)
        model.setDataError.connect(self.writeError)
        model.fileChanged.connect(self.selectionChanged)
        model.aboutToSort.connect(self.saveBeforeReset)
        model.sorted.connect(self.restoreSort)
        model.previewModeChanged.connect(self.previewModeChanged)
        model.dirsmoved.connect(self.dirsmoved)
        set_data = model.setData

        def modded_setData(index, value, role=Qt.ItemDataRole.EditRole):
            if len(self.selectedRows) == 1:
                return set_data(index, value, role)
            ret = set_data(index, value, role, True)

            if ret:
                self.onetomany.emit(ret[0])
            return False

        model.setData = modded_setData

    def currentRowSelection(self):
        """Returns a dictionary with the currently selected rows as keys.
        Each key contains a list with the selected columns of that row.

        {} is returned if nothing is selected."""
        cells = {}
        for rows, columns in self._selectedRanges():
            for row in rows:
                cells.setdefault(row, []).extend(columns)
        return cells

    def _selectedRanges(self):
        """Yields the rows and the columns of each range of selected cells,
        without the hidden ones: the cells selectedIndexes() gives, in its
        order. That makes an index of each cell and asks the model for its
        flags, which takes long for many rows."""
        shown = [column for column in range(self.columnCount()) if not self.isColumnHidden(column)]
        for cells in self.selectionModel().selection():
            columns = [column for column in shown if cells.left() <= column <= cells.right()]
            rows = range(cells.top(), cells.bottom() + 1)
            if self.verticalHeader().sectionsHidden():
                rows = [row for row in rows if not self.isRowHidden(row)]
            if columns and rows:
                yield rows, columns

    def _cells(self, columns_of):
        """The selection of these cells, {row: its columns}, in as few ranges
        as it takes: Qt looks through every range for each cell it draws, and
        compares each with each when the selection changes."""
        index = self.model().index
        selection = QItemSelection()
        for columns, rows in groupby(range(self.rowCount()), columns_of.get):
            rows = list(rows)
            runs = []
            for column in columns or ():
                if runs and column == runs[-1][1] + 1:
                    runs[-1][1] = column
                else:
                    runs.append([column, column])
            for left, right in runs:
                selection.select(index(rows[0], left), index(rows[-1], right))
        return selection

    @property
    def selectedTags(self):
        rowTags = self.rowTags
        return [rowTags(row) for row in self.selectedRows]

    @property
    def pickedTags(self):
        """The selected files, or none while only the cell a load selected
        by itself is."""
        return [] if self._loaded_file else self.selectedTags

    @property
    def selectedRows(self):
        return self._selectedRows

    @selectedRows.setter
    def selectedRows(self, val):
        self._selectedRows = val

    @property
    def selectedColumns(self):
        return self._selectedColumns

    @selectedColumns.setter
    def selectedColumns(self, val):
        self._selectedColumns = val

    def undo(self):
        """Undos the last action, reporting a file that can't be written
        as any write does."""
        yes_to_all = False

        def on_error(error, audio, last):
            nonlocal yes_to_all
            text = rename_error_msg(error, audio.filepath)
            if yes_to_all:
                messages.log_text(text)
                return True
            ret = errormsg(self.parentWidget(), text, 1 if last else 2)
            yes_to_all = bool(ret)
            return ret

        self.model().undo(on_error)

    def selectionChanged(self, selected=None, deselected=None):
        """Pretty important. This updates self.selectedRows, which is used
        everywhere.

        I've set selected an deselected as None, because I sometimes
        want self.selectedRows updated without hassle."""
        if selected is not None and deselected is not None:
            QTableView.selectionChanged(self, selected, deselected)
        model = self.model()

        selectedRows = set()
        selectedColumns = set()

        for rows, columns in self._selectedRanges():
            selectedRows.update(rows)
            selectedColumns.update(columns)
        self.selectedRows = sorted(selectedRows)
        self.selectedColumns = sorted(selectedColumns)
        cells = len(selectedRows) * len(selectedColumns)
        if cells > 1 or cells and self.selectedTags[0].filepath != self._loaded_file:
            self._loaded_file = None

        if self._select:
            self.itemSelectionChanged.emit()
            if self.selectedRows:
                self.filesselected.emit(True)
            else:
                self.filesselected.emit(False)
            model.highlight(self.selectedRows)
            self.tagselectionchanged.emit()

    def saveBeforeReset(self):
        self.setCursor(Qt.CursorShape.BusyCursor)
        self._savedSelection = self.saveSelection()

    def restoreSort(self):
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if self._savedSelection:
            self.restoreSelection(self._savedSelection)
            self._savedSelection = None
            return

    def saveSelection(self):
        taginfo = self.model().taginfo
        fields = [field for title, field in self.model().headerdata]
        filenames = {}
        for row, columns in self.currentRowSelection().items():
            # In the order they were clicked, each once: two columns can show the same field.
            filenames[taginfo[row].filepath] = list(dict.fromkeys(fields[c] for c in columns))
        self.__savedSelection = filenames
        return filenames

    def restoreSelection(self, data=None):
        if data is None:
            data = self.__savedSelection

        columns = dict((field[1], i) for i, field in enumerate(self.model().headerdata))
        cells = {}
        for row, fn in enumerate(z.filepath for z in self.model().taginfo):
            if fn in data:
                cells[row] = [columns[field] for field in data[fn] if field in columns]

        self.selectionModel().clear()
        self.selectionModel().select(self._cells(cells), QItemSelectionModel.SelectionFlag.SelectCurrent)
        self.model().highlight(self.selectedRows)

    def removeFolders(self, dirs, valid=True):
        if dirs:
            if self.subFolders and not valid:
                # Loaded subfolders aren't in self.dirs: find them in the rows.
                loaded = {tag.dirpath for tag in self.model().taginfo}
                dirs = set(dirs).union(z for z in loaded if any(issubfolder(d, z, None) for d in dirs))
            self.dirs = list(set(self.dirs).difference(dirs))
            self._select = False  # shown once, not for each row removed
            try:
                self.model().removeFolders(dirs, valid)
            finally:
                self._select = True
            self.selectionChanged()

    def columns(self):
        """The user's columns and a header holding their order and the
        hidden ones: those shown, or those a plugin's view replaced."""
        if self.user_columns is None:
            return self.model().headerdata, self.horizontalHeader()
        headerdata, state = self.user_columns
        header = QHeaderView(Qt.Orientation.Horizontal, self)
        header.setModel(QStandardItemModel(0, len(headerdata), header))
        header.restoreState(state)
        return headerdata, header

    def setHeaderTags(self, tags, hidden=None):
        self.user_columns = None
        self.saveSelection()
        old_column_sizes = {
            val[0]: self.horizontalHeader().sectionSize(idx)
            for idx, val in enumerate(self.model().headerdata)
            if self.horizontalHeader().sectionSize(idx) > 0
        }

        self.model().setHeader(tags)

        hd = TableHeader(Qt.Orientation.Horizontal, self)
        self.setHorizontalHeader(hd)
        if not self.autoresize:
            for idx, val in enumerate(self.model().headerdata):
                if val[0] in old_column_sizes:
                    hd.resizeSection(idx, old_column_sizes[val[0]])
        if hidden is not None:
            for c in hidden:
                hd.hideSection(c)

        self.restoreSelection()

    def setHorizontalHeader(self, header):
        header.setModel(self.model())
        QTableView.setHorizontalHeader(self, header)
        header.headerChanged.connect(self.setHeaderTags)
        header.saveSelection.connect(self.saveSelection)

    def writeError(self, text):
        """Shows a tooltip when an error occors.

        Actually, a tooltip is never shown, because the table
        is updated as soon as it tries to show it. So a setDataError
        signal is emitted with the text that can be used to show
        text in the status bar or something."""
        singleerror(self.parentWidget(), text)
        self.setDataError.emit(text)

    def saveSettings(self):
        cparser = PuddleConfig()
        cparser.set('table', 'fontsize', self.fontSize)
        rowsize = self.verticalHeader().defaultSectionSize()
        cparser.set('table', 'rowsize', rowsize)
        cparser.set('table', 'sort_fields', self.model().sortFields)
        cparser.set('table', 'sort_reverse', self.model().reverseSort)

    def nextDir(self, dirpaths, previous=False):
        taginfo = self.model().taginfo
        row = self.currentIndex().row()
        column = self.currentIndex().column()
        d = taginfo[row].dirpath
        step = -1 if previous else 1
        for offset in range(1, len(taginfo)):
            new_dir = taginfo[(row + step * offset) % len(taginfo)].dirpath
            if d != new_dir:
                break
        else:
            return

        return dict((row, column) for row in dirpaths[new_dir])

    def selectPrevDir(self):
        return self.selectDir(True)

    def selectRow(self, row):
        selection = QItemSelection()
        get_index = self.model().index
        columns = self.selectedColumns
        for column in columns:
            index = get_index(row, column)
            selection.merge(QItemSelection(index, index), QItemSelectionModel.SelectionFlag.Select)
        self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)

        self.scrollTo(get_index(row, min(columns)), QAbstractItemView.ScrollHint.EnsureVisible)

    def selectDir(self, previous=False):
        model = self.model()
        modelindex = model.index
        taginfo = model.taginfo

        selected = defaultdict(lambda: [])
        for row, columns in self.currentRowSelection().items():
            selected[taginfo[row].dirpath].append(columns[0])

        dirpaths = defaultdict(lambda: set())

        dirs_sorted = []

        for row, f in enumerate(taginfo):
            dirpaths[f.dirpath].add(row)
            dirs_sorted.append(f.dirpath)

        to_select = {}

        for d, columns in selected.items():
            if len(columns) == len(dirpaths[d]) and len(selected) == 1:
                to_select = self.nextDir(dirpaths, previous)
                if to_select:
                    self.selectionModel().clearSelection()
                    self.setCurrentIndex(modelindex(min(to_select), min(to_select.values())))
                else:
                    return
            else:
                for row in dirpaths[d]:
                    to_select[row] = columns[-1]

        cells = self._cells({row: [column] for row, column in to_select.items()})
        self.selectionModel().select(cells, QItemSelectionModel.SelectionFlag.Select)

    def showProperties(self):
        f = self.selectedTags[0]
        try:
            info = f.info
        except OSError as e:
            logging.error(
                QT_TRANSLATE_NOOP('Messages', "Couldn't read %s: %s"),
                f.filepath,
                messages.reason(e),
                exc_info=e,
                extra={'expected': messages.expected(e)},
            )
            return
        win = Properties(info, self.parentWidget())
        win.show()

    def setTestData(self, data):
        if hasattr(data, 'items'):
            self.model().setTestData(data)
        else:
            self.model().setTestData(self.selectedRows, data)

    def sortByColumn(self, column, order):
        """Guess"""
        QTableView.sortByColumn(self, column, order)
        self.restoreSelection()

    def wheelEvent(self, e):
        h = self.horizontalScrollBar()
        if not self.verticalScrollBar().isVisible() and h.isVisible():
            numsteps = e.angleDelta().y() // 5
            h.setValue(h.value() - numsteps)
            e.accept()
        else:
            QTableView.wheelEvent(self, e)
