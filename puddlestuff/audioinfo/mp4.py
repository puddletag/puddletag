from copy import deepcopy

from mutagen.mp4 import MP4, AtomDataType, MP4Cover

from . import util
from .util import (
    FILENAME,
    LYRICS_PREFIX,
    PATH,
    CaselessDict,
    FieldNameError,
    fn_hash,
    get_mime,
    getdeco,
    info_to_dict,
    isempty,
    setdeco,
    str_filesize,
    usertags,
)

ATTRIBUTES = ('frequency', 'bitrate', 'length', 'accessed', 'size', 'created', 'modified', 'bitspersample', 'channels')

# mp4 tags, like id3 can only have a fixed number of tags. The ones on the left
# with the corresponding tag as recognized by puddletag on the right...

TAGS = {
    '\xa9nam': 'title',
    '\xa9alb': 'album',
    '\xa9ART': 'artist',
    'aART': 'albumartist',
    '\xa9wrt': 'composer',
    '\xa9day': 'year',
    '\xa9cmt': 'comment',
    'desc': 'description',
    'purd': 'purchasedate',
    '\xa9grp': 'grouping',
    '\xa9gen': 'genre',
    '\xa9lyr': 'unsyncedlyrics',
    'purl': 'podcasturl',
    'egid': 'podcastepisodeguid',
    'catg': 'podcastcategory',
    'keyw': 'podcastkeywords',
    'ldes': 'podcastdesc',
    '\xa9too': 'encodedby',
    'cprt': 'copyright',
    'soal': 'albumsortorder',
    'soaa': 'albumartistsortorder',
    'soar': 'performersortorder',
    'sonm': 'titlesortorder',
    'soco': 'itunescomposersortorder',
    'sosn': 'showsortorder',
    'tvsh': 'showname',
    'cpil': 'itunescompilationflag',
    'pgap': 'partofgaplessalbum',
    'pcst': 'podcast',
    'tmpo': 'bpm',
    'akID': 'itunesaccounttype',
    'apID': 'itunesaccount',
    'atID': 'itunesartistid',
    'cmID': 'itunescomposerid',
    'cnID': 'itunescatalogid',
    'geID': 'itunesgenreid',
    'plID': 'itunesalbumid',
    'prID': 'itunesproductid',
    'sfID': 'itunesstorecountry',
    'rtng': 'itunesadvisory',
    'stik': 'itunesmediatype',
    'xid ': 'itunesxid',
    '\xa9pub': 'itunespublisher',
}

# Fields a freeform atom can't take the name of: the mapped atoms show there.
MAPPED = {*TAGS.values(), 'discnumber', 'totaldiscs', 'totaltracks', 'track'}

# The data types of a freeform atom that holds text.
TEXT_FORMATS = (AtomDataType.IMPLICIT, AtomDataType.UTF8)

REVTAGS = dict([reversed(z) for z in TAGS.items()])

# Because these values are storted in different ways, text for album, tuple
# for tracks, I created to a bunch of functions, to handle the reading
# and writing of these.

# Functions are in get and set pairs.
# get functions take a value mutagen expects it and returns it in puddletag's format.
# set functions do the opposite.

encode = lambda x: [z.encode('utf8') for z in x]


# Flags read 1 or 0, as Picard and Mp3tag show them and ID3 keeps TCMP; Yes,
# which they read before, still turns one on.
def getbool(value):
    if value:
        return ['1']
    else:
        return ['0']


def setbool(value):
    if isinstance(value, list):  # as written from the table: ['0']
        value = value[0] if value else ''
    if isinstance(value, bool):  # as mutagen reads it
        return value
    return str(value).strip().lower() in ('1', 'yes')


def settext(text):
    if isinstance(text, str):
        return [str(text)]
    else:
        return [str(z) for z in text]


def gettext(value):
    return value


# The number fields whose total MP4 keeps in the same atom.
TOTALS = {'discnumber': 'totaldiscs', 'track': 'totaltracks'}

# MP4's names for fields before they matched the other formats'; writing
# them still sets these.
OLD_NAMES = {
    'artistsortorder': 'performersortorder',
    'composersortorder': 'itunescomposersortorder',
    'disc': 'discnumber',
    'lyrics': 'unsyncedlyrics',
    'partofcompilation': 'itunescompilationflag',
}


