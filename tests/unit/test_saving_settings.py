"""Saving the settings files whole (menus.txt): a save that fails, on a
full disk say, leaves the file as it was; a file keeps its permissions,
and a new one gets those the umask gives. A limit on how big a file may
grow stands in for a full disk. Synthetic files."""

import contextlib
import json
import os
import resource
import stat
from pathlib import Path

import pytest

from puddlestuff import audioinfo, constants, genres
from puddlestuff import loadshortcuts as ls
from puddlestuff.findfunc import Function, load_macro_info, save_macro
from puddlestuff.masstag import MassTagProfile
from puddlestuff.masstag.config import load_all_mtps
from puddlestuff.masstag.dialogs import MassTagEdit
from puddlestuff.puddleobjects import PuddleConfig, action_files, settaglist
from puddlestuff.puddlesettings import TagMappings

LIMIT = 4096  # the bytes a file can grow to on the full disk
CANT_SAVE = "Can't save puddletag's settings in {}: {}. Settings you change won't be kept."

# menus.txt, "When something goes wrong": "When puddletag can't save its
# settings, because their folder or a file in it can't be written to, or
# the disk is full, it says so once in **Messages**, naming the folder and
# the reason".


def warned(listed):
    return [text for level, text in listed() if level == 'WARNING']


@contextlib.contextmanager
def disk_full(limit=LIMIT):
    """Inside the block no file can grow past limit bytes, as on a disk
    that fills up during a save: a write past it raises OSError (File too
    large; Python ignores the SIGXFSZ signal). pytest's captured output is
    a file too: print nothing inside the block."""
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


@contextlib.contextmanager
def umask(mask):
    """The process's umask is mask inside the block, as a user's shell
    sets it."""
    old = os.umask(mask)
    try:
        yield
    finally:
        os.umask(old)


def beside(name):
    """The names in the config folder that start with name: the file, and
    any temporary or lock file a save of it left. Other files there (the
    window sizes Qt saves) don't count."""
    return sorted(entry for entry in os.listdir(constants.CONFIGDIR) if entry.startswith(name))


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def on_disk(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


# --- the settings files, the menus and the field list


def test_settings_file_stays_whole_on_a_full_disk(tmp_path, listed):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." Synthetic
    # settings; the new value is too long for the disk.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'k': 0}}))
    before = path.read_bytes()
    config = PuddleConfig(str(path))

    with disk_full():
        config.set('s', 'k', 'x' * (2 * LIMIT))

    assert warned(listed) == [CANT_SAVE.format(tmp_path, 'File too large')]
    assert path.read_bytes() == before
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write in a read-only folder')
def test_settings_folder_that_cant_be_made_gives_the_reason(tmp_path, listed):
    # menus.txt: "When puddletag can't save its settings, because their
    # folder or a file in it can't be written to, or the disk is full, it
    # says so once in **Messages**, naming the folder and the reason".
    # Synthetic.
    locked = tmp_path / 'locked'
    locked.mkdir()
    locked.chmod(0o555)
    try:
        PuddleConfig(str(locked / 'sub' / 'x.conf')).set('s', 'k', 1)
        assert warned(listed) == [CANT_SAVE.format(locked / 'sub', 'Permission denied')]

        config = PuddleConfig(str(locked / 'sub' / 'x.conf'))
        config.data['s'] = {'k': 1}
        with pytest.raises(PermissionError):
            config.save(report=False)
    finally:
        locked.chmod(0o755)


def test_settings_file_named_without_a_folder(tmp_path, monkeypatch, listed):
    # menus.txt: "When puddletag can't save its settings, because their
    # folder or a file in it can't be written to, or the disk is full, it
    # says so once in **Messages**". A settings file named without a folder
    # is saved in the current one, and nothing is said. Synthetic.
    monkeypatch.chdir(tmp_path)

    PuddleConfig('x.conf').set('s', 'k', 1)

    assert on_disk(tmp_path / 'x.conf') == {'s': {'k': 1}}
    assert warned(listed) == []


def test_menus_file_stays_whole_on_a_full_disk(clean_profile, listed):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." The menus text
    # is synthetic, too long for the disk.
    path = Path(ls.menu_path)
    path.write_text('{}', encoding='utf-8')

    with disk_full():
        assert ls.write_file(str(path), json.dumps({'x': 'x' * (2 * LIMIT)})) is False

    assert path.read_text(encoding='utf-8') == '{}'
    assert beside('menus') == ['menus']
    [message] = [m for m in listed.messages() if m.levelname == 'WARNING']
    assert message.details().splitlines()[0] == str(path)


def test_backup_copy_stays_whole_on_a_full_disk(clean_profile):
    # menus.txt: "Your file as it was is kept beside it as ``menus.bak``".
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." Synthetic files;
    # the menus file is too long for the disk.
    path = Path(ls.menu_path)
    path.write_text(json.dumps({'x': 'x' * (2 * LIMIT)}), encoding='utf-8')
    Path(ls.menu_path + '.bak').write_text('{"older": 1}', encoding='utf-8')

    with disk_full():
        assert ls.keep_copy(str(path)) is False

    assert Path(ls.menu_path + '.bak').read_text(encoding='utf-8') == '{"older": 1}'
    assert beside('menus') == ['menus', 'menus.bak']


def test_field_list_stays_whole_on_a_full_disk(clean_profile, listed):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." The field list
    # (usertags) is where Extended Tags and the function editor keep the
    # fields typed into them; the fields are synthetic, too many for the
    # disk.
    path = Path(constants.CONFIGDIR) / 'usertags'
    path.write_text('artist\ntitle')

    with disk_full():
        settaglist([f'field{n:04}' for n in range(1000)])

    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'File too large')]
    assert path.read_text() == 'artist\ntitle'
    assert beside('usertags') == ['usertags']


