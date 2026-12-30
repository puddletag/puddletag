# AGENTS.md

puddletag is a PyQt6 audio tag editor with a spreadsheet layout (similar to
Mp3tag). The importable package is `puddlestuff/`; `puddletag` at the repo root
is the launcher script, not a module.

## Commands

- Run from source: `venv/bin/python puddletag [dir-or-files]` (`--langfile path.qm`,
  `--fontsize N`). The local `venv/` already has
  the dependencies.
- Dependencies and CI: read `CONTRIBUTING.md`; publishing and releases
  (`release.py`): read `RELEASING.md`. Read both before changing
  `requirements*`, `pyproject.toml`, `setup.py`, `release.py` or
  `.github/`. A push to `master` publishes a public pre-release to
  TestPyPI.
- Tests (pytest, run headless):
  - Linting: `make lint` checks the spelling with codespell and the code
    with ruff, both set up in `pyproject.toml` (`[tool.codespell]`,
    `[tool.ruff]`). `tests/unit/test_spelling.py` and
    `tests/unit/test_lint.py` fail on what it finds. CONTRIBUTING.md says
    how to accept a word or quote a misspelling. Read every change
    `ruff check --fix` makes: it drops an import kept for what it does on
    import, or a fixture imported from another test module.
  - Format: run `make format` after changing Python code; `make lint`
    fails until you do. Where pre-commit is installed, its hook
    (`.pre-commit-config.yaml`) formats the files of each commit.
  - `make test` runs everything. Add `ARGS='-m "not ui"'` to skip the tests
    that build the main window, or name one test:
    `make test ARGS=tests/ui/test_smoke.py::test_open_dir_loads_files_and_tags`.
  - Coverage: `make test ARGS='--cov --cov-report=term-missing'`.
  - Flaky tests: a test waits for what it checks, not for a message that
    comes before it (a `PuddleThread` sends its last message before it
    ends). After writing a test of something a thread does, run it with
    `ARGS=--slow-threads=start` and `ARGS=--slow-threads=end`.
    `.github/workflows/flaky-tests.yml` runs the suite every week with
    neither and with each, in the order of the files and in a random one
    (`-p randomly`).
  - `tests/conftest.py` points HOME and the XDG dirs at a temp sandbox before
    puddlestuff is imported, because it fixes its config paths at import time.
    Never import puddlestuff in a test before that conftest has run.
  - Autouse guards fail a test on any modal dialog without a queued answer
    (`dialogs.answer('QMessageBox.question', ...)`) and on any network
    access. Both also record what happened, so a test still fails when
    puddletag swallows the error in an `except Exception`.
  - `make_audio` creates synthetic files: one second of silence (longer
    with `seconds=`) carrying only the tags the test passes (its docstring
    says how each format is made). Without a program or encoder a format
    needs, its tests skip
    locally but fail in CI (the `CI` env var is set).
  - Expected values come from the docs (`docs/`) or from real reports
    (linked issues, discussions, scripts users shared), never from reading
    the code. Where the code disagrees, flag it to the maintainer before
    writing the case either way: users are likely used to what the program
    does, so the docs may be what needs fixing. Once they decide the code
    is wrong, the case is a strict `xfail` that names what differs or
    links the open issue, so it fails once fixed. Invented inputs are
    labelled synthetic.
  - Every format puddletag registers is tested with every feature (file
    information, field names, multiple values and non-ASCII text, cover
    art, removing fields and tags), on files `make_audio` creates at
    test time. External files are only for what synthetic ones can't
    show: tags as other programs wrote them.
  - Real files come from public-domain sources with a reliable license
    (Musopen's CC0 and public-domain recordings, Wikimedia Commons), not
    from anyone's library. Each fixture keeps the file's tags byte for byte
    and only the first audio frames, and a README next to the fixtures
    records its source URL and license.
  - `mainwin` builds a fresh MainWin on an empty profile. Its teardown
    disconnects the module-level signal emitters that MainWin wires to its
    own widgets.
  - In `tests/ui/`, `user` drives the window: `user.load(folder)` opens
    files, `user.pick(combo, text)` picks from a list, and the `loaded`
    fixture is three MP3s already open. `in_file(path)` in `tag_values.py`
    reads a file's tags, `in_table(table)` those the File-View lists.
  - Never wait a fixed time. Wait for what happens with
    `qtbot.waitUntil`. For what must not happen, call
    `user.wait_until_idle()`, then check.
- Import `puddlestuff.resource` before other puddlestuff modules outside the
  app. It registers the `data:`/`icons:`/`translations:` Qt search paths that
  other modules use at import time.
- Docs: Sphinx sources are in `docs/`. CI builds them and publishes the site,
  docs.puddletag.net, on every push to master; CONTRIBUTING.md's Docs section
  has the build command. `make html` there builds a local copy into
  `docs/_build/`, which git ignores.
- Translations: `venv/bin/python update_translation.py <locale>` refreshes the
  generated part of `puddlestuff/translations.py` and every `.ts` file in
  `puddlestuff/translations/`, with the `lupdate` of the PySide6 that
  `requirements-dev.txt` pins (a separate program; puddletag uses PyQt6),
  writing no line numbers. User-visible
  strings go through `translate(context, text)` from `puddlestuff.translations`.

## Architecture

**Startup and config.** The `puddletag` script builds `MainWin` from
`puddlestuff/puddletag.py`. Config is JSON under `$XDG_CONFIG_HOME/puddletag/`,
read and written through `PuddleConfig` in `puddleobjects.py` (its docstring
still says INI). User plugins, actions and translations live under
`$XDG_DATA_HOME/puddletag/`. `constants.py` defines all paths. The man
page (`puddletag.1`) describes these folders and the environment variables
puddletag reads in its FILES and ENVIRONMENT sections, which no test checks:
change it with them.

**Components are wired by signal name.** Docks and the main window never
connect to each other directly. Each control declares `self.emits` (signal
names) and `self.receives` (`(name, slot)` pairs), and `connect_controls()` in
`puddletag.py` matches them by name at startup. `PuddleDock._controls` maps
control names to instances. A dock is a module in `puddlestuff/mainwin/` with a
`control = (title, WidgetClass, dock_area, visible)` tuple, listed in
`create_tool_windows()` and in `update_translation.parse_dialogs()`. Plugins
wire themselves with `puddlestuff.plugins.connect_control()`.

**Shared `status` object.** One `PuddleStatus`, injected as a module global
(`mainwin.funcs.status`, `tagmodel.status`, `plugins.status`, ...), exposes
state such as `selectedfiles`, `selectedrows`, `previewmode`, `table`, `model`
and `dialogs`. Read anything, but write only keys you created.

**Messages go through `logging`.** Never `print()` or show a
`QMessageBox.warning`/`information`/`critical`; a test fails on either. Log
the message at its level, with its text marked
`QT_TRANSLATE_NOOP('Messages', '... %s')` and the values as logging's
arguments: `messages.notice` for something puddletag changed for the user,
`warning` for something refused or left out, `error` for a command that
failed. Report a caught exception with `exc_info=error` and
`extra={'expected': messages.expected(error)}`, and end the text with
`messages.reason(error)`: a failure the user can put right (no permission, a
full disk, a missing library) then shows one line, with its traceback only in
the log file, and any other error, a damaged file's too, keeps its traceback
in the message's details. `messages.log_text` does so for a `messages.Text`.
`messages.py` keeps the session's messages for the Messages window
(Help > Messages), which opens by itself for a warning or an error; the log
file, one per session in `constants.LOGDIR`, keeps every level in English,
with every traceback. A question that needs an answer stays a dialog.

**Web requests go through `http.fetch`** (`puddlestuff/http.py`), never
through `urllib.request`, `requests` or another client; a test fails on
any other way out. It sends the user agent, keeps the requests to a host
apart, asks a busy server once more and turns every failure into a
`RetrievalError`. A tag source calls `tagsources.fetch`, which also shows
in the window that a server is busy.

**Menus, toolbar and shortcuts are data.** `puddlestuff/data/shortcuts` defines
each action (`name`, `command`, `control`, the `enabled` signal, icon, tooltip)
and `puddlestuff/data/menus` places actions by name. `connect_actions()` in
`loadshortcuts.py` connects `command` to a function in `mainwin/funcs.py` when
`control` is `mainwin`, or else to a method on the named control. Both files
are copied into the user's config dir. When their `"version"` is below
`loadshortcuts.__version__` (currently 41 in all three places), `check_file`
merges the user's copy into the new defaults, comparing it with the defaults of
its own version, which the package keeps as `data/menus-<N>` and
`data/shortcuts-<N>`. To change either file, first save both as they are as
`data/menus-<old>` and `data/shortcuts-<old>`, then bump all three versions
together and add the new hashes to `RELEASED` in
`tests/unit/test_menus_merge.py`, which fails until you do. Never rename a menu
title or a `shortcut<N>` key: the merge sees a removal and an addition, and the
user's changes to it are lost. Never rename a command's `name` in
`data/shortcuts` either: the keys users set in Preferences are saved under it.

**Tag I/O (`puddlestuff/audioinfo/`).** One module per format family (`id3`,
`vorbis`, `apev2`, `mp4`, `wma`) on top of mutagen, each registered through
`filetype`/`filetypes`. What the formats' tag classes do alike is in
`util.FormatTag`, their base. `audioinfo.Tag(filename)` picks the class by
extension, then by mutagen's score. A tag is dict-like: a field name maps to a
list of strings, and `__`-prefixed keys are read-only file info (`__path`,
`__length`, `__image`, ...). In `mp4.py`, a new atom needs an entry in both the
atom-to-name dict and the name-to-(getter, setter) dict. Cross-format aliases
are set by `setmapping()` at the bottom of `audioinfo/__init__.py`.

**Scripting engine.** `findfunc.py` parses pattern strings (`%field%`,
`$func(args)`) with pyparsing, for format, tag-to-filename, filename-to-tag and
actions. The functions are the `functions` dict in `functions.py`, whose top
docstring is the contract: the first parameter's name picks the input (`text`
for a field value; `tags`/`m_tags`/`r_tags` for tag dicts), `None` is returned
on failure, and the docstring format generates the function's editor UI in
`actiondlg.py`. Actions are saved function chains (`.action` files).

