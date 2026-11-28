# Changelog

All notable changes to **PyMutRoute** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-28

First complete software engineering release covering **Phase 0 (Infrastructure)**, **Phase 1 (Survey & Benchmark Setup)**, **Phase 2 (Core Engine — C1/C2/C3)**, and **Phase 3 (Productization & Packaging)**.

### Added

- **Core Types, Config & Reproducibility Logging (Phase 2.1):**
  - Immutable dataclasses (`Symbol`, `CodeContext`, `ExecutionResult`, `CoverageReport`, `Mutant`, `FilterVerdict`, `TaskState`, `Completion`) in `pymutroute.types`.
  - Pydantic v2 configuration schema (`PyMutRouteConfig`) with YAML loading and `PMR_*` environment variable overrides (`pymutroute.config`).
  - Append-only JSONL model call logger (`LLMCallLogger`) recording prompt hashes, tokens, USD costs, and latencies (`pymutroute.logging_utils`).
- **C1 — Cross-File AST & Call-Graph Context Slicing (Phase 2.2):**
  - `RepoSymbolIndex` and `CallGraphSlicer` extracting minimal multi-hop cross-file contexts with token-budget enforcement and structural complexity scoring, plus `WholeFileSlicer` for ablation (`pymutroute.slicer`).
- **Unified Model Clients & Cost Accounting (Phase 2.3):**
  - `OpenAICompatClient` supporting OpenAI-compatible SLM/LLM endpoints with retries, token pricing lookup (`MODEL_PRICING`, `estimate_cost_usd`), and deterministic `FakeModelClient` for offline testing (`pymutroute.models`).
- **C3 — Execution-Guided Cascaded Routing (Phase 2.4):**
  - Strategy-pattern routing policies (`CascadedRoutingPolicy`, `SLMOnlyPolicy`, `LLMOnlyPolicy`) escalating SLM → LLM on consecutive failures (`k`), surviving mutants (`m`), or cross-file complexity (`T`) while enforcing USD budget caps (`pymutroute.router`).
- **Sandboxed Test & Coverage Runner (Phase 2.5):**
  - `PytestSandboxRunner` executing generated tests in isolated subprocesses with timeout protection and `coverage.py` line/branch reporting (`pymutroute.runner`).
- **C2 — Mutation Engine & Two-Stage Equivalent Mutant Filter (Phase 2.6–2.7):**
  - `MutmutEngine` restricting mutation analysis to covered lines.
  - Two-stage equivalent mutant filter combining deterministic AST equivalence rules (Stage 1) and an SLM-based classifier with confidence thresholding (Stage 2) (`pymutroute.mutation`).
- **Test Generation Agent Loop & End-to-End Pipeline (Phase 2.8–2.9):**
  - `TestGenAgent` orchestrating Generate → Execute → Repair → Kill-Mutants rounds with fenced Python code extraction (`pymutroute.agent`).
  - `run_pipeline` wiring C1, C2, C3, runner, and logger, exporting `config.yaml`, `generated_tests/`, `llm_calls.jsonl`, `metrics.json`, and `per_symbol.csv` (`pymutroute.pipeline`).
- **CLI, HTML/Markdown Reports & GitHub Action (Phase 3.1–3.2):**
  - `pymutroute` Typer + Rich CLI (`init`, `run`, `report`, `estimate-cost`) with text, JSON, standalone HTML, and PR-ready Markdown renderers (`pymutroute.cli`).
  - Composite GitHub Action (`action.yml`) and workflow template (`examples/github/pymutroute.yml`) posting PR summary comments and uploading test/report artifacts.
- **Interactive Streamlit Web Dashboard (Phase 3.3):**
  - Pure, strictly typed analytics module (`pymutroute.dashboard.data`) providing `discover_runs`, `load_run_bundle`, `compute_cost_comparison`, and `build_call_graph_mermaid`.
  - Four-tab Streamlit UI (`pymutroute.dashboard.app`): Overview & KPIs, Cost & Routing Analysis, Per-Symbol & Test Browser (with `.py` download), and Call-Graph Explorer.
- **Software Engineering Design & Testing Documentation (Phase 3.4–3.5):**
  - Requirements specification, UML diagrams (`docs/design/`), Architecture Decision Records (`docs/decisions/0001–0005`), wheel packaging (`pyproject.toml` `0.1.0` + `dashboard` extra), and `docs/testing_report.md`.
