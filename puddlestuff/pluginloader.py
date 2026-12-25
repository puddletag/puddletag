import configparser
import html
import logging
import os
import re
import sys
import traceback
from importlib import import_module
from os.path import exists

from PyQt6.QtCore import QT_TRANSLATE_NOOP, Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from . import messages
from . import plugins as plugins_package
from .constants import DIALOGS, FUNCTIONS, FUNCTIONS_NO_PREVIEW, MODULES, MUSICLIBS, PLUGINDIR, TAGSOURCE
from .puddleobjects import PuddleConfig, settings_not_saved, winsettings
from .translations import translate

NAME = 'name'
AUTHOR = 'author'
DESC = 'description'
PT_VERSION = 'puddletag_version'
VERSION = 'version'
INFO_SECTION = 'info'
MODULE_NAME = 'module'

PLUGIN_DIRS = [PLUGINDIR, os.path.join(os.path.dirname(__file__), 'plugins')]

PROPERTIES = [NAME, AUTHOR, DESC, PT_VERSION, VERSION]

FAILED, LOADED, OFF = 'failed', 'loaded', 'off'
# What the last load_plugins did with each plugin it found, by folder:
# (name, OFF | LOADED | FAILED, a failure's traceback, or its reason when the
# user can put it right, or '').
states = {}


def plugin_state(folder):
    """What the last load_plugins did with the plugin in this folder, as in
    states. A folder it didn't list (no info file, a broken one, a bundled
    plugin's name) counts as failed; None when no such folder exists."""
    if folder in states:
        return states[folder]
    if any(os.path.isdir(os.path.join(plugin_dir, folder)) for plugin_dir in PLUGIN_DIRS):
        return folder, FAILED, ''
    return None


# A value in quotes, or followed by a # comment, as plugins written for
# puddletag 2.5.0 and earlier (which read info files with configobj) may
# have it.
QUOTED = re.compile('(?:"""(.*)"""' "|'''(.*)'''" '|"([^"]*)"' "|'([^']*)')" r'\s*(?:#.*)?', re.S)


def info_value(value):
    """An info file's value without the quotes around it or a # comment
    after it."""
    quoted = QUOTED.fullmatch(value)
    if quoted:
        return next(text for text in quoted.groups() if text is not None)
    return re.sub(r'\s+#.*', '', value)


def read_info(path):
    """The [info] section of a plugin's info file as {key: value}, {}
    without one. Raises configparser.Error, OSError or
    UnicodeDecodeError when the file can't be read."""
    parser = configparser.RawConfigParser(delimiters=('=',))
    parser.optionxform = str  # plugins.txt: "all keys are case sensitive"
    with open(path, encoding='utf-8-sig') as f:
        parser.read_file(f)
    if not parser.has_section(INFO_SECTION):
        return {}
    return {key: info_value(value) for key, value in parser.items(INFO_SECTION)}


def get_plugins(plugindir):
    if not os.path.exists(plugindir):
        try:
            os.makedirs(plugindir)
        except OSError as error:
            settings_not_saved(plugindir, error)
            return []
    infos = []
    try:
        modules = os.listdir(plugindir)
    except OSError as error:
        logging.warning(
            QT_TRANSLATE_NOOP('Messages', "Couldn't read the plugin folder %s: %s"),
            plugindir,
            error.strerror,
            exc_info=True,
            extra={'expected': True},
        )
        return []
    bundled = os.listdir(os.path.dirname(plugins_package.__file__))
    for module in modules:
        if plugindir == PLUGINDIR and module in bundled:
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages', "Plugin %s not loaded: a plugin that comes with puddletag has its folder's name"
                ),
                module,
            )
            continue
        info_path = os.path.join(plugindir, module, 'info')
        if not exists(info_path):
            continue
        try:
            info = read_info(info_path)
        except (configparser.Error, OSError, UnicodeDecodeError) as error:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', "Plugin %s not loaded: its info file can't be read (%s)"), module, error
            )
            continue
        values = [info.get(prop, '') for prop in PROPERTIES]

        missing = sorted(prop for prop, value in zip(PROPERTIES, values) if not value)
        if missing:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', 'Plugin %s not loaded: its info file lacks %s'),
                module,
                ', '.join(missing),
            )
            continue
        d = dict(list(zip(PROPERTIES, values)))
        d[MODULE_NAME] = module
        infos.append(d)
    return infos


