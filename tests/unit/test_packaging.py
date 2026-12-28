"""What a pip install gets: the sdist and the wheel built from this tree,
as the publishing workflow builds them (python -m build --sdist --wheel);
and what the README tells a distribution's packager."""

import email.parser
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).parents[2]
# What pyproject.toml reads, or installs besides the package, and what setuptools takes by its
# name: LICENSE and NOTICE as license files, MANIFEST.in for the sdist.
SETUP_FILES = [
    'LICENSE',
    'MANIFEST.in',
    'NOTICE',
    'README.md',
    'net.puddletag.puddletag.metainfo.xml',
    'puddletag',
    'puddletag.1',
    'puddletag.desktop',
    'puddletag.png',
    'pyproject.toml',
    'requirements.txt',
    'setup.py',
]
# What MANIFEST.in adds to the sdist. README's For packagers: "The source distribution on
# PyPI also holds the tests and what they read, the docs' sources (docs/) and the
# translations' sources (the .ts files, with update_translation.py)".
SDIST_DIRS = ['.github', 'docs', 'tests']
SDIST_FILES = [
    'CHANGELOG.md',
    'CONTRIBUTING.md',
    'Makefile',
    'THANKS',
    'release.py',
    'requirements-dev.in',
    'requirements-dev.txt',
    'requirements-docs.in',
    'requirements-docs.txt',
    'requirements.in',
    'update_translation.py',
]
# What git ignores and a local build would find in the tree: synthetic files.
JUNK = ['docs/_build/html/index.html', 'tests/__pycache__/conftest.cpython-315.pyc']
# What the sdist leaves out of the folders it takes whole.
LEFT_OUT = {'__pycache__', '_build'}


def copy_tree(dest):
    """A copy of what the build reads and the sdist holds, plus JUNK; returns dest."""
    ignore = shutil.ignore_patterns(*LEFT_OUT)
    shutil.copytree(ROOT / 'puddlestuff', dest / 'puddlestuff', ignore=ignore)
    for name in SETUP_FILES + SDIST_FILES:
        shutil.copy(ROOT / name, dest / name)
    for name in SDIST_DIRS:
        shutil.copytree(ROOT / name, dest / name, ignore=ignore)
    for name in JUNK:
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        (dest / name).write_bytes(b'synthetic')
    return dest


