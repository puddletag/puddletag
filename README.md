# puddletag

[![CI](https://img.shields.io/github/actions/workflow/status/puddletag/puddletag/publish-to-pypi.yml?branch=master&label=CI)](https://github.com/puddletag/puddletag/actions/workflows/publish-to-pypi.yml?query=branch%3Amaster)
[![codecov](https://codecov.io/gh/puddletag/puddletag/graph/badge.svg)](https://codecov.io/gh/puddletag/puddletag)
[![PyPI](https://img.shields.io/pypi/v/puddletag)](https://pypi.org/project/puddletag/)
[![TestPyPI](https://img.shields.io/badge/dynamic/xml?url=https%3A%2F%2Ftest.pypi.org%2Frss%2Fproject%2Fpuddletag%2Freleases.xml&query=%2Frss%2Fchannel%2Fitem%5B1%5D%2Ftitle&prefix=v&label=TestPyPI)](https://test.pypi.org/project/puddletag/)
[![Python](https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fpuddletag%2Fpuddletag%2Fmaster%2F.github%2Fworkflows%2Ftests.yml&query=%24.jobs.tests.strategy.matrix%5B%27python-version%27%5D&label=python)](https://github.com/puddletag/puddletag/blob/master/.github/workflows/tests.yml)
[![Packaged in](https://repology.org/badge/tiny-repos/puddletag.svg)](https://repology.org/project/puddletag/versions)
[![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](https://github.com/puddletag/puddletag/blob/master/LICENSE)
[![Docs](https://img.shields.io/badge/docs-docs.puddletag.net-blue)](https://docs.puddletag.net/)

![Screenshot](https://raw.githubusercontent.com/puddletag/puddletag/master/docs/screenshots/5.png)

puddletag is an audio tag editor (primarily created) for GNU/Linux similar to the Windows program, Mp3tag. Unlike most taggers for GNU/Linux, it uses a spreadsheet-like layout so that all the tags you want to edit by hand are visible and easily editable.

The usual tag editor features are supported like extracting tag information from filenames, renaming files based on their tags by using patterns and basic tag editing.

Then there’re _Functions_, which can do things like replace text, trim it, do case conversions, etc. _Actions_ can automate repetitive tasks. Doing web lookups using Discogs (does cover art too!), FreeDB, MusicBrainz and AcoustID is also supported. There’s quite a bit more, but I’ve reached my comma quota.

Supported formats: ID3v1, ID3v2 (mp3, and in AIFF, DSF, DSDIFF and WAV files), MP4 (mp4, m4a, etc.), VorbisComments (ogg, opus, flac), APEv2 (Musepack mpc, Monkey’s Audio ape, WavPack wv) and Windows Media (wma).

New to puddletag? The [quick start](https://docs.puddletag.net/source/quickstart.html) takes you from opening a folder to a renamed album in five minutes, and the [FAQ](https://docs.puddletag.net/source/faq.html) answers the questions asked most often.


## How to install

### PyPI

Puddletag is available on [PyPI](https://pypi.org/project/puddletag/).

In addition to the full releases, every time we merge a PR or commit a change, we automatically release a new version on [TestPyPI](https://test.pypi.org/project/puddletag/), so if you want to try a brand new feature or a recent bugfix, you can give these pre-releases a try.

There are several tools to install puddletag via PyPI, for example [pip](https://packaging.python.org/en/latest/tutorials/installing-packages/#installing-to-the-user-site), [pipx](https://pypa.github.io/pipx/installation/), [pipenv](https://pipenv.pypa.io/en/latest/), and several others. Choose the one that suits best your workflow, but we strongly recommend installing third-party software into an isolated environment, for example with `pipx install puddletag`, or with pip inside a [virtual environment](https://docs.python.org/3/library/venv.html).

puddletag is developed and tested on Python 3.14 and later, and the package on PyPI installs only there. Where the system's Python is older (Debian 13, Ubuntu 24.04), `uv tool install --python 3.15 puddletag` downloads Python 3.15, the version releases are built on. pipx and uv install the `puddletag` command but no menu entry or icon: start it from a terminal, or install your distribution's package. And pip, pipx and uv install Python modules only: for AcoustID lookups, also install Chromaprint's fpcalc program from your system's packages (`libchromaprint-tools` on Debian, Ubuntu and Mint) or from [acoustid.org/chromaprint](https://acoustid.org/chromaprint).

### Distributions package

Here below is a list of the distributions and platforms where puddletag is available, and how to install it:

<details>
<summary><b>Debian</b></summary>

`apt install puddletag`

Debian 13 (stable) has puddletag 2.4.0 and keeps it: puddletag 3.0.0 and later are developed and tested on Python 3.14 and later, and Debian 13 has 3.13.

Contact: @sandrotosi
</details>

<details>
<summary><b>Gentoo</b></summary>

`emerge --ask media-sound/puddletag` (in testing: `~amd64`)
</details>

<details>
<summary><b>Arch Linux</b></summary>

puddletag is currently part of the [AUR](https://aur.archlinux.org/packages/puddletag/):

```
git clone https://aur.archlinux.org/puddletag.git
cd puddletag
makepkg -si
```

</details>

<details>
<summary><b>Fedora</b></summary>

Available since Fedora 32.

`dnf install puddletag`
</details>

<details>
<summary><b>Nix</b></summary>

On NixOS:
```
nix-env -iA nixos.puddletag
```

On Non NixOS:
```
# without flakes:
nix-env -iA nixpkgs.puddletag
# with flakes:
nix profile install nixpkgs#puddletag
```

NixOS configuration:
Add the following Nix code to your NixOS Configuration, usually located in `/etc/nixos/configuration.nix`
```
  environment.systemPackages = [
    pkgs.puddletag
  ];
```

</details>

<details>
<summary><b>Solus</b></summary>

`eopkg it puddletag`

</details>

<details>
<summary><b>Brew/MacOS</b></summary>

_support needed, open an issue if interested in working on it_
</details>

### Source Code

If you seek the bleeding edge of puddletag, or wanting to contribute (we welcome all contributions!) you can install and/or run via source code.

First, install the libraries listed under [For packagers](#for-packagers), which gives their names on Debian, Fedora and Arch. On Debian testing or unstable:

```
apt install python3 python3-mutagen python3-pyparsing python3-pyqt6 python3-pyqt6.qtsvg qt6-svg-plugins python3-unidecode python3-send2trash python3-acoustid libchromaprint-tools
```

Then, clone the repo and run puddletag:

```sh
git clone 'https://github.com/puddletag/puddletag'
cd 'puddletag'
./puddletag
```

Alternatively you can use a [virtual environment](https://docs.python.org/3/library/venv.html) to install the dependencies, which only requires python and pip to be installed:
```sh
git clone 'https://github.com/puddletag/puddletag.git'
cd 'puddletag'
python3 -m 'venv' 'venv'
venv/bin/pip3 install -r 'requirements.txt'
venv/bin/python3 'puddletag'
```

## For packagers

What a distribution package of puddletag needs.

puddletag is developed and tested on Python 3.14 and later: releases are built on Python 3.15, the tests run on 3.14 and 3.15, and the package's metadata declares 3.14 as the minimum.

| Library | Debian | Fedora | Arch |
|---|---|---|---|
| [Mutagen](https://pypi.org/project/mutagen/) | `python3-mutagen` | `python3-mutagen` | `python-mutagen` |
| [pyacoustid](https://pypi.org/project/pyacoustid/) | `python3-acoustid` | `python3-acoustid` | `python-pyacoustid` |
| [pyparsing](https://pypi.org/project/pyparsing/) | `python3-pyparsing` | `python3-pyparsing` | `python-pyparsing` |
| [PyQt6](https://pypi.org/project/PyQt6/), with QtSvg and Qt's SVG plugins | `python3-pyqt6`, `python3-pyqt6.qtsvg`, `qt6-svg-plugins` | `python3-pyqt6` | `python-pyqt6`, `qt6-svg` |
| [Send2Trash](https://pypi.org/project/Send2Trash/) | `python3-send2trash` | `python3-send2trash` | `python-send2trash` |
| [Unidecode](https://pypi.org/project/Unidecode/) | `python3-unidecode` | `python3-unidecode` | `python-unidecode` |

All of them are required. [requirements.in](https://github.com/puddletag/puddletag/blob/master/requirements.in) gives the minimum versions. The package on PyPI pins the exact versions in [requirements.txt](https://github.com/puddletag/puddletag/blob/master/requirements.txt), the only ones the tests run with: a distribution that builds with its own libraries can relax those pins to requirements.in's minimums, and run the tests against them ([CONTRIBUTING.md](https://github.com/puddletag/puddletag/blob/master/CONTRIBUTING.md#running-the-tests) says how).

Recommended: Chromaprint's fpcalc program (`libchromaprint-tools` on Debian, `chromaprint-tools` on Fedora, `chromaprint` on Arch). The AcoustID tag source fingerprints files with it; without it, AcoustID is still listed, but searching with it or submitting to it says what to install.

Also recommended: Qt's translations (`qt6-translations-l10n` on Debian, `qt6-qttranslations` on Fedora, `qt6-translations` on Arch). Without them, the texts of Qt's own buttons and dialogs stay in English.

puddletag builds with setuptools 77 or later, from `pyproject.toml`: with pip, `python -m build` or any other PEP 517 tool. `setup.py` only keeps `python3 setup.py install` working.

Besides the package and the `puddletag` command, the build installs the desktop file (`share/applications/puddletag.desktop`), the AppStream metadata software centres read (`share/metainfo/net.puddletag.puddletag.metainfo.xml`, whose launchable is `puddletag.desktop`), the icon (`share/icons/hicolor/256x256/apps/puddletag.png` and `share/pixmaps/puddletag.png`) and the man page (`share/man/man1/puddletag.1`).

The source distribution on PyPI also holds the tests and what they read, the docs' sources (`docs/`) and the translations' sources (the `.ts` files, with `update_translation.py`), so a packager can run the tests, build the docs and refresh the translations from it.

puddletag no longer uses configobj, PyQt5, lxml or Levenshtein, which 2.5.0 needed.

## Contributing

See [CONTRIBUTING.md](https://github.com/puddletag/puddletag/blob/master/CONTRIBUTING.md): setting up, running the tests and sending a pull request.

## License

`puddletag` is licensed under the GNU General Public License, version 3 or (at your option) any later version: [LICENSE](https://github.com/puddletag/puddletag/blob/master/LICENSE) holds its text, and [NOTICE](https://github.com/puddletag/puddletag/blob/master/NOTICE) names what puddletag takes from other projects, under their own licenses.  
