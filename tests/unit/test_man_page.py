"""The man page setup.py installs (puddletag.1), checked against what it
describes: the options and the usage line puddletag --help shows, the
desktop entry's summary, the docs' "What it is" (docs/index.txt), the
addresses the metainfo gives, and the release its title line names
(RELEASING.md). man-pages(7) gives the page's form.
"""
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from puddlestuff import version_string

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / 'puddletag.desktop'
DOCS = ROOT / 'docs'
MAN = ROOT / 'puddletag.1'
METAINFO = ROOT / 'net.puddletag.puddletag.metainfo.xml'
# The roff escapes the page uses, as man shows them without fonts.
ESCAPES = {'\\%': '', '\\(->': '\u2192', '\\-': '-', '\\fB': '', '\\fI': '', '\\fP': '', '\\fR': ''}


def tool(name):
    """The path of a program a test runs: the test is skipped here without
    it, and fails in CI, where tests.yml installs it."""
    path = shutil.which(name)
    if path is None:
        if os.environ.get('CI'):  # set by GitHub Actions; CI must not skip these
            pytest.fail(f'{name} is missing')
        pytest.skip(f'{name} is missing')
    return path


def plain(line):
    """A roff text line as man shows it, without fonts. An escape the page
    didn't use before fails the test: add it to ESCAPES."""
    text = re.sub(r'\\(?:%|\(->|-|f[BIPR])', lambda match: ESCAPES[match.group()], line)
    assert '\\' not in text, line
    return text


def sections():
    """{heading: its lines} of puddletag.1, the headings without quotes."""
    found, heading = {}, None
    for line in MAN.read_text(encoding='utf-8').splitlines():
        if line.startswith('.SH '):
            heading = line[len('.SH '):].strip('"')
            found[heading] = []
        elif heading is not None:
            found[heading].append(line)
    return found


def items(lines):
    """[(tag, text)] of a section's .TP items as plain text: the line after
    .TP is the tag, the text lines up to the next request its text."""
    found = []
    for number, line in enumerate(lines):
        if line == '.TP':
            text = []
            for following in lines[number + 2:]:
                if following.startswith('.'):
                    break
                text.append(plain(following))
            found.append((plain(lines[number + 1]), ' '.join(text)))
    return found


def paragraphs(lines):
    """A section's paragraphs (split at .PP) as plain text, one string each."""
    found = [[]]
    for line in lines:
        if line == '.PP':
            found.append([])
        elif not line.startswith('.'):
            found[-1].append(plain(line))
    return [' '.join(paragraph) for paragraph in found if paragraph]


def launcher_help():
    """puddletag --help as a terminal 200 columns wide shows it, one line an
    option: (its usage line, {the option as listed: its text})."""
    result = subprocess.run([sys.executable, str(ROOT / 'puddletag'), '--help'], capture_output=True,
                            text=True, timeout=60, env=dict(os.environ, COLUMNS='200'))
    assert result.returncode == 0, result.stderr
    options = {}
    for line in result.stdout.splitlines():
        if line.startswith('  -'):
            listed, _, text = line.strip().partition('  ')
            options[listed] = text.strip()
    return result.stdout.splitlines()[0], options


def test_options_are_the_ones_help_lists():
    # man-pages(7), OPTIONS: "A description of the command-line options
    # accepted by a program". The page lists each option --help lists,
    # written as --help writes it, and no other. -d, --debug is accepted
    # and listed in neither (CHANGELOG 3.0.0b1: "does nothing any more").
    _, options = launcher_help()
    listed = [tag for tag, _ in items(sections()['OPTIONS']) if tag.startswith('-')]
    assert sorted(listed) == sorted(options)


@pytest.mark.xfail(strict=True, reason="--help says 'Default fontsize' where the man page says "
                                       "'Default font size'")
