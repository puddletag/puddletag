"""Covers of the files the File-View lists. They stay in the files, not in
memory: puddletag reads them from there when a window shows them, a save
needs them or a plugin asks for them (tut3.txt, "Artwork"; tags.txt, "Cover
Art"). Each case looks at the window, at the file, or at what the listed
files keep in memory. Synthetic files and images.
"""

import base64
import gc
import json
import os
from copy import deepcopy
from types import FunctionType, ModuleType

import mutagen.apev2
import mutagen.flac
import mutagen.id3
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from puddlestuff import audioinfo, puddleobjects, util
from puddlestuff.audioinfo.util import FormatTag
from puddlestuff.findfunc import Function, apply_actions
from puddlestuff.tagmodel import Properties
from tag_values import in_file
from test_artwork import artwork, extended_tags, right_click, select, shown_cover
from test_covers import ARTIST, BACK, FORMATS, FRONT, kept, picture, shown, stored, write

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

# BACK with 30,000 bytes after the picture, to find its data in memory by its
# size: nothing else a listed file keeps comes near. An APEv2 tag is written
# with its smallest items first, so give FRONT before it.
BIG = dict(BACK, data=BACK['data'] + bytes(30000))


@pytest.fixture
def open_files(user, make_audio, tmp_path):
    """open_files('mp3', [FRONT], []) makes one file per list of covers, each
    with album 'Album' and its own title, and opens their folder. Returns
    their paths."""

    def open_files(ext, *covers_per_file):
        paths = []
        for number, covers in enumerate(covers_per_file, 1):
            path = make_audio(f'0{number}.{ext}', tmp_path / 'music', album='Album', title=f'Title {number}')
            if covers:
                write(path, covers)
            paths.append(path)
        user.load(tmp_path / 'music', files=paths)
        return paths

    return open_files


def tag_of(user, row=0):
    """What the File-View lists in the row, as a plugin gets it."""
    return user.table.model().taginfo[row]


def largest(root):
    """The size of the biggest bytes or text that root leads to, followed as
    Python's garbage collector does."""
    seen, left, sizes = set(), [root], [0]
    while left:
        thing = left.pop()
        if id(thing) in seen or isinstance(thing, (FunctionType, ModuleType, type)):
            continue
        seen.add(id(thing))
        if isinstance(thing, (bytes, str)):
            sizes.append(len(thing))
        left.extend(gc.get_referents(thing))
    return max(sizes)


def type_into(user, qtbot, path, field, text, row=0):
    """Types text over the row's cell and waits until the file has it."""
    user.click_cell(user.cell(row, field))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: in_file(path).get(field) == [text])
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened
    user.activate()
    user.table.setFocus()


def replace_covers(path, *covers):
    """What another program does to a listed MP3 or FLAC file."""
    if path.suffix == '.flac':
        audio = mutagen.flac.FLAC(str(path))
        audio.clear_pictures()
    else:
        audio = mutagen.id3.ID3(str(path))
        audio.delall('APIC')
    audio.save()
    write(path, covers)


# menus.txt, Preview Mode: "When enabled any changes you make will not get
# written"; Write Previews: "If preview mode has been enabled and some changes
# were made, they'll get written to the files". Only the title is changed, so
# only the title may change on disk. tags.txt, __num_images: "Number of cover
# images found in the file."
@pytest.mark.parametrize(
    'how, ext',
    [('open', ext) for ext in FORMATS] + [(how, ext) for how in ('add', 'leave', 'refresh') for ext in ('flac', 'mp3')],
)
def test_covers_of_files_loaded_in_preview_mode(user, mainwin, qtbot, make_audio, tmp_path, how, ext):
    music = tmp_path / 'music'
    path = make_audio(f'01.{ext}', music, album='Album', title='Title 1')
    write(path, [FRONT, BACK])
    before = stored(path)
    model = mainwin._table.model()
    row = 0

    if how == 'open':
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        user.load(music)
    elif how == 'add':
        other = tmp_path / 'other'
        make_audio(f'01.{ext}', other, album='Album', title='Other')
        user.load(other)
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        mainwin.openDir(str(music), True)
        qtbot.waitUntil(lambda: not puddleobjects._running)
        user.activate()
        user.table.setFocus()
        row = 1
    else:
        user.load(music)
        user.press(Key.Key_P, Ctrl | Shift)
        assert model.previewMode
        user.press(Key.Key_F5)
        user.wait_until_idle()
        user.activate()
        if how == 'leave':
            user.press(Key.Key_P, Ctrl | Shift)
            assert not model.previewMode

    assert model.taginfo[row]['__num_images'] == '2'

    user.click_cell(user.cell(row, 'title'))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type('New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: model.data(user.cell(row, 'title')) == 'New')
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened
    if how != 'leave':
        user.press(Key.Key_W, Ctrl)

    qtbot.waitUntil(lambda: in_file(path)['title'] == ['New'])
    assert stored(path) == before


# tags.txt: __num_images "Number of cover images found in the file.",
# __image_size "Size in bytes of the first cover image in the file.", __image
# "Refers to the album art present in the file."
@pytest.mark.parametrize('ext', FORMATS)
def test_listed_covers_are_not_in_memory(user, qtbot, open_files, ext):
    [path] = open_files(ext, [FRONT, BIG])
    # The check finds a cover where one is.
    assert largest(audioinfo._Tag(str(path))) >= len(BIG['data'])
    tag = tag_of(user)

    assert (tag['__num_images'], tag['__image_size'], tag['__image_mimetype'], '__image' in tag) == (
        '2',
        str(len(FRONT['data'])),
        'image/png',
        True,
    )
    assert largest(tag) < 1000
    type_into(user, qtbot, path, 'title', 'New')
    assert largest(tag) < 1000
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: in_file(path).get('title') == ['Title 1'])
    assert largest(tag) < 1000
    assert largest(deepcopy(tag)) < 1000