def getint(value):
    return [str(z) for z in value]


def setint(value):
    if isinstance(value, (int, str)):
        return [int(value)]
    temp = []
    for z in value:
        try:
            temp.append(int(z))
        except ValueError:
            continue
    return temp


FUNCS = {
    'title': (gettext, settext),
    'album': (gettext, settext),
    'artist': (gettext, settext),
    'albumartist': (gettext, settext),
    'composer': (gettext, settext),
    'year': (gettext, settext),
    'comment': (gettext, settext),
    'description': (gettext, settext),
    'purchasedate': (gettext, settext),
    'grouping': (gettext, settext),
    'genre': (gettext, settext),
    'unsyncedlyrics': (gettext, settext),
    'podcasturl': (gettext, settext),
    'podcastepisodeguid': (gettext, settext),
    'podcastcategory': (gettext, settext),
    'podcastkeywords': (gettext, settext),
    'podcastdesc': (gettext, settext),
    'encodedby': (gettext, settext),
    'copyright': (gettext, settext),
    'albumsortorder': (gettext, settext),
    'albumartistsortorder': (gettext, settext),
    'performersortorder': (gettext, settext),
    'titlesortorder': (gettext, settext),
    'itunescomposersortorder': (gettext, settext),
    'showsortorder': (gettext, settext),
    'showname': (gettext, settext),
    'itunescompilationflag': (getbool, setbool),
    'partofgaplessalbum': (getbool, setbool),
    'podcast': (getbool, setbool),
    'track': (getint, setint),
    'discnumber': (getint, setint),
    'totaltracks': (getint, setint),
    'totaldiscs': (getint, setint),
    'bpm': (getint, setint),
    'itunesaccounttype': (getint, setint),
    'itunesaccount': (gettext, settext),
    'itunesartistid': (getint, setint),
    'itunescomposerid': (getint, setint),
    'itunescatalogid': (getint, setint),
    'itunesgenreid': (getint, setint),
    'itunesalbumid': (getint, setint),
    'itunesproductid': (gettext, settext),
    'itunesstorecountry': (getint, setint),
    'itunesadvisory': (getint, setint),
    'itunesmediatype': (getint, setint),
    'itunesxid': (gettext, settext),
    'itunespublisher': (gettext, settext),
}


MIME_FORMATS = {
    'image/bmp': AtomDataType.BMP,
    'image/gif': AtomDataType.GIF,
    'image/jpeg': MP4Cover.FORMAT_JPEG,
    'image/png': MP4Cover.FORMAT_PNG,
}
FORMAT_MIMES = {format: mime for mime, format in MIME_FORMATS.items()}


def bin_to_pic(cover):
    format = cover.imageformat
    # mutagen reads any type but PNG as JPEG, so GIF and BMP are told by their data.
    mime = get_mime(cover)
    if mime not in MIME_FORMATS or format == MP4Cover.FORMAT_PNG:
        mime = FORMAT_MIMES.get(format, 'image/jpeg')
    return {'data': cover, 'mime': mime}


def pic_to_bin(image):
    data = image[util.DATA]
    format = MIME_FORMATS.get(get_mime(data))
    if format is None:
        return
    return MP4Cover(data, format)


