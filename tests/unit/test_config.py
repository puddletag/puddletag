"""Reading and saving the configuration files (puddlestuff/puddleobjects.py
PuddleConfig), and the folders they go in: a file puddletag can't read is
kept under a new name instead of being saved over, and a save keeps what
other writers saved meanwhile. Synthetic files."""
import json
import logging
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from puddlestuff import puddleobjects
from puddlestuff.findfunc import load_macro_info
from puddlestuff.masstag.config import mtp_from_file
from puddlestuff.puddleobjects import PuddleConfig

KEPT = re.compile(r'puddletag\.conf\.bad-\d{8}-\d{6}(-\d+)?')
TRUNCATED = b'{"main": {"lastfolder": "/x", "maximized": false}, "tags": {"a": 1'
ROOT = Path(__file__).parents[2]
CANT_SAVE = "Can't save puddletag's settings in {}: {}. Settings you change won't be kept."


def warned(listed):
    return [text for level, text in listed() if level == 'WARNING']

# Two puddletags saving puddletag.conf at once, as two processes. A stops
# just before it renames its new file over puddletag.conf, and goes on once
# B has saved, or is waiting to (inside QLockFile.tryLock). Each waits at
# most 10 seconds for the other, so a deadlock fails the test instead of
# hanging it. A prints what it waited for.
TWO_SAVES = '''import os, sys, time
sys.path.insert(0, {root!r})
import puddlestuff.resource
from PyQt6.QtCore import QLockFile
from puddlestuff.puddleobjects import PuddleConfig

role, path, flags = sys.argv[1:]


def flag(name):
    open(os.path.join(flags, name), 'w').close()


def wait_for(*names):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        for name in names:
            if os.path.exists(os.path.join(flags, name)):
                return name
        time.sleep(0.01)
    return 'timeout'


config = PuddleConfig(path)
if role == 'a':
    rename = os.replace

    def replace(src, dst, *args, **kwargs):
        if (os.path.realpath(dst) == os.path.realpath(path)
                and not os.path.exists(os.path.join(flags, 'a-renaming'))):
            flag('a-renaming')
            print(wait_for('b-saved', 'b-waiting'), flush=True)
        return rename(src, dst, *args, **kwargs)

    os.replace = replace
    wait_for('b-loaded')
    config.set('s', 'a', 1)
else:
    try_lock = QLockFile.tryLock

    def waiting(self, *args):
        flag('b-waiting')
        return try_lock(self, *args)

    QLockFile.tryLock = waiting
    flag('b-loaded')
    wait_for('a-renaming')
    config.set('s', 'b', 1)
    flag('b-saved')
'''.format(root=str(ROOT))

# Holds the lock on the path given until it is killed, as a puddletag in
# the middle of a save does; prints "locked" once it holds it.
HOLD_LOCK = '''import sys, time
from PyQt6.QtCore import QLockFile
lock = QLockFile(sys.argv[1])
print('locked' if lock.tryLock(0) else 'not locked', flush=True)
time.sleep(60)
'''


def kept_copies(folder):
    """The names of the copies of puddletag.conf kept in folder, the
    first one kept first."""
    return sorted(name for name in os.listdir(folder) if KEPT.fullmatch(name))


