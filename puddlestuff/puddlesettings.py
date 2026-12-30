import os
import unicodedata
from collections import Counter

from PyQt6.QtCore import (
    QT_TRANSLATE_NOOP,
    QAbstractListModel,
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QLocale,
    QModelIndex,
    Qt,
    pyqtSignal,
)
from PyQt6.QtGui import QBrush
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import audioinfo, colours, confirmations, genres, theme
from .constants import TRANSDIR
from .helperwin import RefusalLabel
from .pluginloader import PluginConfig
from .puddleobjects import (
    ListButtons,
    OKCancel,
    PuddleConfig,
    create_buddy,
    get_languages,
    language_locale,
    saved_language,
    savewinsize,
    settings_not_saved,
    winsettings,
    write_atomic,
)
from .shortcutsettings import ActionEditorDialog
from .translations import translate

config_widgets = []


def add_config_widget(w):
    config_widgets.append(w)


class SettingsError(Exception):
    pass


def load_gen_settings(setlist, extras=False):
    settings = PuddleConfig()
    settings.filename = os.path.join(settings.savedir, 'gensettings')
    ret = []
    for setting in setlist:
        desc = setting[0]
        default = setting[1]
        ret.append([desc, settings.get(desc, 'value', default)])
    return ret


def save_gen_settings(setlist):
    settings = PuddleConfig()
    settings.filename = os.path.join(settings.savedir, 'gensettings')
    for desc, value in setlist.items():
        settings.set(desc, 'value', value)


def update_settings():
    """Updates any out of date settings."""

    # Mapping contains invalid case for ID3
    cparser = PuddleConfig()
    filepath = os.path.join(cparser.savedir, 'mappings')
    mapping = audioinfo.loadmapping(filepath, {})

    if 'ID3' in mapping:
        id3 = mapping['ID3']
        keys = {'MusicBrainz Album ID': 'MusicBrainz Album Id', 'MusicBrainz Artist ID': 'MusicBrainz Artist Id'}
        for k in keys:
            if k in id3:
                id3[keys[k]] = id3[k]
                del id3[k]

        audioinfo.setmapping(mapping)


class SettingsCheckBox(QCheckBox):
    def __init__(self, default=None, text=None, parent=None):
        QCheckBox.__init__(self, translate('GenSettings', text), parent)

        self.settingValue = default
        self._text = text

    @property
    def settingValue(self):
        return self._text, self.isChecked()

    @settingValue.setter
    def settingValue(self, value):
        self.setChecked(bool(value))


class SettingsLineEdit(QWidget):
    def __init__(self, desc, default, parent=None):
        QWidget.__init__(self, parent)
        vbox = QVBoxLayout()
        vbox.setContentsMargins(0, 0, 0, 0)
        self._text = QLineEdit(default)
        label = QLabel(translate('GenSettings', desc))
        self._desc = desc
        label.setBuddy(self._text)
        vbox.addWidget(label)
        vbox.addWidget(self._text)
        self.setLayout(vbox)

    @property
    def settingValue(self):
        return self._desc, str(self._text.text())


def language_name(code):
    """What the language of a translation's code calls itself; the code
    when it names no language."""
    locale = language_locale(code)
    if locale is None:
        return code
    # Qt's own name for es_ES is "español de España": the name most of the
    # language's locales have leaves the country out.
    names = Counter(
        other.nativeLanguageName()
        for other in QLocale.matchingLocales(locale.language(), locale.script(), QLocale.Country.AnyTerritory)
    )
    [(name, _)] = names.most_common(1)
    # title(), unlike upper(), leaves Georgian's first letter as it is written;
    # Qt 6.4 has no name at all for some languages, such as Latin.
    return name[:1].title() + name[1:] or code


def language_names(codes):
    """(name, code) for each translation, in alphabetical order. Those with
    the same name show their country too or, for the same country, their
    code."""
    places = {code: (language_name(code), QLocale(code).nativeTerritoryName()) for code in codes}
    named = Counter(name for name, _ in places.values())
    placed = Counter(places.values())
    rows = []
    for code, (name, country) in places.items():
        if named[name] > 1:
            name = f'{name} ({country if country and placed[name, country] == 1 else code})'
        rows.append((name, code))
    # Without the accents, Čeština sorts by its C, in every locale.
    return sorted(rows, key=lambda row: unicodedata.normalize('NFD', row[0]).casefold())


