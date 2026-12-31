"""The Tag Sources window, used as tut4.txt and tagsources.txt describe
it: select the files, Search, pick an album, check the previews, Write.
A synthetic tag source stands in for the web ones, so nothing goes to
the network; the real sources' parsing is tested on its own. Synthetic
files, albums and images.
"""

import gzip
import json
import logging
import threading
import time
from pathlib import Path

import mutagen.id3
import pytest
from PyQt6.QtCore import QBuffer, QIODevice, QModelIndex, QObject, QPoint, Qt, QTimer, QTranslator, QUrl, pyqtSlot
from PyQt6.QtGui import QDesktopServices, QImage
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyleOptionViewItem,
    QToolButton,
)

from puddlestuff import audioinfo, messages, tagsources
from puddlestuff.constants import CHECKBOX, COMBO, CONFIGDIR, SPINBOX, TEXT
from puddlestuff.mainwin.tagsources import SimpleDialog, SortOptionEditor
from puddlestuff.puddleobjects import PuddleConfig
from puddlestuff.tagsources import CDDB, RetrievalError, SubmissionError, discogs, musicbrainz, write_log
from tag_values import in_file

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Yes = QMessageBox.StandardButton.Yes


class Synthetic:
    """A tag source written as tagsources.txt's example plugin writes one:
    search gets the selected files grouped by album, then by artist, and
    returns albums whose tracks retrieve fetches when the user picks one.
    A test changes the instance's albums, tracks and errors."""

    group_by = ['album', 'artist']
    name = 'Synthetic'

    def __init__(self):
        self.albums = [
            ({'#id': 'alpha', 'album': 'Alpha', 'artist': 'Band', 'year': '1999'}, []),
            ({'#id': 'zeta', 'album': 'Zeta', 'artist': 'Band'}, []),
        ]
        # The error the next search or retrieve raises, once.
        self.errors = {}
        # (position of the file among the selected ones, track) pairs: search
        # then returns one album whose tracks match those files exactly.
        self.exact = []
        self.keywords = []
        self.retrieved = []
        self.searches = []
        self.tracks = {
            'alpha': [{'title': 'One', 'track': '1'}, {'title': 'Two', 'track': '2'}, {'title': 'Three', 'track': '3'}],
            'zeta': [{'title': 'Z1', 'track': '1'}, {'title': 'Z2', 'track': '2'}, {'title': 'Z3', 'track': '3'}],
        }

    def fail(self, step):
        error = self.errors.pop(step, None)
        if error:
            raise error

    def keyword_search(self, text):
        self.keywords.append(text)
        self.fail('search')
        return [(dict(info), list(tracks)) for info, tracks in self.albums]

    def search(self, album, artists):
        write_log(f'Synthetic search: {album}')
        self.searches.append((album, {artist: len(files) for artist, files in artists.items()}))
        self.fail('search')
        if self.exact:
            files = [f for group in artists.values() for f in group]
            tracks = [dict(track, **{'#exact': files[position]}) for position, track in self.exact]
            return [({'#id': 'alpha', 'album': 'Alpha', 'artist': 'Band'}, tracks)]
        return [(dict(info), list(tracks)) for info, tracks in self.albums]

    def retrieve(self, info):
        self.retrieved.append(info['#id'])
        self.fail('retrieve')
        return info, [dict(track) for track in self.tracks[info['#id']]]


@pytest.fixture(autouse=True)
def synthetic(clean_profile):
    """Adds the synthetic source to the list the Tag Sources window builds
    its sources from, as puddletag adds a plugin's tag sources. Autouse, so
    it runs before mainwin builds the window. The window's module holds the
    list object itself, so it's changed in place, then restored."""
    saved = list(tagsources.tagsources)
    tagsources.tagsources.append(Synthetic)
    yield
    tagsources.tagsources[:] = saved


ALBUM = [{'album': 'Alpha', 'artist': 'Band', 'title': f'Old {n}'} for n in (1, 2, 3)]


def png(width):
    """A real PNG; the width tells images apart."""
    picture = QImage(width, 1, QImage.Format.Format_RGB32)
    picture.fill(0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, 'PNG')
    return bytes(buffer.data())


def covers(path):
    """The file's covers as mutagen reads them: (description, data)."""
    return [(p.desc, p.data) for p in mutagen.id3.ID3(str(path)).getall('APIC')]


def previews(mainwin):
    return [dict(audio.preview) for audio in mainwin._table.model().taginfo]


def the_source():
    """The window's instance of the synthetic source."""
    from puddlestuff.puddletag import status

    [source] = [s for s in status['initialized_tagsources'] if isinstance(s, Synthetic)]
    return source


def tag_sources_window():
    from puddlestuff.puddletag import status

    return status['dialogs']['Tag Sources']


def load(mainwin, make_audio, tmp_path, qtbot, user, tags=ALBUM, cover=None, select=True):
    """Loads one MP3 per dict of tags, opens the Tag Sources window from the
    Windows menu, picks the synthetic source and selects every file. cover:
    image data the first file holds before it's loaded."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{n}.mp3', music, **t) for n, t in enumerate(tags, 1)]
    if cover:
        tag = mutagen.id3.ID3(str(paths[0]))
        tag.add(mutagen.id3.APIC(encoding=3, mime='image/png', type=3, desc='Old', data=cover))
        tag.save()
    user.load(music, files=paths)
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    user.pick(window.sourcelist, 'Synthetic')
    user.activate()
    if select:
        user.click_cell(user.cell(0, 'title'))
        user.press(Key.Key_A, Ctrl)
    return window, paths


def albums(window):
    """The album list's rows, as shown."""
    model = window.listbox.model()
    return [model.index(row, 0, QModelIndex()).data() for row in range(model.rowCount(QModelIndex()))]


def search(user, qtbot, window, count=2):
    """Clicks Search and waits for the albums."""
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and len(albums(window)) == count)


def album_index(window, album):
    [row] = [row for row, shown in enumerate(albums(window)) if f' - {album}' in shown]
    return window.listbox.model().index(row, 0, QModelIndex())


def click_album(user, window, album):
    tree = window.listbox
    user.click(tree.viewport(), tree.visualRect(album_index(window, album)).center())


def button(window, text):
    [found] = [b for b in window.findChildren(QPushButton) if b.text() == text]
    return found


def box(window, text):
    [found] = [b for b in window.findChildren(QCheckBox) if b.text() == text]
    return found


def type_fields(user, window, text):
    """Replaces the Fields box's text by typing."""
    [label] = [label for label in window.findChildren(QLabel) if label.text() == '&Fields']
    user.click(label.buddy())
    user.press(Key.Key_A, Ctrl)
    user.type(text)


def pick_sort(user, qtbot, window, text):
    """Right-clicks the album list's header and picks a sort option
    (preferences.txt). The menu runs its own event loop, so the pick waits
    on a timer, as conftest's right_click does. Returns the menu's items."""
    header = window.listbox.header()
    shown = []

    def choose(tries=100):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: choose(tries - 1))
            return
        shown.append([action.text() for action in menu.actions()])
        [action] = [action for action in menu.actions() if action.text() == text]
        user.click(menu, menu.actionGeometry(action).center())

    QTimer.singleShot(0, choose)
    top = header.window()
    qtbot.mouseMove(top.windowHandle(), QPoint(5, 5))
    qtbot.mouseClick(
        top.windowHandle(),
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
        header.mapTo(top, header.rect().center()),
    )
    user.activate()
    assert shown, 'no menu opened'
    return shown[0]


def the_status():
    from puddlestuff.puddletag import status

    return status


# The steps tut4.txt describes.


def alpha_preview(title, track):
    return {'album': 'Alpha', 'artist': 'Band', 'title': title, 'track': track, 'year': '1999'}


ALPHA_PREVIEWS = [alpha_preview('One', '1'), alpha_preview('Two', '2'), alpha_preview('Three', '3')]
ALPHA_FILES = [
    {'album': ['Alpha'], 'artist': ['Band'], 'title': [title], 'track': [track], 'year': ['1999']}
    for title, track in (('One', '1'), ('Two', '2'), ('Three', '3'))
]


def picked_alpha(mainwin, make_audio, tmp_path, qtbot, user, tracks=None):
    """The steps tut4.txt describes: select the files, Search, pick Alpha.
    Returns once all three previews are shown."""
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()
    if tracks is not None:
        source.tracks['alpha'] = tracks
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    expected = ALPHA_PREVIEWS if tracks is None else ALPHA_PREVIEWS[: len(tracks)] + [{}] * (3 - len(tracks))
    qtbot.waitUntil(lambda: previews(mainwin) == expected)
    return window, paths, source


def test_windows_menu_shows_and_hides_the_window(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt: "Shows/Hides the Tag Sources dialog." (synthetic files)
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    assert window.isVisible()

    user.click_menu('Tag Sources')

    qtbot.waitUntil(lambda: not window.isVisible())


def test_search_looks_up_the_selected_files_album_and_artists(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Select all the files in an album you want to tag.
    # Click on Search. The album's tag's will then be used to poll the tag
    # sources." (synthetic files and source)
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()

    search(user, qtbot, window)

    assert source.searches == [('Alpha', {'Band': 3})]
    assert source.keywords == []
    assert albums(window) == ['Band - Alpha', 'Band - Zeta']
    assert window.label.text() == 'Searching complete.'


def test_search_box_text_is_searched_instead_of_the_files(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "If the Search Box has *any* text, it'll be used to
    # search with instead of the selected files." (synthetic files and source)
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()

    user.click(window.searchEdit)
    user.type('Band;Alpha')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and len(albums(window)) == 2)

    assert source.keywords == ['Band;Alpha']
    assert source.searches == []


def test_search_with_nothing_selected_asks_for_files(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does. (synthetic files)
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    source = the_source()
    # Loading selects the first row; a click on the empty area below the
    # rows deselects it.
    user.activate()
    viewport = user.table.viewport()
    user.click(viewport, QPoint(viewport.width() // 2, viewport.height() - 5))
    qtbot.waitUntil(lambda: the_status()['selectedrows'] == [])

    user.click(window.searchButton)

    qtbot.waitUntil(lambda: window.label.text() == '<b>Select some files or enter search parameters.</b>')
    assert source.searches == []
    assert albums(window) == []


def test_picking_an_album_previews_its_tracks_in_file_order(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt step 7: "Select the correct (or any really) album from the
    # Tag Sources dialog. Retrieved metadata now be matched to the selected
    # files." Step 8: "The matching process will "connect" each file to a
    # retrieved track. Going from track 1 to the end." Step 9: "puddletag
    # will now be in **Preview Mode**." (synthetic files and source)
    window, paths, source = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)

    assert previews(mainwin) == ALPHA_PREVIEWS
    assert the_status()['previewmode']
    assert source.retrieved == ['alpha']
    assert [user.cell(n, 'title').data() for n in range(3)] == ['One', 'Two', 'Three']
    assert in_file(paths[0])['title'] == ['Old 1']


def test_write_saves_the_previews_to_every_file(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt step 11: "Use **Write** on the Tag Sources dialog or **Write
    # Previews** from the Preview Mode menu to save the changes to file."
    # (#364; synthetic files and source)
    window, paths, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)

    user.click(button(window, '&Write'))

    qtbot.waitUntil(lambda: in_file(paths[2])['title'] == ['Three'])
    assert [in_file(path) for path in paths] == ALPHA_FILES
    assert previews(mainwin) == [{}, {}, {}]
    assert not the_status()['previewmode']
    assert window.label.text() == '<b>Tags were written.</b>'


def test_write_previews_from_the_preview_mode_menu(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt step 11: "Use **Write** on the Tag Sources dialog or **Write
    # Previews** from the Preview Mode menu to save the changes to file."
    # (synthetic files and source)
    window, paths, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)

    user.click_menu('&Write Previews')

    qtbot.waitUntil(lambda: in_file(paths[2])['title'] == ['Three'])
    assert [in_file(path) for path in paths] == ALPHA_FILES


def test_picking_a_track_previews_it_on_the_selected_file(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt step 10: "You can tag individual tracks by selecting the
    # track in the File-View and then clicking on the corresponding track in
    # the Tag Source's track list." (synthetic files and source)
    window, _, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)
    tree = window.listbox
    # The album click leaves the focus on the Search button, so the keyboard
    # can't expand it: click its arrow, left of the row.
    rect = tree.visualRect(album_index(window, 'Alpha'))
    user.click(tree.viewport(), QPoint(rect.left() - tree.indentation() // 2, rect.center().y()))
    qtbot.waitUntil(lambda: tree.isExpanded(album_index(window, 'Alpha')))
    user.activate()
    # Row 2 holds Three's preview; picking track 2 replaces it with Two's.
    user.click_cell(user.cell(2, 'title'))
    track = tree.model().index(1, 0, album_index(window, 'Alpha'))

    user.click(tree.viewport(), tree.visualRect(track).center())

    qtbot.waitUntil(lambda: previews(mainwin)[2] == alpha_preview('Two', '2'))
    assert previews(mainwin)[:2] == ALPHA_PREVIEWS[:2]


def test_files_beyond_the_last_track_get_nothing(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt step 8: "The matching process will "connect" each file to a
    # retrieved track. Going from track 1 to the end." The docs don't say
    # what happens past the last track; this is what puddletag does.
    # (synthetic files and source)
    tracks = [{'title': 'One', 'track': '1'}, {'title': 'Two', 'track': '2'}]

    picked_alpha(mainwin, make_audio, tmp_path, qtbot, user, tracks)

    assert previews(mainwin) == [alpha_preview('One', '1'), alpha_preview('Two', '2'), {}]


def test_clear_preview_exits_preview_mode(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # tagsources.txt: "Clear preview does as it says and exits preview
    # mode." (synthetic files and source)
    window, paths, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)
    dialogs.answer('QMessageBox.question', Yes)

    user.click(button(window, 'Clea&r preview'))

    qtbot.waitUntil(lambda: previews(mainwin) == [{}, {}, {}])
    assert not the_status()['previewmode']
    assert [in_file(path)['title'] for path in paths] == [[f'Old {n}'] for n in (1, 2, 3)]


def test_album_tracks_are_retrieved_once(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Lists the retrieved albums. Click on an album to
    # retrieve metadata." The docs don't say what a second click does; this
    # is what puddletag does (#686). (synthetic files and source)
    window, _, source = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)

    click_album(user, window, 'Alpha')
    user.wait_until_idle()

    model = window.listbox.model()
    alpha = album_index(window, 'Alpha')
    assert source.retrieved == ['alpha']
    assert model.rowCount(alpha) == 3
    assert model.index(0, 0, alpha).data() == '1 - One'
    assert albums(window)[0] == 'Band - Alpha [3]'


# The Fields box, Update empty fields only and covers.

UPDATE_EMPTY = 'Update empty fields only.'


def with_genre(source):
    """Every track of Alpha carries the genre Pop."""
    source.tracks['alpha'] = [dict(track, genre='Pop') for track in source.tracks['alpha']]


def write_all(user, qtbot, window, paths, titles):
    """Clicks Write and waits until the files hold the titles."""
    user.activate()
    user.click(button(window, '&Write'))
    qtbot.waitUntil(lambda: [in_file(path).get('title') for path in paths] == [[t] for t in titles])


def test_fields_box_writes_only_the_listed_fields(mainwin, make_audio, tmp_path, qtbot, user):
    # "Enter a comma separated list of fields to retrieve only those field.
    # Eg. artist, title, album, genre" (tut4.txt). Synthetic album and tracks.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    with_genre(the_source())
    type_fields(user, window, 'title, genre')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    expected = [{'genre': 'Pop', 'title': title} for title in ('One', 'Two', 'Three')]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)
    write_all(user, qtbot, window, paths, ('One', 'Two', 'Three'))
    assert in_file(paths[0]) == {'album': ['Alpha'], 'artist': ['Band'], 'genre': ['Pop'], 'title': ['One']}


def test_fields_box_tilde_writes_all_but_the_listed_fields(mainwin, make_audio, tmp_path, qtbot, user):
    # "use the tilde character ("~") followed by a comma delimited list of
    # fields you'd like to exclude ... if you entered ~genre,album and the Tag
    # Source returned a tag with artist, title, album, track, genre fields.
    # Only the artist, title, track fields would be written to the files"
    # (tut4.txt). Synthetic album and tracks.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    with_genre(the_source())
    type_fields(user, window, '~genre,album')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    expected = [
        {'artist': 'Band', 'title': title, 'track': str(n), 'year': '1999'}
        for n, title in enumerate(('One', 'Two', 'Three'), 1)
    ]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)


def test_update_empty_fields_only_keeps_values_in_the_files(mainwin, make_audio, tmp_path, qtbot, user):
    # "Check this box and only fields that aren't already in the file will
    # get updated." (tagsources.txt) and "If you want to prevent existing
    # values from being overwritten ensure Update empty fields only is
    # checked." (tut4.txt). Synthetic files, album and tracks.
    tags = [
        {'album': 'Alpha', 'artist': 'Band', 'title': 'Mine'},
        {'album': 'Alpha', 'artist': 'Band'},
        {'album': 'Alpha', 'artist': 'Band', 'genre': 'Rock'},
    ]
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags)
    with_genre(the_source())
    user.click(box(window, UPDATE_EMPTY))
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    expected = [
        {'genre': 'Pop', 'track': '1', 'year': '1999'},
        {'genre': 'Pop', 'title': 'Two', 'track': '2', 'year': '1999'},
        {'title': 'Three', 'track': '3', 'year': '1999'},
    ]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)
    write_all(user, qtbot, window, paths, ('Mine', 'Two', 'Three'))
    assert in_file(paths[0])['title'] == ['Mine']
    assert in_file(paths[2])['genre'] == ['Rock']


def test_update_empty_fields_only_after_another_album(mainwin, make_audio, tmp_path, qtbot, user):
    # "Check this box and only fields that aren't already in the file will
    # get updated." (tagsources.txt). Synthetic files and albums: the files
    # have no title or track, so Alpha previews both again after Zeta's.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, [{'album': 'Alpha', 'artist': 'Band'}] * 3)
    user.click(box(window, UPDATE_EMPTY))
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: [p.get('title') for p in previews(mainwin)] == ['One', 'Two', 'Three'])
    click_album(user, window, 'Zeta')
    qtbot.waitUntil(lambda: [p.get('title') for p in previews(mainwin)] == ['Z1', 'Z2', 'Z3'])
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: [p.get('title') for p in previews(mainwin)] == ['One', 'Two', 'Three'])
    assert previews(mainwin) == [
        {'title': title, 'track': str(n), 'year': '1999'} for n, title in enumerate(('One', 'Two', 'Three'), 1)
    ]


def test_update_empty_fields_only_with_exact_matches(mainwin, make_audio, tmp_path, qtbot, user):
    # "Check this box and only fields that aren't already in the file will
    # get updated." (tagsources.txt). Synthetic files and matches, given for
    # the last file first.
    tags = [
        {'album': 'Alpha', 'artist': 'Band', 'title': 'T1'},
        {'album': 'Alpha', 'artist': 'Band'},
        {'album': 'Alpha', 'artist': 'Band', 'genre': 'Rock'},
    ]
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags)
    the_source().exact = [
        (position, {'artist': 'New', 'genre': 'G', 'title': f'E{position}'}) for position in (2, 1, 0)
    ]
    type_fields(user, window, 'artist, title')
    user.click(box(window, UPDATE_EMPTY))
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: previews(mainwin) == [{}, {'title': 'E1'}, {'title': 'E2'}])


