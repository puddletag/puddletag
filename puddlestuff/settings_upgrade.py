"""Upgrades puddletag.conf from the settings an older puddletag saved.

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
from copy import deepcopy

from PyQt6.QtCore import QT_TRANSLATE_NOOP

from . import messages
from .constants import CONFIGDIR
from .loadshortcuts import keep_copy
from .puddleobjects import PuddleConfig, save_lock, write_atomic

INFO = 'info'
VERSION = 'version'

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
    except (TypeError, ValueError):
        return (0, False)


def _write(path, settings, version):
    """Writes settings to path with version, info first; returns whether
    it worked."""
    info = dict(settings[INFO]) if isinstance(settings.get(INFO), dict) else {}
    info[VERSION] = version
    settings = {INFO: info, **{key: value for key, value in settings.items() if key != INFO}}
    try:
        write_atomic(path, json.dumps(settings, indent=2))
    except OSError:
        logging.warning(QT_TRANSLATE_NOOP('Messages', "Couldn't write the upgraded %s: left it as it was"), path,
                        exc_info=True)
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


def _upgrade(path, steps, current):
    settings = json.loads(json.dumps(PuddleConfig(path).data))
    version, readable = file_version(settings)
    if readable and version == current:
        return
    if readable and version > current:
        messages.notice(QT_TRANSLATE_NOOP(
            'Messages', "%s is version %d, newer than this puddletag's %d: left as it is"),
            path, version, current)
        return

    if not [section for section in settings if section != INFO]:
        logging.debug(f'{path}: new settings, at version {current}')
        _write(path, settings, current)
        return

    if not readable:
        logging.warning(QT_TRANSLATE_NOOP(
            'Messages', "%s has a version puddletag can't read, %s: upgraded it from version 0"),
            path, repr(settings[INFO]))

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
            logging.warning(QT_TRANSLATE_NOOP(
                'Messages', 'Upgrade step %d of %s, %s, failed: the settings it changes are left as they were'),
                number, path, name, exc_info=True)
            continue
        upgraded = attempt

    changed = as_json(upgraded) != as_json(settings)
    if changed and not keep_copy(path):
        return
    if _write(path, upgraded, current) and changed:
        messages.notice(QT_TRANSLATE_NOOP(
            'Messages', 'Upgraded %s from version %d to %d; the old file is %s.bak'),
            path, version, current, path)
