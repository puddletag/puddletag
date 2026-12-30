"""Covers in the Artwork window and in Extended Tags, edited as a user
edits them: right-click the picture or use the buttons beside it, then
File->Save (tut3.txt: "covers you modify aren't saved automatically. You
still need to use Save from the File menu"), and the fields Extended
Tags shows (menus.txt: "With it you can edit/see all the supported
fields in a file"). Each change is checked in the window and in the
file. Synthetic files and images.
"""

import os

import mutagen.apev2
import mutagen.flac
import mutagen.id3
import mutagen.mp4
import pytest
from PyQt6.QtCore import QBuffer, QIODevice, QMimeData, QPointF, QRect, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QPushButton

from puddlestuff import audioinfo, http
from puddlestuff.helperwin import EditField, ExTags
from puddlestuff.mainwin.artwork import ArtworkWidget
from puddlestuff.puddleobjects import PicWidget
from puddlestuff.tagsources import RetrievalError
from tag_values import in_file

pytestmark = pytest.mark.ui

Key = Qt.Key
Alt = Qt.KeyboardModifier.AltModifier
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier


def image(form, width):
    """A real image, so that its MIME type can be told from its data; the
    width tells images apart."""
    picture = QImage(width, 1, QImage.Format.Format_RGB32)
    picture.fill(0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, form)
    return bytes(buffer.data())


FRONT = {'data': image('PNG', 10), 'description': 'Front', 'imagetype': 3, 'mime': 'image/png'}
BACK = {'data': image('PNG', 20), 'description': 'Back', 'imagetype': 4, 'mime': 'image/png'}


def drag_onto(label, mime):
    """Drags mime data over a picture and drops it there, as a file manager
    does: enter, move, drop, on the picture's viewport. Returns whether the
    picture took the drag."""
    viewport = label.viewport()
    pos = QPointF(viewport.rect().center())
    action, button, none = (Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    enter = QDragEnterEvent(pos.toPoint(), action, mime, button, none)
    QApplication.sendEvent(viewport, enter)
    if not enter.isAccepted():
        return False
    QApplication.sendEvent(viewport, QDragMoveEvent(pos.toPoint(), action, mime, button, none))
    QApplication.sendEvent(viewport, QDropEvent(pos, action, mime, button, none))
    return True


def file_urls(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    return mime


def put(path, *covers):
    """Covers as another program writes them, with mutagen."""
    if path.suffix == '.flac':
        audio = mutagen.flac.FLAC(str(path))
        for cover in covers:
            picture = mutagen.flac.Picture()
            picture.data, picture.desc, picture.mime, picture.type = (
                cover['data'],
                cover['description'],
                cover['mime'],
                cover['imagetype'],
            )
            audio.add_picture(picture)
        audio.save()
    else:
        tags = mutagen.id3.ID3(str(path))
        for cover in covers:
            tags.add(
                mutagen.id3.APIC(
                    encoding=3,
                    mime=cover['mime'],
                    type=cover['imagetype'],
                    desc=cover['description'],
                    data=cover['data'],
                )
            )
        tags.save()


def stored(path):
    """The covers the file keeps, as mutagen reads them."""
    if path.suffix == '.flac':
        pictures = mutagen.flac.FLAC(str(path)).pictures
    else:
        pictures = mutagen.id3.ID3(str(path)).getall('APIC')
    return [{'data': p.data, 'description': p.desc, 'imagetype': p.type, 'mime': p.mime} for p in pictures]


@pytest.fixture
def load(user, make_audio, tmp_path):
    """load('mp3', [FRONT], []) makes one file per list of covers, each
    with album 'Album' and its own title, and loads them."""

    def load(ext, *covers_per_file, **tags):
        music = tmp_path / 'music'
        paths = []
        for number, covers in enumerate(covers_per_file, 1):
            path = make_audio(f'0{number}.{ext}', music, **{'album': 'Album', 'title': f'Title {number}', **tags})
            put(path, *covers)
            paths.append(path)
        user.load(music, files=paths)
        return paths

    return load


def select(user, count):
    user.click_cell(user.cell(0, 'title'))
    if count > 1:
        user.click_cell(user.cell(count - 1, 'title'), Shift)


def artwork(user, mainwin, qtbot):
    """Windows->Artwork; the picture and its controls."""
    user.click_menu('Artwork')
    [window] = mainwin.findChildren(ArtworkWidget)
    qtbot.waitUntil(window.isVisible)
    return window.picwidget


def right_click(user, pic, name):
    user.right_click(pic.label, pic.label.rect().center(), name)


def describe(user, pic, text):
    user.click(pic._image_desc)
    user.press(Key.Key_A, Ctrl)
    user.type(text)


def pick_type(user, qtbot, pic, text):
    """The cover type button's menu, e.g. '[CB] Cover (back)'."""
    button = pic._image_type
    user.click(button)
    menu = button.menu()
    qtbot.waitUntil(menu.isVisible)
    [action] = [a for a in menu.actions() if a.text() == text]
    user.click(menu, menu.actionGeometry(action).center())


def shown_cover(pic):
    return pic.context, pic.images[pic.currentImage]['description']


def extended_tags(qtbot):
    qtbot.waitUntil(lambda: any(isinstance(w, ExTags) and w.isVisible() for w in QApplication.topLevelWidgets()))
    [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, ExTags) and w.isVisible()]
    return window


def rows(window):
    return [(window.table.item(row, 0).text(), window.get_field(row)[1]) for row in range(window.table.rowCount())]


def edit_value(user, qtbot, window, field, text, column=1):
    """Double-clicks the field's row (its value, or with column=0 its
    name) and types text over what the Edit Field dialog holds."""
    [row] = [r for r in range(window.table.rowCount()) if window.table.item(r, 0).text() == field]
    item = window.table.item(row, column)
    user.double_click(window.table.viewport(), window.table.visualItemRect(item).center())
    qtbot.waitUntil(lambda: any(isinstance(w, EditField) and w.isVisible() for w in QApplication.topLevelWidgets()))
    [dialog] = [w for w in QApplication.topLevelWidgets() if isinstance(w, EditField) and w.isVisible()]
    user.activate(dialog)
    user.press(Key.Key_A, Ctrl)
    user.type(text)
    [button] = [b for b in dialog.findChildren(QPushButton) if b.text() == 'E&dit']
    user.click(button)


THIRD = {'data': image('PNG', 30), 'description': 'Artist', 'imagetype': 8, 'mime': 'image/png'}


def add_cover(user, dialogs, pic, path):
    dialogs.answer('QFileDialog.getOpenFileName', (str(path), ''))
    right_click(user, pic, '&Add cover')


@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_add_cover(mainwin, user, load, qtbot, dialogs, tmp_path, ext):
    # tut3.txt: "right click on the shown picture container to get a menu.
    # With it you can add/remove/edit artwork", "For ID3, be sure to
    # always add descriptions for your covers in the text box just below"
    # and "Choose a cover type by clicking the button next to the
    # description box."
    [path] = load(ext, [])
    png = tmp_path / 'cover.png'
    png.write_bytes(image('PNG', 10))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == '2/2'
    assert pic.currentImage == 1

    add_cover(user, dialogs, pic, png)
    assert pic.context == '3/3'
    assert pic._image_type.text() == 'CF'
    assert pic._image_desc.text() == ''

    describe(user, pic, 'Back')
    pick_type(user, qtbot, pic, '[CB] Cover (back)')
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: bool(stored(path)))

    cover = {'data': image('PNG', 10), 'description': 'Back', 'imagetype': 4, 'mime': 'image/png'}
    assert stored(path) == [cover]
    [shown] = mainwin._table.model().taginfo[0].images
    assert (shown['description'], shown['imagetype']) == ('Back', 4)


