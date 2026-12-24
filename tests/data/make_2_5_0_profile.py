"""Make tests/data/profile-2.5.0/: the folders puddletag 2.5.0 left for a
synthetic user, written by the real 2.5.0. It installs Ubuntu 26.04's
puddletag 2.5.0-1 package in a throwaway `ubuntu:26.04` container and drives
it offscreen through its own windows (README.md says what it sets). Needs
docker and network access; the tests never run it.

    venv/bin/python tests/data/make_2_5_0_profile.py

DOCKER names the docker command (default `docker`; `ssh nas <path to docker>`
runs it on a host that has it) and DOCKER_OPTS adds options to `docker run`.

The script has two roles. Run without arguments it needs only the standard
library: it sends itself into the container, which runs it as
`python3 /work/make.py first|edit|session|check` (PyQt5 is imported only
there), and unpacks the profiles the container prints as a tar.
"""

import base64
import io
import os
import runpy
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

IMAGE = 'ubuntu:26.04'
PACKAGE = 'puddletag=2.5.0-1'
OUT = Path(__file__).parent / 'profile-2.5.0'

# What the container runs. The script comes on stdin, so nothing here may
# turn on `set -x`: the base64 line is long.
INSIDE = r"""set -euo pipefail
exec 3>&1 1>&2
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends {package} > /dev/null
dpkg-query -W -f '${{Package}} ${{Version}}\n' puddletag python3 python3-pyqt5 libqt5core5t64 \
    python3-mutagen python3-pyparsing python3-configobj
useradd -m tester
mkdir /work
echo {script} | base64 -d > /work/make.py
# 2.5.0 fails to start as root without USER.
run() {{
    runuser -u tester -- env -i HOME=/home/tester USER=tester LANG=C.UTF-8 PATH=/usr/bin:/bin \
        QT_QPA_PLATFORM=offscreen timeout 120 python3 /work/make.py "$1"
}}
keep() {{
    mkdir -p "/out/$1"
    cp -a /home/tester/.config/puddletag "/out/$1/config"
    cp -a /home/tester/.local/share/puddletag "/out/$1/data"
}}
run first
keep first-start
run edit
run session
run check
keep customized
tar -c -C /out . >&3
"""

STEP = sys.argv[1] if len(sys.argv) > 1 else None
HOME = os.environ.get('HOME', '')
CONFIG = os.path.join(HOME, '.config', 'puddletag')
MUSIC = os.path.join(HOME, 'Music', 'Synthetic Album')


def main():
    script = base64.b64encode(Path(__file__).read_bytes()).decode()
    command = shlex.split(os.environ.get('DOCKER', 'docker')) + [
        'run',
        '-i',
        '--rm',
        '--label',
        'wud.watch=false',
        *shlex.split(os.environ.get('DOCKER_OPTS', '')),
        IMAGE,
        'bash',
        '-s',
    ]
    out = subprocess.run(
        command, input=INSIDE.format(package=PACKAGE, script=script).encode(), stdout=subprocess.PIPE, check=True
    ).stdout
    shutil.rmtree(OUT, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(out)) as tar:
        tar.extractall(OUT, filter='data')
    print('\n'.join(sorted(str(p.relative_to(OUT)) for p in OUT.rglob('*') if p.is_file())))


def log(*args):
    print('DRIVER', *args, file=sys.stderr, flush=True)


def silent_mp3(path, **tags):
    from mutagen.easyid3 import EasyID3

    # MPEG-1 Layer III frames, 128 kb/s, 44.1 kHz: one second of silence.
    frame = bytes([0xFF, 0xFB, 0x90, 0x64]) + bytes(413)
    with open(path, 'wb') as f:
        f.write(frame * 39)
    audio = EasyID3()
    for key, value in tags.items():
        audio[key] = value
    audio.save(path)


def hand_edit(name, old, new):
    path = os.path.join(CONFIG, name)
    with open(path, encoding='utf-8') as f:
        text = f.read()
    assert text.count(old) == 1, (name, old, text.count(old))
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text.replace(old, new))


def load_qt():
    """Imports PyQt5, which only the container has, as module globals."""
    global QApplication, QBrush, QColor, QDockWidget, QInputDialog, QPoint, QPushButton, Qt, QTest, QTimer
    from PyQt5.QtCore import QPoint, Qt, QTimer
    from PyQt5.QtGui import QBrush, QColor
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QDockWidget, QInputDialog, QPushButton


def wait(cond, timeout=30, what=''):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise RuntimeError(f'timed out waiting for {what}')
        QApplication.processEvents()
        time.sleep(0.01)


def shown(cls):
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, cls) and w.isVisible()]


