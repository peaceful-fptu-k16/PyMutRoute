# Ngân sách API

**Tổng ngân sách:** \$50 (mục tiêu dùng ≤ \$35, giữ \$15 dự phòng cho rebuttal/journal extension).

## Phân bổ dự kiến
| Phase | Hạng mục | Dự kiến (USD) |
|---|---|---|
| P1 | Pilot CoverUp / Pure-LLM | 3 |
| P2 | Test live + tích hợp E2E | 3 |
| P4 | RQ1 (× 3 lần) | 15 |
| P4 | RQ3 ablation + sensitivity | 8 |
| P4 | Stage-2 classifier trên mẫu gán nhãn | 1 |
| — | Dự phòng | 20 |

## Sổ chi tiêu (cập nhật sau mỗi run có gọi API)
| Ngày | run_id / việc | Tier 1 (USD) | Tier 2 (USD) | Lũy kế (USD) |
|---|---|---|---|---|
| 2026-11-28 | `make check-models` + `20261128-live-smoke-mini_calc` | 0.0000 | 0.0033 | 0.0033 |
| 2026-11-28 | P1.6 `20261128-0745-coverup-pilot-projecttest` (3 dự án pilot + `\$0.0014` probe LiteLLM) | 0.0000 | 0.0723 | 0.0756 |
| 2026-11-28 | Head-to-Head Pilot `20261128-pilot-pymutroute-projecttest` (`full` `\$0.0991` + `llm_only` `\$0.1094` + `slm_only` `\$0.0000` + `\$0.0326` 2 lượt tiền-checkpoint bị timeout 600s & probe) | 0.0000 | 0.2411 | 0.3167 |
| 2026-11-28 | P4.1 Batch 1 (Checkpoint 1: `pynguin` 6/6 + `coverup` 6/6 trên `keras_preprocessing` `\$0.0319`, `stock2` `\$0.0264`, `svm` `\$0.0209`, tái sử dụng 3 pilot + `\$0.0113` lượt `coverup/stock2` bị timeout 600s + `\$0.0001` `check-models`) | 0.0000 | 0.0906 | 0.4073 |
| 2026-11-29 | P4.1 Batch 1 (Checkpoint 2 — dừng sớm phát hiện nút thắt Phase B trên `full/seed_42/slugify`: xong `smart_truncate` `\$0.0090` + `\$0.0128` 2 lượt bị ngắt 600s trên `slugify.slugify`) | 0.0000 | 0.0218 | 0.4291 |
| 2026-11-29 | P4.1 Batch 1 hoàn tất 18/30 tổ hợp `PyMutRoute` (6 dự án đa họ, Seed 42: `full` `\$0.2843` + `\$0.0069` trùng `task-28` trên `slugify` + `llm_only` `\$0.4048` + `slm_only` `\$0.0000`) | 0.0000 | 0.6960 | 1.1251 |
| 2026-11-29 | P4.2 RQ1 Real-Bug Detection (`BugsInPy` 26 bug × 2 phương pháp: `PyMutRoute-full` `\$0.2451` + `CoverUp` `\$0.1417` + `\$0.1458` các lượt gián đoạn/timeout 600s/re-run công bằng + `check-models`) | 0.0000 | 0.5326 | 1.6577 |
| 2026-12-07 | P4.1 Batch 2 hoàn tất 35/35 tổ hợp (7 dự án: `thefuzz`, `tree`, `stock`, `stock3`, `stock4`, `structly`, `uno`, Seed 42: `coverup` `\$0.1877` + `full` `\$0.2494` + `llm_only` `\$0.3386` + `\$0.0046` symbol gián đoạn khi restart + `\$0.0001` `check-models`) | 0.0000 | 0.7805 | 2.4382 |
| 2026-12-07 | P4.1 Batch 3 Checkpoint (28/35 tổ hợp xong — 7 dự án `rlcard`, Seed 42: `pynguin` 7/7 + `coverup` 7/7 `\$0.6135` + `llm_only` 7/7 `\$0.9886` + `full` 7/7 `\$0.8131` + `\$0.0422` lượt partial pre-429 + `\$0.0001` `check-models`; tạm dừng giữa `slm_only` do tunnel Colab rớt; đã chuyển sang khóa DeepSeek dự phòng `\$10`) | 0.0000 | 2.4575 | 4.8957 |
| 2026-12-08 | P4.1 Batch 4 hoàn tất **60/60 tổ hợp** (6 dự án đa họ × 5 phương pháp × Seed 1337 & 2026: `coverup` `\$0.2902` + `llm_only` `\$0.8553` + `full` `\$0.5216` trong CSV [`\$1.6671`], cộng `\$0.0770` chi phí retry/bù symbol trong `llm_calls.jsonl`) | 0.0000 | 1.7441 | 6.6398 |
| 2026-12-08 | P4.1 Batch 5 hoàn tất **70/70 tổ hợp** (7 dự án `structly`, `stock*`, `thefuzz`, `uno`, `tree` × 5 phương pháp × Seed 1337 & 2026: `coverup` `\$0.4118` + `llm_only` `\$0.7104` + `full` `\$0.4509` trong CSV [`\$1.5731`], cộng `\$0.0014` chênh lệch `llm_calls.jsonl`) | 0.0000 | 1.5745 | 8.2143 |
| 2026-12-08 | P4.1 Batch 6 hoàn tất **70/70 tổ hợp** (7 dự án `rlcard` × 5 phương pháp × Seed 1337 & 2026: `coverup` `\$1.2741` + `llm_only` `\$1.9484` + `full` `\$1.6142` trong CSV [`\$4.8367`], cộng `\$0.2094` chi phí retry/bù `MahjongJudger` & `DoudizhuJudger` trong `llm_calls.jsonl`; đã chuyển sang khóa DeepSeek mới ở nửa sau Đợt 6) | 0.0000 | 5.0461 | 13.2604 |
| 2026-12-09 | P4.4 RQ3 Live Component Ablation (`wo_c1`, `wo_c2_s1`, `wo_c2_s2` × 6 dự án Đợt 1 = 18/18 tổ hợp, 252 symbols: CSV `\$0.8898` + retry/resume `llm_calls.jsonl` `\$0.0161`) | 0.0000 | 0.9059 | 14.1663 |
| 2026-12-09 | P4.4 RQ3 Live 6-Point Axial Sensitivity quanh `(k=2, m=1, T=5)` (`k∈{1,3}`, `m=2`, `T∈{3,8}` × 3 dự án = 15 tổ hợp mới + tái sử dụng 3 ô mặc định, `results/summary/rq3_sensitivity.csv`) | 0.0000 | 0.3552 | 14.5215 |
| 2026-12-09 | Live P4.8 (`PredictiveRouterPolicy` × 6 dự án, 84 symbols: `\$0.4168` chốt trong CSV + `\$0.0253` lượt dừng đổi song song `4×2` trong JSONL) + Live P4.9 (`TestSmellRefactorer` + `RegressionGate` dùng SLM 7B Colab, `\$0.0000` API) | 0.0000 | 0.4421 | 14.9636 |

## Ước tính chi phí Full Run (từ P1.6 pilot CoverUp)
- Cơ sở đo thực tế trên 3 dự án pilot (`slugify`, `blackjack`, `fuzzywuzzy` = `1,455` LOC, 15 tệp) với `coverup==0.6.3` + `deepseek-v4-pro` (`\$0.27/\$1.10` per 1M tokens): **\$0.0709** (`153,344` tokens, **\$0.00487 / 100 LOC**).
- Ngoại suy sang toàn bộ **20 dự án `MultiFileTest`** (`13,092` LOC, 122 tệp — hệ số LOC = `9.00×`, hệ số số dự án = `6.67×`):
  - **CoverUp 1 lần chạy (20 dự án):** ~**\$0.64** (theo LOC; khoảng an toàn `\$0.50–\$0.80`).
  - **CoverUp × 3 lần chạy (P4.1 RQ1):** ~**\$1.91** (trần an toàn `\$2.40`, chỉ chiếm ~4.8% tổng ngân sách \$50).

> Quy tắc: ước tính > \$2 → hỏi người dùng; ước tính > 30% ngân sách còn lại → dừng & báo (skill experiment-protocol).