def test_cover_not_saved_until_save(mainwin, user, load, qtbot, dialogs, tmp_path):
    # tut3.txt: "covers you modify aren't saved automatically. You still
    # need to use Save from the File menu."
    [path] = load('mp3', [])
    png = tmp_path / 'cover.png'
    png.write_bytes(image('PNG', 10))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, png)
    assert pic.context == '3/3'
    user.wait_until_idle()
    assert stored(path) == []

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: bool(stored(path)))
    [cover] = stored(path)
    assert (cover['description'], cover['imagetype']) == ('', 3)


def test_remove_cover(mainwin, user, load, qtbot):
    # tut3.txt: "options for adding/removing artwork".
    [path] = load('mp3', [FRONT, BACK])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert shown_cover(pic) == ('3/4', 'Front')

    right_click(user, pic, '&Remove cover')
    assert shown_cover(pic) == ('3/3', 'Back')

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: len(stored(path)) == 1)
    assert stored(path) == [BACK]


def test_remove_last_cover(mainwin, user, load, qtbot):
    # tut3.txt: "options for adding/removing artwork".
    [path] = load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == '3/3'

    right_click(user, pic, '&Remove cover')
    assert pic.currentImage == 1

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: stored(path) == [])


def test_keep_leaves_each_cover(mainwin, user, load, qtbot):
    from puddlestuff.mainwin.tagpanel import FrameCombo

    # tut3.txt: "<keep> will leave artwork unmodified for each file."
    paths = load('mp3', [FRONT], [BACK])
    pic = artwork(user, mainwin, qtbot)
    select(user, 2)
    assert pic.context == 'Cover Varies'
    assert pic.currentImage == 0

    [panel] = mainwin.findChildren(FrameCombo)
    user.click(panel.combos['album'].lineEdit())
    user.press(Key.Key_A, Ctrl)
    user.type('New')
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: all(in_file(p).get('album') == ['New'] for p in paths))

    assert stored(paths[0]) == [FRONT]
    assert stored(paths[1]) == [BACK]


def test_blank_removes_covers(mainwin, user, load, qtbot):
    # tut3.txt: "If the picture should <blank> artwork will be removed
    # upon saving."
    paths = load('mp3', [FRONT], [BACK])
    pic = artwork(user, mainwin, qtbot)
    select(user, 2)
    user.click(pic.next)
    assert pic.currentImage == 1
    assert pic.images[1]['description'] == '<blank>'

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: all(stored(p) == [] for p in paths))


def test_blank_removes_several_covers_of_one_file(mainwin, user, load, qtbot):
    # tut3.txt: "If the picture should <blank> artwork will be removed
    # upon saving." (#416: a file with several covers.)
    [path] = load('mp3', [FRONT, BACK, THIRD])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == '3/5'

    user.click(pic.prev)
    assert pic.currentImage == 1

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: stored(path) == [])


def test_blank_cant_be_changed(mainwin, user, load, qtbot):
    # tut3.txt: "If the picture should <blank> artwork will be removed
    # upon saving." <blank> is not a cover, so nothing in it can be edited
    # (docs silent: synthetic expectation).
    load('mp3', [], [])
    select(user, 1)
    pic = artwork(user, mainwin, qtbot)
    assert pic.context == '2/2'

    assert not pic.editpic.isEnabled()
    assert not pic.removepic.isEnabled()
    assert not pic._image_desc.isEnabled()
    assert pic.addpic.isEnabled()


def test_two_covers_without_descriptions(mainwin, user, load, qtbot, dialogs, tmp_path):
    # tut3.txt: "For ID3, be sure to always add descriptions for your
    # covers ... since the ID3 standard doesn't allow for covers to have
    # the same description".
    [path] = load('mp3', [])
    first, second = tmp_path / 'first.png', tmp_path / 'second.png'
    first.write_bytes(image('PNG', 10))
    second.write_bytes(image('PNG', 20))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, first)
    add_cover(user, dialogs, pic, second)
    assert pic.context == '4/4'

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: len(stored(path)) == 2)
    assert {c['description']: c['data'] for c in stored(path)} == {'': image('PNG', 10), ' ': image('PNG', 20)}