# tut3.txt: "Editing the **Filename** cell renames the file"; "Editing a
# **Dirname** cell renames the file's folder, and every file in it moves along."
@pytest.mark.parametrize('ext', FORMATS)
def test_covers_kept_through_a_rename_and_edits(user, qtbot, make_audio, tmp_path, ext):
    # Below the folder that's opened: the directory tree follows that one.
    music = tmp_path / 'music'
    path = make_audio(f'01.{ext}', music / 'folder', album='Album', title='Title 1')
    other = make_audio(f'02.{ext}', music / 'folder', album='Album', title='Title 2')
    write(path, [FRONT, BACK])
    write(other, [FRONT])
    user.load(music, files=[path, other])
    before, other_before = stored(path), stored(other)

    type_into(user, qtbot, path, 'title', 'New')
    assert stored(path) == before

    renamed = path.with_name(f'renamed.{ext}')
    user.click_cell(user.cell(0, '__filename'))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type(renamed.name)
    user.press(Key.Key_Return)
    qtbot.waitUntil(renamed.exists)
    user.press(Key.Key_Escape)
    user.activate()
    user.table.setFocus()
    assert stored(renamed) == before
    type_into(user, qtbot, renamed, 'title', 'Newer')
    assert stored(renamed) == before

    # A new profile has no Dirname column: written as the table writes a cell.
    user.table.model().setRowData(0, {'__dirname': 'moved'}, undo=True)
    moved = music / 'moved' / renamed.name
    assert stored(moved) == before
    type_into(user, qtbot, moved, 'title', 'Newest')
    assert stored(moved) == before
    other = moved.with_name(other.name)
    type_into(user, qtbot, other, 'title', 'Along', row=1)
    assert stored(other) == other_before


# tut3.txt: "You can write to multiple files at once. Just select the files.
# ... All selected files will be updated, and **Edit→Undo** puts them all back
# at once."
def test_every_format_written_at_once(user, qtbot, make_audio, tmp_path):
    music = tmp_path / 'music'
    paths = []
    for number, ext in enumerate(FORMATS, 1):
        path = make_audio(f'{number:02}.{ext}', music, album='Album')
        write(path, [FRONT, BIG])
        paths.append(path)
    user.load(music, files=paths)
    before = [stored(path) for path in paths]

    def albums():
        return [in_file(path).get('album') for path in paths]

    user.click_cell(user.cell(0, 'album'))
    user.click_cell(user.cell(len(paths) - 1, 'album'), Shift)
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type('New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: albums() == [['New']] * len(paths))
    user.activate()
    assert [stored(path) for path in paths] == before
    assert largest(user.table.model().taginfo) < 1000

    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: albums() == [['Album']] * len(paths))
    user.activate()
    assert [stored(path) for path in paths] == before
    assert largest(user.table.model().taginfo) < 1000