def test_fields_box_retrieves_only_the_cover(mainwin, make_audio, tmp_path, qtbot, user):
    # "Enter a comma separated list of fields to retrieve only those field"
    # (tut4.txt) and the Fields box's tooltip: "Eg ~composer, __image will
    # write all fields but the composer and __image fields." (#402).
    # Synthetic album and image.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums[0][0]['__image'] = [{'data': png(9)}]
    type_fields(user, window, '__image')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: [sorted(p) for p in previews(mainwin)] == [['__image']] * 3)
    write_all(user, qtbot, window, paths, ('Old 1', 'Old 2', 'Old 3'))
    qtbot.waitUntil(lambda: all(covers(path) == [('', png(9))] for path in paths))
    for path in paths:
        [image] = audioinfo.Tag(str(path)).images
        assert (image['mime'], image['imagetype']) == ('image/png', 3)
    assert [in_file(path)['title'] for path in paths] == [[f'Old {n}'] for n in (1, 2, 3)]


@pytest.mark.parametrize('automatic', [False, True])
def test_source_that_leaves_only_the_cover(automatic, mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt, Apple Music: "**Retrieve only the cover, no tags**:
    # writes the cover and leaves the files' tags as they are, whatever the
    # **Fields** box lists." Synthetic album, files and image.
    tags = [{'album': 'Alpha', 'artist': 'Band', 'title': t} for t in ('One', 'Two', 'Three')]
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags=tags)
    source = the_source()
    source.only_fields = ['__image']
    source.albums[0][0]['__image'] = [{'data': png(9)}]
    type_fields(user, window, '~__image')
    if automatic:
        user.click(box(window, 'Automatically retrieve matches.'))
        user.click(window.searchButton)
    else:
        search(user, qtbot, window)
        click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: [sorted(p) for p in previews(mainwin)] == [['__image']] * 3)


def test_fields_without_the_cover_keep_the_files_cover(mainwin, make_audio, tmp_path, qtbot, user):
    # "Enter a comma separated list of fields to retrieve only those field.
    # Eg. artist, title, album, genre" (tut4.txt), so the cover isn't
    # touched (#383). Synthetic album and image.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, cover=png(5))
    type_fields(user, window, 'artist, title')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: [p.get('title') for p in previews(mainwin)] == ['One', 'Two', 'Three'])
    write_all(user, qtbot, window, paths, ('One', 'Two', 'Three'))
    assert covers(paths[0]) == [('Old', png(5))]
    assert in_file(paths[0])['title'] == ['One']


def test_exact_matches_keep_the_files_cover(mainwin, make_audio, tmp_path, qtbot, user):
    # "Enter a comma separated list of fields to retrieve only those field.
    # Eg. artist, title, album, genre" (tut4.txt) and "Lookups are done by
    # album, but you can select metadata by track too." (tagsources.txt):
    # the path AcoustID takes (#383). Synthetic files, matches and image.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, cover=png(5))
    the_source().exact = [(position, {'artist': 'New', 'title': f'E{position}'}) for position in (0, 1, 2)]
    type_fields(user, window, 'artist, title')
    search(user, qtbot, window, 1)
    qtbot.waitUntil(lambda: previews(mainwin) == [{'artist': 'New', 'title': f'E{n}'} for n in (0, 1, 2)])
    model = window.listbox.model()
    parent = album_index(window, 'Alpha')
    assert [model.index(n, 0, parent).data(Qt.ItemDataRole.CheckStateRole) for n in (0, 1, 2)] == [
        Qt.CheckState.Checked
    ] * 3
    write_all(user, qtbot, window, paths, ('E0', 'E1', 'E2'))
    assert covers(paths[0]) == [('Old', png(5))]


# Errors and the lines a source writes to the log.


def logs_text():
    return '\n'.join(message.text() for message in messages.session.messages())


def fail_to_search(user, qtbot, window, error, label):
    """Makes the next search raise the error, clicks Search and waits for the
    label to show the failure."""
    the_source().errors['search'] = error
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: bool(window.searchButton.isEnabled() and window.label.text() == label))


def fail_to_retrieve(user, qtbot, window, error, label):
    """Searches, makes the next retrieval raise the error, clicks Alpha and
    waits for the label to show the failure."""
    search(user, qtbot, window)
    the_source().errors['retrieve'] = error
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: window.label.text() == label)


def test_search_error_is_shown_in_the_window(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # The docs don't say what the window does when a search fails; this is what
    # puddletag does. tagsources.txt's example plugin: "Raise
    # puddlestuff.tagsources.RetrievalError if an error occurs. It accepts a
    # message as its only argument (may be html), which the Tag Sources
    # window shows." Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_search(
        user, qtbot, window, RetrievalError('<b>Synthetic failure</b>'), 'An error occurred: <b>Synthetic failure</b>'
    )
    assert albums(window) == []
    assert window.searchButton.isEnabled()
    assert dialogs.calls == []


