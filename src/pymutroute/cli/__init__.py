"""PyMutRoute command-line interface package (P3.1)."""

from __future__ import annotations

from pymutroute.cli.app import (
    PR_COMMENT_MARKER,
    CostEstimate,
    CostScenario,
    ReportFormat,
    RoutingMode,
    app,
    estimate_project_cost,
    render_markdown_report,
)
from pymutroute.cli.report_html import render_html_report

__all__ = [
    "PR_COMMENT_MARKER",
    "CostEstimate",
    "CostScenario",
    "ReportFormat",
    "RoutingMode",
    "app",
    "estimate_project_cost",
    "render_html_report",
    "render_markdown_report",
]
