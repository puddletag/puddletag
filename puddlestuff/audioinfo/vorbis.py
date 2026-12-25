import base64
from copy import deepcopy

from mutagen.flac import FLAC, Picture
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis

from . import util
from .util import (
    FILENAME,
    PATH,
    FieldNameError,
    fn_hash,
    get_mime,
    info_to_dict,
    isempty,
    set_total,
    setdeco,
    str_filesize,
    unicode_list,
    usertags,
)

PICARGS = ('type', 'mime', 'desc', 'width', 'height', 'depth', 'data')

ATTRIBUTES = ('frequency', 'length', 'bitrate', 'accessed', 'size', 'created', 'modified', 'bitspersample')

COVER_KEY = 'metadata_block_picture'


def valid_key(key):
    """The Vorbis comment spec's field names: ASCII from space to }, but
    not =."""
    return bool(key) and all(' ' <= c <= '}' and c != '=' for c in key)


def base64_to_image(value):
    return bin_to_image(Picture(base64.standard_b64decode(value)))


def bin_to_image(pic):
    return {'data': pic.data, 'description': pic.desc, 'mime': pic.mime, 'imagetype': pic.type}


def image_to_base64(image):
    return base64.standard_b64encode(image_to_bin(image).write()).decode('ascii')


def image_to_bin(image):
    props = {}
    data = image[util.DATA]
    description = image.get(util.DESCRIPTION)
    if not description:
        description = ''

    mime = image.get(util.MIMETYPE)
    if mime is None:
        mime = get_mime(data)
    imagetype = image.get(util.IMAGETYPE, 3)

    props['type'] = imagetype
    props['desc'] = description
    props['mime'] = mime
    props['data'] = data

    props['width'], props['height'] = util.get_image_dimensions(data)

    p = Picture()
    [setattr(p, z, props[z]) for z in PICARGS if z in props]
    return p


def vorbis_tag(base, name):
    class Tag(util.FormatTag):
        def __init__(self, filename=None):
            super().__init__()

            self.filetype = name
            self._tags['__filetype'] = self.filetype
            self._tags['__tag_read'] = 'VorbisComment'

            if filename:
                self.link(filename)

        def __deepcopy__(self, memo):
            cls = type(self)()
            cls.mapping = self.mapping
            cls.revmapping = self.revmapping
            cls.set_fundamentals(deepcopy(self._tags), self.mut_obj, self.images)
            cls.set_attrs(ATTRIBUTES)
            cls.filepath = self.filepath
            return cls

        @setdeco
        def __setitem__(self, key, value):
            if key.startswith('__'):
                if key == '__image':
                    self.images = value
                elif key == '__total':
                    set_total(self, value)
                elif key in fn_hash:
                    setattr(self, fn_hash[key], value)
            elif isempty(value):
                if key in self:
                    del self[key]
                else:
                    return
            else:
                if isinstance(value, int):
                    self._tags[key.lower()] = [str(value)]
                else:
                    self._tags[key.lower()] = unicode_list(value)

        def delete(self):
            if base == FLAC:
                # Blocks of their own, which mutagen's delete keeps.
                self.mut_obj.clear_pictures()
            super().delete()

        def link(self, filename):
            """Links the audio, filename
            returns self if successful, None otherwise."""
            self._images = []
            tags, audio = self.load(filename, base)

            if audio.tags is not None and audio.tags.vendor:
                tags['__vendorstring'] = audio.tags.vendor
            for key in audio:
                if key == COVER_KEY:
                    self.images = list(map(base64_to_image, audio[key]))
                else:
                    self._tags[key.lower()] = audio.tags[key]

            if base == FLAC:
                self.images = [_f for _f in map(bin_to_image, audio.pictures) if _f]
            elif not self.images:
                self.images = []

            self._tags.update(info_to_dict(audio.info))
            self._tags.update(tags)
            self.set_attrs(ATTRIBUTES)
            self.mut_obj = audio
            self._originaltags = list(self._tags.keys())
            self.update_tag_list()
            return self

        def save(self):
            """Writes the tags in self._tags
            to self.filename if no filename is specified."""
            filepath = self.filepath

            if self.mut_obj.tags is None:
                self.mut_obj.add_tags()
            if filepath != self.mut_obj.filename:
                self.mut_obj.filename = filepath
            audio = self.mut_obj

            # Each key as the file has it, as players may not ignore case
            # (#419); a new one in upper case, as the Vorbis comment spec
            # writes them.
            case = dict((key.lower(), key) for key, value in audio.tags)
            newtag = {}
            for tag, value in usertags(self._tags).items():
                if not valid_key(tag):
                    raise FieldNameError(tag, 'VorbisComment', filepath)
                newtag[case.get(tag, tag.upper())] = value

            if self._images:
                if base == FLAC:
                    audio.clear_pictures()
                    list(map(lambda p: audio.add_picture(image_to_bin(p)), self._images))
                else:
                    newtag[case.get(COVER_KEY, COVER_KEY.upper())] = [
                        _f for _f in map(image_to_base64, self._images) if _f
                    ]
            else:
                if base == FLAC:
                    audio.clear_pictures()

            if base == FLAC and COVER_KEY in case:
                # Not shown (the picture blocks are): kept as it is.
                newtag[case[COVER_KEY]] = audio[COVER_KEY]

            # The file's order: ffmpeg reads a chapter's NAME only after the
            # chapter (#1072). New keys go last.
            position = {}
            for index, (key, value) in enumerate(audio.tags):
                position.setdefault(key.lower(), index)
            saved = set(key.lower() for key in newtag)
            toremove = [z for z in audio if z.lower() not in saved]
            for z in toremove:
                del audio[z]
            for key in sorted(newtag, key=lambda key: position.get(key.lower(), len(position))):
                audio[key] = newtag[key]
            audio.save()

        def set_fundamentals(self, tags, mut_obj, images=None):
            self._tags = tags
            self.mut_obj = mut_obj
            if images:
                self.images = images
            else:
                self.images = []
            self._originaltags = list(tags.keys())

    return Tag


