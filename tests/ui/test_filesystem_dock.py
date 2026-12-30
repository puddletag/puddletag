"""The Filesystem dock (tut3.txt, menus.txt), used as a user uses it:
folders clicked in its tree, its right-click menu and Go to parent
folder. Each load is checked in the table and on disk. Synthetic files.
"""

import shutil
import threading

import pytest
from PyQt6.QtCore import QPoint, QPointF, QRect, Qt, QTimer
from PyQt6.QtGui import QFileSystemModel, QWheelEvent
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QMenu,
    QMessageBox,
    QProxyStyle,
    QStyle,
    QStyleOptionButton,
)

from puddlestuff.mainwin import dirview
from puddlestuff.mainwin.dirview import DirModel, DirView, DirViewWidget
from puddlestuff.mainwin.tagpanel import FrameCombo
from puddlestuff.puddleobjects import PuddleThread
from tag_values import in_file
from test_tag_panel import fill, shown

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
NoModifier = Qt.KeyboardModifier.NoModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Cancel = QMessageBox.StandardButton.Cancel
Discard = QMessageBox.StandardButton.Discard
No = QMessageBox.StandardButton.No
Save = QMessageBox.StandardButton.Save
Yes = QMessageBox.StandardButton.Yes


@pytest.fixture
def music(make_audio, tmp_path):
    """a/01.mp3, a/sub/02.mp3, b/03.mp3 and c/04.mp3, each titled after
    its folder, keyed by folder."""
    return {
        name: make_audio(f'0{i}.mp3', tmp_path / name, artist='Artist', title=f'Title {name}')
        for i, name in enumerate(['a', 'a/sub', 'b', 'c'], 1)
    }


def loaded_paths(table):
    """Sorted: several folders load in no set order."""
    return sorted(audio.filepath for audio in table.model().taginfo)


def wait_for_rows(qtbot, table, paths):
    """Files load through a progress window: wait for the rows."""
    expected = sorted(str(p) for p in paths)
    qtbot.waitUntil(lambda: loaded_paths(table) == expected)


def tree(mainwin):
    [view] = mainwin.findChildren(DirView)
    return view


def selected_folders(view):
    model = view.model()
    return sorted({model.filePath(index) for index in view.selectedIndexes()})


def folder_pos(qtbot, view, path):
    """Where the folder's row is. scrollTo expands its parents, as a user
    does; the model lists each folder in a thread, so rows move until it's
    done: the position is taken in the check that finds the folder under
    it, and used right away. The row goes to the middle, because one at
    the bottom edge can end up under the horizontal scroll bar that appears
    once deep folders widen the tree; the point must be visible."""
    index = view.model().index(str(path))
    view.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
    pos = []
    qtbot.waitUntil(
        lambda: (
            view.indexAt(view.visualRect(index).center()) == index
            and view.viewport().rect().contains(view.visualRect(index).center())
            and not pos.append(view.visualRect(index).center())
        )
    )
    return pos[-1]


def click_folder(user, qtbot, view, path, modifier=NoModifier):
    user.click(view.viewport(), folder_pos(qtbot, view, path), modifier)


def right_click(user, qtbot, widget, pos, text):
    """Right-clicks pos in widget and clicks text in the menu that opens;
    returns the menu's items. user.right_click finds a command by its
    data/shortcuts name; the dock builds its menu at each right-click."""
    menus = []

    def pick(tries=100):
        menu = QApplication.activePopupWidget()
        if not (isinstance(menu, QMenu) and menu.isVisible()):
            if tries:
                QTimer.singleShot(10, lambda: pick(tries - 1))
            return
        menus.append([action.text() for action in menu.actions()])
        found = [action for action in menu.actions() if action.text() == text]
        if found:
            user.click(menu, menu.actionGeometry(found[0]).center())
        else:
            menu.close()

    QTimer.singleShot(0, pick)
    window = widget.window()
    # As in user.right_click: a move to where the pointer already is sends
    # no mouse event.
    qtbot.mouseMove(window.windowHandle(), QPoint(5, 5))
    qtbot.mouseClick(window.windowHandle(), Qt.MouseButton.RightButton, NoModifier, widget.mapTo(window, pos))
    assert menus, 'no right-click menu opened'
    assert text in menus[0], f'{text} is not in the right-click menu'
    user.activate(window)
    return menus[0]


def right_click_folder(user, qtbot, view, path, text):
    return right_click(user, qtbot, view.viewport(), folder_pos(qtbot, view, path), text)


