# P4.0 — Kế hoạch Thực nghiệm & Ước tính Chi phí Thực tế (Phase 4)

> **Trạng thái:** Chờ người dùng duyệt trước khi mở khóa chạy API thật (P0.6).  
> **Ngày lập:** 2026-11-28 · **Chi phí phát sinh khi lập kế hoạch:** \$0.00 (quét tĩnh AST/Call-Graph bằng `estimate_project_cost` trên 20 dự án ProjectTest).  
> **Ngân sách trần (`docs/budget.md`):** \$50.00 (mục tiêu sử dụng ≤ \$35.00, giữ \$15.00 dự phòng cho rebuttal / journal extension).  
> **Benchmark commit pinned (`experiments/benchmarks.lock`):** `ProjectTest` @ `a893144b017c44e9a042d605a04baa447f525433` · `BugsInPy` 26 bugs đã kiểm chứng (`experiments/bugs/selected_bugs.csv`).

---

## 1. Kết quả quét thực tế 20 dự án Python (ProjectTest)

Quét tĩnh toàn bộ 20 dự án trong `third_party/ProjectTest/dataset/Python/` bằng `pymutroute.cli.app.estimate_project_cost` (`avg_rounds=3`, `escalation_rate=0.25`, `max_context_tokens=4096`, `completion_cap=600`, `prompt_overhead=250`).

| # | Dự án | Họ (Family) | Modules | Symbols | Mean Ctx Sliced (tok) | Mean Ctx Unsliced (tok) | Giảm Prompt (%) | `full` 1 lần (GPT-4o, \$) | `wo_c1` 1 lần (GPT-4o, \$) | `llm_only` 1 lần (GPT-4o, \$) | `full` 1 lần (DeepSeek, \$) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `blackjack`\* | rlcard | 6 | 30 | 232.0 | 931.0 | 59.2% | 0.1621 | 0.2014 | 0.6484 | 0.0178 |
| 2 | `bridge` | rlcard | 11 | 105 | 217.5 | 1026.2 | 63.4% | 0.5645 | 0.7238 | 2.2582 | 0.0619 |
| 3 | `doudizhu` | rlcard | 8 | 61 | 332.9 | 1647.6 | 69.3% | 0.3412 | 0.4915 | 1.3647 | 0.0374 |
| 4 | `fuzzywuzzy`\* | string | 6 | 42 | 308.0 | 1419.0 | 66.6% | 0.2329 | 0.3204 | 0.9318 | 0.0255 |
| 5 | `gin_rummy` | rlcard | 14 | 144 | 302.7 | 1250.8 | 63.2% | 0.7972 | 1.0532 | 3.1889 | 0.0874 |
| 6 | `keras_preprocessing`\* | ml/array | 3 | 29 | 501.4 | 3826.3 | 81.6% | 0.1714 | 0.3522 | 0.6854 | 0.0188 |
| 7 | `leducholdem` | rlcard | 8 | 52 | 258.0 | 1869.8 | 76.0% | 0.2835 | 0.4407 | 1.1341 | 0.0311 |
| 8 | `limitholdem` | rlcard | 8 | 71 | 348.7 | 2462.3 | 77.9% | 0.3992 | 0.6806 | 1.5968 | 0.0438 |
| 9 | `mahjong` | rlcard | 8 | 44 | 259.6 | 998.8 | 59.2% | 0.2400 | 0.3010 | 0.9602 | 0.0263 |
| 10 | `nolimitholdem` | rlcard | 8 | 87 | 351.0 | 2947.1 | 81.2% | 0.4895 | 0.9130 | 1.9581 | 0.0537 |
| 11 | `slugify` | text | 3 | 3 | 524.3 | 1130.3 | 43.9% | 0.0179 | 0.0213 | 0.0714 | 0.0020 |
| 12 | `stock` | finance | 3 | 30 | 107.6 | 683.8 | 61.7% | 0.1551 | 0.1875 | 0.6205 | 0.0170 |
| 13 | `stock2`\* | finance | 5 | 55 | 75.4 | 630.5 | 63.0% | 0.2811 | 0.3383 | 1.1242 | 0.0308 |
| 14 | `stock3` | finance | 4 | 39 | 87.2 | 685.8 | 64.0% | 0.2002 | 0.2439 | 0.8006 | 0.0219 |
| 15 | `stock4` | finance | 4 | 50 | 74.3 | 696.7 | 65.7% | 0.2554 | 0.3138 | 1.0216 | 0.0280 |
| 16 | `structly` | data | 6 | 57 | 77.1 | 642.7 | 63.4% | 0.2915 | 0.3519 | 1.1658 | 0.0320 |
| 17 | `svm`\* | scientific | 4 | 26 | 174.0 | 578.8 | 48.9% | 0.1377 | 0.1574 | 0.5507 | 0.0151 |
| 18 | `thefuzz` | string | 3 | 13 | 248.4 | 1087.4 | 62.7% | 0.0706 | 0.0911 | 0.2826 | 0.0077 |
| 19 | `tree` | algo | 2 | 17 | 284.6 | 1027.3 | 58.1% | 0.0935 | 0.1172 | 0.3742 | 0.0103 |
| 20 | `uno` | rlcard | 8 | 42 | 240.0 | 1042.9 | 62.1% | 0.2276 | 0.2908 | 0.9104 | 0.0250 |
| **Tổng** | **20 dự án** | **8 họ** | **122** | **997** | **248.3** (weighted) | **1,467.2** (weighted) | **70.2%** | **\$5.4121** | **\$7.5910** | **\$21.6486** | **\$0.5935** |

