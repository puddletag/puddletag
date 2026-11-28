# -*- coding: utf-8 -*-
import copy
import difflib
import inspect
import json
import logging
import os
import re
import shutil
import tempfile

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QMenuBar, QToolBar

from .constants import CONFIGDIR
from .puddleobjects import PuddleConfig, get_icon, open_resourcefile
from .translations import translate

__version__ = 35

files = [open_resourcefile(filename)
         for filename in ['data:./caseconversion.action', 'data:./standard.action']]

SEPARATOR = 'separator'
ALWAYS = 'always'
menu_path = os.path.join(CONFIGDIR, 'menus')
shortcut_path = os.path.join(CONFIGDIR, 'shortcuts')


SHORTCUT_KEY = re.compile(r'shortcut(\d+)')


def write_file(path, text):
    """Writes text to path through a temporary file, so that the old file
    stays whole if the write fails, and a link stays a link. Returns whether
    it worked."""
    real = os.path.realpath(path)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real))
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        if os.path.exists(real):
            shutil.copymode(real, tmp)
        else:
            os.chmod(tmp, 0o644)
        os.replace(tmp, real)
    except OSError:
        logging.exception(f"Couldn't write {path}")
        if tmp is not None and os.path.exists(tmp):
            os.remove(tmp)
        return False
    return True


def create_file(path, resource):
    return write_file(path, open_resourcefile(resource).read())


def shipped(resource, version=None):
    """The defaults in resource, or those of an older version, or None if
    the package has no such file."""
    if version is not None:
        resource = f'{resource}-{version}'
    text = open_resourcefile(resource).read()
    return json.loads(text) if text else None


def without_info(data):
    return {key: value for key, value in data.items() if key != 'info'}


def merge_defaults(base, mine, new):
    """Merges the user's file into this version's defaults: base is the
    defaults of the user's version, mine the user's file, new this version's
    defaults, all without their `info` sections. Returns the merged data and
    a list of the cases where the user's change met the new version's. None
    of the arguments changes."""
    notes = []
    return _merge((), base, mine, new, notes), notes


def _merge(path, base, mine, new, notes):
    if mine == base:
        return copy.deepcopy(new)
    if new == base or mine == new:
        return copy.deepcopy(mine)
    if isinstance(base, dict) and isinstance(mine, dict) and isinstance(new, dict):
        return _merge_dicts(path, base, mine, new, notes)
    if isinstance(base, list) and isinstance(mine, list) and isinstance(new, list):
        return _merge_lists(base, mine, new)
    notes.append(f"{'/'.join(path)}: kept your {mine!r}; the new version has {new!r}")
    return copy.deepcopy(mine)


def _merge_dicts(path, base, mine, new, notes):
    merged = {}
    moved = []
    for key in list(new) + [key for key in mine if key not in new]:
        here = path + (key,)
        name = '/'.join(here)
        if key in base:
            if key in mine and key in new:
                merged[key] = _merge(here, base[key], mine[key], new[key], notes)
            elif key in new:
                if new[key] != base[key]:
                    notes.append(f'{name}: kept your removal; the new version changed it')
            elif mine[key] != base[key]:
                notes.append(f'{name}: the new version removed it; your changes to it are only in the backup')
        elif key in mine and key in new:
            if mine[key] == new[key]:
                merged[key] = copy.deepcopy(mine[key])
            elif (not path and SHORTCUT_KEY.fullmatch(key)
                  and isinstance(mine[key], dict) and isinstance(new[key], dict)):
                merged[key] = copy.deepcopy(new[key])
                moved.append((key, mine[key]))
            else:
                for empty in ({}, []):
                    if isinstance(mine[key], type(empty)) and isinstance(new[key], type(empty)):
                        merged[key] = _merge(here, empty, mine[key], new[key], notes)
                        break
                else:
                    notes.append(f'{name}: kept your {mine[key]!r}; the new version has {new[key]!r}')
                    merged[key] = copy.deepcopy(mine[key])
        else:
            merged[key] = copy.deepcopy(mine[key] if key in mine else new[key])
    for key, value in moved:
        last = max(int(SHORTCUT_KEY.fullmatch(other).group(1)) for other in merged if SHORTCUT_KEY.fullmatch(other))
        merged[f'shortcut{last + 1}'] = copy.deepcopy(value)
        notes.append(f'{key}: the new version adds its own {key}; yours is now shortcut{last + 1}')
    return merged


