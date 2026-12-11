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

Then there’re _Functions_, which can do things like replace text, trim it, do case conversions, etc. _Actions_ can automate repetitive tasks. Doing web lookups using Discogs (does cover art too!), FreeDB and MusicBrainz is also supported. There’s quite a bit more, but I’ve reached my comma quota.

Supported formats: ID3v1, ID3v2 (mp3, and in AIFF, DSF and DSDIFF files), MP4 (mp4, m4a, etc.), VorbisComments (ogg, opus, flac), APEv2 (Musepack mpc, Monkey’s Audio ape, WavPack wv) and Windows Media (wma).


## Dependencies

puddletag uses several third-party modules to performs its tasks:

- [Python](https://www.python.org/) 3.14 or later
- [PyQt6](https://pypi.org/project/PyQt6/), for the GUI.
- [configobj](https://pypi.org/project/configobj/)
- [pyparsing](https://pypi.org/project/pyparsing/) , takes care of the parsing
- [Mutagen](https://pypi.org/project/mutagen/), used as the tagging lib
- [pyacoustid](https://pypi.org/project/pyacoustid/) (recommended), for AcoustID support
- [Chromaprint](https://acoustid.org/chromaprint)'s fpcalc program (recommended), for AcoustID support: a system package, not a Python one (`libchromaprint-tools` on Debian, Ubuntu and Mint)
- [unidecode](https://pypi.org/project/Unidecode/)
- [send2trash](https://pypi.org/project/Send2Trash/)

## How to install

### PyPI

Puddletag is available on [PyPI](https://pypi.org/project/puddletag/).

In addition to the full releases, every time we merge a PR or commit a change, we automatically release a new version on [TestPyPI](https://test.pypi.org/project/puddletag/), so if you want to try a brand new feature or a recent bugfix, you can give these pre-releases a try.

There are several tools to install puddletag via PyPI, for example [pip](https://packaging.python.org/en/latest/tutorials/installing-packages/#installing-to-the-user-site), [pipx](https://pypa.github.io/pipx/installation/), [pipenv](https://pipenv.pypa.io/en/latest/), and several others. Choose the one that suits best your workflow, but we strongly recommend installing third-party software into an isolated environment, for example with `pipx install puddletag`, or with pip inside a [virtual environment](https://docs.python.org/3/library/venv.html).

pip, pipx and uv install puddletag's Python modules only. For AcoustID lookups, also install Chromaprint's fpcalc program from your system's packages (`libchromaprint-tools` on Debian, Ubuntu and Mint) or from [acoustid.org/chromaprint](https://acoustid.org/chromaprint).

### Distributions package

Here below is a list of the distributions and platforms where puddletag is available, and how to install it:

<details>
<summary><b>Debian</b></summary>

`apt install puddletag`

Contact: @sandrotosi
</details>

<details>
<summary><b>Gentoo</b></summary>

1. overlay: https://github.com/istitov/stuff/
1. add overlay: `sudo layman -a stuff`
1. install: `sudo emerge -av puddletag`

Contact: @DolphinStKom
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

Available for channels 24.05 and unstable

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

First, you need to install the dependencies; this step is different depending on the distribution; on Debian testing or unstable (Debian 13's Python 3.13 is older than the 3.14 puddletag needs) you can run:

```
apt install python3 python3-mutagen python3-configobj python3-pyparsing python3-pyqt6 python3-pyqt6.qtsvg python3-unidecode python3-send2trash python3-acoustid libchromaprint-tools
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

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md): setting up, running the tests and sending a pull request.

## License

`puddletag` is licensed under the GPLv3, which you can find in its entirety at  [http://www.gnu.org/licenses/gpl-3.0.html](http://www.gnu.org/licenses/gpl-3.0.html)  
