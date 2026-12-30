"""Colours puddletag paints itself, in a light and in a dark desktop
theme (preferences.txt, Theme and Colours): the File-View's rows with
previews, the rest of a row with a selected cell and the rows Dupe
highlight marks; the Artwork window's <keep> and <blank> pictures; the
Theme and Colours page that sets them; Extended Tags' added, edited and removed fields; and the
Tag Panel page's refused Row cell. Readable means WCAG 2.x's contrast of
at least 4.5 between a background and its text, computed here, not by
puddletag. Palettes, profiles and files are synthetic."""

import re
from collections import Counter

import pytest
from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

from puddlestuff.helperwin import ExTags
from puddlestuff.mainwin.artwork import ArtworkWidget
from puddlestuff.puddleobjects import PuddleConfig, PuddleDock
from tag_values import in_file
from test_artwork import BACK, FRONT, put
from test_bundled_plugins import tick as tick_plugins
from test_extended_tags import add_field, click_row, edit_field, open_window, row_of
from test_preferences import button, config_files, fail_tag_panel, pick_colour, saved
from test_preferences import pinned_id3_options as pinned_id3_options
from test_preferences import restored_confirmations as restored_confirmations

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Role = QPalette.ColorRole
BACKGROUND = Qt.ItemDataRole.BackgroundRole
FOREGROUND = Qt.ItemDataRole.ForegroundRole
NO_BRUSH = Qt.BrushStyle.NoBrush
READABLE = 4.5  # WCAG 2.x's contrast for text


def luminance(colour):
    """WCAG 2.x relative luminance of an opaque colour."""

    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(colour.red()) + 0.7152 * linear(colour.green()) + 0.0722 * linear(colour.blue())


