"""The license files: LICENSE, the GNU General Public License's own
text, and NOTICE, which names what puddletag takes from other projects."""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
# https://www.gnu.org/licenses/gpl-3.0.txt, fetched on 2026-12-20: 35,149 bytes, the same
# bytes as Debian's /usr/share/common-licenses/GPL-3.
GPL_3_SHA256 = '3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986'


def test_license_is_the_gpl_version_3_text():
    # README's License: "LICENSE holds its text" (the GNU General Public License's).
    assert hashlib.sha256((ROOT / 'LICENSE').read_bytes()).hexdigest() == GPL_3_SHA256


def test_notice_names_only_files_there_are():
    # NOTICE: "puddletag includes code and icons from other projects"; a notice whose file
    # has gone (as the bundled pyacoustid's did) notices nothing.
    paths = [
        path
        for line in (ROOT / 'NOTICE').read_text(encoding='utf-8').splitlines()
        if line.startswith('    ') and not line.startswith('     ')
        for path in re.findall(r'(?<![\w./])(?:docs|puddlestuff|tests)/[^\s:,()]+', line)
    ]
    assert paths
    assert sorted(p for p in paths if not (ROOT / p).exists()) == []