class Branches(QProxyStyle):
    """Set on the tree, records each branch it draws (the area left of a
    row's name): where it is and whether it has the expand arrow."""

    def __init__(self, view):
        super().__init__()
        self.setParent(view)
        view.setStyle(self)
        self.view = view
        self.drawn = []

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_IndicatorBranch:
            self.drawn.append((QRect(option.rect), bool(option.state & QStyle.StateFlag.State_Children)))
        super().drawPrimitive(element, option, painter, widget)

    def branch(self, path):
        """The folder's row as the tree draws it: its innermost branch, the
        one next to its name, as (rect, has the arrow)."""
        index = self.view.model().index(str(path))
        self.view.scrollTo(index)
        name = self.view.visualRect(index)
        self.drawn.clear()
        self.view.viewport().grab()
        row = [
            (rect, arrow)
            for rect, arrow in self.drawn
            if rect.top() <= name.center().y() <= rect.bottom() and rect.right() <= name.left()
        ]
        assert row, f'{path} is not drawn'
        return max(row, key=lambda branch: branch[0].x())

    def has_arrow(self, path):
        return self.branch(path)[1]


def click_check_box(user, box):
    """At its indicator: the box stretches, and a click at its center
    misses it."""
    option = QStyleOptionButton()
    box.initStyleOption(option)
    user.click(box, box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box).center())


def set_subfolders(mainwin, qtbot, user, checked):
    """Preferences → General → Subfolders (its first page)."""
    window = user.open_preferences()
    [box] = [c for c in window.findChildren(QCheckBox) if c.text() == 'Su&bfolders']
    if box.isChecked() != checked:
        click_check_box(user, box)
    assert box.isChecked() == checked
    user.close_preferences(window)


def edit(user, qtbot, row, field, text):
    """Types text into the row's cell."""
    user.double_click_cell(user.cell(row, field))
    QApplication.focusWidget().selectAll()
    user.type(text)
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: user.table.model().data(user.cell(row, field)) == text)
    user.press(Key.Key_Escape)  # the next row's cell, which Enter opened


def titles(table):
    return sorted(audio['title'][0] for audio in table.model().taginfo)


def test_lists_folders_only(mainwin, music, tmp_path, qtbot, user):
    # menus.txt: "Displays the filesystem window which lists directories."
    (tmp_path / 'loose.mp3').write_bytes(b'')  # synthetic: a file beside the folders
    view = tree(mainwin)
    assert view.isVisible()
    assert user.action('Filesystem').isChecked()
    folder_pos(qtbot, view, tmp_path / 'a')
    model = view.model()
    root = model.index(str(tmp_path))

    def names():
        return sorted(model.fileName(model.index(row, 0, root)) for row in range(model.rowCount(root)))

    qtbot.waitUntil(lambda: names() == ['a', 'b', 'c'])


def test_arrow_only_on_folders_with_subfolders(mainwin, music, tmp_path, qtbot, user):
    # The docs are silent; 3a3edb4: "Hide the little expand arrow on
    # folders that do not have subfolders." Only a has one (a/sub).
    view = tree(mainwin)
    branches = Branches(view)
    model = view.model()
    root = model.index(str(tmp_path))
    folder_pos(qtbot, view, tmp_path / 'a')
    qtbot.waitUntil(lambda: model.rowCount(root) == 3)
    assert [branches.has_arrow(tmp_path / name) for name in ['a', 'b', 'c']] == [True, False, False]


def test_arrow_on_network_folders_until_read(mainwin, music, tmp_path, qtbot, user, monkeypatch):
    # The review of #1107 (#1104, a freeze on a network share): on a
    # network mount every folder shows the arrow until it is read, and
    # loses it then if it has no subfolders.
    monkeypatch.setattr(dirview, 'get_network_mounts', lambda: [str(tmp_path)])
    view = tree(mainwin)
    branches = Branches(view)
    model = view.model()
    root = model.index(str(tmp_path))
    folder_pos(qtbot, view, tmp_path / 'a')
    qtbot.waitUntil(lambda: model.rowCount(root) == 3)
    assert [branches.has_arrow(tmp_path / name) for name in ['a', 'b', 'c']] == [True, True, True]
    for name in ['a', 'b', 'c']:
        path = str(tmp_path / name)
        with qtbot.waitSignal(model.directoryLoaded, check_params_cb=lambda loaded: loaded == path):
            user.click(view.viewport(), branches.branch(path)[0].center())
    assert [branches.has_arrow(tmp_path / name) for name in ['a', 'b', 'c']] == [True, False, False]


