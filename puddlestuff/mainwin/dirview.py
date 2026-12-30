import os
import re
import time
from pathlib import Path

from PyQt6.QtCore import QDir, QDirIterator, QItemSelectionModel, QMutex, QSettings, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QDesktopServices, QFileSystemModel
from PyQt6.QtWidgets import QAbstractItemView, QCheckBox, QHeaderView, QMenu, QTreeView, QVBoxLayout, QWidget

from ..constants import LEFTDOCK, QT_CONFIG
from ..puddleobjects import PuddleConfig, PuddleHeader, PuddleThread, issubfolder
from ..puddlesettings import load_gen_settings, save_gen_settings
from ..tagmodel import has_previews, has_typed_text
from ..translations import translate

qmutex = QMutex()

NETWORK_FS_TYPES = {
    '9p',
    'afpfs',
    'ceph',
    'cifs',
    'davfs',
    'fuse.davfs',
    'fuse.gvfsd-fuse',
    'fuse.sshfs',
    'glusterfs',
    'gpfs',
    'kio-fuse',
    'lustre',
    'nfs',
    'nfs4',
    'smbfs',
    'sshfs',
}
MOUNTS = '/proc/mounts'

_network_mounts_cache = None
_network_mounts_cache_time = 0.0


def get_network_mounts(cache_timeout: float = 10.0):
    """Return a list of network mount points, sorted longest first for prefix matching."""
    global _network_mounts_cache, _network_mounts_cache_time
    now = time.monotonic()
    if _network_mounts_cache is not None and (now - _network_mounts_cache_time < cache_timeout):
        return _network_mounts_cache

    mounts = []
    try:
        with open(MOUNTS, encoding='utf-8', errors='ignore') as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) >= 3:
                    dev, mnt, fstype = parts[0], parts[1], parts[2]
                    if (
                        fstype.lower() in NETWORK_FS_TYPES
                        or dev.startswith('//')
                        or (':' in dev and not dev.startswith('/dev'))
                    ):
                        # The table writes a space, tab, newline or backslash as \ooo.
                        mounts.append(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), mnt))
    except OSError:
        pass

    mounts.sort(key=len, reverse=True)
    _network_mounts_cache = mounts
    _network_mounts_cache_time = now
    return mounts


def is_network_path(path: str) -> bool:
    """Determine whether a path is located on a network share or remote filesystem."""
    if not path:
        return False

    norm_path = os.path.abspath(path)
    for mnt in get_network_mounts():
        if norm_path == mnt or norm_path.startswith(f'{mnt}/'):
            return True

    return False


class DirModel(QFileSystemModel):
    def __init__(self, parent=None):
        QFileSystemModel.__init__(self, parent)

        self.setRootPath('/')
        self.setFilter(QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot)
        self.setReadOnly(False)
        # The tree asks hasChildren() again only when a row changes: a
        # network folder without subfolders loses its arrow once it's read.
        self.directoryLoaded.connect(lambda path: self.dataChanged.emit(self.index(path), self.index(path)))

    def hasChildren(self, parent):
        """Only show the expand arrow when there are subfolders.

        To prevent blocking the GUI thread on remote/network shares (e.g. SMB,
        NFS, SSHFS), synchronous folder inspection is skipped for network mounts
        and deferred to Qt's background loader.
        """
        if parent.flags() & Qt.ItemFlag.ItemNeverHasChildren:
            return False

        path = self.filePath(parent)
        if not path:
            return QFileSystemModel.hasChildren(self, parent)

        # Once fetchMore() has asked Qt's background loader for the folder,
        # count the subfolders it has listed: none until it's done.
        if not self.canFetchMore(parent):
            return self.rowCount(parent) > 0

        # On network shares, avoid synchronous listing on the GUI thread.
        # Show the arrow until Qt's background loader reads the folder.
        if is_network_path(path):
            return QFileSystemModel.hasChildren(self, parent)

        return QDirIterator(
            path, self.filter() | QDir.Filter.NoDotAndDotDot, QDirIterator.IteratorFlag.NoIteratorFlags
        ).hasNext()