# tags.txt: "Pictures under other keys, like foobar2000's Artist Picture,
# aren't shown, and saving keeps them." A save also keeps what a FLAC or MP3
# file has beside its pictures.
@pytest.mark.parametrize('ext', ['ape', 'flac', 'mp3'])
def test_pictures_puddletag_does_not_show_are_kept(user, qtbot, make_audio, tmp_path, ext):
    path = make_audio(f'01.{ext}', tmp_path / 'music', album='Album', title='Title 1')
    write(path, [FRONT])
    if ext == 'ape':
        value = b'Artist Picture.jpg\0' + ARTIST['data']
        tags = mutagen.apev2.APEv2(str(path))
        tags['Artist Picture'] = mutagen.apev2.APEValue(value, mutagen.apev2.BINARY)
        tags.save()

        def extra():
            return mutagen.apev2.APEv2(str(path))['Artist Picture'].value

    elif ext == 'flac':
        value = [base64.b64encode(picture(ARTIST).write()).decode()]
        audio = mutagen.flac.FLAC(str(path))
        audio['METADATA_BLOCK_PICTURE'] = value
        audio.save()

        def extra():
            return mutagen.flac.FLAC(str(path))['METADATA_BLOCK_PICTURE']

    else:
        value = [b'kept']
        tags = mutagen.id3.ID3(str(path))
        tags.add(mutagen.id3.PRIV(owner='synthetic', data=b'kept'))
        tags.save()

        def extra():
            return [frame.data for frame in mutagen.id3.ID3(str(path)).getall('PRIV')]

    user.load(tmp_path / 'music')

    for title in ('New', 'Newer'):
        type_into(user, qtbot, path, 'title', title)

    assert stored(path) == [kept(ext, FRONT)]
    assert extra() == value


# menus.txt, Messages: "what it couldn't do, such as a file it couldn't write
# ... and why".
@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
@pytest.mark.parametrize('ext', ['ape', 'dsf', 'flac', 'm4a', 'mp3', 'ogg', 'wma'])
def test_covers_kept_after_a_failed_save(user, qtbot, open_files, listed, ext):
    [path] = open_files(ext, [FRONT, BIG])
    before = stored(path)
    os.chmod(path, 0o444)

    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type('No')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: bool(listed()))
    user.activate()
    user.press(Key.Key_Escape)
    os.chmod(path, 0o644)
    type_into(user, qtbot, path, 'title', 'Yes')

    assert listed() == [('ERROR', f"Couldn't write {path}: Permission denied")]
    assert stored(path) == before
    assert largest(tag_of(user)) < 1000


