"""Plugins, used as plugins.txt and preferences.txt describe them: a
folder in the user's plugin folder holding __init__.py and info, ticked on
the Plugins page of Preferences, loaded when puddletag starts again. Each
test writes its own synthetic plugins, except the docs' example tag
source, which is extracted from the archive the docs offer.
"""
import gzip
import importlib.util
import logging
import os
import sys
import tarfile
from pathlib import Path

import pytest
from PyQt6.QtCore import QModelIndex, Qt
from PyQt6.QtGui import QTextDocument
from PyQt6.QtWidgets import QApplication, QPushButton, QStyle, QStyleOptionViewItem, QToolBar

from puddlestuff import audioinfo, tagsources
from puddlestuff.actiondlg import CreateFunction
from puddlestuff.constants import PLUGINDIR
from puddlestuff.mainwin.tagsources import SimpleDialog
from puddlestuff.masstag.dialogs import MassTagEdit, MassTagWindow, MTProfileEdit, TSProfileEdit
from puddlestuff.pluginloader import InfoWidget
from puddlestuff.puddleobjects import PuddleConfig, PuddleDock

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier

DOCS = Path(__file__).parents[2] / 'docs'


@pytest.fixture(autouse=True)
def new_process(clean_profile):
    """Each test starts as a new puddletag process does: no plugin
    imported and only the built-in tag sources. MainWin adds a ticked
    plugin's sources to a module-level list and Python keeps the module it
    imported, so both are put back before and after each test, and before a
    restart through start_again (a test names this fixture to get the
    function that does it)."""
    saved = list(tagsources.tagsources)

    def forget():
        tagsources.tagsources[:] = saved
        for name in [n for n, module in sys.modules.items() if n.startswith('puddlestuff.plugins.')
                     and (getattr(module, '__file__', None) or '').startswith(PLUGINDIR)]:
            del sys.modules[name]
        importlib.invalidate_caches()

    forget()
    yield forget
    forget()


def start_again(restart, new_process):
    """Quits puddletag and starts it again, as a new process: see
    new_process. Returns the new window."""
    new_process()
    return restart()


def write_plugin(module, name, code, missing=(), **values):
    """A plugin in the user's plugin folder, laid out as plugins.txt says:
    <module>/__init__.py holding code, and <module>/info with the five keys
    in its [info] section, but those in missing; values replace the
    defaults. Synthetic."""
    folder = Path(PLUGINDIR) / module
    folder.mkdir(parents=True)
    keys = dict({'author': 'Synthetic Author', 'description': 'A synthetic plugin', 'name': name,
                 'puddletag_version': '2.5.0', 'version': '1.0'}, **values)
    lines = [f'{key} = {value}' for key, value in keys.items() if key not in missing]
    (folder / 'info').write_text('[info]\n' + '\n'.join(lines) + '\n')
    (folder / '__init__.py').write_text(code)
    return folder


def source_code(*names):
    """A plugin's __init__.py whose tagsources list holds one source per
    name; each finds nothing. Synthetic."""
    classes = [f"class Source{n}:\n"
               f"    group_by = ['album']\n"
               f"    name = {name!r}\n\n"
               f"    def search(self, album, artists):\n"
               f"        return []\n\n\n" for n, name in enumerate(names)]
    return ''.join(classes) + f"tagsources = [{', '.join(f'Source{n}' for n in range(len(names)))}]\n"


def tick(*modules):
    """The profile as ticking these plugins on the Plugins page in an
    earlier session leaves it: their folders' names in plugins.to_load."""
    PuddleConfig().set('plugins', 'to_load', list(modules))


def imported(module):
    return f'puddlestuff.plugins.{module}' in sys.modules


def tag_sources_window():
    from puddlestuff.puddletag import status
    return status['dialogs']['Tag Sources']


def listed_sources():
    """The names in the Tag Sources window's Source box."""
    box = tag_sources_window().sourcelist
    return [box.itemText(n) for n in range(box.count())]


def listed_plugins(page):
    """The Plugins page's items: (name, ticked)."""
    box = page._listbox
    return [(box.item(r).text(), box.item(r).checkState() == Qt.CheckState.Checked) for r in range(box.count())]


def plugin_item(page, name):
    [item] = page._listbox.findItems(name, Qt.MatchFlag.MatchExactly)
    return item


def click_check_box(user, page, name):
    """Clicks the plugin's check box: the style's check indicator rect."""
    listbox = page._listbox
    item = plugin_item(page, name)
    option = QStyleOptionViewItem()
    listbox.initViewItemOption(option)
    option.rect = listbox.visualItemRect(item)
    option.features |= QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
    check_box = listbox.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, option, listbox)
    user.click(listbox.viewport(), check_box.center())


def startup_errors(caplog, phase, level=logging.WARNING):
    """The messages logged at this level while MainWin was built: in
    'setup' when the mainwin fixture built it, in 'call' after a restart."""
    return [r.getMessage() for r in caplog.get_records(phase) if r.levelno == level]


def button(widget, text):
    """The button with this text in widget's own window, not in a dialog
    it opened earlier (closed dialogs stay its children)."""
    [found] = [b for b in widget.findChildren(QPushButton)
               if b.text() == text and b.window() is widget.window()]
    return found


def opened(qtbot, kind):
    qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), kind))
    return QApplication.activeModalWidget()


