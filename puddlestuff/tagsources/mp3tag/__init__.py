import html
import logging
import ntpath
import os
import re
import time
import urllib.parse
from copy import deepcopy

from pyparsing import Combine, Optional, QuotedString, Word, ZeroOrMore, nums, printables
from PyQt6.QtCore import QT_TRANSLATE_NOOP

from puddlestuff import constants, findfunc, messages
from puddlestuff.audioinfo.util import CaselessDict
from puddlestuff.constants import CHECKBOX
from puddlestuff.functions import format_value
from puddlestuff.tagsources import RetrievalError, get_encoding, retrieve_cover, set_status, urlopen, write_log
from puddlestuff.translations import translate
from puddlestuff.util import convert_dict as _convert_dict

from .funcs import FUNCTIONS
from .patterns import Matcher


class ParseError(Exception):
    pass


def unquote(s, loc, tok):
    """Doing this manually, because QuotedString's method removes \'s from
    regular expressions."""
    tok = tok.pop()[1:-1]
    return tok.replace('\\"', '"')


def getnum(s, l, t):
    return int(''.join(t))


STRING = QuotedString('"', '\\', unquote_results=False).set_parse_action(unquote)
NUMBER = Combine(Optional('-') + Word(nums)).set_parse_action(getnum)
COVER = '#cover-url'

ARGUMENT = STRING | NUMBER
ARGUMENT.ignore('#' + ZeroOrMore(Word(printables)))

MTAG_KEYS = {'_length': '__length', '_url': '#url', 'coverurl': COVER, 'publisher': 'label', 'track temp': 'track'}

# Seconds a script may loop over one page. A page takes well under one.
PAGE_TIME = 30

# Seconds a script's regular expression may search one line.
MATCH_TIME = 10

# The most MB a debug file grows to, unless the script says.
DEBUG_MB = 10


def convert_entities(s):
    return html.unescape(s)


def convert_value(value):
    value = [_f for _f in (z.strip() for z in value.split('|')) if _f]
    value = [convert_entities(v.replace('\\r\\n', '\n')) for v in value]
    if len(value) == 1:
        return value[0]
    return value


def convert_dict(d, keys=MTAG_KEYS):
    d = dict((i, z) for i, z in ((k.lower(), convert_value(v)) for k, v in d.items()) if z)
    return _convert_dict(d, keys)


def decode_page(data):
    """A downloaded page as text: UTF-8, unless its XML declaration or a
    meta tag names another encoding. Bytes that don't decode become U+FFFD."""
    text = data.decode('utf-8', 'replace')
    encoding = get_encoding(text)
    if not encoding:
        meta = re.search(r'<meta\s[^>]*?charset\s*=\s*["\']?([\w.:-]+)', text, re.I)
        encoding = meta and meta.group(1)
    if encoding:
        try:
            return data.decode(encoding, 'replace')
        except LookupError:
            pass
    return data.decode('utf-8', 'replace')


def missing_key_reason(idents):
    """Why a script with these header keys can't load, or None."""
    if 'name' not in idents:
        return translate('Mp3tag', 'no [Name] line')
    if 'parserscriptalbum' not in idents:
        return translate('Mp3tag', 'no [ParserScriptAlbum] section')
    if 'parserscriptindex' in idents:
        if 'indexurl' not in idents:
            return translate('Mp3tag', 'no [IndexUrl] line, which [ParserScriptIndex] needs')
        if 'indexformat' not in idents:
            return translate('Mp3tag', 'no [IndexFormat] line, which [ParserScriptIndex] needs')