def contrast(a, b):
    """WCAG 2.x contrast ratio of two colours, from 1 to 21."""
    lighter, darker = sorted((luminance(a), luminance(b)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def rgb(colour):
    return colour.getRgb()[:3]


def tinted(colour):
    """The hue a colour leans to: blue, green, red or yellow; None for a
    grey."""
    red, green, blue = rgb(colour)
    if green > max(red, blue):
        return 'green'
    if red > max(green, blue):
        return 'red'
    if blue > max(red, green):
        return 'blue'
    if min(red, green) > blue:
        return 'yellow'
    return None


def dark_palette():
    """A dark theme's palette: white text on dark greys and a blue
    selection (synthetic colours)."""
    palette = QPalette(QColor('#353535'))
    for role, name in (
        (Role.AlternateBase, '#323232'),
        (Role.Base, '#2a2a2a'),
        (Role.Highlight, '#2a82da'),
        (Role.HighlightedText, '#ffffff'),
    ):
        palette.setColor(role, QColor(name))
    return palette


def go_dark():
    """The desktop switches to its dark theme."""
    QApplication.setPalette(dark_palette())


@pytest.fixture
def palette_restored():
    """The application's palette is the whole test process's: the test's
    end puts it back."""
    palette = QApplication.palette()
    yield
    QApplication.setPalette(palette)


@pytest.fixture
def dark(palette_restored):
    """A dark desktop theme from the start. Use it through
    @pytest.mark.usefixtures('dark'), which sets it before mainwin builds
    the window."""
    go_dark()


def profile(*entries):
    """(section, key, value) entries in puddletag.conf, as an earlier
    session left them."""
    config = PuddleConfig()
    for section, key, value in entries:
        config.set(section, key, value)


@pytest.fixture
def dupe_highlight(clean_profile, monkeypatch):
    """Dupe highlight, ticked on the Plugins page in an earlier session."""
    tick_plugins(monkeypatch, 'dupe_fields')


@pytest.fixture
def extended_tags_on(clean_profile, monkeypatch):
    """The Extended Tags plugin, ticked on the Plugins page in an earlier
    session: its window is a dock."""
    tick_plugins(monkeypatch, 'extended_tags')


@pytest.fixture
def picked_pink(clean_profile):
    """Pink picked in an earlier session for rows with previews and for
    added fields (the 2.5.0 test profile's preview colour)."""
    profile(('extendedtags', 'add', [255, 192, 203]), ('table', 'preview_color', [255, 192, 203]))


@pytest.fixture
def old_defaults(clean_profile):
    """What an earlier session's OK in Preferences saved with no colour
    picked: the defaults (the values OK writes on a fresh profile)."""
    profile(
        ('extendedtags', 'add', [255, 255, 0]),
        ('extendedtags', 'edit', [0, 255, 0]),
        ('extendedtags', 'remove', [255, 0, 0]),
        ('table', 'preview_color', [192, 255, 192]),
        ('table', 'selected_color', [184, 184, 184]),
    )


def songs(make_audio, tmp_path, *artists):
    """One MP3 per artist in music/, titled T1, T2, ..."""
    return [
        make_audio(f'0{number}.mp3', tmp_path / 'music', artist=artist, title=f'T{number}')
        for number, artist in enumerate(artists, 1)
    ]


def preview(user, qtbot, row, text):
    """Preview Mode on (Ctrl+Shift+P) and text typed into the row's title.
    Enter leaves the next row's title selected."""
    user.press(Key.Key_P, Ctrl | Shift)
    user.double_click_cell(user.cell(row, 'title'))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: user.table.model().data(user.cell(row, 'title')) == text)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


def cell_colours(user, row, field):
    """A File-View cell's background (None: the theme's own) and the
    colour of its text, as the table paints a cell that isn't itself
    selected."""
    model = user.table.model()
    index = user.cell(row, field)
    text = model.data(index, FOREGROUND)
    return model.data(index, BACKGROUND), user.table.palette().color(Role.Text) if text is None else text


def item_colours(item, view):
    """A table item's background and the colour of its text."""
    text = item.foreground()
    return item.background().color(), view.palette().color(Role.Text) if text.style() == NO_BRUSH else text.color()


def sheet_colours(widget):
    """The background and text colours a widget's style sheet sets; its
    palette's text when the sheet sets none."""
    found = dict(re.findall(r'(?<![\w-])(background-color|color)\s*:\s*(#[0-9a-fA-F]{6})', widget.styleSheet()))
    return QColor(found['background-color']), QColor(found.get('color', widget.palette().color(Role.Text).name()))


def page_colours(page, row):
    """A Theme and Colours page row's colour and the colour of its text."""
    return item_colours(page.listbox.item(row, 0), page.listbox)


def artwork(user, mainwin, qtbot):
    """Windows > Artwork; its picture."""
    user.click_menu('Artwork')
    [window] = mainwin.findChildren(ArtworkWidget)
    qtbot.waitUntil(window.isVisible)
    return window.picwidget


def picture_colours(pic):
    """The shown <keep> or <blank> picture's box and text colours: the
    picture drawn at its own 200 pixels, its most common colour, then the
    next."""
    renderer = QSvgRenderer(QByteArray(pic.images[pic.currentImage]['data'].encode()))
    image = QImage(200, 200, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    counts = Counter(image.pixelColor(x, y).name() for x in range(200) for y in range(200))
    return tuple(QColor(name) for name, _ in counts.most_common(2))


# The File-View


def switch_to_dark(qtbot, mainwin):
    """The desktop switches to its dark theme; Qt tells the table a moment
    later."""
    go_dark()
    dark_base = QApplication.palette().color(Role.Base)
    qtbot.waitUntil(lambda: mainwin._table.palette().color(Role.Base) == dark_base)


@pytest.mark.usefixtures('dark')
def test_preview_row_reads_in_a_dark_theme(mainwin, qtbot, user, make_audio, tmp_path):
    # preferences.txt, Theme and Colours: "Until you pick one, each comes from your
    # desktop's theme, light or dark, with its text kept readable, and
    # changes when the theme does." menus.txt: "any values you change that differ
    # from the original will be shown as emboldened text in the File-View".
    # With no colour picked, the preview colour follows the dark theme and
    # its text reads; a plain row keeps the theme's own, and the rest of the
    # selected row looks different.
    paths = songs(make_audio, tmp_path, 'A1', 'A2', 'A3')
    model = user.load(tmp_path / 'music').model()
    preview(user, qtbot, 0, 'New')
    background, text = cell_colours(user, 0, 'title')
    palette = mainwin._table.palette()
    assert contrast(background, text) >= READABLE
    assert rgb(background) not in {rgb(palette.color(Role.Base)), rgb(palette.color(Role.AlternateBase))}
    assert model.data(user.cell(2, 'title'), BACKGROUND) is None
    assert rgb(cell_colours(user, 1, 'artist')[0]) != rgb(background)
    assert tinted(background) == 'green'
    assert in_file(paths[0])['title'] == ['T1']


def test_preview_row_follows_a_switch_to_dark(mainwin, qtbot, user, make_audio, tmp_path, palette_restored):
    # Docs silent on a switch while running; the maintainer's call: the
    # File-View follows the desktop's switch at once.
    paths = songs(make_audio, tmp_path, 'A1', 'A2', 'A3')
    model = user.load(tmp_path / 'music').model()
    preview(user, qtbot, 0, 'New')
    switch_to_dark(qtbot, mainwin)
    background, text = cell_colours(user, 0, 'title')
    palette = mainwin._table.palette()
    assert contrast(background, text) >= READABLE
    assert rgb(background) not in {rgb(palette.color(Role.Base)), rgb(palette.color(Role.AlternateBase))}
    assert model.data(user.cell(2, 'title'), BACKGROUND) is None
    assert rgb(cell_colours(user, 1, 'artist')[0]) != rgb(background)
    assert tinted(background) == 'green'
    assert in_file(paths[0])['title'] == ['T1']


@pytest.mark.usefixtures('dark')
def test_rest_of_a_selected_row_reads_in_a_dark_theme(mainwin, qtbot, user, make_audio, tmp_path):
    # Same docs as the preview row: the dark theme's colours stay readable
    # (a guard: the start-up grey already reads).
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    background, text = cell_colours(user, 0, 'artist')
    assert background is not None
    assert contrast(background, text) >= READABLE
    assert rgb(background) != rgb(mainwin._table.palette().color(Role.Base))


def test_rest_of_a_selected_row_follows_a_switch_to_dark(mainwin, qtbot, user, make_audio, tmp_path, palette_restored):
    # Docs silent on a switch while running; the maintainer's call: the
    # File-View follows the desktop's switch at once.
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    switch_to_dark(qtbot, mainwin)
    background, text = cell_colours(user, 0, 'artist')
    assert contrast(background, text) >= READABLE
    user.click_cell(user.cell(1, 'title'))
    background, text = cell_colours(user, 1, 'artist')
    assert contrast(background, text) >= READABLE


@pytest.mark.usefixtures('dark', 'dupe_highlight')
def test_dupe_highlight_reads_in_a_dark_theme(mainwin, qtbot, user, dialogs, make_audio, tmp_path):
    # plugins.txt: "**Plugins->Dupe highlight** asks for a field and colours
    # every selected file that has the same value for it as another selected
    # file."
    paths = songs(make_audio, tmp_path, 'X', 'X', 'Y')
    before = [in_file(p) for p in paths]
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    dialogs.answer('QInputDialog.getText', ('artist', True))
    user.click_menu('Dupe highlight')
    user.click_cell(user.cell(2, 'title'))
    palette = mainwin._table.palette()
    plain = cell_colours(user, 2, 'artist')[0]
    for row in (0, 1):
        background, text = cell_colours(user, row, 'title')
        assert contrast(background, text) >= READABLE
        assert rgb(background) != rgb(palette.color(Role.Base))
        assert rgb(background) != rgb(plain)
        assert tinted(background) == 'green'
    assert [in_file(p) for p in paths] == before


def test_light_theme_keeps_the_preview_and_selection_colours(mainwin, qtbot, user, make_audio, tmp_path):
    # Docs silent; the maintainer's call: in a light theme the preview row
    # is today's pale green. The rest of the selected row is a shade of the
    # selection colour, tested apart.
    songs(make_audio, tmp_path, 'A1', 'A2', 'A3')
    user.load(tmp_path / 'music')
    preview(user, qtbot, 0, 'New')
    assert rgb(cell_colours(user, 0, 'title')[0]) == (192, 255, 192)


@pytest.mark.usefixtures('dupe_highlight')
def test_dupe_highlight_keeps_its_green_in_a_light_theme(mainwin, qtbot, user, dialogs, make_audio, tmp_path):
    # Docs silent; the maintainer's call: in a light theme the highlight is
    # today's pure green.
    songs(make_audio, tmp_path, 'X', 'X', 'Y')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    dialogs.answer('QInputDialog.getText', ('artist', True))
    user.click_menu('Dupe highlight')
    user.click_cell(user.cell(2, 'title'))
    assert rgb(cell_colours(user, 0, 'title')[0]) == (0, 255, 0)


@pytest.mark.usefixtures('dark', 'picked_pink')
def test_picked_preview_colour_keeps_readable_text_in_a_dark_theme(mainwin, qtbot, user, make_audio, tmp_path):
    # preferences.txt, Theme and Colours: a colour picked there is the user's choice,
    # which wins. Docs silent on its text; the maintainer's call: where the
    # theme's text doesn't read on it, black or white does.
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    preview(user, qtbot, 0, 'New')
    background, text = cell_colours(user, 0, 'title')
    assert rgb(background) == (255, 192, 203)
    assert contrast(background, text) >= READABLE


@pytest.mark.usefixtures('dark', 'old_defaults')
def test_colours_an_earlier_ok_saved_follow_a_dark_theme(mainwin, qtbot, user, make_audio, tmp_path):
    # Docs silent; the maintainer's call: the values an earlier OK in
    # Preferences saved with no colour picked count as not saved, so they
    # follow the theme.
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    preview(user, qtbot, 0, 'New')
    background, text = cell_colours(user, 0, 'title')
    assert rgb(background) != (192, 255, 192)
    assert contrast(background, text) >= READABLE
    background, text = cell_colours(user, 1, 'artist')
    assert rgb(background) != (184, 184, 184)
    assert contrast(background, text) >= READABLE


def test_rest_of_a_selected_row_takes_the_selection_hue(mainwin, qtbot, user, make_audio, tmp_path):
    # Docs silent; the maintainer's call: the rest of a row with a selected
    # cell is 25% of the selection colour blended into the theme's
    # background, so every selected file shows in the selection's hue.
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    background, text = cell_colours(user, 0, 'artist')
    palette = mainwin._table.palette()
    highlight = palette.color(Role.Highlight)
    base = palette.color(Role.Base)
    assert tinted(background) == tinted(highlight) == 'blue'
    assert contrast(background, base) < contrast(highlight, base)
    assert contrast(background, text) >= READABLE


@pytest.mark.usefixtures('dark')
def test_rest_of_a_selected_row_takes_the_selection_hue_in_a_dark_theme(mainwin, qtbot, user, make_audio, tmp_path):
    # Docs silent; the maintainer's call: as in a light theme, a darker
    # shade of the selection colour, nearer the dark background.
    songs(make_audio, tmp_path, 'A1', 'A2')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    background, text = cell_colours(user, 0, 'artist')
    palette = mainwin._table.palette()
    highlight = palette.color(Role.Highlight)
    base = palette.color(Role.Base)
    assert tinted(background) == tinted(highlight) == 'blue'
    assert contrast(background, base) < contrast(highlight, base)
    assert contrast(background, text) >= READABLE


# The Artwork window

PLACEHOLDERS = {'<blank>': ((),), '<keep>': ((FRONT,), (BACK,))}  # each file's covers


def placeholder(name, user, mainwin, qtbot, make_audio, tmp_path):
    """Loads one file per entry of the placeholder, opens the Artwork
    window, selects the files and returns its picture, showing the
    placeholder."""
    paths = []
    for number, covers in enumerate(PLACEHOLDERS[name], 1):
        path = make_audio(f'0{number}.mp3', tmp_path / 'music', title=f'T{number}')
        put(path, *covers)
        paths.append(path)
    mainwin.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == len(paths))
    user.activate()
    pic = artwork(user, mainwin, qtbot)
    user.click_cell(user.cell(0, 'title'))
    if len(paths) > 1:
        user.click_cell(user.cell(1, 'title'), Shift)
    assert pic.images[pic.currentImage]['description'] == name
    return pic


@pytest.mark.parametrize('name', sorted(PLACEHOLDERS))
def test_placeholder_takes_the_theme_colours(name, user, mainwin, qtbot, make_audio, tmp_path):
    # tut3.txt: "If the picture should **<blank>** artwork will be removed
    # upon saving. **<keep>** will leave artwork unmodified for each file."
    # Docs silent on the picture's colours; the maintainer's call: the box
    # is the theme's Base and the text its Text.
    pic = placeholder(name, user, mainwin, qtbot, make_audio, tmp_path)

    box, text = picture_colours(pic)
    palette = QApplication.palette()
    assert (rgb(box), rgb(text)) == (rgb(palette.color(Role.Base)), rgb(palette.color(Role.Text)))


@pytest.mark.usefixtures('dark')
@pytest.mark.parametrize('name', sorted(PLACEHOLDERS))
def test_placeholder_takes_the_theme_colours_in_a_dark_theme(name, user, mainwin, qtbot, make_audio, tmp_path):
    # tut3.txt: "If the picture should **<blank>** artwork will be removed
    # upon saving. **<keep>** will leave artwork unmodified for each file."
    # Docs silent on the picture's colours; the maintainer's call: the box
    # is the theme's Base and the text its Text.
    pic = placeholder(name, user, mainwin, qtbot, make_audio, tmp_path)

    box, text = picture_colours(pic)
    palette = QApplication.palette()
    assert (rgb(box), rgb(text)) == (rgb(palette.color(Role.Base)), rgb(palette.color(Role.Text)))


def test_placeholder_follows_a_switch_to_dark(palette_restored, user, mainwin, qtbot, make_audio, tmp_path):
    # tut3.txt: "If the picture should **<blank>** artwork will be removed
    # upon saving." Docs silent on a theme switch; the maintainer's call:
    # the window follows at once and keeps what the user picked.
    pic = placeholder('<keep>', user, mainwin, qtbot, make_audio, tmp_path)
    user.click(pic.next)
    assert pic.images[pic.currentImage]['description'] == '<blank>'

    go_dark()

    palette = QApplication.palette()
    qtbot.waitUntil(lambda: rgb(picture_colours(pic)[0]) == rgb(palette.color(Role.Base)))
    assert rgb(picture_colours(pic)[1]) == rgb(palette.color(Role.Text))
    assert pic.currentImage == 1
    assert pic.images[1]['description'] == '<blank>'
    viewport = pic.label.viewport()
    assert rgb(viewport.palette().color(viewport.backgroundRole())) == rgb(palette.color(Role.Window))


# Preferences > Theme and Colours


def colours_page(user):
    """Edit > Preferences > Theme and Colours; the window and its page."""
    window = user.open_preferences('Theme and Colours')
    return window, window.stack.currentWidget()


def reads(page, row):
    background, text = page_colours(page, row)
    return contrast(background, text) >= READABLE


@pytest.mark.usefixtures('dark')
def test_colours_page_reads_in_a_dark_theme(user):
    # preferences.txt: "Until you pick one, each comes from your desktop's
    # theme, light or dark, with its text kept readable"
    window, page = colours_page(user)
    assert [reads(page, row) for row in range(5)] == [True] * 5
    assert [tinted(page_colours(page, row)[0]) for row in range(1, 5)] == ['green', 'yellow', 'green', 'red']
    assert rgb(page_colours(page, 1)[0]) != (192, 255, 192)
    user.close_preferences(window, 'Cancel')


def test_ok_saves_no_colour_nobody_picked(user):
    # preferences.txt: "Only the colours you pick are saved."
    window = user.open_preferences()
    user.close_preferences(window)
    assert [
        saved('table', 'preview_color'),
        saved('table', 'selected_color'),
        saved('extendedtags', 'add'),
        saved('extendedtags', 'edit'),
        saved('extendedtags', 'remove'),
    ] == [None] * 5


def test_ok_saves_only_the_picked_colour(user, qtbot):
    # preferences.txt: "Only the colours you pick are saved."
    window, page = colours_page(user)
    pick_colour(user, qtbot, page, 1, '#010203')
    user.close_preferences(window)
    assert saved('table', 'preview_color') == [1, 2, 3]
    assert [
        saved('table', 'selected_color'),
        saved('extendedtags', 'add'),
        saved('extendedtags', 'edit'),
        saved('extendedtags', 'remove'),
    ] == [None] * 4


@pytest.mark.usefixtures('dark', 'picked_pink')
def test_picked_colour_keeps_readable_text_on_the_page(user):
    # preferences.txt: "A colour you pick stays whatever the theme, and the
    # text on it is shown in black or white, whichever reads better."
    window, page = colours_page(user)
    for row in (1, 2):
        assert rgb(page_colours(page, row)[0]) == (255, 192, 203)
        assert reads(page, row)
    user.close_preferences(window, 'Cancel')


@pytest.mark.usefixtures('picked_pink')
def test_default_gives_back_the_theme_colour(user):
    # preferences.txt: "select a row and click Default to go back to the
    # theme's."
    window, page = colours_page(user)
    listbox = page.listbox
    user.click(listbox.viewport(), listbox.visualItemRect(listbox.item(1, 0)).center())
    user.click(button(page, 'Default'))
    assert rgb(page_colours(page, 1)[0]) == (192, 255, 192)
    user.close_preferences(window)
    assert saved('table', 'preview_color') is None
    assert saved('extendedtags', 'add') == [255, 192, 203]


@pytest.mark.usefixtures('dark', 'old_defaults')
def test_colours_an_earlier_ok_saved_follow_the_theme_on_the_page(user):
    # preferences.txt: "Only the colours you pick are saved." Synthetic
    # profile: the values an OK on a fresh profile writes.
    window, page = colours_page(user)
    old = [(184, 184, 184), (192, 255, 192), (255, 255, 0), (0, 255, 0), (255, 0, 0)]
    assert [rgb(page_colours(page, row)[0]) != old[row] for row in range(5)] == [True] * 5
    assert [reads(page, row) for row in range(5)] == [True] * 5
    user.close_preferences(window)
    assert [
        saved('table', 'selected_color'),
        saved('table', 'preview_color'),
        saved('extendedtags', 'add'),
        saved('extendedtags', 'edit'),
        saved('extendedtags', 'remove'),
    ] == [None] * 5


# Extended Tags and the Tag Panel page

STATUS = {'added': 'yellow', 'edited': 'green', 'removed': 'red'}


def open_with_status(user, qtbot, mainwin, make_audio, tmp_path, action):
    """Extended Tags on one file, with a field of the action's kind;
    returns the window, the file and the field."""
    path = make_audio('01.mp3', tmp_path / 'music', album='Album', title='T1')
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    win = open_window(user, qtbot)
    return win, path, change_field(user, qtbot, win, action)


def change_field(user, qtbot, win, action):
    """Makes a field of the action's kind in Extended Tags; returns its
    name."""
    if action == 'added':
        add_field(user, qtbot, win, 'genre', 'Rock')
        return 'genre'
    if action == 'edited':
        edit_field(user, qtbot, win, 'album', 'New')
        return 'album'
    click_row(user, win, row_of(win, 'album'))
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: win.table.item(row_of(win, 'album'), 0).background().style() != NO_BRUSH)
    return 'album'