def pick(user, qtbot, combo, text):
    row = combo.findText(text, Qt.MatchFlag.MatchFixedString)
    assert row != -1, text
    user.click(combo)
    view = combo.view()
    qtbot.waitUntil(view.isVisible)
    # A second click inside the double-click interval is read as one.
    qtbot.wait(QApplication.doubleClickInterval() + 100)
    index = combo.model().index(row, 0)
    view.scrollTo(index)
    user.click(view.viewport(), view.visualRect(index).center())
    qtbot.waitUntil(lambda: not view.isVisible())
    assert combo.currentIndex() == row


def albums(window):
    """The Tag Sources window's album list, as shown."""
    model = window.listbox.model()
    return [model.index(row, 0, QModelIndex()).data() for row in range(model.rowCount(QModelIndex()))]


def click_album(user, window, album):
    [row] = [row for row, shown in enumerate(albums(window)) if f' - {album}' in shown]
    tree = window.listbox
    user.click(tree.viewport(), tree.visualRect(tree.model().index(row, 0, QModelIndex())).center())


def previews(mainwin):
    return [dict(audio.preview) for audio in mainwin._table.model().taginfo]


def in_file(path):
    return audioinfo.usertags(audioinfo.Tag(str(path)))


# Loading and the Plugins page.

INFO_KEYS = ['author', 'description', 'name', 'puddletag_version', 'version']

SYNTHETIC = 'synthetic_plugin'


@pytest.fixture
def unticked_plugin(clean_profile):
    """A synthetic tag source plugin in the user's plugin folder, written
    before mainwin builds the window."""
    write_plugin(SYNTHETIC, 'Synthetic Plugin', source_code('Plugin Source'),
                 description='A synthetic tag source plugin')


@pytest.fixture
def ticked_plugin(unticked_plugin):
    tick(SYNTHETIC)


@pytest.fixture
def incomplete_plugin(clean_profile, key):
    """A ticked plugin whose info lacks the key, in the user's plugin folder
    before mainwin builds the window. Synthetic: as if ticked before its
    info lost the key."""
    write_plugin('incomplete_plugin', 'Incomplete Plugin', source_code('Incomplete Source'), missing=(key,))
    tick('incomplete_plugin')


@pytest.fixture
def broken_and_good_plugins(clean_profile):
    write_plugin('broken_plugin', 'Broken Plugin', "raise RuntimeError('synthetic import failure')\n")
    write_plugin(SYNTHETIC, 'Synthetic Plugin', source_code('Plugin Source'))
    tick('broken_plugin', SYNTHETIC)


def test_plugin_that_isnt_ticked_isnt_loaded(unticked_plugin, mainwin, user, qtbot):
    # preferences.txt: "If you want to install one drop it into ... Enable
    # it, then restart." plugins.txt: "Plugins will be imported using
    # **modulename**". The plugin is synthetic, and nothing is ticked.
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    assert ('Synthetic Plugin', False) in listed_plugins(page)
    assert not imported(SYNTHETIC)
    assert 'Plugin Source' not in listed_sources()
    user.close_preferences(dialog)


def test_unticking_a_plugin_unloads_it_after_a_restart(ticked_plugin, mainwin, user, qtbot, restart,
                                                       new_process):
    # preferences.txt: "Enable it, then restart." The Plugins page says
    # "Loading/unloading plugins requires a restart." The plugin is
    # synthetic.
    assert imported(SYNTHETIC)
    assert 'Plugin Source' in listed_sources()
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    assert ('Synthetic Plugin', True) in listed_plugins(page)
    click_check_box(user, page, 'Synthetic Plugin')
    assert plugin_item(page, 'Synthetic Plugin').checkState() == Qt.CheckState.Unchecked
    user.close_preferences(dialog)
    assert PuddleConfig().get('plugins', 'to_load', None) == []

    new = start_again(restart, new_process)

    assert not imported(SYNTHETIC)
    assert 'Plugin Source' not in listed_sources()
    page = type(user)(qtbot, new).open_preferences('Plugins').stack.currentWidget()
    assert ('Synthetic Plugin', False) in listed_plugins(page)


@pytest.mark.parametrize('key', INFO_KEYS)
def test_plugin_missing_an_info_key_is_left_out(key, incomplete_plugin, mainwin, user, qtbot):
    # plugins.txt: "keep in mind that all keys are case sensitive" and
    # "Your plugin will not be loaded unless all this information is
    # present." The plugin is synthetic.
    assert not imported('incomplete_plugin')
    assert 'Incomplete Source' not in listed_sources()
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    # Found by folder: with name missing there's no name to look for.
    folders = [page._listbox.item(r).plugin['module'] for r in range(page._listbox.count())]
    assert 'incomplete_plugin' not in folders
    user.close_preferences(dialog)


def test_plugin_that_fails_to_import_is_logged_and_the_others_load(broken_and_good_plugins, mainwin, user,
                                                                   qtbot, caplog):
    # plugins.txt: "A plugin that can't be loaded is left out, and the
    # reason is listed in **Messages** (Help menu)." The docs don't say what
    # the message says; this is what puddletag does. The plugins are synthetic. Plugins
    # load in name order, so the broken one comes first.
    [message] = [m for m in startup_errors(caplog, 'setup') if 'Broken Plugin' in m]
    assert message.startswith('Plugin Broken Plugin not loaded: ')
    assert not imported('broken_plugin')
    assert imported(SYNTHETIC)
    assert 'Plugin Source' in listed_sources()


