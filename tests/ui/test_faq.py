"""The FAQ page (faq.txt), each answer followed as a user follows it:
the menus, keys and windows it names, on synthetic files. Where an
answer's pattern starts with /mnt/music, the tests put a folder under
tmp_path in its place."""
import os

import mutagen
import mutagen.apev2
import mutagen.asf
import mutagen.mp4
import pytest
from PyQt6.QtCore import Qt

from puddlestuff import audioinfo
from puddlestuff.actiondlg import CreateFunction
from test_cut_copy_paste import empty_clipboard as empty_clipboard
from test_extended_tags import FRONT, add_field, open_window, put, rows
from test_filter_panel import enter_filter
from test_filter_panel import shown as listed_files
from test_folder_renames import set_pattern
from test_functions import opened, pick, regexp_replace
from test_table import click_ok, drag, replace_text, select_columns, shown, titles, tool_button
from test_table import drop_target as drop_target

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier


def load(mainwin, qtbot, user, *folders):
    """Opens the first folder and adds the others, as File->Open Folder
    and File->Add Folder do; the File-View gets the focus."""
    table = mainwin._table
    count = sum(1 for folder in folders for path in folder.iterdir() if path.is_file())
    for i, folder in enumerate(folders):
        mainwin.openDir(str(folder), bool(i))
    qtbot.waitUntil(lambda: table.model().rowCount() == count)
    user.activate()
    table.setFocus()
    return table


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def in_table(table):
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]


def paths_in_table(table):
    return [audio.filepath for audio in table.model().taginfo]


def select_all(user):
    """faq.txt: "Edit->Select All (Ctrl+A) selects them all", pressed in
    the File-View."""
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)


def done(qtbot, user, check):
    """A command on several files writes them in a thread, behind a
    progress window: wait for the result, then the main window gets the
    activation back."""
    qtbot.waitUntil(check)
    user.activate()


def open_function(user, qtbot, name):
    """Actions->Functions, and the function picked from the list."""
    user.click_menu('&Functions')
    window = opened(qtbot, CreateFunction)
    pick(user, qtbot, window.functions, name)
    user.activate(window)
    return window, window.stack.currentWidget()


def type_over(user, line_edit, text):
    """Clicks the box, selects its text and types over it."""
    user.click(line_edit)
    user.press(Key.Key_A, Ctrl)
    user.type(text)


COMPILATION = {'aiff': 'itunescompilationflag', 'ape': 'compilation', 'apl': 'compilation',
               'dff': 'itunescompilationflag', 'dsf': 'itunescompilationflag', 'flac': 'compilation',
               'm4a': 'itunescompilationflag', 'mp3': 'itunescompilationflag', 'mpc': 'compilation',
               'ogg': 'compilation', 'opus': 'compilation', 'tta': 'compilation',
               'wma': 'itunescompilationflag', 'wv': 'compilation'}
FORMATS = sorted(COMPILATION)


def stored_flag(path, ext):
    """What the file keeps for the flag, read with mutagen: the frame,
    atom, attribute or key the format uses (tags.txt)."""
    if ext in ('aiff', 'dff', 'dsf', 'mp3'):
        return type(mutagen.File(str(path)))(str(path)).tags['TCMP'].text
    if ext == 'm4a':
        return mutagen.mp4.MP4(str(path)).tags['cpil']
    if ext == 'wma':
        return [value.value for value in mutagen.asf.ASF(str(path)).tags['WM/IsCompilation']]
    if ext in ('flac', 'ogg', 'opus'):
        return [value for key, value in mutagen.File(str(path)).tags if key == 'COMPILATION']
    return [str(value) for key, value in mutagen.apev2.APEv2(str(path)).items() if key == 'Compilation']