def find_idents(lines):
    ident_lines = {}
    idents = {}
    for i, line in enumerate(lines):
        line = line.strip()
        if line.startswith('['):
            try:
                name, value = parse_ident(line)
            except AttributeError:
                raise ParseError(
                    translate('Mp3tag', 'line {} is not a [Key]=value line: {}').format(i + 1, line)
                ) from None
            idents[name.lower()] = value
            ident_lines[i] = name.lower()
        elif not line or line.startswith('#'):
            continue

    reason = missing_key_reason(idents)
    if reason:
        if 'include' in idents:
            reason = translate('Mp3tag', '[Include] is not supported ({})').format(idents['include'])
        raise ParseError(reason)

    values = sorted(ident_lines)
    max_val = max(values)
    for i, (lineno, ident) in enumerate(sorted(ident_lines.items())):
        if ident == 'parserscriptindex':
            if lineno < max_val:
                search_source = (lineno, lines[lineno + 1 : values[i + 1]])
            else:
                search_source = (lineno, lines[lineno + 1 :])
        elif ident == 'parserscriptalbum':
            if lineno < max_val:
                album_source = (lineno, lines[lineno + 1 : values[i + 1]])
            else:
                album_source = (lineno, lines[lineno + 1 :])

    try:
        offset = search_source[0]

        # Adding 2 to offset, because it's needed. I'm to lazy to go search for
        # why it is so.
        search_source = [(offset + i + 2, s) for i, s in enumerate(search_source[1])]
    except UnboundLocalError:
        search_source = None

    offset = album_source[0]
    album_source = [(offset + i + 2, s) for i, s in enumerate(album_source[1])]

    parser = lambda arg: parse_func(*arg)
    if search_source is not None:
        search_source = [_f for _f in map(parser, search_source) if _f]
    return (idents, search_source, [_f for _f in map(parser, album_source) if _f])


def open_script(filename):
    try:
        with open(filename, encoding='utf-8-sig') as f:
            lines = f.readlines()
    except UnicodeDecodeError:
        raise ParseError(translate('Mp3tag', 'not UTF-8 text')) from None
    idents, search, album = find_idents(lines)
    return idents, search, album


def parse_album_page(page, album_source, url=None):
    cursor = Cursor(page, album_source)
    cursor.url = url
    cursor.parse_page()

    # Text said before any OutputTo has no field to go to.
    outputs = {k.lower(): v for k, v in cursor.album.items() if k}
    if 'tracks' in outputs:
        outputs['title'] = f'{outputs.pop("tracks")}{outputs.get("title", "")}'

    info = {}
    per_track = {}
    for field, text in outputs.items():
        values = [z.strip() for z in text.split('|') if z.strip()]
        if field != 'coverurl' and (field == 'title' or len(values) > 1):
            per_track[field] = values
        else:
            info[field] = text
    info = convert_dict(info)

    tracks = [
        {field: values[i] for field, values in per_track.items() if i < len(values)}
        for i in range(max(map(len, per_track.values()), default=0))
    ]
    return (info, [_f for _f in map(convert_dict, tracks) if _f])


def parse_func(lineno, line):
    line = line.strip()
    if not line:
        return

    funcname = line.split(None, 1)[0].strip()
    arg_string = line[len(funcname) :]
    args = (z[0] for z in ARGUMENT.search_string(arg_string).as_list())
    args = [i.replace('\\\\', '\\') if isinstance(i, str) else i for i in args]
    if funcname and not funcname.startswith('#'):
        if funcname.lower() not in FUNCTIONS:
            raise ParseError(
                translate('Mp3tag', "line {} uses a command puddletag doesn't have: {}").format(lineno, funcname)
            )
        return funcname.lower(), lineno, args


def parse_ident(line):
    ident, value = re.search(r'^\[(\w+)\]=(.*)$', line).groups()
    return ident, value


def parse_search_page(indexformat, page, search_source, url=None):
    fields = [z[1:-1] for z in indexformat.split('|')]
    cursor = Cursor(page, search_source)
    cursor.url = url
    cursor.parse_page()

    values = cursor.cache.split('\n')
    albums = []
    for cached in values:
        values = [z.strip() for z in cached.split('|')]
        album = dict(list(zip(fields, values)))
        albums.append(album)
    return [_f for _f in map(convert_dict, albums) if _f]


