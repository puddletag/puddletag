from copy import deepcopy

from mutagen.apev2 import APEv2File, APEValue, BINARY, TEXT
from mutagen.monkeysaudio import MonkeysAudio, MonkeysAudioHeaderError
from mutagen.musepack import Musepack, MusepackHeaderError
from mutagen.wavpack import WavPack, WavPackHeaderError

from . import util
from .util import (CaselessDict, FieldNameError, FILENAME, MockTag, PATH,
                   cover_info, del_deco, fn_hash, get_mime, get_total,
                   getdeco, info_to_dict, isempty, keys_deco, parse_image, set_total,
                   setdeco, str_filesize, unicode_list, usertags)

ATTRIBUTES = ['length', 'accessed', 'size', 'created',
              'modified', 'filetype']

# The key each picture type (ID3's numbering) is saved under: Mp3tag's
# "Cover Art (type)" names, written since its 3.10a
# (https://community.mp3tag.de/t/54604), and lofty's for the two types
# Mp3tag has none for. Binary items under other keys, like foobar2000's
# Artist Picture, aren't shown, and a save keeps them.
COVER_TYPES = {0: 'Cover Art (Other)', 1: 'Cover Art (Png Icon)', 2: 'Cover Art (Icon)', 3: 'Cover Art (Front)',
               4: 'Cover Art (Back)', 5: 'Cover Art (Leaflet)', 6: 'Cover Art (Media)',
               7: 'Cover Art (Lead Artist)', 8: 'Cover Art (Artist)', 9: 'Cover Art (Conductor)',
               10: 'Cover Art (Band)', 11: 'Cover Art (Composer)', 12: 'Cover Art (Lyricist)',
               13: 'Cover Art (Recording Location)', 14: 'Cover Art (During Recording)',
               15: 'Cover Art (During Performance)', 16: 'Cover Art (Video Capture)', 17: 'Cover Art (Fish)',
               18: 'Cover Art (Illustration)', 19: 'Cover Art (Band Logotype)',
               20: 'Cover Art (Publisher Logotype)'}
COVER_KEYS = {key.lower(): kind for kind, key in COVER_TYPES.items()}

# APEv2 keys shown under the names every other format uses.
FIELDS = {'album artist': 'albumartist', 'disc': 'discnumber'}
# The keys those are saved under: the one the file has, else the first
# (foobar2000's and Winamp's; Mp3tag writes AlbumArtist).
KEYS = {'albumartist': ('album artist', 'albumartist'), 'discnumber': ('disc', 'discnumber')}
# The APEv2 spec's keys (Hydrogenaudio's "APE key") that aren't written with
# each word capitalised.
SPEC_KEYS = {'debut album': 'Debut album', 'ean/upc': 'EAN/UPC', 'isbn': 'ISBN', 'isrc': 'ISRC', 'lc': 'LC'}


def valid_key(key):
    """The APEv2 spec's keys: 2 to 255 characters from space to ~, but not
    ID3, TAG, OggS or MP+."""
    return 2 <= len(key) <= 255 and all(' ' <= c <= '~' for c in key) and key not in ('ID3', 'MP+', 'OggS', 'TAG')


def new_key(field):
    """How a key the file doesn't have yet is written: as the APEv2 spec
    writes its keys, each word capitalised (Title, Record Date)."""
    return SPEC_KEYS.get(field.lower(), ' '.join(word[:1].upper() + word[1:] for word in field.split(' ')))


class DefaultHeaderError(RuntimeError): pass


def bin_to_pic(value, covertype=3):
    ret = {}
    # A cover saved without a description has the image first: no description
    # when it starts as a JPEG or PNG does, or has no zero byte (as TagLib).
    start = -1 if value[:1] in (b'\xff', b'\x89') else value.find(b'\x00')
    description, data = (value[:start], value[start + 1:]) if start >= 0 else (b'', value)
    ret[util.DESCRIPTION] = description.decode('utf8', 'replace')

    ret[util.DATA] = data

    ret[util.MIMETYPE] = get_mime(ret[util.DATA])
    ret[util.IMAGETYPE] = covertype

    return ret


def pic_to_bin(pic):
    desc = pic[util.DESCRIPTION].encode('utf8')
    data = pic[util.DATA]
    covertype = pic[util.IMAGETYPE]

    key = COVER_TYPES.get(covertype, COVER_TYPES[0])

    if data:
        return {key: APEValue(b''.join((desc, b'\x00', data)), BINARY)}
    return {}


