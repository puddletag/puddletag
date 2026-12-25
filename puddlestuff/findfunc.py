import json
import logging
import math
import os
import re
import traceback
from copy import deepcopy
from decimal import MAX_EMAX, MIN_ETINY, Decimal, InvalidOperation, Overflow
from functools import partial

from pyparsing import (
    CharsNotIn,
    Combine,
    DelimitedList,
    Literal,
    OneOrMore,
    ParserElement,
    QuotedString,
    Word,
    alphanums,
)
from PyQt6.QtCore import QT_TRANSLATE_NOOP

from . import audioinfo
from .constants import CHECKBOX, PLUGINDIR, SEPARATOR, SPINBOX, SYNTAX_ARG_ERROR, SYNTAX_ERROR
from .funcprint import pprint
from .puddleobjects import PuddleConfig
from .util import PluginFunction, to_list, to_string, translate

numtimes = 0
stringtags = audioinfo.stringtags

NOT_ALL = audioinfo.INFOTAGS + ['__image']
FILETAGS = audioinfo.FILETAGS
FUNC_NAME = 'func_name'
FIELDS = 'fields'
FUNC_MODULE = 'module'
ARGS = 'arguments'
KEYWORD_ARGS = set(['tags', 'm_tags', 'r_tags', 'state'])
# What may follow a quote that ends a function's argument.
_ARG_END = re.compile(r'\s*[,)]')
# A path separator the pattern writes inside a function, kept apart from
# one in a field's value (dropped) until the whole pattern is parsed.
_PATH_SEP_MARK = '\0'
# Characters that stand for a regex's groups, or for Text to Tag's tokens, in
# a script until its fields are filled in, so that nothing in their text is
# read as script. They are UTF-16's high surrogates, which no text has.
GROUP_MARKS = [chr(c) for c in range(0xD800, 0xDC00)]
_GROUP_MARK = re.compile('[\ud800-\udbff]')


ParserElement.enable_packrat()


class ParseError(Exception):
    def __init__(self, message):
        Exception.__init__(self, message)
        self.message = message


class FuncError(ParseError):
    pass


from .functions import functions, no_fields


def arglen_error(e, passed, function, to_raise=True):
    # Only the parameters a user types count, not the ones the program fills.
    allnames = function.__code__.co_varnames[: function.__code__.co_argcount]
    default_len = len(function.__defaults__) if function.__defaults__ else 0
    optional = allnames[len(allnames) - default_len :]
    minimum = len([v for v in allnames if v not in KEYWORD_ARGS and v not in optional])
    args_len = len([k for k in passed if k not in KEYWORD_ARGS])
    if args_len >= minimum:
        raise e
    if minimum == 1:
        # One argument expected means none was given.
        message = translate('Functions', 'At least 1 argument expected. 0 given.')
    else:
        message = translate('Functions', 'At least %n arguments expected. {} given.', None, minimum).format(args_len)
    if to_raise:
        raise ParseError(message)
    else:
        return message


_CALL_START = re.compile(r'\$(\w+)\(')
_PATTERN_FIELD = re.compile(r'%([A-Za-z0-9_]+)%')  # the fields filenametotag matches
_NAMED_FIELD = re.compile(r'%[^\W\d][^%]*%')


def is_pattern(text):
    """Whether text, typed where a field's name goes, is a pattern: it holds
    a %field% or calls a function. A real field can have nearly any name, so
    a lone %, $ or ( isn't enough, nor is an encoded space (%20)."""
    return bool(_NAMED_FIELD.search(text)) or any(name in functions for name in _CALL_START.findall(text))


def _call_end(s, i):
    """Index just past the ) closing the call whose arguments start at i,
    or None if it isn't closed."""
    depth, in_quote = 1, False
    while i < len(s):
        c = s[i]
        if c == '\\':
            i += 2
            continue
        if c == '"':
            in_quote = not in_quote
        elif not in_quote and c in '()':
            depth += 1 if c == '(' else -1
            if not depth:
                return i + 1
        i += 1
    return None


def _calls_as_fields(pattern):
    """File->Tag can't run a function backwards, so a call matches any text.
    A call with one field in it, e.g. $num(%track%,2), puts that text in
    the field; any other call is a %dummy%."""
    parts, i = [], 0
    for call in _CALL_START.finditer(pattern):
        if call.start() < i or call.group(1) not in functions:
            continue
        end = _call_end(pattern, call.end())
        if end is None:
            continue
        fields = set(_PATTERN_FIELD.findall(pattern, call.end(), end))
        field = fields.pop() if len(fields) == 1 else 'dummy'
        parts += [pattern[i : call.start()], f'%{field}%']
        i = end
    return f'{"".join(parts)}{pattern[i:]}'