def test_change_description_and_type_of_existing_cover(mainwin, load, qtbot, user):
    # tut3.txt: "right click on the shown picture container to get a menu.
    # With it you can add/remove/edit artwork" and "covers you modify aren't
    # saved automatically. You still need to use Save from the File menu."
    old = dict(FRONT, description='Old')
    paths = load('mp3', [old], [old])
    pic = artwork(user, mainwin, qtbot)
    select(user, 2)
    describe(user, pic, 'New')
    pick_type(user, qtbot, pic, '[CB] Cover (back)')
    user.activate()
    user.click_menu('&Save')
    expected = [dict(FRONT, description='New', imagetype=4)]
    qtbot.waitUntil(lambda: all(stored(path) == expected for path in paths))


def test_change_cover(mainwin, load, tmp_path, dialogs, qtbot, user):
    # tut3.txt: "right click on the shown picture container to get a menu.
    # With it you can add/remove/edit artwork".
    [path] = load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    new = tmp_path / 'new.png'
    new.write_bytes(image('PNG', 20))
    dialogs.answer('QFileDialog.getOpenFileName', (str(new), ''))
    right_click(user, pic, '&Change cover')
    user.activate()
    user.click_menu('&Save')
    expected = [dict(FRONT, data=image('PNG', 20))]
    qtbot.waitUntil(lambda: stored(path) == expected)


def test_cover_in_preview_mode(load, mainwin, user, qtbot, dialogs, tmp_path):
    # menus.txt: "Be aware if previews have been enabled ... then nothing
    # will get written. Only the preview will get updated." and Write
    # Previews: "they'll get written to the files".
    [path] = load('mp3', [])
    source = tmp_path / 'cover.png'
    source.write_bytes(image('PNG', 10))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    user.press(Key.Key_P, Ctrl | Shift)
    dialogs.answer('QFileDialog.getOpenFileName', (str(source), ''))
    right_click(user, pic, '&Add cover')
    user.activate()
    user.click_menu('&Save')

    assert stored(path) == []
    assert mainwin._table.model().taginfo[0].preview['__image'][0]['data'] == image('PNG', 10)

    user.click_menu('&Write Previews')
    qtbot.waitUntil(lambda: bool(stored(path)))
    [cover] = stored(path)
    assert (cover['imagetype'], cover['mime']) == (3, 'image/png')


def test_copy_and_paste_cover(load, mainwin, user, qtbot):
    # Synthetic: the docs (tut3.txt) list adding, removing and editing a
    # cover only; copy and paste come from issues #428 and #1042.
    paths = load('mp3', [FRONT], [])
    pic = artwork(user, mainwin, qtbot)
    user.click_cell(user.cell(0, 'title'))
    right_click(user, pic, 'C&opy cover')
    user.click_cell(user.cell(1, 'title'))
    assert user.action('&Paste cover').isEnabled()
    right_click(user, pic, '&Paste cover')
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: len(stored(paths[1])) == 1)

    assert len(stored(paths[1])) == 1
    pasted = stored(paths[1])[0]
    assert (pasted['data'], pasted['mime']) == (FRONT['data'], FRONT['mime'])


def test_save_cover_to_file(load, mainwin, user, qtbot, dialogs, tmp_path):
    # Synthetic: the docs don't describe Save cover to file; issue #457
    # ("Mp3tag preserves image quality") reports it.
    # The padding after the image keeps Qt's re-encoding from being identical.
    data = image('JPEG', 30) + bytes(16)
    load('mp3', [dict(FRONT, data=data, mime='image/jpeg')])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    out = tmp_path / 'saved.jpg'
    dialogs.answer('QFileDialog.getSaveFileName', (str(out), ''))
    right_click(user, pic, '&Save cover to file')

    assert out.exists()
    assert QImage(str(out)).width() == 30
    assert out.read_bytes() == data


def test_oversized_flac_cover_is_reported(load, mainwin, user, qtbot, dialogs, listed, tmp_path):
    # Issue #937: "Puddletag should recognize that the file is too big,
    # stop the process and inform the user about it". Synthetic: a PNG
    # followed by zero bytes, over the 16 MiB a FLAC metadata block holds.
    [path] = load('flac', [])
    big = tmp_path / 'big.png'
    big.write_bytes(image('PNG', 10) + bytes(2**24))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    dialogs.answer('QFileDialog.getOpenFileName', (str(big), ''))
    right_click(user, pic, '&Add cover')
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: len(listed()) == 1)

    [(level, text)] = listed()
    assert level == 'ERROR'
    assert text.startswith(f"Couldn't write {path}: ")
    assert 'block is too long to write' in text
    assert stored(path) == []
    assert mainwin._table.model().taginfo[0].images == []
    assert mainwin.isVisible()


def rename_field(user, qtbot, window, field, name):
    """Double-clicks the field's name and types the new one into the Edit
    Field dialog's Field box, which Alt+F focuses."""
    [row] = [r for r in range(window.table.rowCount()) if window.table.item(r, 0).text() == field]
    item = window.table.item(row, 0)
    user.double_click(window.table.viewport(), window.table.visualItemRect(item).center())
    qtbot.waitUntil(lambda: any(isinstance(w, EditField) and w.isVisible() for w in QApplication.topLevelWidgets()))
    [dialog] = [w for w in QApplication.topLevelWidgets() if isinstance(w, EditField) and w.isVisible()]
    user.activate(dialog)
    user.press(Key.Key_F, Alt)
    user.press(Key.Key_A, Ctrl)
    user.type(name)
    [button] = [b for b in dialog.findChildren(QPushButton) if b.text() == 'E&dit']
    user.click(button)


def edit_cell(user, qtbot, row, field, text):
    """Types text into the row's cell for the field."""
    user.double_click_cell(user.cell(row, field))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: user.table.model().data(user.cell(row, field)) == text)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


