"""Keys an earlier puddletag saved in Edit > Preferences > Shortcuts,
read by this one (preferences.txt, menus.txt): found again whatever the
language they were saved in, and those that were the commands' own keys
then follow this version's. The saved files are synthetic, in the format
each version wrote: 2.5.0 saved every command's first key under the name
it showed, "" for none; 3.0.0b1 all of its keys."""
import json
import os
from pathlib import Path

import pytest

import puddlestuff
from puddlestuff import constants
from test_shortcut_settings import keys, language as language

pytestmark = pytest.mark.ui

DATA = Path(puddlestuff.__file__).parent / 'data'
USER_SHORTCUTS = os.path.join(constants.CONFIGDIR, 'user_shortcuts')
# What fails until this version reads user_shortcuts by name.
BY_SHOWN_TEXT = ("user_shortcuts keeps every command's keys under the text it shows, "
                 "and an older file isn't converted")


def saved_by_an_earlier_version(entries, version=None):
    """Writes user_shortcuts as puddletag 2.5.0 or 3.0.0b1 left it: entries
    {shown text: keys} in its shortcuts section, no version. With version
    (33 for 2.5.0, 36 for 3.0.0b1) the menus and shortcuts files it
    installed too."""
    with open(USER_SHORTCUTS, 'w', encoding='utf-8') as f:
        json.dump({'shortcuts': entries}, f, indent=2)
    for name in ('menus', 'shortcuts') if version else ():
        text = (DATA / f'{name}-{version}').read_text(encoding='utf-8')
        with open(os.path.join(constants.CONFIGDIR, name), 'w', encoding='utf-8') as f:
            f.write(text)


@pytest.fixture
def saved_by_3_0_0b1(clean_profile):
    """Part of what 3.0.0b1 saves after Ctrl+P moved to Preferences (synthetic)."""
    saved_by_an_earlier_version({'&Increase Font': 'Ctrl+Shift++', '&Paste': 'Ctrl+V; Shift+Ins',
                                 '&Play': '', '&Preferences': 'Ctrl+P', '&Save': 'Ctrl+S'}, 36)


@pytest.fixture
def saved_in_russian(clean_profile, translation):
    saved_by_an_earlier_version({translation('ru_RU', 'Menus', '&Properties'): 'Ctrl+7',
                                 translation('ru_RU', 'Menus', 'Select &All'): 'Ctrl+A'}, 33)


@pytest.fixture
def saved_in_english(clean_profile, language):
    saved_by_an_earlier_version({'&Properties': 'Ctrl+7'})
    language({('Menus', '&Properties'): 'Synthetic properties'})


@pytest.fixture
def saved_in_the_start_language(clean_profile, language):
    saved_by_an_earlier_version({'Synthetic properties': 'Ctrl+7'})
    language({('Menus', '&Properties'): 'Synthetic properties'})


@pytest.fixture
def saved_in_both_languages(clean_profile, language):
    saved_by_an_earlier_version({'&Properties': 'Ctrl+8', 'Synthetic properties': 'Ctrl+7'})
    language({('Menus', '&Properties'): 'Synthetic properties'})


@pytest.fixture
def saved_in_preview_mode(clean_profile):
    saved_by_an_earlier_version({'Disabl&e Preview Mode': 'Ctrl+L', 'Enabl&e Preview Mode': 'Ctrl+Shift+P'})


@pytest.fixture
def read_only_keys(clean_profile):
    """The saved bytes of a user_shortcuts without write permission."""
    saved_by_an_earlier_version({'&Properties': 'Ctrl+7'})
    data = Path(USER_SHORTCUTS).read_bytes()
    os.chmod(USER_SHORTCUTS, 0o444)
    try:
        yield data
    finally:
        os.chmod(USER_SHORTCUTS, 0o644)


@pytest.mark.xfail(strict=True, reason=BY_SHOWN_TEXT)
def test_keys_3_0_0b1_saved_unchanged_follow_this_versions(saved_by_3_0_0b1, mainwin, user):
    # menus.txt: "Increase Font Size (Ctrl+=) ... Ctrl+Shift++ does it too",
    # "Paste (Ctrl+V)", "Play (Ctrl+P)", "Save (Ctrl+S)". Today Increase Font
    # keeps only Ctrl+Shift++.
    names = ('&Increase Font', '&Paste', '&Play', '&Preferences', '&Save')
    assert {name: keys(user, name) for name in names} == {
        '&Increase Font': ['Ctrl+=', 'Ctrl+Shift++'], '&Paste': ['Ctrl+V', 'Shift+Ins'],
        '&Play': [], '&Preferences': ['Ctrl+P'], '&Save': ['Ctrl+S']}


@pytest.mark.xfail(strict=True, reason=BY_SHOWN_TEXT)
def test_keys_saved_in_russian_are_found_in_english(saved_in_russian, mainwin, user):
    # preferences.txt: "With this panel you can edit the keyboard shortcuts of
    # any menu item in puddletag." Today Properties has no key.
    assert keys(user, '&Properties') == ['Ctrl+7']
    assert keys(user, 'Select &All') == ['Ctrl+A']


@pytest.mark.xfail(strict=True, reason=BY_SHOWN_TEXT)
def test_keys_saved_in_english_are_found_in_another_language(saved_in_english, mainwin, user):
    # preferences.txt: the same sentence. Today Properties has no key.
    assert keys(user, 'Synthetic properties') == ['Ctrl+7']


def test_keys_saved_in_the_language_puddletag_starts_in(saved_in_the_start_language, mainwin, user):
    # preferences.txt: the same sentence.
    assert keys(user, 'Synthetic properties') == ['Ctrl+7']


def test_entry_in_the_language_puddletag_starts_in_wins(saved_in_both_languages, mainwin, user):
    # Synthetic: two entries for one command, which a file written in one
    # language and then another can hold. The docs are silent; the entry in
    # the language of the window wins.
    assert keys(user, 'Synthetic properties') == ['Ctrl+7']


@pytest.mark.xfail(strict=True, reason=BY_SHOWN_TEXT)
def test_key_saved_while_preview_mode_was_on(saved_in_preview_mode, mainwin, user):
    # menus.txt: "Enable Preview Mode: Enables/Disables preview mode." Its
    # command is one, whatever its text says; today the key saved while the
    # mode was on is lost and Ctrl+Shift+P comes back.
    assert keys(user, 'Enabl&e Preview Mode') == ['Ctrl+L']


@pytest.mark.skipif(os.geteuid() == 0, reason='root can write a read-only file')
def test_read_only_file_keeps_its_keys(read_only_keys, mainwin, user):
    # menus.txt: "a file without write permission is left as it is, and the
    # save fails."
    assert keys(user, '&Properties') == ['Ctrl+7']
    assert Path(USER_SHORTCUTS).read_bytes() == read_only_keys
