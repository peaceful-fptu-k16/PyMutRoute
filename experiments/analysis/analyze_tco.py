"""Total Cost of Ownership (TCO) and break-even sensitivity analysis for PyMutRoute v3.0.

Reads verified 60-run measurements directly from:
- ``results/summary/v2_timing_breakdown.csv`` (``overall_sum`` wall-clock & SLM active time)
- ``results/summary/v2_rq1_summary.csv`` (``v2_full`` and ``v2_pure_llm`` 60-run API USD)
- ``results/summary/v2_rq1.csv`` (call counts: 2,656 SLM calls, 1,958 vs 2,012 LLM calls)
- ``src/pymutroute/models/pricing.py`` (authoritative per-1M token pricing table)

Outputs:
- ``results/summary/v3_tco_sensitivity.csv``
- ``results/reproduced_tables/v3_tco_sensitivity.tex``
- ``results/reproduced_tables/v3_tco_sensitivity.md``
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_model_pricing() -> dict[str, tuple[float, float]]:
    """Load ``MODEL_PRICING`` directly from ``pricing.py`` without pulling package dependencies."""
    pricing_path = REPO_ROOT / "src" / "pymutroute" / "models" / "pricing.py"
    spec = importlib.util.spec_from_file_location("_pmr_pricing", pricing_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load pricing module from {pricing_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    raw_table = mod.MODEL_PRICING
    return {
        k: (float(v.input_per_million), float(v.output_per_million)) for k, v in raw_table.items()
    }


MODEL_PRICING = _load_model_pricing()

TCO_FIELDNAMES: tuple[str, ...] = (
    "tier2_model",
    "tier2_input_per_m",
    "tier2_output_per_m",
    "tier2_price_multiplier",
    "tier1_hosting_mode",
    "tier1_gpu_hours",
    "tier1_rate_label",
    "pure_llm_api_usd",
    "pymutroute_api_usd",
    "api_savings_usd",
    "tier1_infra_usd",
    "pymutroute_tco_usd",
    "net_tco_savings_usd",
    "net_tco_savings_pct",
    "breakeven_gpu_rate_usd_per_hr",
    "tco_winner",
    "notes",
)

# Typical input:output token ratio observed for test-generation chat turns (3:1 sensitivity center).
DEFAULT_INPUT_OUTPUT_RATIO = 3.0
# Assumed average tokens per local Tier-1 SLM call when pricing serverless SLM APIs.
DEFAULT_SLM_PROMPT_TOKENS_PER_CALL = 1800
DEFAULT_SLM_COMPLETION_TOKENS_PER_CALL = 450
# NVIDIA L4 TDP (72W) and commercial grid tariff ($0.12/kWh) for owned-GPU marginal power cost.
L4_POWER_KW = 0.072
ELECTRICITY_USD_PER_KWH = 0.12
# Verified external gateway markup factor vs internal DeepSeek reference pricing.
GATEWAY_MULTIPLIER = 2.97


def _weighted_blended_price(input_per_m: float, output_per_m: float, io_ratio: float) -> float:
    return (io_ratio * input_per_m + output_per_m) / (io_ratio + 1.0)


def load_v2_baselines(
    timing_csv: Path,
    rq1_summary_csv: Path,
    rq1_runs_csv: Path,
) -> dict[str, float]:
    """Load exact measured 60-run timing, call-count, and API cost figures from v2 CSVs."""
    wall_total_s = 0.0
    slm_additive_s = 0.0
    parallel_speedup = 1.0
    found_timing = False

    with timing_csv.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("scope") == "overall_sum" and row.get("method") == "v2_full":
                wall_total_s = float(row["wall_total_s"])
                slm_additive_s = (
                    float(row["phase_a_slm_s"])
                    + float(row["c2_filter_s"])
                    + float(row["phase_b_slm_s"])
                )
                parallel_speedup = float(row["parallel_speedup"])
                found_timing = True
                break
    if not found_timing:
        raise ValueError(f"Missing overall_sum/v2_full row in {timing_csv}")

    full_api_usd = 0.0
    pure_api_usd = 0.0
    with rq1_summary_csv.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("method") == "v2_full":
                full_api_usd = float(row["total_cost_usd"])
            elif row.get("method") == "v2_pure_llm":
                pure_api_usd = float(row["total_cost_usd"])
    if full_api_usd <= 0.0 or pure_api_usd <= 0.0:
        raise ValueError(f"Missing v2_full/v2_pure_llm API totals in {rq1_summary_csv}")

    slm_calls = 0
    full_llm_calls = 0
    pure_llm_calls = 0
    with rq1_runs_csv.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            method = row.get("method")
            if method == "v2_full":
                slm_calls += int(float(row["slm_calls"]))
                full_llm_calls += int(float(row["llm_calls"]))
            elif method == "pure_llm":
                pure_llm_calls += int(float(row["llm_calls"]))

    wall_hours = wall_total_s / 3600.0
    slm_active_hours = (slm_additive_s / parallel_speedup) / 3600.0
    return {
        "wall_total_s": wall_total_s,
        "slm_additive_s": slm_additive_s,
        "parallel_speedup": parallel_speedup,
        "wall_hours": wall_hours,
        "slm_active_hours": slm_active_hours,
        "full_api_usd": full_api_usd,
        "pure_api_usd": pure_api_usd,
        "slm_calls": float(slm_calls),
        "full_llm_calls": float(full_llm_calls),
        "pure_llm_calls": float(pure_llm_calls),
    }


def compute_tco_rows(
    baselines: dict[str, float],
    *,
    io_ratio: float = DEFAULT_INPUT_OUTPUT_RATIO,
    slm_prompt_tok_per_call: int = DEFAULT_SLM_PROMPT_TOKENS_PER_CALL,
    slm_completion_tok_per_call: int = DEFAULT_SLM_COMPLETION_TOKENS_PER_CALL,
) -> list[dict[str, object]]:
    """Build the full Tier-2 price x Tier-1 hosting TCO sensitivity matrix."""
    ds_in, ds_out = MODEL_PRICING["deepseek-v4-pro"]
    ds_blended = _weighted_blended_price(ds_in, ds_out, io_ratio)
    gpt41_in, gpt41_out = MODEL_PRICING["gpt-4.1"]
    gpt4o_in, gpt4o_out = MODEL_PRICING["gpt-4o"]
    claude_in, claude_out = MODEL_PRICING["claude-3-5-sonnet"]

    tier2_specs: list[tuple[str, float, float, float, str]] = [
        (
            "deepseek-v4-pro (internal)",
            ds_in,
            ds_out,
            1.0,
            "Reference rate from pricing.py",
        ),
        (
            "deepseek-v4-pro (gateway 2.97x)",
            ds_in * GATEWAY_MULTIPLIER,
            ds_out * GATEWAY_MULTIPLIER,
            GATEWAY_MULTIPLIER,
            "Observed 1gw.gwai.cloud billing factor",
        ),
        (
            "gpt-4.1",
            gpt41_in,
            gpt41_out,
            _weighted_blended_price(gpt41_in, gpt41_out, io_ratio) / ds_blended,
            f"Scaled at {io_ratio:.0f}:1 in:out token ratio",
        ),
        (
            "gpt-4o",
            gpt4o_in,
            gpt4o_out,
            _weighted_blended_price(gpt4o_in, gpt4o_out, io_ratio) / ds_blended,
            f"Scaled at {io_ratio:.0f}:1 in:out token ratio",
        ),
        (
            "claude-3-5-sonnet",
            claude_in,
            claude_out,
            _weighted_blended_price(claude_in, claude_out, io_ratio) / ds_blended,
            f"Scaled at {io_ratio:.0f}:1 in:out token ratio",
        ),
    ]

    wall_h = baselines["wall_hours"]
    active_h = baselines["slm_active_hours"]
    slm_calls = baselines["slm_calls"]
    qwen35_in, qwen35_out = MODEL_PRICING["qwen/qwen3.5-9b"]
    qwen30a3b_in, qwen30a3b_out = MODEL_PRICING["qwen/qwen3-coder-30b-a3b-instruct"]
    qwen35_cost = (
        slm_calls
        * (slm_prompt_tok_per_call * qwen35_in + slm_completion_tok_per_call * qwen35_out)
        / 1_000_000.0
    )
    qwen30a3b_cost = (
        slm_calls
        * (slm_prompt_tok_per_call * qwen30a3b_in + slm_completion_tok_per_call * qwen30a3b_out)
        / 1_000_000.0
    )
    owned_power_cost = L4_POWER_KW * wall_h * ELECTRICITY_USD_PER_KWH

    hosting_modes: list[tuple[str, float, str, float, str]] = [
        ("dedicated_l4_wall", wall_h, "$0.50/hr", 0.50 * wall_h, "Full wall-clock rental"),
        ("dedicated_l4_wall", wall_h, "$0.60/hr", 0.60 * wall_h, "Full wall-clock rental"),
        ("dedicated_l4_wall", wall_h, "$0.70/hr", 0.70 * wall_h, "Full wall-clock rental"),
        ("active_l4_scaled", active_h, "$0.50/hr", 0.50 * active_h, "Active SLM share (39.0%)"),
        ("active_l4_scaled", active_h, "$0.60/hr", 0.60 * active_h, "Active SLM share (39.0%)"),
        ("active_l4_scaled", active_h, "$0.70/hr", 0.70 * active_h, "Active SLM share (39.0%)"),
        ("owned_gpu_power_only", wall_h, "$0/hr + power", owned_power_cost, "72W L4 @ $0.12/kWh"),
        (
            "serverless_qwen3.5_9b",
            0.0,
            "$0.085/$0.125 per 1M",
            qwen35_cost,
            f"{int(slm_calls)} calls @ {slm_prompt_tok_per_call}/{slm_completion_tok_per_call} tok",
        ),
        (
            "serverless_qwen3_30b_a3b",
            0.0,
            "$0.07/$0.28 per 1M",
            qwen30a3b_cost,
            f"{int(slm_calls)} calls @ {slm_prompt_tok_per_call}/{slm_completion_tok_per_call} tok",
        ),
    ]

    rows: list[dict[str, object]] = []
    for t2_name, t2_in, t2_out, mult, t2_note in tier2_specs:
        pure_api = baselines["pure_api_usd"] * mult
        full_api = baselines["full_api_usd"] * mult
        api_savings = pure_api - full_api
        for mode_name, gpu_h, rate_label, infra_usd, mode_note in hosting_modes:
            tco_usd = full_api + infra_usd
            net_savings = pure_api - tco_usd
            net_pct = (net_savings / pure_api * 100.0) if pure_api > 0 else 0.0
            breakeven = (api_savings / gpu_h) if gpu_h > 0 else float("inf")
            winner = "PyMutRoute" if net_savings > 0 else "Pure-LLM"
            rows.append(
                {
                    "tier2_model": t2_name,
                    "tier2_input_per_m": round(t2_in, 4),
                    "tier2_output_per_m": round(t2_out, 4),
                    "tier2_price_multiplier": round(mult, 4),
                    "tier1_hosting_mode": mode_name,
                    "tier1_gpu_hours": round(gpu_h, 4),
                    "tier1_rate_label": rate_label,
                    "pure_llm_api_usd": round(pure_api, 4),
                    "pymutroute_api_usd": round(full_api, 4),
                    "api_savings_usd": round(api_savings, 4),
                    "tier1_infra_usd": round(infra_usd, 4),
                    "pymutroute_tco_usd": round(tco_usd, 4),
                    "net_tco_savings_usd": round(net_savings, 4),
                    "net_tco_savings_pct": round(net_pct, 2),
                    "breakeven_gpu_rate_usd_per_hr": (
                        "N/A" if not (gpu_h > 0) else round(breakeven, 4)
                    ),
                    "tco_winner": winner,
                    "notes": f"{t2_note}; {mode_note}",
                }
            )
    return rows


def _pick_summary_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Select compact representative rows for LaTeX/Markdown tables (mid $0.60/hr L4 rate)."""
    keep_rates = {
        ("dedicated_l4_wall", "$0.60/hr"),
        ("active_l4_scaled", "$0.60/hr"),
        ("owned_gpu_power_only", "$0/hr + power"),
        ("serverless_qwen3_30b_a3b", "$0.07/$0.28 per 1M"),
    }
    return [
        r for r in rows if (str(r["tier1_hosting_mode"]), str(r["tier1_rate_label"])) in keep_rates
    ]


