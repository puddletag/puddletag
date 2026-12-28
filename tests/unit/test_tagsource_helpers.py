"""The helpers every tag source shares (puddlestuff/tagsources/__init__.py):
downloading a page and a cover, the names plugins import from there, and
reading the search box, the files' ids and a page's encoding.

The docs' example tag source plugin (docs/source/tagsource_plugin) asks
plugins to "use puddlestuff.tagsources.urlopen instead of the generic urllib
functions ... Pass it your url and it'll return your data". Pages come from
the local web server (tests/conftest.py); every page and address here is
synthetic.
"""

import pytest

from puddlestuff import http, tagsources
from puddlestuff.audioinfo import DATA
from puddlestuff.tagsources import RetrievalError, find_id, get_encoding, parse_searchstring

# Downloading a page ----------------------------------------------------------


def test_urlopen_returns_the_page(web_server):
    # Example plugin: "Pass it your url and it'll return your data."
    web_server.add('/page', b'Synthetic page')
    assert tagsources.urlopen(web_server.url + '/page') == b'Synthetic page'


def test_retrieve_cover_returns_the_image(web_server):
    # Example plugin: "'__image', a list of dictionaries with the following
    # keys (all from puddlestuff.audioinfo): DATA: Required. The image's
    # data."
    web_server.add('/cover.jpg', b'synthetic image', content_type='image/jpeg')
    assert tagsources.retrieve_cover(web_server.url + '/cover.jpg') == {'__image': [{DATA: b'synthetic image'}]}


# Docs-silent: names 2.5.0 had in tagsources, which users' plugins may import.
def test_the_names_plugins_import_are_still_here():
    for name in ('RetrievalError', 'WebServiceError', 'get_useragent', 'iri_to_uri', 'set_useragent'):
        assert getattr(tagsources, name) is getattr(http, name)


# Reading the search box, the files' ids and a page's encoding ----------------


@pytest.mark.parametrize(
    ('text', 'pairs'),
    [
        pytest.param('Synthetic Band;Synthetic Album', [('Synthetic Band', 'Synthetic Album')], id='artist-and-album'),
        pytest.param('Synthetic Band;', [('Synthetic Band', '')], id='artist-only'),
        pytest.param(';Synthetic Album', [('', 'Synthetic Album')], id='album-only'),
        pytest.param('Band 1;Album 1|Band 2;Album 2', [('Band 1', 'Album 1'), ('Band 2', 'Album 2')], id='two-pairs'),
    ],
)
def test_search_text_gives_artist_and_album_pairs(text, pairs):
    """tagsources.txt: "enter the search string as **artist;album**",
    "**artist;**", "**;album**". The example plugin: "The format
    artist1;album1|artist2;album2 should be accepted. Use the
    parse_searchstring method to separate text into a list of artist album
    pairs as in: [(artist1, album1), (artist2, album2)]"."""
    assert parse_searchstring(text) == pairs


def test_find_id_returns_the_id_the_files_carry():
    """tagsources.txt: "each album among the selected files is retrieved by
    the release id its files carry: in the field the tag source's **Field to
    use for discogs_id** preference names (**discogs_id** unless changed), or
    else in **discogs_r_id**". The example plugin: "values are usually lists
    and "builtin" values are strings"."""
    tracks = [{'title': ['One']}, {'discogs_id': ['249504'], 'title': ['Two']}]
    assert find_id(tracks, 'discogs_id') == '249504'
    # No file carries it, so Discogs tries the other field.
    assert find_id(tracks, 'discogs_r_id') is None
    # Synthetic field name: any field holding a string.
    assert find_id([{'__id': '7'}], '__id') == '7'


@pytest.mark.parametrize(
    ('page', 'encoding'),
    [
        pytest.param('<?xml version="1.0" encoding="ISO-8859-1"?><a/>', 'ISO-8859-1', id='double-quotes'),
        pytest.param("<?xml version='1.0' encoding='windows-1252'?><a/>", 'windows-1252', id='single-quotes'),
        pytest.param('<?xml version="1.0" encoding = "UTF-16" ?><a/>', 'UTF-16', id='spaces-around-equals'),
        pytest.param('<?xml version="1.0"?><a/>', None, id='no-encoding'),
        pytest.param('<html><body>Synthetic</body></html>', None, id='no-declaration'),
    ],
)
def test_encoding_named_by_the_xml_declaration(page, encoding):
    """XML 1.0, sections 2.8 and 4.3.3: `EncodingDecl ::= S 'encoding' Eq
    ('"' EncName '"' | "'" EncName "'")` and `Eq ::= S? '=' S?`. A page
    without the declaration, or whose declaration names no encoding, has none
    (synthetic pages)."""
    assert get_encoding(page) == encoding


@pytest.mark.parametrize(
    ('text', 'pairs'),
    [
        pytest.param(' Band ; Album ', [('Band', 'Album')], id='spaces-around'),
        pytest.param('', [], id='empty'),
        pytest.param('Band;Album|', [('Band', 'Album')], id='trailing-bar'),
    ],
)
def test_search_text_edge_cases(text, pairs):
    """tagsources.txt: "enter the search string as **artist;album**". Edge
    cases of the box's text are synthetic."""
    assert parse_searchstring(text) == pairs


@pytest.mark.parametrize(
    'text',
    [
        pytest.param('Synthetic Album', id='album-only-without-semicolon'),
        pytest.param('A;B;C', id='three-parts'),
    ],
)
def test_search_text_without_a_pair_is_an_error(text):
    """tagsources.txt: "Anything else is searched as an album title."
    MusicBrainz catches this error to do so (synthetic texts)."""
    with pytest.raises(RetrievalError, match='^<b>Error parsing artist/album combinations\\.</b>$'):
        parse_searchstring(text)


@pytest.mark.parametrize(
    'value',
    [
        pytest.param([''], id='empty-string'),
        pytest.param([], id='empty-list'),
    ],
)
def test_find_id_skips_a_file_without_a_value(value):
    """tagsources.txt: "each album among the selected files is retrieved by
    the release id its files carry". A file with an empty field carries none
    (synthetic)."""
    tracks = [{'discogs_id': value}, {'discogs_id': ['249504']}]
    assert find_id(tracks, 'discogs_id') == '249504'


def test_find_id_without_a_field_is_none():
    """An emptied Field to use for discogs_id preference names no field
    (synthetic)."""
    assert find_id([{'discogs_id': ['249504']}], '') is None


def test_encoding_declared_over_two_lines():
    """XML 1.0, section 2.3: `S` includes line feeds (#xA), so a line break
    may separate the declaration's parts (synthetic page)."""
    page = '<?xml version="1.0"\nencoding="ISO-8859-1"?><a/>'
    assert get_encoding(page) == 'ISO-8859-1'


def test_encoding_of_a_page_without_one_is_the_default():
    """A page naming no encoding gets the caller's default (synthetic)."""
    assert get_encoding('<a/>', default='utf-8') == 'utf-8'