def filenametotag(pattern, filename, checkext=False, split_dirs=True):
    """Retrieves tag values from your filename
    pattern is the rule with which to extract
    the tags from filename. Which does not have to
    be an existing file. Returns a dictionary with
    elements {tag:value} on success.
    If checkext=True, then the extension of the filename
    is included during the extraction process.

    E.g. if you want to retrieve a tags according to
    >>>pattern = "%artist% - %track% - %title%"
    You set a dictionary like so...
    >>>filename = "Mr. Jones - 123 - Title of a song"
    >>>filenametotag(pattern,filename)
    {"artist":"Mr. Jones", "track":"123","title":"Title of a song"}
    If checkext = True then filenametotag just operates on the
    filename and not the extension of the filename.

    E.g.
    >>>filename = "Mr. Jones - 123 - Title of a song.mp3"
    >>>filenametotag(pattern,filename)
    {"artist":"Mr. Jones", "track":"123","title":"Title of a song.mp3"}
    >>>filenametotag(pattern,filename, True)
    {"artist":"Mr. Jones", "track":"123","title":"Title of a song"}

    None is the returned if the pattern does not match the filename."""

    if checkext:
        filename = os.path.splitext(filename)[0]

    e = Combine(Literal('%').suppress() + OneOrMore(Word(f'{alphanums}_')) + Literal('%').suppress())
    patterns = [_f for _f in _calls_as_fields(pattern).split('/') if _f]
    if split_dirs:
        filenames = filename.split('/')[-len(patterns) :]
    else:
        filenames = [filename]
    mydict = {}
    for number, (pattern, filename) in enumerate(zip(patterns, filenames), 1):
        new_fields = tagtotag(pattern, filename, e)
        # '' is a part with fields that doesn't match; None a part without
        # fields, which must then be the folder's name.
        if new_fields == '':
            return {}
        if new_fields is None and number < len(patterns) and pattern != filename:
            return {}
        if not new_fields:
            continue
        for key in new_fields:
            if key in mydict:
                mydict[key] += new_fields[key]
            else:
                mydict[key] = new_fields[key]
    if mydict:
        if 'dummy' in mydict:
            del mydict['dummy']
        return mydict
    return {}


def load_macro_info(filename):
    known = {}
    for function in functions.values():
        wrapped = function.function if isinstance(function, PluginFunction) else function
        known[(wrapped.__module__, wrapped.__name__)] = function
    cparser = PuddleConfig(filename)
    funcs = []
    name = cparser.get('info', 'name', '')

    key_type = lambda text: int(text) if text.isdigit() else text.lower()
    get_func_index = lambda key: [key_type(c) for c in re.split('([0-9]+)', key)]

    position = 0
    for section in sorted(cparser.sections(), key=get_func_index):
        if section.startswith('Func'):
            position += 1
            get = partial(cparser.get, section)
            func_name = get(FUNC_NAME, '')
            fields = get(FIELDS, [])
            func_module = get(FUNC_MODULE, '')
            arguments = get(ARGS, [])
            if (
                not isinstance(func_module, str)
                or not isinstance(func_name, str)
                or (func_module, func_name) not in known
            ):
                func = UnknownFunction(cparser.data[section])
            else:
                try:
                    func = Function(known[(func_module, func_name)], fields)
                    newargs = []
                    for i, (control, arg) in enumerate(zip(func.controls, arguments)):
                        if control == CHECKBOX:
                            if arg == False or arg == 'False':
                                newargs.append(False)
                            else:
                                newargs.append(True)
                        elif control == SPINBOX:
                            try:
                                newargs.append(int(arg))
                            except TypeError, ValueError:
                                newargs.append(int(func._getControls(index=0)[i][2]))
                        else:
                            newargs.append(arg)
                    if func.controls:
                        func.args = newargs
                    else:
                        func.args = arguments
                    func.section = deepcopy(cparser.data[section])
                except Exception as e:  # noqa: BLE001  a plugin's function can raise anything; UnknownFunction keeps it
                    func = UnknownFunction(
                        cparser.data[section], (traceback.format_exception_only(e)[-1].strip(), traceback.format_exc())
                    )
            if isinstance(func, UnknownFunction):
                func.action = name
                func.filename = filename
                func.position = position
                func.section_name = section
            funcs.append(func)
    return [funcs, name]


