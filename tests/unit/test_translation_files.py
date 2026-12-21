"""The translation files puddletag ships, checked as translate.txt has
translators make them: update_translation.py collects puddletag's texts
into puddlestuff/translations/*.ts, Qt Linguist fills in the
translations, and each .ts is released to the .qm file puddletag loads.
"""
import ast
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PyQt6.QtCore import QTranslator
from PyQt6.QtWidgets import QApplication

import update_translation
from puddlestuff import translations

TRANSLATIONS = Path(translations.__file__).parent / 'translations'
TS_FILES = sorted(TRANSLATIONS.glob('*.ts'))


def language(ts):
    return ts.stem.removeprefix('puddletag_')


def messages(ts):
    """(context, source, translation) for each message of the .ts file.
    The translation is '' when there is none. lrelease puts every
    translation with text in the .qm, those marked unfinished too. A plural
    message's translation is its first <numerusform>'s text."""
    for context in ET.parse(ts).getroot().iter('context'):
        name = context.find('name').text
        for message in context.iter('message'):
            translation = message.find('translation')
            if message.get('numerus') == 'yes':
                translation = translation.find('numerusform')
            yield name, message.find('source').text, translation.text or ''


def forms(ts):
    """(context, source, text) for each plain translation with text and
    each plural form with text."""
    for context in ET.parse(ts).getroot().iter('context'):
        name = context.find('name').text
        for message in context.iter('message'):
            translation = message.find('translation')
            for form in translation.findall('numerusform') if message.get('numerus') == 'yes' else [translation]:
                if form.text:
                    yield name, message.find('source').text, form.text


def edges(text):
    """The whitespace text starts and ends with."""
    return text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]


def every_file(failing=(), reason=''):
    """Every .ts file, those of the languages in failing marked as
    failing for this reason."""
    return [pytest.param(ts, id=language(ts),
                         marks=pytest.mark.xfail(strict=True, reason=reason) if language(ts) in failing else ())
            for ts in TS_FILES]


REFRESH = ('Run `venv/bin/python update_translation.py de` and commit what it changes: '
           'CONTRIBUTING.md, Translations.')


def listed_texts(code):
    """(context, text) of every translate() call in the code."""
    return {tuple(ast.literal_eval(arg) for arg in node.args) for node in ast.walk(ast.parse(code))
            if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'translate'}


ALL = ('af', 'cs', 'de', 'es_ES', 'fr', 'it', 'nl-nl', 'pl_PL', 'pt_BR', 'ru_RU', 'sv')
TEN = ALL[1:]  # all but af

ZH = ('zh_TW',)
NOT_YET = pytest.mark.xfail(strict=True, reason='not in the translation files yet')

# The languages that translated each message before it was corrected, or
# before its count got plural forms. The error boxes that became messages
# (their text moved to the Messages context) are no longer here.
CORRECTED = [
    pytest.param('Defaults', '%n images', TEN + ZH, id='images', marks=NOT_YET),
    pytest.param('Defaults', '1 image', TEN + ZH, id='one-image', marks=NOT_YET),
    pytest.param('Errors', '%n more errors happened while this message was open; they are in the log.',
                 ('pl_PL', 'sv', 'zh_TW'), id='more-errors', marks=NOT_YET),
    pytest.param('Errors', 'Another error happened while this message was open; it is in the log.',
                 ('pl_PL', 'sv', 'zh_TW'), id='one-more-error', marks=NOT_YET),
    pytest.param('Extended Tags', 'Extended Tags: %n files', ('pl_PL',), id='extended-tags-files', marks=NOT_YET),
    pytest.param('Functions', 'At least %n arguments expected. {} given.', ALL + ZH, id='arguments',
                 marks=NOT_YET),
    pytest.param('Functions', 'At least 1 argument expected. 0 given.', ALL + ZH, id='one-argument',
                 marks=NOT_YET),
    pytest.param('Masstagging', '<b>%n</b> possibly matching albums found.', TEN + ZH, id='matching-albums',
                 marks=NOT_YET),
    pytest.param('Masstagging', '<b>%n</b> results found.', TEN + ZH, id='results', marks=NOT_YET),
    pytest.param('Messages Window', 'Messages (%n unread)', ('pl_PL',), id='unread', marks=NOT_YET),
    pytest.param('MusicLib', 'An error occurred while loading the {} library: <b>{}</b>', ALL,
                 id='load-library'),
    pytest.param('Previews', 'Some files have uncommitted previews. Changes will be lost once you load a directory. '
                             '<br />Do you still want to load a new directory?<br />', TEN, id='previews-load'),
    pytest.param('Previews', 'Some files have uncommitted previews. These changes will be lost once you exit '
                             'puddletag. <br />Do you want to exit without writing those changes?<br />', TEN,
                 id='previews-exit'),
]