class Ogg_Tag(vorbis_tag(OggVorbis, 'Ogg Vorbis')):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [
            ('Path', self[PATH]),
            ('Size', str_filesize(int(self.size))),
            ('Filename', self[FILENAME]),
            ('Modified', self.modified),
        ]

        ogginfo = [
            ('Bitrate', self.bitrate),
            ('Frequency', self.frequency),
            ('Channels', str(info.channels)),
            ('Length', self.length),
        ]
        return [('File', fileinfo), ('Ogg Info', ogginfo)]


class Opus_Tag(vorbis_tag(OggOpus, 'Ogg Opus')):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [
            ('Path', self[PATH]),
            ('Size', str_filesize(int(self.size))),
            ('Filename', self[FILENAME]),
            ('Modified', self.modified),
        ]

        ogginfo = [
            ('Bitrate', self.bitrate),
            ('Frequency', self.frequency),
            ('Channels', str(info.channels)),
            ('Length', self.length),
        ]
        return [('File', fileinfo), ('Opus Info', ogginfo)]


class FLAC_Tag(vorbis_tag(FLAC, 'FLAC')):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [
            ('Path', self[PATH]),
            ('Size', str_filesize(int(self.size))),
            ('Filename', self[FILENAME]),
            ('Modified', self.modified),
        ]

        ogginfo = [
            ('Bitrate', 'Lossless'),
            ('Frequency', self.frequency),
            ('Bits per sample', self.bitspersample),
            ('Channels', str(info.channels)),
            ('Length', self.length),
        ]
        return [('File', fileinfo), ('FLAC Info', ogginfo)]


filetypes = [
    (OggOpus, Opus_Tag, 'VorbisComment', 'opus.ogg'),
    (OggOpus, Opus_Tag, 'VorbisComment', 'opus'),
    (OggVorbis, Ogg_Tag, 'VorbisComment', 'ogg'),
    (FLAC, FLAC_Tag, 'VorbisComment', 'flac'),
]
