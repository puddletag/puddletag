import base64
import calendar
import hashlib
import logging
import os
import re
import sys
import time
from copy import deepcopy
from decimal import Decimal
from errno import ENOENT
from os import path, stat

import mutagen
import mutagen.oggopus
from PyQt6.QtCore import QMimeDatabase
from PyQt6.QtGui import QImage

from .constants import (
    DATA,
    DEFAULT_COVER,
    DESCRIPTION,
    DIRNAME,
    DIRPATH,
    EXTENSION,
    FILENAME,
    FILENAME_NO_EXT,
    IMAGE_MIMETYPE,
    IMAGE_SIZE,
    IMAGE_TYPE_FIELD,
    IMAGETAGS,
    IMAGETYPE,
    IMAGETYPES,
    INFOTAGS,
    MIMETYPE,
    MODES,
    MONO,
    NUM_IMAGES,
    PARENT_DIR,
    PATH,
    STEREO,
)

try:
    from .. import version_string

    app_name = f'puddletag v{version_string}'
except ImportError:
    app_name = 'puddletag'

from stat import ST_ATIME, ST_CTIME, ST_MTIME, ST_SIZE

FS_ENC = sys.getfilesystemencoding()

fn_hash = {
    PATH: 'filepath',
    FILENAME: 'filename',
    EXTENSION: 'ext',
    DIRPATH: 'dirpath',
    DIRNAME: 'dirname',
    FILENAME_NO_EXT: 'filename_no_ext',
}

splitext = lambda x: path.splitext(x)[1][1:].lower()


def b64_to_img(img):
    ret = img.copy()
    ret['data'] = base64.b64decode(img['data'].encode('ascii'))
    return ret


def commonimages(images):
    """Checks the equality of the list of images.

    Returns:
        0 if some of the images aren't equal.
        None, if an empty list was passed.
        the first image in the list if all of them are equal.
    """

    if images:
        x = images[0]
    else:
        x = None
    for image in images[1:]:
        if image != x:
            return 0
    if not x:
        return None
    return x


def commontags(audios, covers=True):
    """Checks the list of audios for common values.

    audios is a list of Tag objects. With covers False, the covers all of
    them share aren't read from the file, only told apart (CoverDigest).

    Returns a 3-tuple:
        combined - A dictionary containing all the fields found
        in audios as keys and the first value corresponding
        to that key found.

        Another dictionary with the same keys as combined.
        For each key, the value is the number of items
        found in audios that have exactly the same value
        combined[key].

        A list containing the union of all the image keys found.
    """
    images = []
    combined = {}
    tags = {}
    images = []
    imagetags = set()
    seen = {}

    for audio in audios:
        if getattr(audio, 'IMAGETAGS', []):
            image = audio.image_digests() or []
            imagetags = imagetags.union(audio.IMAGETAGS)
        else:
            image = []
        images.append(image)

        if hasattr(audio, 'usertags'):
            audio = audio.usertags
        else:
            audio = usertags(audio)

        for field, value in audio.items():
            value = list(value) if not isinstance(value, str) else [value]
            if field in combined:
                if combined[field] == value:
                    tags[field] += 1
                else:
                    values = combined[field]
                    known = seen.setdefault(field, set(values))
                    for v in value:
                        if v not in known:
                            known.add(v)
                            values.append(v)
            else:
                combined[field] = value
                tags[field] = 1
    common = commonimages(images)
    combined['__image'] = audios[0].read_images() if common and covers else common
    return combined, tags, imagetags


def cover_info(images, d=None):
    """Finds cover metadata in images.

    Returns dictionary:
        {__num_images: unicode(len(images)) else '0'
        __image_mimetype: mimetype of images[0]
        __image_size: size in bytes of images[0]
        __image_type: type of images[0]}

    if d is supplied, it'll be updated with the returned
        dictionary.
    """
    info = {}
    if not images:
        info[NUM_IMAGES] = '0'
        info[IMAGE_MIMETYPE] = ''
    else:
        info[NUM_IMAGES] = str(len(images))
        image = images[0]
        info[IMAGE_SIZE] = str(len(image[DATA]))
        if MIMETYPE in image:
            info[IMAGE_MIMETYPE] = image[MIMETYPE]
        else:
            info[IMAGE_MIMETYPE] = get_mime(image[DATA])

        if IMAGETYPE in image:
            try:
                info[IMAGE_TYPE_FIELD] = IMAGETYPES[image[IMAGETYPE]]
            except IndexError:
                info[IMAGE_TYPE_FIELD] = IMAGETYPES[DEFAULT_COVER]

    if d is not None:
        if not info[IMAGE_MIMETYPE]:
            del info[IMAGE_MIMETYPE]
            try:
                del d[IMAGE_MIMETYPE]
            except KeyError:
                pass
        if IMAGE_SIZE not in info:
            try:
                del d[IMAGE_SIZE]
            except KeyError:
                pass
        d.update(info)
    return info


