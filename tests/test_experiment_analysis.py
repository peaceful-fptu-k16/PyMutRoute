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