class GeneralSettings(QWidget):
    def __init__(self, controls, parent=None):
        QWidget.__init__(self, parent)
        self._sort_options = None
        settings = []
        for control in controls:
            if hasattr(control, 'gensettings'):
                settings.extend(load_gen_settings(control.gensettings, True))
        self._controls = []

        def create_control(desc, val):
            if isinstance(val, bool):
                return SettingsCheckBox(val, desc)
            elif isinstance(val, str):
                return SettingsLineEdit(desc, val)

        vbox = QVBoxLayout()
        for desc, val in settings:
            widget = create_control(desc, val)
            vbox.addWidget(widget)
            self._controls.append(widget)

        edit_sort_options = QPushButton(translate('GenSettings', '&Edit sort options'))

        self._lang_combo = QComboBox()
        self._lang_combo.addItem(translate('GenSettings', '<Autodetect>'), 'auto')
        self._lang_combo.addItem(translate('GenSettings', 'Default'), 'default')
        langs = get_languages([TRANSDIR])
        for name, code in language_names(langs):
            self._lang_combo.addItem(name, code)

        lang = PuddleConfig().get('main', 'lang', 'auto')
        row = self._lang_combo.findData(saved_language(lang, langs) or lang)
        self._lang_combo.setCurrentIndex(max(row, 0))

        edit_sort_options.clicked.connect(self.editSortOptions)

        hbox = QHBoxLayout()
        hbox.addWidget(edit_sort_options)
        hbox.addStretch()

        vbox.addLayout(hbox)
        if self._lang_combo.count() > 2:
            vbox.addLayout(create_buddy(translate('GenSettings', 'Language (Requires a restart)'), self._lang_combo))
        vbox.addStretch()
        self.setLayout(vbox)

    def editSortOptions(self):
        options = self._sort_options
        if options is None:
            options = PuddleConfig().get(
                'table', 'sortoptions', ['__filename,track,__dirpath', 'track, album', '__filename,album,__dirpath']
            )

        from .mainwin.tagsources import SortOptionEditor

        win = SortOptionEditor(options, self)
        win.options.connect(self.storeSortOptions)
        win.show()

    def storeSortOptions(self, options):
        self._sort_options = options

    def applySettings(self, controls):

        cparser = PuddleConfig()
        if self._sort_options is not None:
            from .mainwin import previews

            previews.set_sort_options(self._sort_options)
            cparser.set('table', 'sortoptions', self._sort_options)
        if self._lang_combo.count() > 2:
            cparser.set('main', 'lang', self._lang_combo.currentData())

        vals = dict([c.settingValue for c in self._controls])
        for c in controls:
            if hasattr(c, 'applyGenSettings'):
                c.applyGenSettings(vals)
        save_gen_settings(vals)