def decode_fn(filename, errors='replace'):
    """Decodes a filename from the filesystem encoding."""
    if isinstance(filename, str):
        return filename
    else:
        return filename.decode(FS_ENC, errors)


def del_deco(func):
    """Decorates __delitem__ methods of Tag objects using their mapping.

    If the object has a mapping set, the mapped field
    will be passed to object.__delitem__ so that it can behave
    without regard to mappings."""

    def f(self, key):
        mapping = self.revmapping
        if key in mapping:
            return func(self, mapping[key])
        return func(self, key)

    return f


def encode_fn(filename):
    """Encode a filename to filesystem encoding."""
    return filename


def getdeco(func):
    """Decorates __getitem__ methods of Tag objects using their mapping

    If the object has a mapping set, the mapped field
    will be passed to object.__getitem__ so that __getitem__ can behave
    without regard to mappings."""

    def f(self, key):
        mapping = self.revmapping
        if key in mapping:
            return func(self, mapping[key])
        return func(self, key)

    return f


def getfilename(filename):
    """Returns the full path of filename."""
    return path.abspath(filename)


def getinfo(filename):
    """Gets file info like file-size etc. from filename.

    Returns a dictionary keys, values as puddletag
    wants it.
    """

    get_time = lambda f, s: time.strftime(f, time.gmtime(s))
    fileinfo = stat(filename)
    size = fileinfo[ST_SIZE]
    accessed = fileinfo[ST_ATIME]
    modified = fileinfo[ST_MTIME]
    created = fileinfo[ST_CTIME]
    return {
        '__size': str(size),
        '__file_size': str_filesize(size),
        '__file_size_bytes': str(size),
        '__file_size_kb': f'{int(size / 1024)} KB',
        '__file_size_mb': f'{size / 1024.0**2:.2f} MB',
        '__created': strtime(created),
        '__file_create_date': get_time('%Y-%m-%d', created),
        '__file_create_datetime': get_time('%Y-%m-%d %H:%M:%S', created),
        '__file_create_datetime_raw': str(created),
        '__modified': strtime(modified),
        '__file_mod_date': get_time('%Y-%m-%d', modified),
        '__file_mod_datetime': get_time('%Y-%m-%d %H:%M:%S', modified),
        '__file_mod_datetime_raw': str(modified),
        '__accessed': strtime(accessed),
        '__file_access_date': get_time('%Y-%m-%d', accessed),
        '__file_access_datetime': get_time('%Y-%m-%d %H:%M:%S', accessed),
        '__file_access_datetime_raw': str(accessed),
        '__app': app_name,
    }


def get_filename_tags(filepath: str) -> dict:
    filepath = to_string(filepath, 'replace')
    ret = {
        PATH: filepath,
        DIRPATH: path.dirname(filepath),
        FILENAME: path.basename(filepath),
    }
    ret[FILENAME_NO_EXT], ret[EXTENSION] = path.splitext(ret[FILENAME])
    ret[EXTENSION] = ret[EXTENSION][1:]  # Remove the leading dot
    ret[DIRNAME] = path.basename(ret[DIRPATH])
    ret[PARENT_DIR] = path.basename(path.dirname(ret[DIRPATH]))
    return ret


def get_mime(data):
    """Retrieve the mimetype of the image data (a bytes object).

    Returns either 'image/jpeg', 'image/png' or ''."""
    mime = QMimeDatabase().mimeTypeForData(data)
    if not mime.isDefault():
        return mime.name()
    return ''


def get_image_dimensions(data):
    """Read the pixel dimensions of image ``data``.

    ``data`` is a bytes object containing an encoded image. Returns a
    ``(width, height)`` tuple. If the image cannot be decoded, ``(0, 0)`` is
    returned so callers can fall back to the unspecified value defined by the
    format."""
    image = QImage()
    if not image.loadFromData(data):
        return 0, 0
    return image.width(), image.height()