@pytest.mark.parametrize('subfolders', [False, True], ids=['off', 'on'])
def test_click_opens_folder(mainwin, music, tmp_path, qtbot, user, subfolders):
    # tut3.txt: "Click on a folder to open it." preferences.txt: "If checked,
    # Subfolders of directories selected for import will be checked for
    # supported files (which'll then be loaded). Otherwise, just files
    # residing in the selected directories will be loaded."
    set_subfolders(mainwin, qtbot, user, subfolders)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    expected = [music['a']] + ([music['a/sub']] if subfolders else [])
    wait_for_rows(qtbot, mainwin._table, expected)
    user.activate()
    assert titles(mainwin._table) == sorted(f'Title {name}' for name in ['a', 'a/sub'][: len(expected)])
    assert in_file(music['a'])['title'] == ['Title a']
    assert in_file(music['a/sub'])['title'] == ['Title a/sub']


def test_click_another_folder_replaces_the_files(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): a click opens the folder as Open Folder does,
    # replacing the files shown.
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'b')
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    user.activate()
    assert selected_folders(view) == [str(tmp_path / 'b')]
    assert titles(mainwin._table) == ['Title b']
    assert in_file(music['a'])['title'] == ['Title a']
    assert in_file(music['b'])['title'] == ['Title b']


@pytest.mark.parametrize('modifier, folders', [(Ctrl, ['a', 'c']), (Shift, ['a', 'b', 'c'])], ids=['Ctrl', 'Shift'])
def test_select_several_folders(mainwin, music, tmp_path, qtbot, user, modifier, folders):
    # tut3.txt: "You can select more than one folder at a time."
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'c', modifier)
    wait_for_rows(qtbot, mainwin._table, [music[name] for name in folders])
    user.activate()
    assert selected_folders(view) == [str(tmp_path / name) for name in folders]
    assert titles(mainwin._table) == [f'Title {name}' for name in folders]
    for name in folders:
        assert in_file(music[name])['title'] == [f'Title {name}']


def test_ctrl_click_unloads_a_folder(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): unselecting a folder unloads its files.
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'b', Ctrl)
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['b']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'a', Ctrl)
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    user.activate()
    assert selected_folders(view) == [str(tmp_path / 'b')]
    assert titles(mainwin._table) == ['Title b']
    assert in_file(music['a'])['title'] == ['Title a']
    assert in_file(music['b'])['title'] == ['Title b']


def test_open_folder_selects_it_after_a_folder_was_deleted(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): the dock shows the folder that was opened,
    # also after another program deleted a folder listed above the one
    # selected. Qt reports that as a selection change with nothing in it.
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    model = view.model()
    click_folder(user, qtbot, view, tmp_path / 'c')
    wait_for_rows(qtbot, mainwin._table, [music['c']])
    user.activate()
    qtbot.waitUntil(lambda: model.rowCount(model.index(str(tmp_path))) == 3)
    shutil.rmtree(tmp_path / 'a')
    qtbot.waitUntil(lambda: model.rowCount(model.index(str(tmp_path))) == 2)
    assert selected_folders(view) == [str(tmp_path / 'c')]
    mainwin.openDir(str(tmp_path / 'b'), False)
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'b')])


def test_open_folder_selects_it_after_a_ctrl_click_unloaded_one(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): as above, after a Ctrl-click that only
    # unselected a folder.
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'a', Ctrl)
    wait_for_rows(qtbot, mainwin._table, [])
    assert selected_folders(view) == []
    mainwin.openDir(str(tmp_path / 'b'), False)
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'b')])


def test_open_folder_selects_it_after_a_ctrl_click_on_a_loaded_subfolder(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): as above, after a Ctrl-click on a folder
    # whose files Subfolders had already loaded with its parent's.
    set_subfolders(mainwin, qtbot, user, True)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['a/sub']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'a' / 'sub', Ctrl)
    assert selected_folders(view) == [str(tmp_path / 'a'), str(tmp_path / 'a' / 'sub')]
    mainwin.openDir(str(tmp_path / 'b'), False)
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'b')])


def test_click_non_ascii_folder(mainwin, make_audio, tmp_path, qtbot, user):
    # preferences.txt: "If checked, Subfolders of directories selected for
    # import will be checked for supported files (which'll then be loaded)."
    # #398: folders with a Λ "are not descended in to search for files".
    # Synthetic names.
    first = make_audio('01.mp3', tmp_path / 'Λ folder', title='First')
    second = make_audio('02 Λ.mp3', tmp_path / 'Λ folder' / 'Λ', title='Second')
    set_subfolders(mainwin, qtbot, user, True)
    click_folder(user, qtbot, tree(mainwin), tmp_path / 'Λ folder')
    wait_for_rows(qtbot, mainwin._table, [first, second])
    user.activate()
    assert titles(mainwin._table) == ['First', 'Second']
    assert in_file(first)['title'] == ['First']
    assert in_file(second)['title'] == ['Second']


