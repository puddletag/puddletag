import os
import sys
from os.path import dirname, join

from PyQt6.QtCore import Qt

from .translations import translate

YES = translate('Defaults', 'Yes')
NO = translate('Defaults', 'No')
BLANK = translate('Defaults', '<blank>')
KEEP = translate('Defaults', '<keep>')
VARIOUS = translate('Defaults', 'Various')
SYNTAX_ERROR = translate('Defaults', 'SYNTAX ERROR in ${}: {}')
SYNTAX_ARG_ERROR = translate('Defaults', 'SYNTAX ERROR: {} expects a number at argument {}.')


def trans_strings():
    from .translations import translate

    global YES
    global NO
    global VARIOUS
    global BLANK
    global KEEP
    global SYNTAX_ERROR
    global SYNTAX_ARG_ERROR

    YES = translate('Defaults', 'Yes')
    NO = translate('Defaults', 'No')
    BLANK = translate('Defaults', '<blank>')
    KEEP = translate('Defaults', '<keep>')
    VARIOUS = translate('Defaults', 'Various Artists')
    SYNTAX_ERROR = translate('Defaults', 'SYNTAX ERROR in ${}: {}')
    SYNTAX_ARG_ERROR = translate('Defaults', 'SYNTAX ERROR: {} expects a number at argument {}.')


SEPARATOR = '\\\\'

FS_ENC = sys.getfilesystemencoding()

# Paths

DATADIR = join(dirname(__file__), 'data')


def _xdg_folder(variable, default):
    """The folder an XDG variable names, or its default under the home
    folder when the variable is unset, empty or relative, as the XDG Base
    Directory Specification says."""
    value = os.environ.get(variable, '')
    return value if os.path.isabs(value) else os.path.join(os.path.expanduser('~'), default)


_config_dir = _xdg_folder('XDG_CONFIG_HOME', '.config')
CONFIGDIR = os.path.join(_config_dir, 'puddletag')
HOMEDIR = os.path.expanduser('~')

CONFIG = join(CONFIGDIR, 'puddletag.conf')
QT_CONFIG = join(CONFIGDIR, 'qt.conf')
USER_SHORTCUTS = join(CONFIGDIR, 'user_shortcuts')

_data_dir = _xdg_folder('XDG_DATA_HOME', '.local/share')

SAVEDIR = os.path.join(_data_dir, 'puddletag')
_state_dir = _xdg_folder('XDG_STATE_HOME', '.local/state')
LOGDIR = os.path.join(_state_dir, 'puddletag')
BACKUPDIR = join(LOGDIR, 'backups')
MP3TAG_DEBUGDIR = join(LOGDIR, 'mp3tag_debug')
PLUGINDIR = join(SAVEDIR, 'plugins')

ACTIONDIR = join(SAVEDIR, 'actions')
TRANSDIR = join(SAVEDIR, 'translations')

# Values used for controls in creating functions in actiondlg
TEXT = 'text'
COMBO = 'combo'
CHECKBOX = 'check'
SPINBOX = 'spinbox'

# Plugin constants
FUNCTIONS = 'FUNCTIONS'
FUNCTIONS_NO_PREVIEW = 'FUNCTIONS_NO_PREVIEW'
TAGSOURCE = 'TAGSOURCE'
DIALOGS = 'DIALOGS'
MUSICLIBS = 'MUSICLIBS'
MODULES = 'MODULES'

# Dock Positions
LEFTDOCK = Qt.DockWidgetArea.LeftDockWidgetArea
RIGHTDOCK = Qt.DockWidgetArea.RightDockWidgetArea
BOTTOMDOCK = Qt.DockWidgetArea.BottomDockWidgetArea
TOPDOCK = Qt.DockWidgetArea.TopDockWidgetArea

# SIGNALS
SELECTIONCHANGED = 'tagselectionchanged'

# Signals used in enabling/disabling actions.
# An actions default state is to be disabled.
# and action can use these signals to enable
# itself. See the loadshortcuts module for more info.
ALWAYS = 'always'
FILESLOADED = 'filesloaded'
VIEWFILLED = 'viewfilled'
FILESSELECTED = 'filesselected'
