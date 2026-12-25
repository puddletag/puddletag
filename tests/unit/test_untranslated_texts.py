"""Every text puddletag shows goes through translate(), so that
translators get it. CONTRIBUTING.md: "Text users see goes through
`translate()`". This reads the code; tests/ui/test_shown_texts.py opens
the windows.
"""

import ast
import re
from pathlib import Path

import puddlestuff

PACKAGE = Path(puddlestuff.__file__).parent
ROOT = PACKAGE.parent

# The calls that show their texts, and the exceptions whose text a window
# shows.
SHOWN = {
    'FuncError',
    'MusicLibError',
    'ParseError',
    'PreviewAction',
    'ProgressWin',
    'PuddleDock',
    'QAction',
    'QCheckBox',
    'QDockWidget',
    'QGroupBox',
    'QLabel',
    'QListWidgetItem',
    'QMenu',
    'QMessageBox',
    'QPushButton',
    'QRadioButton',
    'QTableWidgetItem',
    'QToolBar',
    'QTreeWidgetItem',
    'RetrievalError',
    'ScrollLabel',
    'SettingsCheckBox',
    'SubmissionError',
    'about',
    'addAction',
    'addButton',
    'addItem',
    'addItems',
    'addMenu',
    'addTab',
    'create_buddy',
    'critical',
    'emit',
    'getDouble',
    'getExistingDirectory',
    'getInt',
    'getItem',
    'getMultiLineText',
    'getOpenFileName',
    'getOpenFileNames',
    'getSaveFileName',
    'getText',
    'information',
    'insertItem',
    'insertItems',
    'insertTab',
    'progress',
    'question',
    'setButtonText',
    'setDescription',
    'setDetailedText',
    'setHeaderLabel',
    'setHeaderLabels',
    'setHorizontalHeaderLabels',
    'setHtml',
    'setInformativeText',
    'setItemText',
    'setLabelText',
    'setPlaceholderText',
    'setPlainText',
    'setPrefix',
    'setSpecialValueText',
    'setStatusTip',
    'setSuffix',
    'setTabText',
    'setText',
    'setTitle',
    'setToolTip',
    'setVerticalHeaderLabels',
    'setWhatsThis',
    'setWindowTitle',
    'set_status',
    'showMessage',
    'showText',
}

# (file, text): why it isn't translated.
EXCEPTIONS = {
    ('puddlestuff/mainwin/artwork.py', 'just to see'): 'metadata of an SVG picture, never shown',
    ('puddlestuff/mainwin/artwork.py', 'puddletag image'): 'metadata of an SVG picture, never shown',
    ('puddlestuff/puddletag.py', '00 (00:00:00 | 00 MB)'): 'numbers and units',
}


def called(node):
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')


def literals(node):
    """The strings that reach a call as this argument: not those passed to
    another call, translate() included."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            yield node.value
    elif isinstance(node, ast.Call):
        if called(node) in ('format', 'join'):
            for part in (node.func, *node.args):
                yield from literals(part)
    elif isinstance(node, ast.Attribute):
        yield from literals(node.value)
    elif not isinstance(node, (ast.Compare, ast.Lambda, ast.Name, ast.Subscript)):
        for child in ast.iter_child_nodes(node):
            yield from literals(child)


def is_text(string):
    """Whether it has words; a single lowercase word is a name (a signal, a
    field, a dictionary key, "puddletag")."""
    string = re.sub(r'<[^>]*>|\{[^}]*\}|%[a-z]', '', string)
    return re.search(r'[^\W\d_]{2}', string) and not re.fullmatch(r'[a-z_]+', string)


def test_texts_shown_go_through_translate():
    found = {}
    for path in [*sorted(PACKAGE.rglob('*.py')), ROOT / 'puddletag']:
        name = path.relative_to(ROOT).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Call) and called(node) in SHOWN:
                for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
                    for string in literals(argument):
                        if is_text(string):
                            found[name, string] = f'{name}:{node.lineno}: {string!r}'
    assert [where for key, where in sorted(found.items()) if key not in EXCEPTIONS] == [], (
        'Pass each through translate(), or mark with QT_TRANSLATE_NOOP one that the code '
        'translates where it shows it; CONTRIBUTING.md, Translations.'
    )
    assert sorted(EXCEPTIONS.keys() - found.keys()) == [], 'These exceptions no longer apply: drop them.'


def test_no_text_for_translators_is_an_f_string():
    # CONTRIBUTING.md: "Never give `translate()` or `QT_TRANSLATE_NOOP` an
    # f-string: the `.ts` files would hold its braces, which never match the
    # text shown."
    found = [
        f'{path.relative_to(ROOT).as_posix()}:{node.lineno}'
        for path in [*sorted(PACKAGE.rglob('*.py')), ROOT / 'puddletag']
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
        if isinstance(node, ast.Call) and called(node) in ('QT_TRANSLATE_NOOP', 'translate')
        if any(isinstance(argument, ast.JoinedStr) for argument in node.args)
    ]
    assert found == [], 'Give each {} or %s placeholders instead; CONTRIBUTING.md, Translations.'


def test_no_translation_is_asked_for_inside_an_f_string():
    # CONTRIBUTING.md: "Nor write `translate()` inside an f-string's braces:
    # `lupdate` doesn't find it there. Give the translation a name first."
    found = [
        f'{path.relative_to(ROOT).as_posix()}:{node.lineno}'
        for path in [*sorted(PACKAGE.rglob('*.py')), ROOT / 'puddletag']
        for string in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
        if isinstance(string, ast.JoinedStr)
        for node in ast.walk(string)
        if isinstance(node, ast.Call) and called(node) in ('QT_TRANSLATE_NOOP', 'translate')
    ]
    assert found == [], 'Name the translation on the line before; CONTRIBUTING.md, Translations.'
