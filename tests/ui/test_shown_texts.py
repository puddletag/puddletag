"""The texts puddletag's windows show, with a synthetic translation that
puts each text of the .ts files in brackets: one without brackets never
reached the translators. translate.txt: "Open this file in Qt Linguist
and translate to your heart's content." Synthetic files. Reading the code:
tests/unit/test_untranslated_texts.py.
"""
import errno
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PyQt6.QtCore import QModelIndex, Qt, QTranslator
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QDockWidget, QGroupBox, QLabel, QLineEdit,
                             QPushButton, QTableView, QTabWidget, QTreeView, QWidget)

import puddlestuff
from puddlestuff.helperwin import ExTags
from puddlestuff.musiclib import LibChooseDialog
from test_bundled_plugins import tick
from test_translated_window import SyntheticTranslation

pytestmark = pytest.mark.ui

# tests/unit isn't importable when this file runs alone, so the .ts file is
# read here.
TS = Path(puddlestuff.__file__).parent / 'translations' / 'puddletag_de.ts'
LISTED = {(context.find('name').text, message.find('source').text)
          for context in ET.parse(TS).getroot().iter('context') for message in context.iter('message')}

# What the windows show that isn't puddletag's own text.
DATA = [
    r'[a-z_]+(/[a-z_]+)*:?',  # field names, and the sort orders made of them
    r'\w+: <b>.*', r'<b>\w+</b>: .*',  # a file's fields and their values
    r'\d+ \(.*\)',  # the status bar's count, length and size of the files
    r'Python: .*',  # About's versions
]


class Bracketing(QTranslator):
    """Shows each text of the .ts files in brackets and records every text
    asked for."""

    def __init__(self):
        super().__init__()
        self.asked = set()

    def translate(self, context, source, disambiguation=None, n=-1):
        self.asked.add((context, source))
        return f'⟦{source}⟧' if (context, source) in LISTED else None


def shown(window):
    """The texts the window and its widgets show."""
    for widget in [window, *window.findChildren(QWidget)]:
        texts = [QWidget.windowTitle(widget), widget.toolTip(), widget.statusTip()]
        if isinstance(widget, (QAbstractButton, QLabel)):
            texts.append(widget.text())
        elif isinstance(widget, QGroupBox):
            texts.append(widget.title())
        elif isinstance(widget, QLineEdit):
            texts.append(widget.placeholderText())
        elif isinstance(widget, QTabWidget):
            texts.extend(widget.tabText(i) for i in range(widget.count()))
        elif isinstance(widget, (QTableView, QTreeView)) and widget.model():
            model = widget.model()
            texts.extend(str(model.headerData(i, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) or '')
                         for i in range(model.columnCount(QModelIndex())))
        for action in QWidget.actions(widget):
            texts.append(action.text())
            if action.toolTip() != action.text().replace('&', ''):
                texts.append(action.toolTip())
        yield from texts


def is_qt(context):
    return context.startswith('Q') and context != 'QuodLibet'


def own_text(text, asked):
    """Whether the text is puddletag's own: not bracketed, without words,
    data or a text of Qt's."""
    if '⟦' in text or not re.search(r'[^\W\d_]{2}', text):
        return False
    return not any(re.fullmatch(p, text, re.S) for p in DATA) and text not in {s for c, s in asked if is_qt(c)}


def pattern(source):
    """A regular expression for a listed text, its placeholders open; None
    for a text that is only placeholders."""
    parts = re.split(r'\{\w*\}|%[sdr]|\$\d', source)
    if len(parts) > 1 and not re.search(r'[^\W\d_]{2}', ''.join(parts)):
        return None
    return '.*'.join(map(re.escape, parts))


@pytest.fixture
def bracketed(clean_profile, monkeypatch):
    """The bracketing translator, installed before the windows are built.
    The module globals the language sets are put back at the end."""
    from puddlestuff import constants, puddleobjects
    tick(monkeypatch, 'dupe_fields', 'extended_tags', 'id3_tools', 'modified_time', 'save_tags', 'view_all_fields')
    for name in ('BLANK', 'KEEP', 'NO', 'SYNTAX_ARG_ERROR', 'SYNTAX_ERROR', 'VARIOUS', 'YES'):
        monkeypatch.setattr(constants, name, getattr(constants, name))
    monkeypatch.setattr(puddleobjects, 'imagetypes', puddleobjects.imagetypes)
    translator = Bracketing()
    QApplication.installTranslator(translator)
    constants.trans_strings()
    puddleobjects.trans_imagetypes()
    yield translator
    QApplication.removeTranslator(translator)


