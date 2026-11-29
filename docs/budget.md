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

## Ước tính chi phí Full Run (từ P1.6 pilot CoverUp)
- Cơ sở đo thực tế trên 3 dự án pilot (`slugify`, `blackjack`, `fuzzywuzzy` = `1,455` LOC, 15 tệp) với `coverup==0.6.3` + `deepseek-v4-pro` (`\$0.27/\$1.10` per 1M tokens): **\$0.0709** (`153,344` tokens, **\$0.00487 / 100 LOC**).
- Ngoại suy sang toàn bộ **20 dự án `MultiFileTest`** (`13,092` LOC, 122 tệp — hệ số LOC = `9.00×`, hệ số số dự án = `6.67×`):
  - **CoverUp 1 lần chạy (20 dự án):** ~**\$0.64** (theo LOC; khoảng an toàn `\$0.50–\$0.80`).
  - **CoverUp × 3 lần chạy (P4.1 RQ1):** ~**\$1.91** (trần an toàn `\$2.40`, chỉ chiếm ~4.8% tổng ngân sách \$50).

> Quy tắc: ước tính > \$2 → hỏi người dùng; ước tính > 30% ngân sách còn lại → dừng & báo (skill experiment-protocol).
