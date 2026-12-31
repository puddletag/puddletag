"""Cover art in every format: saved with the two calls an edit in the main
table ends in (update, then save) and read back with mutagen, and read from
covers another program wrote. Synthetic files and images.

tags.txt, "Cover Art": "For ID3 tag cover art, writing multiple pictures
per file is supported, but a different description is required for each.
MP4 tags also support multiple pictures per file, but not setting
descriptions. APEv2 tags can store one picture of each cover type, under the
keys Mp3tag uses: Cover Art (Front), Cover Art (Back), Cover Art (Artist)
and so on. Of several pictures with the same type, the first is saved.
Pictures under other keys, like foobar2000's Artist Picture, aren't shown,
and saving keeps them. VorbisComment tags support multiple pictures per file
with no limit on the descriptions or cover types." The docs leave out WMA, whose
WM/Picture attribute holds a picture type, MIME type and description for
each picture (Picard's formats/asf.py, pack_image).

A cover is its data, MIME type, description and picture type (ID3's
numbering: 3 is Cover (Front), 4 Cover (Back), 8 Artist). An MP4 cover
holds only the image and its format, JPEG or PNG; an APEv2 one is the
description, a zero byte and the image, under a key naming its type, and
puddletag tells its MIME type from the image.

The functions that handle cover art, as function.txt describes them: Load
artwork, Export artwork to file, and Remove Fields and Remove all fields
except, which remove it.
"""

import base64
import copy
import os
import struct

import mutagen
import mutagen.apev2
import mutagen.flac
import mutagen.id3
import mutagen.mp4
import pytest
from mutagen.asf import ASFByteArrayAttribute
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QImage

from puddlestuff import audioinfo
from puddlestuff.findfunc import Function, apply_actions


