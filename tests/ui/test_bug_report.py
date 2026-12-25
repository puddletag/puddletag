"""Report a problem (menus.txt, Help): the report puddletag fills in, shown
for review before it goes to GitHub's issue form
(.github/ISSUE_TEMPLATE/bug_report.yaml), as a user opens, edits, copies
and sends it. The browser is caught before it gets the address.
"""

import logging
import os
import platform
import re
import sys
import types
import urllib.parse

import pytest
from PyQt6.QtCore import QPoint, Qt, QUrl
from PyQt6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton

from puddlestuff import changeset, version_string
from puddlestuff.bugreport import MAX_URL_LENGTH, STEPS_HEADER, ReviewWindow, drop_oldest_step, sanitize, trim_traceback
from puddlestuff.helperwin import ExTags
from test_translated_window import SyntheticTranslation

pytestmark = pytest.mark.ui

Key = Qt.Key
Ctrl = Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier

FORM = 'https://github.com/puddletag/puddletag/issues/new'


@pytest.fixture
def opened(monkeypatch):
    """The addresses handed to the desktop to open in the browser, caught
    there (as in test_help_menu.py)."""
    urls = []

    def open_url(url):
        urls.append(url.toString(QUrl.ComponentFormattingOption.FullyEncoded))
        return True

    monkeypatch.setattr('puddlestuff.puddletag.QDesktopServices.openUrl', open_url)
    return urls


def review_window(qtbot):
    """The review window, once it's open."""
    windows = lambda: [w for w in QApplication.topLevelWidgets() if isinstance(w, ReviewWindow) and w.isVisible()]
    qtbot.waitUntil(lambda: len(windows()) == 1)
    return windows()[0]


def box(window, label):
    """The review window's box under this label (the form's labels)."""
    return window.field(label)


def button(window, text):
    [found] = [b for b in window.findChildren(QPushButton) if b.isVisible() and b.text() == text]
    return found


def fields(url):
    """The form's fields in an issue address, by id."""
    parts = urllib.parse.urlsplit(url)
    assert f'{parts.scheme}://{parts.netloc}{parts.path}' == FORM
    return {name: value for name, [value] in urllib.parse.parse_qs(parts.query, strict_parsing=True).items()}


def open_review(mainwin, qtbot, user):
    """Help > Report a problem, with the review window active."""
    user.click_menu('&Report a problem')
    window = review_window(qtbot)
    user.activate(window)
    return window


def test_report_a_problem_shows_the_report_for_review(mainwin, qtbot, user, opened):
    # menus.txt, Help: "Opens a bug report for puddletag's issue tracker on
    # GitHub, filled in with your system ... Check and edit the text, then
    # click Open on GitHub to finish the issue in your browser ... Nothing
    # is sent until you submit the issue on GitHub."
    user.click_menu('&Report a problem')
    window = review_window(qtbot)

    release = version_string + (f' ({changeset})' if changeset else '')
    assert window.windowTitle() == 'Report a problem'
    assert box(window, 'Title').text() == ''
    assert box(window, 'Current Behavior').toPlainText() == ''
    assert box(window, 'Information about your system').toPlainText().splitlines()[0] == f'Puddletag: {release}'
    assert opened == []

    user.click(button(window, 'Open on GitHub'))

    [url] = opened
    assert sorted(fields(url)) == ['labels', 'system', 'template']
    assert not window.isVisible()


def test_text_typed_in_the_review_goes_to_github(mainwin, qtbot, user, opened):
    # menus.txt, Help: "Check and edit the text, then click Open on GitHub
    # to finish the issue in your browser."
    window = open_review(mainwin, qtbot, user)

    user.click(box(window, 'Current Behavior'))
    user.type('Synthetic: the table stays empty')
    user.click(button(window, 'Open on GitHub'))

    [url] = opened
    assert fields(url)['current'] == 'Synthetic: the table stays empty'


@pytest.mark.parametrize('close', ['click Cancel', 'press Escape'])
def test_cancel_sends_nothing(mainwin, qtbot, user, opened, close):
    # menus.txt, Help: "Nothing is sent until you submit the issue on
    # GitHub." Synthetic: a user who looks at the report and thinks better
    # of it.
    window = open_review(mainwin, qtbot, user)

    if close == 'click Cancel':
        user.click(button(window, 'Cancel'))
    else:
        user.press(Key.Key_Escape)

    assert opened == []
    assert not window.isVisible()


