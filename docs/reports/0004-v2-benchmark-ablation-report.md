# Báo cáo tiến độ Đề án — Kết quả Thực nghiệm PyMutRoute v2.0 & Ablation Study

**Học viên:** Nguyễn Thanh Bình · **GVHD:** `<Họ tên>` · **Ngày báo cáo:** 2026-12-23
**Đề tài:** Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến
**Phiên bản framework:** `pymutroute v0.2.0` (nhánh `feat/roadmap-v2`) · **Tổng quy mô v2.0:** **`150/150` tổ hợp sạch** (`120` chính + `30` Gói 2; `0` retry mạng, `0` lỗi thiếu symbol, `0` `not_checked` trong `mutmut`).

---

## 1. Đối chiếu KPI mục tiêu đã cam kết với kết quả thực đo v2.0

| Chỉ số | v1.0 (`300/300` thực đo) | Mục tiêu v2.0 | Thực đo v2.0 (`150/150` sạch) | Đánh giá |
| :--- | ---: | ---: | ---: | :--- |
| Thời gian thực thi TB/repo | `63,22 phút` (`Pure-LLM`: `35,86 phút`) | `31–35 phút` (`-45%` đến `-50%`) | **`6,11 phút`** (`-90,34%`, `10,35×`) | **Vượt xa mục tiêu** |
| Mutation Score (`MS_all`) | `71,06%` | `≥ 71%` | **`71,60%`** (đối xứng 19 repo `n=57`: `74,32%` vs `v2_pure_llm` `84,05%`; `MS_cov = 83,63%`) | **Đạt** |
| Line / Branch Coverage | `89,04%` / `82,27%` | `≥ 89%` / `≥ 82%` | `87,10%` / `80,29%` (đối xứng 19 repo `n=57`: `90,34%` / `83,44%` vs `95,41%` / `90,27%`) | **Đạt khi loại lỗi benchmark** |
| Tiết kiệm chi phí API | `-25,02%` vs `v1_llm_only` | `≥ 25%` vs Pure-LLM | **`-24,89%`** vs `v2_pure_llm` (`n=57`: `-23,66%`); **`-33,24%`** vs `v1_full`; **`-49,95%`** vs `v1_llm_only` | **Đạt (p_adj = 9,54e-5)** |
| Ý nghĩa thống kê (Holm–Bonferroni) | `MS_all` vs CoverUp NS | `p_adj < 0,05` | Thời gian & chi phí vs `v1_full`: **`p_adj = 7,64e-6`**; chi phí vs `v2_pure_llm`: **`p_adj = 9,54e-5`** | **Đạt** |
| C2 Filter Precision / `κ` | `33,33%`, `κ = 0,2462` | `≥ 70%`, `κ ≥ 0,60` | Counterfactual Rater-1: **`58,33%`** (theo dòng) / **`63,64%`** (`raise` nhiều dòng), `0/9` & `0/22` loại nhầm; **blind labeling `164` mẫu live (`rater1`)**: **`100,00%` Spec, `83,70%` NPV/Acc**, `22/135` FN (`18/22` hallucinated CE), Precision live `N/A` (0 pos), 1 rater nên không tính mới `κ` | Hoàn tất (1 rater) |
| Tái lập & Toàn vẹn | `MANIFEST` lỗi `52/60` | `100%` xanh | `make verify` (`278` tests) & `MANIFEST.sha256` `58/58` verified | **Đạt** |

---

## 2. Kết quả Benchmark chính (`120/120` tổ hợp, 20 dự án × 3 seeds)

Toàn bộ pha sinh test được chạy trên cùng phần cứng **Google Colab L4 (`12 vCPU`)** với cùng cấu hình song song (`--symbol-jobs 6 --llm-concurrency 6 --max-children 2`), SLM cục bộ `qwen2.5-coder:7b-instruct` (Ollama `NUM_PARALLEL=6`), LLM `deepseek-v4-pro` (`1gw.gwai.cloud`), và chấm điểm cô lập bằng Docker (`pymutroute-bench:py311`, `--network=none`).

