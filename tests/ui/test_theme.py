"""The Theme on Preferences' Theme and Colours page (preferences.txt, the
section of that name): System, Light and Dark. Offscreen, where most tests
run, Qt ignores the theme asked for, as it does on a desktop it doesn't know;
the obeyed fixture stands in for one where Qt changes the colours. Synthetic
palettes and settings."""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPalette, QStyleHints
from PyQt6.QtWidgets import QApplication

from puddlestuff import theme
from puddlestuff.puddleobjects import PuddleConfig
from test_colours import READABLE, contrast, dark_palette, go_dark, page_colours, rgb
from test_colours import palette_restored as palette_restored
from test_colours import picked_pink as picked_pink
from test_preferences import buddy, button, pick_colour, saved

pytestmark = pytest.mark.ui

Role = QPalette.ColorRole
RESTART = 'The theme picked in Preferences shows the next time you start puddletag'
QT_THEME = ['-platformtheme', 'gnome']  # what Qt's QApplication takes to start with its gnome theme


@pytest.fixture(autouse=True)
def plain_start(monkeypatch):
    """puddletag started without Qt's gnome theme, having asked for no
    theme."""
    monkeypatch.setattr(theme, '_asked', 'system')
    monkeypatch.setattr(theme, '_builtin', False)


@pytest.fixture
def obeyed(monkeypatch, palette_restored):
    """A desktop where Qt changes the colours when asked."""
    light = QApplication.palette()

    def set_scheme(self, scheme):
        QApplication.setPalette(dark_palette() if scheme == Qt.ColorScheme.Dark else light)

    monkeypatch.setattr(QStyleHints, 'setColorScheme', set_scheme)


@pytest.fixture
def started_with_qts_theme(clean_profile, obeyed, monkeypatch):
    """Dark, shown by a start with Qt's gnome theme."""
    config = PuddleConfig()
    config.set('colours', 'theme', 'dark')
    config.set('colours', 'builtin_theme', True)
    monkeypatch.setattr(theme, '_asked', 'dark')
    monkeypatch.setattr(theme, '_builtin', True)
    go_dark()


@pytest.fixture
def dark_only_from_the_start(clean_profile, monkeypatch, palette_restored):
    """GNOME with a dark switch and a light GTK theme, Dark saved and shown
    by the start: Qt then changes to Light, but not back to Dark."""
    light = QApplication.palette()
    PuddleConfig().set('colours', 'theme', 'dark')
    monkeypatch.setattr(theme, '_asked', 'dark')
    go_dark()

    def set_scheme(self, scheme):
        if scheme == Qt.ColorScheme.Light:
            QApplication.setPalette(light)

    monkeypatch.setattr(QStyleHints, 'setColorScheme', set_scheme)


def theme_box(window):
    return buddy(window.stack.currentWidget(), '&Theme')


def pick(user, name):
    """Picks the theme on the Theme and Colours page and clicks OK."""
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), name)
    user.close_preferences(window)


def warnings(listed):
    """The warnings about the theme in Messages."""
    return [text for level, text in listed() if level == 'WARNING' and 'theme' in text]


def wait_for_base(qtbot, user, palette):
    """Qt tells the File-View of new colours a moment later."""
    qtbot.waitUntil(lambda: user.table.palette().color(Role.Base) == palette.color(Role.Base))


def test_theme_offers_system_light_and_dark(user, listed):
    # preferences.txt, Theme and Colours: "**System**, the default, takes your
    # desktop's. **Light** and **Dark** take Qt's own light or dark colours
    # instead".
    window = user.open_preferences('Theme and Colours')
    box = theme_box(window)
    assert [box.itemText(row) for row in range(box.count())] == ['System', 'Light', 'Dark']
    assert box.currentText() == 'System'
    user.close_preferences(window)
    assert saved('colours', 'theme') is None
    assert saved('colours', 'builtin_theme') is None
    assert warnings(listed) == []


