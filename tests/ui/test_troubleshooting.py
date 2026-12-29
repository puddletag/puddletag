"""The Troubleshooting page (troubleshooting.txt): where puddletag keeps
its files, a tag source that's missing, and starting again from a clean
profile, run as a user runs puddletag: the launcher in a process of its
own (test_launcher.py's start_full), or the main window. Synthetic files,
settings and libraries."""

import os
import re
import shutil
from pathlib import Path

import pytest

from puddlestuff import constants
from puddlestuff.puddleobjects import PuddleConfig
from puddlestuff.puddlesettings import save_gen_settings
from test_actiondlg import close_window, names, open_actions, write_action
from test_launcher import start_full

pytestmark = [pytest.mark.ui, pytest.mark.usefixtures('clean_profile')]


def without_pyacoustid(tmp_path):
    """The environment with a stand-in for pyacoustid's module that fails
    to import as Python does when pyacoustid isn't installed. Synthetic."""
    folder = tmp_path / 'without_pyacoustid'
    folder.mkdir()
    (folder / 'acoustid.py').write_text("raise ModuleNotFoundError(\"No module named 'acoustid'\", name='acoustid')\n")
    paths = [str(folder)] + ([os.environ['PYTHONPATH']] if os.environ.get('PYTHONPATH') else [])
    return dict(os.environ, PYTHONPATH=os.pathsep.join(paths))


def files_in(folder):
    """Every file under folder, by its path in it, with its bytes."""
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob('*') if path.is_file()}


@pytest.fixture
def renamed_settings():
    """Where a test renames the settings folder (as the page's
    ``puddletag.old``); removed at the end, as clean_profile doesn't."""
    old = Path(constants.CONFIGDIR + '.old')
    yield old
    shutil.rmtree(old, ignore_errors=True)


@pytest.fixture
def own_action(clean_profile):
    """An action of the user's in the data folder, as an earlier session
    leaves it. Name it before mainwin. Synthetic."""
    os.makedirs(constants.ACTIONDIR, exist_ok=True)
    write_action('synthetic.action', 'Synthetic Action', [('titleCase', ['title'], ['Mixed Case', '., !'])])


def test_each_folder_is_puddletag_in_its_xdg_folder(tmp_path):
    # troubleshooting.txt: "When the environment variable ``XDG_CONFIG_HOME``,
    # ``XDG_DATA_HOME`` or ``XDG_STATE_HOME`` is set to a full path, the
    # folder is ``puddletag`` in that path instead", with "the settings, in
    # ``puddletag.conf`` and other files, among them the window's layout
    # (``qt.conf``), the menus and keys (``menus`` and ``shortcuts``), the
    # Mass Tagging profiles (in ``masstagging``)", "the actions (in
    # ``actions``)" and "the log files, one for each time puddletag starts".
    # Synthetic folders.
    env = dict(
        os.environ,
        XDG_CONFIG_HOME=str(tmp_path / 'config'),
        XDG_DATA_HOME=str(tmp_path / 'data'),
        XDG_STATE_HOME=str(tmp_path / 'state'),
    )
    shown, _ = start_full(tmp_path, env=env)
    config = tmp_path / 'config' / 'puddletag'
    for name in ['masstagging', 'menus', 'puddletag.conf', 'qt.conf', 'shortcuts']:
        assert (config / name).exists(), name
    actions = os.listdir(tmp_path / 'data' / 'puddletag' / 'actions')
    assert actions
    assert all(name.endswith('.action') for name in actions)
    [log] = (tmp_path / 'state' / 'puddletag').glob('puddletag-*.log')
    assert re.fullmatch(r'puddletag-\d{8}-\d{6}-\d+\.log', log.name)
    assert ['INFO', f"This session's log is {log}"] in shown['messages']
    for folder in (constants.CONFIGDIR, constants.SAVEDIR, constants.LOGDIR):
        assert os.listdir(folder) == []


