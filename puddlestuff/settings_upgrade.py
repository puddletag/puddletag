"""Upgrades puddletag.conf and tagsources.conf from the settings an older
puddletag saved. Each file has its own steps; tagsources.conf's run once
the language is loaded, as they read the labels in it.

Each step is numbered with the version it brings the file to; it gets
the file's settings as a dict and changes them in place. The file
records its version as info/version; a file without it is version 0.
Steps run once each, in order, on a copy: a step that raises is logged
and its changes dropped, and the steps after it still run. Never remove
or renumber a step: one no longer needed keeps its number and does
nothing."""

import json
import logging
import os
from collections import namedtuple
from copy import deepcopy

from PyQt6.QtCore import QT_TRANSLATE_NOOP, QFile, QTranslator
from PyQt6.QtGui import QKeySequence

from . import constants, messages
from . import loadshortcuts as ls
from .constants import CONFIGDIR, TRANSDIR
from .loadshortcuts import keep_copy
from .puddleobjects import PuddleConfig, get_languages, save_lock, settings_not_saved, write_atomic
from .translations import translate

INFO = 'info'
VERSION = 'version'

# As mainwin.tagsources.TAGSOURCE_CONFIG, which can't be imported before
# the language is loaded.
TAGSOURCE_CONFIG = os.path.join(CONFIGDIR, 'tagsources.conf')

# The built-in tag sources' preferences: {section: {the name each one's
# value is saved under: (its label's translation context, the English
# labels puddletag saved it under, newest first, the labels released
# translations gave it that the ones puddletag comes with no longer
# give)}}.
TAG_SOURCE_PREFERENCES = {
    'AcoustID': {
        'AcoustID Key': ('AcoustID', ['AcoustID Key'], []),
        'Minimum Score': ('AcoustID', ['Minimum Score'], []),
    },
    'Discogs.com': {
        'API Key': (
            'Discogs',
            [
                'API Key (your Discogs personal access token; stored as plain text)',
                'API Key (Stored as plain text. Leave empty to send none.)',
                'API Key (Stored as plain-text.Leave empty to use default.)',
            ],
            [
                'API Schlüssel (Wird als Text abgelegt. Freilassen für Standard.)',  # codespell:ignore als
                'API Sleutel (Bewaart als plain-text. Laat deze standaard leeg.)',  # codespell:ignore als,leeg
                'API ключ (Хранится как обычный текст. Оставьте пустым для ключа по умолчанию.)',
                'API-nyckel (Lagras som oformaterad text. Lämnas tom för standard.)',  # codespell:ignore som
                'Chave da API (Armazenada como texto.Deixe em branco para usar a padrão.)',
                'Clave API (Guardada en texto plano. Por defecto en blanco.)',
                'Clé API (Stockée en texte claire, laissez vide pour utiliser la valeur par défaut)',
                'Klíč API (Uloženo jako prostý text. Ponechejte prázdné pro výchozí.)',
            ],
        ),
        'Cover size to retrieve': (
            'Discogs',
            ['Cover size to retrieve'],
            ['Omslagsstorlek att hämta', 'Tamaho da capa para obter', 'Tamaño de la carátura a recuperar'],
        ),
        'Field to use for discogs_id': ('Discogs', ['Field to use for discogs_id'], []),
        'Retrieve Cover': ('Discogs', ['Retrieve Cover'], ['Hämta omslag']),
    },
    'MusicBrainz': {
        'Add the disambiguation comment to the album': (
            'MusicBrainz',
            ['Add the disambiguation comment to the album'],
            [],
        ),
        'Amount of images to retrieve:': (
            'MusicBrainz',
            ['Amount of images to retrieve:'],
            ['Antal omslag att hämta:'],
        ),
        'Cover size to retrieve:': (
            'MusicBrainz',
            ['Cover size to retrieve:'],
            ['Omslagsstorlek att hämta:', 'Tamaño de la carátura a recuperar:'],
        ),
        'Retrieve Cover': ('MusicBrainz', ['Retrieve Cover'], ['Hämtar omslag']),
    },
}

# Preferences whose entries under their old labels are removed once
# copied: a token no older puddletag sends.
MOVED = [('Discogs.com', 'API Key')]

CHECK_STATES = [
    ('autonumbering', 'count_by_group'),
    ('autonumbering', 'restart'),
    ('autonumbering', 'separator'),
    ('playlist', 'extinfo'),
    ('playlist', 'reldir'),
    ('playlist', 'windows_separator'),
]


def check_states_to_bools(settings):
    """Check boxes puddletag 2.5.0 saved as numbers (Qt's check states,
    0 or 2, and 0 or 1) become false or true."""
    for section, key in CHECK_STATES:
        values = settings.get(section)
        if isinstance(values, dict) and isinstance(values.get(key), int):
            values[key] = bool(values[key])


# (the version the step brings the file to, the step), in order.
STEPS = [
    (1, check_states_to_bools),
]


