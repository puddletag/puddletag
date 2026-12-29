"""Reads tags the way the tests compare them: field names to values, without
the read-only file information."""

from puddlestuff import audioinfo


def in_file(path):
    """The tags stored in the file."""
    return audioinfo.usertags(audioinfo.Tag(str(path)))


def in_table(table):
    """The tags of each file the File-View lists, in its order."""
    return [audioinfo.usertags(audio) for audio in table.model().taginfo]