class DirView(QTreeView):
    """The treeview used to select a directory."""

    removeFolders = pyqtSignal(list, bool, name='removeFolders')
    loadFiles = pyqtSignal(object, list, bool, name='loadFiles')

    def __init__(self, parent=None, subfolders=False, status=None):
        QTreeView.__init__(self, parent)
        self._status = status

        self._load = False  # If True a loadFiles signal is emitted when
        # an index is clicked. See selectionChanged.

        header = PuddleHeader(Qt.Orientation.Horizontal, self)
        self.setHeader(header)
        self.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

        self.setModel(DirModel(self))
        [self.hideColumn(column) for column in range(1, 4)]

        self.header().hide()
        self.subfolders = subfolders
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._lastselection = 0  # If > 0 appends files. See selectionChanged
        self._load = True
        self.setDragEnabled(False)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self._dropaction = Qt.DropAction.MoveAction
        self._threadRunning = False

        self._select = True
        self._keep_in_view = False  # See _sorted.
        self._hide_system_folders = False
        # Only the user's scrolling triggers it, not scrollTo.
        self.horizontalScrollBar().actionTriggered.connect(self._user_moved)
        self.verticalScrollBar().actionTriggered.connect(self._user_moved)

        self.expanded.connect(lambda discarded: self.resizeColumnToContents(0))

    def setModel(self, model):
        super().setModel(model)
        model.layoutChanged.connect(self._sorted)
        model.directoryLoaded.connect(self._on_directory_loaded)

    def _on_directory_loaded(self, path):
        if self._hide_system_folders and path == '/':
            self._update_system_folders()

    def _update_system_folders(self):
        model = self.model()
        root = model.index('/')
        if not root.isValid():
            return
        allowed = {'home', 'media', 'mnt'}
        for row in range(model.rowCount(root)):
            name = model.fileName(model.index(row, 0, root))
            if name:
                self.setRowHidden(row, root, self._hide_system_folders and name not in allowed)

    def setHideSystemFolders(self, hide):
        hide = bool(hide)
        if self._hide_system_folders == hide:
            return
        self._hide_system_folders = hide
        self._update_system_folders()

    def _sorted(self):
        """The model lists folders in a thread and sorts them once they're
        listed, which moves the folder selectDirs scrolled to: scroll to it
        again, unless the user has clicked or scrolled in the tree since."""
        if self._keep_in_view and self.currentIndex().isValid():
            self.scrollTo(self.currentIndex())

    def _user_moved(self):
        self._keep_in_view = False

    def checkPreviews(self, old, selected, deselected):
        """Confirm to user if the files about to be unloaded have previews
        or typed text that isn't saved.

        old are the folders being unselected. If any loaded file in them
        (or in their subfolders, with Subfolders on) has one, the
        user is asked to confirm. Returns True if the user cancels the
        action (the selection is put back as it was), False if the user
        chooses to go ahead or there is nothing to lose.
        """
        msg = translate(
            'Previews',
            'Some files have uncommitted previews. '
            'Changes will be lost once you load a directory. <br />'
            'Do you still want to load a new directory?<br />',
        )
        subfolders = self._status['table'].subFolders
        tags = [
            tag
            for tag in self._status['alltags']
            if tag.dirpath in old or (subfolders and any(issubfolder(folder, tag.dirpath, None) for folder in old))
        ]
        if not has_typed_text(tags) and not has_previews(tags, parent=self.parentWidget(), msg=msg):
            return False
        smodel = self.selectionModel()
        smodel.blockSignals(True)
        smodel.select(selected, QItemSelectionModel.SelectionFlag.Deselect)
        smodel.select(deselected, QItemSelectionModel.SelectionFlag.Select)
        smodel.blockSignals(False)
        return True

    def contextMenuEvent(self, event):

        connect = lambda o, s: o.triggered.connect(s)

        menu = QMenu(self)
        refresh = QAction(translate('Dirview', 'Refresh Directory'), self)

        index = self.indexAt(event.pos())
        connect(refresh, lambda: self.refreshFolder(index))

        header = self.header()
        if self.header().isHidden():
            show_header = QAction(translate('Dirview', 'Show Header'), self)
            connect(show_header, header.show)
        else:
            show_header = QAction(translate('Dirview', 'Hide Header'), self)
            connect(show_header, header.hide)

        hide_sys = QAction(translate('Dirview', 'Hide System Folders'), self)
        hide_sys.setCheckable(True)
        hide_sys.setChecked(self._hide_system_folders)
        connect(hide_sys, self.setHideSystemFolders)

        open_dir = QAction(translate('Dirview', 'Open in File Manager'), self)
        connect(open_dir, lambda: self.openExtern(index))

        menu.addAction(refresh)
        menu.addAction(show_header)
        menu.addAction(hide_sys)
        menu.addAction(open_dir)

        menu.exec(event.globalPos())
        super().contextMenuEvent(event)

    def refreshFolder(self, index):
        """Lists the folder again. Qt has no call that reads a listed folder
        again (and a network share's changes never reach its watcher), so
        the model is replaced, and the folders expanded stay expanded."""
        if not index.isValid():
            return
        old = self.model()
        folder = old.filePath(index)
        selected = [old.filePath(i) for i in self.selectedIndexes()]
        expanded = []

        def collect(parent):
            for row in range(old.rowCount(parent)):
                child = old.index(row, 0, parent)
                if self.isExpanded(child):
                    expanded.append(old.filePath(child))
                    collect(child)

        collect(old.index(0, 0).parent())
        model = DirModel(self)
        model.setFilter(old.filter())
        for option in QFileSystemModel.Option:
            model.setOption(option, old.testOption(option))
        self.setModel(model)
        old.deleteLater()
        [self.hideColumn(column) for column in range(1, 4)]
        self._select = True
        self.selectDirs(selected)
        # A folder is expanded and listed only once its parent has been
        # listed, or the model ignores it: parents come first in the sorted
        # list, and each listing is waited for.
        paths = {folder}
        paths.update(expanded)
        paths.update(str(parent) for path in list(paths) for parent in Path(path).parents)
        paths = sorted(paths)
        waiting = []

        def advance(loaded=None):
            if waiting and loaded != waiting[0]:
                return
            waiting.clear()
            while paths:
                path_index = model.index(paths.pop(0))
                if not path_index.isValid():
                    continue
                # The view fetches a folder it expands: ask first.
                unlisted = model.canFetchMore(path_index)
                if unlisted:
                    model.fetchMore(path_index)
                self.expand(path_index)
                if unlisted:
                    waiting.append(model.filePath(path_index))
                    return
            model.directoryLoaded.disconnect(advance)

        model.directoryLoaded.connect(advance)
        advance()

    def dirMoved(self, dirs):
        if not self.isVisible():
            return
        load = self._load
        self._load = False
        model = self.model()
        getindex = model.index
        exists = os.path.exists

        parents = set([os.path.dirname(z[0]) for z in dirs])

        def get_str(f):
            return model.filePath(f)

        selected = list(map(get_str, self.selectedIndexes()))

        for p in parents:
            if exists(p):
                i = getindex(p)
                while not i.isValid():
                    p = os.path.dirname(p)
                    i = getindex(p)
                model.fetchMore(i)

        for d in [z[1] for z in dirs] + selected:
            self.selectIndex(getindex(d))
        self._load = load

    def loadSettings(self):
        settings = QSettings(QT_CONFIG, QSettings.Format.IniFormat)
        header = self.header()
        if settings.value('dirview/header'):
            header.restoreState(settings.value('dirview/header'))
        hide = bool(settings.value('dirview/hide', True))
        self.setHeaderHidden(hide)
        self.setHideSystemFolders(settings.value('dirview/hide_system_folders', False, type=bool))

        if self.isVisible() == False:
            return

        cparser = PuddleConfig()
        d = cparser.get('main', 'lastfolder', '/')
        while not os.path.exists(d):
            d = os.path.dirname(d)
            if not d:
                return

        def expand_thread_func():
            index = self.model().index(d)
            parents = []
            while index.isValid():
                parents.append(index)
                index = index.parent()
            return parents

        def expandindexes(indexes):
            self.setEnabled(False)
            [self.expand(index) for index in indexes]
            self.setEnabled(True)

        thread = PuddleThread(expand_thread_func, self)
        thread.threadfinished.connect(expandindexes)
        thread.start()

    def mousePressEvent(self, event):
        self._user_moved()
        if event.buttons() == Qt.MouseButton.RightButton:
            return
        else:
            super().mousePressEvent(event)

    def openExtern(self, index):
        if index.isValid():
            filename = self.model().filePath(index)
            QDesktopServices.openUrl(QUrl.fromLocalFile(filename))

    def selectDirs(self, dirlist):
        if self._threadRunning:
            return
        if not self.isVisible():
            return
        if not self._select:
            self._select = True
            return
        load = self._load
        self._load = False
        if not dirlist:
            self._load = False
            self.selectionModel().clear()
            self._load = load
            return

        if isinstance(dirlist, str):
            dirlist = [dirlist]
        self._threadRunning = True
        self.setEnabled(False)
        self.selectionModel().clear()

        def func():
            # A network share can take long to answer. Only that waits here:
            # the model, which the window's thread fills and sorts
            # meanwhile, crashes when another thread looks a folder up in it.
            existing = []
            for d in dirlist:
                if not os.path.exists(d):
                    continue
                if isinstance(d, bytes):
                    try:
                        d = str(d, 'utf8')
                    except UnicodeEncodeError, UnicodeDecodeError:
                        pass
                existing.append(d)
            return existing

        def finished(existing):
            qmutex.lock()
            selectindex = self.selectionModel().select
            select = [self.model().index(d) for d in existing]
            expand = []
            for index in select:
                i = index.parent()
                while i.isValid():
                    expand.append(i)
                    i = i.parent()
            if select:
                self.setCurrentIndex(select[0])
                self.scrollTo(select[0])
                self._keep_in_view = True
            [selectindex(z, QItemSelectionModel.SelectionFlag.Select) for z in select]
            if expand:
                [self.expand(z) for z in expand]
            self.blockSignals(False)
            self.setEnabled(True)
            self._load = load
            self._threadRunning = False
            qmutex.unlock()

        dirthread = PuddleThread(func, self)
        dirthread.threadfinished.connect(finished)
        dirthread.start()

    def saveSettings(self):
        settings = QSettings(QT_CONFIG, QSettings.Format.IniFormat)
        settings.setValue('dirview/header', self.header().saveState())
        settings.setValue('dirview/hide', self.isHeaderHidden())
        settings.setValue('dirview/hide_system_folders', self._hide_system_folders)

    def selectionChanged(self, selected, deselected):
        QTreeView.selectionChanged(self, selected, deselected)
        if not self._load:
            self._lastselection = len(self.selectedIndexes())
            return

        getfilename = self.model().filePath
        dirs = list(set([getfilename(i) for i in selected.indexes()]))
        old = list(set([getfilename(i) for i in deselected.indexes()]))
        if self._lastselection:
            if len(old) == self._lastselection:
                append = False
            else:
                append = True
        else:
            append = False
        dirs = list(set(dirs).difference(old))
        if old:
            if self.checkPreviews(old, selected, deselected):
                self.viewport().update()
                return
            self.removeFolders.emit(old, False)

        if dirs:
            # The load ends with a dirschanged, and the selection is already
            # right: selectDirs skips that one. Without a load there is none,
            # e.g. when Qt reports a folder deleted above the selected one as
            # a selection change with nothing in it.
            self._select = False
            self.loadFiles.emit(None, dirs, append)
        self._lastselection = len(self.selectedIndexes())

    def selectIndex(self, index):
        if not index.isValid():
            return
        self.selectionModel().select(index, QItemSelectionModel.SelectionFlag.Select)
        parent = index.parent()
        while parent.isValid():
            self.expand(index)
            parent = parent.parent()

    def focusDir(self, dir_path):
        """Focuses the component on the given path"""
        self.selectDirs(dir_path)