def test_copy_puts_the_report_on_the_clipboard(mainwin, qtbot, user, opened):
    # menus.txt, Help: "Copy puts the text on the clipboard."
    window = open_review(mainwin, qtbot, user)

    user.click(box(window, 'Current Behavior'))
    user.type('Synthetic text')
    user.click(button(window, '&Copy'))

    system = box(window, 'Information about your system').toPlainText()
    assert QApplication.clipboard().text() == (
        '### Current Behavior\n\nSynthetic text\n\n### Information about your system\n\n' + system
    )
    assert window.isVisible()
    assert opened == []


def test_report_too_long_for_the_address_goes_through_the_clipboard(mainwin, qtbot, user, opened, listed):
    # Synthetic: a user pastes a long text. GitHub documents no length for
    # the address (a longer one returns 414 URI Too Long); the limit is the
    # 7500 characters VS Code's issue reporter uses.
    window = open_review(mainwin, qtbot, user)
    QApplication.clipboard().setText('x' * 8000)

    user.click(box(window, 'Current Behavior'))
    user.press(Key.Key_V, Ctrl)
    user.click(button(window, 'Open on GitHub'))

    [url] = opened
    assert len(url) <= MAX_URL_LENGTH
    assert fields(url)['current'] == (
        'The report was too long for the address, so puddletag put it on the clipboard: paste it here.'
    )
    assert 'x' * 8000 in QApplication.clipboard().text()
    assert listed() == [
        (
            'NOTICE',
            'The report is too long to send in the address, so puddletag put it on the '
            'clipboard: paste it into the issue.',
        )
    ]


def attach_box(window):
    return window.findChildren(QCheckBox)[0]