def on_disk(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def hold_lock(path):
    """A process holding the lock a save of path takes, from now until it
    is killed."""
    holder = subprocess.Popen([sys.executable, '-c', HOLD_LOCK, os.path.realpath(path) + '.lock'],
                              stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline() == 'locked\n'
    return holder


@pytest.fixture(autouse=True)
def damaged(monkeypatch):
    """The damaged files this test made, apart from those of the rest of
    the session."""
    found = []
    monkeypatch.setattr(puddleobjects, 'damaged_configs', found, raising=False)
    return found


def test_failed_save_keeps_the_file(tmp_path):
    # #987: puddletag.conf ends up empty. The value json can't encode is
    # synthetic; so is the key set before it.
    filename = tmp_path / 'puddletag.conf'
    config = PuddleConfig(str(filename))
    config.set('main', 'before', 'kept')

    with pytest.raises(TypeError):
        config.set('main', 'x', object())

    assert json.loads(filename.read_text(encoding='utf-8'))['main']['before'] == 'kept'


def test_damaged_file_is_kept_and_the_next_setting_saved_beside_it(tmp_path):
    # menus.txt: "One it can't read, cut short by a crash or broken by a
    # hand edit, is renamed with ``.bad-`` and the date and time added to
    # its name (``puddletag.conf.bad-20261129-164500``), so nothing saves
    # over it". The cut-off file is synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(TRUNCATED)
    config = PuddleConfig(str(path))

    config.set('main', 'new', 'v')

    [kept] = kept_copies(tmp_path)
    assert (tmp_path / kept).read_bytes() == TRUNCATED
    assert on_disk(path) == {'main': {'new': 'v'}}


@pytest.mark.parametrize('content', [
    b'[1, 2]',
    TRUNCATED,
    '{"main": {"artist": "Café"}}'.encode('latin-1'),
    b'null',
    b'5',
], ids=['list', 'not_json', 'not_utf8', 'null', 'number'])
def test_file_that_cannot_be_read_is_kept(tmp_path, damaged, content):
    # menus.txt: "One it can't read ... is renamed with ``.bad-`` and the
    # date and time added to its name ... puddletag goes on without what
    # the file held". The files are synthetic: a list, a cut-off file,
    # Latin-1 text, null and a number where the settings object should be.
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(content)

    config = PuddleConfig(str(path))

    assert config.sections() == []
    assert not path.exists()
    [kept] = kept_copies(tmp_path)
    assert (tmp_path / kept).read_bytes() == content
    [entry] = damaged
    assert entry.path == str(path)
    assert entry.kept == str(tmp_path / kept)
    assert isinstance(entry.reason, str) and entry.reason


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read a file without read permission')
def test_file_that_cannot_be_opened_is_kept(tmp_path, damaged):
    # menus.txt: "One it can't read ... is renamed with ``.bad-`` and the
    # date and time added to its name". The file without read permission
    # (what `sudo puddletag` leaves) is synthetic. The docs are silent on
    # a file that can't be opened, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    path.write_text('{"main": {"k": "v"}}')
    os.chmod(path, 0)
    config = PuddleConfig(str(path))

    config.set('main', 'new', 'v')

    assert on_disk(path) == {'main': {'new': 'v'}}
    [kept] = kept_copies(tmp_path)
    os.chmod(tmp_path / kept, 0o600)
    assert (tmp_path / kept).read_text() == '{"main": {"k": "v"}}'
    assert len(damaged) == 1


def test_damaged_file_is_logged(tmp_path, caplog):
    # menus.txt: "puddletag goes on without what the file held, and, once
    # its window is up, names the file and what was wrong in **Messages**".
    # The cut-off file is synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(TRUNCATED)

    PuddleConfig(str(path))

    [kept] = kept_copies(tmp_path)
    [record] = [record for record in caplog.records if str(path) in record.getMessage()
                and record.levelname == 'WARNING']
    assert str(tmp_path / kept) in record.getMessage()
    assert record.details.startswith('Error parsing config file:')


@pytest.mark.parametrize('content', [b'', b' \n'], ids=['empty', 'whitespace'])
def test_empty_file_reads_as_no_settings(tmp_path, caplog, damaged, content):
    # menus.txt: "An empty file counts as no settings." The
    # whitespace-only file is synthetic; the docs are silent on it, as the
    # maintainer decided.
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(content)

    config = PuddleConfig(str(path))

    assert config.sections() == []
    assert kept_copies(tmp_path) == []
    assert damaged == []
    assert path.read_bytes() == content
    assert not [record for record in caplog.records
                if record.levelname == 'WARNING' and str(path) in record.getMessage()]


def test_file_with_a_byte_order_mark_is_read(tmp_path):
    # The docs are silent: a file with a UTF-8 byte order mark (an editor
    # adds one) is read, as the maintainer decided. Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(b'\xef\xbb\xbf{"main": {"k": "v"}}')

    config = PuddleConfig(str(path))

    assert config.get('main', 'k', '') == 'v'
    assert kept_copies(tmp_path) == []


def test_file_as_2_5_0_wrote_it_is_read_whole(tmp_path):
    # 2.5.0 saved with json.dumps(settings, indent=2), the form read now.
    # The docs are silent on files from an older version, as the
    # maintainer decided. The settings are synthetic (the en dash checks
    # non-ASCII text).
    settings = {
        'editor': {'patterns': ['%artist% – %title%']},
        'main': {'lastfolder': '/music', 'maximized': False},
        'table': {'fontsize': 12, 'sort_fields': ['artist', 'album']},
    }
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps(settings, indent=2))

    config = PuddleConfig(str(path))

    assert config.get('editor', 'patterns', []) == ['%artist% – %title%']
    assert config.get('main', 'lastfolder', '') == '/music'
    assert config.get('main', 'maximized', True) is False
    assert config.get('table', 'fontsize', 0) == 12
    assert config.get('table', 'sort_fields', []) == ['artist', 'album']
    assert kept_copies(tmp_path) == []
    config.set('main', 'new', 'v')
    expected = json.loads(json.dumps(settings))
    expected['main']['new'] = 'v'
    assert on_disk(path) == expected


def test_section_that_is_not_an_object_reads_as_missing(tmp_path):
    # The docs are silent: a section that isn't an object reads as missing,
    # the rest of the file is kept, and the first setting saved into it
    # replaces it, as the maintainer decided. Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'main': 5, 'tags': {'cover_pattern': 'cover'}}))
    config = PuddleConfig(str(path))

    assert config.get('main', 'k', 'default') == 'default'
    assert config.get('tags', 'cover_pattern', '') == 'cover'
    assert kept_copies(tmp_path) == []
    config.set('main', 'k', 'x')
    assert on_disk(path) == {'main': {'k': 'x'}, 'tags': {'cover_pattern': 'cover'}}


def test_two_objects_keep_each_others_keys(tmp_path):
    # menus.txt: "Saving a setting keeps what another running puddletag
    # saved meanwhile." Two objects on one file stand for two puddletags.
    path = tmp_path / 'puddletag.conf'
    a = PuddleConfig(str(path))
    b = PuddleConfig(str(path))

    a.set('s', 'one', 1)
    b.set('s', 'two', 2)

    assert on_disk(path) == {'s': {'one': 1, 'two': 2}}


def test_value_another_object_saved_meanwhile_is_kept(tmp_path):
    # menus.txt: "Saving a setting keeps what another running puddletag
    # saved meanwhile." Synthetic settings.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'j': 1, 'k': 'old'}}))
    a = PuddleConfig(str(path))
    b = PuddleConfig(str(path))

    b.set('s', 'k', 'new')
    a.set('s', 'j', 2)

    assert on_disk(path) == {'s': {'j': 2, 'k': 'new'}}
    assert a.get('s', 'k', '') == 'new'


def test_section_another_object_removed_stays_removed(tmp_path):
    # menus.txt: "Saving a setting keeps what another running puddletag
    # saved meanwhile." Edit Shortcuts clears the data and assigns the
    # sections it keeps (action_shortcuts.applySettings); the sections are
    # synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'Shortcut0': {'filenames': [], 'name': 'A'},
                                'Shortcut1': {'filenames': [], 'name': 'B'}}))
    a = PuddleConfig(str(path))
    b = PuddleConfig(str(path))

    a.data.clear()
    a.data['Shortcut0'] = {'filenames': [], 'name': 'A'}
    a.save()
    b.set('other', 'k', 1)

    assert on_disk(path) == {'Shortcut0': {'filenames': [], 'name': 'A'}, 'other': {'k': 1}}