class Playlist(QWidget):
    def __init__(self, parent=None):
        QWidget.__init__(self, parent)

        cparser = PuddleConfig()

        self.extpattern = QLineEdit()
        self.extpattern.setText(cparser.get('playlist', 'extpattern', '%artist% - %title%'))

        self.extinfo = QCheckBox(translate('Playlist Settings', '&Write extended info'), self)
        self.extinfo.stateChanged.connect(self.extpattern.setEnabled)
        self.extinfo.setChecked(cparser.get('playlist', 'extinfo', True))
        self.extpattern.setEnabled(self.extinfo.isChecked())

        self.reldir = QCheckBox(translate('Playlist Settings', "Entries &relative to the playlist's folder"))
        self.reldir.setChecked(cparser.get('playlist', 'reldir', False))

        self.windows_separator = QCheckBox(translate('Playlist Settings', 'Use windows path separator (\\)'))
        self.windows_separator.setChecked(cparser.get('playlist', 'windows_separator', False))

        self.filename = QLineEdit()
        self.filename.setText(cparser.get('playlist', 'filepattern', 'puddletag.m3u'))
        label = QLabel(translate('Playlist Settings', '&Filename pattern.'))
        label.setBuddy(self.filename)

        hbox = QHBoxLayout()
        hbox.addSpacing(10)
        hbox.addWidget(self.extpattern)

        vbox = QVBoxLayout()
        [vbox.addWidget(z) for z in (self.extinfo, self.reldir, self.windows_separator, label, self.filename)]
        vbox.insertLayout(1, hbox)
        vbox.addStretch()
        vbox.insertSpacing(3, 5)
        vbox.insertSpacing(5, 5)
        self.setLayout(vbox)

    def applySettings(self, control=None):
        cparser = PuddleConfig()
        cparser.set('playlist', 'extinfo', self.extinfo.isChecked())
        cparser.set('playlist', 'extpattern', str(self.extpattern.text()))
        cparser.set('playlist', 'reldir', self.reldir.isChecked())
        cparser.set('playlist', 'filepattern', str(self.filename.text()))
        cparser.set('playlist', 'windows_separator', self.windows_separator.isChecked())


class TagMappings(QWidget):
    def __init__(self, parent=None):
        self._mappings = audioinfo.mapping

        QWidget.__init__(self, parent)
        tooltip = translate(
            'Mapping Settings',
            """<ul><li>Tag is the format that the mapping applies to.
                            One of <b>ID3, APEv2, MP4, or VorbisComment</b>.
                            </li><li>Fields will be mapped from Source to Target,
                            meaning that if Source is found in a tag, it'll be
                            editable in puddletag using Target.</li>
                            <li>Eg. For <b>Tag=VorbisComment, Source=organization,
                            and Target=publisher</b> means that writing to the publisher
                            field for VorbisComments in puddletag will in actuality
                            write to the organization field.</li><li>Mappings for
                            tag sources are also supported, just use the name of the
                            tag source as Tag, eg. <b>Tag=MusicBrainz,
                            Source=artist,Target=performer</b>.</li></ul>""",
        )

        self._table = QTableWidget()
        self._table.setToolTip(tooltip)
        self._table.setColumnCount(3)
        self._table.setHorizontalHeaderLabels(
            [
                translate('Mapping Settings', 'Tag'),
                translate('Mapping Settings', 'Original Field'),
                translate('Mapping Settings', 'Target'),
            ]
        )
        header = self._table.horizontalHeader()
        header.setVisible(True)
        self._table.verticalHeader().setVisible(False)
        header.setStretchLastSection(True)
        buttons = ListButtons()
        buttons.connectToWidget(self)
        buttons.moveupButton.setVisible(False)
        buttons.movedownButton.setVisible(False)
        buttons.duplicate.connect(self.duplicate)

        hbox = QHBoxLayout()
        hbox.addWidget(self._table, 1)
        hbox.addLayout(buttons, 0)

        self._setMappings(self._mappings)
        label = QLabel(translate('Mapping Settings', '<b>A restart is required to apply these settings.</b>'))
        vbox = QVBoxLayout()
        vbox.addLayout(hbox, 1)
        vbox.addWidget(label)
        self.setLayout(vbox)

    def _setMappings(self, mappings):
        self._table.clearContents()
        setItem = self._table.setItem
        self._table.setRowCount(1)
        row = 0
        for z, v in mappings.items():
            for source, target in v.items():
                setItem(row, 0, QTableWidgetItem(z))
                setItem(row, 1, QTableWidgetItem(source))
                setItem(row, 2, QTableWidgetItem(target))
                row += 1
                self._table.setRowCount(row + 1)
        self._table.removeRow(self._table.rowCount() - 1)
        self._table.resizeColumnsToContents()

    def add(self):
        table = self._table
        row = table.rowCount()
        table.insertRow(row)
        for column, v in enumerate(
            [
                translate('Mapping Settings', 'Tag'),
                translate('Mapping Settings', 'Source'),
                translate('Mapping Settings', 'Target'),
            ]
        ):
            table.setItem(row, column, QTableWidgetItem(v))
        item = table.item(row, 0)
        table.setCurrentItem(item)
        table.editItem(item)

    def edit(self):
        self._table.editItem(self._table.currentItem())

    def remove(self):
        self._table.removeRow(self._table.currentRow())

    def _rows(self):
        """The table's rows as (tag, original, target), without the rows
        still holding the placeholders of a new row and those with an empty
        cell."""
        placeholders = (
            translate('Mapping Settings', 'Tag'),
            translate('Mapping Settings', 'Source'),
            translate('Mapping Settings', 'Target'),
        )
        item = self._table.item
        rows = [tuple(str(item(row, column).text()) for column in range(3)) for row in range(self._table.rowCount())]
        return [r for r in rows if r != placeholders and all(r)]

    def validateSettings(self, control=None):
        for row in self._rows():
            for text in row:
                if ',' in text:
                    raise SettingsError(translate('Mapping Settings', "A field can't hold a comma: {}").format(text))

    def applySettings(self, *args):
        self.validateSettings()
        mappings = {}
        for tag, original, target in self._rows():
            mappings.setdefault(tag, {})[original] = target
        filename = os.path.join(PuddleConfig().savedir, 'mappings')
        try:
            if mappings == audioinfo.DEFAULT_MAPPING:
                if os.path.exists(filename):
                    os.remove(filename)
                return
            write_atomic(filename, '\n'.join(','.join(row) for row in self._rows()))
        except OSError as error:
            settings_not_saved(filename, error)

    def duplicate(self):
        table = self._table
        row = table.currentRow()
        if row < 0:
            return
        item = table.item
        itemtext = lambda column: str(item(row, column).text())
        texts = [itemtext(z) for z in range(3)]
        row = table.rowCount()
        table.insertRow(row)
        for column, v in enumerate(texts):
            table.setItem(row, column, QTableWidgetItem(v))
        item = table.item(row, 0)
        table.setCurrentItem(item)
        table.editItem(item)