@pytest.mark.usefixtures('dark')
@pytest.mark.parametrize('action', sorted(STATUS))
def test_extended_tags_field_reads_in_a_dark_theme(action, mainwin, user, make_audio, tmp_path, qtbot):
    # menus.txt: "Open's the Extended Tags Dialog. With it you can edit/see
    # all the supported fields in a file."; "any values you change that
    # differ from the original will be shown as emboldened text in the
    # File-View and Extended Tags dialog." preferences.txt, Theme and Colours: "Until
    # you pick one, each comes from your desktop's theme, light or dark,
    # with its text kept readable". The added, edited and removed fields
    # keep readable text on their colour.
    win, path, field = open_with_status(user, qtbot, mainwin, make_audio, tmp_path, action)
    row = row_of(win, field)
    for column in (0, 1):
        background, text = item_colours(win.table.item(row, column), win.table)
        assert contrast(background, text) >= READABLE
        assert rgb(background) != rgb(win.table.palette().color(Role.Base))
        assert tinted(background) == STATUS[action]
    user.activate(win)
    user.click(win.okcancel.cancelButton)
    assert in_file(path) == {'album': ['Album'], 'title': ['T1']}


@pytest.mark.usefixtures('dark')
def test_extended_tags_list_cell_reads_in_a_dark_theme(mainwin, user, make_audio, tmp_path, qtbot):
    # menus.txt: "any values you change that differ from the original will
    # be shown as emboldened text in the File-View and Extended Tags
    # dialog." A field whose values differ between files is a list; removed,
    # its cell keeps readable text.
    paths = [make_audio(f'0{number}.mp3', tmp_path / 'music', album='Album', title=f'T{number}') for number in (1, 2)]
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    user.click(mainwin._table.viewport(), mainwin._table.visualRect(user.cell(1, 'title')).center(), Shift)
    win = open_window(user, qtbot)
    click_row(user, win, row_of(win, 'title'))
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: win.table.item(row_of(win, 'title'), 0).background().style() != NO_BRUSH)
    combo = win.table.cellWidget(row_of(win, 'title'), 1)
    background, text = sheet_colours(combo)
    assert contrast(background, text) >= READABLE
    assert tinted(background) == 'red'
    user.activate(win)
    user.click(win.okcancel.cancelButton)
    assert [in_file(path)['title'] for path in paths] == [['T1'], ['T2']]