def test_change_made_in_the_data_is_saved(tmp_path):
    # The docs are silent: a setting written into the data and then saved
    # reaches the file, as the maintainer decided (the Shortcuts page
    # saves this way). Synthetic.
    path = tmp_path / 'puddletag.conf'
    config = PuddleConfig(str(path))

    config.data['shortcuts']['Cut'] = 'Ctrl+X'
    config.save()

    assert on_disk(path) == {'shortcuts': {'Cut': 'Ctrl+X'}}


def test_one_changed_to_true_is_saved(tmp_path):
    # The docs are silent: a 1 set to True is a change and is saved
    # (2.5.0 saved check boxes as numbers), as the maintainer decided.
    # Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'autonumbering': {'restart': 1}}))
    config = PuddleConfig(str(path))

    config.set('autonumbering', 'restart', True)

    assert on_disk(path)['autonumbering']['restart'] is True


def test_setting_saved_again_unchanged_leaves_the_file(tmp_path):
    # The docs are silent: a save that changes nothing writes nothing, as
    # the maintainer decided. The compact file is synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'main': {'k': 'v'}}))
    before = path.read_bytes()
    config = PuddleConfig(str(path))

    config.set('main', 'k', 'v')

    assert path.read_bytes() == before


def test_file_damaged_after_loading_is_kept_and_saved_whole(tmp_path, damaged):
    # The docs are silent: a file found damaged when a setting is saved is
    # kept aside as at start-up, and the settings the object holds are
    # written whole, as the maintainer decided. Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'k': 1}}))
    config = PuddleConfig(str(path))
    path.write_bytes(b'{"s": {"k"')

    config.set('s', 'j', 2)

    [kept] = kept_copies(tmp_path)
    assert (tmp_path / kept).read_bytes() == b'{"s": {"k"'
    assert on_disk(path) == {'s': {'j': 2, 'k': 1}}
    assert len(damaged) == 1


