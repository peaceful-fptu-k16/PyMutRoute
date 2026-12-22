"""Unit tests for the PyMutRoute CLI (P3.1) and GitHub Action manifests (P3.2)."""

from __future__ import annotations

import csv
import importlib
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from pymutroute.cli.app import PR_COMMENT_MARKER, app, estimate_project_cost
from pymutroute.config import PyMutRouteConfig, load_config
from pymutroute.pipeline import PipelineReport

REPO_ROOT = Path(__file__).resolve().parent.parent
MINI_CALC_DIR = REPO_ROOT / "tests" / "fixtures" / "sample_projects" / "mini_calc"

runner = CliRunner()


def _make_fake_pipeline_report(project_dir: Path, output_dir: Path) -> PipelineReport:
    return PipelineReport(
        run_id="demo_run",
        output_dir=output_dir,
        project_dir=project_dir,
        source_pkg="mini_calc",
        results=(),
        symbols_processed=4,
        symbols_passed=3,
        pass_rate=0.75,
        mean_line_coverage_pct=88.5,
        mean_branch_coverage_pct=80.0,
        total_mutants=20,
        killed_mutants=15,
        filtered_equivalent_mutants=2,
        surviving_mutants=3,
        mutation_score_pct=83.33,
        slm_calls=6,
        llm_calls=2,
        slm_resolution_rate=0.5,
        total_escalations=1,
        total_cost_usd=0.0123,
        total_tokens=4500,
        elapsed_s=2.45,
        metrics_path=output_dir / "metrics.json",
        per_symbol_csv_path=output_dir / "per_symbol.csv",
        llm_calls_path=output_dir / "llm_calls.jsonl",
        generated_tests_dir=output_dir / "generated_tests",
        config_path=output_dir / "config.yaml",
    )


def _write_sample_run_dir(run_dir: Path, *, include_csv: bool = True) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    metrics_payload: dict[str, Any] = {
        "run_id": "run_20261128",
        "project_dir": str(MINI_CALC_DIR),
        "source_pkg": "mini_calc",
        "config": {
            "models": {
                "slm": {"model": "qwen2.5-coder:7b-instruct"},
                "llm": {"model": "gpt-4o"},
            },
            "slicing": {"enabled": True, "max_context_tokens": 4096, "max_hops": 2},
            "eq_filter": {"stage1_enabled": True, "stage2_enabled": True},
            "routing": {"mode": "cascaded"},
            "budget": {"max_cost_usd": 1.0, "max_rounds": 6},
        },
        "summary": {
            "symbols_processed": 2,
            "symbols_passed": 2,
            "pass_rate": 1.0,
            "mean_line_coverage_pct": 92.5,
            "mean_branch_coverage_pct": 85.0,
            "total_mutants": 12,
            "killed_mutants": 9,
            "filtered_equivalent_mutants": 2,
            "surviving_mutants": 1,
            "mutation_score_pct": 90.0,
            "slm_calls": 4,
            "llm_calls": 1,
            "slm_resolution_rate": 0.5,
            "total_escalations": 1,
            "total_cost_usd": 0.0085,
            "total_tokens": 3200,
            "elapsed_s": 3.12,
        },
        "llm_usage": {"total_calls": 5, "total_cost_usd": 0.0085},
    }
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics_payload, indent=2),
        encoding="utf-8",
    )

    if include_csv:
        fieldnames = [
            "symbol",
            "module",
            "file_path",
            "passed",
            "line_coverage_pct",
            "branch_coverage_pct",
            "total_mutants",
            "killed_mutants",
            "filtered_equivalent_mutants",
            "surviving_mutants",
            "slm_calls",
            "llm_calls",
            "escalations",
            "escalation_reasons",
            "total_cost_usd",
            "total_tokens",
            "elapsed_s",
        ]
        with (run_dir / "per_symbol.csv").open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerow(
                {
                    "symbol": "add",
                    "module": "mini_calc.ops",
                    "file_path": "mini_calc/ops.py",
                    "passed": "True",
                    "line_coverage_pct": "100.0",
                    "branch_coverage_pct": "100.0",
                    "total_mutants": "6",
                    "killed_mutants": "5",
                    "filtered_equivalent_mutants": "1",
                    "surviving_mutants": "0",
                    "slm_calls": "2",
                    "llm_calls": "0",
                    "escalations": "0",
                    "escalation_reasons": "",
                    "total_cost_usd": "0.0",
                    "total_tokens": "1200",
                    "elapsed_s": "1.1",
                }
            )
            writer.writerow(
                {
                    "symbol": "divide<edge>",
                    "module": "mini_calc.ops",
                    "file_path": "mini_calc/ops.py",
                    "passed": "True",
                    "line_coverage_pct": "85.0",
                    "branch_coverage_pct": "70.0",
                    "total_mutants": "6",
                    "killed_mutants": "4",
                    "filtered_equivalent_mutants": "1",
                    "surviving_mutants": "1",
                    "slm_calls": "2",
                    "llm_calls": "1",
                    "escalations": "1",
                    "escalation_reasons": "mutant_stalled",
                    "total_cost_usd": "0.0085",
                    "total_tokens": "2000",
                    "elapsed_s": "2.02",
                }
            )
    return run_dir


