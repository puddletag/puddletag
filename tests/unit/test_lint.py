"""The code, checked by ruff with the settings in pyproject.toml's
[tool.ruff], as tests.yml's lint job checks it, and the tests for what no
ruff rule finds."""

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('command', [['check'], ['format', '--check']], ids=['check', 'format'])
def test_ruff_finds_no_errors(command):
    # CONTRIBUTING.md: "`make lint` runs codespell and ruff" and "Run `make
    # format` before you commit". Run from the repo root with no file names,
    # as `make lint` and the lint job run it, so ruff reads ./pyproject.toml;
    # without a cache, so the test writes nothing into the tree.
    if importlib.util.find_spec('ruff') is None:
        if os.environ.get('CI'):  # set by GitHub Actions; CI must not skip this
            pytest.fail('ruff is missing')
        pytest.skip('ruff is missing')
    done = subprocess.run(
        [sys.executable, '-m', 'ruff', *command, '--no-cache', '--quiet', '--output-format=concise'],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.stdout.splitlines() == []
    assert done.returncode == 0, done.stderr


def test_no_test_waits_a_fixed_time():
    # AGENTS.md: "Never wait a fixed time." For what must not happen, there
    # is user.wait_until_idle (tests/ui/conftest.py).
    waits = [
        f'{path.relative_to(ROOT)}:{number}'
        for path in sorted((ROOT / 'tests').rglob('*.py'))
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
        if re.search(r'qtbot\.wait\(', line)
    ]
    assert waits == []