def one_shown(cls):
    wait(lambda: len(shown(cls)) == 1, what=cls.__name__)
    return shown(cls)[0]


def click_ok(dialog):
    [button] = [b for b in dialog.findChildren(QPushButton) if b.text().replace('&', '') == 'OK' and b.isVisible()]
    QTest.mouseClick(button, Qt.LeftButton)


def on_modal(cls, act, tries=2000):
    """Runs act on the cls window once an exec_() shows it."""

    def poll(left=tries):
        found = shown(cls)
        if not found:
            if left:
                QTimer.singleShot(10, lambda: poll(left - 1))
            else:
                log('never shown', cls.__name__)
            return
        act(found[0])

    QTimer.singleShot(0, poll)


def action(text):
    from puddlestuff.puddletag import status

    [found] = [a for a in status['actions'] if a.text() == text]
    return found


def preferences(win):
    from puddlestuff.puddlesettings import SettingsDialog

    win.openPrefs()
    prefs = one_shown(SettingsDialog)
    rows = {title: (row, widget) for row, (title, widget, control) in prefs._widgets.items()}
    log('pages', list(rows))

    def page(title):
        row, widget = rows[title]
        prefs.listbox.setCurrentIndex(prefs.model.index(row, 0))
        wait(lambda: prefs.stack.currentWidget() is widget, what=title)
        return widget

    general = page('General')
    for control in general._controls:
        desc = control._text if isinstance(control._text, str) else control._desc
        log('general', desc)
        if desc in ('Show &gridlines', 'Show &row numbers', 'Su&bfolders'):
            control.setChecked(False)
        elif desc == 'Program to &play files with:':
            control._text.setText('synthetic-player --enqueue')
    general._lang_combo.setCurrentIndex(1)

    confirmations = page('Confirmations')
    log('confirmations', list(confirmations._controls))
    confirmations._controls['preview_mode'].setChecked(False)
    confirmations._controls['delete_files'].setChecked(False)

    mappings = page('Mappings')
    mappings.add()
    row = mappings._table.rowCount() - 1
    for column, text in enumerate(['VorbisComment', 'organization', 'publisher']):
        mappings._table.item(row, column).setText(text)

    playlist = page('Playlist')
    playlist.extinfo.setChecked(False)
    playlist.reldir.setChecked(True)
    playlist.windows_separator.setChecked(True)
    playlist.filename.setText('synthetic %album%.m3u')
    playlist.extpattern.setText('%title% (synthetic)')

    colours = page('Colours')
    colours.listbox.item(1, 0).setBackground(QBrush(QColor(255, 192, 203)))

    genres = page('Genres')
    genres.add()
    genres.listbox.currentItem().setText('Synthetic Genre')

    tags = page('Tags')
    tags.id3_v23.setChecked(True)
    tags._v1_combo.setCurrentIndex(0)
    tags.coverPattern.setText('cover-synthetic')

    shortcuts = page('Shortcuts')
    table = shortcuts.actionTable
    keys = {table.item(r, 0).text(): r for r in range(table.rowCount())}

    def edit_key(name):
        table.setCurrentCell(keys[name], 1)
        table.editItem(table.item(keys[name], 1))
        editor = table.itemDelegate().editor
        wait(editor.isVisible, what='key editor')
        return editor

    # 2.5.0's editor builds the text from separate modifier key presses.
    editor = edit_key('Refresh &Selected')
    QTest.keyPress(editor, Qt.Key_Control)
    QTest.keyPress(editor, Qt.Key_Shift, Qt.ControlModifier)
    QTest.keyPress(editor, Qt.Key_R, Qt.ControlModifier | Qt.ShiftModifier)
    QApplication.processEvents()
    editor = edit_key('&Play')
    size = editor.height() / 2
    QTest.mouseClick(editor, Qt.LeftButton, Qt.NoModifier, QPoint(int(editor.width() - size / 2), int(size)))
    QApplication.processEvents()
    log('keys now', table.item(keys['Refresh &Selected'], 1).text(), repr(table.item(keys['&Play'], 1).text()))

    sources = page('Tag Sources')
    sources._text.setText('%track%. %title% [synthetic]')
    sources.albumBound.setValue(55)
    sources.trackBound.setValue(65)
    sources.matchFields.setText('title, artist')
    sources.jfdi.setChecked(False)

    QTest.mouseClick(prefs.okbuttons.okButton, Qt.LeftButton)
    wait(lambda: not prefs.isVisible(), what='preferences closed')