def test_copy_a_field_with_format_value(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Select the files, choose **Actions->Functions** and pick
    # **Format value** from the list of functions. In **Fields**, type the
    # field to fill, such as **albumartist**, over what it shows: the first
    # time it shows **__all**, which would fill every field. In **Format
    # string**, type the field to copy between percent signs, such as
    # **%artist%**. Click **OK**: each file's album artist becomes its own
    # artist." Synthetic files.
    music = tmp_path / 'music'
    paths = [music / f'0{i}.mp3' for i in range(1, 4)]
    for i, path in enumerate(paths, 1):
        make_audio(path.name, music, artist=f'Artist {i}', title=f'Title {i}')
    table = load(mainwin, qtbot, user, music)
    select_all(user)
    window, function = open_function(user, qtbot, 'Format value')
    assert function.tagcombo.currentText() == '__all'
    type_over(user, function.tagcombo.lineEdit(), 'albumartist')
    type_over(user, function.controls[0].combo.lineEdit(), '%artist%')
    user.click(window.okcancel.okButton)
    done(qtbot, user, lambda: all(in_file(p).get('albumartist') == [f'Artist {i}']
                                  for i, p in enumerate(paths, 1)))
    expected = [{'albumartist': [f'Artist {i}'], 'artist': [f'Artist {i}'], 'title': [f'Title {i}']}
                for i in range(1, 4)]
    assert [in_file(p) for p in paths] == expected
    assert [mutagen.File(str(p)).tags['TPE2'].text for p in paths] == [[f'Artist {i}'] for i in range(1, 4)]
    assert in_table(table) == expected


def test_copy_cells_with_paste_onto_selection(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "You can also copy cells: select the cells of one column,
    # choose **Edit->Copy Selection** (Ctrl+C), select as many cells in the
    # other column, then right-click them and choose **Paste Onto
    # Selection**. Each file gets its own value." Synthetic files.
    music = tmp_path / 'music'
    paths = [music / f'0{i}.mp3' for i in range(1, 4)]
    for i, path in enumerate(paths, 1):
        make_audio(path.name, music, artist=f'Artist {i}', title=f'Title {i}', album=f'Album {i}')
    table = load(mainwin, qtbot, user, music)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    user.press(Key.Key_C, Ctrl)
    user.click_cell(user.cell(0, 'album'))
    user.click_cell(user.cell(2, 'album'), Shift)
    user.right_click_cell(user.cell(0, 'album'), 'Paste &Onto Selection')
    done(qtbot, user, lambda: in_file(paths[2]).get('album') == ['Title 3'])
    expected = [{'album': [f'Title {i}'], 'artist': [f'Artist {i}'], 'title': [f'Title {i}']}
                for i in range(1, 4)]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected


def test_tag_to_file_adds_the_extension(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "**Tag->File** (Ctrl+F) adds the file's extension to the name
    # its pattern makes: **%artist% - %title%** names a file *Artist -
    # Title.mp3*." Synthetic file.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='Title')
    table = load(mainwin, qtbot, user, music)
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - %title%')
    user.press(Key.Key_F, Ctrl)
    qtbot.waitUntil((music / 'Artist - Title.mp3').exists)
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(music / 'Artist - Title.mp3')])
    assert os.listdir(music) == ['Artist - Title.mp3']
    assert in_table(table) == [{'artist': ['Artist'], 'title': ['Title']}]
    assert in_file(music / 'Artist - Title.mp3') == {'artist': ['Artist'], 'title': ['Title']}


def test_format_with_ext_keeps_the_extension(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "**Format**, from the **Convert** menu, on a Filename cell
    # ... don't: their pattern makes the whole name. End their pattern with
    # **.%__ext%**, the file's extension, as in **%artist% - %title%.%__ext%**."
    # Synthetic file.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='Title')
    table = load(mainwin, qtbot, user, music)
    user.click_cell(user.cell(0, '__filename'))
    set_pattern(user, '%artist% - %title%.%__ext%')
    user.click_menu('&Format')
    qtbot.waitUntil((music / 'Artist - Title.mp3').exists)
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(music / 'Artist - Title.mp3')])
    assert os.listdir(music) == ['Artist - Title.mp3']
    assert in_table(table) == [{'artist': ['Artist'], 'title': ['Title']}]
    assert in_file(music / 'Artist - Title.mp3') == {'artist': ['Artist'], 'title': ['Title']}