\* **Tập con đại diện 5 dự án khác họ** (`Subset-5`: `blackjack`, `fuzzywuzzy`, `keras_preprocessing`, `stock2`, `svm`) — gồm 24 module, **182 symbols** (18.3% tổng số symbol), giảm prompt C1 đạt **69.8%** (tương đồng chặt với toàn tập 70.2%).

**Điểm nổi bật từ quét thực tế (chi phí \$0):**
- Tổng không gian thực nghiệm trên ProjectTest: **122 module**, **997 testable symbols**.
- **C1 Call-Graph Slicing** cắt tổng prompt token từ **4,967,256** xuống **1,481,031** (giảm **70.2%** prompt token, tương đương tiết kiệm **28.7%** tổng chi phí USD ngay ở chế độ cascaded 25%).
- Tổng completion token ước tính (3 vòng/symbol, cap 600 tok/lần): **1,794,600 tokens**.

---

## 2. Ma trận Thực nghiệm (Cấu hình × Benchmark × Số lần lặp)

Cố định cho mọi lần chạy LLM: `temperature=0.2`, 3 seed `{42, 1337, 2026}`, ghi nhận model ID + ngày chạy + `llm_calls.jsonl`.

| Hạng mục | Benchmark | Cấu hình / Công cụ | Số lần lặp (Seeds) | Mục tiêu RQ |
|---|---|---|---:|---|
| **P4.1 (RQ1)** | ProjectTest (20 dự án, 997 symbols) | `full`, `slm_only`, `llm_only`, `coverup`, `pynguin` | 3 (`42, 1337, 2026`) | RQ1 Hiệu quả + RQ2 Chi phí |
| **P4.1b (RQ1)** | CoverUp subset (5 dự án đại diện) | `full` vs `coverup` (head-to-head) | 3 (`42, 1337, 2026`) | RQ1 So sánh trực tiếp CoverUp |
| **P4.2 (RQ1)** | BugsInPy (26 bug / 6 dự án đã xác minh) | `full`, `slm_only`, `llm_only`, `pynguin` | 3 (`42, 1337, 2026`) | RQ1 Real-bug detection |
| **P4.4a (RQ3)** | ProjectTest (20 dự án) | `wo_c1`, `wo_c2_s1`, `wo_c2_s2` (so với `full`, `slm_only`, `llm_only`) | 3 (`42, 1337, 2026`) | RQ3 Ablation C1/C2/C3 |
| **P4.4b (RQ3)** | `Subset-5` (5 dự án khác họ, 182 symbols) | Lưới sensitivity $k \in \{1,2,3\} \times m \in \{1,2\} \times T \in \{2,4,6\}$ (18 cấu hình) | 1 (hoặc 3 nếu dùng DeepSeek) | RQ3 Sensitivity heatmap |
| **P4.5 (C2)** | Mẫu phân tầng 150–200 surviving mutants | Stage-1 AST + Stage-2 SLM classifier vs nhãn người | 1 | C2 Precision/Recall/F1 + Cohen's κ |
| **P4.6 (RQ4)** | Tất cả symbol FAIL ở `full` & `llm_only` | Phân loại thủ công taxonomy lỗi (0 USD) | — | RQ4 Failure analysis |

---

## 3. Ước tính Chi phí USD chi tiết theo Cấu hình & Đối chiếu Ngân sách \$50

