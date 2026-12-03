"""The Messages window and what it lists (menus.txt, Help, Messages):
every message puddletag gives, at its level, from start-up to the last
command; the window opening by itself, the status bar's icon counting
what came while it was closed, and Help > Messages. Messages and files
are synthetic.
"""
import logging
import os
import threading

import pytest
from PyQt6.QtCore import QCoreApplication, Qt, QT_TRANSLATE_NOOP, QTranslator
from PyQt6.QtWidgets import QApplication, QStyle, QStyleOptionButton

from puddlestuff import loadshortcuts as ls
from puddlestuff import messages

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
    return [(logging.getLevelName(tree.topLevelItem(i).data(0, LEVEL)), tree.topLevelItem(i).text(1))
            for i in range(tree.topLevelItemCount())]


def icon(window, row):
    """The name of the Qt icon the row shows, or None."""
    shown = window.tree.topLevelItem(row).icon(0)
    if shown.isNull():
        return None
    image = shown.pixmap(16, 16).toImage()
    for name, pixmap in ICONS.items():
        if QApplication.style().standardIcon(pixmap).pixmap(16, 16).toImage() == image:
            return name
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

from test_error_hook import error_hook, error_message, synthetic_error  # noqa: E402

from PyQt6.QtWidgets import QWidget  # noqa: E402

from puddlestuff import about, steps  # noqa: E402


def click_row(user, window, text):
    """Clicks the row with this text."""
    [item] = [window.tree.topLevelItem(i) for i in range(window.tree.topLevelItemCount())
              if window.tree.topLevelItem(i).text(1) == text]
    viewport = window.tree.viewport()
    user.click(viewport, window.tree.visualItemRect(item).center())


def selected(window):
    item = window.tree.currentItem()
    return item.text(1) if item else None


def unread_is(mainwin, qtbot, text):
    qtbot.waitUntil(lambda: mainwin._messages_button.text() == text)


