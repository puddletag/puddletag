"""The main window driven as a user drives it: a click goes to the widget
under the mouse, a key to the widget with the keyboard focus, and a
command runs from its menu, its toolbar button, its shortcut or a
right-click menu.
"""

import pytest
from PyQt6.QtCore import QPoint, Qt, QTimer, QTranslator
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionComboBox, QToolBar, QWidget

LEFT = Qt.MouseButton.LeftButton
NO_MODIFIER = Qt.KeyboardModifier.NoModifier


class User:
    def __init__(self, qtbot, mainwin):
        self._qtbot = qtbot
        self._mainwin = mainwin
        self.table = mainwin._table

    def activate(self, window=None):
        """Activates the window (the main one by default), as a desktop's
        window manager does when a dialog opens or closes; the offscreen
        test platform doesn't. Writing several files shows a progress
        window, which takes the activation with it when it closes. The
        command ends, its undo step recorded, only when that window
        closes, after the last file is written: wait for that first."""
        from puddlestuff.puddleobjects import ProgressWin

        self._qtbot.waitUntil(lambda: not any(w.isVisible() for w in self._mainwin.findChildren(ProgressWin)))
        window = window or self._mainwin
        window.activateWindow()
        self._qtbot.waitUntil(window.isActiveWindow)

    def load(self, *folders, files=None):
        """Opens the folder, as Open Folder does, and adds any others to it,
        as Add Folder does. Checks that the File-View lists every file in
        them and their subfolders or, with files, these paths, in this
        order. The window is then active and the File-View has the focus,
        as after a click into it. Returns the File-View."""
        from puddlestuff import puddleobjects

        for i, folder in enumerate(folders):
            self._mainwin.openDir(str(folder), bool(i))
            self._qtbot.waitUntil(lambda: not puddleobjects._running)
        listed = [audio.filepath for audio in self.table.model().taginfo]
        if files is None:
            files = [path for folder in folders for path in folder.rglob('*') if path.is_file()]
            assert sorted(listed) == sorted(map(str, files))
        else:
            assert listed == [str(path) for path in files]
        self.activate()
        self.table.setFocus()
        return self.table

    def wait_until_idle(self):
        """Waits until puddletag has nothing left to do: no thread running,
        no timer set in a window and every event handled. Use it before
        checking that something did NOT happen, and qtbot.waitUntil for
        what does happen. It doesn't see QTimer.singleShot or the timers Qt
        keeps for itself, such as a key editor's: wait for what they end
        in. While the question about unsaved edits waits its turn (a mouse
        button is down, a window is open), puddletag is never idle: wait
        for that timer's timeout."""
        from puddlestuff import puddleobjects

        checks = []

        def idle():
            timers = [timer for window in QApplication.topLevelWidgets() for timer in window.findChildren(QTimer)]
            checks.append(not puddleobjects._running and not any(timer.isActive() for timer in timers))
            # waitUntil handles events only between two checks.
            return checks[-2:] == [True, True]

        self._qtbot.waitUntil(idle)

    def click(self, widget, pos=QPoint(), modifier=NO_MODIFIER):
        """Clicks at pos, or at the widget's center."""
        self._qtbot.mouseClick(widget, LEFT, modifier, pos)

    def double_click(self, widget, pos):
        """A real double-click arrives as press, release, double-click,
        release; QTest's mouseDClick sends only the double-click, which
        opens no editor."""
        self.click(widget, pos)
        self._qtbot.mouseDClick(widget, LEFT, pos=pos)
        self._qtbot.mouseRelease(widget, LEFT, pos=pos)

    def press(self, key, modifier=NO_MODIFIER):
        """A key goes where the keyboard sends it: to the focused widget."""
        widget = QApplication.focusWidget()
        # With no focused widget, QTest sends the key to the keyboard
        # grabber, an open popup or the active window, as the keyboard
        # does, and aborts the whole run when there's none of them.
        assert widget or QWidget.keyboardGrabber() or QApplication.activePopupWidget() or QApplication.activeWindow(), (
            'no window is active: activate it first'
        )
        self._qtbot.keyClick(widget, key, modifier)

    def type(self, text):
        for char in text:
            self.press(char)

    def pick(self, combo, text):
        """Opens the combo box's list with its arrow and clicks the entry."""
        row = combo.findText(text, Qt.MatchFlag.MatchFixedString)
        assert row != -1, text
        option = QStyleOptionComboBox()
        combo.initStyleOption(option)
        arrow = combo.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxArrow, combo
        )
        self.click(combo, arrow.center())
        view = combo.view()
        self._qtbot.waitUntil(view.isVisible)
        # Qt takes the next release for the end of the click that opened the
        # list until a timer of its own has fired, whatever the double-click
        # time.
        self.wait_until_idle()
        index = combo.model().index(row, 0)
        view.scrollTo(index)
        self.click(view.viewport(), view.visualRect(index).center())
        self._qtbot.waitUntil(lambda: not view.isVisible())
        assert combo.currentIndex() == row

    def action(self, name):
        """The command with this name in data/shortcuts, e.g. '&Save', not
        a menu of the same name (&Actions is both)."""
        [action] = [a for a in self._mainwin.findChildren(QAction) if a.text() == name and not a.menu()]
        return action

    def click_menu(self, name):
        """Opens the menu bar's menu holding the command and clicks it."""
        action = self.action(name)
        bar = self._mainwin.menuBar()
        # The bar's menus, not its children: the main window owns the Help menu.
        [menu] = [title.menu() for title in bar.actions() if title.menu() and action in title.menu().actions()]
        self.click(bar, bar.actionGeometry(menu.menuAction()).center())
        self._qtbot.waitUntil(menu.isVisible)
        self.click(menu, menu.actionGeometry(action).center())

    def click_toolbar(self, name):
        action = self.action(name)
        [button] = [
            bar.widgetForAction(action) for bar in self._mainwin.findChildren(QToolBar) if bar.widgetForAction(action)
        ]
        self.click(button)

    def right_click(self, widget, pos, name):
        """Right-clicks at pos and clicks the command in the menu that
        opens. The click goes to the window, as the desktop sends it: Qt
        makes a right-click a context menu only there, not in a click
        sent to the widget itself. The menu runs its own event loop until
        an item is picked, so the pick waits on a timer. The window gets
        the activation back afterwards, as on a desktop."""
        action = self.action(name)
        menus = []

        def pick(tries=100):
            menu = QApplication.activePopupWidget()
            if not (isinstance(menu, QMenu) and menu.isVisible()):
                if tries:
                    QTimer.singleShot(10, lambda: pick(tries - 1))
                return
            menus.append(menu.actions())
            if action in menu.actions():
                self.click(menu, menu.actionGeometry(action).center())
            else:
                menu.close()

        QTimer.singleShot(0, pick)
        window = widget.window()
        # The pointer stays where the last test's right-click left it. A move
        # to that same spot sends the new window no mouse event, so Qt has no
        # widget under the pointer yet and sends the context menu event to
        # the main window instead of the File-View.
        self._qtbot.mouseMove(window.windowHandle(), QPoint(5, 5))
        self._qtbot.mouseClick(
            window.windowHandle(), Qt.MouseButton.RightButton, NO_MODIFIER, widget.mapTo(window, pos)
        )
        assert menus, 'no right-click menu opened'
        assert action in menus[0], f'{name} is not in the right-click menu'
        self.activate(window)

    def cell(self, row, field):
        """The File-View's cell of this row and field."""
        model = self.table.model()
        return model.index(row, [f for title, f in model.headerdata].index(field))

    def click_cell(self, index, modifier=NO_MODIFIER):
        self.table.scrollTo(index)
        self.click(self.table.viewport(), self.table.visualRect(index).center(), modifier)

    def double_click_cell(self, index):
        self.table.scrollTo(index)
        self.double_click(self.table.viewport(), self.table.visualRect(index).center())

    def right_click_cell(self, index, name):
        """Picks the command from the File-View's right-click menu."""
        self.table.scrollTo(index)
        self.right_click(self.table.viewport(), self.table.visualRect(index).center(), name)

    def open_preferences(self, page='General'):
        """Edit > Preferences, then the page's row in its list, as a user
        picks a page; returns the window. Only a visible window counts: a
        closed one can stay as the main window's hidden child."""
        from puddlestuff.puddlesettings import SettingsDialog

        self.click_menu('&Preferences')
        shown = lambda: [w for w in self._mainwin.findChildren(SettingsDialog) if w.isVisible()]
        self._qtbot.waitUntil(lambda: len(shown()) == 1)
        [window] = shown()
        self.activate(window)
        [row] = [r for r, (title, *_) in window._widgets.items() if title == page]
        index = window.model.index(row, 0)
        window.listbox.scrollTo(index)
        self.click(window.listbox.viewport(), window.listbox.visualRect(index).center())
        self._qtbot.waitUntil(lambda: window.stack.currentWidget() is window._widgets[row][1])
        return window

    def close_preferences(self, window, button='OK'):
        """Clicks OK or Cancel; the main window gets the activation back,
        as on a desktop."""
        self.click({'Cancel': window.okbuttons.cancelButton, 'OK': window.okbuttons.okButton}[button])
        self._qtbot.waitUntil(lambda: not window.isVisible())
        self.activate()


@pytest.fixture
def user(qtbot, mainwin):
    return User(qtbot, mainwin)


@pytest.fixture
def loaded(user, make_audio, tmp_path):
    """Three synthetic MP3s, music/01.mp3 to 03.mp3, each with its own
    artist and title, open in the File-View: the File-View and their paths.
    A test file that needs others has a loaded of its own."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, artist=f'Artist {i}', title=f'Title {i}') for i in (1, 2, 3)]
    return user.load(music, files=paths), paths


@pytest.fixture
def translation():
    """translation(code, context, text): the text in puddletag's own
    translation for that language, for a test to expect in the window. The
    test needs it translated: the whole of it must differ from the English."""

    def shipped(code, context, text):
        translator = QTranslator()
        assert translator.load(f'translations:puddletag_{code}.qm')
        translated = translator.translate(context, text)
        assert translated and translated != text, f'puddletag_{code} has no translation of {context}: {text!r}'
        return translated

    return shipped