@pytest.mark.xfail(strict=True, reason='some windows show texts without translate()')
def test_windows_show_only_texts_translators_get(bracketed, mainwin, make_audio, tmp_path, qtbot):
    from puddlestuff import about, action_shortcuts, bugreport, helperwin, musiclib, tagmodel
    from puddlestuff.actiondlg import ActionWindow, CreateAction, CreateFunction, ShortcutDialog, ShortcutName
    from puddlestuff.mainwin import tagsources
    from puddlestuff.masstag import dialogs as masstag
    from puddlestuff.puddleobjects import PuddleDock
    from puddlestuff.puddlesettings import SettingsDialog
    from puddlestuff.puddletag import status
    texts = set()

    def look(make):
        window = make()
        window.show()
        # Properties' values are the file's own facts.
        values = isinstance(window, tagmodel.Properties)
        texts.update(text for text in shown(window) if not (values and text.startswith('<b>')))
        window.close()
        window.deleteLater()

    music = tmp_path / 'music'
    names = ['01.ape', '02.flac', '03.m4a', '04.mp3', '05.mpc', '06.ogg', '07.opus', '08.wma', '09.wv']
    for name in names:
        make_audio(name, music, album='Album', artist='Artist', title='Title')
    for dock in mainwin.findChildren(QDockWidget):
        dock.setVisible(True)
    mainwin.openDir(str(music), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == len(names))
    table.selectAll()
    qtbot.waitUntil(lambda: len(status['selectedfiles'] or ()) == len(names))
    texts.update(shown(mainwin))
    files = table.model().taginfo

    def preferences():
        window = SettingsDialog(list(PuddleDock._controls.values()), mainwin, status)
        for row in range(window.model.rowCount()):
            window.showOption(row)
        return window

    def functions():
        window = CreateFunction(None, None, mainwin, example=files[0], text='x')
        for i in range(window.functions.count()):
            window.createWindow(i)
        return window

    sources = [source() if isinstance(source, type) else source for source in tagsources.tagsources]
    for make in [
            lambda: ActionWindow(mainwin, example=files[0]),
            lambda: CreateAction(mainwin, example=files[0]),
            lambda: ShortcutDialog(),
            lambda: ShortcutName([]),
            lambda: about.AboutPuddletag(mainwin),
            lambda: action_shortcuts.Editor('⟦', '', [], [], []),
            lambda: action_shortcuts.ShortcutEditor(True),
            lambda: bugreport.ReviewWindow(mainwin, {name: '' for name, label in bugreport.FIELDS}),
            functions,
            lambda: helperwin.AutonumberDialog(mainwin, 1, 2, False),
            lambda: helperwin.EditField(None, mainwin),
            lambda: helperwin.ExTags(mainwin, 0, files),
            lambda: helperwin.ImportTextFile(mainwin, clipboard=True),
            lambda: masstag.MTProfileEdit(sources),
            lambda: masstag.MassTagEdit(sources),
            lambda: masstag.TSProfileEdit(sources),
            lambda: musiclib.LibChooseDialog(mainwin),
            preferences,
            lambda: tagsources.SettingsDialog(mainwin),
            lambda: tagsources.SortOptionEditor(['artist, album'], mainwin),
            *[lambda file=file: tagmodel.Properties(file.info, mainwin) for file in files],
            *[lambda s=s: tagsources.SimpleDialog(s.name, s.preferences, mainwin)
              for s in sources if hasattr(s, 'preferences')],
    ]:
        look(make)
    texts.update(shown(mainwin._messages))

    missing = sorted((context, source) for context, source in bracketed.asked - LISTED
                     # The right-click menu looks its separators up too, and
                     # some texts are translated twice.
                     if not is_qt(context) and source != 'separator' and '⟦' not in source)
    # A module imported before the translator was installed shows its texts
    # without brackets, so a listed one passes here.
    known = re.compile('|'.join(filter(None, (pattern(source) for _, source in LISTED))), re.S)
    raw = sorted(text for text in texts if own_text(text, bracketed.asked) and not known.fullmatch(text))
    assert (missing, raw) == ([], []), \
        ('(asked for and not in the .ts files, shown without translate()). Mark the text with '
         'QT_TRANSLATE_NOOP where it is written, then run `venv/bin/python update_translation.py de`.')