def get_total(tag):
    """If tag['track'] is of format x/y returns, y."""
    value = to_string(tag['track'])
    try:
        return value.split('/')[1].strip()
    except IndexError:
        raise KeyError('__total') from None


def img_to_b64(img):
    ret = img.copy()
    ret['data'] = base64.b64encode(img['data']).decode('ascii')
    return ret


def info_to_dict(info):
    """Create a dictionary representation of info's attributes.

    Converts recognized properties from info to puddletag equivalent.
    Ef. info.channels will become '__channels' in the returned
    dictionary. Info.length becomes '__length' and so on.
    """
    tags = {}
    try:
        sample_rate = info.sample_rate
    except AttributeError:
        # mutagen gives Opus no rate: RFC 7845 times every Opus stream at
        # 48 kHz, whatever the rate of what was encoded.
        sample_rate = 48000 if isinstance(info, mutagen.oggopus.OggOpusInfo) else None
    if sample_rate is not None:
        tags['__frequency'] = strfrequency(sample_rate)
        tags['__frequency_num'] = sample_rate / 1000.0

    try:
        # Rounded first, as both fields round down: mutagen's ASF length is
        # a difference of floats, 0.9999999999999996 for a 1-second file.
        length = round(info.length, 6)
        tags['__length'] = strlength(length)
        tags['__length_seconds'] = str(int(length))
    except AttributeError:
        pass

    try:
        tags['__bitrate'] = strbitrate(info.bitrate)
        tags['__bitrate_num'] = str(int(info.bitrate / 1000))
    except AttributeError:
        tags['__bitrate'] = '0 kb/s'
        tags['__bitrate_num'] = 0

    try:
        tags['__bitspersample'] = str(info.bits_per_sample)
    except AttributeError:
        pass

    try:
        # int(): mutagen gives a mono WavPack file's channels as True.
        tags['__channels'] = str(int(info.channels))
    except AttributeError:
        pass

    try:
        tags['__layer'] = str(info.layer)
    except AttributeError:
        pass

    if isinstance(info, mutagen.mp3.MPEGInfo):
        try:
            tags['__mode'] = MODES[info.mode]
        except AttributeError:
            pass
    else:
        try:
            tags['__mode'] = MONO if info.channels == 1 else STEREO
        except AttributeError:
            pass

    gain = getattr(info, 'title_gain', None)
    if gain is not None:
        tags['__titlegain'] = str(gain)

    gain = getattr(info, 'album_gain', None)
    if gain is not None:
        tags['__albumgain'] = str(gain)

    try:
        tags['__version'] = str(info.version)
    except AttributeError:
        pass

    try:
        tags['__md5sig'] = f'{info.md5_signature:032x}'
    except AttributeError:
        pass

    return tags


def isempty(value):
    """Check if value is empty.

    Empty means:
        The value evaluates to False and as not a number.
        All of value's members are False. eg

    >>>isempty('')
    True
    >>>isempty(['', None])
    True
    >>>isempty([0])
    False
    """
    if isinstance(value, int):
        return False
    if not value:
        return True
    try:
        return not [z for z in value if z or isinstance(z, int)]
    except TypeError:
        return False


def keys_deco(func):
    """Decorates the keys method of Tag objects using their mapping

    Maps the list keys returned by the object.keys using object.mapping
    and object.revmapping.
    """

    def f(self):
        if not self.revmapping:
            return func(self)
        else:
            mapping = self.mapping
            revmapping = self.revmapping
            return [mapping.get(k, k) for k in func(self) if not (k in revmapping and k not in mapping)]

    return f


def lngfrequency(value):
    """Converts the string 'x kHz' to x Hz (returned as long)."""
    return int(Decimal(value.split(' ')[0]) * 1000)


def lnglength(value):
    """Converts a string representation of length to seconds.

    length can be in HH:MM:SS or MM:SS format."""
    if len(value.split(':')) == 3:
        (hours, minutes, seconds) = list(map(float, value.split(':')))
        (hours, minutes, seconds) = (int(hours), int(minutes), int(seconds))
        return (hours * 3600) + (minutes * 60) + seconds
    else:
        (minutes, seconds) = list(map(float, value.split(':')))
        (minutes, seconds) = (int(minutes), int(seconds))
        return (minutes * 60) + seconds