@pytest.mark.usefixtures('extended_tags_on', 'palette_restored')
@pytest.mark.parametrize('action', sorted(STATUS))
def test_extended_tags_tool_window_follows_a_switch_to_dark(action, mainwin, user, qtbot, make_audio, tmp_path):
    # preferences.txt, Theme and Colours: "in Extended Tags, the fields added, edited
    # and removed. Until you pick one, each comes from your desktop's theme,
    # light or dark, with its text kept readable, and changes when the theme
    # does." The bundled plugin's window stays open through the switch.
    path = make_audio('01.mp3', tmp_path / 'music', album='Album', title='T1')
    [win] = mainwin.findChildren(ExTags)
    dock = win.parent()
    while not isinstance(dock, PuddleDock):
        dock = dock.parent()
    dock.show()
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    qtbot.waitUntil(lambda: win.table.rowCount() == 2)
    field = change_field(user, qtbot, win, action)

    switch_to_dark(qtbot, mainwin)
    qtbot.waitUntil(lambda: win.table.palette().color(Role.Base) == dark_palette().color(Role.Base))

    row = row_of(win, field)
    for column in (0, 1):
        background, text = item_colours(win.table.item(row, column), win.table)
        assert contrast(background, text) >= READABLE
        assert tinted(background) == STATUS[action]
    assert in_file(path) == {'album': ['Album'], 'title': ['T1']}


