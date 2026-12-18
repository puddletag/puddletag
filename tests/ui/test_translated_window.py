"""puddletag shown in another language. The Russian translation is the
one puddletag ships; the others are synthetic translators standing in
for a .qm file, installed as the launcher installs the chosen language.
translate.txt: "A translation file will be created in
puddlestuff/translations/puddletag_your_locale.ts. Open this file in Qt
Linguist and translate to your heart's content." Synthetic files.
"""
import json
import os
from contextlib import contextmanager
from pathlib import Path

import pytest
from PyQt6.QtCore import QLibraryInfo, Qt, QTranslator
from PyQt6.QtWidgets import QApplication, QCheckBox, QDialogButtonBox, QPushButton

import puddlestuff
from puddlestuff import audioinfo, constants, puddleobjects
from puddlestuff.actiondlg import CreateFunction
from puddlestuff.bugreport import ReviewWindow
from puddlestuff.puddleobjects import ProgressWin, language_locale
from puddlestuff.tagmodel import Properties
from puddlestuff.translations import translate
from test_bundled_plugins import load, tick
from test_functions import opened, pick
from test_windows_menu import windows_menu

pytestmark = pytest.mark.ui


class SyntheticTranslation(QTranslator):
    """A translation that knows only these {(context, source): text}."""

    def __init__(self, texts):
        super().__init__()
        self._texts = texts

    def translate(self, context, source, disambiguation=None, n=-1):
        return self._texts.get((context, source))


def progress_labels(mainwin):
    """The texts of the progress windows the main window has shown."""
    return [win.label.text() for win in mainwin.findChildren(ProgressWin)]


def menu_titles(window):
    return [action.text() for action in window.menuBar().actions() if action.menu()]


def commands(window):
    """The texts of the commands in every menu of the menu bar."""
    return {action.text() for menu in window.menuBar().actions() if menu.menu()
            for action in menu.menu().actions() if not action.isSeparator()}


@pytest.fixture
def russian():
    translator = QTranslator()
    assert translator.load('translations:puddletag_ru_RU.qm')
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def test_russian_loading_text_keeps_its_space(mainwin, russian, make_audio, tmp_path, qtbot, translation):
    # #588: "There must be a space after translated word": the progress
    # window shows the Russian for "Loading " followed by the count.
    for name in ('01.mp3', '02.mp3', '03.mp3'):
        make_audio(name, tmp_path, title='Title')
    mainwin.openDir(str(tmp_path), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 3)
    loading = translation('ru_RU', 'Defaults', 'Loading ')
    assert loading.endswith(' ')
    assert len([text for text in progress_labels(mainwin) if loading in text]) == 1
    assert [audio['title'] for audio in mainwin._table.model().taginfo] == [['Title']] * 3


# plugins.txt: "**Plugins->Dupe highlight**", "**Plugins->Add 2 seconds to
# modified time** (Ctrl+M)" name the commands.
PLUGIN_COMMANDS = {
    '&Convert to UTF-8': 'Synthetic convert to UTF-8',
    '&Update to ID3v2.4': 'Synthetic update to ID3v2.4',
    'Add 2 seconds to modified time': 'Synthetic add 2 seconds',
    'Dupe highlight': 'Synthetic dupe highlight',
    'Export tags': 'Synthetic export tags',
    'Save Extended': 'Synthetic save extended',
    'Show all fields': 'Synthetic show all fields',
}


@pytest.fixture
def plugins_in_another_language(clean_profile, monkeypatch):
    """Every bundled plugin ticked, and a translation of the Plugins menu
    and of their commands installed before the window is built. Name it
    before mainwin in a test's arguments."""
    tick(monkeypatch, 'dupe_fields', 'extended_tags', 'id3_tools', 'modified_time', 'save_tags',
         'view_all_fields')
    texts = {('Menus', source): text for source, text in PLUGIN_COMMANDS.items()}
    texts['Menus', '&Plugins'] = 'Synthetic plugins'
    translator = SyntheticTranslation(texts)
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def test_plugins_menu_title_is_translated(plugins_in_another_language, mainwin):
    # translate.txt: "Open this file in Qt Linguist and translate to your
    # heart's content." Like the menu bar's other titles, the Plugins
    # menu's is translated (synthetic translation).
    assert 'Synthetic plugins' in menu_titles(mainwin)
    assert '&Plugins' not in menu_titles(mainwin)


def test_plugin_commands_are_translated(plugins_in_another_language, mainwin):
    # plugins.txt names the commands under the Plugins menu, e.g.
    # "**Plugins->Dupe highlight**"; like every other menu command, they
    # are translated (synthetic translation).
    assert set(PLUGIN_COMMANDS.values()) <= commands(mainwin)
    assert not set(PLUGIN_COMMANDS) & commands(mainwin)