def test_right_click_loads_nothing(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): a right-click only opens the menu.
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    right_click_folder(user, qtbot, view, tmp_path / 'b', 'Show Header')
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    assert selected_folders(view) == [str(tmp_path / 'a')]
    assert titles(mainwin._table) == ['Title a']
    assert in_file(music['a'])['title'] == ['Title a']
    assert in_file(music['b'])['title'] == ['Title b']


def test_ctrl_click_unloads_subfolders(mainwin, music, tmp_path, qtbot, user):
    # preferences.txt: "If checked, Subfolders of directories selected for
    # import will be checked for supported files (which'll then be loaded)."
    # So unselecting a folder unloads its subfolders' files too (synthetic).
    view = tree(mainwin)
    set_subfolders(mainwin, qtbot, user, True)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['a/sub']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'b', Ctrl)
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['a/sub'], music['b']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'a', Ctrl)
    wait_for_rows(qtbot, mainwin._table, [music['b']])
    assert selected_folders(view) == [str(tmp_path / 'b')]
    for name in ['a', 'a/sub', 'b']:
        assert in_file(music[name])['title'] == [f'Title {name}']


# Unsaved previews and clicks in the tree


def with_preview(mainwin, qtbot, tmp_path, user, music):
    """Subfolders off, folder a loaded by a click and its title edited in
    Preview Mode; returns the table and the tree."""
    set_subfolders(mainwin, qtbot, user, False)
    table, view = mainwin._table, tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, table, [music['a']])
    user.activate()
    user.click_menu('Enabl&e Preview Mode')
    edit(user, qtbot, 0, 'title', 'New')
    return table, view


def assert_preview_kept(user, table):
    model = table.model()
    index = user.cell(0, 'title')
    assert model.data(index) == 'New'
    assert model.data(index, Qt.ItemDataRole.FontRole).bold()


@pytest.mark.parametrize('answer', [pytest.param(No, id='No'), pytest.param(Yes, id='Yes')])
def test_click_with_previews_asks(mainwin, qtbot, tmp_path, user, dialogs, music, answer):
    # Synthetic (docs-silent): like Open Folder, a click that replaces the
    # files asks before dropping unsaved previews; No keeps the table and
    # the tree as they were.
    table, view = with_preview(mainwin, qtbot, tmp_path, user, music)
    dialogs.answer('QMessageBox.question', answer)
    click_folder(user, qtbot, view, tmp_path / 'b')
    qtbot.waitUntil(lambda: not dialogs.unused_answers(), timeout=2000)
    if answer == No:
        assert loaded_paths(table) == [str(music['a'])]
        assert_preview_kept(user, table)
        assert selected_folders(view) == [str(tmp_path / 'a')]
    else:
        wait_for_rows(qtbot, table, [music['b']])
        qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'b')])
    assert in_file(music['a'])['title'] == ['Title a']


def test_ctrl_click_keeps_previews(mainwin, qtbot, tmp_path, user, dialogs, music):
    # Synthetic (docs-silent): like Add Folder, adding a folder keeps the
    # previews and asks nothing.
    table, view = with_preview(mainwin, qtbot, tmp_path, user, music)
    click_folder(user, qtbot, view, tmp_path / 'b', Ctrl)
    wait_for_rows(qtbot, table, [music['a'], music['b']])
    assert not dialogs.calls
    assert_preview_kept(user, table)
    assert in_file(music['a'])['title'] == ['Title a']


@pytest.mark.parametrize(
    'answer', [pytest.param(Cancel, id='Cancel'), pytest.param(Discard, id='Discard'), pytest.param(Save, id='Save')]
)
def test_click_with_typed_text_asks(mainwin, qtbot, tmp_path, user, dialogs, music, answer):
    # "If you select other files first, puddletag asks whether to save it;
    # so do [...] a click in the Filesystem dock that replaces the files"
    # (tut3.txt); #878. Cancel keeps the folder, the table and the text.
    set_subfolders(mainwin, qtbot, user, False)
    table, view = mainwin._table, tree(mainwin)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, table, [music['a']])
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    [panel] = mainwin.findChildren(FrameCombo)
    fill(user, panel, 'album', 'Typed')
    dialogs.answer('QMessageBox.question', answer)
    click_folder(user, qtbot, view, tmp_path / 'b')
    qtbot.waitUntil(lambda: not dialogs.unused_answers(), timeout=2000)
    if answer == Cancel:
        qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'a')])
        assert loaded_paths(table) == [str(music['a'])]
        assert shown(panel)['album'] == 'Typed'
        assert 'album' not in in_file(music['a'])
        return
    wait_for_rows(qtbot, table, [music['b']])
    assert in_file(music['a']).get('album') == (['Typed'] if answer == Save else None)


