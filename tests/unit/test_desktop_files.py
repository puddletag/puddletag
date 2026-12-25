"""The desktop entry and the AppStream metainfo the package installs,
checked as desktops, software centres and their tools read them.

Expected values come from the Desktop Entry Specification 1.5, the
AppStream specification (freedesktop.org/software/appstream/docs),
Flathub's MetaInfo and quality guidelines (docs.flathub.org), the docs
(docs/index.txt, docs/screenshots.txt), README.md, CONTRIBUTING.md,
RELEASING.md and CHANGELOG.md. Every .ts file, desktop file and metainfo
written here is synthetic; the real ones are read from the tree.
"""

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape, unescape

import pytest
from packaging.version import Version

import update_translation
from puddlestuff import version_string

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / 'puddletag.desktop'
DOCS = ROOT / 'docs'
METAINFO = ROOT / 'net.puddletag.puddletag.metainfo.xml'
TS_FILES = sorted((ROOT / 'puddlestuff' / 'translations').glob('*.ts'))
XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
# The metainfo's texts translators get: Flathub's MetaInfo guidelines,
# "The following tags can have translations: name, ..., summary,
# keywords, image, caption and description. The description tag has to
# be translated by each <p> and <li> tags"; puddletag's use these.
TRANSLATED_TAGS = ('caption', 'p', 'summary')
# The desktop entry's keys translators get; Name is the brand.
TRANSLATED_KEYS = ('Comment', 'GenericName')


def tool(name):
    """The path of a program a test runs: the test is skipped here without
    it, and fails in CI, where tests.yml installs it."""
    path = shutil.which(name)
    if path is None:
        if os.environ.get('CI'):  # set by GitHub Actions; CI must not skip these
            pytest.fail(f'{name} is missing')
        pytest.skip(f'{name} is missing')
    return path


def component(text=None):
    """The metainfo's <component> element, from the real file or a text."""
    return ET.fromstring(text) if text is not None else ET.parse(METAINFO).getroot()


def untranslated(root, tag):
    """The texts of the elements with this tag that have no xml:lang."""
    return [element.text for element in root.iter(tag) if XML_LANG not in element.attrib]


def entry(text):
    """The [Desktop Entry] group's lines as {key: value}; a localized key
    is written as Key[locale]."""
    values, group = {}, None
    for line in text.splitlines():
        if line.startswith('['):
            group = line
        elif group == '[Desktop Entry]' and '=' in line and not line.startswith('#'):
            key, value = line.split('=', 1)
            values[key] = value
    return values


# Where the package installs each file, as desktops look for it.
INSTALLED = {
    'usr/share/applications/puddletag.desktop': DESKTOP,
    'usr/share/icons/hicolor/256x256/apps/puddletag.png': ROOT / 'puddletag.png',
    'usr/share/metainfo/net.puddletag.puddletag.metainfo.xml': METAINFO,
}
# The finals the metainfo lists start here.
FIRST_LISTED = Version('1.0.0')
NOT_DOCS = {'_build', '_static', '_templates'}