def test_default_actions_are_never_cut_short_on_a_full_disk(clean_profile, listed):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." A new profile's
    # first start copies the two default actions; under a 512-byte limit
    # the first fits and the second doesn't.
    with disk_full(512):
        files = action_files()

    assert warned(listed) == [CANT_SAVE.format(constants.SAVEDIR, 'File too large')]
    assert files == [str(Path(constants.ACTIONDIR) / 'caseconversion.action')]
    assert sorted(os.listdir(constants.ACTIONDIR)) == ['caseconversion.action']
    assert (Path(constants.ACTIONDIR) / 'caseconversion.action').read_bytes() == (
        Path(constants.DATADIR) / 'caseconversion.action'
    ).read_bytes()


def test_save_keeps_the_files_permissions(tmp_path):
    # The docs are silent: a settings file keeps its permissions when it is
    # saved (a file made private stays private), as the maintainer decided.
    # Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text('{}')
    os.chmod(path, 0o600)

    with umask(0o022):
        PuddleConfig(str(path)).set('s', 'k', 1)

    assert mode(path) == 0o600


NEW_FILES = {
    'genres': lambda path: genres.save_genres(['Rock'], path),
    'menus': lambda path: ls.create_files(),
    'puddletag.conf': lambda path: PuddleConfig(path).set('s', 'k', 1),
}


@pytest.mark.parametrize('name', ['genres', 'menus', 'puddletag.conf'])
def test_new_file_gets_the_permissions_the_umask_gives(clean_profile, name):
    # The docs are silent: a settings file puddletag makes gets the
    # permissions the user's umask gives new files, as the maintainer
    # decided. The umask, 027, is synthetic.
    path = os.path.join(constants.CONFIGDIR, name)

    with umask(0o027):
        NEW_FILES[name](path)

    assert mode(path) == 0o640


# --- actions, genres and mappings


def make_action(name, fields, *args):
    action = Function(name)
    action.setTag(list(fields))
    action.setArgs(list(args))
    return action


def test_action_stays_whole_on_a_full_disk(tmp_path):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." Synthetic
    # actions; the new one, of 60 functions, is too long for the disk.
    path = tmp_path / 'tidy.action'
    title_case = make_action('titleCase', ['title'], 'Mixed Case', '., !')
    save_macro(str(path), 'Tidy', [title_case])
    before = path.read_bytes()

    with disk_full(), pytest.raises(OSError):
        save_macro(str(path), 'Tidier', [title_case] * 60)

    assert path.read_bytes() == before
    assert sorted(os.listdir(tmp_path)) == ['tidy.action']