def get_class(mutagen_file, filetype, attrib_fields, header_error=None):
    class APEv2Base(MockTag):
        """Tag class for APEv2 files.

        Tags are used as in ogg.py"""
        IMAGETAGS = (util.MIMETYPE, util.DESCRIPTION, util.DATA, util.IMAGETYPE)
        mapping = {}
        revmapping = {}
        apev2 = True

        def __init__(self, filename=None):
            self.__images = []
            self.__tags = CaselessDict()

            MockTag.__init__(self, filename)

        @property
        def filepath(self):
            return MockTag.get_filepath(self)

        @filepath.setter
        def filepath(self, val):
            self.__tags.update(MockTag.set_filepath(self, val))

        @property
        def images(self):
            return self.__images

        @images.setter
        def images(self, images):
            if images:
                self.__images = [parse_image(i, self.IMAGETAGS) for i in images]
            else:
                self.__images = []
            cover_info(images, self.__tags)

        def __contains__(self, key):
            if key == '__image':
                return bool(self.images)

            elif key == '__total':
                try:
                    return bool(get_total(self))
                except (KeyError, ValueError):
                    return False

            if self.revmapping:
                key = self.revmapping.get(key, key)
            return key in self.__tags

        def __deepcopy__(self, memo):
            cls = type(self)()
            cls.mapping = self.mapping
            cls.revmapping = self.revmapping
            cls.set_fundamentals(deepcopy(self.__tags),
                                 self.mut_obj, self.images)
            cls.set_attrs(attrib_fields, cls.__tags)
            cls.filetype = self.filetype
            cls.filepath = self.filepath
            return cls

        @del_deco
        def __delitem__(self, key):
            if key == '__image':
                self.images = []
            elif key.startswith('__'):
                return
            else:
                del (self.__tags[key])

        @getdeco
        def __getitem__(self, key):
            if key == '__image':
                return self.images
            elif key == '__total':
                return get_total(self)
            return self.__tags[key]

        @setdeco
        def __setitem__(self, key, value):
            key = FIELDS.get(key.lower(), key)  # the old names still write these

            if key == '__image':
                self.images = value
                return

            if key.startswith('__'):
                if key == '__total':
                    set_total(self, value)
                elif key in fn_hash:
                    setattr(self, fn_hash[key], value)
                return
            elif isempty(value):
                if key in self:
                    del (self[key])
            else:
                value = unicode_list(value)
                if isempty(value): return
                self.__tags[key] = value

        def delete(self):
            self.mut_obj.delete()
            for key in self.usertags:
                del (self.__tags[self.revmapping.get(key, key)])
            self.images = []

        @property
        def info(self):
            info = self.mut_obj.info
            fileinfo = [('Path', self[PATH]),
                        ('Size', str_filesize(int(self.size))),
                        ('Filename', self[FILENAME]),
                        ('Modified', self.modified)]
            apeinfo = [('Length', self.length)]
            attr = [
                ('Channels', 'channels'),
                ('Version', 'version')]
            for k, v in attr:
                try:
                    apeinfo.append([k, str(getattr(info, v))])
                except AttributeError:
                    continue
            return [('File', fileinfo), ("%s Info" % self.filetype, apeinfo)]

        @keys_deco
        def keys(self):
            return list(self.__tags.keys())

        def link(self, filename):
            """Links the audio, filename
            returns self if successful, None otherwise."""
            no_header = DefaultHeaderError if header_error is None \
                else header_error

            self.__images = []
            try:
                tags, audio = self.load(filename, mutagen_file)
            except no_header:  # Try loading just APEv2
                tags, audio = self.load(filename, APEv2File)

            images = []
            for key in audio:
                try:
                    if audio[key].kind == BINARY and key.lower() in COVER_KEYS:
                        images.append(
                            bin_to_pic(audio[key].value, COVER_KEYS[key.lower()]))
                    else:
                        self.__tags[FIELDS.get(key.lower(), key.lower())] = audio.tags[key][:]
                except TypeError:
                    pass

            self.images = images
            self.__tags.update(info_to_dict(audio.info))
            self.__tags.update(tags)
            self.__tags['__tag_read'] = 'APEv2'
            self.set_attrs(attrib_fields)
            self.filetype = filetype
            self.__tags['__filetype'] = filetype
            self.update_tag_list()
            self.mut_obj = audio
            return self

        def save(self):
            if self.mut_obj.tags is None:
                self.mut_obj.add_tags()
            if self.filepath != self.mut_obj.filename:
                self.mut_obj.filename = self.filepath
            audio = self.mut_obj

            # Each key as the file has it, as players may not ignore case (#419).
            case = dict((key.lower(), key) for key in audio)
            newtag = {}
            if self.images:
                # Of several pictures of one type, the first is saved.
                for image in self.images:
                    for key, value in pic_to_bin(image).items():
                        newtag.setdefault(case.get(key.lower(), key), value)
            for field, value in usertags(self.__tags).items():
                if field.lower() in KEYS:
                    field = next((key for key in KEYS[field.lower()] if key in audio), KEYS[field.lower()][0])
                key = case.get(field.lower(), new_key(field))
                if not valid_key(key):
                    raise FieldNameError(field, 'APEv2', self.filepath)
                newtag[key] = value
            saved = set(key.lower() for key in newtag)
            # Binary items under other keys (foobar2000's Artist Picture and
            # Cover Art (Disc)) don't show, so are kept.
            toremove = [z for z in audio if z.lower() not in saved
                        and (audio[z].kind == TEXT or (audio[z].kind == BINARY and z.lower() in COVER_KEYS))]
            for z in toremove:
                del (audio[z])
            audio.tags.update(newtag)
            audio.save()

        def set_fundamentals(self, tags, mut_obj, images=None):
            self.__tags = tags
            self.mut_obj = mut_obj
            if images:
                self.images = images
            self._originaltags = list(tags.keys())

        def update_tag_list(self):
            from . import tag_versions
            l = tag_versions.tags_in_file(self.filepath,
                                          [tag_versions.ID3_V1, tag_versions.ID3_V2])
            if l:
                self.__tags['__tag'] = 'APEv2, ' + ', '.join(l)
            else:
                self.__tags['__tag'] = 'APEv2'

    return APEv2Base


