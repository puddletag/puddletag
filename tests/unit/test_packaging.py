"""What a pip install gets: the wheel built from this tree, as the
publishing workflow builds it (python -m build --wheel); and what the
README tells a distribution's packager."""
import email.parser
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parents[2]
# What setup.py reads, or installs besides the package.
SETUP_FILES = ['README.md', 'net.puddletag.puddletag.metainfo.xml', 'puddletag', 'puddletag.1',
               'puddletag.desktop', 'puddletag.png', 'pyproject.toml', 'requirements.txt', 'setup.py']


def build_wheel(tmp_path):
    """Build a wheel from a copy of the tree, so that the build's output
    stays out of the tree, and return its path."""
    src = tmp_path / 'src'
    shutil.copytree(ROOT / 'puddlestuff', src / 'puddlestuff', ignore=shutil.ignore_patterns('__pycache__'))
    for name in SETUP_FILES:
        shutil.copy(ROOT / name, src / name)
    subprocess.run([sys.executable, '-m', 'build', '--wheel', '--no-isolation',
                    '--outdir', str(tmp_path / 'dist'), str(src)], check=True, capture_output=True)
    [wheel] = (tmp_path / 'dist').glob('*.whl')
    return wheel


def wheel_files(tmp_path):
    """The files in a wheel built from a copy of the tree."""
    return set(zipfile.ZipFile(build_wheel(tmp_path)).namelist())


def test_wheel_holds_every_bundled_plugin(tmp_path):
    # README: "There are several tools to install puddletag via PyPI"; plugins.txt: a
    # plugin is a folder holding __init__.py and info.
    bundled = sorted(info.parent.name for info in (ROOT / 'puddlestuff' / 'plugins').glob('*/info'))
    assert len(bundled) == 6
    expected = {f'puddlestuff/plugins/{name}/{file}' for name in bundled for file in ('__init__.py', 'info')}
    assert sorted(expected - wheel_files(tmp_path)) == []


def test_wheel_holds_the_defaults_of_older_versions(tmp_path):
    # A new version merges a user's menus and shortcuts against the defaults
    # their version shipped, which the package carries.
    from puddlestuff import loadshortcuts
    expected = {f'puddlestuff/data/{name}-{version}' for name in ('menus', 'shortcuts')
                for version in range(33, loadshortcuts.__version__)}
    assert sorted(expected - wheel_files(tmp_path)) == []


def test_wheel_installs_the_desktop_entry_metainfo_and_icon(tmp_path):
    # AppStream: "/usr/share/metainfo/%{id}.metainfo.xml"; Desktop Entry spec: desktop files
    # live in $XDG_DATA_DIRS/applications/; Icon Theme spec: hicolor/<size>/apps; README's For
    # packagers: "setup.py installs the desktop file ..., the AppStream metadata ... and the icon".
    expected = {'share/applications/puddletag.desktop',
                'share/icons/hicolor/256x256/apps/puddletag.png',
                'share/metainfo/net.puddletag.puddletag.metainfo.xml'}
    installed = {name.split('.data/data/', 1)[1] for name in wheel_files(tmp_path) if '.data/data/' in name}
    assert sorted(expected - installed) == []


def ci_pythons():
    """The Python versions tests.yml runs the tests on."""
    text = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text()
    return re.findall(r"'([^']+)'", re.search(r"python-version: \[([^\]]*)\]", text).group(1))


def test_wheel_names_every_python_ci_tests(tmp_path):
    # tests.yml: "Every supported Python, from the oldest (python_requires in setup.py) to
    # the newest."; CONTRIBUTING.md: "Every pull request runs the tests on Python 3.14 and 3.15".
    versions = ci_pythons()
    assert versions
    with zipfile.ZipFile(build_wheel(tmp_path)) as wheel:
        [name] = [n for n in wheel.namelist() if n.endswith('.dist-info/METADATA')]
        metadata = email.parser.Parser().parsestr(wheel.read(name).decode())
    oldest = min(versions, key=lambda v: tuple(map(int, v.split('.'))))
    assert metadata['Requires-Python'] == f'>={oldest}'
    prefix = 'Programming Language :: Python :: '
    assert sorted(c for c in metadata.get_all('Classifier') if c.startswith(prefix + '3.')) == \
        sorted(prefix + v for v in versions)


def normalized(name):
    """A project's name as PyPI compares it (PEP 503)."""
    return re.sub(r'[-_.]+', '-', name).lower()


def requirements():
    """The projects requirements.in names."""
    lines = (ROOT / 'requirements.in').read_text(encoding='utf-8').splitlines()
    return {normalized(re.match(r'[\w.-]+', line.strip()).group()) for line in lines
            if line.strip() and not line.strip().startswith('#')}


def packagers_section():
    """README.md's For packagers section, up to the next section."""
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    return re.search(r'^## For packagers\n(.*?)(?=^## |\Z)', text, re.M | re.S).group(1)


def packagers_links():
    """The PyPI projects the For packagers section links to."""
    return {normalized(name) for name in
            re.findall(r'\(https://pypi\.org/project/([^/)]+)/?\)', packagers_section())}


def test_packagers_section_links_every_requirement():
    # CONTRIBUTING.md: "To change one, edit requirements.in (minimum versions only)"; README's
    # For packagers: "requirements.in gives the minimum versions".
    assert sorted(requirements() - packagers_links()) == []


def test_packagers_section_links_only_requirements():
    # README's For packagers lists what a distribution package needs, and nothing puddletag
    # dropped: "puddletag no longer uses configobj, PyQt5, lxml or Levenshtein".
    assert sorted(packagers_links() - requirements()) == []


def test_packagers_section_gives_the_oldest_python():
    # tests.yml: "Every supported Python, from the oldest (python_requires in setup.py) to
    # the newest."; README's For packagers: "puddletag is developed and tested on Python 3.14
    # and later".
    oldest = min(ci_pythons(), key=lambda v: tuple(map(int, v.split('.'))))
    assert f'tested on Python {oldest} and later' in packagers_section()