class Cursor:
    def __init__(self, text, source_lines):
        self.text = text
        self.all_lines = [f'{z} ' for z in text.split('\n')] + [' ']
        self.lineno = 0
        self.charno = 0
        self.cache = ''
        self.source = source_lines
        self.debug = False
        self.debug_file = None
        self._field = ''
        self.album = CaselessDict()
        self.passes = {}
        self.stop = False
        self.url = None
        self.matcher = Matcher()

    def open_debug_file(self, filename, megabytes=None):
        """Starts Debug's file, empty, in MP3TAG_DEBUGDIR. As in Mp3tag only
        the file's name counts, whatever folder comes with it."""
        self.debug_file = None
        if not filename:
            return
        # ntpath: scripts give Windows paths, and it splits at / too.
        name = ntpath.basename(filename)
        if name in ('', '.', '..'):
            name = 'DEBUG.OUT'
        self.debug_file = os.path.join(constants.MP3TAG_DEBUGDIR, name)
        self._debug_mb = megabytes if isinstance(megabytes, int) and megabytes > 0 else DEBUG_MB
        self._debug_room = self._debug_mb * 1024 * 1024
        self._write_debug('wb', b'')

    def _write_debug(self, mode, data):
        try:
            os.makedirs(constants.MP3TAG_DEBUGDIR, exist_ok=True)
            with open(self.debug_file, mode) as f:
                f.write(data)
        except OSError as e:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', "Couldn't write the debug file %s: %s"),
                self.debug_file,
                messages.reason(e),
                exc_info=e,
                extra={'expected': messages.expected(e)},
            )
            self.debug = False

    @property
    def field(self):
        return self._field

    @field.setter
    def field(self, value):
        self.album[self._field] = self.cache
        self.cache = self.album.get(value, '')
        self._field = value

    @property
    def lineno(self):
        return self._lineno

    @lineno.setter
    def lineno(self, value):
        self._lineno = value
        try:
            self._line = self.all_lines[self.lineno].strip()
        except IndexError:
            self.stop = True

    @property
    def line(self):
        return self._line

    @line.setter
    def line(self, value):
        # Written back, so a change to the line outlasts moving the pointer.
        self._line = value
        self.all_lines[self.lineno] = value

    @property
    def lines(self):
        return self.all_lines[self.lineno :]

    def log(self, text):
        if not self.debug:
            return
        if not self.debug_file:
            logging.debug('%s', text)
            return
        if self._debug_room <= 0:
            return
        data = f'\n{text}'.encode()
        self._debug_room -= len(data)
        if self._debug_room <= 0:
            data = f"\nThis file reached {self._debug_mb} MB: the rest isn't written to it\n".encode()
        self._write_debug('ab', data)

    def check_time(self):
        """For While, the only command that goes back."""
        if time.monotonic() > self.deadline:
            raise RetrievalError(
                translate(
                    'Mp3tag',
                    'The loop that ends at line {} of the script was still running after {} seconds. '
                    'It may never end, so puddletag stopped it.',
                ).format(self.source[self.cmd_index][1], PAGE_TIME)
            )

    def parse_page(self):
        self.next_cmd = 0
        self.cmd_index = 0
        self.deadline = time.monotonic() + PAGE_TIME

        try:
            while (not self.stop) and (self.next_cmd < len(self.source)):
                self.log(str(self.album))
                cmd, lineno, args = self.source[self.cmd_index]

                self.log(str(self.source[self.cmd_index]))

                # if lineno == 106 or lineno == 108:
                # pdb.set_trace()
                # i += 1
                # print cmd, lineno, args

                # if lineno >= 436:
                # print self.cache
                # pdb.set_trace()

                if not FUNCTIONS[cmd](self, *args):
                    self.next_cmd += 1

                self.cmd_index = self.next_cmd
        finally:
            self.matcher.close()

        self.album[self.field] = self.cache
        self.stop = False

    def matches(self, pattern, text):
        """Matcher.find for the command being run, with a RetrievalError that
        names its line."""
        lineno = self.source[self.cmd_index][1]
        try:
            return self.matcher.find(MATCH_TIME, pattern, text)
        except TimeoutError:
            raise RetrievalError(
                translate(
                    'Mp3tag',
                    'The regular expression on line {} of the script was still searching after {} seconds, '
                    'so puddletag stopped it.',
                ).format(lineno, MATCH_TIME)
            ) from None
        except ValueError as e:
            raise RetrievalError(
                translate('Mp3tag', "The regular expression on line {} of the script can't be used: {}").format(
                    lineno, e
                )
            ) from e


