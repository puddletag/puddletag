"""The GitHub workflows: each action pinned to a commit, each job's
permissions named, and what pip installs pinned by the lock files."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / '.github' / 'workflows').glob('*.y*ml'))
# The rest of the line after a `uses:` key in any form: a step's first key, quoted or in braces.
USES = re.compile(r'\buses\b["\']?[ \t]*:[ \t]*(.*)')
# A workflow of this repository, or an action at a full commit, with its version's three numbers
# in a comment: Dependabot doesn't update `# v7`.
PINNED = re.compile(r'\./\S+|[\w.-]+(?:/[\w.-]+)+@[0-9a-f]{40} # v\d+\.\d+\.\d+')
# What may follow `pip install`: lock files; packages whose pins are read from the dev lock; or
# the puddletag release release-installs.yml checks.
LOCKED = re.compile(
    r'(?: -r requirements[\w-]*\.txt)+'
    r"""| "?\$\(grep (?:-E )?'\^\(?([\w|-]+)\)?==' requirements-dev\.txt\)"?"""
    r'| --report \S+ "puddletag==\$VERSION"'
)


def code(path):
    """A workflow's text without its comment lines."""
    return re.sub(r'^ *#.*$', '', path.read_text(encoding='utf-8'), flags=re.M)


def jobs(path):
    """A workflow's jobs: the text of each by its first line, whatever that line is."""
    parts = re.split(r'^  (?! )(.+)$', code(path).partition('\njobs:\n')[2], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


# GitHub's secure use reference: "Pin references to actions to a commit SHA in your workflow files."
def test_every_action_is_pinned_to_a_commit():
    paths = sorted((ROOT / '.github').rglob('*.y*ml'))
    used = [(path.name, action) for path in paths for action in USES.findall(code(path))]
    assert used
    assert [(name, action) for name, action in used if not PINNED.fullmatch(action)] == []


# GitHub's workflow syntax: "so that you only allow the minimum required access"; and "The
# permissions for the `GITHUB_TOKEN` are initially set to the default setting for the enterprise,
# organization, or repository."
def test_every_job_names_its_permissions():
    named = {
        (path.name, job): bool(re.search(r'^    permissions:(?: \{\})?$', text, re.M))
        for path in WORKFLOWS
        for job, text in jobs(path).items()
    }
    assert {name for name, _ in named} == {path.name for path in WORKFLOWS}
    assert [job for job, ok in named.items() if not ok] == []


# flaky-tests.yml: "the same packages as tests.yml".
def test_the_flaky_test_check_installs_what_the_tests_need():
    packages = re.compile(r'--no-install-recommends\n((?: {8}\S.*\n)+)')
    installed = {path.name: found[1].split() for path in WORKFLOWS if (found := packages.search(code(path)))}
    assert set(installed) == {'flaky-tests.yml', 'tests.yml'}
    assert installed['flaky-tests.yml'] == installed['tests.yml']
    assert 'ffmpeg' in installed['tests.yml']


# tests.yml: "at the dev lock's pin"; CONTRIBUTING.md: "`requirements.txt` pins every dependency
# exactly", "the dev tools and the docs have their own `requirements-dev.in` and
# `requirements-docs.in`, compiled the same way."
def test_pip_installs_only_what_a_lock_pins():
    installs = [(path.name, rest) for path in WORKFLOWS for rest in re.findall(r'\bpip\s+install\b(.*)', code(path))]
    assert installs
    assert [(name, rest) for name, rest in installs if not LOCKED.fullmatch(rest)] == []
    lock = (ROOT / 'requirements-dev.txt').read_text(encoding='utf-8')
    named = {n for _, rest in installs for n in (LOCKED.fullmatch(rest)[1] or '').split('|') if n}
    assert named - set(re.findall(r'^([\w-]+)==', lock, re.M)) == set()