@pytest.mark.parametrize('how', ['menu', 'right-click', 'shortcut'])
def test_open_extended_tags(load, user, qtbot, how):
    # menus.txt: "Open's the Extended Tags Dialog. With it you can edit/see
    # all the supported fields in a file."
    [path] = load('mp3', [FRONT])
    user.click(user.table.viewport(), user.table.viewport().rect().bottomRight())
    assert user.table.selectedRows == []
    assert not user.action('E&xtended Tags').isEnabled()
    user.click_cell(user.cell(0, 'title'))
    assert user.action('E&xtended Tags').isEnabled()
    if how == 'menu':
        user.click_menu('E&xtended Tags')
    elif how == 'shortcut':
        user.press(Key.Key_E, Ctrl)
    else:
        user.right_click_cell(user.cell(0, 'title'), 'E&xtended Tags')
    win = extended_tags(qtbot)
    assert rows(win) == [('album', 'Album'), ('title', 'Title 1')]
    assert win.piclabel.images[0]['description'] == 'Front'
    assert win.windowTitle() == f'Extended Tags: {path.name}'
    win.close()


def test_edit_field_in_every_selected_file(load, user, qtbot):
    # #218. menus.txt: "With it you can edit/see all the supported fields in
    # a file."
    paths = load('mp3', [], [], [])
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    assert user.table.selectedRows == [0, 1, 2]
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    edit_value(user, qtbot, win, 'album', 'New')
    assert ('album', 'New') in rows(win)
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all(in_file(p)['album'] == ['New'] for p in paths))
    assert [in_file(p)['title'] for p in paths] == [['Title 1'], ['Title 2'], ['Title 3']]


@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_add_cover_in_extended_tags(load, user, qtbot, dialogs, tmp_path, ext):
    # tut3.txt: "Extended tags has buttons for these operations next to the
    # picture."
    [path] = load(ext, [])
    picture = tmp_path / 'front.png'
    picture.write_bytes(image('PNG', 10))
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    user.activate(win)
    pic = win.piclabel
    dialogs.answer('QFileDialog.getOpenFileName', (str(picture), ''))
    user.click(pic.addpic)
    describe(user, pic, 'Front')
    user.press(Key.Key_T, Alt)
    user.press(Key.Key_Down)
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: bool(stored(path)))
    assert stored(path) == [{'data': image('PNG', 10), 'description': 'Front', 'imagetype': 4, 'mime': 'image/png'}]


def test_edit_keeps_covers_that_differ(load, user, qtbot):
    # #656: "Editing tags via 'extended tags' deletes embedded album art if
    # multiple files with different covers are selected".
    paths = load('mp3', [FRONT], [BACK])
    select(user, 2)
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    assert win.piclabel.context == 'Cover Varies'
    edit_value(user, qtbot, win, 'album', 'New')
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all(in_file(p)['album'] == ['New'] for p in paths))
    assert stored(paths[0]) == [FRONT]
    assert stored(paths[1]) == [BACK]


def test_preview_shown_bold(load, user, qtbot):
    # menus.txt, Preview Mode: "any values you change that differ from the
    # original will be shown as emboldened text in the File-View and
    # Extended Tags dialog."
    load('mp3', [])
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_P, Ctrl | Shift)
    edit_cell(user, qtbot, 0, 'title', 'New')
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    [title] = [r for r in range(win.table.rowCount()) if win.table.item(r, 0).text() == 'title']
    [album] = [r for r in range(win.table.rowCount()) if win.table.item(r, 0).text() == 'album']
    assert win.table.item(title, 1).font().bold()
    assert not win.table.item(album, 1).font().bold()
    win.close()


def test_rename_field_of_one_file(load, user, qtbot):
    # #466: renaming a field in Extended Tags moves its value. menus.txt:
    # "With it you can edit/see all the supported fields in a file."
    [path] = load('flac', [], bailable='Yes')
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    rename_field(user, qtbot, win, 'bailable', 'quodlibet::bailable')
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: 'quodlibet::bailable' in in_file(path))
    tags = in_file(path)
    assert tags['quodlibet::bailable'] == ['Yes']
    assert 'bailable' not in tags


def test_value_set_back_shown_in_italics(mainwin, user, load, qtbot):
    # menus.txt, Preview Mode: "Values that you've changed, but are the
    # same as the underlying value will be shown in italics."
    load('mp3', [])
    user.press(Key.Key_P, Ctrl | Shift)
    edit_cell(user, qtbot, 0, 'album', 'X')
    edit_cell(user, qtbot, 0, 'album', 'Album')
    select(user, 1)
    user.press(Key.Key_E, Ctrl)
    window = extended_tags(qtbot)
    [row] = [r for r in range(window.table.rowCount()) if window.table.item(r, 0).text() == 'album']
    assert window.table.item(row, 1).font().italic()
    window.close()


def test_edit_keeps_covers_that_differ_in_a_translated_window(load, mainwin, qtbot, user, translation):
    # menus.txt: "With it you can edit/see all the supported fields in a
    # file", and tut3.txt: "<keep> will leave artwork unmodified for each
    # file." (#656: editing a field must not delete the covers.) Synthetic
    # files; the German translation is one of the program's own.
    from PyQt6.QtCore import QTranslator

    translator = QTranslator()
    assert translator.load('translations:puddletag_de.qm')
    QApplication.installTranslator(translator)
    try:
        paths = load('mp3', [FRONT], [BACK])
        select(user, 2)
        user.press(Key.Key_E, Ctrl)
        win = extended_tags(qtbot)
        assert win.piclabel.context == translation('de', 'Artwork Context', 'Cover Varies')
        user.activate(win)
        # edit_value presses the English 'E&dit'; the dialog's button
        # is German here, so the dialog is driven by hand.
        [row] = [r for r in range(win.table.rowCount()) if win.table.item(r, 0).text() == 'album']
        item = win.table.item(row, 1)
        user.double_click(win.table.viewport(), win.table.visualItemRect(item).center())
        qtbot.waitUntil(lambda: any(isinstance(w, EditField) and w.isVisible() for w in QApplication.topLevelWidgets()))
        [dialog] = [w for w in QApplication.topLevelWidgets() if isinstance(w, EditField) and w.isVisible()]
        user.activate(dialog)
        user.press(Key.Key_A, Ctrl)
        user.type('New')
        edit = translation('de', 'Edit Field', 'E&dit')
        [button] = [b for b in dialog.findChildren(QPushButton) if b.text() == edit]
        user.click(button)
        assert ('album', 'New') in rows(win)
        user.click(win.okcancel.okButton)
        qtbot.waitUntil(lambda: all(in_file(p)['album'] == ['New'] for p in paths))
        assert stored(paths[0]) == [FRONT]
        assert stored(paths[1]) == [BACK]
    finally:
        QApplication.removeTranslator(translator)


