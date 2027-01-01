# Lance sur votre machine les contrôles de la CI. `make` affiche les commandes.
#
# Python : dans un environnement virtuel, avec GDAL et le PostgreSQL de python/dev/README.md,
#   (cd python/backoffice && pip install -r requirements.txt -r ../dev/requirements.txt -c constraints.txt)
#   et gettext, pour les traductions.
# Rust : voir rust/README.md, puis `cargo install cargo-deny`. Flutter : voir flutter/README.md.
#
# `make -k` continue après un échec, et `make -j 4` lance plusieurs contrôles à la fois.

PYTHON ?= python

PYTHON_TESTS := $(patsubst python/%/tests,test-python/%,$(wildcard python/*/tests))
FLUTTER_TESTS := $(patsubst flutter/%/test,test-flutter/%,$(wildcard flutter/*/test flutter/*/example/test))

# No version of Pillow fixes CVE-2026-137940 yet, and nothing here calls ImageMath.
PIP_AUDIT = $(PYTHON) -m pip_audit --skip-editable --progress-spinner off --ignore-vuln CVE-2026-137940

.PHONY: help
help:
	@echo "make test     tests; or test-python, test-rust, test-flutter, test-python/<package>"
	@echo "make audit    quality, types and security; or audit-python, audit-rust, audit-flutter"
	@echo "make messages texts of the admin to translate, and their translations (needs gettext)"
	@echo "make lock     newest versions of the Python dependencies, in constraints.txt (needs uv)"
	@echo "make report   complexity and dead code of the Python code; never fails"

.PHONY: test test-python test-rust test-flutter $(PYTHON_TESTS) $(FLUTTER_TESTS)
test: test-python test-rust test-flutter

test-python: $(PYTHON_TESTS)
$(PYTHON_TESTS): test-python/%:
	cd python/$* && $(PYTHON) -m pytest

# Deletes the databases wic_empty and wic_demo first.
test-rust:
	rust/dev/prepare-databases.sh
	cd rust && DATABASE_URL=$${DATABASE_URL:-postgres://postgres:postgres@localhost/postgres} cargo test --locked

test-flutter: $(FLUTTER_TESTS)
$(FLUTTER_TESTS): test-flutter/%:
	cd flutter/$* && $(if $(filter flutter-api-sdk,$*),dart,flutter) test

.PHONY: audit audit-python audit-rust audit-flutter
audit: audit-python audit-rust audit-flutter

audit-python:
	cd python/backoffice && $(PYTHON) -m ruff check .. && $(PYTHON) -m ruff format --check ..
	cd python && $(PYTHON) -m mypy --ignore-missing-imports --exclude migrations/ */src
	cd python && $(PYTHON) -m bandit -q -r */src -x '*/migrations/*' -ll -ii
	cd python && $(PYTHON) dev/messages.py --check
	$(PIP_AUDIT)

audit-rust:
	cd rust && cargo fmt --check
	cd rust && cargo clippy --locked --all-targets -- -D warnings
	cd rust && cargo deny check

audit-flutter:
	cd flutter && dart format --output=none --set-exit-if-changed .
	cd flutter && flutter analyze

.PHONY: messages
messages:
	cd python && $(PYTHON) dev/messages.py

# The packages of this repository are left out: pip refuses constraints on editable ones.
LOCAL := $(patsubst python/%/pyproject.toml,--no-emit-package %,$(filter-out python/backoffice/%,$(wildcard python/*/pyproject.toml)))

.PHONY: lock
lock:
	cd python/backoffice && uv pip compile --quiet --upgrade --universal --python-version 3.12 \
		--no-header --no-annotate $(LOCAL) requirements.txt ../dev/requirements.txt -o constraints.txt

# The dash ignores the failures: these are things to look at, not errors.
.PHONY: report
report:
	@echo "## Functions that are too complex (radon)"
	-@cd python && $(PYTHON) -m radon cc */src -e '*/migrations/*' -n D -s
	@echo "## Dead code (vulture)"
	-@cd python && $(PYTHON) -m vulture */src --min-confidence 80 --exclude '*/migrations/*'