def image(form, width):
    """A real image, so that its MIME type can be told from its data; the
    width tells images apart."""
    picture = QImage(width, 1, QImage.Format.Format_RGB32)
    picture.fill(0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert picture.save(buffer, form)
    return bytes(buffer.data())


FRONT = {'data': image('PNG', 10), 'description': 'Front', 'imagetype': 3, 'mime': 'image/png'}
BACK = {'data': image('JPEG', 20), 'description': 'Back', 'imagetype': 4, 'mime': 'image/jpeg'}
ARTIST = {'data': image('JPEG', 30), 'description': 'Café 封面', 'imagetype': 8, 'mime': 'image/jpeg'}

APEV2 = ['ape', 'mpc', 'wv']
ID3 = ['aiff', 'dff', 'dsf', 'mp3', 'wav']
VORBIS = ['flac', 'ogg', 'opus']
FORMATS = sorted(APEV2 + ID3 + VORBIS + ['m4a', 'wma'])

# The key each picture type is saved under in APEv2: Mp3tag's "Cover Art
# (type)" names (Mp3tag's changelog, 3.10a: "added support for cover types
# other than Front and Back for APEv2 using `Cover Art (type)` as naming
# scheme"), as lofty lists them (lofty/src/picture/mod.rs), which also names
# the two types Mp3tag has no key for, 1 and 17.
APEV2_KEYS = {
    0: 'Cover Art (Other)',
    1: 'Cover Art (Png Icon)',
    2: 'Cover Art (Icon)',
    3: 'Cover Art (Front)',
    4: 'Cover Art (Back)',
    5: 'Cover Art (Leaflet)',
    6: 'Cover Art (Media)',
    7: 'Cover Art (Lead Artist)',
    8: 'Cover Art (Artist)',
    9: 'Cover Art (Conductor)',
    10: 'Cover Art (Band)',
    11: 'Cover Art (Composer)',
    12: 'Cover Art (Lyricist)',
    13: 'Cover Art (Recording Location)',
    14: 'Cover Art (During Recording)',
    15: 'Cover Art (During Performance)',
    16: 'Cover Art (Video Capture)',
    17: 'Cover Art (Fish)',
    18: 'Cover Art (Illustration)',
    19: 'Cover Art (Band Logotype)',
    20: 'Cover Art (Publisher Logotype)',
}
MP4_FORMATS = {'image/jpeg': mutagen.mp4.MP4Cover.FORMAT_JPEG, 'image/png': mutagen.mp4.MP4Cover.FORMAT_PNG}


def of_type(imagetype):
    """A cover of the picture type, told apart by its description and width."""
    return {
        'data': image('PNG', 10 + imagetype),
        'description': f'Type {imagetype}',
        'imagetype': imagetype,
        'mime': 'image/png',
    }


def binary(path):
    """An APEv2 file's binary items, as mutagen reads them."""
    return {
        key: value.value for key, value in mutagen.apev2.APEv2(str(path)).items() if value.kind == mutagen.apev2.BINARY
    }


def only(cover, keys):
    return {key: cover[key] for key in keys}


def kept(ext, cover):
    """What the file keeps of a cover."""
    if ext == 'm4a':
        return only(cover, ['data', 'mime'])
    if ext in APEV2:
        return only(cover, ['data', 'description', 'imagetype'])
    return cover


def shown(ext, cover):
    """What puddletag shows of a cover the file keeps."""
    return only(cover, ['data', 'mime']) if ext == 'm4a' else cover


def pack(cover):
    """A WM/Picture value as Picard packs it: the picture type, the data's
    length, the MIME type and the description (UTF-16, each ending in two
    zero bytes), then the data."""
    return (
        struct.pack('<bi', cover['imagetype'], len(cover['data']))
        + cover['mime'].encode('utf-16-le')
        + b'\0\0'
        + cover['description'].encode('utf-16-le')
        + b'\0\0'
        + cover['data']
    )


def unpack(value):
    imagetype, size = struct.unpack_from('<bi', value)
    texts, start = [], 5
    for _ in range(2):  # the MIME type and the description, by UTF-16 code units
        end = start
        while value[end : end + 2] != b'\0\0':
            end += 2
        texts.append(value[start:end].decode('utf-16-le'))
        start = end + 2
    return {'data': value[start : start + size], 'description': texts[1], 'imagetype': imagetype, 'mime': texts[0]}


def picture(cover):
    result = mutagen.flac.Picture()
    result.data, result.desc, result.mime, result.type = (
        cover['data'],
        cover['description'],
        cover['mime'],
        cover['imagetype'],
    )
    return result


def stored(path):
    """The covers the file keeps, as mutagen reads them."""
    ext = path.suffix[1:]
    if ext in APEV2:
        tag = mutagen.apev2.APEv2(str(path))
        covers = []
        for imagetype, key in APEV2_KEYS.items():
            if key in tag:
                description, data = tag[key].value.split(b'\0', 1)
                covers.append({'data': data, 'description': description.decode(), 'imagetype': imagetype})
        return covers
    tags = mutagen.File(str(path)).tags
    if ext == 'm4a':
        mimes = {form: mime for mime, form in MP4_FORMATS.items()}
        return [{'data': bytes(cover), 'mime': mimes[cover.imageformat]} for cover in tags.get('covr', [])]
    if ext == 'wma':
        return [unpack(value.value) for value in tags.get('WM/Picture', [])]
    if ext in ID3:
        pictures = tags.getall('APIC')
    elif ext == 'flac':
        pictures = mutagen.flac.FLAC(str(path)).pictures
    else:
        pictures = [mutagen.flac.Picture(base64.b64decode(value)) for value in tags.get('metadata_block_picture', [])]
    return [{'data': p.data, 'description': p.desc, 'imagetype': p.type, 'mime': p.mime} for p in pictures]


def write(path, covers):
    """Save covers as another program would, with mutagen."""
    ext = path.suffix[1:]
    if ext in APEV2:
        tag = mutagen.apev2.APEv2(str(path))
        for cover in covers:
            tag[APEV2_KEYS[cover['imagetype']]] = mutagen.apev2.APEValue(
                cover['description'].encode() + b'\0' + cover['data'], mutagen.apev2.BINARY
            )
        tag.save(str(path))
        return
    audio = mutagen.File(str(path))
    if ext == 'm4a':
        audio['covr'] = [mutagen.mp4.MP4Cover(cover['data'], MP4_FORMATS[cover['mime']]) for cover in covers]
    elif ext == 'wma':
        audio['WM/Picture'] = [ASFByteArrayAttribute(pack(cover)) for cover in covers]
    elif ext in ID3:
        for cover in covers:
            audio.tags.add(
                mutagen.id3.APIC(
                    encoding=3,
                    mime=cover['mime'],
                    type=cover['imagetype'],
                    desc=cover['description'],
                    data=cover['data'],
                )
            )
    elif ext == 'flac':
        for cover in covers:
            audio.add_picture(picture(cover))
    else:
        audio['METADATA_BLOCK_PICTURE'] = [base64.b64encode(picture(cover).write()).decode('ascii') for cover in covers]
    audio.save()


def save(path, fields):
    tag = audioinfo.Tag(str(path))
    tag.update(fields)
    tag.save()
    return audioinfo.Tag(str(path))


@pytest.mark.parametrize('ext', FORMATS)
def test_cover_saved(make_audio, ext):
    path = make_audio('song.' + ext, title='Song')
    tag = save(path, {'__image': [FRONT]})
    assert stored(path) == [kept(ext, FRONT)]
    assert (tag['__image'], tag['__num_images'], tag['__image_mimetype']) == ([shown(ext, FRONT)], '1', 'image/png')


@pytest.mark.parametrize('ext', FORMATS)
def test_cover_read(make_audio, ext):
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT])
    tag = audioinfo.Tag(str(path))
    assert (tag['__image'], tag['__num_images'], tag['__image_mimetype']) == ([shown(ext, FRONT)], '1', 'image/png')


