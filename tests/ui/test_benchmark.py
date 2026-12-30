"""tests/benchmark.py, run as CONTRIBUTING.md says."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.ui

SCRIPT = Path(__file__).resolve().parents[1] / 'benchmark.py'
NUMBER = r'\d+\.\d+'
FIGURES = (
    rf'first row {NUMBER} s, loaded {NUMBER} s, memory {NUMBER} KB a file \(\d+ MB in all\), '
    rf'Select All {NUMBER} s \(first {NUMBER} s\)\n'
)


# Synthetic: too few files to time anything, and a limit no Select All keeps to.
@pytest.mark.parametrize(
    ('options', 'files', 'status'),
    [([], '24 files', 0), (['--covers', '--limit', '0'], '24 files with covers', 1)],
    ids=['plain', 'covers over the limit'],
)
def test_benchmark_prints_its_figures_and_leaves_nothing_behind(options, files, status, tmp_path):
    # CONTRIBUTING.md: "prints how long their folder takes to load, the memory a file takes and
    # how long Select All takes. It never touches your settings or your music either." Without
    # coverage: this asserts nothing about the lines the script runs.
    env = {name: value for name, value in os.environ.items() if not name.startswith(('COVERAGE_PROCESS_', 'XDG_'))}
    env.update(HOME=str(tmp_path / 'home'), TMPDIR=str(tmp_path))
    done = subprocess.run([sys.executable, SCRIPT, '24', *options], env=env, capture_output=True, text=True)
    assert re.fullmatch(f'{files}: {FIGURES}', done.stdout), done.stdout + done.stderr
    assert done.returncode == status, done.stderr
    assert list(tmp_path.iterdir()) == []