def tick_attach(user, window):
    """Ticks "Attach this session's log" by clicking its box."""
    checkbox = attach_box(window)
    user.click(checkbox, QPoint(6, checkbox.height() // 2))


def log_warning(window):
    [found] = [label for label in window.findChildren(QLabel) if label.text().startswith('The log may hold')]
    return found


def log_box(window):
    return box(window, 'Log')


def test_the_log_is_off_at_first(mainwin, qtbot, user):
    # menus.txt, Report a problem: "**Attach this session's log**, off at
    # first, adds the log of this session to the report in a box of its
    # own".
    window = open_review(mainwin, qtbot, user)

    assert attach_box(window).text() == "Attach this session's &log"
    assert not attach_box(window).isChecked()
    assert not log_box(window).isVisible()
    assert not log_warning(window).isVisible()
    assert not [b for b in window.findChildren(QPushButton) if b.isVisible() and b.text() == 'Save Log...']


def test_attaching_shows_the_warning_and_the_sessions_log(mainwin, qtbot, user):
    # menus.txt, Report a problem: "adds the log of this session to the
    # report in a box of its own: read it before you send it, as it holds
    # the names of your files and folders and some of their tags". Synthetic:
    # a warning, and a debug line naming a file in the home folder.
    window = open_review(mainwin, qtbot, user)
    logging.warning('Synthetic warning')
    logging.debug('Synthetic debug line about %s', os.path.expanduser('~/Music/Synthetic.mp3'))

    tick_attach(user, window)

    assert log_warning(window).isVisible()
    assert log_warning(window).text() == (
        'The log may hold the names of your files and folders and some of '
        "their tags: read it, and remove what you don't want to share, "
        'before you send it.'
    )
    lines = log_box(window).toPlainText().splitlines()
    assert re.fullmatch(r'\[[\d:, -]+\]WARNING:Synthetic warning', lines[-2])
    assert re.fullmatch(r'\[[\d:, -]+\]DEBUG:Synthetic debug line about ~/Music/Synthetic\.mp3', lines[-1])


def test_the_attached_log_has_the_traceback_of_a_failure_shown_in_one_line(mainwin, qtbot, user):
    # menus.txt, Report a problem: "**Attach this session's log**, off at
    # first, adds the log of this session to the report". The log holds the
    # traceback of a failure that Messages shows in one line. Synthetic.
    window = open_review(mainwin, qtbot, user)
    try:
        os.stat('/nowhere/Synthetic.mp3')
    except OSError as e:
        logging.error('Synthetic failure', exc_info=e, extra={'expected': True})

    tick_attach(user, window)

    lines = log_box(window).toPlainText().splitlines()
    [start] = [i for i, line in enumerate(lines) if line.endswith(']ERROR:Synthetic failure')]
    assert lines[start + 1] == 'Traceback (most recent call last):'
    assert lines[-1] == "FileNotFoundError: [Errno 2] No such file or directory: '/nowhere/Synthetic.mp3'"


def test_unticking_hides_the_log_and_ticking_again_keeps_the_edits(mainwin, qtbot, user):
    # menus.txt, Report a problem: "read it before you send it ... and
    # remove what you don't want to share". Synthetic: an edit to the box.
    window = open_review(mainwin, qtbot, user)
    tick_attach(user, window)
    user.click(log_box(window))
    user.press(Key.Key_End, Ctrl)
    user.type('Synthetic edit')
    edited = log_box(window).toPlainText()

    tick_attach(user, window)
    assert not log_box(window).isVisible()
    tick_attach(user, window)

    assert log_box(window).isVisible()
    assert log_box(window).toPlainText() == edited


def test_what_the_box_holds_is_what_is_sent(mainwin, qtbot, user, opened, listed):
    # menus.txt, Report a problem: "With the log attached, **Open on
    # GitHub** puts the whole report on the clipboard for you to paste into
    # the issue".
    window = open_review(mainwin, qtbot, user)
    tick_attach(user, window)
    user.click(log_box(window))
    user.press(Key.Key_End, Ctrl)
    user.type('Synthetic edit')
    text = log_box(window).toPlainText()

    user.click(button(window, 'Open on GitHub'))

    assert QApplication.clipboard().text().endswith(f'### Log\n\n```\n{text}\n```')
    assert text.endswith('Synthetic edit')
    [url] = opened
    assert fields(url)['current'] == (
        'The report was too long for the address, so puddletag put it on the clipboard: paste it here.'
    )
    assert [(level, message) for level, message in listed() if level == 'NOTICE'] == [
        (
            'NOTICE',
            'The report is too long to send in the address, so puddletag put it on the clipboard: '
            'paste it into the issue.',
        )
    ]


def test_save_log_writes_the_box(mainwin, qtbot, user, tmp_path, dialogs):
    # menus.txt, Report a problem: "**Save Log...** saves the box's text to
    # a file you can drop into the issue instead." Synthetic: an accented
    # warning.
    logging.warning('Synthetic café')
    window = open_review(mainwin, qtbot, user)
    tick_attach(user, window)
    out = tmp_path / 'report.log'
    dialogs.answer('QFileDialog.getSaveFileName', (str(out), ''))

    user.click(button(window, 'Save Log...'))

    assert out.read_text(encoding='utf-8') == log_box(window).toPlainText()
    assert 'WARNING:Synthetic café' in out.read_text(encoding='utf-8')
    [(name, args, _)] = dialogs.calls
    assert (name, args[1]) == ('QFileDialog.getSaveFileName', 'Save the log')
    assert re.fullmatch(r'puddletag-\d{8}-\d{6}\.log', os.path.basename(args[2]))
    assert os.path.dirname(args[2]) == os.path.expanduser('~')


def test_a_log_too_long_for_github_keeps_its_newest_lines(mainwin, qtbot, user, opened):
    # Synthetic: 70,000 characters of debug lines. menus.txt names no limit;
    # GitHub's issue body takes 65,536 characters (known GitHub behaviour,
    # not verified here).
    window = open_review(mainwin, qtbot, user)
    for n in range(700):
        logging.debug('Synthetic filler %04d %s', n, 'x' * 70)
    logging.debug('Synthetic newest line')
    tick_attach(user, window)
    lines = log_box(window).toPlainText().splitlines()
    assert sum(len(line) + 1 for line in lines) > 70000

    user.click(button(window, 'Open on GitHub'))

    text = QApplication.clipboard().text()
    assert len(text) <= 65536
    log = text.split('### Log\n\n```\n', 1)[1].removesuffix('\n```').splitlines()
    left_out = int(re.fullmatch(r'\[\.\.\. (\d+) older lines left out: Save Log keeps them \.\.\.\]', log[0])[1])
    assert left_out > 0
    assert log[1:] == lines[left_out:]
    assert log[-1].endswith('Synthetic newest line')


def load(mainwin, qtbot, user, paths):
    """Opens the files' folder, with the window active and the File-View
    focused."""
    mainwin.openDir(str(paths[0].parent), False)
    table = mainwin._table
    qtbot.waitUntil(lambda: table.model().rowCount() == len(paths))
    user.activate()
    table.setFocus()
    return table


def select(user, rows):
    """Clicks the first row's Title cell and Shift-clicks the last row's."""
    user.click_cell(user.cell(rows[0], 'title'))
    if len(rows) > 1:
        user.click_cell(user.cell(rows[-1], 'title'), Shift)


def steps_text(window):
    return box(window, 'Steps To Reproduce').toPlainText()


def test_report_lists_the_steps_that_led_there(mainwin, make_audio, tmp_path, qtbot, user, opened):
    # menus.txt, Help: "filled in with ... the last steps you took in
    # puddletag: the last 20 commands you ran, windows you opened and
    # folders you loaded". Synthetic: load two files, remove their tags
    # with Edit > Remove Tag (Ctrl+R), then report. The report says what
    # the user did, in order; selecting rows with the mouse isn't a command.
    music = tmp_path / 'music'
    paths = [make_audio(f'0{i}.mp3', music, artist=f'Artist {i}', title=f'Title {i}') for i in (1, 2)]
    load(mainwin, qtbot, user, paths)
    select(user, [0, 1])
    user.press(Key.Key_R, Ctrl)
    user.activate()

    window = open_review(mainwin, qtbot, user)

    expected = (
        'puddletag recorded these steps, oldest first:\n'
        '1. Loaded 2 files (mp3) from 1 folder\n'
        '2. Remove Tag (removeTags)'
    )
    assert steps_text(window) == expected
    user.click(button(window, 'Open on GitHub'))
    [url] = opened
    assert fields(url)['reproduce'] == expected


def test_steps_keep_the_last_twenty(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt, Help: "the last 20 commands you ran". Synthetic: 21 steps
    # (the load, then Select All 20 times); the report keeps the last 20,
    # so the load is gone.
    music = tmp_path / 'music'
    paths = [make_audio('01.mp3', music, artist='Artist 1', title='Title 1')]
    load(mainwin, qtbot, user, paths)
    for _ in range(20):
        user.press(Key.Key_A, Ctrl)

    window = open_review(mainwin, qtbot, user)

    assert steps_text(window).splitlines() == (
        ['puddletag recorded these steps, oldest first:'] + [f'{n}. Select All (selectAll)' for n in range(1, 21)]
    )


def test_steps_leave_out_tags_and_names(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt, Help: "folders you loaded (how many files, not their names
    # or tags)". Synthetic: a private folder, file name and title; the
    # report says how many files were loaded, never their names or tags.
    music = tmp_path / 'Synthetic Private Folder'
    paths = [make_audio('Synthetic Name.mp3', music, artist='Artist 1', title='Title 1')]
    table = load(mainwin, qtbot, user, paths)
    index = user.cell(0, 'title')
    user.double_click_cell(index)
    table.indexWidget(index).selectAll()
    user.type('Synthetic Secret Title')
    user.press(Key.Key_Return)
    qtbot.waitUntil(lambda: table.model().data(index) == 'Synthetic Secret Title')
    user.activate()

    window = open_review(mainwin, qtbot, user)

    steps = steps_text(window)
    for private in ('Synthetic Private Folder', 'Synthetic Name', 'Synthetic Secret Title'):
        assert private not in steps
    assert steps.splitlines()[1] == '1. Loaded 1 file (mp3) from 1 folder'


def test_a_window_opened_is_a_step(mainwin, qtbot, user):
    # menus.txt, Help: "windows you opened". Synthetic: the Preferences
    # window opened and closed, then the report. The step names the window
    # by its class.
    window = user.open_preferences()
    user.close_preferences(window, 'Cancel')

    review = open_review(mainwin, qtbot, user)

    assert steps_text(review).splitlines()[1:] == ['1. Preferences (openPrefs)', '2. Opened window: SettingsDialog']


def test_report_after_extended_tags_names_no_file(mainwin, make_audio, tmp_path, qtbot, user):
    # menus.txt, Help: "filled in with ... the last steps you took in
    # puddletag: the last 20 commands you ran, windows you opened and
    # folders you loaded (how many files, not their names or tags)".
    # Synthetic folder and file names; the file opened in Extended Tags
    # (Ctrl+E), the window cancelled, then the report copied.
    music = tmp_path / 'Synthetic Private Folder'
    paths = [make_audio('Synthetic Private Name.mp3', music, title='Title 1')]
    load(mainwin, qtbot, user, paths)
    select(user, [0])
    user.press(Key.Key_E, Ctrl)
    shown = lambda: [w for w in QApplication.topLevelWidgets() if isinstance(w, ExTags) and w.isVisible()]
    qtbot.waitUntil(lambda: len(shown()) == 1)
    [window] = shown()
    user.activate(window)
    user.click(window.okcancel.cancelButton)
    qtbot.waitUntil(lambda: not window.isVisible())
    user.activate()

    review = open_review(mainwin, qtbot, user)
    user.click(button(review, '&Copy'))

    assert steps_text(review).splitlines()[1:] == [
        '1. Loaded 1 file (mp3) from 1 folder',
        '2. Extended Tags (extended_tags)',
        '3. Opened window: ExTags',
    ]
    report = QApplication.clipboard().text()
    # The report leaves the user name out of the temporary folder's path,
    # so the path is looked for as the report would give it.
    for private in ('Synthetic Private Folder', 'Synthetic Private Name', sanitize(str(paths[0]))):
        assert private not in report


def test_window_step_is_the_same_in_every_language(mainwin, qtbot, user):
    # menus.txt, Help: "windows you opened"; translate.txt: "Open this file
    # in Qt Linguist and translate to your heart's content." Synthetic
    # translation of the Preferences window's title: the window shows it,
    # the step doesn't.
    translator = SyntheticTranslation({('Settings', 'puddletag settings'): 'Synthetic settings'})
    QApplication.installTranslator(translator)
    try:
        window = user.open_preferences()
        assert window.windowTitle() == 'Synthetic settings'
        user.close_preferences(window, 'Cancel')
    finally:
        QApplication.removeTranslator(translator)

    review = open_review(mainwin, qtbot, user)

    assert steps_text(review).splitlines()[1:] == ['1. Preferences (openPrefs)', '2. Opened window: SettingsDialog']


def system_lines(mainwin, qtbot, user):
    """Help > Report a problem: the system field's lines by name, then
    Cancel."""
    window = open_review(mainwin, qtbot, user)
    lines = box(window, 'Information about your system').toPlainText().splitlines()
    user.click(button(window, 'Cancel'))
    return dict(line.split(': ', 1) for line in lines)


@pytest.mark.parametrize(
    'release, shown',
    [
        ({'NAME': 'Synth Linux', 'VERSION': '9 (Sandy)'}, 'Synth Linux 9 (Sandy)'),
        ({'ID': 'synth', 'VERSION_ID': '9'}, 'synth 9'),
        ({'ID': 'synth', 'VERSION_CODENAME': 'sandy'}, 'synth sandy'),
        ({}, 'Linux'),
    ],
)
def test_os_line_without_a_pretty_name(mainwin, qtbot, user, monkeypatch, release, shown):
    # menus.txt, Help: "filled in with your system (puddletag's version, your
    # OS, display server and desktop, ...)"; bug_report.yaml's example is
    # "OS: Ubuntu 20.04". Synthetic: os-release files without PRETTY_NAME.
    with monkeypatch.context() as m:
        m.setitem(sys.modules, 'distro', None)
        m.setattr(platform, 'system', lambda: 'Linux')
        m.setattr(platform, 'freedesktop_os_release', lambda: release)
        lines = system_lines(mainwin, qtbot, user)

    assert lines['OS'] == shown


def test_os_line_from_the_distro_package(mainwin, qtbot, user, monkeypatch):
    # menus.txt, Help: "filled in with your system (puddletag's version, your
    # OS, display server and desktop, ...)"; bug_report.yaml's example is
    # "OS: Ubuntu 20.04". Synthetic: a fake distro package.
    distro = types.SimpleNamespace(name=lambda pretty=False: 'Synth Linux 9 (Sandy)' if pretty else 'Synth Linux')
    with monkeypatch.context() as m:
        m.setitem(sys.modules, 'distro', distro)
        m.setattr(platform, 'system', lambda: 'Linux')
        lines = system_lines(mainwin, qtbot, user)

    assert lines['OS'] == 'Synth Linux 9 (Sandy)'


@pytest.mark.parametrize(
    'system, shown',
    [
        ('Darwin', 'macOS 15.1'),
        ('FreeBSD', 'FreeBSD 14.1-RELEASE FreeBSD 14.1-RELEASE GENERIC'),
        ('Windows', 'Windows 11'),
    ],
)
def test_os_line_on_other_systems(mainwin, qtbot, user, monkeypatch, system, shown):
    # menus.txt, Help: "filled in with your system (puddletag's version, your
    # OS, display server and desktop, ...)"; bug_report.yaml's example is
    # "OS: Ubuntu 20.04". Synthetic: the platform module reports another
    # system.
    with monkeypatch.context() as m:
        m.setattr(platform, 'system', lambda: system)
        m.setattr(platform, 'win32_ver', lambda: ('11', '10.0.26100', 'SP0', 'Multiprocessor Free'))
        m.setattr(platform, 'mac_ver', lambda: ('15.1', ('', '', ''), 'arm64'))
        m.setattr(platform, 'release', lambda: '14.1-RELEASE')
        m.setattr(platform, 'version', lambda: 'FreeBSD 14.1-RELEASE GENERIC')
        lines = system_lines(mainwin, qtbot, user)

    assert lines['OS'] == shown


@pytest.mark.parametrize(
    'name, env, shown',
    [
        ('', {}, 'unknown'),
        ('wayland', {}, 'wayland'),
        ('xcb', {}, 'x11'),
        ('xcb', {'WAYLAND_DISPLAY': 'wayland-0'}, 'xwayland'),
        ('xcb', {'XDG_SESSION_TYPE': 'wayland'}, 'xwayland'),
    ],
)
def test_display_server_line(mainwin, qtbot, user, monkeypatch, name, env, shown):
    # menus.txt, Help: "filled in with your system (puddletag's version, your
    # OS, display server and desktop, ...)"; bug_report.yaml's example is
    # "Display Server: x11". Synthetic: Qt's platform name and the session's
    # environment.
    with monkeypatch.context() as m:
        m.delenv('WAYLAND_DISPLAY', raising=False)
        m.delenv('XDG_SESSION_TYPE', raising=False)
        for variable, value in env.items():
            m.setenv(variable, value)
        m.setattr(QApplication, 'platformName', lambda *args: name)
        lines = system_lines(mainwin, qtbot, user)

    assert lines['Display Server'] == shown


def test_dropping_the_oldest_step_renumbers_the_rest():
    # menus.txt, Help: "the last 20 commands you ran, windows you opened and
    # folders you loaded". Synthetic steps; the docs are silent on how a
    # report too long for the address is shortened.
    assert drop_oldest_step(f'{STEPS_HEADER}\n1. a\n2. b\n3. c') == f'{STEPS_HEADER}\n1. b\n2. c'
    assert drop_oldest_step(f'{STEPS_HEADER}\n1. a') == ''


def test_text_that_isnt_a_traceback_is_left_whole():
    # Synthetic: the docs are silent on how a long error is shortened; text
    # without a traceback has nothing to trim.
    assert trim_traceback('ValueError: synthetic error\n', 1) == 'ValueError: synthetic error\n'


def test_os_line_without_os_release(mainwin, qtbot, user, monkeypatch):
    # menus.txt, Help: "filled in with your system (puddletag's version, your
    # OS, display server and desktop, ...)"; bug_report.yaml's example is
    # "OS: Ubuntu 20.04". Synthetic: a Linux system with no os-release file.
    def no_os_release():
        raise OSError('synthetic')

    with monkeypatch.context() as m:
        m.setitem(sys.modules, 'distro', None)
        m.setattr(platform, 'system', lambda: 'Linux')
        m.setattr(platform, 'freedesktop_os_release', no_os_release)
        m.setattr(platform, 'release', lambda: '6.1.0-synth')
        m.setattr(platform, 'version', lambda: '#1 SMP synthetic')
        lines = system_lines(mainwin, qtbot, user)

    assert lines['OS'] == 'Linux 6.1.0-synth #1 SMP synthetic'
