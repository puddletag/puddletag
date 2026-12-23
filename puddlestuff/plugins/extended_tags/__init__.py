from PyQt6.QtCore import QEvent, QT_TRANSLATE_NOOP, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence

from ...audioinfo import commontags
from ...constants import (LEFTDOCK, SELECTIONCHANGED,
                          KEEP)
from ...helperwin import BOLD, EDIT, UNCHANGED, ExTags
from ... import puddletag
from ...puddleobjects import (settaglist)
from ...translations import translate


class ExTagsPlugin(ExTags):
    onetomany = pyqtSignal(dict, name='onetomany')

    def __init__(self, parent=None, row=None, files=None, status=False):
        self._status = status

        def set_pmode(v): self.previewMode = v

        self.receives = [
            (SELECTIONCHANGED, self.loadFiles),
            ('previewModeChanged', set_pmode)]
        self.emits = ['onetomany']

        super(ExTagsPlugin, self).__init__(parent, row, files, status, False)
        self.setMinimumSize(50, 50)

        self.okcancel.okButton.hide()
        self.okcancel.cancelButton.hide()

        # Delete elsewhere is Move to Trash's.
        self.listbuttons.removeButton.setShortcut(QKeySequence())
        self.table.installEventFilter(self)

        self.previewMode = False
        self.canceled = False
        self.filechanged = False

        if files:
            self.loadFiles(files)

        action = QAction(translate('Menus', 'Save Extended'), self)
        action.setObjectName('Save Extended')
        action.triggered.connect(self.save)
        action.setShortcut('Ctrl+Shift+S')

        def sep():
            k = QAction(self)
            k.setSeparator(True)
            return k

        puddletag.add_shortcuts(QT_TRANSLATE_NOOP('Menus', '&Plugins'), [sep(), action, sep()])

    def eventFilter(self, obj, event):
        if (obj is self.table and event.type() in (
                QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride)
                and event.key() == Qt.Key.Key_Delete):
            # Taking the override keeps Move to Trash's Del from competing.
            event.accept()
            if event.type() == QEvent.Type.KeyPress:
                self.listbuttons.removeButton.click()
            return True
        return super().eventFilter(obj, event)

    def reject(self):
        """Esc would hide what the dock holds, for the rest of the session."""

    def loadFiles(self, audios=None):
        if audios is None:
            audios = self._status['selectedfiles']

        if not audios:
            self.table.clearContents()
            self.table.setRowCount(0)
            self.listbuttons.setEnabled(False)
            return

        self.listbuttons.setEnabled(True)

        self.filechanged = False
        self.table.clearContents()
        self.table.setRowCount(0)

        common, numvalues, imagetags = commontags(audios)
        if '__image' in common:
            del (common['__image'])
        previews = set(audios[0].preview)
        italics = set(audios[0].equal_fields())
        for audio in audios[1:]:
            previews = previews.intersection(audio.preview)
            italics = italics.intersection(audio.equal_fields())
        row = 0
        for field, values in common.items():
            if field in previews and field not in italics:
                preview = BOLD
            else:
                preview = UNCHANGED
            if numvalues[field] != len(audios):
                self._settag(row, field, KEEP)
                row += 1
            else:
                if isinstance(values, str):
                    self._settag(row, field, values, None, preview)
                    row += 1
                else:
                    for v in values:
                        self._settag(row, field, v, None, preview)
                        row += 1
        self._checkListBox()

    def keep_renames(self):
        ret = super().keep_renames()
        # Adding Mood spells a mood row Mood too. The window notes it for its
        # <keep> rows, which are lists; the dock's are text.
        for row in range(self.table.rowCount()):
            field, value = self.table.item(row, 0), self.table.item(row, 1)
            if field.status == EDIT and value.text() == KEEP and field.text() != field._original[0]:
                ret[field.text()] = field._original[0]
        return ret

    def _fileTags(self, audio, tags, renames):
        """A field renamed while it showed <keep> has a different value in
        each file, which it keeps under the new name."""
        tags = tags.copy()
        for new, old in renames.items():
            tags[new] = list(audio.get(old, [])) + tags.get(new, [])
        return tags

    def save(self):
        if not self.filechanged:
            return
        tags = self.listtotag()
        newtags = [z for z in tags if z not in self.get_fieldlist]
        if newtags and newtags != ['__image']:
            settaglist(newtags + self.get_fieldlist)
        renames = self.keep_renames()
        if renames:
            self._status['mainwin'].writeTags(self._fileTags(audio, tags, renames)
                                              for audio in self._status['selectedfiles'])
        else:
            self.onetomany.emit(tags)


dialogs = [(QT_TRANSLATE_NOOP('Dialogs', 'Extended Tags'), ExTagsPlugin, LEFTDOCK, False), ]