def get_function_arguments(funcname, func, arguments, reserved, fmt=True, *dicts):
    varnames = func.__code__.co_varnames[: func.__code__.co_argcount]

    # arguments will contain only a list of user supplied arguments
    # Eg. for the function $format(%artist%) the user will specify
    # only the %artist%, whereas calling the function requires
    # the tags in order to look it up.
    # This, and below replaces the tags with their corresponding order.

    topass = {}
    othervars = []

    key_args = set(KEYWORD_ARGS).union(reserved)

    for i, v in enumerate(varnames):
        if v in key_args:
            topass[v] = reserved[v]
        else:
            othervars.append(v)

    for no, (arg, param) in enumerate(zip(arguments, othervars)):
        if param.startswith('p_'):
            topass[param] = _fill_groups(arg, *dicts) if fmt else arg
        elif param.startswith('n_'):
            if fmt and isinstance(arg, str):
                arg = replacevars(arg, *dicts)
            try:
                if not math.isfinite(float(arg)):
                    raise ValueError(arg)
                number = Decimal(arg)
                # A Python without the C decimal module reads any exponent:
                # refuse what that module refuses, the same on every build.
                if number.as_tuple().exponent < MIN_ETINY or number.adjusted() > MAX_EMAX:
                    raise ValueError(arg)
                topass[param] = number
            except InvalidOperation, ValueError:
                raise ParseError(SYNTAX_ARG_ERROR.format(funcname, no + 1)) from None
        else:
            if isinstance(arg, str) and fmt:
                topass[param] = replacevars(arg, *dicts)
            else:
                topass[param] = arg

    return topass


def run_format_func(funcname, arguments, m_audio, s_audio=None, extra=None, state=None):
    """Runs the function function using the arguments specified from puddlestuff.functions.

    Arguments:
    funcname  -- String with the function name. Looked up using the
                 dictionary puddlestuff.functions.functions
    arguments -- List of arguments to pass to the function. Patterns
                 should not be evaluated. They'll be evaluated here.
    m_audio   -- Audio file containing multiple values per key.
                 Eg. {'artist': ['Artist1': 'Artist2']}

    Keyword Arguments
    s_audio -- Same as m_audio, but containing strings as values.
               Generated on each run unless also passed.
    extra -- Dictionary containing extra fields that are to be used
             when matching fields.
    state -- Dictionary that hold state. Like {'__count': 15}.
             Used by some functions in puddlestuff.functions

    """

    # Get function
    try:
        func = functions[funcname]
    except KeyError:
        raise ParseError(SYNTAX_ERROR.format(funcname, translate('Defaults', 'function does not exist.'))) from None

    # A script has no file to hand these, so it can't call them.
    if func in no_fields or (
        hasattr(func, '__code__') and 'r_tags' in func.__code__.co_varnames[: func.__code__.co_argcount]
    ):
        raise ParseError(SYNTAX_ERROR.format(funcname, translate('Defaults', 'function does not exist.')))

    extra = {} if extra is None else extra
    s_audio = stringtags(m_audio) if s_audio is None else s_audio

    reserved = {'tags': s_audio, 'm_tags': m_audio, 'state': state}
    dicts = [s_audio, extra, state]
    topass = get_function_arguments(funcname, func, arguments, reserved, True, *dicts)

    try:
        ret = func(**topass)
        if ret is None:
            return ''
        return ret
    except TypeError as e:
        message = SYNTAX_ERROR.format(funcname, arglen_error(e, topass, func, False))
        raise ParseError(message) from e
    except FuncError as e:
        message = SYNTAX_ERROR.format(funcname, e.message.replace(_PATH_SEP_MARK, '/'))
        raise ParseError(message) from e
    except InvalidOperation, Overflow, OverflowError:
        raise ParseError(SYNTAX_ERROR.format(funcname, translate('Functions', 'Number too large.'))) from None


