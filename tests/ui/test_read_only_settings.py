"""puddletag on settings folders it can't write to (menus.txt, Help, "When
something goes wrong"): a profile left by a puddletag run as another
user, a read-only file system, a full disk. It starts, says once in
Messages that it can't save its settings and why, and goes on. The
profiles are synthetic; folders are made read-only with chmod, which
root ignores."""
import logging
import os
import shutil

import pytest

from puddlestuff import constants, puddleobjects
from puddlestuff import loadshortcuts as ls
from test_launcher import session_log, start

pytestmark = [pytest.mark.skipif(os.geteuid() == 0, reason='root writes to read-only folders'),
              pytest.mark.ui]

CANT_SAVE = "Can't save puddletag's settings in {}: {}. Settings you change won't be kept."


def read_only(folder):
    """Files 444 and folders 555 under folder, as a puddletag run with sudo
    leaves a profile for the user."""
    for dirpath, dirnames, filenames in os.walk(folder, topdown=False):
        for name in filenames:
            os.chmod(os.path.join(dirpath, name), 0o444)
        os.chmod(dirpath, 0o555)


def writable(folder):
    for dirpath, dirnames, filenames in os.walk(folder):
        os.chmod(dirpath, 0o755)
        for name in filenames:
            os.chmod(os.path.join(dirpath, name), 0o644)


@pytest.fixture
def lock(clean_profile, monkeypatch):
    """lock(folder) makes it read-only. Torn down after the window (so its
    close runs on the locked folders), every locked folder is writable
    again for the next test's clean_profile. The menus paths are restored
    too, in case the start pointed them at the shipped copies."""
    monkeypatch.setattr(ls, 'menu_path', ls.menu_path)
    monkeypatch.setattr(ls, 'shortcut_path', ls.shortcut_path)
    locked = []

    def lock_folder(folder):
        read_only(folder)
        locked.append(folder)

    yield lock_folder
    for folder in locked:
        if os.path.exists(folder):
            writable(folder)


@pytest.fixture
def config_locked(lock):
    """An empty, read-only ~/.config/puddletag, before the window starts."""
    lock(constants.CONFIGDIR)


def warned(listed):
    return [text for level, text in listed() if level == 'WARNING']


def not_saved(listed):
    return [text for level, text in listed(logging.DEBUG)
            if level == 'DEBUG' and text.startswith('Settings not saved: ')]


@pytest.fixture
def both_locked(lock):
    """Empty, read-only ~/.config/puddletag and ~/.local/share/puddletag,
    before the window starts."""
    lock(constants.CONFIGDIR)
    lock(constants.SAVEDIR)


@pytest.fixture
def read_only_settings_file(clean_profile):
    """A settings file that can't be written in a folder that can, before
    the window starts."""
    with open(constants.CONFIG, 'w', encoding='utf-8') as f:
        f.write('{"main": {}}')
    os.chmod(constants.CONFIG, 0o444)
    yield
    os.chmod(constants.CONFIG, 0o644)


def test_first_start_in_a_read_only_config_folder(config_locked, mainwin, user, listed):
    # menus.txt, "When something goes wrong": "When puddletag can't save its
    # settings, because their folder or a file in it can't be written to,
    # or the disk is full, it says so once in **Messages**, naming the
    # folder and the reason: when it starts if it can tell then, else at
    # the first save that fails. It goes on without saving them, so the
    # settings you change aren't kept after it closes. If it can't write
    # its menus files either, it uses the menus and keys it comes with."
    # Synthetic: a new profile whose config folder is read-only.
    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING']
    assert message.details().splitlines()[0] == constants.CONFIGDIR
    assert '&File' in [action.text() for action in mainwin.menuBar().actions()]
    assert user.action('&Save') is not None
    assert os.listdir(constants.CONFIGDIR) == []
    assert sorted(os.listdir(constants.ACTIONDIR)) == ['caseconversion.action', 'standard.action']


