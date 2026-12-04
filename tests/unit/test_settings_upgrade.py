"""Upgrading puddletag.conf from the settings an older puddletag saved
(puddlestuff/settings_upgrade.py): each upgrade step runs once, in
order, on the file's settings; the file as it was is kept as
puddletag.conf.bak, and a step that fails is logged by name while the
others still run. menus.txt describes it; where the docs are silent, the
tests show what the maintainer decided. Synthetic files and steps."""
import json
import os
import re
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from PyQt6.QtCore import QTranslator
from PyQt6.QtWidgets import QApplication

from puddlestuff import constants, puddleobjects, settings_upgrade

KEPT = re.compile(r'puddletag\.conf\.bad-\d{8}-\d{6}(-\d+)?')
TRUNCATED = b'{"main": {"lastfolder": "/x", "maximized": false}, "tags": {"a": 1'

# Check boxes as puddletag 2.5.0 saved them: the numbering wizard's as
# Qt's check states (0 unticked, 2 ticked), the Playlist page's as 0 or
# 1. Synthetic values.
SETTINGS_2_5_0 = {
    'autonumbering': {'count_by_group': 0, 'restart': 2, 'separator': 2, 'start': 3},
    'playlist': {'extinfo': 1, 'filepattern': 'x.m3u', 'reldir': 0, 'windows_separator': 1},
}

# Holds the lock on the path given until it is killed, as a puddletag in
# the middle of a save does; prints "locked" once it holds it.
HOLD_LOCK = '''import sys, time
from PyQt6.QtCore import QLockFile
lock = QLockFile(sys.argv[1])
print('locked' if lock.tryLock(0) else 'not locked', flush=True)
time.sleep(60)
'''


@pytest.fixture(autouse=True)
def damaged(monkeypatch):
    """The damaged files this test made, apart from those of the rest of
    the session."""
    found = []
    monkeypatch.setattr(puddleobjects, 'damaged_configs', found, raising=False)
    return found


@pytest.fixture
def ran():
    """The names of the synthetic steps that ran, in order."""
    return []


def step(ran, name, fails=False):
    """A synthetic upgrade step called name: it adds name to ran and sets
    the key name to true in the steps section; with fails, it then
    raises."""
    def run(settings):
        ran.append(name)
        settings.setdefault('steps', {})[name] = True
        if fails:
            raise ValueError(f'synthetic error in {name}')
    run.__name__ = name
    return run


def three_steps(ran, failing=None):
    """Steps 1 to 3, called first, second and third; the one called
    failing raises."""
    return [(number, step(ran, name, fails=name == failing))
            for number, name in enumerate(['first', 'second', 'third'], start=1)]


def write(path, settings):
    """Writes settings as puddletag saves them; returns the bytes
    written."""
    data = json.dumps(settings, indent=2).encode('utf-8')
    Path(path).write_bytes(data)
    return data


