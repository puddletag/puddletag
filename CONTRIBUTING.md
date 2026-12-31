# Contributing to puddletag

Thanks for helping. This file is for anyone who wants to fix a bug, add
a feature, or improve the docs or a translation.

- Questions and ideas go to
  [Discussions](https://github.com/puddletag/puddletag/discussions), bugs
  to the [issue tracker](https://github.com/puddletag/puddletag/issues).
  In puddletag, Help > Report a problem fills a report in for you.
- Issues labelled [good first
  issue](https://github.com/puddletag/puddletag/labels/good%20first%20issue)
  are a good place to start.
- For a larger change, open an issue first, so we can agree on the
  approach before you spend time on it.
- Translating needs no code: the [translation
  guide](https://docs.puddletag.net/source/translate.html) says how.

## Setting up

You need git, make and Python 3.14 or later (releases are built and
tested on 3.15).

    git clone https://github.com/puddletag/puddletag.git
    cd puddletag
    python3 -m venv venv
    venv/bin/pip install -r requirements.txt -r requirements-dev.txt
    venv/bin/python puddletag [folder or files]

Each start writes a log of every level to `~/.local/state/puddletag/`
(Help → Messages shows it). A few tests also need ffmpeg, mpcenc,
fpcalc, appstreamcli, desktop-file-validate, groff and Xvfb (on Debian
and Ubuntu: `ffmpeg musepack-tools libchromaprint-tools appstream
desktop-file-utils groff-base xvfb`); without them, those tests are
skipped.

## Running the tests

    make test                       # everything
    make test ARGS='-m "not ui"'    # without the main window's tests
    make test ARGS=tests/ui/test_smoke.py::test_open_dir_loads_files_and_tags
    make test ARGS='--cov --cov-report=term-missing'
    make test ARGS='-p randomly'          # in a random order
    make test ARGS=--slow-threads=end     # or =start: every thread is late
    make lint                       # checks the spelling and the code
    make format                     # formats the code

The tests run headless, in a temporary home folder and without the
network, so they never touch your settings or your music. Most make
their own audio files. Expected values come from the docs or from real
reports, not from what the code happens to do; a known bug is a strict
`xfail` that says what differs.

`venv/bin/python tests/benchmark.py 20000` makes 20,000 silent files
(1,000 without a number; `--covers` gives each a cover) and prints how
long their folder takes to load, the memory a file takes and how long
Select All takes. It never touches your settings or your music either.
To see what a change does, run it a few times before and after.

`make lint` runs codespell and ruff, both set up in `pyproject.toml`. A
word that is right but flagged (a name, an ID3 frame) goes in
`ignore-words-list`. A misspelling quoted from a report gets `[sic]`
after it or, where that would change a text the code uses,
`# codespell:ignore <word>` at the end of the line.

ruff finds likely bugs (`pyproject.toml` says which), unsorted imports
and outdated syntax; `venv/bin/ruff check --fix` fixes most of them. An
import kept only for what it does when imported gets `# noqa: F401` and
the reason at the end of its line. An `except Exception` that must stay
gets `# noqa: BLE001` and the reason; one that logs the error with
`exc_info` needs none.

Run `make format` before you commit: lines go up to 120 characters, and
strings take single quotes. Two commands to run once:

    pre-commit install
    git config blame.ignoreRevsFile .git-blame-ignore-revs

The first needs [pre-commit](https://pre-commit.com/) installed. It has
git format the files you commit; when that changes one, the commit stops,
so you can add the file and commit again. The second has `git blame` skip
the commit that formatted everything.

## Sending a pull request

- Branch from `master`, one topic to a pull request.
- Add tests: a fix comes with a test that fails without it.
- Text users see goes through `translate()` (see Translations).
- A change users will notice adds its line to `CHANGELOG.md` (see
  below).
- To bring in what changed on `master`, while you work on the pull request
  or before it's merged (it must be up to date by then), rebase the
  branch, never merge `master` into it: pull requests are merged by
  rebasing, to keep the history linear. Use "Update with rebase" in the
  menu of the pull request's "Update branch" button (its default is a
  merge), or:

      git pull --rebase https://github.com/puddletag/puddletag.git master
      git push --force-with-lease

### Changelog

`CHANGELOG.md` follows [Keep a Changelog
1.1.0](https://keepachangelog.com/en/1.1.0/). Add your line under
`## [Unreleased]`, in Added, Changed, Deprecated, Removed, Fixed or
Security, in the same commit as the change. Only what users notice or
have to act on gets a line: a new feature, a feature that didn't work at
all, lost data, a common crash, a saved pattern or action that now gives
a different result, settings reset, a new dependency. Not refactors,
tests, small fixes or dependency bumps. Write it for users (what they
see and do) and name the issues it fixes (`#1105`). Write a word in
angle brackets, such as the Artwork window's `<keep>`, as `\<keep\>`, or
in backticks: GitHub and the docs take `<keep>` for HTML and leave it
out, and `tests/unit/test_release.py` fails on it.

## What CI checks

Every pull request runs the tests on Python 3.14 and 3.15, builds the
docs, checks the spelling and runs ruff. The required check, "All tests
passed", passes only when all of them did. A new push cancels the checks
still running on the commit before it, whose "All tests passed" then
fails: only the last commit's counts. Coverage goes to
[Codecov](https://app.codecov.io/gh/puddletag/puddletag), whose checks
only inform. To reproduce a failure, run `make lint`, or `make test`
with the test's name; CI installs the system packages listed in
`.github/workflows/tests.yml`.

## Translations

When you add, change or remove a text in `translate()`, in
`data/shortcuts` or `data/menus`, in a function's docstring, in a tool
window's name, in the launcher, or in the desktop file's `GenericName`
or `Comment` or the metainfo's summary, description or captions
(`puddletag.desktop`, `net.puddletag.puddletag.metainfo.xml`), run
`venv/bin/python update_translation.py de` (any existing language): it
refreshes `puddlestuff/translations.py` and every `.ts` file in
`puddlestuff/translations/` with PySide6's `lupdate`, from
`requirements-dev.txt`, and `tests/unit/test_translation_files.py`
fails until you do. It also copies each `.ts` file's translations of
those texts into the two files (`Comment[de]=` lines, `xml:lang="de"`
elements): run it after adding a translation too;
`tests/unit/test_desktop_files.py` fails until you do. Give a
plural's count as `translate()`'s fourth argument: `lupdate` leaves
out a text whose count is given as `n=`. Never give `translate()` or
`QT_TRANSLATE_NOOP` an f-string: the `.ts` files would hold its braces,
which never match the text shown. Write `{}` and call `.format()` on the
translation, or `%s` in a message, which logging fills in. Nor write
`translate()` inside an f-string's braces: `lupdate` doesn't find it
there. Give the translation a name first. Where the count can be 1, give
that case a text of its own, since English shows the source text: "Move
this file to the trash?" and "Move %n files to the trash?". A text that
is also a key or a saved name is marked where it is written with
`QT_TRANSLATE_NOOP(context, text)` and translated where it is shown. A
text shown without either fails `tests/unit/test_untranslated_texts.py` or
`tests/ui/test_shown_texts.py`. When you correct a text that already has
translations, correct its `<source>` in every `.ts` file as well (a
refresh would drop its translations), then rebuild the `.qm` files with
`lrelease puddlestuff/translations/*.ts` (Debian's
`qttools5-dev-tools`).

## Docs

The site, [docs.puddletag.net](https://docs.puddletag.net/), is built
from `docs/` with Sphinx and published on every push to `master`. To build it as CI does, in a venv
of its own with `requirements-docs.txt` installed: `sphinx-build -W
--keep-going -b html docs docs/_build/html` (git ignores `docs/_build/`).
The pages' pictures are made by `venv/bin/python
docs/make_screenshots.py`; rerun it when a window they show changes.

A command's default keys come from `puddlestuff/data/shortcuts` and
`data/menus` through `docs/default_keys.py`: the Keyboard shortcuts page
lists them (`.. default-keys::`), and a Menus heading shows its
command's first key with the `:key:` role and the command's name there,
as in `` Save :key:`&Save` ``.

## Dependencies

`requirements.txt` pins every dependency exactly, the transitive ones
too, and the published package installs exactly those: that's on
purpose, so don't loosen it. To change one, edit `requirements.in`
(minimum versions only) and run `venv/bin/pip-compile`; the dev tools
and the docs have their own `requirements-dev.in` and
`requirements-docs.in`, compiled the same way. CI tests both Pythons
with these pins, so each pin needs wheels for both.

## Releases

The maintainer makes them: [RELEASING.md](RELEASING.md) says how.