@pytest.mark.usefixtures('dark')
def test_refused_row_cell_reads_in_a_dark_theme(mainwin, user, qtbot):
    # preferences.txt: "Row refers to the row number in which to show the
    # field."; "If the values on a page can't be saved (for instance a row
    # in the Tag Panel that isn't a number), a warning above the buttons
    # names the page". The cell that isn't a number keeps readable text.
    before = config_files()
    window = user.open_preferences('Tag Panel')
    fail_tag_panel(user, window)
    table = window.stack.currentWidget()._table
    qtbot.waitUntil(lambda: table.item(0, 2).text() == 'x')
    background, text = item_colours(table.item(0, 2), table)
    assert contrast(background, text) >= READABLE
    assert rgb(background) != rgb(table.palette().color(Role.Base))
    assert tinted(background) == 'red'
    user.close_preferences(window, 'Cancel')
    assert config_files() == before


def test_refused_row_cell_keeps_its_red_in_a_light_theme(mainwin, user, qtbot):
    # preferences.txt: "Row refers to the row number in which to show the
    # field." In a light theme the refused cell stays the red it was.
    window = user.open_preferences('Tag Panel')
    fail_tag_panel(user, window)
    table = window.stack.currentWidget()._table
    qtbot.waitUntil(lambda: table.item(0, 2).text() == 'x')
    background, _ = item_colours(table.item(0, 2), table)
    assert rgb(background) == (255, 0, 0)
    user.close_preferences(window, 'Cancel')