def lngtime(value):
    """Converts time in %Y-%m-%d %H:%M:%S format to seconds."""
    return calendar.timegm(time.strptime(value, '%Y-%m-%d %H:%M:%S'))


def path_to_string(value):
    """Convert the path to a bytestring."""
    if not value:
        return ''
    elif isinstance(value, str):
        return encode_fn(value)
    else:
        return path_to_string(value[0])


_image_defaults = {
    DESCRIPTION: lambda i: i.get(DESCRIPTION, ''),
    MIMETYPE: lambda i: i.get(MIMETYPE, None) or get_mime(i[DATA]),
    IMAGETYPE: lambda i: i.get(IMAGETYPE, DEFAULT_COVER),
    DATA: lambda i: i[DATA],
}


def parse_image(image, keys=None):
    """Get default values for the image if they don't exist."""
    if keys is None:
        keys = [DATA, MIMETYPE, DESCRIPTION, IMAGETYPE]
    return dict((k, _image_defaults[k](image)) for k in keys)


def setdeco(func):
    """Decorates the __setitem__ method of a Tag object using it's mapping.

    If the object has a mapping set, the mapped field
    will be passed to object.__setitem__ so that it can behave
    without regard to mappings."""

    def f(self, key, value):
        mapping = self.revmapping
        if key in mapping:
            return func(self, mapping[key], value)
        elif key in self.mapping:
            return
        return func(self, key, value)

    return f


def setmodtime(fn, atime, mtime):
    """Sets the access and modification times of fn.

    atime and mtime should both be in "%Y-%m-%d %H:%M:%S" format."""
    mtime = lngtime(mtime)
    atime = lngtime(atime)
    os.utime(fn, (atime, mtime))


def set_total(tag, value):
    """If tag['track'] is of format x/y set's y to value."""
    if 'track' not in tag:
        return False
    track = to_string(tag['track']).split('/', 1)

    if isempty(value) and track:
        tag['track'] = track[0]
        return

    value = to_string(value)
    if not (value and track):
        return False
    tag['track'] = f'{track[0]}/{value}'
    return True


def strbitrate(bitrate):
    """Converts the bitrate in bits/s to a string in whole kb/s."""
    return f'{int(bitrate / 1000)} kb/s'


_sizes = {0: 'B', 1: 'KB', 2: 'MB', 3: 'GB'}


def str_filesize(size):
    """Convert size in bytes to it's string representation and returns it.

    >>>str_filesize(1024)
    '1 KB'
    >>>str_filesize(88)
    '88 B'
    >>>str_filesize(1024**3)
    '1.00 GB'
    """
    valid = [z for z in _sizes if size >= 1024**z]
    val = max(valid, default=0)
    if val < 2:
        return f'{int(size / (1024**val))} {_sizes[val]}'
    else:
        return f'{size / (1024.0**val):.2f} {_sizes[val]}'


def strfrequency(value):
    """Converts the frequency Hz to a string in kHz."""
    return f'{value / 1000.0:.1f} kHz'


def stringtags(tag, leaveNone=False):
    """Converts each value in tag to a string.

    A dictionary, with keys as found in tag.
    If a value's already a string, it's returned as is,
    otherwise the first item of the list is used.

    leaveNone = False will remove any values
    considered empty from being part of the returned dictionary.
    eg. '', [''], None.
    Otherwise, they're returned as ''
    """

    newtag = {}
    for i in tag:
        v = tag[i]
        if i in INFOTAGS:
            newtag[i] = v
            continue
        if isinstance(i, (int, float)) or hasattr(v, 'items'):
            continue

        if leaveNone and isempty(v):
            newtag[i] = ''
            continue
        elif (not v) or (hasattr(v, '__iter__') and len(v) == 1 and not v[0]):
            continue

        if isinstance(v, str):
            newtag[i] = v
        elif isinstance(v, (int, float)):
            newtag[i] = str(v)
        elif isinstance(v, list) and isinstance(v[0], str):
            newtag[i] = r'\\'.join(v)
        elif isinstance(i, str) and not isinstance(v, str):
            newtag[i] = v[0]
        else:
            newtag[i] = v
    if '__total' not in newtag and '__total' in tag:
        newtag['__total'] = to_string(tag['__total'])
    return newtag