class Tags(QWidget):
    def __init__(self, parent=None, status=None):
        QWidget.__init__(self, parent)
        self._edited = False

        self._status = status

        self._filespec = QLineEdit()
        speclabel = QLabel(translate('Tag Settings', '&Restrict incoming files to (eg. "*.mp3; *.ogg; *.aac")'))
        speclabel.setBuddy(self._filespec)

        v1_options = [
            translate('Tag Settings', 'Remove ID3v1 tag.'),
            translate('Tag Settings', "Update the ID3v1 tag's values only if an ID3v1 tag is present."),
            translate('Tag Settings', "Create an ID3v1 tag if it's not present. Otherwise update it."),
        ]
        self._v1_combo = QComboBox()
        self._v1_combo.addItems(v1_options)

        v1_label = QLabel(
            translate(
                'Tag Settings',
                'puddletag writes only &ID3v2 tags.<br />What should be done with the ID3v1 tag upon saving?',
            )
        )
        v1_label.setBuddy(self._v1_combo)

        self.coverPattern = QLineEdit('folder.jpg')
        cover_label = QLabel(translate('Tag Settings', 'Default &pattern to use when saving artwork.'))
        cover_label.setBuddy(self.coverPattern)

        layout = QVBoxLayout()
        vbox = QVBoxLayout()

        layout.addWidget(cover_label)
        layout.addWidget(self.coverPattern)

        layout.addWidget(speclabel)
        layout.addWidget(self._filespec)

        vbox.addWidget(v1_label)
        vbox.addWidget(self._v1_combo)

        group = QGroupBox(translate('Tag Settings', 'ID3 Options'))

        self.id3_v24 = QRadioButton(translate('Tag Settings', 'Write ID3v2.&4'), group)
        self.id3_v24.setChecked(True)
        self.id3_v23 = QRadioButton(translate('Tag Settings', 'Write ID3v2.&3'), group)

        group.setLayout(vbox)
        vbox.addWidget(self.id3_v24)
        vbox.addWidget(self.id3_v23)
        vbox.addStretch()

        layout.addWidget(group)
        self.setLayout(layout)

        cparser = PuddleConfig()
        index = cparser.get('id3tags', 'v1_option', 2)
        self._v1_combo.setCurrentIndex(index)
        v2_option = cparser.get('id3tags', 'v2_option', 4)
        if v2_option == 3:
            self.id3_v23.setChecked(True)
        filespec = ';'.join(cparser.get('table', 'filespec', []))
        self._filespec.setText(filespec)
        cover_pattern = cparser.get('tags', 'cover_pattern', 'folder')
        self.coverPattern.setText(cover_pattern)

    def applySettings(self, control=None):
        cparser = PuddleConfig()
        v1_option = self._v1_combo.currentIndex()
        cparser.set('id3tags', 'v1_option', v1_option)

        audioinfo.id3.v1_option = v1_option
        if self.id3_v24.isChecked():
            audioinfo.id3.v2_option = 4
            cparser.set('id3tags', 'v2_option', 4)
        else:
            audioinfo.id3.v2_option = 3
            cparser.set('id3tags', 'v2_option', 3)

        filespec = str(self._filespec.text())
        control.filespec = filespec
        filespec = [z.strip() for z in filespec.split(';')]
        cparser.set('table', 'filespec', filespec)
        cparser.set('tags', 'cover_pattern', str(self.coverPattern.text()))
        self._status['cover_pattern'] = str(self.coverPattern.text())


