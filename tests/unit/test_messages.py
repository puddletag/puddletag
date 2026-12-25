"""What puddletag keeps of what it tells the user: the session's list of
messages (puddlestuff.messages), as menus.txt's Help > Messages describes
it. No window here. Synthetic messages."""

import ast
import logging
import os
import threading
from pathlib import Path

import mutagen.apev2
import pytest
from mutagen import MutagenError
from PyQt6.QtCore import QT_TRANSLATE_NOOP, QObject, QThread, QTranslator, pyqtSlot
from PyQt6.QtWidgets import QApplication

from puddlestuff import messages, util


class Translator(QTranslator):
    """A synthetic translation of a few messages."""

    def __init__(self, texts):
        super().__init__()
        self.texts = texts

    def translate(self, context, source, disambiguation=None, n=-1):
        if context == messages.CONTEXT and source in self.texts:
            return self.texts[source]
        return None

    def isEmpty(self):
        return False


@pytest.fixture
def french(qapp):
    translator = Translator({'Synthetic notice %s': 'Avis synthétique %s'})
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


@pytest.fixture
def french_that_doesnt_fit(qapp):
    translator = Translator({'Synthetic notice %s': 'Avis %s %s'})
    QApplication.installTranslator(translator)
    yield
    QApplication.removeTranslator(translator)


def test_notice_is_a_level_between_information_and_warning():
    # menus.txt, Help, Messages: "An icon shows what each one is: a blue
    # **i** for plain information ..., a bell for something puddletag did
    # for you ..., a yellow **!** for a warning and a red sign for an
    # error." What puddletag did for you sits between information and
    # warning.
    assert messages.NOTICE == 25
    assert logging.getLevelName(25) == 'NOTICE'
    assert logging.INFO < messages.NOTICE < logging.WARNING


def test_every_level_of_puddletags_own_is_listed(listed):
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started, oldest first ... **Show debug messages**, off each time
    # puddletag starts, also lists the lines puddletag records for a problem
    # report."
    logging.debug('d')
    logging.info('i')
    messages.notice('n')
    logging.warning('w')
    logging.error('e')

    assert listed(logging.DEBUG) == [('DEBUG', 'd'), ('INFO', 'i'), ('NOTICE', 'n'), ('WARNING', 'w'), ('ERROR', 'e')]
    assert listed() == [('INFO', 'i'), ('NOTICE', 'n'), ('WARNING', 'w'), ('ERROR', 'e')]


def test_other_libraries_are_listed_from_warnings_up(listed):
    # menus.txt, Help, Messages: "Lists what puddletag told you": another
    # library's chatter below a warning isn't puddletag's to tell.
    logging.getLogger('urllib3.connectionpool').info('x')
    logging.getLogger('urllib3.connectionpool').warning('y')
    logging.getLogger('puddlestuff.x').debug('z')

    assert listed(logging.DEBUG) == [('WARNING', 'y'), ('DEBUG', 'z')]


def test_the_window_shows_the_translation_and_the_log_keeps_english(listed, french):
    # menus.txt, Help, Messages: "puddletag also writes everything to a log
    # file": the file, which goes into reports, stays in English.
    logging.warning(QT_TRANSLATE_NOOP('Messages', 'Synthetic notice %s'), 'a.mp3')

    assert listed() == [('WARNING', 'Avis synthétique a.mp3')]
    [message] = listed.messages()
    assert message.english == 'Synthetic notice a.mp3'
    assert message.line.endswith('WARNING:Synthetic notice a.mp3')


def test_translation_that_doesnt_fit_its_placeholders_shows_english(listed, french_that_doesnt_fit):
    # menus.txt, Help, Messages: "Lists what puddletag told you": a
    # translation with the wrong placeholders mustn't hide the message.
    logging.warning(QT_TRANSLATE_NOOP('Messages', 'Synthetic notice %s'), 'a.mp3')

    assert listed() == [('WARNING', 'Synthetic notice a.mp3')]


def test_text_without_arguments_keeps_its_percent_sign(listed):
    # menus.txt, Help, Messages: "Lists what puddletag told you": a message
    # that names no file is shown as it was written, % and all.
    logging.info('100%')

    assert listed() == [('INFO', '100%')]


def test_details_hold_the_given_details_then_the_traceback(listed):
    # menus.txt, Help, Messages: "A message with details, such as the error
    # behind it, has an icon at the end of its row: click it to see them below
    # the list." and "puddletag also writes
    # everything to a log file".
    try:
        raise ValueError('synthetic')
    except ValueError:
        logging.error('failed', extra={'details': 'one'}, exc_info=True)

    [message] = listed.messages()
    details = message.details().splitlines()
    assert details[0] == 'one'
    assert details[1] == 'Traceback (most recent call last):'
    assert details[-1] == 'ValueError: synthetic'
    assert message.line.splitlines()[1:] == details