def test_plugins_page_shows_the_plugins_info(unticked_plugin, mainwin, user, qtbot):
    # plugins.txt: "**name**: The name of the plugin as it'll be displayed
    # to a puddletag user." and the descriptions of author, description and
    # version. The plugin is synthetic.
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    rect = page._listbox.visualItemRect(plugin_item(page, 'Synthetic Plugin'))
    user.click(page._listbox.viewport(), rect.center())
    [info] = page.findChildren(InfoWidget)
    shown = info.text()
    for text in ('Synthetic Plugin', 'Synthetic Author', 'A synthetic tag source plugin', '1.0'):
        assert text in shown
    assert '2.5.0' not in shown
    assert ('Synthetic Plugin', False) in listed_plugins(page)
    user.close_preferences(dialog)


def test_tag_source_plugin_is_offered_in_a_mass_tagging_profile(ticked_plugin, mainwin, user, qtbot):
    # tut5.txt: "Clicking on the Add Tag Source ("+") button should bring
    # up this dialog", whose Source box is "The tag source to use." The
    # plugin is synthetic.
    user.click_menu('Mass Tagging')
    [window] = mainwin.findChildren(MassTagWindow)
    qtbot.waitUntil(window.isVisible)
    user.click(button(window, '&Configure Profiles'))
    profiles = opened(qtbot, MassTagEdit)
    user.click(profiles.buttonlist.addButton)
    editor = opened(qtbot, MTProfileEdit)
    user.activate(editor)
    user.click(editor.buttonlist.addButton)
    config = opened(qtbot, TSProfileEdit)
    listed = [config.source.itemText(n) for n in range(config.source.count())]
    user.click(button(config, 'Cancel'))
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is editor)
    user.click(button(editor, 'Cancel'))
    qtbot.waitUntil(lambda: QApplication.activeModalWidget() is profiles)
    user.click(button(profiles, 'Cancel'))
    assert 'Plugin Source' in listed


def test_tag_source_plugin_appears_in_the_source_list(unticked_plugin, mainwin, user, qtbot, restart,
                                                      new_process):
    # plugins.txt: "In order for a plugin to be registered the following
    # tree structure is required". The plugin is synthetic.
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    click_check_box(user, page, 'Synthetic Plugin')
    assert plugin_item(page, 'Synthetic Plugin').checkState() == Qt.CheckState.Checked
    user.close_preferences(dialog)

    start_again(restart, new_process)

    assert 'Plugin Source' in listed_sources()


# Info files puddletag can't use as they are.

@pytest.fixture
def comma_in_description(clean_profile):
    """A plugin whose description holds a comma, in the user's plugin folder
    before mainwin builds the window."""
    write_plugin(SYNTHETIC, 'Synthetic Plugin', source_code('Plugin Source'),
                 description='Looks up albums, quickly')


def test_unreadable_info_is_logged_and_puddletag_starts(mainwin, user, qtbot, restart, new_process, caplog):
    # plugins.txt: "**info** is a INI file", "Your plugin will not be
    # loaded unless all this information is present." and "A plugin that
    # can't be loaded is left out, and the reason is listed in **Messages**
    # (Help menu)." The info file is synthetic.
    folder = write_plugin('unreadable_plugin', 'Unreadable Plugin', source_code('Unreadable Source'))
    (folder / 'info').write_text('[info]\nthis line is not ini\n')
    write_plugin(SYNTHETIC, 'Synthetic Plugin', source_code('Plugin Source'))
    tick('unreadable_plugin', SYNTHETIC)

    new = start_again(restart, new_process)

    assert 'Plugin Source' in listed_sources()
    assert not imported('unreadable_plugin')
    [message] = startup_errors(caplog, 'call')
    assert message.startswith("Plugin unreadable_plugin not loaded: its info file can't be read")
    dialog = type(user)(qtbot, new).open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    shown = [name for name, _ in listed_plugins(page)]
    assert 'Synthetic Plugin' in shown
    assert 'Unreadable Plugin' not in shown


def test_info_value_with_a_comma_is_shown_as_written(comma_in_description, mainwin, user, qtbot):
    # plugins.txt: "**description**: Add a short synopsis of what your
    # plugin does." The description is synthetic.
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    listbox = page._listbox
    user.click(listbox.viewport(), listbox.visualItemRect(plugin_item(page, 'Synthetic Plugin')).center())

    [info] = page.findChildren(InfoWidget)
    assert 'Looks up albums, quickly' in info.text()


def test_plugin_named_with_a_comma_lets_puddletag_start(mainwin, user, qtbot, restart, new_process):
    # plugins.txt: "**name**: The name of the plugin as it'll be displayed
    # to a puddletag user." The plugin is synthetic.
    write_plugin('comma_plugin', 'Comma, Plugin', source_code('Comma Source'))
    tick('comma_plugin')

    new = start_again(restart, new_process)

    dialog = type(user)(qtbot, new).open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    assert ('Comma, Plugin', True) in listed_plugins(page)
    assert 'Comma Source' in listed_sources()


@pytest.mark.parametrize('key', INFO_KEYS)
def test_plugin_missing_an_info_key_is_logged(key, incomplete_plugin, mainwin, user, qtbot, caplog):
    # plugins.txt: "Your plugin will not be loaded unless all this
    # information is present." and "A plugin that can't be loaded is left
    # out, and the reason is listed in **Messages** (Help menu)." The plugin
    # is synthetic.
    assert startup_errors(caplog, 'setup') == [
        f"Plugin incomplete_plugin not loaded: its info file lacks {key}"]


# Info files as plugin authors write them.

INFO_PLUGIN = 'info_plugin'

# plugins.txt's example info file, as its code block gives it.
DOCS_INFO = ('[info]\n'
             'name = Plugin Name\n'
             'author = Author Name\n'
             'version = 1.0\n'
             'puddletag_version = 0.9.3\n'
             'description = Description of what the plugin has/does.\n')
