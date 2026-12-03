"""The Messages window and the status bar's button: what puddletag told the
user since it started (Help > Messages).

The window opens by itself at the end of start-up for a notice or above, and
later for a warning or an error; it doesn't take the keyboard from the window
the user is typing in. The button counts every message at information level
or above that came while the window was closed.
"""
import html
import logging
import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPainter
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QMenu,
                             QPlainTextEdit, QPushButton, QStyle, QToolButton, QToolTip, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout)

from . import messages
from .puddleobjects import winsettings
from .translations import translate

# After start-up, a message at this level or above opens the window.
OPENS_AT = logging.WARNING

# How long (ms) an opening waits for the activation it gives back.
GIVE_BACK_FOR = 1000

LEVEL = Qt.ItemDataRole.UserRole
MESSAGE = Qt.ItemDataRole.UserRole + 1

ICONS = {
    logging.INFO: QStyle.StandardPixmap.SP_MessageBoxInformation,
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
        self._level = None
        # The newest message of the session when start-up ended: the ones up
        # to it were counted by start_finished, whenever they arrive here.
        self._seen = -1
        self._giving_back = False
        self._last_active = None
        QGuiApplication.instance().focusWindowChanged.connect(self._focus_changed)

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setHeaderLabels([translate('Messages Window', 'Time'),
                                   translate('Messages Window', 'Message'), ''])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.currentItemChanged.connect(self._show_details)
        self.tree.viewport().installEventFilter(self)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.copy_action = QAction(translate('Messages Window', '&Copy'), self.tree)
        self.copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        self.copy_action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.copy_action.triggered.connect(lambda: self._copy(False))
        self.tree.addAction(self.copy_action)
        self.copy_details_action = QAction(translate('Messages Window', 'Copy with &Details'), self.tree)
        self.copy_details_action.triggered.connect(lambda: self._copy(True))

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.hide()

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

    def eventFilter(self, obj, event):
        """A tooltip with the whole text over a message that doesn't fit its
        column. Rich text, so that a long one wraps."""
        if obj is self.tree.viewport() and event.type() == QEvent.Type.ToolTip:
            item = self.tree.itemAt(event.pos())
            if item is not None and self.tree.columnAt(event.pos().x()) == 1:
                text = item.text(1)
                tree = self.tree
                # The cell's margin on each side of the text.
                margin = 2 * (tree.style().pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, tree) + 1)
                if tree.fontMetrics().horizontalAdvance(text) + margin > tree.columnWidth(1):
                    QToolTip.showText(event.globalPos(), '<p>' + html.escape(text) + '</p>', tree.viewport())
                    return True
            QToolTip.hideText()
            return True
        return super().eventFilter(obj, event)

    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        self.copy_details_action.setEnabled(bool(item.data(0, MESSAGE).details()))
        menu = QMenu(self.tree)
        menu.addAction(self.copy_action)
        menu.addAction(self.copy_details_action)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy(self, with_details):
        item = self.tree.currentItem()
        if item is None:
            return
        text = item.text(1)
        if with_details:
            text += '\n' + item.data(0, MESSAGE).details()
        QApplication.clipboard().setText(text)

    def unread(self):
        return self._unread

    def unread_level(self):
        """The level of the most serious unread message, None when all is read."""
        return self._level

    def show_messages(self):
        """Help > Messages and the status bar's button."""
        self._rebuild()
        self._giving_back = False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.show()
        self.raise_()
        self.activateWindow()
        self.tree.scrollToBottom()
        self._set_unread(0)

    def start_finished(self):
        """The end of start-up: opens the window when a notice or above came,
        or counts the messages at information level and above."""
        self.starting = False
        everything = messages.session.messages(logging.DEBUG)
        self._seen = everything[-1].index if everything else -1
        start = [m for m in everything if m.levelno >= logging.INFO and not m.shown]
        loud = [m for m in start if m.levelno >= messages.NOTICE]
        if loud and self._main.isVisible():
            self._open_quietly(loud[-1])
        else:
            self._set_unread(len(start), max((m.levelno for m in start), default=None))

    def _added(self, message):
        if self.starting or message.index <= self._seen:
            return
        if self.isVisible():
            self._append(message)
        elif message.levelno < logging.INFO or message.shown:
            return
        elif message.levelno >= OPENS_AT and self._main.isVisible():
            self._open_quietly(message)
        else:
            self._set_unread(self._unread + 1, max(message.levelno, self._level or 0))

    def _open_quietly(self, selected):
        """Shows the window and gives the keyboard back to the window that
        had it."""
        previous = QApplication.activeWindow() or self._main
        self._rebuild(selected)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        # A newly shown window may get the activation a moment later (the
        # offscreen platform always gives it): give it back then, to the
        # window that had it by that time, which may be one the user opened
        # since.
        self._last_active = previous.windowHandle()
        self._giving_back = True
        QTimer.singleShot(GIVE_BACK_FOR, self._stop_giving_back)
        self._set_unread(0)

    def _stop_giving_back(self):
        self._giving_back = False

    def _focus_changed(self, window):
        if window is None:
            return
        if window is not self.windowHandle():
            self._last_active = window
        elif self._giving_back:
            self._giving_back = False
            last = self._last_active
            if last is not None and not sip.isdeleted(last) and last.isVisible():
                last.requestActivate()

    def _set_unread(self, count, level=None):
        """The level is the most serious of the unread messages."""
        level = level if count else None
        if count != self._unread or level != self._level:
            self._unread = count
            self._level = level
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
            self._show_details(None)

    def _item(self, message):
        item = QTreeWidgetItem(self.tree)
        item.setText(0, time.strftime('%H:%M:%S', time.localtime(message.created)))
        item.setData(0, LEVEL, message.levelno)
        item.setData(0, MESSAGE, message)
        item.setText(1, message.text())
        if message.levelno == messages.NOTICE:
            item.setIcon(0, QIcon('icons:notice.svg'))
        elif message.levelno == logging.DEBUG:
            item.setIcon(0, QIcon('icons:debug.svg'))
        elif message.levelno in ICONS:
            item.setIcon(0, self.style().standardIcon(ICONS[message.levelno]))
        if message.details():
            item.setIcon(2, self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView))
        return item

    def _append(self, message):
        if not self._shows(message):
            return
        item = self._item(message)
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    def _show_details(self, item, previous=None):
        text = item.data(0, MESSAGE).details() if item else ''
        self.details.setPlainText(text)
        self.details.setVisible(bool(text))


