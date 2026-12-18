"""Keys an older puddletag saved in Edit > Preferences > Shortcuts
(user_shortcuts), read into this version's format: each command's keys
under its name, the same in every language, and only the keys that
differ from the command's own (preferences.txt, menus.txt). Commands and
entries are synthetic unless a test says otherwise; the keys each
version came with are the package's data files."""
import json
import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QTranslator

from puddlestuff import constants, messages, settings_upgrade

# What fails until this version reads user_shortcuts by name.
BY_SHOWN_TEXT = ("user_shortcuts keeps every command's keys under the text it shows, "
                 "and an older file isn't converted")


def command(name, keys=(), shown=None, former=(), context='Menus'):
    """The command called name, with these keys before the user's, showing
    shown (its name by default)."""
    return settings_upgrade.Command(name, settings_upgrade.COMMANDS, context, shown or name,
                                    list(former), list(keys))


def action_shortcut(name):
    """An action shortcut called name, made in the Actions window."""
    return settings_upgrade.Command(name, settings_upgrade.ACTION_SHORTCUTS, None, name, [], [])


def converted(entries, commands, shipped=None):
    """The sections a file an older puddletag saved, holding entries
    {shown text: keys}, becomes; shipped are the keys earlier versions
    came with, none by default."""
    settings = {'shortcuts': dict(entries)}
    settings_upgrade.shortcuts_by_name(settings, commands, {} if shipped is None else shipped)
    return settings


def shipped_translation(code, context, text):
    """The text in puddletag's own translation for that language; the test
    needs it translated."""
    translator = QTranslator()
    assert translator.load(f'translations:puddletag_{code}.qm')
    translated = translator.translate(context, text)
    assert translated and translated != text, f'puddletag_{code} has no translation of {text!r}'
    return translated


def write(path, settings):
    data = json.dumps(settings, indent=2).encode('utf-8')
    Path(path).write_bytes(data)
    return data