def load_values(mainwin, make_audio, tmp_path, qtbot, user, values, covers=()):
    """One FLAC per value, with that value in 'bailable' and the cover of
    its number if any; all selected."""
    music = tmp_path / 'music'
    paths = [
        make_audio(f'0{number}.flac', music, album='Album', title=f'Title {number}', bailable=value)
        for number, value in enumerate(values, 1)
    ]
    for path, cover in zip(paths, covers):
        put(path, cover)
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == len(paths))
    user.activate()
    select(user, len(paths))
    return paths


def test_rename_field_of_several_files(mainwin, make_audio, tmp_path, qtbot, user):
    # No docs sentence covers renaming; the report is #466. Synthetic: two
    # files with different values of the same field.
    paths = load_values(mainwin, make_audio, tmp_path, qtbot, user, ['Yes', 'No'])
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    assert ('bailable', '<keep>') in rows(win)
    rename_field(user, qtbot, win, 'bailable', 'quodlibet::bailable')
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all('quodlibet::bailable' in in_file(p) for p in paths))
    assert [in_file(p)['quodlibet::bailable'] for p in paths] == [['Yes'], ['No']]
    assert all('bailable' not in in_file(p) for p in paths)


def test_rename_field_and_edit_another_in_one_dialog(mainwin, make_audio, tmp_path, qtbot, user):
    # Synthetic: renaming a <keep> row must not stop the other edits and
    # the covers from being written.
    paths = load_values(mainwin, make_audio, tmp_path, qtbot, user, ['Yes', 'No'], [FRONT, BACK])
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    rename_field(user, qtbot, win, 'bailable', 'quodlibet::bailable')
    edit_value(user, qtbot, win, 'album', 'New')
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all(in_file(p).get('album') == ['New'] for p in paths))
    assert [in_file(p)['quodlibet::bailable'] for p in paths] == [['Yes'], ['No']]
    assert all('bailable' not in in_file(p) for p in paths)
    assert [stored(p) for p in paths] == [[FRONT], [BACK]]


def test_rename_field_of_files_sharing_a_value(mainwin, make_audio, tmp_path, qtbot, user):
    # Synthetic: a value edited together with the rename, for files that
    # hold the same value, goes to both under the new name.
    paths = load_values(mainwin, make_audio, tmp_path, qtbot, user, ['Yes', 'Yes'])
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    assert ('bailable', 'Yes') in rows(win)
    rename_field(user, qtbot, win, 'bailable', 'quodlibet::bailable')
    edit_value(user, qtbot, win, 'quodlibet::bailable', 'Maybe')
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all('quodlibet::bailable' in in_file(p) for p in paths))
    assert [in_file(p)['quodlibet::bailable'] for p in paths] == [['Maybe'], ['Maybe']]
    assert all('bailable' not in in_file(p) for p in paths)


def test_drop_an_image_file_adds_a_cover(mainwin, user, load, qtbot, tmp_path):
    # The docs don't say; this is what puddletag does (synthetic: a PNG
    # file dropped on the picture is added as a cover, like Add cover).
    # tut3.txt: "With it you can add/remove/edit artwork".
    [path] = load('mp3', [])
    png = tmp_path / 'cover.png'
    png.write_bytes(image('PNG', 10))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == '2/2'

    assert drag_onto(pic.label, file_urls(png))
    assert pic.context == '3/3'
    assert pic.images[2]['data'] == image('PNG', 10)

    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: bool(stored(path)))
    assert stored(path) == [{'data': image('PNG', 10), 'description': '', 'imagetype': 3, 'mime': 'image/png'}]


def test_dragged_text_is_refused(mainwin, user, load, qtbot):
    # The docs don't say; this is what puddletag does (synthetic: text
    # dragged onto the picture isn't taken).
    load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    mime = QMimeData()
    mime.setText('cover')
    assert not drag_onto(pic.label, mime)
    assert pic.context == '2/2'


def test_dropped_file_that_is_not_an_image(mainwin, user, load, qtbot, tmp_path):
    # The docs don't say; this is what puddletag does (synthetic: a text
    # file dropped on the picture adds nothing).
    load('mp3', [])
    notes = tmp_path / 'notes.txt'
    notes.write_text('not a picture')
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert drag_onto(pic.label, file_urls(notes))
    assert pic.context == '2/2'
    assert len(pic.images) == 2


def test_dropped_file_that_is_gone(mainwin, user, load, qtbot, tmp_path, listed):
    # tut3.txt says nothing of a file that can't be read; menus.txt,
    # Messages: "what it couldn't do ..., and why." Synthetic: a file that
    # doesn't exist, dropped on the picture, adds nothing and is named.
    load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert drag_onto(pic.label, file_urls(tmp_path / 'missing.png'))
    assert pic.context == '2/2'
    assert listed() == [('ERROR', f"Couldn't read the cover {tmp_path / 'missing.png'}: No such file or directory")]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read any file')
@pytest.mark.parametrize('how', ['&Add cover', '&Change cover', 'drop'])
def test_cover_it_cant_read_is_named(load, mainwin, user, qtbot, dialogs, listed, tmp_path, how):
    # tut3.txt says nothing of a file that can't be read; menus.txt,
    # Messages: "what it couldn't do ..., and why." Synthetic: a picture
    # without any permission, with a name that needs decoding in an address.
    load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    before = shown_cover(pic)
    locked = tmp_path / 'locked é.png'
    locked.write_bytes(image('PNG', 20))
    locked.chmod(0)
    if how == 'drop':
        assert drag_onto(pic.label, file_urls(locked))
    else:
        dialogs.answer('QFileDialog.getOpenFileName', (str(locked), ''))
        right_click(user, pic, how)

    assert listed() == [('ERROR', f"Couldn't read the cover {locked}: Permission denied")]
    [message] = listed.messages()
    assert message.details() == ''
    assert 'PermissionError' in message.line
    assert shown_cover(pic) == before
    assert pic.images[2]['data'] == FRONT['data']


