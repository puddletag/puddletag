from copy import deepcopy

import mutagen

from .constants import (  # noqa: F401  used as audioinfo.DATA etc., by plugins too
    DATA,
    DEFAULT_COVER,
    DESCRIPTION,
    DIRNAME,
    DIRPATH,
    DUAL_CHANNEL,
    EXTENSION,
    FIELDS,
    FILENAME,
    FILENAME_NO_EXT,
    FILETAGS,
    GENRES,
    IMAGE_FIELD,
    IMAGE_MIMETYPE,
    IMAGE_SIZE,
    IMAGE_TYPE_FIELD,
    IMAGETAGS,
    IMAGETYPE,
    IMAGETYPES,
    INFOTAGS,
    JOINT_STEREO,
    MIMETYPE,
    MODES,
    MONO,
    NUM_IMAGES,
    PARENT_DIR,
    PATH,
    READONLY,
    STEREO,
)
from .util import (  # noqa: F401  used as audioinfo.usertags etc., by plugins too
    FS_ENC,
    LYRICS_PREFIX,
    CaselessDict,
    FieldNameError,
    MockTag,
    app_name,
    b64_to_img,
    commonimages,
    commontags,
    cover_info,
    decode_fn,
    del_deco,
    encode_fn,
    fn_hash,
    get_filename_tags,
    get_image_dimensions,
    get_mime,
    get_total,
    getdeco,
    getfilename,
    getinfo,
    img_to_b64,
    info_to_dict,
    isempty,
    keys_deco,
    lngfrequency,
    lnglength,
    lngtime,
    parse_image,
    path_to_string,
    set_total,
    setdeco,
    setmodtime,
    splitext,
    str_filesize,
    strbitrate,
    strfrequency,
    stringtags,
    strlength,
    strtime,
    tag_to_json,
    to_string,
    unicode_list,
    usertags,
)

AbstractTag = MockTag

# How the files start that macOS keeps beside others on a disk that isn't
# its own (._song.m4a, RFC 1740): no music, whatever their extension.
APPLE_DOUBLE = b'\x00\x05\x16\x07'

extensions = {}
options = []

mapping = {}
revmapping = {}


def loadmapping(filepath, default=None):
    # Imported here: puddleobjects imports this package.
    from ..puddleobjects import read_settings_lines

    lines = read_settings_lines(filepath)
    if lines is None:
        return default or {}
    mappings = {}
    for l in lines:
        tags = [z.strip() for z in l.split(',')]
        if len(tags) == 3:  # Tag, Source, Target
            try:
                mappings[tags[0]].update({tags[1]: tags[2]})
            except KeyError:
                mappings[tags[0]] = {tags[1]: tags[2]}
    return mappings


def register_tag(mut_obj, tag, tag_name, tag_exts=None):
    if isinstance(tag_exts, str):
        extensions[tag_exts] = [mut_obj, tag, tag_name]
    elif tag_exts is not None:
        for e in tag_exts:
            extensions[e] = [mut_obj, tag, tag_name]

    options.append([mut_obj, tag, tag_name])


def setmapping(m):
    global revmapping
    global mapping

    mapping = m
    for z in mapping:
        revmapping[z] = CaselessDict([(value, key) for key, value in mapping[z].items()])
    common = mapping.get('global', {})
    for kind in extensions.values():
        own = {**mapping.get(kind[2], {}), **common}
        kind[1].mapping = own
        kind[1].revmapping = CaselessDict([(value, key) for key, value in own.items()])


def Tag(filename):
    """Class that operates on audio tags.
    Currently supports ogg, mp3, mp4, apev2 and flac files

    It can be used in two ways.

    >>>tag = audioinfo.Tag(filename)
    Gets the tags in the audio, filename
    as a dictionary in format {tag: value} in Tag._tags.

    On the other hand, if you have already created
    a tag object. Use link like so:

    >>>tag = audioinfo.Tag()
    >>>tag.link(filename)
    {'artist': "Artist", "track":"12", title:"Title", '__length':"5:14"}

    File info tags like length start with '__'.
    Images can be accessed by either the '__image' tag or via Tag.images. Note
    that images aren't included when iterating through Tag.

    Use save to save tags.

    There are caveats associated with each module, so check out their docstrings
    for more info."""

    return open_tag(filename)


def open_tag(filename, tag_class=lambda kind: kind[1]):
    """The tag of filename, read with the class its extension is registered
    with, or else with the one whose kind fits its content best. If none
    fits, raises the error of its extension's class, or returns None when
    the extension isn't registered or the file is a macOS companion file
    (._song.m4a). tag_class picks the class from a registered kind,
    [mutagen class, tag class, name]."""
    ext = splitext(filename)
    failure = None
    if ext in extensions:
        try:
            return tag_class(extensions[ext])(filename)
        except mutagen.MutagenError as error:
            # Not the kind its extension says, like an Opus stream in an
            # .ogg file: let the content decide.
            failure = error

    with open(filename, 'rb') as fileobj:
        header = fileobj.read(128)
        if header.startswith(APPLE_DOUBLE):
            return None
        results = [Kind[0].score(filename, fileobj, header) for Kind in options]
    results = list(zip(results, options))
    results.sort(key=lambda v: v[0])
    score, Kind = results[-1]
    if score > 0:
        return tag_class(Kind)(filename)
    elif failure is not None:
        raise failure
    else:
        return None


from . import apev2, id3, mp4, vorbis, wma

tag_modules = (id3, vorbis, apev2, mp4, wma)

for m in tag_modules:
    if hasattr(m, 'filetype'):
        register_tag(*m.filetype)
    if hasattr(m, 'filetypes'):
        list(map(lambda x: register_tag(*x), m.filetypes))

# The fields puddletag shows under another name, by tag type: the name in
# the file, then puddletag's. A saved mappings file (Preferences, Mappings)
# replaces it. APEv2's disc and album artist are renamed by its tag class
# (apev2.FIELDS), so they hold whatever the mapping.
DEFAULT_MAPPING = {
    'APEv2': {
        'musicbrainz_albumid': 'mbrainz_album_id',
        'musicbrainz_artistid': 'mbrainz_artist_id',
        'musicbrainz_trackid': 'mbrainz_track_id',
    },
    'ID3': {
        'MusicBrainz Album Id': 'mbrainz_album_id',
        'MusicBrainz Artist Id': 'mbrainz_artist_id',
        'ufid:http://musicbrainz.org': 'mbrainz_track_id',
    },
    'MP4': {
        'MusicBrainz Album Id': 'mbrainz_album_id',
        'MusicBrainz Artist Id': 'mbrainz_artist_id',
        'MusicBrainz Track Id': 'mbrainz_track_id',
    },
    'VorbisComment': {
        'date': 'year',
        'musicbrainz_albumid': 'mbrainz_album_id',
        'musicbrainz_artistid': 'mbrainz_artist_id',
        'musicbrainz_trackid': 'mbrainz_track_id',
        'tracknumber': 'track',
    },
}

setmapping(deepcopy(DEFAULT_MAPPING))

_Tag = Tag
model_tag = lambda x: x
