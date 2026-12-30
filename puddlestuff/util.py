import contextlib
import filecmp
import logging
import os
import shutil
import uuid
from collections import defaultdict
from copy import copy, deepcopy
from errno import EEXIST, ENOSPC
from operator import itemgetter
from xml.sax.saxutils import escape as escape_html

from mutagen import MutagenError
from PyQt6.QtCore import QT_TRANSLATE_NOOP
from PyQt6.QtGui import QAction

from . import constants, messages, translations
from .audioinfo import (
    DIRNAME,
    DIRPATH,
    EXTENSION,
    FILENAME,
    FILENAME_NO_EXT,
    FILETAGS,
    PATH,
    READONLY,
    MockTag,
    commonimages,
    decode_fn,
    encode_fn,
    fn_hash,
    isempty,
    setmodtime,
    str_filesize,
    usertags,
)
from .constants import BLANK, SEPARATOR
from .logger import _running
from .puddleobjects import issubfolder, safe_name

translate = translations.translate

ARTIST = 'artist'
ALBUM = 'album'


def rename_error_msg(e, filename):
    """The messages.Text for a failed rename or write, None for any other
    error."""
    if isinstance(e, DirRenameError):
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', "Couldn't rename the folder %s to %s: %s"),
            e.oldpath,
            e.newpath,
            e.strerror,
            exc_info=e,
        )
    elif isinstance(e, RenameError):
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', "Couldn't rename %s to %s: %s"), e.oldpath, e.newpath, e.strerror, exc_info=e
        )
    elif isinstance(e, NoRoomError) and e.folder:
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', 'Not enough free space in %s for a copy of %s: %s needed, %s free'),
            e.folder,
            filename,
            str_filesize(e.needed),
            str_filesize(e.free),
            level=logging.WARNING,
        )
    elif isinstance(e, CopyError):
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', "Couldn't keep a copy of %s in %s, so it isn't written: %s"),
            filename,
            e.folder,
            e.strerror,
            exc_info=e,
        )
    elif isinstance(e, NoRoomError):
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', 'Not enough free space to write %s: %s needed, %s free'),
            filename,
            str_filesize(e.needed),
            str_filesize(e.free),
            level=logging.WARNING,
        )
    elif isinstance(e, OSError):
        return messages.Text(
            QT_TRANSLATE_NOOP('Messages', "Couldn't write %s: %s"),
            filename,
            str(e) if e.strerror is None else e.strerror,
            exc_info=e,
        )


def rename(oldpath, newpath):
    if oldpath == newpath:
        return False
    if os.path.exists(newpath):
        if not os.path.samefile(oldpath, newpath):
            raise RenameError(OSError(EEXIST, os.strerror(EEXIST), newpath), oldpath, newpath)
        return _rename_same_file(oldpath, newpath)

    if not os.path.exists(os.path.dirname(newpath)):
        try:
            os.makedirs(os.path.dirname(newpath))
        except OSError as e:
            e.strerror = translate('Errors', "Couldn't create intermediate directory: {}").format(
                decode_fn(os.path.dirname(newpath))
            )
            raise RenameError(e, oldpath, newpath) from e
    try:
        os.rename(oldpath, newpath)
        return True
    except OSError:
        try:
            shutil.move(oldpath, newpath)
            return True
        except OSError as e:
            # Copied, but the original couldn't be removed: drop the copy.
            if os.path.exists(oldpath) and os.path.exists(newpath):
                os.remove(newpath)
            raise RenameError(e, oldpath, newpath) from e


def _rename_same_file(oldpath, newpath):
    """newpath is another name for oldpath: on a case-insensitive filesystem,
    a name that differs only in case. Renamed through a temporary name, since
    renaming a file onto itself does nothing."""
    temp = os.path.join(os.path.dirname(oldpath), f'.puddletag-{uuid.uuid4().hex}')
    try:
        os.rename(oldpath, temp)
    except OSError as e:
        raise RenameError(e, oldpath, newpath) from e
    if os.path.exists(newpath):
        # A hard link: a different name, not a case change.
        os.rename(temp, oldpath)
        raise RenameError(OSError(EEXIST, os.strerror(EEXIST), newpath), oldpath, newpath)
    try:
        os.rename(temp, newpath)
    except OSError as e:
        os.rename(temp, oldpath)
        raise RenameError(e, oldpath, newpath) from e
    return True