def test_dropped_address_that_cant_be_fetched_is_named(mainwin, user, load, qtbot, listed, monkeypatch):
    # tut3.txt says nothing of a web address that can't be fetched; menus.txt,
    # Messages: "what it couldn't do ..., and why." Synthetic: an address
    # dropped on the picture, and a connection that fails.
    def fetch(url, *args, **kwargs):
        raise RetrievalError('Connection Error: timed out')

    monkeypatch.setattr('puddlestuff.http.fetch', fetch)
    load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    mime = QMimeData()
    mime.setUrls([QUrl('https://example.org/a.png')])
    assert drag_onto(pic.label, mime)

    assert pic.context == '2/2'
    assert listed() == [('ERROR', "Couldn't read the cover https://example.org/a.png: Connection Error: timed out")]


def test_dropped_address_on_a_busy_server_is_asked_once(mainwin, user, load, qtbot, listed, clock, web_server):
    # tut3.txt says nothing of a web address on a busy server. Docs-silent: a
    # wait here would freeze the window, so the address is asked once.
    # Synthetic: an address dropped on the picture, and a busy server.
    web_server.add('/a.png', b'', status=503)
    address = web_server.url + '/a.png'
    load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    mime = QMimeData()
    mime.setUrls([QUrl(address)])
    assert drag_onto(pic.label, mime)

    assert listed() == [('ERROR', f"Couldn't read the cover {address}: HTTP Error 503: Service Unavailable")]
    assert len(web_server.requests) == 1
    assert clock.sleeps == []


def test_dropped_address_over_the_limit_is_named(mainwin, user, load, qtbot, listed, monkeypatch, web_server):
    # tut3.txt says nothing of how large a cover may be: the limit is the
    # maintainer's choice (not a quote). Synthetic: an address dropped on the
    # picture, and a reply of more than 1 MB, the limit set for the test.
    monkeypatch.setattr(http, 'MAX_REPLY', 1024 * 1024)
    web_server.add('/a.png', bytes(1024 * 1024 + 1))
    address = web_server.url + '/a.png'
    load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    mime = QMimeData()
    mime.setUrls([QUrl(address)])
    assert drag_onto(pic.label, mime)

    assert listed() == [
        ('ERROR', f"Couldn't read the cover {address}: 127.0.0.1 sent more than 1 MB, the most puddletag takes.")
    ]


def test_click_shows_the_cover_full_size(mainwin, user, load, qtbot):
    # The docs don't say; this is what puddletag does (synthetic: clicking
    # the picture opens it full size, clicking it again closes it).
    load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    viewport = pic.label.viewport()
    user.click(viewport, viewport.rect().center())
    qtbot.waitUntil(pic.win.isVisible)
    assert pic.win.windowTitle() == 'Album Art: 10x1'

    user.click(viewport, viewport.rect().center())
    qtbot.waitUntil(lambda: not pic.win.isVisible())


def test_full_size_window_of_a_cover_bigger_than_the_screen(mainwin, user, load, qtbot):
    # The docs don't say; this is what puddletag does (synthetic: a 4000
    # pixel wide cover is shown no bigger than the screen).
    load('mp3', [{**FRONT, 'data': image('PNG', 4000)}])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    viewport = pic.label.viewport()
    user.click(viewport, viewport.rect().center())
    qtbot.waitUntil(pic.win.isVisible)
    assert 4000 > pic.win.screen().availableGeometry().width()
    assert pic.win.maximumSize() == pic.win.screen().availableGeometry().size()


def test_add_cover_cancelled(load, mainwin, user, qtbot, dialogs):
    # Synthetic: the docs (tut3.txt) don't say what cancelling the file
    # dialog does; puddletag leaves the covers as they were.
    load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    dialogs.answer('QFileDialog.getOpenFileName', ('', ''))
    right_click(user, pic, '&Add cover')

    assert shown_cover(pic) == ('3/3', 'Front')


def test_save_cover_to_file_cancelled(load, mainwin, user, qtbot, dialogs, tmp_path):
    # Synthetic: the docs don't describe Save cover to file; cancelling
    # its dialog writes nothing.
    load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    before = sorted(tmp_path.rglob('*'))
    dialogs.answer('QFileDialog.getSaveFileName', ('', ''))
    right_click(user, pic, '&Save cover to file')

    assert sorted(tmp_path.rglob('*')) == before


def test_save_cover_to_file_fails(load, mainwin, user, qtbot, dialogs, listed, tmp_path):
    # Synthetic: the docs don't describe Save cover to file; a folder that
    # doesn't exist makes the write fail, and puddletag says why in a line,
    # with its traceback only in the log file (menus.txt, Messages).
    load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    out = tmp_path / 'missing' / 'cover.png'
    dialogs.answer('QFileDialog.getSaveFileName', (str(out), ''))
    right_click(user, pic, '&Save cover to file')

    assert listed() == [('ERROR', f"Couldn't write the cover to {out}: No such file or directory")]
    [message] = listed.messages()
    assert message.details() == ''
    assert 'FileNotFoundError' in message.line