def test_format_value_on_filename_with_ext_keeps_the_extension(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "**Format**, from the **Convert** menu, on a Filename cell
    # ... and the **Format value** function on **__filename** don't: their
    # pattern makes the whole name. End their pattern with **.%__ext%**, the
    # file's extension, as in **%artist% - %title%.%__ext%**." Synthetic file.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='Title')
    table = load(mainwin, qtbot, user, music)
    user.click_cell(user.cell(0, 'title'))
    window, function = open_function(user, qtbot, 'Format value')
    type_over(user, function.tagcombo.lineEdit(), '__filename')
    type_over(user, function.controls[0].combo.lineEdit(), '%artist% - %title%.%__ext%')
    user.click(window.okcancel.okButton)
    qtbot.waitUntil((music / 'Artist - Title.mp3').exists)
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(music / 'Artist - Title.mp3')])
    user.activate()
    assert os.listdir(music) == ['Artist - Title.mp3']
    assert in_table(table) == [{'artist': ['Artist'], 'title': ['Title']}]
    assert in_file(music / 'Artist - Title.mp3') == {'artist': ['Artist'], 'title': ['Title']}


def test_filename_cell_keeps_the_extension(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "When you edit a Filename cell yourself, the name is selected
    # up to the extension, so what you type keeps it." Synthetic file.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, artist='Artist', title='Title')
    table = load(mainwin, qtbot, user, music)
    user.double_click_cell(user.cell(0, '__filename'))
    user.type('New Name')
    user.press(Key.Key_Return)
    qtbot.waitUntil((music / 'New Name.mp3').exists)
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(music / 'New Name.mp3')])
    assert os.listdir(music) == ['New Name.mp3']


def test_artist_and_album_folders(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Select the files and use **Tag->File** (Ctrl+F) with a
    # pattern that has a **/** between folders and starts with your music
    # folder: **/mnt/music/%artist%/%album%/$num(%track%,2) - %title%**
    # moves each file to */mnt/music/Artist/Album/01 - Title.mp3*, and makes
    # the folders it needs." The library folder stands for /mnt/music.
    # Synthetic files.
    music = tmp_path / 'music'
    library = tmp_path / 'library'
    make_audio('01.mp3', music, artist='Band', album='First', tracknumber='1', title='Song A')
    make_audio('02.mp3', music, artist='Band', album='Second', tracknumber='2', title='Song B')
    table = load(mainwin, qtbot, user, music)
    select_all(user)
    set_pattern(user, f'{library}/%artist%/%album%/$num(%track%,2) - %title%')
    user.press(Key.Key_F, Ctrl)
    first = library / 'Band' / 'First' / '01 - Song A.mp3'
    second = library / 'Band' / 'Second' / '02 - Song B.mp3'
    done(qtbot, user, second.exists)
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(first), str(second)])
    assert os.listdir(music) == []
    assert in_file(first) == {'album': ['First'], 'artist': ['Band'], 'title': ['Song A'], 'track': ['1']}
    assert in_file(second) == {'album': ['Second'], 'artist': ['Band'], 'title': ['Song B'], 'track': ['2']}