@pytest.mark.usefixtures('obeyed')
def test_theme_shows_as_it_is_picked(user, qtbot, listed):
    # preferences.txt, Theme and Colours: "All of puddletag changes as you pick one:
    # **OK** keeps it".
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), 'Dark')
    wait_for_base(qtbot, user, dark_palette())
    assert saved('colours', 'theme') is None
    assert warnings(listed) == []
    user.close_preferences(window)
    user.wait_until_idle()
    assert user.table.palette().color(Role.Base) == dark_palette().color(Role.Base)
    assert saved('colours', 'theme') == 'dark'


@pytest.mark.parametrize('how', ['Cancel', 'Esc', 'close button'])
@pytest.mark.usefixtures('obeyed')
def test_cancel_puts_the_theme_back(user, qtbot, listed, how):
    # preferences.txt, Theme and Colours: "**Cancel** goes back to the one before."
    light = QApplication.palette()
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), 'Dark')
    wait_for_base(qtbot, user, dark_palette())
    if how == 'Cancel':
        user.close_preferences(window, 'Cancel')
    elif how == 'Esc':
        user.press(Qt.Key.Key_Escape)
    else:
        window.close()
    qtbot.waitUntil(lambda: not window.isVisible())
    wait_for_base(qtbot, user, light)
    assert saved('colours', 'theme') is None
    assert warnings(listed) == []


@pytest.mark.usefixtures('obeyed', 'picked_pink')
def test_colours_page_backgrounds_follow_the_theme_picked(user, qtbot):
    # preferences.txt, Theme and Colours: "The backgrounds below change with the theme,
    # except those you picked."; "select a row and click **Default** to go
    # back to the theme's." Pink is picked for rows 1 and 2.
    window = user.open_preferences('Theme and Colours')
    page = window.stack.currentWidget()
    pick_colour(user, qtbot, page, 3, '#010203')
    listbox = page.listbox
    user.click(listbox.viewport(), listbox.visualItemRect(listbox.item(1, 0)).center())
    user.click(button(page, 'Default'))
    before = {row: page_colours(page, row)[0] for row in (0, 1, 4)}
    user.pick(theme_box(window), 'Dark')
    qtbot.waitUntil(lambda: all(page_colours(page, row)[0] != colour for row, colour in before.items()))
    for row in before:
        assert contrast(*page_colours(page, row)) >= READABLE
    for row, colour in ((2, (255, 192, 203)), (3, (1, 2, 3))):
        background, text = page_colours(page, row)
        assert rgb(background) == colour
        assert contrast(background, text) >= READABLE
    user.close_preferences(window, 'Cancel')


def test_cancel_after_a_theme_qt_ignores_says_nothing(user, listed):
    # preferences.txt, Theme and Colours: "**Cancel** goes back to the one before."
    # Offscreen, Qt ignores the theme asked for.
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), 'Dark')
    assert warnings(listed) == []
    user.close_preferences(window, 'Cancel')
    assert warnings(listed) == []
    assert saved('colours', 'theme') is None


@pytest.mark.usefixtures('dark_only_from_the_start')
def test_cancel_that_cannot_bring_the_theme_back_says_so(user, qtbot, listed):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so." Synthetic: GNOME with a dark switch and a light GTK
    # theme.
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), 'Light')
    qtbot.waitUntil(lambda: user.table.palette().color(Role.Base) != dark_palette().color(Role.Base))
    user.close_preferences(window, 'Cancel')
    assert warnings(listed) == [RESTART]
    assert saved('colours', 'theme') == 'dark'
    assert saved('colours', 'builtin_theme') is None


@pytest.mark.usefixtures('dark_only_from_the_start')
def test_ok_on_the_saved_theme_that_cannot_come_back_says_so(user, qtbot, listed):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so." Synthetic: GNOME with a dark switch and a light GTK
    # theme.
    window = user.open_preferences('Theme and Colours')
    user.pick(theme_box(window), 'Light')
    qtbot.waitUntil(lambda: user.table.palette().color(Role.Base) != dark_palette().color(Role.Base))
    user.pick(theme_box(window), 'Dark')
    user.close_preferences(window)
    assert warnings(listed) == [RESTART]
    assert saved('colours', 'theme') == 'dark'
    assert saved('colours', 'builtin_theme') is None