def test_save_cover_to_file_with_a_script_error_in_the_pattern(load, mainwin, user, qtbot, dialogs, listed, tmp_path):
    # "The pattern used for the name of an image file when you save artwork.
    # The default is **folder**." (preferences.txt) The docs are silent on a
    # mistake in the pattern; the pattern is synthetic. The dialog suggests
    # folder with the cover's extension and puddletag warns once it closes.
    window = user.open_preferences('Tags')
    pattern = window.stack.currentWidget().coverPattern
    user.click(pattern)
    pattern.selectAll()
    user.type('$upper(%artist%')
    user.close_preferences(window)
    paths = load('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    out = tmp_path / 'saved.png'
    dialogs.answer('QFileDialog.getSaveFileName', (str(out), ''))
    right_click(user, pic, '&Save cover to file')

    [(name, args, kwargs)] = [c for c in dialogs.calls if c[0] == 'QFileDialog.getSaveFileName']
    assert args[2] == str(paths[0].parent / 'folder.png')
    assert out.read_bytes() == FRONT['data']
    assert listed() == [('WARNING', 'SYNTAX ERROR in $upper: No closing bracket found.')]


def test_save_cover_from_extended_tags_of_two_files(load, user, qtbot, dialogs):
    # Synthetic: the docs don't describe Save cover to file, and don't say
    # what name it suggests; puddletag suggests the cover pattern in the
    # files' folder with the cover's own extension (synthetic PNG covers).
    paths = load('mp3', [FRONT], [FRONT])
    select(user, 2)
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    dialogs.answer('QFileDialog.getSaveFileName', ('', ''))
    user.click(win.piclabel.savepic)

    [(name, args, kwargs)] = [c for c in dialogs.calls if c[0] == 'QFileDialog.getSaveFileName']
    assert args[2] == str(paths[0].parent / 'folder.png')
    win.close()


def test_paste_an_image_from_another_program(load, mainwin, user, qtbot):
    # Issues #428 and #1042 ask for copy and paste. An image copied from
    # another program has no cover bytes, so puddletag saves it as JPEG.
    [path] = load('mp3', [])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    picture = QImage(10, 1, QImage.Format.Format_RGB32)
    picture.fill(0)
    QApplication.clipboard().setImage(picture)
    right_click(user, pic, '&Paste cover')

    assert pic.context == '3/3'
    user.activate()
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: bool(stored(path)))
    [cover] = stored(path)
    assert cover['mime'] == 'image/jpeg'
    assert QImage.fromData(cover['data']).width() == 10


def test_remove_the_first_of_three_covers(mainwin, user, load, qtbot):
    # tut3.txt: "options for adding/removing artwork".
    [path] = load('mp3', [FRONT, BACK, THIRD])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert shown_cover(pic) == ('3/5', 'Front')

    right_click(user, pic, '&Remove cover')
    assert shown_cover(pic) == ('3/4', 'Back')

    user.click_menu('&Save')
    qtbot.waitUntil(lambda: len(stored(path)) == 2)
    assert stored(path) == [BACK, THIRD]


def test_cover_type_outside_the_list(mainwin, user, load, qtbot):
    # Synthetic: a FLAC picture of type 30, which the 21 types of the
    # picture-type list don't include. The docs are silent on what is shown.
    load('flac', [dict(FRONT, imagetype=30)])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic._image_type.text() == 'CF'


def test_mp4_cover_has_no_description_or_type(mainwin, make_audio, tmp_path, qtbot, user):
    # tags.txt: "MP4 tags also support multiple pictures per file, but not
    # setting descriptions." The docs are silent on the type.
    path = make_audio('01.m4a', tmp_path / 'music', album='Album', title='Title 1')
    audio = mutagen.mp4.MP4(str(path))
    audio['covr'] = [mutagen.mp4.MP4Cover(image('PNG', 10), imageformat=mutagen.mp4.MP4Cover.FORMAT_PNG)]
    audio.save()
    mainwin.openDir(str(path.parent), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == '3/3'
    assert not pic._image_desc.isEnabled()
    assert not pic._image_type.isEnabled()
    assert pic._image_type.text() == 'CF'


def test_broken_cover_shows_no_images(mainwin, user, load, qtbot):
    # Synthetic: a cover whose data is not an image. The docs are silent on
    # what is shown for it.
    load('mp3', [dict(FRONT, data=b'not an image', description='Broken')])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert pic.context == 'No Images'
    assert pic.images == []


def test_remove_the_only_cover_in_extended_tags(load, user, qtbot):
    # menus.txt, Extended Tags: "With it you can edit/see all the supported
    # fields in a file."
    [path] = load('mp3', [FRONT])
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    user.click(win.piclabel.removepic)
    assert win.piclabel.context == 'No Images'
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: stored(path) == [])


def test_drop_a_cover_in_extended_tags(load, user, qtbot, tmp_path):
    # menus.txt, Extended Tags: "With it you can edit/see all the supported
    # fields in a file."
    [path] = load('mp3', [])
    png = tmp_path / 'cover.png'
    png.write_bytes(image('PNG', 10))
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    assert drag_onto(win.piclabel.label, file_urls(png))
    assert win.piclabel.context == '1/1'
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: bool(stored(path)))
    assert stored(path) == [{'data': image('PNG', 10), 'description': '', 'imagetype': 3, 'mime': 'image/png'}]


def test_save_keeps_a_broken_cover_shown_after_a_good_one(mainwin, user, load, qtbot):
    from puddlestuff.mainwin.tagpanel import FrameCombo

    # tut3.txt: "covers you modify aren't saved automatically. You still
    # need to use Save from the File menu." and "<keep> will leave artwork
    # unmodified for each file." Synthetic: the second file's cover is not
    # an image.
    paths = load('mp3', [FRONT], [dict(FRONT, data=b'not an image', description='Broken')])
    pic = artwork(user, mainwin, qtbot)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(1, 'title'))
    assert pic.context == 'No Images'

    [panel] = mainwin.findChildren(FrameCombo)
    user.click(panel.combos['album'].lineEdit())
    user.press(Key.Key_A, Ctrl)
    user.type('New')
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: in_file(paths[1]).get('album') == ['New'])
    assert [(c['description'], c['data']) for c in stored(paths[1])] == [('Broken', b'not an image')]


def test_copy_the_first_cover(qtbot):
    # Synthetic: no window shows a Copy button on a list that starts at
    # its first cover today (Extended Tags builds one but never shows it).
    pic = PicWidget(buttons=True)
    qtbot.addWidget(pic)
    pic.setImageTags(audioinfo.IMAGETAGS)
    pic.setImages([dict(FRONT)])
    QApplication.clipboard().clear()
    pic.copypic.click()
    assert QApplication.clipboard().image().width() == 10