def test_action_saved_with_fewer_functions_holds_only_those(tmp_path):
    # tut2.txt: "**Actions** are just a bunch of functions run one after
    # the other": an action saved again after one of its functions was
    # removed holds only the functions left. Synthetic action.
    path = str(tmp_path / 'tidy.action')
    title_case = make_action('titleCase', ['title'], 'Mixed Case', '., !')
    underscores = make_action('replace', ['__all'], '_', ' ', False, False)
    save_macro(path, 'Tidy', [title_case, underscores])

    save_macro(path, 'Tidy', [underscores])

    funcs, name = load_macro_info(path)
    assert name == 'Tidy'
    assert [(f.function.__name__, f.tag, f.args) for f in funcs] == [('replace', ['__all'], ['_', ' ', False, False])]


def test_genres_file_stays_whole_on_a_full_disk(tmp_path, listed):
    # preferences.txt: "The list is saved to **~/.config/puddletag/genres**
    # when puddletag quits." menus.txt (saved whole): "a save that fails,
    # on a full disk say, or is cut short by a crash leaves the file as it
    # was." Synthetic genres, too many for the disk.
    path = tmp_path / 'genres'
    path.write_text('Pop\nRock')

    with disk_full():
        genres.save_genres([f'Synthetic Genre {n:04}' for n in range(1000)], str(path))

    assert warned(listed) == [CANT_SAVE.format(tmp_path, 'File too large')]
    assert path.read_text() == 'Pop\nRock'
    assert sorted(os.listdir(tmp_path)) == ['genres']


def test_linked_genres_file_stays_a_link(tmp_path):
    # menus.txt (saved whole): "A file that is a link stays a link, and the
    # file it points to is saved". Synthetic genres in a synthetic dotfiles
    # folder.
    target = tmp_path / 'dotfiles' / 'genres'
    target.parent.mkdir()
    target.write_text('Pop')
    link = tmp_path / 'genres'
    os.symlink(target, link)

    genres.save_genres(['Pop', 'Rock'], str(link))

    assert os.path.islink(link)
    assert target.read_text() == 'Pop\nRock'
    assert sorted(os.listdir(target.parent)) == ['genres']


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only file')
def test_read_only_genres_file_is_left_alone(tmp_path, listed):
    # menus.txt (saved whole): "a file without write permission is left as
    # it is, and the save fails." Synthetic.
    path = tmp_path / 'genres'
    path.write_text('Pop')
    os.chmod(path, 0o444)

    genres.save_genres(['Rock'], str(path))

    assert warned(listed) == [CANT_SAVE.format(tmp_path, 'Permission denied')]
    assert path.read_text() == 'Pop'
    assert sorted(os.listdir(tmp_path)) == ['genres']


def spoil_not_utf8(path):
    path.write_bytes(b'Caf\xe9')


def spoil_unreadable(path):
    path.write_text('Pop')
    path.chmod(0)


@pytest.mark.parametrize(
    'spoil',
    [
        spoil_not_utf8,
        pytest.param(
            spoil_unreadable,
            marks=pytest.mark.skipif(os.geteuid() == 0, reason='root can read a file without permissions'),
        ),
    ],
)
def test_settings_list_it_cant_read_gives_the_defaults(tmp_path, spoil):
    # menus.txt: "One it can't read, cut short by a crash or broken by a hand
    # edit, is renamed with ``.bad-`` and the date and time added to its name
    # (``puddletag.conf.bad-20261129-164500``), so nothing saves over it:
    # puddletag goes on without what the file held, and, once its window is
    # up, names the file and what was wrong in **Messages**." Synthetic.
    genres_file = tmp_path / 'genres'
    mappings_file = tmp_path / 'mappings'
    spoil(genres_file)
    spoil(mappings_file)

    assert genres.load_genres(str(genres_file)) == audioinfo.GENRES
    assert audioinfo.loadmapping(str(mappings_file), {'a': {'b': 'c'}}) == {'a': {'b': 'c'}}

    for path in (genres_file, mappings_file):
        assert not path.exists()
        assert len(list(tmp_path.glob(path.name + '.bad-*'))) == 1


