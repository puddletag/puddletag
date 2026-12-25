"""The keys puddletag comes with, for the docs: a Sphinx extension that reads
them from the files puddletag makes its commands and menus from
(puddlestuff/data/shortcuts and puddlestuff/data/menus) when the docs are
built.

- ``.. default-keys::`` writes a table for each menu, of its commands that
  have a key, in the menus' order (the Keyboard shortcuts page).
- ``:key:`&Save``` shows the command's first key, the one its menu shows,
  as "(Ctrl+S)": the Menus page's headings. A command without a key fails
  the build.

Everything but setup() is plain Python, so the tests can load this file
without Sphinx.
"""

import json
import os
import re

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, 'puddlestuff', 'data')
# The keys of the Preview Mode menu, which puddlestuff/mainwin/previews.py
# gives its commands itself.
CODE_KEYS = {
    '&Undo Last Clear': ['Ctrl+Shift+Z'],
    '&Write Previews': ['Ctrl+W'],
    'Clear Selected &Files': ['Ctrl+Shift+F'],
    'Enabl&e Preview Mode': ['Ctrl+Shift+P'],
}


def load(name):
    """The shipped file data/<name>, parsed."""
    with open(os.path.join(DATA, name), encoding='utf-8') as f:
        return json.load(f)


def plain(name):
    """A name as its menu shows it, without the & that marks its access key."""
    return re.sub(r'&(.)', r'\1', name)


def keys(shortcuts, menus):
    """{command or window name: its keys} for those that have a key, as the
    main window gives them: a command's own, a window's from winshortcuts,
    the Preview Mode menu's, and last the menus file's shortcuts section."""
    found = {}
    for section, entry in shortcuts.items():
        if section.startswith('shortcut') and entry.get('shortcut'):
            key = entry['shortcut']
            found[entry['name']] = [key] if isinstance(key, str) else list(key)
    found.update((name, [key]) for name, key in menus.get('winshortcuts', {}).items())
    found.update(CODE_KEYS)
    found.update((name, [key]) for name, key in menus.get('shortcuts', {}).items())
    return found


def menu_keys(shortcuts, menus):
    """[(menu, [(command, keys)])]: each menu, in the menus' order, with its
    commands that have a key, as their menu shows their names."""
    held = keys(shortcuts, menus)
    result = []
    for title in menus['menuattrs']['order']:
        rows = [(plain(name), held[name]) for name in menus['menu'][title] if name in held]
        if rows:
            result.append((plain(title), rows))
    return result


def escape(text):
    """text with the characters reST reads as markup escaped."""
    return re.sub(r'([\\`*_|])', r'\\\1', text)


def page(shortcuts, menus):
    """The reST lines of the tables: a section and a table for each menu."""
    lines = []
    for title, rows in menu_keys(shortcuts, menus):
        title = escape(title)
        lines += [
            title,
            '-' * len(title),
            '',
            '.. list-table::',
            '   :header-rows: 1',
            '',
            '   * - Command',
            '     - Keys',
        ]
        for name, held in rows:
            shown = ' or '.join(f':kbd:`{key}`' for key in held)
            lines += [f'   * - {escape(name)}', f'     - {shown}']
        lines.append('')
    return lines


def heading_key(shortcuts, menus, name):
    """The command's first key in brackets, "(Ctrl+S)"; ValueError if it has none."""
    held = keys(shortcuts, menus).get(name)
    if not held:
        raise ValueError(f'{name!r} has no key in puddlestuff/data/shortcuts or data/menus')
    return f'({held[0]})'


def setup(app):
    from docutils import nodes
    from sphinx.util.docutils import SphinxDirective, SphinxRole

    def note_data(env):
        for name in ('menus', 'shortcuts'):
            env.note_dependency(os.path.join(DATA, name))

    class DefaultKeys(SphinxDirective):
        def run(self):
            note_data(self.env)
            text = '\n'.join(page(load('shortcuts'), load('menus')))
            return self.parse_text_to_nodes(text, allow_section_headings=True)

    class Key(SphinxRole):
        def run(self):
            note_data(self.env)
            try:
                text = heading_key(load('shortcuts'), load('menus'), self.text)
            except ValueError as error:
                message = self.inliner.reporter.error(str(error), line=self.lineno)
                return [self.inliner.problematic(self.rawtext, self.rawtext, message)], [message]
            return [nodes.Text(text)], []

    app.add_directive('default-keys', DefaultKeys)
    app.add_role('key', Key())
    return {'parallel_read_safe': True, 'parallel_write_safe': True}