def _merge_lists(base, mine, new):
    # Names the new version dropped go, wherever the user put them.
    dropped = {item for item in base if item != SEPARATOR and item not in new}
    mine = [item for item in mine if item not in dropped]
    kept = {}
    for i, j, size in difflib.SequenceMatcher(None, base, mine, autojunk=False).get_matching_blocks():
        kept.update((i + k, j + k) for k in range(size))
    unknown = set(mine) | set(base)
    removed = set()
    inserts = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, new, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        removed.update(kept[i] for i in range(i1, i2) if base[i] == SEPARATOR and i in kept)
        items = [item for item in new[j1:j2] if item == SEPARATOR or item not in unknown]
        if not items:
            continue
        inside = [kept[i] for i in range(i1, i2) if i in kept]
        before = [kept[i] + 1 for i in range(i1 - 1, -1, -1) if i in kept]
        after = [kept[i] for i in range(i2, len(base)) if i in kept]
        # Before the user's first item of the ones replaced, else after the
        # nearest earlier one, else before the nearest later one.
        position = min(inside) if inside else before[0] if before else after[0] if after else len(mine)
        inserts.setdefault(position, []).extend(items)
    merged = []
    for position, item in enumerate(mine):
        merged.extend(inserts.get(position, []))
        if position not in removed:
            merged.append(item)
    merged.extend(inserts.get(len(mine), []))
    return merged


def check_merged(resource, merged):
    """Raises if puddletag couldn't start with the merged file."""
    if os.path.basename(resource) == 'menus':
        if '&Windows' not in merged['menuattrs']['order']:
            raise ValueError('the menus lack &Windows')
        for title in merged['menuattrs']['order']:
            if not isinstance(merged['menu'][title], list):
                raise ValueError(f'menu {title} is not a list')
        for group in merged['toolbarattrs']['order']:
            if not isinstance(merged['toolbar'][group], list):
                raise ValueError(f'toolbar group {group} is not a list')
    else:
        for key, entry in merged.items():
            if key.startswith('shortcut'):
                inspect.signature(create_action).bind(None, **entry)


def keep_copy(path):
    """Copies path to path.bak; returns whether it worked."""
    try:
        shutil.copyfile(path, path + '.bak')
    except OSError as e:
        logging.warning(f"Left {path} as it is: can't keep a copy of it ({e})")
        return False
    return True


def replace_with_backup(path, resource, reason):
    if keep_copy(path) and create_file(path, resource):
        message = f'Replaced {path} with version {__version__}: {reason}; the old file is {path}.bak'
        print(message)
        logging.warning(message)


def check_file(path: str, resource: str) -> None:
    """Brings the config file at path up to this version's defaults in
    resource, keeping what the user changed. Never raises."""
    if not os.path.exists(path):
        create_file(path, resource)
        return
    new = shipped(resource)
    if new is None:
        logging.error(f'puddletag has no {resource}: left {path} as it is')
        return
    try:
        with open(path, encoding='utf-8') as f:
            mine = json.load(f)
        version = int(mine['info']['version'])
    except (OSError, ValueError, TypeError, KeyError):
        replace_with_backup(path, resource, "it can't be read")
        return
    if version == __version__:
        return
    if version > __version__:
        logging.warning(f"{path} is version {version}, newer than this puddletag's {__version__}: left as it is")
        return
    base = shipped(resource, version)
    if base is None:
        replace_with_backup(path, resource, f'version {version} has no defaults to merge with')
        return
    if without_info(mine) == without_info(base):
        print(f'Replacing version {version} config file {path} with newer version')
        create_file(path, resource)
        return
    try:
        merged, notes = merge_defaults(without_info(base), without_info(mine), without_info(new))
        merged = {'info': new['info'], **merged}
        check_merged(resource, merged)
    except Exception:
        logging.exception(f"Couldn't merge your changes to {path}")
        replace_with_backup(path, resource, 'the merge failed')
        return
    if keep_copy(path) and write_file(path, json.dumps(merged, indent=2) + '\n'):
        message = f'Merged your changes to {path} into version {__version__}; the old file is {path}.bak'
        print(message)
        logging.warning(message)
        for note in notes:
            logging.warning(f'{path}: {note}')