def test_tag_removal_progress_is_translated(mainwin, user, qtbot, make_audio, tmp_path):
    # menus.txt, Tag Tools: "Deleting 'official' tags can be undone"; the
    # progress window of a removal is shown in the chosen language
    # (synthetic translation).
    paths = [make_audio(f'0{n}.mp3', tmp_path / 'music', title='Title', artist='Artist')
             for n in range(1, 4)]
    load(mainwin, user, qtbot, tmp_path / 'music', 3)
    translator = SyntheticTranslation({('Tag Tools', 'Removing %s tag: '): 'Synthetic removing %s: '})
    QApplication.installTranslator(translator)
    try:
        user.click_menu('Remove All &ID3 Tags')
        qtbot.waitUntil(lambda: all(audioinfo.usertags(audioinfo.Tag(str(p))) == {} for p in paths))
        assert any(text.startswith('Synthetic removing ID3: ') for text in progress_labels(mainwin))
    finally:
        QApplication.removeTranslator(translator)


def test_help_menu_has_an_alt_letter(mainwin, user, qtbot):
    # Every other menu of the menu bar has an Alt letter; Help gets &Help,
    # so Alt+H opens it.
    [help] = [a for a in mainwin.menuBar().actions() if a.menu() and a.text() in ('Help', '&Help')]
    user.activate()
    user.press(Qt.Key.Key_H, Qt.KeyboardModifier.AltModifier)
    try:
        qtbot.waitUntil(help.menu().isVisible)
    finally:
        help.menu().hide()


@pytest.fixture
def windows_menu_in_another_language(clean_profile):
    """Lock Layout added by hand at the end of the Windows menu, and a
    translation of it and of the Filter window's name installed before the
    window is built (synthetic). Name it before mainwin."""
    menus = json.loads((Path(puddlestuff.__file__).parent / 'data' / 'menus').read_text(encoding='utf-8'))
    menus['menu']['&Windows'].append('&Lock Layout')
    with open(os.path.join(constants.CONFIGDIR, 'menus'), 'w', encoding='utf-8') as f:
        json.dump(menus, f)
    translator = SyntheticTranslation({('Dialogs', 'Filter'): 'Synthetic filter',
                                       ('Menus', '&Lock Layout'): 'Synthetic lock layout'})
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def test_commands_in_the_windows_menu_are_translated(windows_menu_in_another_language, mainwin):
    # translate.txt: "Open this file in Qt Linguist and translate to your
    # heart's content." menus.txt (Changing the menus and the toolbar): "In
    # ``menus``, each menu and each toolbar group lists its commands by their
    # names in ``shortcuts``". Like every other menu's commands, a command in
    # the Windows menu is translated, and so are its tool windows' names
    # (synthetic translation).
    texts = [a.text() for a in windows_menu(mainwin).actions() if not a.isSeparator()]
    assert 'Synthetic filter' in texts
    assert 'Synthetic lock layout' in texts
    assert '&Lock Layout' not in texts


@pytest.fixture
def save_in_another_language(clean_profile):
    """A translation of Save installed before the window is built (synthetic). Name it
    before mainwin."""
    translator = SyntheticTranslation({('Menus', '&Save'): 'Synthetic save'})
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def test_toolbar_keeps_its_commands_in_another_language(save_in_another_language, mainwin, user):
    # menus.txt (Changing the menus and the toolbar): "each menu and each toolbar group
    # lists its commands by their names in ``shortcuts``". The toolbar still has its
    # commands when they are shown in another language (synthetic translation).
    assert user.action('Synthetic save') in mainwin.toolbar.actions()


# OK, Cancel and Close, in Qt's own words.

Buttons = QDialogButtonBox.StandardButton