def autonumbering(win):
    from puddlestuff.helperwin import AutonumberDialog
    from puddlestuff.puddletag import status

    status['table'].selectAll()
    QApplication.processEvents()
    action('Autonumbering &Wizard...').trigger()
    wizard = one_shown(AutonumberDialog)
    wizard._start.setValue(3)
    wizard._padlength.setValue(2)
    wizard._separator.setChecked(True)
    wizard._restart_numbering.setChecked(True)
    wizard.count_by_group.setChecked(False)
    wizard.setGeometry(60, 70, 530, 310)
    QApplication.processEvents()
    log('wizard', wizard.geometry(), wizard.minimumSizeHint())
    click_ok(wizard)
    wait(lambda: not wizard.isVisible(), what='wizard closed')


def actions_and_shortcut(win):
    from puddlestuff.actiondlg import ActionWindow, CreateAction, CreateFunction, ShortcutDialog, ShortcutName

    action('&Actions').trigger()
    window = one_shown(ActionWindow)
    on_modal(QInputDialog, lambda d: (d.setTextValue('Synthetic Upper Title'), d.accept()))
    window.add()
    create = one_shown(CreateAction)
    create.add()
    function = one_shown(CreateFunction)
    index = function.realfuncs.index('titleCase')
    function.functions.setCurrentIndex(index)
    function.createWindow(index)
    function.stack.currentWidget().setArguments(['title'], ['UPPER CASE', '., !'])
    click_ok(function)
    wait(lambda: not function.isVisible(), what='function closed')
    click_ok(create)
    wait(lambda: not create.isVisible(), what='action closed')
    items = [window.listbox.item(r) for r in range(window.listbox.count())]
    log('actions', [i.text() for i in items])
    [item] = [i for i in items if i.text() == 'Synthetic Upper Title']
    item.setCheckState(Qt.Checked)

    def name(dialog):
        log('shortcut name', dialog._text.text())
        click_ok(dialog)

    def key(dialog):
        QTest.keyClick(dialog._text, Qt.Key_U, Qt.ControlModifier | Qt.ShiftModifier)
        log('shortcut key', dialog._text.text(), dialog._text.valid)
        click_ok(dialog)

    on_modal(ShortcutName, name)
    on_modal(ShortcutDialog, key, tries=4000)
    QTest.mouseClick(window.shortcutButton, Qt.LeftButton)
    QApplication.processEvents()
    log('actions menu', [a.text() for a in win._menus['&Actions'][0].actions()])
    # Cancel, so no action runs.
    window.close()


def mass_tagging(win):
    from puddlestuff.masstag.dialogs import MassTagEdit, MTProfileEdit, TSProfileEdit
    from puddlestuff.puddleobjects import PuddleDock

    masstag = PuddleDock._controls['Mass Tagging']
    masstag.configure()
    edit = one_shown(MassTagEdit)
    edit.addClicked()
    profile = one_shown(MTProfileEdit)
    profile._name.setText('Synthetic Profile')
    profile._desc.setText('A synthetic profile')
    profile.pattern.setText('%artist%/%album%/%track%. %title%')
    profile.albumBound.setValue(60)
    profile.matchFields.setText('title')
    profile.trackBound.setValue(75)
    profile.jfdi.setChecked(True)
    profile.existing.setChecked(True)
    for source, no_match, fields in (('Amazon', 1, 'album, artist'), ('MusicBrainz', 0, '')):
        profile.addClicked()
        ts = one_shown(TSProfileEdit)
        ts.source.setCurrentIndex(ts.source.findText(source))
        ts.no_match.setCurrentIndex(no_match)
        ts.fields.setText(fields)
        click_ok(ts)
        wait(lambda: not ts.isVisible(), what='source closed')
    click_ok(profile)
    wait(lambda: not profile.isVisible(), what='profile closed')
    click_ok(edit)
    wait(lambda: not edit.isVisible(), what='profiles closed')
    log('profiles', [masstag.profileCombo.itemText(i) for i in range(masstag.profileCombo.count())])


def tag_sources(win):
    from puddlestuff.mainwin.tagsources import SimpleDialog
    from puddlestuff.puddleobjects import PuddleDock

    ts = PuddleDock._controls['Tag Sources']
    log('sources', [ts.sourcelist.itemText(i) for i in range(ts.sourcelist.count())])

    def configure(source, values):
        ts.sourcelist.setCurrentIndex(ts.sourcelist.findText(source))
        ts.configure()
        dialog = one_shown(SimpleDialog)
        for control, value in zip(dialog._controls, values):
            if value is None:
                continue
            if hasattr(control, 'setChecked'):
                control.setChecked(value)
            elif hasattr(control, 'setCurrentIndex'):
                control.setCurrentIndex(value)
            else:
                control.setText(value)
        click_ok(dialog)
        wait(lambda: not dialog.isVisible(), what='source preferences closed')

    configure('Amazon', [None, None, 'synthetic-access-key', 'synthetic-secret-key'])
    configure('Discogs.com', [False, 0, 'synthetic_discogs_id', 'synthetic-discogs-token'])
    ts._MainWin__fieldsEdit._text.setText('album, artist, year')
    ts._MainWin__updateEmpty.setChecked(True)
    ts._MainWin__autoRetrieve.setChecked(True)