class Tag(util.FormatTag):
    """Class for AAC tags."""

    IMAGETAGS = (util.MIMETYPE, util.DATA)

    def __init__(self, filename=None):
        self.__errors = set()

        super().__init__(filename)

    def __contains__(self, key):
        if key == '__total':  # a field of its own here
            return 'totaltracks' in self._tags
        return super().__contains__(key)

    def __deepcopy__(self, memo=None):
        cls = Tag()
        cls.mapping = self.mapping
        cls.revmapping = self.revmapping
        cls.set_fundamentals(
            deepcopy(self._tags),
            deepcopy(self.images),
            self.mut_obj,
            deepcopy(self.__freeform),
            deepcopy(self.__errors),
        )
        cls.set_attrs(ATTRIBUTES, cls._tags)
        cls.filetype = self.filetype
        cls.filepath = self.filepath
        return cls

    @getdeco
    def __getitem__(self, key):
        if key.startswith('__'):
            if key == '__image':
                return self.images
            elif key == '__total':
                return util.to_string(FUNCS['totaltracks'][0](self._tags['totaltracks']))
            else:
                return self._tags[key]

        try:
            return FUNCS[key][0](self._tags[key])
        except KeyError:
            return gettext(self._tags[key])

    @setdeco
    def __setitem__(self, key, value):
        key = OLD_NAMES.get(key, key)
        if key == '__total' and 'track' in self._tags:
            key = 'totaltracks'
        if key == 'unsyncedlyrics':
            value = [LYRICS_PREFIX.sub('', text) for text in settext(value)]
        if isinstance(key, int):
            self._tags[key] = value
            return
        elif key.startswith('__'):
            if key == '__image':
                self.images = value
            if key in fn_hash:
                setattr(self, fn_hash[key], value)
            return
        elif isempty(value):
            if key in self:
                del self[key]
            return
        elif key in TOTALS and '/' in ''.join([value] if isinstance(value, str) else value):
            # A number with its total, as ID3 keeps them: "3/12" sets both.
            numbers, totals = [], []
            for number, _, total in (v.partition('/') for v in ([value] if isinstance(value, str) else value)):
                try:
                    numbers.append(int(number))
                    totals.append(int(total))
                except ValueError:
                    continue
            if numbers:
                self._tags[key] = numbers
                if totals:
                    self._tags[TOTALS[key]] = totals
        else:
            try:
                new_val = FUNCS[key][1](value)
                if new_val != []:
                    self._tags[key] = new_val
            except KeyError:
                # User defined tags.
                self.__freeform[key] = f'----:com.apple.iTunes:{key}'
                self._tags[key] = settext(value)
            except ValueError:
                pass

    @property
    def info(self):
        info = self.mut_obj.info
        fileinfo = [
            ('Path', self[PATH]),
            ('Size', str_filesize(int(self.size))),
            ('Filename', self[FILENAME]),
            ('Modified', self.modified),
        ]

        mp4info = [
            ('Bitrate', self.bitrate),
            ('Frequency', self.frequency),
            ('Channels', str(info.channels)),
            ('Length', self.length),
            ('Bits per sample', str(info.bits_per_sample)),
        ]

        return [('File', fileinfo), ('MP4 Info', mp4info)]

    def link(self, filename):
        """Links the audio, filename
        returns self if successful, None otherwise."""

        tags, audio = self.load(filename, MP4)
        self.images = []

        revmap, mapping = self.revmapping, self.mapping
        self.revmapping, self.mapping = {}, {}

        self.__freeform = CaselessDict()  # Keys are tags as required by mutagen i.e. The '----'
        # frames. Values are the tag as represented by puddletag.

        if audio.tags:  # Not empty
            keys = list(audio.keys())
            try:
                self.images = list(map(bin_to_pic, audio['covr']))
                keys.remove('covr')
            except KeyError:
                self.images = []

            convert = lambda k, v: FUNCS[k][1](v)

            # I want 'trkn', to split into track and totaltracks, like Mp3tag.
            if 'trkn' in keys:
                tags['track'] = convert('track', [z[0] for z in audio['trkn'] if z[0]])
                tags['totaltracks'] = convert('totaltracks', [z[1] for z in audio['trkn'] if z[1]])
                keys.remove('trkn')

            # Same as above
            if 'disk' in keys:
                tags['discnumber'] = convert('discnumber', [z[0] for z in audio['disk'] if z[0]])
                tags['totaldiscs'] = convert('totaldiscs', [z[1] for z in audio['disk'] if z[1]])
                keys.remove('disk')

            for key in keys:
                if key in TAGS:
                    tags[TAGS[key]] = convert(TAGS[key], audio[key])
                else:
                    field = key[key.find(':', key.find(':') + 1) + 1 :]

                    if any(getattr(v, 'dataformat', AtomDataType.UTF8) not in TEXT_FORMATS for v in audio[key]):
                        self.__errors.add(key)  # a number or image: kept as it is, not shown
                        continue
                    try:
                        field_value = []
                        for v in audio[key]:
                            if isinstance(v, bytes):
                                field_value.append(str(v, 'utf8'))
                            elif isinstance(v, str):
                                field_value.append(v)
                            else:
                                field_value.append(str(v))
                    except UnicodeDecodeError:
                        self.__errors.add(key)  # not text: kept as it is, not shown
                        continue
                    if field.lower() in MAPPED:
                        self.__errors.add(key)  # the mapped atom shows; this one is kept
                        continue
                    if field in self.__freeform:
                        # Of atoms sharing a name the same one always shows,
                        # whatever order a save leaves them in; the rest are
                        # kept untouched.
                        old = self.__freeform[field]
                        winner = min(old, key, key=lambda k: (not k.startswith('----:com.apple.iTunes:'), k))
                        self.__errors.add(old if winner == key else key)
                        if winner != key:
                            continue
                        tags.pop(old[old.find(':', old.find(':') + 1) + 1 :], None)
                    self.__freeform[field] = key
                    tags[field] = field_value

        for k, v in list(tags.items()):
            if not v and v is not False:  # a flag that's off reads No
                del tags[k]

        self._tags.update(info_to_dict(audio.info))
        self._tags.update(tags)
        self.revmapping, self.mapping = revmap, mapping
        self._tags['__tag_read'] = 'MP4'
        self.filetype = 'MP4'
        self._tags['__filetype'] = self.filetype
        self.set_attrs(ATTRIBUTES, self._tags)
        self.update_tag_list()
        self.mut_obj = audio

    def save(self):
        if self.mut_obj.tags is None:
            self.mut_obj.add_tags()
        if self.filepath != self.mut_obj.filename:
            self.mut_obj.filename = self.filepath
        audio = self.mut_obj

        newtag = {}
        tuples = (('track', ['trkn', 'totaltracks']), ('discnumber', ['disk', 'totaldiscs']))
        tags = self._tags
        for tag, values in tuples:
            if tag in tags:
                denom = tags[tag]
                # zip stops at the shorter list: a number without a total gets 0.
                total = tags.get(values[1], []) + [0] * len(denom)
                newtag[values[0]] = [(int(t), int(total)) for t, total in zip(denom, total)]
            elif values[1] in tags:
                total = tags[values[1]]
                newtag[values[0]] = [(0, int(z)) for z in total]

        tags = usertags(self._tags)
        tags = [(z, tags[z]) for z in tags if z not in ['track', 'totaltracks', 'discnumber', 'totaldiscs']]

        for tag, value in tags:
            try:
                newtag[REVTAGS[tag]] = value
            except KeyError:
                atom = self.__freeform[tag]
                try:
                    atom.encode('latin-1')  # how mutagen writes atom names
                except UnicodeEncodeError:
                    raise FieldNameError(tag, 'MP4', self.filepath) from None
                # Only freeform '----:' atoms accept bytes payloads, and the
                # atoms mutagen keeps as numbers (e.g. tvsn, hdvd) only whole
                # numbers. Other atoms (e.g. unmapped 4-char text atoms like
                # '\xa9wrk') must be written as strings, otherwise mutagen's
                # text-atom renderer raises TypeError ('%r not str').
                if atom.startswith('----'):
                    newtag[atom] = encode(self._tags[tag])
                elif atom in audio and all(isinstance(v, int) for v in audio[atom]):
                    newtag[atom] = setint(self._tags[tag])
                else:
                    newtag[atom] = list(self._tags[tag])

        if self.images:
            newtag['covr'] = [_f for _f in map(pic_to_bin, self.images) if _f]

        toremove = [z for z in audio.keys() if z not in newtag and z not in self.__errors]
        for key in toremove:
            del audio[key]
        audio.update(newtag)
        audio.save()

    def set_fundamentals(self, tags, images, mut_obj, freeform=None, errors=None):
        self.__freeform = CaselessDict() if freeform is None else freeform
        self.__errors = {} if errors is None else errors
        self._tags = tags
        self.mut_obj = mut_obj
        self.images = images


filetype = (MP4, Tag, 'MP4', ['m4a', 'mp4', 'm4v'])