DOCS_DESCRIPTION = 'Description of what the plugin has/does.'
DOCS_SHOWN = {'Author': 'Author Name', 'Description': 'Description of what the plugin has/does.',
              'Name': 'Plugin Name', 'Version': '1.0'}

# A third-party plugin's info file, byte for byte: MultiStream Tags in
# https://github.com/Mohammad049-mm/puddletag/blob/58344218eeb8b9c9b4bd781b5595017b7ebd38fb/puddlestuff/plugins/multisource/info
MULTISTREAM_INFO = ('[info]\n'
                    'name = MultiStream Tags\n'
                    'author = Mo\n'
                    'version = 1.0\n'
                    'puddletag_version = 2.5.0\n'
                    'description = Integrates YouTube Music, iTunes, Deezer, and LRCLIB as tag sources to '
                    'download song metadata, cover art, and lyrics.\n'
                    '\n'
                    '\n')
MULTISTREAM_SHOWN = {'Author': 'Mo', 'Description': 'Integrates YouTube Music, iTunes, Deezer, and LRCLIB as tag '
                                                    'sources to download song metadata, cover art, and lyrics.',
                     'Name': 'MultiStream Tags', 'Version': '1.0'}

CANT_BE_READ = None


def write_info(module, info):
    """A plugin in the user's plugin folder whose info file holds info:
    bytes as they are, text as UTF-8; its __init__.py is empty."""
    folder = Path(PLUGINDIR) / module
    folder.mkdir(parents=True)
    (folder / 'info').write_bytes(info if isinstance(info, bytes) else info.encode('utf-8'))
    (folder / '__init__.py').write_text('')
    return folder


@pytest.fixture
def info_plugin(clean_profile, info):
    """The test's info file in the user's plugin folder, before mainwin
    builds the window."""
    write_info(INFO_PLUGIN, info)


def shown_info(user, page, name):
    """Clicks the plugin on the Plugins page and returns its info as the
    page shows it, by label: Author, Description, Name and Version."""
    listbox = page._listbox
    user.click(listbox.viewport(), listbox.visualItemRect(plugin_item(page, name)).center())
    [info] = page.findChildren(InfoWidget)
    document = QTextDocument()
    document.setHtml(info.text())
    return dict(line.split(': ', 1) for line in document.toPlainText().splitlines())


def listed_folders(page):
    """The folders of the plugins on the Plugins page."""
    return [page._listbox.item(r).plugin['module'] for r in range(page._listbox.count())]


@pytest.fixture
def angle_bracket_plugin(clean_profile):
    """A plugin whose name, author and description hold & and < >, in the
    user's plugin folder before mainwin builds the window."""
    write_plugin(SYNTHETIC, 'Rock & Roll Tags', source_code('Plugin Source'),
                 author='Synthetic Author <author@example.com>', description='Fills in <album> & <artist>')


@pytest.mark.parametrize('info, shown', [
    pytest.param(b'\xef\xbb\xbf' + DOCS_INFO.encode(), DOCS_SHOWN, id='byte-order-mark'),
    pytest.param(DOCS_INFO.replace('version = 1.0', 'version = 1.0  # first release'), DOCS_SHOWN,
                 id='comment-after-a-value'),
    pytest.param(DOCS_INFO.replace('[info]\n', '[info]\n# Shown on the Plugins page\n'), DOCS_SHOWN,
                 id='comment-line'),
    pytest.param(MULTISTREAM_INFO, MULTISTREAM_SHOWN, id='commas-and-blank-lines'),
    pytest.param(DOCS_INFO.replace(f'description = {DOCS_DESCRIPTION}',
                                   'description = Description of what\n    the plugin has/does.'),
                 DOCS_SHOWN, id='continued-value',
                 marks=pytest.mark.xfail(strict=True, reason="configobj can't read a value continued on the "
                                                             "next line")),
    pytest.param(DOCS_INFO, DOCS_SHOWN, id='docs-example'),
    pytest.param(DOCS_INFO.replace('name = Plugin Name', 'name = "Plugin Name"'), DOCS_SHOWN,
                 id='double-quotes'),
    pytest.param(DOCS_INFO.replace('name = Plugin Name', 'name = "Plugin #1"'),
                 dict(DOCS_SHOWN, Name='Plugin #1'), id='hash-inside-quotes'),
    pytest.param(DOCS_INFO.replace(DOCS_DESCRIPTION, 'Looks up albums,quickly'),
                 dict(DOCS_SHOWN, Description='Looks up albums,quickly'), id='no-space-after-a-comma',
                 marks=pytest.mark.xfail(strict=True, reason="configobj splits an unquoted comma into a list, "
                                                             "joined back with ', '")),
    pytest.param(DOCS_INFO.replace('Author Name', 'Jörg Müller'), dict(DOCS_SHOWN, Author='Jörg Müller'),
                 id='non-ascii'),
    pytest.param(DOCS_INFO + '[other]\nname = Other Name\n', DOCS_SHOWN, id='other-section'),
    pytest.param(DOCS_INFO.replace(DOCS_DESCRIPTION, 'Tags 100% of the files.'),
                 dict(DOCS_SHOWN, Description='Tags 100% of the files.'), id='percent-sign'),
    pytest.param(DOCS_INFO.replace('[info]\n', '[info]\n; Shown on the Plugins page\n'), DOCS_SHOWN,
                 id='semicolon-comment-line',
                 marks=pytest.mark.xfail(strict=True, reason="configobj can't read a comment line that starts "
                                                             "with ;")),
    pytest.param(DOCS_INFO.replace('author = Author Name', "author = 'Author Name'"), DOCS_SHOWN,
                 id='single-quotes'),
    pytest.param(DOCS_INFO.replace(f'description = {DOCS_DESCRIPTION}', f'description = """{DOCS_DESCRIPTION}"""'),
                 DOCS_SHOWN, id='triple-quotes-on-one-line'),
    pytest.param(DOCS_INFO.replace('\n', '\r\n'), DOCS_SHOWN, id='windows-line-ends'),
])
def test_plugins_page_shows_the_info_files_values(info, shown, info_plugin, mainwin, user, qtbot, caplog):
    # plugins.txt: "**info** is a INI file containing the plugin
    # information. Use the following structure and keep in mind that all
    # keys are case sensitive." and "**name**: The name of the plugin as
    # it'll be displayed to a puddletag user." (with author, version and
    # description described after it). The docs' own example, and
    # MultiStream Tags' info file (real, see MULTISTREAM_INFO), are as
    # given; the other files are synthetic. For the quote and comment
    # cases the docs are silent: puddletag 2.5.0 read quotes and # comments
    # this way, so a plugin written for it keeps its name.
    assert startup_errors(caplog, 'setup') == []
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    assert shown_info(user, page, shown['Name']) == shown
    user.close_preferences(dialog, 'Cancel')


