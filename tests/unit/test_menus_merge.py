"""What puddletag does with the menus and shortcuts files in the config
folder when a new version changes their defaults: it keeps what the user
changed by hand and adds what the new version changed. The short lists are
synthetic; the other inputs are the files puddletag 2.3.0 to 2.5.0
installed (tests/data/v33) and this version's, with synthetic hand edits.
"""

import copy
import hashlib
import json
import logging
import os
from pathlib import Path

import pytest

import puddlestuff
from puddlestuff import loadshortcuts as ls
from puddlestuff import messages

DATA = Path(puddlestuff.__file__).parent / 'data'
S = 'separator'
V33 = Path(__file__).parents[1] / 'data' / 'v33'


def shipped(name):
    """This version's default menus or shortcuts file."""
    return json.loads((DATA / name).read_text(encoding='utf-8'))


def version_33(name):
    """The menus or shortcuts file that puddletag 2.3.0 to 2.5.0 installed."""
    return json.loads((V33 / name).read_text(encoding='utf-8'))


def without_info(data):
    return {key: value for key, value in data.items() if key != 'info'}


def key_of(data, name):
    """The entry of the command called name in a shortcuts file."""
    [key] = [key for key, value in data.items() if isinstance(value, dict) and value.get('name') == name]
    return key


def write(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)