def rename_dir(filename, olddir, newdir):
    if newdir == olddir:
        return False
    try:
        parent = os.path.dirname(newdir)
        if parent and not os.path.exists(parent):
            os.makedirs(parent)
        os.rename(olddir, newdir)
        return True
    except OSError as e:
        if issubfolder(olddir, newdir, None):
            e.strerror = translate('Errors', 'Cannot move directory to a subdirectory within itself.')
        raise DirRenameError(e, olddir, newdir) from e


class RenameError(OSError):
    def __init__(self, error, oldpath, newpath):
        OSError.__init__(self, error.errno, error.strerror, error.filename)
        self.oldpath = oldpath
        self.newpath = newpath


class DirRenameError(RenameError):
    pass


class WriteError(OSError):
    """Raised by write for an error that isn't an OSError, from
    mutagen or a format module. An OSError, so the app reports it
    as it does a file it can't write instead of closing. wrapped is that
    error."""

    def __init__(self, error, filename):
        OSError.__init__(self, None, f'{type(error).__name__}: {error}', filename)
        self.wrapped = error


class NoRoomError(OSError):
    """Raised by write, before anything is written, when the file's disk
    hasn't the room for what the write adds."""

    def __init__(self, filename, needed, free, folder=None):
        """folder is the folder of the copies kept while files are written,
        when it's their disk that is short."""
        OSError.__init__(self, ENOSPC, os.strerror(ENOSPC), filename)
        self.needed = needed
        self.free = free
        self.folder = folder


class CopyError(OSError):
    """Raised by kept_copy, before anything is written, when the copy of a
    file can't be made."""

    def __init__(self, error, filename, folder):
        OSError.__init__(self, error.errno, error.strerror, filename)
        self.folder = folder


def free_space(path):
    """The bytes free on path's disk, None when it can't be told."""
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    if usage.total == 0:
        return None
    return usage.free


def _size_of_values(name, values):
    if isinstance(values, str):
        values = [values]
    if not values:
        return 0
    return 64 + len(name) + sum(len(str(v).encode('utf-8', 'surrogatepass')) + 8 for v in values)


def _size_of_covers(images):
    return sum(
        64 + len(image.get('data') or b'') + len(str(image.get('description') or '').encode('utf-8', 'surrogatepass'))
        for image in images or []
    )


# What shown_covers gives for covers it can't read, and what the window shows.
UNREAD = object()
UNREAD_TEXT = QT_TRANSLATE_NOOP('Artwork Context', "Can't read the covers")


def covers_unread(audio, error, level=logging.WARNING):
    logging.log(
        level,
        QT_TRANSLATE_NOOP('Messages', "Couldn't read the covers of %s: %s"),
        audio.filepath,
        messages.reason(error),
        exc_info=error,
        extra={'expected': messages.expected(error)},
    )


def shown_covers(audios):
    """The covers audios share, for a window to show: 0 when theirs differ,
    None when they have none, UNREAD when they can't be read from the file,
    which Messages says."""
    images = commonimages([audio.image_digests() if audio.IMAGETAGS else [] for audio in audios])
    if not images:
        return images
    audio = audios[0]
    try:
        now = audio.read_images()
    except OSError as e:
        # Once per file, not each time it's selected.
        covers_unread(audio, e, logging.DEBUG if audio.unread_told else logging.WARNING)
        audio.unread_told = True
        return UNREAD
    audio.unread_told = False
    if len(audios) > 1 and now != images:
        return 0  # changed by another program since
    return deepcopy(now) or None


def room_needed(audio, changes):
    """The free bytes a write of changes to audio needs: 0 when it doesn't
    make the tags bigger, else twice what it adds, plus 64 KiB and a
    thousandth of the file's size."""
    grows = 0
    for field, value in changes.items():
        if field == '__image':
            grows += _size_of_covers(value) - _size_of_covers(audio.images)
        else:
            grows += _size_of_values(field, value) - _size_of_values(field, audio.get(field))
    if grows <= 0:
        return 0
    return 2 * grows + 64 * 1024 + os.path.getsize(audio.filepath) // 1000


def check_room(audio, changes):
    """Raises NoRoomError when the disk of audio's file hasn't the room for
    changes."""
    try:
        needed = room_needed(audio, changes)
    except OSError:
        return  # the save reports a file that's gone
    if not needed:
        return
    free = free_space(audio.filepath)
    if free is not None and free < needed:
        raise NoRoomError(audio.filepath, needed, free)


# Preferences > General: keep a copy of a file while its tags are written.
keep_copies = False