# menus.txt, Undo: "Undoes the last edit."
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_undo_gives_the_old_cover_back(user, mainwin, qtbot, open_files, ext):
    [path] = open_files(ext, [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    right_click(user, pic, '&Remove cover')
    user.click_menu('&Save')
    qtbot.waitUntil(lambda: stored(path) == [])

    replace_covers(path, BACK)  # another program
    user.press(Key.Key_Z, Ctrl)

    qtbot.waitUntil(lambda: stored(path) == [FRONT])


# The docs don't say: a cover another program changed since the file was
# loaded is shown, and a save keeps it.
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_a_cover_another_program_changed(user, mainwin, qtbot, open_files, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    assert shown_cover(pic) == ('3/3', 'Front')

    replace_covers(paths[0], BACK)
    user.click_cell(user.cell(1, 'title'))
    user.click_cell(user.cell(0, 'title'))
    assert shown_cover(pic) == ('3/3', 'Back')
    type_into(user, qtbot, paths[0], 'title', 'New')

    assert stored(paths[0]) == [BACK]
    assert stored(paths[1]) == [FRONT]


# The docs don't say: of several selected files, one whose cover another
# program changed makes the covers differ.
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_one_of_several_covers_changed(user, mainwin, qtbot, open_files, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    pic = artwork(user, mainwin, qtbot)

    replace_covers(paths[0], BACK)
    select(user, 2)

    assert shown_cover(pic) == ('Cover Varies', '<keep>')


# The docstring of audioinfo.Tag, which plugins get: "Images can be accessed
# by either the '__image' tag or via Tag.images."
@pytest.mark.parametrize('ext', FORMATS)
def test_a_plugin_gets_the_covers(user, open_files, ext):
    [path] = open_files(ext, [FRONT, BIG])
    tag = tag_of(user)
    covers = [shown(ext, FRONT), shown(ext, BIG)]

    assert tag.images == tag['__image'] == covers
    del tag.images[0]
    tag.save()

    assert stored(path) == [kept(ext, BIG)]
    assert largest(tag) < 1000
    assert tag.mut_obj.tags is not None
    assert audioinfo.commontags([tag])[0]['__image'] == [shown(ext, BIG)]


# Mass Tagging and the tag sources work on copies of the selected files.
# tags.txt, __num_images: "Number of cover images found in the file."
@pytest.mark.parametrize('ext', FORMATS)
def test_a_copy_reads_nothing(user, open_files, ext):
    [path] = open_files(ext, [FRONT])
    tag = tag_of(user)
    os.remove(path)

    twin = deepcopy(tag)

    assert (twin['title'], twin['__num_images'], '__image' in twin) == (['Title 1'], '1', True)


# No docs: a mistake in puddletag that leaves a digest where a cover belongs
# must be an error, not a lost cover.
@pytest.mark.parametrize('ext', FORMATS)
def test_a_digest_is_never_saved(user, open_files, ext):
    [path] = open_files(ext, [FRONT, BIG])
    tag = tag_of(user)
    data = path.read_bytes()
    tag._images = tag.image_digests()

    with pytest.raises(OSError):
        util.write(tag, {'title': ['Never']})

    assert path.read_bytes() == data


# tags.txt, __image: "Refers to the album art present in the file." Selecting
# many files must not read them all.
@pytest.mark.parametrize('window, expected', [('shown', 1), ('closed', 0)])
def test_select_all_reads_one_file(user, mainwin, qtbot, make_audio, tmp_path, monkeypatch, window, expected):
    for number in range(30):
        write(make_audio(f'{number:02}.mp3', tmp_path / 'music', album='Album'), [FRONT])
    user.load(tmp_path / 'music')
    if window == 'shown':
        pic = artwork(user, mainwin, qtbot)
        user.activate()
    select(user, 1)

    reads = []
    read_file = FormatTag._read_file

    def counting(tag):
        reads.append(tag.filepath)
        return read_file(tag)

    monkeypatch.setattr(FormatTag, '_read_file', counting)
    user.press(Key.Key_A, Ctrl)
    user.wait_until_idle()

    assert len(user.table.selectedRows) == 30
    if window == 'shown':
        assert shown_cover(pic) == ('3/3', 'Front')
    assert len(reads) == expected


# menus.txt, Preview Mode: "When enabled any changes you make will not get
# written." The cover is removed from files of which one is gone.
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_cover_removed_in_preview_mode_of_a_file_that_is_gone(user, mainwin, qtbot, open_files, listed, ext):
    paths = open_files(ext, [BIG], [BIG])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    model = user.table.model()
    assert model.previewMode
    os.remove(paths[0])
    select(user, 2)
    user.activate()  # the Messages window opens over the main one
    said = listed()
    assert said == [('WARNING', f"Couldn't read the covers of {paths[0]}: No such file or directory")]

    user.click(pic.next)  # from <keep> to <blank>
    assert pic.images[pic.currentImage]['description'] == '<blank>'
    user.click_menu('&Save')
    user.wait_until_idle()

    assert [tag.preview.get('__image') for tag in model.taginfo] == [[], []]
    assert listed() == said
    assert largest(model.taginfo) < 1000

    user.activate()
    user.press(Key.Key_Z, Ctrl)
    user.wait_until_idle()

    assert ['__image' in tag.preview for tag in model.taginfo] == [False, False]
    assert largest(model.taginfo) < 1000


def stage_cover(user, dialogs, pic, path, data, command):
    """Picks a file with data for the Artwork window's command and saves."""
    path.write_bytes(data)
    dialogs.answer('QFileDialog.getOpenFileName', (str(path), ''))
    right_click(user, pic, command)
    user.activate()
    user.click_menu('&Save')
    user.wait_until_idle()
    user.activate()


def staged(tag):
    """The data of the covers staged for the file, None when none are."""
    covers = tag.preview.get('__image')
    return None if covers is None else [cover['data'] for cover in covers]


# menus.txt, Preview Mode: "In Preview Mode, Undo undoes the changes made to
# the previews, one at a time."
def test_undo_of_a_second_staged_cover(user, mainwin, qtbot, open_files, dialogs, tmp_path):
    open_files('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    assert user.table.model().previewMode
    select(user, 1)
    tag = tag_of(user)
    stage_cover(user, dialogs, pic, tmp_path / 'x.jpg', BACK['data'], '&Change cover')
    assert staged(tag) == [BACK['data']]
    stage_cover(user, dialogs, pic, tmp_path / 'y.jpg', ARTIST['data'], '&Change cover')
    assert staged(tag) == [ARTIST['data']]

    user.press(Key.Key_Z, Ctrl)
    user.wait_until_idle()
    assert staged(tag) == [BACK['data']]

    user.press(Key.Key_Z, Ctrl)
    user.wait_until_idle()
    assert staged(tag) is None
    assert shown_cover(pic) == ('3/3', 'Front')
    assert pic.images[pic.currentImage]['data'] == FRONT['data']


# menus.txt, Preview Mode: "In Preview Mode, Undo undoes the changes made to
# the previews, one at a time."
def test_undo_of_a_cover_staged_over_a_removal(user, mainwin, qtbot, open_files, dialogs, tmp_path):
    open_files('mp3', [FRONT])
    pic = artwork(user, mainwin, qtbot)
    user.activate()
    user.press(Key.Key_P, Ctrl | Shift)
    assert user.table.model().previewMode
    select(user, 1)
    tag = tag_of(user)
    right_click(user, pic, '&Remove cover')
    user.click_menu('&Save')
    user.wait_until_idle()
    user.activate()
    assert staged(tag) == []
    stage_cover(user, dialogs, pic, tmp_path / 'y.jpg', ARTIST['data'], '&Add cover')
    assert staged(tag) == [ARTIST['data']]

    user.press(Key.Key_Z, Ctrl)
    user.wait_until_idle()

    assert staged(tag) == []
    assert pic.images[pic.currentImage]['description'] == '<blank>'


# tags.txt, __image: "Refers to the album art present in the file." A file
# that's gone has none to show in a column the user made for it.
def test_image_column_of_a_file_that_is_gone(user, open_files):
    [path] = open_files('mp3', [FRONT])
    os.remove(path)
    model = user.table.model()

    user.table.setHeaderTags(model.headerdata + [('Cover', '__image')])
    user.wait_until_idle()  # the column is painted

    assert model.data(user.cell(0, '__image')) is None


def unreadable(path):
    return ('WARNING', f"Couldn't read the covers of {path}: No such file or directory")


def click_rows(user, *rows):
    """Clicks each row's title; a warning opens the Messages window over the
    main one, which is then activated again."""
    for row in rows:
        user.click_cell(user.cell(row, 'title'))
        user.activate()


# tut3.txt: "**<keep>** will leave artwork unmodified for each file";
# menus.txt, Messages: "what it couldn't do ... and why".
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_artwork_of_a_file_that_is_gone(user, mainwin, qtbot, listed, open_files, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    pic = artwork(user, mainwin, qtbot)
    os.remove(paths[0])

    for _ in range(2):
        click_rows(user, 1)
        assert shown_cover(pic) == ('3/3', 'Front')
        click_rows(user, 0)
        assert (pic.context, pic.images[pic.currentImage]['description']) == ("Can't read the covers", '<keep>')
    assert listed() == [unreadable(paths[0])]

    select(user, 2)
    assert shown_cover(pic) == ("Can't read the covers", '<keep>')
    user.activate()
    user.click_menu('&Save')
    user.wait_until_idle()
    assert listed() == [unreadable(paths[0])]
    assert stored(paths[1]) == [FRONT]


# tut3.txt: "**<keep>** will leave artwork unmodified for each file";
# menus.txt, Messages: "what it couldn't do ... and why".
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_artwork_once_the_file_is_back(user, mainwin, qtbot, listed, open_files, tmp_path, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    pic = artwork(user, mainwin, qtbot)
    away = tmp_path / f'away.{ext}'

    for times in (1, 2):
        os.rename(paths[0], away)
        click_rows(user, 1, 0)
        assert shown_cover(pic) == ("Can't read the covers", '<keep>')
        os.rename(away, paths[0])
        click_rows(user, 1, 0)
        assert shown_cover(pic) == ('3/3', 'Front')
        assert listed() == [unreadable(paths[0])] * times


# tut3.txt: "**<keep>** will leave artwork unmodified for each file";
# menus.txt, Messages: "what it couldn't do ... and why".
@pytest.mark.parametrize('count', [1, 2])
def test_extended_tags_of_a_file_that_is_gone(user, qtbot, listed, open_files, count):
    paths = open_files('mp3', [FRONT], [FRONT])
    os.remove(paths[0])

    select(user, count)
    user.press(Key.Key_E, Ctrl)
    win = extended_tags(qtbot)
    assert (win.piclabel.context, win.piclabel.images) == ("Can't read the covers", [])
    user.activate(win)
    user.click(win.okcancel.okButton)
    user.activate()
    user.wait_until_idle()

    assert listed() == [unreadable(paths[0])]
    assert stored(paths[1]) == [FRONT]
    assert in_file(paths[1])['title'] == ['Title 2']


# menus.txt, Copy All Fields: "Copies the complete tag of the selected files."
def test_copy_all_fields_of_a_file_that_is_gone(user, listed, open_files):
    paths = open_files('mp3', [FRONT], [FRONT])
    os.remove(paths[0])

    select(user, 2)
    user.click_menu('Copy All &Fields')
    user.wait_until_idle()

    first, second = json.loads(QApplication.clipboard().text())
    assert first == {'album': ['Album'], 'title': ['Title 1']}
    assert sorted(second) == ['__image', 'album', 'title']
    assert (second['album'], second['title']) == (['Album'], ['Title 2'])
    assert [base64.b64decode(image['data']) for image in second['__image']] == [FRONT['data']]
    assert listed() == [unreadable(paths[0])]


# function.txt, Export artwork to file: "Saves all artwork found in an audio
# file using the desired **Pattern**."
def test_export_artwork_of_a_file_that_is_gone(user, listed, open_files):
    paths = open_files('mp3', [FRONT], [FRONT])
    os.remove(paths[0])
    function = Function('save_artwork')
    function.setTag(['title'])
    function.setArgs(['%title%'])

    for row in range(2):
        apply_actions([function], tag_of(user, row))

    assert sorted(path.name for path in paths[1].parent.iterdir()) == ['02.mp3', 'Title 2.png']
    assert (paths[1].parent / 'Title 2.png').read_bytes() == FRONT['data']
    assert listed() == [unreadable(paths[0])]


# menus.txt, Messages: "what it couldn't do ... and why".
def test_properties_of_a_file_that_is_gone(user, mainwin, listed, open_files):
    [path] = open_files('mp3', [FRONT])
    user.click_cell(user.cell(0, 'title'))
    os.remove(path)

    user.click_menu('&Properties')
    user.wait_until_idle()

    assert listed() == [('ERROR', f"Couldn't read {path}: No such file or directory")]
    assert not [window for window in mainwin.findChildren(Properties) if window.isVisible()]


def remove_covers_in_preview_mode(user, mainwin, qtbot, paths):
    """Removes the covers of both listed files in Artwork, in Preview Mode,
    so they stay previews."""
    pic = artwork(user, mainwin, qtbot)
    select(user, 1)
    user.press(Key.Key_P, Ctrl | Shift)
    assert mainwin._table.model().previewMode
    select(user, 2)
    right_click(user, pic, '&Remove cover')
    user.click_menu('&Save')
    user.wait_until_idle()
    user.activate()
    assert shown_cover(pic) == ('2/2', '<blank>')
    assert [stored(path) for path in paths] == [[FRONT], [FRONT]]


# menus.txt, Write Previews: "A single Undo then undoes the whole write."
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_staged_cover_written_and_undone(user, mainwin, qtbot, open_files, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    remove_covers_in_preview_mode(user, mainwin, qtbot, paths)

    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: [stored(path) for path in paths] == [[], []])
    user.activate()
    user.press(Key.Key_Z, Ctrl)
    qtbot.waitUntil(lambda: [stored(path) for path in paths] == [[FRONT], [FRONT]])


# menus.txt, Write Previews: "A file that can't be written is left as it was,
# its name included, and keeps its previews."
@pytest.mark.parametrize('ext', ['flac', 'mp3'])
def test_previews_kept_when_the_file_is_gone(user, mainwin, qtbot, dialogs, listed, open_files, ext):
    paths = open_files(ext, [FRONT], [FRONT])
    remove_covers_in_preview_mode(user, mainwin, qtbot, paths)
    model = mainwin._table.model()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_F2)
    QApplication.focusWidget().selectAll()
    user.type('New')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: model.data(user.cell(0, 'title')) == 'New')
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened
    user.activate()
    user.table.setFocus()
    os.remove(paths[0])
    # The failed first of two files asks whether to go on with the other.
    dialogs.answer('QMessageBox.exec', QMessageBox.StandardButton.Yes)

    user.press(Key.Key_W, Ctrl)
    qtbot.waitUntil(lambda: stored(paths[1]) == [])
    user.activate()
    user.wait_until_idle()

    assert model.previewMode
    preview = tag_of(user, 0).preview
    assert preview['__image'] == []
    assert preview['title'] == ['New']
    assert listed() == [('ERROR', f"Couldn't write {paths[0]}: No such file or directory")]