@pytest.mark.parametrize('ext', FORMATS)
def test_image_field_only_with_a_cover(make_audio, ext):
    # tags.txt, __image: "Refers to the album art present in the file."
    path = make_audio('song.' + ext, title='Song')
    found = ['__image' in audioinfo.Tag(str(path))]
    write(path, [FRONT])
    found.append('__image' in audioinfo.Tag(str(path)))
    assert found == [False, True]


@pytest.mark.parametrize('ext', FORMATS)
def test_image_size(make_audio, ext):
    # tags.txt: "Size in bytes of the first cover image in the file." Read
    # from the file, then after edits, as __num_images follows them.
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT])
    tag = audioinfo.Tag(str(path))
    sizes = [tag.get('__image_size')]
    tag.update({'__image': [BACK, FRONT]})
    sizes.append(tag.get('__image_size'))
    tag.update({'__image': []})
    sizes.append(tag.get('__image_size'))
    assert sizes == [str(len(FRONT['data'])), str(len(BACK['data'])), None]


@pytest.mark.parametrize('ext', FORMATS)
def test_covers_kept_when_another_field_is_saved(make_audio, ext):
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT, BACK])
    covers = stored(path)
    tag = save(path, {'title': ['Song 2']})
    assert (stored(path), tag['title']) == (covers, ['Song 2'])


@pytest.mark.parametrize('ext', FORMATS)
def test_covers_removed(make_audio, ext):
    # tut3.txt: with <blank> as the picture "artwork will be removed upon
    # saving"; for APEv2, #430: "upon restarting Puddletag the covers are
    # still there".
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT, BACK])
    tag = save(path, {'__image': []})
    assert (stored(path), tag['__num_images'], tag['title']) == ([], '0', ['Song'])


@pytest.mark.parametrize('ext', FORMATS)
def test_copy_of_a_tag_with_a_cover(make_audio, ext):
    # Mass Tagging works on a copy of each file's tag. A copy keeps its kind
    # and its file information (test_apev2's test_copy_of_a_tag); editing it
    # leaves the original alone.
    path = make_audio('song.' + ext, title='Before')
    write(path, [FRONT])
    tag = audioinfo.Tag(str(path))
    twin = copy.deepcopy(tag)
    assert (type(twin), twin['__image'], twin.info) == (type(tag), [shown(ext, FRONT)], tag.info)
    twin.update({'__image': [], 'title': ['Copy']})
    assert (twin['title'], twin['__image'], twin['__num_images']) == (['Copy'], [], '0')
    assert (tag['title'], tag['__image'], tag['__num_images']) == (['Before'], [shown(ext, FRONT)], '1')


@pytest.mark.parametrize('ext', sorted(ID3 + VORBIS + ['wma']))
def test_several_covers(make_audio, ext):
    # Each with its own description, non-ASCII too, and picture type, kept
    # in order: __image_mimetype is the first one's.
    path = make_audio('song.' + ext, title='Song')
    covers = [FRONT, BACK, ARTIST]
    tag = save(path, {'__image': covers})
    assert stored(path) == covers
    assert (tag['__image'], tag['__num_images'], tag['__image_mimetype']) == (covers, '3', 'image/png')


@pytest.mark.parametrize('ext', VORBIS)
def test_covers_with_the_same_description_and_type(make_audio, ext):
    # "no limit on the descriptions or cover types"
    path = make_audio('song.' + ext, title='Song')
    covers = [FRONT, dict(BACK, description=FRONT['description'], imagetype=FRONT['imagetype'])]
    tag = save(path, {'__image': covers})
    assert (stored(path), tag['__image']) == (covers, covers)


def id3v22_frame(name, body):
    """An ID3v2.2 frame: a three-letter name and a three-byte size."""
    return name + len(body).to_bytes(3, 'big') + body


def write_id3v22(path, title, cover):
    """Replaces the file's tag with an ID3v2.2 one, which mutagen can't
    write, built by hand: a title and a PIC frame, which names the
    image's format (PNG) where later versions give its MIME type."""
    mutagen.id3.delete(str(path))
    frames = id3v22_frame(b'TT2', b'\0' + title.encode('latin-1')) + id3v22_frame(
        b'PIC', b'\0PNG' + bytes([cover['imagetype']]) + cover['description'].encode('latin-1') + b'\0' + cover['data']
    )
    size = bytes((len(frames) >> shift) & 0x7F for shift in (21, 14, 7, 0))  # syncsafe
    path.write_bytes(b'ID3\x02\x00\x00' + size + frames + path.read_bytes())