@pytest.fixture
def cover_types(clean_profile, monkeypatch):
    """A translation of one cover type. Name it before mainwin."""
    from puddlestuff import puddleobjects
    monkeypatch.setattr(puddleobjects, 'imagetypes', puddleobjects.imagetypes)
    translator = SyntheticTranslation({('Cover Type', 'Cover (front)'): 'Synthetic front'})
    QApplication.installTranslator(translator)
    puddleobjects.trans_imagetypes()
    yield
    QApplication.removeTranslator(translator)


@pytest.mark.xfail(strict=True, reason="the Extended Tags window's cover Type list is in English in every language")
def test_cover_types_are_translated(cover_types, mainwin, make_audio, tmp_path, qtbot, user):
    # translate.txt: "Open this file in Qt Linguist and translate to your
    # heart's content." The list holds ID3's types by number: 3 is the
    # front cover. The Artwork window's button shows them translated
    # already; the list is the one in Extended Tags' picture.
    make_audio('01.mp3', tmp_path / 'music', title='Title')
    mainwin.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    user.press(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: any(isinstance(w, ExTags) and w.isVisible() for w in QApplication.topLevelWidgets()))
    [window] = [w for w in QApplication.topLevelWidgets() if isinstance(w, ExTags) and w.isVisible()]
    [types] = window.piclabel.findChildren(QComboBox)
    assert types.itemText(3) == 'Synthetic front'


def test_rhythmbox_error_is_translated(mainwin, user, qtbot, tmp_path):
    # menus.txt (Tools): "Import Music Library... Open's a dialog to allow
    # you to import a supported Music Library into puddletag to edit its
    # tags." Synthetic: a database that isn't there, and the translation.
    translator = SyntheticTranslation({('Rhythmbox', '{} does not exist.'): 'Synthetic: no {}'})
    QApplication.installTranslator(translator)
    try:
        user.click_menu('&Import Music Library...')
        qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), LibChooseDialog))
        window = QApplication.activeModalWidget()
        [item] = window.listbox.findItems('Rhythmbox', Qt.MatchFlag.MatchExactly)
        user.click(window.listbox.viewport(), window.listbox.visualItemRect(item).center())
        missing = tmp_path / 'rhythmdb.xml'
        user.activate(window)
        page = window.stack.currentWidget()
        page.dbpath.setFocus()
        page.dbpath.selectAll()
        user.type(str(missing))
        [ok] = [b for b in window.findChildren(QPushButton) if b.text() == 'OK' and b.window() is window]
        user.click(ok)
        qtbot.waitUntil(window.refusal.isVisible)
        assert f'Synthetic: no {missing}' in window.refusal.text()
    finally:
        QApplication.removeTranslator(translator)
        if window := QApplication.activeModalWidget():
            window.close()


@pytest.mark.xfail(strict=True, reason='a database that cannot be read is called invalid instead of giving the reason')
def test_rhythmbox_unreadable_database_gives_the_reason(mainwin, user, qtbot, tmp_path):
    if os.geteuid() == 0:
        pytest.skip('root can read a file of mode 000')
    # menus.txt (Tools): "Import Music Library... Open's a dialog to allow
    # you to import a supported Music Library into puddletag to edit its
    # tags." Synthetic: a database file nobody may read, and the operating
    # system's own text for it.
    database = tmp_path / 'rhythmdb.xml'
    database.write_text('<rhythmdb version="1.9"/>')
    database.chmod(0)
    try:
        user.click_menu('&Import Music Library...')
        qtbot.waitUntil(lambda: isinstance(QApplication.activeModalWidget(), LibChooseDialog))
        window = QApplication.activeModalWidget()
        [item] = window.listbox.findItems('Rhythmbox', Qt.MatchFlag.MatchExactly)
        user.click(window.listbox.viewport(), window.listbox.visualItemRect(item).center())
        user.activate(window)
        page = window.stack.currentWidget()
        page.dbpath.setFocus()
        page.dbpath.selectAll()
        user.type(str(database))
        [ok] = [b for b in window.findChildren(QPushButton) if b.text() == 'OK' and b.window() is window]
        user.click(ok)
        qtbot.waitUntil(window.refusal.isVisible)
        assert os.strerror(errno.EACCES) in window.refusal.text()
    finally:
        database.chmod(0o600)
        if window := QApplication.activeModalWidget():
            window.close()
