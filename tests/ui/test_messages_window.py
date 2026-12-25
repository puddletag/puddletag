"""The Messages window and what it lists (menus.txt, Help, Messages):
every message puddletag gives, at its level, from start-up to the last
command; the window opening by itself, the status bar's icon counting
what came while it was closed, and Help > Messages. Messages and files
are synthetic.
"""

import html
import logging
import os
import re
import subprocess
import threading

import pytest
from PyQt6.QtCore import QT_TRANSLATE_NOOP, QEvent, QPoint, Qt, QTimer, QTranslator
from PyQt6.QtGui import QHelpEvent, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionButton, QToolTip

from puddlestuff import loadshortcuts as ls
from puddlestuff import messages
from test_translated_window import SyntheticTranslation

pytestmark = pytest.mark.ui

Key = Qt.Key
LEVEL = Qt.ItemDataRole.UserRole

ICONS = {
    'Critical': QStyle.StandardPixmap.SP_MessageBoxCritical,
    'Information': QStyle.StandardPixmap.SP_MessageBoxInformation,
    'Warning': QStyle.StandardPixmap.SP_MessageBoxWarning,
}


def rows(window):
    """What the window lists: (level name, text) per row, top to bottom."""
    tree = window.tree
    return [
        (logging.getLevelName(tree.topLevelItem(i).data(0, LEVEL)), tree.topLevelItem(i).text(1))
        for i in range(tree.topLevelItemCount())
    ]


def icon(window, row):
    """The name of the Qt icon the row shows, or None."""
    shown = window.tree.topLevelItem(row).icon(0)
    if shown.isNull():
        return None
    image = shown.pixmap(16, 16).toImage()
    for name, pixmap in ICONS.items():
        if QApplication.style().standardIcon(pixmap).pixmap(16, 16).toImage() == image:
            return name
    if QIcon('icons:notice.svg').pixmap(16, 16).toImage() == image:
        return 'Notice'
    if QIcon('icons:debug.svg').pixmap(16, 16).toImage() == image:
        return 'Debug'
    return 'other'


def tick(user, box):
    """Clicks the check box's indicator, which flips it (as
    test_autonumbering.py's tick does)."""
    option = QStyleOptionButton()
    box.initStyleOption(option)
    indicator = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
    checked = box.isChecked()
    user.click(box, indicator.center())
    assert box.isChecked() != checked


def started(qtbot, mainwin):
    """The end of start-up has run (the window opens then, or not)."""
    qtbot.waitUntil(lambda: not mainwin._messages.starting)


def load(mainwin, qtbot, user, paths):
    """Opens the files' folder, with the window active and the File-View
    focused."""
    mainwin.openDir(str(paths[0].parent), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == len(paths))
    user.activate()
    mainwin._table.setFocus()


class Translator(QTranslator):
    """A synthetic translation of a few messages."""

    TEXTS = {'Synthetic notice %s': 'Avis synthétique %s'}

    def translate(self, context, source, disambiguation=None, n=-1):
        if context == messages.CONTEXT and source in self.TEXTS:
            return self.TEXTS[source]
        return None

    def isEmpty(self):
        return False


@pytest.fixture
def translated():
    translator = Translator()
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def logged_at_start(monkeypatch, *said):
    """Logs these (level, text) pairs while MainWin starts, as a start-up
    step does (ls.create_files runs in MainWin.__init__). Synthetic."""
    real = ls.create_files

    def create_files():
        for level, text in said:
            logging.log(level, text)
        real()

    monkeypatch.setattr(ls, 'create_files', create_files)


@pytest.fixture
def notice_at_start(clean_profile, monkeypatch):
    logged_at_start(monkeypatch, (messages.NOTICE, 'Synthetic notice'))


@pytest.fixture
def info_at_start(clean_profile, monkeypatch):
    logged_at_start(monkeypatch, (logging.INFO, 'Synthetic information'))


# The window ------------------------------------------------------------------

from PyQt6.QtWidgets import QFrame, QSizeGrip, QWidget  # noqa: E402

from puddlestuff import about, steps  # noqa: E402

# error_hook is a fixture the tests take: "as" tells the linter it's used.
from test_error_hook import error_hook as error_hook  # noqa: E402
from test_error_hook import error_message, synthetic_error  # noqa: E402


def click_row(user, window, text):
    """Clicks the row with this text."""
    [item] = [
        window.tree.topLevelItem(i)
        for i in range(window.tree.topLevelItemCount())
        if window.tree.topLevelItem(i).text(1) == text
    ]
    viewport = window.tree.viewport()
    user.click(viewport, window.tree.visualItemRect(item).center())


def selected(window):
    item = window.tree.currentItem()
    return item.text(1) if item else None


