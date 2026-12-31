"""
Contains objects used throughout puddletag
"""

import errno
import hashlib
import html
import json
import logging
import os
import re
import secrets
import stat
import time
from bisect import bisect_left, insort_left  # for unique function.
from collections import defaultdict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from copy import copy, deepcopy
from functools import partial, total_ordering
from glob import glob
from io import StringIO
from itertools import groupby  # for unique function.
from typing import Any, NamedTuple

from PyQt6 import sip
from PyQt6.QtCore import (
    QT_TRANSLATE_NOOP,
    QBuffer,
    QByteArray,
    QCollator,
    QDeadlineTimer,
    QDir,
    QEvent,
    QEventLoop,
    QFile,
    QIODevice,
    QKeyCombination,
    QLocale,
    QLockFile,
    QMimeData,
    QObject,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QAction, QIcon, QImage, QKeySequence, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtSvgWidgets import QGraphicsSvgItem
from PyQt6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import audioinfo, constants, http, messages, steps
from .audioinfo import DATA, DEFAULT_COVER, DESCRIPTION, IMAGETYPE, INFOTAGS, get_mime
from .constants import ACTIONDIR, CONFIGDIR
from .translations import translate

# The cover formats Copy and Paste carry as the original bytes.
COVER_MIMES = ('image/jpeg', 'image/png')

# Parameters for string distance function.
# Words that can be moved to the end of a string using a comma.
SD_END_WORDS = ['the', 'a', 'an']
# Reduced weights for certain portions of the string.
SD_PATTERNS = [
    (r'^the ', 0.1),
    (r'[\[\(]?(ep|single)[\]\)]?', 0.0),
    (r'[\[\(]?(featuring|feat|ft)[\. :].+', 0.1),
    (r'\(.*?\)', 0.3),
    (r'\[.*?\]', 0.3),
    (r'(, )?(pt\.|part) .+', 0.2),
]

imagetypes = [
    (translate('Cover Type', 'Other'), translate('Cover Type', 'O')),
    (translate('Cover Type', 'File Icon'), translate('Cover Type', 'I')),
    (translate('Cover Type', 'Other File Icon'), translate('Cover Type', 'OI')),
    (translate('Cover Type', 'Cover (front)'), translate('Cover Type', 'CF')),
    (translate('Cover Type', 'Cover (back)'), translate('Cover Type', 'CB')),
    (translate('Cover Type', 'Leaflet page'), translate('Cover Type', 'LF')),
    (translate('Cover Type', 'Media (e.g. label side of CD)'), translate('Cover Type', 'M')),
    (translate('Cover Type', 'Lead artist'), translate('Cover Type', 'LA')),
    (translate('Cover Type', 'Artist'), translate('Cover Type', 'A')),
    (translate('Cover Type', 'Conductor'), translate('Cover Type', 'C')),
    (translate('Cover Type', 'Band'), translate('Cover Type', 'B')),
    (translate('Cover Type', 'Composer'), translate('Cover Type', 'CP')),
    (translate('Cover Type', 'Lyricist'), translate('Cover Type', 'L')),
    (translate('Cover Type', 'Recording Location'), translate('Cover Type', 'RL')),
    (translate('Cover Type', 'During recording'), translate('Cover Type', 'DR')),
    (translate('Cover Type', 'During performance'), translate('Cover Type', 'DP')),
    (translate('Cover Type', 'Movie/video screen capture'), translate('Cover Type', 'MC')),
    (translate('Cover Type', 'A bright coloured fish'), translate('Cover Type', 'F')),
    (translate('Cover Type', 'Illustration'), translate('Cover Type', 'P')),
    (translate('Cover Type', 'Band/artist logotype'), translate('Cover Type', 'BL')),
    (translate('Cover Type', 'Publisher/Studio logotype'), translate('Cover Type', 'PL')),
]


def trans_imagetypes():
    global imagetypes
    imagetypes = [
        (translate('Cover Type', 'Other'), translate('Cover Type', 'O')),
        (translate('Cover Type', 'File Icon'), translate('Cover Type', 'I')),
        (translate('Cover Type', 'Other File Icon'), translate('Cover Type', 'OI')),
        (translate('Cover Type', 'Cover (front)'), translate('Cover Type', 'CF')),
        (translate('Cover Type', 'Cover (back)'), translate('Cover Type', 'CB')),
        (translate('Cover Type', 'Leaflet page'), translate('Cover Type', 'LF')),
        (translate('Cover Type', 'Media (e.g. label side of CD)'), translate('Cover Type', 'M')),
        (translate('Cover Type', 'Lead artist'), translate('Cover Type', 'LA')),
        (translate('Cover Type', 'Artist'), translate('Cover Type', 'A')),
        (translate('Cover Type', 'Conductor'), translate('Cover Type', 'C')),
        (translate('Cover Type', 'Band'), translate('Cover Type', 'B')),
        (translate('Cover Type', 'Composer'), translate('Cover Type', 'CP')),
        (translate('Cover Type', 'Lyricist'), translate('Cover Type', 'L')),
        (translate('Cover Type', 'Recording Location'), translate('Cover Type', 'RL')),
        (translate('Cover Type', 'During recording'), translate('Cover Type', 'DR')),
        (translate('Cover Type', 'During performance'), translate('Cover Type', 'DP')),
        (translate('Cover Type', 'Movie/video screen capture'), translate('Cover Type', 'MC')),
        (translate('Cover Type', 'A bright coloured fish'), translate('Cover Type', 'F')),
        (translate('Cover Type', 'Illustration'), translate('Cover Type', 'P')),
        (translate('Cover Type', 'Band/artist logotype'), translate('Cover Type', 'BL')),
        (translate('Cover Type', 'Publisher/Studio logotype'), translate('Cover Type', 'PL')),
    ]


class CoverButton(QPushButton):
    currentIndexChanged = pyqtSignal(int, name='currentIndexChanged')

    def __init__(self, *args):
        QPushButton.__init__(self, *args)
        menu = QMenu(self)

        def create(title, short, index):
            text = f'[{short}] {title}'
            action = QAction(text, self)
            action.triggered.connect(lambda: self.setCurrentIndex(index))
            return action

        actions = [create(title, short, index) for index, (title, short) in enumerate(imagetypes)]

        list(map(menu.addAction, actions))
        self.setMenu(menu)
        self.setCurrentIndex(3)

    def setCurrentIndex(self, index):
        try:
            self.setText(imagetypes[index][1])
        except IndexError:
            self.setText(imagetypes[DEFAULT_COVER][1])
        self.currentIndexChanged.emit(index)
        self._index = index

    def currentIndex(self):
        return self._index


# How long a save waits for another puddletag's save of the same file.
LOCK_WAIT_MS = 5000


@contextmanager
def save_lock(filename):
    """Held from a save's read of filename to its rename: another
    puddletag saving the file meanwhile waits, then reads what this one
    wrote. After LOCK_WAIT_MS it goes on without the lock, and logs it."""
    lock = QLockFile(f'{os.path.realpath(filename)}.lock')
    if not lock.tryLock(LOCK_WAIT_MS) and lock.error() == QLockFile.LockError.LockFailedError:
        #: %d is always 5: the seconds a save waits for another puddletag's.
        logging.warning(
            QT_TRANSLATE_NOOP(
                'Messages',
                'Saving %s without waiting any longer for another puddletag, which has been saving it for %d seconds',
            ),
            filename,
            LOCK_WAIT_MS // 1000,
        )
    try:
        yield
    finally:
        lock.unlock()


def write_atomic(path, text, encoding='utf-8'):
    """Writes text to path whole or not at all, through a new file beside
    it that is then renamed over it: a save that fails, or is cut short,
    leaves the old file as it was. text is a str, written with encoding,
    or bytes. A symbolic link stays a link, and the file
    it points to gets the text. The file keeps its permissions; a new file
    gets those open() would give it. A file that can't be written to is
    left alone: PermissionError, as open() raises."""
    real = os.path.realpath(path)
    try:
        mode = stat.S_IMODE(os.stat(real).st_mode)
    except FileNotFoundError:
        mode = None
    else:
        if not os.access(real, os.W_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
    folder, name = os.path.split(real)
    while True:
        temp = os.path.join(folder, f'{name}.{secrets.token_hex(4)}.tmp')
        try:
            # 0o666 and the umask, as open() makes a new file.
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
            break
        except FileExistsError:
            pass
    try:
        if isinstance(text, bytes):
            f = os.fdopen(fd, 'wb')
        else:
            f = os.fdopen(fd, 'w', encoding=encoding)
        with f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, real)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


class DamagedConfig(NamedTuple):
    """A settings file PuddleConfig couldn't read."""

    path: str  # where it was
    kept: str | None  # its new name, or None when it couldn't be renamed
    reason: str  # what was wrong, for the log


# The settings files found damaged since puddletag started, until the
# main window names them at start-up.
damaged_configs: list[DamagedConfig] = []


def keep_aside(filename, prefix, reason):
    """Rename the damaged file so that nothing saves over it, and
    record it. Returns False when another puddletag moved it first. A
    link stays: the file it points to is renamed, beside itself."""
    real = os.path.realpath(filename) if os.path.islink(filename) else filename
    stamp = time.strftime('%Y%m%d-%H%M%S')
    kept = f'{real}.bad-{stamp}'
    number = 2
    # os.rename replaces an existing target.
    while os.path.lexists(kept):
        kept = f'{real}.bad-{stamp}-{number}'
        number += 1
    try:
        os.rename(real, kept)
    except FileNotFoundError:
        return False
    except OSError as e:
        if any(entry.path == filename and entry.kept is None for entry in damaged_configs):
            return True
        kept = None
        logging.warning(
            QT_TRANSLATE_NOOP(
                'Messages',
                "Couldn't read %s, so puddletag goes on without the settings it holds; "
                "it is left as it is: it can't be renamed (%s)",
            ),
            filename,
            e,
            extra={'details': f'{prefix}: {reason}'},
        )
    else:
        logging.warning(
            QT_TRANSLATE_NOOP(
                'Messages', "Couldn't read %s, so puddletag goes on without the settings it holds; it is kept as %s"
            ),
            filename,
            kept,
            extra={'details': f'{prefix}: {reason}'},
        )
    damaged_configs.append(DamagedConfig(filename, kept, reason))
    return True


def read_settings_lines(filename):
    """The lines of a settings file that isn't JSON, or None when it's
    missing or can't be read; one that can't be read is kept aside, as
    PuddleConfig does."""
    try:
        with open(filename, encoding='utf-8-sig') as f:
            return f.read().split('\n')
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        keep_aside(filename, 'Error reading config file', str(error))
        return None


# The settings folders already reported as unwritable this session.
unsaved_folders = set()


def settings_not_saved(path, error, folder=None):
    """Says a settings file or folder couldn't be saved: a warning for the
    first failure in its settings folder, a debug line for the later ones.
    error is the OSError, or the reason as text when there's no exception.
    The settings folder is puddletag's own that path is or is inside, else
    folder, else the one path is in."""
    path = str(path)
    for settings_folder in (constants.CONFIGDIR, constants.SAVEDIR):
        if path == settings_folder or path.startswith(f'{settings_folder}{os.sep}'):
            folder = settings_folder
            break
    else:
        folder = str(folder) if folder else os.path.dirname(path)
    exception = error if isinstance(error, BaseException) else None
    reason = (error.strerror or str(error)) if exception else error
    if folder in unsaved_folders:
        logging.debug(QT_TRANSLATE_NOOP('Messages', 'Settings not saved: %s (%s)'), path, reason)
        return
    unsaved_folders.add(folder)
    logging.warning(
        QT_TRANSLATE_NOOP('Messages', "Can't save puddletag's settings in %s: %s. Settings you change won't be kept."),
        folder,
        reason,
        exc_info=exception,
        extra={'details': path, 'expected': True},
    )


def check_settings_folders(folders=None):
    """At start-up, reports a settings folder that can't be made or written
    to, and a settings file that can't be (puddletag.conf, saved in nearly
    every session), so the warning is among the start's messages. Only
    these: other files in the folders are reported at their first failed
    save."""
    for folder in folders or (constants.CONFIGDIR, constants.SAVEDIR):
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as error:
            settings_not_saved(folder, error, folder)
            continue
        if not os.access(folder, os.W_OK):
            try:
                read_only_system = os.statvfs(folder).f_flag & os.ST_RDONLY
            except AttributeError, OSError:
                read_only_system = False
            settings_not_saved(folder, 'Read-only file system' if read_only_system else 'Permission denied', folder)
        elif (
            folder == constants.CONFIGDIR
            and os.path.exists(constants.CONFIG)
            and not os.access(constants.CONFIG, os.W_OK)
        ):
            settings_not_saved(constants.CONFIG, 'Permission denied')


class PuddleConfig:
    """Module that allows you to values from INI config files, similar to
    Qt's Settings module (Created it because PyQt5.4.3 has problems with
    saving and loading lists.

    Only two functions of interest:

    get -> load a key from a specified section
    set -> save a key section

    A file it can't read is renamed with .bad- and the date and time
    added, and recorded in damaged_configs."""

    def __init__(self, filename=None):
        if not filename:
            filename = os.path.join(CONFIGDIR, 'puddletag.conf')
        self.filename = filename

    def get(self, section, key, default, getint=False):
        try:
            value = self.data[section][key]
        except KeyError, TypeError:
            return default

        if isinstance(default, bool):
            if value is True or value == 'True':
                return True
            return False
        elif getint or isinstance(default, int):
            try:
                return int(value)
            except ValueError:
                return default
            except TypeError:
                try:
                    return list(map(int, value))
                except TypeError, ValueError:
                    return default
        else:
            if value is None:
                return default
            return value

    def set(self, section=None, key=None, value=None):
        settings = self.data
        if isinstance(value, (str, bytes)):
            value = str(value)
        if not isinstance(settings.get(section), dict):
            settings[section] = {}
        settings[section][key] = value
        self.save()

    def _read(self):
        """The settings in the file: {} when it is missing or empty, None
        when it is damaged (and kept aside)."""
        prefix = 'Error parsing config file'
        try:
            try:
                with open(self.filename, 'rb') as config_file:
                    raw = config_file.read()
            except FileNotFoundError:
                return {}
            except OSError as e:
                prefix = 'Error reading config file'
                raise ValueError(str(e)) from e
            try:
                text = raw.decode('utf-8-sig')
            except UnicodeDecodeError as e:
                raise ValueError(str(e)) from e
            if not text.strip():
                return {}
            try:
                settings = json.loads(text)
            except json.JSONDecodeError as e:
                raise ValueError(str(e)) from e
            if not isinstance(settings, dict):
                raise ValueError(f'its top level is a {type(settings).__name__}, not an object')
            return settings
        except ValueError as e:
            if not keep_aside(self.filename, prefix, str(e)):
                return {}
            return None

    def reload(self):
        self.data = defaultdict(lambda: {})
        settings = self._read() or {}
        self.data.update(deepcopy(settings))
        # What the file held when read: save() writes only what differs.
        self._ondisk = settings

    def _changes(self):
        """What this object changed since it read the file."""

        def same(a, b):
            # By JSON text: True == 1.
            return json.dumps(a) == json.dumps(b)

        changes = []
        for section in self._ondisk:
            if section not in self.data:
                changes.append(('remove_section', section))
        for section, new in self.data.items():
            if section not in self._ondisk:
                if new and isinstance(new, dict):
                    changes.extend(('set', section, key, value) for key, value in new.items())
                elif isinstance(new, dict):
                    changes.append(('add_section', section))
                else:
                    changes.append(('set_section', section, new))
                continue
            old = self._ondisk[section]
            if not isinstance(new, dict) or not isinstance(old, dict):
                if not same(old, new):
                    changes.append(('set_section', section, new))
                continue
            for key, value in new.items():
                if key not in old or not same(old[key], value):
                    changes.append(('set', section, key, value))
            for key in old:
                if key not in new:
                    changes.append(('remove', section, key))
        return changes

    def save(self, report=True):
        """Saves the changes. A save that fails is reported (see
        settings_not_saved) and the changes stay in memory; with report
        False the OSError is raised, for a caller that must stop on it."""
        changes = self._changes()
        if not changes:
            return

        filename = self.filename
        try:
            os.makedirs(os.path.dirname(os.path.abspath(filename)), exist_ok=True)
            # Held from the read to the rename: another puddletag saving this
            # file meanwhile waits, then reads what this one wrote.
            with save_lock(filename):
                merged = self._read()
                if merged is None:
                    merged = deepcopy(self._ondisk)
                for change in changes:
                    kind, section = change[:2]
                    if kind == 'remove_section':
                        merged.pop(section, None)
                    elif kind == 'add_section':
                        merged.setdefault(section, {})
                    elif kind == 'set_section':
                        merged[section] = deepcopy(change[2])
                    elif kind == 'set':
                        if not isinstance(merged.get(section), dict):
                            merged[section] = {}
                        merged[section][change[2]] = deepcopy(change[3])
                    elif isinstance(merged.get(section), dict):
                        merged[section].pop(change[2], None)

                # Encode first, so a value json can't encode leaves the file
                # as it is.
                text = json.dumps(merged, indent=2)
                write_atomic(filename, text)
        except OSError as error:
            if not report:
                raise
            # The change stays in self.data for the session; _ondisk stays
            # the file's.
            settings_not_saved(filename, error)
            return

        # Take on what the other writers saved, keeping the section dicts
        # callers may hold.
        self._ondisk = json.loads(text)
        fresh = json.loads(text)
        for section in list(self.data):
            if section not in fresh:
                del self.data[section]
        for section, value in fresh.items():
            current = self.data.get(section)
            if isinstance(current, dict) and isinstance(value, dict):
                current.clear()
                current.update(value)
            else:
                self.data[section] = value

    @property
    def filename(self):
        return self._filename

    @filename.setter
    def filename(self, filename):
        self._filename = filename
        self.savedir = os.path.dirname(filename)
        self.reload()

    def sections(self):
        return list(self.data.keys())


def _getSettings():
    filename = os.path.join(CONFIGDIR, 'windowsizes')
    return QSettings(filename, QSettings.Format.IniFormat)


def savewinsize(name, dialog, settings=_getSettings()):
    settings.setValue(name, dialog.saveGeometry())


def winsettings(name, dialog, settings=_getSettings()):
    if settings.value(name):
        dialog.restoreGeometry(settings.value(name))
    cevent = dialog.closeEvent

    def closeEvent(self, event=None):
        savewinsize(name, dialog)
        if event is None:
            cevent(self)
        else:
            cevent(event)

    setattr(dialog, 'closeEvent', closeEvent)
    if isinstance(dialog, QDialog):
        # Esc and accept() hide a dialog without a close event.
        dialog.finished.connect(lambda *args: savewinsize(name, dialog))


# Next three functions from beets: http://code.google.com/p/beets


def _levenshtein(s1, s2):
    """A nice DP edit distance implementation from Wikibooks:
    http://en.wikibooks.org/wiki/Algorithm_implementation/Strings/
    Levenshtein_distance#Python
    """
    if len(s1) < len(s2):
        return _levenshtein(s2, s1)
    if not s1:
        return len(s2)

    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def _string_dist_basic(str1, str2):
    """Basic edit distance between two strings, ignoring
    non-alphanumeric characters and case. Normalized by string length.
    """
    str1 = re.sub(r'[^a-z0-9]', '', str1.lower())
    str2 = re.sub(r'[^a-z0-9]', '', str2.lower())
    if not str1 and not str2:
        return 0.0
    return _levenshtein(str1, str2) / float(max(len(str1), len(str2)))


def ratio(str1, str2):
    """Gives an "intuitive" edit distance between two strings. This is
    an edit distance, normalized by the string length, with a number of
    tweaks that reflect intuition about text.
    """
    str1 = str1.lower()
    str2 = str2.lower()

    # Don't penalize strings that move certain words to the end. For
    # example, "the something" should be considered equal to
    # "something, the".
    for word in SD_END_WORDS:
        if str1.endswith(f', {word}'):
            str1 = f'{word} {str1[: -len(word) - 2]}'
        if str2.endswith(f', {word}'):
            str2 = f'{word} {str2[: -len(word) - 2]}'

    # Change the weight for certain string portions matched by a set
    # of regular expressions. We gradually change the strings and build
    # up penalties associated with parts of the string that were
    # deleted.
    base_dist = _string_dist_basic(str1, str2)
    penalty = 0.0
    for pat, weight in SD_PATTERNS:
        # Get strings that drop the pattern.
        case_str1 = re.sub(pat, '', str1)
        case_str2 = re.sub(pat, '', str2)

        if case_str1 != str1 or case_str2 != str2:
            # If the pattern was present (i.e., it is deleted in the
            # the current case), recalculate the distances for the
            # modified strings.
            case_dist = _string_dist_basic(case_str1, case_str2)
            case_delta = max(0.0, base_dist - case_dist)
            if case_delta == 0.0:
                continue

            # Shift our baseline strings down (to avoid rematching the
            # same part of the string) and add a scaled distance
            # amount to the penalties.
            str1 = case_str1
            str2 = case_str2
            base_dist = case_dist
            penalty += weight * case_delta
    dist = base_dist + penalty

    return 1 - dist


dirlevels = lambda a: len(a.split('/'))


def removeslash(x):
    while x.endswith('/'):
        return removeslash(x[:-1])
    return x


def create_buddy(text, control, box=None):
    label = QLabel(text)
    label.setBuddy(control)

    if not box:
        box = QHBoxLayout()
    elif box is True:
        box = QVBoxLayout()
    box.addWidget(label)
    box.addWidget(control, 1)

    return box


def issubfolder(parent, child, level=1):
    parent, child = removeslash(parent), removeslash(child)
    sep = os.path.sep
    if level is not None:
        if child.startswith(f'{parent}{sep}') and dirlevels(parent) + level == dirlevels(child):
            return True
        return False
    else:
        if child.startswith(f'{parent}{sep}') and dirlevels(parent) < dirlevels(child):
            return True
        return False


HORIZONTAL = 1
VERTICAL = 0


def get_icon(name: str | None = None, fallback: str | None = None) -> QIcon:
    """Return the icon with the given name from the current icon theme.

    If the theme does not contain such icon, fallback to built-in png of
    the same name. The fallback file can be overridden by providing a filename
    as the second argument.
    """
    if not name and not fallback:
        return QIcon()

    fallback = fallback or f'{name}.png'
    return QIcon.fromTheme(name, QIcon(f'icons:{fallback}'))


def get_languages(dirs=None):
    files = []
    d = QDir('translations:./')
    if not d.isEmpty():
        files.extend([os.path.join('translations:./', t) for t in map(str, d.entryList(['*.qm']))])
    # Later files replace earlier ones of the same name: a translation the
    # user copied into a folder wins over the shipped one.
    if dirs is not None:
        for d in dirs:
            files.extend(glob(os.path.join(d, '*.qm')))

    ret = {}
    get_name = lambda s: os.path.splitext(os.path.basename(s))[0]
    for f in files:
        ts_name = get_name(f)
        if ts_name.startswith('puddletag_'):
            ret[ts_name[len('puddletag_') :]] = f
        else:
            ret[ts_name] = f
    return ret


def language_locale(name):
    """The locale a translation's name stands for, as Qt reads a locale's
    name (af, de, es_ES, nl-nl); None for a name that is no language."""
    locale = QLocale(name)
    return None if locale.language() == QLocale.Language.C else locale


def saved_language(lang, langs):
    """The name, among langs, that a saved language setting stands for: the
    name itself, else the translation for the same locale (a name an older
    puddletag saved, such as afr for af). None when there is none."""
    if lang in langs:
        return lang
    wanted = language_locale(lang)
    if wanted is not None:
        for name in sorted(langs):
            if language_locale(name) == wanted:
                return name
    return None


def singleerror(parent, msg):
    """Tells the user a command failed: the message is listed in the
    Messages window. msg is a messages.Text, or a plugin's str."""
    messages.log_text(msg)


def errormsg(parent, msg, maximum):
    """Lists the message a failed command gave and, when it is run on
    several files (maximum > 1), asks the user whether to continue, stop,
    or continue without interruption.

    msg is a messages.Text, or a plugin's str (already translated).
    maximum is the number of files that are being written.

    Returns:
        True if yes to all.
        False if No.
        None if just yes."""
    text = messages.log_text(msg)
    if maximum > 1:
        if isinstance(msg, messages.Text):
            text = html.escape(text, quote=False)
        question = translate('Defaults', '<br /> Do you want to continue?')
        mb = QMessageBox(
            QMessageBox.Icon.Warning,
            translate('Defaults', 'Error'),
            f'{text}{question}',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.YesToAll,
            parent,
        )
        mb.setDefaultButton(QMessageBox.StandardButton.Yes)
        mb.setEscapeButton(QMessageBox.StandardButton.No)
        ret = mb.exec()
        if ret == QMessageBox.StandardButton.No:
            steps.record('Answered "continue after an error": No')
            return False
        elif ret == QMessageBox.StandardButton.YesToAll:
            steps.record('Answered "continue after an error": Yes to All')
            return True
        steps.record('Answered "continue after an error": Yes')


def safe_name(name, chars=r'/\*?"|:', to=None):
    """Make a filename safe for use (remove some special chars)

    If any special chars are found they are replaced by to."""
    if not to:
        to = ''
    else:
        to = str(to)
    escaped = ''
    for ch in name:
        if ch not in chars:
            escaped += ch
        else:
            escaped += to
    if not escaped:
        return '""'
    return escaped


def unique(seq, stable=False):
    """unique(seq, stable=False): return a list of the elements in seq in arbitrary
    order, but without duplicates.
    If stable=True it keeps the original element order (using slower algorithms)."""
    # Developed from Tim Peters version:
    #   http://aspn.activestate.com/ASPN/Cookbook/Python/Recipe/52560

    # if uniqueDebug and len(str(seq))<50: print "Input:", seq # For debugging.

    # Special case of an empty s:
    if not seq:
        return []

    # if it's a set:
    if isinstance(seq, set):
        return list(seq)

    if stable:
        # Try with a set:
        seqSet = set()
        result = []
        try:
            for e in seq:
                if e not in seqSet:
                    result.append(e)
                    seqSet.add(e)
        except TypeError:
            pass  # move on to the next method
        else:
            # if uniqueDebug: print "Stable, set."
            return result

        # Since you can't hash all elements, use a bisection on sorted elements
        result = []
        sortedElem = []
        try:
            for elem in seq:
                pos = bisect_left(sortedElem, elem)
                if pos >= len(sortedElem) or sortedElem[pos] != elem:
                    insort_left(sortedElem, elem)
                    result.append(elem)
        except TypeError:
            pass  # Move on to the next method
        else:
            # if uniqueDebug: print "Stable, bisect."
            return result
    else:  # Not stable
        # Try using a set first, because it's the fastest and it usually works
        try:
            u = set(seq)
        except TypeError:
            pass  # move on to the next method
        else:
            # if uniqueDebug: print "Unstable, set."
            return list(u)

        # Elements can't be hashed, so bring equal items together with a sort and
        # remove them out in a single pass.
        try:
            t = sorted(seq)
        except TypeError:
            pass  # Move on to the next method
        else:
            # if uniqueDebug: print "Unstable, sorted."
            return [elem for elem, group in groupby(t)]

    # Brute force:
    result = []
    for elem in seq:
        if elem not in result:
            result.append(elem)
    # if uniqueDebug: print "Brute force (" + ("Unstable","Stable")[stable] + ")."
    return result


@total_ordering
class NaturalSortKey:
    """The parts of a string: text and digit runs alternately, starting
    with text. Digit runs compare by value, text through the collator.
    (QCollatorSortKey can't be used in a tuple: it has no ==.)"""

    def __init__(self, parts: list[str | int], collator: QCollator):
        self.parts = parts
        self.collator = collator

    def _compare(self, other: NaturalSortKey) -> int:
        for a, b in zip(self.parts, other.parts):
            if isinstance(a, int):
                result = (a > b) - (a < b)
            else:
                result = self.collator.compare(a, b)
            if result:
                return result
        return (len(self.parts) > len(other.parts)) - (len(self.parts) < len(other.parts))

    def __eq__(self, other):
        if not isinstance(other, NaturalSortKey):
            return NotImplemented
        return self._compare(other) == 0

    def __lt__(self, other):
        if not isinstance(other, NaturalSortKey):
            return NotImplemented
        return self._compare(other) < 0

    __hash__ = None


def natural_sort_key(s: str | list[str], case_insensitive=True) -> NaturalSortKey:
    """Return a sort-key for natural sorting the given string.

    Case-insensitive means uppercase- and lowercase-characters are treated equally.
    Natural means sorting numbers by their numeric value, e.g. 100 comes after 99.
    It also takes the global user preferences into account (e.g. LC_COLLATE).
    """
    if isinstance(s, list):
        # Join all elements with ascii unit separator
        s = '\x1f'.join(s)

    locale = QLocale.system().collation() if case_insensitive else QLocale.c()
    collator = QCollator(locale)
    collator.setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)
    collator.setNumericMode(True)
    parts = re.split(r'(\d+)', s)
    return NaturalSortKey([int(part) if i % 2 else part for i, part in enumerate(parts)], collator)