@pytest.mark.parametrize('ts', every_file())
def test_every_text_listed_for_translators_is_in_every_ts_file(ts, monkeypatch):
    # translate.txt: "Then run update_translation.py with your desired
    # locale ... A translation file will be created in
    # puddlestuff/translations/puddletag_your_locale.ts".
    listed = []
    monkeypatch.setattr(translations, 'translate', lambda context, text: listed.append((context, text)))
    translations.dont_execute()
    assert len(listed) > 150
    sources = {(context, source) for context, source, _ in messages(ts)}
    # an empty text has nothing to translate
    assert {pair for pair in listed if pair[1]} - sources == set()


@pytest.fixture(scope='module')
def program_texts(tmp_path_factory):
    """(context, source) of every text the code passes to translate(), as
    update_translation.py collects them with lupdate."""
    fresh = tmp_path_factory.mktemp('lupdate') / 'fresh.ts'
    update_translation.lupdate(sorted(str(path) for path in TRANSLATIONS.parent.rglob('*.py')), [str(fresh)],
                               quiet=True)
    return {(context, source) for context, source, _ in messages(fresh)}


@pytest.mark.parametrize('ts', every_file())
def test_ts_file_holds_exactly_the_programs_texts(ts, program_texts):
    # translate.txt: "Then run update_translation.py with your desired
    # locale": a text corrected in the code but not in a .ts file loses
    # its translation at the next refresh.
    sources = {(context, source) for context, source, _ in messages(ts)}
    assert (sorted(program_texts - sources), sorted(sources - program_texts)) == ([], []), \
        f'{ts.name}: (missing, no longer in the program). {REFRESH}'


def called_texts():
    """(context, text) of every translate() call in puddletag's code that
    gives both as literals, read without lupdate."""
    texts = set()
    for path in sorted(TRANSLATIONS.parent.rglob('*.py')):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if (isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'translate'
                    and len(node.args) >= 2
                    and all(isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in node.args[:2])):
                texts.add((node.args[0].value, node.args[1].value))
    return texts


@pytest.mark.parametrize('ts', every_file())
def test_every_translate_call_in_the_code_is_in_every_ts_file(ts):
    # translate.txt: update_translation.py collects the texts. Read here
    # without lupdate, which leaves out a call that gives its count as n=
    # (probed on synthetic code).
    called = called_texts()
    assert len(called) > 700
    sources = {(context, source) for context, source, _ in messages(ts)}
    assert sorted(pair for pair in called - sources if pair[1]) == [], f'{ts.name}: {REFRESH}'


@pytest.mark.parametrize('ts', every_file())
def test_ts_file_records_no_source_locations(ts):
    # Synthetic: the docs are silent. A text's line number changed in every
    # .ts file whenever code above it moved, so each refresh rewrote all of
    # them; without locations a refresh changes a file only where a text
    # changed.
    assert ET.parse(ts).getroot().find('.//location') is None, REFRESH


SYNTHETIC_TS = '''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="fr_FR">
<context>
    <name>First</name>
    <message>
        <source>Hello</source>
        <translation>Bonjour</translation>
    </message>
</context>
</TS>
'''


def test_refresh_leaves_a_ts_file_alone_when_code_moves(tmp_path):
    # Synthetic code and .ts file.
    code, ts = tmp_path / 'synthetic.py', tmp_path / 'synthetic_fr.ts'
    ts.write_text(SYNTHETIC_TS, encoding='utf-8')
    code.write_text('translate("First", "Hello")\n', encoding='utf-8')
    update_translation.lupdate([str(code)], [str(ts)], quiet=True)
    refreshed = ts.read_bytes()
    code.write_text('\n\n\ntranslate("First", "Hello")\n', encoding='utf-8')
    update_translation.lupdate([str(code)], [str(ts)], quiet=True)
    assert ts.read_bytes() == refreshed


def test_refresh_guesses_no_translation(tmp_path):
    # Synthetic code and .ts file. lrelease puts a translation marked
    # unfinished in the .qm too, so a translation lupdate guessed from
    # another text would be shown before a translator checked it.
    code, ts = tmp_path / 'synthetic.py', tmp_path / 'synthetic_fr.ts'
    ts.write_text(SYNTHETIC_TS, encoding='utf-8')
    code.write_text('translate("First", "Hello")\ntranslate("Second", "Hello")\n', encoding='utf-8')
    update_translation.lupdate([str(code)], [str(ts)], quiet=True)
    assert sorted(messages(ts)) == [('First', 'Hello', 'Bonjour'), ('Second', 'Hello', '')]