def test_cli_help_lists_all_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("init", "run", "report", "estimate-cost"):
        assert cmd in result.stdout


def test_init_creates_valid_config_and_guards_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "pymutroute.yaml"
    res = runner.invoke(app, ["init", str(target)])
    assert res.exit_code == 0
    assert target.is_file()

    cfg = load_config(target)
    assert cfg.routing.mode == "cascaded"
    assert cfg.slicing.enabled is True

    # Without --force, existing file causes non-zero exit
    res_dup = runner.invoke(app, ["init", str(target)])
    assert res_dup.exit_code == 1

    # With --force, overwrite succeeds
    res_force = runner.invoke(app, ["init", str(target), "--force"])
    assert res_force.exit_code == 0


def test_run_applies_cli_overrides_and_prints_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    out_dir = tmp_path / "out_run"

    def fake_run_pipeline(
        project_dir: Path,
        source_pkg: str,
        config: PyMutRouteConfig,
        *,
        output_dir: Path,
        **kwargs: Any,
    ) -> PipelineReport:
        captured["project_dir"] = project_dir
        captured["source_pkg"] = source_pkg
        captured["config"] = config
        captured["output_dir"] = output_dir
        return _make_fake_pipeline_report(project_dir, output_dir)

    cli_app_module = importlib.import_module("pymutroute.cli.app")
    monkeypatch.setattr(cli_app_module, "run_pipeline", fake_run_pipeline)

    res = runner.invoke(
        app,
        [
            "run",
            str(MINI_CALC_DIR),
            "--pkg",
            "mini_calc",
            "--output",
            str(out_dir),
            "--mode",
            "slm_only",
            "--no-slicing",
            "--no-eq-filter",
            "--max-budget",
            "0.42",
        ],
    )
    assert res.exit_code == 0, res.stdout
    assert captured["project_dir"] == MINI_CALC_DIR
    assert captured["source_pkg"] == "mini_calc"
    assert captured["output_dir"] == out_dir

    cfg: PyMutRouteConfig = captured["config"]
    assert cfg.routing.mode == "slm_only"
    assert cfg.slicing.enabled is False
    assert cfg.eq_filter.stage1_enabled is False
    assert cfg.eq_filter.stage2_enabled is False
    assert cfg.budget.max_cost_usd == pytest.approx(0.42)

    assert "88.50%" in res.stdout
    assert "83.33%" in res.stdout
    assert "$0.0123" in res.stdout


def test_run_errors_on_missing_project_dir(tmp_path: Path) -> None:
    res = runner.invoke(app, ["run", str(tmp_path / "nope"), "--pkg", "demo"])
    assert res.exit_code == 1


