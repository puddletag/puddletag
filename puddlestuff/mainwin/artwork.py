from copy import deepcopy

from PyQt6.QtCore import QT_TRANSLATE_NOOP, QBuffer, QEvent, QIODevice, QRect, Qt
from PyQt6.QtGui import QBrush, QFont, QFontMetrics, QPainter, QPalette
from PyQt6.QtSvg import QSvgGenerator
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..audioinfo.util import commonimages
from ..constants import BLANK, KEEP, RIGHTDOCK
from ..puddleobjects import PicWidget


def svg_to_pic(data, desc):
    return {'data': data, 'size': len(data), 'description': desc, 'imagetype': 3}


def get_font(rect, *text):
    font = QFont()
    lengths = [(t, QFontMetrics(font).horizontalAdvance(t)) for t in text]
    lowest = max(lengths, key=lambda x: x[1])
    size = 12
    while QFontMetrics(font).horizontalAdvance(lowest[0]) < rect.width() - 30:
        font.setPointSize(size)
        size += 1
    return font


def create_svg(text, font, box, ink, rect=None):
    if not rect:
        rect = QRect(0, 0, 200, 200)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)

    generator = QSvgGenerator()
    generator.setOutputDevice(buffer)
    generator.setSize(rect.size())
    generator.setViewBox(rect)
    generator.setTitle('puddletag image')
    generator.setDescription('just to see')

    painter = QPainter()
    painter.begin(generator)
    painter.fillRect(rect, box)
    painter.setFont(font)
    painter.setPen(ink)
    painter.setBrush(QBrush(ink))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.end()

    return bytes(buffer.data()).decode()


class ArtworkWidget(QWidget):
    keeps_height = True

    def __init__(self, parent=None, status=None):
        QWidget.__init__(self, parent)
        # The Tag Panel keeps the edited covers, then has the window filled.
        self.receives = [('showcovers', self.fill)]
        self.emits = []
        self.picwidget = PicWidget(readonly=[0, 1])
        self.picwidget.imageChanged.connect(self._coverChanged)
        vbox = QVBoxLayout()
        vbox.addWidget(self.picwidget)
        hbox = QHBoxLayout()
        hbox.addStrut(1)
        vbox.addLayout(hbox)
        self.setLayout(vbox)
        status['images'] = self.images
        status['editedimages'] = self.editedImages
        # Whether files were selected while the window was hidden: it's filled
        # once it's shown.
        self._outdated = False
        # The covers as the selected files have them (None if theirs differ),
        # and whether the user changed them since.
        self._original = None
        self._changed = False
        self._status = status
        self._readOnly = None

    def fill(self, covers=None):
        """Shows the selected files' covers, or in their place covers, which
        were edited and not saved."""
        audios = self._status['selectedfiles']
        self._outdated = bool(audios) and covers is None and not self.isVisible()
        if self._outdated:
            return
        if not audios:
            self.picwidget.setEnabled(False)
            self.picwidget.setImages(None)
            return
        self.picwidget.currentFile = audios[0]
        self.picwidget.filePattern = self._status['cover_pattern']
        pics = list(self._readOnlyPics())
        self.picwidget.setEnabled(True)
        images = []
        imagetags = set()
        for audio in audios:
            imagetags = imagetags.union(audio.IMAGETAGS)
            if audio.IMAGETAGS:
                images.append(audio.images)
            else:
                images.append({})

        self.picwidget.lastfilename = audios[0].filepath
        images = commonimages(images)
        self.picwidget.setImageTags(imagetags)

        if images == 0:
            self.picwidget.setImages(pics, default=0)
            self.picwidget.context = QT_TRANSLATE_NOOP('Artwork Context', 'Cover Varies')
        elif images is None:
            self.picwidget.setImages(pics, default=1)
        else:
            pics.extend(deepcopy(images))
            self.picwidget.setImages(pics, default=2)
        self._original = deepcopy(self.images())
        self._changed = covers is not None
        if covers is not None:
            self.picwidget.setImages([*self._readOnlyPics(), *covers], default=2 if covers else 1)

        if imagetags:
            self.setEnabled(True)
        else:
            self.setEnabled(False)

    def _readOnlyPics(self):
        if not self._readOnly:
            font = get_font(QRect(0, 0, 200, 200), KEEP, BLANK)
            palette = self.palette()
            box = palette.color(QPalette.ColorRole.Base)
            ink = palette.color(QPalette.ColorRole.Text)
            data = (create_svg(KEEP, font, box, ink), create_svg(BLANK, font, box, ink))
            self._readOnly = tuple([svg_to_pic(datum, desc) for datum, desc in zip(data, (KEEP, BLANK))])
        return self._readOnly

    def changeEvent(self, event):
        QWidget.changeEvent(self, event)
        if event.type() != QEvent.Type.PaletteChange or self._readOnly is None:
            return
        self._readOnly = None
        pic = self.picwidget
        if len(pic.images) < 2 or pic.images[0]['description'] != KEEP:
            return
        # Keep currentImage: a refill would lose a pending <blank>.
        pic.images[0:2] = self._readOnlyPics()
        pic.currentImage = pic.currentImage

    def images(self):
        images = None
        if self.picwidget.currentImage == 1:  # <blank>
            images = []
        elif self.picwidget.currentImage > 1:  # <keep> is 0, so everything else.
            images = self.picwidget.images[2:]
        return images

    def _coverChanged(self):
        self._changed = True
        if self._original is None and self.picwidget.currentImage == 1:
            # A cover added to files whose own differ was removed again: they
            # keep theirs, instead of <blank> removing them all.
            self.picwidget.currentImage = 0

    def editedImages(self):
        """The covers changed and not saved, as images() gives them; None if
        there are none."""
        images = self.images()
        # The arrows drop a cover that can't be shown: no change of the user's.
        if self._outdated or images == self._original or (images and not self._changed):
            return None
        return images

    def showEvent(self, event):
        QWidget.showEvent(self, event)
        if self._outdated:
            self.fill()


control = ('Artwork', ArtworkWidget, RIGHTDOCK, False)