def on_disk(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def kept_copies(folder):
    """The names of the copies of puddletag.conf kept in folder because
    puddletag couldn't read them."""
    return sorted(name for name in os.listdir(folder) if KEPT.fullmatch(name))


def hold_lock(path):
    """A process holding the lock a save of path takes, from now until it
    is killed."""
    holder = subprocess.Popen([sys.executable, '-c', HOLD_LOCK, os.path.realpath(path) + '.lock'],
                              stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline() == 'locked\n'
    return holder


def logged(caplog, level, *words):
    """The log records at level whose message holds every one of words."""
    return [record for record in caplog.records
            if record.levelname == level and all(word in record.getMessage() for word in words)]


def test_steps_run_once_in_order(tmp_path, ran):
    # menus.txt: "its first start converts what you saved, once".
    path = tmp_path / 'puddletag.conf'
    write(path, {'main': {'k': 'v'}})
    steps = three_steps(ran)
    settings_upgrade.upgrade(str(path), steps)
    settings_upgrade.upgrade(str(path), steps)
    assert ran == ['first', 'second', 'third']
    assert on_disk(path)['info'] == {'version': 3}
    assert on_disk(path)['steps'] == {'first': True, 'second': True, 'third': True}
    assert on_disk(path)['main'] == {'k': 'v'}


def test_only_steps_after_the_files_version_run(tmp_path, ran):
    # menus.txt: "its first start converts what you saved, once". Synthetic.
    path = tmp_path / 'puddletag.conf'
    write(path, {'info': {'version': 2}, 'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert ran == ['third']
    assert on_disk(path)['info'] == {'version': 3}


def test_file_as_it_was_is_kept_as_bak(tmp_path, ran, caplog):
    # menus.txt: "keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**".
    path = tmp_path / 'puddletag.conf'
    before = write(path, {'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert (tmp_path / 'puddletag.conf.bak').read_bytes() == before
    assert logged(caplog, 'NOTICE', str(path), 'from version 0 to 3')


def test_later_upgrade_replaces_the_bak(tmp_path, ran):
    # The docs are silent: one puddletag.conf.bak, replaced by each later
    # upgrade, as menus.bak is, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    (tmp_path / 'puddletag.conf.bak').write_bytes(b'{"older": 1}')
    before = write(path, {'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert (tmp_path / 'puddletag.conf.bak').read_bytes() == before


def test_file_at_this_version_is_left_as_it_is(tmp_path, ran):
    # The docs are silent: a file already at the current version isn't
    # touched, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    data = b'{"info": {"version": 3}, "main": {"k": "v"}}'
    path.write_bytes(data)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == data
    assert ran == []
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']


@pytest.mark.parametrize('content', [b'', b'{"info": {}}', None, b'{}'],
                         ids=['empty', 'info_only', 'missing', 'no_settings'])
def test_new_profile_gets_this_version_and_no_steps(tmp_path, ran, caplog, content):
    # The docs are silent: a new profile (no file, an empty one, or one
    # without settings) gets the current version at its first start, with
    # no steps, no .bak and no log line, as the maintainer decided.
    # menus.txt: "An empty file counts as no settings."
    path = tmp_path / 'puddletag.conf'
    if content is not None:
        path.write_bytes(content)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert on_disk(path) == {'info': {'version': 3}}
    assert ran == []
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']
    assert logged(caplog, 'WARNING', str(path)) == []


def test_step_that_fails_is_logged_by_name_and_the_others_run(tmp_path, ran, caplog):
    # menus.txt: "If a conversion fails, puddletag still starts, leaves
    # that setting as it was and says in **Messages** which conversion
    # failed."
    path = tmp_path / 'puddletag.conf'
    write(path, {'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran, failing='second'))
    assert ran == ['first', 'second', 'third']
    # What "second" set before it raised is dropped.
    assert on_disk(path)['steps'] == {'first': True, 'third': True}
    assert on_disk(path)['info'] == {'version': 3}
    [record] = logged(caplog, 'WARNING', 'second', str(path))
    assert record.exc_info


def test_step_that_failed_is_not_run_again(tmp_path, ran):
    # The docs are silent: a failed step is never tried again, the version
    # moves past it, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    write(path, {'main': {'k': 'v'}})
    steps = three_steps(ran, failing='second')
    settings_upgrade.upgrade(str(path), steps)
    ran.clear()
    settings_upgrade.upgrade(str(path), steps)
    assert ran == []


def test_step_whose_result_cannot_be_saved_counts_as_failed(tmp_path, caplog):
    # The docs are silent: a step whose result can't be saved as JSON
    # counts as a failed step, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    write(path, {'main': {'k': 'v'}})

    def unsavable(settings):
        settings['main']['x'] = object()

    settings_upgrade.upgrade(str(path), [(1, unsavable)])
    assert 'x' not in on_disk(path)['main']
    assert on_disk(path)['info'] == {'version': 1}
    assert logged(caplog, 'WARNING', 'unsavable', str(path))


def test_newer_version_is_left_as_it_is(tmp_path, ran, caplog):
    # menus.txt: "A ``puddletag.conf`` saved by a newer version of
    # puddletag is left as it is."
    path = tmp_path / 'puddletag.conf'
    data = b'{"info": {"version": 9}, "main": {"k": "v"}}'
    path.write_bytes(data)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == data
    assert ran == []
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']
    assert logged(caplog, 'NOTICE', str(path), 'version 9', "puddletag's 3")


def test_file_holding_only_a_newer_version_is_left_as_it_is(tmp_path, ran, caplog):
    # menus.txt: "A ``puddletag.conf`` saved by a newer version of
    # puddletag is left as it is." Synthetic: a file with no settings.
    path = tmp_path / 'puddletag.conf'
    data = b'{"info": {"version": 9}}'
    path.write_bytes(data)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == data
    assert ran == []
    assert sorted(os.listdir(tmp_path)) == ['puddletag.conf']
    assert logged(caplog, 'NOTICE', str(path), 'version 9', "puddletag's 3")


@pytest.mark.parametrize('info', [5, {'version': [1]}, {'version': None}, {'version': 'x'}],
                         ids=['info_not_an_object', 'list', 'null', 'text'])
def test_version_it_cannot_read_counts_as_none(tmp_path, ran, caplog, info):
    # The docs are silent: a version puddletag can't read is logged, and
    # the file is upgraded from version 0, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    write(path, {'info': info, 'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert ran == ['first', 'second', 'third']
    assert on_disk(path)['info'] == {'version': 3}
    assert logged(caplog, 'WARNING', str(path), 'version 0')


def test_version_saved_as_text_is_read(tmp_path, ran):
    # The docs are silent: a version saved as text counts as that number,
    # as in the menus and shortcuts files, as the maintainer decided.
    path = tmp_path / 'puddletag.conf'
    write(path, {'info': {'version': '2'}, 'main': {'k': 'v'}})
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert ran == ['third']


def test_damaged_file_is_kept_aside_and_the_new_one_gets_the_version(tmp_path, ran, damaged):
    # menus.txt: "One it can't read, cut short by a crash or broken by a
    # hand edit, is renamed with ``.bad-`` and the date and time added to
    # its name ... puddletag goes on without what the file held".
    path = tmp_path / 'puddletag.conf'
    path.write_bytes(TRUNCATED)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    [kept] = kept_copies(tmp_path)
    assert (tmp_path / kept).read_bytes() == TRUNCATED
    assert on_disk(path) == {'info': {'version': 3}}
    assert ran == []
    assert sorted(os.listdir(tmp_path)) == sorted(['puddletag.conf', kept])
    assert len(damaged) == 1


def test_upgrade_that_cannot_keep_a_copy_leaves_the_file(tmp_path, ran, caplog):
    # The docs are silent: when the .bak can't be written the file is left
    # as it is, not upgraded, as the maintainer decided. Synthetic: a
    # folder where the copy goes.
    path = tmp_path / 'puddletag.conf'
    before = write(path, {'main': {'k': 'v'}})
    (tmp_path / 'puddletag.conf.bak').mkdir()
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == before
    assert logged(caplog, 'WARNING', str(path), "can't keep a copy")


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write to a read-only file')
def test_read_only_settings_file_is_left_as_it_was(tmp_path, ran, caplog):
    # menus.txt: "a file without write permission is left as it is, and
    # the save fails." The failure is reported as any other settings file
    # that can't be saved: "Can't save puddletag's settings in <folder>:
    # <reason>. Settings you change won't be kept."
    path = tmp_path / 'puddletag.conf'
    before = write(path, {'main': {'k': 'v'}})
    os.chmod(path, 0o444)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == before
    assert logged(caplog, 'WARNING', f"Can't save puddletag's settings in {tmp_path}: "
                                     "Permission denied. Settings you change won't be kept.")


def test_linked_settings_file_stays_a_link(tmp_path, ran):
    # menus.txt: "A file that is a link stays a link, and the file it
    # points to is saved". The docs are silent on the copy: it sits beside
    # the link, as menus.bak does, as the maintainer decided.
    folder = Path(os.path.realpath(tmp_path))
    (folder / 'dotfiles').mkdir()
    (folder / 'conf').mkdir()
    target = folder / 'dotfiles' / 'puddletag.conf'
    link = folder / 'conf' / 'puddletag.conf'
    before = write(target, {'main': {'k': 'v'}})
    link.symlink_to(target)
    settings_upgrade.upgrade(str(link), three_steps(ran))
    assert os.path.islink(link)
    assert on_disk(target)['info'] == {'version': 3}
    assert (folder / 'conf' / 'puddletag.conf.bak').read_bytes() == before


def test_failure_outside_the_steps_raises_nothing(tmp_path, ran, caplog, monkeypatch):
    # menus.txt: "If a conversion fails, puddletag still starts".
    path = tmp_path / 'puddletag.conf'
    before = write(path, {'main': {'k': 'v'}})

    def boom(path):
        raise RuntimeError('synthetic error')

    monkeypatch.setattr(settings_upgrade, 'keep_copy', boom)
    settings_upgrade.upgrade(str(path), three_steps(ran))
    assert path.read_bytes() == before
    assert logged(caplog, 'WARNING', str(path))


def test_upgrade_waits_for_another_puddletags_save(tmp_path, ran, caplog, monkeypatch):
    # menus.txt: "Saving a setting keeps what another running puddletag
    # saved meanwhile." The upgrade takes the lock a save takes.
    monkeypatch.setattr(puddleobjects, 'LOCK_WAIT_MS', 300)
    path = tmp_path / 'puddletag.conf'
    write(path, {'main': {'k': 'v'}})
    holder = hold_lock(path)
    try:
        settings_upgrade.upgrade(str(path), three_steps(ran))
    finally:
        holder.kill()
        holder.wait()
    assert on_disk(path)['info'] == {'version': 3}
    assert logged(caplog, 'WARNING', str(path), 'without waiting')


def test_steps_are_numbered_from_one_in_order():
    # The docs are silent: a step is numbered with the version it brings
    # the file to, as the maintainer decided.
    assert [number for number, _ in settings_upgrade.STEPS] == list(range(1, len(settings_upgrade.STEPS) + 1))


def test_check_boxes_saved_by_2_5_0_become_true_or_false(clean_profile):
    # The docs are silent on how a setting is stored: a check box 2.5.0
    # saved as a number is ticked unless the number is 0, as the old
    # conversion at every start did, as the maintainer decided.
    path = Path(constants.CONFIGDIR) / 'puddletag.conf'
    before = write(path, SETTINGS_2_5_0)
    settings_upgrade.upgrade()
    assert json.dumps(on_disk(path)['autonumbering'], sort_keys=True) == \
        '{"count_by_group": false, "restart": true, "separator": true, "start": 3}'
    assert json.dumps(on_disk(path)['playlist'], sort_keys=True) == \
        '{"extinfo": true, "filepattern": "x.m3u", "reldir": false, "windows_separator": true}'
    assert on_disk(path)['info'] == {'version': 1}
    assert (Path(constants.CONFIGDIR) / 'puddletag.conf.bak').read_bytes() == before


def test_check_boxes_already_true_or_false_are_left_alone(clean_profile):
    # The docs are silent: a file master wrote before the version existed,
    # whose check boxes are already true or false, just gets the version,
    # with no .bak, as the maintainer decided.
    path = Path(constants.CONFIGDIR) / 'puddletag.conf'
    write(path, {'autonumbering': {'restart': True, 'separator': False},
                 'playlist': {'extinfo': False}})
    settings_upgrade.upgrade()
    assert json.dumps(on_disk(path)['autonumbering'], sort_keys=True) == '{"restart": true, "separator": false}'
    assert on_disk(path)['playlist']['extinfo'] is False
    assert on_disk(path)['info'] == {'version': 1}
    assert not (Path(constants.CONFIGDIR) / 'puddletag.conf.bak').exists()


# tagsources.conf.

NOT_CONVERTED = pytest.mark.xfail(strict=True, reason="tagsources.conf isn't converted")

# What the Tag Sources window saved while puddletag was shown in German
# (synthetic values), and the English names each is copied to.
SAVED_IN_GERMAN = {
    'AcoustID': {'AcoustID Schlüssel': 'synthetic-key', 'Minimale Punktzahl': 55},
    'Discogs.com': {'Covergröße': 0, 'Empfange Cover': False,
                    'zu benutzendes Feld für Discogs-id': 'my_id'},  # codespell:ignore feld
    'MusicBrainz': {'Anzahl der zu holenden Bilder:': 1, 'Größe des zu holenden Covers:': 0,
                    'Hole das Cover': False},
}
NAMED = {
    'AcoustID': {'AcoustID Key': 'synthetic-key', 'Minimum Score': 55},
    'Discogs.com': {'Cover size to retrieve': 0, 'Field to use for discogs_id': 'my_id',
                    'Retrieve Cover': False},
    'MusicBrainz': {'Amount of images to retrieve:': 1, 'Cover size to retrieve:': 0,
                    'Retrieve Cover': False},
}


@pytest.fixture
def german(qapp):
    """puddletag started in German: its translation installed, as the
    launcher installs it before the conversion runs."""
    translator = QTranslator()
    assert translator.load('translations:puddletag_de.qm')
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def converted(settings):
    """settings after the conversion of tagsources.conf."""
    settings_upgrade.tag_source_preferences_by_name(settings)
    return settings


def merged(*dicts):
    """The sections of each of dicts, their entries joined."""
    result = {}
    for one in dicts:
        for section, values in one.items():
            result.setdefault(section, {}).update(values)
    return result


@NOT_CONVERTED
def test_tag_source_preferences_saved_in_german_get_their_names(german):
    # menus.txt: "When a new version of puddletag keeps a setting in
    # ``puddletag.conf`` differently, its first start converts what you
    # saved, once, keeps your file as it was as ``puddletag.conf.bak`` and
    # says so in **Messages**." and "``tagsources.conf``, where the Tag
    # Sources window keeps its settings, is converted the same way, its old
    # version kept as ``tagsources.conf.bak``." The docs are silent on how
    # a value saved in German is found again: it is copied to its English
    # name and the German entry stays, as the maintainer decided.
    assert converted(deepcopy(SAVED_IN_GERMAN)) == merged(SAVED_IN_GERMAN, NAMED)


@NOT_CONVERTED
def test_entry_in_the_language_puddletag_starts_in_wins(german):
    # menus.txt: "``tagsources.conf``, where the Tag Sources window keeps
    # its settings, is converted the same way, its old version kept as
    # ``tagsources.conf.bak``." The docs are silent on which entry wins
    # when a value is saved under the German and the English label; the
    # maintainer's decision: the one in the language puddletag starts in.
    # Synthetic values.
    settings = {'MusicBrainz': {'Cover size to retrieve:': 2, 'Größe des zu holenden Covers:': 0,
                                'Hole das Cover': False, 'Retrieve Cover': True}}
    assert converted(settings) == {'MusicBrainz': {
        'Cover size to retrieve:': 0, 'Größe des zu holenden Covers:': 0,
        'Hole das Cover': False, 'Retrieve Cover': False}}


@NOT_CONVERTED
def test_entries_in_another_language_are_found(qapp):
    # menus.txt: "``tagsources.conf``, where the Tag Sources window keeps
    # its settings, is converted the same way, its old version kept as
    # ``tagsources.conf.bak``." The docs are silent on a profile last used
    # in another language: puddletag, started in English, finds the
    # values saved in German, as the maintainer decided. Synthetic values.
    assert converted(deepcopy(SAVED_IN_GERMAN)) == merged(SAVED_IN_GERMAN, NAMED)


@NOT_CONVERTED
@pytest.mark.parametrize('section, label, name', [
    pytest.param('Discogs.com', 'Hämta omslag', 'Retrieve Cover', id='sv-discogs-cover'),
    pytest.param('Discogs.com', 'Omslagsstorlek att hämta', 'Cover size to retrieve',
                 id='sv-discogs-size'),
    pytest.param('Discogs.com', 'Tamaho da capa para obter', 'Cover size to retrieve',
                 id='pt_BR-discogs-size'),
    pytest.param('Discogs.com', 'Tamaño de la carátura a recuperar', 'Cover size to retrieve',
                 id='es-discogs-size'),
    pytest.param('MusicBrainz', 'Antal omslag att hämta:', 'Amount of images to retrieve:',
                 id='sv-musicbrainz-amount'),
    pytest.param('MusicBrainz', 'Hämtar omslag', 'Retrieve Cover', id='sv-musicbrainz-cover'),
    pytest.param('MusicBrainz', 'Omslagsstorlek att hämta:', 'Cover size to retrieve:',
                 id='sv-musicbrainz-size'),
    pytest.param('MusicBrainz', 'Tamaño de la carátura a recuperar:', 'Cover size to retrieve:',
                 id='es-musicbrainz-size'),
])
def test_labels_an_older_translation_gave_are_found(qapp, section, label, name):
    # menus.txt: "``tagsources.conf``, where the Tag Sources window keeps
    # its settings, is converted the same way, its old version kept as
    # ``tagsources.conf.bak``." The docs are silent on a label a released
    # translation has since dropped: the labels the Swedish, Spanish and
    # Brazilian Portuguese translations of puddletag 2.5.0 gave (read from
    # its .qm files) are found too, as the maintainer decided. Synthetic
    # value.
    assert converted({section: {label: 0}}) == {section: {label: 0, name: 0}}


@NOT_CONVERTED
def test_other_sections_are_left_as_they_are(german):
    # menus.txt: "``tagsources.conf``, where the Tag Sources window keeps
    # its settings, is converted the same way, its old version kept as
    # ``tagsources.conf.bak``." The docs are silent on other tag sources:
    # only the built-in ones' preferences are converted, as the maintainer
    # decided. Synthetic values.
    settings = {'Amazon': {'Retrieve Cover': True},
                'Plugin Source': {'Hole das Cover': True},
                'Synthetic Mp3tag [M]': {'Retrieve Covers': False},
                'tagsources': {'lastsource': 'MusicBrainz'},
                'tagsourcetags': {'MusicBrainz': ['album']}}
    assert converted(deepcopy(settings)) == settings


@NOT_CONVERTED
@pytest.mark.parametrize('label', [
    'API Key (Stored as plain-text.Leave empty to use default.)',
    'API Schlüssel (Wird als Text abgelegt. Freilassen für Standard.)',  # codespell:ignore als
    'API Key (Stored as plain text. Leave empty to send none.)',
    'API Key (your Discogs personal access token; stored as plain text)',
], ids=['2.5.0-english', '2.5.0-german', 'pre-release', 'newest'])
def test_discogs_token_is_moved_to_api_key(qapp, label):
    # tagsources.txt: "paste it into the tag source's **API Key**
    # preference: puddletag sends it with each request to Discogs' API".
    # The docs are silent on a token saved under an older label: it is
    # carried to **API Key** and its old entry removed (no older puddletag
    # sends it), as the maintainer decided. Synthetic token.
    settings = {'Discogs.com': {label: 'synthetic-token', 'Retrieve Cover': False}}
    assert converted(settings) == {'Discogs.com': {'API Key': 'synthetic-token',
                                                   'Retrieve Cover': False}}


@NOT_CONVERTED
def test_newest_discogs_token_wins(qapp):
    # tagsources.txt: "paste it into the tag source's **API Key**
    # preference: puddletag sends it with each request to Discogs' API".
    # The docs are silent on a token saved under two labels: the newest
    # label's wins, as the maintainer decided. Synthetic tokens.
    settings = {'Discogs.com': {
        'API Key (Stored as plain text. Leave empty to send none.)': 'newer',
        'API Key (Stored as plain-text.Leave empty to use default.)': 'older'}}
    assert converted(settings) == {'Discogs.com': {'API Key': 'newer'}}


@NOT_CONVERTED
def test_english_users_file_only_gets_the_version(clean_profile, qapp):
    # menus.txt: "its first start converts what you saved, once, keeps
    # your file as it was as ``puddletag.conf.bak``", and
    # "``tagsources.conf`` ... is converted the same way". As
    # test_check_boxes_already_true_or_false_are_left_alone: a file with
    # nothing to convert just gets the version, with no .bak, as the
    # maintainer decided. Synthetic values.
    path = settings_upgrade.TAGSOURCE_CONFIG
    settings = {'MusicBrainz': {'Cover size to retrieve:': 0, 'Retrieve Cover': False},
                'tagsources': {'lastsource': 'MusicBrainz'}}
    write(path, settings)
    settings_upgrade.upgrade_tag_sources()
    assert on_disk(path) == {'info': {'version': 1}, **settings}
    assert not (Path(constants.CONFIGDIR) / 'tagsources.conf.bak').exists()


@NOT_CONVERTED
def test_tag_source_steps_are_numbered_from_one_in_order():
    # The docs are silent: a step is numbered with the version it brings
    # the file to, as the maintainer decided.
    steps = settings_upgrade.TAG_SOURCE_STEPS
    assert [number for number, _ in steps] == list(range(1, len(steps) + 1))


@pytest.mark.xfail(strict=True, reason="tagsources.conf isn't converted")
def test_conversion_writes_the_names_the_window_reads(acoust_id, qapp):
    # The docs are silent: the names the conversion copies the values to
    # are the ones the Tag Sources window reads and saves them under, as
    # the maintainer decided.
    from puddlestuff.mainwin.tagsources import saved_name
    from puddlestuff.tagsources import discogs, musicbrainz
    sources = [acoust_id.AcoustID(), discogs.Discogs(), musicbrainz.MusicBrainz()]
    assert {s.name: sorted(saved_name(o) for o in s.preferences) for s in sources} == \
        {section: sorted(names) for section, names in settings_upgrade.TAG_SOURCE_PREFERENCES.items()}