def test_settings_changed_in_a_read_only_folder_say_nothing_more(config_locked, mainwin, user,
                                                                  qtbot, listed):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages** ... It goes on without saving them, so the settings you
    # change aren't kept after it closes." Synthetic: a General setting
    # changed in a new profile whose config folder is read-only.
    from test_preferences import edit_general
    window = user.open_preferences('General')
    edit_general(user, qtbot, window.stack.currentWidget())
    user.close_preferences(window, 'OK')
    assert mainwin._table.showGrid() is False

    mainwin.close()

    assert len(warned(listed)) == 1
    assert not_saved(listed)


def test_a_used_profile_made_read_only_says_so_at_start(mainwin, restart, lock, listed):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages**, naming the folder and the reason: when it starts if it
    # can tell then". Synthetic: a profile used once, then made read-only
    # as a puddletag run with sudo leaves it.
    lock(constants.CONFIGDIR)

    new = restart()

    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    new.close()
    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    assert [text for text in not_saved(listed)
            if text.startswith(f'Settings not saved: {constants.CONFIGDIR}')]


def test_a_read_only_settings_file_in_a_writable_folder(read_only_settings_file, mainwin, listed):
    # menus.txt, "When something goes wrong": "When puddletag can't save its
    # settings, because their folder or a file in it can't be written to
    # ... it says so once in **Messages**, naming the folder and the
    # reason". Synthetic: puddletag.conf without write permission.
    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING']
    assert message.details().splitlines()[0] == constants.CONFIG
    with open(constants.CONFIG, encoding='utf-8') as f:
        assert f.read() == '{"main": {}}'


def test_first_start_in_read_only_folders(both_locked, mainwin, listed):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages**, naming the folder and the reason". Synthetic: a new
    # profile whose two folders are read-only.
    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied'),
                              CANT_SAVE.format(constants.SAVEDIR, 'Permission denied')]
    assert puddleobjects.action_files() == []

    mainwin.close()


def test_launcher_starts_on_a_read_only_profile(tmp_path, lock):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages**, naming the folder and the reason: when it starts if it
    # can tell then". Synthetic: a profile the launcher made, then made
    # read-only.
    start(tmp_path)
    lock(constants.CONFIGDIR)

    shown, _ = start(tmp_path)

    assert [text for level, text in shown['messages'] if level == 'WARNING'] == [
        CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    assert 'Settings not saved: ' in session_log()


def test_launcher_starts_when_the_config_folder_cant_be_made(tmp_path, lock):
    # menus.txt, "When something goes wrong": "When puddletag can't save its
    # settings, because their folder ... can't be written to ... it says
    # so once in **Messages** ... If it can't write its menus files
    # either, it uses the menus and keys it comes with." Synthetic: a
    # ~/.config where puddletag's folder can't be made.
    shutil.rmtree(constants.CONFIGDIR)
    lock(os.path.dirname(constants.CONFIGDIR))

    shown, _ = start(tmp_path)

    assert [text for level, text in shown['messages'] if level == 'WARNING'] == [
        CANT_SAVE.format(constants.CONFIGDIR, 'Permission denied')]
    assert shown['title'] == 'puddletag'
    assert not os.path.exists(constants.CONFIGDIR)


def test_profiles_that_cant_be_saved_say_nothing_more(config_locked, mainwin, user, qtbot, listed):
    # tut5.txt: "Nothing is saved until you click **OK**." menus.txt, "When
    # something goes wrong": "it says so once in **Messages** ... It goes
    # on without saving them". Synthetic: Configure Profiles' OK in a new
    # profile whose config folder is read-only.
    from test_mass_tagging import ok, open_mass_tagging, open_profiles
    window = open_mass_tagging(user, mainwin, qtbot)
    profiles = open_profiles(user, qtbot, window)

    ok(user, qtbot, profiles)

    assert not profiles.isVisible()
    assert len(warned(listed)) == 1