def getfiles(files: str | list[str], subfolders: bool = False) -> Generator[str]:
    """For the given path(s), yield all the files.

    If path does not exist, ignore it.
    If path is a directory, yield all the files in that directory.
    If subfolders is True, also recurse into subdirectories and yield their files.
    """
    if not isinstance(files, list):
        files = [files]

    for file in files:
        if not os.path.exists(file):
            continue
        if not os.path.isdir(file):
            yield file
            continue

        for dirpath, dirnames, filenames in os.walk(file):
            for filename in filenames:
                yield os.path.join(dirpath, filename)
            if not subfolders:
                # don't recurse deeper
                dirnames.clear()
            # files named alike in two folders stay in this order in the table
            dirnames.sort(key=natural_sort_key)


def gettag(f):
    try:
        return audioinfo.Tag(f)
    except Exception as e:
        logging.warning(
            QT_TRANSLATE_NOOP('Messages', "Couldn't read %s, so it isn't loaded: %s"),
            f,
            messages.reason(e),
            exc_info=e,
            extra={'expected': messages.expected(e)},
        )
        return


def translate_filename_pattern(pat):
    """Translate a shell PATTERN to a regular expression.

    There is no way to quote meta-characters.
    """
    # from fnmatch.py with slight modification
    pat = pat.strip()
    i, n = 0, len(pat)
    res = ''
    while i < n:
        c = pat[i]
        i = i + 1
        if c == '*':
            res += '.*'
        elif c == '?':
            res += '.'
        elif c == '[':
            j = i
            if j < n and pat[j] == '!':
                j = j + 1
            if j < n and pat[j] == ']':
                j = j + 1
            while j < n and pat[j] != ']':
                j = j + 1
            if j >= n:
                res += '\\['
            else:
                stuff = pat[i:j].replace('\\', '\\\\')
                i = j + 1
                if stuff[0] == '!':
                    stuff = f'^{stuff[1:]}'
                elif stuff[0] == '^':
                    stuff = f'\\{stuff}'
                res = f'{res}[{stuff}]'
        else:
            res += re.escape(c)
    # return res + '\Z(?ms)'
    return rf'{res}\Z'