def parsefunc(s, m_audio, s_audio=None, state=None, extra=None, ret_i=False, path_sep=None):
    """Parses format strings. Returns the parsed string.

    Arguments
    ---------
    s  -- *Unicode* format string. Eg. $replace(%artist%, name, surname)
    m_audio -- Audio file containing multiple values per key.
        Eg. {'artist': ['Artist1': 'Artist2']}

    Keyword Arguments
    s_audio -- Same as m_audio, but containing strings as values.
        Generated on each run unless also passed.
    extra -- Dictionary containing extra fields that are to be used
             when matching fields.
    state -- Dictionary that hold state. Like {'__count': 15}.
             Used by some functions in puddlestuff.functions

    >>> audio = {'artist': ['Artist1'], 'track':'10'}
    >>> parsefunc('%track% - %artist%', audio)
    Artist1 - 10
    >>> state = {'__count': '5'}
    >>> parsefunc('$num(%track%, 2)/$num(%__count%, 2). %artist%', audio,
    ... state = state)
    '05/05. Artist1'

    """

    # Yes I know this is a big ass function...but it works and I can't
    # see a way to split it without making it complicated.

    tokens = []
    token = []
    # List containing a function with it's arguments
    # Will look like ['replace', arg1, arg2, arg3]
    # functions get evaluated as soon as closing bracket found.
    func = []
    # Flag determining if current within a function. Used for making comma's
    # significant
    in_func = False
    in_quote = False
    # field_open == -1 if not current in the middle of processing a field
    # eg. %artist%. Otherwise contains the index in s that the field started.
    field_open = -1
    # Determine if next char should be escaped.
    escape = False

    s_audio = stringtags(m_audio) if s_audio is None else s_audio
    state = {} if state is None else state
    tags = s_audio.copy()
    tags.update(state)
    tags.update(extra if extra is not None else {})

    escape_chars = set('()$\\,')

    br_error = translate('Errors', 'No closing bracket found.')

    paths = []

    i = 0
    while 1:
        try:
            c = s[i]
        except IndexError:  # Parsing's done.
            if in_func:
                raise ParseError(SYNTAX_ERROR.format(func[0], br_error)) from None
            if token:
                tokens.append(replacevars(''.join(token), tags))
            break

        if (
            in_quote
            and in_func
            and c == '\\'
            and s[i + 1 : i + 2] == '"'
            and not _ARG_END.match(s, i + 2)
            and '"' in s[i + 2 :]
        ):
            # \" in quotes is a quote, unless it ends the argument (as
            # replacevars reads it) or no quote is left to close this one.
            token.append('\\"')
            i += 2
            continue
        elif c == '"' and not escape:
            if in_func:
                token.append(c)
            in_quote = not in_quote
        elif escape:
            token.append(c)
            escape = False
            i += 1
            continue
        elif in_quote:
            token.append(_PATH_SEP_MARK if path_sep and in_func and c == path_sep else c)
        elif c == '\\' and not escape:
            escape = True
            i += 1
            try:
                next_char = s[i]
            except IndexError:
                next_char = None

            if not in_func or (next_char not in escape_chars):
                token.append(c)
                escape = False
            continue
        elif c == '$' and not (escape or (field_open >= 0)):
            func_name = re.search(r'^\$(\w+)\(', s[i:])
            if not func_name:
                token.append(c)
                i += 1
                continue

            if in_func:
                func_parsed, offset = parsefunc(s[i:], m_audio, s_audio, state, extra, True, path_sep)
                token.append(func_parsed)
                i += offset + 1
                continue

            tokens.append(replacevars(''.join(token), tags))
            token = []
            func = []
            func_name = func_name.groups(0)[0]
            func.append(func_name)
            in_func = True
            i += len(func_name) + 1
        elif in_func and not in_quote and not token and c.isspace():
            # just increment counter
            pass
        elif c == ',' and in_func and not in_quote:
            func.append(''.join(token))
            token = []
        elif c == ')' and in_func:
            in_func = False
            if token or s[i - 1] == ',':
                func.append(''.join(token))

            func_parsed = run_format_func(func[0], func[1:], m_audio, s_audio, state=state, extra=extra)
            if ret_i:
                return func_parsed, i
            tokens.append(func_parsed)
            token = []
        elif path_sep and c == path_sep and in_func:
            token.append(_PATH_SEP_MARK)
        else:
            token.append(c)
            if path_sep and c == path_sep and not in_func:
                paths.append(len(f'{"".join(tokens)}{replacevars("".join(token), tags)}') - 1)
        escape = False
        i += 1

    if path_sep and not ret_i:
        text = ''.join(tokens)
        paths = sorted(paths + [i for i, c in enumerate(text) if c == _PATH_SEP_MARK])
        return paths, text.replace(_PATH_SEP_MARK, path_sep)
    else:
        return ''.join(tokens)