@pytest.mark.parametrize('version', ['ID3v2.2', 'ID3v2.4'])
def test_mp3_cover_named_by_its_format_read_once(make_audio, version):
    # tags.txt, __num_images: "Number of cover images found in the file."
    # Synthetic: ID3v2.2 names a picture's format, PNG or JPG, where later
    # versions give its MIME type; mutagen gives the MIME type on reading.
    if version == 'ID3v2.2':
        path = make_audio('song.mp3')
        write_id3v22(path, 'Song', FRONT)
    else:
        path = make_audio('song.mp3', title='Song')
        audio = mutagen.File(str(path))
        audio.tags.add(
            mutagen.id3.APIC(
                encoding=3, mime='PNG', type=FRONT['imagetype'], desc=FRONT['description'], data=FRONT['data']
            )
        )
        audio.save()
    tag = save(path, {'title': ['Song 2']})
    assert (tag['__num_images'], tag['__image'], stored(path)) == ('1', [FRONT], [FRONT])


def test_mp4_covers_without_descriptions(make_audio):
    path = make_audio('song.m4a', title='Song')
    tag = save(path, {'__image': [FRONT, BACK, ARTIST]})
    covers = [kept('m4a', cover) for cover in (FRONT, BACK, ARTIST)]
    assert (stored(path), tag['__image'], tag['__num_images']) == (covers, covers, '3')


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_front_and_back_covers(make_audio, ext):
    path = make_audio('song.' + ext, title='Song')
    tag = save(path, {'__image': [FRONT, BACK]})
    assert stored(path) == [kept(ext, FRONT), kept(ext, BACK)]
    assert (sorted(tag['__image'], key=lambda cover: cover['imagetype']), tag['__num_images']) == ([FRONT, BACK], '2')


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_pictures_puddletag_does_not_show_are_kept(make_audio, ext):
    # Pictures under keys other than Mp3tag's, as foobar2000 writes them
    # (Artist Picture, Cover Art (Disc)), per Mp3tag's developer:
    # https://community.mp3tag.de/t/54604
    path = make_audio('song.' + ext, title='Song')
    tag = mutagen.apev2.APEv2(str(path))
    for key in ('Artist Picture', 'Cover Art (Disc)'):
        tag[key] = mutagen.apev2.APEValue(key.encode() + b'.jpg\0' + ARTIST['data'], mutagen.apev2.BINARY)
    tag.save(str(path))
    save(path, {'title': ['Song 2']})
    assert (binary(path), audioinfo.Tag(str(path))['__num_images']) == (
        {key: key.encode() + b'.jpg\0' + ARTIST['data'] for key in ('Artist Picture', 'Cover Art (Disc)')},
        '0',
    )


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_each_cover_type_saved_under_its_key(make_audio, ext):
    # Mp3tag's changelog, quoted at APEV2_KEYS: each type under its own key,
    # read back as that type. Synthetic.
    path = make_audio('song.' + ext, title='Song')
    covers = [of_type(number) for number in APEV2_KEYS]
    tag = save(path, {'__image': covers})
    assert stored(path) == [kept(ext, cover) for cover in covers]
    assert (sorted(tag['__image'], key=lambda cover: cover['imagetype']), tag['__num_images']) == (
        covers,
        str(len(covers)),
    )


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_front_cover_kept_beside_other_types(make_audio, ext):
    # Front, back and artist saved the back cover and the artist picture as
    # the front, and the front cover was lost. Synthetic.
    path = make_audio('song.' + ext, title='Song')
    tag = save(path, {'__image': [FRONT, BACK, ARTIST]})
    assert stored(path) == [kept(ext, FRONT), kept(ext, BACK), kept(ext, ARTIST)]
    assert sorted(tag['__image'], key=lambda cover: cover['imagetype']) == [FRONT, BACK, ARTIST]


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_covers_mp3tag_saved_are_read(make_audio, ext):
    # Mp3tag from 3.10a writes each type as Cover Art (<type>), per its
    # developer: https://community.mp3tag.de/t/54604. Synthetic.
    path = make_audio('song.' + ext, title='Song')
    media = dict(BACK, imagetype=6)
    write(path, [FRONT, media, ARTIST])
    tag = audioinfo.Tag(str(path))
    assert (sorted(tag['__image'], key=lambda cover: cover['imagetype']), tag['__num_images']) == (
        [FRONT, media, ARTIST],
        '3',
    )


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_covers_of_every_type_removed(make_audio, ext):
    # tut3.txt: with <blank> as the picture "artwork will be removed upon
    # saving"; foobar2000's Artist Picture isn't shown, so it stays.
    # Synthetic.
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT, ARTIST])
    ape = mutagen.apev2.APEv2(str(path))
    ape['Artist Picture'] = mutagen.apev2.APEValue(b'Artist.jpg\0' + ARTIST['data'], mutagen.apev2.BINARY)
    ape.save()
    tag = save(path, {'__image': []})
    assert (binary(path), tag['__num_images']) == ({'Artist Picture': b'Artist.jpg\0' + ARTIST['data']}, '0')


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_first_of_several_loaded_covers_saved(make_audio, ext):
    # function.txt, Load artwork: "The files are loaded in the order the list
    # names them ... each one is made Cover (Front)"; APEv2 keeps one cover
    # of a type: the first. Synthetic files.
    path = make_audio('song.' + ext, title='Song')
    for name, cover in ('front.png', FRONT), ('back.jpg', BACK):
        (path.parent / name).write_bytes(cover['data'])
    tag = save(path, apply_function('artwork', path, 'front.png;back.jpg', '', False))
    assert ([cover['data'] for cover in stored(path)], [cover['data'] for cover in tag['__image']]) == (
        [FRONT['data']],
        [FRONT['data']],
    )