@pytest.mark.parametrize('info, reason', [
    pytest.param(DOCS_INFO.replace('name = Plugin Name', 'name: Plugin Name'), CANT_BE_READ,
                 id='colon-for-equals'),
    pytest.param(DOCS_INFO.replace('version = 1.0', 'version ='), 'lacks version', id='empty-value'),
    pytest.param(DOCS_INFO.replace('name = Plugin Name', 'Name = Plugin Name'), 'lacks name',
                 id='key-in-capitals'),
    pytest.param(DOCS_INFO + 'name = Other Name\n', CANT_BE_READ, id='key-twice'),
    pytest.param(DOCS_INFO.replace('[info]', '[Info]'), 'lacks author, description, name, puddletag_version, version',
                 id='section-in-capitals'),
    pytest.param(DOCS_INFO + '[info]\nname = Other Name\n', CANT_BE_READ, id='section-twice'),
    pytest.param(DOCS_INFO.replace(f'description = {DOCS_DESCRIPTION}',
                                   'description = """Description of what\nthe plugin has/does."""'),
                 CANT_BE_READ, id='triple-quotes-over-two-lines',
                 marks=pytest.mark.xfail(strict=True, reason="configobj reads a value in triple quotes over "
                                                             "several lines")),
])
def test_info_file_puddletag_cannot_use_leaves_the_plugin_out(info, reason, info_plugin, mainwin, user, qtbot,
                                                              caplog):
    # plugins.txt: "keep in mind that all keys are case sensitive", "Your
    # plugin will not be loaded unless all this information is present. A
    # plugin that can't be loaded is left out, and the reason is listed in
    # **Messages** (Help menu)." The docs don't give the message's words;
    # this is what puddletag says. The info files are synthetic.
    [message] = startup_errors(caplog, 'setup')
    if reason is CANT_BE_READ:
        # configobj's and configparser's error texts differ: only the
        # prefix is puddletag's.
        assert message.startswith("Plugin info_plugin not loaded: its info file can't be read (")
    else:
        assert message == f'Plugin info_plugin not loaded: its info file {reason}'
    dialog = user.open_preferences('Plugins')
    assert INFO_PLUGIN not in listed_folders(dialog.stack.currentWidget())
    user.close_preferences(dialog, 'Cancel')
    assert not imported(INFO_PLUGIN)


@pytest.mark.parametrize('spoil', [
    pytest.param(lambda info: os.chmod(info, 0), id='no-read-permission',
                 marks=[pytest.mark.skipif(os.geteuid() == 0, reason='root reads any file'),
                        pytest.mark.xfail(strict=True, reason="puddletag doesn't start when a plugin's info "
                                                              "file can't be opened")]),
    pytest.param(lambda info: info.write_bytes(info.read_bytes().replace(b'Synthetic Author',
                                                                         'Jörg Synthetic'.encode('latin-1'))),
                 id='not-utf-8',
                 marks=pytest.mark.xfail(strict=True, reason="puddletag doesn't start when a plugin's info "
                                                             "file isn't UTF-8")),
])
def test_info_file_puddletag_cannot_open_or_decode_is_logged_and_puddletag_starts(
        spoil, mainwin, user, qtbot, restart, new_process, caplog):
    # plugins.txt: "**info** is an INI file, saved as UTF-8," and "A plugin
    # that can't be loaded is left out, and the reason is listed in
    # **Messages** (Help menu)." The info files are synthetic.
    folder = write_plugin('unreadable_plugin', 'Unreadable Plugin', source_code('Unreadable Source'))
    spoil(folder / 'info')
    write_plugin(SYNTHETIC, 'Synthetic Plugin', source_code('Plugin Source'))
    tick('unreadable_plugin', SYNTHETIC)

    new = start_again(restart, new_process)

    assert 'Plugin Source' in listed_sources()
    assert not imported('unreadable_plugin')
    # Read before Preferences opens: its page logs the message again.
    [message] = startup_errors(caplog, 'call')
    assert message.startswith("Plugin unreadable_plugin not loaded: its info file can't be read (")
    page = type(user)(qtbot, new).open_preferences('Plugins').stack.currentWidget()
    shown = [name for name, _ in listed_plugins(page)]
    assert 'Synthetic Plugin' in shown
    assert 'Unreadable Plugin' not in shown