def load_plugins(plugins=None, parent=None):
    [sys.path.insert(0, d) for d in PLUGIN_DIRS]
    # Plugins are imported as puddlestuff.plugins.<dir>, so the user's
    # plugin folder has to be on that package's path to be found.
    if PLUGINDIR not in plugins_package.__path__:
        plugins_package.__path__.append(PLUGINDIR)
    cparser = PuddleConfig()
    to_load = cparser.get('plugins', 'to_load', [])
    functions = {}
    tagsources = []
    dialogs = []
    musiclibs = []
    modules = []
    functions_no_preview = []

    if plugins is None:
        plugins = []
        [plugins.extend(get_plugins(d)) for d in PLUGIN_DIRS]

    plugins.sort(key=lambda d: d.get(NAME, ''))

    plugin_actions = {
        'functions': functions.update,
        'functions_no_preview': functions_no_preview.extend,
        'tagsources': tagsources.extend,
        'dialogs': dialogs.extend,
        'musiclibs': musiclibs.extend,
    }

    states.clear()
    for plugin in plugins:
        folder = plugin[MODULE_NAME]
        if folder in to_load:
            try:
                module = import_module('puddlestuff.plugins.' + folder)
                for attribute, action in plugin_actions.items():
                    if hasattr(module, attribute):
                        action(getattr(module, attribute))
                modules.append(module)
                states[folder] = (plugin[NAME], LOADED, '')
            except Exception as e:
                states[folder] = (plugin[NAME], FAILED, str(e) if messages.expected(e) else traceback.format_exc())
                logging.warning(
                    QT_TRANSLATE_NOOP('Messages', 'Plugin %s not loaded: %s'),
                    plugin[NAME],
                    e,
                    exc_info=True,
                    extra={'expected': messages.expected(e)},
                )
        else:
            states[folder] = (plugin[NAME], OFF, '')

    for d in PLUGIN_DIRS:
        del sys.path[0]

    return {
        FUNCTIONS: functions,
        TAGSOURCE: tagsources,
        DIALOGS: dialogs,
        MUSICLIBS: musiclibs,
        MODULES: modules,
        FUNCTIONS_NO_PREVIEW: functions_no_preview,
    }


class InfoWidget(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setWordWrap(True)

    def changeInfo(self, info):
        labels = [
            translate('Plugin Settings', 'Name'),
            translate('Plugin Settings', 'Author'),
            translate('Plugin Settings', 'Description'),
            translate('Plugin Settings', 'Version'),
        ]
        properties = [NAME, AUTHOR, DESC, VERSION]

        text = '<br />'.join(
            ['<b>%s:</b> %s' % (disp, html.escape(info[prop])) for disp, prop in zip(labels, properties)]
        )
        self.setText(text)


class PluginConfig(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        winsettings('pluginconfig', self)
        self._listbox = QListWidget()
        info_display = InfoWidget()

        hbox = QHBoxLayout()
        hbox.addWidget(self._listbox, 0)
        hbox.addWidget(info_display, 1)

        vbox = QVBoxLayout()
        vbox.addLayout(hbox)
        vbox.addWidget(QLabel(translate('Plugin Settings', '<b>Loading/unloading plugins requires a restart.</b>')))
        self.setLayout(vbox)

        plugins = []
        [plugins.extend(get_plugins(d)) for d in PLUGIN_DIRS]

        cparser = PuddleConfig()
        to_load = cparser.get('plugins', 'to_load', [])
        plugins.sort(key=lambda d: d.get(NAME, ''))
        for plugin in plugins:
            item = QListWidgetItem()
            item.setText(plugin[NAME])
            if plugin[MODULE_NAME] in to_load:
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setCheckState(Qt.CheckState.Unchecked)
            item.plugin = plugin
            self._listbox.addItem(item)

        self._listbox.currentItemChanged.connect(lambda item, previous: info_display.changeInfo(item.plugin))

    def get_to_load(self):
        to_load = []
        for row in range(self._listbox.count()):
            item = self._listbox.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                to_load.append(item.plugin[MODULE_NAME])
        return to_load

    def applySettings(self, control=None):
        to_load = self.get_to_load()
        cparser = PuddleConfig()
        cparser.set('plugins', 'to_load', to_load)