def test_arrow_keys_open_the_next_folder(mainwin, music, tmp_path, qtbot, user):
    # "Click on a folder to open it." (tut3.txt); issue #59: "Cannot navigate
    # Filesystem view using arrow keys on the keyboard".
    set_subfolders(mainwin, qtbot, user, False)
    view = tree(mainwin)
    table = mainwin._table
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, table, [music['a']])
    user.activate()
    user.press(Key.Key_Down)
    wait_for_rows(qtbot, table, [music['b']])
    user.activate()
    user.press(Key.Key_Down)
    wait_for_rows(qtbot, table, [music['c']])
    for name in ['a', 'b', 'c']:
        assert in_file(music[name])['title'] == [f'Title {name}']


def test_subfolders_box(mainwin, music, tmp_path, qtbot, user):
    # preferences.txt: "If checked, Subfolders of directories selected for
    # import will be checked for supported files (which'll then be loaded).
    # Otherwise, just files residing in the selected directories will be
    # loaded." The dock's box is the same setting.
    box = mainwin.findChildren(DirViewWidget)[0].subfolderCheck
    click_check_box(user, box)
    assert not box.isChecked()
    click_check_box(user, box)
    assert box.isChecked()
    click_folder(user, qtbot, tree(mainwin), tmp_path / 'a')
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['a/sub']])
    assert in_file(music['a'])['title'] == ['Title a']


def test_subfolders_box_follows_preferences(mainwin, qtbot, user):
    # Synthetic (docs-silent): the dock's box shows the setting Preferences
    # changed.
    box = mainwin.findChildren(DirViewWidget)[0].subfolderCheck
    assert box.isChecked()
    set_subfolders(mainwin, qtbot, user, False)
    assert not box.isChecked()


def test_right_click_menu_items(mainwin, music, tmp_path, qtbot, user):
    # "Right click on any folder to get a Context Menu." (tut3.txt)
    # "Right click on a directory and click on **Refresh Directory** to
    # refresh it. Also in that context menu, **Show Header** ... and **Open
    # in File Manager** ..." (menus.txt)
    view = tree(mainwin)
    items = right_click_folder(user, qtbot, view, tmp_path / 'a', 'Show Header')
    assert items == ['Refresh Directory', 'Show Header', 'Open in File Manager']


