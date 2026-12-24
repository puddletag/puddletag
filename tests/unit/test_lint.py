"""The code, checked by ruff with the settings in pyproject.toml's
[tool.ruff], as tests.yml's lint job checks it."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('command', [['check'], ['format', '--check']], ids=['check', 'format'])
def test_ruff_finds_no_errors(command):
    # CONTRIBUTING.md: "The code is checked by ruff: run `venv/bin/ruff
    # check` from the repo root" and "ruff also formats it: run
    # `venv/bin/ruff format`". Run from there with no file names, as the
    # lint job runs it, so ruff reads ./pyproject.toml; without a cache, so
    # the test writes nothing into the tree.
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