def create_files():
    check_file(menu_path, 'data:./menus')
    check_file(shortcut_path, 'data:./shortcuts')


def get_menus(section, filepath=None):
    cparser = PuddleConfig()
    if not filepath:
        filepath = menu_path
    cparser.filename = filepath
    menus = []
    settings = cparser.data
    temp = settings[section]
    menus = [(z, temp[z]) for z in settings[section + 'attrs']['order']]
    return menus


def menubar(menus, actions):
    texts = [str(action.text()) for action in actions]

    menubar = QMenuBar()
    winmenu = None
    _menus = {}
    for title, actionlist in menus:
        menu = menubar.addMenu(translate("Menus", title))
        _menus[title] = [menu]
        if title == '&Windows':
            winmenu = menu
            tr_section = 'Dialogs'
        else:
            tr_section = 'Menus'
        for action in actionlist:
            if action in texts:
                shortcut = actions[texts.index(action)]
                shortcut.setText(translate(tr_section, action))
                menu.addAction(shortcut)
                _menus[title].append(shortcut)
            elif action == SEPARATOR:
                menu.addSeparator()
    return menubar, winmenu, _menus


def context_menu(section, actions, filepath=None):
    cparser = PuddleConfig(filepath)
    if not filepath:
        filepath = menu_path
        cparser.filename = filepath
    order = [translate('Menus', z) for z in cparser.get(section, 'order', [])]
    if not order:
        return
    texts = [str(action.text()) for action in actions]
    menu = QMenu()
    for action in order:
        if action in texts:
            menu.addAction(actions[texts.index(action)])
        elif action == SEPARATOR:
            menu.addSeparator()
    return menu


def toolbar(groups, actions, controls=None):
    texts = [str(action.text()) for action in actions]
    if controls:
        controls = dict([('widget-' + z, v) for z, v in controls.items()])
    toolbar = QToolBar('Toolbar')
    for name, actionlist in groups:
        for action in actionlist:
            if action in texts:
                toolbar.addAction(actions[texts.index(action)])
            elif action in controls:
                toolbar.addWidget(controls[action])
        toolbar.addSeparator()
    return toolbar


def create_action(win, name, control, command, icon=None, enabled=ALWAYS,
                  tooltip=None, shortcut=None, status=None, togglecheck=None,
                  checkstate=None, icon_name=None):
    if icon or icon_name:
        action = QAction(get_icon(icon_name, icon), name, win)
    else:
        action = QAction(name, win)
    action.setEnabled(False)

    if shortcut:
        try:
            action.setShortcut(shortcut)
        except TypeError:
            action.setShortcuts(shortcut)

    if tooltip:
        action.setToolTip(translate('Menus', tooltip))

    if togglecheck is not None:
        action.setCheckable(True)
        checked = int(checkstate)
        action.setChecked(bool(checked))

    action.togglecheck = togglecheck
    action.enabled = enabled
    action.command = command
    action.control = control
    action.status = status

    return action


def get_actions(parent, filepath=None):
    cparser = PuddleConfig()
    if not filepath:
        filepath = shortcut_path
    cparser.filename = filepath
    setting = cparser.data
    actions = []
    for section in cparser.sections():
        if section.startswith('shortcut'):
            values = dict([(str(k), v) for k, v in setting[section].items()])
            actions.append(create_action(parent, **values))
    return actions