def test_show_header(mainwin, music, tmp_path, qtbot, user):
    # "**Show Header** will show the Filesystem header which displays extra
    # info." (menus.txt)
    view = tree(mainwin)
    assert view.isHeaderHidden()
    right_click_folder(user, qtbot, view, tmp_path / 'a', 'Show Header')
    assert not view.isHeaderHidden()
    header = view.header()
    items = right_click(
        user, qtbot, header.viewport(), QPoint(header.sectionViewportPosition(0) + 5, header.height() // 2), 'Size'
    )
    assert items == ['Name', 'Size', 'Type', 'Date Modified']
    assert not header.isSectionHidden(1)


def test_hide_header(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent): once shown, the same item reads Hide Header
    # and hides it.
    view = tree(mainwin)
    right_click_folder(user, qtbot, view, tmp_path / 'a', 'Show Header')
    assert not view.isHeaderHidden()
    items = right_click_folder(user, qtbot, view, tmp_path / 'a', 'Hide Header')
    assert items == ['Refresh Directory', 'Hide Header', 'Open in File Manager']
    assert view.isHeaderHidden()


def test_open_in_file_manager(mainwin, music, tmp_path, qtbot, user, monkeypatch):
    # "**Open in File Manager** will open the directory in the desktop's
    # file manager." (menus.txt)
    opened = []
    monkeypatch.setattr(
        'puddlestuff.mainwin.dirview.QDesktopServices.openUrl', lambda url: opened.append(url.toLocalFile())
    )
    view = tree(mainwin)
    right_click_folder(user, qtbot, view, tmp_path / 'b', 'Open in File Manager')
    assert opened == [str(tmp_path / 'b')]
    assert mainwin._table.model().rowCount() == 0


def test_refresh_directory(mainwin, music, tmp_path, qtbot, user):
    # "Right click on a directory and click on **Refresh Directory** to
    # refresh it." (menus.txt) The new folder shows through the model's
    # file watcher, whatever Refresh Directory does.
    view = tree(mainwin)

    def names():
        model = view.model()
        parent = model.index(str(tmp_path))
        return sorted(model.fileName(model.index(row, 0, parent)) for row in range(model.rowCount(parent)))

    folder_pos(qtbot, view, tmp_path / 'a')
    qtbot.waitUntil(lambda: names() == ['a', 'b', 'c'])
    (tmp_path / 'new').mkdir()
    right_click_folder(user, qtbot, view, tmp_path, 'Refresh Directory')
    qtbot.waitUntil(lambda: 'new' in names())


def test_refresh_directory_lists_a_new_folder_the_watcher_missed(mainwin, music, tmp_path, qtbot, user):
    # "Right click on a directory and click on **Refresh Directory** to
    # refresh it." (menus.txt) The model doesn't watch for changes, as on a
    # network share, whose changes the watcher misses.
    view = tree(mainwin)

    def names(model):
        parent = model.index(str(tmp_path))
        return sorted(model.fileName(model.index(row, 0, parent)) for row in range(model.rowCount(parent)))

    watching = QFileSystemModel()  # shows when a model that watches would list the folder
    watching.setRootPath(str(tmp_path))
    folder_pos(qtbot, view, tmp_path / 'a')
    qtbot.waitUntil(lambda: names(view.model()) == names(watching) == ['a', 'b', 'c'])
    view.model().setOption(QFileSystemModel.Option.DontWatchForChanges)
    (tmp_path / 'new').mkdir()
    qtbot.waitUntil(lambda: 'new' in names(watching))
    user.wait_until_idle()
    assert 'new' not in names(view.model())
    right_click_folder(user, qtbot, view, tmp_path, 'Refresh Directory')
    qtbot.waitUntil(lambda: 'new' in names(view.model()))


GO_TO_PARENT = {
    'Actions menu': lambda user: user.click_menu('&Go to parent folder'),
    'toolbar': lambda user: user.click_toolbar('&Go to parent folder'),
}


@pytest.mark.parametrize('run', GO_TO_PARENT.values(), ids=GO_TO_PARENT.keys())
def test_go_to_parent_folder(mainwin, music, tmp_path, qtbot, user, run):
    # menus.txt: "Opens the filesystem dock (if not already opened) and
    # navigates to the folder which contains the selected file."
    view = tree(mainwin)
    set_subfolders(mainwin, qtbot, user, True)
    mainwin.openDir(str(tmp_path / 'a'), False)
    wait_for_rows(qtbot, mainwin._table, [music['a'], music['a/sub']])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'a')] and view.isEnabled())
    user.activate()
    user.click_menu('Filesystem')
    qtbot.waitUntil(lambda: not view.isVisible())
    row = [audio.filepath for audio in mainwin._table.model().taginfo].index(str(music['a/sub']))
    user.click_cell(user.cell(row, 'title'))
    run(user)
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'a' / 'sub')] and view.isEnabled())
    assert view.isVisible()
    assert user.action('Filesystem').isChecked()
    assert view.model().filePath(view.currentIndex()) == str(tmp_path / 'a' / 'sub')
    assert view.isExpanded(view.model().index(str(tmp_path / 'a')))
    assert view.viewport().rect().intersects(view.visualRect(view.currentIndex()))
    # It only navigates: nothing is loaded.
    assert loaded_paths(mainwin._table) == sorted(str(p) for p in (music['a'], music['a/sub']))
    assert in_file(music['a'])['title'] == ['Title a']


def test_go_to_parent_folder_greyed_out_without_selection(mainwin, music, tmp_path, qtbot, user):
    # Synthetic (docs-silent beyond "the selected file"): with no file
    # selected there is no folder to go to.
    set_subfolders(mainwin, qtbot, user, False)
    mainwin.openDir(str(tmp_path / 'a'), False)
    wait_for_rows(qtbot, mainwin._table, [music['a']])
    user.activate()
    action = user.action('&Go to parent folder')
    user.click_cell(user.cell(0, 'title'))
    user.click_cell(user.cell(0, 'title'), Ctrl)
    assert not action.isEnabled()
    user.click_cell(user.cell(0, 'title'))
    assert action.isEnabled()


def test_go_to_parent_folder_greyed_out_with_no_files(mainwin, user):
    # Synthetic (docs-silent): with no files loaded nothing is selected.
    assert not user.action('&Go to parent folder').isEnabled()


