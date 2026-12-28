# CONTRIBUTING.md's commands. They run the tools of venv/ or, without one here,
# those on PATH: an activated venv's, or a distribution's.
BIN := $(if $(wildcard venv/bin),venv/bin/)

.PHONY: format lint pinned test

# First, so a bare `make` changes nothing. What CI checks besides the tests and
# the docs; every check runs, even after one that fails.
lint: pinned
	@failed=0; \
	for check in codespell 'ruff check' 'ruff format --check'; do \
		echo "$(BIN)$$check"; \
		$(BIN)$$check || failed=1; \
	done; \
	exit $$failed

format: pinned
	$(BIN)ruff format

# ARGS: pytest's arguments, as in make test ARGS='-m "not ui"'.
test:
	$(BIN)pytest $(ARGS)

# Dependabot moves the pin; a venv keeps the ruff it was made with.
pinned:
	@grep -qx "ruff==$$($(BIN)ruff --version | cut -d' ' -f2)" requirements-dev.txt || \
		echo "This ruff isn't the one requirements-dev.txt pins, which CI runs: update the venv." >&2