@pytest.mark.parametrize('ext', APEV2)
def test_apev2_cover_of_a_type_outside_the_list_saved_as_other(make_audio, ext):
    # Synthetic: a picture of type 30, which a FLAC file can hold and the 21
    # types don't include, is saved as Cover Art (Other) (docs-silent; the
    # maintainer's decision).
    path = make_audio('song.' + ext, title='Song')
    odd = dict(ARTIST, imagetype=30)
    tag = save(path, {'__image': [FRONT, odd]})
    assert stored(path) == [kept(ext, dict(odd, imagetype=0)), kept(ext, FRONT)]
    assert sorted(tag['__image'], key=lambda cover: cover['imagetype']) == [dict(odd, imagetype=0), FRONT]


@pytest.mark.parametrize('ext', ['ogg', 'opus'])
def test_cover_dimensions_are_written(make_audio, ext):
    # #1081 (test_flac.py) asks a FLAC picture block for the image's own
    # width and height; Ogg and Opus keep the same block in a field.
    path = make_audio('song.' + ext, title='Song')
    save(path, {'__image': [FRONT]})
    [value] = mutagen.File(str(path)).tags['metadata_block_picture']
    block = mutagen.flac.Picture(base64.b64decode(value))
    assert (block.width, block.height) == (10, 1)


# The fields the Functions dialog gives a function that takes none.
NO_FIELDS = ['just nothing to do with this']

# function.txt's Export artwork example: "four images. The first two PNG
# images and the last two JPEG. Descriptions are 'one', 'two', etc."
EXAMPLE = [
    dict(FRONT, description='one'),
    dict(BACK, data=image('PNG', 40), description='two', mime='image/png'),
    dict(BACK, description='three'),
    dict(ARTIST, description='four'),
]
EXTENSIONS = {'image/jpeg': '.jpg', 'image/png': '.png'}


def example(ext):
    """The example's pictures, or for APEv2, which holds a front and a back
    cover, its first PNG and first JPEG."""
    return [EXAMPLE[0], EXAMPLE[2]] if ext in APEV2 else EXAMPLE


def apply_function(name, path, *args, fields=NO_FIELDS, state=None):
    """A function of the Functions dialog run on the file, as the table runs
    it; its changes are saved with save()."""
    func = Function(name)
    func.setTag(list(fields))
    func.setArgs(list(args))
    return apply_actions([func], audioinfo.Tag(str(path)), {} if state is None else state)


def pictures(directory):
    """The files next to the songs, by name."""
    return {path.name: path.read_bytes() for path in directory.iterdir() if not path.name.startswith('song')}


@pytest.mark.parametrize('ext', FORMATS)
def test_covers_removed_with_remove_fields(make_audio, ext):
    # tags.txt: "Cover art can be accessed using the __image field. Use it
    # only in Function like Remove Fields".
    path = make_audio('song.' + ext, title='Song')
    write(path, [FRONT, BACK])
    tag = save(path, apply_function('remove_fields', path, fields=['__image']))
    assert (stored(path), tag['__num_images'], tag['title']) == ([], '0', ['Song'])


@pytest.mark.parametrize('keep', ['title', 'title;__image'])
@pytest.mark.parametrize('ext', FORMATS)
def test_remove_all_fields_except(make_audio, ext, keep):
    # function.txt: "Removes all the fields in the file (including cover
    # art) except the ones you specify"; the cover art is __image.
    path = make_audio('song.' + ext, title='Song', artist='Artist')
    write(path, [FRONT, BACK])
    covers = stored(path) if '__image' in keep else []
    tag = save(path, apply_function('remove_except', path, keep))
    assert (stored(path), tag.get('artist'), tag['title']) == (covers, None, ['Song'])


@pytest.mark.parametrize('ext', FORMATS)
def test_artwork_loaded(make_audio, ext):
    # function.txt, Load artwork: filenames can be "just something like
    # folder.jpg", and the "Default description can be any pattern, eg.
    # %artist%". The docs leave the picture type out.
    path = make_audio('song.' + ext, title='Song', artist='Thebe')
    (path.parent / 'folder.jpg').write_bytes(BACK['data'])
    tag = save(path, apply_function('artwork', path, 'folder.jpg', '%artist%', False))
    loaded = {'data': BACK['data'], 'description': 'Thebe', 'mime': 'image/jpeg'}
    assert [{key: value for key, value in cover.items() if key != 'imagetype'} for cover in tag['__image']] == [
        shown(ext, loaded)
    ]