def test_report_all_formats_stdout_and_file(tmp_path: Path) -> None:
    run_dir = _write_sample_run_dir(tmp_path / "sample_run")

    # 1. text (stdout + file)
    res_text = runner.invoke(app, ["report", str(run_dir), "--format", "text"])
    assert res_text.exit_code == 0
    assert "92.50%" in res_text.stdout
    assert "90.00%" in res_text.stdout
    assert "add" in res_text.stdout

    text_out = tmp_path / "out" / "report.txt"
    res_text_file = runner.invoke(
        app, ["report", str(run_dir), "--format", "text", "--out", str(text_out)]
    )
    assert res_text_file.exit_code == 0
    assert text_out.is_file()
    assert "92.50%" in text_out.read_text(encoding="utf-8")

    # 2. json
    res_json = runner.invoke(app, ["report", str(run_dir), "--format", "json"])
    assert res_json.exit_code == 0
    parsed = json.loads(res_json.stdout)
    assert parsed["metrics"]["run_id"] == "run_20261128"
    assert len(parsed["per_symbol"]) == 2

    # 3. html (to file)
    html_out = tmp_path / "out" / "report.html"
    res_html = runner.invoke(
        app, ["report", str(run_dir), "--format", "html", "--out", str(html_out)]
    )
    assert res_html.exit_code == 0
    html_text = html_out.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "<style>" in html_text
    assert "PyMutRoute Run Report" in html_text
    # Ensure HTML escaping is applied to symbol names
    assert "divide&lt;edge&gt;" in html_text
    assert "http://" not in html_text and "https://" not in html_text

    # 4. markdown (stdout)
    res_md = runner.invoke(app, ["report", str(run_dir), "--format", "markdown"])
    assert res_md.exit_code == 0
    assert PR_COMMENT_MARKER in res_md.stdout
    assert "## PyMutRoute Test Generation Report" in res_md.stdout
    assert "<details>" in res_md.stdout
    assert "| Mean Line Coverage | 92.50% |" in res_md.stdout


def test_report_handles_missing_csv_and_missing_metrics(tmp_path: Path) -> None:
    run_no_csv = _write_sample_run_dir(tmp_path / "run_no_csv", include_csv=False)
    res_html = runner.invoke(app, ["report", str(run_no_csv), "--format", "html"])
    assert res_html.exit_code == 0
    assert "No per-symbol metrics recorded" in res_html.stdout

    res_missing = runner.invoke(app, ["report", str(tmp_path / "does_not_exist")])
    assert res_missing.exit_code == 1


def test_estimate_cost_on_mini_calc(tmp_path: Path) -> None:
    res = runner.invoke(app, ["estimate-cost", str(MINI_CALC_DIR), "--avg-rounds", "3"])
    assert res.exit_code == 0, res.stdout
    assert "Pure-SLM" in res.stdout
    assert "Cascaded" in res.stdout
    assert "Pure-LLM" in res.stdout
    assert "$" in res.stdout

    # Verify programmatic helper invariants
    cfg = PyMutRouteConfig()
    est = estimate_project_cost(MINI_CALC_DIR, cfg, avg_rounds=3, escalation_rate=0.25)
    assert est.symbol_count > 0
    assert est.module_count > 0
    pure_slm, cascaded, pure_llm = est.scenarios
    assert pure_slm.estimated_cost_usd <= cascaded.estimated_cost_usd <= pure_llm.estimated_cost_usd
    assert pure_llm.estimated_cost_usd > 0.0

    # Budget cap warning when max_cost_usd is tiny
    tiny_cfg = tmp_path / "tiny.yaml"
    tiny_cfg.write_text("budget:\n  max_cost_usd: 0.0001\n", encoding="utf-8")
    res_warn = runner.invoke(
        app, ["estimate-cost", str(MINI_CALC_DIR), "--config", str(tiny_cfg), "--avg-rounds", "4"]
    )
    assert res_warn.exit_code == 0
    assert "Warning:" in res_warn.stdout

    # Missing project directory exits with code 1
    res_bad = runner.invoke(app, ["estimate-cost", str(tmp_path / "missing")])
    assert res_bad.exit_code == 1