def bundled_translators():
    """A QTranslator for each translation puddletag comes with, by code;
    none is installed."""
    translators = []
    for _, path in sorted(get_languages([TRANSDIR]).items()):
        translator = QTranslator()
        if translator.load(path):
            translators.append(translator)
    return translators


def tag_source_preferences_by_name(settings):
    """The Tag Sources window saved each preference under its label in
    the language puddletag was shown in, so a value was lost when the
    language changed. Each built-in preference's value is copied to the
    name it is saved under now (its English label), found under the label
    in the language puddletag starts in, else under any of its labels in
    another language. The old entries stay, except the Discogs token's:
    no older puddletag sends it."""
    translators = bundled_translators()
    for section, preferences in TAG_SOURCE_PREFERENCES.items():
        values = settings.get(section)
        if not isinstance(values, dict):
            continue
        for name, (context, english, older) in preferences.items():
            candidates = [translate(context, label) for label in english]
            candidates.append(name)
            candidates.extend(english)
            for translator in translators:
                candidates.extend(translator.translate(context, label) for label in english)
            candidates.extend(older)
            candidates = [label for label in candidates if label]
            found = [label for label in candidates if label in values]
            if not found:
                continue
            values[name] = values[found[0]]
            if (section, name) in MOVED:
                for label in found:
                    if label != name:
                        values.pop(label, None)


# (the version the step brings the file to, the step), in order.
TAG_SOURCE_STEPS = [
    (1, tag_source_preferences_by_name),
]


COMMANDS = 'commands'
ACTION_SHORTCUTS = 'action_shortcuts'
OLD_SHORTCUTS = 'shortcuts'

# A command or action shortcut of the window, for reading an older
# user_shortcuts: name, the name its keys are saved under; section,
# COMMANDS or ACTION_SHORTCUTS; context, the translation context of its
# name ('Menus', 'Dialogs' for a tool window, None for an action
# shortcut); shown, the text it shows now; former, English texts it
# showed before (a key could be saved under them); defaults, its keys
# before the user's, as texts.
Command = namedtuple('Command', 'name section context shown former defaults')


def _normalized(key):
    return QKeySequence(key).toString()


def shipped_keys():
    """{command name: [the keys of each version of data/shortcuts the
    package keeps that has it, oldest first]}, each as a list of key
    texts."""
    keys = {}
    versions = [
        ls.shipped('data:./shortcuts', version)
        for version in range(1, ls.__version__)
        if QFile.exists(f'data:./shortcuts-{version}')
    ]
    versions.append(ls.shipped('data:./shortcuts'))
    for data in versions:
        if data is None:
            continue
        for section, entry in data.items():
            if not section.startswith('shortcut') or not isinstance(entry, dict) or 'name' not in entry:
                continue
            value = entry.get('shortcut', [])
            if isinstance(value, str):
                value = [value]
            elif not isinstance(value, list):
                value = []
            texts = [_normalized(key) for key in value if isinstance(key, str)]
            keys.setdefault(entry['name'], []).append([text for text in texts if text])
    return keys


def shortcuts_by_name(settings, commands, shipped=None):
    """user_shortcuts saved every command's keys under the text it showed,
    so they were lost when the language changed, and fixed a command on the
    key it had then. Moves what the user changed to the names
    puddletag saves them under now: the entries of the old shortcuts
    section of settings become its commands and action_shortcuts
    sections, for the commands (see Command), found under the name shown
    now, else under the English name, else under the name in any language
    puddletag comes with. An entry holding the keys its command came
    with, in any version the package keeps, or the first of them (2.x
    saved only that), is dropped: nothing was changed. An entry of no
    command is kept unless empty or unchanged, for a plugin turned off."""
    old = settings.pop(OLD_SHORTCUTS, None)
    if not isinstance(old, dict):
        return
    old = {key: value for key, value in old.items() if isinstance(key, str) and isinstance(value, str)}
    if shipped is None:
        shipped = shipped_keys()

    def parse(value):
        return tuple(key.toString() for key in QKeySequence.listFromString(value) if not key.isEmpty())

    def untouched(lists):
        forms = set()
        for keys in lists:
            keys = tuple(_normalized(key) for key in keys)
            forms.update((keys, keys[:1]))
        return forms

    translators = bundled_translators()
    result = {COMMANDS: {}, ACTION_SHORTCUTS: {}}
    claimed = set()
    for command in commands:
        texts = [command.shown, command.name, *command.former]
        if command.context is not None:
            for translator in translators:
                texts.extend(translator.translate(command.context, text) for text in [command.name, *command.former])
        texts = list(dict.fromkeys(text for text in texts if text))
        claimed.update(texts)
        if command.section == ACTION_SHORTCUTS:
            unchanged = {()}
        else:
            unchanged = untouched([command.defaults] + shipped.get(command.name, []))
        for text in texts:
            if text in old and parse(old[text]) not in unchanged:
                result[command.section][command.name] = '; '.join(parse(old[text]))
                break
    for text, value in old.items():
        if text in claimed:
            continue
        keys = parse(value)
        if keys and keys not in untouched(shipped.get(text, [])):
            result[COMMANDS][text] = '; '.join(keys)

    for section, entries in result.items():
        if not entries:
            continue
        current = settings.get(section)
        if not isinstance(current, dict):
            current = {}
        settings[section] = {**entries, **current}