@pytest.mark.parametrize('match_case, loaded', [(False, 1), (True, 0)])
def test_artwork_filename_case(make_audio, match_case, loaded):
    # "Match Case is pretty self-explanatory."
    path = make_audio('song.mp3', title='Song')
    (path.parent / 'Folder.JPG').write_bytes(BACK['data'])
    changes = apply_function('artwork', path, 'folder.jpg', '', match_case)
    assert len(changes.get('__image', [])) == loaded


def test_artwork_from_several_filenames(make_audio):
    # "Filenames are a colon-separated list of shell-style wildcards, eg.
    # *.jpg;*.png": the example, like the dialog, separates them with ;.
    path = make_audio('song.mp3', title='Song')
    for name, cover in ('front.png', FRONT), ('back.jpg', BACK):
        (path.parent / name).write_bytes(cover['data'])
    (path.parent / 'notes.txt').write_text('Notes')
    changes = apply_function('artwork', path, '*.jpg;*.png', '', False)
    assert sorted(cover['data'] for cover in changes['__image']) == sorted([FRONT['data'], BACK['data']])


@pytest.mark.skipif(os.geteuid() == 0, reason='root can read any file')
def test_artwork_it_cant_read_is_named_once(make_audio, listed, tmp_path):
    # menus.txt, Messages: "what it couldn't do ..., and why." The docs are
    # silent on a cover it can't read: it is named in a warning once in a
    # run, however many files the run covers, and not for an action's
    # example. Synthetic files, with the cover in a folder beside theirs.
    paths = [make_audio(f'{folder}/song.mp3', title='Song') for folder in ('one', 'two')]
    cover = tmp_path / 'covers' / 'x.png'
    cover.parent.mkdir()
    cover.write_bytes(FRONT['data'])
    cover.chmod(0)
    state = {}

    changes = [apply_function('artwork', path, '../covers/*.png', '', False, state=state) for path in paths]

    assert [change.get('__image') for change in changes] == [None, None]
    assert listed() == [('WARNING', f"Couldn't read the cover {cover}: Permission denied")]
    for path in paths:
        apply_function('artwork', path, '../covers/*.png', '', False, state={'__example': True})
    assert len(listed()) == 1


def test_artwork_names_a_folder_its_wildcard_matches(make_audio, listed):
    # menus.txt, Messages: "what it couldn't do ..., and why." The docs are
    # silent on a wildcard that matches a folder: it is named in a warning
    # once in a run, and the covers beside it are loaded. Synthetic files.
    path = make_audio('song.mp3', title='Song')
    (path.parent / 'cover.png').write_bytes(FRONT['data'])
    folder = path.parent / 'covers'
    folder.mkdir()
    state = {}

    changes = [apply_function('artwork', path, 'cover*', '', False, state=state) for _ in range(2)]

    assert [[cover['data'] for cover in change['__image']] for change in changes] == [[FRONT['data']]] * 2
    assert listed() == [('WARNING', f"Couldn't read the cover {folder}: Is a directory")]


def test_artwork_loaded_in_order(make_audio):
    # "The files are loaded in the order the list names them": so the first
    # is the cover __image_mimetype and __image_size describe. Both orders,
    # which the folder's own order can't both match. Synthetic files.
    path = make_audio('song.mp3', title='Song')
    for name, cover in ('front.png', FRONT), ('back.jpg', BACK):
        (path.parent / name).write_bytes(cover['data'])
    loaded = [
        [cover['data'] for cover in apply_function('artwork', path, filenames, '', False)['__image']]
        for filenames in ('front.png;back.jpg', 'back.jpg;front.png')
    ]
    assert loaded == [[FRONT['data'], BACK['data']], [BACK['data'], FRONT['data']]]


@pytest.mark.parametrize('ext', FORMATS)
def test_artwork_exported(make_audio, ext):
    # function.txt, Export artwork to file: "The pattern
    # folder_%img_counter% will create four images in /mnt/music/Thebe:
    # folder_1.png, folder_2.png, folder_3.jpg and folder_4.jpg".
    path = make_audio('song.' + ext, title='Song')
    covers = example(ext)
    write(path, covers)
    apply_function('save_artwork', path, 'folder_%img_counter%')
    names = (
        ['folder_1.png', 'folder_2.jpg']
        if ext in APEV2
        else ['folder_1.png', 'folder_2.png', 'folder_3.jpg', 'folder_4.jpg']
    )
    assert pictures(path.parent) == {name: cover['data'] for name, cover in zip(names, covers)}


@pytest.mark.parametrize('ext', [ext for ext in FORMATS if ext != 'm4a'])
def test_artwork_exported_by_description(make_audio, ext):
    # "%img_desc% will create four images in /mnt/music/Thebe: one.png,
    # two.png, three.jpg and four.jpg". MP4 covers have no description.
    path = make_audio('song.' + ext, title='Song')
    covers = example(ext)
    write(path, covers)
    apply_function('save_artwork', path, '%img_desc%')
    assert pictures(path.parent) == {
        cover['description'] + EXTENSIONS[cover['mime']]: cover['data'] for cover in covers
    }