def test_start_without_pyacoustid_leaves_acoustid_out_and_says_why(tmp_path):
    # troubleshooting.txt: "The **Tag Sources** window lists AcoustID,
    # Discogs.com, FreeDB and MusicBrainz, then the Mp3tag tag sources and
    # the plugins' tag sources you add. AcoustID needs the Python library
    # pyacoustid: without it, puddletag leaves AcoustID out, and
    # **Messages** opens when puddletag starts, saying ``Tag source AcoustID
    # could not be loaded: No module named 'acoustid'``." The missing
    # library is synthetic.
    shown, result = start_full(tmp_path, env=without_pyacoustid(tmp_path))
    assert shown['tag_sources'] == ['Discogs.com', 'FreeDB', 'iTunes / Apple Music', 'MusicBrainz']
    assert ['WARNING', "Tag source AcoustID could not be loaded: No module named 'acoustid'"] in shown['messages']
    assert shown['messages_open'] is True
    # The terminal shows what the window lists, and the window shows no
    # traceback for a missing module.
    assert 'Traceback' not in result.stderr


def test_settings_folder_renamed_starts_afresh_and_renamed_back_comes_back(make_audio, renamed_settings, tmp_path):
    # troubleshooting.txt: "Close puddletag and rename its settings folder:
    # ``mv ~/.config/puddletag ~/.config/puddletag.old``" and "puddletag then
    # starts with the first start's settings, layout, menus and keys, in a
    # new settings folder." and "To go back to your settings, close
    # puddletag, delete the new folder and give the old one its name back".
    # Synthetic: an earlier session's settings that load the last folder at
    # start, written as that session leaves them, and one file.
    music = tmp_path / 'music'
    path = make_audio('01.mp3', music, title='One')
    save_gen_settings({'&Load last folder at startup': True})
    PuddleConfig().set('main', 'lastfolder', str(music))
    shown, _ = start_full(tmp_path, rows=1)
    assert shown['files'] == [str(path)]

    # The first run's close saved settings: snapshot after the rename.
    os.rename(constants.CONFIGDIR, renamed_settings)
    before = files_in(renamed_settings)
    shown, _ = start_full(tmp_path)
    assert shown['files'] == []
    assert (Path(constants.CONFIGDIR) / 'puddletag.conf').is_file()
    assert files_in(renamed_settings) == before

    shutil.rmtree(constants.CONFIGDIR)
    os.rename(renamed_settings, constants.CONFIGDIR)
    shown, _ = start_full(tmp_path, rows=1)
    assert shown['files'] == [str(path)]


def test_actions_stay_with_a_new_settings_folder(own_action, mainwin, make_audio, tmp_path, qtbot, user):
    # troubleshooting.txt: "Your actions, plugins and translations, in
    # ``~/.local/share/puddletag``, stay; rename that folder too to start
    # without them, and puddletag puts its example actions back." The
    # settings folder is empty, as after the rename. Synthetic action and
    # file.
    make_audio('01.mp3', tmp_path / 'music', title='one')
    mainwin.openDir(str(tmp_path / 'music'), False)
    qtbot.waitUntil(lambda: mainwin._table.model().rowCount() == 1)
    user.activate()
    user.click_cell(user.cell(0, 'title'))
    window = open_actions(user, qtbot)
    assert names(window.listbox) == ['Synthetic Action']
    assert sorted(os.listdir(constants.ACTIONDIR)) == ['synthetic.action']
    close_window(user, qtbot, window)


def test_the_log_file_keeps_full_paths(tmp_path):
    # troubleshooting.txt: "Unlike the report, the file isn't cleaned: it
    # holds the full paths of your files and folders, your home folder's
    # among them, and some of their tags." The file's "This session's log
    # is" line has the sandbox's home folder in it.
    start_full(tmp_path)
    [log] = Path(constants.LOGDIR).glob('puddletag-*.log')
    assert str(Path.home()) in log.read_text(encoding='utf-8')