def fnmatch(pattern, files, matchcase=False):
    regexp = '|'.join(map(translate_filename_pattern, [z.strip() for z in pattern.split(';')]))
    if matchcase:
        match = re.compile(regexp).match
    else:
        match = re.compile(regexp, re.I).match
    return list(filter(match, files))


def gettaglist():
    cparser = PuddleConfig()
    filename = os.path.join(cparser.savedir, 'usertags')
    lines = read_settings_lines(filename)
    if lines is None:
        return audioinfo.FIELDS[::]
    return sorted(set(line.strip() for line in lines))


def settaglist(tags):
    cparser = PuddleConfig()
    filename = os.path.join(cparser.savedir, 'usertags')
    try:
        write_atomic(filename, '\n'.join(sorted([z for z in tags if not z.startswith('__')])))
    except OSError as error:
        settings_not_saved(filename, error)


# The default actions puddletag 2.5.0 copied, in the INI format it shipped
# them in, by the SHA-256 of their bytes: the resource that replaces each.
OLD_DEFAULT_ACTIONS = {
    '7b8d925725182e604ac041f70cb64fb25f46b36cf2df7ff464dcf33500893758': 'data:./caseconversion.action',
    'da43a6bbe2ee9ecd199a556d0e19b800a599ac718d4a21d81fe140b1c9d7c00d': 'data:./standard.action',
}


def replace_old_default_actions(files):
    """Rewrites each file that is, byte for byte, a default action 2.5.0
    copied with this version's default, so it isn't taken for a damaged
    file. Any other file is left as it is."""
    for filename in files:
        try:
            with open(filename, 'rb') as f:
                digest = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            continue
        if digest in OLD_DEFAULT_ACTIONS:
            try:
                write_atomic(filename, open_resourcefile(OLD_DEFAULT_ACTIONS[digest]).read())
            except OSError as error:
                settings_not_saved(filename, error)


def action_files():
    """Returns the paths of the action files, in the order the user keeps
    them. On the first run, copies the default actions into ACTIONDIR."""
    cparser = PuddleConfig()
    set_value = partial(cparser.set, 'puddleactions')
    get_value = partial(cparser.get, 'puddleactions')

    firstrun = get_value('firstrun', True)
    set_value('firstrun', False)
    order = get_value('order', [])

    try:
        os.makedirs(ACTIONDIR, exist_ok=True)
    except OSError as error:
        settings_not_saved(ACTIONDIR, error)

    files = sorted(glob(os.path.join(ACTIONDIR, '*.action')))
    replace_old_default_actions(files)
    if firstrun and not files:
        filenames = ['data:./caseconversion.action', 'data:./standard.action']
        files = list(map(open_resourcefile, filenames))
        set_value('firstrun', False)

        for fileobj, filename in zip(files, filenames):
            filename = os.path.join(ACTIONDIR, filename.rsplit('/', maxsplit=1)[1])
            try:
                write_atomic(filename, fileobj.read())
            except OSError as error:
                settings_not_saved(filename, error)
        files = sorted(glob(os.path.join(ACTIONDIR, '*.action')))

    files = [z for z in order if z in files] + [z for z in files if z not in order]
    return files


