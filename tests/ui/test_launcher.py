"""The puddletag launcher run as a user runs it: the puddletag script with
command-line options, in a process of its own on the test profile (conftest
points HOME and the XDG folders at the test sandbox, and Qt draws
offscreen). The man page (puddletag.1) documents the options. A start that
opens the window goes through a wrapper that ends the event loop once the
window is up and prints what it shows. Synthetic files and settings.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QTranslator

from puddlestuff import constants, loadshortcuts, version_string
from puddlestuff.puddleobjects import PuddleConfig

pytestmark = pytest.mark.ui

ROOT = Path(__file__).parents[2]
LAUNCHER = str(ROOT / 'puddletag')
SETTINGS_CUT_SHORT = '{"main": {"lastfolder": "/x", "maximized": false}, "tags": {"a": 1'

# Check boxes as puddletag 2.5.0 saved them: the numbering wizard's as
# Qt's check states (0 unticked, 2 ticked), the Playlist page's as 0 or
# 1. Synthetic values.
SETTINGS_2_5_0 = {
    'autonumbering': {'count_by_group': 0, 'restart': 2, 'separator': 2, 'start': 3},
    'playlist': {'extinfo': 1, 'filepattern': 'x.m3u', 'reldir': 0, 'windows_separator': 1},
}

# Runs the launcher as __main__ with QApplication.exec replaced: once the
# window is up and holds ROWS rows, it prints what the window shows as one
# JSON line and returns 0 instead of waiting for the user. With WARNINGS
# set, each QMessageBox.warning is printed as one WARNING JSON line and
# answered OK. With FAILING_STEP set, a synthetic upgrade step that raises
# runs first, and the real steps each one number later. With THEN set, its
# code runs once the window holds the rows, before the window closes: a
# user's steps, written with command, click, click_row, button and
# folder_selected.
WRAPPER = """import json, os, runpy, sys, time
sys.path.insert(0, {root!r})
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QSplashScreen, QWidget

# Qt's splash screen waits up to a second to be on the screen, and
# offscreen it never is.
QSplashScreen.event = lambda self, event: QWidget.event(self, event)


def shown(self=None):
    from puddlestuff import messages
    from puddlestuff.puddletag import status
    model = status['model']
    end = time.monotonic() + 20
    while model.rowCount() < int(os.environ['ROWS']) and time.monotonic() < end:
        QApplication.processEvents()
    font = model.data(model.index(0, 0), Qt.ItemDataRole.FontRole) if model.rowCount() else None
    print('SHOWN ' + json.dumps({{
        'app_font': QApplication.font().pointSize(),
        'direction': QApplication.layoutDirection().name,
        'file_menu': QApplication.translate('Menus', '&File'),
        'files': [audio.filepath for audio in model.taginfo],
        'language_lines': [m.text() for m in messages.session.messages() if m.english.startswith('Language: ')],
        'messages':[[m.levelname, m.text()] for m in messages.session.messages()],
        'messages_open': any(type(w).__name__ == 'MessagesWindow' and w.isVisible()
                             for w in QApplication.topLevelWidgets()),
        'table_font': font.pointSize() if font else None,
        'tag_sources': [source.name for source in status['initialized_tagsources']],
        'title': status['mainwin'].windowTitle(),
        'translators': [os.path.basename(t.filePath()) for t in sys.modules['__main__'].translators],
    }}))
    if os.environ.get('THEN'):
        exec(os.environ['THEN'], dict(globals(), status=status))
    status['mainwin'].close()
    return 0


def command(name):
    # Runs the main window's command with this name, as its menu item does.
    from PyQt6.QtGui import QAction
    from puddlestuff.puddletag import status
    [action] = [a for a in status['mainwin'].findChildren(QAction) if a.text() == name and not a.menu()]
    action.trigger()


def click(widget, pos=None):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtTest import QTest
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos or QPoint())


def click_row(row):
    from puddlestuff.puddletag import status
    table = status['mainwin']._table
    click(table.viewport(), table.visualRect(table.model().index(row, 0)).center())


def button(widget, text):
    from PyQt6.QtWidgets import QPushButton
    [found] = [b for b in widget.findChildren(QPushButton) if b.text() == text]
    return found


def folder_selected():
    # Returns once the Filesystem dock has selected the folder just loaded:
    # it's greyed out until then.
    from puddlestuff.mainwin.dirview import DirView
    from puddlestuff.puddletag import status
    [dock] = status['mainwin'].findChildren(DirView)
    end = time.monotonic() + 20
    while not dock.isEnabled() and time.monotonic() < end:
        QApplication.processEvents()


if os.environ.get('SLOW_THREADS'):
    import puddlestuff.resource
    from puddlestuff.puddleobjects import PuddleThread
    run_thread = PuddleThread.run

    def slow_run(self):
        time.sleep(float(os.environ['SLOW_THREADS']))
        run_thread(self)

    PuddleThread.run = slow_run

if os.environ.get('FAILING_STEP'):
    import puddlestuff.resource
    from puddlestuff import settings_upgrade

    def synthetic_failing_step(settings):
        raise ValueError('synthetic error')

    settings_upgrade.STEPS = [(1, synthetic_failing_step)] + [
        (number + 1, step) for number, step in settings_upgrade.STEPS]

if os.environ.get('WARNINGS'):
    from PyQt6.QtWidgets import QMessageBox

    def warning(parent, title, text, *args, **kwargs):
        print('WARNING ' + json.dumps({{'parent': type(parent).__name__, 'text': text,
                                        'title': title}}), flush=True)
        return QMessageBox.StandardButton.Ok

    QMessageBox.warning = warning

QApplication.exec = shown
sys.argv = [{launcher!r}] + sys.argv[1:]
runpy.run_path({launcher!r}, run_name='__main__')
"""

# Runs the launcher with the start broken: once the error hook is in,
# puddletag.load_plugins raises, so building the window fails. The
# message's text and buttons are printed as one JSON line and CLICK's
# button clicked; after "&Report a problem" the report window, if still
# open 300 ms later, is printed and cancelled.
START_ERROR_WRAPPER = """import json, os, runpy, sys
sys.path.insert(0, {root!r})
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox, QSplashScreen, QWidget
import puddlestuff.errorhook as errorhook

QSplashScreen.event = lambda self, event: QWidget.event(self, event)  # as in WRAPPER
install = errorhook.install


def visible(kind):
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()]