def test_help_messages_lists_the_sessions_messages(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started, oldest first ... An icon shows how much each one matters: a
    # blue **i** for something you should know, a yellow **!** for a warning
    # and a red sign for an error; plain information, such as what a tag
    # source looked up, has none."
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.info('Synthetic information')
    messages.notice('Synthetic notice')
    logging.warning('Synthetic warning')
    qtbot.waitUntil(win.isVisible)
    logging.error('Synthetic error')
    qtbot.waitUntil(lambda: len(rows(win)) == 4)
    user.click(win.close_button)
    assert not win.isVisible()

    user.click_menu('&Messages')

    assert rows(win) == [('INFO', 'Synthetic information'), ('NOTICE', 'Synthetic notice'),
                         ('WARNING', 'Synthetic warning'), ('ERROR', 'Synthetic error')]
    assert [icon(win, i) for i in range(4)] == [None, 'Information', 'Warning', 'Critical']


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
    # menus.txt, Help, Messages: "Click a message to see its details below
    # the list, such as the error behind it."
    started(qtbot, mainwin)
    win = mainwin._messages
    logging.info('Synthetic information')
    try:
        raise ValueError('synthetic error')
    except ValueError:
        logging.exception('Synthetic failure')
    qtbot.waitUntil(win.isVisible)
    qtbot.waitUntil(lambda: len(rows(win)) == 2)

    click_row(user, win, 'Synthetic failure')
    assert win.details.toPlainText().startswith('Traceback')
    assert win.details.toPlainText().rstrip().endswith('ValueError: synthetic error')
    click_row(user, win, 'Synthetic information')
    assert win.details.toPlainText() == ''


def test_a_start_with_only_information_opens_nothing(info_at_start, mainwin, user, qtbot, listed):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when a message there has an icon ... the number beside it
    # counts the messages with an icon": information has none.
    started(qtbot, mainwin)

    assert not mainwin._messages.isVisible()
    assert mainwin._messages_button.text() == ''
    assert ('INFO', 'Synthetic information') in listed()
    user.click_menu('&Messages')
    assert ('INFO', 'Synthetic information') in rows(mainwin._messages)


def test_a_start_with_a_notice_opens_the_window(notice_at_start, mainwin, qtbot):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when a message there has an icon, and later whenever a warning
    # or an error comes; it doesn't take the keyboard from the window you're
    # typing in."
    started(qtbot, mainwin)
    win = mainwin._messages

    assert win.isVisible()
    assert ('NOTICE', 'Synthetic notice') in rows(win)
    assert win.unread() == 0
    qtbot.waitUntil(lambda: QApplication.activeWindow() is mainwin)


def test_a_notice_at_every_start_opens_the_window(notice_at_start, mainwin, user, qtbot, restart):
    # menus.txt, Help, Messages: "The window opens by itself at the end of
    # start-up when a message there has an icon, and later whenever a warning
    # or an error comes".
    started(qtbot, mainwin)
    user.click(mainwin._messages.close_button)

    new = restart()
    started(qtbot, new)

    assert new._messages.isVisible()
    assert ('NOTICE', 'Synthetic notice') in rows(new._messages)
    assert new._messages.unread() == 0


def test_two_notices_count_two_and_opening_reads_them(mainwin, user, qtbot):
    # menus.txt, Help, Messages: "The icon at the left end of the status bar
    # opens it too: the number beside it counts the messages with an icon
    # that came while the window was closed."
    started(qtbot, mainwin)
    messages.notice('Synthetic first notice')
    messages.notice('Synthetic second notice')
    unread_is(mainwin, qtbot, '2')
    assert not mainwin._messages.isVisible()

    user.click(mainwin._messages_button)

    assert mainwin._messages.isVisible()
    assert mainwin._messages_button.text() == ''
    assert mainwin._messages.unread() == 0


@pytest.mark.parametrize('level, text', [(logging.WARNING, 'Synthetic warning'),
                                         (logging.ERROR, 'Synthetic error')])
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


def test_information_after_the_start_is_listed_quietly(mainwin, user, qtbot):
    # menus.txt, Help, Messages: the window opens for a warning or an error,
    # and the number counts "the messages with an icon": information has
    # none, so it is listed and nothing else happens.
    started(qtbot, mainwin)
    logging.info('Synthetic information')
    messages.notice('Synthetic notice')
    unread_is(mainwin, qtbot, '1')
    assert not mainwin._messages.isVisible()

    user.click(mainwin._messages_button)

    assert rows(mainwin._messages) == [('INFO', 'Synthetic information'), ('NOTICE', 'Synthetic notice')]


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
    monkeypatch.setattr(about, 'AboutPuddletag', synthetic_error)

    user.click_menu('About puddletag')
    box = error_message(qtbot)
    user.click([b for b in box.buttons() if b.text() == 'Close'][0])
    qtbot.waitUntil(lambda: not box.isVisible())

    win = mainwin._messages
    assert not win.isVisible()
    assert mainwin._messages_button.text() == ''
    user.activate()
    user.click_menu('&Messages')
    text = "puddletag ran into an error it didn't expect: ValueError: synthetic error"
    assert ('ERROR', text) in rows(win)
    click_row(user, win, text)
    assert win.details.toPlainText().startswith('Traceback')


def test_the_icon_is_at_the_left_end_of_the_status_bar(mainwin, qtbot):
    # menus.txt, Help, Messages: "The icon at the left end of the status bar
    # opens it too".
    started(qtbot, mainwin)
    bar = mainwin.statusBar()
    children = [w for w in bar.findChildren(QWidget) if w.isVisibleTo(bar) and w.parent() is bar]

    assert mainwin._messages_button in children
    assert min(children, key=lambda w: w.x()) is mainwin._messages_button


def test_steps_are_logged_at_debug(mainwin, user, qtbot, listed):
    # menus.txt, Help, Messages: "**Show debug messages** ... also lists the
    # lines puddletag records for a problem report."
    started(qtbot, mainwin)
    window = user.open_preferences()
    user.close_preferences(window, 'Cancel')
    user.activate()

    assert ('DEBUG', 'Step: Preferences (openPrefs)') in listed(logging.DEBUG)
    user.click_menu('&Messages')
    assert 'Opened window: Messages' not in steps.recent()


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
    assert sorted(listed()) == sorted([
        ('WARNING', f"Couldn't read {broken}, so it isn't loaded"),
        ('WARNING', f"Couldn't read {empty}, so it isn't loaded"),
    ])
    assert mainwin._table.model().rowCount() == 1
    [first] = [m for m in listed.messages() if str(broken) in m.english]
    assert 'HeaderNotFoundError' in first.details()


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
    assert not [m for m in listed.messages(logging.DEBUG)
                if m.english.startswith(('simple filter', 'has:', 'and:', 'or:', 'not:'))]


def test_a_start_logs_no_config_reads(mainwin, listed):
    # menus.txt, Messages: the list holds what puddletag told you, not each
    # settings file it read. Synthetic.
    assert not [m for m in listed.messages(logging.DEBUG) if 'reading config file' in m.english]