mp_base = get_class(Musepack, 'Musepack',
                    ATTRIBUTES + ['frequency', 'bitrate', 'version', 'channels'],
                    MusepackHeaderError)


class MusePackTag(mp_base):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [('Path', self[PATH]),
                    ('Size', str_filesize(int(self.size))),
                    ('Filename', self[FILENAME]),
                    ('Modified', self.modified)]
        mpinfo = [('Bitrate', self.bitrate),
                  ('Frequency', self.frequency),
                  ('Channels', str(info.channels)),
                  ('Length', self.length),
                  ('Stream Version', str(info.version))]
        return [('File', fileinfo), ("Musepack Info", mpinfo)]


ma_base = get_class(MonkeysAudio, "Monkey's Audio",
                    ATTRIBUTES + ['bitrate', 'frequency', 'version', 'channels'],
                    MonkeysAudioHeaderError)


class MonkeysAudioTag(ma_base):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [('Path', self[PATH]),
                    ('Size', str_filesize(int(self.size))),
                    ('Filename', self[FILENAME]),
                    ('Modified', self.modified)]
        mainfo = [('Bitrate', 'Lossless')]
        for name, value in [('Frequency', lambda: self.frequency),
                            ('Channels', lambda: str(info.channels)),
                            ('Length', lambda: self.length),
                            ('Stream Version', lambda: str(info.version))]:
            try:
                mainfo.append((name, value()))
            except AttributeError:
                pass
        return [('File', fileinfo), ("Monkey's Audio", mainfo)]


wv_base = get_class(WavPack, 'WavPack',
                    ATTRIBUTES + ['frequency', 'bitrate'], WavPackHeaderError)


class WavPackTag(wv_base):
    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [('Path', self[PATH]),
                    ('Size', str_filesize(int(self.size))),
                    ('Filename', self[FILENAME]),
                    ('Modified', self.modified)]
        wpinfo = [('Frequency', self.frequency),
                  ('Channels', str(info.channels)),
                  ('Length', self.length),
                  ('Bitrate', 'Lossless')]
        return [('File', fileinfo), ("WavPack Info", wpinfo)]


Tag = get_class(APEv2File, 'APEv2', ATTRIBUTES)

filetypes = [
    (APEv2File, Tag, 'APEv2'),
    (MonkeysAudio, MonkeysAudioTag, 'APEv2',
     ['ape', 'apl']),
    (WavPack, WavPackTag, 'APEv2', 'wv'),
    (Musepack, MusePackTag, 'APEv2', 'mpc')]