def test_translations_py_is_up_to_date():
    # translate.txt: "Then run update_translation.py": it lists the commands'
    # and menus' names and tooltips, the functions' texts and the tool
    # windows' names in translations.py, where lupdate finds them.
    part = Path(translations.__file__).read_text(encoding='utf-8').partition(update_translation.MARKER)[2]
    listed = listed_texts('def generated():' + part)
    made = set(update_translation.generated_texts())
    assert (sorted(made - listed), sorted(listed - made)) == ([], []), \
        f'translations.py: (missing, no longer in the program). {REFRESH}'


@pytest.mark.parametrize('ts', every_file())
def test_translations_keep_their_sources_leading_and_trailing_space(ts):
    # #588 "There must be a space after translated word" (Russian
    # 'Loading ' -> 'Загрузка'); the docs are silent on the other texts.
    assert [(context, source, text) for context, source, text in forms(ts)
            if edges(text) != edges(source)] == []


PLACEHOLDERS = re.compile(r'\$\d+|\{[^}]*\}')


@pytest.mark.parametrize('ts', every_file())
def test_translations_keep_their_sources_placeholders(ts):
    # Synthetic: the docs are silent. A translation without its source's {}
    # or $1 never shows the value; one with a {} of its own shows it as text.
    assert [(context, source, text) for context, source, text in forms(ts)
            if sorted(PLACEHOLDERS.findall(text)) != sorted(PLACEHOLDERS.findall(source))] == []


@pytest.mark.parametrize('ts', every_file())
def test_texts_with_a_count_are_plural_messages(ts):
    # CONTRIBUTING.md: "Give a plural's count as translate()'s fourth
    # argument". A text with %n translated without its count shows "%n".
    singular = []
    for context in ET.parse(ts).getroot().iter('context'):
        for message in context.iter('message'):
            if '%n' in message.find('source').text and message.get('numerus') != 'yes':
                singular.append((context.find('name').text, message.find('source').text))
    assert singular == []


@pytest.mark.parametrize('ts', every_file())
def test_plural_translations_fill_every_form(ts):
    # Synthetic: the docs are silent. A plural translation with an empty
    # form is left out whole: Qt shows the English for every count (probed
    # on a synthetic file).
    unfilled = []
    for context in ET.parse(ts).getroot().iter('context'):
        for message in context.iter('message'):
            texts = [form.text for form in message.find('translation').findall('numerusform')]
            if message.get('numerus') == 'yes' and any(texts) and not all(texts):
                unfilled.append((context.find('name').text, message.find('source').text))
    assert unfilled == []


@pytest.mark.parametrize('ts', every_file())
def test_qm_shows_the_translations_of_its_ts(qapp, ts):
    # translate.txt: "To test your translation, generate a .qm file using
    # File->Release in Qt Linguist." QApplication.translate gives the source
    # back when the .qm has no translation; QTranslator.translate takes
    # ASCII only.
    translator = QTranslator()
    assert translator.load(str(ts.with_suffix('.qm')))
    QApplication.installTranslator(translator)
    try:
        shown = {(c, s): QApplication.translate(c, s) for c, s, _ in messages(ts)}
    finally:
        QApplication.removeTranslator(translator)
    assert shown == {(c, s): text or s for c, s, text in messages(ts)}


@pytest.mark.parametrize('context, source, languages', CORRECTED)
def test_corrected_messages_keep_their_translations(context, source, languages):
    # The languages that translate a message today keep their translation
    # when its spelling is corrected (synthetic: the list is read from the
    # .ts files).
    translated = {language(ts) for ts in TS_FILES
                  if any(c == context and s == source and t for c, s, t in messages(ts))}
    assert set(languages) <= translated


LAUNCHER = Path(update_translation.__file__).with_name('puddletag')


@pytest.mark.parametrize('ts', every_file())
def test_launchers_messages_are_in_every_ts_file(ts):
    # menus.txt, Help, Messages: "Lists what puddletag told you since it
    # started": the launcher's messages are listed there too, in the
    # language puddletag is shown in.
    marked = {tuple(ast.literal_eval(arg) for arg in node.args)
              for node in ast.walk(ast.parse(LAUNCHER.read_text(encoding='utf-8')))
              if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'QT_TRANSLATE_NOOP'}
    assert marked
    assert marked - {(context, source) for context, source, _ in messages(ts)} == set()