def parse_field_list(fields, audio, selected=None):
    fields = fields[::]
    not_fields = [i for i, z in enumerate(fields) if z.startswith('~')]

    if not_fields:
        index = not_fields[0]
        not_fields = fields[index:]
        not_fields[0] = not_fields[0][1:]
        while '__all' in not_fields:
            not_fields.remove('__all')

        if '__selected' in not_fields:
            if selected:
                not_fields.extend(selected)
            while '__selected' in not_fields:
                not_fields.remove('__selected')
        # The ~ part adds every field it doesn't name, so an __all before
        # it would only add the named ones back.
        fields = [field for field in fields[:index] if field != '__all']
        fields.extend([key for key in audio if key not in not_fields and key not in NOT_ALL])

    if '__all' in fields:
        while '__all' in fields:
            fields.remove('__all')
        fields.extend([key for key in audio if key not in NOT_ALL])

    if '__selected' in fields:
        while '__selected' in fields:
            fields.remove('__selected')
        if selected:
            fields.extend(selected)
    return list(set(fields))


# This function is from name2id3 by  Kristian Kvilekval
def re_escape(rex):
    """Escape regular expression special characters"""
    escaped = ''
    for ch in rex:
        if ch in r'^$[]\+*?.(){},|':
            escaped += f'\\{ch}'
        else:
            escaped += ch
    return escaped


def _fill_groups(text, *dicts):
    """Replaces only the GROUP_MARKS in text, for an argument whose fields
    aren't filled in."""
    r_vars = {}
    list(map(r_vars.update, [z for z in dicts if z]))
    return _GROUP_MARK.sub(lambda mark: r_vars.get(mark.group(), mark.group()), text)


def replacevars(pattern, *dicts):
    """Replaces occurrences of %key% with the d[key] in the string pattern.

    Arguments
    ---------
    pattern -- Format string like '%artist% - %title%'
    d -- Dictionary with string values.

    Optional Arguments
    ------------------
    *extra - Extra dictionaries to check. If a key can't be found in
            d, the other dictionaries will be checked in order.

    Returns the parsed string. If a key isn't found, but in the format
    string, it'll be removed.

    >>> replacevars('%artist%', {'artist': 'ARTIST'})
    'ARTIST'
    >>> replacevars('one %two%', {"three": 'VALUE'})
    'one '

    """
    r_vars = {}
    list(map(r_vars.update, [z for z in dicts if z]))

    in_quote = False
    in_field = False
    ret = []
    field_start = 0
    escape = False

    for i, c in enumerate(pattern):
        try:
            next_char = pattern[i + 1]
        except IndexError:
            next_char = None
        if c == '\\' and next_char == '"' and not escape:
            if in_quote and not pattern[i + 2 :].strip():
                # A \" that ends the argument closes the quote, and like
                # every backslash in quotes, this one is kept.
                ret.append(c)
                continue
            escape = True
            continue
        elif escape:
            escape = False
        elif c == '"':
            in_quote = not in_quote
            continue
        elif c == '%' and not in_quote:
            if not in_field:
                field_start = len(ret)
                in_field = True
            elif in_field:
                in_field = False
                field = ''.join(ret[field_start:])
                del ret[field_start:]
                ret.append(r_vars.get(field, ''))
            continue
        elif '\ud800' <= c <= '\udbff':  # one of GROUP_MARKS
            c = r_vars.get(c, c)
        ret.append(c)

    return ''.join(ret)


def apply_actions(actions, audio, state=None, ovr_fields=None):
    """Runs an action on audio

    actions can be a list of Function objects or a filename of an action file (see load_action).
    audio must dictionary-like object."""

    if state is None:
        state = {}
    if '__counter' not in state:
        state['__counter'] = 0
    state['__counter'] = str(int(state['__counter']) + 1)

    r_tags = audio

    if hasattr(audio, 'tags'):
        audio = deepcopy(audio.tags)
    else:
        audio = deepcopy(audio)

    changed = set()
    for func in actions:
        if isinstance(func, UnknownFunction):
            continue
        if ovr_fields is None:
            fields = parse_field_list(func.tag, audio)
        else:
            fields = ovr_fields[::]
        ret = {}

        for field in fields:
            val = audio.get(field, '')
            temp = func.runFunction(val, audio, state, None, r_tags)
            if temp is None:
                continue
            if isinstance(temp, str):
                if SEPARATOR in temp:
                    temp = temp.split(SEPARATOR)
                ret[field] = temp
            elif hasattr(temp, 'items'):
                ret.update(temp)
                break
            elif not temp:
                continue
            elif hasattr(temp[0], 'items'):
                [ret.update(z) for z in temp]
                break
            elif isinstance(temp[0], str):
                if field in FILETAGS:
                    ret[field] = temp[0]
                else:
                    ret[field] = temp
            else:
                ret[field] = temp[0]
        ret = dict([z for z in ret.items() if z[1] is not None])
        if ret:
            [changed.add(z) for z in ret]
            audio.update(ret)
    return dict([(z, audio[z]) for z in changed])


