"""Unit tests for Phase 4 experiment configs, statistics, Pareto, tables, and mutant labeling."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import pytest
from experiments.analysis.make_tables import (
    escape_latex,
    generate_tables,
    render_latex_table,
    render_markdown_table,
)
from experiments.analysis.pareto import (
    ParetoPoint,
    compute_pareto_frontier,
    export_pareto_csv,
    export_pareto_json,
    export_pareto_svg,
    load_points_from_csv,
    render_pareto_svg,
)
from experiments.analysis.stats import (
    classification_metrics,
    cohens_kappa,
    mean_std,
    vargha_delaney_a12,
    wilcoxon_signed_rank,
)
from experiments.labels.label_mutants import (
    MutantSample,
    discover_mutants,
    evaluate_labels,
    interactive_label,
    load_labels_csv,
    save_labels_csv,
    stratified_sample_mutants,
)

from pymutroute.config import load_config

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIGS_DIR = REPO_ROOT / "experiments" / "configs"


# ---------------------------------------------------------------------------
# 1. Experiment YAML configurations (6 ablation / baseline configs)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "expected_tag", "slicing", "s1", "s2", "mode"),
    [
        ("full.yaml", "full", True, True, True, "cascaded"),
        ("wo_c1.yaml", "wo_c1", False, True, True, "cascaded"),
        ("wo_c2_s1.yaml", "wo_c2_s1", True, False, True, "cascaded"),
        ("wo_c2_s2.yaml", "wo_c2_s2", True, True, False, "cascaded"),
        ("slm_only.yaml", "slm_only", True, True, True, "slm_only"),
        ("llm_only.yaml", "llm_only", True, True, True, "llm_only"),
    ],
)
def test_experiment_configs_load_valid(
    filename: str,
    expected_tag: str,
    slicing: bool,
    s1: bool,
    s2: bool,
    mode: str,
) -> None:
    cfg_path = CONFIGS_DIR / filename
    assert cfg_path.is_file(), f"Missing config file: {cfg_path}"
    cfg = load_config(cfg_path, env={})
    assert cfg.logging.tag == expected_tag
    assert cfg.slicing.enabled is slicing
    assert cfg.eq_filter.stage1_enabled is s1
    assert cfg.eq_filter.stage2_enabled is s2
    assert cfg.routing.mode == mode


# ---------------------------------------------------------------------------
# 2. Statistical tests (Wilcoxon, Vargha-Delaney A12, P/R/F1, Cohen's kappa)
# ---------------------------------------------------------------------------


def test_mean_std_values() -> None:
    mu, sd = mean_std([10.0, 20.0, 30.0])
    assert math.isclose(mu, 20.0, rel_tol=1e-9)
    assert math.isclose(sd, 10.0, rel_tol=1e-9)
    assert mean_std([5.0]) == (5.0, 0.0)
    with pytest.raises(ValueError, match="empty"):
        mean_std([])


def test_wilcoxon_exact_and_approx() -> None:
    # Untied paired samples (n=8, diffs=[20, 17, 25, 21, 19, 14, 24, 16] -> W=0, p=2/256=0.0078125)
    x = [80.0, 82.0, 86.0, 79.0, 89.0, 76.0, 88.0, 84.0]
    y = [60.0, 65.0, 61.0, 58.0, 70.0, 62.0, 64.0, 68.0]
    res = wilcoxon_signed_rank(x, y)
    assert res.method == "exact"
    assert res.statistic == 0.0
    assert math.isclose(res.p_value, 2.0 / (2**8), abs_tol=1e-7)
    assert res.significant is True
    assert res.n_nonzero == 8

    # Identical samples -> p = 1.0, not significant
    same = wilcoxon_signed_rank(x, x)
    assert same.n_nonzero == 0
    assert same.p_value == 1.0
    assert same.significant is False

    # Tied differences trigger tie-corrected normal approximation
    tied_x = [10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0]
    tied_y = [9.0, 11.0, 13.0, 15.0, 17.0, 19.0, 21.0, 23.0]
    tied_res = wilcoxon_signed_rank(tied_x, tied_y)
    assert tied_res.method == "approx"
    assert tied_res.statistic == 0.0
    assert tied_res.significant is True


def test_vargha_delaney_a12() -> None:
    # Complete dominance -> A12 = 1.0 (large)
    high = vargha_delaney_a12([90.0, 95.0, 99.0], [10.0, 20.0, 30.0])
    assert high.a12 == 1.0
    assert high.magnitude == "large"

    # Equal distributions -> A12 = 0.5 (negligible)
    eq = vargha_delaney_a12([50.0, 60.0], [50.0, 60.0])
    assert eq.a12 == 0.5
    assert eq.magnitude == "negligible"

    # Reverse dominance -> A12 = 0.0 (large)
    low = vargha_delaney_a12([1.0, 2.0], [5.0, 6.0])
    assert low.a12 == 0.0
    assert low.magnitude == "large"


def test_classification_metrics_prf() -> None:
    y_true = ["equivalent", "equivalent", "killable", "killable", "equivalent"]
    y_pred = ["equivalent", "killable", "equivalent", "killable", "equivalent"]
    m = classification_metrics(y_true, y_pred, positive_label="equivalent")
    assert (m.tp, m.fp, m.tn, m.fn) == (2, 1, 1, 1)
    assert math.isclose(m.precision, 2 / 3, abs_tol=1e-5)
    assert math.isclose(m.recall, 2 / 3, abs_tol=1e-5)
    assert math.isclose(m.f1, 2 / 3, abs_tol=1e-5)
    assert math.isclose(m.accuracy, 0.6, abs_tol=1e-5)


def test_cohens_kappa() -> None:
    r1 = ["equivalent", "killable", "equivalent", "killable", "unsure"]
    r2 = ["equivalent", "killable", "equivalent", "killable", "unsure"]
    perfect = cohens_kappa(r1, r2)
    assert perfect.kappa == 1.0
    assert perfect.interpretation == "almost_perfect"

    # Standard textbook example: 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no -> kappa = 0.4
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    res = cohens_kappa(a, b)
    assert math.isclose(res.observed_agreement, 0.70, abs_tol=1e-6)
    assert math.isclose(res.expected_agreement, 0.50, abs_tol=1e-6)
    assert math.isclose(res.kappa, 0.40, abs_tol=1e-6)
    assert res.interpretation == "fair"


# ---------------------------------------------------------------------------
# 3. Pareto frontier & SVG/CSV/JSON export
# ---------------------------------------------------------------------------


def test_pareto_frontier_and_exports(tmp_path: Path) -> None:
    pts = [
        ParetoPoint("slm_only", cost_usd=0.0, mutation_score_pct=58.0),
        ParetoPoint("full", cost_usd=1.78, mutation_score_pct=81.5),
        ParetoPoint("wo_c1", cost_usd=2.49, mutation_score_pct=79.0),  # dominated by full
        ParetoPoint("llm_only", cost_usd=7.12, mutation_score_pct=83.0),
        # dominated by full & llm_only
        ParetoPoint("coverup", cost_usd=7.50, mutation_score_pct=75.0),
    ]
    frontier = compute_pareto_frontier(pts)
    pareto_labels = [p.label for p in frontier if p.is_pareto]
    assert pareto_labels == ["slm_only", "full", "llm_only"]

    csv_out = export_pareto_csv(frontier, tmp_path / "pareto.csv")
    json_out = export_pareto_json(frontier, tmp_path / "pareto.json")
    svg_out = export_pareto_svg(frontier, tmp_path / "pareto.svg")

    assert csv_out.is_file()
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["frontier_labels"] == ["slm_only", "full", "llm_only"]

    svg_text = svg_out.read_text(encoding="utf-8")
    assert svg_text.startswith("<svg ")
    assert "<polyline " in svg_text
    assert "full ($1.78, 81.5%)" in svg_text

    # Round-trip CSV load
    src_csv = tmp_path / "rq2_cost.csv"
    src_csv.write_text(
        "config,cost_usd,mutation_score_pct\nslm_only,0.0,58.0\nfull,1.78,81.5\n",
        encoding="utf-8",
    )
    loaded = load_points_from_csv(src_csv)
    assert len(loaded) == 2
    assert render_pareto_svg(compute_pareto_frontier(loaded)).endswith("</svg>\n")


# ---------------------------------------------------------------------------
# 4. Automatic LaTeX (booktabs) & Markdown table generator
# ---------------------------------------------------------------------------


def test_make_tables_latex_and_markdown(tmp_path: Path) -> None:
    summary_dir = tmp_path / "summary"
    latex_dir = tmp_path / "paper_tables"
    md_dir = tmp_path / "thesis_tables"
    summary_dir.mkdir()

    (summary_dir / "rq1.csv").write_text(
        "Config,Line Cov (%),Mutation Score (%),Cost ($)\n"
        "full_c1_c2_c3,88.4 ± 1.2,81.5 ± 1.5,1.78\n"
        "slm_only,74.0 ± 2.1,58.0 ± 2.4,0.00\n",
        encoding="utf-8",
    )

    generated = generate_tables(summary_dir, latex_dir, md_dir)
    assert "rq1" in generated
    tex_path, md_path = generated["rq1"]

    tex = tex_path.read_text(encoding="utf-8")
    assert r"\toprule" in tex
    assert r"\midrule" in tex
    assert r"\bottomrule" in tex
    assert r"full\_c1\_c2\_c3" in tex
    assert r"Cost (\$)" in tex
    assert r"\label{tab:rq1-effectiveness}" in tex

    md = md_path.read_text(encoding="utf-8")
    assert "| Config | Line Cov (%) | Mutation Score (%) | Cost ($) |" in md
    assert "| --- | ---: | ---: | ---: |" in md
    assert "full_c1_c2_c3" in md

    assert escape_latex("a_b%c$d") == r"a\_b\%c\$d"
    assert r"\toprule" in render_latex_table(["A"], [["1"]], caption="Test", label="tab:t")
    assert "### Test" in render_markdown_table(["A"], [["1"]], title="Test")


# ---------------------------------------------------------------------------
# 5. Stratified mutant sampling, interactive labeling & evaluation (P4.5)
# ---------------------------------------------------------------------------


def test_label_mutants_sampling_interactive_and_eval(tmp_path: Path) -> None:
    # Build synthetic surviving mutants across 2 projects in results/
    res_dir = tmp_path / "results"
    for proj in ("blackjack", "fuzzywuzzy"):
        pdir = res_dir / proj
        pdir.mkdir(parents=True)
        lines = []
        for idx in range(20):
            pred_eq = idx % 2 == 0
            lines.append(
                json.dumps(
                    {
                        "mutant_id": f"{proj}_{idx}",
                        "project": proj,
                        "module": f"{proj}/core.py",
                        "line": idx + 10,
                        "original": "x + 1",
                        "mutated": "x - 1",
                        "stage1_filtered": pred_eq and idx % 4 == 0,
                        "stage2_filtered": pred_eq and idx % 4 != 0,
                        "stage2_confidence": 0.85 if pred_eq else 0.15,
                        "predicted_equivalent": pred_eq,
                        "status": "survived",
                    }
                )
            )
        (pdir / "surviving_mutants.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    discovered = discover_mutants(res_dir)
    assert len(discovered) == 40

    sampled = stratified_sample_mutants(discovered, sample_size=12, seed=42)
    assert len(sampled) == 12
    # Both projects must be represented equally (6 each)
    proj_counts = {
        p: sum(1 for s in sampled if s.project == p) for p in ("blackjack", "fuzzywuzzy")
    }
    assert proj_counts == {"blackjack": 6, "fuzzywuzzy": 6}

    # Test resumable interactive labeling on a 3-item CSV
    r1_csv = tmp_path / "rater1.csv"
    mini = [
        MutantSample("m1", "blackjack", "a.py", 1, "x+1", "x-1", predicted_equivalent=True),
        MutantSample("m2", "blackjack", "a.py", 2, "x>0", "x>=0", predicted_equivalent=False),
        MutantSample("m3", "fuzzywuzzy", "b.py", 3, "a==b", "a!=b", predicted_equivalent=True),
    ]
    save_labels_csv(mini, r1_csv)

    # First session labels m1 then quits
    answers_1 = iter(["e", "dead branch", "q"])
    count1 = interactive_label(
        r1_csv,
        rater="alice",
        input_fn=lambda _prompt: next(answers_1),
        output_fn=lambda _msg: None,
    )
    assert count1 == 1

    # Second session resumes from m2 and finishes m2 + m3
    answers_2 = iter(["k", "boundary differs", "k", "negates condition"])
    count2 = interactive_label(
        r1_csv,
        rater="alice",
        input_fn=lambda _prompt: next(answers_2),
        output_fn=lambda _msg: None,
    )
    assert count2 == 2

    loaded = load_labels_csv(r1_csv)
    assert [s.label for s in loaded] == ["equivalent", "killable", "killable"]

    # Create second rater CSV to test Cohen's kappa + PRF CSV export
    r2_csv = tmp_path / "rater2.csv"
    r2_samples = [
        MutantSample(
            "m1",
            "blackjack",
            "a.py",
            1,
            "x+1",
            "x-1",
            predicted_equivalent=True,
            label="equivalent",
        ),
        MutantSample(
            "m2",
            "blackjack",
            "a.py",
            2,
            "x>0",
            "x>=0",
            predicted_equivalent=False,
            label="killable",
        ),
        MutantSample(
            "m3",
            "fuzzywuzzy",
            "b.py",
            3,
            "a==b",
            "a!=b",
            predicted_equivalent=True,
            label="killable",
        ),
    ]
    save_labels_csv(r2_samples, r2_csv)

    out_prf = tmp_path / "c2_filter_prf.csv"
    ev = evaluate_labels(r1_csv, secondary_csv=r2_csv, out_csv=out_prf)
    assert ev.n_evaluated == 3
    assert (ev.c2_metrics.tp, ev.c2_metrics.fp, ev.c2_metrics.tn, ev.c2_metrics.fn) == (1, 1, 1, 0)
    assert math.isclose(ev.c2_metrics.precision, 0.5, abs_tol=1e-6)
    assert math.isclose(ev.c2_metrics.recall, 1.0, abs_tol=1e-6)
    assert ev.kappa is not None
    assert ev.kappa.kappa == 1.0

    with out_prf.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["cohens_kappa"] == "1.0000"


def test_p4_4_spec_builders_dry_run_and_svg_heatmap(tmp_path: Path) -> None:
    from experiments.scripts.run_p4_4 import (
        build_ablation_specs,
        build_sensitivity_specs,
        render_sensitivity_heatmap_svg,
    )
    from experiments.scripts.run_p4_4 import (
        main as p44_main,
    )

    ab_specs = build_ablation_specs(
        projects=["slugify", "blackjack"],
        variants=["wo_c1", "wo_c2_s1", "wo_c2_s2"],
        seeds=[42],
        output_root=tmp_path,
    )
    assert len(ab_specs) == 6
    sens_specs = build_sensitivity_specs(
        projects=["slugify"],
        k_values=[1, 2, 3],
        m_values=[1, 2],
        t_values=[3, 5, 8],
        seeds=[42],
        output_root=tmp_path,
    )
    assert len(sens_specs) == 18

    svg = render_sensitivity_heatmap_svg(
        [
            {"k": 1, "m": 1, "T": 3, "mut_score_all_pct": 72.5, "cost_usd": 0.04},
            {"k": 2, "m": 1, "T": 5, "mut_score_all_pct": 85.0, "cost_usd": 0.05},
        ],
        tmp_path / "heatmap.svg",
    )
    svg_text = svg.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "72.5%" in svg_text
    assert "85.0%" in svg_text

    assert p44_main(["--mode", "all", "--dry-run", "--output-root", str(tmp_path)]) == 0


def test_p4_3_multiseed_and_family_aggregation(tmp_path: Path) -> None:
    from experiments.analysis.run_p4_3 import run_analysis

    summary_dir = tmp_path / "summary"
    summary_dir.mkdir(parents=True, exist_ok=True)
    rq1_csv = summary_dir / "rq1.csv"
    with rq1_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "project",
                "method",
                "seed",
                "symbols_total",
                "symbols_passed",
                "pass_rate_pct",
                "line_cov_pct",
                "branch_cov_pct",
                "mut_score_all_pct",
                "mut_score_cov_pct",
                "eq_filtered",
                "slm_calls",
                "llm_calls",
                "escalations",
                "cost_usd",
                "elapsed_s",
            ]
        )
        for seed in (42, 1337):
            for proj, fam_offset in (("stock", 0.0), ("stock2", 2.0), ("slugify", 5.0)):
                for meth, ms, cost in (
                    ("pynguin", 10.0, 0.0),
                    ("slm_only", 12.0, 0.0),
                    ("coverup", 60.0, 0.05),
                    ("full", 80.0 + fam_offset, 0.03),
                    ("llm_only", 82.0 + fam_offset, 0.06),
                ):
                    writer.writerow(
                        [
                            proj,
                            meth,
                            seed,
                            10,
                            9,
                            99.0,
                            90.0,
                            85.0,
                            ms,
                            ms + 3.0,
                            2,
                            10,
                            3,
                            2,
                            cost,
                            20.0,
                        ]
                    )

    res = run_analysis(
        summary_dir=summary_dir,
        rq1_csv=rq1_csv,
        paper_tables=tmp_path / "paper_tables",
        paper_figures=tmp_path / "paper_figures",
        thesis_tables=tmp_path / "thesis_tables",
        locks_path=REPO_ROOT / "experiments" / "benchmarks.lock",
    )
    assert res["projects"] == 3
    # stock + stock2 collapse into 1 family + slugify singleton = 2 family units
    assert res["families"] == 2
    assert res["seeds"] == [42, 1337]
    assert (summary_dir / "rq1_summary.csv").is_file()
    stats_csv = summary_dir / "rq1_rq2_stats.csv"
    assert stats_csv.is_file()
    with stats_csv.open("r", encoding="utf-8", newline="") as handle:
        stat_rows = list(csv.DictReader(handle))
    assert stat_rows
    for srow in stat_rows:
        assert "p_adj" in srow and "significant_adj_005" in srow
        p_raw = float(srow["p_value"])
        p_adj = float(srow["p_adj"])
        assert 0.0 <= p_adj <= 1.0
        assert p_adj >= p_raw - 1e-4
    tex_text = (tmp_path / "paper_tables" / "rq1_rq2_stats.tex").read_text(encoding="utf-8")
    assert r"p\_adj" in tex_text
    assert (tmp_path / "paper_figures" / "pareto.svg").is_file()


def test_discover_mutants_from_llm_calls_jsonl(tmp_path: Path) -> None:
    """discover_mutants should parse eq_filter:* entries from llm_calls.jsonl logs."""
    proj_dir = tmp_path / "seed_42" / "slugify"
    proj_dir.mkdir(parents=True)
    records = [
        {
            "task_id": "gen:slugify.x",
            "messages": [{"role": "user", "content": "ignore me"}],
            "response": "def test_x(): pass",
        },
        {
            "task_id": "eq_filter:slugify.slugify.m1",
            "messages": [
                {"role": "system", "content": "sys"},
                {
                    "role": "user",
                    "content": (
                        "File: /tmp/pmr_p41_full_slugify_abc/slugify/slugify.py\n"
                        "Line: 10\n"
                        "Original line: x = a + 0\n"
                        "Mutated line:  x = a - 0\n"
                        "Operator: binop\n"
                    ),
                },
            ],
            "response": (
                '```json\n{"equivalent": true, "confidence": 0.9, "reason": "add zero"}\n```'
            ),
        },
        {
            "task_id": "eq_filter:slugify.slugify.m2",
            "messages": [
                {"role": "system", "content": "sys"},
                {
                    "role": "user",
                    "content": (
                        "File: /tmp/pmr_p41_full_slugify_abc/slugify/slugify.py\n"
                        "Line: 20\n"
                        "Original line: if len(s) < n:\n"
                        "Mutated line:  if len(s) <= n:\n"
                    ),
                },
            ],
            "response": '{"equivalent": false, "confidence": 0.95, "reason": "boundary differs"}',
        },
    ]
    (proj_dir / "llm_calls.jsonl").write_text(
        "\n".join(json.dumps(r) for r in records) + "\n",
        encoding="utf-8",
    )

    samples = discover_mutants(tmp_path)
    assert len(samples) == 2
    by_id = {s.mutant_id: s for s in samples}
    assert by_id["slugify.slugify.m1"].module == "slugify/slugify.py"
    assert by_id["slugify.slugify.m1"].stage2_filtered is True
    assert by_id["slugify.slugify.m1"].predicted_equivalent is True
    assert by_id["slugify.slugify.m2"].stage2_filtered is False
    assert by_id["slugify.slugify.m2"].predicted_equivalent is False


def test_load_labels_csv_handles_utf8_bom(tmp_path: Path) -> None:
    """load_labels_csv should strip UTF-8 BOM from Excel-saved label CSVs."""
    from experiments.labels.label_mutants import CSV_FIELDNAMES, load_labels_csv

    csv_path = tmp_path / "bom.csv"
    header = ",".join(CSV_FIELDNAMES)
    row = "m_bom_1,proj,mod.py,1,x=1,x=2,false,false,0.9,false,killable,reason,rater2"
    csv_path.write_bytes(b"\xef\xbb\xbf" + f"{header}\n{row}\n".encode())

    loaded = load_labels_csv(csv_path)
    assert len(loaded) == 1
    assert loaded[0].mutant_id == "m_bom_1"
    assert loaded[0].label == "killable"


def test_load_project_locs_from_benchmarks_lock() -> None:
    """load_project_locs parses all 20 pinned ProjectTest repositories and LOC totals."""
    from experiments.analysis.run_p4_3 import load_project_locs

    locs = load_project_locs(REPO_ROOT / "experiments" / "benchmarks.lock")
    assert len(locs) == 20
    assert locs["blackjack"] == 401
    assert locs["nolimitholdem"] == 1562
    assert sum(locs.values()) == 13092


def test_holm_bonferroni_monotonicity_ties_and_validation() -> None:
    from experiments.analysis.stats import holm_bonferroni

    assert holm_bonferroni([]) == []

    # n=7 exact Wilcoxon floor with m=4 comparisons: 0.015625 * 4 = 0.0625 (> 0.05)
    raw = [0.015625, 0.046875, 0.21875, 0.375]
    assert holm_bonferroni(raw) == [0.0625, 0.140625, 0.4375, 0.4375]

    # Ties preserve equal ordering and monotonicity + clamping at 1.0
    tied = [0.02, 0.40, 0.02, 0.90]
    adj_tied = holm_bonferroni(tied)
    assert adj_tied == [0.08, 0.8, 0.08, 0.9]

    clamped = [0.5, 0.6, 0.7]
    assert holm_bonferroni(clamped) == [1.0, 1.0, 1.0]

    with pytest.raises(ValueError, match="finite"):
        holm_bonferroni([0.1, float("nan")])
    with pytest.raises(ValueError, match=r"\[0.0, 1.0\]"):
        holm_bonferroni([-0.01])
    with pytest.raises(ValueError, match=r"\[0.0, 1.0\]"):
        holm_bonferroni([1.2])


@pytest.mark.parametrize(
    ("filename", "tag", "mode", "persistent", "batch_size", "max_workers", "enable_cache"),
    [
        ("v2_full.yaml", "v2_full", "cascaded", True, 3, 2, True),
        (
            "v2_ablation_no_persistent.yaml",
            "v2_ablation_no_persistent",
            "cascaded",
            False,
            3,
            2,
            True,
        ),
        ("v2_ablation_no_batch.yaml", "v2_ablation_no_batch", "cascaded", True, 1, 2, True),
        (
            "v2_ablation_no_early_stop.yaml",
            "v2_ablation_no_early_stop",
            "cascaded",
            True,
            3,
            2,
            True,
        ),
        ("v2_ablation_no_parallel.yaml", "v2_ablation_no_parallel", "cascaded", True, 3, 1, False),
        ("v2_predictive_trizone.yaml", "v2_predictive_trizone", "predictive", True, 3, 2, True),
    ],
)
def test_v2_ablation_configs_load_valid(
    filename: str,
    tag: str,
    mode: str,
    persistent: bool,
    batch_size: int,
    max_workers: int,
    enable_cache: bool,
) -> None:
    cfg = load_config(CONFIGS_DIR / filename, env={})
    assert cfg.logging.tag == tag
    assert cfg.routing.mode == mode
    assert cfg.mutation.persistent_session is persistent
    assert cfg.mutation.incremental is persistent
    assert cfg.mutation.batch_size == batch_size
    assert cfg.execution.max_workers == max_workers
    assert cfg.execution.enable_cache is enable_cache
    assert cfg.models.slm.timeout_s == pytest.approx(120.0)
    assert cfg.budget.max_mutants_per_symbol == 5
    assert cfg.eq_filter.confidence_threshold == pytest.approx(0.85)
    assert cfg.eq_filter.veto_guards_enabled is True
    if filename == "v2_ablation_no_early_stop.yaml":
        assert cfg.budget.early_stop_cov_patience == 99
        assert cfg.budget.early_stop_target_ms_pct == pytest.approx(100.0)
    if filename == "v2_predictive_trizone.yaml":
        assert cfg.routing.predictive_low_threshold == pytest.approx(0.85)
        assert cfg.routing.predictive_threshold == pytest.approx(0.92)
        assert cfg.routing.predictive_cost_weight == pytest.approx(5000.0)


def test_run_v2_analysis_generates_csvs_and_valid_svgs(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    from experiments.analysis.run_v2_analysis import run_all

    header = (
        "project,method,seed,symbols_total,symbols_passed,pass_rate_pct,"
        "line_cov_pct,branch_cov_pct,mut_score_all_pct,mut_score_cov_pct,"
        "eq_filtered,slm_calls,llm_calls,escalations,cost_usd,elapsed_s\n"
    )
    v2_main = tmp_path / "v2_main.csv"
    v2_main.write_text(
        header
        + "slugify,v2_full,42,3,3,100.0,93.0,87.0,81.0,88.0,0,10,11,4,0.015,200.0\n"
        + "blackjack,v2_full,42,6,6,100.0,98.0,95.0,89.0,90.0,0,21,10,6,0.012,180.0\n"
        + "slugify,pure_llm,42,3,3,100.0,94.0,88.0,86.0,91.0,0,0,12,0,0.016,170.0\n"
        + "blackjack,pure_llm,42,6,6,100.0,99.0,96.0,94.0,95.0,0,0,14,0,0.020,180.0\n",
        encoding="utf-8",
    )
    v1_rq1 = tmp_path / "rq1.csv"
    v1_rq1.write_text(
        header
        + "slugify,full,42,3,3,100.0,91.0,85.0,77.0,83.0,0,30,14,8,0.020,840.0\n"
        + "blackjack,full,42,6,6,100.0,99.0,96.0,91.0,92.0,0,50,19,12,0.038,1300.0\n"
        + "slugify,coverup,42,0,0,100.0,100.0,100.0,87.0,91.0,0,0,30,0,0.018,220.0\n"
        + "blackjack,coverup,42,0,0,100.0,81.0,64.0,73.0,96.0,0,0,47,0,0.023,214.0\n",
        encoding="utf-8",
    )
    ab_csv = tmp_path / "ablation.csv"
    ab_csv.write_text(
        header
        + "slugify,v2_full,42,3,3,100.0,93.0,87.0,81.0,88.0,0,10,11,4,0.015,200.0\n"
        + "blackjack,v2_full,42,6,6,100.0,98.0,95.0,89.0,90.0,0,21,10,6,0.012,180.0\n"
        + "slugify,pure_llm,42,3,3,100.0,94.0,88.0,86.0,91.0,0,0,12,0,0.016,170.0\n"
        + "blackjack,pure_llm,42,6,6,100.0,99.0,96.0,94.0,95.0,0,0,14,0,0.020,180.0\n"
        + "slugify,v2_predictive_trizone,42,3,2,100.0,54.0,37.0,16.7,78.0,0,3,7,3,0.011,117.0\n"
        + "blackjack,v2_predictive_trizone,42,6,6,100.0,99.0,96.0,92.7,93.0,0,10,12,6,0.024,324.0\n"
        + "blackjack,v2_ablation_no_parallel,42,6,6,100.0,96.0,88.0,85.3,88.7,"
        "0,20,11,6,0.010,600.0\n",
        encoding="utf-8",
    )
    timing_csv = tmp_path / "timing.csv"
    timing_csv.write_text(
        "scope,method,project,n_runs,slice_s,phase_a_slm_s,phase_a_llm_s,phase_a_pytest_s,"
        "mutmut_init_s,mutmut_exec_s,mutmut_show_s,c2_filter_s,phase_b_slm_s,phase_b_llm_s,"
        "phase_b_pytest_s,wall_total_s,cpu_sum_elapsed_s,parallel_speedup\n"
        "overall_mean,v2_full,ALL,2,0.02,500.0,400.0,120.0,140.0,70.0,10.0,30.0,3.0,150.0,15.0,"
        "350.0,1438.0,4.11\n"
        "overall_mean,pure_llm,ALL,2,0.02,0.0,680.0,65.0,140.0,40.0,5.0,0.0,0.0,125.0,8.0,"
        "300.0,1063.0,3.54\n",
        encoding="utf-8",
    )

    out = run_all(
        v2_main_csv=v2_main,
        v1_rq1_csv=v1_rq1,
        ablation_csv=ab_csv,
        timing_csv=timing_csv,
        summary_dir=tmp_path / "summary",
        figures_dir=tmp_path / "figures",
    )
    assert out["v2_rq1_summary"].is_file()
    assert out["v2_rq1_stats"].is_file()
    assert out["v2_ablation_summary"].is_file()
    for fig_key in ("fig_pareto", "fig_ablation", "fig_timing"):
        ET.parse(out[fig_key])


def test_label_mutants_include_context_schema_and_cli(tmp_path: Path) -> None:
    import json

    from experiments.labels.label_mutants import (
        CONTEXT_CSV_FIELDNAMES,
        CSV_FIELDNAMES,
        load_labels_csv,
    )
    from experiments.labels.label_mutants import (
        main as label_main,
    )

    run_dir = tmp_path / "seed_42" / "demo"
    run_dir.mkdir(parents=True)
    rec = {
        "task_id": "eq_filter:demo.mod.x_fn__mutmut_1",
        "messages": [
            {
                "role": "user",
                "content": (
                    "File: /tmp/pmr_v2_demo_123/demo/mod.py\n"
                    "Line: 10\n"
                    "Original line: return x + 1\n"
                    "Mutated line:  return x - 1\n"
                    "Diff:\n-    return x + 1\n+    return x - 1\n"
                    "Context (fn):\n```python\ndef fn(x):\n    return x + 1\n```\n"
                    "Step 1: Try to find a counterexample."
                ),
            }
        ],
        "response": json.dumps(
            {
                "counterexample": "fn(1) -> 2 vs 0",
                "equivalent": False,
                "confidence": 0.95,
                "reason": "Arithmetic sign change alters return value.",
            }
        ),
    }
    (run_dir / "llm_calls.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")

    out_plain = tmp_path / "plain.csv"
    assert label_main(["sample", "--results-dir", str(tmp_path), "--out", str(out_plain)]) == 0
    with out_plain.open("r", encoding="utf-8", newline="") as handle:
        plain_header = handle.readline().strip().split(",")
    assert plain_header == list(CSV_FIELDNAMES)

    out_ctx = tmp_path / "ctx.csv"
    assert (
        label_main(
            [
                "sample",
                "--results-dir",
                str(tmp_path),
                "--out",
                str(out_ctx),
                "--size",
                "10",
                "--confidence-threshold",
                "0.85",
                "--include-context",
            ]
        )
        == 0
    )
    with out_ctx.open("r", encoding="utf-8", newline="") as handle:
        ctx_header = handle.readline().strip().split(",")
    assert ctx_header == list(CONTEXT_CSV_FIELDNAMES)

    loaded = load_labels_csv(out_ctx)
    assert len(loaded) == 1
    assert loaded[0].module == "demo/mod.py"
    assert "Diff:" in loaded[0].context_snippet
    assert "Context (fn):" in loaded[0].context_snippet
    assert loaded[0].slm_counterexample == "fn(1) -> 2 vs 0"
    assert loaded[0].slm_reason == "Arithmetic sign change alters return value."
    assert loaded[0].predicted_equivalent is False


def test_audit_c2_v2_counterfactual_and_live(tmp_path: Path) -> None:
    import csv
    import json

    from experiments.labels.label_mutants import CSV_FIELDNAMES
    from experiments.scripts.audit_c2_v2 import (
        compute_counterfactual_audit,
        compute_live_audit,
        write_audit_csv,
    )

    def _write_rater_csv(path: Path, labels: list[str], rater: str) -> None:
        rows = [
            (
                "m1",
                "pkg",
                "pkg/a.py",
                "10",
                'raise ValueError("Bad")',
                'raise ValueError("bad")',
                "false",
                "true",
                "0.95",
                "true",
            ),
            (
                "m2",
                "pkg",
                "pkg/a.py",
                "20",
                "if x < 5:",
                "if x <= 5:",
                "false",
                "true",
                "0.90",
                "true",
            ),
            (
                "m3",
                "pkg",
                "pkg/a.py",
                "30",
                "return x + 1",
                "return x - 1",
                "false",
                "false",
                "0.95",
                "false",
            ),
        ]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(CSV_FIELDNAMES))
            writer.writeheader()
            for tup, lbl in zip(rows, labels, strict=True):
                writer.writerow(
                    {
                        "mutant_id": tup[0],
                        "project": tup[1],
                        "module": tup[2],
                        "line": tup[3],
                        "original": tup[4],
                        "mutated": tup[5],
                        "stage1_filtered": tup[6],
                        "stage2_filtered": tup[7],
                        "stage2_confidence": tup[8],
                        "predicted_equivalent": tup[9],
                        "label": lbl,
                        "reason": "test",
                        "rater": rater,
                    }
                )

    r1_csv = tmp_path / "r1.csv"
    r2_csv = tmp_path / "r2.csv"
    _write_rater_csv(r1_csv, ["killable", "equivalent", "killable"], "r1")
    _write_rater_csv(r2_csv, ["killable", "equivalent", "killable"], "r2")

    cf_rows, veto_counts, vetoed_true_eq = compute_counterfactual_audit(r1_csv, r2_csv)
    assert vetoed_true_eq == 0
    assert veto_counts["veto_raise_exception_observable"] == 1
    by_key = {(r["config"], r["reference"]): r for r in cf_rows}
    assert by_key[("v1_baseline_conf_0.70", "rater1_full_ctx")]["fp"] == 1
    assert by_key[("v2_hard_veto_line_conf_0.85", "rater1_full_ctx")]["fp"] == 0
    assert by_key[("v2_hard_veto_line_conf_0.85", "rater1_full_ctx")]["precision_pct"] == "100.00"

    v2_run = tmp_path / "v2_full" / "seed_42" / "demo"
    v2_run.mkdir(parents=True)
    (v2_run / "per_symbol.csv").write_text(
        "symbol,module,file_path,passed,line_coverage_pct,branch_coverage_pct,"
        "total_mutants,killed_mutants,filtered_equivalent_mutants,surviving_mutants\n"
        "fn,demo,demo/a.py,True,100.0,100.0,10,8,1,1\n",
        encoding="utf-8",
    )
    (v2_run / "llm_calls.jsonl").write_text(
        json.dumps(
            {
                "task_id": "eq_filter:m_live_1",
                "response": json.dumps(
                    {"counterexample": "fn(0)", "equivalent": False, "confidence": 0.9}
                ),
            }
        )
        + "\n",
        encoding="utf-8",
    )

    live = compute_live_audit(tmp_path / "v2_full")
    assert live.n_runs == 1
    assert live.total_mutants == 10
    assert live.stage1_filtered == 1
    assert live.stage2_calls == 1
    assert live.stage2_counterexample_rejected == 1
    assert live.stage2_positive_any_conf == 0

    out_csv = write_audit_csv(tmp_path / "audit.csv", cf_rows, live)
    assert out_csv.is_file()


def test_build_v2_rq1_summary_symmetric_19_repos(tmp_path: Path) -> None:
    from experiments.analysis.run_v2_analysis import build_v2_rq1_summary

    def _row(project: str, method: str, line: float, ms_all: float, cost: float) -> dict[str, str]:
        return {
            "project": project,
            "method": method,
            "seed": "42",
            "symbols_total": "10",
            "symbols_passed": "10" if line > 0 else "0",
            "pass_rate_pct": "100.0" if line > 0 else "0.0",
            "line_cov_pct": str(line),
            "branch_cov_pct": str(line),
            "mut_score_all_pct": str(ms_all),
            "mut_score_cov_pct": str(ms_all),
            "eq_filtered": "0",
            "slm_calls": "5",
            "llm_calls": "5",
            "escalations": "2",
            "cost_usd": str(cost),
            "elapsed_s": "300.0",
        }

    v2_rows = [
        _row("doudizhu", "v2_full", 0.0, 0.0, 0.05),
        _row("blackjack", "v2_full", 90.0, 80.0, 0.10),
        _row("doudizhu", "pure_llm", 0.0, 0.0, 0.08),
        _row("blackjack", "pure_llm", 96.0, 90.0, 0.16),
    ]
    rows = build_v2_rq1_summary(v2_rows, [], tmp_path / "v2_rq1_summary.csv")
    by_method = {str(r["method"]): r for r in rows}

    assert by_method["v2_full"]["n_runs"] == 2
    assert by_method["v2_full_excl_doudizhu_0"]["n_runs"] == 1
    assert by_method["v2_full_excl_doudizhu_19"]["n_runs"] == 1
    assert by_method["v2_full_excl_doudizhu_19"]["ms_all_mean_pct"] == 80.0
    assert by_method["v2_full_excl_doudizhu_19"]["total_cost_usd"] == 0.1
    assert by_method["v2_pure_llm_excl_doudizhu_19"]["n_runs"] == 1
    assert by_method["v2_pure_llm_excl_doudizhu_19"]["ms_all_mean_pct"] == 90.0
    assert by_method["v2_pure_llm_excl_doudizhu_19"]["total_cost_usd"] == 0.16


def test_label_mutants_blind_export_preserve_and_evaluate(tmp_path: Path) -> None:
    from experiments.labels.label_mutants import (
        BLIND_CSV_FIELDNAMES,
        MutantSample,
        evaluate_labels,
        export_blind_csv,
        interactive_label,
        save_labels_csv,
    )
    from experiments.labels.label_mutants import (
        main as label_main,
    )

    samples = [
        MutantSample(
            mutant_id="m1",
            project="demo",
            module="demo/a.py",
            line=10,
            original="return x + 1",
            mutated="return x - 1",
            stage2_filtered=False,
            stage2_confidence=0.95,
            predicted_equivalent=False,
            label="killable",
            reason="should be cleared",
            rater="old",
            context_snippet="Diff:\n- return x + 1\n+ return x - 1",
            slm_counterexample="f(1)",
            slm_reason="secret rationale",
        ),
        MutantSample(
            mutant_id="m2",
            project="demo",
            module="demo/a.py",
            line=20,
            original="x = a or b",
            mutated="x = b or a",
            stage2_filtered=True,
            stage2_confidence=0.92,
            predicted_equivalent=True,
            context_snippet="Diff:\n- x = a or b\n+ x = b or a",
            slm_reason="secret rationale 2",
        ),
    ]
    pred_csv = tmp_path / "preds.csv"
    save_labels_csv(samples, pred_csv, include_context=True)

    blind1 = tmp_path / "blind1.csv"
    blind2 = tmp_path / "blind2.csv"
    assert label_main(["export-blind", "--src", str(pred_csv), "--out", str(blind1)]) == 0
    assert export_blind_csv(pred_csv, blind2) == 2

    raw1 = blind1.read_text(encoding="utf-8")
    assert raw1.splitlines()[0].split(",") == list(BLIND_CSV_FIELDNAMES)
    assert "predicted_equivalent" not in raw1
    assert "secret rationale" not in raw1
    assert "should be cleared" not in raw1

    answers1 = iter(["k", "differs at 1", "e", "equivalent"])
    assert (
        interactive_label(
            blind1,
            rater="rater1",
            input_fn=lambda _prompt: next(answers1),
            output_fn=lambda _msg: None,
        )
        == 2
    )
    assert blind1.read_text(encoding="utf-8").splitlines()[0].split(",") == list(
        BLIND_CSV_FIELDNAMES
    )
    assert "predicted_equivalent" not in blind1.read_text(encoding="utf-8")

    answers2 = iter(["k", "differs at 1", "e", "equivalent"])
    assert (
        interactive_label(
            blind2,
            rater="rater2",
            input_fn=lambda _prompt: next(answers2),
            output_fn=lambda _msg: None,
        )
        == 2
    )

    out_eval = tmp_path / "eval.csv"
    ev = evaluate_labels(
        blind1,
        secondary_csv=blind2,
        predictions_csv=pred_csv,
        out_csv=out_eval,
    )
    assert ev.n_evaluated == 2
    assert ev.c2_metrics.tp == 1
    assert ev.c2_metrics.tn == 1
    assert ev.c2_metrics.precision == 1.0
    assert ev.kappa is not None
    assert ev.kappa.kappa == 1.0
    assert out_eval.is_file()


def test_label_mutants_load_and_evaluate_xlsx(tmp_path: Path) -> None:
    import zipfile

    from experiments.labels.label_mutants import (
        BLIND_CSV_FIELDNAMES,
        MutantSample,
        evaluate_labels,
        load_labels_csv,
        save_labels_csv,
    )
    from experiments.labels.label_mutants import (
        main as label_main,
    )

    def _write_minimal_xlsx(path: Path, labels: tuple[str, str], rater: str) -> None:
        shared = [
            "STT",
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
            "m1",
            "demo",
            "demo/a.py",
            "return x + 1",
            "return x - 1",
            "Diff:\n- return x + 1\n+ return x - 1",
            labels[0],
            "m2",
            "x = a or b",
            "x = b or a",
            "Diff:\n- x = a or b\n+ x = b or a",
            labels[1],
            rater,
        ]

        def _esc(val: str) -> str:
            return val.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        si_xml = "".join(f'<si><t xml:space="preserve">{_esc(s)}</t></si>' for s in shared)
        shared_strings = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"{si_xml}</sst>"
        )
        # Put a decoy first sheet (sheet1) and Mutants on sheet2 to verify sheet name resolution.
        workbook = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
            ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            "<sheets>"
            '<sheet name="Huong_dan" sheetId="1" r:id="rId1"/>'
            '<sheet name="Mutants" sheetId="2" r:id="rId2"/>'
            "</sheets></workbook>"
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/>'
            "</Relationships>"
        )
        decoy_sheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData/></worksheet>"
        )
        # Row 2 omits J2 (reason) to exercise sparse cell decoding without shifting column K.
        mutants_sheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1">'
            '<c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
            '<c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c>'
            '<c r="E1" t="s"><v>4</v></c><c r="F1" t="s"><v>5</v></c>'
            '<c r="G1" t="s"><v>6</v></c><c r="H1" t="s"><v>7</v></c>'
            '<c r="I1" t="s"><v>8</v></c><c r="J1" t="s"><v>9</v></c>'
            '<c r="K1" t="s"><v>10</v></c>'
            "</row>"
            '<row r="2">'
            '<c r="A2"><v>1</v></c><c r="B2" t="s"><v>11</v></c>'
            '<c r="C2" t="s"><v>12</v></c><c r="D2" t="s"><v>13</v></c>'
            '<c r="E2"><v>10</v></c><c r="F2" t="s"><v>14</v></c>'
            '<c r="G2" t="s"><v>15</v></c><c r="H2" t="s"><v>16</v></c>'
            '<c r="I2" t="s"><v>17</v></c><c r="K2" t="s"><v>23</v></c>'
            "</row>"
            '<row r="3">'
            '<c r="A3"><v>2</v></c><c r="B3" t="s"><v>18</v></c>'
            '<c r="C3" t="s"><v>12</v></c><c r="D3" t="s"><v>13</v></c>'
            '<c r="E3"><v>20</v></c><c r="F3" t="s"><v>19</v></c>'
            '<c r="G3" t="s"><v>20</v></c><c r="H3" t="s"><v>21</v></c>'
            '<c r="I3" t="s"><v>22</v></c>'
            '<c r="J3" t="inlineStr"><is><t>ok</t></is></c>'
            '<c r="K3" t="s"><v>23</v></c>'
            "</row>"
            "</sheetData></worksheet>"
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("xl/sharedStrings.xml", shared_strings)
            zf.writestr("xl/workbook.xml", workbook)
            zf.writestr("xl/_rels/workbook.xml.rels", rels)
            zf.writestr("xl/worksheets/sheet1.xml", decoy_sheet)
            zf.writestr("xl/worksheets/sheet2.xml", mutants_sheet)

    r1_xlsx = tmp_path / "r1.xlsx"
    r2_xlsx = tmp_path / "r2.xlsx"
    _write_minimal_xlsx(r1_xlsx, ("killable", "equivalent"), "rater1")
    _write_minimal_xlsx(r2_xlsx, ("killable", "equivalent"), "rater2")

    loaded = load_labels_csv(r1_xlsx)
    assert len(loaded) == 2
    assert loaded[0].mutant_id == "m1"
    assert loaded[0].line == 10
    assert loaded[0].reason == ""
    assert loaded[0].rater == "rater1"
    assert loaded[1].reason == "ok"
    assert "Diff:\n- return x + 1" in loaded[0].context_snippet

    imported_csv = tmp_path / "imported.csv"
    assert label_main(["import-xlsx", "--xlsx", str(r1_xlsx), "--out", str(imported_csv)]) == 0
    assert imported_csv.read_text(encoding="utf-8").splitlines()[0].split(",") == list(
        BLIND_CSV_FIELDNAMES
    )

    pred_csv = tmp_path / "preds.csv"
    save_labels_csv(
        [
            MutantSample(
                mutant_id="m1",
                project="demo",
                module="demo/a.py",
                line=10,
                original="return x + 1",
                mutated="return x - 1",
                predicted_equivalent=False,
            ),
            MutantSample(
                mutant_id="m2",
                project="demo",
                module="demo/a.py",
                line=20,
                original="x = a or b",
                mutated="x = b or a",
                predicted_equivalent=True,
            ),
        ],
        pred_csv,
    )
    ev = evaluate_labels(
        r1_xlsx,
        secondary_csv=r2_xlsx,
        predictions_csv=pred_csv,
        out_csv=tmp_path / "eval_xlsx.csv",
    )
    assert ev.n_evaluated == 2
    assert ev.c2_metrics.tp == 1
    assert ev.c2_metrics.tn == 1
    assert ev.kappa is not None
    assert ev.kappa.kappa == 1.0


def test_label_mutants_float_line_parsing(tmp_path: Path) -> None:
    from experiments.labels.label_mutants import load_labels_csv

    csv_path = tmp_path / "float_line.csv"
    csv_path.write_text(
        "mutant_id,project,module,line,original,mutated,context_snippet,label,reason,rater\n"
        "m1,demo,demo/a.py,10.0,return x,return y,ctx,killable,ok,rater1\n",
        encoding="utf-8",
    )
    rows = load_labels_csv(csv_path)
    assert len(rows) == 1
    assert rows[0].line == 10


def test_compute_live_human_audit_all_negative_precision_na(tmp_path: Path) -> None:
    from experiments.labels.label_mutants import MutantSample, save_labels_csv
    from experiments.scripts.audit_c2_v2 import compute_live_human_audit

    pred_csv = tmp_path / "preds.csv"
    save_labels_csv(
        [
            MutantSample(
                mutant_id="m1",
                project="demo",
                module="demo/a.py",
                line=10,
                original="if a < b:",
                mutated="if a <= b:",
                predicted_equivalent=False,
                slm_counterexample="a=1, b=1",
            ),
            MutantSample(
                mutant_id="m2",
                project="demo",
                module="demo/a.py",
                line=12,
                original="payoffs = [0, 0]",
                mutated="payoffs = [1, 0]",
                predicted_equivalent=False,
                slm_counterexample="",
            ),
            MutantSample(
                mutant_id="m3",
                project="demo",
                module="demo/a.py",
                line=15,
                original="return x + 1",
                mutated="return x - 1",
                predicted_equivalent=False,
                slm_counterexample="x=0",
            ),
            MutantSample(
                mutant_id="m4",
                project="demo",
                module="demo/a.py",
                line=20,
                original="return f(x)",
                mutated="return f(x, True)",
                predicted_equivalent=False,
            ),
        ],
        pred_csv,
        include_context=True,
    )

    human_csv = tmp_path / "human.csv"
    human_csv.write_text(
        "mutant_id,project,module,line,original,mutated,context_snippet,label,reason,rater\n"
        "m1,demo,demo/a.py,10.0,if a < b:,if a <= b:,ctx,equivalent,eq,rater1\n"
        'm2,demo,demo/a.py,12.0,"payoffs = [0, 0]","payoffs = [1, 0]",ctx,equivalent,loop,rater1\n'
        "m3,demo,demo/a.py,15.0,return x + 1,return x - 1,ctx,killable,differs,rater1\n"
        'm4,demo,demo/a.py,20.0,return f(x),"return f(x, True)",ctx,unsure,missing callee,rater1\n',
        encoding="utf-8",
    )

    row = compute_live_human_audit(human_csv, pred_csv)
    assert row is not None
    assert row["n_evaluated"] == 3
    assert row["tp"] == 0
    assert row["fp"] == 0
    assert row["tn"] == 1
    assert row["fn"] == 2
    assert row["precision_pct"] == "N/A"
    assert row["accuracy_pct"] == "33.33"
    notes = str(row["notes"])
    assert "specificity_pct=100.00" in notes
    assert "fn_ce_hallucinated=1" in notes
    assert "fn_surface_reason=1" in notes
    assert "unsure=1" in notes
    assert "veto_on_eq=0" in notes
