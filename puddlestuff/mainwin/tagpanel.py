import os

from PyQt6 import sip
from PyQt6.QtCore import Qt, pyqtRemoveInputHook, pyqtSignal
from PyQt6.QtGui import QBrush
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QCompleter,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..audioinfo import INFOTAGS
from ..colours import derived, readable_text
from ..puddleobjects import ListButtons, PuddleConfig

pyqtRemoveInputHook()
from functools import partial

from ..constants import BLANK, CONFIGDIR, KEEP, LEFTDOCK, SELECTIONCHANGED, SEPARATOR
from ..puddlesettings import SettingsError
from ..translations import translate
from .unsaved import UnsavedEdits


def loadsettings():
    settings = PuddleConfig()
    settings.filename = os.path.join(CONFIGDIR, 'tagpanel')
    numrows = settings.get('panel', 'numrows', -1, True)
    if numrows > -1:
        d = {}
        for row in range(numrows):
            section = str(row)
            tags = settings.get(section, 'tags', [''])
            titles = settings.get(section, 'titles', [''])
            d[row] = list(zip(titles, tags))
    else:
        # No letter here is also a menu's: Qt would alternate between the two.
        titles = [
            translate('Tag Panel', 'Art&ist'),
            translate('Tag Panel', 'Tit&le'),
            translate('Tag Panel', 'Al&bum'),
            translate('Tag Panel', 'T&rack'),
            translate('Tag Panel', '&Year'),
            translate('Tag Panel', 'Ge&nre'),
            translate('Tag Panel', 'C&omment'),
        ]
        tags = ['artist', 'title', 'album', 'track', 'year', 'genre', 'comment']
        newtags = list(zip(titles, tags))
        d = {
            0: [newtags[0]],
            1: [newtags[1]],
            2: [newtags[2]],
            3: [newtags[3], newtags[4], newtags[5]],
            4: [newtags[6]],
        }
    return d


def savesettings(d):
    settings = PuddleConfig()
    settings.filename = os.path.join(settings.savedir, 'tagpanel')
    settings.set('panel', 'numrows', str(len(d)))
    for row, rowtags in d.items():
        settings.set(str(row), 'tags', [z[1] for z in rowtags])
        settings.set(str(row), 'titles', [z[0] for z in rowtags])