def test_go_to_parent_folder_after_unloading_a_folder(mainwin, qtbot, user, music, tmp_path):
    # menus.txt: "Opens the filesystem dock (if not already opened) and
    # navigates to the folder which contains the selected file." It works
    # every time, also right after a Ctrl-click that unselected a folder.
    view = tree(mainwin)
    set_subfolders(mainwin, qtbot, user, True)
    click_folder(user, qtbot, view, tmp_path / 'a')
    wait_for_rows(qtbot, user.table, [music['a'], music['a/sub']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'b', Ctrl)
    wait_for_rows(qtbot, user.table, [music['a'], music['a/sub'], music['b']])
    user.activate()
    click_folder(user, qtbot, view, tmp_path / 'b', Ctrl)
    wait_for_rows(qtbot, user.table, [music['a'], music['a/sub']])
    assert selected_folders(view) == [str(tmp_path / 'a')]
    user.activate()
    row = [audio.filepath for audio in user.table.model().taginfo].index(str(music['a/sub']))
    user.click_cell(user.cell(row, 'title'))
    user.click_menu('&Go to parent folder')
    qtbot.waitUntil(lambda: selected_folders(view) == [str(tmp_path / 'a' / 'sub')] and view.isEnabled(), timeout=2000)
    assert in_file(music['a'])['title'] == ['Title a']


def in_view(view, path):
    row = view.visualRect(view.model().index(str(path)))
    return not row.isEmpty() and 0 <= row.center().y() < view.viewport().height()


def folders_in(view, path):
    """The folders the tree lists in path, from top to bottom."""
    model = view.model()
    parent = model.index(str(path))
    return [model.fileName(model.index(row, 0, parent)) for row in range(model.rowCount(parent))]


@pytest.fixture
def long_list(mainwin, make_audio, tmp_path, qtbot, user):
    """A folder of 60 folders, 00 to 59, more than the dock has room for,
    with the file in 58 loaded. The model lists 58 first and the others in
    a thread, then sorts them. Synthetic."""
    names = [f'{i:02}' for i in range(60)]
    for name in names:
        (tmp_path / 'list' / name).mkdir(parents=True)
    path = make_audio('01.mp3', tmp_path / 'list' / '58', title='Title')
    view = tree(mainwin)
    mainwin.openDir(str(path.parent), False)
    wait_for_rows(qtbot, mainwin._table, [path])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(path.parent)] and view.isEnabled())
    qtbot.waitUntil(lambda: folders_in(view, tmp_path / 'list') == names)
    user.activate()
    return tmp_path / 'list'


def test_loaded_folder_is_in_view(mainwin, long_list, qtbot):
    # The docs don't say; the dock selects the folder that was loaded, and
    # it's no use out of view.
    qtbot.waitUntil(lambda: in_view(tree(mainwin), long_list / '58'))


