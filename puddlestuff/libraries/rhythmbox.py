# rhythmbox.py

# Copyright (C) 2008-2009 concentricpuddle

# This file is part of puddletag, a semi-good music tag editor.

# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.

# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA

from collections import defaultdict
from os import path
from urllib.error import URLError
from urllib.request import url2pathname
from xml.etree import ElementTree

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import musiclib
from ..audioinfo import PATH
from ..constants import BLANK
from ..util import to_string, translate

name = 'Rhythmbox'
description = 'Rhythmbox Database'
author = 'concentricpuddle'


class RhythmDB:
    """Browse a snapshot of Rhythmbox's local songs. Edits go to the files."""

    files_only = True

    def __init__(self, filename):
        self._songs = {}
        self._artists = defaultdict(lambda: defaultdict(list))
        try:
            with open(filename, 'rb') as source:
                events = ElementTree.iterparse(source, events=('start', 'end'))
                _, root = next(events)
                if root.tag != 'rhythmdb':
                    raise ValueError
                for event, entry in events:
                    if event == 'end' and entry.tag == 'entry':
                        if entry.get('type') == 'song':
                            self._add_song(entry)
                        root.clear()
        except (ElementTree.ParseError, ValueError) as e:
            msg = translate('Rhythmbox', '{} is not a valid Rhythmbox XML database.').format(filename)
            raise musiclib.MusicLibError(0, msg) from e
        except OSError as detail:
            if not path.exists(filename):
                msg = translate('Rhythmbox', '{} does not exist.').format(filename)
            else:
                msg = detail.strerror
            raise musiclib.MusicLibError(0, msg) from detail

    def _add_song(self, entry):
        try:
            filename = url2pathname(entry.findtext('location', '').strip(), require_scheme=True)
        except URLError, ValueError:
            return
        if not path.isabs(filename) or filename in self._songs or not path.isfile(filename):
            return
        artist = entry.findtext('artist') or entry.findtext('album-artist') or BLANK
        album = entry.findtext('album') or BLANK
        title = entry.findtext('title') or path.basename(filename)
        track = {PATH: filename, 'artist': [artist], 'album': [album], 'title': [title]}
        self._songs[filename] = track
        self._artists[artist][album].append(track)

    @property
    def artists(self):
        return list(self._artists)

    def get_albums(self, artist):
        return list(self._artists.get(artist, {}))

    def get_tracks(self, field, artist, secondary=None, album=None):
        if field != 'artist':
            return []
        albums = self._artists.get(artist, {})
        if secondary == 'album':
            return albums.get(album, [])
        return [track for tracks in albums.values() for track in tracks]

    def search(self, text):
        text = text.casefold()
        return [song for song in self._songs.values() if any(text in to_string(v).casefold() for v in song.values())]


class InitWidget(QWidget):
    def __init__(self, parent=None):
        QWidget.__init__(self, parent)
        data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
        self.dbpath = QLineEdit(path.join(data, 'rhythmbox', 'rhythmdb.xml'))

        vbox = QVBoxLayout()
        label = QLabel(translate('Rhythmbox', '&Database Path'))
        label.setBuddy(self.dbpath)
        [vbox.addWidget(z) for z in [label, self.dbpath]]

        hbox = QHBoxLayout()
        openfile = QPushButton(translate('Rhythmbox', '&Browse...'))
        hbox.addStretch()
        hbox.addWidget(openfile)
        vbox.addLayout(hbox)
        openfile.clicked.connect(self.getFile)
        vbox.addStretch()
        self.setLayout(vbox)
        self.dbpath.selectAll()
        self.dbpath.setFocus()

    def getFile(self):
        selectedFile = QFileDialog.getOpenFileName(
            self, translate('Rhythmbox', 'Select RhythmBox database file.'), self.dbpath.text()
        )
        filename = selectedFile[0]
        if filename:
            self.dbpath.setText(filename)

    def library(self):
        dbpath = str(self.dbpath.text())
        try:
            return RhythmDB(dbpath)
        except musiclib.MusicLibError as e:
            raise e
        except Exception as e:
            raise musiclib.MusicLibError(
                0, translate('Rhythmbox', '{} is an invalid Rhythmbox music library file.').format(dbpath)
            ) from e