def test_shown_message_says_so(listed):
    # menus.txt, Help, Messages: "a badge on it counts the messages
    # that came while the window was closed (debug messages aside)": a
    # message its own window showed isn't one of them.
    logging.warning('a', extra={'shown': True})
    logging.warning('b')

    assert [m.shown for m in listed.messages()] == [True, False]


def test_the_list_keeps_the_newest():
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started": a long session keeps the newest ones.
    logger = logging.getLogger('puddlestuff.test')
    session = messages.SessionList(maximum=3)
    logger.addHandler(session)
    try:
        for number in range(5):
            logger.warning('m%d', number)
    finally:
        logger.removeHandler(session)

    assert [(m.index, m.english) for m in session.messages()] == [(2, 'm2'), (3, 'm3'), (4, 'm4')]


class Receiver(QObject):
    def __init__(self):
        super().__init__()
        self.threads = []

    @pyqtSlot(object)
    def added(self, message):
        self.threads.append((message.english, QThread.currentThread()))


def test_a_message_from_a_thread_reaches_the_gui_thread(qtbot):
    # menus.txt, Help, Messages: "later whenever a warning or an error
    # comes": messages come from worker threads too, and the window lives
    # in the main one.
    receiver = Receiver()
    messages.session.signals.added.connect(receiver.added)
    try:
        thread = threading.Thread(target=lambda: logging.warning('from a thread'))
        thread.start()
        thread.join()
        qtbot.waitUntil(lambda: bool(receiver.threads))
    finally:
        messages.session.signals.added.disconnect(receiver.added)

    assert receiver.threads == [('from a thread', QApplication.instance().thread())]


def test_text_logs_at_its_level_with_its_traceback(listed):
    # menus.txt, Help, Messages: "what it couldn't do, such as a file it
    # couldn't write ... and why." and "Click a message to see its details
    # below the list, such as the error behind it."
    try:
        raise ValueError('synthetic')
    except ValueError as e:
        text = messages.Text(QT_TRANSLATE_NOOP('Messages', 'Synthetic failure %s'), 'a', exc_info=e)

    assert messages.log_text(text) == 'Synthetic failure a'
    assert str(text) == 'Synthetic failure a'
    assert listed() == [('ERROR', 'Synthetic failure a')]
    [message] = listed.messages()
    assert message.details().endswith('ValueError: synthetic')


def test_plain_text_is_logged_as_it_is(listed):
    # menus.txt, Help, Messages: "such as ... a plugin that didn't load":
    # a plugin's own text, already translated, is listed as a warning, tags
    # and all.
    messages.log_text('Échec <b>a</b>')

    assert listed() == [('WARNING', 'Échec <b>a</b>')]


def test_install_twice_adds_the_list_once():
    # menus.txt, Help, Messages: "Lists what puddletag told you": one list
    # per session, whoever asks for it to be set up.
    messages.install()
    messages.install()

    assert logging.getLogger().handlers.count(messages.session) == 1
    assert logging.getLogger().level == logging.DEBUG


def test_lines_are_the_log_files_lines(listed):
    # menus.txt, Help, Messages: "puddletag also writes everything to a log
    # file": the list holds the lines the file holds.
    logging.debug('d')
    logging.warning('w', extra={'details': 'more'})

    assert messages.session.lines() == '\n'.join(m.line for m in listed.messages(logging.DEBUG))
    assert messages.session.lines().endswith('WARNING:w\nmore')


def test_an_expected_failure_keeps_its_traceback_for_the_log(listed):
    # menus.txt, Help, Messages: "what it couldn't do, such as a file it
    # couldn't write ..., and why." and "A failure you can put right, such as
    # a file you have no permission to write to, says why in its line, and
    # its traceback is only in the log file."
    try:
        os.stat('/nowhere/Synthetic.mp3')
    except OSError as e:
        logging.error(
            'failed: %s', messages.reason(e), exc_info=e, extra={'details': 'one', 'expected': messages.expected(e)}
        )

    [message] = listed.messages()
    assert message.text() == 'failed: No such file or directory'
    assert message.details() == 'one'
    lines = message.line.splitlines()
    assert lines[1:3] == ['one', 'Traceback (most recent call last):']
    assert lines[-1].startswith('FileNotFoundError: ')