class MessagesButton(QToolButton):
    """The status bar's button: the notebook icon, with a badge at its
    top-right corner counting the messages that came while the window was
    closed, in the colour of the most serious one."""

    # The button never changes size, so the status bar doesn't jump when the
    # badge appears.
    SIZE = QSize(32, 24)
    BADGE_HEIGHT = 14
    # (badge, digits) colours: blue below a warning, yellow for a warning, red
    # above. White digits can't be read on yellow.
    BLUE = (QColor('#2f6fd0'), QColor('white'))
    YELLOW = (QColor('#f2c200'), QColor('#1a1a1a'))
    RED = (QColor('#e01e5a'), QColor('white'))

    def __init__(self, window):
        super().__init__()
        self._window = window
        self._badge = ''
        self._level = None
        self.setIcon(QIcon('icons:messages.svg'))
        self.setIconSize(QSize(20, 20))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFixedSize(self.SIZE)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clicked.connect(self._toggle)
        window.unreadChanged.connect(self._update)
        self._update(window.unread())

    def _toggle(self):
        if self._window.isVisible():
            self._window.close()
        else:
            self._window.show_messages()

    def badge(self):
        """The text of the badge: '' when nothing is unread, else the count,
        or '99+' above 99."""
        return self._badge

    def badge_level(self):
        """The logging level that sets the badge's colour: the most serious
        unread message's, None when there is no badge."""
        return self._level

    def _colors(self):
        if self._level >= logging.ERROR:
            return self.RED
        if self._level >= logging.WARNING:
            return self.YELLOW
        return self.BLUE

    def _update(self, unread):
        self._level = self._window.unread_level() if unread else None
        self._badge = '' if not unread else str(unread) if unread <= 99 else '99+'
        if unread:
            self.setToolTip(translate('Messages Window', 'Messages ({} unread)').format(unread))
        else:
            self.setToolTip(translate('Messages Window', 'Messages'))
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._badge:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(7)
        painter.setFont(font)
        height = self.BADGE_HEIGHT
        width = max(height, painter.fontMetrics().horizontalAdvance(self._badge) + 6)
        rect = QRectF(self.width() - width - 1, 0, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        fill, digits = self._colors()
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(digits)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._badge)
        painter.end()