def test_file_removed_after_loading_gets_only_the_changes(tmp_path):
    # The docs are silent: a file deleted while puddletag runs gets only
    # the settings changed after that, as the maintainer decided.
    # Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'k': 1}}))
    config = PuddleConfig(str(path))
    os.remove(path)

    config.set('s', 'j', 2)

    assert on_disk(path) == {'s': {'j': 2}}


def test_two_damaged_files_in_one_second_get_their_own_names(tmp_path, monkeypatch):
    # menus.txt: "One it can't read ... is renamed with ``.bad-`` and the
    # date and time added to its name". The docs are silent on two in one
    # second: the second gets -2 after it and the first copy is never
    # overwritten, as the maintainer decided. Synthetic.
    monkeypatch.setattr(puddleobjects.time, 'strftime', lambda *args: '20261129-120000')
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(b'[1]')
    PuddleConfig(str(path))
    path.write_bytes(b'[2]')

    PuddleConfig(str(path))

    assert kept_copies(tmp_path) == ['puddletag.conf.bad-20261129-120000',
                                     'puddletag.conf.bad-20261129-120000-2']
    assert (tmp_path / 'puddletag.conf.bad-20261129-120000').read_bytes() == b'[1]'
    assert (tmp_path / 'puddletag.conf.bad-20261129-120000-2').read_bytes() == b'[2]'


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only folder')
def test_damaged_file_in_a_folder_that_cannot_be_written_stays(tmp_path, damaged, listed):
    # The docs are silent: when the folder can't be written the file stays
    # where it is, is listed as not kept, and saves fail and say so, as
    # the maintainer decided. menus.txt, "When something goes wrong":
    # "When puddletag can't save its settings, because their folder or a
    # file in it can't be written to, or the disk is full, it says so once
    # in **Messages**, naming the folder and the reason". Synthetic.
    folder = tmp_path / 'conf'
    folder.mkdir()
    path = folder / 'puddletag.conf'
    path.write_bytes(TRUNCATED)
    os.chmod(folder, 0o500)
    try:
        config = PuddleConfig(str(path))

        assert path.read_bytes() == TRUNCATED
        [entry] = damaged
        assert entry.kept is None
        config.set('main', 'new', 'v')
        assert [text for text in warned(listed) if text.startswith("Can't save ")] == [
            CANT_SAVE.format(folder, 'Permission denied')]
        assert len(damaged) == 1
        assert path.read_bytes() == TRUNCATED
    finally:
        os.chmod(folder, 0o700)