def build(src, out, *kinds):
    """Build kinds ('--sdist', '--wheel') from src into out, as the publishing
    workflow does, and return out."""
    result = subprocess.run(
        [sys.executable, '-m', 'build', *kinds, '--no-isolation', '--outdir', str(out), str(src)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return out


@pytest.fixture(scope='module')
def dist(tmp_path_factory):
    """The sdist and the wheel, built once for the module from a copy of the
    tree with JUNK in it."""
    tmp = tmp_path_factory.mktemp('dist')
    out = build(copy_tree(tmp / 'src'), tmp / 'dist', '--sdist', '--wheel')
    [sdist] = out.glob('*.tar.gz')
    [wheel] = out.glob('*.whl')
    return SimpleNamespace(sdist=sdist, wheel=wheel)


def wheel_files(wheel):
    """The names in a wheel."""
    with zipfile.ZipFile(wheel) as z:
        return set(z.namelist())


def metadata(wheel):
    """A wheel's METADATA, parsed."""
    with zipfile.ZipFile(wheel) as z:
        [name] = [n for n in z.namelist() if n.endswith('.dist-info/METADATA')]
        return email.parser.Parser().parsestr(z.read(name).decode())


def metainfo():
    """The AppStream metainfo's root, parsed."""
    return ET.parse(ROOT / 'net.puddletag.puddletag.metainfo.xml').getroot()


def sdist_files(sdist):
    """The files in an sdist, without its top folder."""
    with tarfile.open(sdist) as t:
        return {m.name.split('/', 1)[1] for m in t.getmembers() if m.isfile()}


def lock():
    """The requirement lines of requirements.txt."""
    lines = [line.strip() for line in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines()]
    return [line for line in lines if line and not line.startswith('#')]


def test_wheel_holds_every_bundled_plugin(dist):
    # README: "There are several tools to install puddletag via PyPI"; plugins.txt: a
    # plugin is a folder holding __init__.py and info.
    bundled = sorted(info.parent.name for info in (ROOT / 'puddlestuff' / 'plugins').glob('*/info'))
    assert len(bundled) == 6
    expected = {f'puddlestuff/plugins/{name}/{file}' for name in bundled for file in ('__init__.py', 'info')}
    assert sorted(expected - wheel_files(dist.wheel)) == []


def test_wheel_holds_the_defaults_of_older_versions(dist):
    # A new version merges a user's menus and shortcuts against the defaults
    # their version shipped, which the package carries.
    from puddlestuff import loadshortcuts

    expected = {
        f'puddlestuff/data/{name}-{version}'
        for name in ('menus', 'shortcuts')
        for version in range(33, loadshortcuts.__version__)
    }
    assert sorted(expected - wheel_files(dist.wheel)) == []


def test_wheel_installs_the_desktop_entry_metainfo_icon_and_man_page(dist):
    # AppStream: "/usr/share/metainfo/%{id}.metainfo.xml"; Desktop Entry spec: desktop files
    # live in $XDG_DATA_DIRS/applications/; Icon Theme spec: hicolor/<size>/apps; README's For
    # packagers: "Besides the package and the `puddletag` command, the build installs the
    # desktop file ..., the AppStream metadata ..., the icon (... and
    # `share/pixmaps/puddletag.png`) and the man page (`share/man/man1/puddletag.1`)".
    expected = {
        'share/applications/puddletag.desktop',
        'share/icons/hicolor/256x256/apps/puddletag.png',
        'share/man/man1/puddletag.1',
        'share/metainfo/net.puddletag.puddletag.metainfo.xml',
        'share/pixmaps/puddletag.png',
    }
    installed = {name.split('.data/data/', 1)[1] for name in wheel_files(dist.wheel) if '.data/data/' in name}
    assert installed == expected


def ci_pythons():
    """The Python versions tests.yml runs the tests on."""
    text = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text()
    return re.findall(r"'([^']+)'", re.search(r'python-version: \[([^\]]*)\]', text).group(1))


def test_wheel_names_every_python_ci_tests(dist):
    # tests.yml: "Every supported Python, from the oldest (requires-python in pyproject.toml)
    # to the newest."; CONTRIBUTING.md: "Every pull request runs the tests on Python 3.14 and 3.15".
    versions = ci_pythons()
    assert versions
    meta = metadata(dist.wheel)
    oldest = min(versions, key=lambda v: tuple(map(int, v.split('.'))))
    assert meta['Requires-Python'] == f'>={oldest}'
    prefix = 'Programming Language :: Python :: '
    assert sorted(c for c in meta.get_all('Classifier') if c.startswith(prefix + '3.')) == sorted(
        prefix + v for v in versions
    )


def test_wheel_requires_exactly_the_lock(dist):
    # CONTRIBUTING.md, Dependencies: "`requirements.txt` pins every dependency exactly, the
    # transitive ones too, and the published package installs exactly those: that's on
    # purpose, so don't loosen it."
    assert lock()
    assert metadata(dist.wheel).get_all('Requires-Dist') == lock()


def test_wheel_holds_the_package_and_nothing_else(dist):
    # AGENTS.md: "The importable package is `puddlestuff/`; `puddletag` at the repo root is
    # the launcher script, not a module."; CHANGELOG.md: "A pip install now includes the
    # plugins that come with puddletag; until now they were only in the source tree."
    files = wheel_files(dist.wheel)
    modules = {
        p.relative_to(ROOT).as_posix() for p in (ROOT / 'puddlestuff').rglob('*.py') if '__pycache__' not in p.parts
    }
    assert sorted(modules - files) == []
    assert (
        sorted(n for n in files if not n.startswith('puddlestuff/') and '.dist-info/' not in n and '.data/' not in n)
        == []
    )


def test_wheel_holds_every_translation_but_not_its_source(dist):
    # CONTRIBUTING.md, Translations: "rebuild the `.qm` files with `lrelease
    # puddlestuff/translations/*.ts`"; translate.txt: "Copy the .qm to
    # ~/.local/share/puddletag/translations ... Next time you start puddletag you'll have
    # the option to switch to the language".
    qm = {f'puddlestuff/translations/{p.name}' for p in (ROOT / 'puddlestuff' / 'translations').glob('*.qm')}
    assert qm
    assert {n for n in wheel_files(dist.wheel) if n.startswith('puddlestuff/translations/')} == qm


def test_wheel_installs_the_launcher_as_the_puddletag_command(dist):
    # README: "pipx and uv install the `puddletag` command"; the wheel format: "Python
    # scripts must appear in scripts and begin with exactly b'#!python' in order to enjoy
    # script wrapper generation and #!python rewriting at install time."
    with zipfile.ZipFile(dist.wheel) as z:
        scripts = [n for n in z.namelist() if '.data/scripts/' in n]
        assert [n.split('.data/scripts/', 1)[1] for n in scripts] == ['puddletag']
        first, rest = z.read(scripts[0]).split(b'\n', 1)
        assert first == b'#!python'
        assert rest == (ROOT / 'puddletag').read_bytes().split(b'\n', 1)[1]
        assert z.getinfo(scripts[0]).external_attr >> 16 & 0o111


def test_wheel_version_is_the_version_string(dist):
    # RELEASING.md: "`version_string` in `puddlestuff/__init__.py` is the one place the
    # version lives".
    from puddlestuff import version_string

    assert metadata(dist.wheel)['Version'] == version_string


def test_wheel_carries_the_license_and_the_notices(dist):
    # The GPL, section 4: "give all recipients a copy of this License along with the
    # Program"; the LGPL, section 4: "Give prominent notice with each copy of the Combined
    # Work that the Library is used in it"; PEP 639, License-File: "Files specified under
    # this field could include license text, author/attribution information, or other legal
    # notices that need to be distributed with the package." and "the .dist-info directory
    # MUST contain a licenses subdirectory, which MUST contain the files listed in the
    # License-File fields".
    names = ['LICENSE', 'NOTICE']
    assert metadata(dist.wheel).get_all('License-File') == names
    [info] = {n.split('/', 1)[0] for n in wheel_files(dist.wheel) if n.endswith('.dist-info/METADATA')}
    with zipfile.ZipFile(dist.wheel) as z:
        for name in names:
            assert z.read(f'{info}/licenses/{name}') == (ROOT / name).read_bytes()


def test_sdist_holds_what_packagers_need(dist):
    # README's For packagers: "The source distribution on PyPI also holds the tests and what
    # they read, the docs' sources (`docs/`) and the translations' sources (the `.ts` files,
    # with `update_translation.py`)"; CONTRIBUTING.md, Translations: "run
    # `venv/bin/python update_translation.py de` (any existing language): it refreshes
    # `puddlestuff/translations.py` and every `.ts` file in `puddlestuff/translations/`";
    # Docs: "built from `docs/` with Sphinx".
    expected = set(SDIST_FILES)
    expected |= {
        p.relative_to(ROOT).as_posix()
        for name in SDIST_DIRS
        for p in (ROOT / name).rglob('*')
        if p.is_file() and not LEFT_OUT & set(p.parts) and p.suffix not in ('.pyc', '.pyd', '.pyo')
    }
    expected |= {
        f'puddlestuff/translations/{p.name}'
        for p in (ROOT / 'puddlestuff' / 'translations').iterdir()
        if p.suffix in ('.qm', '.ts')
    }
    assert sorted(expected - sdist_files(dist.sdist)) == []


def test_sdist_leaves_out_what_git_ignores(dist):
    # CONTRIBUTING.md, Docs: "(git ignores `docs/_build/`)"; JUNK is synthetic.
    assert sorted(set(JUNK) & sdist_files(dist.sdist)) == []


def test_wheel_built_from_the_sdist_is_the_same(dist, tmp_path):
    # README's For packagers: "so a packager can run the tests, build the docs and refresh
    # the translations from it" (a package built from the sdist).
    with tarfile.open(dist.sdist) as t:
        t.extractall(tmp_path / 'sdist', filter='data')
    [top] = (tmp_path / 'sdist').iterdir()
    [wheel] = build(top, tmp_path / 'dist', '--wheel').glob('*.whl')
    assert wheel_files(wheel) == wheel_files(dist.wheel)
    assert metadata(wheel).as_string() == metadata(dist.wheel).as_string()


def normalized(name):
    """A project's name as PyPI compares it (PEP 503)."""
    return re.sub(r'[-_.]+', '-', name).lower()


def requirements():
    """The projects requirements.in names."""
    lines = (ROOT / 'requirements.in').read_text(encoding='utf-8').splitlines()
    return {
        normalized(re.match(r'[\w.-]+', line.strip()).group())
        for line in lines
        if line.strip() and not line.strip().startswith('#')
    }


def packagers_section():
    """README.md's For packagers section, up to the next section."""
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    return re.search(r'^## For packagers\n(.*?)(?=^## |\Z)', text, re.M | re.S).group(1)


def packagers_links():
    """The PyPI projects the For packagers section links to."""
    return {normalized(name) for name in re.findall(r'\(https://pypi\.org/project/([^/)]+)/?\)', packagers_section())}


def test_packagers_section_links_every_requirement():
    # CONTRIBUTING.md: "To change one, edit requirements.in (minimum versions only)"; README's
    # For packagers: "requirements.in gives the minimum versions".
    assert sorted(requirements() - packagers_links()) == []


def test_packagers_section_links_only_requirements():
    # README's For packagers lists what a distribution package needs, and nothing puddletag
    # dropped: "puddletag no longer uses configobj, PyQt5, lxml or Levenshtein".
    assert sorted(packagers_links() - requirements()) == []


def test_packagers_section_gives_the_oldest_python():
    # tests.yml: "Every supported Python, from the oldest (requires-python in
    # pyproject.toml) to the newest."; README's For packagers: "puddletag is developed and
    # tested on Python 3.14 and later".
    oldest = min(ci_pythons(), key=lambda v: tuple(map(int, v.split('.'))))
    assert f'tested on Python {oldest} and later' in packagers_section()


def test_packagers_section_gives_the_oldest_setuptools():
    # README's For packagers: "puddletag builds with setuptools 77 or later, from
    # `pyproject.toml`".
    data = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    [requires] = data['build-system']['requires']
    match = re.fullmatch(r'setuptools>=(\d+)', requires)
    assert match, requires
    assert f'setuptools {match.group(1)} or later' in packagers_section()


def test_wheel_declares_the_metainfos_license(dist):
    # Core metadata, License-Expression: "Text string that is a valid SPDX license
    # expression".
    meta = metadata(dist.wheel)
    assert meta['License-Expression'] == metainfo().findtext('project_license')
    assert meta['License'] is None
    assert [c for c in meta.get_all('Classifier') if c.startswith('License ::')] == []


def test_wheel_summary_is_the_metainfos(dist):
    # Core metadata, Summary: "A one-line summary of what the distribution does."; AppStream,
    # summary: "A short summary of what this component does."
    [summary] = [s for s in metainfo().iterfind('summary') if not s.attrib]
    assert metadata(dist.wheel)['Summary'] == summary.text


def test_wheel_links_the_metainfos_addresses(dist):
    # Core metadata, Home-page: "Per PEP 753, use Project-URL (multiple-use) instead".
    meta = metadata(dist.wheel)
    urls = {u.get('type'): u.text for u in metainfo().iterfind('url')}
    assert sorted(meta.get_all('Project-URL')) == [
        f'Homepage, {urls["homepage"]}',
        f'Source, {urls["vcs-browser"]}',
    ]
    assert meta['Home-page'] is None
    assert meta['Download-URL'] is None


def test_testpypi_wheel_carries_the_run_number(tmp_path):
    # publish-to-pypi.yml: "A push to master publishes to TestPyPI (as <version>.post<run>)";
    # 42 is a synthetic run number.
    from puddlestuff import version_string

    src = copy_tree(tmp_path / 'src')
    text = (ROOT / '.github' / 'workflows' / 'publish-to-pypi.yml').read_text(encoding='utf-8')
    command = re.search(r'^ *(sed -i .*puddlestuff/__init__\.py)$', text, re.M).group(1)
    subprocess.run(['bash', '-c', command], cwd=src, check=True, env=os.environ | {'GITHUB_RUN_NUMBER': '42'})
    [wheel] = build(src, tmp_path / 'dist', '--wheel').glob('*.whl')
    assert metadata(wheel)['Version'] == f'{version_string}.post42'


def test_setup_py_install_puts_the_same_files_as_the_wheel(dist, tmp_path):
    # README's For packagers: "`setup.py` only keeps `python3 setup.py install` working".
    src = copy_tree(tmp_path / 'src')
    root = tmp_path / 'root'
    result = subprocess.run(
        [sys.executable, 'setup.py', 'install', '--root', str(root)], cwd=src, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr[-3000:]
    package, data, commands = set(), set(), []
    for path in root.rglob('*'):
        parts = path.relative_to(root).parts
        if not path.is_file() or '__pycache__' in parts or any(p.endswith('.egg-info') for p in parts):
            continue
        if 'puddlestuff' in parts:
            package.add('/'.join(parts[parts.index('puddlestuff') :]))
        elif 'share' in parts:
            data.add('/'.join(parts[parts.index('share') :]))
        elif parts[-2:] == ('bin', 'puddletag'):
            commands.append(path)
    files = wheel_files(dist.wheel)
    assert package == {n for n in files if n.startswith('puddlestuff/')}
    assert data == {n.split('.data/data/', 1)[1] for n in files if '.data/data/' in n}
    assert len(commands) == 1