@pytest.mark.xfail(strict=True, reason="the Plugins page reads a plugin's info as HTML, dropping text in angle "
                                       "brackets")
def test_plugins_page_shows_angle_brackets_and_ampersands_as_written(angle_bracket_plugin, mainwin, user, qtbot):
    # plugins.txt: "**name**: The name of the plugin as it'll be displayed
    # to a puddletag user." and "**author**: Add the names of people
    # responsible for this mofo." The values are synthetic; example.com is
    # reserved for examples.
    dialog = user.open_preferences('Plugins')
    assert shown_info(user, dialog.stack.currentWidget(), 'Rock & Roll Tags') == {
        'Author': 'Synthetic Author <author@example.com>', 'Description': 'Fills in <album> & <artist>',
        'Name': 'Rock & Roll Tags', 'Version': '1.0'}
    user.close_preferences(dialog, 'Cancel')


# Tag sources that can't start.

RAISING_CODE = '''\
class Raising:
    group_by = ['album']
    name = 'Raising Source'

    def __init__(self):
        raise RuntimeError('synthetic constructor failure')


class Good:
    group_by = ['album']
    name = 'Good Source'

    def search(self, album, artists):
        return []


tagsources = [Raising, Good]
'''

NO_DEFAULT_CODE = '''\
from puddlestuff.constants import TEXT


class NoDefault:
    group_by = ['album']
    name = 'No Default Source'

    def __init__(self):
        self.preferences = [['API Key', TEXT]]

    def applyPrefs(self, args):
        self.prefs = args

    def search(self, album, artists):
        return []


tagsources = [NoDefault]
'''


@pytest.fixture
def no_default_plugin(clean_profile):
    """A ticked plugin whose source has a TEXT preference without a
    default, in the user's folder before mainwin builds the window."""
    write_plugin('no_default_plugin', 'No Default Plugin', NO_DEFAULT_CODE)
    tick('no_default_plugin')


def test_tag_source_that_fails_to_start_is_left_out(mainwin, user, qtbot, restart, new_process, caplog):
    # plugins.txt: "A tag source of a plugin that can't be started is left
    # out too, and the reason is shown in the **Tag Sources** window and
    # listed in **Messages**." The plugin is synthetic.
    write_plugin('raising_plugin', 'Raising Plugin', RAISING_CODE)
    tick('raising_plugin')

    start_again(restart, new_process)

    assert 'Good Source' in listed_sources()
    assert 'Raising Source' not in listed_sources()
    assert startup_errors(caplog, 'call') == ["Couldn't load tag source Raising Source"]
    assert tag_sources_window().label.text() == ("Couldn't load tag source Raising Source: "
                                                 "synthetic constructor failure")


def test_preferences_that_fail_to_apply_are_logged(no_default_plugin, mainwin, user, qtbot, caplog):
    # The docs are silent; this is what puddletag does. The plugin is
    # synthetic: a TEXT preference without the default that the example
    # plugin says is required.
    assert 'No Default Source' in listed_sources()
    assert startup_errors(caplog, 'setup') == ["Couldn't apply the preferences of tag source No Default Source"]


# The docs' example tag source.

EXAMPLE = DOCS / 'source' / 'tagsource.tar.gz'


def example_installed(user, qtbot, mainwin, restart, new_process):
    """Installs the docs' example plugin as plugins.txt describes, ticks it
    on the Plugins page and restarts. Returns the new window and the user
    driving it."""
    with tarfile.open(EXAMPLE) as archive:
        archive.extractall(PLUGINDIR, filter='data')
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    click_check_box(user, page, 'Example Tag Source')
    user.close_preferences(dialog)
    new = start_again(restart, new_process)
    user = type(user)(qtbot, new)
    return new, user


def test_example_tag_source_plugin_tags_the_files(mainwin, make_audio, tmp_path, qtbot, user, restart, new_process):
    # plugins.txt: "The Tag Source Example contains a tag source that
    # answers from its own list of albums, with comments on everything a
    # tag source can do. Extract it into the plugins folder, tick **Example
    # Tag Source** on the Plugins page of Edit->Preferences and restart
    # puddletag to try it." The example: "In the Tag Sources window pick
    # Example Source, select files whose album is First Album or Second
    # Album and click Search." tut4.txt's steps: select, Search, pick the
    # album, Write. The files are synthetic.
    music = tmp_path / 'music'
    paths = [make_audio(f'0{n}.mp3', music, album='First Album', artist='Example Artist', title=f'Old {n}')
             for n in (1, 2, 3)]
    new, user = example_installed(user, qtbot, mainwin, restart, new_process)
    new.openDir(str(music), False)
    qtbot.waitUntil(lambda: new._table.model().rowCount() == 3)

    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    pick(user, qtbot, window.sourcelist, 'Example Source')
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_A, Ctrl)
    user.click(window.searchButton)
    qtbot.waitUntil(lambda: window.searchButton.isEnabled() and albums(window) == ['Example Artist - First Album'])
    click_album(user, window, 'First Album')
    album = {'album': 'First Album', 'artist': 'Example Artist', 'year': '2001'}
    expected = [dict(album, title=title, track=track)
                for title, track in (('Opening', '1'), ('Middle', '2'), ('Closing', '3'))]
    qtbot.waitUntil(lambda: previews(new) == expected)

    user.activate()
    user.click(button(window, '&Write'))
    qtbot.waitUntil(lambda: in_file(paths[2]).get('title') == ['Closing'])
    assert [in_file(path) for path in paths] == [{key: [value] for key, value in track.items()} for track in expected]
    assert previews(new) == [{}, {}, {}]