def test_unhandled_search_error_is_shown_in_the_window(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # The docs don't say; this is what puddletag does (Messages lists it).
    # Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_search(user, qtbot, window, RuntimeError('Synthetic crash'), 'An unhandled error occurred: Synthetic crash')
    assert albums(window) == []
    assert window.searchButton.isEnabled()
    assert dialogs.calls == []


def test_long_message_wraps_in_the_window(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say how the window shows a long message; the maintainer
    # decided it wraps, so the window keeps its width (Discogs' message about
    # its token is about 200 characters). Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    width, narrowest = mainwin.width(), window.minimumSizeHint().width()
    text = ' '.join(['Synthetic failure'] * 12)
    fail_to_search(user, qtbot, window, RetrievalError(text), f'An error occurred: {text}')
    assert window.minimumSizeHint().width() <= narrowest
    user.wait_until_idle()
    assert mainwin.width() == width


def test_message_can_be_selected(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; the maintainer decided the message can be selected
    # and copied, since Discogs' holds the address where a token is made.
    # Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_search(user, qtbot, window, RetrievalError('Synthetic failure'), 'An error occurred: Synthetic failure')
    label = window.label
    user.double_click(label, QPoint(label.fontMetrics().horizontalAdvance('A'), label.height() // 2))
    assert label.selectedText() == 'An'


def test_retrieval_error_is_shown_and_the_album_can_be_retried(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say what a failed retrieval does; this is what puddletag
    # does. tagsources.txt's example plugin: "Raise
    # puddlestuff.tagsources.RetrievalError if an error occurs." Synthetic
    # source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()
    fail_to_retrieve(user, qtbot, window, RetrievalError('Synthetic failure'), 'An error occurred: Synthetic failure')
    assert previews(mainwin) == [{}, {}, {}]
    assert [in_file(p)['title'] for p in paths] == [['Old 1'], ['Old 2'], ['Old 3']]

    # The error reaches the label from the worker thread before the thread
    # ends, and the album list stays disabled until then.
    qtbot.waitUntil(window.listbox.isEnabled)
    click_album(user, window, 'Alpha')
    expected = [
        {'album': 'Alpha', 'artist': 'Band', 'title': title, 'track': track, 'year': '1999'}
        for title, track in (('One', '1'), ('Two', '2'), ('Three', '3'))
    ]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)
    assert source.retrieved == ['alpha', 'alpha']
    assert window.label.text() == 'Retrieval complete.'


def test_unhandled_retrieval_error_is_shown_in_the_window(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does (Messages lists it).
    # Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_retrieve(
        user, qtbot, window, RuntimeError('Synthetic crash'), 'An unhandled error occurred: Synthetic crash'
    )
    assert previews(mainwin) == [{}, {}, {}]


def test_failed_retrieval_keeps_the_album_expandable(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs are silent; an album with tracks to fetch has an expand arrow
    # before the click, and a failed click shouldn't take it away. Synthetic
    # source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_retrieve(user, qtbot, window, RetrievalError('Synthetic failure'), 'An error occurred: Synthetic failure')
    # The label shows the error before the retrieval's thread ends.
    qtbot.waitUntil(window.listbox.isEnabled)
    assert window.listbox.model().hasChildren(album_index(window, 'Alpha'))


def test_source_messages_are_listed_as_information(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # The docs don't say; this is what puddletag does: what a source writes
    # to the log is an information message. Synthetic source and message.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    search(user, qtbot, window)
    qtbot.waitUntil(lambda: ('INFO', 'Synthetic search: Alpha') in listed())


def test_album_with_brackets_is_searched_again_without_them(mainwin, make_audio, tmp_path, qtbot, user, monkeypatch):
    # The docs don't say; this is what puddletag does: an album that finds
    # nothing and has a bracketed part is searched again without it. Synthetic
    # album name and source.
    tags = [{'album': 'Alpha (Deluxe)', 'artist': 'Band', 'title': f'Old {n}'} for n in (1, 2, 3)]
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags=tags)
    source = the_source()
    real = source.search
    monkeypatch.setattr(
        source, 'search', lambda album, artists: [] if album == 'Alpha (Deluxe)' else real(album, artists)
    )
    search(user, qtbot, window)
    assert source.searches == [('Alpha', {'Band': 3})]
    assert len(albums(window)) == 2
    assert 'Retrying search with Alpha' in logs_text()


# Sorting the retrieved albums

THREE_ALBUMS = [
    ({'album': 'B', 'artist': 'Zed'}, []),
    ({'album': 'C', 'artist': 'Abe'}, []),
    ({'album': 'A', 'artist': 'Moe'}, []),
]


def header_text(window):
    return window.listbox.model().headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)


def test_albums_are_sorted_by_artist_then_album(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "Sort retrieved albums using order: Will sort the
    # retrieved album by the order listed." The default order is the
    # page's first item, `artist, album` (the docs don't list the
    # defaults). Synthetic albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums = THREE_ALBUMS
    search(user, qtbot, window, 3)

    assert albums(window) == ['Abe - C', 'Moe - A', 'Zed - B']
    assert header_text(window) == 'Retrieved Albums (sorted by artist / album)'


def test_header_right_click_sorts_by_another_option(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "You can change the order dynamically by right
    # clicking on the header of the Tag Sources dialog's album list and
    # choosing from the sort options you defined." Synthetic albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums = THREE_ALBUMS
    search(user, qtbot, window, 3)

    assert pick_sort(user, qtbot, window, 'album/artist') == ['artist/album', 'album/artist']

    assert albums(window) == ['Moe - A', 'Zed - B', 'Abe - C']
    assert header_text(window) == 'Retrieved Albums (sorted by album / artist)'


def test_sort_option_from_preferences_is_kept_after_a_restart(mainwin, make_audio, tmp_path, qtbot, user, restart):
    # preferences.txt: "Sort retrieved albums using order: Will sort the
    # retrieved album by the order listed." #258: "When puddletag is
    # opened, the first retrieved albums are not being sorted according to
    # the preferences set in: Edit -> Preferences -> Tag Sources -> Sort
    # retrieved albums using order". Synthetic albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums = THREE_ALBUMS
    search(user, qtbot, window, 3)

    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    user.pick(page._sortoptions, 'album, artist')
    user.close_preferences(dialog)
    assert albums(window) == ['Moe - A', 'Zed - B', 'Abe - C']

    win = restart()
    user = type(user)(qtbot, win)
    window = tag_sources_window()
    if not window.isVisible():
        user.click_menu('Tag Sources')
        qtbot.waitUntil(window.isVisible)
    assert window.sourcelist.currentText() == 'Synthetic'
    the_source().albums = THREE_ALBUMS
    user.activate(win)
    user.click(window.searchEdit)
    user.type('Band;')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and len(albums(window)) == 3)

    assert albums(window) == ['Moe - A', 'Zed - B', 'Abe - C']


def test_preferences_ok_keeps_the_header_sort(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "You can change the order dynamically by right
    # clicking on the header of the Tag Sources dialog's album list and
    # choosing from the sort options you defined." Opening Preferences and
    # clicking OK without touching anything keeps that order. Synthetic
    # albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums = THREE_ALBUMS
    search(user, qtbot, window, 3)
    pick_sort(user, qtbot, window, 'album/artist')

    dialog = user.open_preferences()
    user.close_preferences(dialog)

    assert albums(window) == ['Moe - A', 'Zed - B', 'Abe - C']


MISTAKE = '$upper(%artist%'
MISTAKE_SHOWN = 'SYNTAX ERROR in $upper: No closing bracket found.'

# The field of Preferences' Tag Sources page, then the album rows and Alpha's
# track rows once the mistake is in it.
MISTAKES = {
    'albums': ('_albumdisp', [MISTAKE_SHOWN] * 2, ['1 - One', '2 - Two', '3 - Three']),
    'tracks': ('_text', ['Band - Alpha [3]', 'Band - Zeta'], [MISTAKE_SHOWN] * 3),
}


def set_display_format(user, field, pattern):
    """Types the pattern into a field of Preferences' Tag Sources page."""
    dialog = user.open_preferences('Tag Sources')
    line = getattr(dialog.stack.currentWidget(), field)
    user.click(line)
    line.selectAll()
    user.type(pattern)
    user.close_preferences(dialog)


def first_albums_tracks(window):
    model = window.listbox.model()
    album = model.index(0, 0, QModelIndex())
    return [model.index(row, 0, album).data() for row in range(model.rowCount(album))]


@pytest.mark.parametrize('field, album_rows, track_rows', MISTAKES.values(), ids=MISTAKES.keys())
def test_script_error_in_a_display_format(
    mainwin, make_audio, tmp_path, qtbot, user, listed, field, album_rows, track_rows
):
    # "Enter a pattern to be used to display the metadata for individual
    # tracks in the Tag Sources dialog's album list." and "As above but for
    # the album." (preferences.txt) The docs are silent on a mistake in the
    # pattern; the pattern and albums are synthetic. Each row shows the
    # message, and picking an album still previews its tracks.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    set_display_format(user, field, MISTAKE)
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    search(user, qtbot, window)
    # click_album finds an album by its text, which may be the message.
    tree = window.listbox
    user.click(tree.viewport(), tree.visualRect(tree.model().index(0, 0, QModelIndex())).center())
    qtbot.waitUntil(lambda: previews(mainwin) == ALPHA_PREVIEWS)
    qtbot.waitUntil(tree.isEnabled)

    assert albums(window) == album_rows
    assert first_albums_tracks(window) == track_rows
    assert [entry for entry in listed() if entry[0] != 'INFO'] == []


@pytest.mark.parametrize('field, album_rows, track_rows', MISTAKES.values(), ids=MISTAKES.keys())
def test_script_error_in_a_display_format_with_albums_listed(
    mainwin, make_audio, tmp_path, qtbot, user, field, album_rows, track_rows
):
    # "Enter a pattern to be used to display the metadata for individual
    # tracks in the Tag Sources dialog's album list." and "As above but for
    # the album." (preferences.txt) The docs are silent on a mistake in the
    # pattern; the pattern and albums are synthetic. Set while albums are
    # listed, Preferences closes and the rows show the message.
    window, paths, source = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)
    # Waits for Preferences to close.
    set_display_format(user, field, MISTAKE)

    assert albums(window) == album_rows
    assert first_albums_tracks(window) == track_rows


# Automatic retrieval, the default source and the album tooltip.


def test_automatic_retrieval_previews_the_best_album(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "7. If checked, the album that best matches the retrieved
    # albums will be automatically retrieved." preferences.txt: "If automatic
    # retrieval of albums is enabled in the Tag Sources dialog, then the options
    # you specify here will be used to determine which album best matches.
    # Options are as used in Masstagging." Synthetic files and albums.
    tags = [{'album': 'Alpha', 'artist': 'Band', 'title': t} for t in ('One', 'Two', 'Three')]
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags=tags)
    source = the_source()
    source.tracks['alpha'] = [
        {'artist': 'Band', 'genre': 'Pop', 'title': t, 'track': n}
        for t, n in (('One', '1'), ('Two', '2'), ('Three', '3'))
    ]
    user.click(box(window, 'Automatically retrieve matches.'))
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: source.retrieved == ['alpha'] and window.label.text() == 'Retrieval complete.')
    expected = [
        {'album': 'Alpha', 'artist': 'Band', 'genre': 'Pop', 'title': t, 'track': n, 'year': '1999'}
        for t, n in (('One', '1'), ('Two', '2'), ('Three', '3'))
    ]
    qtbot.waitUntil(lambda: previews(mainwin) == expected, timeout=2000)


def test_fresh_profile_starts_on_musicbrainz(mainwin, qtbot, user):
    # The docs don't say; this is what puddletag should do: a fresh profile
    # opens the Tag Sources window on MusicBrainz, the source listed for it.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert window.sourcelist.currentText() == 'MusicBrainz'


def test_album_tooltip_shows_the_fields_to_write(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Hover over an album/track to see an overview of the
    # metadata that'll get written." Synthetic files and albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: source.retrieved == ['alpha'] and window.label.text() == 'Retrieval complete.')
    tooltip = album_index(window, 'Alpha').data(Qt.ItemDataRole.ToolTipRole)
    assert tooltip == '<b>album</b>: Alpha<br /><b>artist</b>: Band<br /><b>year</b>: 1999<br />'


# Built-in tag sources.


def test_source_list_offers_the_built_in_sources(user, qtbot):
    # tagsources.txt: "Included with puddletag are tag sources supporting
    # lookups from Discogs, FreeDB, MusicBrainz and AcoustID", and its note:
    # "Without it, AcoustID is still listed".
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    listed = {window.sourcelist.itemText(n) for n in range(window.sourcelist.count())}
    assert listed == {'AcoustID', 'Apple Music', 'Discogs.com', 'FreeDB', 'MusicBrainz', 'Synthetic'}


@pytest.fixture(params=['AllMusic.com', 'Amazon'])
def gone_source_saved(request, clean_profile):
    """tagsources.conf as puddletag saved it when the user last used a
    source it no longer has: the window's last source and that
    source's fields. Synthetic."""
    config = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf'))
    config.set('tagsources', 'lastsource', request.param)
    config.set('tagsourcetags', request.param, ['album'])
    return request.param


def test_saved_source_that_is_gone_opens_on_musicbrainz(gone_source_saved, mainwin, user, qtbot):
    # The docs are silent: tut4.txt and tagsources.txt say only "Choose a
    # tag source". A fresh profile opens on MusicBrainz, so a saved source
    # that is no longer there does too.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert window.sourcelist.currentText() == 'MusicBrainz'


def test_musicbrainz_cover_sizes_keep_their_translation(qtbot, translation):
    # The docs are silent on translations. The expected words are the German
    # translators', whatever they are today. These are the sizes MusicBrainz's
    # Configure dialog (the button beside the Source combo) offers.
    from puddlestuff.tagsources.musicbrainz import MusicBrainz

    translator = QTranslator()
    assert translator.load('translations:puddletag_de.qm')
    QApplication.installTranslator(translator)
    try:
        [label, kind, (sizes, default), name] = MusicBrainz().preferences[1]
    finally:
        QApplication.removeTranslator(translator)
    assert sizes == [translation('de', 'MusicBrainz', size) for size in ('Small', 'Large', 'Original Size')]


# Mp3tag scripts.

MP3TAG_SCRIPT = """[AlbumUrl]=https://example.org/album?id=
[Name]=Synthetic Mp3tag
[SearchBy]=%album%
[ParserScriptAlbum]=...
outputto "album"
sayrest
"""

# As in #795: the .src holds the search keys and names the .inc that
# holds the rest.
MP3TAG_INCLUDE = """[IndexUrl]=https://example.org/search?q=%s
[SearchBy]=Search for||%album%||%s
[Include]=Synthetic Web.inc
"""


def mp3tag_folder():
    folder = Path(CONFIGDIR) / 'mp3tag_sources'
    folder.mkdir(exist_ok=True)
    return folder


def listed(window):
    return [window.sourcelist.itemText(n) for n in range(window.sourcelist.count())]


def mp3tag_listed(window):
    return [name for name in listed(window) if name.endswith(' [M]')]


@pytest.fixture
def mp3tag_script(clean_profile):
    """A script in the user's mp3tag_sources folder, written before
    mainwin builds the window. Its file name and [Name] differ."""
    (mp3tag_folder() / 'synthetic script.src').write_text(MP3TAG_SCRIPT)


@pytest.fixture
def mp3tag_scripts_one_broken(clean_profile):
    """A script that loads, and #795's kind that doesn't, with the .inc
    it names beside it."""
    folder = mp3tag_folder()
    (folder / 'Synthetic Mp3tag.src').write_text(MP3TAG_SCRIPT)
    (folder / 'Synthetic Include.src').write_text(MP3TAG_INCLUDE)
    (folder / 'Synthetic Web.inc').write_text(MP3TAG_SCRIPT.replace('Synthetic Mp3tag', 'Synthetic Web'))


def test_mp3tag_script_is_listed_by_its_name_with_m_appended(mp3tag_script, mainwin, user, qtbot):
    # tagsources.txt: "If everything went okay, they'll be loaded when you
    # start puddletag. In the Tag Sources window they'll be listed by the
    # name on their [Name] line, with '[M]' appended." The script is
    # synthetic.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert mp3tag_listed(window) == ['Synthetic Mp3tag [M]']
    user.pick(window.sourcelist, 'Synthetic Mp3tag [M]')
    assert window.sourcelist.currentText() == 'Synthetic Mp3tag [M]'


def test_mp3tag_script_that_fails_to_load_is_left_out(mp3tag_scripts_one_broken, mainwin, user, qtbot, caplog):
    # tagsources.txt: "If everything went okay, they'll be loaded", and "A
    # tag source that can't be loaded is left out, and the reason is shown
    # in the Tag Sources window and listed in **Messages**." The
    # scripts are synthetic, the broken one shaped like the ones in #795.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert mp3tag_listed(window) == ['Synthetic Mp3tag [M]']
    assert 'MusicBrainz' in listed(window)
    # The window is built while the fixtures are set up, not in the test call.
    [message] = [
        r.getMessage()
        for r in caplog.get_records('setup')
        if r.levelno == logging.WARNING and 'Mp3tag' in r.getMessage()
    ]
    assert message.startswith(f"Couldn't load Mp3tag Tag Source {mp3tag_folder() / 'Synthetic Include.src'}")


def test_mp3tag_scripts_are_read_when_puddletag_starts(clean_profile, mainwin, user, qtbot, restart):
    # tagsources.txt: "If everything went okay, they'll be loaded when you
    # start puddletag." The script is synthetic.
    (mp3tag_folder() / 'Synthetic Mp3tag.src').write_text(MP3TAG_SCRIPT)
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert mp3tag_listed(window) == []

    restart()

    window = tag_sources_window()
    assert mp3tag_listed(window) == ['Synthetic Mp3tag [M]']


@pytest.fixture
def broken_mp3tag_script(clean_profile):
    """A script that can't load, in the user's folder before mainwin
    builds the window."""
    (mp3tag_folder() / 'Synthetic Include.src').write_text(MP3TAG_INCLUDE)


def test_mp3tag_script_that_fails_to_load_is_named_in_the_window(broken_mp3tag_script, mainwin, user, qtbot):
    # tagsources.txt: "A tag source that can't be loaded is left out, and
    # the reason is shown in the Tag Sources window". The script is
    # synthetic, shaped like the one in #795.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert window.label.text() == (
        "Couldn't load Mp3tag script Synthetic Include.src: [Include] is not supported (Synthetic Web.inc)"
    )


# FreeDB ---------------------------------------------------------------------
# The FreeDB source asks a local server standing in for gnudb's CGI; every
# reply is synthetic, in gnudb's shape.

CGI = '/~cddb/cddb.cgi'
FREEDB_FILES = [
    {'album': 'Old', 'artist': 'Old', 'title': f'Old {n}', 'track': str(n), 'year': '2001'} for n in (1, 2, 3)
]


@pytest.fixture
def gnudb(monkeypatch, web_server, clock):
    """The local server in place of gnudb's CGI, and a clock that makes the
    FreeDB source's waits take no time."""
    monkeypatch.setattr(CDDB, 'proto', 6)
    monkeypatch.setattr(CDDB, 'default_server', web_server.url + CGI)
    return web_server


def gnudb_reply(*lines):
    return ''.join(line + '\r\n' for line in lines)


TWO_HITS = gnudb_reply(
    "211 Found inexact matches, list follows (until terminating `.')",
    'data 0a0b0c03 Synth Artist / Synth Album',
    'data 0a0b0c99 Other / Second',
    '.',
)
SYNTH_ALBUM = gnudb_reply(
    "210 data 0a0b0c03 CD database entry follows (until terminating `.')",
    '# xmcd',
    'DISCID=0a0b0c03',
    'DTITLE=Synth Artist / Synth Album',
    'DYEAR=1999',
    'DGENRE=Synthpop',
    'TTITLE0=Öne',
    'TTITLE1=Two',
    'TTITLE2=Guest / Thrée',
    '.',
)


def answer_freedb(gnudb, query, reads=()):
    """Every query gets ``query``, whatever disc id the files give; each
    (disc id, body) in ``reads`` answers that disc's read."""
    gnudb.add(CGI, query, content_type='text/plain')
    for disc_id, body in reads:
        gnudb.add(CGI, body, content_type='text/plain', query={'cmd': f'cddb read data {disc_id}'})


def load_freedb(mainwin, make_audio, tmp_path, qtbot, user):
    """Loads three one-second FLAC files of one album, opens the Tag Sources
    window from the Windows menu, picks FreeDB and selects every file."""
    music = tmp_path / 'music'
    paths = [make_audio(f'0{n}.flac', music, **t) for n, t in enumerate(FREEDB_FILES, 1)]
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == len(paths))
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    user.pick(window.sourcelist, 'FreeDB')
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    return window, paths


def search_until(user, qtbot, window, label):
    """Clicks Search and waits for the search to end with ``label``."""
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and window.label.text() == label)


def test_freedb_search_and_write(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "So all you need to do in order to do a FreeDB lookup
    # is select all the files belonging to specific album and click on
    # Search." The fields it lists: album, artist, freedb_category,
    # freedb_disc_id, genre, title, track and year. The replies and files
    # are synthetic.
    answer_freedb(gnudb, TWO_HITS, [('0a0b0c03', SYNTH_ALBUM)])
    window, paths = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_until(user, qtbot, window, 'Searching complete.')

    assert albums(window) == ['Other - Second', 'Synth Artist - Synth Album [3]']
    click_album(user, window, 'Synth Album')
    qtbot.waitUntil(lambda: all(previews(mainwin)))
    user.click(button(window, '&Write'))
    qtbot.waitUntil(lambda: in_file(paths[2])['title'] == ['Thrée'])
    album = {
        'album': ['Synth Album'],
        'freedb_category': ['data'],
        'freedb_disc_id': ['0a0b0c03'],
        'genre': ['Synthpop'],
        'year': ['1999'],
    }
    assert [in_file(path) for path in paths] == [
        {**album, 'artist': ['Synth Artist'], 'title': ['Öne'], 'track': ['1']},
        {**album, 'artist': ['Synth Artist'], 'title': ['Two'], 'track': ['2']},
        {**album, 'artist': ['Guest'], 'title': ['Thrée'], 'track': ['3']},
    ]
    assert [r.query['cmd'][0].split()[:2] for r in gnudb.requests] == [['cddb', 'query'], ['cddb', 'read']]


def test_freedb_no_match(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    # CDDBPROTO: "202 No match found". The reply is synthetic.
    answer_freedb(gnudb, gnudb_reply('202 No match for disc ID 03000303.'))
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_until(user, qtbot, window, 'No matching albums were found.')

    assert albums(window) == []


def test_freedb_has_no_text_search(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt: "For all Tag Sources, but FreeDB you can also do textual
    # searching."
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    assert not window.searchEdit.isEnabled()
    assert window.searchEdit.toolTip() == '<b>FreeDB does not support text-based searches.</b>'
    assert gnudb.requests == []


def search_ended(user, qtbot, window):
    """Clicks Search and waits for the search to end, whatever the label
    says."""
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and window.label.text() != 'Searching...')


def not_found(disc_id):
    return gnudb_reply(f'401 data {disc_id} No such CD entry in database.')


def test_freedb_exact_match_is_listed(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "The DiscID is then referenced to the FreeDB database
    # and any matching albums are returned."
    answer_freedb(
        gnudb,
        gnudb_reply(
            "210 Found exact matches, list follows (until terminating `.')",
            'data 0a0b0c03 Synth Artist / Synth Album',
            '.',
        ),
        [('0a0b0c03', SYNTH_ALBUM)],
    )
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_ended(user, qtbot, window)

    assert window.label.text() == 'Searching complete.'
    assert albums(window) == ['Synth Artist - Synth Album [3]']


def test_freedb_failed_read_during_search_shows_the_servers_answer(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    # CDDBPROTO: "401 Specified CDDB entry not found." The window reports
    # the answer instead of crashing.
    answer_freedb(gnudb, TWO_HITS, [('0a0b0c03', not_found('0a0b0c03'))])
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_ended(user, qtbot, window)

    assert window.label.text() == "An error occurred: Couldn't read data 0a0b0c03: the server answered 401."
    assert albums(window) == []


def test_freedb_failed_read_of_a_picked_album_shows_the_servers_answer(
    gnudb, mainwin, make_audio, tmp_path, qtbot, user
):
    answer_freedb(gnudb, TWO_HITS, [('0a0b0c03', SYNTH_ALBUM), ('0a0b0c99', not_found('0a0b0c99'))])
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)
    search_until(user, qtbot, window, 'Searching complete.')

    click_album(user, window, 'Second')

    qtbot.waitUntil(lambda: window.label.text().startswith('An '))
    assert window.label.text() == "An error occurred: Couldn't read data 0a0b0c99: the server answered 401."


def test_freedb_http_error(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    gnudb.add(CGI, '', status=500, content_type='text/plain')
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_ended(user, qtbot, window)

    assert window.label.text() == 'An error occurred: HTTP Error 500: Internal Server Error'


def test_freedb_unreadable_reply(gnudb, mainwin, make_audio, tmp_path, qtbot, user):
    answer_freedb(gnudb, '')
    window, _ = load_freedb(mainwin, make_audio, tmp_path, qtbot, user)

    search_ended(user, qtbot, window)

    assert window.label.text() == "An error occurred: The server's reply isn't a CDDB reply."


# Configure, Submit and sources without grouping.


class Configurable:
    """A tag source with one control of each kind a source's preferences
    can declare: the example plugin's CHECKBOX, COMBO, SPINBOX and TEXT.
    applyPrefs records each list of values it's given. Synthetic."""

    group_by = ['album', 'artist']
    name = 'Configurable'

    def __init__(self):
        self.applied = []
        self.preferences = [
            ['Retrieve Cover', CHECKBOX, True],
            ['Cover size to retrieve', COMBO, [['Small', 'Large'], 1]],
            ['API Key', TEXT, 'Synthetic key'],
            ['Minimum Score', SPINBOX, [0, 100, 80]],
        ]

    def applyPrefs(self, values):
        self.applied.append(values)

    def search(self, album, artists):
        return []


class Submitter:
    """A tag source that can submit, as AcoustID can, and has no text
    search. errors: what the next submits raise, in order. Synthetic."""

    group_by = ['album', 'artist']
    name = 'Submitter'

    def __init__(self):
        self.errors = []
        self.submitted = []

    def search(self, album, artists):
        return []

    def submit(self, files):
        self.submitted.append([f.filepath for f in files])
        if self.errors:
            raise self.errors.pop(0)


class Ungrouped:
    """A tag source that doesn't group the files: search gets the selected
    files themselves. Synthetic."""

    group_by = None
    name = 'Ungrouped'

    def __init__(self):
        self.searched = []

    def search(self, files):
        self.searched.append([f.filepath for f in files])
        return [({'album': 'Loose', 'artist': 'Band'}, [])]


@pytest.fixture
def more_sources(synthetic):
    """Adds the sources above to the window's list, after Synthetic. A test
    lists it before mainwin; the synthetic fixture puts the list back."""
    tagsources.tagsources.extend([Configurable, Submitter, Ungrouped])


def instance(cls):
    """The window's instance of a tag source class."""
    [source] = [s for s in the_status()['initialized_tagsources'] if type(s) is cls]
    return source


def configure_button(window):
    return window._MainWin__preferencesButton


def opened_window(user, qtbot, cls):
    """The modal window of that class the last click opened (shown, not
    exec'd), activated so keys reach it."""
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), cls))
    window = QApplication.activeModalWidget()
    user.activate(window)
    return window


def push_button(window, text):
    [found] = [b for b in window.findChildren(QPushButton) if b.text() == text]
    return found


def tool_button(window, tooltip):
    [found] = [b for b in window.findChildren(QToolButton) if b.toolTip() == tooltip]
    return found


def replace_text(user, box, text):
    user.click(box)
    user.press(Key.Key_A, Ctrl)
    user.type(text)


def configure_dialog(user, qtbot, window):
    """Clicks Configure and returns the dialog it opens."""
    user.click(configure_button(window))
    return opened_window(user, qtbot, SimpleDialog)


def configure_values(dialog):
    """What the dialog's four controls show: the check box, combo, line edit
    and spin box."""
    check, combo, text, spin = dialog._controls
    return [check.isChecked(), combo.currentText(), text.text(), spin.value()]


def edit_configure(user, qtbot, dialog):
    """Changes all four controls of the Configurable dialog."""
    check, combo, text, spin = dialog._controls
    # A centre click lands past the short label.
    user.click(check, QPoint(8, check.height() // 2))
    user.pick(combo, 'Small')
    user.activate(dialog)
    replace_text(user, text, 'Typed key')
    replace_text(user, spin, '55')


def test_configure_shows_each_control_with_its_default(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt: "You can configure the Tag Source's behaviour (if not
    # previously configured to your liking). This is done by clicking on the
    # Configuration icon." The example plugin: "preferences is a list of lists
    # defining the controls of the Tag Source's config dialog" and "The
    # default, which is required". The defaults shown are the source's own.
    # Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'Configurable')
    user.activate()
    source = instance(Configurable)

    dialog = configure_dialog(user, qtbot, window)

    assert dialog.windowTitle() == 'Configure: Configurable'
    assert [type(c) for c in dialog._controls] == [QCheckBox, QComboBox, QLineEdit, QSpinBox]
    check, combo, text, spin = dialog._controls
    assert check.text() == 'Retrieve Cover'
    assert check.isChecked()
    assert [combo.itemText(row) for row in range(combo.count())] == ['Small', 'Large']
    assert combo.currentText() == 'Large'
    assert text.text() == 'Synthetic key'
    assert (spin.minimum(), spin.maximum(), spin.value()) == (0, 100, 80)
    assert source.applied == [[True, 1, 'Synthetic key', 80]]
    user.click(push_button(dialog, 'Cancel'))


def test_configure_ok_applies_the_values_and_keeps_them_after_a_restart(
    more_sources, mainwin, make_audio, tmp_path, qtbot, user, restart
):
    # The example plugin: "Called when puddletag starts, with the saved values
    # (the defaults until the user changes them), and when the user has
    # finished editing and clicks OK. values is a list in the order the
    # controls were defined: True or False for CHECKBOX, the text for TEXT,
    # the selected index for COMBO and the number for SPINBOX." The docs
    # don't say the values are kept after a restart; this is what puddletag
    # does.
    # Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'Configurable')
    user.activate()
    source = instance(Configurable)
    dialog = configure_dialog(user, qtbot, window)

    edit_configure(user, qtbot, dialog)
    user.click(push_button(dialog, 'OK'))
    qtbot.waitUntil(lambda: not dialog.isVisible())

    assert source.applied[-1] == [False, 0, 'Typed key', 55]
    saved = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf')).data['Configurable']
    assert saved == {'API Key': 'Typed key', 'Cover size to retrieve': 0, 'Minimum Score': 55, 'Retrieve Cover': False}

    win = restart()
    user = type(user)(qtbot, win)
    window = tag_sources_window()
    if not window.isVisible():
        user.click_menu('Tag Sources')
        qtbot.waitUntil(window.isVisible)
    assert window.sourcelist.currentText() == 'Configurable'
    assert instance(Configurable).applied == [[False, 0, 'Typed key', 55]]
    user.activate(win)
    dialog = configure_dialog(user, qtbot, window)
    assert configure_values(dialog) == [False, 'Small', 'Typed key', 55]
    user.click(push_button(dialog, 'Cancel'))


def test_configure_cancel_applies_nothing(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does. Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'Configurable')
    user.activate()
    source = instance(Configurable)
    dialog = configure_dialog(user, qtbot, window)

    edit_configure(user, qtbot, dialog)
    user.click(push_button(dialog, 'Cancel'))
    qtbot.waitUntil(lambda: not dialog.isVisible())

    assert source.applied == [[True, 1, 'Synthetic key', 80]]
    assert 'Configurable' not in PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf')).data
    user.activate()
    dialog = configure_dialog(user, qtbot, window)
    assert configure_values(dialog) == [True, 'Large', 'Synthetic key', 80]
    user.click(push_button(dialog, 'Cancel'))


def test_configure_is_offered_only_for_a_source_with_preferences(mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt: "You can configure the Tag Source's behaviour (if not
    # previously configured to your liking). This is done by clicking on the
    # Configuration icon." FreeDB has no preferences (tagsources.txt's FreeDB
    # section names none); MusicBrainz has ("If **Retrieve Cover** is checked
    # in the tag source's preferences"). The docs don't say a source without
    # any hides the icon rather than disabling it; this is what puddletag
    # does.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    assert not configure_button(window).isVisible()

    user.pick(window.sourcelist, 'FreeDB')
    assert not configure_button(window).isVisible()

    user.pick(window.sourcelist, 'MusicBrainz')
    assert configure_button(window).isVisible()
    assert configure_button(window).toolTip() == 'Configure'


class Unconfigurable:
    """A tag source that declares preferences = None. Synthetic."""

    group_by = ['album', 'artist']
    name = 'Unconfigurable'
    preferences = None

    def search(self, album, artists):
        return []


@pytest.fixture
def unconfigurable_source(synthetic):
    tagsources.tagsources.append(Unconfigurable)


def test_configure_is_hidden_for_a_source_whose_preferences_are_none(
    unconfigurable_source, mainwin, make_audio, tmp_path, qtbot, user
):
    # tut4.txt: "You can configure the Tag Source's behaviour (if not
    # previously configured to your liking). This is done by clicking on the
    # Configuration icon." The docs don't say what a source with
    # preferences = None gets; it is treated as having none, like a source
    # without the attribute. Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)

    user.pick(window.sourcelist, 'Unconfigurable')

    assert not configure_button(window).isVisible()


# Submit and the Search box.


def submit_and_wait(user, qtbot, window, label):
    """Clicks Submit Tags and waits for the label to show the outcome."""
    user.click(window.submitButton)
    qtbot.waitUntil(lambda: window.label.text() == label and window.submitButton.isEnabled())


def test_submit_is_offered_only_by_a_source_that_can_submit(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does. AcoustID is the source
    # that submits, so a synthetic source stands in.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    assert not window.submitButton.isVisible()

    user.pick(window.sourcelist, 'MusicBrainz')
    assert not window.submitButton.isVisible()

    user.pick(window.sourcelist, 'Submitter')
    assert window.submitButton.isVisible()
    assert window.submitButton.text() == 'S&ubmit Tags'


def test_submit_sends_the_selected_files_and_says_so(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does. Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    user.pick(window.sourcelist, 'Submitter')
    user.activate()

    submit_and_wait(user, qtbot, window, 'Submission completed.')

    assert instance(Submitter).submitted == [[str(p) for p in paths]]
    assert in_file(paths[0])['title'] == ['Old 1']


def test_unhandled_submit_error_is_shown_in_the_window(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does (Messages lists it).
    # Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    user.pick(window.sourcelist, 'Submitter')
    user.activate()
    instance(Submitter).errors.append(RuntimeError('Synthetic crash'))

    submit_and_wait(user, qtbot, window, 'An unhandled error occurred: Synthetic crash')

    assert instance(Submitter).submitted == [[str(p) for p in paths]]


def test_search_box_is_off_for_a_source_without_text_search(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The example plugin: "This method is optional, but recommended: without
    # it the Search box is disabled." (keyword_search); tut4.txt: "For all
    # Tag Sources, but FreeDB and AcoustID, you can also do textual
    # searching". Synthetic source.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    assert window.searchEdit.isEnabled()

    user.pick(window.sourcelist, 'Submitter')
    assert not window.searchEdit.isEnabled()
    assert window.searchEdit.toolTip().startswith('Enter search parameters here.')


def test_source_without_grouping_searches_the_selected_files(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The example plugin: "With group_by = None, search() gets the selected
    # files themselves instead: search(self, files)." (synthetic files and
    # source)
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    user.pick(window.sourcelist, 'Ungrouped')
    user.activate()

    user.click(window.searchButton)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and window.label.text() != 'Searching...')

    assert window.label.text() == 'Searching complete.'
    assert albums(window) == ['Band - Loose']
    assert instance(Ungrouped).searched == [[str(p) for p in paths]]


# The sort options' editor.


def sort_editor(user, qtbot, page):
    """Clicks the Tag Sources page's Edit button and returns the editor."""
    user.click(push_button(page, '&Edit'))
    return opened_window(user, qtbot, SortOptionEditor)


def listed_options(editor):
    return [editor.listbox.item(row).text() for row in range(editor.listbox.count())]


def combo_items(combo):
    return [combo.itemText(row) for row in range(combo.count())]


def test_sort_option_editor_adds_an_option(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # preferences.txt: "Will sort the retrieved album by the order listed.
    # Use the dialog brought up by clicking 'Edit' to bring up an editor for
    # the sort options. You can change the order dynamically by right
    # clicking on the header of the Tag Sources dialog's album list and
    # choosing from the sort options you defined." Synthetic albums.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums = THREE_ALBUMS
    search(user, qtbot, window, 3)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    editor = sort_editor(user, qtbot, page)

    dialogs.answer('QInputDialog.getItem', ('album', True))
    user.click(tool_button(editor, 'Add'))

    assert listed_options(editor) == ['artist, album', 'album, artist', 'album']
    assert dialogs.calls[-1][1][2] == 'Add sort option'

    user.click(push_button(editor, 'OK'))
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert combo_items(page._sortoptions) == ['artist, album', 'album, artist', 'album']
    user.activate(dialog)
    user.pick(page._sortoptions, 'album')
    user.close_preferences(dialog)

    assert albums(window) == ['Moe - A', 'Zed - B', 'Abe - C']
    assert header_text(window) == 'Retrieved Albums (sorted by album)'
    assert pick_sort(user, qtbot, window, 'album') == ['artist/album', 'album/artist', 'album']


def test_sort_option_editor_edit_changes_the_selected_option(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # preferences.txt: "Use the dialog brought up by clicking 'Edit' to
    # bring up an editor for the sort options." The docs don't say how an
    # option is changed; this is what puddletag does. Synthetic option.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    editor = sort_editor(user, qtbot, page)
    lb = editor.listbox
    user.click(lb.viewport(), lb.visualItemRect(lb.item(1)).center())

    dialogs.answer('QInputDialog.getItem', ('year, album', True))
    user.click(tool_button(editor, 'Edit'))

    assert listed_options(editor) == ['artist, album', 'year, album']
    assert dialogs.calls[-1][1][2] == 'Edit sort option'
    assert dialogs.calls[-1][1][5] == 1

    user.click(push_button(editor, 'OK'))
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert combo_items(page._sortoptions) == ['artist, album', 'year, album']


def test_sort_option_editor_double_click_edits_the_option(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # preferences.txt: "Use the dialog brought up by clicking 'Edit' to
    # bring up an editor for the sort options." The docs don't say that
    # double-clicking an option edits it; this is what puddletag does.
    # Synthetic option.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    editor = sort_editor(user, qtbot, page)
    lb = editor.listbox

    dialogs.answer('QInputDialog.getItem', ('genre, album', True))
    user.double_click(lb.viewport(), lb.visualItemRect(lb.item(0)).center())

    assert listed_options(editor) == ['genre, album', 'album, artist']

    user.click(push_button(editor, 'OK'))
    qtbot.waitUntil(lambda: not editor.isVisible())
    assert page._sortoptions.currentText() == 'genre, album'


def test_sort_option_editor_cancel_keeps_the_options(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # The docs don't say; this is what puddletag should do: Cancel in a
    # dialog throws the edits away. Synthetic option.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    editor = sort_editor(user, qtbot, page)
    dialogs.answer('QInputDialog.getItem', ('title, artist', True))
    user.click(tool_button(editor, 'Add'))

    user.click(push_button(editor, 'Cancel'))
    qtbot.waitUntil(lambda: not editor.isVisible())

    assert combo_items(page._sortoptions) == ['artist, album', 'album, artist']


# The results tree.


def check_box_rect(tree, index):
    """Where a tree row's check box is drawn, as test_functions.py's check
    finds a list item's."""
    option = QStyleOptionViewItem()
    tree.initViewItemOption(option)
    option.rect = tree.visualRect(index)
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    return tree.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, tree)


def expand(user, qtbot, window, album):
    """Clicks the album's arrow, left of its row."""
    tree = window.listbox
    rect = tree.visualRect(album_index(window, album))
    user.click(tree.viewport(), QPoint(rect.left() - tree.indentation() // 2, rect.center().y()))
    qtbot.waitUntil(lambda: tree.isExpanded(album_index(window, album)))


class Browser(QObject):
    """Stands in for the desktop's browser: Qt hands it the addresses a
    link opens (a link label opens them from C++, where opened in
    test_help_menu.py can't see them)."""

    def __init__(self):
        super().__init__()
        self.urls = []

    @pyqtSlot(QUrl)
    def open(self, url):
        self.urls.append(url.toString())


@pytest.fixture
def browser():
    catcher = Browser()
    QDesktopServices.setUrlHandler('https', catcher, 'open')
    yield catcher
    QDesktopServices.unsetUrlHandler('https')


def link_label(window):
    [label] = [label for label in window.findChildren(QLabel) if label.openExternalLinks()]
    return label


FULL = [{'album': 'Alpha', 'artist': 'Band', 'title': f'E{p}', 'track': str(p + 1)} for p in (0, 1, 2)]


def test_unticking_an_exact_match_clears_its_preview(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Lookups are done by album, but you can select
    # metadata by track too." The docs don't say what unticking does; this
    # is what puddletag does. Synthetic matches.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().exact = [(p, {'title': f'E{p}', 'track': str(p + 1)}) for p in (0, 1, 2)]
    search(user, qtbot, window, 1)
    qtbot.waitUntil(lambda: previews(mainwin) == FULL)
    expand(user, qtbot, window, 'Alpha')
    track = window.listbox.model().index(1, 0, album_index(window, 'Alpha'))

    user.click(window.listbox.viewport(), check_box_rect(window.listbox, track).center())

    qtbot.waitUntil(lambda: previews(mainwin) == [FULL[0], {}, FULL[2]])
    assert track.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked
    assert the_status()['previewmode']


def test_ticking_an_exact_match_again_previews_it_again(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Lookups are done by album, but you can select
    # metadata by track too." The docs don't say what ticking again does;
    # the first preview had the album's fields, so it should keep them.
    # Synthetic matches.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().exact = [(p, {'title': f'E{p}', 'track': str(p + 1)}) for p in (0, 1, 2)]
    search(user, qtbot, window, 1)
    qtbot.waitUntil(lambda: previews(mainwin) == FULL)
    expand(user, qtbot, window, 'Alpha')
    track = window.listbox.model().index(1, 0, album_index(window, 'Alpha'))
    user.click(window.listbox.viewport(), check_box_rect(window.listbox, track).center())
    qtbot.waitUntil(lambda: previews(mainwin)[1] == {})

    user.click(window.listbox.viewport(), check_box_rect(window.listbox, track).center())

    qtbot.waitUntil(lambda: previews(mainwin)[1] != {})
    assert track.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
    assert previews(mainwin) == FULL


def test_track_display_format_applies_to_the_shown_albums(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "Display format for individual tracks: Enter a
    # pattern to be used to display the metadata for individual tracks in
    # the Tag Sources dialog's album list." The docs don't say when it
    # shows; this is what puddletag does.
    window, _, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()

    replace_text(user, page._text, '%title% (%track%)')
    user.close_preferences(dialog)

    model = window.listbox.model()
    alpha = album_index(window, 'Alpha')
    assert [model.index(n, 0, alpha).data() for n in range(3)] == ['One (1)', 'Two (2)', 'Three (3)']
    assert previews(mainwin) == ALPHA_PREVIEWS


def test_album_link_is_shown_and_opens_in_the_browser(browser, mainwin, make_audio, tmp_path, qtbot, user):
    # The example plugin: "'#extrainfo', a (text, address) pair, is shown as
    # a link when the user picks the album." Synthetic album and address.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums[0][0]['#extrainfo'] = ('Alpha at Synthetic', 'https://example.org/alpha?id=1&v=2')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: previews(mainwin) == ALPHA_PREVIEWS)
    label = link_label(window)

    user.click(label, QPoint(10, label.height() // 2))

    assert label.text() == '<a href="https://example.org/alpha?id=1&v=2">Alpha at Synthetic</a>'
    qtbot.waitUntil(lambda: browser.urls == ['https://example.org/alpha?id=1&v=2'])


def test_album_link_goes_when_an_album_without_one_is_picked(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what a user would expect: the link
    # belongs to the picked album, so another album must not show it.
    # Synthetic album and address.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().albums[0][0]['#extrainfo'] = ('Alpha at Synthetic', 'https://example.org/alpha?id=1&v=2')
    search(user, qtbot, window)
    click_album(user, window, 'Alpha')
    qtbot.waitUntil(lambda: previews(mainwin) == ALPHA_PREVIEWS)
    label = link_label(window)
    assert label.text().startswith('<a ')
    qtbot.waitUntil(window.listbox.isEnabled)

    click_album(user, window, 'Zeta')

    qtbot.waitUntil(
        lambda: the_source().retrieved == ['alpha', 'zeta'] and window.label.text() == 'Retrieval complete.'
    )
    assert link_label(window).text() == ''


# Strings.


def test_submit_error_is_shown_in_the_window(more_sources, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say what the window does when a submit fails; this is what
    # puddletag does. Synthetic source and error.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    user.pick(window.sourcelist, 'Submitter')
    user.activate()
    instance(Submitter).errors.append(SubmissionError('<b>Synthetic refusal</b>'))

    user.click(window.submitButton)

    qtbot.waitUntil(lambda: window.label.text().startswith('An ') and window.submitButton.isEnabled())
    assert window.label.text() == 'An error occurred: <b>Synthetic refusal</b>'
    assert instance(Submitter).submitted == [[str(p) for p in paths]]


def test_fields_box_tooltip_says_comma_separated(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Enter a list of comma-separated fields to write here,
    # eg. **artist, album**, will update only the artist and album fields when
    # you select an album."
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)

    [label] = [l for l in window.findChildren(QLabel) if l.text() == '&Fields']
    assert label.buddy().toolTip().startswith('Enter a comma-separated list of fields to write.')


def test_search_box_tooltip_closes_its_bold_text(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "See the Search Box's tooltip (or read the rest of this
    # document) for details on how each tag source does textual searches."
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)

    tip = window.searchEdit.toolTip()

    assert 'For an album only' in tip
    assert tip.count('<b>') == tip.count('</b>')


def test_musicbrainz_search_box_tooltip_lists_its_searches(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt, Using MusicBrainz: "To search for a specific artist, album
    # pair enter the search string as **artist;album** ... Searching for the
    # albums of a specific artist is done by leaving off the album part as in
    # **artist;** ... For an album only leave off the artist part, as in
    # **;album** ... starting your search string with **:a** ... starting your
    # search string with **:b** ... Anything else is searched as an album
    # title."
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'MusicBrainz')

    tip = window.searchEdit.toolTip()

    assert 'artist;album' in tip
    assert ':a ' in tip
    assert ':b ' in tip
    assert tip.count('<b>') == tip.count('</b>')


def test_user_agent_label(mainwin, qtbot, user):
    # preferences.txt, User-Agent: "The User-Agent puddletag sends to the web
    # sites its tag sources read".
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()

    assert 'User-Agent to send when accessing web sites.' in [l.text() for l in page.findChildren(QLabel)]

    user.close_preferences(dialog)


def test_discogs_search_box_tooltip(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt, Using Discogs: "To retrieve a release, type its Discogs
    # release id ... in the search box ... puddletag doesn't search Discogs by
    # artist or album."
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'Discogs.com')

    tip = window.searchEdit.toolTip()

    assert tip.startswith('<p><b>Discogs only supports searching by release id</b></p>')


def test_album_shows_its_track_count_after_a_space(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt, Display format for retrieved albums: "As above but for
    # the album. You can use the field **%__numtracks%** to get the number of
    # tracks in an album." The window and the Preferences page should use the
    # same format. Synthetic files and albums.
    window, _, _ = picked_alpha(mainwin, make_audio, tmp_path, qtbot, user)
    assert albums(window) == ['Band - Alpha [3]', 'Band - Zeta']

    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    assert page._albumdisp.text() == window.listbox.albumPattern
    user.close_preferences(dialog)

    assert albums(window) == ['Band - Alpha [3]', 'Band - Zeta']


# AcoustID. fpcalc is a stub, the replies are synthetic, in AcoustID's shape,
# and the release is the recorded Abbey Road.

ABBEY_ROAD = '6bb3793b-f991-378e-9bff-0bd3117f2298'
LOOKUP = '/v2/lookup'
LOOKUP_ERROR = '{"error": {"code": 4, "message": "invalid API key"}, "status": "error"}'
REFUSAL = 'error 6: invalid user API key ("User with the API key does not exist")'
SUBMIT = '/v2/submit'
SUBMIT_ERROR = (
    '{"error": {"code": 6, "message": "invalid user API key (\\"User with the API key '
    'does not exist\\")"}, "status": "error"}'
)
SUBMITTED = '{"status": "ok", "submissions": [{"id": 123456789, "status": "pending"}]}'


def acoustid_reply():
    """A lookup's answer: Come Together, on Abbey Road."""
    return json.dumps(
        {
            'results': [
                {
                    'id': '11111111-2222-4333-8444-555555555555',
                    'recordings': [
                        {
                            'artists': [{'id': 'b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d', 'name': 'The Beatles'}],
                            'duration': 259.0,
                            'id': '485bbe7f-d0f7-4ffe-8adb-0f1093dd2dbf',
                            'releases': [
                                {
                                    'id': ABBEY_ROAD,
                                    'medium_count': 1,
                                    'title': 'Abbey Road',
                                    'track_count': 17,
                                    'mediums': [
                                        {
                                            'position': 1,
                                            'track_count': 17,
                                            'tracks': [{'position': 1, 'title': 'Come Together'}],
                                        }
                                    ],
                                }
                            ],
                            'title': 'Come Together',
                        }
                    ],
                    'score': 0.9,
                }
            ],
            'status': 'ok',
        }
    )


@pytest.fixture
def acoustid_listed(acoust_id, acoustid_service):
    """AcoustID on the local server, with the stub fpcalc first on PATH. A
    test lists it before mainwin."""
    acoustid_service.add(
        f'/ws/2/release/{ABBEY_ROAD}',
        Path(__file__).parent.parent / 'data' / 'musicbrainz' / f'release-{ABBEY_ROAD}.xml',
        content_type='application/xml',
    )
    return acoustid_service


def open_acoustid(mainwin, make_audio, tmp_path, qtbot, user, tags=({},)):
    """Loads a file per dict of tags, none by default, selects them and picks AcoustID."""
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, tags=tags)
    user.pick(window.sourcelist, 'AcoustID')
    user.activate()
    return window, paths


def enter_acoustid_key(user, qtbot, window, key):
    """Types the user key into the source's Configure dialog."""
    dialog = configure_dialog(user, qtbot, window)
    spin, text = dialog._controls
    replace_text(user, text, key)
    user.click(push_button(dialog, 'OK'))
    qtbot.waitUntil(lambda: not dialog.isVisible())
    user.activate()


def sent(service):
    return [request.form for request in service.requests if request.path == SUBMIT]


def test_acoustid_offers_submit_and_no_text_search(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # tut4.txt: "For all Tag Sources, but FreeDB and AcoustID, you can also do
    # textual searching."
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)

    assert not window.searchEdit.isEnabled()
    assert window.submitButton.isVisible()
    assert configure_button(window).isVisible()


def test_acoustid_finds_a_file_with_no_metadata(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user, listed):
    # tagsources.txt: "This allows you to find information for tracks that
    # have no metadata!" One synthetic MP3 without tags.
    acoustid_listed.add(LOOKUP, acoustid_reply(), content_type='application/json')
    window, paths = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)

    search(user, qtbot, window, 1)
    qtbot.waitUntil(lambda: previews(mainwin)[0] != {})

    assert albums(window) == ['The Beatles - Abbey Road [17]']
    assert window.label.text() == 'Searching complete.'
    preview = previews(mainwin)[0]
    assert (preview['title'], preview['track'], preview['album']) == ('Come Together', '1', 'Abbey Road')

    write_all(user, qtbot, window, paths, ('Come Together',))

    written = in_file(paths[0])
    assert written['title'] == ['Come Together']
    assert written['artist'] == ['The Beatles']
    assert written['album'] == ['Abbey Road']
    assert written['track'] == ['1']
    assert written['mbrainz_album_id'] == [ABBEY_ROAD]
    assert written['acoustid_id'] == ['11111111-2222-4333-8444-555555555555']
    assert user.table.model().taginfo[0]['title'] == ['Come Together']
    assert ('INFO', 'Retrieving MB album data: The Beatles - Abbey Road') in listed()
    assert 'Retrieving MB album data:' in logs_text()


def test_acoustid_fingerprint_is_written_whole(acoustid_listed, fpcalc, mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "The calculated AcoustID fingerprint. Can be a very
    # large value." One synthetic MP3 without tags.
    acoustid_listed.add(LOOKUP, acoustid_reply(), content_type='application/json')
    window, paths = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)

    search(user, qtbot, window, 1)
    qtbot.waitUntil(lambda: previews(mainwin)[0] != {})
    assert previews(mainwin)[0]['acoustid_fingerprint'] == 'AQABsynthetic'

    write_all(user, qtbot, window, paths, ('Come Together',))
    assert in_file(paths[0])['acoustid_fingerprint'] == ['AQABsynthetic']
    assert user.table.model().taginfo[0]['acoustid_fingerprint'] == ['AQABsynthetic']

    user.activate()
    user.click(window.searchButton)
    qtbot.waitUntil(
        lambda: (
            len([r for r in acoustid_listed.requests if r.path == LOOKUP]) == 2
            and window.searchButton.isEnabled()
            and window.label.text() != 'Searching...'
        )
    )
    lookups = [r for r in acoustid_listed.requests if r.path == LOOKUP]
    assert lookups[-1].form['fingerprint'] == ['AQABsynthetic']
    assert fpcalc.files == [str(paths[0])]


def test_acoustid_no_match_says_so(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what puddletag does.
    acoustid_listed.add(LOOKUP, '{"results": [], "status": "ok"}', content_type='application/json')
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)

    search_ended(user, qtbot, window)

    assert albums(window) == []
    assert window.label.text() == 'No matching albums were found.'


def test_acoustid_failed_lookup_is_shown(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what a user should see. Two synthetic files.
    acoustid_listed.add(LOOKUP, LOOKUP_ERROR, content_type='application/json')
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user, tags=[{}, {}])

    search_ended(user, qtbot, window)

    assert window.label.text() == 'An error occurred: Error retrieving data: invalid API key'
    assert len([r for r in acoustid_listed.requests if r.path == LOOKUP]) == 1


def test_acoustid_result_without_recordings_previews_its_id(
    acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user
):
    # The docs don't say; this is what puddletag does. A synthetic reply.
    acoustid_listed.add(
        LOOKUP,
        '{"results": [{"id": "the-acoustid-id", "score": 0.9}], "status": "ok"}',
        content_type='application/json',
    )
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)

    search(user, qtbot, window, 1)

    assert albums(window) == [' -  [1]']
    assert previews(mainwin)[0]['acoustid_id'] == 'the-acoustid-id'


def test_acoustid_configure_sets_the_score_and_the_key(
    acoustid_listed, acoust_id, mainwin, make_audio, tmp_path, qtbot, user
):
    # The docs don't say (#189 was this button).
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)
    source = instance(acoust_id.AcoustID)

    dialog = configure_dialog(user, qtbot, window)
    spin, text = dialog._controls
    assert (spin.value(), text.text()) == (80, '')
    replace_text(user, spin, '55')
    replace_text(user, text, 'Typed key')
    user.click(push_button(dialog, 'OK'))
    qtbot.waitUntil(lambda: not dialog.isVisible())

    assert source.min_score == 0.55
    saved = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf')).data['AcoustID']
    assert saved == {'AcoustID Key': 'Typed key', 'Minimum Score': 55}


def test_acoustid_submit_without_a_key_asks_for_it(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what a user should see.
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)
    submit_and_wait(user, qtbot, window, 'An error occurred: Please enter AcoustID user key in settings.')
    assert sent(acoustid_listed) == []


def test_acoustid_submit_sends_the_typed_key(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say. Synthetic: one MP3 titled One.
    acoustid_listed.add(SUBMIT, SUBMITTED, content_type='application/json')
    window, paths = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user, tags=[{'title': 'One'}])
    enter_acoustid_key(user, qtbot, window, 'Typed key')
    submit_and_wait(user, qtbot, window, 'Submission completed.')
    [form] = sent(acoustid_listed)
    assert form['duration.0'] == ['42']
    assert form['fingerprint.0'] == ['AQABsynthetic']
    assert form['track.0'] == ['One']
    assert form['user'] == ['Typed key']
    assert in_file(paths[0])['title'] == ['One']


def test_acoustid_refusal_is_shown(acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user):
    # The docs don't say; this is what a user should see.
    acoustid_listed.add(SUBMIT, SUBMIT_ERROR, status=400, content_type='application/json')
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)
    enter_acoustid_key(user, qtbot, window, 'Typed key')
    submit_and_wait(user, qtbot, window, f'An error occurred: Error submitting data: {REFUSAL}')
    assert len(sent(acoustid_listed)) == 1
    assert f'Error submitting data: {REFUSAL}' in logs_text()


def test_acoustid_submit_that_sends_nothing_says_so(
    acoustid_listed, fpcalc, mainwin, make_audio, tmp_path, qtbot, user
):
    # The docs don't say; the maintainer's call.
    fpcalc.fail()
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user)
    enter_acoustid_key(user, qtbot, window, 'Typed key')
    submit_and_wait(user, qtbot, window, 'No files were submitted.')
    assert sent(acoustid_listed) == []


def errors_listed(listed):
    """The errors in Messages, as (text, details) pairs."""
    return [(m.text(), m.details()) for m in listed.messages() if m.levelname == 'ERROR']


def test_acoustid_search_without_fpcalc_says_what_to_install(
    acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user, listed, no_fpcalc
):
    # tagsources.txt's note: "Without it, AcoustID is still listed, but
    # searching with it (in the Tag Sources window or a Mass Tagging run) or
    # clicking **Submit Tags** stops with a message saying what to install."
    # Two synthetic MP3s without tags.
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user, tags=[{}, {}])
    no_fpcalc.hide()

    search_ended(user, qtbot, window)

    assert window.label.text() == f'An error occurred: {no_fpcalc.MESSAGE}'
    assert acoustid_listed.requests == []
    assert errors_listed(listed) == [(no_fpcalc.MESSAGE, '')]
    assert 'Error generating fingerprint' not in logs_text()
    qtbot.waitUntil(mainwin._messages.isVisible)


def test_acoustid_submit_without_fpcalc_says_what_to_install(
    acoustid_listed, mainwin, make_audio, tmp_path, qtbot, user, listed, no_fpcalc, capfd
):
    # tagsources.txt: "The line under the results says when the submission has
    # finished, or what went wrong", and its note: "searching with it (in the
    # Tag Sources window or a Mass Tagging run) or clicking **Submit Tags**
    # stops with a message saying what to install." Two synthetic MP3s without
    # tags.
    window, _ = open_acoustid(mainwin, make_audio, tmp_path, qtbot, user, tags=[{}, {}])
    enter_acoustid_key(user, qtbot, window, 'Typed key')
    no_fpcalc.hide()
    capfd.readouterr()

    submit_and_wait(user, qtbot, window, f'An error occurred: {no_fpcalc.MESSAGE}')

    assert sent(acoustid_listed) == []
    assert errors_listed(listed) == [(no_fpcalc.MESSAGE, '')]
    assert 'Traceback' not in capfd.readouterr().err
    qtbot.waitUntil(mainwin._messages.isVisible)


def test_click_on_the_album_keeps_the_exact_matches(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "select an appropriate album. That album's metadata will
    # then be retrieved and the retrieved tags will be applied to the selected
    # files". The matches are given in the opposite order to the files, so
    # position and match differ. Synthetic files and matches.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    the_source().exact = [(2, {'title': 'For file 3'}), (1, {'title': 'For file 2'}), (0, {'title': 'For file 1'})]
    type_fields(user, window, 'title')
    search(user, qtbot, window, 1)
    expected = [{'title': f'For file {n}'} for n in (1, 2, 3)]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)

    click_album(user, window, 'Alpha')
    user.wait_until_idle()

    assert previews(mainwin) == expected


def arrow_pos(tree, index):
    """The album's expand arrow: the branch area left of its row."""
    rect = tree.visualRect(index)
    return QPoint(rect.left() - tree.indentation() // 2, rect.center().y())


def expand_with_the_arrow(user, window, album):
    tree = window.listbox
    user.click(tree.viewport(), arrow_pos(tree, album_index(window, album)))


def track_rows(window, album):
    model = window.listbox.model()
    index = album_index(window, album)
    return [model.index(row, 0, index).data() for row in range(model.rowCount(index))]


def expand_with_the_right_key(user, window, album):
    window.listbox.setCurrentIndex(album_index(window, album))
    user.activate(window)
    window.listbox.setFocus()
    user.press(Key.Key_Right)


@pytest.mark.parametrize('expand', [expand_with_the_arrow, expand_with_the_right_key], ids=['arrow', 'Right key'])
def test_expand_arrow_lists_the_albums_tracks(expand, mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Lists the retrieved albums. Click on an album to
    # retrieve metadata." The docs say nothing of the expand arrow; opening
    # it lists the album's tracks without picking the album. Synthetic files
    # and source.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    search(user, qtbot, window)

    expand(user, window, 'Alpha')

    qtbot.waitUntil(lambda: window.label.text() == 'Retrieval complete.')
    assert the_source().retrieved == ['alpha']
    assert window.listbox.isExpanded(album_index(window, 'Alpha'))
    assert len(track_rows(window, 'Alpha')) == 3
    assert previews(mainwin) == [{}, {}, {}]


def fail_to_expand(user, qtbot, window, expand, error, label):
    """Searches, makes the next retrieval raise the error, expands Alpha and
    waits for the label to show the failure and the album to collapse."""
    search(user, qtbot, window)
    the_source().errors['retrieve'] = error
    expand(user, window, 'Alpha')
    qtbot.waitUntil(lambda: window.label.text() == label)
    qtbot.waitUntil(window.listbox.isEnabled)
    qtbot.waitUntil(lambda: not window.listbox.isExpanded(album_index(window, 'Alpha')))


RETRIEVAL_ERROR = (RetrievalError('Synthetic failure'), 'An error occurred: Synthetic failure')
UNHANDLED_ERROR = (RuntimeError('Synthetic crash'), 'An unhandled error occurred: Synthetic crash')


@pytest.mark.parametrize(
    'expand, error, label',
    [
        pytest.param(expand_with_the_arrow, *RETRIEVAL_ERROR, id='arrow, retrieval error'),
        pytest.param(expand_with_the_arrow, *UNHANDLED_ERROR, id='arrow, unhandled error'),
        pytest.param(expand_with_the_right_key, *RETRIEVAL_ERROR, id='Right key, retrieval error'),
        pytest.param(expand_with_the_right_key, *UNHANDLED_ERROR, id='Right key, unhandled error'),
    ],
)
def test_expand_error_collapses_the_album_and_expands_again(
    expand, error, label, mainwin, make_audio, tmp_path, qtbot, user
):
    # The docs don't say what a failed retrieval does; this is what puddletag
    # should do (Messages lists it): one retrieval per
    # expand, the error shown, and the next expand retrieves again.
    # tagsources.txt's example plugin: "Raise puddlestuff.tagsources.RetrievalError
    # if an error occurs." Synthetic source and error.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_expand(user, qtbot, window, expand, error, label)
    assert the_source().retrieved == ['alpha']
    index = album_index(window, 'Alpha')
    assert not window.listbox.isExpanded(index)
    assert track_rows(window, 'Alpha') == []
    assert window.listbox.model().hasChildren(index)

    expand(user, window, 'Alpha')

    qtbot.waitUntil(lambda: window.label.text() == 'Retrieval complete.')
    assert window.listbox.isExpanded(index)
    assert the_source().retrieved == ['alpha', 'alpha']
    assert len(track_rows(window, 'Alpha')) == 3


def source_error(listed):
    """The one error in Messages."""
    [message] = [m for m in listed.messages() if m.levelname == 'ERROR']
    return message


@pytest.mark.parametrize('step', ['expand', 'retrieve', 'search'])
def test_unhandled_source_error_is_listed_with_its_traceback(step, mainwin, make_audio, tmp_path, qtbot, user, listed):
    # menus.txt, Messages: "Lists what puddletag told you since it started
    # ... and what it couldn't do ... and why ... A message with details, such
    # as the error behind it, has an icon at the end of its row". The docs say
    # nothing of this error in particular: the Tag Sources window shows it,
    # and Messages lists it with its traceback without opening. Synthetic
    # source and error.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    error, label = RuntimeError('Synthetic crash'), 'An unhandled error occurred: Synthetic crash'
    if step == 'expand':
        fail_to_expand(user, qtbot, window, expand_with_the_arrow, error, label)
    elif step == 'retrieve':
        fail_to_retrieve(user, qtbot, window, error, label)
    else:
        fail_to_search(user, qtbot, window, error, label)

    message = source_error(listed)
    assert message.text() == 'Tag source Synthetic failed: Synthetic crash'
    assert 'RuntimeError: Synthetic crash' in message.details()
    assert not mainwin._messages.isVisible()


def test_unhandled_submit_error_is_listed_with_its_traceback(
    more_sources, mainwin, make_audio, tmp_path, qtbot, user, listed
):
    # As above, for Submit Tags. Synthetic source and error.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    user.pick(window.sourcelist, 'Submitter')
    user.activate()
    instance(Submitter).errors.append(RuntimeError('Synthetic crash'))

    submit_and_wait(user, qtbot, window, 'An unhandled error occurred: Synthetic crash')

    message = source_error(listed)
    assert message.text() == 'Tag source Submitter failed: Synthetic crash'
    assert 'RuntimeError: Synthetic crash' in message.details()
    assert not mainwin._messages.isVisible()


def test_retrieval_error_is_no_error_in_messages(mainwin, make_audio, tmp_path, qtbot, user, listed):
    # tagsources.txt's example plugin: "Raise puddlestuff.tagsources.RetrievalError
    # if an error occurs." The window shows it; it is no error of puddletag's,
    # so Messages doesn't list one. Synthetic source and error.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)

    fail_to_search(user, qtbot, window, RetrievalError('Synthetic failure'), 'An error occurred: Synthetic failure')

    assert [m for m in listed.messages() if m.levelname == 'ERROR'] == []


def test_click_on_the_album_after_a_failed_expand_retrieves_it(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "Lists the retrieved albums. Click on an album to
    # retrieve metadata." A click works after a failed expand too, and the
    # arrow then opens the retrieved tracks. Synthetic source and error.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    fail_to_expand(
        user,
        qtbot,
        window,
        expand_with_the_arrow,
        RetrievalError('Synthetic failure'),
        'An error occurred: Synthetic failure',
    )

    click_album(user, window, 'Alpha')

    qtbot.waitUntil(lambda: window.label.text() == 'Retrieval complete.')
    assert the_source().retrieved == ['alpha', 'alpha']
    assert len(track_rows(window, 'Alpha')) == 3
    expand_with_the_arrow(user, window, 'Alpha')
    qtbot.waitUntil(lambda: window.listbox.isExpanded(album_index(window, 'Alpha')))
    assert the_source().retrieved == ['alpha', 'alpha']


def test_expanding_an_album_waits_without_using_the_cpu(mainwin, make_audio, tmp_path, qtbot, user, monkeypatch):
    # tagsources.txt: "Lists the retrieved albums. Click on an album to
    # retrieve metadata." The docs say nothing of the expand arrow or of how
    # the window waits for the tracks; it waits without spinning: puddletag
    # uses under a quarter of the time in CPU. Synthetic: the source takes a
    # second to send the tracks.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    search(user, qtbot, window)
    retrieve = Synthetic.retrieve

    def slow(self, info):
        time.sleep(1)
        return retrieve(self, info)

    monkeypatch.setattr(Synthetic, 'retrieve', slow)
    cpu, wall = time.process_time(), time.monotonic()
    expand_with_the_arrow(user, window, 'Alpha')
    qtbot.waitUntil(lambda: window.label.text() == 'Retrieval complete.')
    cpu, wall = time.process_time() - cpu, time.monotonic() - wall
    assert wall > 0.5
    assert cpu < wall / 4


def test_automatic_retrieval_with_no_matching_album(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "7. If checked, the album that best matches the
    # retrieved albums will be automatically retrieved." Nothing matches, so
    # nothing is retrieved; the docs don't give the message. Synthetic files
    # and albums.
    tags = [{'album': 'Nothing alike', 'artist': 'Nobody', 'title': f'Old {n}'} for n in (1, 2, 3)]
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user, tags=tags)
    user.click(box(window, 'Automatically retrieve matches.'))

    user.click(window.searchButton)

    qtbot.waitUntil(lambda: window.label.text() == 'No matching albums were found.')
    assert the_source().retrieved == []
    assert previews(mainwin) == [{}, {}, {}]
    assert albums(window) == ['Band - Alpha', 'Band - Zeta']


def test_automatic_retrieval_with_two_equal_albums(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "7. If checked, the album that best matches the
    # retrieved albums will be automatically retrieved." Two albums match
    # equally; the docs don't give the message. Synthetic files and albums.
    window, _ = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()
    source.albums = [
        ({'#id': 'alpha', 'album': 'Alpha', 'artist': 'Band'}, []),
        ({'#id': 'zeta', 'album': 'Alpha', 'artist': 'Band'}, []),
    ]
    user.click(box(window, 'Automatically retrieve matches.'))

    user.click(window.searchButton)

    qtbot.waitUntil(lambda: window.label.text() == 'More than one album matches. None will be retrieved.')
    assert source.retrieved == []
    assert previews(mainwin) == [{}, {}, {}]


@pytest.fixture
def mp3tag_script_and_a_folder(clean_profile):
    """A script that loads, and a folder with a script's name, which opening
    raises on. Synthetic."""
    (mp3tag_folder() / 'Synthetic Mp3tag.src').write_text(MP3TAG_SCRIPT)
    (mp3tag_folder() / 'Synthetic Folder.src').mkdir()


def test_mp3tag_script_that_raises_is_left_out(mp3tag_script_and_a_folder, mainwin, user, qtbot, caplog, listed):
    # tagsources.txt: "A tag source that can't be loaded is left out, and the
    # reason is shown in the Tag Sources window and listed in **Messages**."
    # A folder where a script should be is a failure you can put right: one
    # line, and its traceback is only in the log file (menus.txt, Messages).
    # The script and folder are synthetic.
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    assert "Couldn't load Mp3tag script Synthetic Folder.src: [Errno 21] Is a directory" in window.label.text()
    assert mp3tag_listed(window) == ['Synthetic Mp3tag [M]']
    [message] = [
        r.getMessage()
        for r in caplog.get_records('setup')
        if r.levelno == logging.WARNING and 'Synthetic Folder' in r.getMessage()
    ]
    assert message.startswith(
        f"Couldn't load Mp3tag Tag Source {mp3tag_folder() / 'Synthetic Folder.src'}: [Errno 21] Is a directory"
    )
    [shown] = [m for m in listed.messages() if 'Synthetic Folder' in m.text()]
    assert shown.details() == ''
    assert 'IsADirectoryError' in shown.line


def test_built_in_source_that_cant_load_is_a_warning(monkeypatch, listed):
    # The docs are silent: a built-in tag source whose module can't be
    # imported (a missing library) is left out, and puddletag says so. The
    # error is synthetic.
    import puddlestuff.tagsources

    real = puddlestuff.tagsources.import_module

    def import_module(name):
        if name == 'puddlestuff.tagsources.discogs':
            raise ImportError('synthetic')
        return real(name)

    monkeypatch.setattr(puddlestuff.tagsources, 'import_module', import_module)

    sources = puddlestuff.tagsources.builtin_sources()

    assert 'Discogs.com' not in [source.name for source in sources]
    assert 'MusicBrainz' in [source.name for source in sources]
    assert ('WARNING', 'Tag source Discogs.com could not be loaded: synthetic') in listed()
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING' and 'Discogs.com' in m.english]
    assert 'ImportError: synthetic' in message.details()


def test_built_in_source_missing_a_module_names_it_without_a_traceback(monkeypatch, listed):
    # The docs are silent: a built-in source whose library isn't installed is
    # left out and the warning names the source, without the import's
    # traceback; the traceback goes to the log file, for anyone who needs it,
    # as the maintainer decided. The error is synthetic, as pyacoustid's
    # absence gives it.
    import puddlestuff.tagsources

    real = puddlestuff.tagsources.import_module

    def import_module(name):
        if name == 'puddlestuff.tagsources.acoust_id':
            raise ModuleNotFoundError("No module named 'acoustid'", name='acoustid')
        return real(name)

    monkeypatch.setattr(puddlestuff.tagsources, 'import_module', import_module)

    sources = puddlestuff.tagsources.builtin_sources()

    assert [source.name for source in sources] == ['Apple Music', 'Discogs.com', 'FreeDB', 'MusicBrainz']
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING']
    assert message.text() == "Tag source AcoustID could not be loaded: No module named 'acoustid'"
    assert message.details() == ''
    assert "ModuleNotFoundError: No module named 'acoustid'" in message.line


def test_built_in_sources_are_named_as_the_list_shows():
    # The docs are silent on the warning's wording; the maintainer chose the
    # name the Tag Sources window lists, and this keeps the two from drifting.
    from importlib import import_module

    import puddlestuff.tagsources

    names = {
        module: import_module(f'puddlestuff.tagsources.{module}').info.name
        for module in puddlestuff.tagsources.BUILTIN_SOURCES
    }

    assert names == puddlestuff.tagsources.BUILTIN_SOURCES


# Corner cases.


def test_emptied_fields_box_writes_every_field(mainwin, make_audio, tmp_path, qtbot, user):
    # tagsources.txt: "If left empty all the retrieved fields will be
    # written." Synthetic album and tracks.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    type_fields(user, window, 'title')
    type_fields(user, window, '')
    user.press(Key.Key_Delete)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)

    search(user, qtbot, window)
    click_album(user, window, 'Alpha')

    qtbot.waitUntil(lambda: previews(mainwin) == ALPHA_PREVIEWS)


def test_sort_option_editor_adds_to_an_empty_list(mainwin, make_audio, tmp_path, qtbot, user, dialogs):
    # preferences.txt: "Use the dialog brought up by clicking 'Edit' to
    # bring up an editor for the sort options." The docs don't say what
    # Add does with no option left; this is what puddletag does. Synthetic
    # options.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    dialog = user.open_preferences('Tag Sources')
    page = dialog.stack.currentWidget()
    editor = sort_editor(user, qtbot, page)
    lb = editor.listbox
    for _ in range(2):
        user.click(lb.viewport(), lb.visualItemRect(lb.item(0)).center())
        user.click(tool_button(editor, 'Remove'))
    assert lb.count() == 0

    dialogs.answer('QInputDialog.getItem', ('album', True))
    user.click(tool_button(editor, 'Add'))

    assert listed_options(editor) == ['album']
    assert dialogs.calls[-1][1][4] == []
    assert dialogs.calls[-1][1][5] == 0


def test_enter_while_searching_starts_no_second_search(mainwin, make_audio, tmp_path, qtbot, user):
    # The docs are silent: tagsources.txt says only that text in the Search
    # Box is used to search with. This is what puddletag does. Synthetic
    # source and files.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    source = the_source()
    release = threading.Event()
    original = source.keyword_search
    source.keyword_search = lambda text: (release.wait(5), original(text))[1]

    user.click(window.searchEdit)
    user.type('Alpha')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: not window.searchButton.isEnabled())
    user.press(Key.Key_Return)
    release.set()

    qtbot.waitUntil(lambda: window.label.text() == 'Searching complete.')
    assert source.keywords == ['Alpha']


@pytest.fixture
def synthetic_mapped(clean_profile):
    """The window's last source is Synthetic, and a mapping names it.
    Synthetic."""
    config = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf'))
    config.set('tagsources', 'lastsource', 'Synthetic')
    Path(CONFIGDIR, 'mappings').write_text('Synthetic,title,subtitle\n', encoding='utf-8')


def test_mapping_for_the_source_the_window_opens_on(synthetic_mapped, mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "You can also set mappings for Tag Sources using the
    # **exact** Tag Source's name." and "Mappings apply the next time you
    # start puddletag." Synthetic source and mapping.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user)
    assert window.sourcelist.currentText() == 'Synthetic'

    search(user, qtbot, window)
    click_album(user, window, 'Alpha')

    expected = [{('subtitle' if k == 'title' else k): v for k, v in p.items()} for p in ALPHA_PREVIEWS]
    qtbot.waitUntil(lambda: previews(mainwin) == expected)


@pytest.fixture(params=['not a number', None], ids=['text', 'null'])
def unreadable_score(request, clean_profile):
    """tagsources.conf with a Minimum Score that isn't a number, next to a
    saved API Key. Synthetic."""
    config = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf'))
    config.set('Configurable', 'Minimum Score', request.param)
    config.set('Configurable', 'API Key', 'Saved key')


def test_saved_score_that_is_not_a_number_shows_the_default(
    unreadable_score, more_sources, mainwin, make_audio, tmp_path, qtbot, user
):
    # The docs are silent: tut4.txt says only that the Tag Source's
    # behaviour can be configured. The maintainer's choice (not a quote): a
    # saved value that can't be read gives that preference its default and
    # leaves the others as saved. Synthetic source and saved values.
    window, paths = load(mainwin, make_audio, tmp_path, qtbot, user, select=False)
    user.pick(window.sourcelist, 'Configurable')
    # A combo is applied as the index of its choice.
    assert instance(Configurable).applied == [[True, 1, 'Saved key', 80]]

    dialog = configure_dialog(user, qtbot, window)

    assert configure_values(dialog) == [True, 'Large', 'Saved key', 80]


# Preferences across languages.


def install_translation(code):
    """puddletag's own translation for that language, installed as the
    launcher installs the chosen one."""
    translator = QTranslator()
    assert translator.load(f'translations:puddletag_{code}.qm')
    QApplication.installTranslator(translator)
    return translator


@pytest.fixture
def german():
    """puddletag shown in German. A test lists it before mainwin: the
    sources translate their labels when the window builds them."""
    translator = install_translation('de')
    yield translator
    QApplication.removeTranslator(translator)


@pytest.fixture
def italian():
    """puddletag shown in Italian, as german."""
    translator = install_translation('it')
    yield translator
    QApplication.removeTranslator(translator)


def open_tag_sources(user, qtbot):
    """The Tag Sources window, opened from the Windows menu by its title
    in the language shown, unless it's open already (after a restart the
    layout may show it)."""
    window = tag_sources_window()
    if not window.isVisible():
        user.click_menu(QApplication.translate('Dialogs', 'Tag Sources'))
        qtbot.waitUntil(window.isVisible)
    return window


def saved_section(name):
    return PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf')).data[name]


class Named:
    """A tag source whose preferences give the names their values are
    saved under, the example plugin's fourth item. applyPrefs records
    each list of values it's given. Synthetic."""

    group_by = ['album', 'artist']
    name = 'Named'

    def __init__(self):
        self.applied = []
        self.preferences = [['Genre to add', TEXT, '', 'genre'], ['Retrieve the year', CHECKBOX, True, 'year']]

    def applyPrefs(self, values):
        self.applied.append(values)

    def search(self, album, artists):
        return []


@pytest.fixture
def named_source(synthetic):
    """Adds Named to the window's list, after Synthetic. A test lists it
    before mainwin; the synthetic fixture puts the list back."""
    tagsources.tagsources.append(Named)


@pytest.fixture
def named_saved_under_labels(clean_profile):
    """tagsources.conf as puddletag saved Named's values before its
    preferences had names: under their labels. Synthetic."""
    config = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf'))
    config.set('Named', 'Genre to add', 'Blues')
    config.set('Named', 'Retrieve the year', False)


@pytest.fixture
def musicbrainz_saved_in_english(clean_profile):
    """tagsources.conf as puddletag 2.5.0 left it for a user it showed in
    English: MusicBrainz's preferences under their English labels.
    Synthetic values."""
    config = PuddleConfig(str(Path(CONFIGDIR) / 'tagsources.conf'))
    config.set('MusicBrainz', 'Amount of images to retrieve:', 1)
    config.set('MusicBrainz', 'Cover size to retrieve:', 0)
    config.set('MusicBrainz', 'Retrieve Cover', False)


def test_preferences_saved_in_german_show_after_switching_to_english(
    german, mainwin, qtbot, user, restart, translation
):
    # preferences.txt, Language: "Choose the language puddletag is shown in
    # ... The change takes effect the next time you start puddletag."; tut4.txt:
    # "You can configure the Tag Source's behaviour ... by clicking on the
    # Configuration icon." The docs don't say the values stay across the
    # change; the maintainer's decision: they do.
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'MusicBrainz')
    user.activate()
    dialog = configure_dialog(user, qtbot, window)
    check, size, amount = dialog._controls
    assert check.text() == translation('de', 'MusicBrainz', 'Retrieve Cover')
    user.click(check, QPoint(8, check.height() // 2))
    user.pick(size, size.itemText(0))
    user.activate(dialog)
    user.pick(amount, amount.itemText(1))
    user.activate(dialog)
    user.click(push_button(dialog, QApplication.translate('QPlatformTheme', 'OK')))
    qtbot.waitUntil(lambda: not dialog.isVisible())
    saved = saved_section('MusicBrainz')

    QApplication.removeTranslator(german)
    win = restart()
    user = type(user)(qtbot, win)
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'MusicBrainz')
    user.activate(win)
    dialog = configure_dialog(user, qtbot, window)
    check, size, amount = dialog._controls
    shown = (check.text(), check.isChecked(), size.currentText(), amount.currentText())
    user.click(push_button(dialog, 'Cancel'))

    assert saved == {'Amount of images to retrieve:': 1, 'Cover size to retrieve:': 0, 'Retrieve Cover': False}
    assert shown == ('Retrieve Cover', False, 'Small', 'All (can take a while)')


def test_preferences_saved_in_english_show_in_a_new_translation(
    musicbrainz_saved_in_english, italian, mainwin, qtbot, user, translation
):
    # preferences.txt, Language: "<Autodetect> uses your system's language";
    # 2.5.0 had no Italian translation. The docs don't say the values stay;
    # the maintainer's decision. Synthetic values.
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'MusicBrainz')
    user.activate()
    dialog = configure_dialog(user, qtbot, window)
    check, size, amount = dialog._controls

    shown = (check.text(), check.isChecked(), size.currentIndex(), amount.currentIndex())

    user.click(push_button(dialog, QApplication.translate('QPlatformTheme', 'Cancel')))
    assert shown == (translation('it', 'MusicBrainz', 'Retrieve Cover'), False, 0, 1)


def test_preference_with_a_name_of_its_own_is_saved_under_it(named_source, mainwin, qtbot, user):
    # The example plugin, item 4: "the name its value is saved under in
    # ~/.config/puddletag/tagsources.conf; without one, the text of 1. is
    # used." Synthetic source.
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'Named')
    user.activate()
    dialog = configure_dialog(user, qtbot, window)
    text, check = dialog._controls
    replace_text(user, text, 'Jazz')
    user.click(check, QPoint(8, check.height() // 2))

    user.click(push_button(dialog, 'OK'))
    qtbot.waitUntil(lambda: not dialog.isVisible())

    assert instance(Named).applied[-1] == ['Jazz', False]
    assert saved_section('Named') == {'genre': 'Jazz', 'year': False}


def test_preference_with_a_name_reads_the_value_saved_under_its_label(
    named_saved_under_labels, named_source, mainwin, qtbot, user
):
    # The example plugin, item 4: "A value saved under the text of 1. before
    # is still read." Synthetic source and values.
    assert instance(Named).applied == [['Blues', False]]
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'Named')
    user.activate()

    dialog = configure_dialog(user, qtbot, window)
    text, check = dialog._controls
    shown = (text.text(), check.isChecked())

    user.click(push_button(dialog, 'Cancel'))
    assert shown == ('Blues', False)


def test_discogs_api_key_is_saved_as_api_key(mainwin, qtbot, user, monkeypatch):
    # tagsources.txt: "paste it into the tag source's **API Key** preference:
    # puddletag sends it with each request to Discogs' API. It is stored as
    # plain text in puddletag's configuration." The name it's stored under is
    # the maintainer's decision. Synthetic token.
    monkeypatch.setattr(discogs, 'API_KEY', discogs.API_KEY)
    monkeypatch.setattr(discogs, 'R_ID', discogs.R_ID)
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'Discogs.com')
    user.activate()
    dialog = configure_dialog(user, qtbot, window)
    retrieve, size, field, key = dialog._controls
    replace_text(user, key, 'synthetic-token')

    user.click(push_button(dialog, 'OK'))
    qtbot.waitUntil(lambda: not dialog.isVisible())

    assert saved_section('Discogs.com') == {
        'API Key': 'synthetic-token',
        'Cover size to retrieve': 1,
        'Field to use for discogs_id': discogs.R_ID_DEFAULT,
        'Retrieve Cover': True,
    }
    assert discogs.API_KEY == 'synthetic-token'


def test_damaged_reply_is_an_error_the_window_names(mainwin, user, qtbot, web_server, monkeypatch, listed):
    # The example plugin: "turns every failure into a RetrievalError", which
    # the Tag Sources window shows. A gzip reply that breaks off is synthetic.
    release = (Path(__file__).parent.parent / 'data' / 'discogs' / 'release-249504.json').read_bytes()
    monkeypatch.setattr(discogs, 'RELEASE_URL', web_server.url + '/releases/%s')
    web_server.add('/releases/249504', gzip.compress(release)[:-6], headers={'Content-Encoding': 'gzip'})
    window = open_tag_sources(user, qtbot)
    user.pick(window.sourcelist, 'Discogs.com')
    user.click(window.searchEdit)
    user.type('249504')

    search_ended(user, qtbot, window)

    assert window.label.text().startswith('An error occurred: Connection Error: ')
    assert [m for m in listed() if m[0] in ('ERROR', 'WARNING')] == []


def test_busy_server_is_asked_once_more(mainwin, user, qtbot, web_server, clock, monkeypatch, listed):
    # tagsources.txt: "puddletag then waits a few seconds and asks once more,
    # and says so on the line under the results." A busy MusicBrainz is
    # synthetic.
    busy = '127.0.0.1 is busy (HTTP Error 503: Service Unavailable): trying once more in a few seconds.'
    monkeypatch.setattr(musicbrainz, 'SERVER', web_server.url + '/ws/2/')
    data = Path(__file__).parent.parent / 'data' / 'musicbrainz' / 'search-abbey-road-the-beatles.xml'
    web_server.add('/ws/2/release/', data, content_type='application/xml')
    web_server.add('/ws/2/release/', b'', status=503, times=1)
    shown = []

    def collect(text):
        shown.append(text)

    tagsources.status_obj.statusChanged.connect(collect)
    try:
        window = open_tag_sources(user, qtbot)
        user.pick(window.sourcelist, 'MusicBrainz')
        user.click(window.searchEdit)
        user.type('The Beatles;Abbey Road')

        search_ended(user, qtbot, window)
    finally:
        tagsources.status_obj.statusChanged.disconnect(collect)

    assert shown == [busy]
    assert window.label.text() == 'Searching complete.'
    assert ('INFO', busy) in listed()
    assert clock.sleeps == [2]