def layout(win):
    docks = {d.objectName(): d for d in win.findChildren(QDockWidget)}
    win.addDockWidget(Qt.BottomDockWidgetArea, docks['Filesystem'])
    docks['Mass Tagging'].show()
    header = win._table.horizontalHeader()
    titles = [win._table.model().headerdata[i][0] for i in range(header.count())]
    header.resizeSection(titles.index('Title'), 333)
    header.hideSection(titles.index('Comment'))
    win.showNormal()
    QApplication.processEvents()
    log('minimum', win.minimumSizeHint(), win.minimumSize(), QApplication.primaryScreen().availableGeometry())
    # The window can't be smaller than its minimum size, 865x589: that is
    # what gets saved.
    win.setGeometry(40, 30, 760, 520)
    QApplication.processEvents()


def report(win):
    """Logs what 2.5.0 shows; at the last start, fails when the profile
    doesn't carry everything the session set."""
    from puddlestuff.puddletag import status

    docks = {d.objectName(): d for d in win.findChildren(QDockWidget)}
    keys = {
        a.text(): a.shortcut().toString()
        for a in status['actions']
        if a.text() in ('&Play', '&Unload Everything', 'E&xtended Tags', 'Refresh &Selected', 'Synthetic Upper Title')
    }
    menu = [a.text() for a in status['table'].contextMenu.actions()]
    log('docks', {n: (int(win.dockWidgetArea(d)), d.isVisible()) for n, d in sorted(docks.items())})
    log('geometry', win.geometry(), win.isMaximized())
    log('keys', keys)
    log('table menu', menu)
    log('rows', status['model'].rowCount())
    if STEP == 'check':
        assert win.dockWidgetArea(docks['Filesystem']) == Qt.BottomDockWidgetArea, 'Filesystem not at the bottom'
        assert docks['Filesystem'].isVisible(), 'Filesystem not shown'
        assert docks['Mass Tagging'].isVisible(), 'Mass Tagging not shown'
        for name, key in {
            'E&xtended Tags': 'Ctrl+Alt+E',
            'Refresh &Selected': 'Ctrl+Shift+R',
            'Synthetic Upper Title': 'Ctrl+Shift+U',
        }.items():
            assert keys[name] == key, (name, keys[name])
        assert '&Play' not in menu, menu


def drive(*args):
    from puddlestuff.puddletag import status

    win = status['mainwin']
    QApplication.processEvents()
    if STEP == 'session':
        wait(lambda: status['model'].rowCount() == 3, what='rows')
        for step in (preferences, autonumbering, actions_and_shortcut, mass_tagging, tag_sources, layout):
            log('step', step.__name__)
            step(win)
            QApplication.processEvents()
    report(win)
    win.close()
    QApplication.processEvents()
    return 0


def inside():
    if STEP == 'edit':
        # As a text editor leaves the files: one entry taken out, one added,
        # one key changed. Synthetic edits, on the text 2.5.0 copied (most
        # lines end in a space).
        hand_edit('menus', '"&Play", \n      "E&xtended Tags",', '"E&xtended Tags",')
        hand_edit(
            'menus',
            '"&Refresh"\n    ], \n    "&Edit": [\n      "&Save"',
            '"&Refresh",\n      "Refresh &Selected"\n    ], \n    "&Edit": [\n      "&Save"',
        )
        hand_edit('shortcuts', '"shortcut": "Ctrl+E"', '"shortcut": "Ctrl+Alt+E"')
        return
    if STEP == 'session':
        os.makedirs(MUSIC, exist_ok=True)
        for n, title in enumerate(['First Song', 'Second Song', 'Third Song'], 1):
            silent_mp3(
                os.path.join(MUSIC, f'0{n}.mp3'), artist='Synthetic Artist', album='Synthetic Album', title=title
            )
    load_qt()
    # 2.5.0's own launcher, with the event loop replaced by the driver.
    QApplication.exec_ = drive
    sys.argv = ['/usr/bin/puddletag'] + ([MUSIC] if STEP == 'session' else [])
    runpy.run_path('/usr/bin/puddletag', run_name='__main__')


if __name__ == '__main__':
    if STEP is None:
        sys.exit(main())
    inside()