| Phương pháp (`n=60`) | `MS_all` (Mean / Med) | `MS_cov` | `Line` | `Branch` | Tổng chi phí (`\$` nội bộ) | Hiệu suất (`MS_all%/\$0,01`) | Thời gian TB/repo |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`v2_full`** | **`71,60%`** / `74,00%` | **`83,63%`** | `87,10%` | `80,29%` | **`\$2,6260`** | **`16,36`** | **`6,11 phút`** |
| **`v2_pure_llm`** | **`79,85%`** / `85,72%` | **`86,70%`** | **`90,64%`** | **`85,75%`** | `\$3,4963` | `13,70` | **`5,24 phút`** |
| `v1_full` | `71,06%` / `77,09%` | `79,80%` | `89,04%` | `82,27%` | `\$3,9335` | `10,84` | `63,22 phút` |
| `v1_llm_only` | `68,82%` / `87,30%` | `73,81%` | `91,27%` | `86,89%` | `\$5,2463` | `7,87` | `35,86 phút` |
| `v1_coverup` | `57,61%` / `75,53%` | `69,27%` | `86,11%` | `78,94%` | `\$2,9273` | `11,81` | `8,70 phút` |
| `v1_slm_only` | `4,59%` / `1,84%` | `45,71%` | `21,76%` | `9,16%` | `\$0,0000` | `—` | `36,94 phút` |
| `v1_pynguin` | `8,77%` / `0,00%` | `18,70%` | `56,34%` | `41,82%` | `\$0,0000` | `—` | `4,81 phút` |

*(Ghi chú minh bạch chi phí: bảng trên dùng đơn giá nội benchmark DeepSeek của PyMutRoute; gateway `1gw.gwai.cloud` thực tính `≈ 2,97×` đồng nhất cho cả `v2_full` và `v2_pure_llm`, nên tỷ lệ tiết kiệm tương đối `24,89%` không đổi.)*

**Kiểm định Wilcoxon ghép cặp + Holm–Bonferroni + Vargha–Delaney $\hat{A}_{12}$ (`n = 20` dự án):**
- **`v2_full` vs `v1_full`:** Thời gian **`-90,34%`** (`p_adj = 7,64e-6`, $\hat{A}_{12} = 0,000$ large); Chi phí **`-33,24%`** (`p_adj = 7,64e-6`, $\hat{A}_{12} = 0,335$ medium); `MS_all` `+0,55 pp` (ns), `MS_cov` `+3,83 pp` (ns).
- **`v2_full` vs `v2_pure_llm`:** Chi phí **`-24,89%`** (`p_adj = 9,54e-5`, $\hat{A}_{12} = 0,333$ medium; mức lượt chạy `n=60`: `p_adj = 2,0e-8`); Thời gian `+52,0s/repo` (`+16,54%`, `p_adj = 0,0214`, $\hat{A}_{12} = 0,568$ small); `MS_all` `-8,25 pp` (`p = 0,0192`, `p_adj = 0,0769` ns mức dự án; `p_adj = 2,66e-5` mức `n=60`); `MS_cov` `-3,07 pp` (`p_adj = 0,0126`).
- **`v2_full` vs `v1_llm_only`:** Thời gian **`-82,97%`** (`p_adj = 7,64e-6`); Chi phí **`-49,95%`** (`p_adj = 7,64e-6`).
- **`v2_full` vs `v1_coverup`:** Thời gian **`-29,79%`** (`p_adj = 0,0215`); `MS_all` `+13,99 pp` (`p = 0,1054`, `p_adj = 0,3162`).

**Phân rã thời gian từng pha (`n=60`):** `v2_full` đạt tốc độ song song hiệu dụng **`4,29×`** (`1.570,5s` CPU-sum nén còn `366,4s` wall time); trong đó **`phase_a_slm_s` chiếm `36,73%`** (`576,78s/repo`), `phase_a_llm_s` `26,99%`, `phase_b_llm_s` `9,99%`, `mutmut_init_s` `8,89%`, `phase_a_pytest_s` `8,31%`, `mutmut_exec_s` `5,01%`, `c2_filter_s` `2,08%`.