def apply_macros(macros, audio, state, fields=None):
    actions = []
    for m in macros:
        actions.extend(m.actions)

    if fields:
        return apply_actions(actions, audio, state, fields)
    else:
        return apply_actions(actions, audio, state)


def save_macro(filename, name, funcs):
    """Saves the action in one write, replacing what the file held."""
    cparser = PuddleConfig(filename)
    # What a newer puddletag wrote beyond these keys stays as the file holds it.
    for section in [section for section in cparser.data if section.startswith('Func')]:
        del cparser.data[section]
    if not isinstance(cparser.data.get('info'), dict):
        cparser.data['info'] = {}
    cparser.data['info']['name'] = name
    for i, func in enumerate(funcs):
        section_name = f'Func{i}'
        if isinstance(func, UnknownFunction):
            cparser.data[section_name] = deepcopy(func.section)
            func.action = name
            func.filename = filename
            func.position = i + 1
            func.section_name = section_name
            continue
        section = deepcopy(func.section) if isinstance(func.section, dict) else {}
        section.update(
            {
                FIELDS: func.tag,
                FUNC_NAME: func.function.__name__,
                FUNC_MODULE: func.function.__module__,
                ARGS: func.args,
            }
        )
        cparser.data[section_name] = section
    cparser.save(report=False)


def tagtofilename(pattern, filename, addext=False, extension=None, state=None):
    """
    tagtofilename sets the filename of an mp3 or ogg file
    according to the rule specified in pattern.

    E.g. if you have a mp3 file with
    tags = {"artist": "Amy Winehouse",
            "title": "Shitty Song",
            "track": "12"}
    and you want to create a filename like,
    >>>filename = "Amy Winehouse - 12 - Shitty Song" # you'd use
    >>>pattern = "%artist% - %track% - %title%"
    >>>tagtofilename(pattern,filename)
    Amy Winehouse - 12 - Shitty Song

    You can also have filename be the path to an music file.
    The tag of that file will then be used.

    If addext == True, then the extension of the file
    is added to the returned filename.

    You can use extension to set the extension of the file
    if the files extension does not match its contents.
    This is useful if you pass tagtofilename a dictionary, but
    want to add a '.mp3' extension.

    For instance, using pattern and filename as before:
    >>>tagtofilename(pattern, filename, True, ".mp3")
    Amy Winehouse - 12 - Shitty Song.mp3

    Note that addext has to be True if you want to set your own extension.

    tagtofilename returns None if tags are missing in filename, but
    used in pattern or if unsuccessful in any way.

    Lastly, function may also be in setting the filename. These
    functions are defined in functions.py and may be called by using
    a $functionname.

    E.g
    >>>pattern = '%artist% - %num(%track%,3) - %title%' #see functions.py for more on num.
    >>>tagtofilename(pattern, filename, True, '.mp3')
    Amy Winehouse - 012 - Shitty Song.mp3"""

    # First check if a filename was passed or a dictionary.
    if not isinstance(filename, str):
        # if it was a dictionary, then use that as the tags.
        tags = filename
    else:
        tags = audioinfo.Tag(filename)
        if not tags:
            return 0

    if not addext:
        return parsefunc(pattern, tags, state=state)
    # The s: an extension of two values stays an error.
    elif addext and (extension is not None):
        return f'{parsefunc(pattern, tags, state=state)}{os.path.extsep}{extension:s}'
    else:
        return f'{parsefunc(pattern, tags, state=state)}{os.path.extsep}{tags["__ext"]:s}'