class Mp3TagSource:
    def __init__(self, idents, search_source, album_source):

        self._get_cover = True
        self.preferences = [[translate('Mp3tag', 'Retrieve Covers'), CHECKBOX, self._get_cover, 'Retrieve Covers']]

        self.search_source = search_source
        self.album_source = album_source
        self._search_base = idents['indexurl'] if search_source else ''
        self._separator = idents.get('wordseparator', idents.get('wordseperator', '+'))
        self.searchby = idents.get('searchby', '')
        fields = re.findall(r'%(\w+)%', self.searchby)
        self.group_by = ['album' if '$' in self.searchby or not fields else fields[0], None]
        self.name = f'{idents["name"]} [M]'
        self.indexformat = idents['indexformat'] if search_source else ''
        self.album_url = idents.get('albumurl', '')
        self.tooltip = translate(
            'Mp3tag',
            '<p>Enter search keywords here. If empty, the selected files are used.<br /><br />'
            'Searches are done by <b>{}</b></p>',
        ).format(self.searchby)

    def applyPrefs(self, args):
        self._get_cover = args[0]

    def keyword_search(self, text):
        return self.search(text)

    def search(self, artist, files=None):
        if files is None:
            return self._search(artist)

        if not self.searchby:
            raise RetrievalError(
                translate('Mp3tag', 'This script has no [SearchBy] line. Type the search in the Search box.')
            )
        if '||' in self.searchby:
            raise RetrievalError(
                translate(
                    'Mp3tag',
                    "[SearchBy] with several search fields (||) isn't supported. Type the search in the Search box.",
                )
            )

        if re.fullmatch(r'%\w+%', self.searchby):
            # The group's key is the field's value, and is what the caller
            # wants searched (it retries with a shorter one).
            values = [artist]
        else:
            try:
                values = [format_value(f, self.searchby) for f in files]
            except findfunc.ParseError as e:
                raise RetrievalError(
                    translate(
                        'Mp3tag',
                        "[SearchBy] uses a function puddletag doesn't have ({}). Type the search in the Search box.",
                    ).format(e)
                ) from e

        ret = []
        for value in dict.fromkeys(v for v in values if v and v.strip()):
            ret.extend(self._search(value))
        return ret

    def _search(self, keywords):
        keywords = self._separator.join(urllib.parse.quote(word, safe='') for word in keywords.split())

        if self.search_source is None:
            album = self.retrieve(keywords)
            return [album] if album else []

        url = self._search_base.replace('%s', keywords)

        write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving search page: %s'), url)
        set_status(translate('Mp3tag', 'Retrieving search page...'))
        page = decode_page(urlopen(url))

        write_log(QT_TRANSLATE_NOOP('Messages', 'Parsing search page.'))
        set_status(translate('Mp3tag', 'Parsing search page...'))
        infos = parse_search_page(self.indexformat, page, self.search_source, url)
        return [(info, []) for info in infos]

    def retrieve(self, info):
        if isinstance(info, str):
            text = info.replace(' ', self._separator)
            info = {}
        else:
            info = deepcopy(info)
            text = info['#url']

        if '%s' in self.album_url:
            url = self.album_url.replace('%s', text)
        else:
            url = f'{self.album_url}{text}'

        info['#url'] = url

        write_log(QT_TRANSLATE_NOOP('Messages', 'Retrieving album page: %s'), url)
        set_status(translate('Mp3tag', 'Retrieving album page...'))
        page = decode_page(urlopen(url))

        write_log(QT_TRANSLATE_NOOP('Messages', 'Parsing album page.'))
        set_status(translate('Mp3tag', 'Parsing album page...'))
        new_info, tracks = parse_album_page(page, self.album_source, url)
        info.update(dict((k, v) for k, v in new_info.items() if v))

        if self._get_cover and COVER in info:
            addresses = info[COVER]
            if isinstance(addresses, str):
                addresses = [addresses]
            images = []
            for address in addresses:
                try:
                    images += retrieve_cover(address)['__image']
                except RetrievalError as e:
                    write_log(QT_TRANSLATE_NOOP('Messages', "Couldn't retrieve the cover: %s"), e)
            if images:
                info['__image'] = images
        if not tracks:
            tracks = None
        return info, tracks