def load_actions():
    from . import findfunc

    funcs = []
    files = action_files()
    for f in files:
        action = findfunc.load_macro_info(f)
        funcs.append([action[0], action[1], f])
    return funcs


def open_resourcefile(filename):
    f = QFile(filename)
    f.open(QIODevice.OpenModeFlag.ReadOnly)
    return StringIO(str(f.readAll().data(), encoding='utf-8'))


def progress(
    func: Callable[..., Generator[tuple[str, int] | None]],
    pstring: str,
    maximum: int,
    threadfin: Callable[[], None] | None = None,
    on_cancel: Callable[[], None] | None = None,
) -> Callable[..., None]:
    """To be used for functions that need a threaded progressbar.

    Note that this function will only (and is meant to) work on dialogs.

    func is the function that will be run by the thread. It should yield None
    while successful. Otherwise it should yield an errormsg and the number
    of files (this'll be used when calling errormsg).

    pstring is the progress message. This is shown with the number of times
    func yielded a value. For instance, pstring = 'Loading... ', and maximum = 20
    will show 'Loading... 1 of 20', 'Loading... 2 of 20', etc.on the progress
    bar.

    maximum is the maximum value of the progress bar.

    threadfin is the function to run when the thread has finished. Usually
    for cleanup stuff.

    Note that the function returns a function that expects a parent for
    the progress window as the first argument. This with the rest of the arguments
    passed to the returned function are used when calling func (except in the
    case where only the parent argument is passed).
    """

    def s(*args):

        focused = QApplication.focusWidget()
        if focused:
            focusedpar = focused.parentWidget()
        else:
            focusedpar = None

        parent = args[0]

        if len(args) > 1:
            f = func(*args)
        else:
            f = func()

        if maximum == 1:
            errors = next(f, None)
            if errors and not isinstance(errors, (str, int, messages.Text)):
                errormsg(parent, errors[0], 1)
            if threadfin:
                threadfin()
            return
        elif maximum > 1:
            win = ProgressWin(parent, maximum, pstring)
            if on_cancel:
                win.canceled.connect(on_cancel)
            win.show()
        else:
            return

        parent.showmessage = True

        def threadfunc() -> None:
            i = 0
            err = False
            try:
                while not win.wasCanceled:
                    try:
                        temp = next(f)
                        if isinstance(temp, str):
                            thread.message.emit(temp)
                        elif isinstance(temp, int):
                            thread.set_max.emit(temp)
                        elif temp is not None:
                            thread.error.emit(temp[0], temp[1])
                            err = True
                            break
                        else:
                            thread.win.emit(i)
                    except StopIteration:
                        break
                    i += 1
            except Exception:
                # Close the window and finish the command, then let the
                # error reach the error hook.
                thread.win.emit(-1)
                raise

            if win.wasCanceled:
                try:
                    f.close()
                except Exception:
                    logging.debug('Closing the cancelled command failed', exc_info=True)

            if not err:
                thread.win.emit(-1)

        def threadexit(*args) -> None:
            if args[0] == -1:
                win.close()
                win.destroy()
                QApplication.processEvents()
                if threadfin:
                    threadfin()
                if focusedpar is not None:
                    try:
                        focusedpar.setFocus()
                    except RuntimeError:
                        pass
                return
            elif isinstance(args[0], (str, messages.Text)):
                if parent.showmessage:
                    ret = errormsg(parent, args[0], args[1])
                    if ret is True:
                        parent.showmessage = False
                    elif ret is False:
                        thread.win.emit(-1)
                        return
                else:
                    messages.log_text(args[0])
                if not win.isVisible():
                    win.show()
                thread.wait()
                thread.start()
            # Past the maximum the window closes itself. It stays until the
            # command has ended (-1): it keeps the user's keys and clicks
            # from the main window, where Undo has nothing to undo yet.
            if win.value != win.pbar.maximum():
                win.setValue(win.value + 1)

        def set_message(msg: str) -> None:
            if msg != win.label.text():
                win.label.setText(msg)
                QApplication.processEvents()

        def set_max(value: int) -> None:
            win.pbar.setMaximum(value)

        thread = PuddleThread(threadfunc, parent)
        # Quitting stops the command as Cancel does, after the file it is on,
        # and waits for that file however long it takes.
        thread.stop = win.cancel
        thread.finish_at_quit = True
        thread.win.connect(threadexit)
        thread.error.connect(threadexit)
        thread.message.connect(set_message)
        thread.set_max.connect(set_max)
        thread.start()

    return s


class HeaderSetting(QDialog):
    """A dialog that allows you to edit the header of a TagTable widget."""

    headerChanged = pyqtSignal([list, list], name='headerChanged')

    def __init__(self, tags=None, parent=None, showok=True, showedits=True):

        QDialog.__init__(self, parent)

        self.listbox = ListBox()
        self.tags = [list(z) for z in tags]
        self.listbox.addItems([z[0] for z in self.tags])

        self.vbox = QVBoxLayout()
        self.vboxgrid = QGridLayout()
        self.textname = QLineEdit()
        self.tag = QComboBox()
        self.tag.addItems(sorted(INFOTAGS) + gettaglist())
        self.tag.setEditable(True)
        # Inline completion turned albumartist into albumartistsortorder.
        self.tag.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.buttonlist = ListButtons()
        self.buttonlist.editButton.setVisible(False)

        if showedits:
            self.vboxgrid.addWidget(QLabel(translate('Column Settings', 'Title')), 0, 0)
            self.vboxgrid.addWidget(self.textname, 0, 1)
            self.vboxgrid.addWidget(QLabel(translate('Defaults', 'Field')), 1, 0)
            self.vboxgrid.addWidget(self.tag, 1, 1)
            self.vboxgrid.addLayout(self.buttonlist, 2, 0)
        else:
            self.vboxgrid.addLayout(self.buttonlist, 1, 0)
        self.vboxgrid.setColumnStretch(0, 0)

        self.vbox.addLayout(self.vboxgrid)
        self.vbox.addStretch()

        self.grid = QGridLayout()
        self.grid.addWidget(self.listbox, 1, 0)
        self.grid.addLayout(self.vbox, 1, 1)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(0, 2)

        self.listbox.currentItemChanged.connect(self.fillEdits)

        self.listbox.itemSelectionChanged.connect(self.enableEdits)

        self.okbuttons = OKCancel()
        if showok is True:
            self.grid.addLayout(self.okbuttons, 3, 0, 1, 2)
        self.setLayout(self.grid)

        self.okbuttons.ok.connect(self.okClicked)
        self.okbuttons.cancel.connect(self.close)
        self.textname.textChanged.connect(self.updateList)
        self.buttonlist.add.connect(self.add)
        self.buttonlist.moveup.connect(self.moveup)
        self.buttonlist.movedown.connect(self.movedown)
        self.buttonlist.remove.connect(self.remove)
        self.buttonlist.duplicate.connect(self.duplicate)

        self.listbox.setCurrentRow(0)

    def enableEdits(self):
        if len(self.listbox.selectedItems()) > 1:
            self.textname.setEnabled(False)
            self.tag.setEnabled(False)
            return
        self.textname.setEnabled(True)
        self.tag.setEnabled(True)

    def remove(self):
        if len(self.tags) == 1:
            return
        self.textname.textChanged.disconnect(self.updateList)
        self.listbox.currentItemChanged.disconnect(self.fillEdits)
        self.listbox.removeSelected(self.tags)
        row = self.listbox.currentRow()
        # self.listbox.clear()
        # self.listbox.addItems([z[0] for z in self.tags])

        if row == 0:
            self.listbox.setCurrentRow(0)
        elif row + 1 < self.listbox.count():
            self.listbox.setCurrentRow(row + 1)
        else:
            self.listbox.setCurrentRow(self.listbox.count() - 1)
        self.fillEdits(self.listbox.currentItem(), None)
        self.textname.textChanged.connect(self.updateList)
        self.listbox.currentItemChanged.connect(self.fillEdits)

    def moveup(self):
        self.listbox.moveUp(self.tags)

    def movedown(self):
        self.listbox.moveDown(self.tags)

    def updateList(self, text):
        self.listbox.currentItem().setText(text)

    def fillEdits(self, current, prev):
        row = self.listbox.row(prev)
        try:  # An error is raised if the last item has just been removed
            if row > -1:
                self.tags[row][0] = str(self.textname.text())
                self.tags[row][1] = str(self.tag.currentText())
        except IndexError:
            pass

        row = self.listbox.row(current)
        if row > -1:
            self.textname.setText(self.tags[row][0])
            self.tag.setEditText(self.tags[row][1])

    def okClicked(self):
        row = self.listbox.currentRow()
        if row > -1:
            self.tags[row][0] = str(self.textname.text())
            self.tags[row][1] = str(self.tag.currentText())
        self.headerChanged.emit([z for z in self.tags])
        self.close()

    def add(self):
        row = self.listbox.count()
        self.tags.append(['', ''])
        self.listbox.addItem('')
        self.listbox.clearSelection()
        self.listbox.setCurrentRow(row)
        self.textname.setFocus()

    def duplicate(self):
        row = self.listbox.currentRow()
        if row < 0:
            return
        tag = self.tags[row][::]
        self.tags.append(tag)
        self.listbox.addItem(tag[0])
        self.listbox.clearSelection()
        self.listbox.setCurrentRow(self.listbox.count() - 1)
        self.textname.setFocus()


class ListBox(QListWidget):
    """Puddletag's replacement of QListWidget, because
    removing, moving and deleting items in a listbox
    is done a lot.

    First the modifier methods.
    removeSelected, moveUp and moveDown each does as the
    name implies. See docstrings for more info.

    connectToListButtons -> connects removeSelected etc. to
    the respective buttons in a ListButtons object.

    Attributes:
    editButton -> Set this to a button or control which will be enabled only
    when a single item is selected.

    yourlist -> The list that will be used in removeSelected et al, if None
    is passed when calling the function.."""

    def __init__(self, parent=None):
        QListWidget.__init__(self, parent)
        self.yourlist = None
        self.editButton = None
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

    def items(self):
        return list(map(self.item, range(self.count())))

    def selectionChanged(self, selected, deselected):
        if self.editButton:
            if len(self.selectedItems()) == 1:
                self.editButton.setEnabled(True)
            else:
                self.editButton.setEnabled(False)
        QListWidget.selectionChanged(self, selected, deselected)

    def connectToListButtons(self, listbuttons, yourlist=None):
        """Connect the moveUp, moveDown and removeSelected to the
        moveup, movedown and remove signals of listbuttons and
        sets the editButton.

        yourlist is used a the argument in these functions if
        no other yourlist is passed."""
        self.editButton = listbuttons.editButton
        listbuttons.moveup.connect(self.moveUp)
        listbuttons.movedown.connect(self.moveDown)
        listbuttons.remove.connect(self.removeSelected)
        self.yourlist = yourlist

    def _commitEditor(self):
        """Keeps what was typed in an open item editor before the items move."""
        editor = self.indexWidget(self.currentIndex())
        if editor is not None:
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def removeSelected(self, yourlist=None, rows=None):
        """Removes the currently selected items.
        If yourlist is not None, then the selected
        items are removed for yourlist also. Note, that
        the indexes of the items in yourlist and the listbox
        have to correspond.

        If you want to remove anything other than the selected,
        just set rows to a list of integers."""
        self._commitEditor()
        if not yourlist:
            yourlist = self.yourlist
        if rows:
            rows = sorted(rows)
        else:
            rows = sorted([self.row(item) for item in self.selectedItems()])

        for i in range(len(rows)):
            self.takeItem(rows[i])
            if yourlist:
                try:
                    del yourlist[rows[i]]
                except KeyError, IndexError:
                    "The list doesn't have enough items or something"
            rows = [z - 1 for z in rows]

    def moveUp(self, yourlist=None, rows=None):
        """Moves the currently selected items up one place.
        If yourlist is not None, then the indexes of yourlist
        are updated in tandem. Note, that
        the indexes of the items in yourlist and the listbox
        have to correspond."""
        self._commitEditor()
        if not rows:
            rows = [self.row(item) for item in self.selectedItems()]
        rows = sorted(rows)
        if not yourlist:
            yourlist = self.yourlist
        currentrow = self.currentRow() - 1
        if 0 in rows:
            return

        [item.setSelected(False) for item in self.selectedItems()]
        for i in range(len(rows)):
            row = rows[i]
            item = self.takeItem(row)
            self.insertItem(row - 1, item)
            if yourlist:
                temp = copy(yourlist[row - 1])
                yourlist[row - 1] = yourlist[row]
                yourlist[row] = temp
        [self.item(row - 1).setSelected(True) for row in rows]
        self.setCurrentRow(currentrow)

    def moveDown(self, yourlist=None, rows=None):
        """See moveup. It's exactly the opposite."""
        self._commitEditor()
        if rows is None:
            rows = [self.row(item) for item in self.selectedItems()]
        if self.count() - 1 in rows:
            return
        [item.setSelected(False) for item in self.selectedItems()]
        if not yourlist:
            yourlist = self.yourlist
        rows = sorted(rows)
        if len(rows) == 0:
            rows.append(0)
        lastindex = rows[0]
        groups = {lastindex: [lastindex]}
        lastrow = lastindex
        for row in rows[1:]:
            if row - 1 == lastindex:
                groups[lastrow].append(row)
            else:
                groups[row] = [row]
                lastrow = row
            lastindex = row

        for group in groups:
            item = self.takeItem(group + len(groups[group]))
            if yourlist:
                temp = copy(yourlist[group + len(groups[group])])
                for index in reversed(groups[group]):
                    yourlist[index + 1] = copy(yourlist[index])
                yourlist[group] = temp
            self.insertItem(group, item)

        [self.item(row + 1).setSelected(True) for row in rows]

    def selectedItems(self):
        return [item for item in map(self.item, range(self.count())) if item.isSelected()]