def tagtotag(pattern, text, expression):
    """See filenametotag for an implementation example and explanation.

    pattern is a string with position of each token in text
    text is the text to be matched
    expression is a pyparsing object (i.e. what a token look like)

    >>>tagtotag('$1 - $2', 'Artist - Title', Literal('$').suppress() + Word(nums))
    {'1': 'Artist', '2': 'Title'}
    """
    pattern = re_escape(pattern)
    taglist = []

    def what(s, loc, tok):
        global numtimes
        taglist.append(tok[0])
        numtimes -= 1
        if numtimes == 0:
            return '(.*)'
        return '(.*?)'

    expression.set_parse_action(what)
    global numtimes
    numtimes = len([z for z in expression.scan_string(pattern)])
    if not numtimes:
        return
    pattern = expression.transform_string(pattern)
    try:
        tags = re.search(pattern, text).groups()
    except AttributeError:
        # No matches were found
        return ''
    mydict = {}
    for i in range(len(tags)):
        if taglist[i] in mydict:
            mydict[taglist[i]] = ''.join([mydict[taglist[i]], tags[i]])
        else:
            mydict[taglist[i]] = tags[i]
    return mydict


class Function:
    """Basically, a wrapper for functions, but makes it easier to
    call according to the needs of puddletag.
    Methods of importance are:

    description -> Returns the parsed description of the function.
    setArgs -> Sets the 2nd to last arguments that the function is to be called with.
    runFunction(arg1) -> Run the function with arg1 as the first argument.
    setTag -> Sets the tag of the function for editing of tags.

    self.info is a tuple with the first element is the function name form the docstring.
    The second element is the description in unparsed format.

    See the functions module for more info."""

    def __init__(self, funcname, fields=None):
        if isinstance(funcname, str):
            self.function = functions[funcname]
        elif isinstance(funcname, PluginFunction):
            self.function = funcname.function
            self.doc = [','.join([funcname.name, funcname.print_string])] + [','.join(z) for z in funcname.args]
            self.info = [funcname.name, funcname.print_string]
        else:
            self.function = funcname

        self.reInit()

        self.funcname = self.info[0]
        if fields is not None:
            self.tag = fields
        else:
            self.tag = ''
        self.args = None
        # The section the step was read from, when load_macro_info made it:
        # save_macro keeps the keys it doesn't write.
        self.section = None

        self.controls = self._getControls()

    def reInit(self):
        if not self.function.__doc__:
            return
        self.doc = self.function.__doc__.split('\n')

        identifier = QuotedString('"') | Combine(Word(f'{alphanums} !"#$%&\'()*+-./:;<=>?@[\\]^_`{{|}}~'))
        tags = DelimitedList(identifier)

        self.info = [z for z in tags.parse_string(self.doc[0])]

    def setArgs(self, args):
        self.args = args

    def runFunction(self, text=None, m_tags=None, state=None, tags=None, r_tags=None):

        func = self.function

        varnames = func.__code__.co_varnames[: func.__code__.co_argcount]

        if not varnames:
            return func()

        s_audio = stringtags(m_tags) if tags is None else tags
        m_audio = m_tags
        state = {} if state is None else state

        m_text = to_list(text)
        text = to_string(text)

        reserved = {'tags': s_audio, 'm_tags': m_audio, 'state': state, 'r_tags': r_tags, 'm_text': m_text}

        if varnames[0] in reserved:
            reserved = {
                'tags': s_audio,
                'm_tags': m_audio,
                'state': state,
                'r_tags': r_tags,
                'text': to_string(text),
                'm_text': m_text,
            }
            topass = get_function_arguments('', func, self.args, reserved, False, *[s_audio, state])
            return func(**topass)
        else:
            reserved = {'tags': s_audio, 'm_tags': m_audio, 'state': state, 'r_tags': r_tags}
            topass = get_function_arguments('', func, [text] + self.args, reserved, False, *[s_audio, state])

        first_arg = [z for z in varnames if z not in reserved][0]

        if not first_arg.startswith('m_'):
            text = [to_string(z) for z in to_list(m_text)]
            ret = []
            for z in m_text:
                topass[first_arg] = z
                ret.append(func(**topass))

            temp = []
            append = temp.append
            [append(z) for z in ret if z not in temp]
            return temp
        else:
            topass[first_arg]
            return func(**topass)

    def description(self):
        d = [', '.join(self.tag)] + self.args
        return pprint(translate('Functions', self.info[1]), d)

    def _getControls(self, index=1):
        identifier = QuotedString('"') | CharsNotIn(',')
        arglist = DelimitedList(identifier)
        docstr = self.doc[1:]
        if index:
            return [(arglist.parse_string(line)[index]).strip() for line in docstr]
        else:
            ret = []
            for line in docstr:
                ret.append([z.strip() for z in arglist.parse_string(line)])
            return ret

    def setTag(self, tag):
        self.tag = tag
        self.fields = tag


