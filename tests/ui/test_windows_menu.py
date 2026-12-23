"""The Windows menu and the main window's layout, used as menus.txt
describes them: each tool window shown and hidden from the Windows menu,
the layout kept from one session to the next, Lock Layout's key, Reset
Layout, and the window fitting the screen. Synthetic files and keys.
"""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PyQt6.QtGui import QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QApplication, QDockWidget, QMenu, QToolBar, QWidget

from puddlestuff import audioinfo
from puddlestuff.constants import QT_CONFIG, USER_SHORTCUTS
from puddlestuff.mainwin.tagpanel import FrameCombo, savesettings
from puddlestuff.puddleobjects import PuddleConfig

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier


def docks(win):
    """The window's tool windows by name."""
    return {dock.objectName(): dock for dock in win.findChildren(QDockWidget)}


def shown(win):
    return sorted(name for name, dock in docks(win).items() if dock.isVisible())


def toggle(user, name):
    """Windows > name, clicked with the main window active."""
    user.activate()
    user.click_menu(name)


def double_click_title(user, dock):
    """Double-clicks the tool window's title bar, as a user does to float it
    or dock it again."""
    user.double_click(dock, QPoint(dock.width() // 2, 5))


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def wheel(widget, notches):
    """Turns the mouse wheel over the widget: positive notches roll it up,
    away from the user. The desktop sends the wheel to the widget under the
    pointer, whether it has the focus or not."""
    pos = QPointF(widget.rect().center())
    event = QWheelEvent(pos, QPointF(widget.mapToGlobal(pos)), QPoint(0, 0), QPoint(0, 120 * notches),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


# The Filter's F3 and menu toggles are tested in
# test_filter_panel.py::test_panel_shown_and_hidden, and the Tag Sources
# window's in
# test_tag_sources.py::test_windows_menu_shows_and_hides_the_window.

DOCK_DOCS = {
    'Actions': 'menus.txt: "Actions: Shows the Actions dialog as a tool window."',
    'Artwork': 'menus.txt: "Artwork: Shows the Artwork window with which you can edit album art."',
    'Filesystem': 'menus.txt: "Filesystem: Displays the filesystem window which lists directories."',
    'Functions': 'menus.txt: "Functions: Shows the Functions dialog as a tool window."',
    'Mass Tagging': 'menus.txt: "Mass Tagging: See the Masstagging Tutorial for more info."',
    'Stored Tags': 'menus.txt: "Stored Tags: The Stored Tags dialog displays the Tags of the '
                   'currently selected files as stored on disk."',
    'Tag Panel': 'menus.txt: "Tag Panel: Select some files, fill in some text and save the '
                 'changes (File->Save)."',
}


def windows_menu(mainwin):
    [menu] = [m for m in mainwin.menuBar().findChildren(QMenu) if m.title() == '&Windows']
    return menu


def test_windows_menu_lists_the_tool_windows_then_reset_layout(mainwin):
    # menus.txt's Windows headings are Filter (F3), Tag Panel, Artwork,
    # Filesystem, Tag Sources, Stored Tags, Mass Tagging, Functions, Actions
    # and Reset Layout. The test checks the menu's own names and order.
    menu = windows_menu(mainwin)
    entries = [a for a in menu.actions() if not a.isSeparator()]
    assert [(a.text(), a.shortcut().toString()) for a in entries] == [
        ('Filter', 'F3'), ('Tag Panel', ''), ('Artwork', ''), ('Filesystem', ''),
        ('Tag Sources', ''), ('Stored Tags', ''), ('Mass Tagging', ''),
        ('Functions', ''), ('Actions', ''), ('&Reset Layout', '')]
    assert all(a.isCheckable() for a in entries[:-1])
    assert not entries[-1].isCheckable()
    actions = menu.actions()
    assert actions[actions.index(entries[-1]) - 1].isSeparator()


def test_fresh_start_shows_the_filesystem_filter_and_tag_panel(mainwin, user):
    # tut3.txt: "Artwork isn't shown by default". The docs don't say which
    # others are; this is what puddletag does.
    assert shown(mainwin) == ['Filesystem', 'Filter', 'Tag Panel']
    for name, dock in docks(mainwin).items():
        assert user.action(name).isChecked() == dock.isVisible(), name


@pytest.mark.parametrize('name', sorted(DOCK_DOCS))
def test_windows_menu_shows_and_hides_the_dock(mainwin, user, qtbot, name):
    # Each window's menus.txt line is in DOCK_DOCS.
    dock = docks(mainwin)[name]
    action = user.action(name)
    before = dock.isVisible()
    toggle(user, name)
    qtbot.waitUntil(lambda: dock.isVisible() != before)
    assert action.isChecked() == (not before)
    toggle(user, name)
    qtbot.waitUntil(lambda: dock.isVisible() == before)
    assert action.isChecked() == before


def test_showing_a_dock_keeps_the_others(mainwin, user, qtbot):
    # The docs don't say; this is what puddletag does: showing the Stored
    # Tags leaves the other windows shown, and the Stored Tags on the left.
    toggle(user, 'Stored Tags')
    stored = docks(mainwin)['Stored Tags']
    qtbot.waitUntil(stored.isVisible)
    assert shown(mainwin) == ['Filesystem', 'Filter', 'Stored Tags', 'Tag Panel']
    assert mainwin.dockWidgetArea(stored) == Qt.DockWidgetArea.LeftDockWidgetArea


# The layout after a restart


def double_click_window_title(dock):
    """A floating tool window's title bar is the window system's, which hands
    Qt the double-click as a non-client event."""
    pos = QPoint(dock.width() // 2, -5)
    QApplication.sendEvent(dock, QMouseEvent(QEvent.Type.NonClientAreaMouseButtonDblClick, QPointF(pos),
                                             QPointF(dock.mapToGlobal(pos)), Qt.MouseButton.LeftButton,
                                             Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def test_hidden_and_shown_docks_stay_so_after_a_restart(mainwin, user, qtbot, restart):
    # news.txt: "Not everything moves around when resizing puddletag anymore
    # and the layout is saved from the previous session."
    toggle(user, 'Filesystem')
    qtbot.waitUntil(lambda: not docks(mainwin)['Filesystem'].isVisible())
    toggle(user, 'Stored Tags')
    qtbot.waitUntil(docks(mainwin)['Stored Tags'].isVisible)

    win = restart()
    user2 = type(user)(qtbot, win)
    assert shown(win) == ['Filter', 'Stored Tags', 'Tag Panel']
    assert not user2.action('Filesystem').isChecked()
    assert user2.action('Stored Tags').isChecked()


def test_floated_dock_stays_floating_after_a_restart(mainwin, user, qtbot, restart):
    # news.txt: "The main window's layout in addition to its size is now
    # saved."
    user.activate()
    fs = docks(mainwin)['Filesystem']
    double_click_title(user, fs)
    qtbot.waitUntil(fs.isFloating)

    win = restart()
    fs2 = docks(win)['Filesystem']
    assert fs2.isFloating()
    assert fs2.isVisible()
    assert [name for name, dock in docks(win).items() if dock.isFloating()] == ['Filesystem']


def test_double_click_docks_a_floating_window_again(mainwin, user, qtbot):
    # The docs don't say; this is what puddletag does (#867: "there is not
    # button to force it to [re-dock]"). news.txt: "The main window's layout
    # in addition to its size is now saved."
    user.activate()
    fs = docks(mainwin)['Filesystem']
    double_click_title(user, fs)
    qtbot.waitUntil(fs.isFloating)

    user.activate(fs)
    double_click_window_title(fs)
    qtbot.waitUntil(lambda: not fs.isFloating())
    assert mainwin.dockWidgetArea(fs) == Qt.DockWidgetArea.LeftDockWidgetArea


def test_hidden_dock_shown_after_a_restart_returns_to_its_area(mainwin, user, qtbot, restart):
    # The docs don't say; this is what puddletag does (#768: "if you
    # close/hide the Logs window ... and then show it again, it will appear
    # where it was before", here with the Stored Tags window). news.txt:
    # "Not everything moves around when resizing puddletag anymore and the
    # layout is saved from the previous session."
    toggle(user, 'Stored Tags')
    qtbot.waitUntil(docks(mainwin)['Stored Tags'].isVisible)
    toggle(user, 'Stored Tags')
    qtbot.waitUntil(lambda: not docks(mainwin)['Stored Tags'].isVisible())

    win = restart()
    user2 = type(user)(qtbot, win)
    user2.activate()
    user2.click_menu('Stored Tags')
    stored = docks(win)['Stored Tags']
    qtbot.waitUntil(stored.isVisible)
    assert win.dockWidgetArea(stored) == Qt.DockWidgetArea.LeftDockWidgetArea


# Artwork above or below another tool window

ARTWORK_GROWS = pytest.mark.xfail(strict=True, reason='#139: Artwork takes a share of the extra height')

ORDERS = [('Artwork', 'Stored Tags'), ('Stored Tags', 'Artwork')]


def heights(win):
    return {name: docks(win)[name].height() for name in ['Artwork', 'Stored Tags']}


def drag_border(win, order, by, qtbot):
    """Drags the border between the two stacked windows down by pixels."""
    upper, lower = [docks(win)[name].geometry() for name in order]
    start = QPoint(upper.center().x(), (upper.bottom() + lower.top()) // 2)
    before = heights(win)
    qtbot.mousePress(win, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(win, start + QPoint(0, by))
    qtbot.waitUntil(lambda: heights(win) != before)
    qtbot.mouseRelease(win, Qt.MouseButton.LeftButton, pos=start + QPoint(0, by))


def taller_artwork(win, order, by, qtbot):
    """Drags the border so that Artwork gets by pixels taller."""
    drag_border(win, order, by if order[0] == 'Artwork' else -by, qtbot)


def stacked(win, user, qtbot, order):
    """#139: "Put "Stored tags" and "Artwork" panels one on top of another.
    (No matter which is top) Resize them so "Stored tags" takes the maximum
    height it can." The window is 900 pixels high."""
    for name in order:
        toggle(user, name)
        qtbot.waitUntil(docks(win)[name].isVisible)
    upper, lower = [docks(win)[name] for name in order]
    # Stands in for the user dragging the windows there, which the offscreen
    # platform doesn't carry out.
    win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, upper)
    win.splitDockWidget(upper, lower, Qt.Orientation.Vertical)
    win.resize(1200, 900)
    taller_artwork(win, order, 50, qtbot)
    taller_artwork(win, order, -600, qtbot)
    artwork = docks(win)['Artwork']
    assert artwork.height() == artwork.minimumSizeHint().height()


def fits(win, order):
    """Whether the lower window starts below the upper one and ends where
    the file list does."""
    upper, lower = [docks(win)[name].geometry() for name in order]
    return upper.bottom() < lower.top() and lower.bottom() == win.centralWidget().geometry().bottom()


@ARTWORK_GROWS
@pytest.mark.parametrize('order', ORDERS)
def test_artwork_keeps_its_height_when_the_window_grows(mainwin, user, qtbot, order):
    # #139: "when decreasing window height, the "Stored tags" panels is
    # reduced (good) BUT when increasing window height, the "Artwork" panel
    # height is increased (bad)."
    stacked(mainwin, user, qtbot, order)
    before = heights(mainwin)
    mainwin.resize(1200, 800)
    assert heights(mainwin) == {'Artwork': before['Artwork'], 'Stored Tags': before['Stored Tags'] - 100}
    mainwin.resize(1200, 1300)
    assert heights(mainwin) == {'Artwork': before['Artwork'], 'Stored Tags': before['Stored Tags'] + 400}
    assert fits(mainwin, order)


@ARTWORK_GROWS
@pytest.mark.parametrize('order', ORDERS)
def test_artwork_made_taller_keeps_that_height(mainwin, user, qtbot, order):
    # #139, with Artwork dragged taller for a larger picture of the cover.
    stacked(mainwin, user, qtbot, order)
    smallest = heights(mainwin)
    taller_artwork(mainwin, order, 150, qtbot)
    assert heights(mainwin) == {'Artwork': smallest['Artwork'] + 150, 'Stored Tags': smallest['Stored Tags'] - 150}
    mainwin.resize(1200, 1300)
    assert heights(mainwin) == {'Artwork': smallest['Artwork'] + 150, 'Stored Tags': smallest['Stored Tags'] + 250}
    assert fits(mainwin, order)


@ARTWORK_GROWS
@pytest.mark.parametrize('order', ORDERS)
def test_artwork_keeps_its_height_after_a_restart(mainwin, user, qtbot, restart, order):
    # #139: "When you restart puddletag, or simply change its size, panels
    # resizing is wrong."
    stacked(mainwin, user, qtbot, order)
    mainwin.resize(1200, 650)
    before = heights(mainwin)
    win = restart()
    assert heights(win) == before
    win.resize(1200, 1050)
    assert heights(win) == {'Artwork': before['Artwork'], 'Stored Tags': before['Stored Tags'] + 400}
    assert fits(win, order)


def test_artwork_alone_fills_its_side(mainwin, user, qtbot):
    # The docs don't say; this is what puddletag does.
    toggle(user, 'Artwork')
    artwork = docks(mainwin)['Artwork']
    qtbot.waitUntil(artwork.isVisible)
    mainwin.resize(1200, 900)
    before = artwork.height()
    mainwin.resize(1200, 1300)
    assert artwork.height() == before + 400


@pytest.fixture
def font_restored():
    """The application's font is the whole test process's."""
    font = QApplication.font()
    yield
    QApplication.setFont(font)


def set_larger_font():
    """The desktop's font, 8 points larger."""
    font = QApplication.font()
    font.setPointSize(font.pointSize() + 8)
    QApplication.setFont(font)


@pytest.mark.parametrize('order', ORDERS)
def test_layout_fits_with_a_larger_font_after_a_restart(font_restored, mainwin, user, qtbot, restart, order):
    # The docs don't say; this is what puddletag does: Artwork, saved at its
    # smallest, gets the height the larger font needs.
    stacked(mainwin, user, qtbot, order)
    before = heights(mainwin)
    set_larger_font()
    win = restart()
    qtbot.waitUntil(lambda: heights(win)['Artwork'] > before['Artwork'])
    qtbot.waitUntil(lambda: fits(win, order))


@pytest.mark.parametrize('order', ORDERS)
def test_layout_fits_when_the_font_gets_larger(font_restored, mainwin, user, qtbot, order):
    # The docs don't say; this is what puddletag does when the desktop's
    # font changes while it runs.
    stacked(mainwin, user, qtbot, order)
    before = heights(mainwin)
    set_larger_font()
    qtbot.waitUntil(lambda: heights(mainwin)['Artwork'] > before['Artwork'])
    qtbot.waitUntil(lambda: fits(mainwin, order))


# Lock Layout


@pytest.fixture
def lock_key(clean_profile):
    """A key for Lock Layout, set in Preferences > Shortcuts in an earlier
    session: preferences.txt: "With this panel you can edit the keyboard
    shortcuts of any menu item in puddletag." Ctrl+L is synthetic; no other
    command uses it."""
    saved = PuddleConfig(USER_SHORTCUTS)
    saved.set('info', 'version', 1)
    saved.set('commands', '&Lock Layout', 'Ctrl+L')


def lock_with_key(mainwin, user, qtbot):
    user.activate()
    mainwin._table.setFocus()
    user.press(Key.Key_L, Ctrl)
    qtbot.waitUntil(lambda: all(type(d.titleBarWidget()) is QWidget for d in docks(mainwin).values()))


def test_lock_layout_key_locks_the_docks(lock_key, mainwin, user, qtbot):
    # The docs don't say what locking does; this is what puddletag does.
    lock_with_key(mainwin, user, qtbot)
    # A hidden dock's blank title bar has not been laid out yet.
    assert all(d.titleBarWidget().height() == 0 for d in docks(mainwin).values() if d.isVisible())


def test_locked_dock_does_not_float(lock_key, mainwin, user, qtbot):
    # The docs don't say; this is what puddletag does.
    lock_with_key(mainwin, user, qtbot)
    fs = docks(mainwin)['Filesystem']
    user.double_click(fs, QPoint(fs.width() // 2, 2))
    qtbot.wait(100)
    assert not fs.isFloating()
    toggle(user, 'Filesystem')
    qtbot.waitUntil(lambda: not fs.isVisible())


def test_layout_is_unlocked_after_a_restart(lock_key, mainwin, user, qtbot, restart):
    # The docs don't say; this is what puddletag does: the lock isn't saved.
    lock_with_key(mainwin, user, qtbot)
    win = restart()
    assert all(d.titleBarWidget() is None for d in docks(win).values())


# The window fitting the screen


def test_three_right_docks_fit_the_screen(mainwin, user, qtbot):
    # The docs don't say; this is what puddletag does. #768: "the window ...
    # resizes to be too big ... and also loses the maximize button", after
    # showing "Tag Sources", "Functions" and "Actions".
    for name in ['Tag Sources', 'Functions', 'Actions']:
        toggle(user, name)
        qtbot.waitUntil(docks(mainwin)[name].isVisible)
    assert mainwin.minimumSizeHint().height() <= QApplication.primaryScreen().availableGeometry().height()
    # Qt reports a tab only between shown windows
    toggle(user, 'Mass Tagging')
    qtbot.waitUntil(docks(mainwin)['Mass Tagging'].isVisible)
    assert mainwin.tabifiedDockWidgets(docks(mainwin)['Functions']) == [docks(mainwin)['Actions']]
    assert mainwin.tabifiedDockWidgets(docks(mainwin)['Tag Sources']) == [docks(mainwin)['Mass Tagging']]


def test_layout_saved_in_an_earlier_session_keeps_its_windows_out_of_the_default_tabs(mainwin, user, qtbot, restart):
    # news.txt: "the layout is saved from the previous session." Actions,
    # moved to the left side, stays out of the tabs the first start makes.
    left = Qt.DockWidgetArea.LeftDockWidgetArea
    for name in ['Functions', 'Actions']:
        toggle(user, name)
        qtbot.waitUntil(docks(mainwin)[name].isVisible)
    actions = docks(mainwin)['Actions']
    # Stands in for the user dragging the window there, which the offscreen
    # platform doesn't carry out.
    mainwin.addDockWidget(left, actions)
    qtbot.waitUntil(lambda: mainwin.dockWidgetArea(actions) == left)

    win = restart()
    actions = docks(win)['Actions']
    assert win.dockWidgetArea(actions) == left
    assert actions.isVisible()
    assert actions not in win.tabifiedDockWidgets(docks(win)['Functions'])


@pytest.fixture
def tall_panel(clean_profile):
    """40 one-field rows in the Tag Panel, as Edit > Preferences > Tag Panel
    saves them in an earlier session (synthetic fields field1..field39 after
    Title)."""
    rows = {row: [(f'Field {row}', f'field{row}')] for row in range(1, 40)}
    rows[0] = [('&Title', 'title')]
    savesettings(rows)


def test_long_tag_panel_fits_the_screen(tall_panel, mainwin):
    # menus.txt: "Tag Panel: ... Configure the fields in
    # Edit->Preferences->Tag Panel". #1092: "It is impossible for me to look
    # at the Filesystem because I cannot scroll".
    assert mainwin.minimumSizeHint().height() <= QApplication.primaryScreen().availableGeometry().height()


def test_long_tag_panel_scrolls_to_its_last_field(tall_panel, mainwin, qtbot):
    # #1092: "I cannot scroll". The panel's last field can be scrolled to.
    panel = mainwin.findChild(FrameCombo)
    scroll = panel.parentWidget().parentWidget()
    combo = panel.combos['field39']
    scroll.ensureWidgetVisible(combo)
    viewport = scroll.viewport()
    qtbot.waitUntil(lambda: viewport.rect().contains(combo.mapTo(viewport, combo.rect().center())))


def title_field(mainwin, make_audio, tmp_path, qtbot, user):
    """Three synthetic MP3s loaded and the first selected: returns their paths
    and the Tag Panel's Title field."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{n}.mp3', music, title=f'Title {n}') for n in range(1, 4)]
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 3)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    combo = mainwin.findChild(FrameCombo).combos['title']
    qtbot.waitUntil(lambda: combo.isEnabled() and combo.currentText() == 'Title 1')
    return paths, combo


def test_wheel_over_a_tag_panel_field_keeps_its_value(mainwin, make_audio, tmp_path, qtbot, user):
    # tut1.txt: "To remove a field, change the text to <blank> and the
    # field'll be removed upon saving." tut3.txt: "Each field's list holds
    # <keep>, <blank> and the values the selected files have: pick one to
    # give it to all of them." #1094: the wheel should not change a field "so
    # that it cannot be executed unintentionally".
    paths, combo = title_field(mainwin, make_audio, tmp_path, qtbot, user)
    wheel(combo, 1)
    assert combo.currentText() == 'Title 1'
    user.activate()
    user.press(Key.Key_S, Ctrl)
    qtbot.waitUntil(lambda: in_file(paths[0]).get('title') == ['Title 1'])
    assert mainwin._table.model().taginfo[0]['title'] == ['Title 1']


def test_wheel_over_a_clicked_tag_panel_field_changes_its_value(mainwin, make_audio, tmp_path, qtbot, user):
    # tut3.txt: "pick one to give it to all of them." Once the user has
    # clicked a field, it takes the wheel.
    paths, combo = title_field(mainwin, make_audio, tmp_path, qtbot, user)
    user.click(combo.lineEdit())
    wheel(combo, 1)
    assert combo.currentText() == '<blank>'


# Reset Layout

LEFT = Qt.DockWidgetArea.LeftDockWidgetArea
RIGHT = Qt.DockWidgetArea.RightDockWidgetArea


def toolbar(win):
    [bar] = win.findChildren(QToolBar)
    return bar


def layout(win):
    """{tool window: (its area, whether it's shown, whether it floats)},
    and the toolbar's (area, shown) under 'toolbar'."""
    found = {name: (win.dockWidgetArea(dock), dock.isVisible(), dock.isFloating())
             for name, dock in docks(win).items()}
    found['toolbar'] = (win.toolBarArea(toolbar(win)), toolbar(win).isVisible())
    return found


def reset_layout(user):
    """Windows > Reset Layout, clicked with the main window active."""
    user.activate()
    user.click_menu('&Reset Layout')


def right_hand_tabs(win, user, qtbot):
    """Shows the four right-hand tool windows from the Windows menu (Qt
    reports a tab only between shown windows) and returns the windows
    sharing Functions' and Tag Sources' places as tabs."""
    for name in ['Actions', 'Functions', 'Mass Tagging', 'Tag Sources']:
        if not docks(win)[name].isVisible():
            toggle(user, name)
            qtbot.waitUntil(docks(win)[name].isVisible)
    return {name: [d.objectName() for d in win.tabifiedDockWidgets(docks(win)[name])]
            for name in ['Functions', 'Tag Sources']}


def saved_layout():
    """Whether qt.conf holds a layout for the next start."""
    return QSettings(QT_CONFIG, QSettings.Format.IniFormat).contains('main/state')


class SyntheticWindow(QWidget):
    """A tool window's widget, added after start-up as a music library's
    window is (synthetic)."""

    def __init__(self, parent=None, status=None):
        super().__init__(parent)
        self.emits = []
        self.receives = []


@pytest.fixture
def extended_tags_plugin(clean_profile):
    """The Extended Tags plugin ticked on the Plugins page in an earlier
    session. Name it before mainwin."""
    PuddleConfig().set('plugins', 'to_load', ['extended_tags'])


def test_reset_layout_docks_a_floating_window(mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." #762: "I think a fix can
    # be some button to re-dock the windows".
    before = layout(mainwin)
    user.activate()
    fs = docks(mainwin)['Filesystem']
    double_click_title(user, fs)
    qtbot.waitUntil(fs.isFloating)

    reset_layout(user)
    qtbot.waitUntil(lambda: not fs.isFloating())

    assert mainwin.dockWidgetArea(fs) == LEFT
    assert fs.isVisible()
    assert layout(mainwin) == before
    assert user.action('Filesystem').isChecked()


def test_reset_layout_puts_every_window_back(mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." CHANGELOG (3.0.0b1,
    # #768): "On a fresh profile, Tag Sources and Mass Tagging share their
    # place as tabs, and so do Functions and Actions".
    before = layout(mainwin)
    toggle(user, 'Filesystem')
    qtbot.waitUntil(lambda: not docks(mainwin)['Filesystem'].isVisible())
    for name in ['Stored Tags', 'Artwork', 'Actions']:
        toggle(user, name)
        qtbot.waitUntil(docks(mainwin)[name].isVisible)
    # Stands in for the user dragging the window there, which the offscreen
    # platform doesn't carry out.
    actions = docks(mainwin)['Actions']
    mainwin.addDockWidget(LEFT, actions)
    qtbot.waitUntil(lambda: mainwin.dockWidgetArea(actions) == LEFT)
    # A stand-in for dragging the toolbar.
    mainwin.addToolBar(Qt.ToolBarArea.LeftToolBarArea, toolbar(mainwin))
    # The Toolbar entry of the window's right-click menu, which the test's
    # right-click doesn't open (probed).
    toolbar(mainwin).toggleViewAction().trigger()
    qtbot.waitUntil(lambda: not toolbar(mainwin).isVisible())
    assert layout(mainwin) != before

    reset_layout(user)
    qtbot.waitUntil(lambda: layout(mainwin) == before)

    assert layout(mainwin) == before
    assert right_hand_tabs(mainwin, user, qtbot) == {'Functions': ['Actions'], 'Tag Sources': ['Mass Tagging']}


def test_reset_layout_forgets_the_saved_layout_at_once(mainwin, user, qtbot, restart):
    # menus.txt (Reset Layout): "The layout you had is forgotten at once, so
    # puddletag starts with this one next time, even if it doesn't close
    # normally."
    user.activate()
    double_click_title(user, docks(mainwin)['Filesystem'])
    qtbot.waitUntil(docks(mainwin)['Filesystem'].isFloating)
    win = restart()
    user2 = type(user)(qtbot, win)
    fs2 = docks(win)['Filesystem']
    assert fs2.isFloating()
    assert saved_layout()

    reset_layout(user2)
    qtbot.waitUntil(lambda: not fs2.isFloating())

    assert win.dockWidgetArea(fs2) == LEFT
    assert not saved_layout()


def test_layout_after_a_reset_is_kept_after_a_restart(mainwin, user, qtbot, restart):
    # menus.txt (Reset Layout): "The layout you had is forgotten at once, so
    # puddletag starts with this one next time, even if it doesn't close
    # normally."
    before = layout(mainwin)
    user.activate()
    fs = docks(mainwin)['Filesystem']
    double_click_title(user, fs)
    qtbot.waitUntil(fs.isFloating)
    reset_layout(user)
    qtbot.waitUntil(lambda: not fs.isFloating())

    win = restart()

    assert layout(win) == before


def test_reset_layout_keeps_the_lock(lock_key, mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." The docs don't say what
    # happens to a locked layout; as the maintainer decided, it stays locked.
    user.activate()
    fs = docks(mainwin)['Filesystem']
    double_click_title(user, fs)
    qtbot.waitUntil(fs.isFloating)
    lock_with_key(mainwin, user, qtbot)

    reset_layout(user)
    qtbot.waitUntil(lambda: not fs.isFloating())

    assert mainwin.dockWidgetArea(fs) == LEFT
    assert fs.isVisible()
    assert all(type(d.titleBarWidget()) is QWidget for d in docks(mainwin).values())


def test_reset_layout_docks_a_plugin_window(extended_tags_plugin, mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." plugins.txt: "**Extended
    # Tags**: the Extended Tags dialog as a tool window (Windows->Extended
    # Tags)."
    before = layout(mainwin)
    toggle(user, 'Extended Tags')
    ext = docks(mainwin)['Extended Tags']
    qtbot.waitUntil(ext.isVisible)
    user.activate()
    double_click_title(user, ext)
    qtbot.waitUntil(ext.isFloating)

    reset_layout(user)
    qtbot.waitUntil(lambda: layout(mainwin) == before)

    assert layout(mainwin) == before


def test_reset_layout_docks_a_window_added_later(mainwin, user, qtbot):
    # menus.txt (Reset Layout): "Puts the tool windows back as puddletag
    # first lays them out: each docked in its place, shown or hidden as on a
    # first start, and the toolbar back at the top." Synthetic: the window
    # stands in for a music library's, which comes through addDock once
    # Tools > Import Music Library... loads one. No library can load in the
    # tests, and a loaded one gets no window today: Qt refuses the place
    # addDock is given.
    mainwin.addDock('Synthetic Window', SyntheticWindow, RIGHT)
    window = docks(mainwin)['Synthetic Window']
    qtbot.waitUntil(window.isVisible)
    user.activate()
    double_click_title(user, window)
    qtbot.waitUntil(window.isFloating)

    reset_layout(user)
    qtbot.waitUntil(lambda: not window.isFloating())

    assert (mainwin.dockWidgetArea(window), window.isVisible()) == (RIGHT, True)