@pytest.mark.usefixtures('obeyed', 'picked_pink')
def test_theme_is_kept_by_ok(user, qtbot, listed):
    # preferences.txt, Theme and Colours: "All of puddletag changes as you pick one:
    # **OK** keeps it"; "The backgrounds below change with the theme, except
    # those you picked."
    light = QApplication.palette()
    pick(user, 'Dark')
    wait_for_base(qtbot, user, dark_palette())
    assert warnings(listed) == []
    assert saved('colours', 'theme') == 'dark'
    assert rgb(user.table.model().previewBackground) == (255, 192, 203)
    assert saved('table', 'preview_color') == [255, 192, 203]

    window = user.open_preferences('Theme and Colours')
    assert theme_box(window).currentText() == 'Dark'
    user.pick(theme_box(window), 'System')
    user.close_preferences(window)
    wait_for_base(qtbot, user, light)
    assert saved('colours', 'theme') == 'system'
    assert warnings(listed) == []
    assert theme.arguments() == []


def test_theme_qt_ignores_waits_for_the_next_start(user, listed):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so." Offscreen, Qt ignores the theme asked for.
    before = QApplication.palette()
    pick(user, 'Dark')
    assert warnings(listed) == [RESTART]
    assert QApplication.palette() == before

    window = user.open_preferences('Theme and Colours')
    assert theme_box(window).currentText() == 'Dark'
    user.close_preferences(window)
    assert warnings(listed) == [RESTART]
    assert theme.arguments() == QT_THEME


def test_theme_qt_takes_but_does_not_show_keeps_the_desktops_font(user, listed, monkeypatch):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so." Qt's gnome theme, which loses the desktop's font, is
    # used only where a restart isn't enough. Synthetic: GNOME with a dark
    # switch and a light GTK theme.
    monkeypatch.setattr(QStyleHints, 'setColorScheme', lambda self, scheme: None)
    monkeypatch.setattr(QStyleHints, 'colorScheme', lambda self: Qt.ColorScheme.Dark)
    pick(user, 'Dark')
    assert warnings(listed) == [RESTART]
    assert theme.arguments() == []


@pytest.mark.usefixtures('started_with_qts_theme')
def test_system_after_a_start_with_qts_theme_waits_for_the_next_start(user, listed):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so."
    pick(user, 'System')
    assert warnings(listed) == [RESTART]
    assert QApplication.palette().color(Role.Base) == dark_palette().color(Role.Base)
    assert saved('colours', 'theme') == 'system'
    assert theme.arguments() == []


@pytest.mark.usefixtures('started_with_qts_theme')
def test_light_after_a_start_with_qts_theme_shows_at_once(user, qtbot, listed):
    # preferences.txt, Theme and Colours: "All of puddletag changes as you pick one:
    # **OK** keeps it".
    pick(user, 'Light')
    qtbot.waitUntil(lambda: user.table.palette().color(Role.Base) != dark_palette().color(Role.Base))
    assert warnings(listed) == []
    assert theme.arguments() == QT_THEME


def test_qt_too_old_for_the_theme_says_so(user, listed, monkeypatch):
    # preferences.txt, Theme and Colours: "**Light** and **Dark** need Qt 6.10 or later
    # (**Help->About Qt** shows yours): with an older one the colours may stay
    # as they are, and **Messages** says so."
    monkeypatch.setattr(theme, 'qVersion', lambda: '6.8.2')
    pick(user, 'Dark')
    too_old = [
        "Qt 6.8.2 can't show the theme picked in Preferences here; puddletag keeps its colours as they are",
    ]
    assert warnings(listed) == too_old
    theme.start()  # not said again at every start
    assert warnings(listed) == too_old
    assert theme.arguments() == []