def _make_copy(path):
    """Copies path into a folder of its own in constants.BACKUPDIR and
    returns the folder and the copy's path."""
    try:
        os.makedirs(constants.BACKUPDIR, exist_ok=True)
    except OSError as e:
        raise CopyError(e, path, constants.BACKUPDIR) from e
    needed = os.stat(path).st_size + 64 * 1024
    free = free_space(constants.BACKUPDIR)
    if free is not None and free < needed:
        raise NoRoomError(path, needed, free, folder=constants.BACKUPDIR)
    name = os.path.basename(path)
    folder = os.path.join(constants.BACKUPDIR, f'{os.getpid()}-{uuid.uuid4().hex[:8]}')
    copy = os.path.join(folder, name)
    try:
        os.mkdir(folder)
        with open(os.path.join(folder, 'path'), 'wb') as f:
            f.write(os.fsencode(path))
        shutil.copyfile(path, f'{copy}.part')
        os.rename(f'{copy}.part', copy)
    except OSError as e:
        shutil.rmtree(folder, ignore_errors=True)
        raise CopyError(e, path, constants.BACKUPDIR) from e
    return folder, copy


def _forget_copy(folder):
    # Without its path file a folder is dropped at the next start.
    try:
        os.remove(os.path.join(folder, 'path'))
    except OSError:
        pass
    shutil.rmtree(folder, ignore_errors=True)


def unfinished_saves():
    """Names the copies a crash left in constants.BACKUPDIR and removes the
    ones that weren't finished. A running puddletag's copies are left."""
    try:
        names = os.listdir(constants.BACKUPDIR)
    except OSError:
        return
    for name in names:
        pid, _, digits = name.partition('-')
        if not (pid.isdigit() and digits) or _running(int(pid)):
            continue
        folder = os.path.join(constants.BACKUPDIR, name)
        try:
            with open(os.path.join(folder, 'path'), 'rb') as f:
                original = os.fsdecode(f.read())
            copy = os.path.join(folder, os.path.basename(original))
            if os.path.isfile(copy):
                logging.warning(
                    QT_TRANSLATE_NOOP(
                        'Messages', 'puddletag stopped while it was writing %s: the file as it was before is kept as %s'
                    ),
                    original,
                    copy,
                )
                continue
        except OSError:
            pass
        shutil.rmtree(folder, ignore_errors=True)


def _put_back(path, folder, copy, stat):
    """Gives path the bytes and times of copy, then forgets the copy."""
    try:
        if not filecmp.cmp(copy, path, shallow=False):
            # In place: a link stays a link, the inode, owner and mode stay.
            with open(copy, 'rb') as source, open(path, 'wb') as target:
                shutil.copyfileobj(source, target)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    except OSError as e:
        logging.error(
            QT_TRANSLATE_NOOP(
                'Messages', "Couldn't put %s back as it was before the write: %s. The file as it was is kept as %s"
            ),
            path,
            e.strerror or e,
            copy,
            exc_info=True,
            extra={'expected': True},
        )
        return
    _forget_copy(folder)


@contextlib.contextmanager
def kept_copy(path):
    """While the block runs, when keep_copies is on, a copy of the file at
    path is kept in constants.BACKUPDIR. If the block fails the file gets
    back what the copy holds, and its times; else the copy is deleted."""
    if not keep_copies:
        yield
        return
    stat = os.stat(path)
    folder, copy = _make_copy(path)
    try:
        yield
    except BaseException:
        _put_back(path, folder, copy, stat)
        raise
    _forget_copy(folder)


def convert_dict(d, keys):
    d = deepcopy(d)
    for key in keys:
        if key in d:
            d[keys[key]] = d[key]
            del d[key]
    return d


def m_to_string(v):
    if isempty(v):
        return escape_html(BLANK)
    elif isinstance(v, str):
        return escape_html(v)
    elif isinstance(v, bytes):
        return escape_html(v.decode('utf8', 'replace'))
    else:
        return escape_html(SEPARATOR.join(v))


def pprint_tag(tags, fmt='<b>%s</b>: %s<br />', show_read_only=False):
    if tags:
        if isinstance(tags, str):
            return tags
        elif not hasattr(tags, 'items'):
            return SEPARATOR.join([x for x in tags if x is not None])

        if show_read_only:
            items = ((k, v) for k, v in tags.items() if k != '__image')
        else:
            items = ((k, v) for k, v in tags.items() if k not in READONLY and k != '__image')

        map_func = lambda v: fmt % (v[0], m_to_string(v[1]))

        items = sorted(items, key=itemgetter(0))

        if '__image' in tags:
            count = len(tags['__image'])
            if count == 1:
                images = translate('Defaults', '1 image')
            else:
                images = translate('Defaults', '%n images', None, count)
            items.insert(0, ('__image', images))

        return ''.join(map(map_func, items))