def test_action_and_profile_files_are_kept(tmp_path, damaged):
    # menus.txt: "puddletag keeps its settings, actions and Mass Tagging
    # profiles in files ... One it can't read, cut short by a crash or
    # broken by a hand edit, is renamed with ``.bad-`` and the date and
    # time added to its name". tut5.txt: "A profile whose file puddletag
    # can't read isn't listed: the **Masstagging** window's log names the
    # file instead." Synthetic files.
    action = tmp_path / 'Broken.action'
    profile = tmp_path / 'Broken.mtp'
    action.write_bytes(TRUNCATED)
    profile.write_bytes(TRUNCATED)

    load_macro_info(str(action))
    with pytest.raises(ValueError):
        mtp_from_file(str(profile))

    names = os.listdir(tmp_path)
    assert 'Broken.action' not in names and 'Broken.mtp' not in names
    for original in ('Broken.action', 'Broken.mtp'):
        [kept] = [name for name in names
                  if re.fullmatch(re.escape(original) + r'\.bad-\d{8}-\d{6}', name)]
        assert (tmp_path / kept).read_bytes() == TRUNCATED
    assert sorted(entry.path for entry in damaged) == [str(action), str(profile)]


def test_two_puddletags_saving_at_once_keep_each_others_keys(tmp_path):
    # menus.txt: "Saving a setting keeps what another running puddletag
    # saved meanwhile." Two processes stand for two puddletags; the second
    # saves while the first is between reading the file and renaming its
    # new one over it. Synthetic settings.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'old': 0}}))
    flags = tmp_path / 'flags'
    flags.mkdir()
    runs = {role: subprocess.Popen([sys.executable, '-c', TWO_SAVES, role, str(path), str(flags)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for role in ('a', 'b')}
    try:
        out = {role: run.communicate(timeout=30) for role, run in runs.items()}
    finally:
        for run in runs.values():
            run.kill()

    assert on_disk(path) == {'s': {'a': 1, 'b': 1, 'old': 0}}
    assert [runs['a'].returncode, runs['b'].returncode] == [0, 0], out
    assert out['a'][0].strip() in ('b-saved', 'b-waiting'), out
    assert sorted(os.listdir(tmp_path)) == ['flags', 'puddletag.conf']


def test_lock_left_by_a_puddletag_that_was_killed_holds_no_save_up(tmp_path, caplog):
    # The docs are silent: the lock a puddletag killed during a save leaves
    # beside the file doesn't hold up the next save, as the maintainer
    # decided. Synthetic.
    path = tmp_path / 'puddletag.conf'
    holder = hold_lock(path)
    holder.kill()
    holder.wait()

    PuddleConfig(str(path)).set('s', 'k', 1)

    assert on_disk(path) == {'s': {'k': 1}}
    assert not [record for record in caplog.records
                if record.levelname == 'WARNING' and str(path) in record.getMessage()]


def test_save_waits_a_while_for_another_puddletags_then_saves(tmp_path, caplog, monkeypatch):
    # The docs are silent: a save waits a few seconds at most for another
    # puddletag's save of the same file, then saves anyway and says so in
    # the log, as the maintainer decided. A process holding the lock stands
    # for a puddletag stuck in the middle of a save; the wait is cut to 0.3
    # seconds. Synthetic.
    monkeypatch.setattr(puddleobjects, 'LOCK_WAIT_MS', 300)
    path = tmp_path / 'puddletag.conf'
    holder = hold_lock(path)
    try:
        PuddleConfig(str(path)).set('s', 'k', 1)
    finally:
        holder.kill()
        holder.wait()

    assert on_disk(path) == {'s': {'k': 1}}
    [record] = [record for record in caplog.records
                if record.levelname == 'WARNING' and str(path) in record.getMessage()]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only folder')
def test_save_in_a_folder_that_cannot_be_written_leaves_it_as_it_was(tmp_path, listed):
    # The docs are silent: in a folder puddletag can't write to, a save
    # says so and leaves the folder as it was, the file in it included, as
    # the maintainer decided. menus.txt, "When something goes wrong": "When
    # puddletag can't save its settings, because their folder or a file in
    # it can't be written to, or the disk is full, it says so once in
    # **Messages**, naming the folder and the reason". Synthetic.
    folder = tmp_path / 'conf'
    folder.mkdir()
    path = folder / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'k': 0}}))
    config = PuddleConfig(str(path))
    os.chmod(folder, 0o500)
    try:
        config.set('s', 'k', 1)

        assert warned(listed) == [CANT_SAVE.format(folder, 'Permission denied')]
        assert on_disk(path) == {'s': {'k': 0}}
        assert sorted(os.listdir(folder)) == ['puddletag.conf']
    finally:
        os.chmod(folder, 0o700)


