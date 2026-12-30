"""MP4 tags (puddlestuff/audioinfo/mp4.py), saved with the two calls an edit
in the main table ends in (update, then save: puddlestuff/util.py write)
and read back with mutagen."""

import copy
import struct

import mutagen.mp4
import pytest
from mutagen.mp4 import AtomDataType, MP4FreeForm

from puddlestuff import audioinfo
from test_covers import FRONT


def test_save_keeps_atoms_puddletag_does_not_map(make_audio):
    # #1071: saving a file with atoms puddletag doesn't map raised
    # "TypeError: b'100' not str" and saved nothing; corubba found the ldes
    # and rate atoms in the reporter's file. rate's "100" is from that
    # traceback; the other values are synthetic.
    path = make_audio('song.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio['ldes'] = ['A long description']
    audio['rate'] = ['100']
    audio['----:com.apple.iTunes:MOOD'] = [b'Calm']
    audio.save()

    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert saved['\xa9nam'] == ['After']
    assert saved['ldes'] == ['A long description']
    assert saved['rate'] == ['100']
    assert saved['----:com.apple.iTunes:MOOD'] == [b'Calm']


def test_save_keeps_the_narrator_of_an_audiobook(make_audio):
    # #1060: editing the composer of an .m4b audiobook raised "TypeError:
    # b'Stefan Kaminski' not str" and saved nothing; the reporter found that
    # name in the ©nrt atom, the narrator, which puddletag doesn't map. The
    # name is from the report; the file is synthetic, an .m4a renamed.
    path = make_audio('book.m4a', title='Book')
    audio = mutagen.mp4.MP4(path)
    audio['\xa9nrt'] = ['Stefan Kaminski']
    audio.save()
    path = path.rename(path.with_suffix('.m4b'))

    tag = audioinfo.Tag(str(path))
    tag.update({'composer': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert saved['\xa9wrt'] == ['After']
    assert saved['\xa9nrt'] == ['Stefan Kaminski']


def test_save_keeps_the_descriptions_yt_dlp_writes(make_audio):
    # #1086: saving an edit to an MP4 from yt-dlp raised "TypeError: b'...'
    # not str"; removing its Description and Long Description made it save.
    # yt-dlp writes the video's description to both, desc and ldes.
    # Synthetic file and text.
    path = make_audio('video.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio['desc'] = audio['ldes'] = ['A video description']
    audio.save()

    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert saved['\xa9nam'] == ['After']
    assert (saved['desc'], saved['ldes']) == (['A video description'], ['A video description'])


def test_save_keeps_number_atoms_puddletag_does_not_map(make_audio):
    # Atoms mutagen keeps as whole numbers that puddletag has no field for:
    # ffmpeg writes tvsn and tves from yt-dlp's season and episode numbers,
    # and hdvd for HD video; iTunes writes ©mvi, ©mvc and shwm for classical
    # works. Synthetic values.
    numbers = {'hdvd': [1], 'shwm': [1], 'tves': [7], 'tvsn': [2], '\xa9mvc': [4], '\xa9mvi': [3]}
    path = make_audio('song.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio.update(numbers)
    audio.save()

    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert saved['\xa9nam'] == ['After']
    assert {atom: saved[atom] for atom in numbers} == numbers


def test_save_keeps_itunes_composer_id(make_audio):
    # #850: saving an edit to a file with iTunes IDs crashed; naul06
    # (2026-05-03) narrowed it to itunescomposerid (the cmID atom, an
    # integer for mutagen), with "'<=' not supported between instances of
    # 'int' and 'str'". Synthetic file and ID.
    path = make_audio('song.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio['cmID'] = [1234567]
    audio.save()

    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert saved['\xa9nam'] == ['After']
    assert saved['cmID'] == [1234567]


# Synthetic: data that is no picture, and a 1x1 WebP.
NOT_AN_IMAGE = b'not an image'
WEBP = bytes.fromhex('524946461a000000574542505650384c0d0000002f00000010071011118888fe0700')


@pytest.mark.parametrize('data', [NOT_AN_IMAGE, WEBP], ids=['damaged', 'webp'])
def test_save_keeps_a_cover_mp4_has_no_number_for(make_audio, data):
    # tags.txt: "MP4 tags also support multiple pictures per file". What the
    # user didn't change, a save keeps.
    path = make_audio('song.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio['covr'] = [mutagen.mp4.MP4Cover(data), mutagen.mp4.MP4Cover(FRONT['data'], mutagen.mp4.MP4Cover.FORMAT_PNG)]
    audio.save()

    atoms, tag = save(path, {'title': ['New']})
    assert [bytes(c) for c in atoms['covr']] == [data, FRONT['data']]
    assert atoms['\xa9nam'] == ['New']

    atoms, tag = save(path, {'__image': tag.images[:1]})
    assert [bytes(c) for c in atoms['covr']] == [data]


# tags.txt's field table: each field and its MP4 atom (the table leaves out
# the © some atom names start with). Synthetic values.


def save(path, fields):
    tag = audioinfo.Tag(str(path))
    tag.update(fields)
    tag.save()
    return mutagen.mp4.MP4(path).tags, audioinfo.Tag(str(path))


TEXT_ATOMS = {
    'album': '©alb',
    'albumartist': 'aART',
    'albumartistsortorder': 'soaa',
    'albumsortorder': 'soal',
    'artist': '©ART',
    'comment': '©cmt',
    'composer': '©wrt',
    'copyright': 'cprt',
    'description': 'desc',
    'encodedby': '©too',
    'genre': '©gen',
    'grouping': '©grp',
    'itunesaccount': 'apID',
    'itunescomposersortorder': 'soco',
    'itunesproductid': 'prID',
    'itunespublisher': '©pub',
    'itunesxid': 'xid ',
    'performersortorder': 'soar',
    'podcastcategory': 'catg',
    'podcastdesc': 'ldes',
    'podcastepisodeguid': 'egid',
    'podcastkeywords': 'keyw',
    'podcasturl': 'purl',
    'purchasedate': 'purd',
    'showname': 'tvsh',
    'showsortorder': 'sosn',
    'title': '©nam',
    'titlesortorder': 'sonm',
    'unsyncedlyrics': '©lyr',
    'year': '©day',
}
# "tmpo and the iTunes IDs ... take whole numbers."
NUMBER_ATOMS = {
    'bpm': 'tmpo',
    'itunesaccounttype': 'akID',
    'itunesadvisory': 'rtng',
    'itunesalbumid': 'plID',
    'itunesartistid': 'atID',
    'itunescatalogid': 'cnID',
    'itunescomposerid': 'cmID',
    'itunesgenreid': 'geID',
    'itunesmediatype': 'stik',
    'itunesstorecountry': 'sfID',
}
FLAG_ATOMS = {'itunescompilationflag': 'cpil', 'partofgaplessalbum': 'pgap', 'podcast': 'pcst'}


def test_text_atoms(make_audio):
    # Two values each, one not ASCII.
    fields = {field: [field + ' one', 'Ünïcode two'] for field in TEXT_ATOMS}
    atoms, tag = save(make_audio('song.m4a'), fields)
    assert {field: atoms[atom] for field, atom in TEXT_ATOMS.items()} == fields
    assert {field: tag[field] for field in TEXT_ATOMS} == fields


def test_number_atoms(make_audio):
    atoms, tag = save(make_audio('song.m4a'), {field: ['7'] for field in NUMBER_ATOMS})
    assert {field: atoms[atom] for field, atom in NUMBER_ATOMS.items()} == {field: [7] for field in NUMBER_ATOMS}
    assert {field: tag[field] for field in NUMBER_ATOMS} == {field: ['7'] for field in NUMBER_ATOMS}


@pytest.mark.parametrize(
    'value, stored, shown',
    [
        # "The flags (cpil, pgap, pcst) read 1 or 0 ...; 1 or Yes turns one on,
        # anything else off."
        ('1', True, '1'),
        ('0', False, '0'),
        ('Yes', True, '1'),
        ('No', False, '0'),
    ],
)
def test_flag_atoms(make_audio, value, stored, shown):
    atoms, tag = save(make_audio('song.m4a'), {field: [value] for field in FLAG_ATOMS})
    assert {field: atoms[atom] for field, atom in FLAG_ATOMS.items()} == {field: stored for field in FLAG_ATOMS}
    assert {field: tag[field] for field in FLAG_ATOMS} == {field: [shown] for field in FLAG_ATOMS}


def test_flag_off_in_the_file(make_audio):
    # A flag another program wrote off reads 0, and an edit keeps it.
    # Synthetic file.
    path = make_audio('song.m4a', title='Before')
    audio = mutagen.mp4.MP4(path)
    audio['cpil'] = False
    audio.save()
    atoms, tag = save(path, {'title': ['After']})
    assert (atoms['cpil'], tag['itunescompilationflag']) == (False, ['0'])


@pytest.mark.parametrize(
    'value, stored',
    [
        # "MP4 keeps lyrics as plain text, so a language and description in
        # front, as ID3 takes them (eng||Lyrics, eng|Description|Lyrics), aren't
        # saved." id3.txt: one '|' is the language and the lyrics.
        ('eng||Some lyrics', 'Some lyrics'),
        ('eng|Description|Some lyrics', 'Some lyrics'),
        ('eng|Some lyrics', 'Some lyrics'),
        ('Verse 1 | Chorus', 'Verse 1 | Chorus'),
    ],
)
def test_lyrics_as_plain_text(make_audio, value, stored):
    atoms, tag = save(make_audio('song.m4a'), {'unsyncedlyrics': [value]})
    assert (atoms['\xa9lyr'], tag['unsyncedlyrics']) == ([stored], [stored])


def test_track_and_its_total(make_audio):
    # "track and totaltracks share the trkn atom ... each a whole number"
    atoms, tag = save(make_audio('song.m4a'), {'track': ['3'], 'totaltracks': ['12']})
    assert atoms['trkn'] == [(3, 12)]
    assert (tag['track'], tag['totaltracks']) == (['3'], ['12'])
    # tags.txt, __total: the total.
    assert tag['__total'] == '12'


# The disc number is discnumber in ID3, APEv2 and WMA, in the tag sources,
# and in the docs' Tag->File and Autonumbering examples.


def test_disc_and_its_total(make_audio):
    atoms, tag = save(make_audio('song.m4a'), {'discnumber': ['1'], 'totaldiscs': ['2']})
    assert atoms['disk'] == [(1, 2)]
    assert (tag['discnumber'], tag['totaldiscs']) == (['1'], ['2'])


@pytest.mark.parametrize(
    'old, new, value, atom, stored',
    [
        ('artistsortorder', 'performersortorder', 'Sort', 'soar', ['Sort']),
        ('composersortorder', 'itunescomposersortorder', 'Sort', 'soco', ['Sort']),
        ('disc', 'discnumber', '1', 'disk', [(1, 0)]),
        ('lyrics', 'unsyncedlyrics', 'Words', '\xa9lyr', ['Words']),
        ('partofcompilation', 'itunescompilationflag', '1', 'cpil', True),
    ],
)
def test_old_names_still_write(make_audio, old, new, value, atom, stored):
    # tags.txt: "Some MP4 fields used to have names of their own, and writing
    # those still sets them", as actions saved for MP4 files may.
    atoms, tag = save(make_audio('song.m4a'), {old: [value]})
    assert (atoms[atom], tag[new]) == (stored, [value])


@pytest.mark.parametrize(
    'field, value, atom, stored, total_field',
    [
        # "writing track as 3/12, or disc as 1/2, sets both"
        ('track', '3/12', 'trkn', (3, 12), 'totaltracks'),
        ('discnumber', '1/2', 'disk', (1, 2), 'totaldiscs'),
    ],
)
def test_number_with_its_total(make_audio, field, value, atom, stored, total_field):
    atoms, tag = save(make_audio('song.m4a'), {field: [value]})
    assert atoms[atom] == [stored]
    assert (tag[field], tag[total_field]) == ([str(stored[0])], [str(stored[1])])


def test_freeform_atom(make_audio):
    # "Any MP4 atoms not in this list will be assumed to be freeform frames,
    # written using ':com.apple.iTunes:fieldname' as the atom."
    atoms, tag = save(make_audio('song.m4a'), {'mytag': ['one', 'Ünïcode two']})
    assert atoms['----:com.apple.iTunes:mytag'] == [b'one', 'Ünïcode two'.encode()]
    assert tag['mytag'] == ['one', 'Ünïcode two']


def test_freeform_name_beyond_latin1(make_audio):
    # tags.txt: "MP4's freeform ones are Latin-1"; a field whose name the
    # format can't take "isn't saved: puddletag reports it as it does a file
    # it can't write, and the file keeps its tags".
    path = make_audio('song.m4a', title='Song')
    tag = audioinfo.Tag(str(path))
    tag.update({'título': ['Latin-1'], '藏經': ['x']})
    with pytest.raises(OSError) as error:
        tag.save()
    assert '藏經' in error.value.strerror and 'MP4' in error.value.strerror
    assert dict(mutagen.mp4.MP4(path).tags) == {'\xa9nam': ['Song']}
    atoms, tag = save(path, {'título': ['Latin-1']})
    assert atoms['----:com.apple.iTunes:título'] == [b'Latin-1']


def add_atoms(path, atoms):
    audio = mutagen.mp4.MP4(path)
    audio.update(atoms)
    audio.save()


# Synthetic data that isn't UTF-8, as a program storing binary data writes it.
BINARY = {'----:com.apple.iTunes:BIN': [MP4FreeForm(b'\xff\xfe\x00', AtomDataType.IMPLICIT)]}


def test_save_keeps_a_freeform_atom_that_is_not_text(make_audio):
    # news.txt: "There was a pretty nasty bug where puddletag would remove any
    # unsupported tags. Sorry about that, hopefully you haven't lost any
    # priceless info because of it." Atom and data are synthetic.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, BINARY)
    tag = audioinfo.Tag(str(path))
    assert 'BIN' not in audioinfo.usertags(tag)

    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert ([(bytes(v), v.dataformat) for v in saved['----:com.apple.iTunes:BIN']], saved['\xa9nam']) == (
        [(b'\xff\xfe\x00', AtomDataType.IMPLICIT)],
        ['After'],
    )


SAME_NAME = {'----:com.apple.iTunes:FOO': [b'apple'], '----:org.example:FOO': [b'other']}


def test_save_keeps_freeform_atoms_of_the_same_name(make_audio):
    # news.txt: "There was a pretty nasty bug where puddletag would remove any
    # unsupported tags." The maintainer decided on 2026-11-10 that of several
    # atoms of one name puddletag shows the com.apple.iTunes one (the mean it
    # writes new fields under) and keeps the others as they are, not shown.
    # Synthetic values.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, SAME_NAME)
    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert (saved['----:com.apple.iTunes:FOO'], saved['----:org.example:FOO']) == ([b'apple'], [b'other'])
    assert audioinfo.Tag(str(path))['FOO'] == ['apple']


def test_edit_of_a_freeform_field_sharing_its_name_sticks(make_audio):
    # The maintainer decided on 2026-11-10 that the com.apple.iTunes atom is
    # the one shown and edited, and the other atoms of the name stay as they
    # are, whatever order the file keeps them in. Synthetic values.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, SAME_NAME)
    tag = audioinfo.Tag(str(path))
    tag.update({'FOO': ['New']})
    tag.save()

    def check():
        saved = mutagen.mp4.MP4(path).tags
        assert audioinfo.Tag(str(path))['FOO'] == ['New']
        assert (saved['----:com.apple.iTunes:FOO'], saved['----:org.example:FOO']) == ([b'New'], [b'other'])

    check()
    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()
    check()


def test_freeform_atoms_of_the_same_name_without_the_itunes_one(make_audio):
    # The maintainer decided on 2026-11-10 that without a com.apple.iTunes
    # atom puddletag shows the first by atom name and keeps the other, not
    # shown. Synthetic values.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, {'----:org.a:FOO': [b'a'], '----:org.b:FOO': [b'b']})
    tag = audioinfo.Tag(str(path))
    tag.update({'title': ['After']})
    tag.save()

    saved = mutagen.mp4.MP4(path).tags
    assert (saved['----:org.a:FOO'], saved['----:org.b:FOO']) == ([b'a'], [b'b'])
    assert audioinfo.Tag(str(path))['FOO'] == ['a']


def test_emptied_freeform_field_still_removed(make_audio):
    # Emptying a field removes its atom, and the atoms puddletag doesn't show
    # stay (news.txt: "would remove any unsupported tags. Sorry about that").
    # Atoms are synthetic.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, dict(BINARY, **{'----:com.apple.iTunes:MOOD': [b'Calm']}))
    tag = audioinfo.Tag(str(path))
    tag.update({'MOOD': []})
    tag.save()

    assert sorted(mutagen.mp4.MP4(path).tags.keys()) == ['----:com.apple.iTunes:BIN', '\xa9nam']


def test_remove_tag_removes_atoms_puddletag_does_not_show(make_audio):
    # menus.txt, Remove Tag: "Removes the tags of selected files. Note that
    # although this operation can be undone, the tag is not restored as it was
    # before: a new one is created, and only supported fields are restored."
    # The atom is synthetic.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, BINARY)

    audioinfo.Tag(str(path)).delete()

    assert not mutagen.mp4.MP4(path).tags


# Atoms and tag objects no other test reaches.


@pytest.mark.parametrize('value', ['0', '1', '2'])
def test_advisory_values(make_audio, value):
    # "tmpo and the iTunes IDs (akID, atID, cmID, cnID, geID, plID, rtng,
    # sfID, stik) take whole numbers." #945: the reporter sets clean and
    # explicit in an ALAC file; make_audio makes AAC, the atom is the same.
    atoms, tag = save(make_audio('song.m4a'), {'itunesadvisory': [value]})
    assert (atoms['rtng'], tag['itunesadvisory']) == ([int(value)], [value])


def test_number_atom_puddletag_does_not_map_still_shows(make_audio):
    # tags.txt: "Any MP4 atoms not in this list will be assumed to be freeform
    # frames"; #374 and #407 raised a traceback in mp4.py on an atom mutagen
    # keeps as an integer, so the file's own atoms must show by their names
    # and survive a save. tvsn (TV season) and hdvd (HD flag) with synthetic
    # values.
    path = make_audio('song.m4a', title='Before')
    add_atoms(path, {'hdvd': [1], 'tvsn': [3]})
    tag = audioinfo.Tag(str(path))
    assert (tag['tvsn'], tag['hdvd']) == (['3'], ['1'])

    atoms, tag = save(path, {'title': ['After']})
    assert atoms['tvsn'] == [3]


def test_one_string_value(make_audio):
    # "tmpo ... take[s] whole numbers." A value given as one string, not a
    # list, as update({'__total': '15'}) passes in test_file_info.py.
    # Synthetic values.
    atoms, tag = save(make_audio('song.m4a'), {'title': 'Song', 'bpm': '120'})
    assert (atoms['\xa9nam'], atoms['tmpo']) == (['Song'], [120])


def test_delete_cover_and_file_info(make_audio):
    # "__image: Refers to the album art present in the file." Plugins get
    # these Tag objects: deleting __image removes the covers on save, deleting
    # __length does nothing. Synthetic file.
    path = make_audio('song.m4a', title='Song')
    atoms, tag = save(path, {'__image': [FRONT]})
    assert 'covr' in atoms

    del tag['__image']
    del tag['__length']
    assert (tag.images, tag['__length']) == ([], '00:01')
    tag.save()
    assert 'covr' not in mutagen.mp4.MP4(path).tags


# What a value that isn't a number does to a number field.


@pytest.mark.parametrize(
    'field, first, bad, atom, stored, shown',
    [
        ('bpm', ['120'], ['x'], 'tmpo', [120], ['120']),
        ('bpm', ['120'], 'x', 'tmpo', [120], ['120']),
        ('track', ['3/12'], ['a/b'], 'trkn', [(3, 12)], ['3']),
    ],
)
def test_number_field_given_text_keeps_its_value(make_audio, field, first, bad, atom, stored, shown):
    # "tmpo and the iTunes IDs ... take whole numbers"; "each a whole number".
    # Synthetic values.
    path = make_audio('song.m4a')
    save(path, {field: first})
    atoms, tag = save(path, {field: bad})
    assert (atoms[atom], tag[field]) == (stored, shown)


def test_number_freeform_atom(make_audio):
    # news.txt: "There was a pretty nasty bug where puddletag would remove any
    # unsupported tags"; tags.txt: "Any MP4 atoms not in this list will be
    # assumed to be freeform frames". An atom that isn't text is kept as it is
    # and not shown. Atom and data are synthetic.
    path = make_audio('song.m4a', title='Before')
    atom = '----:com.apple.iTunes:NUM'
    add_atoms(path, {atom: [MP4FreeForm(b'\x00\x07', AtomDataType.INTEGER)]})
    assert 'NUM' not in audioinfo.usertags(audioinfo.Tag(str(path)))

    saved, _ = save(path, {'title': ['After']})
    assert [(bytes(v), v.dataformat) for v in saved[atom]] == [(b'\x00\x07', AtomDataType.INTEGER)]


@pytest.mark.parametrize(
    'atoms, shown, kept',
    [
        pytest.param(
            {'----:com.apple.iTunes:FOO': [b'upper'], '----:com.apple.iTunes:foo': [b'lower']},
            {'FOO': ['upper']},
            {'----:com.apple.iTunes:FOO': [b'upper'], '----:com.apple.iTunes:foo': [b'lower']},
            id='case',
        ),
        pytest.param(
            {'----:com.apple.iTunes:title': [b'Freeform']},
            {'title': ['Real']},
            {'----:com.apple.iTunes:title': [b'Freeform'], '\xa9nam': ['Real']},
            id='mapped',
        ),
    ],
)
def test_freeform_atoms_named_alike(make_audio, atoms, shown, kept):
    # news.txt: "There was a pretty nasty bug where puddletag would remove any
    # unsupported tags." The maintainer decided on 2026-11-10 that of atoms of
    # one name puddletag shows one and keeps the others untouched, and on
    # 2026-11-11 that names differing only by case are one name and that a
    # freeform atom named like a mapped field is kept and not shown.
    # Synthetic values.
    path = make_audio('song.m4a', title='Real')
    add_atoms(path, atoms)
    fields = audioinfo.usertags(audioinfo.Tag(str(path)))
    assert {k: v for k, v in fields.items() if k.lower() in {s.lower() for s in shown}} == shown

    saved, _ = save(path, {'album': ['A']})
    assert {atom: saved[atom] for atom in kept} == kept


def test_total_without_a_track(make_audio):
    # "__total: The number of tracks: ... or the totaltracks field in MP4
    # files, which keep the two apart. Can also be written to." With no track
    # nothing is written.
    # Synthetic value.
    path = make_audio('song.m4a', title='T')
    atoms, tag = save(path, {'__total': '12'})
    assert 'trkn' not in atoms
    assert ('track' in tag, 'totaltracks' in tag, tag['title']) == (False, False, ['T'])


@pytest.mark.parametrize('value', ['abc', ['abc']])
def test_total_given_text_keeps_both(make_audio, value):
    # "track and totaltracks share the trkn atom ... each a whole number";
    # "__total ... Can also be written to." Text is ignored, as in
    # test_number_field_given_text_keeps_its_value. Synthetic values.
    path = make_audio('song.m4a', tracknumber='3/12')
    atoms, tag = save(path, {'__total': value})
    assert atoms['trkn'] == [(3, 12)]
    assert (tag['track'], tag['__total']) == (['3'], '12')


def test_total_is_there_with_a_track(make_audio):
    # "__total: The number of tracks: ... or the totaltracks field in MP4
    # files, which keep the two apart." Synthetic values.
    atoms, tag = save(make_audio('song.m4a'), {'track': ['3'], 'totaltracks': ['12']})
    assert ('__total' in tag, tag.get('__total')) == (True, '12')


@pytest.mark.parametrize(
    'field, total, atom',
    [
        pytest.param('totaltracks', '12', 'trkn', id='tracks'),
        pytest.param('totaldiscs', '2', 'disk', id='discs'),
    ],
)
def test_total_alone_shows_no_track(make_audio, field, total, atom):
    # "track and totaltracks share the trkn atom ... each a whole number":
    # MP4 stores a missing number as 0. Synthetic values.
    atoms, tag = save(make_audio('song.m4a'), {field: [total]})
    number = {'totaltracks': 'track', 'totaldiscs': 'discnumber'}[field]
    assert atoms[atom] == [(0, int(total))]
    assert (number in tag, tag[field]) == (False, [total])


def test_number_without_a_total_shows_no_total(make_audio):
    # "track and totaltracks share the trkn atom ... each a whole number":
    # MP4 stores a missing total as 0, and a save keeps it. Synthetic values.
    path = make_audio('song.m4a')
    add_atoms(path, {'disk': [(1, 0)], 'trkn': [(3, 0)]})
    tag = audioinfo.Tag(str(path))
    assert (tag['track'], tag['discnumber']) == (['3'], ['1'])
    assert ('totaltracks' in tag, 'totaldiscs' in tag, '__total' in tag) == (False, False, False)

    atoms, _ = save(path, {'title': ['After']})
    assert (atoms['trkn'], atoms['disk']) == ([(3, 0)], [(1, 0)])


@pytest.mark.parametrize(
    'field, value, atom, first, stored',
    [
        pytest.param('discnumber', ['2/'], 'disk', (1, 3), (2, 3), id='disc'),
        pytest.param('track', ['5/'], 'trkn', (3, 12), (5, 12), id='track'),
        pytest.param('track', ['5/'], 'trkn', (3, 0), (5, 0), id='track without a total'),
    ],
)
def test_number_with_nothing_after_the_slash(make_audio, field, value, atom, first, stored):
    # "writing track as 3/12, or discnumber as 1/2, sets both." The docs don't
    # say what 5/ does; the maintainer's call is that the number is written and
    # the total stays, as when 5 is written. Synthetic values.
    path = make_audio('song.m4a')
    add_atoms(path, {atom: [first]})
    atoms, _ = save(path, {field: value})
    assert atoms[atom] == [stored]


@pytest.mark.parametrize(
    'field, total_field, atom',
    [
        pytest.param('discnumber', 'totaldiscs', 'disk', id='discs'),
        pytest.param('track', 'totaltracks', 'trkn', id='tracks'),
    ],
)
def test_every_number_kept_with_one_total(make_audio, field, total_field, atom):
    # "Multiple-valued fields are shown like value1\value2. Enter a value
    # like that and puddletag will assume you want some multiple values."
    # MP4 stores a missing total as 0. Synthetic values.
    atoms, tag = save(make_audio('song.m4a'), {field: ['3', '4'], total_field: ['12']})
    assert atoms[atom] == [(3, 12), (4, 0)]
    assert (tag[field], tag[total_field]) == (['3', '4'], ['12'])


# Minimal 1x1 images, as bytes: Qt can't write GIF.
GIF = (
    b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,'
    b'\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
)
BMP = (
    b'BM'
    + struct.pack('<IHHI', 58, 0, 0, 54)
    + struct.pack('<IiiHHIIiiII', 40, 1, 1, 1, 24, 0, 4, 2835, 2835, 0, 0)
    + b'\x00\x00\x00\x00'
)


@pytest.mark.parametrize(
    'data, mime, format',
    [
        pytest.param(GIF, 'image/gif', AtomDataType.GIF, id='gif'),
        pytest.param(BMP, 'image/bmp', AtomDataType.BMP, id='bmp'),
    ],
)
def test_cover_of_another_image_type(make_audio, data, mime, format):
    # "MP4 tags also support multiple pictures per file, but not setting
    # descriptions." Synthetic images.
    path = make_audio('song.m4a')
    atoms, tag = save(path, {'__image': [{'data': data, 'mime': mime}]})
    # mutagen reads any type but JPEG and PNG back as JPEG, so look at the file.
    assert b'data' + struct.pack('>2I', format, 0) + data in path.read_bytes()
    assert (bytes(atoms['covr'][0]), tag.images[0]['mime']) == (data, mime)


def test_copy_of_a_tag(make_audio):
    # What actions and tag sources run on is a copy of a tag; it must be the
    # same kind of tag. Synthetic file.
    path = make_audio('song.m4a', title='Before')
    save(path, {'__image': [FRONT]})
    tag = audioinfo.Tag(str(path))
    twin = copy.deepcopy(tag)
    twin.update({'title': ['Copy']})
    assert (tag['title'], twin['title']) == (['Before'], ['Copy'])
    assert twin.images == tag.images
    assert twin.info == tag.info