def on_disk(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def notices(caplog):
    return [record.getMessage() for record in caplog.records if record.levelno == messages.NOTICE]


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_keys_each_version_came_with(qapp):
    # The package's own data/shortcuts-<N> files and the current data/shortcuts. The file has
    # Increase Font as Ctrl+Shift++ in 33 to 37 and Ctrl+=; Ctrl+Shift++ from 38, Select Column
    # as Alt+Meta+C (which Qt names Meta+Alt+C) and the Delete command of version 33 on Del.
    shipped = settings_upgrade.shipped_keys()

    assert {tuple(k) for k in shipped['&Increase Font']} == {('Ctrl+Shift++',),
                                                              ('Ctrl+=', 'Ctrl+Shift++')}
    assert {tuple(k) for k in shipped['&Select Column']} == {('Meta+Alt+C',)}
    assert ('Del',) in {tuple(k) for k in shipped['&Delete']}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entry_equal_to_the_commands_keys_is_dropped(qapp):
    # preferences.txt: "With this panel you can edit the keyboard shortcuts of any menu item in
    # puddletag." A key left as the command came with isn't an edit.
    assert converted({'&Save': 'Ctrl+S'}, [command('&Save', ['Ctrl+S'])]) == {}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entry_a_user_changed_is_kept_under_the_name(qapp):
    # preferences.txt: "Just double-click on the desired shortcut in the shortcut column and
    # enter the desired shortcut." The change is kept, under the command's name.
    assert converted({'&Save': 'Ctrl+L'}, [command('&Save', ['Ctrl+S'])]) == {
        'commands': {'&Save': 'Ctrl+L'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_first_key_alone_counts_as_unchanged(qapp):
    # 2.x saved only the first key of every command, so Paste's Ctrl+V is no change when the
    # command has Ctrl+V and Shift+Ins (menus.txt: "Paste (Ctrl+V)").
    assert converted({'&Paste': 'Ctrl+V'}, [command('&Paste', ['Ctrl+V', 'Shift+Ins'])]) == {}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_key_an_earlier_version_came_with_counts_as_unchanged(qapp):
    # menus.txt: "Increase Font Size (Ctrl+=) ... Ctrl+Shift++ does it too"; earlier versions
    # came with Ctrl+Shift++ alone (the package's data/shortcuts-33 to 37).
    assert converted({'&Increase Font': 'Ctrl+Shift++'},
                     [command('&Increase Font', ['Ctrl+=', 'Ctrl+Shift++'])],
                     {'&Increase Font': [['Ctrl+Shift++'], ['Ctrl+=', 'Ctrl+Shift++']]}) == {}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_modifiers_in_another_order_are_the_same_key(qapp):
    # menus.txt: "Select Column (Meta+Alt+C)". The data files write it Alt+Meta+C, as the
    # shipped value is given here.
    assert converted({'&Select Column': 'Meta+Alt+C'}, [command('&Select Column', ['Meta+Alt+C'])],
                     {'&Select Column': [['Alt+Meta+C']]}) == {}
    assert converted({'&Select Column': 'Alt+Meta+C'}, [command('&Select Column', ['Meta+Alt+C'])],
                     {'&Select Column': [['Alt+Meta+C']]}) == {}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_cleared_key_is_kept_only_where_there_was_one(qapp):
    # A key the user cleared is saved as "" (#255). It matters for Play, which has Ctrl+P
    # (menus.txt: "Play (Ctrl+P)"), not for a command that never had a key.
    assert converted({'&Play': '', '&Properties': ''},
                     [command('&Play', ['Ctrl+P']), command('&Properties')]) == {
        'commands': {'&Play': ''}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entry_saved_in_another_language_is_found(qapp):
    # An older puddletag saved the key under the text the command showed in the user's
    # language: here puddletag's own ru_RU translation of Properties.
    ru = shipped_translation('ru_RU', 'Menus', '&Properties')

    assert converted({ru: 'Ctrl+7'}, [command('&Properties')]) == {
        'commands': {'&Properties': 'Ctrl+7'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_tool_window_saved_in_another_language_is_found(qapp):
    # As above for a tool window, whose text is translated in the Dialogs context: puddletag's
    # own ru_RU translation of Filter.
    ru = shipped_translation('ru_RU', 'Dialogs', 'Filter')

    assert converted({ru: 'Ctrl+7'}, [command('Filter', ['F3'], context='Dialogs')]) == {
        'commands': {'Filter': 'Ctrl+7'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entry_in_the_language_puddletag_starts_in_wins(qapp):
    # A file can hold the same command under its English name and under the text it shows in
    # the language puddletag starts in (synthetic): the shown text is the one the user last saw.
    assert converted({'&Properties': 'Ctrl+8', 'Synthetic properties': 'Ctrl+7'},
                     [command('&Properties', shown='Synthetic properties')]) == {
        'commands': {'&Properties': 'Ctrl+7'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_unchanged_entry_doesnt_hide_a_changed_one(qapp):
    # Synthetic: the entry under the shown text holds no change, so the one under the name,
    # which does, is used.
    assert converted({'&Properties': 'Ctrl+7', 'Synthetic properties': ''},
                     [command('&Properties', shown='Synthetic properties')]) == {
        'commands': {'&Properties': 'Ctrl+7'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_key_saved_while_preview_mode_was_on_is_found(qapp):
    # menus.txt: "Enable Preview Mode: Enables/Disables preview mode." In Preview Mode the
    # command shows Disabl&e Preview Mode, and an older puddletag saved a key typed then under
    # that text. Synthetic key.
    assert converted({'Disabl&e Preview Mode': 'Ctrl+L', 'Enabl&e Preview Mode': 'Ctrl+Shift+P'},
                     [command('Enabl&e Preview Mode', ['Ctrl+Shift+P'],
                              former=['Disabl&e Preview Mode'])]) == {
        'commands': {'Enabl&e Preview Mode': 'Ctrl+L'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_action_shortcut_keeps_its_key(qapp):
    # An action shortcut's key lives only in user_shortcuts, under its name. One without a key
    # is saved as "" and holds nothing. Synthetic names.
    assert converted({'Synthetic Upper Title': 'Ctrl+Shift+U', 'Synthetic Lower': ''},
                     [action_shortcut('Synthetic Upper Title'),
                      action_shortcut('Synthetic Lower')]) == {
        'action_shortcuts': {'Synthetic Upper Title': 'Ctrl+Shift+U'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entries_no_command_has_now(qapp):
    # Entries of commands the window no longer has: Delete (Del, version 33's default) and
    # Logs hold nothing a user set; a key on a command that isn't loaded, here a plugin turned
    # off (synthetic), is kept for when it's back.
    assert converted({'&Delete': 'Del', 'Logs': '', 'Synthetic plugin command': 'Ctrl+L'}, [],
                     {'&Delete': [['Del']]}) == {
        'commands': {'Synthetic plugin command': 'Ctrl+L'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_entries_that_arent_text_are_left_out(qapp):
    # Synthetic: a hand-edited file with a list and a null in place of keys.
    assert converted({'&Save': ['Ctrl+L'], '&Open Folder': None},
                     [command('&Save', ['Ctrl+S']), command('&Open Folder', ['Ctrl+O'])]) == {}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_keys_saved_in_this_versions_format_win(qapp):
    # Synthetic: a file saved in the new format after a conversion that failed still holds the
    # old section; what the new format says is what the user saved last.
    settings = {'commands': {'&Save': 'Ctrl+L'}, 'shortcuts': {'&Save': 'Ctrl+K'}}

    settings_upgrade.shortcuts_by_name(settings, [command('&Save', ['Ctrl+S'])], {})

    assert settings == {'commands': {'&Save': 'Ctrl+L'}}


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_older_file_is_converted_once_and_kept_as_bak(qapp, clean_profile, caplog):
    # menus.txt: "When a new version of puddletag keeps a setting in ``puddletag.conf``
    # differently, its first start converts what you saved, once, keeps your file as it was as
    # ``puddletag.conf.bak`` and says so in **Messages**." user_shortcuts is converted the
    # same way. Synthetic file.
    path = os.path.join(constants.CONFIGDIR, 'user_shortcuts')
    before = write(path, {'shortcuts': {'&Save': 'Ctrl+L'}})
    commands = [command('&Save', ['Ctrl+S'])]
    expected = {'info': {'version': 1}, 'commands': {'&Save': 'Ctrl+L'}}

    assert settings_upgrade.user_shortcuts(commands) == expected

    assert on_disk(path) == expected
    assert Path(path + '.bak').read_bytes() == before
    assert any('Upgraded ' + path + ' from version 0 to 1' in message for message in notices(caplog))

    after = Path(path).read_bytes()
    seen = len(notices(caplog))
    assert settings_upgrade.user_shortcuts(commands) == expected
    assert Path(path).read_bytes() == after
    assert len(notices(caplog)) == seen


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
def test_no_file_writes_none(qapp, clean_profile):
    # A new profile has no user_shortcuts, and reading it must not create one.
    path = os.path.join(constants.CONFIGDIR, 'user_shortcuts')

    assert settings_upgrade.user_shortcuts([command('&Save', ['Ctrl+S'])]) == {}

    assert not os.path.exists(path)


@pytest.mark.xfail(strict=True, raises=AttributeError, reason=BY_SHOWN_TEXT)
@pytest.mark.skipif(os.geteuid() == 0, reason='root writes to read-only files')
def test_read_only_file_is_converted_in_memory(qapp, clean_profile):
    # Synthetic: a file that can't be written to is converted in memory and left as it is.
    path = os.path.join(constants.CONFIGDIR, 'user_shortcuts')
    before = write(path, {'shortcuts': {'&Save': 'Ctrl+L'}})
    os.chmod(path, 0o444)
    try:
        assert settings_upgrade.user_shortcuts([command('&Save', ['Ctrl+S'])]) == {
            'commands': {'&Save': 'Ctrl+L'}}

        assert Path(path).read_bytes() == before
    finally:
        os.chmod(path, 0o644)