class Combo(QComboBox):
    """A field that takes the mouse wheel only once it has been clicked, so
    that rolling the wheel over it can't change its value unintentionally."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The default, WheelFocus, would let the wheel give it the focus.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class FrameCombo(UnsavedEdits, QGroupBox):
    """A group box with combos that allow to edit
    tags individually if so inclined.

    tags should be a list with the tags
    that each combo box should hold specified
    in the form [(Display Value, internal tag)]
    .e.g [("Artist","artist"), ("Track Number", "track")]

    Individual comboboxes can be accessed by using FrameCombo.combos
    which is a dictionary key = tag, value = respective combobox.
    """

    onetomany = pyqtSignal(dict, name='onetomany')
    onetomanypreview = pyqtSignal(dict, name='onetomanypreview')
    manypreview = pyqtSignal(list, name='manypreview')
    showcovers = pyqtSignal(object, name='showcovers')
    scrollable = True

    def __init__(self, tags=None, parent=None, status=None):
        self.settingsdialog = SettingsWin
        QGroupBox.__init__(self, parent)
        self.emits = ['onetomany', 'onetomanypreview', 'manypreview', 'showcovers']
        self.receives = [
            ('filesloaded', self._forgetUnloaded),
            (SELECTIONCHANGED, self.fillCombos),
            ('previewModeChanged', self._previewModeChanged),
        ]
        self.combos = {}
        self.labels = {}
        self._hboxes = []
        self._status = status
        self._originalValues = {}
        self.__indexFuncs = []
        self._audios = []
        self._initUnsaved()

    def _previewModeChanged(self, on):
        if on:
            self._enablePreview()
            # Text typed before becomes a preview, as what's typed from now on;
            # so do the covers changed before.
            if self._typed():
                self.save()
        else:
            self._disablePreview()

    def _disablePreview(self):
        self.__disconnectIndexChanged()
        self.__indexFuncs = []
        for field, combo in self.combos.items():
            edit = QLineEdit()
            combo.setLineEdit(edit)
            completer = combo.completer()
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
            completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)

    def _enablePreview(self):
        self.__disconnectIndexChanged()
        self.__indexFuncs = []
        for field, combo in self.combos.items():
            func = partial(self._emitChange, field)
            edit = QLineEdit()
            combo.setLineEdit(edit)
            completer = combo.completer()
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
            completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
            edit.textEdited.connect(func)
            combo.currentIndexChanged.connect(func)
            self.__indexFuncs.append((combo, func))
            edit.editingFinished.connect(self.save)

    def __disconnectIndexChanged(self):
        for combo, func in self.__indexFuncs:
            try:
                combo.currentIndexChanged.disconnect(func)
            except RuntimeError, TypeError:
                # The combo was rebuilt since.
                pass

    def _emitChange(self, field, text):
        if type(text) is int:
            text = self.combos[field].itemText(text)
        else:
            text = str(text)

        if text == BLANK:
            text = ''
        elif text == KEEP:
            if self._audios:
                self.manypreview.emit([{field: a.get(field, '')} for a in self._audios])
            return
        self.onetomanypreview.emit({field: text})

    def fillCombos(self, *args):
        audios = self._status['selectedfiles']
        self._hold(audios)
        # Only now, or Artwork's change would be gone before it's kept.
        self.showcovers.emit(None)
        combos = self.combos
        # The files' own values, which <keep> puts back in Preview Mode.
        self._audios = [{field: audio.get(field, '') for field in combos} for audio in audios]

        [combo.blockSignals(True) for combo in combos.values()]
        if not audios:
            for combo in combos.values():
                combo.clear()
                combo.setEnabled(False)
            [combo.blockSignals(False) for combo in combos.values()]
            self._settle()
            return

        self.initCombos(True)
        tags = dict((tag, set()) for tag in combos)
        for audio in self._audios:
            for field, value in audio.items():
                if isinstance(value, (float, int)):
                    value = str(value)  # __frequency_num
                tags[field].add(value if isinstance(value, str) else SEPARATOR.join(value))

        for field, values in tags.items():
            combo = combos[field]
            combo.addItems(sorted(values))
            if len(values) == 1:
                combo.setCurrentIndex(2)
            else:
                combo.setCurrentIndex(0)

        if 'genre' in tags and len(tags['genre']) == 1:
            combo = combos['genre']
            values = sorted(tags['genre'])
            index = combo.findText(values[0])
            if index > -1:
                combo.setCurrentIndex(index)
        elif 'genre' in tags:
            combos['genre'].setCurrentIndex(0)

        self._originalValues = dict([(field, str(combo.currentText())) for field, combo in self.combos.items()])
        self._settle()
        [combo.blockSignals(False) for combo in combos.values()]

    def _edits(self):
        """What the fields were changed to: {field: value} as Save writes it
        (nothing for a <keep>) and {field: text}."""
        tags = {}
        texts = {}
        for field, combo in self.combos.items():
            curtext = str(combo.currentText())
            if self._originalValues[field] == curtext:
                continue
            texts[field] = curtext
            if curtext == BLANK:
                tags[field] = []
            elif curtext == KEEP:
                continue
            else:
                if field in INFOTAGS:
                    tags[field] = curtext
                else:
                    tags[field] = curtext.split(SEPARATOR)

        return tags, texts

    def _addCovers(self, tags, texts):
        """Adds the Artwork window's covers, if they were changed."""
        images = self._status['editedimages']
        # Covers being saved aren't to be kept: the window is filled after.
        if images is not None and images != self._originalValues.get('__image'):
            tags['__image'] = texts['__image'] = images

    def _addToLists(self, tags):
        genres = self._status['genres']
        for genre in tags.get('genre', []):
            if genre and genre not in genres:
                genres.append(genre)

    def save(self):
        """Writes the tags of the selected files to the values in self.combogroup.combos."""
        if not self._audios:
            return
        tags, texts = self._edits()
        self._addCovers(tags, texts)
        if not tags:
            return

        self._originalValues.update(texts)
        self.onetomany.emit(tags)
        self._addToLists(tags)

    def _typed(self, text=True):
        """What was changed and not saved, as (tags, texts), or None: the text
        typed in the fields, unless text is False, and the Artwork window's
        covers."""
        if not self._shownFiles:
            return None
        tags, texts = self._edits() if text else ({}, {})
        # <blank> in a field that none of the files has changes nothing.
        if not any(value or self._originalValues[field] for field, value in tags.items()):
            tags, texts = {}, {}
        self._addCovers(tags, texts)
        return (tags, texts) if tags else None

    def _edited(self):
        # In Preview Mode the text is a preview already; covers aren't until
        # they're saved.
        typed = self._typed(text=not self._status['previewmode'])
        if typed is None:
            return None
        tags, texts = typed
        return {audio.filepath: tags.copy() for audio in self._shownFiles}, texts

    def _putBack(self, texts):
        for field, text in texts.items():
            if field in self.combos:
                self.combos[field].setEditText(text)
        if '__image' in texts:
            self.showcovers.emit(texts['__image'])

    def _refill(self):
        self.fillCombos()

    def _goBack(self, unsaved):
        super()._goBack(unsaved)
        field = next(iter(unsaved[-1]))
        if field in self.combos:
            self.combos[field].setFocus()

    def _question(self, count):
        edits = self.unsaved()[-1]
        if '__image' not in edits:
            if count == 1:
                return translate('Tag Panel', 'Save the text typed in the Tag Panel to this file?')
            return translate('Tag Panel', 'Save the text typed in the Tag Panel to %n files?', None, count)
        if len(edits) == 1:
            if count == 1:
                return translate('Tag Panel', 'Save the changes made in the Artwork window to this file?')
            return translate('Tag Panel', 'Save the changes made in the Artwork window to %n files?', None, count)
        if count == 1:
            return translate(
                'Tag Panel',
                'Save the text typed in the Tag Panel and the changes made in the Artwork window to this file?',
            )
        return translate(
            'Tag Panel',
            'Save the text typed in the Tag Panel and the changes made in the Artwork window to %n files?',
            None,
            count,
        )

    def setCombos(self, rowtags):
        """Creates a vertical column of comboboxes.
        tags are tags is usual in the (tag, backgroundvalue) case[should be enumerable].
        rows are a dictionary with each key being a list of the indexes of tags that should
        be on one row.

        E.g Say you wanted to have the artist, album, title, and comments on
        separate rows. But then you want year, genre and track on one row. With that
        row being before the comments row. You'd do something like...

        >>>tags = [('Artist', 'artist'), ('Title', 'title'), ('Album', 'album'),
        ...        ('Track', 'track'), ("Comments",'comment'), ('Genre', 'genre'), ('Year', 'date')]
        >>>rows = {0:[0], 1:[1], 2:[2], 3[3,4,6],4:[5]
        >>>f = FrameCombo()
        >>>f.setCombo(tags, rows)"""
        # pdb.set_trace()
        self._hold()

        if self.combos:
            vbox = self.layout()
            for box, control in self._hboxes:
                box.removeWidget(control)
                sip.delete(control)
                if not box.count():
                    vbox.removeItem(box)
                    sip.delete(box)
        else:
            vbox = QVBoxLayout()
            vbox.setContentsMargins(0, 0, 0, 0)
        self.combos = {}
        self.labels = {}
        self._hboxes = []

        for row, tags in sorted(rowtags.items()):
            labelbox = QHBoxLayout()
            labelbox.setContentsMargins(6, 1, 1, 1)
            widgetbox = QHBoxLayout()
            widgetbox.setContentsMargins(0, 0, 0, 0)
            for tag in tags:
                tagval = tag[1]
                self.labels[tagval] = QLabel(tag[0])
                self.combos[tagval] = Combo(self)
                self.combos[tagval].setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                self.combos[tagval].setEditable(True)
                self.combos[tagval].completer().setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
                self.combos[tagval].completer().setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
                self.labels[tagval].setBuddy(self.combos[tagval])
                labelbox.addWidget(self.labels[tagval])
                widgetbox.addWidget(self.combos[tagval])
                self._hboxes.append((labelbox, self.labels[tagval]))
                self._hboxes.append((widgetbox, self.combos[tagval]))
            vbox.addLayout(labelbox)
            vbox.addLayout(widgetbox)

        self.setLayout(vbox)
        QApplication.processEvents()
        self.setMaximumHeight(self.sizeHint().height())
        if self._status['previewmode']:
            # New fields, as Preferences' OK makes: they save previews too.
            self._enablePreview()

    def initCombos(self, enable=False):
        """Clears the comboboxes and adds two items, <keep> and <blank>.
        If <keep> is selected and the tags in the combos are saved,
        then they remain unchanged. If <blank> is selected, then the tag is removed"""
        for combo in self.combos.values():
            combo.clear()
            combo.setEnabled(enable)
            combo.addItems([KEEP, BLANK])

        if 'genre' in self.combos:
            self.combos['genre'].addItems(self._status['genres'])

    def loadSettings(self):
        self.setCombos(loadsettings())