class ListButtons(QVBoxLayout):
    """A Layout that contains five buttons usually
    associated with listboxes. They are
    add, edit, movedown, moveup and remove.

    Each button, when clicked sends signal with the
    buttons name. e.g. add sends SIGNAL("add").

    You can find them all in the widgets attribute."""

    addSignal = pyqtSignal(name='add')
    removeSignal = pyqtSignal(name='remove')
    moveupSignal = pyqtSignal(name='moveup')
    movedownSignal = pyqtSignal(name='movedown')
    editSignal = pyqtSignal(name='edit')
    duplicateSignal = pyqtSignal(name='duplicate')

    def __init__(self, parent=None):
        QVBoxLayout.__init__(self, parent)
        self.addButton = QToolButton()
        self.addButton.setIcon(get_icon('list-add'))
        self.addButton.setToolTip(translate('List Buttons', 'Add'))
        self.removeButton = QToolButton()
        self.removeButton.setIcon(get_icon('list-remove'))
        self.removeButton.setToolTip(translate('List Buttons', 'Remove'))
        self.removeButton.setShortcut('Delete')
        self.moveupButton = QToolButton()
        self.moveupButton.setArrowType(Qt.ArrowType.UpArrow)
        self.moveupButton.setToolTip(translate('List Buttons', 'Move Up'))
        self.movedownButton = QToolButton()
        self.movedownButton.setArrowType(Qt.ArrowType.DownArrow)
        self.movedownButton.setToolTip(translate('List Buttons', 'Move Down'))
        self.editButton = QToolButton()
        self.editButton.setIcon(get_icon('document-edit'))
        self.editButton.setToolTip(translate('List Buttons', 'Edit'))
        self.duplicateButton = QToolButton()
        self.duplicateButton.setIcon(get_icon('edit-copy'))
        self.duplicateButton.setToolTip(translate('List Buttons', 'Duplicate'))
        self.copyButton = QToolButton()
        self.copyButton.setToolTip(translate('List Buttons', 'Copy to clipboard'))
        self.pasteButton = QToolButton()
        self.pasteButton.setToolTip(translate('List Buttons', 'Paste from clipboard'))

        self.widgets = [
            self.addButton,
            self.editButton,
            self.duplicateButton,
            self.removeButton,
            self.moveupButton,
            self.movedownButton,
        ]
        [self.addWidget(widget) for widget in self.widgets]
        self.insertStretch(4)
        self.insertSpacing(4, 6)
        [z.setIconSize(QSize(16, 16)) for z in self.widgets]
        self.addStretch()

        self.addButton.clicked.connect(self.addClicked)
        self.removeButton.clicked.connect(self.removeClicked)
        self.moveupButton.clicked.connect(self.moveupClicked)
        self.movedownButton.clicked.connect(self.movedownClicked)
        self.editButton.clicked.connect(self.editClicked)
        self.duplicateButton.clicked.connect(self.duplicateClicked)

    def connectToWidget(self, widget, add=None, edit=None, remove=None, moveup=None, movedown=None, duplicate=None):
        l = ['add', 'edit', 'remove']
        if moveup:
            l.append('moveup')
        if movedown:
            l.append('movedown')
        if duplicate:
            l.append('duplicate')
        connections = dict([(z, v) for z, v in zip(l, [add, edit, remove, moveup, movedown, duplicate]) if v])
        connect = lambda a: getattr(self, a).connect(connections[a] if a in connections else getattr(widget, a))
        list(map(connect, l))

    def addClicked(self):
        self.addSignal.emit()

    def setEnabled(self, value):
        [w.setEnabled(value) for w in self.widgets]
        super().setEnabled(value)

    def removeClicked(self):
        self.removeSignal.emit()

    def moveupClicked(self):
        self.moveupSignal.emit()

    def movedownClicked(self):
        self.movedownSignal.emit()

    def editClicked(self):
        self.editSignal.emit()

    def duplicateClicked(self):
        self.duplicateSignal.emit()


class MoveButtons(QWidget):
    indexChanged = pyqtSignal(int, name='indexChanged')

    def __init__(self, arrayname, index=0, orientation=HORIZONTAL, parent=None):
        QWidget.__init__(self, parent)
        self.next = QPushButton(translate('List Buttons', '&>>'))
        self.prev = QPushButton(translate('List Buttons', '&<<'))
        if orientation == VERTICAL:
            box = QVBoxLayout()
            box.addWidget(self.next, 0)
            box.addWidget(self.prev, 0)
        else:
            box = QHBoxLayout()
            box.addWidget(self.prev)
            box.addWidget(self.next)

        self.arrayname = arrayname

        self.setLayout(box)
        self.index = index
        self.next.clicked.connect(self.nextClicked)
        self.prev.clicked.connect(self.prevClicked)

    @property
    def index(self):
        return self._currentindex

    @index.setter
    def index(self, index):
        try:
            if index >= len(self.arrayname) or index < 0:
                return
            else:
                self._currentindex = index
                if self._currentindex >= len(self.arrayname) - 1:
                    self.next.setEnabled(False)
                else:
                    self.next.setEnabled(True)

                if self._currentindex <= 0:
                    self.prev.setEnabled(False)
                else:
                    self.prev.setEnabled(True)
        except TypeError:
            'Probably arrayname is None or something.'
            self.prev.setEnabled(False)
            self.next.setEnabled(False)

        if (not self.prev.isEnabled()) and (not self.next.isEnabled()):
            self.prev.hide()
            self.next.hide()
        else:
            self.prev.show()
            self.next.show()

        self.indexChanged.emit(index)

    def nextClicked(self):
        self.index += 1

    def prevClicked(self):
        self.index -= 1


class OKCancel(QHBoxLayout):
    """A dialog's row of OK and Cancel, which emits ok and cancel."""

    ok = pyqtSignal(name='ok')
    cancel = pyqtSignal(name='cancel')

    def __init__(self, parent=None):
        QHBoxLayout.__init__(self, parent)

        dbox = QDialogButtonBox()
        self.okButton = dbox.addButton(QDialogButtonBox.StandardButton.Ok)
        self.cancelButton = dbox.addButton(QDialogButtonBox.StandardButton.Cancel)
        self.addStretch()
        self.addWidget(dbox)

        # The words of Qt's default theme. The desktop's own theme can name
        # them in the system's language, or with an Alt letter the window
        # already uses (&Cancel beside Match &Case).
        self.okButton.setText(translate('QPlatformTheme', 'OK'))
        self.cancelButton.setText(translate('QPlatformTheme', 'Cancel'))

        self.okButton.clicked.connect(self.yes)
        self.cancelButton.clicked.connect(self.no)

    def yes(self):
        self.ok.emit()

    def no(self):
        self.cancel.emit()


class ArtworkLabel(QGraphicsView):
    newImages = pyqtSignal(list, name='newImages')
    clicked = pyqtSignal(name='clicked')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Roles, not a copy of the palette, so a change of theme shows.
        self.setBackgroundRole(QPalette.ColorRole.Window)
        self.viewport().setBackgroundRole(QPalette.ColorRole.Window)
        self.setAutoFillBackground(True)

        self._svg = QGraphicsSvgItem()
        self._pixmap = QGraphicsPixmapItem()
        self._pixmap.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene = QGraphicsScene()
        self._scene.addItem(self._svg)
        self._scene.addItem(self._pixmap)
        self._shown_pixmap = None
        self.setScene(self._scene)
        self.setSceneRect(QRectF())

        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls():
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls():
            filenames = [url.toLocalFile() or url.toString() for url in mime.urls()]
            self.newImages.emit(filenames)
        super().dropEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.buttons() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def resizeEvent(self, event=None):
        if event is not None:
            super().resizeEvent(event)
        if self._svg.isVisible():
            item = self._svg
        else:
            item = self._pixmap
        self.setSceneRect(item.boundingRect())
        # The rectangle, not the item: an item is fitted without its
        # transparent edges, and scroll bars for those come and go forever.
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def setPixmap(self, pixmap, data=None):
        if isinstance(pixmap, str):
            renderer = QSvgRenderer(QByteArray(bytes(pixmap, 'utf-8')), self._svg)
            self._svg.setSharedRenderer(renderer)
            self._pixmap.setVisible(False)
            self._svg.setVisible(True)
        else:
            self._data = data
            self._pixmap.setPixmap(pixmap)
            self._svg.setVisible(False)
            self._pixmap.setVisible(True)
        self.resizeEvent()