def review():
    from puddlestuff.bugreport import ReviewWindow
    [window] = visible(ReviewWindow)
    print('REVIEW ' + json.dumps({{
        'current': window.field('Current Behavior').toPlainText(),
        'title': window.field('Title').text(),
        'window_title': window.windowTitle()}}), flush=True)
    window.reject()


def message(tries=200):
    boxes = visible(QMessageBox)
    if not boxes:
        if tries:
            QTimer.singleShot(50, lambda: message(tries - 1))
        return
    [box] = boxes
    print('MESSAGE ' + json.dumps({{
        'buttons': sorted(b.text() for b in box.buttons()),
        'details': box.detailedText(),
        'icon': box.icon().name,
        'informative': box.informativeText(),
        'modal': QApplication.activeModalWidget() is box,
        'text': box.text(),
        'title': box.windowTitle()}}), flush=True)
    [button] = [b for b in box.buttons() if b.text() == os.environ['CLICK']]
    button.click()
    if os.environ['CLICK'] == '&Report a problem':
        QTimer.singleShot(300, review)


def install_and_break(app):
    hook = install(app)
    import puddlestuff.puddletag

    def synthetic_error(*args, **kwargs):
        raise ValueError('synthetic error')

    puddlestuff.puddletag.load_plugins = synthetic_error
    QTimer.singleShot(0, message)
    return hook


errorhook.install = install_and_break
sys.argv = [{launcher!r}] + sys.argv[1:]
runpy.run_path({launcher!r}, run_name='__main__')
"""


# A tag source as tagsources.txt's example plugin writes one, that finds
# nothing: it prints each search, after waiting SYNTHETIC_SOURCE_WAIT
# seconds, as a server slow to reply. Synthetic.
SOURCE_PLUGIN = """import os
import time


class Synthetic:
    group_by = ['album', 'artist']
    name = 'Synthetic'

    def search(self, album, artists):
        print('SEARCHED ' + album, flush=True)
        time.sleep(float(os.environ.get('SYNTHETIC_SOURCE_WAIT', '0')))
        return []

    def retrieve(self, info):
        return info, []


tagsources = [Synthetic]
"""

# The steps each test runs in the launched puddletag (WRAPPER's THEN). The
# Filesystem dock's own lookup ends first, so the thread the steps start is
# the one running when the window closes.
MASS_TAGGING_STEPS = """
folder_selected()
click_row(0)
command('Mass Tagging')
window = status['dialogs']['Mass Tagging']
assert window.profile.name == 'Synthetic'
# Holds the run's thread until quitting asks it to stop, however long
# closing takes.
import threading
from puddlestuff.puddleobjects import PuddleThread
run_thread = PuddleThread.run
start_thread = PuddleThread.start

def held_start(self, *args, **kwargs):
    asked = self.asked_to_stop = threading.Event()
    stop = self.stop

    def stop_and_release():
        if stop:
            stop()
        asked.set()

    self.stop = stop_and_release
    start_thread(self, *args, **kwargs)

def held_run(self):
    self.asked_to_stop.wait(10)
    run_thread(self)