def test_text_of_an_expected_failure_has_no_details(listed):
    # menus.txt, Help, Messages: "A failure you can put right, such as a file
    # you have no permission to write to, says why in its line, and its
    # traceback is only in the log file." Synthetic text.
    text = messages.Text(
        QT_TRANSLATE_NOOP('Messages', 'Synthetic failure %s'),
        'a',
        exc_info=PermissionError(13, 'Permission denied', '/a'),
    )

    messages.log_text(text)

    [message] = listed.messages()
    assert message.details() == ''
    assert 'PermissionError' in message.line


@pytest.mark.parametrize(
    ('error', 'expected'),
    [
        (FileNotFoundError(2, 'No such file or directory'), True),
        (ModuleNotFoundError("No module named 'x'"), True),
        (MutagenError(PermissionError(13, 'Permission denied', '/a')), True),
        (TimeoutError('timed out'), True),
        (util.WriteError(MutagenError(PermissionError(13, 'Permission denied', '/a')), '/a'), True),
        (ImportError('broken'), False),
        (KeyError('x'), False),
        (MutagenError('damaged'), False),
        (MutagenError(OSError()), False),
        (ValueError('x'), False),
        (util.WriteError(KeyError('x'), '/a'), False),
        (util.WriteError(MutagenError('damaged'), '/a'), False),
        (None, False),
    ],
    ids=repr,
)
def test_which_errors_are_expected(error, expected):
    # The docs name no classes: these are the maintainer's rule, that a
    # failure the user can put right shows one line and any other error keeps
    # its traceback (menus.txt, Messages).
    assert messages.expected(error) is expected


@pytest.mark.parametrize(
    ('error', 'text'),
    [
        (PermissionError(13, 'Permission denied', '/a'), 'Permission denied'),
        (MutagenError(PermissionError(13, 'Permission denied', '/a')), 'Permission denied'),
        (MutagenError("can't sync to MPEG frame"), "can't sync to MPEG frame"),
        (mutagen.apev2.APEBadItemError(), 'APEBadItemError'),
        (ValueError('synthetic'), 'synthetic'),
    ],
    ids=repr,
)
def test_reason(error, text):
    # menus.txt, Messages: "what it couldn't do ..., and why." The end of a
    # line says why: the system's words, else the error's text, else its name.
    assert messages.reason(error) == text


def test_package_has_no_print_or_message_box():
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started": what puddletag says goes through the list, not through
    # print() or a message box of its own.
    found = []
    for path in sorted(Path(messages.__file__).parent.rglob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            printed = isinstance(func, ast.Name) and func.id == 'print'
            boxed = (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == 'QMessageBox'
                and func.attr in ('critical', 'information', 'warning')
            )
            if printed or boxed:
                found.append(f'{path}:{node.lineno}')
    assert found == []


def test_messages_are_marked_for_translation():
    # menus.txt, Help, Messages: "puddletag also writes everything to a log
    # file" and the window lists the same messages in the user's language:
    # every message above DEBUG is marked with QT_TRANSLATE_NOOP('Messages',
    # ...) so that the translation tools find it. The functions that pass
    # on their caller's text are left out.
    passing_on = {'errormsg', 'log_text', 'replace_with_backup', 'singleerror', 'write_log'}
    levels = {'critical', 'error', 'exception', 'info', 'log', 'notice', 'warning'}
    found = []

    def check(node, path):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in passing_on:
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in levels:
            owner = node.func.value
            ours = (
                isinstance(owner, ast.Name)
                and owner.id in ('logging', 'messages')
                or isinstance(owner, ast.Call)
                and getattr(owner.func, 'attr', None) == 'getLogger'
            )
            position = 1 if node.func.attr == 'log' else 0
            arg = node.args[position] if len(node.args) > position else None
            marked = (
                isinstance(arg, ast.Call)
                and isinstance(arg.func, ast.Name)
                and arg.func.id == 'QT_TRANSLATE_NOOP'
                and len(arg.args) == 2
                and isinstance(arg.args[0], ast.Constant)
                and arg.args[0].value == 'Messages'
                and isinstance(arg.args[1], ast.Constant)
                and isinstance(arg.args[1].value, str)
            )
            if ours and not marked:
                found.append(f'{path}:{node.lineno}')
        for child in ast.iter_child_nodes(node):
            check(child, path)

    package = Path(messages.__file__).parent
    for path in sorted(package.rglob('*.py')):
        if path.name != 'messages.py':
            check(ast.parse(path.read_text(encoding='utf-8')), path.relative_to(package))
    assert found == []
