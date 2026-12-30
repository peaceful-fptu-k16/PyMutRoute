"""Unit tests for Roadmap v3.0 offline tooling and CoverUp runner upgrades."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from experiments.analysis import analyze_ablation_tokens, analyze_tco
from experiments.scripts import audit_c1_token_estimator, run_p4_1, run_p4_2


def test_run_p4_2_coverup_defaults_and_temp_staging() -> None:
    args = run_p4_2.parse_args([])
    assert args.coverup_timeout == 900.0
    assert args.coverup_concurrency == 4
    assert args.coverup_local_python is None

    script = run_p4_2._coverup_container_script()
    assert 'os.environ.get("FIXED_DIR"' in script
    assert 'os.environ.get("OUT_DIR"' in script
    assert 'tmp_log = tmp_path / "coverup.log"' in script
    assert "shutil.copy2(tmp_log, out_log_path)" in script


def test_run_p4_1_coverup_local_cli_flags(tmp_path: Path) -> None:
    py_bin = tmp_path / "python"
    args = run_p4_1.parse_args(
        [
            "--coverup-local-python",
            str(py_bin),
            "--coverup-temperature",
            "0.2",
            "--coverup-timeout",
            "1800",
            "--coverup-concurrency",
            "6",
        ]
    )
    assert args.coverup_local_python == py_bin
    assert args.coverup_temperature == 0.2
    assert args.coverup_timeout == 1800.0
    assert args.coverup_concurrency == 6
    assert args.coverup_min_interval == 0.75


def test_run_p4_1_valid_gen_metrics_and_coverup_error_tracking(tmp_path: Path) -> None:
    ok_cu = tmp_path / "ok_cu.json"
    ok_cu.write_text(json.dumps({"status": "ok", "incomplete": False}), encoding="utf-8")
    assert run_p4_1._is_valid_gen_metrics(ok_cu, "coverup") is True

    bad_status_cu = tmp_path / "bad_status_cu.json"
    bad_status_cu.write_text(
        json.dumps({"status": "timeout", "incomplete": True}), encoding="utf-8"
    )
    assert run_p4_1._is_valid_gen_metrics(bad_status_cu, "coverup") is False

    non_ok_cu = tmp_path / "non_ok_cu.json"
    non_ok_cu.write_text(json.dumps({"status": "error: boom"}), encoding="utf-8")
    assert run_p4_1._is_valid_gen_metrics(non_ok_cu, "coverup") is False

    inc_pmr = tmp_path / "inc_pmr.json"
    inc_pmr.write_text(json.dumps({"incomplete": True}), encoding="utf-8")
    assert run_p4_1._is_valid_gen_metrics(inc_pmr, "v2_wo_c1") is False

    ok_pmr = tmp_path / "ok_pmr.json"
    ok_pmr.write_text(json.dumps({"symbols_processed": 3, "symbols_total": 3}), encoding="utf-8")
    assert run_p4_1._is_valid_gen_metrics(ok_pmr, "v2_wo_c1") is True

    assert run_p4_1._is_valid_gen_metrics(tmp_path / "missing.json", "coverup") is False

    src = Path(run_p4_1.__file__).read_text(encoding="utf-8")
    assert '"api_errors": 0' in src
    assert '"quota_error": ""' in src
    assert "_FATAL_QUOTA_MARKERS" in src
    assert "_RATE_LIMIT_MARKERS" in src
    assert "_cooldown_until" in src
    assert "gen_metrics_incomplete.json" in src


def test_tco_analysis_invariants() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    baselines = analyze_tco.load_v2_baselines(
        repo_root / "results/summary/v2_timing_breakdown.csv",
        repo_root / "results/summary/v2_rq1_summary.csv",
        repo_root / "results/summary/v2_rq1.csv",
    )
    assert abs(baselines["wall_total_s"] - 21984.67) < 0.05
    assert abs((baselines["pure_api_usd"] - baselines["full_api_usd"]) - 0.8703) < 1e-4
    assert baselines["slm_calls"] == 2656.0

    rows = analyze_tco.compute_tco_rows(baselines)
    idx = {
        (str(r["tier2_model"]), str(r["tier1_hosting_mode"]), str(r["tier1_rate_label"])): r
        for r in rows
    }
    assert idx[("deepseek-v4-pro (internal)", "dedicated_l4_wall", "$0.60/hr")]["tco_winner"] == (
        "Pure-LLM"
    )
    assert idx[("deepseek-v4-pro (internal)", "owned_gpu_power_only", "$0/hr + power")][
        "tco_winner"
    ] == ("PyMutRoute")
    assert idx[("gpt-4o", "dedicated_l4_wall", "$0.60/hr")]["tco_winner"] == "PyMutRoute"
    assert idx[("claude-3-5-sonnet", "dedicated_l4_wall", "$0.60/hr")]["tco_winner"] == (
        "PyMutRoute"
    )


def test_audit_c1_token_estimator_on_synthetic_repo(tmp_path: Path) -> None:
    pkg = tmp_path / "demo_pkg"
    pkg.mkdir()
    (pkg / "sample.py").write_text(
        "def compute_total(items: list[int]) -> int:\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            total += item\n"
        "    return total\n",
        encoding="utf-8",
    )
    count_fn, label = audit_c1_token_estimator.build_token_counter(
        "Qwen/Qwen2.5-Coder-7B-Instruct", "lexical-proxy"
    )
    snippets = audit_c1_token_estimator.extract_project_snippets(
        pkg, "demo_pkg", budget=4096, use_callgraph_slicer="stdlib-ast"
    )
    assert len(snippets) == 1
    summary_rows, per_sym_rows = audit_c1_token_estimator.audit_snippets(
        snippets, count_fn, tokenizer_backend=label, budget=4096
    )
    assert len(per_sym_rows) == 1
    assert summary_rows[-1]["scope"] == "overall"
    assert summary_rows[-1]["tokenizer_backend"] == "lexical-proxy:python-tokenize-subword"
    assert int(str(summary_rows[-1]["n_symbols"])) == 1


def test_analyze_ablation_tokens_decomposition(tmp_path: Path) -> None:
    run_dir = tmp_path / "v2_full" / "seed_42" / "slugify"
    run_dir.mkdir(parents=True)
    (run_dir / "gen_metrics.json").write_text(
        json.dumps(
            {
                "slm_calls": 2,
                "llm_calls": 1,
                "eq_filtered": 0,
                "cost_usd": 0.012,
                "elapsed_s": 60.0,
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "llm_calls.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "tier": "slm",
                        "task_id": "eq_filter:m1",
                        "prompt_tokens": 500,
                        "completion_tokens": 50,
                        "cost_usd": 0.0,
                    }
                ),
                json.dumps(
                    {
                        "tier": "llm",
                        "task_id": "phase_a:slugify",
                        "prompt_tokens": 2000,
                        "completion_tokens": 800,
                        "cost_usd": 0.012,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    detail, summary = analyze_ablation_tokens.analyze_roots(
        [tmp_path], projects=("slugify",), methods=("v2_full",), seeds=(42,)
    )
    assert len(detail) == 1
    assert detail[0]["eq_filter_slm_calls"] == 1
    assert detail[0]["llm_prompt_tokens"] == 2000
    assert detail[0]["llm_completion_tokens"] == 800
    assert len(summary) == 1
    assert summary[0]["avg_completion_tok_per_llm"] == 800.0


def test_audit_c2_dual_rater_pending_and_complete(tmp_path: Path) -> None:
    from experiments.scripts import audit_c2_v2

    fields = [
        "mutant_id",
        "project",
        "module",
        "line",
        "original",
        "mutated",
        "context_snippet",
        "label",
        "reason",
        "rater",
    ]
    pred_fields = [
        *fields,
        "predicted_equivalent",
        "stage1_filtered",
        "stage2_filtered",
        "stage2_confidence",
        "slm_counterexample",
        "slm_reason",
    ]

    def _write(path: Path, hdr: list[str], rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=hdr)
            w.writeheader()
            w.writerows(rows)

    r1 = tmp_path / "r1.csv"
    r2_empty = tmp_path / "r2_empty.csv"
    r2_done = tmp_path / "r2_done.csv"
    pred = tmp_path / "pred.csv"
    dis = tmp_path / "dis.csv"

    base_rows = [
        {
            "mutant_id": "m1",
            "project": "p",
            "module": "p.a",
            "line": "1",
            "original": "x = 1",
            "mutated": "x = 2",
            "context_snippet": "x = 1",
        },
        {
            "mutant_id": "m2",
            "project": "p",
            "module": "p.a",
            "line": "2",
            "original": "y = 1",
            "mutated": "y = 2",
            "context_snippet": "y = 1",
        },
        {
            "mutant_id": "m3",
            "project": "p",
            "module": "p.a",
            "line": "3",
            "original": "z = 1",
            "mutated": "z = 2",
            "context_snippet": "z = 1",
        },
    ]
    _write(
        r1,
        fields,
        [
            {**base_rows[0], "label": "killable", "reason": "", "rater": "rater1"},
            {**base_rows[1], "label": "equivalent", "reason": "", "rater": "rater1"},
            {**base_rows[2], "label": "killable", "reason": "", "rater": "rater1"},
        ],
    )
    _write(
        r2_empty,
        fields,
        [{**b, "label": "", "reason": "", "rater": "rater2"} for b in base_rows],
    )
    _write(
        r2_done,
        fields,
        [
            {**base_rows[0], "label": "killable", "reason": "", "rater": "rater2"},
            {**base_rows[1], "label": "equivalent", "reason": "", "rater": "rater2"},
            {**base_rows[2], "label": "equivalent", "reason": "diff", "rater": "rater2"},
        ],
    )
    _write(
        pred,
        pred_fields,
        [
            {
                **b,
                "label": "",
                "reason": "",
                "rater": "",
                "predicted_equivalent": "false",
                "stage1_filtered": "false",
                "stage2_filtered": "false",
                "stage2_confidence": "0.0",
                "slm_counterexample": "x=0" if b["mutant_id"] == "m2" else "",
                "slm_reason": "",
            }
            for b in base_rows
        ],
    )

    assert audit_c2_v2.compute_dual_rater_audit(r1, r2_empty, pred) is None
    res = audit_c2_v2.compute_dual_rater_audit(r1, r2_done, pred, export_disagreements_csv=dis)
    assert res is not None
    rows, meta = res
    assert meta["n_shared"] == 3
    assert meta["n_disagree"] == 1
    assert rows[0]["reference"] == "both_raters_agree_definitive"
    assert rows[0]["tn"] == 1
    assert rows[0]["fn"] == 1
    assert dis.is_file()