def read(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def warnings(caplog):
    return [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]


def notices(caplog):
    return [record.getMessage() for record in caplog.records if record.levelno == messages.NOTICE]


# Copies of the defaults merge only when the version goes up: a change to
# the shipped files without a new version never reaches those who have them.
RELEASED = {
    33: {
        'menus': '2e91902d5f805dc2181feb87821010a2be6d9a72e6eafc706858ebc2cedf4e15',
        'shortcuts': 'f3a1e4898c2dd687f239fed3f497f3d80884cf742de6641fd1179594e5541e3e',
    },
    34: {
        'menus': '3b0b390544d8ec3e879ea1d4bf4c3bbbde4a15fb9aab3c7f8668b1d5568b52b3',
        'shortcuts': '64d8fa5b2af95fd0344e845e90160925d56d95270bd96afd95a664d17f952cc2',
    },
    35: {
        'menus': '38eb5327fcd94125c0a15b7508bafe010f1d1e68ae9c0bcb379f28fe6c03ae55',
        'shortcuts': '21131eb81e3cca5d7c44225580cb95ce99770064b5a6cbe9781fac0e212ea9ac',
    },
    36: {
        'menus': '29e01ac6df07b79dd5f30acd315ecd7fc684ce0981085d1e4f4440efb4b9e535',
        'shortcuts': '232436dcc9bca96298dc2e9ee2d6479797ea8824caccff7f5f078106cb86aa72',
    },
    37: {
        'menus': 'e223a65c325c92c180e8c3d0fee7223419d4cd75a52d517cc8cd0b62f512da58',
        'shortcuts': '89610f5a4ab55991be1025a81c1d05e9179423a113d099e1a097fbe9009b5dd7',
    },
    38: {
        'menus': '54fd038c65b0d0332299ab6c8db3bb23bd399ac415de6387c9bcac1fd28951f6',
        'shortcuts': '07a86dd26214269172fe04d65f11dcfc7f3d09416fb6952af265a23efe8600ff',
    },
    39: {
        'menus': '67176a480f27513da3cd6a97311f64e5b72549d34b3e4ec13a5ba9af305fec19',
        'shortcuts': '5f07f36dbda20afa417440e9db4867d1ad552a7e609ac2f71ac642f2d5470b2c',
    },
    40: {
        'menus': '55a900782d24056b043b50a6f53ed4bf03c06145682b8d026b76354c70a0515b',
        'shortcuts': '42ca40944f9d85b91533b6b9ac46e725ddfd9b7acc7790e1c69d376c2b23c833',
    },
    41: {
        'menus': '57565c8597b958c184fe05dfeac46922169b3c772c39b21e4b3b1b3de138c0f5',
        'shortcuts': '88120bd8314e91646222a72cdf8a5883608cae268afb87ac3ddde319568122a1',
    },
}

# Synthetic hand edits, applied to a menus file of either version.


def put_select_all_on_the_toolbar(menus):
    menus['toolbar']['&Edit'].append('Select &All')


def take_play_out_of_the_file_menu(menus):
    menus['menu']['&File'].remove('&Play')


def put_select_all_after_save(menus):
    file_menu = menus['menu']['&File']
    file_menu.insert(file_menu.index('&Save') + 1, 'Select &All')


def merged_menus(edit):
    """What merging a version 33 menus file hand edited with edit into this
    version's is expected to give: this version's file with the same edit."""
    base = without_info(version_33('menus'))
    mine = copy.deepcopy(base)
    edit(mine)
    expected = without_info(shipped('menus'))
    edit(expected)
    return base, mine, without_info(shipped('menus')), expected


# --- the rules, called directly


def test_file_left_alone_takes_the_new_defaults():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed."
    base = without_info(version_33('menus'))
    new = without_info(shipped('menus'))

    merged, notes = ls.merge_defaults(base, copy.deepcopy(base), new)

    assert merged == without_info(shipped('menus'))
    assert notes == []


def test_list_changed_on_each_side():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Synthetic lists.
    merged, notes = ls.merge_defaults(
        {'a': ['x', 'y'], 'b': ['p']}, {'a': ['x', 'y'], 'b': ['p', 'q']}, {'a': ['x', 'z'], 'b': ['p']}
    )

    assert merged == {'a': ['x', 'z'], 'b': ['p', 'q']}
    assert notes == []


@pytest.mark.parametrize(
    'base, mine, new, expected',
    [
        pytest.param(
            ['a', 'b', 'c'], ['a', 'u', 'b', 'c'], ['a', 'b', 'c', 'n'], ['a', 'u', 'b', 'c', 'n'], id='yours-added'
        ),
        pytest.param(['a', 'b', 'c'], ['a', 'c'], ['a', 'b', 'c', 'n'], ['a', 'c', 'n'], id='yours-removed'),
        pytest.param(['a', 'b', 'c'], ['c', 'a', 'b'], ['a', 'b'], ['a', 'b'], id='removed-where-you-moved-it'),
        pytest.param(
            ['a', 'b', 'c'],
            ['u', 'a', 'b', 'c'],
            ['a', 'n1', 'n2', 'c'],
            ['u', 'a', 'n1', 'n2', 'c'],
            id='replaced-in-place',
        ),
        pytest.param(['a', 'b', 'c'], ['a', 'c'], ['a', 'b', 'n', 'c'], ['a', 'n', 'c'], id='neighbour-removed'),
        pytest.param(['a', 'b'], ['u'], ['n', 'a', 'b'], ['u', 'n'], id='no-neighbour-left'),
        pytest.param(
            ['a', S, 'b'], ['a', S, 'b', 'u'], ['a', S, 'b', S, 'n'], ['a', S, 'b', S, 'n', 'u'], id='separator-added'
        ),
        pytest.param(
            ['a', S, 'b', 'c'], ['a', S, 'b', 'c', 'u'], ['a', 'b', 'c'], ['a', 'b', 'c', 'u'], id='separator-removed'
        ),
        pytest.param(
            ['a', S, 'b'], ['a', 'b', 'u'], ['a', S, 'b', 'n'], ['a', 'b', 'n', 'u'], id='your-separator-removed'
        ),
        pytest.param(['a', 'b'], ['a', 'b', 'n'], ['a', 'n'], ['a', 'n'], id='not-added-twice'),
    ],
)
def test_list_merge(base, mine, new, expected):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." For 'removed-where-you-moved-it':
    # menus.txt: "Where you and the new version changed the same thing, yours stays, except
    # that a command the new version removed goes." Synthetic lists.
    merged, notes = ls.merge_defaults({'l': base}, {'l': mine}, {'l': new})

    assert merged == {'l': expected}
    assert notes == []


def test_value_both_changed_keeps_yours():
    # menus.txt: "Where you and the new version changed the same thing, yours stays, except
    # that a command the new version removed goes." Synthetic values.
    merged, notes = ls.merge_defaults({'k': 'A', 'o': 1}, {'k': 'U', 'o': 1}, {'k': 'N', 'o': 1})

    assert merged == {'k': 'U', 'o': 1}
    assert notes == ["k: kept your 'U'; the new version has 'N'"]


def test_entry_you_removed_stays_removed():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Synthetic entries.
    merged, notes = ls.merge_defaults({'k': ['a'], 'o': 'x'}, {'o': 'x2'}, {'k': ['a', 'n'], 'o': 'x'})

    assert merged == {'o': 'x2'}
    assert notes == ['k: kept your removal; the new version changed it']


def test_entry_the_new_version_removed_goes():
    # menus.txt: "Where you and the new version changed the same thing, yours stays, except
    # that a command the new version removed goes." Synthetic entries.
    merged, notes = ls.merge_defaults({'k': ['a'], 'o': 'x'}, {'k': ['a', 'u'], 'o': 'x'}, {'o': 'x'})

    assert merged == {'o': 'x'}
    assert notes == ['k: the new version removed it; your changes to it are only in the backup']


@pytest.mark.parametrize(
    'mine, new, expected, notes',
    [
        pytest.param('U', 'N', 'U', ["k: kept your 'U'; the new version has 'N'"], id='value'),
        pytest.param(['a', 'u'], ['a', 'n'], ['a', 'u', 'n'], [], id='list'),
    ],
)
def test_entries_both_added(mine, new, expected, notes):
    # menus.txt: "Where you and the new version changed the same thing, yours stays, except
    # that a command the new version removed goes." Synthetic entries.
    merged, merge_notes = ls.merge_defaults({'o': 1}, {'o': 1, 'k': mine}, {'o': 2, 'k': new})

    assert merged == {'o': 2, 'k': expected}
    assert merge_notes == notes


def test_command_both_added_under_one_name_keeps_both():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Synthetic commands.
    base = {'shortcut1': {'command': 'a', 'control': 'table', 'name': 'A'}}
    yours = {'command': 'm', 'control': 'table', 'name': 'Mine'}
    theirs = {'command': 'n', 'control': 'table', 'name': 'New'}

    merged, notes = ls.merge_defaults(base, {**base, 'shortcut2': yours}, {**base, 'shortcut2': theirs})

    assert merged == {**base, 'shortcut2': theirs, 'shortcut3': yours}
    assert notes == ['shortcut2: the new version adds its own shortcut2; yours is now shortcut3']


def test_entries_follow_the_new_order_then_yours():
    # The docs are silent: the merged file lists the new version's entries in its order, then
    # the ones you added, as the maintainer decided. Synthetic entries.
    merged, notes = ls.merge_defaults(
        {'a': 1, 'b': 1, 'c': 1}, {'c': 1, 'u': 1, 'a': 2, 'b': 1}, {'a': 1, 'n': 1, 'b': 1, 'c': 1}
    )

    assert merged == {'a': 2, 'n': 1, 'b': 1, 'c': 1, 'u': 1}
    assert list(merged) == ['a', 'n', 'b', 'c', 'u']
    assert notes == []


def test_key_turned_into_a_list_of_keys():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Synthetic keys.
    merged, notes = ls.merge_defaults(
        {'k': 'Ctrl+V', 'o': 1}, {'k': ['Ctrl+V', 'Ctrl+B'], 'o': 1}, {'k': 'Ctrl+V', 'o': 2}
    )

    assert merged == {'k': ['Ctrl+V', 'Ctrl+B'], 'o': 2}
    assert notes == []


def test_command_added_to_the_toolbar():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's menus file with a
    # synthetic hand edit.
    base, mine, new, expected = merged_menus(put_select_all_on_the_toolbar)

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == []


def test_command_removed_from_a_menu():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's menus file with a
    # synthetic hand edit.
    base, mine, new, expected = merged_menus(take_play_out_of_the_file_menu)

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert '&Play' in merged['table']['order']
    assert notes == []


def test_menu_changed_by_you_and_the_new_version():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's menus file with
    # synthetic hand edits.
    def edit(menus):
        take_play_out_of_the_file_menu(menus)
        put_select_all_after_save(menus)

    base, mine, new, expected = merged_menus(edit)
    # The docs don't say which comes first where you and the new version both add; the new
    # version's, as in test_list_merge's 'separator-added'. Open Folder in File Manager
    # followed Play, which is gone, so it comes in after Save, where Select All went.
    file_menu = expected['menu']['&File']
    file_menu.remove('Open Folder in File &Manager')
    file_menu.insert(file_menu.index('Select &All'), 'Open Folder in File &Manager')

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == []


def test_command_you_removed_while_the_new_version_replaced_it():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's menus file with a
    # synthetic hand edit: Remove from List and Move to Trash are new commands, so they come
    # in where Delete was.
    base = without_info(version_33('menus'))
    mine = copy.deepcopy(base)
    mine['menu']['&File'].remove('&Delete')

    merged, notes = ls.merge_defaults(base, mine, without_info(shipped('menus')))

    assert merged == without_info(shipped('menus'))
    assert notes == []


def test_key_changed_by_hand_is_kept():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's shortcuts file with
    # a synthetic hand edit.
    base = without_info(version_33('shortcuts'))
    mine = copy.deepcopy(base)
    mine[key_of(mine, '&Play')]['shortcut'] = 'Ctrl+Shift+P'
    new = without_info(shipped('shortcuts'))
    expected = copy.deepcopy(new)
    expected[key_of(expected, '&Play')]['shortcut'] = 'Ctrl+Shift+P'

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == []


def test_tooltip_both_changed_keeps_yours():
    # menus.txt: "Where you and the new version changed the same thing, yours stays, except
    # that a command the new version removed goes." Version 33's shortcuts file with a
    # synthetic hand edit; the new version changed that tooltip too.
    base = without_info(version_33('shortcuts'))
    mine = copy.deepcopy(base)
    mine[key_of(mine, 'Sa&ve playlist')]['tooltip'] = 'My playlists'
    new = without_info(shipped('shortcuts'))
    key = key_of(new, 'Sa&ve playlist')
    tooltip = new[key]['tooltip']
    expected = copy.deepcopy(new)
    expected[key]['tooltip'] = 'My playlists'

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == [f"{key}/tooltip: kept your 'My playlists'; the new version has {tooltip!r}"]


def test_key_of_a_renamed_command_is_kept():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's shortcuts file with
    # a synthetic hand edit; 2.5.0's Delete is the entry the new version calls Move to Trash.
    base = without_info(version_33('shortcuts'))
    mine = copy.deepcopy(base)
    mine[key_of(mine, '&Delete')]['shortcut'] = 'Shift+Del'
    new = without_info(shipped('shortcuts'))
    expected = copy.deepcopy(new)
    expected[key_of(expected, 'Move to &Trash')]['shortcut'] = 'Shift+Del'

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == []


def test_command_you_removed_stays_removed():
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's shortcuts file with
    # a synthetic hand edit; the new version changed that command.
    base = without_info(version_33('shortcuts'))
    mine = copy.deepcopy(base)
    del mine[key_of(mine, '&Delete')]
    new = without_info(shipped('shortcuts'))
    key = key_of(new, 'Move to &Trash')
    expected = copy.deepcopy(new)
    del expected[key]

    merged, notes = ls.merge_defaults(base, mine, new)

    assert merged == expected
    assert notes == [f'{key}: kept your removal; the new version changed it']


# --- the files, through check_file and create_files


def test_untouched_file_is_replaced(clean_profile, listed):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Nothing was changed, so the file
    # becomes the new version's. Version 33's menus file, as installed.
    M = ls.menu_path
    write(M, version_33('menus'))

    ls.check_file(M, 'data:./menus')

    assert Path(M).read_text(encoding='utf-8') == (DATA / 'menus').read_text(encoding='utf-8')
    assert not os.path.exists(M + '.bak')
    assert ('INFO', f'Replaced version 33 file {M} with version {ls.__version__}') in listed()


def test_hand_edited_file_is_merged(clean_profile, caplog):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed."
    # menus.txt: "Your file as it was is kept beside it as ``menus.bak`` or ``shortcuts.bak``,
    # and **Messages** says what was merged; its details list the changes of yours that
    # couldn't be kept." Version 33's menus file with a synthetic hand edit.
    M = ls.menu_path
    mine = version_33('menus')
    take_play_out_of_the_file_menu(mine)
    write(M, mine)
    expected = shipped('menus')
    take_play_out_of_the_file_menu(expected)

    ls.check_file(M, 'data:./menus')

    assert read(M) == expected
    assert next(iter(read(M))) == 'info'
    assert read(M + '.bak') == mine
    assert any(M + '.bak' in message for message in notices(caplog))


def test_version_34_file_edited_by_hand_is_merged(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 34's menus file with a
    # synthetic hand edit.
    M = ls.menu_path
    mine = json.loads((DATA / 'menus-34').read_text(encoding='utf-8'))
    put_select_all_on_the_toolbar(mine)
    write(M, mine)
    expected = shipped('menus')
    put_select_all_on_the_toolbar(expected)

    ls.check_file(M, 'data:./menus')

    assert read(M) == expected


def test_version_35_menus_listing_logs_merge_without_it(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 35's menus file, which
    # lists Logs in the Windows menu, with a synthetic hand edit.
    M = ls.menu_path
    mine = json.loads((DATA / 'menus-35').read_text(encoding='utf-8'))
    assert 'Logs' in mine['menu']['&Windows']
    put_select_all_on_the_toolbar(mine)
    write(M, mine)
    expected = shipped('menus')
    put_select_all_on_the_toolbar(expected)

    ls.check_file(M, 'data:./menus')

    assert read(M) == expected
    assert 'Logs' not in read(M)['menu']['&Windows']


def test_version_38_windows_menu_edited_by_hand_gets_reset_layout(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 38's menus file with a
    # synthetic hand edit: Stored Tags taken out of the Windows menu.
    M = ls.menu_path
    mine = json.loads((DATA / 'menus-38').read_text(encoding='utf-8'))
    mine['menu']['&Windows'].remove('Stored Tags')
    write(M, mine)
    expected = shipped('menus')
    expected['menu']['&Windows'].remove('Stored Tags')

    ls.check_file(M, 'data:./menus')

    assert read(M) == expected
    assert read(M)['menu']['&Windows'][-3:] == ['Actions', 'separator', '&Reset Layout']


def test_version_38_shortcuts_edited_by_hand_get_reset_layout(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 38's shortcuts file with
    # a synthetic hand edit: Play's key set to Ctrl+Shift+P.
    S = ls.shortcut_path
    mine = json.loads((DATA / 'shortcuts-38').read_text(encoding='utf-8'))
    mine[key_of(mine, '&Play')]['shortcut'] = 'Ctrl+Shift+P'
    write(S, mine)
    expected = shipped('shortcuts')
    expected[key_of(expected, '&Play')]['shortcut'] = 'Ctrl+Shift+P'

    ls.check_file(S, 'data:./shortcuts')

    assert read(S) == expected
    assert key_of(read(S), '&Reset Layout')


def test_both_files_are_merged_at_the_start(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's files with
    # synthetic hand edits.
    menus = version_33('menus')
    put_select_all_on_the_toolbar(menus)
    shortcuts = version_33('shortcuts')
    shortcuts[key_of(shortcuts, '&Play')]['shortcut'] = 'Ctrl+Shift+P'
    write(ls.menu_path, menus)
    write(ls.shortcut_path, shortcuts)
    expected_menus = shipped('menus')
    put_select_all_on_the_toolbar(expected_menus)
    expected_shortcuts = shipped('shortcuts')
    expected_shortcuts[key_of(expected_shortcuts, '&Play')]['shortcut'] = 'Ctrl+Shift+P'

    ls.create_files()

    assert read(ls.menu_path) == expected_menus
    assert read(ls.shortcut_path) == expected_shortcuts
    assert read(ls.menu_path + '.bak') == menus
    assert read(ls.shortcut_path + '.bak') == shortcuts


def test_file_of_this_version_is_left_alone(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." This version's menus file with a
    # synthetic hand edit.
    M = ls.menu_path
    menus = shipped('menus')
    put_select_all_on_the_toolbar(menus)
    write(M, menus)
    before = Path(M).read_bytes()

    ls.check_file(M, 'data:./menus')

    assert Path(M).read_bytes() == before
    assert not os.path.exists(M + '.bak')


def test_newer_file_is_left_alone(clean_profile, caplog):
    # The docs are silent: a file a newer puddletag wrote is left as it is, with a line in the
    # log, as the maintainer decided. This version's menus file with a synthetic version and
    # hand edit.
    M = ls.menu_path
    newer = str(ls.__version__ + 1)
    menus = shipped('menus')
    menus['info']['version'] = newer
    put_select_all_on_the_toolbar(menus)
    write(M, menus)
    before = Path(M).read_bytes()

    ls.check_file(M, 'data:./menus')

    assert Path(M).read_bytes() == before
    assert not os.path.exists(M + '.bak')
    assert any(M in message and newer in message for message in notices(caplog))


def test_unreadable_file_is_replaced_and_kept(clean_profile, caplog):
    # menus.txt: "A file puddletag can't read, or one from before puddletag 2.3.0, is replaced
    # with the new version's and kept as ``.bak`` too." Synthetic text cut off in the middle.
    M = ls.menu_path
    text = '{"info": {"version": "33"}, "menu": {'
    Path(M).write_text(text, encoding='utf-8')

    ls.check_file(M, 'data:./menus')

    assert read(M) == shipped('menus')
    assert Path(M + '.bak').read_text(encoding='utf-8') == text
    assert any(M + '.bak' in message for message in warnings(caplog))


@pytest.mark.parametrize('version', ['abc', [33], None])
def test_version_that_is_not_a_number_is_replaced(clean_profile, version):
    # menus.txt: "A file puddletag can't read, or one from before puddletag 2.3.0, is replaced
    # with the new version's and kept as ``.bak`` too." This version's menus file with a
    # synthetic version.
    M = ls.menu_path
    data = shipped('menus')
    data['info']['version'] = version
    write(M, data)

    ls.check_file(M, 'data:./menus')

    assert read(M) == shipped('menus')
    assert read(M + '.bak') == data


def test_version_without_defaults_to_merge_with_is_replaced(clean_profile, caplog):
    # menus.txt: "A file puddletag can't read, or one from before puddletag 2.3.0, is replaced
    # with the new version's and kept as ``.bak`` too." Version 33's menus file with a
    # synthetic older version and hand edit.
    M = ls.menu_path
    menus = version_33('menus')
    menus['info']['version'] = '31'
    put_select_all_on_the_toolbar(menus)
    write(M, menus)

    ls.check_file(M, 'data:./menus')

    assert read(M) == shipped('menus')
    assert read(M + '.bak') == menus
    assert any(M + '.bak' in message for message in warnings(caplog))


def test_merge_puddletag_could_not_start_with_is_replaced(clean_profile, caplog):
    # menus.txt: "A file puddletag can't read, or one from before puddletag 2.3.0, is replaced
    # with the new version's and kept as ``.bak`` too." Version 33's menus file with a
    # synthetic menu in the order that has no entries.
    M = ls.menu_path
    menus = version_33('menus')
    menus['menuattrs']['order'].append('&Mine')
    write(M, menus)

    ls.check_file(M, 'data:./menus')

    assert read(M) == shipped('menus')
    assert read(M + '.bak') == menus
    assert any(M + '.bak' in message for message in warnings(caplog))


def test_merge_that_fails_is_replaced(clean_profile, caplog, monkeypatch):
    # menus.txt: "A file puddletag can't read, or one from before puddletag 2.3.0, is replaced
    # with the new version's and kept as ``.bak`` too." Version 33's menus file with a
    # synthetic hand edit, and a merge that fails.
    def boom(base, mine, new):
        raise RuntimeError('synthetic')

    M = ls.menu_path
    menus = version_33('menus')
    take_play_out_of_the_file_menu(menus)
    write(M, menus)
    monkeypatch.setattr(ls, 'merge_defaults', boom)

    ls.check_file(M, 'data:./menus')

    assert read(M) == shipped('menus')
    assert read(M + '.bak') == menus
    assert any(record.exc_info and record.exc_info[0] is RuntimeError for record in caplog.records)


def test_merged_file_is_left_alone_at_the_next_start(clean_profile):
    # menus.txt: "When a new version of puddletag changes these files, it keeps your changes:
    # what you added, removed, moved or changed stays as you left it, and the new version's
    # new commands go in next to the entries they followed." Version 33's menus file with a
    # synthetic hand edit.
    M = ls.menu_path
    menus = version_33('menus')
    take_play_out_of_the_file_menu(menus)
    write(M, menus)
    ls.check_file(M, 'data:./menus')
    merged = Path(M).read_bytes()

    ls.check_file(M, 'data:./menus')

    assert Path(M).read_bytes() == merged
    assert read(M + '.bak') == menus


def test_linked_file_stays_a_link(clean_profile, tmp_path):
    # The docs are silent: a menus file that is a link to a file elsewhere stays a link, and
    # the file it points to is merged, as the maintainer decided. Version 33's menus file
    # with a synthetic hand edit.
    M = ls.menu_path
    target = tmp_path / 'dotfiles' / 'menus'
    target.parent.mkdir()
    menus = version_33('menus')
    take_play_out_of_the_file_menu(menus)
    write(target, menus)
    os.symlink(target, M)
    expected = shipped('menus')
    take_play_out_of_the_file_menu(expected)

    ls.check_file(M, 'data:./menus')

    assert os.path.islink(M)
    assert read(target) == expected


def test_file_stays_when_no_copy_can_be_kept(clean_profile, caplog):
    # The docs are silent: when no copy can be kept, the file stays as it is and the log says
    # why, as the maintainer decided. Version 33's menus file with a synthetic hand edit, and
    # a folder where the copy would go.
    M = ls.menu_path
    menus = version_33('menus')
    take_play_out_of_the_file_menu(menus)
    write(M, menus)
    os.mkdir(M + '.bak')

    ls.check_file(M, 'data:./menus')

    assert read(M) == menus
    assert any(M in message for message in warnings(caplog))


# --- guards


def test_shipped_defaults_are_the_ones_released():
    assert sorted(RELEASED) == list(range(33, ls.__version__ + 1))
    for version, hashes in RELEASED.items():
        for name, pin in hashes.items():
            path = DATA / name if version == ls.__version__ else DATA / f'{name}-{version}'
            data = json.loads(path.read_text(encoding='utf-8'))
            assert data['info']['version'] == str(version)
            digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            assert digest == pin, (
                f'{path.name} changed: save the released file as '
                f'data/{name}-{ls.__version__}, bump the version in data/menus, '
                f'data/shortcuts and loadshortcuts.py, and add its hashes here'
            )


def test_versions_agree():
    assert ls.__version__ == int(shipped('menus')['info']['version']) == int(shipped('shortcuts')['info']['version'])