def test_artwork_export_fields(make_audio):
    # img_counter, img_count, img_type ("eg. Cover (Front)"), img_desc and
    # img_mime, whose / is left out as Tag to filename leaves out a field's
    # slashes ("AC/DC ... ACDC").
    path = make_audio('song.mp3', title='Song')
    write(path, [FRONT, BACK])
    apply_function('save_artwork', path, '%img_counter% of %img_count% %img_type% %img_desc% %img_mime%')
    assert pictures(path.parent) == {
        '1 of 2 Cover (Front) Front imagepng.png': FRONT['data'],
        '2 of 2 Cover (Back) Back imagejpeg.jpg': BACK['data'],
    }


def test_artwork_exported_to_another_folder(make_audio, tmp_path):
    # "/home/user/Desktop/%artist% will create four images in
    # /home/user/Desktop: Thebe.png, Thebe_1.png, Thebe.jpg and Thebe_1.jpg".
    path = make_audio('song.mp3', title='Song', artist='Thebe')
    write(path, EXAMPLE)
    desktop = tmp_path / 'Desktop'
    desktop.mkdir()
    apply_function('save_artwork', path, str(desktop / '%artist%'))
    assert pictures(desktop) == {
        'Thebe.png': EXAMPLE[0]['data'],
        'Thebe_1.png': EXAMPLE[1]['data'],
        'Thebe.jpg': EXAMPLE[2]['data'],
        'Thebe_1.jpg': EXAMPLE[3]['data'],
    }


def test_artwork_exported_next_to_existing_pictures(make_audio):
    # "If a picture file already exists '_1' will be appended to the
    # filename (before the extension). If that file already exists '_2'
    # will be appended and so on."
    path = make_audio('song.mp3', title='Song')
    write(path, [FRONT])
    others = {'folder.png': b'Another picture', 'folder_1.png': b'And another'}
    for name, data in others.items():
        (path.parent / name).write_bytes(data)
    apply_function('save_artwork', path, 'folder')
    assert pictures(path.parent) == dict(others, **{'folder_2.png': FRONT['data']})


def test_same_picture_exported_once(make_audio):
    # "This will not be done for cases where two or more files contain
    # exactly the same picture data and are to be written to the same
    # filename." The files share one state, as when the function runs on
    # the selected files; the third one's picture differs.
    paths = [make_audio(f'song{number}.mp3', title='Song') for number in (1, 2, 3)]
    for path, cover in zip(paths, [FRONT, FRONT, EXAMPLE[1]]):
        write(path, [cover])
    state = {}
    for path in paths:
        apply_function('save_artwork', path, 'folder', state=state)
    assert pictures(paths[0].parent) == {'folder.png': FRONT['data'], 'folder_1.png': EXAMPLE[1]['data']}


def test_artwork_export_with_an_empty_pattern(make_audio):
    # "Saves all artwork found in an audio file using the desired
    # **Pattern**." An empty pattern names no file, so nothing is saved and
    # no message shows. Synthetic input.
    path = make_audio('song.mp3', title='Song')
    write(path, [FRONT])
    assert apply_function('save_artwork', path, '') == {}
    assert pictures(path.parent) == {}


def test_artwork_export_without_pictures(make_audio):
    # "Saves all artwork found in an audio file using the desired
    # **Pattern**." A file with no artwork has none to save. Synthetic input.
    path = make_audio('song.mp3', title='Song')
    assert apply_function('save_artwork', path, 'folder') == {}
    assert pictures(path.parent) == {}


def test_artwork_export_skips_a_picture_of_unknown_type(make_audio):
    # "Saves all artwork found in an audio file": a picture that is neither
    # PNG nor JPEG, with no MIME type, can't be told apart and is skipped.
    # Synthetic input.
    path = make_audio('song.mp3', title='Song')
    tags = mutagen.id3.ID3(str(path))
    tags.add(mutagen.id3.APIC(encoding=3, mime='', type=3, desc='', data=b'\x00\x01\x02\x03\xff\xfe'))
    tags.save(str(path))
    assert apply_function('save_artwork', path, 'folder') == {}
    assert pictures(path.parent) == {}


def test_artwork_skips_what_cannot_be_read(make_audio):
    # "Filenames are a semicolon-separated list of shell-style wildcards, eg.
    # *.jpg;*.png": a folder named like a match isn't a picture, and the
    # others still load. Synthetic files.
    path = make_audio('song.mp3', title='Song')
    (path.parent / 'back.jpg').write_bytes(BACK['data'])
    (path.parent / 'folder.jpg').mkdir()
    changes = apply_function('artwork', path, '*.jpg', '', False)
    assert [cover['data'] for cover in changes['__image']] == [BACK['data']]


