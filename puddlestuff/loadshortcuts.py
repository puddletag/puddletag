import atexit
import copy
import difflib
import inspect
import json
import logging
import os
import re
import shutil
import tempfile

from PyQt6.QtCore import QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QDockWidget, QMenu, QMenuBar, QToolBar

from . import messages
from .constants import CONFIGDIR
from .puddleobjects import PuddleConfig, get_icon, open_resourcefile, settings_not_saved, write_atomic
from .translations import translate

__version__ = 41

SEPARATOR = 'separator'
ALWAYS = 'always'
menu_path = os.path.join(CONFIGDIR, 'menus')
shortcut_path = os.path.join(CONFIGDIR, 'shortcuts')


SHORTCUT_KEY = re.compile(r'shortcut(\d+)')


def write_file(path, text):
    """Writes text to path whole (write_atomic); returns whether it
    worked."""
    try:
        write_atomic(path, text, encoding='utf-8')
    except OSError as error:
        settings_not_saved(path, error)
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
    notes.append(f'{"/".join(path)}: kept your {mine!r}; the new version has {new!r}')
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
            elif (
                not path and SHORTCUT_KEY.fullmatch(key) and isinstance(mine[key], dict) and isinstance(new[key], dict)
            ):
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
        with open(path, 'rb') as f:
            write_atomic(f'{path}.bak', f.read())
    except OSError as e:
        logging.warning(QT_TRANSLATE_NOOP('Messages', "Left %s as it is: can't keep a copy of it (%s)"), path, e)
        return False
    return True


def replace_with_backup(path, resource, msg, *args, **kwargs):
    """Replaces path with the shipped resource, keeping the old file as
    path.bak, and logs msg, a warning whose arguments are path, this
    version, args and path again."""
    if keep_copy(path) and create_file(path, resource):
        logging.warning(msg, path, __version__, *args, path, **kwargs)


def check_file(path: str, resource: str) -> None:
    """Brings the config file at path up to this version's defaults in
    resource, keeping what the user changed. Never raises."""
    if not os.path.exists(path):
        create_file(path, resource)
        return
    new = shipped(resource)
    if new is None:
        logging.error(QT_TRANSLATE_NOOP('Messages', 'puddletag has no %s: left %s as it is'), resource, path)
        return
    try:
        with open(path, encoding='utf-8') as f:
            mine = json.load(f)
        version = int(mine['info']['version'])
    except OSError, ValueError, TypeError, KeyError:
        replace_with_backup(
            path,
            resource,
            QT_TRANSLATE_NOOP('Messages', "Replaced %s with version %d: it can't be read; the old file is %s.bak"),
        )
        return
    if version == __version__:
        try:
            check_merged(resource, mine)
        except (LookupError, TypeError, ValueError) as e:
            reason = repr(e) if isinstance(e, KeyError) else str(e)
            replace_with_backup(
                path,
                resource,
                QT_TRANSLATE_NOOP(
                    'Messages',
                    "Replaced %s with version %d: puddletag can't start with it (%s); the old file is %s.bak",
                ),
                reason,
            )
        return
    if version > __version__:
        messages.notice(
            QT_TRANSLATE_NOOP('Messages', "%s is version %d, newer than this puddletag's %d: left as it is"),
            path,
            version,
            __version__,
        )
        return
    base = shipped(resource, version)
    if base is None:
        replace_with_backup(
            path,
            resource,
            QT_TRANSLATE_NOOP(
                'Messages',
                'Replaced %s with version %d: version %d has no defaults to merge with; the old file is %s.bak',
            ),
            version,
        )
        return
    if without_info(mine) == without_info(base):
        if create_file(path, resource):
            logging.info(
                QT_TRANSLATE_NOOP('Messages', 'Replaced version %d file %s with version %d'), version, path, __version__
            )
        return
    try:
        merged, notes = merge_defaults(without_info(base), without_info(mine), without_info(new))
        merged = {'info': new['info'], **merged}
        check_merged(resource, merged)
    except Exception:  # noqa: BLE001  replace_with_backup logs it
        replace_with_backup(
            path,
            resource,
            QT_TRANSLATE_NOOP('Messages', 'Replaced %s with version %d: the merge failed; the old file is %s.bak'),
            exc_info=True,
        )
        return
    if keep_copy(path) and write_file(path, f'{json.dumps(merged, indent=2)}\n'):
        messages.notice(
            QT_TRANSLATE_NOOP('Messages', 'Merged your changes to %s into version %d; the old file is %s.bak'),
            path,
            __version__,
            path,
            extra={'details': '\n'.join(notes)},
        )