PuddleThread.start = held_start
PuddleThread.run = held_run
click(button(window, '&Search'))
"""
SEARCH_STEPS = """
folder_selected()
click_row(0)
command('Tag Sources')
window = status['dialogs']['Tag Sources']
assert window.curSource.name == 'Synthetic'
click(window.searchButton)
"""
STORED_TAGS_STEPS = """
folder_selected()
click_row(0)
command('Stored Tags')
"""


@pytest.fixture(autouse=True)
def fresh_profile(clean_profile):
    """Each run starts on an empty profile."""


def session_log():
    """The text of every log file the launcher runs wrote, by name: one per
    run, as fresh_profile emptied the folder."""
    folder = Path(constants.LOGDIR)
    return '\n'.join(path.read_text(encoding='utf-8') for path in sorted(folder.glob('puddletag-*.log')))


def synthetic_source():
    """The synthetic tag source as an earlier session leaves it: a plugin
    in the user's plugin folder (plugins.txt), ticked on the Plugins page,
    picked in the Tag Sources window, and polled by the Mass Tagging
    profile Synthetic. Synthetic."""
    folder = Path(constants.PLUGINDIR) / 'synthetic_source'
    folder.mkdir(parents=True)
    (folder / 'info').write_text(
        '[info]\nauthor = Synthetic Author\ndescription = A synthetic tag source\n'
        'name = Synthetic Source\npuddletag_version = 2.5.0\nversion = 1.0\n'
    )
    (folder / '__init__.py').write_text(SOURCE_PLUGIN)
    PuddleConfig().set('plugins', 'to_load', ['synthetic_source'])
    PuddleConfig(os.path.join(constants.CONFIGDIR, 'tagsources.conf')).set('tagsources', 'lastsource', 'Synthetic')
    profiles = Path(constants.CONFIGDIR) / 'masstagging'
    profiles.mkdir()
    (profiles / 'Synthetic.mtp').write_text(
        json.dumps({'config0': {'source': 'Synthetic'}, 'info': {'name': 'Synthetic', 'numsources': 1}})
    )


def run(*args, env=None):
    """The launcher with these arguments, run to its end."""
    return subprocess.run([sys.executable, LAUNCHER, *args], capture_output=True, text=True, timeout=60, env=env)


def start_full(tmp_path, *args, rows=0, env=None):
    """Starts puddletag with these arguments and returns (what its window
    shows once it holds rows rows, the finished process): see WRAPPER."""
    wrapper = tmp_path / 'wrapper.py'
    wrapper.write_text(WRAPPER.format(root=str(ROOT), launcher=LAUNCHER))
    env = dict(os.environ if env is None else env, ROWS=str(rows))
    result = subprocess.run([sys.executable, str(wrapper), *args], capture_output=True, text=True, timeout=60, env=env)
    assert result.returncode == 0, result.stderr
    [line] = [line for line in result.stdout.splitlines() if line.startswith('SHOWN ')]
    return json.loads(line[len('SHOWN ') :]), result


def start(tmp_path, *args, rows=0, env=None):
    """Starts puddletag with these arguments and returns (what its window
    shows once it holds rows rows, the launcher's stdout): see WRAPPER."""
    shown, result = start_full(tmp_path, *args, rows=rows, env=env)
    return shown, result.stdout


def start_with_an_error(tmp_path, click):
    """Starts puddletag with building its window broken and clicks this
    button in the error message: (exit code, the message, the report
    window or None)."""
    wrapper = tmp_path / 'start_error.py'
    wrapper.write_text(START_ERROR_WRAPPER.format(root=str(ROOT), launcher=LAUNCHER))
    result = subprocess.run(
        [sys.executable, str(wrapper)], capture_output=True, text=True, timeout=60, env=dict(os.environ, CLICK=click)
    )
    lines = {
        line.split(' ', 1)[0]: json.loads(line.split(' ', 1)[1])
        for line in result.stdout.splitlines()
        if line.startswith(('MESSAGE ', 'REVIEW '))
    }
    return result.returncode, lines.get('MESSAGE'), lines.get('REVIEW')


def locale_env(**variables):
    """The environment with its locale variables replaced by these.
    Synthetic locales."""
    env = {key: value for key, value in os.environ.items() if not key.startswith(('LANG', 'LC_'))}
    return dict(env, **variables)


def window_built():
    """Building the main window writes the shortcuts file into the config
    folder, which fresh_profile emptied."""
    return os.path.exists(loadshortcuts.shortcut_path)


@pytest.mark.parametrize('option', ['--version', '-v'])
def test_version_is_printed_without_a_window(option):
    # puddletag.1: "-v, --version  Show version info and exit." The docs
    # are silent on its form; this is what puddletag prints.
    result = run(option)
    assert result.returncode == 0
    assert result.stdout.startswith(f'puddletag Version: {version_string}')
    assert not window_built()


def test_help_lists_the_options():
    # puddletag.1: "-h, --help  Show help message and exit." and the options
    # --langfile=LANGFILE and --fontsize=FONTSIZE; -d, --debug is no longer
    # listed.
    result = run('--help')
    assert result.returncode == 0
    for option in ('--fontsize=FONTSIZE', '-h, --help', '--langfile=LANGFILE'):
        assert option in result.stdout
    assert '--debug' not in result.stdout
    assert not window_built()


def test_debug_option_is_accepted_and_does_nothing(tmp_path):
    # puddletag.1 no longer lists -d, --debug; puddletag still accepts it,
    # so scripts that pass it keep working.
    shown, result = start_full(tmp_path, '-d')
    assert shown['title'] == 'puddletag'
    assert 'DEBUG' not in result.stderr


def test_paths_given_are_loaded(make_audio, tmp_path):
    # puddletag.1: "path ...  Paths to any files or directories which'll
    # be loaded on startup."
    music = tmp_path / 'music'
    other = tmp_path / 'other'
    paths = [
        make_audio('01.mp3', music, title='One'),
        make_audio('02.mp3', music, title='Two'),
        make_audio('03.mp3', other, title='Three'),
    ]
    shown, _ = start(tmp_path, str(music), str(other / '03.mp3'), rows=3)
    assert sorted(shown['files']) == sorted(str(path) for path in paths)


def test_quitting_while_the_filesystem_dock_selects_the_folder_exits_cleanly(make_audio, tmp_path):
    # The docs are silent: a user who quits while the Filesystem dock is
    # still selecting the folder just loaded should get a clean exit. The
    # slow threads are synthetic (SLOW_THREADS), standing in for a big
    # folder or a slow network mount.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, title='One')
    env = dict(os.environ, SLOW_THREADS='1')
    shown, _ = start(tmp_path, str(music), rows=1, env=env)
    assert shown['files'] == [str(music / '01.mp3')]


def test_quitting_while_the_folder_loads_exits_cleanly(make_audio, tmp_path):
    # menus.txt, File, Exit: "Closes puddletag. A command still running is
    # stopped first. A write or a folder load stops after the file it is on,
    # and puddletag waits for that file however long it takes." The load
    # stops after the files being read, as Cancel stops it, and puddletag
    # closes cleanly. The slow threads are synthetic (SLOW_THREADS), standing
    # in for a big folder: the window closes before the load ends.
    music = tmp_path / 'music'
    make_audio('01.mp3', music, title='One')
    shown, _ = start(tmp_path, str(music), env=dict(os.environ, SLOW_THREADS='1'))
    assert shown['files'] == []


def test_quitting_while_stored_tags_reads_the_file_exits_cleanly(make_audio, tmp_path):
    # menus.txt, Windows, Stored Tags: "Note that the files are reloaded each
    # time the selection changes." and File, Exit: "puddletag waits up to 5
    # seconds for a lookup that hasn't answered, then closes without it." The
    # docs are silent on quitting during the read: puddletag closes cleanly.
    # The slow threads are synthetic (SLOW_THREADS).
    music = tmp_path / 'music'
    make_audio('01.mp3', music, title='One')
    start(tmp_path, str(music), rows=1, env=dict(os.environ, SLOW_THREADS='1', THEN=STORED_TAGS_STEPS))


def test_quitting_while_a_tag_source_searches_exits_cleanly(make_audio, tmp_path):
    # menus.txt, File, Exit: "puddletag waits up to 5 seconds for a lookup
    # that hasn't answered, then closes without it." The docs are silent on
    # quitting during a search: puddletag closes cleanly. The slow threads
    # and the source are synthetic.
    synthetic_source()
    music = tmp_path / 'music'
    make_audio('01.mp3', music, album='Alpha', artist='Band', title='One')
    start(tmp_path, str(music), rows=1, env=dict(os.environ, SLOW_THREADS='1', THEN=SEARCH_STEPS))


def test_quitting_during_mass_tagging_skips_the_rest_and_exits_cleanly(make_audio, tmp_path):
    # tut5.txt: "To end a lookup, click **Stop**: the albums already found
    # stay as previews, and the rest are skipped." menus.txt, File, Exit: "A
    # Mass Tagging run stops as if you clicked **Stop**." Quitting ends the
    # run as Stop does: no source is polled after the window closed. The
    # source is synthetic, and so is holding the run's thread until quitting
    # asks it to stop.
    synthetic_source()
    music = tmp_path / 'music'
    make_audio('01.mp3', music, album='Alpha', artist='Band', title='One')
    _, stdout = start(tmp_path, str(music), rows=1, env=dict(os.environ, THEN=MASS_TAGGING_STEPS))
    assert 'SEARCHED' not in stdout


def test_quitting_while_a_tag_source_doesnt_answer_closes_after_a_wait(make_audio, tmp_path):
    # menus.txt, File, Exit: "puddletag waits up to 5 seconds for a lookup
    # that hasn't answered, then closes without it." puddletag closes cleanly
    # without the answer, and its log says so. Synthetic: the source takes
    # 20 s to answer.
    synthetic_source()
    music = tmp_path / 'music'
    make_audio('01.mp3', music, album='Alpha', artist='Band', title='One')
    start(tmp_path, str(music), rows=1, env=dict(os.environ, SYNTHETIC_SOURCE_WAIT='20', THEN=SEARCH_STEPS))
    assert 'Quit without waiting longer for' in session_log()


def test_missing_path_stops_before_the_window(tmp_path):
    # puddletag.1, EXIT STATUS: "1  A path given doesn't exist". The docs
    # are silent on the message; this is what puddletag does, as the
    # maintainer decided, without building the window first.
    missing = tmp_path / 'missing'
    result = run(str(missing))
    assert result.returncode == 1
    assert result.stderr.endswith(f'ERROR: Directory or file {missing} does not exist.\n')
    assert not window_built()


def test_missing_pyqt6_is_named(tmp_path):
    # The launcher names a library that isn't installed and exits with 1. The
    # docs are silent on the message; this is what puddletag prints. A
    # synthetic PyQt6 module that can't be imported stands in for it.
    (tmp_path / 'PyQt6.py').write_text("raise ImportError('synthetic')\n")
    done = run(env=dict(os.environ, PYTHONPATH=str(tmp_path)))
    assert done.returncode == 1
    assert "The PyQt6 module wasn't found" in done.stdout
    assert done.stderr == ''


def test_fontsize_that_isnt_a_number_is_refused():
    # puddletag.1, EXIT STATUS: "2  An option is unknown, or its value
    # isn't one it takes, such as a --fontsize that isn't a number."
    result = run('--fontsize', 'abc')
    assert result.returncode == 2
    assert '--fontsize' in result.stderr
    assert not window_built()


def test_fontsize_leaves_the_file_view_its_own_size(make_audio, tmp_path):
    # puddletag.1: "--fontsize=FONTSIZE Default font size to use (in points).
    # All UI elements except the file-view will use this font size, once
    # puddletag has saved the file-view's size (after its first start)."
    # Synthetic: 12 is the size an earlier session saved.
    make_audio('01.mp3', tmp_path / 'music', title='One')
    PuddleConfig().set('table', 'fontsize', 12)
    shown, _ = start(tmp_path, '--fontsize', '15', str(tmp_path / 'music'), rows=1)
    assert shown['app_font'] == 15
    assert shown['table_font'] == 12


def test_fontsize_on_a_first_start(make_audio, tmp_path):
    # puddletag.1: "All UI elements except the file-view will use this font
    # size, once puddletag has saved the file-view's size (after its first
    # start)." Before that the file-view takes the size too.
    make_audio('01.mp3', tmp_path / 'music', title='One')
    shown, _ = start(tmp_path, '--fontsize', '15', str(tmp_path / 'music'), rows=1)
    assert shown['app_font'] == 15
    assert shown['table_font'] == 15


@pytest.mark.parametrize('size', ['-inf', 'inf'])
def test_fontsize_that_is_not_a_size_keeps_the_font(make_audio, tmp_path, size):
    # puddletag.1: "--fontsize=FONTSIZE Default font size to use (in
    # points)." The docs are silent on a value that isn't a size: it is
    # handled as any invalid size is, and puddletag starts with its normal
    # font, and says so. Synthetic input.
    make_audio('01.mp3', tmp_path / 'music', title='One')
    normal, _ = start(tmp_path, str(tmp_path / 'music'), rows=1)
    shown, _ = start(tmp_path, '--fontsize', size, str(tmp_path / 'music'), rows=1)
    assert shown['app_font'] == normal['app_font']
    assert ['WARNING', f"The font size {size} can't be used; puddletag keeps its usual font"] in shown['messages']


@pytest.mark.parametrize('size', ['-5', '0'])
def test_fontsize_of_zero_or_less_keeps_the_font(make_audio, tmp_path, size):
    # puddletag.1: "--fontsize=FONTSIZE Default font size to use (in
    # points)." The docs are silent on a size of 0 points or less: it is
    # handled as any invalid size is, the maintainer's decision for the
    # others, and puddletag starts with its normal font, and says so.
    # Synthetic input.
    make_audio('01.mp3', tmp_path / 'music', title='One')
    normal, _ = start(tmp_path, str(tmp_path / 'music'), rows=1)
    shown, _ = start(tmp_path, '--fontsize', size, str(tmp_path / 'music'), rows=1)
    assert shown['app_font'] == normal['app_font']
    assert any(
        level == 'WARNING' and re.fullmatch(r"The font size \S+ can't be used; puddletag keeps its usual font", text)
        for level, text in shown['messages']
    )


def test_region_only_hebrew_keeps_left_to_right(tmp_path):
    # preferences.txt, Language: "<Autodetect> uses your system's language".
    # A language of English with the region set to he_IL laid the window out
    # right to left (#199). Synthetic locale variables, as a desktop's
    # region setting sets them.
    env = locale_env(
        LANG='en_US.UTF-8',
        LC_MEASUREMENT='he_IL.UTF-8',
        LC_MONETARY='he_IL.UTF-8',
        LC_NUMERIC='he_IL.UTF-8',
        LC_PAPER='he_IL.UTF-8',
        LC_TIME='he_IL.UTF-8',
    )
    shown, _ = start(tmp_path, env=env)
    assert shown['direction'] == 'LeftToRight'
    assert shown['file_menu'] == '&File'


def test_autodetect_follows_a_hebrew_system(tmp_path):
    # preferences.txt, Language: "<Autodetect> uses your system's language".
    shown, _ = start(tmp_path, env=locale_env(LC_ALL='he_IL.UTF-8'))
    assert shown['direction'] == 'RightToLeft'
    assert 'qt_he.qm' in shown['translators']


def test_default_language_is_english(tmp_path):
    # preferences.txt, Language: "Default is English".
    PuddleConfig().set('main', 'lang', 'default')
    shown, _ = start(tmp_path, env=locale_env(LC_ALL='he_IL.UTF-8'))
    assert shown['direction'] == 'LeftToRight'
    assert shown['translators'] == []


def test_langfile_translates_puddletag(tmp_path):
    # translate.txt: "Otherwise just run: puddletag --langfile
    # /path/to/your_locale.qm"; puddletag.1: "If valid, this file'll be used
    # to translate puddletag."
    qm = ROOT / 'puddlestuff' / 'translations' / 'puddletag_de.qm'
    shown, _ = start(tmp_path, '--langfile', str(qm))
    assert 'puddletag_de.qm' in shown['translators']
    assert shown['file_menu'] != '&File'


def test_langfile_that_isnt_qm_keeps_the_chosen_language(tmp_path):
    # puddletag.1: "Path to a translation (.qm) file. If valid, this
    # file'll be used to translate puddletag. Otherwise the last translation
    # chosen will be used." Synthetic: French chosen in Preferences.
    PuddleConfig().set('main', 'lang', 'fr')
    bad = tmp_path / 'x.txt'
    bad.write_text('')
    shown, _ = start(tmp_path, '--langfile', str(bad))
    assert ['WARNING', message_in(['puddletag_fr.qm'], CANT_USE, bad)] in shown['messages']
    assert 'puddletag_fr.qm' in shown['translators']


def test_langfile_that_doesnt_load_keeps_the_chosen_language(tmp_path):
    # puddletag.1: "Path to a translation (.qm) file. If valid, this
    # file'll be used to translate puddletag. Otherwise the last translation
    # chosen will be used." Synthetic: French chosen in Preferences.
    PuddleConfig().set('main', 'lang', 'fr')
    missing = tmp_path / 'missing.qm'
    shown, _ = start(tmp_path, '--langfile', str(missing))
    assert ['WARNING', message_in(['puddletag_fr.qm'], CANT_USE, missing)] in shown['messages']
    assert 'puddletag_fr.qm' in shown['translators']


def test_error_that_stops_the_start_is_shown_and_logged(tmp_path):
    # menus.txt, "When something goes wrong": "If puddletag runs into an
    # error it doesn't handle, it shows the error in a message instead of
    # closing, lists it in **Messages** (see above) and writes it to the log.
    # **Show Details...** shows the full traceback; **Report a problem**
    # opens the report above, with the error filled in." Synthetic error: a
    # startup step replaced by one that raises.
    code, shown, review = start_with_an_error(tmp_path, 'Close')
    assert code == 1
    assert shown['title'] == 'puddletag'
    assert shown['text'] == 'ValueError: synthetic error'
    assert shown['icon'] == 'Critical' and shown['modal']
    assert shown['buttons'] == ['&Report a problem', 'Close', 'Show Details...']
    assert shown['details'].startswith('Traceback (most recent call last):')
    assert shown['details'].rstrip().endswith('ValueError: synthetic error')
    assert review is None
    assert 'ValueError: synthetic error' in session_log()


def test_error_that_stops_the_start_says_so(tmp_path):
    # menus.txt, "When something goes wrong": "If the error stops puddletag
    # from starting, it closes once you close the message." Synthetic error:
    # a startup step replaced by one that raises.
    code, shown, review = start_with_an_error(tmp_path, 'Close')
    assert shown['informative'] == "puddletag ran into an error it didn't expect and can't start."


def test_report_a_problem_from_the_start_error_opens_the_report(tmp_path):
    # menus.txt: "**Report a problem** opens the report above, with the
    # error filled in." and "Check and edit the text, then click **Open on
    # GitHub**". Synthetic error: a startup step replaced by one that raises.
    code, shown, review = start_with_an_error(tmp_path, '&Report a problem')
    assert review is not None
    assert review['window_title'] == 'Report a problem'
    assert review['title'] == 'ValueError: synthetic error'
    assert review['current'].startswith('puddletag showed this error:\n\n```\nTraceback (most recent call last):')
    assert code == 1


def test_settings_file_it_cannot_read_is_named_and_logged(tmp_path):
    # menus.txt: "One it can't read, cut short by a crash or broken by a hand
    # edit, is renamed with ``.bad-`` and the date and time added to its name
    # (``puddletag.conf.bad-20261129-164500``), so nothing saves over it:
    # puddletag goes on without what the file held, and, once its window is
    # up, names the file and what was wrong in **Messages**." The docs are silent on the launcher's own first read
    # of the file, before the window and the log exist: it still reaches the
    # message and the log, as the maintainer decided. Synthetic file.
    conf = Path(constants.CONFIGDIR) / 'puddletag.conf'
    conf.write_text(SETTINGS_CUT_SHORT)
    shown, stdout = start(tmp_path)
    [warning] = [text for level, text in shown['messages'] if level == 'WARNING']
    [kept] = [
        name for name in os.listdir(constants.CONFIGDIR) if re.fullmatch(r'puddletag\.conf\.bad-\d{8}-\d{6}', name)
    ]
    kept = str(Path(constants.CONFIGDIR) / kept)

    assert str(conf) in warning
    assert kept in warning
    assert shown['messages_open']
    assert Path(kept).read_text(encoding='utf-8') == SETTINGS_CUT_SHORT
    assert any(str(conf) in line and kept in line for line in session_log().splitlines())


def test_settings_an_older_version_saved_are_converted_at_start(tmp_path):
    # menus.txt: "When a new version of puddletag keeps a setting in
    # ``puddletag.conf`` differently, its first start converts what you
    # saved, once, keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**." Synthetic settings, saved the way 2.5.0
    # saved its check boxes.
    conf = Path(constants.CONFIGDIR) / 'puddletag.conf'
    before = json.dumps(SETTINGS_2_5_0, indent=2)
    conf.write_text(before)

    start(tmp_path)

    settings = json.loads(conf.read_text())
    assert settings['info'] == {'version': 1}
    assert json.dumps(settings['autonumbering'], sort_keys=True) == (
        '{"count_by_group": false, "restart": true, "separator": true, "start": 3}'
    )
    assert json.dumps(settings['playlist'], sort_keys=True) == (
        '{"extinfo": true, "filepattern": "x.m3u", "reldir": false, "windows_separator": true}'
    )
    assert (Path(constants.CONFIGDIR) / 'puddletag.conf.bak').read_text() == before
    assert any(str(conf) in line and 'version 0' in line for line in session_log().splitlines())


def test_upgrade_step_that_fails_is_logged_and_puddletag_starts(tmp_path):
    # menus.txt: "If a conversion fails, puddletag still starts, leaves that
    # setting as it was and says in **Messages** which conversion failed."
    # Synthetic: a step that raises runs before the real ones
    # (FAILING_STEP), on a check box saved as 2.5.0 saved it.
    conf = Path(constants.CONFIGDIR) / 'puddletag.conf'
    conf.write_text(json.dumps({'autonumbering': {'restart': 2}}, indent=2))

    start(tmp_path, env=dict(os.environ, FAILING_STEP='1'))

    log = session_log()
    assert 'synthetic_failing_step' in log
    assert 'ValueError: synthetic error' in log
    settings = json.loads(conf.read_text())
    assert settings['autonumbering']['restart'] is True
    assert settings['info'] == {'version': 2}


def test_start_lists_the_version_and_language(tmp_path):
    # puddletag.1: "Help -> Messages lists this session's messages." A start
    # lists puddletag's version, then the language it uses; information
    # alone doesn't open the window. menus.txt, Help, Messages: "Its first
    # lines in Messages name this session's log file." That line follows
    # the version, and the terminal gets it too.
    shown, result = start_full(tmp_path)
    first, second, third = shown['messages'][:3]
    assert first[0] == 'INFO'
    assert first[1].startswith(f'puddletag {version_string}')
    [path] = Path(constants.LOGDIR).glob('puddletag-*.log')
    assert second == ['INFO', f"This session's log is {path}"]
    assert f"INFO: This session's log is {path}" in result.stderr
    assert third[0] == 'INFO'
    assert third[1].startswith('Language: ')
    assert not shown['messages_open']


def test_terminal_shows_what_the_window_lists(tmp_path):
    # puddletag.1: "Help -> Messages lists this session's messages." The
    # terminal gets the same messages, from information up, so the debug
    # level stays in the log file.
    _, result = start_full(tmp_path)
    assert f'INFO: puddletag {version_string}' in result.stderr
    assert 'DEBUG' not in result.stderr


def test_tag_source_preferences_are_converted_in_the_language_puddletag_starts_in(tmp_path):
    # menus.txt: "When a new version of puddletag keeps a setting in
    # ``puddletag.conf`` differently, its first start converts what you
    # saved, once, keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**." and "``tagsources.conf``, where the Tag
    # Sources window keeps its settings, is converted the same way, its old
    # version kept as ``tagsources.conf.bak``." Which entry wins is the
    # maintainer's decision: the one in the language puddletag starts in.
    # Synthetic: German entries, and English ones from an earlier English
    # session.
    PuddleConfig().set('main', 'lang', 'de')
    conf = Path(constants.CONFIGDIR) / 'tagsources.conf'
    before = json.dumps(
        {
            'MusicBrainz': {
                'Anzahl der zu holenden Bilder:': 1,
                'Cover size to retrieve:': 2,
                'Größe des zu holenden Covers:': 0,
                'Hole das Cover': False,
                'Retrieve Cover': True,
            }
        },
        indent=2,
    )
    conf.write_text(before)

    start(tmp_path)

    settings = json.loads(conf.read_text())
    assert settings['info'] == {'version': 1}
    assert settings['MusicBrainz'] == {
        'Amount of images to retrieve:': 1,
        'Anzahl der zu holenden Bilder:': 1,
        'Cover size to retrieve:': 0,
        'Größe des zu holenden Covers:': 0,
        'Hole das Cover': False,
        'Retrieve Cover': False,
    }
    assert (Path(constants.CONFIGDIR) / 'tagsources.conf.bak').read_text() == before
    # The log is English; the window's messages are German.
    assert any(str(conf) in line and 'version 0' in line for line in session_log().splitlines())


def test_start_without_fpcalc_lists_acoustid_and_says_nothing(tmp_path, no_fpcalc):
    # tagsources.txt's note: "Without it, AcoustID is still listed". The
    # maintainer: nothing about fpcalc is reported at start.
    no_fpcalc.hide()
    shown, result = start_full(tmp_path)
    assert shown['tag_sources'] == ['AcoustID', 'Discogs.com', 'FreeDB', 'iTunes / Apple Music', 'MusicBrainz']
    assert [m for m in shown['messages'] if m[0] != 'INFO'] == []
    assert not shown['messages_open']
    assert 'Traceback' not in result.stderr
    assert 'fpcalc' not in session_log()


# Language: <Autodetect>, the language picked in Preferences, --langfile.

CANT_USE = "Can't use the translation file %s; puddletag uses the language set in Preferences"
TRANSLATIONS = ROOT / 'puddlestuff' / 'translations'


def in_use(shown):
    """The translation files the window uses, by name: puddletag's and the
    ones of Qt's own buttons and dialogs, each once."""
    return sorted({name for name in shown['translators'] if name})


def language_line(shown):
    """The start's Language line in Messages, in the language shown."""
    [text] = shown['language_lines']
    return text


def message_in(files, text, *args):
    """A message as Messages shows it with these translation files in use:
    the translation in puddletag's shipped one, or the English text where
    it has none yet, so translating a message breaks no test."""
    for name in files:
        if name.startswith('puddletag_'):
            translator = QTranslator()
            assert translator.load(str(TRANSLATIONS / name))
            text = translator.translate('Messages', text) or text
    return text % args


def users_translation(name, shipped):
    """A translation copied into the data folder as translate.txt says,
    under this file name: a copy of the shipped file. Synthetic."""
    folder = Path(constants.TRANSDIR)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes((TRANSLATIONS / shipped).read_bytes())


def uses(name):
    """The Language line of a start with this puddletag translation, for
    message_in: its text and the value in it."""
    return 'Language: %s', name


def english(system):
    """The Language line of a start with no puddletag translation, as
    uses."""
    return 'Language: English (no puddletag translation for %s)', system


def system_row(system, files, line):
    """One system's expected translation files and Language line."""
    return pytest.param(system, files, line, id=system)


@pytest.mark.parametrize(
    'system, files, line',
    [
        system_row('af_ZA', ['puddletag_af.qm'], uses('af')),
        system_row('cs_CZ', ['puddletag_cs.qm', 'qt_cs.qm'], uses('cs')),
        system_row('de_AT', ['puddletag_de.qm', 'qt_de.qm'], uses('de')),
        system_row('de_DE', ['puddletag_de.qm', 'qt_de.qm'], uses('de')),
        system_row('en_GB', ['qt_en.qm'], english('en_GB')),
        system_row('en_US', ['qt_en.qm'], english('en_US')),
        system_row('es_ES', ['puddletag_es_ES.qm', 'qt_es.qm'], uses('es_ES')),
        system_row('es_MX', ['puddletag_es_ES.qm', 'qt_es.qm'], uses('es_ES')),
        system_row('fr_FR', ['puddletag_fr.qm', 'qt_fr.qm'], uses('fr')),
        system_row('it_IT', ['puddletag_it.qm', 'qt_it.qm'], uses('it')),
        system_row('nl_BE', ['puddletag_nl-nl.qm', 'qt_nl.qm'], uses('nl-nl')),
        system_row('nl_NL', ['puddletag_nl-nl.qm', 'qt_nl.qm'], uses('nl-nl')),
        system_row('pl_PL', ['puddletag_pl_PL.qm', 'qt_pl.qm'], uses('pl_PL')),
        system_row('pt_BR', ['puddletag_pt_BR.qm', 'qt_pt_BR.qm'], uses('pt_BR')),
        system_row('pt_PT', ['puddletag_pt_BR.qm', 'qt_pt_BR.qm'], uses('pt_BR')),
        system_row('ru_RU', ['puddletag_ru_RU.qm', 'qt_ru.qm'], uses('ru_RU')),
        system_row('sv_SE', ['puddletag_sv.qm', 'qt_sv.qm'], uses('sv')),
        system_row('zh_CN', ['qt_zh_CN.qm'], english('zh_CN')),
        system_row('zh_HK', ['puddletag_zh_TW.qm', 'qt_zh_TW.qm'], uses('zh_TW')),
        system_row('zh_TW', ['puddletag_zh_TW.qm', 'qt_zh_TW.qm'], uses('zh_TW')),
    ],
)
def test_autodetect_uses_the_systems_language(tmp_path, system, files, line):
    # preferences.txt, Language: "<Autodetect> uses your system's language";
    # "puddletag takes the first language in your system's list that it has
    # a translation for, or that language's translation for another country
    # (Mexican Spanish gets the Spanish translation, Hong Kong Chinese the
    # Traditional Chinese one)". Synthetic locales.
    shown, _ = start(tmp_path, env=locale_env(LANG=f'{system}.UTF-8'))
    assert in_use(shown) == files
    assert language_line(shown) == message_in(files, *line)


@pytest.mark.parametrize(
    'env, files, line, direction',
    [
        (
            {'LANG': 'de_DE.UTF-8', 'LANGUAGE': 'es_MX:fr'},
            ['puddletag_es_ES.qm', 'qt_es.qm'],
            uses('es_ES'),
            'LeftToRight',
        ),
        ({'LANG': 'de_DE.UTF-8', 'LANGUAGE': 'en:de'}, ['qt_en.qm'], english('en_US'), 'LeftToRight'),
        ({'LANG': 'he_IL.UTF-8', 'LANGUAGE': 'he:fr'}, ['puddletag_fr.qm', 'qt_fr.qm'], uses('fr'), 'LeftToRight'),
        (
            {'LANG': 'en_US.UTF-8', 'LC_MESSAGES': 'es_MX.UTF-8'},
            ['puddletag_es_ES.qm', 'qt_es.qm'],
            uses('es_ES'),
            'LeftToRight',
        ),
    ],
    ids=['LANGUAGE-es_MX-fr', 'LANGUAGE-en-de', 'LANGUAGE-he-fr', 'LC_MESSAGES-es_MX'],
)
def test_autodetect_takes_the_first_system_language_it_has(tmp_path, env, files, line, direction):
    # preferences.txt, Language: "<Autodetect> uses your system's language":
    # "puddletag takes the first language in your system's list that it has
    # a translation for"; "English before it in the list means English".
    # Synthetic locale variables.
    shown, _ = start(tmp_path, env=locale_env(**env))
    assert in_use(shown) == files
    assert language_line(shown) == message_in(files, *line)
    assert shown['direction'] == direction


@pytest.mark.parametrize(
    'lang, env, files',
    [
        pytest.param('af', {'LANG': 'de_DE.UTF-8'}, ['puddletag_af.qm'], id='af'),
        pytest.param('es_ES', {'LANG': 'de_DE.UTF-8'}, ['puddletag_es_ES.qm', 'qt_es.qm'], id='es_ES'),
        pytest.param('fr', {'LC_ALL': 'he_IL.UTF-8'}, ['puddletag_fr.qm', 'qt_fr.qm'], id='fr'),
        pytest.param('nl-nl', {'LANG': 'de_DE.UTF-8'}, ['puddletag_nl-nl.qm', 'qt_nl.qm'], id='nl-nl'),
    ],
)
def test_language_picked_in_preferences_shows_qts_texts_in_it(tmp_path, lang, env, files):
    # preferences.txt, Language: "Choose the language puddletag is shown
    # in": "The buttons and dialogs that come from Qt, such as the file
    # dialog's, follow the language puddletag is shown in, where Qt has it"
    # (Qt has no Afrikaans). Synthetic: a system in another language.
    PuddleConfig().set('main', 'lang', lang)
    shown, _ = start(tmp_path, env=locale_env(**env))
    assert in_use(shown) == files
    assert shown['direction'] == 'LeftToRight'
    assert language_line(shown) == message_in(files, *uses(lang))


def test_saved_old_afrikaans_name_loads_the_af_translation(tmp_path):
    # preferences.txt, Language: "Choose the language puddletag is shown in
    # ... the others are the translations puddletag found". The Afrikaans
    # file was renamed from afr to af (the maintainer's decision), and a
    # saved afr is read as the file for the same language. Synthetic: a
    # system in another language.
    PuddleConfig().set('main', 'lang', 'afr')
    shown, _ = start(tmp_path, env=locale_env(LANG='de_DE.UTF-8'))
    assert in_use(shown) == ['puddletag_af.qm']
    assert language_line(shown) == message_in(['puddletag_af.qm'], *uses('af'))


@pytest.mark.parametrize(
    'name, shipped, files, line',
    [
        ('de.qm', 'puddletag_de.qm', ['de.qm', 'qt_de.qm'], uses('de')),
        ('puddletag_nl-nl.qm', 'puddletag_nl-nl.qm', ['puddletag_nl-nl.qm', 'qt_nl.qm'], uses('nl-nl')),
    ],
    ids=['named-de', 'named-nl-nl'],
)
def test_langfile_shows_qts_texts_in_its_language(tmp_path, name, shipped, files, line):
    # puddletag.1: "--langfile=LANGFILE Path to a translation (.qm) file. If
    # valid, this file'll be used to translate puddletag."; translate.txt:
    # "puddletag --langfile /path/to/your_locale.qm". Synthetic: a file
    # named without puddletag_, a copy of the shipped German one.
    path = TRANSLATIONS / shipped
    if name != shipped:
        path = tmp_path / name
        path.write_bytes((TRANSLATIONS / shipped).read_bytes())
    shown, _ = start(tmp_path, '--langfile', str(path), env=locale_env(LANG='fr_FR.UTF-8'))
    assert in_use(shown) == files
    assert language_line(shown) == message_in([shipped], *line)


def test_autodetect_finds_a_translation_in_the_data_folder(tmp_path):
    # translate.txt: "Copy the .qm to ~/.local/share/puddletag/translations
    # (you'll need to create the translations dir). Next time you start
    # puddletag you'll have the option to switch to the language in
    # Edit->Preferences."; preferences.txt: "<Autodetect> uses your
    # system's language". Synthetic: Spanish's file as Mexican Spanish.
    users_translation('puddletag_es_MX.qm', 'puddletag_es_ES.qm')
    shown, _ = start(tmp_path, env=locale_env(LANG='es_MX.UTF-8'))
    assert in_use(shown) == ['puddletag_es_MX.qm', 'qt_es.qm']
    assert language_line(shown) == message_in(['puddletag_es_ES.qm'], *uses('es_MX'))


def test_translation_named_after_no_language_is_never_autodetected(tmp_path):
    # preferences.txt, Language: "<Autodetect> uses your system's language
    # ..., and the others are the translations puddletag found": xx names
    # no language, so it is only offered. Synthetic file name and locale
    # (none: Qt says C).
    users_translation('puddletag_xx.qm', 'puddletag_de.qm')
    shown, _ = start(tmp_path, env=locale_env())
    assert in_use(shown) == []
    assert language_line(shown) == message_in([], *english('C'))


def test_translation_copied_to_the_data_folder_replaces_the_shipped_one(tmp_path):
    # translate.txt: "To test your translation, generate a .qm file using
    # File->Release in Qt Linguist. ... Copy the .qm to
    # ~/.local/share/puddletag/translations ... Next time you start puddletag
    # you'll have the option to switch to the language in Edit->Preferences."
    # Synthetic: the shipped French file stands in for a translator's update
    # of the German one.
    users_translation('puddletag_de.qm', 'puddletag_fr.qm')
    PuddleConfig().set('main', 'lang', 'de')
    shown, _ = start(tmp_path, env=locale_env(LANG='de_DE.UTF-8'))
    french = QTranslator()
    assert french.load(str(TRANSLATIONS / 'puddletag_fr.qm'))
    assert shown['file_menu'] == french.translate('Menus', '&File')


def test_copy_left_by_a_write_cut_short_is_named_at_start(tmp_path):
    # preferences.txt, Keep a copy of each file while its tags are written:
    # "If puddletag is stopped in the middle of a write, by a crash or a
    # power cut, the copy stays, and the next time puddletag starts it
    # names the file and its copy in **Messages**". menus.txt, Messages:
    # "The window opens by itself at the end of start-up when there's a
    # notice, a warning or an error among its messages". Synthetic copy and
    # process number.
    folder = Path(constants.BACKUPDIR) / f'{2**22 + 1}-0123abcd'
    folder.mkdir(parents=True)
    (folder / 'path').write_bytes(os.fsencode('/music/01.mp3'))
    (folder / '01.mp3').write_bytes(b'audio')
    shown, _ = start(tmp_path)
    assert [
        'WARNING',
        'puddletag stopped while it was writing /music/01.mp3: '
        f'the file as it was before is kept as {folder / "01.mp3"}',
    ] in shown['messages']
    assert shown['messages_open']


NEXT_START = 'The theme picked in Preferences shows the next time you start puddletag'


def test_theme_the_desktop_ignores_is_said_at_one_start_only(tmp_path):
    # preferences.txt, Theme and Colours: "Where Qt can't change the colours while
    # puddletag runs, they change the next time you start puddletag, and
    # Messages says so." Synthetic: Dark, as picked on another desktop;
    # offscreen, Qt ignores it.
    PuddleConfig().set('colours', 'theme', 'dark')
    shown, _ = start(tmp_path)
    assert [text for level, text in shown['messages'] if level == 'WARNING'] == [NEXT_START]
    assert shown['messages_open']
    shown, _ = start(tmp_path)
    assert [text for level, text in shown['messages'] if level == 'WARNING'] == []


DARK_STEPS = """
palette = QApplication.palette()
print('DARK', palette.window().color().lightness() < palette.windowText().color().lightness())
"""


# Qt knows KDE's desktop and changes its colours when asked; it doesn't know
# COSMIC, where it takes another start. Each start is (dark, warnings).
@pytest.mark.parametrize(
    ('desktop', 'session', 'starts'),
    [
        pytest.param('COSMIC', {}, [(False, [NEXT_START]), (True, [])], id='COSMIC'),
        pytest.param('KDE', {'KDE_FULL_SESSION': 'true', 'KDE_SESSION_VERSION': '6'}, [(True, [])], id='KDE'),
    ],
)
def test_dark_on_a_real_x_server(tmp_path, x_server, desktop, session, starts):
    # preferences.txt, Theme and Colours: "**Light** and **Dark** take Qt's own light or
    # dark colours instead, whatever your desktop's". Synthetic desktop
    # sessions: the variables each sets, on a private X server.
    PuddleConfig().set('colours', 'theme', 'dark')
    unset = ('QT_QPA_PLATFORMTHEME', 'QT_STYLE_OVERRIDE', 'WAYLAND_DISPLAY')
    env = {key: value for key, value in os.environ.items() if key not in unset}
    env.update(
        session,
        DBUS_SESSION_BUS_ADDRESS='disabled:',
        DISPLAY=x_server,
        QT_QPA_PLATFORM='xcb',
        THEN=DARK_STEPS,
        XDG_CURRENT_DESKTOP=desktop,
        XDG_SESSION_TYPE='x11',
    )
    for dark, warnings in starts:
        shown, out = start(tmp_path, env=env)
        assert f'DARK {dark}' in out.splitlines()
        assert [text for level, text in shown['messages'] if level == 'WARNING'] == warnings


DESKTOP_FILE_STEPS = "print('DESKTOP ' + QApplication.desktopFileName(), flush=True)"


def test_window_names_the_installed_desktop_file(tmp_path):
    # Qt's desktopFileName: "This property holds the base name of the desktop
    # entry for this application ... it is needed by the windowing system to
    # retrieve such information without resorting to imprecise heuristics";
    # the metainfo's launchable is puddletag.desktop, the file the package
    # installs.
    env = {key: value for key, value in os.environ.items() if key != 'FLATPAK_ID'}
    env['THEN'] = DESKTOP_FILE_STEPS
    _, out = start(tmp_path, env=env)
    assert 'DESKTOP puddletag' in out.splitlines()


def test_window_names_a_flatpaks_desktop_file(tmp_path):
    # Flatpak's conventions: "Desktop files must be named using the
    # application's ID, followed by the .desktop file extension". Synthetic:
    # FLATPAK_ID as a Flatpak sets it.
    env = dict(os.environ, FLATPAK_ID='net.puddletag.puddletag', THEN=DESKTOP_FILE_STEPS)
    _, out = start(tmp_path, env=env)
    assert 'DESKTOP net.puddletag.puddletag' in out.splitlines()