def write_outputs(
    rows: list[dict[str, object]],
    baselines: dict[str, float],
    *,
    out_csv: Path,
    out_tex: Path,
    out_md: Path,
) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(TCO_FIELDNAMES), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    compact = _pick_summary_rows(rows)
    mode_labels = {
        "dedicated_l4_wall": "Dedicated L4 (6.11 h @ \\$0.60/h)",
        "active_l4_scaled": "Active L4 (2.38 h @ \\$0.60/h)",
        "owned_gpu_power_only": "Owned GPU (power only)",
        "serverless_qwen3_30b_a3b": "Serverless SLM API (30B-A3B)",
    }
    md_mode_labels = {
        "dedicated_l4_wall": "Dedicated L4 (6.11 h @ $0.60/h)",
        "active_l4_scaled": "Active L4 (2.38 h @ $0.60/h)",
        "owned_gpu_power_only": "Owned GPU (power only)",
        "serverless_qwen3_30b_a3b": "Serverless SLM API (30B-A3B)",
    }

    tex_lines = [
        "% Auto-generated by experiments/analysis/analyze_tco.py — do not edit manually.",
        r"\begin{table}[!t]",
        r"\centering",
        (
            r"\caption{Total Cost of Ownership (TCO) Sensitivity Across 60 MultiFileTest Runs "
            f"(Wall-Clock = {baselines['wall_hours']:.2f}\\,h, "
            f"Active SLM = {baselines['slm_active_hours']:.2f}\\,h).}}"
        ),
        r"\label{tab:v3_tco}",
        r"\footnotesize",
        r"\setlength{\tabcolsep}{4.0pt}",
        r"\begin{tabular}{@{}llrrrrrc@{}}",
        r"\toprule",
        (
            r"\textbf{Tier-2 API} & \textbf{Tier-1 Mode} & \textbf{Pure (\$)} & "
            r"\textbf{API Sav.} & \textbf{T1 Infra} & \textbf{Net Sav.} & "
            r"\textbf{B/E (\$/h)} & \textbf{Winner} \\"
        ),
        r"\midrule",
    ]
    for r in compact:
        be_val = r["breakeven_gpu_rate_usd_per_hr"]
        be_str = "---" if be_val == "N/A" else f"{float(str(be_val)):.2f}"
        net_s = float(str(r["net_tco_savings_usd"]))
        net_p = float(str(r["net_tco_savings_pct"]))
        t2_esc = str(r["tier2_model"]).replace("_", r"\_")
        tex_lines.append(
            f"{t2_esc} & {mode_labels[str(r['tier1_hosting_mode'])]} & "
            f"{float(str(r['pure_llm_api_usd'])):.2f} & "
            f"{float(str(r['api_savings_usd'])):.2f} & "
            f"{float(str(r['tier1_infra_usd'])):.2f} & "
            f"{net_s:+.2f} ({net_p:+.1f}\\%) & "
            f"{be_str} & {r['tco_winner']} \\\\"
        )
    tex_lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular}",
            r"\end{table}",
            "",
        ]
    )
    out_tex.parent.mkdir(parents=True, exist_ok=True)
    out_tex.write_text("\n".join(tex_lines), encoding="utf-8")

    api_sav = baselines["pure_api_usd"] - baselines["full_api_usd"]
    md_lines = [
        "# TCO & Break-Even Sensitivity (60 MultiFileTest Runs)",
        "",
        (
            "Derived from `v2_timing_breakdown.csv` "
            f"(wall-clock `{baselines['wall_total_s']:.2f} s` = `{baselines['wall_hours']:.2f} h`, "
            f"SLM additive `{baselines['slm_additive_s']:.2f} s`, "
            f"parallel speedup `{baselines['parallel_speedup']:.2f}x` -> "
            f"active SLM `{baselines['slm_active_hours']:.2f} h`) "
            f"and `v2_rq1_summary.csv` (`v2_full` `${baselines['full_api_usd']:.4f}` "
            f"vs `v2_pure_llm` `${baselines['pure_api_usd']:.4f}`, "
            f"API savings `${api_sav:.4f}`). "
            "Full 45-row matrix (incl. `$0.50` / `$0.70/hr` L4 rates and `qwen3.5-9b`): "
            "`results/summary/v3_tco_sensitivity.csv`."
        ),
        "",
        (
            "| Tier-2 API | Tier-1 Hosting Mode | Pure-LLM ($) | API Savings ($) | "
            "Tier-1 Infra ($) | Net TCO Savings ($) | Break-Even ($/h) | Winner |"
        ),
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for r in compact:
        be_val = r["breakeven_gpu_rate_usd_per_hr"]
        be_str = "N/A" if be_val == "N/A" else f"${float(str(be_val)):.2f}"
        net_s = float(str(r["net_tco_savings_usd"]))
        net_p = float(str(r["net_tco_savings_pct"]))
        md_lines.append(
            f"| {r['tier2_model']} | {md_mode_labels[str(r['tier1_hosting_mode'])]} | "
            f"${float(str(r['pure_llm_api_usd'])):.2f} | "
            f"${float(str(r['api_savings_usd'])):.2f} | "
            f"${float(str(r['tier1_infra_usd'])):.2f} | "
            f"{net_s:+.2f} ({net_p:+.1f}%) | {be_str} | **{r['tco_winner']}** |"
        )
    md_lines.append("")
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(md_lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compute PyMutRoute v3.0 TCO break-even matrix.")
    parser.add_argument(
        "--timing-csv", type=Path, default=REPO_ROOT / "results/summary/v2_timing_breakdown.csv"
    )
    parser.add_argument(
        "--rq1-summary-csv", type=Path, default=REPO_ROOT / "results/summary/v2_rq1_summary.csv"
    )
    parser.add_argument(
        "--rq1-runs-csv", type=Path, default=REPO_ROOT / "results/summary/v2_rq1.csv"
    )
    parser.add_argument(
        "--out-csv", type=Path, default=REPO_ROOT / "results/summary/v3_tco_sensitivity.csv"
    )
    parser.add_argument(
        "--out-tex",
        type=Path,
        default=REPO_ROOT / "results/reproduced_tables/v3_tco_sensitivity.tex",
    )
    parser.add_argument(
        "--out-md", type=Path, default=REPO_ROOT / "results/reproduced_tables/v3_tco_sensitivity.md"
    )
    parser.add_argument("--io-ratio", type=float, default=DEFAULT_INPUT_OUTPUT_RATIO)
    args = parser.parse_args(argv)

    baselines = load_v2_baselines(args.timing_csv, args.rq1_summary_csv, args.rq1_runs_csv)
    rows = compute_tco_rows(baselines, io_ratio=args.io_ratio)
    write_outputs(rows, baselines, out_csv=args.out_csv, out_tex=args.out_tex, out_md=args.out_md)
    print(
        f"[analyze_tco] wall={baselines['wall_hours']:.2f}h, "
        f"active_slm={baselines['slm_active_hours']:.2f}h, "
        f"slm_calls={int(baselines['slm_calls'])}, "
        f"api_savings=${baselines['pure_api_usd'] - baselines['full_api_usd']:.4f} "
        f"-> wrote {len(rows)} rows to {args.out_csv}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