### 3.1. Bảng giá tham chiếu (`src/pymutroute/models/pricing.py`)
- **Tier 1 SLM (`qwen2.5-coder:7b-instruct` qua Ollama/vLLM/Colab):** \$0.00 / 1M tokens.
- **Tier 2 LLM — các lựa chọn API:**
  - `gpt-4o`: \$2.50 input / \$10.00 output per 1M tokens.
  - `gpt-4.1`: \$2.00 input / \$8.00 output per 1M tokens.
  - `gpt-4.1-mini`: \$0.40 input / \$1.60 output per 1M tokens.
  - `deepseek-chat`: \$0.27 input / \$1.10 output per 1M tokens.
  - `gpt-4o-mini`: \$0.15 input / \$0.60 output per 1M tokens.

### 3.2. Chi phí từng cấu hình (trên 20 dự án ProjectTest & trên `Subset-5`)

| Cấu hình | Phạm vi | Số lần lặp | GPT-4o (USD) | GPT-4.1-mini (USD) | DeepSeek-chat (USD) | Ghi chú |
|---|---|---:|---:|---:|---:|---|
| `pynguin` | 20 dự án | 3 | 0.00 | 0.00 | 0.00 | Local Docker |
| `slm_only` | 20 dự án | 3 | 0.00 | 0.00 | 0.00 | Tier 1 SLM local/Colab |
| `full` (C1+C2+C3, 25% esc.) | 20 dự án | 3 | **16.24** | **2.60** | **1.78** | \$5.41 / \$0.87 / \$0.59 mỗi lần |
| `llm_only` (100% Tier 2) | 20 dự án | 3 | **64.95** | **10.39** | **7.12** | Vượt trần nếu dùng GPT-4o full |
| `coverup` (baseline LLM) | 20 dự án | 3 | ~64.95 | ~10.39 | ~7.12 | Tương đương `llm_only` |
| `wo_c1` (no slicing, 25% esc.) | 20 dự án | 3 | **22.77** | **3.64** | **2.49** | Prompt tăng ×3.35 |
| `wo_c2_s1` (+15% vòng mutant) | 20 dự án | 3 | ~18.67 | ~2.99 | ~2.05 | Không lọc AST Stage 1 |
| `wo_c2_s2` (+10% vòng mutant) | 20 dự án | 3 | ~17.86 | ~2.86 | ~1.96 | Không lọc SLM Stage 2 |
| Lưới sensitivity (18 điểm) | 20 dự án (naive) | 1 | ~97.42 | ~15.59 | ~10.68 | Không khuyến nghị chạy 20 dự án |
| Lưới sensitivity (18 điểm) | **`Subset-5`** | 1 | ~17.73 | **2.84** | **1.94** | 182 symbols, 5 họ khác nhau |
| P4.2 BugsInPy (26 bug, ~35 sym) | 26 bugs × 4 configs | 3 | ~5.80 | ~0.93 | **~0.64** | Chỉ target file thay đổi |
| P4.5 Stage-2 trên 200 mutant | 200 mẫu | 1 | 0.00 | 0.00 | 0.00 | Tier 1 SLM (local) |

### 3.3. Đối chiếu với trần ngân sách \$50 & Đề xuất tối ưu

> [!WARNING]
> **Cảnh báo ngân sách (theo `pymutroute-experiment-protocol`):** Nếu chạy toàn bộ ma trận bằng `gpt-4o` (mặc định trong `default.yaml`), riêng `llm_only` × 3 lần đã tốn **\$64.95** (> 100% ngân sách \$50) và toàn bộ ma trận lên tới **~\$228–\$308**. Do đó **KHÔNG ĐƯỢC chạy full ma trận với GPT-4o**.

So sánh 3 phương án tuân thủ chặt ngân sách \$50:

| Phương án | Mô tả | Tổng chi phí dự kiến | So với mục tiêu \$35 / trần \$50 | Đánh giá khoa học |
|---|---|---:|---|---|
| **Phương án A (Khuyến nghị ⭐)** | Dùng **`deepseek-chat`** (\$0.27/\$1.10) làm Tier 2 chính cho toàn bộ 20 dự án × 3 lần (RQ1 + RQ3 ablation + BugsInPy) + lưới sensitivity 18 điểm trên `Subset-5` × 3 lần + **kiểm chứng chéo bằng `gpt-4o`** trên `Subset-5` (`full` vs `llm_only`, 1 lần, \$4.93). | **~\$31.86** (\$26.93 + \$4.93) | ✅ Dưới mục tiêu \$35 (dự phòng **\$18.14**) | **Tốt nhất:** đủ 20 dự án × 3 seed cho kiểm định Wilcoxon/Â12 mạnh, đồng thời có đối chứng 2 frontier LLM (`deepseek-chat` + `gpt-4o`) cho Threats to Validity. |
| **Phương án B** | Dùng **`gpt-4.1-mini`** (\$0.40/\$1.60) làm Tier 2 chính cho toàn bộ 20 dự án × 3 lần + lưới sensitivity 18 điểm trên `Subset-5` × 1 lần. | **~\$36.64** | ⚠️ Gần mục tiêu \$35 (dự phòng **\$13.36**) | Tốt, thuộc họ OpenAI, nhưng chi phí cao hơn Phương án A và không còn dư cho đối chứng `gpt-4o`. |
| **Phương án C** | Giữ **`gpt-4o`** làm Tier 2 nhưng thu hẹp `llm_only`, `coverup`, ablation (`wo_c1`, `wo_c2_*`) và sensitivity xuống `Subset-5` (5 dự án). | **~\$42.50** | ⚠️ Sát trần \$50 (dự phòng **\$7.50**) | Không khuyến nghị: chỉ có $n=5$ dự án cho so sánh cặp với `llm_only`/`coverup` → không đủ lực thống kê Wilcoxon ($p_{\min} = 0.0625 > 0.05$). |