class PuddleTable(QTableWidget):
    def __init__(self, columns=None, defaultvals=None, parent=None):
        QTableWidget.__init__(self, parent)
        self._default = defaultvals
        self.verticalHeader().hide()
        if columns:
            self.setColumnCount(len(columns))
            self.setHorizontalHeaderLabels(columns)
            self.horizontalHeader().setStretchLastSection(True)

    def add(self, texts=None):
        row = self.rowCount()
        item = self.horizontalHeaderItem
        if self._default and (not texts):
            texts = self._default
        elif not texts:
            texts = [item(z).text() for z in range(self.columnCount())]
        self.insertRow(row)
        for column, v in enumerate(texts):
            self.setItem(row, column, QTableWidgetItem(v))

    def remove(self):
        rows = self.selectedRows()
        if not rows:
            return
        for i in range(len(rows)):
            self.removeRow(rows[i])
            rows = [z - 1 for z in rows]
        self.itemSelectionChanged.emit()

    def moveUp(self):
        row = self.currentRow()
        if row <= 0:
            return
        previtems = self.texts(row - 1)
        newitems = self.texts(row)
        self.setRowTexts(row, previtems)
        self.setRowTexts(row - 1, newitems)
        curitem = self.item(row - 1, self.currentItem().column())
        self.setCurrentItem(curitem)

    def moveDown(self):
        row = self.currentRow()
        if row >= self.rowCount() - 1:
            return
        previtems = self.texts(row + 1)
        newitems = self.texts(row)
        self.setRowTexts(row, previtems)
        self.setRowTexts(row + 1, newitems)
        curitem = self.item(row + 1, self.currentItem().column())
        self.setCurrentItem(curitem)

    @property
    def rows(self):
        return range(self.rowCount())

    def setRowTexts(self, row, texts):
        item = self.item
        for column, text in zip(list(range(self.columnCount())), texts):
            item(row, column).setText(text)

    def texts(self, row):
        item = self.item
        return [str(item(row, z).text()) for z in range(self.columnCount())]

    def items(self, row):
        item = self.item
        return [item(row, z) for z in range(self.columnCount())]

    def text(self, row, column):
        return str(self.item(row, column).text())

    def selectedRows(self):
        return sorted(set(i.row() for i in self.selectedIndexes()))