def rename_file(audio, tags, moves):
    """Renames the audio's folder and file as the file fields in tags say
    (the folder first), setting audio's path after each move.

    Each move made is appended to moves as (old path, new path, is_folder),
    so the caller can undo them when something later fails. Returns whether
    anything was renamed."""
    test_audio = MockTag()
    test_audio.filepath = audio.filepath
    renamed = False

    if PATH in tags:
        test_audio.filepath = to_string(tags[PATH])
    if FILENAME in tags:
        test_audio.filename = safe_name(to_string(tags[FILENAME]))
    if EXTENSION in tags:
        test_audio.ext = safe_name(to_string(tags[EXTENSION]))
    if FILENAME_NO_EXT in tags:
        name = safe_name(to_string(tags[FILENAME_NO_EXT]))
        ext = test_audio.ext
        test_audio.filename = f'{name}{os.extsep}{ext}' if ext else name

    if DIRNAME in tags:
        newdir = safe_name(encode_fn(tags[DIRNAME]))
        newdir = os.path.join(os.path.dirname(audio.dirpath), newdir)
        olddir = audio.dirpath
        if rename_dir(audio.filepath, olddir, newdir):
            moves.append((olddir, newdir, True))
            audio.dirpath = newdir
            test_audio.dirpath = newdir
            renamed = True
    elif DIRPATH in tags:
        newdir = encode_fn(to_string(tags[DIRPATH]))
        olddir = audio.dirpath
        if rename_dir(audio.filepath, olddir, newdir):
            moves.append((olddir, newdir, True))
            audio.dirpath = newdir
            renamed = True
            test_audio.dirpath = newdir

    oldpath = audio.filepath
    if rename(oldpath, test_audio.filepath):
        moves.append((oldpath, test_audio.filepath, False))
        audio.filepath = test_audio.filepath
        renamed = True

    return renamed


def _move_back(audio, moves):
    """Undoes the moves rename_file made, the last first, setting audio's
    path after each. Stops at the first it can't undo, after logging it:
    audio's path is then where the file is."""
    for old, new, is_folder in reversed(moves):
        try:
            if is_folder:
                rename_dir(audio.filepath, new, old)
                audio.dirpath = old
            else:
                rename(new, old)
                audio.filepath = old
        except OSError as e:
            logging.error(
                QT_TRANSLATE_NOOP('Messages', "Couldn't rename %s back to %s: %s"),
                new,
                old,
                e.strerror or str(e),
                exc_info=e,
                extra={'expected': True},
            )
            return


def split_by_tag(tracks, main='artist', secondary='album'):
    def get(t, f):
        return to_string(t.get(f)).strip()

    if secondary:
        ret = defaultdict(lambda: defaultdict(lambda: []))
        [ret[get(track, main)][get(track, secondary)].append(track) for track in tracks]
    else:
        ret = defaultdict(lambda: [])
        [ret[to_string(track.get(main))].append(track) for track in tracks]
    return ret


split_by_field = split_by_tag


def sorted_split_by_field(tracks, field='artist'):
    """Splits the tracks by field, but preserves order.

    Returns a list of two-tuples:
        (value, all files with track[field] == value)"""
    indexes = {}
    ret = []
    for track in tracks:
        main_val = to_string(track.get(field)).strip()
        if main_val in indexes:
            ret[indexes[main_val]][1].append(track)
        else:
            index = len(ret)
            indexes[main_val] = index
            ret.append([main_val, [track]])
    return ret


def to_list(value):
    if isinstance(value, (str, int, float)):
        value = [str(value)]
    return value


def to_string(value):
    if isempty(value):
        return ''
    elif isinstance(value, bytes):
        return value.decode('utf8')
    elif isinstance(value, str):
        return value
    elif isinstance(value, (float, int)):
        return str(value)
    else:
        return to_string(value[0])


