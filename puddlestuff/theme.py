"""The Theme picked in Preferences > Theme and Colours: the desktop's own
colours, or Qt's default light or dark ones instead. It shows as it is
picked; OK saves it and Cancel goes back.

Qt changes the colours at once (QStyleHints.setColorScheme; on Linux since 6.10),
except on a desktop it doesn't know, such as COSMIC. Its built-in gnome
theme takes the change on any desktop, but not the desktop's font or file
dialog, and Qt picks the theme only as it builds the QApplication: so
puddletag remembers when a start needs it."""

import json
import logging

from PyQt6.QtCore import QT_TRANSLATE_NOOP, QEventLoop, Qt, qVersion
from PyQt6.QtWidgets import QApplication

from . import constants
from .puddleobjects import PuddleConfig

# The theme last asked of Qt.
_asked = 'system'
# Whether puddletag started with Qt's built-in gnome theme.
_builtin = False


def arguments():
    """The arguments QApplication needs for the saved theme. Reads the
    settings file itself: PuddleConfig would rename a damaged one before
    the log is there to say so."""
    global _builtin
    try:
        with open(constants.CONFIG, encoding='utf-8-sig') as config:
            _builtin = json.load(config)['colours']['builtin_theme'] is True
    except KeyError, OSError, TypeError, ValueError:
        _builtin = False
    return ['-platformtheme', 'gnome'] if _builtin else []


def saved():
    """The theme saved in Preferences: dark, light or system."""
    theme = PuddleConfig().get('colours', 'theme', 'system')
    return theme if theme in ('dark', 'light') else 'system'


def asked():
    """The theme last asked of Qt: what the window shows where Qt obeys,
    which isn't always the saved one."""
    return _asked


def _ask(theme):
    """Asks Qt for the theme; returns whether the window's colours are now
    light or dark as asked (always for system). Qt's own colorScheme() can
    say dark while they stay light."""
    global _asked
    _asked = theme
    hints = QApplication.styleHints()
    if hasattr(hints, 'setColorScheme'):  # Qt 6.8
        name = {'dark': 'Dark', 'light': 'Light', 'system': 'Unknown'}[theme]
        hints.setColorScheme(Qt.ColorScheme[name])
        # The colours change in an event Qt queues.
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    palette = QApplication.palette()
    light = palette.window().color().lightness() > palette.windowText().color().lightness()
    return theme in ('system', 'light' if light else 'dark')


def _restart_helps():
    return not _builtin and tuple(map(int, qVersion().split('.')[:2])) >= (6, 10)


def _after_restart():
    logging.warning(
        QT_TRANSLATE_NOOP('Messages', 'The theme picked in Preferences shows the next time you start puddletag')
    )


def start():
    """Shows the saved theme at start-up, before the first event: from the
    desktop's answer on, which comes in one, Qt keeps the colours of a GTK
    theme that doesn't match the desktop's light or dark setting."""
    theme = saved()
    if theme != 'system' and not _ask(theme) and _restart_helps():
        # Another desktop than the one the theme was picked on.
        PuddleConfig().set('colours', 'builtin_theme', True)
        _after_restart()


def preview(theme):
    """Shows a theme as it is picked, saving and saying nothing."""
    # Qt's gnome theme has no way back to the desktop's colours.
    if theme != 'system' or not _builtin:
        _ask(theme)


def restore(theme):
    """Shows a theme again that needs no saving, after others were picked;
    says so if it has to wait for the next start."""
    if (theme == 'system' and _builtin) or (not _ask(theme) and _restart_helps()):
        _after_restart()


def change(theme):
    """Saves the theme picked in Preferences on OK, and shows it or says why
    it doesn't show."""
    config = PuddleConfig()
    config.set('colours', 'theme', theme)
    builtin = _builtin and theme != 'system'
    if theme == 'system':
        if _builtin:
            _after_restart()
        else:
            _ask(theme)
    elif not _ask(theme):
        if _restart_helps():
            # A scheme Qt took but doesn't show needs only to be asked for
            # at the start.
            builtin = QApplication.styleHints().colorScheme().name.lower() != theme
            _after_restart()
        else:
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages',
                    "Qt %s can't show the theme picked in Preferences here; puddletag keeps its colours as they are",
                ),
                qVersion(),
            )
    config.set('colours', 'builtin_theme', builtin)