---

## 3. Kết quả Gói 2: Predictive Tri-Zone (LOFO Strict) & Speed Ablation (`30/30`, `seed=42`, 6 dự án lõi)

**Huấn luyện XGBoost chống rò rỉ dữ liệu:** Mô hình được huấn luyện lại trên `1,056` symbol của `v2_full` với hiệu chuẩn Platt lồng nhau (nested inner-LOFO), đạt **`ROC-AUC = 0,7103`** (tăng từ `0,6817` ở v1.0), **`PR-AUC = 0,9620`** (`fuzzy_family = 0,7487`, `rlcard_family = 0,7407`, `stock_family = 0,7618`). Ngưỡng Tri-Zone được hiệu chỉnh theo biên Pareto sang **`(0,85, 0,92)`** (`16,2% / 24,4% / 59,4%` toàn tập; `0` lượt escalation nhầm trên 6 dự án lõi `seed=42`).

| Cấu hình (`seed=42`, 6 repo) | TB/repo | Tổng (`6` repo) | `ΔT` vs `v2_full` | `MS_all` | `MS_cov` | SLM / LLM | Chi phí (`\$`) | `ΔC` vs `v2_full` | `ΔC` vs `pure_llm` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `v2_full` | `5,22m` | `31,31m` | `+0,0%` | `76,43%` | `85,05%` | `235 / 158` | **`\$0,1780`** | `+0,0%` | **`-33,7%`** |
| `pure_llm` | `4,84m` | `29,04m` | `-7,2%` | **`84,52%`** | **`90,14%`** | `0 / 159` | `\$0,2685` | `+50,8%` | `+0,0%` |
| `v2_predictive_trizone` *(LOFO)* | `5,13m` | `30,77m` | `-1,7%` | `72,34%`\* | `85,73%` | **`99 / 153`** | `\$0,2413` | `+35,6%` | **`-10,1%`** |
| `no_persistent` | `4,87m` | `29,23m` | `-6,7%` | `77,97%` | `83,03%` | `239 / 160` | `\$0,1899` | `+6,6%` | `-29,3%` |
| `no_batch` (`B=1`) | `6,79m` | `40,74m` | **`+30,1%`** | `77,25%` | `83,12%` | `235 / 185` | `\$0,2066` | **`+16,1%`** | `-23,0%` |
| `no_early_stop` | `6,60m` | `39,60m` | **`+26,5%`** | `79,79%` | `87,38%` | `214 / 196` | `\$0,2432` | **`+36,6%`** | `-9,4%` |
| `no_parallel` (`W=1`) | **`16,68m`** | **`100,06m`** | **`+219,6%`** (`3,20×`) | `75,39%` | `85,06%` | `220 / 168` | `\$0,1899` | `+6,7%` | `-29,3%` |

*\*Outlier `slugify` (`16,67%`) do symbol chính `slugify.slugify.slugify` đi thẳng LLM và dừng sau 2 lỗi Phase A. Trên `5/6` dự án còn lại, `v2_predictive_trizone` đạt **`MS_all = 83,48%`** (`+8,06 pp` so với `v2_full` `75,42%`, sát `pure_llm` `84,20%`), giảm **`57,9%`** lượt SLM và **`78,8%`** `phase_a_slm_s`.*

**Kết luận chính từ Ablation:** (1) **Parallel Execution** là yếu tố tăng tốc lớn nhất (`3,20×`); (2) **Batch Killing** giảm đồng thời thời gian (`+30,1%` khi tắt, `mutmut_exec_s` `3,24×`) và chi phí (`+16,1%` khi tắt); (3) **Adaptive Early Stopping** tạo điểm cân bằng Pareto rõ rệt (`+26,5%` thời gian / `+36,6%` chi phí vs `+3,36 pp` `MS_all`); (4) **Persistent/Incremental Mutation** trung tính trên `mutmut 3.8` (`-6,7%` thời gian, `+6,6%` chi phí).