def test_example_source_configure_shows_its_defaults(mainwin, qtbot, user, restart, new_process):
    # The example: "3. The default, which is required" and the controls it
    # defines: a check box "Retrieve the year" ticked, a combo of "As
    # listed" and "Upper case" at the first, a text with '' and a spin box
    # with 99. tut4.txt: "This is done by clicking on the Configuration
    # icon."
    _, user = example_installed(user, qtbot, mainwin, restart, new_process)
    user.click_menu('Tag Sources')
    window = tag_sources_window()
    qtbot.waitUntil(window.isVisible)
    pick(user, qtbot, window.sourcelist, 'Example Source')

    user.click(window._MainWin__preferencesButton)
    dialog = opened(qtbot, SimpleDialog)
    user.activate(dialog)

    check, combo, text, spin = dialog._controls
    assert [check.isChecked(), combo.currentText(), text.text(), spin.value()] == [True, 'As listed', '', 99]
    assert check.text() == 'Retrieve the year'
    user.click(button(dialog, 'Cancel'))


def test_example_archive_is_built_from_its_folder():
    # plugins.txt: "The Tag Source Example" download is the archive; the
    # folder docs/source/tagsource_plugin is its source.
    spec = importlib.util.spec_from_file_location('make_tagsource_example', DOCS / 'make_tagsource_example.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert gzip.decompress(EXAMPLE.read_bytes()) == module.tar_bytes()
    with tarfile.open(EXAMPLE) as archive:
        assert archive.getnames() == ['tagsource_plugin', 'tagsource_plugin/__init__.py', 'tagsource_plugin/info']


@pytest.fixture
def modified_time_plugin(clean_profile, monkeypatch):
    """The Modtime + 2sec plugin ticked before mainwin builds the window.
    Python keeps a module it imported; dropping it makes the test start
    as a new process does."""
    tick('modified_time')
    monkeypatch.delitem(sys.modules, 'puddlestuff.plugins.modified_time', raising=False)


def test_add_two_seconds_to_one_file(modified_time_plugin, mainwin, user, qtbot, make_audio, tmp_path):
    # The plugin's info: "Add a shortcut to the plugins menu that increases
    # the selected files' modified time by two seconds." #619: Ctrl+M
    # "triggered a core dump" with one file selected (`errors = next(f)`
    # raised StopIteration). The file is synthetic.
    path = make_audio('01.mp3', tmp_path / 'music', title='Song')
    os.utime(path, (1_000_000_000, 1_000_000_000))
    mainwin.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)

    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Key.Key_M, Ctrl)

    qtbot.waitUntil(lambda: os.stat(path).st_mtime == 1_000_000_002)


# Starting plugins.

WINDOW_CODE = '''from PyQt6.QtWidgets import QLabel
from puddlestuff.constants import RIGHTDOCK


class Widget(QLabel):
    def __init__(self, parent=None, status=None):
        super().__init__('Synthetic window', parent)
        self.emits = []
        self.receives = []{failure}


dialogs = [('Synthetic Window', Widget, RIGHTDOCK, False)]
'''

TOOLBAR_CODE = '''from PyQt6.QtGui import QAction
from puddlestuff.puddletag import add_shortcuts


def init(parent=None):
    add_shortcuts('&Plugins', [QAction('Synthetic Command', parent)], toolbar=True)
'''


@pytest.fixture
def init_fails(clean_profile):
    write_plugin('init_fails', 'Init Fails',
                 "def init(parent=None):\n    raise RuntimeError('synthetic init failure')\n\n\n"
                 + source_code('Init Fails Source'))
    tick('init_fails')


@pytest.fixture
def window_plugin(clean_profile):
    write_plugin('window_plugin', 'Window Plugin', WINDOW_CODE.format(failure=''))
    tick('window_plugin')


@pytest.fixture
def failing_window_plugin(clean_profile):
    failure = "\n        raise RuntimeError('synthetic window failure')"
    write_plugin('window_plugin', 'Window Plugin', WINDOW_CODE.format(failure=failure))
    tick('window_plugin')


@pytest.fixture
def toolbar_plugin(clean_profile):
    write_plugin('toolbar_plugin', 'Toolbar Plugin', TOOLBAR_CODE)
    tick('toolbar_plugin')


def test_plugin_whose_init_fails_is_logged_and_puddletag_starts(init_fails, mainwin, user, qtbot, caplog):
    # plugins.txt: "A plugin that can't be loaded is left out, and the
    # reason is listed in **Messages** (Help menu)." The docs don't say what a
    # plugin whose init fails gets; as the maintainer decided, the error is
    # logged with its traceback and the rest of the plugin stays. The plugin
    # is synthetic.
    [message] = [m for m in startup_errors(caplog, 'setup') if 'init_fails' in m]
    [record] = [r for r in caplog.get_records('setup') if r.getMessage() == message]

    assert str(record.exc_info[1]) == 'synthetic init failure'
    assert mainwin.isVisible()
    assert 'Init Fails Source' in listed_sources()


def test_plugin_window_is_listed_in_the_windows_menu(window_plugin, mainwin, user, qtbot):
    # The docs are silent: a plugin's window becomes a tool window, listed
    # last in the Windows menu and hidden because its entry says so. The
    # plugin is synthetic.
    [dock] = [d for d in mainwin.findChildren(PuddleDock) if d.objectName() == 'Synthetic Window']

    assert mainwin._winmenu.actions()[-1].text() == 'Synthetic Window'
    assert not dock.isVisible()

    user.click_menu('Synthetic Window')

    assert dock.isVisible()


