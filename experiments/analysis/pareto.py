"""Pareto frontier computation and dependency-free SVG/CSV/JSON export (P4.3).

Objective: minimize ``cost_usd`` while maximizing ``mutation_score_pct``.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ParetoPoint:
    """Single configuration point on the Cost vs. Mutation Score plane."""

    label: str
    cost_usd: float
    mutation_score_pct: float
    is_pareto: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def compute_pareto_frontier(points: Sequence[ParetoPoint]) -> list[ParetoPoint]:
    """Identify non-dominated points (min ``cost_usd``, max ``mutation_score_pct``).

    Returns all points sorted by ``cost_usd`` ascending then ``mutation_score_pct`` descending,
    with ``is_pareto=True`` on the Pareto-optimal frontier.
    """
    if not points:
        return []

    ordered = sorted(points, key=lambda p: (p.cost_usd, -p.mutation_score_pct, p.label))
    result: list[ParetoPoint] = []

    for i, candidate in enumerate(ordered):
        dominated = False
        for j, other in enumerate(ordered):
            if i == j:
                continue
            if (
                other.cost_usd <= candidate.cost_usd
                and other.mutation_score_pct >= candidate.mutation_score_pct
                and (
                    other.cost_usd < candidate.cost_usd
                    or other.mutation_score_pct > candidate.mutation_score_pct
                )
            ):
                dominated = True
                break
        result.append(
            ParetoPoint(
                label=candidate.label,
                cost_usd=candidate.cost_usd,
                mutation_score_pct=candidate.mutation_score_pct,
                is_pareto=not dominated,
                extra=dict(candidate.extra),
            )
        )

    return result


def load_points_from_csv(
    csv_path: Path,
    *,
    label_col: str = "config",
    cost_col: str = "cost_usd",
    score_col: str = "mutation_score_pct",
) -> list[ParetoPoint]:
    """Load configuration points from a summary CSV file."""
    points: list[ParetoPoint] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            label = str(row[label_col]).strip()
            cost = float(row[cost_col])
            score = float(row[score_col])
            extra = {k: v for k, v in row.items() if k not in {label_col, cost_col, score_col}}
            points.append(
                ParetoPoint(
                    label=label,
                    cost_usd=cost,
                    mutation_score_pct=score,
                    extra=extra,
                )
            )
    return points


def export_pareto_csv(points: Sequence[ParetoPoint], out_path: Path) -> Path:
    """Write Pareto-annotated points to CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["label", "cost_usd", "mutation_score_pct", "is_pareto"],
            lineterminator="\n",
        )
        writer.writeheader()
        for pt in points:
            writer.writerow(
                {
                    "label": pt.label,
                    "cost_usd": f"{pt.cost_usd:.6f}",
                    "mutation_score_pct": f"{pt.mutation_score_pct:.2f}",
                    "is_pareto": str(pt.is_pareto).lower(),
                }
            )
    return out_path