def test_metainfo_passes_appstream_validation():
    # Flathub's MetaInfo guidelines: "All MetaInfo files included in build must pass
    # validation ... Both errors and warnings are considered to be fatal by appstreamcli and
    # needs to be resolved." Pedantic hints are shown but never fail.
    result = subprocess.run(
        [tool('appstreamcli'), 'validate', '--no-net', '--pedantic', '--strict', '--format=yaml', str(METAINFO)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout


def test_installed_files_pass_appstream_tree_validation(tmp_path):
    # AppStream: "Applications can ship one or more files in
    # /usr/share/metainfo/%{id}.metainfo.xml"; Flathub, on the launchable: "The value must
    # correspond to an installed desktop file".
    for name, source in INSTALLED.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, target)
    result = subprocess.run(
        [tool('appstreamcli'), 'validate-tree', '--no-net', '--pedantic', '--strict', '--format=yaml', str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout


def test_desktop_file_passes_desktop_file_validate():
    # Flatpak conventions: "The desktop-file-validate command can be used to check for errors
    # in desktop files"; Desktop Entry spec, Comment: "The value should not be redundant with
    # the values of Name and GenericName." The program exits 0 on warnings, so its output is
    # what fails the test.
    result = subprocess.run([tool('desktop-file-validate'), str(DESKTOP)], capture_output=True, text=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, '', '')


def test_metainfo_names_puddletag():
    # Flathub: "The ID must be exactly the same as the Application-ID" (Flathub's is
    # net.puddletag.puddletag) and "name it %{id}.metainfo.xml"; AppStream: "the <launchable/>
    # tag is used to associate .desktop files with their metainfo files"; LICENSE: "either
    # version 3 of the License, or (at your option) any later version"; OARS 1.1: "If an
    # attribute is not present in a content rating, its value must be assumed to be none".
    root = component()
    assert root.get('type') == 'desktop-application'
    assert root.findtext('id') == 'net.puddletag.puddletag'
    assert METAINFO.name == root.findtext('id') + '.metainfo.xml'
    assert [(el.get('type'), el.text) for el in root.iter('launchable')] == [('desktop-id', 'puddletag.desktop')]
    assert DESKTOP.name == 'puddletag.desktop'
    assert untranslated(root, 'name')[0] == entry(DESKTOP.read_text(encoding='utf-8'))['Name'] == 'puddletag'
    assert root.find('developer').get('id') == 'net.puddletag'
    assert root.findtext('developer/name') == 'puddletag developers'
    assert root.findtext('metadata_license') == 'CC0-1.0'
    assert root.findtext('project_license') == 'GPL-3.0-or-later'
    assert root.find('content_rating').get('type') == 'oars-1.1'
    assert len(root.find('content_rating')) == 0
    assert [el.text for el in root.iter('binary')] == ['puddletag']
    # The media types come from the desktop file's MimeType=.
    assert list(root.iter('mediatype')) == []


def test_newest_release_is_the_package_version():
    # AppStream: "at least one release child is recommended to be present for the current
    # release of the software. The release children must be sorted in a latest-to-oldest
    # order"; RELEASING.md: "`version_string` in `puddlestuff/__init__.py` is the one place the
    # version lives, and only the release command writes it."
    assert component().find('releases/release').get('version') == version_string


def test_releases_are_the_changelogs():
    # AppStream: "Each release of the software component should ideally have a <release/>
    # tag"; "A software displaying a listing of releases should only show stable releases and
    # discard any development release if the current version is itself stable"; RELEASING.md:
    # "The list holds the finals from 1.0.0 on and the pre-releases since the last final,
    # newest first".
    text = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    sections = {name: date for name, date in re.findall(r'^## \[([^\]]+)\] - (\d{4}-\d\d-\d\d)$', text, re.M)}
    versions = {name: Version(name) for name in sections}
    finals = {name: v for name, v in versions.items() if not v.is_prerelease and v >= FIRST_LISTED}
    newest_final = max(finals.values())
    listed = {name: v for name, v in versions.items() if name in finals or (v.is_prerelease and v > newest_final)}
    expected = [
        (name, sections[name], 'development' if v.is_prerelease else None)
        for name, v in sorted(listed.items(), key=lambda item: item[1], reverse=True)
    ]
    actual = [(r.get('version'), r.get('date'), r.get('type')) for r in component().iter('release')]
    assert actual == expected


def test_summary_is_the_desktop_comment():
    # AppStream: the summary is "roughly equivalent to the Comment field of the accompanying
    # .desktop file"; Flathub quality guidelines: "no longer than 35 characters", "It should
    # use sentence case ... It shouldn't end with a full stop", "Don't repeat the name",
    # "Don't start with an article".
    summary = untranslated(component(), 'summary')[0]
    assert summary == entry(DESKTOP.read_text(encoding='utf-8'))['Comment']
    assert len(summary) <= 35
    assert summary[0].isupper()
    assert not summary.endswith('.')
    assert 'puddletag' not in summary.lower()
    assert summary.split()[0] not in ('A', 'An', 'The')


def test_description_is_the_docs_what_it_is():
    # docs/index.txt, "What it is": the description is its text, with the link written as its
    # text.
    text = (DOCS / 'index.txt').read_text(encoding='utf-8')
    section = re.search(r'^What it is\n-+\n\n(.*?)\n\n[^\n]+\n-+\n', text, re.S | re.M).group(1)
    expected = [re.sub(r'`([^`<]+?) <[^>]+>`_', r'\1', paragraph) for paragraph in section.split('\n\n')]
    assert len(expected) == 4
    assert untranslated(component(), 'p') == expected


def test_screenshots_are_the_docs_pictures():
    # docs/screenshots.txt's :alt: texts; Flathub quality guidelines: "Every screenshot should
    # have a caption ... Captions should only be one sentence and not end with a full stop"
    # and "Your best screenshot should be in the first position"; AppStream: screenshots
    # "should have a width that is no smaller than 620px".
    text = (DOCS / 'screenshots.txt').read_text(encoding='utf-8')
    expected = []
    for name in ('2.png', '5.png'):
        alt = re.search(rf'^\.\. image:: screenshots/{re.escape(name)}\n +:alt: (.+)$', text, re.M).group(1)
        expected.append((f'https://docs.puddletag.net/_images/{name}', alt.removesuffix('.')))
    root = component()
    assert [(s.findtext('image'), untranslated(s, 'caption')[0]) for s in root.iter('screenshot')] == expected
    assert [s.get('type') for s in root.iter('screenshot')] == ['default', None]
    # Sphinx copies a page's picture to _images/ under its file name and numbers a second one
    # with the same name, so the address stays while the name is unique.
    for name in ('2.png', '5.png'):
        found = [p for p in DOCS.rglob(name) if not NOT_DOCS & set(p.relative_to(DOCS).parts)]
        assert found == [DOCS / 'screenshots' / name]


def test_links_are_the_ones_the_docs_give():
    # CONTRIBUTING.md: "Questions and ideas go to [Discussions](https://github.com/puddletag/puddletag/discussions),
    # bugs to the [issue tracker](https://github.com/puddletag/puddletag/issues)", "the
    # [translation guide](https://docs.puddletag.net/source/translate.html)"; README.md's link
    # to CONTRIBUTING.md and "docs.puddletag.net"; docs/index.txt: "check out the
    # :doc:`documentation <docs>` first".
    assert {u.get('type'): u.text for u in component().iter('url')} == {
        'bugtracker': 'https://github.com/puddletag/puddletag/issues',
        'contact': 'https://github.com/puddletag/puddletag/discussions',
        'contribute': 'https://github.com/puddletag/puddletag/blob/master/CONTRIBUTING.md',
        'help': 'https://docs.puddletag.net/docs.html',
        'homepage': 'https://docs.puddletag.net/',
        'translate': 'https://docs.puddletag.net/source/translate.html',
        'vcs-browser': 'https://github.com/puddletag/puddletag',
    }


# Each .ts file's locale in the desktop entry and the metainfo. Desktop
# Entry spec: "LOCALE must be of the form lang_COUNTRY.ENCODING@MODIFIER";
# LC_MESSAGES lang_COUNTRY matches a key for lang_COUNTRY, then for lang,
# so de reaches every German locale and de_DE only Germany's. The
# country stays where the writing differs by it.
LOCALES = {
    'af': 'af',
    'cs': 'cs',
    'de': 'de',
    'es_ES': 'es',
    'fr': 'fr',
    'it': 'it',
    'nl-nl': 'nl',
    'pl_PL': 'pl',
    'pt_BR': 'pt_BR',
    'ru_RU': 'ru',
    'sv': 'sv',
    'zh_TW': 'zh_TW',
}
REFRESH = 'Run `venv/bin/python update_translation.py de`: CONTRIBUTING.md, Translations.'


def language(ts):
    return ts.stem.removeprefix('puddletag_')


def desktop_messages(ts):
    """(source, translation) of the .ts file's Desktop messages whose
    translation has text: lrelease ships those, finished or not."""
    return [
        (m.findtext('source'), m.find('translation').text)
        for context in ET.parse(ts).getroot().iter('context')
        if context.findtext('name') == 'Desktop'
        for m in context.iter('message')
        if m.find('translation').text
    ]


def synthetic_ts(path, language, translations):
    """Writes a .ts file with a Desktop context: {source: (text, finished)}."""
    unfinished = ' type="unfinished"'
    messages = ''.join(
        f'    <message>\n        <source>{escape(source)}</source>\n'
        f'        <translation{"" if finished else unfinished}>{escape(text)}</translation>\n    </message>\n'
        for source, (text, finished) in translations.items()
    )
    path.write_text(
        f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n<TS version="2.1" language="{language}">\n'
        f'<context>\n    <name>Desktop</name>\n{messages}</context>\n</TS>\n',
        encoding='utf-8',
    )


@pytest.mark.parametrize('ts', [pytest.param(ts, id=language(ts)) for ts in TS_FILES])
def test_desktop_texts_are_in_every_ts_file(ts):
    # docs/source/translate.txt: "Then run update_translation.py ... A
    # translation file will be created"; CONTRIBUTING.md, Translations:
    # update_translation.py collects the desktop file's and the metainfo's
    # texts too.
    desktop = entry(DESKTOP.read_text(encoding='utf-8'))
    root = component()
    expected = {('Desktop', desktop[key]) for key in TRANSLATED_KEYS} | {
        ('Desktop', text) for tag in TRANSLATED_TAGS for text in untranslated(root, tag)
    }
    actual = {
        (context.findtext('name'), message.findtext('source'))
        for context in ET.parse(ts).getroot().iter('context')
        for message in context.iter('message')
    }
    assert sorted(expected - actual) == [], REFRESH


def test_each_ts_files_locale():
    # As the comment of LOCALES.
    assert {language(ts): update_translation.locale(ts) for ts in TS_FILES} == LOCALES


def test_desktop_file_holds_the_ts_files_translations():
    # Desktop Entry spec: "Keys with type localestring ... may be postfixed
    # by [LOCALE] ... If a postfixed key occurs, the same key must be also
    # present without the postfix."
    text = DESKTOP.read_text(encoding='utf-8')
    plain = entry(text)
    expected = {
        f'{key}[{LOCALES[language(ts)]}]': translation
        for ts in TS_FILES
        for source, translation in desktop_messages(ts)
        for key in TRANSLATED_KEYS
        if plain[key] == source
    }
    actual = {key: value for key, value in plain.items() if '[' in key}
    assert actual == expected, REFRESH


def test_metainfo_holds_the_ts_files_translations():
    # Flathub: "English tag values must not use the xml:lang property. A
    # tag value without xml:lang must be present"; AppStream, description:
    # "<p/> and <li/> elements may carry an xml:lang property".
    root = component()
    sources = {text for tag in TRANSLATED_TAGS for text in untranslated(root, tag)}
    expected = {
        (tag, LOCALES[language(ts)], source): translation
        for ts in TS_FILES
        for source, translation in desktop_messages(ts)
        if source in sources
        for tag in TRANSLATED_TAGS
        if source in untranslated(root, tag)
    }
    actual, last = {}, {}
    for element in root.iter():
        if element.tag not in TRANSLATED_TAGS:
            continue
        if XML_LANG in element.attrib:
            actual[(element.tag, element.get(XML_LANG), last[element.tag])] = element.text
        else:
            last[element.tag] = element.text
    assert actual == expected, REFRESH


def test_refresh_writes_the_translations_into_the_desktop_file(tmp_path):
    # Desktop Entry spec, as for the real file: a localized key sits next
    # to its plain key. Synthetic .ts files and desktop file.
    synthetic_ts(
        tmp_path / 'puddletag_de.ts',
        'de_DE',
        {
            'Synthetic Editor': ('Synthetischer Editor', True),
            'Edit synthetic tags': ('Synthetische Tags bearbeiten', False),
        },
    )
    synthetic_ts(
        tmp_path / 'puddletag_nl-nl.ts',
        'nl_NL',
        {'Synthetic Editor': ('', False), 'Edit synthetic tags': ('Synthetische tags bewerken', True)},
    )
    synthetic_ts(tmp_path / 'puddletag_pt_BR.ts', 'pt_BR', {'Synthetic Editor': ('Editor sintético', True)})
    synthetic_ts(tmp_path / 'puddletag_zh_TW.ts', 'zh_TW', {'Edit synthetic tags': ('編輯\\合成', True)})
    text = (
        '[Desktop Entry]\nName=synthetic\nGenericName=Synthetic Editor\nComment=Edit synthetic tags\n'
        'Comment[fr]=Ancien\nExec=synthetic\n'
    )
    translations = update_translation.desktop_translations(sorted(tmp_path.glob('*.ts')))
    # fr's stale line is gone, nl's empty translation is left out, de's
    # unfinished one is in, as lrelease ships it.
    assert update_translation.translated_desktop(text, translations) == (
        '[Desktop Entry]\nName=synthetic\nGenericName=Synthetic Editor\n'
        'GenericName[de]=Synthetischer Editor\nGenericName[pt_BR]=Editor sintético\n'
        'Comment=Edit synthetic tags\nComment[de]=Synthetische Tags bearbeiten\n'
        'Comment[nl]=Synthetische tags bewerken\nComment[zh_TW]=編輯\\\\合成\nExec=synthetic\n'
    )


def test_refresh_writes_the_translations_into_the_metainfo(tmp_path):
    # Flathub's MetaInfo guidelines, as for the real file: its example is
    # `<summary xml:lang="de">`. Synthetic .ts files and metainfo.
    synthetic_ts(
        tmp_path / 'puddletag_de.ts',
        'de_DE',
        {
            'Edit synthetic tags': ('Synthetische Tags bearbeiten', True),
            'A synthetic paragraph & more.': ('Ein synthetischer Absatz & mehr.', True),
        },
    )
    synthetic_ts(tmp_path / 'puddletag_pt_BR.ts', 'pt_BR', {'A synthetic caption': ('Uma legenda sintética', True)})
    text = """<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>org.example.synthetic</id>
  <summary>Edit synthetic tags</summary>
  <summary xml:lang="fr">Ancien</summary>
  <description>
    <p>A synthetic paragraph &amp; more.</p>
  </description>
  <screenshots>
    <screenshot type="default">
      <image>https://example.org/1.png</image>
      <caption>A synthetic caption</caption>
    </screenshot>
  </screenshots>
</component>
"""
    translations = update_translation.desktop_translations(sorted(tmp_path.glob('*.ts')))
    assert (
        update_translation.translated_metainfo(text, translations)
        == """<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>org.example.synthetic</id>
  <summary>Edit synthetic tags</summary>
  <summary xml:lang="de">Synthetische Tags bearbeiten</summary>
  <description>
    <p>A synthetic paragraph &amp; more.</p>
    <p xml:lang="de">Ein synthetischer Absatz &amp; mehr.</p>
  </description>
  <screenshots>
    <screenshot type="default">
      <image>https://example.org/1.png</image>
      <caption>A synthetic caption</caption>
      <caption xml:lang="pt_BR">Uma legenda sintética</caption>
    </screenshot>
  </screenshots>
</component>
"""
    )


def test_refresh_leaves_the_desktop_file_and_metainfo_as_they_are():
    # CONTRIBUTING.md, Translations: the refresh copies the translations
    # into the two files, and "tests/unit/test_desktop_files.py fails until
    # you do".
    translations = update_translation.desktop_translations(TS_FILES)
    for path, rewrite in (
        (DESKTOP, update_translation.translated_desktop),
        (METAINFO, update_translation.translated_metainfo),
    ):
        text = path.read_text(encoding='utf-8')
        assert rewrite(text, translations) == text, REFRESH


def test_two_ts_files_for_one_locale_are_refused(tmp_path):
    # Synthetic: the docs are silent; two files would both write the `de`
    # lines.
    for name in ('puddletag_de.ts', 'puddletag_de_AT.ts'):
        synthetic_ts(tmp_path / name, 'de', {'Synthetic Editor': ('Synthetischer Editor', True)})
    with pytest.raises(SystemExit) as refused:
        update_translation.desktop_translations(sorted(tmp_path.glob('*.ts')))
    assert 'puddletag_de.ts' in str(refused.value)
    assert 'puddletag_de_AT.ts' in str(refused.value)


def test_each_translated_metainfo_text_is_one_line():
    # Synthetic rule (the docs are silent): the writer finds a text by its
    # line, so a text of one of these tags is on one line and holds no
    # element.
    apostrophe = {'&apos;': "'", '&quot;': '"'}
    root = component()
    for tag in TRANSLATED_TAGS:
        lines = [
            unescape(match.group(1), apostrophe)
            for line in METAINFO.read_text(encoding='utf-8').splitlines()
            if (match := re.fullmatch(rf' *<{tag}>(.*)</{tag}>', line))
        ]
        assert untranslated(root, tag) == lines
        assert [len(element) for element in root.iter(tag) if XML_LANG not in element.attrib] == [0] * len(lines)