def strlength(value):
    """Converts the value in seconds to HH:MM:SS format.

    If HH = 00: returns the value in MM:SS format"""
    seconds = value % 60
    minutes = (value % 3600) // 60
    hours = value // 3600
    if hours > 0:
        return f'{int(hours):02}:{int(minutes):02}:{int(seconds):02}'
    else:
        return f'{int(minutes):02}:{int(seconds):02}'


def strtime(seconds):
    """Converts UNIX time(in seconds) to more Human Readable format."""
    return time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(seconds))


def tag_to_json(audio, fields=None):
    from .. import audioinfo

    if isinstance(audio, str):
        try:
            audio = audioinfo.Tag(audio)
        except Exception:
            logging.debug('Invalid File: %s', audio, exc_info=True)
            return

    if audio is None:
        return
    try:
        if fields:
            tags = dict((k, audio[k]) for k in fields if k in audio)
        else:
            fields = []
            tags = audio.tags.copy()
    except AttributeError:
        tags = audio.copy()

    try:
        if not fields or '__image' in fields:
            if audio.images:
                tags['__image'] = list(map(img_to_b64, audio.images))
            elif '__image' in tags:
                tags['__image'] = list(map(img_to_b64, tags['__image']))
    except AttributeError:
        if not fields or '__image' in fields:
            if '__image' in tags:
                tags['__image'] = list(map(img_to_b64, tags['__image']))

    return tags


def to_string(value, errors='strict'):
    """Convert the value to a unicode string.

    If it's a list, the first index is used."""
    if not value:
        return ''
    elif isinstance(value, str):
        return value
    elif isinstance(value, int):
        return str(value)
    else:
        return to_string(value[0])


def usertags(tag):
    """Return dictionary of all editable key, value pairs found in tag."""
    ret = dict((z, v) for z, v in tag.items() if isinstance(z, str) and not z.startswith('__'))
    return ret


def unicode_list(value):
    """Modifies the passed value to a unicode list.

    >>>unicode_list("value")
    ['value']
    >>>unicode_list(['value1', 'value2']
    ['value1', 'value2']
    """
    if not value:
        return []
    if isinstance(value, str):
        return [str(value)]
    elif isinstance(value, int):
        return [str(value)]
    else:
        return [to_string(v, 'replace') for v in value if v]


# The language and description ID3 keeps in front of lyrics ("eng||Lyrics",
# "eng|Description|Lyrics"; Mp3tag's syntax too): MP4 and WMA have no place
# for them.
LYRICS_PREFIX = re.compile(r'^[a-z]{3}\|([^|\n]*\|)?')


class FieldNameError(OSError):
    """Raised by save for a field the tag can't store under its name, like a
    non-ASCII one in a VorbisComment, before anything is written. An
    OSError, so the app reports it as it does a file it can't
    write, and puts back the values the file has."""

    def __init__(self, field, tag, filename):
        OSError.__init__(self, None, f"{tag} tags can't store a field named {field}", filename)
        self.field = field
        self.tag = tag


class ReadError(OSError):
    """Raised when a loaded file's covers can't be read back from it, by an
    error that isn't an OSError (a damaged file). An OSError, so the app
    reports it as it does a file it can't read. wrapped is that error."""

    def __init__(self, error, filename):
        OSError.__init__(self, None, f'{type(error).__name__}: {error}', filename)
        self.wrapped = error


class CoverDigest:
    """Stands for the data of a cover left in its file, and equals it, so
    that covers compare without being read. Anything else done with it is
    an error: a cover can't be saved or shown from here."""

    __slots__ = ('digest',)
    __hash__ = None

    def __init__(self, data):
        self.digest = hashlib.sha256(data).digest()

    def __eq__(self, other):
        if isinstance(other, bytes):
            other = CoverDigest(other)
        return self.digest == other.digest if isinstance(other, CoverDigest) else NotImplemented


def cover_digests(images):
    return [{**image, DATA: CoverDigest(image[DATA])} for image in images]


