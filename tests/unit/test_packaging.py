"""What a pip install gets: the wheel built from this tree, as the
publishing workflow builds it (python -m build --wheel)."""
import email.parser
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
# What setup.py reads, or installs besides the package.
SETUP_FILES = ['README.md', 'puddletag', 'puddletag.1', 'puddletag.desktop', 'puddletag.png',
               'pyproject.toml', 'requirements.txt', 'setup.py']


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


@pytest.mark.xfail(strict=True, reason="setup.py's classifiers name no Python version")
def test_wheel_names_every_python_ci_tests(tmp_path):
    # tests.yml: "Every supported Python, from the oldest (python_requires in setup.py) to
    # the newest."; CONTRIBUTING.md: "Every pull request runs the tests on Python 3.14 and 3.15".
    text = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text()
    versions = re.findall(r"'([^']+)'", re.search(r"python-version: \[([^\]]*)\]", text).group(1))
    assert versions
    with zipfile.ZipFile(build_wheel(tmp_path)) as wheel:
        [name] = [n for n in wheel.namelist() if n.endswith('.dist-info/METADATA')]
        metadata = email.parser.Parser().parsestr(wheel.read(name).decode())
    oldest = min(versions, key=lambda v: tuple(map(int, v.split('.'))))
    assert metadata['Requires-Python'] == f'>={oldest}'
    prefix = 'Programming Language :: Python :: '
    assert sorted(c for c in metadata.get_all('Classifier') if c.startswith(prefix + '3.')) == \
        sorted(prefix + v for v in versions)