class ListModel(QAbstractListModel):
    def __init__(self, options):
        QAbstractListModel.__init__(self)
        self.options = options

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self.options)):
            return None
        if (role == Qt.ItemDataRole.DisplayRole) or (role == Qt.ItemDataRole.ToolTipRole):
            return str(self.options[index.row()][0])
        return None

    def rowCount(self, index=QModelIndex()):
        return len(self.options)


class SettingsList(QListView):
    """Just want a list that emits a selectionChanged signal, with
    the currently selected row."""

    selectionChangedSignal = pyqtSignal(int, name='selectionChanged')

    def __init__(self, parent=None):
        QListView.__init__(self, parent)

    def selectionChanged(self, selected, deselected):
        if selected.indexes():
            self.selectionChangedSignal.emit(selected.indexes()[0].row())


class StatusWidgetItem(QTableWidgetItem):
    def __init__(self, text, color):
        QTableWidgetItem.__init__(self, text)
        self.setBackground(QBrush(color))
        self.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)


class ColorEdit(QWidget):
    # (section, key, kind) of each row, top to bottom
    ROWS = (
        ('table', 'selected_color', 'selection'),
        ('table', 'preview_color', 'preview'),
        ('extendedtags', 'add', 'added'),
        ('extendedtags', 'edit', 'edited'),
        ('extendedtags', 'remove', 'removed'),
    )

    def __init__(self, parent=None):
        QWidget.__init__(self, parent)
        cparser = PuddleConfig()
        self._picked = {}  # row -> the colour picked in this window
        self._reset = set()  # rows put back to the theme's colour
        self.listbox = QTableWidget(0, 1, self)
        colors = [self._colour(cparser, row) for row in range(len(self.ROWS))]

        text = translate(
            'Colour Settings',
            '<p>Below are the backgrounds used for various controls in puddletag. <br /> Double click the desired action to change its colour.</p>',
        )
        label = QLabel(text)

        self.listbox.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.listbox.horizontalHeader()
        self.listbox.setSortingEnabled(False)
        header.setVisible(True)
        header.setStretchLastSection(True)
        self.listbox.setHorizontalHeaderLabels([translate('Colour Settings', 'Action')])
        self.listbox.setRowCount(len(colors))

        titles = [
            translate('Colour Settings', 'Row selected in file-view.'),
            translate('Colour Settings', 'Row colour for files with previews.'),
            translate('Colour Settings', 'Field added in Extended Tags.'),
            translate('Colour Settings', 'Field edited in Extended Tags.'),
            translate('Colour Settings', 'Field removed in Extended Tags.'),
        ]

        for i, (title, color) in enumerate(zip(titles, colors)):
            self.listbox.setItem(i, 0, StatusWidgetItem(title, color))
            self._paint(i, color)

        self.default = QPushButton(translate('Colour Settings', '&Default'))
        self.default.setEnabled(False)
        self.default.clicked.connect(self.setDefault)
        self.listbox.itemSelectionChanged.connect(
            lambda: self.default.setEnabled(self.listbox.currentRow() >= 0 and bool(self.listbox.selectedItems()))
        )

        self._theme = QComboBox()
        self._theme.addItem(translate('Colour Settings', 'System'), 'system')
        self._theme.addItem(translate('Colour Settings', 'Light'), 'light')
        self._theme.addItem(translate('Colour Settings', 'Dark'), 'dark')
        self._theme.setCurrentIndex(self._theme.findData(theme.saved()))
        self._theme.activated.connect(self._preview)
        self._theme_before = None  # what Cancel goes back to, once one is picked

        vbox = QVBoxLayout()
        vbox.addLayout(create_buddy(translate('Colour Settings', '&Theme:'), self._theme))
        vbox.addWidget(label)
        vbox.addWidget(self.listbox)
        vbox.addWidget(self.default)
        self.setLayout(vbox)
        self.listbox.cellDoubleClicked.connect(self.edit)
        self.listbox.installEventFilter(self)

    def _colour(self, cparser, row):
        """The colour picked for the row, here or earlier; else the theme's."""
        section, key, kind = self.ROWS[row]
        if row in self._picked:
            return self._picked[row]
        picked = None if row in self._reset else colours.saved(cparser, section, key)
        return picked or colours.derived(kind, self.listbox.palette())

    def eventFilter(self, obj, event):
        # Not changeEvent: the list gets its new palette after this widget does.
        if event.type() == QEvent.Type.PaletteChange:
            cparser = PuddleConfig()
            for row in range(len(self.ROWS)):
                self._paint(row, self._colour(cparser, row))
        return super().eventFilter(obj, event)

    def _preview(self):
        if self._theme_before is None:
            self._theme_before = theme.asked()
        theme.preview(self._theme.currentData())

    def cancelSettings(self):
        if self._theme_before is not None:
            theme.restore(self._theme_before)
            self._theme_before = None

    def _paint(self, row, color):
        """The row on its colour, with the text in black or white where the
        theme's text doesn't read on it."""
        item = self.listbox.item(row, 0)
        item.setBackground(QBrush(color))
        text = colours.readable_text(color, self.listbox.palette())
        item.setForeground(QBrush() if text is None else QBrush(text))

    def edit(self, row, column):
        self._status = (row, self.listbox.item(row, column).background())
        win = QColorDialog(self)
        win.setCurrentColor(self.listbox.item(row, column).background().color())
        win.currentColorChanged.connect(self.intermediateColor)
        win.accepted.connect(lambda: self._pick(row, win.currentColor()))
        win.rejected.connect(self.setColor)
        win.open()

    def _pick(self, row, color):
        self._picked[row] = color
        self._reset.discard(row)

    def setColor(self):
        row = self._status[0]
        self._paint(row, self._status[1].color())

    def intermediateColor(self, color):
        row = self._status[0]
        if color.isValid():
            self._paint(row, color)

    def setDefault(self):
        for row in {i.row() for i in self.listbox.selectedItems()}:
            self._paint(row, colours.derived(self.ROWS[row][2], self.listbox.palette()))
            self._picked.pop(row, None)
            self._reset.add(row)

    def applySettings(self, control=None):
        cparser = PuddleConfig()
        for row, (section, key, kind) in enumerate(self.ROWS):
            if row in self._picked:
                cparser.set(section, key, self._picked[row].getRgb()[:-1])
            elif row in self._reset or colours.saved(cparser, section, key) is None:
                cparser.data[section].pop(key, None)
        cparser.save()

        model = control.model()
        model.selectionBackground = colours.saved(cparser, 'table', 'selected_color')
        model.previewBackground = colours.saved(cparser, 'table', 'preview_color')

        if self._theme.currentData() != theme.saved():
            theme.change(self._theme.currentData())
        elif self._theme_before is not None:
            theme.restore(self._theme.currentData())
        self._theme_before = None  # kept: nothing for Cancel to put back


