"""PyMutRoute Web Dashboard (P3.3) built with Streamlit.

Launch with::

    streamlit run src/pymutroute/dashboard/app.py
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from pymutroute.dashboard.data import (
    CostComparison,
    RunBundle,
    build_call_graph_mermaid,
    compute_cost_comparison,
    discover_runs,
    extract_call_graph_edges,
    load_run_bundle,
)

_REFERENCE_MODELS: tuple[str, ...] = (
    "gpt-4o",
    "gpt-4.1",
    "claude-3-5-sonnet",
    "deepseek-chat",
    "gpt-4o-mini",
)


def _render_mermaid_html(mermaid_code: str, height: int = 440) -> str:
    """Return a self-contained HTML snippet rendering a Mermaid diagram."""
    escaped = html.escape(mermaid_code)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<script src='https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js'></script>"
        "<script>mermaid.initialize({ startOnLoad: true, theme: 'default' });</script>"
        "<style>body{margin:0;padding:8px;background:#ffffff;font-family:sans-serif;}</style>"
        f"</head><body><div class='mermaid' style='min-height:{height - 24}px;'>"
        f"{escaped}</div></body></html>"
    )


def _render_overview_tab(st: Any, bundle: RunBundle, cost_cmp: CostComparison) -> None:
    """Tab 1 — Overview & KPIs."""
    s = bundle.summary
    st.subheader(f"Run Overview — `{bundle.run_id}`")
    st.caption(
        f"Package: `{bundle.source_pkg}` · Routing Mode: `{bundle.routing_mode}` · "
        f"SLM: `{bundle.slm_model or 'n/a'}` · LLM: `{bundle.llm_model or 'n/a'}` · "
        f"Elapsed: `{s.elapsed_s:.2f}s`"
    )

    row1 = st.columns(4)
    row1[0].metric(
        "Pass Rate",
        f"{s.pass_rate * 100:.1f}%",
        f"{s.symbols_passed}/{s.symbols_processed} symbols",
    )
    row1[1].metric("Mean Line Coverage", f"{s.mean_line_coverage_pct:.2f}%")
    row1[2].metric("Mean Branch Coverage", f"{s.mean_branch_coverage_pct:.2f}%")
    row1[3].metric(
        "Mutation Score",
        f"{s.mutation_score_pct:.2f}%",
        f"{s.killed_mutants}/{s.total_mutants} killed",
    )

    row2 = st.columns(4)
    row2[0].metric(
        "Equivalent Filtered (C2)",
        str(s.filtered_equivalent_mutants),
        f"{s.surviving_mutants} surviving",
    )
    row2[1].metric(
        "SLM Self-Resolution (C3)",
        f"{s.slm_resolution_rate * 100:.1f}%",
        f"{s.slm_calls} SLM / {s.llm_calls} LLM calls",
    )
    row2[2].metric(
        "Actual Total Cost",
        f"${cost_cmp.actual_total_cost_usd:.4f}",
        f"{s.total_tokens:,} tokens",
    )
    row2[3].metric(
        f"Savings vs Pure-{cost_cmp.reference_llm_model}",
        f"{cost_cmp.savings_pct:.1f}%",
        f"${cost_cmp.savings_usd:.4f} saved",
    )

    if bundle.timing:
        st.markdown("### Timing Breakdown (s)")
        stage_items = [
            (k, v) for k, v in bundle.timing.items() if k != "wall_total_s" and v >= 0.0
        ]
        if stage_items:
            st.bar_chart(
                {
                    "Stage": [k for k, _ in stage_items],
                    "Seconds": [round(v, 3) for _, v in stage_items],
                },
                x="Stage",
                y="Seconds",
            )
            st.dataframe(
                [{"Stage": k, "Seconds": round(v, 4)} for k, v in bundle.timing.items()],
                use_container_width=True,
                hide_index=True,
            )

    with st.expander("Run Configuration & Metadata", expanded=False):
        st.json(bundle.raw_metrics.get("config", {}))


def _render_cost_routing_tab(st: Any, bundle: RunBundle, cost_cmp: CostComparison) -> None:
    """Tab 2 — Cost & Routing Analysis."""
    st.subheader("Cost & Cascaded Routing Analysis (C3)")

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("**Model Calls by Tier (SLM vs LLM)**")
        st.bar_chart(
            {
                "Tier": ["SLM (Tier 1)", "LLM (Tier 2)"],
                "Calls": [cost_cmp.slm_calls, cost_cmp.llm_calls],
            },
            x="Tier",
            y="Calls",
        )
    with col_right:
        st.markdown(f"**Actual Cost vs Hypothetical Pure-{cost_cmp.reference_llm_model} (USD)**")
        st.bar_chart(
            {
                "Strategy": ["Actual (PyMutRoute)", f"Pure-{cost_cmp.reference_llm_model}"],
                "Cost (USD)": [
                    cost_cmp.actual_total_cost_usd,
                    cost_cmp.estimated_pure_llm_cost_usd,
                ],
            },
            x="Strategy",
            y="Cost (USD)",
        )

    st.markdown("### Cost Breakdown by Tier")
    tier_rows = [
        {
            "Tier": t.tier.upper(),
            "Calls": t.calls,
            "Prompt Tokens": t.prompt_tokens,
            "Completion Tokens": t.completion_tokens,
            "Total Tokens": t.total_tokens,
            "Cost (USD)": round(t.cost_usd, 6),
            "Avg Latency (s)": t.avg_latency_s,
        }
        for t in cost_cmp.tier_breakdown
    ]
    st.dataframe(tier_rows, use_container_width=True, hide_index=True)

    st.markdown("### Escalation Events (SLM -> LLM)")
    escalated_rows = [
        {
            "Symbol": r.symbol,
            "Module": r.module,
            "Escalations": r.escalations,
            "Reasons": "; ".join(r.escalation_reasons) or "n/a",
            "SLM Calls": r.slm_calls,
            "LLM Calls": r.llm_calls,
            "Passed": r.passed,
            "Cost (USD)": round(r.total_cost_usd, 6),
        }
        for r in bundle.per_symbol
        if r.escalations > 0 or r.llm_calls > 0
    ]
    if escalated_rows:
        st.dataframe(escalated_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No escalation events recorded in this run — all symbols stayed on Tier 1 SLM.")

    if bundle.llm_calls:
        with st.expander(f"Raw Model Call Log ({len(bundle.llm_calls)} calls)", expanded=False):
            call_rows = [
                {
                    "Task ID": c.task_id,
                    "Tier": c.tier.upper(),
                    "Model": c.model,
                    "Prompt Tokens": c.prompt_tokens,
                    "Completion Tokens": c.completion_tokens,
                    "Cost (USD)": round(c.cost_usd, 6),
                    "Latency (s)": round(c.latency_s, 3),
                    "Timestamp": c.timestamp,
                }
                for c in bundle.llm_calls
            ]
            st.dataframe(call_rows, use_container_width=True, hide_index=True)


def _render_symbols_and_tests_tab(st: Any, bundle: RunBundle) -> None:
    """Tab 3 — Per-Symbol Metrics & Generated Test Browser."""
    st.subheader("Per-Symbol Metrics")

    col_f1, col_f2 = st.columns([1, 2])
    status_filter = col_f1.selectbox(
        "Filter symbols",
        options=["All", "Passed", "Failed", "Escalated"],
        index=0,
    )
    query = col_f2.text_input("Search by symbol or module", value="").strip().lower()

    filtered = []
    for row in bundle.per_symbol:
        if status_filter == "Passed" and not row.passed:
            continue
        if status_filter == "Failed" and row.passed:
            continue
        if status_filter == "Escalated" and row.escalations <= 0:
            continue
        if query and query not in row.symbol.lower() and query not in row.module.lower():
            continue
        filtered.append(
            {
                "Symbol": row.symbol,
                "Module": row.module,
                "Status": "PASS" if row.passed else "FAIL",
                "Line Cov (%)": round(row.line_coverage_pct, 1),
                "Branch Cov (%)": round(row.branch_coverage_pct, 1),
                "Killed / Total Mutants": f"{row.killed_mutants}/{row.total_mutants}",
                "Eq. Filtered": row.filtered_equivalent_mutants,
                "Surviving": row.surviving_mutants,
                "SLM / LLM": f"{row.slm_calls}/{row.llm_calls}",
                "Escalations": row.escalations,
                "Cost (USD)": round(row.total_cost_usd, 6),
            }
        )

    if filtered:
        st.dataframe(filtered, use_container_width=True, hide_index=True)
    else:
        st.info("No symbols match the current filter.")

    st.divider()
    st.subheader(f"Generated Test Browser ({len(bundle.generated_tests)} files)")
    if not bundle.generated_tests:
        st.info("No generated test files found in `generated_tests/`.")
        return

    file_map = {f.name: f for f in bundle.generated_tests}
    selected_name = st.selectbox("Select a generated test file", options=list(file_map))
    selected_file = file_map[selected_name]

    col_meta, col_dl = st.columns([3, 1])
    col_meta.caption(f"Path: `{selected_file.path}` · Size: `{selected_file.size_bytes}` bytes")
    col_dl.download_button(
        label="Download .py",
        data=selected_file.content,
        file_name=selected_file.name,
        mime="text/x-python",
    )
    st.code(selected_file.content, language="python")


def _render_call_graph_tab(st: Any, components: Any, default_project_dir: str) -> None:
    """Tab 4 — Cross-File Call-Graph Explorer (C1)."""
    st.subheader("Call-Graph Explorer (C1 — AST & RepoSymbolIndex)")

    col_path, col_edges = st.columns([3, 1])
    project_input = col_path.text_input(
        "Python project directory",
        value=default_project_dir or ".",
    ).strip()
    max_edges = int(col_edges.slider("Max edges", min_value=5, max_value=100, value=40, step=5))

    project_path = Path(project_input)
    if not project_path.is_dir():
        st.warning(f"Directory does not exist: `{project_path}`")
        return

    edges, total_edges = extract_call_graph_edges(project_path, max_edges=max_edges)
    mermaid_src = build_call_graph_mermaid(project_path, max_edges=max_edges)

    cross_file_count = sum(1 for e in edges if e.cross_file)
    st.caption(
        f"Showing `{len(edges)}` of `{total_edges}` discovered call edges "
        f"(`{cross_file_count}` cross-file)."
    )

    components.html(_render_mermaid_html(mermaid_src), height=460, scrolling=True)

    with st.expander("Mermaid Source (`flowchart LR`)", expanded=False):
        st.code(mermaid_src, language="mermaid")

    cross_only = st.checkbox("Show cross-file edges only", value=False)
    edge_rows = [
        {
            "Caller Module": e.caller_module,
            "Caller Symbol": e.caller_symbol,
            "Callee Module": e.callee_module,
            "Callee Symbol": e.callee_symbol,
            "Cross-File": e.cross_file,
        }
        for e in edges
        if not cross_only or e.cross_file
    ]
    if edge_rows:
        st.dataframe(edge_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No call edges match the selected filter.")


def main() -> None:
    """Entrypoint for the PyMutRoute Streamlit dashboard."""
    try:
        import streamlit as st  # type: ignore[import-not-found]
        import streamlit.components.v1 as components  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Streamlit is required for the web dashboard. "
            "Install it with: pip install 'pymutroute[dashboard]'"
        ) from exc

    st.set_page_config(
        page_title="PyMutRoute Dashboard",
        page_icon="🧪",
        layout="wide",
    )
    st.title("PyMutRoute — Cost-Aware Unit Test Generation Dashboard")

    with st.sidebar:
        st.header("Run Selection")
        results_root_str = st.text_input("Results directory", value="results")
        runs = discover_runs(Path(results_root_str))
        ref_model = st.selectbox(
            "Reference Pure-LLM model",
            options=list(_REFERENCE_MODELS),
            index=0,
        )

        selected_run: Path | None = None
        if runs:
            run_labels = {r.name: r for r in runs}
            chosen_name = st.selectbox("Select run", options=list(run_labels))
            selected_run = run_labels[chosen_name]
        else:
            st.info(f"No runs with `metrics.json` found under `{results_root_str}`.")

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Overview & KPIs",
            "Cost & Routing Analysis",
            "Per-Symbol & Test Browser",
            "Call-Graph Explorer",
        ]
    )

    bundle: RunBundle | None = None
    cost_cmp: CostComparison | None = None
    if selected_run is not None:
        try:
            bundle = load_run_bundle(selected_run)
            cost_cmp = compute_cost_comparison(bundle, reference_llm_model=ref_model)
        except (FileNotFoundError, ValueError) as exc:
            st.error(f"Failed to load run `{selected_run}`: {exc}")

    with tab1:
        if bundle is not None and cost_cmp is not None:
            _render_overview_tab(st, bundle, cost_cmp)
        else:
            st.info("Select a completed PyMutRoute run from the sidebar to view KPIs.")

    with tab2:
        if bundle is not None and cost_cmp is not None:
            _render_cost_routing_tab(st, bundle, cost_cmp)
        else:
            st.info("Select a completed PyMutRoute run to inspect cost and routing metrics.")

    with tab3:
        if bundle is not None:
            _render_symbols_and_tests_tab(st, bundle)
        else:
            st.info("Select a completed PyMutRoute run to browse per-symbol results and tests.")

    with tab4:
        default_proj = bundle.project_dir if bundle is not None else "."
        _render_call_graph_tab(st, components, default_proj)


if __name__ == "__main__":
    main()