class CaselessDict(dict):
    """Caseless dictionary. Only accepts strings as keys."""

    def __init__(self, other=None):
        self._keys = {}
        dict.__init__(self)
        if other:
            # Doesn't do keyword args
            if isinstance(other, dict):
                for k, v in other.items():
                    self[k] = v
            else:
                for k, v in other:
                    self[k] = v

    def __contains__(self, key):
        return key.lower() in self._keys

    def __deepcopy__(self, memo):
        cls = CaselessDict()
        for key, value in self.items():
            cls[key] = deepcopy(value)
        return cls

    def __delitem__(self, key):
        dict.__delitem__(self, self._keys[key.lower()])
        del self._keys[key.lower()]

    def __getitem__(self, key):
        return dict.__getitem__(self, self._keys[key.lower()])

    def __setitem__(self, key, value):
        low = key.lower()
        dict.__setitem__(self, key, value)
        if self._keys.get(low, key) != key:
            dict.__delitem__(self, self._keys[low])
        self._keys[low] = key

    def get(self, key, def_val=None):
        if key in self:
            return self[key]
        else:
            return def_val

    def update(self, other):
        for k, v in other.items():
            self[k] = v


class MockTag:
    """Use as base for all tag classes."""

    # The covers left in the file (FormatTag.release_covers).
    _digests = None
    # Whether the user was told that the covers can't be read from the file.
    unread_told = False

    def __init__(self, filename=None):
        object.__init__(self)
        self._info = {}
        self.__filepath = ''
        if filename:
            self.link(filename)

    def get_filepath(self):
        return self.__filepath

    def set_filepath(self, val):
        self.__filepath = path_to_string(val)

        # Not hasattr, which would read back covers left in the file.
        if 'mut_obj' in vars(self):
            self.mut_obj.filename = self.__filepath

        return get_filename_tags(to_string(val, 'replace'))

    filepath = property(get_filepath, set_filepath)

    @property
    def ext(self):
        return path.splitext(self.filepath)[1][1:]

    @ext.setter
    def ext(self, val):
        if val:
            val = path_to_string(val)
            self.filepath = f'{path.splitext(self.filepath)[0]}{path.extsep}{val}'
        else:
            self.filepath = path.splitext(self.filepath)[0]

    @property
    def filename(self):
        return path.basename(self.filepath)

    @filename.setter
    def filename(self, val):
        val = path_to_string(val)
        self.filepath = path.join(self.dirpath, val)

    @property
    def dirpath(self):
        return path.dirname(self.filepath)

    @dirpath.setter
    def dirpath(self, val):
        val = path_to_string(val)
        self.filepath = path.join(val, self.filename)

    @property
    def dirname(self):
        return path.basename(self.dirpath)

    @dirname.setter
    def dirname(self, value):
        value = path_to_string(value)
        self.dirpath = path.join(path.dirname(self.dirpath), value)

    @property
    def filename_no_ext(self):
        return path.splitext(path.basename(self.filepath))[0]

    @filename_no_ext.setter
    def filename_no_ext(self, value):
        # The s: anything but text stays an error.
        self.filename = f'{value:s}.{self.ext}'

    @property
    def parent_dir(self):
        return path.basename(path.dirname(self.dirpath))

    @property
    def tags(self):
        return dict(list(self.items()))

    @property
    def usertags(self):
        return usertags(self)

    def __iter__(self):
        return list(self.keys()).__iter__()

    def __len__(self):
        return len(self.usertags)

    def clear(self):
        for key in self.usertags:
            del self[key]

    def get(self, key, default=None):
        return self[key] if key in self else default

    def items(self):
        return [(key, self[key]) for key in self]

    def image_digests(self):
        return self.images

    def read_images(self):
        return self.images

    def load(self, filename, filetype):
        filename = getfilename(filename)
        self.filepath = filename
        audio = filetype(filename)
        tags = getinfo(filename)
        return tags, audio

    def save(self):
        if not path.exists(self.filepath):
            raise OSError(ENOENT, os.strerror(ENOENT), self.filepath)

    def set_attrs(self, attrs, tags=None):
        if tags is None:
            tags = self
        [setattr(self, z, tags[f'__{z}']) for z in attrs if f'__{z}' in tags]

    def stringtags(self):
        return stringtags(self)

    def update(self, dictionary=None):
        if dictionary is None:
            return
        if hasattr(dictionary, 'items'):
            for key, value in dictionary.items():
                self[key] = value
        else:
            for key, value in dictionary:
                self[key] = value

    def values(self):
        return [self[key] for key in self]


