"""Edits made in a dock and not saved: puddletag asks about them before other
files' values replace them, or before their files leave the table."""

import os

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import QApplication, QMenu, QMessageBox

from .. import confirmations, steps
from ..translations import translate


class UnsavedEdits:
    """For a dock that shows the selected files' values, to edit and save.

    The dock calls _initUnsaved when it's built, _hold before it shows other
    files' values and _settle after, receives 'filesloaded' with
    _forgetUnloaded, and has:

    _status: the shared status.
    _edited(): the edits shown and not saved, as ({file path: tags to
        write}, edits), or None.
    _putBack(edits): shows them again over the files' values.
    _refill(): shows the selected files' values.
    _addToLists(tags): adds what's new in tags to the user's lists.
    _question(count): the question's text, for count files."""

    # The files shown, and the fields of the cells selected.
    _shownFiles = ()
    _shownFields = ()
    # Edits of files no longer selected, as _current gives them, until
    # they're put back, saved or dropped.
    _held = None

    def _initUnsaved(self):
        self._askTimer = QTimer(self)
        self._askTimer.setSingleShot(True)
        self._askTimer.timeout.connect(self._askAfterSelection)

    def _current(self):
        """The edits shown and not saved, as (files, selected fields, tags,
        edits), or None."""
        edited = self._edited() if self._shownFiles else None
        return edited and (self._shownFiles, self._shownFields, *edited)

    def _hold(self, files=()):
        """Keeps the edits before files' values are shown instead."""
        self._held = self._current() or self._held
        self._shownFiles = files
        if files:
            headerdata = self._status['model'].headerdata
            self._shownFields = [headerdata[column][1] for column in self._status['selectedcolumns']]

    def unsaved(self):
        """The edits not saved, for the files in the table, as _current gives
        them; None if there are none."""
        unsaved = self._held or self._current()
        if unsaved is None:
            return None
        # By path: a folder added again has new objects for the same files.
        paths = {audio.filepath for audio in unsaved[0]}
        model = self._status['model']
        files = [audio for audio in model.taginfo + model._filtered if audio.filepath in paths]
        return (files, *unsaved[1:]) if files else None

    def _settle(self):
        """Puts the held edits back if their files are the selected ones. If
        they aren't, asks about them once the selection stops changing:
        sorting, the Filter and loading clear the selection and select the
        files again."""
        unsaved = self._held and self.unsaved()
        if not unsaved:
            return
        files, fields, tags, edits = unsaved
        if [audio.filepath for audio in files] != [audio.filepath for audio in self._shownFiles]:
            self._askTimer.start(0)
            return
        self._putBack(edits)
        self._forget()

    def _forget(self):
        self._held = None
        self._askTimer.stop()

    def _forgetUnloaded(self, *args):
        """Edits of files taken out of the table go with them."""
        if self._held and not self.unsaved():
            self._forget()

    def _askAfterSelection(self):
        if (
            QApplication.mouseButtons() != Qt.MouseButton.NoButton
            or QApplication.activeModalWidget()
            or isinstance(QApplication.activePopupWidget(), QMenu)
        ):
            # The question would stop a drag, or open behind a window or menu.
            self._askTimer.start(50)
            return
        unsaved = self.unsaved()
        if unsaved is None:
            return
        # Files the Filter hides can't be selected again.
        hidden = set(map(id, self._status['model']._filtered))
        answer = self._ask(unsaved, cancel=hidden.isdisjoint(map(id, unsaved[0])))
        if answer == QMessageBox.StandardButton.Cancel:
            self._goBack(unsaved)
        else:
            self._finish(unsaved, answer)

    def _goBack(self, unsaved):
        """Selects the edits' files, which puts the edits back."""
        files, fields, tags, edits = unsaved
        columns = [field for title, field in self._status['model'].headerdata]
        fields = set(columns).intersection(fields) or columns[:1]
        self._status['table'].restoreSelection({audio.filepath: fields for audio in files})

    def askToSave(self, leaving=None):
        """Asks whether to save the edits, before the files in leaving
        (every file by default) leave the table. Returns False if the caller
        should stop: the user cancelled, or a file couldn't be written."""
        unsaved = self.unsaved()
        if unsaved is None:
            return True
        if leaving is not None and set(map(id, leaving)).isdisjoint(map(id, unsaved[0])):
            return True
        answer = self._ask(unsaved)
        return answer != QMessageBox.StandardButton.Cancel and self._finish(unsaved, answer)

    def _ask(self, unsaved, cancel=True):
        """Save, Discard or Cancel, as the user answers. With the confirmation
        turned off the edits are dropped."""
        if not confirmations.should_show('unsaved_text'):
            return QMessageBox.StandardButton.Discard
        files = unsaved[0]
        # As Move to Trash's question: the names go after a line break.
        lines = [self._question(len(files)), ''] + [os.path.basename(audio.filepath) for audio in files[:5]]
        if len(files) > 5:
            lines.append(translate('Table', 'and %n more', None, len(files) - 5))
        buttons = QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
        if cancel:
            buttons |= QMessageBox.StandardButton.Cancel
        answer = QMessageBox.question(
            self._status['mainwin'], 'puddletag', '\n'.join(lines), buttons, QMessageBox.StandardButton.Save
        )
        steps.record(f'Answered "save the unsaved edits" ({type(self).__name__}): {answer.name}')
        return answer

    def _finish(self, unsaved, answer):
        """Saves the edits or drops them. Returns False if a file couldn't be
        written."""
        files, fields, tags, edits = unsaved
        if self._held is None:
            # What's shown isn't to be held when the files are shown again.
            self._shownFiles = ()
        self._forget()
        if answer == QMessageBox.StandardButton.Discard:
            self._refill()
            return True
        tags = [tags[audio.filepath] for audio in files]
        self._addToLists(tags[0])
        return self._status['mainwin'].writeToFiles(files, tags)