class PicWidget(QWidget):
    """A widget that shows a file's pictures.

    images is a list of mutagen.id3.APIC objects.
    It allows the user to edit, save and delete whichever
    picture the user wants, by right-clicking on it.

    In addition, there are buttons to browse through
    all the pictures.

    Some important attributes are:
    currentImage -> The index of the current image
    maxImage -> Shows the current image fullsized.
    setImages -> Guess
    addImage -> Guess again...but it also shows and open file dialog.
    removeImage -> Removes the current image.
    next and prevImage -> Moves to the next and previous image.
    saveToFile -> Save the current image to file.
    showbuttons -> If True, the >> and << buttons are always shown. If False,
                    they are shown depending on context."""

    imageChanged = pyqtSignal(name='imageChanged')

    def __init__(self, images=None, imagetags=None, parent=None, readonly=None, buttons=False):
        """Initialises the widget.

        images -> A list of images as described in the classes docstring.
        parent -> Qt parent
        readonly -> indexes of images that are readonly. Can be changed by modifying
                    the readonly attribute.
        buttons -> If True, then the Add, Edit, etc. Buttons are shown.
                   If False, then these functions can be found by right clicking
                   on the picture."""

        self._contextFormat = translate('Artwork Context', '{}/{}')

        QWidget.__init__(self, parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sizePolicy().setVerticalStretch(0)
        self.sizePolicy().setHorizontalStretch(3)

        self.lastfilename = '~'
        self.currentFile = None
        self.filePattern = 'folder.jpg'

        self.label = ArtworkLabel()
        self.label.setFrameStyle(QFrame.Shape.Box)

        self.label.setMinimumSize(200, 170)
        if buttons:
            self.label.setMaximumSize(200, 170)
        self._itags = []

        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.newImages.connect(lambda filenames: self.addImages(self.loadPics(*filenames)))

        self._image_size = QLabel()
        self._image_size.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self._image_desc = QLineEdit(self)

        self._image_desc.setPlaceholderText(translate('Artwork', 'Enter a description'))

        self._image_desc.setToolTip(
            translate(
                'Artwork',
                '<p>Enter a description for the current cover.</p>'
                '<p>For ID3 tags the description has to be different for each '
                "cover as per the ID3 spec. If they don't differ then spaces "
                'are appended to the description when the tag is saved.</p>',
            )
        )
        self._image_desc.textEdited.connect(self.setDescription)
        controls = QVBoxLayout()

        if buttons:
            dbox = QVBoxLayout()
            label = QLabel(translate('Artwork', '&Description'))
            label.setBuddy(self._image_desc)
            dbox.addWidget(label)
            dbox.addWidget(self._image_desc)
            controls.addLayout(dbox)
            self._image_type = QComboBox(self)
            self._image_type.addItems([title for title, short in imagetypes])
            dbox = QVBoxLayout()
            label = QLabel(translate('Artwork', '&Type'))
            label.setBuddy(self._image_type)
            dbox.addWidget(label)
            dbox.addWidget(self._image_type)
            controls.addLayout(dbox)
        else:
            self._image_type = CoverButton(self)
            hbox = QHBoxLayout()
            hbox.addWidget(self._image_desc, 1)
            hbox.addWidget(self._image_type)
            controls.addLayout(hbox)
        self._image_type.setToolTip(translate('Artwork', '<p>Select a cover type for the artwork.</p>'))
        self._image_type.currentIndexChanged.connect(self.setType)

        self.showbuttons = True

        if not readonly:
            readonly = []
        self.readonly = readonly

        self.next = QToolButton()
        self.next.setArrowType(Qt.ArrowType.RightArrow)
        self.prev = QToolButton()
        self.prev.setArrowType(Qt.ArrowType.LeftArrow)
        self.next.clicked.connect(self.nextImage)
        self.prev.clicked.connect(self.prevImage)

        self._contextlabel = QLabel()
        self._contextlabel.setVisible(False)
        if buttons:
            movebuttons = QHBoxLayout()
            movebuttons.addStretch()
            movebuttons.addWidget(self.prev)
            movebuttons.addWidget(self.next)
            movebuttons.addWidget(self._contextlabel)
            movebuttons.addStretch()
        else:
            self.next.setArrowType(Qt.ArrowType.UpArrow)
            self.prev.setArrowType(Qt.ArrowType.DownArrow)
            movebuttons = QVBoxLayout()
            movebuttons.addStretch()
            movebuttons.addWidget(self.next)
            movebuttons.addWidget(self.prev)
            movebuttons.addStretch()

        vbox = QVBoxLayout()
        v = QVBoxLayout()
        if buttons:
            v.addWidget(self.label)
            v.addWidget(self._image_size)
        else:
            v.addStretch()
            v.addWidget(self.label)
            v.addWidget(self._image_size)
            v.addStretch()

        h = QHBoxLayout()
        h.addStretch()
        h.addLayout(v)
        if not buttons:
            h.addLayout(movebuttons)
            context_box = QHBoxLayout()
            context_box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            context_box.addWidget(self._contextlabel)
            vbox.addLayout(context_box)
        h.addStretch()
        vbox.addLayout(h)

        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.addLayout(controls)
        if buttons:
            vbox.addLayout(movebuttons)
        vbox.addStretch()
        vbox.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.label.clicked.connect(self.maxImage)

        hbox = QHBoxLayout()
        hbox.addLayout(vbox)
        hbox.addStrut(12)
        hbox.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.setLayout(hbox)

        if buttons:
            listbuttons = ListButtons()
            listbuttons.duplicateButton.hide()
            self.addpic = listbuttons.addButton
            self.removepic = listbuttons.removeButton
            # The field list's Remove owns Delete; two would be ambiguous.
            self.removepic.setShortcut(QKeySequence())
            self.editpic = listbuttons.editButton
            self.savepic = QToolButton()
            self.savepic.setIcon(get_icon('document-save'))
            self.savepic.setIconSize(QSize(16, 16))
            self.copypic = listbuttons.copyButton
            self.pastepic = listbuttons.pasteButton
            listbuttons.insertWidget(3, self.savepic)
            listbuttons.moveupButton.hide()
            listbuttons.movedownButton.hide()
            signal = 'clicked'
            hbox.addLayout(listbuttons)

        else:
            self.label.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
            self.savepic = QAction(translate('Artwork', '&Save cover to file'), self)
            self.label.addAction(self.savepic)

            self.addpic = QAction(translate('Artwork', '&Add cover'), self)
            self.label.addAction(self.addpic)

            self.copypic = QAction(translate('Artwork', 'C&opy cover'), self)
            self.label.addAction(self.copypic)

            self.pastepic = QAction(translate('Artwork', '&Paste cover'), self)
            self.label.addAction(self.pastepic)

            self.removepic = QAction(translate('Artwork', '&Remove cover'), self)
            self.label.addAction(self.removepic)

            self.editpic = QAction(translate('Artwork', '&Change cover'), self)
            self.label.addAction(self.editpic)
            signal = 'triggered'

        getattr(self.addpic, signal).connect(self.addImage)
        getattr(self.removepic, signal).connect(self.removeImage)
        self.edit = partial(self.addImage, True)
        getattr(self.editpic, signal).connect(self.edit)
        getattr(self.savepic, signal).connect(self.saveToFile)
        getattr(self.copypic, signal).connect(self.copyImage)
        getattr(self.pastepic, signal).connect(self.pasteImage)

        # Put a listener on clipboard changes for checking if there's an image
        QApplication.clipboard().dataChanged.connect(self.clipboardChange)
        # Call it manually for the first time status
        self.clipboardChange()

        self.win = PicWin(parent=self)
        self._currentImage = -1
        self.images = []
        self._lastdata = None

        if not images:
            images = []

        if not imagetags:
            imagetags = []

        self.setImages(images, imagetags)

    @property
    def context(self):
        return self._contextlabel.text()

    @context.setter
    def context(self, text):
        if not text:
            self._contextlabel.setVisible(False)
            self._contextlabel.setText('')
        else:
            self._contextlabel.setText(translate('Artwork Context', text))
            self._contextlabel.setVisible(True)

    def setDescription(self, text):
        """Sets the description of the current image to the text in the
        description text box."""
        self.images[self.currentImage]['description'] = str(text)
        self.imageChanged.emit()

    def setType(self, index):
        """Like setDescription, but for imagetype"""
        try:
            self.images[self.currentImage]['imagetype'] = index
            self.imageChanged.emit()
        except IndexError:
            pass

    def addImage(self, edit=False, filename=None):
        """Adds an image from the given filename to self.images.

        If a filename is not given, then an open file dialog is shown.
        If edit is True, then the current image is changed."""

        if not filename:
            default_fn = os.path.join(os.path.dirname(self.lastfilename), 'folder.jpg')
            selectedFile = QFileDialog.getOpenFileName(
                self,
                translate('Artwork', 'Select Image...'),
                default_fn,
                translate(
                    'Artwork',
                    'JPEG & PNG Images (*.jpg *.jpeg *.png);;JPEG Images (*.jpg *.jpeg);;PNG Images (*.png);;All Files(*.*)',
                ),
            )
            filename = selectedFile[0]

        if not filename:
            return
        self.lastfilename = filename
        pic = self.loadPics(filename)
        if pic:
            pic = pic[0]
            if edit and self.images:
                pic.pop('description')
                pic.pop('imagetype')
                self.images[self.currentImage].update(pic)
                self.currentImage = self.currentImage
            else:
                if not self.images:
                    self.setImages([pic])
                else:
                    self.images.append(pic)
                    self.currentImage = len(self.images) - 1
            self.imageChanged.emit()

    def pasteImage(self):
        clipboard = QApplication.clipboard()
        image = clipboard.image()
        if not image.isNull():
            data = None
            mimedata = clipboard.mimeData()
            for mime in COVER_MIMES:
                if mimedata.hasFormat(mime):
                    raw = bytes(mimedata.data(mime))
                    if get_mime(raw) == mime and QImage.fromData(raw).size() == image.size():
                        data = raw
                        break
            if data is not None and image.hasAlphaChannel():
                data = None
            if data is None:
                if image.hasAlphaChannel():
                    clean_image = QImage(image.size(), QImage.Format.Format_RGB888)
                    clean_image.fill(Qt.GlobalColor.white)
                    painter = QPainter(clean_image)
                    painter.drawImage(0, 0, image)
                    painter.end()
                    image = clean_image
                ba = QByteArray()
                buffer = QBuffer(ba)
                buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                image.save(buffer, 'JPG')
                data = bytes(buffer.data())
            pic = {
                'data': data,
                'height': image.height(),
                'width': image.width(),
                'size': len(data),
                'mime': get_mime(data),
                'description': '',
                'imagetype': 3,
            }
            self.addImages([pic])

    def copyImage(self):
        if self.images and self.currentImage > -1:
            cover = self.images[self.currentImage]
            image = QImage()
            image.loadFromData(cover['data'])
            mimedata = QMimeData()
            mimedata.setImageData(image)
            # Programs that read only the image get it; paste reads the
            # cover's own bytes.
            mime = get_mime(cover['data'])
            if mime in COVER_MIMES:
                mimedata.setData(mime, QByteArray(cover['data']))
            QApplication.clipboard().setMimeData(mimedata)

    def addImages(self, images):
        if not self._itags or not images:
            return
        if self.images:
            index = len(self.images)
            self.images.extend(images)
            self.currentImage = index
        else:
            self.setImages(images)
        self.imageChanged.emit()

    def close(self):
        self.win.close()
        QWidget.close(self)

    def enableButtons(self):
        """Enables or disables buttons depending on context.

        With < 1 image in self.images,
        they're hidden unless overridden by self.showbuttons."""
        if not self.images:
            self.next.setEnabled(False)
            self.prev.setEnabled(False)
        else:
            if self.currentImage >= len(self.images) - 1:
                self.next.setEnabled(False)
            else:
                self.next.setEnabled(True)
            if self.currentImage <= 0:
                self.prev.setEnabled(False)
            else:
                self.prev.setEnabled(True)

        if not self.showbuttons and not self.next.isEnabled() and not self.prev.isEnabled():
            self.next.hide()
            self.prev.hide()
        else:
            self.next.show()
            self.prev.show()

    @property
    def currentImage(self):
        """Get or set the index of the current image. If the index isn't valid
        then a blank image is loaded."""
        return self._currentImage

    @currentImage.setter
    def currentImage(self, num):
        while True:
            # A lot of files have corrupt picture data. I just want to
            # skip those and not have the user be any wiser.
            try:
                data = self.images[num]['data']
            except IndexError:
                self.setNone()
                return

            if isinstance(data, bytes) and data.startswith(b'<?xml'):
                image = data
                break
            elif isinstance(data, str) and data.startswith('<?xml'):
                image = data
                break
            else:
                image = QPixmap()
                if not image.loadFromData(data):
                    del self.images[num]
                else:
                    break

        [action.setEnabled(True) for action in (self.editpic, self.savepic, self.removepic, self.copypic)]

        if hasattr(self, '_itags'):
            self.setImageTags(self._itags)
        if num in self.readonly:
            self.editpic.setEnabled(False)
            self.removepic.setEnabled(False)
            self.copypic.setEnabled(False)
            self._image_desc.setEnabled(False)
            self._image_type.setEnabled(False)
            self.savepic.setEnabled(False)
        if data != self._lastdata or self._lastdata is None:
            if isinstance(image, str):
                self.label.setPixmap(image, data)
                self.win.setImage(image)
                self.pixmap = None
            else:
                self.pixmap = image
                self.label.setPixmap(self.pixmap, data)
                self.win.setImage(self.pixmap)

        if isinstance(image, QPixmap):
            self._image_size.setText(f'{image.width()}x{image.height()}')
        else:
            self._image_size.setText('')

        self._lastdata = data
        self._image_desc.blockSignals(True)
        desc = self.images[num].get('description', translate('Artwork', 'Enter a description'))
        self._image_desc.setText(desc)
        self._image_desc.blockSignals(False)
        self._image_type.blockSignals(True)
        try:
            self._image_type.setCurrentIndex(self.images[num]['imagetype'])
        except KeyError:
            self._image_type.setCurrentIndex(3)
        self._image_type.blockSignals(False)
        self._currentImage = num
        self.context = self._contextFormat.format(str(num + 1), str(len(self.images)))
        self.label.setFrameStyle(QFrame.Shape.NoFrame)
        self.enableButtons()
        # self.resizeEvent()

    def maxImage(self):
        """Shows a window with the picture fullsized."""
        if self.win.isVisible():
            self.win.hide()
        elif self.currentImage not in self.readonly:
            self.win = PicWin(self.pixmap, self)
            self.win.show()

    def nextImage(self):
        self.currentImage += 1

    def prevImage(self):
        self.currentImage -= 1

    def saveToFile(self):
        """Opens a dialog that allows the user to save,
        the image in the current file to disk."""
        from .functions import ParseError, save_artwork

        error = None
        if self.currentFile is not None and self.filePattern:
            try:
                tempfilename = save_artwork(self.currentFile, self.filePattern, self.currentFile, write=False)
            except ParseError as e:
                error = e.message
                tempfilename = save_artwork(self.currentFile, 'folder', self.currentFile, write=False)
            if not tempfilename:
                tempfilename = os.path.join(self.currentFile.dirpath, 'folder.jpg')
        else:
            tempfilename = os.path.join(os.path.dirname(self.lastfilename), 'folder.jpg')
        if self.currentImage > -1:
            selectedFile = QFileDialog.getSaveFileName(
                self,
                translate('Artwork', 'Save artwork as...'),
                tempfilename,
                translate('Artwork', 'JPEG Images (*.jpg);;PNG Images (*.png);;All Files(*.*)'),
            )
            if error:
                # Listed only now: the Messages window would open over the dialog.
                errormsg(self, error, 1)
            filename = selectedFile[0]
            if not filename:
                return
            try:
                with open(filename, 'wb') as f:
                    f.write(self.images[self.currentImage]['data'])
            except OSError as e:
                logging.error(
                    QT_TRANSLATE_NOOP('Messages', "Couldn't write the cover to %s: %s"),
                    filename,
                    messages.reason(e),
                    exc_info=e,
                    extra={'expected': True},
                )

    def setNone(self):
        self.label.setFrameStyle(QFrame.Shape.Box)
        self.label.setPixmap(QPixmap())
        self._image_size.setText('')
        self.pixmap = None
        self.images = []
        self._currentImage = -1
        self._image_desc.setEnabled(False)
        self._image_type.setEnabled(False)
        [action.setEnabled(False) for action in (self.editpic, self.savepic, self.removepic)]
        self.context = QT_TRANSLATE_NOOP('Artwork Context', 'No Images')
        self._lastdata = None

    def setImages(self, images, imagetags=None, default=0):
        """Sets images. images are dictionaries as described in the class docstring."""
        if imagetags:
            self.setImageTags(imagetags)
        if images:
            self.images = images
            self.currentImage = default
        else:
            self.setNone()
        self.enableButtons()

    def removeImage(self):
        """Removes the current image."""
        if len(self.images) >= 1:
            del self.images[self.currentImage]
            if self.currentImage >= len(self.images) - 1 and self.currentImage > 0:
                self.currentImage = len(self.images) - 1
            else:
                self.currentImage = self.currentImage
        self.imageChanged.emit()

    def loadPics(self, *filenames):
        """Loads pictures from the filenames.

        The filenames need to be passes as str arguments, one filename
        per argument. Lists and tuples need to be unpacked by the caller."""
        images = []

        for filename in filenames:
            image = QImage()
            try:
                if os.path.isabs(filename):
                    with open(filename, 'rb') as f:
                        data = f.read()
                else:
                    data = http.fetch(filename, wait=False)
            except OSError as e:
                logging.error(
                    QT_TRANSLATE_NOOP('Messages', "Couldn't read the cover %s: %s"),
                    filename,
                    messages.reason(e),
                    exc_info=e,
                    extra={'expected': True},
                )
                continue

            if not image.loadFromData(data):
                try:
                    import io

                    from PIL import Image

                    with Image.open(io.BytesIO(data)) as pil_img:
                        if pil_img.mode in ('RGBA', 'LA') or (pil_img.mode == 'P' and 'transparency' in pil_img.info):
                            bg = Image.new('RGB', pil_img.size, (255, 255, 255))
                            bg.paste(pil_img.convert('RGBA'), mask=pil_img.convert('RGBA').split()[3])
                            pil_img = bg
                        elif pil_img.mode != 'RGB':
                            pil_img = pil_img.convert('RGB')
                        out = io.BytesIO()
                        pil_img.save(out, format='PNG')
                        data = out.getvalue()
                except ImportError, OSError, ValueError:
                    pass

            if image.loadFromData(data):
                pic = {
                    'data': data,
                    'height': image.height(),
                    'width': image.width(),
                    'size': len(data),
                    'mime': get_mime(data),
                    'description': '',
                    'imagetype': 3,
                }
                images.append(pic)

        return images

    def setImageTags(self, itags):
        tags = {
            DESCRIPTION: self._image_desc.setEnabled,
            DATA: self.label.setEnabled,
            IMAGETYPE: self._image_type.setEnabled,
        }
        self.enableButtons()
        if not itags:
            self.addpic.setEnabled(False)
        else:
            self.addpic.setEnabled(True)
        for z in itags:
            try:
                tags[z](True)
            except KeyError:
                pass

        others = [z for z in tags if z not in itags]
        if len(others) == len(tags):
            self.next.setEnabled(False)
            self.prev.setEnabled(False)
        for z in others:
            tags[z](False)
        self._itags = itags

    def clipboardChange(self):
        """Test if clipboard has a valid image, and enable menu according it."""
        image = QApplication.clipboard().image()
        self.pastepic.setEnabled(not image.isNull())


class PicWin(QDialog):
    """A windows that shows an image."""

    def __init__(self, pixmap=None, parent=None):
        """Loads the image specified in QPixmap pixmap.
        If picture is clicked, the window closes.

        If you don't want to load an image when the class
        is created, let pixmap = None and call setImage later."""
        QDialog.__init__(self, parent)
        self._title = QApplication.translate('Dialogs', 'Album Art')
        self.setWindowTitle(self._title)
        self.label = ArtworkLabel()

        vbox = QVBoxLayout()
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.addWidget(self.label)
        self.setLayout(vbox)

        if pixmap is not None:
            self.setImage(pixmap)

        self.label.clicked.connect(self.close)

    def setImage(self, pixmap):
        maxsize = self.screen().availableGeometry().size()
        self.label.setPixmap(pixmap)
        if hasattr(pixmap, 'size'):
            size = pixmap.size()
            res = f': {size.width()}x{size.height()}'
            self.setWindowTitle(f'{self._title}{res}')
            if size.height() < maxsize.height() and size.width() < maxsize.width():
                self.setMinimumSize(size)
                self.setMaximumSize(size)
            else:
                self.setMaximumSize(maxsize)
        else:
            self.setMaximumSize(maxsize)


class ProgressWin(QDialog):
    canceled = pyqtSignal(name='canceled')

    def __init__(
        self, parent: QObject | None = None, maximum: int = 100, progresstext: str = '', showcancel: bool = True
    ) -> None:
        QDialog.__init__(self, parent)
        self._infunc = False
        self._cached = 0
        self.setModal(True)
        self.setWindowTitle(translate('Progress Dialog', 'Please Wait...'))
        self._format = translate('Progress Dialog', '{}{} of {}...')

        self.ptext = progresstext

        self.pbar = QProgressBar(self)

        self.pbar.setRange(0, maximum)

        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        if maximum <= 0:
            self.pbar.setTextVisible(False)
            if not progresstext:
                self.label.setVisible(False)
            else:
                self.label.setText(progresstext)
            self.ptext = ''

        cancel = QPushButton(translate('QPlatformTheme', 'Cancel'))
        cbox = QHBoxLayout()
        cbox.addStretch()
        cbox.addWidget(cancel)
        if not showcancel:
            cancel.hide()

        vbox = QVBoxLayout()
        vbox.addWidget(self.label)
        vbox.addWidget(self.pbar)
        vbox.addLayout(cbox)
        self.setLayout(vbox)
        self.wasCanceled = False
        self.rejected.connect(self.cancel)
        cancel.clicked.connect(self.cancel)

        if maximum > 0:
            self.setValue(1)
        else:
            self._timer = QTimer(self)
            self._timer.setInterval(100)

            def update():
                self.setValue(self.pbar.value() + 1)

            self._timer.timeout.connect(update)

        if maximum <= 0:
            self._timer.start()

    def setValue(self, value: int) -> None:
        if self._infunc:
            return
        self._infunc = True
        if self.ptext:
            self.pbar.setTextVisible(False)
            self.label.setText(self._format.format(self.ptext, value, self.pbar.maximum()))
        self.pbar.setValue(value)
        self._infunc = False
        # The value is the item being worked on, from 1, so the last one is
        # done only past the maximum. Closing cancels, which would stop a
        # write thread restarted after an error before the last item.
        if self.pbar.maximum() and value > self.pbar.maximum():
            self.close()

    def cancel(self) -> None:
        self.wasCanceled = True
        self.canceled.emit()
        self.close()

    def closeEvent(self, event):
        if hasattr(self, '_timer'):
            self._timer.stop()
        super().closeEvent(event)

    @property
    def value(self) -> int:
        return self.pbar.value()


class PuddleCombo(QWidget):
    editTextChanged = pyqtSignal(str, name='editTextChanged')

    def __init__(self, name, default=None, parent=None):
        QWidget.__init__(self, parent)
        hbox = QHBoxLayout()
        hbox.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)

        self.remove = QToolButton()
        self.remove.setIcon(get_icon('list-remove'))
        self.remove.setToolTip(translate('Combo Box', 'Remove current item.'))
        self.remove.setIconSize(QSize(13, 13))
        self.remove.clicked.connect(self.removeCurrent)

        hbox.addWidget(self.combo)
        hbox.addWidget(self.remove)
        self.setLayout(hbox)

        self.combo.setEditable(True)
        # The default completer is case-insensitive and, on Enter, swaps what
        # was typed for an entry that differs only in case.
        self.combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseSensitive)

        self.setEditText = self.combo.setEditText
        self.currentText = self.combo.currentText

        self.name = name
        cparser = PuddleConfig()
        self.filename = os.path.join(os.path.dirname(cparser.filename), 'combos')
        if not default:
            default = []
        cparser.filename = self.filename
        items = cparser.get(self.name, 'values', default)
        newitems = []
        [newitems.append(z) for z in items if z not in newitems]
        self.combo.addItems(newitems)
        self.combo.editTextChanged.connect(self._editTextChanged)

    def load(self, name=None, default=None):
        if name:
            self.name = name
        if not default:
            default = []
        self.combo.clear()
        cparser = PuddleConfig(self.filename)
        self.combo.addItems(cparser.get(self.name, 'values', default))

    def save(self):
        values = [str(self.combo.itemText(index)) for index in range(self.combo.count())]
        values.append(str(self.combo.currentText()))
        cparser = PuddleConfig(self.filename)
        cparser.set(self.name, 'values', values)

    def removeCurrent(self):
        self.combo.removeItem(self.combo.currentIndex())

    def _editTextChanged(self, text):
        self.editTextChanged.emit(text)

    def closeEvent(self, event):
        QWidget.closeEvent(self, event)

        self.save()