class FormatTag(MockTag):
    """Base of the formats' tag classes. The fields are in _tags, under the
    names the file has (see mapping), and the covers in _images.

    A format adds link, save, info and __setitem__, and overrides what it
    does its own way. The table's class (model_tag in tagmodel.py) overrides
    images and the field methods to show previews, so the methods here read
    covers and fields through self, not from _images and _tags, wherever a
    preview counts."""

    IMAGETAGS = IMAGETAGS
    mapping = {}
    revmapping = {}

    def __init__(self, filename=None):
        self._images = []
        self._tags = CaselessDict()

        super().__init__(filename)

    @property
    def filepath(self):
        return self.get_filepath()

    @filepath.setter
    def filepath(self, val):
        self._tags.update(self.set_filepath(val))

    def __getattr__(self, name):
        """Reads back what release_covers left in the file."""
        if name not in ('_images', 'mut_obj') or self._digests is None:
            raise AttributeError(f'{type(self).__name__!r} object has no attribute {name!r}')
        now = self._read_file()
        here = vars(self)
        # What the caller has set since (new covers to save) stays.
        here.setdefault('_images', now._images)
        here.setdefault('mut_obj', now.mut_obj)
        return here[name]

    def _file_class(self):
        return type(self)

    def _read_file(self):
        """The tag the file has now. Raises an OSError if it can't be read."""
        try:
            return self._file_class()(self.filepath)
        except OSError:
            raise
        except mutagen.MutagenError as e:
            if e.args and isinstance(e.args[0], OSError):
                raise e.args[0] from e
            raise ReadError(e, self.filepath) from e
        except Exception as e:
            raise ReadError(e, self.filepath) from e

    def release_covers(self):
        """Leaves the covers in the file, and mutagen's object, which has
        them too: they're read back when something asks for them, and stay
        until the next call. Only for covers the file has: after a load or
        a save."""
        self._digests = cover_digests(self._images)
        if self._digests:
            del self._images
            del self.mut_obj

    def image_digests(self):
        """The covers, to count and compare: those left in the file have a
        CoverDigest for their data."""
        return vars(self).get('_images', self._digests)

    def read_images(self):
        """The covers, for a look at them: those left in the file are read
        and not kept."""
        images = vars(self).get('_images')
        if images is None:
            images = self._read_file()._images
            # Another program may have changed them.
            self._digests = cover_digests(images)
        return images

    def _give_covers(self, copy):
        """Gives a copy of this tag the covers and mutagen's object, or
        leaves them in the file as they are here."""
        images = self.image_digests()
        copy._digests = self._digests
        if images is self._digests:
            del copy._images
        else:
            copy._images = [image.copy() for image in images]
        if 'mut_obj' in vars(self):
            copy.mut_obj = self.mut_obj

    @property
    def images(self):
        return self._images

    @images.setter
    def images(self, images):
        if images:
            self._images = [parse_image(i, self.IMAGETAGS) for i in images]
        else:
            self._images = []
        cover_info(images, self._tags)

    def __contains__(self, key):
        if key == '__image':
            return bool(self.image_digests())

        elif key == '__total':
            try:
                return bool(get_total(self))
            except KeyError, ValueError:
                return False

        if self.revmapping:
            key = self.revmapping.get(key, key)
        return key in self._tags

    @del_deco
    def __delitem__(self, key):
        if key == '__image':
            self.images = []
        elif key.startswith('__'):
            return
        else:
            del self._tags[key]

    @getdeco
    def __getitem__(self, key):
        if key == '__image':
            return self.images
        elif key == '__total':
            return get_total(self)
        return self._tags[key]

    def _file_rows(self):
        """The rows that start the File group of every format's info."""
        return [
            ('Path', self[PATH]),
            ('Size', str_filesize(int(self.size))),
            ('Filename', self[FILENAME]),
            ('Modified', self.modified),
        ]

    def delete(self):
        self.mut_obj.delete()
        for key in self.usertags:
            del self._tags[self.revmapping.get(key, key)]
        self.images = []

    @keys_deco
    def keys(self):
        return list(self._tags.keys())

    def update_tag_list(self):
        """Sets __tag: the tag puddletag reads, then the others in the file."""
        # Imported here: tag_versions imports the modules that import this one.
        from . import tag_versions

        own = self._tags['__tag_read']
        others = [tag for tag in tag_versions.tags_in_file(self.filepath) if tag != own]
        self._tags['__tag'] = ', '.join([own, *others])