class DirViewWidget(QWidget):
    loadFiles = pyqtSignal(object, list, bool, name='loadFiles')
    removeFolders = pyqtSignal(list, bool, name='removeFolders')

    def __init__(self, parent=None, subfolders=False, status=None):
        super().__init__(parent)
        self._status = status

        self.dirview = DirView(self, subfolders, status)
        self.dirview.loadFiles.connect(self.loadFiles)
        self.dirview.removeFolders.connect(self.removeFolders)
        self.setFocusProxy(self.dirview)

        self.receives = [
            ('dirschanged', self.dirview.selectDirs),
            ('dirsmoved', self.dirview.dirMoved),
        ]
        self.emits = ['loadFiles', 'removeFolders']

        self.subfolderCheck = QCheckBox(translate('Dirview', 'Subfolders'), self)
        self.subfolderCheck.stateChanged.connect(self.setSubFolders)

        layout = QVBoxLayout()
        layout.addWidget(self.dirview, 1)
        layout.addWidget(self.subfolderCheck, 0)
        self.setLayout(layout)

    def loadSettings(self):
        self.dirview.loadSettings()
        self.subfolderCheck.blockSignals(True)
        if load_gen_settings([('Su&bfolders', True)])[0][1]:
            self.subfolderCheck.setChecked(True)
        else:
            self.subfolderCheck.setChecked(False)
        self.subfolderCheck.blockSignals(False)

    def saveSettings(self):
        self.dirview.saveSettings()

    def applyGenSettings(self, d, startlevel=None):
        self.subfolderCheck.blockSignals(True)
        self.subfolderCheck.setChecked(bool(d['Su&bfolders']))
        self.subfolderCheck.blockSignals(False)

    def setSubFolders(self, check):
        # PyQt6 passes stateChanged's value as an int
        value = Qt.CheckState(check) == Qt.CheckState.Checked
        self.dirview.subfolders = value
        save_gen_settings({'Su&bfolders': value})
        self._status['table'].subFolders = value

    def _focusDir(self, dir_path):
        """Focuses the Filesystem component on the given path"""
        self.parentWidget().show()
        self.dirview.focusDir(dir_path)

    def focusCurrentFileParent(parent=None):
        """Focuses the Filesystem component on the parent folder of the currently selected file"""

        files = parent._status['selectedfiles']
        if not files:
            return

        dir_path = files[0].dirpath
        parent._focusDir(dir_path)


control = ('Filesystem', DirViewWidget, LEFTDOCK, True)