def user_shortcuts(commands):
    """{section: {name: keys}} the user saved, from user_shortcuts,
    converted first if an older puddletag saved it (see
    shortcuts_by_name). {} when there's no file. Never raises."""
    if not os.path.exists(constants.USER_SHORTCUTS):
        return {}

    def step(settings):
        shortcuts_by_name(settings, commands)

    step.__name__ = 'shortcuts_by_name'
    upgrade(constants.USER_SHORTCUTS, [(1, step)])
    try:
        settings = json.loads(json.dumps(PuddleConfig(constants.USER_SHORTCUTS).data))
        if file_version(settings)[0] < 1:
            # A file that couldn't be saved, or whose step failed.
            try:
                converted = deepcopy(settings)
                shortcuts_by_name(converted, commands)
                settings = converted
            except Exception:
                logging.debug('user_shortcuts: converting it in memory failed', exc_info=True)
        return settings if isinstance(settings, dict) else {}
    except Exception:
        logging.debug(f"{constants.USER_SHORTCUTS}: can't be read", exc_info=True)
        return {}


def as_json(settings):
    # Settings are compared as text: True == 1 in Python.
    return json.dumps(settings, sort_keys=True)


def file_version(settings):
    """(the file's version, whether it could be read)."""
    info = settings.get(INFO)
    if not isinstance(info, dict):
        return (0, INFO not in settings)
    if VERSION not in info:
        return (0, True)
    try:
        return (int(info[VERSION]), True)
    except TypeError, ValueError:
        return (0, False)


def _write(path, settings, version):
    """Writes settings to path with version, info first; returns whether
    it worked."""
    info = dict(settings[INFO]) if isinstance(settings.get(INFO), dict) else {}
    info[VERSION] = version
    settings = {INFO: info, **{key: value for key, value in settings.items() if key != INFO}}
    try:
        write_atomic(path, json.dumps(settings, indent=2))
    except OSError as error:
        settings_not_saved(path, error)
        return False
    return True


def upgrade(path=None, steps=None):
    """Brings the settings file at path (puddletag.conf by default) up to
    the version of the last of steps (STEPS by default). Never raises."""
    if path is None:
        path = os.path.join(CONFIGDIR, 'puddletag.conf')
    if steps is None:
        steps = STEPS
    current = steps[-1][0] if steps else 0
    try:
        with save_lock(path):
            _upgrade(path, steps, current)
    except Exception:
        logging.warning(QT_TRANSLATE_NOOP('Messages', "Couldn't upgrade %s"), path, exc_info=True)


def upgrade_tag_sources():
    """Brings tagsources.conf up to the version of the last of
    TAG_SOURCE_STEPS. Run it once the language is loaded: a step reads
    the labels in it. Never raises."""
    upgrade(TAGSOURCE_CONFIG, TAG_SOURCE_STEPS)


def _upgrade(path, steps, current):
    settings = json.loads(json.dumps(PuddleConfig(path).data))
    version, readable = file_version(settings)
    if readable and version == current:
        return
    if readable and version > current:
        messages.notice(
            QT_TRANSLATE_NOOP('Messages', "%s is version %d, newer than this puddletag's %d: left as it is"),
            path,
            version,
            current,
        )
        return

    if not [section for section in settings if section != INFO]:
        logging.debug(f'{path}: new settings, at version {current}')
        _write(path, settings, current)
        return

    if not readable:
        logging.warning(
            QT_TRANSLATE_NOOP('Messages', "%s has a version puddletag can't read, %s: upgraded it from version 0"),
            path,
            repr(settings[INFO]),
        )

    upgraded = deepcopy(settings)
    for number, step in steps:
        if number <= version:
            continue
        name = getattr(step, '__name__', repr(step))
        logging.debug(f'{path}: upgrade step {number}, {name}')
        attempt = deepcopy(upgraded)
        try:
            step(attempt)
            # A result that can't be saved counts as a failure.
            attempt = json.loads(json.dumps(attempt))
        except Exception:
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages', 'Upgrade step %d of %s, %s, failed: the settings it changes are left as they were'
                ),
                number,
                path,
                name,
                exc_info=True,
            )
            continue
        upgraded = attempt

    changed = as_json(upgraded) != as_json(settings)
    if changed and not keep_copy(path):
        return
    if _write(path, upgraded, current) and changed:
        messages.notice(
            QT_TRANSLATE_NOOP('Messages', 'Upgraded %s from version %d to %d; the old file is %s.bak'),
            path,
            version,
            current,
            path,
        )