def test_picture_built_with_covers(qtbot):
    # Synthetic: a picture built with its covers and their field names.
    pic = PicWidget(images=[dict(FRONT)], imagetags=audioinfo.IMAGETAGS)
    qtbot.addWidget(pic)
    assert pic.context == '1/1'


@pytest.mark.parametrize(
    'width, height, edge', [pytest.param(500, 400, 40, id='froze'), pytest.param(640, 480, 100, id='cut off')]
)
def test_cover_with_transparent_edges(load, mainwin, qtbot, user, width, height, edge):
    # #1126: selecting a file whose cover has transparent edges froze
    # puddletag, or showed the cover cut off, with scroll bars.
    picture = QImage(width, height, QImage.Format.Format_ARGB32)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.fillRect(QRect(edge, 0, width - 2 * edge, height), Qt.GlobalColor.red)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, 'PNG')
    load('mp3', [{**FRONT, 'data': bytes(buffer.data())}])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    label = pic.label
    assert pic._image_size.text() == f'{width}x{height}'
    # The whole picture is in view, so no scroll bar has anything to show.
    shown = label.mapFromScene(label.sceneRect()).boundingRect()
    assert label.viewport().rect().contains(shown)
    assert label.horizontalScrollBar().maximum() == label.verticalScrollBar().maximum() == 0


def transparent_edges(width, height, opaque_width, opaque_height):
    """A PNG cover whose middle opaque_width x opaque_height is opaque and
    whose edges are transparent."""
    picture = QImage(width, height, QImage.Format.Format_ARGB32)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.fillRect(
        (width - opaque_width) // 2, (height - opaque_height) // 2, opaque_width, opaque_height, Qt.GlobalColor.darkBlue
    )
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, 'PNG')
    return bytes(buffer.data())


def shown_whole(label):
    """Whether the whole picture lies inside its view: none of it cut off,
    so no scroll bar is needed."""
    return label.viewport().rect().contains(label.mapFromScene(label.sceneRect()).boundingRect())


def test_full_size_window_shows_a_cover_with_transparent_edges_whole(mainwin, user, load, qtbot):
    # tut3.txt: "Click on the cover to see it full-sized." Synthetic: a
    # 400x300 cover whose middle 200x200 is opaque and whose edges are
    # transparent; the window showed only its middle, enlarged (#1126).
    load('mp3', [dict(FRONT, data=transparent_edges(400, 300, 200, 200))])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    viewport = pic.label.viewport()
    user.click(viewport, viewport.rect().center())
    qtbot.waitUntil(pic.win.isVisible)
    assert pic.win.windowTitle() == 'Album Art: 400x300'
    assert shown_whole(pic.win.label)


def test_cover_with_transparent_edges_added_in_extended_tags_shown_whole(load, user, qtbot, dialogs, tmp_path):
    # tut3.txt: "Extended tags has buttons for these operations next to the
    # picture." #1126, synthetic: a 500x400 cover with 50 transparent
    # pixels on each side froze puddletag as in the Artwork window.
    [path] = load('mp3', [])
    png = tmp_path / 'front.png'
    png.write_bytes(transparent_edges(500, 400, 400, 400))
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    user.activate(win)
    pic = win.piclabel
    dialogs.answer('QFileDialog.getOpenFileName', (str(png), ''))
    user.click(pic.addpic)
    assert pic.context == '1/1'
    assert shown_whole(pic.label)

    user.wait_until_idle()
    assert shown_whole(pic.label)
    assert not pic.label.horizontalScrollBar().isVisible()
    assert not pic.label.verticalScrollBar().isVisible()
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: bool(stored(path)))
    assert stored(path) == [{'data': png.read_bytes(), 'description': '', 'imagetype': 3, 'mime': 'image/png'}]


def ape_pictures(path):
    """The binary items of an APEv2 file, as mutagen reads them."""
    return {
        key: bytes(value.value)
        for key, value in mutagen.apev2.APEv2(str(path)).items()
        if value.kind == mutagen.apev2.BINARY
    }


def test_artist_picture_added_to_a_wavpack_file_keeps_its_front_cover(
    mainwin, make_audio, user, qtbot, dialogs, tmp_path
):
    # tut3.txt: "right click on the shown picture container to get a menu.
    # With it you can add/remove/edit artwork" and "Choose a cover type by
    # clicking the button next to the description box." Mp3tag saves each
    # type under its own key (https://community.mp3tag.de/t/54604).
    # Synthetic file and images.
    music = tmp_path / 'music'
    path = make_audio('01.wv', music, album='Album', title='Title 1')
    ape = mutagen.apev2.APEv2(str(path))
    ape['Cover Art (Front)'] = mutagen.apev2.APEValue(b'Front\0' + FRONT['data'], mutagen.apev2.BINARY)
    ape.save()
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    png = tmp_path / 'artist.png'
    png.write_bytes(image('PNG', 30))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    add_cover(user, dialogs, pic, png)
    describe(user, pic, 'Artist')
    pick_type(user, qtbot, pic, '[A] Artist')
    user.activate()
    before = ape_pictures(path)
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: ape_pictures(path) != before)
    assert ape_pictures(path) == {
        'Cover Art (Artist)': b'Artist\0' + image('PNG', 30),
        'Cover Art (Front)': b'Front\0' + FRONT['data'],
    }
    assert sorted((cover['description'], cover['imagetype']) for cover in mainwin._table.model().taginfo[0].images) == [
        ('Artist', 8),
        ('Front', 3),
    ]


def test_paste_image_file_urls_from_clipboard(mainwin, make_audio, user, qtbot, tmp_path):
    from PyQt6.QtCore import QMimeData, QUrl
    from PyQt6.QtWidgets import QApplication

    music = tmp_path / 'music'
    make_audio('01.mp3', music, album='Album', title='Title 1')
    mainwin.openDir(str(music), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    png = tmp_path / 'cover.png'
    png.write_bytes(image('PNG', 30))
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(png))])
    QApplication.clipboard().setMimeData(mime)
    pic.clipboardChange()
    assert pic.pastepic.isEnabled()
    pic.pasteImage()
    assert len(pic.images) == 1
    assert pic.images[0]['data'] == image('PNG', 30)