def test_tree_stays_where_the_wheel_left_it(mainwin, long_list, qtbot, user):
    # Synthetic: the user scrolls away while the model still has a folder to
    # list, after which it sorts again.
    view = tree(mainwin)
    (long_list / '10' / 'sub').mkdir()
    qtbot.waitUntil(lambda: in_view(view, long_list / '58'))
    # qtbot can't make a QWheelEvent, so it goes straight to the viewport.
    pos = QPointF(view.viewport().rect().center())
    QApplication.sendEvent(
        view.viewport(),
        QWheelEvent(
            pos,
            QPointF(view.viewport().mapToGlobal(pos.toPoint())),
            QPoint(0, 0),
            QPoint(0, 120 * 30),
            Qt.MouseButton.NoButton,
            NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )
    assert not in_view(view, long_list / '58')
    model = view.model()
    with qtbot.waitSignal(model.layoutChanged):
        model.fetchMore(model.index(str(long_list / '10')))
    user.wait_until_idle()
    assert not in_view(view, long_list / '58')


def test_tree_stays_at_a_folder_the_user_expands(mainwin, long_list, qtbot, user):
    # Synthetic: the folders in 57 push 58, the one loaded, out of view.
    view = tree(mainwin)
    for i in range(60):
        (long_list / '57' / f'sub {i:02}').mkdir()
    qtbot.waitUntil(lambda: in_view(view, long_list / '58'))
    name = view.visualRect(view.model().index(str(long_list / '57')))
    with qtbot.waitSignal(view.model().layoutChanged):
        user.click(view.viewport(), QPoint(name.left() - view.indentation() // 2, name.center().y()))
    qtbot.waitUntil(lambda: len(folders_in(view, long_list / '57')) == 60)
    user.wait_until_idle()
    assert in_view(view, long_list / '57')
    assert not in_view(view, long_list / '58')


@pytest.fixture
def lookup_threads(monkeypatch):
    """The threads that looked for a folder in the tree's model. Ask for it
    before mainwin, which makes the model."""
    threads = set()

    def recorded(real):
        def lookup(self, *args):
            threads.add(threading.get_ident())
            return real(self, *args)

        return lookup

    monkeypatch.setattr(DirModel, 'index', recorded(DirModel.index))
    monkeypatch.setattr(DirModel, 'parent', recorded(DirModel.parent))
    return threads


def test_opened_folder_is_looked_up_in_the_windows_thread(lookup_threads, mainwin, music, tmp_path, qtbot):
    # Synthetic: the model adds and sorts folders in the window's thread, and
    # a lookup in another thread meanwhile crashed puddletag now and then.
    view = tree(mainwin)
    folder = tmp_path / 'a' / 'sub'
    mainwin.openDir(str(folder), False)
    wait_for_rows(qtbot, mainwin._table, [music['a/sub']])
    qtbot.waitUntil(lambda: selected_folders(view) == [str(folder)] and view.isEnabled())
    assert lookup_threads == {threading.get_ident()}


def test_a_write_during_a_load_doesnt_load_the_folder_again(mainwin, make_audio, tmp_path, qtbot, user, monkeypatch):
    # The docs don't say; a write that ends just after a load shouldn't
    # load the folder again. It would replace the table with what was read
    # before the write, and lose Undo. The dock's folder search is held
    # back (synthetic) so the write ends first, as it can on a busy machine.
    release = threading.Event()

    class Held(PuddleThread):
        def run(self):
            release.wait(10)
            super().run()

    monkeypatch.setattr(dirview, 'PuddleThread', Held)
    path = make_audio('Artist - New.mp3', tmp_path / 'a', title='Old')
    mainwin.openDir(str(path.parent), False)
    table = mainwin._table
    wait_for_rows(qtbot, table, [path])
    user.activate()
    audio = table.model().taginfo[0]
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_F8)
    user.type('%artist% - %title%')
    user.press(Key.Key_F8)
    user.press(Key.Key_T, Ctrl)
    qtbot.waitUntil(lambda: in_file(path)['title'] == ['New'])
    release.set()
    qtbot.waitUntil(tree(mainwin).isEnabled)
    user.wait_until_idle()
    assert table.model().taginfo[0] is audio
    assert user.action('&Undo').isEnabled()


def test_untick_a_header_column(mainwin, music, tmp_path, qtbot, user):
    # Hiding a column is docs-silent; menus.txt: "**Show Header** will show
    # the Filesystem header which displays extra info." Ticking Size shows
    # it, unticking hides it again.
    view = tree(mainwin)
    right_click_folder(user, qtbot, view, tmp_path / 'a', 'Show Header')
    assert not view.isHeaderHidden()
    header = view.header()
    # The tree may be scrolled sideways, so section 0 can start left of the
    # viewport: aim at the viewport's own left edge.
    point = QPoint(5, header.height() // 2)
    right_click(user, qtbot, header.viewport(), point, 'Size')
    assert not header.isSectionHidden(1)
    right_click(user, qtbot, header.viewport(), point, 'Size')
    assert header.isSectionHidden(1)


@pytest.mark.parametrize('row, saved', [(2, 0), (4, 2)], ids=['first file left', 'last file left'])
def test_save_after_unloading_the_folder_above(mainwin, make_audio, tmp_path, qtbot, user, row, saved):
    # "Save's whatever's currently entered in the Tag Panel to the selected
    # files" (menus.txt). Unloading is docs-silent. Synthetic.
    above = [make_audio(f'a{i}.mp3', tmp_path / 'a', title=f'A{i}') for i in (1, 2)]
    below = [make_audio(f'b{i}.mp3', tmp_path / 'b', title=f'B{i}') for i in (1, 2, 3)]
    table = user.load(tmp_path / 'a', tmp_path / 'b')
    user.click_cell(user.cell(row, 'title'))
    click_folder(user, qtbot, tree(mainwin), tmp_path / 'a', Ctrl)
    wait_for_rows(qtbot, table, below)
    user.activate()
    [panel] = mainwin.findChildren(FrameCombo)
    assert shown(panel)['title'] == f'B{saved + 1}'
    assert table.selectedRows == [saved]
    fill(user, panel, 'title', 'New')
    user.press(Key.Key_S, Ctrl)
    qtbot.waitUntil(lambda: in_file(below[saved])['title'] == ['New'])
    user.wait_until_idle()
    titles = [f'B{i}' for i in (1, 2, 3)]
    titles[saved] = 'New'
    assert [in_file(p)['title'] for p in below] == [[title] for title in titles]
    assert [in_file(p)['title'] for p in above] == [['A1'], ['A2']]