@contextmanager
def shown_in(name, ours=True, qts=True):
    """puddletag shown in this language: its own translation, and over it
    Qt's texts, installed in the launcher's order (the last one installed
    is asked first). Windows opened inside it are translated; the main
    window's menus, built before, stay English."""
    translators = []
    if ours:
        translators.append(QTranslator())
        assert translators[-1].load(f'translations:puddletag_{name}.qm')
    if qts:
        translators.append(QTranslator())
        assert translators[-1].load(language_locale(name), 'qt', '_',
                                    QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
    for translator in translators:
        QApplication.installTranslator(translator)
    # Installing queues a language change that also reaches a window opened
    # right after, and resets its OK and Cancel. Deliver it first: the
    # launcher installs the translators before it opens any window.
    QApplication.processEvents()
    try:
        yield
    finally:
        for translator in translators:
            QApplication.removeTranslator(translator)


def qts_own():
    """What Qt names OK and Cancel in a button box of its own."""
    box = QDialogButtonBox(Buttons.Cancel | Buttons.Ok)
    return box.button(Buttons.Ok).text(), box.button(Buttons.Cancel).text()


def ok_and_cancel(user):
    """What OK and Cancel read in Preferences."""
    window = user.open_preferences(translate('Settings', 'General'))
    texts = window.okbuttons.okButton.text(), window.okbuttons.cancelButton.text()
    user.close_preferences(window, 'Cancel')
    return texts


@pytest.mark.parametrize('name', ['cs', 'de', 'es_ES', 'fr', 'it', 'nl-nl', 'pl_PL', 'pt_BR', 'ru_RU', 'sv',
                                  'zh_TW'])
def test_ok_and_cancel_read_as_qts_own(mainwin, user, name):
    # preferences.txt, Language: "The buttons and dialogs that come from
    # Qt, such as the file dialog's, follow the language puddletag is shown
    # in, where Qt has it." OK and Cancel read as Qt's own buttons do.
    with shown_in(name):
        assert ok_and_cancel(user) == qts_own()


def puddletags_own(name):
    """What puddletag's own translation names OK and Cancel, in English
    where it has none yet, so translating them breaks no test."""
    translator = QTranslator()
    assert translator.load(f'translations:puddletag_{name}.qm')
    return tuple(translator.translate('QPlatformTheme', text) or text for text in ('OK', 'Cancel'))


@pytest.mark.parametrize('name', ['af', 'ru_RU'])
def test_ok_and_cancel_where_qt_has_no_translation(mainwin, user, name):
    # Qt ships no Afrikaans; the Russian here, shown without Qt's files, is
    # synthetic: a system that lacks them. The words are puddletag's own,
    # as in Qt's.
    with shown_in(name, qts=False):
        assert ok_and_cancel(user) == puddletags_own(name)


def test_ok_and_cancel_where_puddletag_has_no_translation(mainwin, user):
    # preferences.txt, Language: "The buttons and dialogs that come from
    # Qt, such as the file dialog's, follow the language puddletag is shown
    # in, where Qt has it." Synthetic: a Japanese system, which the
    # launcher gives Qt's Japanese texts, and no puddletag translation.
    with shown_in('ja', ours=False):
        assert qts_own()[1] == 'キャンセル'
        assert ok_and_cancel(user) == qts_own()


def test_progress_window_cancel_reads_as_qts_own(mainwin, make_audio, tmp_path, qtbot):
    # preferences.txt, Language: "The buttons and dialogs that come from
    # Qt, such as the file dialog's, follow the language puddletag is shown
    # in, where Qt has it." Synthetic files.
    for name in ('01.mp3', '02.mp3', '03.mp3'):
        make_audio(name, tmp_path, title='Title')
    with shown_in('it'):
        mainwin.openDir(str(tmp_path), False)
        qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 3)
        [window] = mainwin.findChildren(ProgressWin)
        assert [b.text() for b in window.findChildren(QPushButton)] == ['Annulla']


def test_report_a_problem_cancel_reads_as_qts_own(mainwin, user, qtbot):
    # preferences.txt, Language: "The buttons and dialogs that come from
    # Qt, such as the file dialog's, follow the language puddletag is shown
    # in, where Qt has it."
    shown = lambda: [w for w in QApplication.topLevelWidgets()
                     if isinstance(w, ReviewWindow) and w.isVisible()]
    with shown_in('it'):
        user.click_menu('&Report a problem')
        qtbot.waitUntil(lambda: len(shown()) == 1)
        [window] = shown()
        texts = [b.text() for b in window.findChildren(QPushButton)]
        window.close()
    assert 'Annulla' in texts
    assert 'Cancella' not in texts


def test_properties_close_reads_as_qts_own(mainwin, user, qtbot, make_audio, tmp_path):
    # preferences.txt, Language: "The buttons and dialogs that come from
    # Qt, such as the file dialog's, follow the language puddletag is shown
    # in, where Qt has it." Synthetic files.
    make_audio('01.mp3', tmp_path / 'music', title='Title')
    load(mainwin, user, qtbot, tmp_path / 'music', 1)
    shown = lambda: [w for w in mainwin.findChildren(Properties) if w.isVisible()]
    with shown_in('it'):
        user.click_menu('&Properties')
        qtbot.waitUntil(lambda: len(shown()) == 1)
        [window] = shown()
        texts = [b.text() for b in window.findChildren(QPushButton)]
        window.close()
    assert texts == ['Chiudi']


class GnomeButtons(QDialogButtonBox):
    """Names OK and Cancel as Qt does on GNOME, with Alt letters."""

    def addButton(self, which):
        button = super().addButton(which)
        button.setText({Buttons.Cancel: '&Cancel', Buttons.Ok: '&OK'}[which])
        return button


def test_ok_and_cancel_take_no_alt_letter_from_the_window(mainwin, user, qtbot, make_audio, tmp_path,
                                                          monkeypatch):
    # On GNOME Qt names its buttons &OK and &Cancel; the Functions window's
    # Match &Case keeps Alt+C, so Alt+C ticks it. Synthetic: a button box
    # that names them so.
    monkeypatch.setattr(puddleobjects, 'QDialogButtonBox', GnomeButtons)
    make_audio('01.mp3', tmp_path / 'music', title='Title')
    load(mainwin, user, qtbot, tmp_path / 'music', 1)
    user.click_menu('&Functions')
    window = opened(qtbot, CreateFunction)
    pick(user, qtbot, window.functions, 'Replace with RegExp')
    user.activate(window)
    [case] = [box for box in window.stack.currentWidget().findChildren(QCheckBox)
              if box.text() == 'Match &Case']
    assert not case.isChecked()
    user.press(Qt.Key.Key_C, Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(case.isChecked)
    user.click(window.okcancel.cancelButton)
