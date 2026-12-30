#!/usr/bin/env python3
"""Times puddletag on a folder of made-up files, without showing a window.

First row: when the File-View draws one; loaded: when the load has ended; both
from the opening of the folder. Memory: what the load took. Select All: until
the Tag Panel and the status bar show the selection, the best of five times,
since a busy computer only adds to it, and the first.

The files have just been written, so no disk or network slows their loading.
They and a new profile are in a temporary folder, removed at the end: your
settings and your music are never touched. A file takes about 16 KB there, or
165 KB with a cover.
"""

import argparse
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

import mutagen
from mutagen.flac import Picture
from mutagen.id3 import APIC, ID3
from PyQt6.QtCore import QBuffer, QEvent, QEventLoop, QObject
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

# Synthetic: one second of silence, 39 frames of MPEG-1 Layer III (128 kb/s, 44.1 kHz, mono).
MP3 = (b'\xff\xfb\x90\xc4' + bytes(413)) * 39
# Synthetic: the header of one second of FLAC (44.1 kHz, mono, 16 bits), and no audio.
FLAC = b'fLaC\x80\x00\x00\x22\x10\x00\x10\x00' + bytes(6) + (44100 << 44 | 15 << 36 | 44100).to_bytes(8) + bytes(16)


def make_files(music, count, covers):
    """Albums of 12 tracks, three MP3s to each FLAC."""
    # Noise, which JPEG can't make small: 150 KB.
    noise = QImage(random.Random(0).randbytes(500 * 500 * 3), 500, 500, 500 * 3, QImage.Format.Format_RGB888)
    jpeg = QBuffer()
    noise.save(jpeg, 'JPEG')
    data = bytes(jpeg.data())
    cover = {'mime': 'image/jpeg', 'type': 3}
    for number in range(count):
        album, track = divmod(number, 12)
        # A cover of its own for each album, told apart by bytes before the JPEG's end marker.
        cover['data'] = data[:-2] + album.to_bytes(4) + data[-2:]
        flac = number % 4 == 3
        path = music / f'Album {album:05}' / f'{track + 1:02} Track {number:05}.{"flac" if flac else "mp3"}'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(FLAC if flac else MP3)
        audio = mutagen.File(path, easy=True)
        if audio.tags is None:
            audio.add_tags()
        audio['album'] = path.parent.name
        audio['albumartist'] = audio['artist'] = f'Artist {album // 10:04}'
        audio['date'] = str(1970 + album % 50)
        audio['genre'] = ('Jazz', 'Pop', 'Rock')[album % 3]
        audio['title'] = f'Track {number:05}'
        audio['tracknumber'] = str(track + 1)
        if covers and flac:
            picture = Picture()
            vars(picture).update(cover)
            audio.add_picture(picture)
        audio.save()
        if covers and not flac:
            tags = ID3(path)
            tags.add(APIC(encoding=3, desc='', **cover))
            tags.save()


class FirstRow(QObject):
    """Keeps when the File-View first draws a row: rows can be in it long before."""

    time = None

    def eventFilter(self, viewport, event):
        if self.time is None and event.type() == QEvent.Type.Paint and viewport.parent().model().rowCount():
            self.time = time.perf_counter()
        return False


def memory():
    """What this process has in memory, in KB."""
    return int(re.search(r'VmRSS:\s*(\d+)', Path('/proc/self/status').read_text(encoding='utf-8'))[1])


def main(folder, count, covers, limit):
    # Before puddlestuff is imported, which is when it picks its folders.
    os.environ.update({f'XDG_{name}_HOME': f'{folder}/{name}' for name in ('CACHE', 'CONFIG', 'DATA', 'STATE')})
    os.environ.update(HOME=folder, QT_QPA_PLATFORM='offscreen')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import puddlestuff.resource  # noqa: F401  registers the data:/icons: search paths
    from puddlestuff import constants, puddleobjects
    from puddlestuff.puddletag import MainWin, status

    app = QApplication(['puddletag'])
    constants.trans_strings()
    puddleobjects.trans_imagetypes()
    music = Path(folder, 'music')
    make_files(music, count, covers)
    window = MainWin()
    window.show()
    app.processEvents()
    table = window._table
    title = status['dialogs']['Tag Panel'].combos['title']
    first_row = FirstRow()
    table.viewport().installEventFilter(first_row)

    def wait_until(condition):
        while not condition():
            app.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)
        app.processEvents()  # draws what has changed

    def all_shown():
        return window._selectedstats.text().startswith(f'{count} (') and title.currentText() == constants.KEEP

    before = memory()
    start = time.perf_counter()
    window.openDir(str(music))
    wait_until(lambda: not puddleobjects._running)
    loaded = time.perf_counter() - start
    after = memory()
    if table.model().rowCount() != count:
        sys.exit(f'{table.model().rowCount()} of the {count} files were loaded')

    times = []
    for _ in range(5):
        table.clearSelection()
        wait_until(lambda: not all_shown())
        began = time.perf_counter()
        table.selectAll()
        wait_until(all_shown)
        times.append(time.perf_counter() - began)
    print(
        f'{count:,} files{" with covers" if covers else ""}: first row {first_row.time - start:.2f} s, '
        f'loaded {loaded:.2f} s, memory {(after - before) / count:.1f} KB a file ({after / 1024:.0f} MB in all), '
        f'Select All {min(times):.2f} s (first {times[0]:.2f} s)'
    )
    if limit is not None and min(times) > limit:
        sys.exit(f'Select All took longer than {limit:g} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', nargs='?', type=int, default=1000, help='how many, at least 2 (default: 1000)')
    parser.add_argument('--covers', action='store_true', help='give each album a cover of 150 KB')
    parser.add_argument('--limit', type=float, metavar='SECONDS', help='fail when Select All takes longer')
    args = parser.parse_args()
    if args.files < 2:
        parser.error('it takes at least 2 files')
    with tempfile.TemporaryDirectory(prefix='puddletag-benchmark-') as work:
        main(work, args.files, args.covers, args.limit)
