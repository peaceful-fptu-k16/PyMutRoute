.PHONY: help venv install lint format type test check verify check-models tables reproduce

PY ?= .venv/bin/python

help:
	@echo "make install      - create .venv and install package + dev dependencies"
	@echo "make lint         - run ruff check"
	@echo "make format       - run ruff format"
	@echo "make type         - run mypy (strict) on src/"
	@echo "make test         - run offline pytest suite (excludes live tests)"
	@echo "make check        - run lint + type + test"
	@echo "make check-models - verify SLM/LLM endpoint configuration"
	@echo "make verify       - check + verify SHA-256 replication manifest"
	@echo "make tables       - regenerate unified analysis CSVs and LaTeX tables"
	@echo "make reproduce    - run full offline Step 0-7 paper verification suite"

venv:
	test -d .venv || python3 -m venv .venv

install: venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -e ".[dev]"

lint:
	$(PY) -m ruff check .

format:
	$(PY) -m ruff format .

type:
	$(PY) -m mypy

test:
	$(PY) -m pytest

check: lint type test

check-models:
	$(PY) -m pymutroute.models.openai_compat

verify: check
	$(PY) scripts/build_replication_manifest.py --verify

tables:
	PYTHONPATH=src:. $(PY) experiments/analysis/run_v3_analysis.py --tables-dir results/reproduced_tables

reproduce:
	PYTHONPATH=src:. $(PY) scripts/reproduce_all.py
