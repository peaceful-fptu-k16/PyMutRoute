.PHONY: help venv install lint format type test check verify check-models tables reproduce

PY ?= .venv/bin/python

help:
	@echo "make install      - tạo .venv và cài package + dev deps"
	@echo "make lint         - ruff check"
	@echo "make format       - ruff format"
	@echo "make type         - mypy (strict) trên src/"
	@echo "make test         - pytest (bỏ qua test live)"
	@echo "make check        - lint + type + test"
	@echo "make check-models - kiểm tra cấu hình & kết nối SLM/LLM endpoint"
	@echo "make verify       - kiểm tra toàn vẹn repo (skill, agent, docs) + check"
	@echo "make tables       - tái tạo thống kê Holm-Bonferroni, Pareto & bảng LaTeX/MD"
	@echo "make reproduce    - kiểm chứng MANIFEST.sha256 + make tables"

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

verify:
	$(PY) scripts/verify_repo.py
	$(MAKE) check

tables:
	PYTHONPATH=src:. $(PY) experiments/analysis/run_p4_3.py --rq1-csv results/summary/rq1.csv --summary-dir results/summary

reproduce:
	$(PY) scripts/build_replication_manifest.py --verify
	$(MAKE) tables