@pytest.mark.usefixtures('dark', 'picked_pink')
def test_picked_field_colour_keeps_readable_text_in_a_dark_theme(mainwin, user, make_audio, tmp_path, qtbot):
    # preferences.txt, Theme and Colours: "A colour you pick stays whatever the theme,
    # and the text on it is shown in black or white, whichever reads
    # better." A colour picked in an earlier session is kept as picked.
    win, path, field = open_with_status(user, qtbot, mainwin, make_audio, tmp_path, 'added')
    row = row_of(win, field)
    for column in (0, 1):
        background, text = item_colours(win.table.item(row, column), win.table)
        assert rgb(background) == (255, 192, 203)
        assert contrast(background, text) >= READABLE
    user.activate(win)
    user.click(win.okcancel.cancelButton)
    assert in_file(path) == {'album': ['Album'], 'title': ['T1']}


@pytest.mark.usefixtures('dark')
def test_picked_colour_keeps_readable_text_in_a_list_cell(mainwin, user, make_audio, tmp_path, qtbot):
    # preferences.txt, Theme and Colours: "A colour you pick stays whatever the theme,
    # and the text on it is shown in black or white, whichever reads
    # better." A field whose values differ between files is a list; removed,
    # its cell takes the colour picked for removed fields. Synthetic profile:
    # pink, on which the dark theme's white text doesn't read.
    profile(('extendedtags', 'remove', [255, 192, 203]))
    paths = [make_audio(f'0{number}.mp3', tmp_path / 'music', album='Album', title=f'T{number}') for number in (1, 2)]
    user.load(tmp_path / 'music')
    user.click_cell(user.cell(0, 'title'))
    user.click(mainwin._table.viewport(), mainwin._table.visualRect(user.cell(1, 'title')).center(), Shift)
    win = open_window(user, qtbot)
    click_row(user, win, row_of(win, 'title'))
    user.press(Key.Key_Delete)
    qtbot.waitUntil(lambda: win.table.item(row_of(win, 'title'), 0).background().style() != NO_BRUSH)
    background, text = sheet_colours(win.table.cellWidget(row_of(win, 'title'), 1))
    assert rgb(background) == (255, 192, 203)
    assert rgb(text) == (0, 0, 0)
    assert contrast(background, text) >= READABLE
    user.activate(win)
    user.click(win.okcancel.cancelButton)
    assert [in_file(path)['title'] for path in paths] == [['T1'], ['T2']]