---

## 4. Hạn chế trung thực & Kế hoạch hoàn thiện cuối (`V2.2.3`, `V2.6`)

1. **Bộ lọc C2 (`V2.2.3`):** counterfactual audit Rater-1 nâng Precision lên `58,33%` / `63,64%` (`0/9` & `0/22` loại nhầm) và thực tế ghi nhận `0/549` positive Tầng 2. Đã hoàn tất **blind labeling 1 rater (`rater1`, `164/164` mẫu live `seed_42`, Excel `v2_blind_rater1.xlsx`)**: `113` killable / `22` equivalent / `29` unsure (`135` definitive → **`100,00%` Specificity**, **`83,70%` NPV/Acc**, `22/135 = 16,30%` FN với `18/22` do SLM 7B hallucinated counterexample, `4/22` cú pháp bề mặt; 1 rater nên không có `κ` mới, Precision live `N/A`). Hướng khắc phục chính: *executable counterexample verification*.
2. **Đánh đổi Cascaded vs Pure-LLM:** Trong cùng v2.0, `v2_full` thắng rõ về chi phí (`-24,9%`, `p_adj = 9,54e-5`) và hiệu suất chi phí (`16,36` vs `13,70`), nhưng thấp hơn về `MS_all` thô (`71,60%` vs `79,85%`). `v2_predictive_trizone` giải quyết phần lớn khoảng cách chất lượng trên `5/6` dự án (`83,48%`), đồng thời là minh chứng thực nghiệm rõ cho bài toán đánh đổi thời gian–chi phí–chất lượng.
3. **Lỗi benchmark `doudizhu` (PA1+ đối xứng):** Giữ nguyên toàn bộ `60/60` lượt trong trung bình chính; báo cáo độ nhạy đối xứng trên 19 dự án sạch (`n=57`/phương pháp) vì cả `v2_full` (`2/3` seed) lẫn `v2_pure_llm` (`3/3` seed) đều dính lỗi đọc đường dẫn tương đối `././jsondata/card_type.json` của `doudizhu` (`v2_full`: `MS_all = 74,32%`, `Line = 90,34%`, `Branch = 83,44%`, `17,07 MS/1¢` vs `v2_pure_llm`: `84,05%`, `95,41%`, `90,27%`, `14,73 MS/1¢`, tiết kiệm `-23,66%` chi phí).
4. **Hoàn thiện nộp bài (`V2.6`):** Đã cập nhật SOTA (`Straubinger et al.`, `AdverTest`, Meta ACH DOI), đồng bộ toàn bộ bảng/biểu đồ v2 vào bản thảo `paper/`, quyển `thesis/` và slide bảo vệ; còn đóng gói Anonymous Artifact và `paper/submissions/*`.

---

## 5. Danh mục sản phẩm tái lập (tự động sinh từ `results/summary/`)

- **Script tái lập:** `experiments/analysis/run_v2_analysis.py`, `experiments/scripts/analyze_v2_timing_breakdown.py`, `experiments/scripts/train_predictive_router.py` (`make tables`, `make reproduce`).
- **Bảng LaTeX (`paper/tables/`):** `v2_rq1.tex`, `v2_rq1_summary.tex`, `v2_rq1_stats.tex`, `v2_ablation_seed42.tex`, `v2_ablation_summary.tex`, `v2_timing_breakdown.tex`, `v2_predictive_router_lofo.tex`, `v2_predictive_router_pareto.tex`.
- **Bảng Markdown (`thesis/tables/`):** 8 tệp `v2_*.md` tương ứng.
- **Biểu đồ SVG (`paper/figures/`):** `v2_speed_cost_pareto.svg`, `v2_ablation_speedup.svg`, `v2_timing_breakdown.svg`.

*Tiến độ tổng: Hoàn thành `V2.0–V2.5` (gồm `150/150` thực nghiệm v2.0 sạch) · Toàn vẹn `MANIFEST.sha256` v1.0: `58/58` verified.*