def test_first_save_makes_the_folder(tmp_path):
    # The docs are silent: the first setting saved into a folder that
    # isn't there yet makes the folder, and leaves nothing else in it.
    # Synthetic.
    path = tmp_path / 'new' / 'puddletag.conf'

    PuddleConfig(str(path)).set('s', 'k', 1)

    assert on_disk(path) == {'s': {'k': 1}}
    assert sorted(os.listdir(path.parent)) == ['puddletag.conf']


def test_linked_settings_file_stays_a_link(tmp_path):
    # menus.txt (saved whole): "A file that is a link stays a link, and the
    # file it points to is saved". Synthetic settings in a synthetic
    # dotfiles folder.
    folder = Path(os.path.realpath(tmp_path))
    target = folder / 'dotfiles' / 'puddletag.conf'
    target.parent.mkdir()
    target.write_text(json.dumps({'s': {'old': 0}}))
    link = folder / 'conf' / 'puddletag.conf'
    link.parent.mkdir()
    os.symlink(target, link)

    PuddleConfig(str(link)).set('s', 'k', 1)

    assert os.path.islink(link)
    assert on_disk(target) == {'s': {'k': 1, 'old': 0}}
    assert sorted(os.listdir(link.parent)) == ['puddletag.conf']
    assert sorted(os.listdir(target.parent)) == ['puddletag.conf']


def test_damaged_linked_file_is_kept_beside_the_file_it_points_to(tmp_path, damaged):
    # menus.txt: "One it can't read, cut short by a crash or broken by a
    # hand edit, is renamed with ``.bad-`` and the date and time added to
    # its name (``puddletag.conf.bad-20261129-164500``), so nothing saves
    # over it". menus.txt (saved whole): "A file that is a link stays a
    # link, and the file it points to is saved". The docs are silent on
    # where the copy goes: beside the file the link points to, as the
    # maintainer decided. Synthetic.
    folder = Path(os.path.realpath(tmp_path))
    target = folder / 'dotfiles' / 'puddletag.conf'
    target.parent.mkdir()
    target.write_bytes(TRUNCATED)
    link = folder / 'conf' / 'puddletag.conf'
    link.parent.mkdir()
    os.symlink(target, link)
    config = PuddleConfig(str(link))

    config.set('main', 'new', 'v')

    [kept] = kept_copies(target.parent)
    assert (target.parent / kept).read_bytes() == TRUNCATED
    assert os.path.islink(link)
    assert on_disk(target) == {'main': {'new': 'v'}}
    [entry] = damaged
    assert (entry.path, entry.kept) == (str(link), str(target.parent / kept))


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only file')
def test_read_only_settings_file_is_left_alone(tmp_path, listed):
    # menus.txt (saved whole): "a file without write permission is left as
    # it is, and the save fails." menus.txt, "When something goes wrong":
    # "When puddletag can't save its settings, because their folder or a
    # file in it can't be written to, or the disk is full, it says so once
    # in **Messages**, naming the folder and the reason". Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'s': {'k': 0}}))
    os.chmod(path, 0o444)
    config = PuddleConfig(str(path))

    config.set('s', 'k', 1)

    assert warned(listed) == [CANT_SAVE.format(tmp_path, 'Permission denied')]
    assert on_disk(path) == {'s': {'k': 0}}
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o444
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']