def export_pareto_json(points: Sequence[ParetoPoint], out_path: Path) -> Path:
    """Write Pareto-annotated points and frontier summary to JSON."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frontier = [pt.label for pt in points if pt.is_pareto]
    payload = {
        "objective": {"cost_usd": "minimize", "mutation_score_pct": "maximize"},
        "frontier_labels": frontier,
        "points": [asdict(pt) for pt in points],
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_path


def render_pareto_svg(
    points: Sequence[ParetoPoint],
    *,
    title: str = "PyMutRoute — Cost vs. Mutation Score Pareto Frontier",
    width: int = 760,
    height: int = 460,
) -> str:
    """Render a standalone, publication-clean SVG scatter plot with Pareto frontier."""
    margin_left = 74
    margin_right = 36
    margin_top = 52
    margin_bottom = 64
    plot_w = width - margin_left - margin_right
    plot_h = height - margin_top - margin_bottom

    max_cost = max((p.cost_usd for p in points), default=1.0)
    max_cost = max(max_cost * 1.12, 0.01)
    min_score = 0.0
    max_score = max(100.0, max((p.mutation_score_pct for p in points), default=100.0))

    def sx(cost: float) -> float:
        return margin_left + (cost / max_cost) * plot_w

    def sy(score: float) -> float:
        ratio = (score - min_score) / (max_score - min_score)
        return margin_top + (1.0 - ratio) * plot_h

    svg_lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'  <text x="{width / 2:.1f}" y="28" text-anchor="middle" font-size="16" '
        f'font-weight="bold" fill="#111827">{html.escape(title)}</text>',
    ]

    # Gridlines & ticks (5 intervals on both axes)
    for i in range(6):
        frac = i / 5.0
        gx = margin_left + frac * plot_w
        gy = margin_top + (1.0 - frac) * plot_h
        cost_tick = frac * max_cost
        score_tick = min_score + frac * (max_score - min_score)

        svg_lines.append(
            f'  <line x1="{gx:.1f}" y1="{margin_top}" x2="{gx:.1f}" '
            f'y2="{margin_top + plot_h}" stroke="#e5e7eb" stroke-width="1"/>'
        )
        svg_lines.append(
            f'  <text x="{gx:.1f}" y="{margin_top + plot_h + 20}" text-anchor="middle" '
            f'font-size="11" fill="#4b5563">${cost_tick:.2f}</text>'
        )

        svg_lines.append(
            f'  <line x1="{margin_left}" y1="{gy:.1f}" x2="{margin_left + plot_w}" '
            f'y2="{gy:.1f}" stroke="#e5e7eb" stroke-width="1"/>'
        )
        svg_lines.append(
            f'  <text x="{margin_left - 10}" y="{gy + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#4b5563">{score_tick:.0f}%</text>'
        )

    # Axes
    svg_lines.extend(
        [
            f'  <line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" '
            f'y2="{margin_top + plot_h}" stroke="#374151" stroke-width="1.5"/>',
            f'  <line x1="{margin_left}" y1="{margin_top + plot_h}" '
            f'x2="{margin_left + plot_w}" y2="{margin_top + plot_h}" '
            'stroke="#374151" stroke-width="1.5"/>',
            f'  <text x="{margin_left + plot_w / 2:.1f}" y="{height - 16}" '
            'text-anchor="middle" font-size="12" font-weight="bold" fill="#1f2937">'
            "Total API Cost (USD) — lower is better</text>",
            f'  <text x="20" y="{margin_top + plot_h / 2:.1f}" text-anchor="middle" '
            f'font-size="12" font-weight="bold" fill="#1f2937" '
            f'transform="rotate(-90 20 {margin_top + plot_h / 2:.1f})">'
            "Mutation Score (%) — higher is better</text>",
        ]
    )

    # Pareto frontier polyline
    frontier = sorted(
        (p for p in points if p.is_pareto),
        key=lambda p: (p.cost_usd, p.mutation_score_pct),
    )
    if len(frontier) >= 2:
        poly_coords = " ".join(
            f"{sx(p.cost_usd):.1f},{sy(p.mutation_score_pct):.1f}" for p in frontier
        )
        svg_lines.append(
            f'  <polyline points="{poly_coords}" fill="none" stroke="#059669" '
            'stroke-width="2.2" stroke-dasharray="6,4"/>'
        )

    # Plot points + labels
    for pt in points:
        cx = sx(pt.cost_usd)
        cy = sy(pt.mutation_score_pct)
        label_x = cx + 8 if cx < width - 150 else cx - 8
        anchor = "start" if cx < width - 150 else "end"
        if pt.is_pareto:
            svg_lines.append(
                f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="#059669" '
                'stroke="#064e3b" stroke-width="1.5"/>'
            )
            svg_lines.append(
                f'  <text x="{label_x:.1f}" y="{cy - 8:.1f}" text-anchor="{anchor}" '
                f'font-size="11" font-weight="bold" fill="#065f46">'
                f"{html.escape(pt.label)} (${pt.cost_usd:.2f}, {pt.mutation_score_pct:.1f}%)"
                "</text>"
            )
        else:
            svg_lines.append(
                f'  <rect x="{cx - 4.5:.1f}" y="{cy - 4.5:.1f}" width="9" height="9" '
                'fill="#94a3b8" stroke="#475569" stroke-width="1.2"/>'
            )
            svg_lines.append(
                f'  <text x="{label_x:.1f}" y="{cy + 14:.1f}" text-anchor="{anchor}" '
                f'font-size="10" fill="#475569">{html.escape(pt.label)}</text>'
            )

    # Legend
    lx = margin_left + plot_w - 170
    ly = margin_top + 14
    svg_lines.extend(
        [
            f'  <rect x="{lx - 10}" y="{ly - 12}" width="175" height="48" rx="4" '
            'fill="#f9fafb" stroke="#d1d5db" stroke-width="1"/>',
            f'  <circle cx="{lx + 4}" cy="{ly + 2}" r="5" fill="#059669" '
            'stroke="#064e3b" stroke-width="1.2"/>',
            f'  <text x="{lx + 16}" y="{ly + 6}" font-size="11" fill="#111827">'
            "Pareto-optimal</text>",
            f'  <rect x="{lx - 0.5}" y="{ly + 17}" width="9" height="9" '
            'fill="#94a3b8" stroke="#475569" stroke-width="1.2"/>',
            f'  <text x="{lx + 16}" y="{ly + 25}" font-size="11" fill="#374151">'
            "Dominated</text>",
            "</svg>",
        ]
    )

    return "\n".join(svg_lines) + "\n"


def export_pareto_svg(
    points: Sequence[ParetoPoint],
    out_path: Path,
    *,
    title: str = "PyMutRoute — Cost vs. Mutation Score Pareto Frontier",
) -> Path:
    """Write Pareto frontier SVG plot to ``out_path``."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_pareto_svg(points, title=title), encoding="utf-8")
    return out_path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for Pareto frontier analysis."""
    parser = argparse.ArgumentParser(description="Compute Cost vs. Mutation Score Pareto frontier.")
    parser.add_argument("input_csv", type=Path, help="Input summary CSV file.")
    parser.add_argument("--out-dir", type=Path, default=Path("results/summary"))
    parser.add_argument("--label-col", default="config")
    parser.add_argument("--cost-col", default="cost_usd")
    parser.add_argument("--score-col", default="mutation_score_pct")
    parser.add_argument(
        "--title",
        default="PyMutRoute — Cost vs. Mutation Score Pareto Frontier",
    )
    args = parser.parse_args(argv)

    raw_points = load_points_from_csv(
        args.input_csv,
        label_col=args.label_col,
        cost_col=args.cost_col,
        score_col=args.score_col,
    )
    pareto_points = compute_pareto_frontier(raw_points)
    export_pareto_csv(pareto_points, args.out_dir / "pareto.csv")
    export_pareto_json(pareto_points, args.out_dir / "pareto.json")
    export_pareto_svg(pareto_points, args.out_dir / "pareto.svg", title=args.title)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

__all__ = [
    "ParetoPoint",
    "compute_pareto_frontier",
    "export_pareto_csv",
    "export_pareto_json",
    "export_pareto_svg",
    "load_points_from_csv",
    "main",
    "render_pareto_svg",
]