SETTINGSWIN = 'settingsdialog'


class SettingsDialog(QDialog):
    """In order to use a class as an option add it to self.widgets"""

    def __init__(self, controls, parent=None, status=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(translate('Settings', 'puddletag settings'))
        winsettings('settingswin', self)

        built_in = [
            (translate('Settings', 'General'), GeneralSettings(controls), controls),
            (translate('Settings', 'Confirmations'), confirmations.Settings(), None),
            (translate('Settings', 'Mappings'), TagMappings(), None),
            (translate('Settings', 'Playlist'), Playlist(), None),
            (translate('Settings', 'Theme and Colours'), ColorEdit(), status['table']),
            (translate('Settings', 'Genres'), genres.Genres(status=status), None),
            (translate('Settings', 'Tags'), Tags(status=status), status['table']),
            (translate('Settings', 'Plugins'), PluginConfig(), None),
            (translate('Settings', 'Shortcuts'), ActionEditorDialog(status['actions']), None),
        ]

        d = dict(enumerate(built_in))

        i = len(d)
        for control in controls:
            if hasattr(control, SETTINGSWIN):
                c = getattr(control, SETTINGSWIN)(status=status)
                d[i] = [c.title, c, control]
                i += 1
        for c in config_widgets:
            d[i] = [c.title, c(status=status), None]
            i += 1

        self._widgets = d

        self.listbox = SettingsList()
        self.model = ListModel(d)
        self.listbox.setModel(self.model)

        self.stack = QStackedWidget()
        self.stack.setFrameStyle(QFrame.Shape.StyledPanel)

        self.grid = QGridLayout()
        self.grid.addWidget(self.listbox)
        self.grid.addWidget(self.stack, 0, 1)
        self.grid.setColumnStretch(1, 2)
        self.setLayout(self.grid)

        self.listbox.selectionChangedSignal.connect(self.showOption)

        selection = QItemSelection()
        self.selectionModel = QItemSelectionModel(self.model)
        index = self.model.index(0, 0)
        selection.select(index, index)
        self.listbox.setSelectionModel(self.selectionModel)
        self.selectionModel.select(selection, QItemSelectionModel.SelectionFlag.Select)

        self.refusal = RefusalLabel()
        self.grid.addWidget(self.refusal, 1, 0, 1, 2)
        self.okbuttons = OKCancel()
        self.grid.addLayout(self.okbuttons, 2, 0, 1, 2)
        self.okbuttons.okButton.setDefault(True)

        self.okbuttons.ok.connect(self.saveSettings)
        self.okbuttons.cancel.connect(self.close)

    def showOption(self, option):
        widget = self._widgets[option][1]
        stack = self.stack
        if stack.indexOf(widget) == -1:
            stack.addWidget(widget)
        stack.setCurrentWidget(widget)
        if self.width() < self.sizeHint().width():
            self.setMinimumWidth(self.sizeHint().width())

    def reject(self):
        # Cancel, Esc and the close button, and the close() after OK.
        for _, widget, _ in self._widgets.values():
            if hasattr(widget, 'cancelSettings'):
                widget.cancelSettings()
        savewinsize('settingswin', self)
        super().reject()

    def saveSettings(self):
        self.refusal.clear()
        for z in self._widgets.values():
            try:
                if hasattr(z[1], 'validateSettings'):
                    z[1].validateSettings(z[2])
            except SettingsError as e:
                self._warn(z[0], e)
                return
        for z in self._widgets.values():
            try:
                z[1].applySettings(z[2])
            except SettingsError as e:
                self._warn(z[0], e)
                return
        self.close()

    def _warn(self, title, error):
        self.refusal.refuse(
            'Settings',
            QT_TRANSLATE_NOOP('Settings', 'An error occurred while saving the settings of <b>{}</b>: {}'),
            title,
            str(error),
        )