def test_plugin_window_that_fails_is_logged_and_puddletag_starts(failing_window_plugin, mainwin, user, qtbot,
                                                                 caplog):
    # plugins.txt: "A plugin that can't be loaded is left out, and the
    # reason is listed in **Messages** (Help menu)." The plugin is synthetic: its
    # window raises when built.
    assert "Plugin window Synthetic Window couldn't be added" in startup_errors(caplog, 'setup')
    assert 'Synthetic Window' not in [a.text() for a in mainwin._winmenu.actions()]
    assert mainwin.isVisible()


def test_plugin_command_added_to_the_toolbar(toolbar_plugin, mainwin, user, qtbot):
    # The docs are silent (the plugin API isn't documented): a plugin that
    # adds a command with toolbar=True finds it in its menu and on the
    # toolbar. The plugin is synthetic.
    [toolbar] = mainwin.findChildren(QToolBar)

    assert 'Synthetic Command' in [a.text() for a in toolbar.actions()]
    assert user.action('Synthetic Command') in mainwin._menus['&Plugins'][0].actions()


# A plugin named like one that comes with puddletag.

@pytest.fixture
def bundled_name_plugin(clean_profile):
    write_plugin('dupe_fields', 'Synthetic Dupe', source_code('Synthetic Dupe Source'))


def test_plugin_named_like_a_bundled_one_is_left_out(bundled_name_plugin, mainwin, user, qtbot, caplog):
    # The docs are silent: both would be imported as puddlestuff.plugins.dupe_fields,
    # so the plugin that comes with puddletag wins, and the other is left out with a
    # warning in the log. The plugin is synthetic.
    dialog = user.open_preferences('Plugins')
    page = dialog.stack.currentWidget()
    names = [name for name, ticked in listed_plugins(page)]

    assert 'Highlight duplicate fields' in names
    assert 'Synthetic Dupe' not in names
    assert startup_errors(caplog, 'setup') == [
        "Plugin dupe_fields not loaded: a plugin that comes with puddletag has its folder's name"]
    user.close_preferences(dialog)


# The docs' example function plugin.

FUNCTION_EXAMPLE = DOCS / 'source' / 'functionplugin.tar.gz'


def test_function_example_archive_is_built_from_its_folder():
    # plugins.txt: "The Function plugin example contains a short tutorial on
    # writing scripting functions"; the download is built from the folder
    # docs/source/functionplugin.
    spec = importlib.util.spec_from_file_location('make_functionplugin_example',
                                                  DOCS / 'make_functionplugin_example.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert gzip.decompress(FUNCTION_EXAMPLE.read_bytes()) == module.tar_bytes()
    with tarfile.open(FUNCTION_EXAMPLE) as archive:
        assert archive.getnames() == ['functionplugin', 'functionplugin/__init__.py', 'functionplugin/info']


def test_example_function_is_a_scripting_function(mainwin, make_audio, tmp_path, qtbot, user, restart, new_process):
    # The example's comments: "append_text will now be available as the
    # scripting function '$append'"; it returns the artist plus its text
    # argument. plugins.txt: extract the archive into the plugins folder, tick
    # the plugin on the Plugins page and restart. The file is synthetic.
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='Song')
    with tarfile.open(FUNCTION_EXAMPLE) as archive:
        archive.extractall(PLUGINDIR, filter='data')
    dialog = user.open_preferences('Plugins')
    click_check_box(user, dialog.stack.currentWidget(), 'Example Functions')
    user.close_preferences(dialog)
    new = start_again(restart, new_process)
    user = type(user)(qtbot, new)
    new.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: new._table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))

    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Format value')
    user.activate(function)
    widget = function.stack.currentWidget()
    for line_edit, text in [(widget.tagcombo.lineEdit(), 'genre'),
                            (widget.controls[0].combo.lineEdit(), '$append(_live,One,False)')]:
        user.click(line_edit)
        user.press(Key.Key_A, Ctrl)
        user.type(text)
        assert line_edit.text() == text
    user.click(function.okcancel.okButton)

    qtbot.waitUntil(lambda: in_file(path).get('genre') == ['Artist_live'])


def test_example_function_appends_its_text_as_a_function(mainwin, make_audio, tmp_path, qtbot, user, restart,
                                                         new_process):
    # The example's comments: "Use the PluginFunction class to register your
    # function as a Function"; its function returns tags['artist'] + text.
    # plugins.txt: the example "contains a short tutorial on writing
    # scripting functions and Functions that can be part of an action". The
    # file is synthetic.
    path = make_audio('01.mp3', tmp_path / 'music', artist='Artist', title='Song')
    with tarfile.open(FUNCTION_EXAMPLE) as archive:
        archive.extractall(PLUGINDIR, filter='data')
    dialog = user.open_preferences('Plugins')
    click_check_box(user, dialog.stack.currentWidget(), 'Example Functions')
    user.close_preferences(dialog)
    new = start_again(restart, new_process)
    user = type(user)(qtbot, new)
    new.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: new._table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))

    user.click_menu('&Functions')
    function = opened(qtbot, CreateFunction)
    pick(user, qtbot, function.functions, 'Append text to artist')
    user.activate(function)
    widget = function.stack.currentWidget()
    for line_edit, text in [(widget.tagcombo.lineEdit(), 'genre'),
                            (widget.controls[0].combo.lineEdit(), '_live')]:
        user.click(line_edit)
        user.press(Key.Key_A, Ctrl)
        user.type(text)
        assert line_edit.text() == text
    user.click(function.okcancel.okButton)

    qtbot.waitUntil(lambda: in_file(path).get('genre') == ['Artist_live'])