class PuddleDock(QDockWidget):
    """A normal QDockWidget that emits a 'visibilitychanged' signal
    when...uhm...it changes visibility."""

    _controls = {}
    _keeps_height = False
    visibilitychanged = pyqtSignal(bool, name='visibilitychanged')

    def __init__(self, title, control=None, parent=None, status=None):
        QDockWidget.__init__(self, translate('Dialogs', title), parent)
        self.title = title
        if control:
            control = control(status=status)
            self.setObjectName(title)
            self._control = control
            self._controls.update({title: control})
            if getattr(control, 'scrollable', False):
                # So a control taller than the screen scrolls instead of
                # making the window taller.
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QFrame.Shape.NoFrame)
                scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                scroll.setWidget(control)
                self.setWidget(scroll)
            else:
                self.setWidget(control)
            if getattr(control, 'keeps_height', False):
                # So the window stacked with it takes the extra height when
                # the main window grows. Set on the control instead, this
                # would also stop the user from making it taller.
                self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
                self._keeps_height = True

    def event(self, event):
        handled = QDockWidget.event(self, event)
        if event.type() == QEvent.Type.LayoutRequest and self._keeps_height:
            # Qt keeps the height even when a larger font needs more, and
            # the window then covers the one below it or the status bar.
            needed = self.minimumSizeHint().height()
            if self.height() <= needed and self.isVisible() and not self.isFloating():
                self.parentWidget().resizeDocks([self], [needed], Qt.Orientation.Vertical)
        return handled

    def setVisible(self, visible):
        QDockWidget.setVisible(self, visible)
        self.visibilitychanged.emit(visible)