@pytest.mark.parametrize('pattern', ['{covers}/*.png', '{covers}/front.png', '../covers/front.png'])
def test_artwork_loaded_from_another_folder(make_audio, tmp_path, pattern):
    # "Each name can also be an absolute path or be relative to the file's
    # folder, eg. ../covers/*.jpg"; #312's steps: "Enter full path to
    # artwork image (e.g. /media/music/example/Cover.jpg)". Synthetic files.
    covers = tmp_path / 'covers'
    covers.mkdir()
    (covers / 'front.png').write_bytes(FRONT['data'])
    (tmp_path / 'music').mkdir()
    song = make_audio('music/song.mp3', title='Song')
    changes = apply_function('artwork', song, pattern.format(covers=covers), '', False)
    assert [cover['data'] for cover in changes.get('__image', [])] == [FRONT['data']]


def test_wildcard_matches_loaded_by_name(make_audio):
    # "The files are loaded in the order the list names them; a wildcard's
    # matches by name." The files are created in the opposite order.
    # Synthetic files.
    path = make_audio('song.mp3', title='Song')
    for name, cover in ('b.jpg', BACK), ('a.jpg', ARTIST):
        (path.parent / name).write_bytes(cover['data'])
    changes = apply_function('artwork', path, '*.jpg', '', False)
    assert [cover['data'] for cover in changes['__image']] == [ARTIST['data'], BACK['data']]


def test_file_matched_twice_loaded_once(make_audio):
    # "The files are loaded in the order the list names them": a file two
    # names match is one file. Synthetic file.
    path = make_audio('song.mp3', title='Song')
    (path.parent / 'front.png').write_bytes(FRONT['data'])
    changes = apply_function('artwork', path, '*.png;front.png', '', False)
    assert [cover['data'] for cover in changes['__image']] == [FRONT['data']]


def test_artwork_exported_with_its_own_extension(make_audio):
    # "Saves all artwork found in an audio file using the desired
    # **Pattern**. Extensions are added automatically." A GIF is saved as a
    # GIF. Synthetic file.
    gif = (
        b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,'
        b'\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
    )
    path = make_audio('song.mp3', title='Song')
    write(path, [dict(FRONT, data=gif, mime='image/gif')])
    apply_function('save_artwork', path, 'folder')
    assert pictures(path.parent) == {'folder.gif': gif}


def test_png_with_a_nonstandard_mime_type_exported_as_png(make_audio):
    # "Extensions are added automatically": a PNG whose MIME type is
    # image/x-png, as some programs write it, is still saved as .png.
    # Synthetic file.
    path = make_audio('song.mp3', title='Song')
    write(path, [dict(FRONT, mime='image/x-png')])
    apply_function('save_artwork', path, 'folder')
    assert pictures(path.parent) == {'folder.png': FRONT['data']}


# Synthetic: a 1x1 WebP, and the header of a TIFF.
WEBP = bytes.fromhex('524946461a000000574542505650384c0d0000002f00000010071011118888fe0700')
TIFF = b'II*\x00\x08\x00\x00\x00' + bytes(6)


@pytest.mark.parametrize(
    'data, mime, name',
    [
        pytest.param(image('BMP', 10), 'image/bmp', 'folder.bmp', id='bmp'),
        pytest.param(TIFF, 'image/tiff', 'folder.tif', id='tiff'),
        pytest.param(WEBP, 'image/webp', 'folder.webp', id='webp'),
        # The type in the file is wrong, or ID3's "image/", which names none.
        pytest.param(WEBP, 'image/jpeg', 'folder.webp', id='webp-as-jpeg'),
        pytest.param(BACK['data'], 'image/png', 'folder.jpg', id='jpeg-as-png'),
        pytest.param(FRONT['data'], 'image/', 'folder.png', id='png-as-image'),
        # Data that is no known picture: only its type tells.
        pytest.param(b'Synthetic', 'image/png', 'folder.png', id='unknown-data'),
    ],
)
def test_artwork_exported_with_the_pictures_extension(make_audio, data, mime, name):
    # function.txt, Export artwork to file: "Extensions are added
    # automatically. They follow the picture's type: .jpg, .png, .gif, .bmp,
    # .tif or .webp."
    path = make_audio('song.mp3', title='Song')
    tags = mutagen.id3.ID3(str(path))
    tags.add(mutagen.id3.APIC(encoding=3, mime=mime, type=3, desc='', data=data))
    tags.save(str(path))
    apply_function('save_artwork', path, 'folder')
    assert pictures(path.parent) == {name: data}


def test_webp_in_an_m4a_exported_as_webp(make_audio):
    # "They follow the picture's type": MP4 has no number for WebP, so a
    # program that puts one in names it a JPEG.
    path = make_audio('song.m4a', title='Song')
    tags = mutagen.mp4.MP4(str(path))
    tags['covr'] = [mutagen.mp4.MP4Cover(WEBP, mutagen.mp4.MP4Cover.FORMAT_JPEG)]
    tags.save()
    apply_function('save_artwork', path, 'folder')
    assert pictures(path.parent) == {'folder.webp': WEBP}