def test_github_action_yaml_is_valid() -> None:
    action_path = REPO_ROOT / "action.yml"
    assert action_path.is_file()
    data = yaml.safe_load(action_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["runs"]["using"] == "composite"

    expected_inputs = {
        "project-dir",
        "source-pkg",
        "config",
        "routing-mode",
        "workers",
        "batch-mutants",
        "max-budget-usd",
        "python-version",
        "post-pr-comment",
        "github-token",
    }
    assert expected_inputs.issubset(set(data["inputs"].keys()))
    assert data["inputs"]["source-pkg"]["required"] is True

    expected_outputs = {
        "run-dir",
        "line-coverage",
        "mutation-score",
        "total-cost-usd",
        "report-markdown",
    }
    assert expected_outputs.issubset(set(data["outputs"].keys()))

    steps = data["runs"]["steps"]
    assert isinstance(steps, list) and len(steps) >= 4
    uses_list = [step.get("uses", "") for step in steps]
    assert any(u.startswith("actions/setup-python@") for u in uses_list)
    assert any(u.startswith("actions/github-script@") for u in uses_list)
    assert any(u.startswith("actions/upload-artifact@") for u in uses_list)

    comment_step = next(s for s in steps if s.get("uses", "").startswith("actions/github-script@"))
    assert comment_step["env"]["PMR_RUN_DIR"] == "${{ steps.run-pymutroute.outputs.run-dir }}"
    assert "process.env.PMR_RUN_DIR" in comment_step["with"]["script"]
    assert "${{ steps.run-pymutroute.outputs.run-dir }}" not in comment_step["with"]["script"]


def test_run_v2_cli_options_and_model_client_error_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pymutroute.models.openai_compat import ModelClientError

    captured: dict[str, Any] = {}
    model_path = tmp_path / "router.json"
    model_path.write_text("{}", encoding="utf-8")

    def fake_run_pipeline(
        project_dir: Path,
        source_pkg: str,
        config: PyMutRouteConfig,
        *,
        output_dir: Path,
        **kwargs: Any,
    ) -> PipelineReport:
        _ = kwargs
        captured["config"] = config
        return _make_fake_pipeline_report(project_dir, output_dir)

    cli_app_module = importlib.import_module("pymutroute.cli.app")
    monkeypatch.setattr(cli_app_module, "run_pipeline", fake_run_pipeline)

    res = runner.invoke(
        app,
        [
            "run",
            str(MINI_CALC_DIR),
            "--pkg",
            "mini_calc",
            "--output",
            str(tmp_path / "v2_out"),
            "--mode",
            "predictive",
            "--predictive-model",
            str(model_path),
            "--predictive-threshold",
            "0.75",
            "--workers",
            "2",
            "--batch-mutants",
            "4",
            "--enable-smell-refactor",
        ],
    )
    assert res.exit_code == 0, res.stdout
    cfg: PyMutRouteConfig = captured["config"]
    assert cfg.routing.mode == "predictive"
    assert cfg.routing.predictive_model_path == model_path
    assert cfg.routing.predictive_threshold == pytest.approx(0.75)
    assert cfg.execution.max_workers == 2
    assert cfg.mutation.batch_size == 4
    assert cfg.execution.enable_smell_refactor is True

    def failing_run_pipeline(*args: Any, **kwargs: Any) -> PipelineReport:
        _ = (args, kwargs)
        raise ModelClientError("endpoint unreachable")

    monkeypatch.setattr(cli_app_module, "run_pipeline", failing_run_pipeline)
    res_err = runner.invoke(
        app,
        ["run", str(MINI_CALC_DIR), "--pkg", "mini_calc", "--output", str(tmp_path / "err_out")],
    )
    assert res_err.exit_code == 1
    assert "Pipeline error:" in res_err.stdout


def test_example_github_workflow_yaml_is_valid() -> None:
    wf_path = REPO_ROOT / "examples" / "github" / "pymutroute.yml"
    assert wf_path.is_file()
    raw_text = wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    assert isinstance(data, dict)

    # Note: PyYAML 1.1 parses unquoted `on:` as boolean True
    on_block = data.get("on", data.get(True))
    assert isinstance(on_block, dict)
    assert "pull_request" in on_block
    assert "**/*.py" in on_block["pull_request"]["paths"]
    assert data["permissions"]["pull-requests"] == "write"
    assert "jobs" in data and "pymutroute" in data["jobs"]
    assert "secrets.PMR_LLM_API_KEY" in raw_text