class PuddleHeader(QHeaderView):
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)

        self.setSortIndicatorShown(True)
        self.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.setSectionsMovable(True)
        self.setSectionsClickable(True)

    def getMenu(self, actions=None):
        model = self.model()

        def create_action(section):
            title = str(model.headerData(section, self.orientation()))
            action = QAction(title, self)
            action.setCheckable(True)

            def change_visibility(value):
                if value:
                    self.showSection(section)
                else:
                    self.hideSection(section)

            if self.isSectionHidden(section):
                action.setChecked(False)
            else:
                action.setChecked(True)
            action.toggled.connect(change_visibility)
            return action

        header_actions = [create_action(section) for section in range(self.count())]

        menu = QMenu(self)
        if actions:
            [menu.addAction(a) for a in actions]
            menu.addSeparator()
        [menu.addAction(a) for a in header_actions]
        return menu

    def contextMenuEvent(self, event):
        menu = self.getMenu()
        menu.exec(event.globalPos())


class PuddleStatus:
    _status = {}

    def __init__(self):
        object.__init__(self)

    def __setitem__(self, name, val):
        self._status[name] = val

    def __getitem__(self, name):
        x = self._status.get(name)
        if callable(x):
            return x()
        return x


# How long, in seconds, quitting waits for the threads still running
# before puddletag closes without them.
QUIT_WAIT = 5
# The PuddleThreads started and not finished: start() adds one, _finish
# takes it out.
_running = set()


def stop_threads(limit: float = QUIT_WAIT) -> None:
    """Run when puddletag quits. Asks each running PuddleThread to stop
    (its stop), then waits for them, limit seconds at most in all, but
    for one with finish_at_quit until it ends. One still running then is
    let go: taken from its parent, and from Python, so nothing destroys
    it while it runs (Qt aborts the process then); it ends with the
    process."""
    running = []
    for thread in list(_running):
        if sip.isdeleted(thread) or not thread.isRunning():
            _running.discard(thread)
        else:
            running.append(thread)
    for thread in running:
        if thread.stop is not None:
            thread.stop()
    deadline = QDeadlineTimer(round(limit * 1000))
    for thread in running:
        if thread.finish_at_quit:
            thread.wait()
        elif not thread.wait(deadline):
            logging.debug('Quit without waiting longer for %s', getattr(thread.command, '__qualname__', thread.command))
            _running.discard(thread)
            thread.setParent(None)
            sip.transferto(thread, None)


class PuddleThread(QThread):
    """puddletag rudimentary threading.
    pass a command to run in another thread. The result
    is stored in retval.

    When puddletag quits it waits for the threads still running
    (stop_threads). Whoever starts one can set, before start(): stop, a
    function run in the window's thread that asks the command to end
    early; and finish_at_quit, True for a command that writes files and
    stops between two of them, which quitting waits for however long it
    takes."""

    threadfinished = pyqtSignal(object, name='threadfinished')
    statusChanged = pyqtSignal(str, name='statusChanged')
    enable_preview_mode = pyqtSignal(name='enable_preview_mode')
    setpreview = pyqtSignal(dict, name='setpreview')
    message = pyqtSignal(str, name='message')
    set_max = pyqtSignal(int, name='set_max')
    error = pyqtSignal(object, int, name='error')
    win = pyqtSignal(int, name='win')
    stop = None
    finish_at_quit = False

    def __init__(self, command: Callable[[], Any], parent: QObject | None = None) -> None:
        QThread.__init__(self, parent)
        self.finished.connect(self._finish)
        self.command = command
        self.retval = None

    def start(self, *args, **kwargs) -> None:
        _running.add(self)
        super().start(*args, **kwargs)

    def run(self) -> None:
        # print 'thread', self.command, time.time()
        try:
            self.retval = self.command()
        except StopIteration:
            self.retval = 'STOP'

    def _finish(self) -> None:
        # progress() starts the same thread again after an error: then it
        # is running again, and stays.
        if not self.isRunning():
            _running.discard(self)
        self.threadfinished.emit(self.retval)


def wait_for(thread: QThread, timeout: float | None = None) -> bool:
    """Returns once thread has finished, or after timeout seconds. The
    window's events run meanwhile, as processEvents() runs them, but the
    wait uses no CPU. True if the thread isn't running when it returns.
    Slots connected to the thread's finished or threadfinished run before
    it returns. Qt ends the wait early when puddletag quits (exit() ends
    every event loop)."""
    if not thread.isRunning():
        return True
    loop = QEventLoop()
    thread.finished.connect(loop.quit)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    if timeout is not None:
        timer.start(round(timeout * 1000))
    # It may have ended between the first check and the connection, when
    # nothing was connected to finished yet.
    if thread.isRunning():
        loop.exec()
    thread.finished.disconnect(loop.quit)
    return not thread.isRunning()


MODIFIER_NAMES = {Qt.Key.Key_Alt: 'Alt', Qt.Key.Key_Control: 'Ctrl', Qt.Key.Key_Meta: 'Meta', Qt.Key.Key_Shift: 'Shift'}
MODIFIERS = {
    Qt.Key.Key_Alt: Qt.KeyboardModifier.AltModifier,
    Qt.Key.Key_Control: Qt.KeyboardModifier.ControlModifier,
    Qt.Key.Key_Meta: Qt.KeyboardModifier.MetaModifier,
    Qt.Key.Key_Shift: Qt.KeyboardModifier.ShiftModifier,
}
# Qt's own order, the one menus show.
MODIFIER_ORDER = [Qt.Key.Key_Meta, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift]


class HeldModifiers:
    """Mixin for a QKeySequenceEdit: shows the modifiers held so far ("Ctrl+Shift"), which
    Qt leaves out while no key has come."""

    press_order = False  # True: in the order pressed, not Qt's

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._held = []
        self._shown = ''

    def _track(self, event):
        """Updates the held modifiers; returns True if the event's key is a modifier."""
        key = event.key()
        held = event.modifiers()
        if key in MODIFIERS:
            if event.type() == QEvent.Type.KeyPress:
                held |= MODIFIERS[key]
                if key not in self._held:
                    self._held.append(key)
            else:
                held &= ~MODIFIERS[key]
        self._held = [k for k in self._held if held & MODIFIERS[k]]
        return key in MODIFIERS

    def _show_held(self):
        if self.keySequence().isEmpty():
            keys = self._held if self.press_order else [k for k in MODIFIER_ORDER if k in self._held]
            self._shown = '+'.join(MODIFIER_NAMES[k] for k in keys)
            self.findChild(QLineEdit).setText(self._shown)

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if self._track(event):
            self._show_held()

    def keyReleaseEvent(self, event):
        super().keyReleaseEvent(event)
        # The Assign and Edit fields keep showing a released modifier; the cell drops it.
        if self._track(event) and self.press_order:
            self._show_held()

    def timerEvent(self, event):
        # A second after a lone modifier's release Qt ends the typing and blanks the field.
        super().timerEvent(event)
        if self.keySequence().isEmpty() and self._shown:
            self.findChild(QLineEdit).setText(self._shown)


class ShortcutEditor(HeldModifiers, QKeySequenceEdit):
    validityChanged = pyqtSignal(bool, name='validityChanged')

    def __init__(self, shortcuts=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setMaximumSequenceLength(1)
        # Tab and Shift+Tab move the focus.
        self.setFinishingKeyCombinations(
            [
                QKeyCombination(Qt.Key.Key_Tab),
                QKeyCombination(Qt.Key.Key_Backtab),
                QKeyCombination(Qt.KeyboardModifier.ShiftModifier, Qt.Key.Key_Backtab),
            ]
        )
        self._shortcuts = [] if shortcuts is None else shortcuts
        self._valid = False
        self.keySequenceChanged.connect(self._check)

    def _check(self, keys):
        text = keys.toString()
        if text:
            self._shown = ''
        self.valid = bool(text) and text not in self._shortcuts

    def text(self):
        # While only modifiers show, the text is theirs: the Edit window then says
        # "Invalid shortcut sequence.".
        return self.keySequence().toString() or self._shown

    def setText(self, text):
        self.setKeySequence(QKeySequence(text))

    def clear(self):
        self._shown = ''
        super().clear()
        self.valid = False

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in MODIFIERS and self.keySequence().isEmpty():
            self.valid = False

    def event(self, event):
        if event.type() == QEvent.Type.ShortcutOverride:
            # Not accepted: the window's own keys (a button's Alt+letter) run first.
            return QWidget.event(self, event)
        return super().event(event)

    @property
    def valid(self):
        return self._valid

    @valid.setter
    def valid(self, value):
        self._valid = value
        self.validityChanged.emit(value)