def test_disc_folder_only_for_files_with_a_disc_number(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "For a folder that only some files need, let it come out
    # empty when a field is missing: puddletag leaves out an empty folder.
    # **/mnt/music/%artist%/%album%/$if(%discnumber%,Disc $num(%discnumber%,1),)/$num(%track%,2) - %title%**
    # adds a *Disc 1* or *Disc 2* folder only for the files that have a disc
    # number. **$num(%discnumber%,1)** keeps the disc's own number when the
    # field holds the number of discs too, as in *1/2*." The library folder
    # stands for /mnt/music. Synthetic files.
    music = tmp_path / 'music'
    library = tmp_path / 'library'
    make_audio('01.mp3', music, artist='Band', album='Double', tracknumber='3', discnumber='2/2',
               title='Song C')
    make_audio('02.mp3', music, artist='Band', album='Single', tracknumber='4', title='Song D')
    table = load(mainwin, qtbot, user, music)
    select_all(user)
    set_pattern(user, f'{library}/%artist%/%album%/$if(%discnumber%,Disc $num(%discnumber%,1),)'
                      '/$num(%track%,2) - %title%')
    user.press(Key.Key_F, Ctrl)
    double = library / 'Band' / 'Double' / 'Disc 2' / '03 - Song C.mp3'
    single = library / 'Band' / 'Single' / '04 - Song D.mp3'
    done(qtbot, user, lambda: double.exists() and single.exists())
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(double), str(single)])
    assert os.listdir(library / 'Band' / 'Single') == ['04 - Song D.mp3']
    assert in_file(double)['discnumber'] == ['2/2']
    assert in_table(table)[0]['discnumber'] == ['2/2']


