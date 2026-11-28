---
name: pymutroute-experiment-protocol
description: Giao thức thực nghiệm của PyMutRoute — benchmark, baseline, metric, số lần lặp, kiểm định thống kê, ghi log chi phí, cấu trúc results, ablation/sensitivity, gán nhãn equivalent mutant. Dùng khi cài benchmark, chạy baseline, chạy thực nghiệm RQ1–RQ4 hoặc phân tích số liệu.
---

# Giao thức thực nghiệm

## Nguyên tắc
- **Không có log = không có kết quả.** Mọi số liệu trong paper/đề án phải truy được về `results/<run_id>/`.
- Chạy thử trên **pilot subset** (2–3 dự án) trước khi chạy full để ước tính chi phí; nếu ước tính vượt 30% ngân sách còn lại → dừng, báo người dùng.
- Cố định: `temperature=0` (hoặc 0.2 nếu cần đa dạng, ghi rõ), seed, phiên bản model (ghi model id + ngày), phiên bản benchmark (commit hash).

## Benchmarks
| Tập | Dùng cho | Ghi chú |
|---|---|---|
| ProjectTest/MultiFileTest (Python, 20 dự án) | RQ1–RQ3 | đa tệp; ghi commit hash |
| CoverUp benchmark subset | so sánh head-to-head CoverUp/CodaMosa | dùng cùng module list với paper gốc |
| BugsInPy / SWT-bench (20–30 bug) | RQ1 real-bug detection | test phải FAIL trên buggy, PASS trên fixed |

## Baselines
Pynguin · CoverUp (cùng LLM tier 2 nếu có thể) · Pure-SLM · Pure-LLM. Cấu hình baseline ghi trong `experiments/configs/`.

## Metrics
- Hiệu quả: pass rate, line cov, branch cov, mutation score (= killed / (total − equivalent đã xác nhận)), real-bug detection rate.
- Chi phí: prompt/completion tokens theo tier, USD, wall-clock, % task SLM tự giải, số lần escalate.
- Bộ lọc C2: precision/recall/F1 trên 150–200 mutant gán nhãn thủ công (2 người gán nếu được → báo Cohen's κ).

## Lặp & thống kê
- ≥ 3 lần chạy với LLM (báo mean ± std).
- So sánh cặp per-project: Wilcoxon signed-rank (α=0.05) + effect size Vargha–Delaney Â12.
- Pareto frontier: cost (USD) vs mutation score cho mọi cấu hình.

## Ablation & sensitivity (RQ3)
Full · w/o C1 (ngữ cảnh = cả file) · w/o C2 stage1 · w/o C2 stage2 · w/o C3 (slm_only, llm_only). Quét k∈{1,2,3}, m∈{1,2}, T∈{3 mức}.

## Cấu trúc lưu trữ
```
results/<run_id>/            # run_id = YYYYMMDD-HHMM-<config>-<benchmark>
  config.yaml   llm_calls.jsonl   metrics.json   per_project.csv   stdout.log
```
`results/` lớn → không commit raw; commit `metrics.json` + bảng tổng hợp; raw nén lên Zenodo khi nộp bài.

## Ghi nhật ký
Mỗi run thêm vào `docs/experiment_log.md`: ngày · run_id · mục đích · config · chi phí · kết quả chính · bất thường.

## Threats to validity cần theo dõi
Data contamination (ngày phát hành benchmark vs cutoff model) · non-determinism · flaky test · timeout mutmut · khác biệt môi trường Python.