@pytest.mark.parametrize('value', [['x'], None, {'a': 1}, 'big'],
                         ids=['list_of_text', 'null', 'object', 'text'])
def test_number_it_cannot_read_reads_as_the_default(tmp_path, value):
    # The docs are silent: a setting read as a number whose saved value
    # isn't one (a hand edit) reads as its default, as a tag source's
    # preferences already do, as the maintainer decided. Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'table': {'fontsize': value}}))
    config = PuddleConfig(str(path))

    assert config.get('table', 'fontsize', 0, True) == 0
    assert config.get('table', 'fontsize', 7) == 7


def test_list_of_numbers_still_reads_as_numbers(tmp_path):
    # The docs are silent: a list read as numbers (the colours) gives the
    # numbers, as puddletag does now. Synthetic.
    path = tmp_path / 'puddletag.conf'
    path.write_text(json.dumps({'table': {'preview_color': [192, '255', 192]}}))
    config = PuddleConfig(str(path))

    assert config.get('table', 'preview_color', [0, 0, 0], True) == [192, 255, 192]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only folder')
def test_a_second_failure_in_the_same_folder_is_a_debug_line(tmp_path, listed):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages**, naming the folder and the reason". Synthetic.
    folder = tmp_path / 'conf'
    folder.mkdir()
    path = folder / 'puddletag.conf'
    config = PuddleConfig(str(path))
    os.chmod(folder, 0o500)
    try:
        config.set('s', 'k', 1)
        config.set('s', 'k', 2)
    finally:
        os.chmod(folder, 0o700)

    assert warned(listed) == [CANT_SAVE.format(folder, 'Permission denied')]
    assert [(level, text) for level, text in listed(logging.DEBUG)
            if text.startswith('Settings not saved: ')] == [
        ('DEBUG', f'Settings not saved: {path} (Permission denied)')]


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only folder')
def test_a_read_only_file_system_is_named(tmp_path, listed, monkeypatch):
    # menus.txt, "When something goes wrong": "it says so once in
    # **Messages**, naming the folder and the reason". Synthetic: a folder
    # that can't be written, on a file system mounted read-only (the
    # statvfs flags are faked).
    class Stat:
        f_flag = os.ST_RDONLY

    monkeypatch.setattr(puddleobjects.os, 'statvfs', lambda path: Stat)
    folder = tmp_path / 'conf'
    folder.mkdir()
    os.chmod(folder, 0o500)
    try:
        puddleobjects.check_settings_folders([str(folder)])
    finally:
        os.chmod(folder, 0o700)

    assert warned(listed) == [CANT_SAVE.format(folder, 'Read-only file system')]


@pytest.mark.xfail(strict=True, reason='An empty or relative XDG variable puts the folders under the current folder')
@pytest.mark.parametrize('value', ['', 'relative'], ids=['empty', 'relative'])
def test_xdg_variable_that_is_empty_or_relative_counts_as_unset(tmp_path, value):
    # XDG Base Directory Specification 0.8: "If $XDG_CONFIG_HOME is either
    # not set or empty, a default equal to $HOME/.config should be used."
    # (likewise $HOME/.local/share and $HOME/.local/state) and "If an
    # implementation encounters a relative path in any of these variables
    # it should consider the path invalid and ignore it." Synthetic values.
    code = ('import puddlestuff.resource\nfrom puddlestuff import constants\n'
            'print(constants.CONFIGDIR, constants.SAVEDIR, constants.LOGDIR, sep="\\n")')
    env = dict(os.environ, HOME=str(tmp_path), PYTHONPATH=str(ROOT), QT_QPA_PLATFORM='offscreen',
               XDG_CONFIG_HOME=value, XDG_DATA_HOME=value, XDG_STATE_HOME=value)
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env,
                            cwd=tmp_path, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(tmp_path / '.config' / 'puddletag'),
                                          str(tmp_path / '.local' / 'share' / 'puddletag'),
                                          str(tmp_path / '.local' / 'state' / 'puddletag')]