def create_files():
    """Brings both files up to date. A file still missing (its folder
    can't be written to) is made from the shipped one in a temporary
    folder, which menu_path or shortcut_path then point to."""
    global menu_path, shortcut_path
    check_file(menu_path, 'data:./menus')
    check_file(shortcut_path, 'data:./shortcuts')
    missing = [path for path in (menu_path, shortcut_path) if not os.path.exists(path)]
    if not missing:
        return
    folder = tempfile.mkdtemp(prefix='puddletag-')
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    if menu_path in missing:
        menu_path = os.path.join(folder, 'menus')
        write_atomic(menu_path, open_resourcefile('data:./menus').read(), encoding='utf-8')
    if shortcut_path in missing:
        shortcut_path = os.path.join(folder, 'shortcuts')
        write_atomic(shortcut_path, open_resourcefile('data:./shortcuts').read(), encoding='utf-8')


def get_menus(section, filepath=None):
    cparser = PuddleConfig()
    if not filepath:
        filepath = menu_path
    cparser.filename = filepath
    menus = []
    settings = cparser.data
    temp = settings[section]
    menus = [(z, temp[z]) for z in settings[f'{section}attrs']['order']]
    return menus


def menubar(menus, actions):
    names = [command_name(action) for action in actions]
    texts = [str(action.text()) for action in actions]

    menubar = QMenuBar()
    winmenu = None
    _menus = {}
    for title, actionlist in menus:
        menu = menubar.addMenu(translate('Menus', title))
        _menus[title] = [menu]
        if title == '&Windows':
            winmenu = menu
        for action in actionlist:
            if action in names or action in texts:
                shortcut = actions[names.index(action) if action in names else texts.index(action)]
                # A tool window's entry is its window's name; a command's is its own.
                tr_section = 'Dialogs' if isinstance(shortcut.parent(), QDockWidget) else 'Menus'
                shortcut.setText(translate(tr_section, action))
                menu.addAction(shortcut)
                _menus[title].append(shortcut)
            elif action == SEPARATOR:
                menu.addSeparator()
    return menubar, winmenu, _menus


def command_name(action):
    """The name a command's keys are saved under: the English name it was
    made with, the same in every language; its shown text when it has
    none (a third-party plugin's command)."""
    return action.objectName() or action.text()


def context_menu(section, actions, filepath=None):
    cparser = PuddleConfig(filepath)
    if not filepath:
        filepath = menu_path
        cparser.filename = filepath
    order = cparser.get(section, 'order', [])
    if not order:
        return
    names = [command_name(action) for action in actions]
    texts = [str(action.text()) for action in actions]
    menu = QMenu()
    for entry in order:
        if entry in names:
            menu.addAction(actions[names.index(entry)])
        elif translate('Menus', entry) in texts:
            menu.addAction(actions[texts.index(translate('Menus', entry))])
        elif entry == SEPARATOR:
            menu.addSeparator()
    return menu


def toolbar(groups, actions, controls=None):
    names = [command_name(action) for action in actions]
    texts = [str(action.text()) for action in actions]
    if controls:
        controls = dict([(f'widget-{z}', v) for z, v in controls.items()])
    toolbar = QToolBar(translate('Menus', 'Toolbar'))
    for name, actionlist in groups:
        for action in actionlist:
            if action in names:
                toolbar.addAction(actions[names.index(action)])
            elif action in texts:
                toolbar.addAction(actions[texts.index(action)])
            elif action in controls:
                toolbar.addWidget(controls[action])
        toolbar.addSeparator()
    return toolbar


def create_action(
    win,
    name,
    control,
    command,
    icon=None,
    enabled=ALWAYS,
    tooltip=None,
    shortcut=None,
    status=None,
    togglecheck=None,
    checkstate=None,
    icon_name=None,
):
    if icon or icon_name:
        action = QAction(get_icon(icon_name, icon), translate('Menus', name), win)
    else:
        action = QAction(translate('Menus', name), win)
    action.setObjectName(name)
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