def test_series_folder_only_for_files_with_a_series(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "A **/** written inside **$if** makes a folder only when the
    # field is there: **/mnt/music/%artist%/$if(%series%,%series%/,)%album%/%title%**
    # adds a folder for the series only for the files with a **series**
    # field." The library folder stands for /mnt/music. Synthetic FLAC
    # files, one with a series field.
    music = tmp_path / 'music'
    library = tmp_path / 'library'
    make_audio('a.flac', music, artist='Author', series='Saga', album='Book One', title='Chapter A')
    make_audio('b.flac', music, artist='Author', album='Book Two', title='Chapter B')
    table = load(mainwin, qtbot, user, music)
    select_all(user)
    set_pattern(user, f'{library}/%artist%/$if(%series%,%series%/,)%album%/%title%')
    user.press(Key.Key_F, Ctrl)
    saga = library / 'Author' / 'Saga' / 'Book One' / 'Chapter A.flac'
    plain = library / 'Author' / 'Book Two' / 'Chapter B.flac'
    done(qtbot, user, lambda: saga.exists() and plain.exists())
    qtbot.waitUntil(lambda: paths_in_table(table) == [str(saga), str(plain)])
    assert sorted(os.listdir(library / 'Author')) == ['Book Two', 'Saga']


@pytest.mark.parametrize('ext', FORMATS)
def test_compilation_flag(ext, mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Select the album's files and choose **Edit->Extended Tags**
    # (Ctrl+E). Click the add button (**+**), type the field's name in
    # **Field** and **1** in **Value**, and click **Add**; then click
    # **OK**. The name depends on the files' format: **itunescompilationflag**
    # in MP3, AIFF, DSF and DSDIFF files, in MP4 files such as M4A, and in
    # WMA files; **compilation** in FLAC, Ogg Vorbis, Opus, Monkey's Audio,
    # Musepack and WavPack files." TTA and APL files are APEv2 files like
    # Monkey's Audio ones. Synthetic files.
    field = COMPILATION[ext]
    music = tmp_path / 'music'
    path = music / f'01.{ext}'
    make_audio(path.name, music, title='Song', album='Hits')
    load(mainwin, qtbot, user, music)
    user.click_cell(user.cell(0, 'title'))
    win = open_window(user, qtbot)
    add_field(user, qtbot, win, field, '1')
    user.activate(win)
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: in_file(path).get(field) == ['1'])
    assert in_file(path)[field] == ['1']
    assert mainwin._table.model().taginfo[0][field] == ['1']
    expected = {'aiff': ['1'], 'dff': ['1'], 'dsf': ['1'], 'm4a': True, 'mp3': ['1'], 'wma': [True]}
    assert stored_flag(path, ext) == expected.get(ext, ['1'])


def test_compilation_flag_on_every_selected_file(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Select the album's files and choose **Edit->Extended Tags**
    # (Ctrl+E)." Synthetic files.
    music = tmp_path / 'music'
    paths = [music / '01.mp3', music / '02.mp3']
    make_audio('01.mp3', music, title='One', album='Hits')
    make_audio('02.mp3', music, title='Two', album='Hits')
    table = load(mainwin, qtbot, user, music)
    select_all(user)
    win = open_window(user, qtbot)
    assert win.windowTitle() == 'Extended Tags: 2 files'
    add_field(user, qtbot, win, 'itunescompilationflag', '1')
    user.activate(win)
    user.click(win.okcancel.okButton)
    qtbot.waitUntil(lambda: all(in_file(p).get('itunescompilationflag') == ['1'] for p in paths))
    user.activate()
    for path in paths:
        assert mutagen.File(str(path)).tags['TCMP'].text == ['1']
    expected = [{'album': ['Hits'], 'itunescompilationflag': ['1'], 'title': [title]}
                for title in ('One', 'Two')]
    assert [in_file(p) for p in paths] == expected
    assert in_table(table) == expected


def folders_with_genre(make_audio, music):
    """The folders _acoustic and misc, a file in each, with the genre Pop
    and the title Old. Synthetic."""
    make_audio('01 - Song.mp3', music / '_acoustic', genre='Pop', title='Old')
    make_audio('02 - Tune.mp3', music / 'misc', genre='Pop', title='Old')
    return music / '_acoustic' / '01 - Song.mp3', music / 'misc' / '02 - Tune.mp3'


def test_field_from_the_folder_holding_the_file(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Select the files, type **%genre%/%dummy%** in the Pattern
    # Combo and use **File->Tag** (Ctrl+T). The part before the **/** reads
    # the name of the folder that holds each file, and **%dummy%** stands
    # for the file's own name, which is left out: a file in the folder
    # *_acoustic* gets the genre *_acoustic*." The layout is discussion
    # 985's. Synthetic files.
    music = tmp_path / 'music'
    first, second = folders_with_genre(make_audio, music)
    table = load(mainwin, qtbot, user, music / '_acoustic', music / 'misc')
    select_all(user)
    set_pattern(user, '%genre%/%dummy%')
    user.press(Key.Key_T, Ctrl)
    done(qtbot, user, lambda: in_file(second).get('genre') == ['misc'])
    expected = [{'genre': ['_acoustic'], 'title': ['Old']}, {'genre': ['misc'], 'title': ['Old']}]
    assert [in_file(first), in_file(second)] == expected
    assert in_table(table) == expected
    assert os.listdir(music / '_acoustic') == ['01 - Song.mp3']
    assert os.listdir(music / 'misc') == ['02 - Tune.mp3']


def test_text_around_the_field_must_match(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "Text around the field must be in the folder's name too:
    # **_%genre%/%dummy%** gives *acoustic*, and a file whose folder doesn't
    # match is left as it is." Synthetic files.
    music = tmp_path / 'music'
    first, second = folders_with_genre(make_audio, music)
    before = os.stat(second).st_mtime_ns
    table = load(mainwin, qtbot, user, music / '_acoustic', music / 'misc')
    select_all(user)
    set_pattern(user, '_%genre%/%dummy%')
    user.press(Key.Key_T, Ctrl)
    done(qtbot, user, lambda: in_file(first).get('genre') == ['acoustic'])
    expected = [{'genre': ['acoustic'], 'title': ['Old']}, {'genre': ['Pop'], 'title': ['Old']}]
    assert [in_file(first), in_file(second)] == expected
    assert os.stat(second).st_mtime_ns == before
    assert in_table(table) == expected


def test_field_from_the_folder_above(mainwin, make_audio, tmp_path, qtbot, user):
    # faq.txt: "For the folder above, add one more **/%dummy%**:
    # **%genre%/%dummy%/%dummy%**." Synthetic file.
    music = tmp_path / 'music'
    path = music / '_acoustic' / 'Some Album' / '01 - Song.mp3'
    make_audio(path.name, path.parent, genre='Pop', title='Old')
    table = load(mainwin, qtbot, user, music / '_acoustic' / 'Some Album')
    select_all(user)
    set_pattern(user, '%genre%/%dummy%/%dummy%')
    user.press(Key.Key_T, Ctrl)
    done(qtbot, user, lambda: in_file(path).get('genre') == ['_acoustic'])
    assert in_file(path) == {'genre': ['_acoustic'], 'title': ['Old']}
    assert in_table(table) == [{'genre': ['_acoustic'], 'title': ['Old']}]


def add_column(user, page, title, field):
    """The add button, the Title typed (it has the focus) and the Field
    typed over."""
    user.click(tool_button(page, 'Add'))
    user.type(title)
    replace_text(user, page.tag.lineEdit(), field)


def file_stamps(paths):
    """Each file's tags and modification time, to show nothing wrote it."""
    return {path: (in_file(path), path.stat().st_mtime_ns) for path in paths}


@pytest.fixture
def two_with_album_artist(make_audio, tmp_path):
    """Synthetic: one file with an album artist, one without."""
    folder = tmp_path / 'music'
    return folder, [make_audio('01.mp3', folder, title='One', albumartist='Various Artists'),
                    make_audio('02.mp3', folder, title='Two')]


@pytest.fixture
def three(make_audio, tmp_path):
    """Synthetic: three MP3s."""
    folder = tmp_path / 'music'
    return folder, [make_audio(f'0{i}.mp3', folder, title=f'T{i}') for i in (1, 2, 3)]


def test_add_a_column_in_preferences(mainwin, qtbot, user, two_with_album_artist):
    # faq.txt: "Choose **Edit->Preferences** and click **Columns** ... Click
    # the add button (**+**): a new column is added at the end of the list.
    # Type the text its header shows in **Title**, and the field in
    # **Field**, such as **albumartist**, then click **OK**. Untick a
    # column to hide it." Unticking is tested in test_table.py and
    # test_bundled_plugins.py.
    folder, paths = two_with_album_artist
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    window = user.open_preferences('Columns')
    page = window.stack.currentWidget()
    add_column(user, page, 'Album Artist', 'albumartist')
    user.close_preferences(window)
    assert shown(table)[-1] == 'albumartist'
    assert titles(table)[-1] == 'Album Artist'
    assert [table.model().data(user.cell(row, 'albumartist')) for row in range(2)] == [
        'Various Artists', None]
    assert file_stamps(paths) == before


def test_add_a_column_from_the_header(mainwin, qtbot, user, two_with_album_artist):
    # faq.txt: "or right-click the File-View's header and choose **Select
    # Columns**."
    folder, paths = two_with_album_artist
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    window = select_columns(mainwin, qtbot, user)
    add_column(user, window, 'Album Artist', 'albumartist')
    click_ok(qtbot, user, window)
    assert shown(table)[-1] == 'albumartist'
    assert titles(table)[-1] == 'Album Artist'
    assert [table.model().data(user.cell(row, 'albumartist')) for row in range(2)] == [
        'Various Artists', None]
    assert file_stamps(paths) == before


SELECT_ALL = {
    'Ctrl+A': lambda user: user.press(Key.Key_A, Ctrl),
    'Edit menu': lambda user: user.click_menu('Select &All'),
}


@pytest.mark.parametrize('select', SELECT_ALL.values(), ids=SELECT_ALL)
def test_select_all(mainwin, qtbot, user, three, select):
    # faq.txt: "Choose **Edit->Select All** (Ctrl+A)." Synthetic files.
    folder, paths = three
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    user.click_cell(user.cell(1, 'title'))
    select(user)
    assert table.selectedRows == [0, 1, 2]
    assert file_stamps(paths) == before


def test_shift_click_selects_a_run(mainwin, qtbot, user, three):
    # faq.txt: "To select a run of files, click the first and Shift+click
    # the last". Synthetic files.
    folder, paths = three
    table = load(mainwin, qtbot, user, folder)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Shift)
    assert table.selectedRows == [0, 1, 2]


def test_ctrl_click_adds_and_takes_out(mainwin, qtbot, user, three):
    # faq.txt: "Ctrl+click adds a file to the selection or takes it out."
    # Synthetic files.
    folder, paths = three
    table = load(mainwin, qtbot, user, folder)
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(2, 'title'), Ctrl)
    assert table.selectedRows == [0, 2]
    user.click_cell(user.cell(2, 'title'), Ctrl)
    assert table.selectedRows == [0]


def test_dragging_picks_the_files_up(mainwin, qtbot, user, three, drop_target):
    # faq.txt: "Dragging across the rows doesn't select them: it picks the
    # files up, to drop them on another program such as a file manager."
    # Synthetic files.
    folder, paths = three
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    drag(qtbot, table, user, 0, 2)
    assert table.selectedRows == [0]
    assert drop_target.dragged == [[str(paths[0])]]
    assert file_stamps(paths) == before


def test_filter_shows_the_files_without_a_cover(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "Type **__num_images IS 0** in the Filter box and press
    # Enter: the File-View then shows only the files with no cover. ...
    # Empty the box and press Enter to see every file again." Synthetic
    # files: one with a cover, one without.
    folder = tmp_path / 'music'
    paths = [make_audio('01.mp3', folder, title='Covered'), make_audio('02.mp3', folder, title='Bare')]
    put(paths[0], FRONT)
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    enter_filter(user, mainwin, '__num_images IS 0')
    assert listed_files(table) == ['02.mp3']
    enter_filter(user, mainwin, '')
    assert listed_files(table) == ['01.mp3', '02.mp3']
    assert file_stamps(paths) == before
    assert audioinfo.Tag(str(paths[0]))['__num_images'] == '1'


def test_cover_count_column(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "To see the number for every file, add a column whose
    # **Field** is **__num_images** (see above)." Synthetic files: one with
    # a cover, one without.
    folder = tmp_path / 'music'
    paths = [make_audio('01.mp3', folder, title='Covered'), make_audio('02.mp3', folder, title='Bare')]
    put(paths[0], FRONT)
    table = load(mainwin, qtbot, user, folder)
    before = file_stamps(paths)
    window = user.open_preferences('Columns')
    add_column(user, window.stack.currentWidget(), 'Covers', '__num_images')
    user.close_preferences(window)
    assert shown(table)[-1] == '__num_images'
    assert [table.model().data(user.cell(row, '__num_images')) for row in range(2)] == ['1', '0']
    assert file_stamps(paths) == before


def remove_with_regexp(mainwin, qtbot, user, make_audio, tmp_path, regexp, before, after):
    folder = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', folder, title=title) for i, title in enumerate(before, 1)]
    table = load(mainwin, qtbot, user, folder)
    select_all(user)
    window, function = regexp_replace(user, qtbot, regexp, 'title')
    assert function.controls[1].combo.currentText() == ''
    user.click(window.okcancel.okButton)
    done(qtbot, user, lambda: in_file(paths[-1])['title'] == [after[-1]])
    assert [in_file(path)['title'] for path in paths] == [[title] for title in after]
    assert [tags['title'] for tags in in_table(table)] == [[title] for title in after]


def test_remove_text_in_brackets(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "Select the files, choose **Actions->Functions** (or the
    # Functions button on the toolbar) and pick **Replace with RegExp**.
    # Type **title** in **Fields** and ``\s*\(.*?\)`` in **Regular
    # Expression**, and leave **Replace matches with** empty. Click
    # **OK**: *Song (Remastered)* becomes *Song*, and *Live (Paris)
    # (1988)* becomes *Live*." Synthetic titles.
    remove_with_regexp(
        mainwin, qtbot, user, make_audio, tmp_path, r'\s*\(.*?\)',
        ['Song (Remastered)', 'Tune (1988)', 'Air (Single Version)', 'Plain', 'Live (Paris) (1988)'],
        ['Song', 'Tune', 'Air', 'Plain', 'Live'])


def test_remove_text_in_square_brackets(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "For square brackets, use ``\s*\[.*?\]``." Synthetic titles.
    remove_with_regexp(
        mainwin, qtbot, user, make_audio, tmp_path, r'\s*\[.*?\]',
        ['Song [Live]', 'Plain'], ['Song', 'Plain'])


def test_extended_tags_names_the_fields(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "Select a file and choose **Edit->Extended Tags** (Ctrl+E):
    # it lists each field the file has, by the name puddletag gives it,
    # such as **albumartist** and **discnumber**." Synthetic file.
    folder = tmp_path / 'music'
    path = make_audio('01.mp3', folder, albumartist='Various Artists', discnumber='1/2', title='Song')
    load(mainwin, qtbot, user, folder)
    before = file_stamps([path])
    user.click_cell(user.cell(0, 'title'))
    window = open_window(user, qtbot)
    assert rows(window) == [('albumartist', 'Various Artists'), ('discnumber', '1/2'), ('title', 'Song')]
    user.click(window.okcancel.cancelButton)
    user.activate()
    assert file_stamps([path]) == before


def test_season_and_episode_from_the_file_name(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "To read the season and episode from *Showname - s01e02 -
    # Pilot.mp3* into the disc and track numbers, use **%artist% -
    # s%discnumber%e%track% - %title%** with **File->Tag** (Ctrl+T)."
    # The file name is from discussion 635, its numbers changed; synthetic
    # file with no tags.
    folder = tmp_path / 'music'
    path = make_audio('Showname - s01e02 - Pilot.mp3', folder)
    table = load(mainwin, qtbot, user, folder)
    user.click_cell(user.cell(0, 'title'))
    set_pattern(user, '%artist% - s%discnumber%e%track% - %title%')
    user.press(Key.Key_T, Ctrl)
    done(qtbot, user, lambda: in_file(path).get('title') == ['Pilot'])
    expected = {'artist': ['Showname'], 'discnumber': ['01'], 'title': ['Pilot'], 'track': ['02']}
    assert in_file(path) == expected
    tags = mutagen.File(str(path)).tags
    assert tags['TPOS'].text == ['01']
    assert tags['TRCK'].text == ['02']
    assert in_table(table) == [expected]


def test_field_missing_from_the_list_can_be_typed(mainwin, qtbot, user, make_audio, tmp_path):
    # faq.txt: "Where a list of fields doesn't offer the one you want, type
    # its name." Synthetic file; the Edit Field box's list has no
    # unsyncedlyrics.
    folder = tmp_path / 'music'
    path = make_audio('01.flac', folder, title='Song')
    table = load(mainwin, qtbot, user, folder)
    user.click_cell(user.cell(0, 'title'))
    window = open_window(user, qtbot)
    add_field(user, qtbot, window, 'unsyncedlyrics', 'Words')
    user.activate(window)
    user.click(window.okcancel.okButton)
    qtbot.waitUntil(lambda: in_file(path).get('unsyncedlyrics') == ['Words'])
    user.activate()
    assert in_file(path)['unsyncedlyrics'] == ['Words']
    assert [v for k, v in mutagen.File(str(path)).tags if k == 'UNSYNCEDLYRICS'] == ['Words']
    assert in_table(table)[0]['unsyncedlyrics'] == ['Words']
