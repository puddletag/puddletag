"""The copies of files puddletag keeps while it writes them (Edit >
Preferences > General), left behind when it stopped in the middle of a
write: named in Messages at the next start. Synthetic copies and process
numbers."""
import os

import pytest

from puddlestuff import constants, util

# A process number no process can have: Linux's largest is 2**22.
GONE = 2 ** 22 + 1


def left(name, original, complete=True):
    """A copy's folder as a write cut short leaves it: the original's path,
    and its copy, whole or still being made."""
    folder = os.path.join(constants.BACKUPDIR, name)
    os.makedirs(folder)
    with open(os.path.join(folder, 'path'), 'wb') as f:
        f.write(os.fsencode(original))
    copy = os.path.join(folder, os.path.basename(original) + ('' if complete else '.part'))
    with open(copy, 'wb') as f:
        f.write(b'audio')
    return folder, copy


# preferences.txt, Keep a copy of each file while its tags are written: "If
# puddletag is stopped in the middle of a write, by a crash or a power cut,
# the copy stays, and the next time puddletag starts it names the file and
# its copy in **Messages**".

@pytest.mark.xfail(strict=True, reason='the copies a crash left are not named yet')
def test_copy_left_by_a_write_cut_short_is_named(clean_profile, listed):
    folder, copy = left(f'{GONE}-0123abcd', '/music/01.mp3')
    util.unfinished_saves()
    assert listed() == [('WARNING', 'puddletag stopped while it was writing /music/01.mp3: '
                                    f'the file as it was before is kept as {copy}')]
    assert os.path.exists(copy)


@pytest.mark.xfail(strict=True, reason='the copies a crash left are not named yet')
def test_copy_not_finished_is_removed_quietly(clean_profile, listed):
    folder, copy = left(f'{GONE}-0123abcd', '/music/01.mp3', complete=False)
    util.unfinished_saves()
    assert listed() == []
    assert not os.path.exists(folder)


@pytest.mark.xfail(strict=True, reason='the copies a crash left are not named yet')
def test_copy_of_a_running_puddletag_is_left_alone(clean_profile, listed):
    folder, copy = left(f'{os.getpid()}-0123abcd', '/music/01.mp3')
    util.unfinished_saves()
    assert listed() == []
    assert os.path.exists(folder)
