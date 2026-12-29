"""Finds a script's regular expressions in a process of its own.

re holds Python's lock while it searches, so a pattern that needs minutes for
a long line freezes the window from any thread, and nothing in the same
process can stop it. The child stops itself with an alarm: it ends even when
puddletag has quit meanwhile.
"""

import pickle
import re
import signal
import subprocess
import sys

from puddlestuff.translations import translate

CHILD = """
import pickle, re, signal, sys

def alarm(seconds):
    if hasattr(signal, 'setitimer'):
        signal.setitimer(signal.ITIMER_REAL, seconds)

while True:
    try:
        seconds, pattern, text = pickle.load(sys.stdin.buffer)
    except EOFError:
        break
    alarm(seconds)
    try:
        found = [(m.start(), m.end(), m.groups()) for m in re.finditer(pattern, text)]
    except (OverflowError, re.error) as e:
        found = str(e)
    alarm(0)
    pickle.dump(found, sys.stdout.buffer)
    sys.stdout.buffer.flush()
"""


class Matcher:
    def __init__(self):
        self._child = None

    def find(self, seconds, pattern, text):
        """(start, end, groups) of each match of pattern in text. A
        TimeoutError after that many seconds; a ValueError for a pattern re
        refuses, or when the process searching ends for another reason."""
        if self._child is None:
            try:
                self._child = subprocess.Popen(
                    [sys.executable or '', '-I', '-S', '-c', CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE
                )
            except OSError:  # no Python to run: here, without a limit
                try:
                    return [(m.start(), m.end(), m.groups()) for m in re.finditer(pattern, text)]
                except (OverflowError, re.error) as e:
                    raise ValueError(str(e)) from e
        try:
            pickle.dump((seconds, pattern, text), self._child.stdin)
            self._child.stdin.flush()
            found = pickle.load(self._child.stdout)
        except BrokenPipeError, EOFError, pickle.UnpicklingError:
            code = self._child.wait()
            self.close()
            if hasattr(signal, 'SIGALRM') and code == -signal.SIGALRM:
                raise TimeoutError from None
            raise ValueError(
                translate('Mp3tag', 'the process searching it ended with exit code {}').format(code)
            ) from None
        if isinstance(found, str):
            raise ValueError(found)
        return found

    def close(self):
        if self._child is not None:
            self._child.kill()
            self._child.communicate()
            self._child = None
