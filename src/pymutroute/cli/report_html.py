"""Self-contained HTML report renderer for PyMutRoute run artifacts."""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from typing import Any


def _as_float(value: Any, default: float = 0.0) -> float:
    """Safely coerce a metric value to float."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    """Safely coerce a metric value to int."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any) -> bool:
    """Coerce CSV/JSON boolean representations."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _clamp_pct(value: float) -> float:
    return max(0.0, min(100.0, value))


def _render_symbol_rows(per_symbol_rows: Sequence[Mapping[str, Any]]) -> str:
    """Render HTML table rows for per-symbol metrics."""
    if not per_symbol_rows:
        return (
            '<tr><td colspan="10" class="empty-cell">'
            "No per-symbol metrics recorded for this run."
            "</td></tr>"
        )

    parts: list[str] = []
    for row in per_symbol_rows:
        symbol = html.escape(str(row.get("symbol", "")))
        module = html.escape(str(row.get("module", "")))
        passed = _as_bool(row.get("passed", False))
        status_badge = (
            '<span class="badge badge-pass">PASS</span>'
            if passed
            else '<span class="badge badge-fail">FAIL</span>'
        )
        line_cov = _as_float(row.get("line_coverage_pct", 0.0))
        branch_cov = _as_float(row.get("branch_coverage_pct", 0.0))
        killed = _as_int(row.get("killed_mutants", 0))
        total_mut = _as_int(row.get("total_mutants", 0))
        eq_filtered = _as_int(row.get("filtered_equivalent_mutants", 0))
        slm_calls = _as_int(row.get("slm_calls", 0))
        llm_calls = _as_int(row.get("llm_calls", 0))
        escalations = _as_int(row.get("escalations", 0))
        cost_usd = _as_float(row.get("total_cost_usd", 0.0))
        reasons = html.escape(str(row.get("escalation_reasons", "")))

        parts.append(
            "<tr>"
            f"<td><code>{symbol}</code><div class=\"sub-text\">{module}</div></td>"
            f"<td>{status_badge}</td>"
            f"<td class=\"num\">{line_cov:.1f}%</td>"
            f"<td class=\"num\">{branch_cov:.1f}%</td>"
            f"<td class=\"num\">{killed}/{total_mut}</td>"
            f"<td class=\"num\">{eq_filtered}</td>"
            f"<td class=\"num\">{slm_calls}</td>"
            f"<td class=\"num\">{llm_calls}</td>"
            f"<td class=\"num\" title=\"{reasons}\">{escalations}</td>"
            f"<td class=\"num\">${cost_usd:.4f}</td>"
            "</tr>"
        )
    return "\n".join(parts)


def render_html_report(
    metrics: Mapping[str, Any],
    per_symbol_rows: Sequence[Mapping[str, Any]],
) -> str:
    """Render a self-contained HTML report from ``metrics.json`` and ``per_symbol.csv`` data."""
    run_id = html.escape(str(metrics.get("run_id", "unknown")))
    project_dir = html.escape(str(metrics.get("project_dir", "")))
    source_pkg = html.escape(str(metrics.get("source_pkg", "")))

    summary_raw = metrics.get("summary")
    summary: Mapping[str, Any] = summary_raw if isinstance(summary_raw, Mapping) else {}

    config_raw = metrics.get("config")
    config: Mapping[str, Any] = config_raw if isinstance(config_raw, Mapping) else {}
    routing_cfg = config.get("routing")
    routing_mode = html.escape(
        str(routing_cfg.get("mode", "unknown") if isinstance(routing_cfg, Mapping) else "unknown")
    )
    slicing_cfg = config.get("slicing")
    slicing_enabled = (
        bool(slicing_cfg.get("enabled", True)) if isinstance(slicing_cfg, Mapping) else True
    )
    eq_cfg = config.get("eq_filter")
    eq_enabled = (
        bool(eq_cfg.get("stage1_enabled", True) or eq_cfg.get("stage2_enabled", True))
        if isinstance(eq_cfg, Mapping)
        else True
    )

    symbols_processed = _as_int(summary.get("symbols_processed", 0))
    symbols_passed = _as_int(summary.get("symbols_passed", 0))
    pass_rate_pct = _as_float(summary.get("pass_rate", 0.0)) * 100.0
    line_cov = _as_float(summary.get("mean_line_coverage_pct", 0.0))
    branch_cov = _as_float(summary.get("mean_branch_coverage_pct", 0.0))
    mut_score = _as_float(summary.get("mutation_score_pct", 0.0))
    total_mutants = _as_int(summary.get("total_mutants", 0))
    killed_mutants = _as_int(summary.get("killed_mutants", 0))
    filtered_eq = _as_int(summary.get("filtered_equivalent_mutants", 0))
    surviving_mutants = _as_int(summary.get("surviving_mutants", 0))
    slm_calls = _as_int(summary.get("slm_calls", 0))
    llm_calls = _as_int(summary.get("llm_calls", 0))
    slm_res_pct = _as_float(summary.get("slm_resolution_rate", 0.0)) * 100.0
    escalations = _as_int(summary.get("total_escalations", 0))
    total_cost = _as_float(summary.get("total_cost_usd", 0.0))
    total_tokens = _as_int(summary.get("total_tokens", 0))
    elapsed_s = _as_float(summary.get("elapsed_s", 0.0))

    total_calls = slm_calls + llm_calls
    slm_share_pct = _clamp_pct((100.0 * slm_calls / total_calls) if total_calls > 0 else 0.0)
    llm_share_pct = _clamp_pct((100.0 * llm_calls / total_calls) if total_calls > 0 else 0.0)

    symbol_rows_html = _render_symbol_rows(per_symbol_rows)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>PyMutRoute Report — {run_id}</title>
  <style>
    :root {{
      --bg: #0f172a;
      --surface: #1e293b;
      --surface-alt: #273549;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
      --purple: #a78bfa;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 2rem;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .container {{
      max-width: 1180px;
      margin: 0 auto;
    }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-end;
      gap: 1rem;
      padding-bottom: 1.25rem;
      border-bottom: 1px solid var(--border);
      margin-bottom: 1.5rem;
    }}
    h1 {{
      margin: 0;
      font-size: 1.75rem;
      letter-spacing: -0.02em;
    }}
    .subtitle {{
      color: var(--muted);
      font-size: 0.9rem;
      margin-top: 0.25rem;
    }}
    .pill-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
    }}
    .pill {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 0.25rem 0.75rem;
      font-size: 0.8rem;
      color: var(--muted);
    }}
    .pill strong {{ color: var(--text); }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 1rem;
      margin-bottom: 1.5rem;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 1rem 1.25rem;
    }}
    .card-label {{
      font-size: 0.8rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
    }}
    .card-value {{
      font-size: 1.75rem;
      font-weight: 700;
      margin-top: 0.25rem;
    }}
    .card-sub {{
      font-size: 0.82rem;
      color: var(--muted);
      margin-top: 0.25rem;
    }}
    .bar-track {{
      width: 100%;
      height: 8px;
      background: var(--surface-alt);
      border-radius: 999px;
      overflow: hidden;
      margin-top: 0.6rem;
    }}
    .bar-fill {{
      height: 100%;
      border-radius: 999px;
    }}
    .split-bar {{
      display: flex;
      width: 100%;
      height: 10px;
      background: var(--surface-alt);
      border-radius: 999px;
      overflow: hidden;
      margin-top: 0.6rem;
    }}
    .section {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 1.25rem;
      margin-bottom: 1.5rem;
    }}
    .section h2 {{
      margin: 0 0 1rem 0;
      font-size: 1.1rem;
    }}
    .table-wrap {{
      overflow-x: auto;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
    }}
    th, td {{
      padding: 0.65rem 0.75rem;
      border-bottom: 1px solid var(--border);
      text-align: left;
    }}
    th {{
      color: var(--muted);
      font-weight: 600;
      font-size: 0.8rem;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    td.num, th.num {{
      text-align: right;
      font-variant-numeric: tabular-nums;
    }}
    tr:hover td {{
      background: rgba(56, 189, 248, 0.06);
    }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.85rem;
      color: var(--accent);
    }}
    .sub-text {{
      font-size: 0.75rem;
      color: var(--muted);
    }}
    .badge {{
      display: inline-block;
      padding: 0.15rem 0.5rem;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 600;
    }}
    .badge-pass {{
      background: rgba(34, 197, 94, 0.18);
      color: var(--green);
    }}
    .badge-fail {{
      background: rgba(239, 68, 68, 0.18);
      color: var(--red);
    }}
    .empty-cell {{
      text-align: center;
      color: var(--muted);
      padding: 1.5rem;
    }}
    footer {{
      text-align: center;
      color: var(--muted);
      font-size: 0.8rem;
      margin-top: 2rem;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>PyMutRoute Run Report</h1>
        <div class="subtitle">
          Run <code>{run_id}</code> &middot; Package <code>{source_pkg}</code>
          &middot; Project <code>{project_dir}</code>
        </div>
      </div>
      <div class="pill-row">
        <span class="pill">Mode: <strong>{routing_mode}</strong></span>
        <span class="pill">C1 Slicing: <strong>{"ON" if slicing_enabled else "OFF"}</strong></span>
        <span class="pill">C2 Eq-Filter: <strong>{"ON" if eq_enabled else "OFF"}</strong></span>
        <span class="pill">Elapsed: <strong>{elapsed_s:.2f}s</strong></span>
      </div>
    </header>

    <section class="grid">
      <div class="card">
        <div class="card-label">Pass Rate</div>
        <div class="card-value">{pass_rate_pct:.1f}%</div>
        <div class="card-sub">{symbols_passed} / {symbols_processed} symbols passed</div>
        <div class="bar-track">
          <div
            class="bar-fill"
            style="width: {_clamp_pct(pass_rate_pct):.1f}%; background: var(--green);"
          ></div>
        </div>
      </div>
      <div class="card">
        <div class="card-label">Mean Line Coverage</div>
        <div class="card-value">{line_cov:.1f}%</div>
        <div class="card-sub">Branch coverage: {branch_cov:.1f}%</div>
        <div class="bar-track">
          <div
            class="bar-fill"
            style="width: {_clamp_pct(line_cov):.1f}%; background: var(--accent);"
          ></div>
        </div>
      </div>
      <div class="card">
        <div class="card-label">Mutation Score</div>
        <div class="card-value">{mut_score:.1f}%</div>
        <div class="card-sub">
          Killed {killed_mutants} &middot; Eq. Filtered {filtered_eq}
          &middot; Surviving {surviving_mutants} (of {total_mutants})
        </div>
        <div class="bar-track">
          <div
            class="bar-fill"
            style="width: {_clamp_pct(mut_score):.1f}%; background: var(--purple);"
          ></div>
        </div>
      </div>
      <div class="card">
        <div class="card-label">Routing &amp; Cost</div>
        <div class="card-value">${total_cost:.4f}</div>
        <div class="card-sub">
          SLM {slm_calls} / LLM {llm_calls} calls &middot; {escalations} escalations
          &middot; {total_tokens:,} tok
        </div>
        <div class="split-bar" title="SLM {slm_share_pct:.1f}% / LLM {llm_share_pct:.1f}%">
          <div style="width: {slm_share_pct:.1f}%; background: var(--green);"></div>
          <div style="width: {llm_share_pct:.1f}%; background: var(--amber);"></div>
        </div>
        <div class="card-sub">SLM self-resolution: {slm_res_pct:.1f}%</div>
      </div>
    </section>

    <section class="section">
      <h2>Per-Symbol Breakdown</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Status</th>
              <th class="num">Line Cov</th>
              <th class="num">Branch Cov</th>
              <th class="num">Mutants Killed</th>
              <th class="num">Eq. Filtered</th>
              <th class="num">SLM Calls</th>
              <th class="num">LLM Calls</th>
              <th class="num">Escalations</th>
              <th class="num">Cost (USD)</th>
            </tr>
          </thead>
          <tbody>
            {symbol_rows_html}
          </tbody>
        </table>
      </div>
    </section>

    <footer>
      Generated by <strong>PyMutRoute</strong> &mdash;
      Cost-Aware Multi-File Python Unit Test Generation
    </footer>
  </div>
</body>
</html>
"""


__all__ = ["render_html_report"]