class UnknownFunction:
    """A step of an action that puddletag can't run, kept as its file
    holds it: a function puddletag doesn't have (a plugin's that is off
    or didn't load, or a newer puddletag's), or a step it can't read
    (error). save_macro writes it back unchanged; apply_actions skips
    it."""

    def __init__(self, section, error=None):
        self.section = deepcopy(section)
        values = section if isinstance(section, dict) else {}
        self.func_name = values.get(FUNC_NAME) if isinstance(values.get(FUNC_NAME), str) else ''
        self.module = values.get(FUNC_MODULE) if isinstance(values.get(FUNC_MODULE), str) else ''
        self.tag = values.get(FIELDS, [])
        self.args = values.get(ARGS, [])
        # The exception in one line and its traceback, when reading the step raised.
        self.error = error
        # Where the step is: set by load_macro_info, kept current by save_macro.
        self.action = ''
        self.filename = ''
        self.position = 0
        self.section_name = ''

    def description(self):
        if self.error:
            return translate('Actions', 'Unreadable step: {}').format(self.func_name)
        return translate('Actions', 'Unknown function: {}').format(self.func_name)

    def runFunction(self, *args, **kwargs):
        return None


def report_skipped(funcs):
    """Logs one warning for each step of these actions (Macros, or the
    Functions of a shortcut's actions) that running them skips: an
    UnknownFunction."""
    from . import pluginloader

    steps = []
    for func in funcs:
        steps.extend(func.actions if isinstance(func, Macro) else [func])
    for step in steps:
        if not isinstance(step, UnknownFunction):
            continue
        args = (step.action, step.position, step.func_name)
        section = json.dumps(step.section, indent=2, ensure_ascii=False)
        details = f'{step.filename}, {step.section_name}:\n{section}'
        if step.error:
            details += f'\n{step.error[1]}'
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', "Action %s skipped step %d, %s: puddletag couldn't read the step (%s)."),
                *args,
                step.error[0],
                extra={'details': details},
            )
            continue
        if not step.module.startswith('puddlestuff.plugins.'):
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages',
                    'Action %s skipped step %d, %s: puddletag has no such function. '
                    'The action may come from a newer version of puddletag.',
                ),
                *args,
                extra={'details': details},
            )
            continue
        folder = step.module.split('.')[2]
        state = pluginloader.plugin_state(folder)
        if state is None:
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages',
                    "Action %s skipped step %d, %s: it needs the plugin in the folder %s, which isn't "
                    'installed. Put that folder in %s, tick the plugin on the Plugins page of '
                    'Edit->Preferences, then restart puddletag.',
                ),
                *args,
                folder,
                PLUGINDIR,
                extra={'details': details},
            )
        elif state[1] == pluginloader.OFF:
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages',
                    'Action %s skipped step %d, %s: its plugin, %s, is off. Tick it on the Plugins '
                    'page of Edit->Preferences, then restart puddletag.',
                ),
                *args,
                state[0],
                extra={'details': details},
            )
        elif state[1] == pluginloader.FAILED:
            if state[2]:
                details += f'\n{state[2]}'
            logging.warning(
                QT_TRANSLATE_NOOP(
                    'Messages', "Action %s skipped step %d, %s: its plugin, %s, didn't load when puddletag started."
                ),
                *args,
                state[0],
                extra={'details': details},
            )
        else:
            logging.warning(
                QT_TRANSLATE_NOOP('Messages', 'Action %s skipped step %d, %s: its plugin, %s, has no such function.'),
                *args,
                state[0],
                extra={'details': details},
            )


class Macro:
    def __init__(self, filename=None):
        object.__init__(self)
        self.name = ''
        self.actions = []
        self.filename = ''
        if filename is not None:
            self.load(filename)

    def apply_action(self, audio, state=None, fields=None):
        return apply_macros([self], audio, state, fields)

    def load(self, filename):
        self.actions, self.name = load_macro_info(filename)
        self.filename = filename

    def save(self, filename=None):
        if filename is None:
            filename = self.filename

        save_macro(filename, self.name, self.actions)
