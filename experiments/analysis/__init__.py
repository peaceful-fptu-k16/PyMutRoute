"""Statistical analysis, Pareto frontier, and table generation for PyMutRoute Phase 4."""

from __future__ import annotations

from experiments.analysis.pareto import (
    ParetoPoint,
    compute_pareto_frontier,
    export_pareto_csv,
    export_pareto_json,
    export_pareto_svg,
    render_pareto_svg,
)
from experiments.analysis.stats import (
    ClassificationMetrics,
    CohenKappaResult,
    VarghaDelaneyResult,
    WilcoxonResult,
    classification_metrics,
    cohens_kappa,
    mean_std,
    vargha_delaney_a12,
    wilcoxon_signed_rank,
)

__all__ = [
    "ClassificationMetrics",
    "CohenKappaResult",
    "ParetoPoint",
    "VarghaDelaneyResult",
    "WilcoxonResult",
    "classification_metrics",
    "cohens_kappa",
    "compute_pareto_frontier",
    "export_pareto_csv",
    "export_pareto_json",
    "export_pareto_svg",
    "mean_std",
    "render_pareto_svg",
    "vargha_delaney_a12",
    "wilcoxon_signed_rank",
]