**Main table.** `tagmodel.py` holds `TagModel`/`TagTable`: the loaded files,
the per-file undo history, and preview mode (edits staged in memory until
written; see also `mainwin/previews.py`). A listed file's covers stay in the
file, and so does mutagen's object when there are covers: `images` and
`mut_obj` read them back, and raise an `OSError` when they can't. To count or
compare covers use `image_digests()`, which reads nothing; to show them,
`read_images()`, which keeps nothing.

**Tag sources (`puddlestuff/tagsources/`, UI in `mainwin/tagsources.py`).**
Web lookups, each module exposing `info`, a class with `name`, `group_by`,
`search`/`keyword_search` and `retrieve`. Built-in modules are listed by name
in `tagsources/__init__.py`, where an `ImportError` (e.g. a missing optional
dependency) leaves the source out with a warning in Messages.
`tagsources/mp3tag/` runs Mp3tag `.src` web-source scripts.

**Plugins.** A directory with an `info` file (an INI file, read with
`configparser`, whose `[info]` section needs `name`, `author`,
`description`, `version` and `puddletag_version`, or the plugin is
skipped) and an `__init__.py` that may
export `functions`, `functions_no_preview`, `tagsources`, `dialogs`,
`musiclibs` and/or `init(parent)`. Plugins are found in `puddlestuff/plugins/`
and in the user plugin dir, and imported as `puddlestuff.plugins.<dir>` only if
enabled in the `plugins.to_load` config key.
