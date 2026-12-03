"""The Messages window and the status bar's button: what puddletag told the
user since it started (Help > Messages).

The window opens by itself at the end of start-up for a message, and
later for a warning or an error; it doesn't take
the keyboard from the window the user is typing in.
"""
import logging
import time

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QPlainTextEdit,
                             QPushButton, QStyle, QToolButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout)

from . import messages
from .puddleobjects import winsettings
from .translations import translate

# After start-up, a message at this level or above opens the window.
OPENS_AT = logging.WARNING

LEVEL = Qt.ItemDataRole.UserRole
MESSAGE = Qt.ItemDataRole.UserRole + 1

ICONS = {
    messages.NOTICE: QStyle.StandardPixmap.SP_MessageBoxInformation,
    logging.WARNING: QStyle.StandardPixmap.SP_MessageBoxWarning,
    logging.ERROR: QStyle.StandardPixmap.SP_MessageBoxCritical,
    logging.CRITICAL: QStyle.StandardPixmap.SP_MessageBoxCritical,
}


class MessagesWindow(QDialog):
    unreadChanged = pyqtSignal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(translate('Messages Window', 'Messages'))
        self.starting = True
        self._main = parent
        self._unread = 0
        # The newest message of the session when start-up ended: the ones up
        # to it were counted by start_finished, whenever they arrive here.
        self._seen = -1

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setHeaderLabels([translate('Messages Window', 'Time'),
                                   translate('Messages Window', 'Message')])
        self.tree.currentItemChanged.connect(self._show_details)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)

        self.debug_toggle = QCheckBox(translate('Messages Window', 'Show &debug messages'))
        self.debug_toggle.toggled.connect(lambda checked: self._rebuild(self._current()))

        self.close_button = QPushButton(translate('Messages Window', '&Close'))
        self.close_button.clicked.connect(self.close)

        buttons = QHBoxLayout()
        buttons.addWidget(self.debug_toggle)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tree, 3)
        layout.addWidget(self.details, 1)
        layout.addLayout(buttons)

        self.resize(720, 480)
        winsettings('messages', self)
        # Queued: a message logged by a worker thread, or inside the code
        # that failed, reaches the window from the event loop.
        messages.session.signals.added.connect(self._added, Qt.ConnectionType.QueuedConnection)

    def unread(self):
        return self._unread

    def show_messages(self):
        """Help > Messages and the status bar's button."""
        self._rebuild()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.show()
        self.raise_()
        self.activateWindow()
        self.tree.scrollToBottom()
        self._set_unread(0)

    def start_finished(self):
        """The end of start-up: opens the window when a message came, or
        counts them."""
        self.starting = False
        everything = messages.session.messages(logging.DEBUG)
        self._seen = everything[-1].index if everything else -1
        start = [m for m in everything if m.levelno >= messages.NOTICE and not m.shown]
        if start and self._main.isVisible():
            self._open_quietly(start[-1])
        else:
            self._set_unread(len(start))

    def _added(self, message):
        if self.starting or message.index <= self._seen:
            return
        if self.isVisible():
            self._append(message)
        elif message.levelno < messages.NOTICE or message.shown:
            return
        elif message.levelno >= OPENS_AT and self._main.isVisible():
            self._open_quietly(message)
        else:
            self._set_unread(self._unread + 1)

    def _open_quietly(self, selected):
        """Shows the window and gives the keyboard back to the window that
        had it."""
        previous = QApplication.activeWindow() or self._main
        self._rebuild(selected)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        previous.activateWindow()
        self._set_unread(0)

    def _set_unread(self, count):
        if count != self._unread:
            self._unread = count
            self.unreadChanged.emit(count)

    def _current(self):
        item = self.tree.currentItem()
        return item.data(0, MESSAGE) if item else None

    def _shows(self, message):
        return message.levelno >= logging.INFO or self.debug_toggle.isChecked()

    def _rebuild(self, selected=None):
        level = logging.DEBUG if self.debug_toggle.isChecked() else logging.INFO
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        wanted = None
        for message in messages.session.messages(level):
            item = self._item(message)
            if selected is not None and message.index == selected.index:
                wanted = item
        self.tree.setUpdatesEnabled(True)
        if wanted is not None:
            self.tree.setCurrentItem(wanted)
            self.tree.scrollToItem(wanted)
        else:
            self.details.clear()

    def _item(self, message):
        item = QTreeWidgetItem(self.tree)
        item.setText(0, time.strftime('%H:%M:%S', time.localtime(message.created)))
        item.setData(0, LEVEL, message.levelno)
        item.setData(0, MESSAGE, message)
        item.setText(1, message.text())
        pixmap = ICONS.get(message.levelno)
        if pixmap is not None:
            item.setIcon(0, self.style().standardIcon(pixmap))
        return item

    def _append(self, message):
        if not self._shows(message):
            return
        item = self._item(message)
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    def _show_details(self, item, previous=None):
        self.details.setPlainText(item.data(0, MESSAGE).details() if item else '')


class MessagesButton(QToolButton):
    """The status bar's button: the notebook icon, and beside it the number
    of messages that came while the window was closed."""

    def __init__(self, window):
        super().__init__()
        self._window = window
        self.setIcon(QIcon('icons:messages.svg'))
        self.setIconSize(QSize(16, 16))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clicked.connect(window.show_messages)
        window.unreadChanged.connect(self._update)
        self._update(window.unread())

    def _update(self, unread):
        if unread:
            self.setText(str(unread))
            self.setToolTip(translate('Messages Window', 'Messages ({} unread)').format(unread))
        else:
            self.setText('')
            self.setToolTip(translate('Messages Window', 'Messages'))