TABLEWIDGETBG = QTableWidgetItem().background()

TITLE = translate('Defaults', 'Title')
FIELD = translate('Defaults', 'Field')
ROW = translate('Tag Panel Settings', 'Row')


class SettingsWin(QWidget):
    def __init__(self, parent=None, status=None):
        QWidget.__init__(self, parent)
        self.title = translate('Settings', 'Tag Panel')
        self._table = PuddleTable([TITLE, FIELD, ROW], [TITLE, FIELD, '0'], self)
        self._buttons = ListButtons()
        self._buttons.connectToWidget(
            self._table,
            add=self.add,
            edit=self.edit,
            moveup=self._table.moveUp,
            movedown=self._table.moveDown,
            duplicate=self.duplicate,
        )

        hbox = QHBoxLayout()
        hbox.addWidget(self._table, 1)
        hbox.addLayout(self._buttons, 0)
        self.setLayout(hbox)

        self._table.cellChanged.connect(self._checkItem)
        self._table.itemSelectionChanged.connect(self._enableButtons)
        self.fill()

    def add(self, texts=None):
        table = self._table
        if not texts:
            text = table.text
            rows = []
            for row in table.rows:
                try:
                    rows.append(int(text(row, 2)))
                except TypeError, ValueError:
                    pass
            row = str(max(rows) + 1) if rows else '1'
            table.add([TITLE, FIELD.lower(), row])
        else:
            table.add(texts)
        item = table.item(table.rowCount() - 1, 0)
        table.setCurrentItem(item)
        table.editItem(item)

    def fill(self):
        d = loadsettings()
        self._old = d
        for row in d:
            for z in d[row]:
                self._table.add(z + (str(row),))

    def validateSettings(self, control=None):
        for row in self._table.rows:
            try:
                int(self._table.texts(row)[2])
            except ValueError:
                raise SettingsError(translate('Tag Panel Settings', 'All row numbers must be integers.')) from None

    def applySettings(self, control=None):
        self.validateSettings(control)
        texts = self._table.texts
        d = {}
        for row in self._table.rows:
            l = texts(row)
            l[2] = int(l[2])
            try:
                d[l[2]].append(tuple(l[:-1]))
            except KeyError:
                d[l[2]] = [tuple(l[:-1])]
        d = dict([(i, d[v]) for i, v in enumerate(sorted(d))])  # consecutive rows
        if self._old == d:
            return
        savesettings(d)
        control.setCombos(d)
        control.fillCombos()

    def edit(self):
        self._table.editItem(self._table.currentItem())

    def _checkItem(self, row, column):
        table = self._table
        if column == 2:
            try:
                int(table.text(row, column))
                table.item(row, column).setBackground(TABLEWIDGETBG)
                table.item(row, column).setForeground(QBrush())
            except ValueError:
                i = table.item(row, column)
                red = derived('error', table.palette())
                i.setBackground(QBrush(red))
                text = readable_text(red, table.palette())
                i.setForeground(QBrush() if text is None else QBrush(text))

    def _enableButtons(self):
        table = self._table
        if table.rowCount() <= 0:
            self._buttons.editButton.setEnabled(False)
            self._buttons.duplicateButton.setEnabled(False)
            self._buttons.removeButton.setEnabled(False)
        elif self._table.selectedRows():
            self._buttons.editButton.setEnabled(True)
            self._buttons.duplicateButton.setEnabled(True)
            self._buttons.removeButton.setEnabled(True)

    def duplicate(self):
        table = self._table
        row = table.currentRow()
        if row < 0:
            return
        self.add(table.texts(row))


control = ('Tag Panel', FrameCombo, LEFTDOCK, True)