def write(audio, tags, save_mtime=True, justrename=False):
    """A function to update one row.
    row is the row, tags is a dictionary of tags.

    If undo`is True, then an undo level is created for this file.
    If justrename is True, then (if tags contain a PATH or EXTENSION key)
    the file is just renamed i.e not tags are written.
    """
    tags = deepcopy(tags)
    renamed = False

    preview = {}
    if audio.preview:
        preview = audio.preview
        audio.preview = {}

    fn_fields = dict((key, tags[key]) for key in FILETAGS if key in tags)

    before = {field: copy(value) for field, value in usertags(audio).items()}
    undo = {}

    def changed():
        # Not the names in tags: writing one can set another field (disc
        # sets discnumber, track 5/9 sets totaltracks in MP4).
        now = usertags(audio)
        return {field: before.get(field, []) for field in {**before, **now} if before.get(field) != now.get(field)}

    def undo_write():
        # audio's path matches the disk after the moves back: only its
        # tags need putting back.
        _move_back(audio, moves)
        audio.update({**without_file(undo), **changed()})
        audio.preview = preview

    filepath = audio.filepath
    moves = []
    try:
        # Here, so that covers that can't be read back are a failed write.
        if '__image' in tags:
            if not audio.IMAGETAGS:
                del tags['__image']
            elif tags['__image'] and tags['__image'] == audio.image_digests():
                del tags['__image']  # the file's own: nothing to read
            else:
                undo['__image'] = audio.images

        if fn_fields:
            for key in fn_fields:
                if key in fn_hash:
                    undo[key] = getattr(audio, fn_hash[key])
            renamed = rename_file(audio, fn_fields, moves)

        if not justrename:
            user_only = dict_diff(audio, without_file(tags))
            if user_only:
                with kept_copy(audio.filepath):
                    check_room(audio, user_only)
                    audio.update(user_only)
                    audio.save()
                undo.update(changed())
            elif not user_only and not renamed:
                return {}
    except OSError as e:
        undo_write()
        if moves and isinstance(e, RenameError):
            # The file's rename was refused after its folder moved: the row's
            # path is where the file was before the folder moved.
            e.oldpath = filepath
        # The caller logs it, with the traceback, where it tells the user.
        raise

    except Exception as e:
        undo_write()
        if isinstance(e, MutagenError) and e.args and isinstance(e.args[0], OSError):
            raise e.args[0] from e
        raise WriteError(e, audio.filepath) from e

    try:
        if save_mtime:
            setmodtime(audio.filepath, audio.accessed, audio.modified)
        else:
            os.utime(audio.dirpath, None)
    except OSError as ex:
        _time_not_set(audio, ex, save_mtime)
    return undo


# The folders whose modification time couldn't be set, reported once each.
mtime_folders = set()


def _time_not_set(audio, error, kept):
    """A file system that doesn't allow a modification time is information,
    said once for the folder; the later failures there are debug lines."""
    folder = audio.dirpath
    reason = error.strerror or str(error)
    if kept:
        if folder in mtime_folders:
            logging.debug(QT_TRANSLATE_NOOP('Messages', "Couldn't keep the modification time of %s"), audio.filepath)
        else:
            logging.info(
                QT_TRANSLATE_NOOP('Messages', "Couldn't keep the modification time of the files in %s: %s"),
                folder,
                reason,
            )
    elif folder in mtime_folders:
        logging.debug(QT_TRANSLATE_NOOP('Messages', "Couldn't update the modification time of %s: %s"), folder, reason)
    else:
        logging.info(QT_TRANSLATE_NOOP('Messages', "Couldn't update the modification time of %s: %s"), folder, reason)
    mtime_folders.add(folder)


def dict_diff(d1, d2):
    """Compute difference between d2 and d1, returns dict with
    k,v in d2 if d2[k] != d1[k].

    For values, the string "this here" will be considered the same as the list
    ["this here"].
    """
    ret = {}
    for key in d2:
        try:
            if key not in d1:
                ret[key] = d2[key]
            else:
                if to_list(d2[key]) != to_list(d1[key]):
                    ret[key] = d2[key]
        except TypeError, ValueError:
            ret[key] = d2[key]
    return ret


def separator(parent=None):
    s = QAction(parent)
    s.setSeparator(True)
    return s


def without_file(tags):
    return dict([(key, tags[key]) for key in tags if key not in FILETAGS])


class PluginFunction:
    def __init__(self, name, function, pprint, args=None, desc=None):
        self.name = name
        self.function = function
        self.__code__ = function.__code__
        self.print_string = pprint
        self.desc = desc
        self.args = args
        if not args:
            return
        newargs = []
        for arg in args:
            arg = list(arg)
            if arg[1] == constants.CHECKBOX:
                arg[2] = str(bool(arg[2]))
            newargs.append(arg)
        self.args = newargs

    def __call__(self, *args):
        return self.function(*args)