def test_mappings_file_stays_whole_on_a_full_disk(clean_profile, qtbot, monkeypatch, listed):
    # preferences.txt: "The mappings are saved to the **mappings** file in
    # puddletag's configuration folder only when they differ from the
    # built-in ones." menus.txt (saved whole): "a save that fails, on a
    # full disk say, or is cut short by a crash leaves the file as it was."
    # Synthetic mappings: 400 rows, too many for the disk.
    path = Path(constants.CONFIGDIR) / 'mappings'
    path.write_text('ID3,performer,albumartist')
    monkeypatch.setattr(audioinfo, 'mapping', {'ID3': {f'field{n:04}': f'target{n:04}' for n in range(400)}})
    page = TagMappings()
    qtbot.addWidget(page)

    with disk_full():
        page.applySettings()

    assert warned(listed) == [CANT_SAVE.format(constants.CONFIGDIR, 'File too large')]
    assert path.read_text() == 'ID3,performer,albumartist'
    assert beside('mappings') == ['mappings']


# --- Mass Tagging profiles


def profiles_dialog(qtbot):
    """Configure Profiles, whose OK saves the profiles it lists."""
    dialog = MassTagEdit([])
    qtbot.addWidget(dialog)
    return dialog


def test_profile_stays_whole_on_a_full_disk(qtbot, tmp_path):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." A synthetic
    # profile whose new description is too long for the disk.
    dialog = profiles_dialog(qtbot)
    dialog.saveProfiles(str(tmp_path), [MassTagProfile('Alpha')])
    before = (tmp_path / 'Alpha.mtp').read_bytes()
    [profile] = load_all_mtps(str(tmp_path))
    profile.desc = 'x' * (2 * LIMIT)

    with disk_full(), pytest.raises(OSError):
        dialog.saveProfiles(str(tmp_path), [profile])

    assert (tmp_path / 'Alpha.mtp').read_bytes() == before
    assert sorted(os.listdir(tmp_path)) == ['Alpha.mtp', 'order']


def test_renamed_profile_is_kept_when_its_new_file_cannot_be_written(qtbot, tmp_path):
    # tut5.txt: "Nothing is saved until you click **OK**." menus.txt (saved
    # whole): "a save that fails, on a full disk say, or is cut short by a
    # crash leaves the file as it was." The docs are silent on a renamed
    # profile: its old file goes only once the new one is saved, as the
    # maintainer decided. A synthetic profile, renamed, with a description
    # too long for the disk.
    dialog = profiles_dialog(qtbot)
    dialog.saveProfiles(str(tmp_path), [MassTagProfile('Old')])
    before = (tmp_path / 'Old.mtp').read_bytes()
    [profile] = load_all_mtps(str(tmp_path))
    profile.name = 'New'
    profile.desc = 'x' * (2 * LIMIT)

    with disk_full(), pytest.raises(OSError):
        dialog.saveProfiles(str(tmp_path), [profile])

    assert (tmp_path / 'Old.mtp').read_bytes() == before
    assert sorted(os.listdir(tmp_path)) == ['Old.mtp', 'order']


def test_profile_order_stays_whole_on_a_full_disk(qtbot, tmp_path):
    # menus.txt (saved whole): "a save that fails, on a full disk say, or
    # is cut short by a crash leaves the file as it was." Eleven synthetic
    # profiles with 100-character names, moved into the opposite order:
    # each profile's file fits under the 1024-byte limit, the order file
    # doesn't.
    names = [f'{n:02} ' + 'x' * 97 for n in range(11)]
    dialog = profiles_dialog(qtbot)
    dialog.saveProfiles(str(tmp_path), [MassTagProfile(name) for name in names])
    before = (tmp_path / 'order').read_bytes()

    with disk_full(1024), pytest.raises(OSError):
        dialog.saveProfiles(str(tmp_path), load_all_mtps(str(tmp_path))[::-1])

    assert (tmp_path / 'order').read_bytes() == before
    assert sorted(os.listdir(tmp_path)) == sorted([name + '.mtp' for name in names] + ['order'])