def test_each_options_help_is_the_start_of_its_man_page_text():
    # The page and --help describe each option alike: --help's text is the
    # page's first sentence for it. optparse writes -h's own text.
    _, options = launcher_help()
    described = dict(items(sections()['OPTIONS']))
    assert sorted(listed for listed, text in options.items()
                  if listed != '-h, --help' and not described.get(listed, '').startswith(text)) == []


@pytest.mark.xfail(strict=True, reason="--help's usage line says one '[directory path]'; puddletag "
                                       "takes any number of files and folders")
def test_help_usage_is_the_synopsis():
    # man-pages(7), SYNOPSIS: "Brackets ([]) surround optional arguments,
    # ... and ellipses (...) can be repeated"; CHANGELOG 2.1.0: "Accept
    # multiple file and folder names on the command line".
    usage, _ = launcher_help()
    synopsis = ' '.join(plain(line.removeprefix('.B ')) for line in sections()['SYNOPSIS'])
    assert usage == f'Usage: {synopsis}'


def test_name_line_is_the_desktop_summary():
    # man-pages(7), NAME: "All words in this line (including the word
    # immediately following the "\-") should be in lowercase"; AppStream:
    # the summary is "roughly equivalent to the Comment field of the
    # accompanying .desktop file".
    comment = re.search(r'^Comment=(.*)$', DESKTOP.read_text(encoding='utf-8'), re.M).group(1)
    assert sections()['NAME'] == [f'puddletag \\- {comment[0].lower()}{comment[1:]}']


def test_description_starts_with_the_docs_what_it_is():
    # docs/index.txt, "What it is": the description starts with its text,
    # its link written as its text, as the metainfo's is.
    text = (DOCS / 'index.txt').read_text(encoding='utf-8')
    section = re.search(r'^What it is\n-+\n\n(.*?)\n\n[^\n]+\n-+\n', text, re.S | re.M).group(1)
    expected = [re.sub(r'`([^`<]+?) <[^>]+>`_', r'\1', paragraph) for paragraph in section.split('\n\n')]
    assert len(expected) == 4
    assert paragraphs(sections()['DESCRIPTION'])[:4] == expected


def test_addresses_are_ones_the_metainfo_gives():
    # CONTRIBUTING.md: "Questions and ideas go to Discussions, bugs to the
    # issue tracker"; the metainfo's addresses are the docs' own
    # (test_links_are_the_ones_the_docs_give). The page's old address,
    # puddletag.sourceforge.net, had been dead for years.
    text = ' '.join(plain(line) for line in MAN.read_text(encoding='utf-8').splitlines()
                    if not line.startswith('.'))
    addresses = set(re.findall(r'https?://[^\s,;]*[^\s,;.:]', text))
    given = {url.text for url in ET.parse(METAINFO).getroot().iter('url')}
    assert addresses
    assert sorted(addresses - given) == []


def test_title_line_names_the_last_release():
    # RELEASING.md, "What it does": the release command "writes the version
    # and the same date into the title line of `puddletag.1`, the man
    # page", the date of its `## [3.0.0b1] - 2026-12-01` heading in
    # CHANGELOG.md. man-pages(7), title line: "Dates should be written in
    # the form YYYY-MM-DD"; "source: The name and version of the project
    # that provides the manual page".
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    dates = dict(re.findall(r'^## \[([^\]]+)\] - (\d{4}-\d\d-\d\d)$', changelog, re.M))
    assert MAN.read_text(encoding='utf-8').splitlines()[0] == (
        f'.TH PUDDLETAG 1 {dates.get(version_string)} "puddletag {version_string}" '
        '"User Commands"')


def test_groff_reads_the_page_without_a_warning():
    # lintian's groff-message tag, which Debian runs on the page it ships:
    # "A manual page provoked warnings or errors from the man program";
    # groff with every warning on (-ww) is stricter than man --warnings.
    result = subprocess.run([tool('groff'), '-man', '-Tutf8', '-ww', '-z', str(MAN)],
                            capture_output=True, text=True)
    assert (result.returncode, result.stderr) == (0, '')