def unread_is(mainwin, qtbot, text):
    qtbot.waitUntil(lambda: mainwin._messages_button.badge() == text)


def test_help_messages_lists_the_sessions_messages(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started, oldest first ... An icon shows what each one is: a blue **i**
    # for plain information, such as what a tag source looked up, a bell for
    # something puddletag did for you, such as your menus merged into a new
    # version, a yellow **!** for a warning, a red sign for an error and a
    # grey gear for a debug message."
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.debug('Synthetic debug')
    logging.info('Synthetic information')
    messages.notice('Synthetic notice')
    logging.warning('Synthetic warning')
    qtbot.waitUntil(win.isVisible)
    logging.error('Synthetic error')
    qtbot.waitUntil(lambda: len(rows(win)) == 4)
    user.click(win.close_button)
    assert not win.isVisible()

    user.click_menu('&Messages')

    assert rows(win) == [
        ('INFO', 'Synthetic information'),
        ('NOTICE', 'Synthetic notice'),
        ('WARNING', 'Synthetic warning'),
        ('ERROR', 'Synthetic error'),
    ]
    assert [icon(win, i) for i in range(4)] == ['Information', 'Notice', 'Warning', 'Critical']

    tick(user, win.debug_toggle)
    shown = rows(win)
    assert ('DEBUG', 'Synthetic debug') in shown
    assert icon(win, shown.index(('DEBUG', 'Synthetic debug'))) == 'Debug'


def test_debug_messages_show_only_when_asked(mainwin, user, qtbot, restart):
    # menus.txt, Help, Messages: "**Show debug messages**, off each time
    # puddletag starts, also lists the lines puddletag records for a problem
    # report."
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.info('Synthetic before')
    logging.debug('Synthetic debug')
    logging.info('Synthetic after')
    user.click_menu('&Messages')
    debug = ('DEBUG', 'Synthetic debug')
    assert debug not in rows(win)

    tick(user, win.debug_toggle)
    shown = rows(win)
    assert shown.index(('INFO', 'Synthetic before')) < shown.index(debug) < shown.index(('INFO', 'Synthetic after'))

    tick(user, win.debug_toggle)
    assert debug not in rows(win)

    tick(user, win.debug_toggle)
    new = restart()
    assert not new._messages.debug_toggle.isChecked()


def test_a_messages_details_show_below_the_list(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "A message with details, such as the error
    # behind it, has an icon at the end of its row: click it to see them below
    # the list."
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.info('Synthetic information')
    try:
        raise ValueError('synthetic error')
    except ValueError:
        logging.exception('Synthetic failure')
    qtbot.waitUntil(win.isVisible)
    qtbot.waitUntil(lambda: len(rows(win)) == 2)
    # The error opened the window with itself selected; Help > Messages
    # opens it with nothing selected.
    user.click(win.close_button)
    user.click_menu('&Messages')

    assert not win.details.isVisible()
    information, failure = (win.tree.topLevelItem(i) for i in range(2))
    assert not failure.icon(2).isNull()
    assert information.icon(2).isNull()

    click_row(user, win, 'Synthetic failure')
    assert win.details.isVisible()
    assert win.details.toPlainText().startswith('Traceback')
    assert win.details.toPlainText().rstrip().endswith('ValueError: synthetic error')
    click_row(user, win, 'Synthetic information')
    assert not win.details.isVisible()


def test_hovering_a_message_too_long_shows_it_whole(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "Hover over a message too long for the
    # window to read it whole." Messages are synthetic.
    started(qtbot, mainwin)
    win = mainwin._messages
    long_text = 'Synthetic ' * 40
    logging.info(long_text)
    logging.info('Synthetic short')
    qtbot.waitUntil(lambda: len(messages.session.messages(logging.INFO)) >= 2)
    user.click_menu('&Messages')
    qtbot.waitUntil(lambda: len(rows(win)) == 2)

    viewport = win.tree.viewport()

    def hover(row):
        item = win.tree.topLevelItem(row)
        pos = win.tree.visualItemRect(item).center()
        pos.setX(win.tree.columnViewportPosition(1) + 20)
        QToolTip.hideText()
        QApplication.sendEvent(viewport, QHelpEvent(QEvent.Type.ToolTip, pos, viewport.mapToGlobal(pos)))

    hover(0)
    qtbot.waitUntil(QToolTip.isVisible)
    shown = html.unescape(re.sub(r'<[^>]*>', '', QToolTip.text()))
    assert shown.strip() == long_text.strip()

    hover(1)
    qtbot.wait(100)
    assert not QToolTip.isVisible() or 'Synthetic short' not in QToolTip.text()


def right_click_row(qtbot, window, text, name=None):
    """Right-clicks the row with this text, the press going to the Messages
    window as the desktop sends it, and clicks the named item in the menu
    that opens (closing the menu when name is None). Returns the menu's
    (text, enabled) pairs. The menu runs its own event loop until an item is
    picked, so the pick waits on a timer. The window gets the activation back
    afterwards, as on a desktop."""
    [item] = [
        window.tree.topLevelItem(i)
        for i in range(window.tree.topLevelItemCount())
        if window.tree.topLevelItem(i).text(1) == text
    ]
    offered = []

    def pick(tries=100):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: pick(tries - 1))
            return
        offered.extend((a.text(), a.isEnabled()) for a in menu.actions())
        picked = [a for a in menu.actions() if a.text() == name]
        if picked:
            qtbot.mouseClick(
                menu, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, menu.actionGeometry(picked[0]).center()
            )
        else:
            menu.close()

    QTimer.singleShot(0, pick)
    viewport = window.tree.viewport()
    pos = viewport.mapTo(window, window.tree.visualItemRect(item).center())
    qtbot.mouseMove(window.windowHandle(), pos - QPoint(5, 5))
    qtbot.mouseClick(window.windowHandle(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
    assert offered, 'no right-click menu opened'
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    return offered


def test_right_click_copies_a_message(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "Right-click a message to copy it, with or
    # without its details (Ctrl+C copies it too)." Messages are synthetic.
    # The right button is pressed on the window, as the desktop sends it:
    # Qt makes a context menu of it only there.
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.info('Synthetic information')
    try:
        raise ValueError('synthetic error')
    except ValueError:
        logging.exception('Synthetic failure')
    qtbot.waitUntil(win.isVisible)
    qtbot.waitUntil(lambda: len(rows(win)) == 2)
    user.click(win.close_button)
    user.click_menu('&Messages')
    clipboard = QApplication.clipboard()
    clipboard.clear()

    right_click_row(qtbot, win, 'Synthetic failure', '&Copy')
    assert clipboard.text() == 'Synthetic failure'

    offered = right_click_row(qtbot, win, 'Synthetic failure', 'Copy with &Details')
    assert ('Copy with &Details', True) in offered
    copied = clipboard.text().rstrip()
    assert copied.startswith('Synthetic failure\nTraceback')
    assert copied.endswith('ValueError: synthetic error')

    offered = right_click_row(qtbot, win, 'Synthetic information')
    assert ('Copy with &Details', False) in offered
    assert selected(win) == 'Synthetic information'

    clipboard.clear()
    win.tree.setFocus()
    user.press(Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert clipboard.text() == 'Synthetic information'


def test_a_warning_with_details_opens_with_them_shown(mainwin, qtbot):
    # menus.txt, Help, Messages: "A message with details, such as the error
    # behind it, has an icon at the end of its row: click it to see them below
    # the list." A warning opens the window with its message selected, so its
    # details show at once (synthetic).
    started(qtbot, mainwin)
    win = mainwin._messages
    try:
        raise ValueError('synthetic error')
    except ValueError:
        logging.warning('Synthetic warning', exc_info=True)

    qtbot.waitUntil(win.isVisible)
    assert win.details.isVisible()
    assert win.details.toPlainText().startswith('Traceback')
    assert win.details.toPlainText().rstrip().endswith('ValueError: synthetic error')


def test_a_start_with_only_information_opens_nothing(info_at_start, mainwin, user, qtbot, listed):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when there's a notice, a warning or an error among its
    # messages ... a badge on it counts
    # the messages that came while the window was closed (debug messages
    # aside), in the colour of the most serious one": information opens nothing, but it
    # counts.
    started(qtbot, mainwin)

    assert not mainwin._messages.isVisible()
    unread = len(listed())
    assert unread >= 1
    assert mainwin._messages_button.badge() == str(unread)
    assert mainwin._messages_button.text() == ''
    assert mainwin._messages_button.toolTip() == f'Messages ({unread} unread)'
    assert ('INFO', 'Synthetic information') in listed()
    user.click_menu('&Messages')
    assert ('INFO', 'Synthetic information') in rows(mainwin._messages)


def test_a_start_with_a_notice_opens_the_window(notice_at_start, mainwin, qtbot):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when there's a notice, a warning or an error among its
    # messages, and later whenever a warning or an error comes; it doesn't
    # take the keyboard from the window you're typing in."
    started(qtbot, mainwin)
    win = mainwin._messages

    assert win.isVisible()
    assert ('NOTICE', 'Synthetic notice') in rows(win)
    assert win.unread() == 0
    qtbot.waitUntil(lambda: QApplication.activeWindow() is mainwin)


def test_a_notice_at_every_start_opens_the_window(notice_at_start, mainwin, user, qtbot, restart):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when there's a notice, a warning or an error among its
    # messages, and later whenever a warning or an error comes".
    started(qtbot, mainwin)
    user.click(mainwin._messages.close_button)

    new = restart()
    started(qtbot, new)

    assert new._messages.isVisible()
    assert ('NOTICE', 'Synthetic notice') in rows(new._messages)
    assert new._messages.unread() == 0


def test_two_notices_count_two_and_opening_reads_them(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "The icon at the right end of the status bar
    # opens it too, and closes it when it's open: a badge on it counts the
    # messages that came while the window was closed (debug messages aside)."
    started(qtbot, mainwin)
    messages.notice('Synthetic first notice')
    messages.notice('Synthetic second notice')
    unread_is(mainwin, qtbot, '2')
    assert mainwin._messages_button.text() == ''
    assert not mainwin._messages.isVisible()

    user.click(mainwin._messages_button)

    assert mainwin._messages.isVisible()
    assert mainwin._messages_button.badge() == ''
    assert mainwin._messages_button.text() == ''
    assert mainwin._messages.unread() == 0


def test_clicking_the_icon_again_closes_the_window(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "The icon at the right end of the status bar
    # opens it too, and closes it when it's open: a badge on it counts the
    # messages that came while the window was closed (debug messages aside)."
    started(qtbot, mainwin)

    user.click(mainwin._messages_button)
    assert mainwin._messages.isVisible()

    user.click(mainwin._messages_button)
    qtbot.waitUntil(lambda: not mainwin._messages.isVisible())

    user.click(mainwin._messages_button)
    assert mainwin._messages.isVisible()


@pytest.mark.parametrize('level, text', [(logging.WARNING, 'Synthetic warning'), (logging.ERROR, 'Synthetic error')])
def test_a_warning_or_an_error_after_the_start_opens_the_window(level, text, mainwin, user, qtbot):
    # menus.txt, Help, Messages: "The window opens by itself ... later
    # whenever a warning or an error comes; it doesn't take the keyboard from
    # the window you're typing in."
    started(qtbot, mainwin)
    user.activate()

    logging.log(level, text)

    qtbot.waitUntil(mainwin._messages.isVisible)
    assert selected(mainwin._messages) == text
    qtbot.waitUntil(mainwin.isActiveWindow)


def test_a_window_opened_right_after_a_warning_keeps_the_keyboard(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "it doesn't take the keyboard from the
    # window you're typing in." Preferences, opened at once, is that window.
    started(qtbot, mainwin)
    user.activate()
    logging.warning('Synthetic warning')

    preferences = user.open_preferences()

    qtbot.waitUntil(mainwin._messages.isVisible)
    qtbot.wait(200)
    assert preferences.isActiveWindow()


def test_information_after_the_start_counts(mainwin, user, qtbot):
    # menus.txt, Help, Messages: the window opens for a warning or an error,
    # and the badge on the icon "counts the messages that came while the
    # window was closed (debug messages aside)": information counts, and
    # opens nothing.
    started(qtbot, mainwin)
    logging.info('Synthetic information')
    messages.notice('Synthetic notice')
    unread_is(mainwin, qtbot, '2')
    assert not mainwin._messages.isVisible()

    user.click(mainwin._messages_button)

    assert rows(mainwin._messages) == [('INFO', 'Synthetic information'), ('NOTICE', 'Synthetic notice')]
    assert mainwin._messages_button.badge() == ''


def is_red(color):
    return color.red() > 200 and color.green() < 90 and color.blue() < 120


def is_blue(color):
    return color.blue() > 180 and color.red() < 90 and color.green() < 150


def is_yellow(color):
    return color.red() > 220 and color.green() > 170 and color.blue() < 60


def test_the_badges_colour_is_the_most_serious_unread_message(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "a badge on it counts the messages that came
    # while the window was closed (debug messages aside), in the colour of the
    # most serious one: blue, yellow for a warning, red for an error": the
    # badge sits at the icon's top-right corner, and with nothing unread there
    # is none. Synthetic: the main window hidden, the only state in which a
    # warning or an error stays unread (otherwise it opens the window).
    started(qtbot, mainwin)
    user.activate()
    button = mainwin._messages_button

    def at_corner():
        image = button.grab().toImage()
        ratio = image.devicePixelRatio()
        return image.pixelColor(int((button.width() - 3) * ratio), int(7 * ratio))

    corner = at_corner()
    assert not (is_red(corner) or is_blue(corner) or is_yellow(corner))
    assert button.badge_level() is None

    logging.info('Synthetic information')
    unread_is(mainwin, qtbot, '1')
    assert is_blue(at_corner())
    messages.notice('Synthetic notice')
    unread_is(mainwin, qtbot, '2')
    assert is_blue(at_corner())

    mainwin.hide()
    qtbot.waitUntil(lambda: not mainwin.isVisible())
    logging.warning('Synthetic warning')
    unread_is(mainwin, qtbot, '3')
    assert not mainwin._messages.isVisible()
    assert button.badge_level() == logging.WARNING
    assert is_yellow(at_corner())

    logging.info('Synthetic more information')
    unread_is(mainwin, qtbot, '4')
    assert is_yellow(at_corner())

    logging.error('Synthetic error')
    unread_is(mainwin, qtbot, '5')
    assert not mainwin._messages.isVisible()
    assert button.badge_level() == logging.ERROR
    assert is_red(at_corner())

    mainwin.show()
    qtbot.waitUntil(mainwin.isVisible)
    user.click(button)

    assert button.badge() == ''
    assert button.badge_level() is None
    corner = at_corner()
    assert not (is_red(corner) or is_blue(corner) or is_yellow(corner))
    assert button.text() == ''


def test_more_than_99_unread_shows_99_plus(mainwin, qtbot):
    # menus.txt, Help, Messages: "a badge on it counts the messages that
    # came while the window was closed (debug messages aside)". Synthetic: 100
    # information lines, more than two digits can show.
    started(qtbot, mainwin)
    for number in range(100):
        logging.info('Synthetic information %d', number)

    unread_is(mainwin, qtbot, '99+')

    assert mainwin._messages_button.toolTip() == 'Messages (100 unread)'


def test_unread_count_reaches_the_translation(mainwin, qtbot, listed):
    # menus.txt, Help, Messages: "a badge on it counts the messages that
    # came while the window was closed (debug messages aside)". translate.txt:
    # "Open this file in Qt Linguist and translate to your heart's content."
    # Synthetic messages and translation.
    started(qtbot, mainwin)
    translator = SyntheticTranslation({('Messages Window', 'Messages (%n unread)'): 'Synthetic: %n unread'})
    QApplication.installTranslator(translator)
    try:
        logging.info('Synthetic information 1')
        logging.info('Synthetic information 2')
        unread = len(listed())
        unread_is(mainwin, qtbot, str(unread))
        assert mainwin._messages_button.toolTip() == f'Synthetic: {unread} unread'
    finally:
        QApplication.removeTranslator(translator)


def test_debug_lines_dont_count(mainwin, qtbot):
    # menus.txt, Help, Messages: "a badge on it counts the messages that
    # came while the window was closed (debug messages aside)."
    started(qtbot, mainwin)
    logging.debug('Synthetic debug line')
    messages.notice('Synthetic notice')
    unread_is(mainwin, qtbot, '1')

    assert mainwin._messages_button.badge() == '1'


def test_a_message_from_a_background_thread_is_listed(mainwin, qtbot):
    # menus.txt, Help, Messages: "later whenever a warning or an error
    # comes". Synthetic: a warning logged from a worker thread.
    started(qtbot, mainwin)

    thread = threading.Thread(target=logging.warning, args=('Synthetic thread warning',))
    thread.start()
    thread.join()

    qtbot.waitUntil(mainwin._messages.isVisible)
    assert ('WARNING', 'Synthetic thread warning') in rows(mainwin._messages)


def test_closed_window_lists_them_again(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started, oldest first": closing the window forgets nothing.
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.warning('Synthetic warning')
    qtbot.waitUntil(win.isVisible)
    before = rows(win)
    user.click(win.close_button)
    assert not win.isVisible()

    user.click_menu('&Messages')

    assert win.isVisible()
    assert rows(win) == before


def test_the_window_shows_messages_translated(translated, mainwin, user, qtbot):
    # Synthetic: the file keeps a message in English while the window shows
    # its translation (menus.txt, Help, Messages: "Lists what puddletag told
    # you").
    started(qtbot, mainwin)
    messages.notice(QT_TRANSLATE_NOOP('Messages', 'Synthetic notice %s'), 'x')
    unread_is(mainwin, qtbot, '1')

    user.click(mainwin._messages_button)

    assert ('NOTICE', 'Avis synthétique x') in rows(mainwin._messages)


def test_an_unhandled_error_is_listed_without_opening_the_window(error_hook, mainwin, user, qtbot, monkeypatch):
    # menus.txt, Help, Messages: "The window opens by itself ... later
    # whenever a warning or an error comes": an error nothing caught has its
    # own message box, which the window doesn't cover. It lists it.
    started(qtbot, mainwin)
    before = mainwin._messages_button.badge()
    monkeypatch.setattr(about, 'AboutPuddletag', synthetic_error)

    user.click_menu('About puddletag')
    box = error_message(qtbot)
    user.click([b for b in box.buttons() if b.text() == 'Close'][0])
    qtbot.waitUntil(lambda: not box.isVisible())

    win = mainwin._messages
    assert not win.isVisible()
    assert mainwin._messages_button.badge() == before
    user.activate()
    user.click_menu('&Messages')
    text = "puddletag ran into an error it didn't expect: ValueError: synthetic error"
    assert ('ERROR', text) in rows(win)
    click_row(user, win, text)
    assert win.details.toPlainText().startswith('Traceback')


def test_the_icon_is_at_the_right_end_of_the_status_bar(mainwin, qtbot):
    # menus.txt, Help, Messages: "The icon at the right end of the status bar
    # opens it too, and closes it when it's open".
    started(qtbot, mainwin)
    bar = mainwin.statusBar()
    children = [
        w
        for w in bar.findChildren(QWidget)
        if w.isVisibleTo(bar) and w.parent() is bar and not isinstance(w, QSizeGrip)
    ]
    children.sort(key=lambda w: w.x())

    assert children[-1] is mainwin._messages_button
    separator = children[-2]
    assert isinstance(separator, QFrame)
    assert separator.frameShape() == QFrame.Shape.VLine
    assert children[-3] is mainwin._totalstats


def test_steps_are_logged_at_debug(mainwin, user, qtbot, listed):
    # menus.txt, Help, Messages: "**Show debug messages** ... also lists the
    # lines puddletag records for a problem report."
    started(qtbot, mainwin)
    window = user.open_preferences()
    user.close_preferences(window, 'Cancel')
    user.activate()

    assert ('DEBUG', 'Step: Preferences (openPrefs)') in listed(logging.DEBUG)
    user.click_menu('&Messages')
    assert 'Opened window: MessagesWindow' not in steps.recent()


# What puddletag logs


def filter_box(mainwin):
    from puddlestuff.mainwin.filterwin import FilterView

    [view] = mainwin.findChildren(FilterView)
    return view.combo.combo


def test_a_file_that_cant_be_read_is_left_out_with_a_warning(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # Synthetic: a folder with one good file, one that isn't audio and an
    # empty FLAC. menus.txt, Messages: "what it couldn't do, such as a file
    # it couldn't write [...], and why", at the warning level.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    broken = music / '02.mp3'
    broken.write_bytes(b'not audio' * 100)
    empty = music / '03.flac'
    empty.write_bytes(b'')

    load(mainwin, qtbot, user, [good])

    # The loader reads in threads: the two reports come in either order.
    qtbot.waitUntil(lambda: len(listed()) == 2)
    said = {text for level, text in listed() if level == 'WARNING'}
    [of_broken] = [text for text in said if str(broken) in text]
    [of_empty] = [text for text in said if str(empty) in text]
    assert of_broken == f"Couldn't read {broken}, so it isn't loaded: can't sync to MPEG frame"
    # The reason is mutagen's, and could be worded otherwise in another version.
    assert re.fullmatch(re.escape(f"Couldn't read {empty}, so it isn't loaded: ") + '.+', of_empty)
    assert mainwin._table.model().rowCount() == 1
    [first] = [m for m in listed.messages() if str(broken) in m.english]
    assert 'HeaderNotFoundError' in first.details()


# Extensions of the formats puddletag can't list without their header. The
# APEv2 ones (ape, mpc, wv) are listed whatever they hold.
HEADED = ('aiff', 'dff', 'dsf', 'flac', 'm4a', 'm4v', 'mp3', 'mp4', 'ogg', 'opus', 'wav', 'wma', 'wmv')


def test_empty_and_misnamed_audio_files_are_named(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Open Folder: "An audio file puddletag can't read [...] isn't
    # listed: Messages names it". Synthetic: an empty file and a text file
    # for each format.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    broken = []
    for ext in HEADED:
        for name, data in ((f'empty.{ext}', b''), (f'text.{ext}', b'This is text.\n' * 50)):
            broken.append(music / name)
            broken[-1].write_bytes(data)

    load(mainwin, qtbot, user, [good])

    assert {level for level, _ in listed()} == {'WARNING'}
    assert len(listed()) == len(broken)
    reasons = dict(text.split(", so it isn't loaded: ", 1) for _, text in listed())
    assert sorted(reasons) == sorted(f"Couldn't read {path}" for path in broken)
    assert all(reasons.values())
    assert all('Traceback' in m.details() for m in listed.messages())
    assert mainwin._table.model().rowCount() == 1


def test_files_of_other_kinds_are_left_out_silently(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Open Folder: "A file of another kind, such as a cover, a
    # playlist [...], is left out without a message [...]" Synthetic: a
    # download that has just started is the empty .part file.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    (music / 'cover.jpg').write_bytes(b'\xff\xd8\xff\xe0' + bytes(300))
    (music / 'empty.txt').write_bytes(b'')
    (music / 'list.m3u').write_bytes(b'01.mp3\n')
    (music / 'notes.txt').write_bytes(b'notes')
    (music / 'song.m4a.part').write_bytes(b'')

    load(mainwin, qtbot, user, [good])

    assert listed() == []
    assert mainwin._table.model().rowCount() == 1


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read any file')
def test_a_cover_or_playlist_it_cant_open_is_named_with_the_reason(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Open Folder: "A file of another kind, such as a cover, a
    # playlist [...], is left out without a message, unless puddletag can't
    # open it, because you have no permission to read it, say: Messages then
    # names it and says why." Synthetic: a cover and a playlist without any
    # permission, and a link to a file that is gone.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    for name in ('cover.png', 'list.m3u'):
        (music / name).write_bytes(b'synthetic')
        (music / name).chmod(0)
    os.symlink('nowhere', music / 'folder.jpg')

    load(mainwin, qtbot, user, [good])

    assert sorted(listed()) == [
        ('WARNING', f"Couldn't read {music / 'cover.png'}, so it isn't loaded: Permission denied"),
        ('WARNING', f"Couldn't read {music / 'folder.jpg'}, so it isn't loaded: No such file or directory"),
        ('WARNING', f"Couldn't read {music / 'list.m3u'}, so it isn't loaded: Permission denied"),
    ]
    assert [m.details() for m in listed.messages() if m.details()] == []
    assert mainwin._table.model().rowCount() == 1


def test_macos_companion_files_are_left_out_silently(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Open Folder: "[...] or a ``._`` file that macOS adds beside
    # a song, is left out without a message [...]" Synthetic: RFC 1740's
    # header (magic number, version, 16 bytes of filler) and 4 KB, as Mac OS
    # X writes them.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    for ext in HEADED:
        (music / f'._01.{ext}').write_bytes(bytes.fromhex('0005160700020000') + b'Mac OS X'.ljust(16) + bytes(4072))

    load(mainwin, qtbot, user, [good])

    assert listed() == []
    assert mainwin._table.model().rowCount() == 1


def test_a_raw_aac_file_named_m4a_in_a_playlist_is_named(mainwin, make_audio, tmp_path, qtbot, user, listed, dialogs):
    # menus.txt, Open Folder: "such as [...] a raw AAC file named .m4a, isn't
    # listed: Messages names it, and its details say why"; Load playlist:
    # "The playlist's files are added after the files already shown."
    # Synthetic: one second of AAC in an ADTS stream, with no MP4 around it.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    raw = tmp_path / 'raw.m4a'
    subprocess.run(
        [
            'ffmpeg',
            '-loglevel',
            'error',
            '-f',
            'lavfi',
            '-i',
            'anullsrc=r=44100:cl=mono',
            '-t',
            '1',
            '-c:a',
            'aac',
            '-f',
            'adts',
            str(raw),
        ],
        check=True,
    )
    playlist = tmp_path / 'list.m3u'
    playlist.write_text(f'{raw}\n')
    load(mainwin, qtbot, user, [good])

    dialogs.answer('QFileDialog.getOpenFileName', (str(playlist), ''))
    user.click_menu('Load &playlist')
    user.activate()

    assert listed() == [('WARNING', f"Couldn't read {raw}, so it isn't loaded: not a MP4 file")]
    assert mainwin._table.model().rowCount() == 1
    [message] = listed.messages()
    assert message.details().endswith('MP4StreamInfoError: not a MP4 file')


def test_the_filter_logs_nothing_per_file(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Messages: "Show debug messages [...] also lists the lines
    # puddletag records for a problem report": a filter's evaluation isn't
    # one of them. Synthetic files.
    music = tmp_path / 'music'
    paths = [make_audio(f'0{n}.mp3', music, title=f't{n}') for n in (1, 2, 3)]
    load(mainwin, qtbot, user, paths)

    user.click(filter_box(mainwin).lineEdit())
    user.press(Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    for char in 'title has t':
        user.press(char)
    user.press(Key.Key_Return)

    assert mainwin._table.model().rowCount() == 3
    assert not [
        m
        for m in listed.messages(logging.DEBUG)
        if m.english.startswith(('simple filter', 'has:', 'and:', 'or:', 'not:'))
    ]


def test_a_start_logs_no_config_reads(mainwin, listed):
    # menus.txt, Messages: the list holds what puddletag told you, not each
    # settings file it read. Synthetic.
    assert not [m for m in listed.messages(logging.DEBUG) if 'reading config file' in m.english]


# The whole -------------------------------------------------------------------

import mutagen  # noqa: E402

from test_startup import config_file, version_33  # noqa: E402

# menus_edited_in_2_5_0 is a fixture: "as" tells the linter it's used.
from test_startup import menus_edited_in_2_5_0 as menus_edited_in_2_5_0  # noqa: E402


@pytest.fixture
def menus_untouched_in_2_5_0(clean_profile):
    """A 2.5.0 user's menus and shortcuts files, as it installed them."""
    config_file('menus', version_33('menus'))
    config_file('shortcuts', version_33('shortcuts'))


def test_a_start_that_merges_the_menus_opens_the_window_with_a_notice(menus_edited_in_2_5_0, mainwin, qtbot):
    # menus.txt: "When a new version of puddletag changes these files, it
    # keeps your changes" and, Help, Messages: "The window opens by itself at
    # the end of start-up when there's a notice, a warning or an error among
    # its messages". The menus are
    # 2.5.0's with a synthetic hand edit.
    started(qtbot, mainwin)
    win = mainwin._messages

    assert win.isVisible()
    assert (
        'NOTICE',
        f'Merged your changes to {ls.menu_path} into version {ls.__version__}; the old file is {ls.menu_path}.bak',
    ) in rows(win)
    assert win.unread() == 0


def test_a_start_that_only_replaces_untouched_files_opens_nothing(menus_untouched_in_2_5_0, mainwin, qtbot, listed):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when there's a notice, a warning or an error among its
    # messages": replacing files nobody
    # changed is information: it opens nothing, but counts
    # ("the messages that came while the window was closed (debug messages
    # aside)"). The files are 2.5.0's own.
    started(qtbot, mainwin)

    assert not mainwin._messages.isVisible()
    assert mainwin._messages_button.badge() == str(len(listed()))
    levels = {level for level, text in listed()}
    assert 'INFO' in levels and not levels & {'NOTICE', 'WARNING', 'ERROR'}
    assert ('INFO', f'Replaced version 33 file {ls.menu_path} with version {ls.__version__}') in listed()


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_a_write_error_opens_the_window_and_keeps_the_keyboard(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt, Help, Messages: "later whenever a warning or an error comes;
    # it doesn't take the keyboard from the window you're typing in." A
    # synthetic read-only file, written from a cell.
    music = tmp_path / 'music'
    paths = [make_audio('01.flac', music, title='One'), make_audio('02.flac', music, title='Two')]
    load(mainwin, qtbot, user, paths)
    started(qtbot, mainwin)
    os.chmod(paths[0], 0o444)
    user.double_click_cell(user.cell(0, 'title'))
    user.type('New')
    user.press(Key.Key_Return)
    win = mainwin._messages

    qtbot.waitUntil(win.isVisible)
    assert ('ERROR', f"Couldn't write {paths[0]}: Permission denied") in rows(win)
    qtbot.waitUntil(mainwin.isActiveWindow)
    user.click_cell(user.cell(1, 'title'))
    user.press(Key.Key_F2)
    user.type('Next')
    user.press(Key.Key_Return)

    qtbot.waitUntil(lambda: mutagen.File(str(paths[1]))['title'] == ['Next'])
    assert mutagen.File(str(paths[0]))['title'] == ['One']


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_a_failure_to_put_right_is_one_line(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Messages: "A failure you can put right, such as a file you
    # have no permission to write to, says why in its line, and its traceback
    # is only in the log file." A synthetic read-only file, written from a
    # cell.
    music = tmp_path / 'music'
    path = make_audio('01.flac', music, title='One')
    load(mainwin, qtbot, user, [path])
    started(qtbot, mainwin)
    os.chmod(path, 0o444)
    user.double_click_cell(user.cell(0, 'title'))
    user.type('New')
    user.press(Key.Key_Return)
    win = mainwin._messages

    qtbot.waitUntil(win.isVisible)
    line = ('ERROR', f"Couldn't write {path}: Permission denied")
    assert line in rows(win)
    # The window opens with the message selected.
    assert not win.details.isVisible()
    assert win.tree.topLevelItem(rows(win).index(line)).icon(2).isNull()
    tick(user, win.debug_toggle)
    assert [m for m in listed.messages(logging.DEBUG) if 'Traceback' in m.details()] == []
    assert rows(win).count(line) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read any file')
def test_a_file_without_read_permission_is_named_with_the_reason(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Messages: "what it couldn't do ..., and why." and Open Folder:
    # "An audio file puddletag can't read [...] isn't listed: Messages names it
    # [...]". Synthetic: a good MP3 and one without any permission.
    music = tmp_path / 'music'
    good = make_audio('01.mp3', music, title='Song')
    locked = make_audio('02.mp3', music, title='Locked')
    os.chmod(locked, 0)
    load(mainwin, qtbot, user, [good])

    assert listed() == [('WARNING', f"Couldn't read {locked}, so it isn't loaded: Permission denied")]
    [message] = listed.messages()
    assert message.details() == ''