**Khuyến nghị chốt:** Chọn **Phương án A** (`deepseek-chat` Tier 2 chính + `gpt-4o` cross-model validation trên `Subset-5`), luôn chạy **pilot 3 dự án** (`blackjack`, `fuzzywuzzy`, `slugify` — 75 symbols, chi phí pilot ~\$0.05 với `deepseek-chat` hoặc ~\$0.41 với `gpt-4o`) trước khi bấm chạy full 20 dự án.

---

## 4. Lộ trình chạy đề xuất (sau khi P0.6 sẵn sàng)

1. **Bước 0 — Pilot kiểm chuẩn (~\$0.50):** Chạy 3 dự án pilot (`blackjack`, `fuzzywuzzy`, `slugify`) với `full` và `llm_only` (1 seed), đo tỷ lệ leo thang thực tế và chi phí/symbol thực tế; cập nhật lại bảng ước tính nếu lệch > 20%.
2. **Bước 1 — P4.1 RQ1 trên 20 dự án × 3 seeds:** Chạy lần lượt `pynguin` (\$0) → `slm_only` (\$0) → `full` → `llm_only` → `coverup`. Ghi log sau mỗi đợt vào `docs/experiment_log.md` và `docs/budget.md`.
3. **Bước 2 — P4.2 BugsInPy (26 bugs × 3 seeds):** Chạy kiểm tra phát hiện bug thật (PASS trên fixed, FAIL trên buggy).
4. **Bước 3 — P4.4 RQ3 Ablation + Sensitivity:** Chạy `wo_c1`, `wo_c2_s1`, `wo_c2_s2` (20 dự án × 3 seeds) và lưới $k \times m \times T$ trên `Subset-5`.
5. **Bước 4 — P4.5 Gán nhãn 150–200 mutant:** Rút mẫu phân tầng bằng `experiments/labels/label_mutants.py`, gán nhãn thủ công (2 người nếu có) → tính Precision/Recall/F1 + Cohen's κ.
6. **Bước 5 — P4.3, P4.6, P4.7 Phân tích & Sinh bảng/hình:** Chạy `experiments/analysis/pareto.py` và `experiments/analysis/make_tables.py` sinh `paper/tables/*.tex`, `thesis/tables/*.md`, đồ thị Pareto, kiểm định Wilcoxon + Â12.

---

## 5. Checklist duyệt của Người dùng trước khi mở khóa chạy API thật

- [ ] **P0.6 sẵn sàng:** Đã cấu hình `.env` cho Tier 1 SLM (`PMR_SLM_BASE_URL`, `PMR_SLM_MODEL`) và Tier 2 LLM (`PMR_LLM_BASE_URL`, `PMR_LLM_MODEL`, `PMR_LLM_API_KEY`).
- [ ] **Chọn Phương án ngân sách:** Xác nhận chọn **Phương án A** (`deepseek-chat` chính + `gpt-4o` trên `Subset-5`, ~\$31.86) hay Phương án B / C.
- [ ] **Phê duyệt chạy Pilot (\$0.50):** Đồng ý chạy bước 0 trên 3 dự án pilot trước để đo chi phí thực tế.
- [ ] **Phê duyệt trần chi tiêu từng đợt:** Xác nhận quy tắc dừng cứng nếu ước tính bất kỳ đợt nào vượt 30% ngân sách còn lại (`docs/budget.md`).
- [ ] **Xác nhận người gán nhãn P4.5:** Có người gán nhãn thứ 2 để tính Cohen's κ hay chỉ 1 người (ghi rõ trong Threats to Validity).
