# Chương 5: Thực nghiệm và Đánh giá

Chương này trình bày kế hoạch, cấu hình và kết quả đánh giá thực nghiệm hoàn chỉnh của hệ thống **PyMutRoute v0.1.0** theo bốn câu hỏi nghiên cứu cốt lõi (**RQ1–RQ4**) cùng hai mở rộng kỹ thuật (**P4.8 — Định tuyến dự đoán XGBoost** và **P4.9 — Kiểm toán và tái cấu trúc mùi mã kiểm thử**). Toàn bộ số liệu định lượng dưới đây được trích xuất tự động từ **300 lượt chạy P4.1** (`20` dự án `MultiFileTest` $\times$ `5` phương pháp $\times$ `3` seed `{42, 1337, 2026}`, tương ứng `1.056` lượt chạy ở mức hàm/lớp mỗi cấu hình PyMutRoute), **26 lỗi thực tế `BugsInPy`** (`52` lượt đánh giá `full` và `coverup`), **180 đột biến gán nhãn độc lập bởi hai người chấm** (`c2_filter_prf.csv`), cùng nhật ký kiểm chứng ngoại tuyến 3 seed tại `results/summary/`.

---

## 5.1. Thiết lập Thực nghiệm và Môi trường Chạy

### 5.1.1. Bộ dữ liệu kiểm chuẩn (Benchmarks)

Để đánh giá toàn diện cả bài toán phụ thuộc liên tệp lẫn năng lực phát hiện lỗi hồi quy thực tế:
1. **MultiFileTest (ProjectTest — nhánh Python):** Toàn bộ **20 dự án Python đa tệp** (commit ghim `a893144b017c` trong `experiments/benchmarks.lock`, tổng cộng `122` tệp nguồn và `13.092` LOC). Do trong 20 dự án có `9` mô-đun trò chơi thuộc `rlcard`, `5` biến thể `stock`/`structly` và cặp `fuzzywuzzy`/`thefuzz`, thực nghiệm áp dụng song song phép đo **trung bình toàn bộ 20 dự án** và **tổng hợp theo 7 họ dự án độc lập** (`family_rlcard` [9], `family_stock` [5], `family_fuzz` [2], `keras_preprocessing`, `slugify`, `svm`, `tree`) để kiểm soát thiên lệch đồng nhất (*homogeneity bias*).
2. **BugsInPy (26 lỗi thực tế đã xác minh):** Sàng lọc từ `46` ứng viên thuộc commit `11c5f1eea954`, giữ lại **26 lỗi tái lập chuẩn xác** trên `6` dự án mã nguồn mở thuần Python (`PySnooper`: 1, `black`: 6, `httpie`: 3, `thefuck`: 4, `tqdm`: 6, `youtube-dl`: 6). Áp dụng **giao thức kiểm thử hồi quy**: sinh test trên phiên bản đã sửa (*fixed*) và chạy bộ test đó trên phiên bản lỗi (*buggy*); lỗi được tính là phát hiện khi test vượt qua bản *fixed* nhưng thất bại trên bản *buggy*.

### 5.1.2. Các phương pháp đối sánh và cấu hình hạ tầng

- **Pynguin (`0.48.0`):** Bộ sinh test SBST (thuật toán DynaMOSA) chạy trong container cô lập (`$0` chi phí API).
- **CoverUp (`v0.6.3`):** Công cụ sinh test hướng độ phủ sử dụng mô hình LLM frontier kết hợp phản hồi `pytest-cov`.
- **Pure-SLM (`slm_only`):** Toàn bộ pipeline PyMutRoute nhưng khóa hoàn toàn tại Tầng 1 **SLM 7B cục bộ** (`Qwen2.5-Coder-7B-Instruct`, nhiệt độ sinh `0,2`, lọc C2 `0,0`).
- **Pure-LLM (`llm_only`):** Toàn bộ bước sinh và sửa kiểm thử giao cho Tầng 2 **LLM frontier** (`deepseek-v4-pro`, đơn giá **\$0,27 / \$1,10** mỗi 1M token vào/ra), giữ C1 và SLM Tầng 2 cho C2 nhằm tách riêng hiệu quả kinh tế của bộ định tuyến C3.
- **PyMutRoute Đầy đủ (`full` — C1 + C2 + C3):** Tầng 1 `Qwen2.5-Coder-7B-Instruct` (Colab T4 GPU) kết hợp cắt lát đồ thị lời gọi C1, lọc tương đương hai tầng C2 (`confidence_threshold = 0,70`) và định tuyến leo thang C3 với ngưỡng mặc định $(k=2, m=1, T=5)$.
- **Kiểm chứng định tính thống kê & ngân sách:** Toàn bộ cấu hình trên MultiFileTest được lặp $N=3$ lần độc lập (`seed ∈ {42, 1337, 2026}`, tổng `300` tổ hợp). Kiểm định ghép cặp sử dụng **Wilcoxon signed-rank** hai phía ($\alpha = 0,05$, kèm hiệu chỉnh đa so sánh **Holm–Bonferroni** với $m=4$ đối thủ/chỉ số) và kích thước ảnh hưởng phi tham số **Vargha–Delaney $\hat{A}_{12}$**. Toàn bộ thực nghiệm chạy trong container Docker cô lập mạng `--network=none` ở pha đo (`pymutroute-bench:py311`), với tổng thực chi toàn chiến dịch đạt **\$14,9636 / \$50,00** (gồm **\$13,2604** cho pilot + 300 lượt P4.1 + 52 lượt BugsInPy P4.2, cộng thực nghiệm *live* P4.4 và P4.8; lưu tại `docs/budget.md`).

---

## 5.2. Kết quả RQ1: Hiệu lực Sinh Kiểm thử và Phát hiện Lỗi Thực tế

### 5.2.1. Hiệu quả trên MultiFileTest (300/300 lượt: 20 dự án $\times$ 5 phương pháp $\times$ 3 seed)

Bảng 5.1 tổng hợp 5 chỉ số hiệu lực chính (trung bình $\pm$ độ lệch chuẩn qua 3 seed) trên cả hai phạm vi, kèm kết quả kiểm định Wilcoxon & $\hat{A}_{12}$ ở Bảng 5.2.

**Bảng 5.1:** Hiệu lực sinh kiểm thử trên MultiFileTest ($N=3$ seed, `300` lượt chạy — trích từ `results/summary/rq1_summary.csv`).

| Phạm vi / Phương pháp | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | MS All (%) | MS Cov (%) |
|---|---:|---:|---:|---:|---:|
| *Toàn bộ 20 dự án ($N=3$ seed, 300 lượt)* | | | | | |
| Pynguin (`0.48.0`) | 46,11 $\pm$ 25,80 | 56,34 $\pm$ 29,88 | 41,82 $\pm$ 32,21 | 8,77 $\pm$ 13,47 | 18,70 $\pm$ 20,06 |
| Pure-SLM (`7B`) | 73,33 $\pm$ 33,51 | 21,76 $\pm$ 12,92 | 9,16 $\pm$ 14,89 | 4,59 $\pm$ 3,90 | 45,71 $\pm$ 24,87 |
| CoverUp (`v0.6.3`) | **98,02 $\pm$ 7,44** | 86,11 $\pm$ 14,80 | 78,94 $\pm$ 20,73 | 57,61 $\pm$ 31,74 | 69,27 $\pm$ 31,95 |
| Pure-LLM | 94,92 $\pm$ 16,29 | **91,27 $\pm$ 17,87** | **86,90 $\pm$ 17,91** | 68,82 $\pm$ 28,56 | 73,81 $\pm$ 28,46 |
| **PyMutRoute (`full`)** | 96,57 $\pm$ 14,89 | 89,04 $\pm$ 16,48 | 82,27 $\pm$ 19,08 | **71,06 $\pm$ 20,35** | **79,80 $\pm$ 17,70** |
| *Tổng hợp theo 7 họ dự án độc lập ($N=3$ seed)* | | | | | |
| Pynguin (`0.48.0`) | 29,14 $\pm$ 25,73 | 52,61 $\pm$ 36,40 | 43,55 $\pm$ 35,53 | 8,70 $\pm$ 15,37 | 13,80 $\pm$ 20,37 |
| Pure-SLM (`7B`) | 59,63 $\pm$ 25,92 | 20,31 $\pm$ 12,57 | 11,87 $\pm$ 12,81 | 5,91 $\pm$ 4,54 | 38,96 $\pm$ 19,17 |
| CoverUp (`v0.6.3`) | 95,10 $\pm$ 12,54 | 84,53 $\pm$ 13,41 | 79,79 $\pm$ 13,15 | 52,70 $\pm$ 27,60 | 63,41 $\pm$ 31,05 |
| Pure-LLM | 97,96 $\pm$ 3,49 | **92,07 $\pm$ 11,46** | **87,34 $\pm$ 14,24** | 66,87 $\pm$ 17,07 | 74,57 $\pm$ 14,75 |
| **PyMutRoute (`full`)** | **98,88 $\pm$ 2,85** | 91,50 $\pm$ 7,54 | 85,51 $\pm$ 10,30 | **73,68 $\pm$ 11,74** | **82,33 $\pm$ 7,54** |

**Bảng 5.2:** Kiểm định Wilcoxon hai phía (kèm $p_{\text{adj}}$ Holm–Bonferroni, $m=4$) và kích thước ảnh hưởng $\hat{A}_{12}$ của `PyMutRoute (full)` (`results/summary/rq1_rq2_stats.csv`).

| Đối sánh (`full` vs.) | Chỉ số | Phạm vi | Chênh lệch ($\Delta$) | $p$ ($p_{\text{adj}}$) | $\hat{A}_{12}$ (Mức độ) |
|---|---|---|---:|---:|---|
| vs. Pynguin | MS_all (%) | 20 dự án / 7 họ | +62,29 / +64,98 | $<$0,001 ($<$0,001) / 0,016 (0,062) | 0,990 / 1,000 (*large*) |
| vs. Pure-SLM | MS_all (%) | 20 dự án / 7 họ | +66,47 / +67,77 | $<$0,001 ($<$0,001) / 0,016 (0,062) | 1,000 / 1,000 (*large*) |
| vs. CoverUp | Line Cov (%) | 20 dự án / 7 họ | +2,93 / +6,97 | 0,475 (0,475) / 0,375 (0,750) | 0,593 (*small*) / 0,653 (*medium*) |
| vs. CoverUp | MS_all (%) | 20 dự án / 7 họ | +13,45 / +20,98 | 0,154 (0,307) / 0,219 (0,438) | 0,615 (*small*) / 0,755 (*large*) |
| vs. CoverUp | Chi phí (USD) | 20 dự án / 7 họ | +0,017 / +0,015 | 0,005 (0,005) / 0,047 (0,062) | 0,630 (*small*) / 0,633 (*small*) |
| vs. Pure-LLM | Line Cov (%) | 20 dự án / 7 họ | -2,23 / -0,57 | 0,029 (0,058) / 0,688 (0,750) | 0,355 (*medium*) / 0,388 (*small*) |
| vs. Pure-LLM | MS_all (%) | 20 dự án / 7 họ | +2,24 / +6,81 | 0,927 (0,927) / 0,375 (0,438) | 0,478 (*negl.*) / 0,633 (*small*) |
| vs. Pure-LLM | Chi phí (USD) | 20 dự án / 7 họ | -0,022 / -0,024 | $<$0,001 ($<$0,001) / 0,016 (0,062) | 0,363 (*small*) / 0,306 (*medium*) |

**Nhận xét chính từ Bảng 5.1 & Bảng 5.2:**
- **Đứng #1 về Mutation Score toàn cục và theo 7 họ độc lập:** `PyMutRoute (full)` đạt **71,06% MS_all** và **79,80% MS_cov** trên 20 dự án — vượt **+13,45 đpt** so với CoverUp (`57,61%`) và **+2,24 đpt** so với Pure-LLM (`68,82%`). Khi khử trùng lặp 7 họ độc lập (loại bỏ trọng số dư của `rlcard`), ưu thế của `full` mở rộng rõ rệt: **73,68% MS_all** (vượt CoverUp **+20,98 đpt**, $\hat{A}_{12}=0,755$ mức *large*; vượt Pure-LLM **+6,81 đpt**), đồng thời đạt Pass Rate cao nhất **98,88%**.
- **Độ ổn định trên công cụ đột biến (`mutmut 3.8.1`) cao nhất:** `full` đo được `MS > 0` trên **54/60 lượt (90,0%)** (trung vị 60 lượt: **77,09%**; trung bình 54 lượt sạch: **78,95%**), ít gãy hạ tầng nhất so với `coverup` (49/60, trung bình sạch 70,54%) và `llm_only` (48/60, trung bình sạch 86,02%). Chênh lệch nhỏ -2,23 đpt Line Cov giữa `full` và `llm_only` **không có ý nghĩa thống kê** sau hiệu chỉnh Holm–Bonferroni ($p_{\text{adj}} = 0,058 > 0,05$), trong khi lợi ích tiết kiệm chi phí giữ vững ý nghĩa thống kê rất cao ($p_{\text{adj}} < 0,001$). Lưu ý toán học ở $n=7$ họ: mức ý nghĩa nhỏ nhất có thể của Wilcoxon hai phía khi 7/7 họ đồng thuận cùng chiều là $2/2^7 = 0,0156$, nên $4 \times 0,0156 = 0,0624$ về mặt toán học không thể xuống dưới $0,05$ sau nhân Holm–Bonferroni dù 7/7 họ đều thắng.

### 5.2.2. Phát hiện lỗi thực tế trên BugsInPy (26 lỗi)

**Bảng 5.3:** Kết quả phát hiện 26 lỗi thực tế trên bộ BugsInPy (giao thức hồi quy *fixed* $\rightarrow$ *buggy*).

| Dự án (Số lỗi) | PyMutRoute (`full`) | CoverUp (`v0.6.3`) | Nhận định nguyên nhân bỏ sót |
|---|---:|---:|---|
| `PySnooper` (1) | 1 / 1 | 1 / 1 | Cả hai phát hiện tốt |
| `black` (6) | 4 / 6 | 0 / 6 | `full` sót 2 (`black#10, #13` do `mutmut` không hỗ trợ py3.8); `coverup` timeout 4 + lỗi quyền `/out/coverup.log` 2 |
| `httpie` (3) | 2 / 3 | 0 / 3 | `full` sót 1 (`httpie#2` chạy Phase A py3.8); `coverup` timeout 3 |
| `thefuck` (4) | 2 / 4 | 0 / 4 | `full` sót 2 (Phase A py3.8); `coverup` timeout 2 + lỗi venv py3.8 2 |
| `tqdm` (6) | 4 / 6 | 1 / 6 | `full` sót 2 (Phase A py3.8); `coverup` timeout 4 + `TypeError` 1 |
| `youtube-dl` (6) | 2 / 6 | 0 / 6 | `full` sót 3 monolith (2.971–3.887 LOC) + 1 không giết được biến dị; `coverup` timeout 4 + lỗi quyền 2 |
| **Tổng (26 lỗi)** | **15 / 26 (57,7%)** | **2 / 26 (7,7%)** | Chi phí: **\$0,2451** (`full`) so với **\$0,1417** (`coverup`) |

PyMutRoute phát hiện **gấp 7,5 lần** số lỗi thực tế so với CoverUp (**57,7%** so với **7,7%**), với `477` ca kiểm thử vượt qua bản đã sửa và `67` ca bắt được lỗi trên bản *buggy*. Hơn thế, `8/11` lỗi `full` bỏ sót nằm ở cấu hình Python 3.8 chỉ chạy được Phase A (vì `mutmut 3.8.1` yêu cầu Python $\ge 3,10$), khẳng định chính **vòng tinh chỉnh hướng đột biến Phase B** giúp siết chặt *assertion* nhạy lỗi hơn hẳn phương pháp hướng độ phủ thuần túy.

> **Trả lời RQ1:** Trên trọn bộ 300 lượt MultiFileTest ($20$ dự án $\times$ $3$ seed), `PyMutRoute (full)` đạt **96,57% pass rate**, **89,04% line coverage**, và **Mutation Score cao nhất (71,06% MS_all / 79,80% MS_cov)** — vượt CoverUp **+13,45 đpt** (+20,98 đpt trên 7 họ, $\hat{A}_{12}=0,755$ *large*) và vượt Pure-LLM **+2,24 đpt** (+6,81 đpt trên 7 họ); trên 26 lỗi thực tế BugsInPy, hệ thống phát hiện **57,7% lỗi** (so với **7,7%** của CoverUp).

---

## 5.3. Kết quả RQ2: Hiệu quả Chi phí và Biên Pareto

Bảng 5.4 tổng hợp mức tiêu thụ lượt gọi SLM/LLM, chi phí API trung bình mỗi đợt 20 dự án, chi phí chuẩn hóa theo 100 LOC, thời gian thực thi và vị thế trên biên tối ưu Pareto của năm phương pháp đánh giá.

**Bảng 5.4:** So sánh tiêu thụ tài nguyên, chi phí trên 100 LOC, thời gian chạy trung bình mỗi đợt 20 dự án (`13.092` LOC, $N=3$ seed) và vị thế biên Pareto (`results/summary/rq2_cost.csv`, `pareto_frontier.csv`).

| Phương pháp | Gọi SLM / LLM (TB) | Tỉ lệ SLM (%) | Chi phí / đợt (USD) | USD / 100 LOC | Thời gian / đợt (s) | MS_all (%) | Biên Pareto |
|---|---:|---:|---:|---:|---:|---:|---|
| Pynguin (`0.48.0`) | 0,0 / 0,0 | 0,00% | \$0,0000 | \$0,00000 | 5.768,8 | 8,77 | **Tối ưu Pareto** |
| Pure-SLM (`7B`) | 1.615,7 / 0,0 | 100,00% | \$0,0000 | \$0,00000 | 44.326,2 | 4,59 | *Bị trội* |
| CoverUp (`v0.6.3`) | 0,0 / 1.965,0 | 0,00% | \$0,9758 | \$0,00745 | 10.437,0 | 57,61 | **Tối ưu Pareto** |
| **PyMutRoute (`full`)** | **1.732,3 / 887,7** | **66,12%** | **\$1,3112** | **\$0,01002** | **75.868,2** | **71,06** | **Tối ưu Pareto** |
| Pure-LLM | 405,0 / 883,7 | 31,43% | \$1,7488 | \$0,01336 | 43.031,3 | 68,82 | *Bị trội* |

- **Tiết kiệm chi phí rõ rệt trên cả 20/20 dự án:** Định tuyến C3 hạ chi phí mỗi đợt 20 dự án từ **\$1,7488** (`Pure-LLM`, \$0,01336/100 LOC) xuống **\$1,3112** (`full`, \$0,01002/100 LOC) — **tiết kiệm 25,02% chi phí API** (Wilcoxon $p_{\text{adj}} < 0,001$; giảm **33,2%** theo đơn vị 7 họ: \$0,0473 vs. \$0,0708) mà đồng thời nâng cao cả Mutation Score trung bình (+2,24 đpt toàn bộ, +6,81 đpt theo họ) lẫn độ ổn định `mutmut`.
- **Phân bố lời gọi và tín hiệu leo thang qua 3 seed (`1.056` symbol):** Trong tổng `7.860` lượt gọi mô hình (`5.197` SLM + `2.663` LLM), SLM cục bộ gánh **66,12%** số lượt gọi với chi phí biên \$0; **`76/1.056` symbol (7,20%)** giải quyết trọn vẹn bằng SLM không cần leo thang (`0` escalation). Trên `980` symbol còn lại, C3 ghi nhận **1.993 lần leo thang** gồm:
  1. `fail_rounds_exceeded` ($k=2$): **951 lần (47,72%)**;
  2. `stubborn_mutant` ($m=1$): **812 lần (40,74%)**;
  3. `cross_file_complexity` ($T \ge 5$): **230 lần (11,54%)**.
- **Biên Pareto & đánh đổi độ trễ:** Đồ thị biên Pareto (`paper/figures/pareto.svg`) cho thấy **Pynguin**, **CoverUp** và **PyMutRoute (`full`)** tạo thành 3 điểm tối ưu Pareto, trong khi **Pure-LLM** và **Pure-SLM** đều *bị trội*. Đổi lại cho chi phí thấp hơn Pure-LLM, thời gian thực thi *wall-clock* của `full` cao hơn (`3.793,4` s/dự án so với `2.151,6` s của `Pure-LLM`) do thử nghiệm tuần tự trên T4 SLM cục bộ trước khi leo thang — động lực trực tiếp dẫn tới mô-đun **P4.8** ở Mục 5.6.

> **Trả lời RQ2:** Định tuyến phân tầng C3 chuyển **66,12% tổng số lượt gọi** về SLM 7B cục bộ miễn phí, cắt giảm **25,02% chi phí USD** (\$1,3112 vs. \$1,7488 mỗi đợt; \$0,01002 vs. \$0,01336/100 LOC, $p_{\text{adj}} < 0,001$) và **33,2%** theo họ dự án (rẻ hơn trên 20/20 dự án), đưa `PyMutRoute (full)` lên biên tối ưu Pareto và loại bỏ hoàn toàn `Pure-LLM`.

---

## 5.4. Kết quả RQ3: Đánh giá Độ tin cậy Bộ lọc C2 và Phân tích thành phần C3

### 5.4.1. Đánh giá hai người chấm trên 180 đột biến sống sót

Từ **798 mutant duy nhất** đi qua C2 Stage 2 trên Seed 42 (`full`, ngưỡng tin cậy `0,70`), nghiên cứu rút mẫu phân tầng **180 đột biến** theo `(project, predicted_equivalent)` (`seed = 42`: 21 dự đoán tương đương, 159 không tương đương). Hai người đánh giá độc lập đã gán nhãn toàn bộ 180 mẫu: **Rater-1** đọc đủ ngữ cảnh hàm và Diff (`9 equivalent`, `171 killable`, `0 unsure`), trong khi **Rater-2** chấm mù chỉ từ diff dòng (`11 equivalent`, `147 killable`, `22 unsure` do thiếu ngữ cảnh nhánh bao quanh).

**Bảng 5.5:** Hiệu năng bộ lọc C2 (Stage 1 + Stage 2) và độ đồng thuận liên người chấm trên 180 đột biến (`results/summary/c2_filter_prf.csv`).

| Tập tham chiếu | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Cohen's $\kappa$ |
|---|---:|---:|---:|---:|---:|---:|
| Rater-1 (đủ ngữ cảnh, $n=180$) | 7 / 14 / 157 / 2 | 33,33 | **77,78** | 46,67 | **91,11** | 0,2462 (*fair*, 3 lớp, $n=180$) |
| Rater-2 dứt khoát ($n=158$) | 3 / 14 / 133 / 8 | 17,65 | 27,27 | 21,43 | 86,08 | **0,4773** (*moderate*, $n=158$) |

- **Khống chế tác động của Dương tính giả (FP):** Dù Precision của C2 là **33,33%** (`14 FP` / `21` mẫu dự đoán tương đương), phân tích trên toàn bộ `300` lượt chạy cho thấy `full` chỉ lọc tổng cộng **188 đột biến trên tổng số 25.604 đột biến được kiểm tra (killed + survived = 21.334 + 4.270), tức chỉ `0,73%` (<0,8%)**. Do đó, sai số bỏ sót từ FP bị chặn chặt ở biên dưới 0,8% MS, trong khi Recall **77,78%** bắt trúng nhiều đột biến tương đương ngữ nghĩa thực sự (`UnoJudger`, `final_compare`, `-float("inf")` $\leftrightarrow$ `-float("INF")`, `np.arange(0, n)` $\leftrightarrow$ `np.arange(n)`).
- **Giải phẫu 14 FP & 2 FN:** Đúng **7/14 FP (50%)** rơi vào đột biến chuỗi thông báo ngoại lệ (`raise ...Error(...)`) mà SLM 7B nhầm là không quan sát được dù `pytest.raises(..., match=...)` kiểm tra được; **7/14 FP** còn lại là ảo giác hằng số/ngữ nghĩa (`'S'` $\rightarrow$ `'s'` ở bài tây, `limit=5` $\rightarrow$ `6`, `pop('return')` $\rightarrow$ `'RETURN'`). Hai trường hợp FN (`nolimitholdem.game` và `limitholdem.judger`) mang ngữ nghĩa tương đương phụ thuộc điều kiện biên cục bộ.

### 5.4.2. Thực nghiệm Thành phần (Ablation) và Độ nhạy Siêu tham số (P4.4 Live)

So sánh ba cấu hình định tuyến (`slm_only`, `llm_only`, `full`) qua đủ 300 lượt chứng minh cả hai nửa của C3 đều thiết yếu: gỡ Tầng 2 (`slm_only`) làm MS_all sụt từ **71,06% xuống 4,59%**, còn gỡ Tầng 1 (`llm_only`) làm chi phí API vọt tăng **+33,37%** mà MS_all không tăng (`68,82%`). Để bóc tách trực tiếp C1 và từng tầng của C2, nghiên cứu thực thi thêm bộ thực nghiệm **ablation *live*** trên 6 dự án đại diện Đợt 1 (`84` symbol/biến thể, tổng `252` symbol mới, `results/summary/rq3_ablation.csv`) cùng phép quét **6 điểm theo từng trục** quanh cấu hình mặc định $(k=2, m=1, T=5)$ trên `slugify`, `blackjack` và `svm` (`results/summary/rq3_sensitivity.csv`, hình `paper/figures/rq3_sensitivity_heatmap.svg`).

**Bảng 5.6:** Thực nghiệm bóc tách thành phần *live* (P4.4) trên 6 dự án Đợt 1 (`84` symbol/cấu hình, Seed 42).

| Cấu hình | Pass (%) | Line (%) | MS_all (%) | Đột biến lọc (Eq.) | SLM / LLM | Chi phí (USD) | Thời gian (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **PyMutRoute (`full`)** | 99,85 | 93,64 | 77,47 | 22 | 522 / 236 | **0,2843** | **13.595,1** |
| *w/o C1* (không cắt lát) | 99,91 | 93,73 | 80,51 | 29 | 530 / 247 | 0,3543 (+24,6%) | 24.895,4 (+83,1%) |
| *w/o C2-Stage1* (tắt luật AST) | 100,00 | 95,38 | 81,15 | 27 | 543 / 223 | 0,2590 (-8,9%) | 22.919,8 (+68,6%) |
| *w/o C2-Stage2* (tắt SLM lọc) | 100,00 | 93,61 | 78,86 | **3 (-86,4%)** | 289 / 227 | 0,2765 (-2,7%) | 17.923,3 (+31,8%) |
| `Pure-LLM` | 100,00 | 98,28 | 75,72 | 23 | 119 / 222 | 0,4048 (+42,4%) | 8.673,4 |
| `Pure-SLM` | 83,33 | 30,21 | 13,67 | 2 | 562 / 0 | 0,0000 | 9.790,6 |

**Bảng 5.7:** Độ nhạy siêu tham số $(k, m, T)$ theo trục quanh cấu hình mặc định $(2, 1, 5)$ trên `slugify`, `blackjack`, `svm` (`results/summary/rq3_sensitivity.csv`).

| Điểm quét $(k, m, T)$ | Line Cov TB (%) | MS_all TB (%) | Đột biến lọc | Chi phí (USD) | Thời gian tổng (s) | Ghi chú |
|---|---:|---:|---:|---:|---:|---|
| $(1, 1, 5)$ (leo thang sớm) | 97,02 | **81,62** | 6 | 0,0725 | 3.625,0 | Đạt MS cao nhất |
| **$(2, 1, 5)$ (Mặc định)** | 95,61 | 77,63 | 5 | 0,0716 | **3.090,7** | **Nhanh nhất**, cân bằng tối ưu |
| $(3, 1, 5)$ (đợi lỗi muộn) | 92,30 | 74,09 | 3 | 0,0638 | 3.402,8 | MS giảm vì trì hoãn sửa |
| $(2, 2, 5)$ (giữ SLM lâu ở Pha B) | 95,58 | 79,27 | 3 | 0,0696 | 4.546,0 | Chậm +47,1% so với mặc định |
| $(2, 1, 3)$ (ngưỡng $T$ nhạy) | 94,67 | 77,91 | 5 | 0,0911 | 3.846,2 | Chi phí vọt **+27,2%** |
| $(2, 1, 8)$ (ngưỡng $T$ nới lỏng) | 94,40 | 52,33 | 7 | **0,0582** | 3.771,6 | `svm` `not_checked=270` (`0%` MS thô) |

> **Trả lời RQ3:** Thiếu Tầng 2 (`slm_only`) khiến MS_all sụt còn `4,59%`; thiếu Tầng 1 (`llm_only`) khiến chi phí tăng `+33,37%`. Kết quả ablation *live* khẳng định: bỏ C1 làm tăng chi phí **+24,6%** và độ trễ **+83,1%** (độ phủ dòng trên `keras_preprocessing` tụt `-10,0 đpt`); bỏ C2 Stage 1 làm chậm **+68,6%**; bỏ C2 Stage 2 khiến lượng đột biến tương đương lọc được giảm **-86,4%** (`22 -> 3`); và cấu hình mặc định $(2, 1, 5)$ đạt thời gian thực thi nhanh nhất (`3.090,7s`). Bộ lọc C2 đạt **Accuracy = 91,11%**, **Recall = 77,78%** ($\kappa = 0,4773$ trên cặp dứt khoát) với biên tác động tối đa chỉ `0,73%` tổng đột biến.

---

## 5.5. Kết quả RQ4: Phân tích Lỗi và Độ bền Hệ thống

Tổng hợp từ **300 lượt MultiFileTest**, **1.056 symbol checkpoint mỗi chế độ** và **52 lượt BugsInPy** cho thấy 6 nhóm lỗi cốt lõi:
1. **Lỗi thu thập & đường dẫn tương đối (`doudizhu`, `pynguin`):** `doudizhu/utils.py` đọc tệp JSON theo đường dẫn tương đối, gây lỗi thu thập `pytest` (`0%`) trên `2/3` seed `full` (`1337, 2026`), `2/3` seed `llm_only` (`42, 2026`) và `3/3` seed `pynguin`/`slm_only`. `Pynguin` có `69` ca lỗi trong `1.528` test (`slugify`, `tree`).
2. **Độ nhạy hạ tầng `mutmut 3.8.1` (`MS_all = 0%` dù độ phủ >10%):** Xảy ra ở **`4/60` lượt `full`** (`gin_rummy/42`, `nolimitholdem/1337`, `bridge/2026`, và `stock2/2026` do thứ tự `set` phụ thuộc `PYTHONHASHSEED`), ít hơn rõ rệt so với **`9/60` lượt `llm_only`** (gồm `3/3` seed `fuzzywuzzy`) và **`10/60` lượt `coverup`** (không khớp trampoline ở `stock`, `structly`, `tree`). Toàn bộ giá trị `0%` được giữ nguyên vẹn trong bảng tổng hợp.
3. **Lỗi runtime & timeout đột biến:** Trên toàn bộ `7.382` test của `full`, có **`7.365` test pass (`99,77%` micro-pass)**, chỉ `3` fail, `8` collection error và `6` skip; số đột biến timeout (`30s`) là `42` (`full`), `41` (`coverup`) và `68` (`llm_only`).
4. **Điểm nghẽn tính năng động Python (cấp symbol):** Qua 3 seed (`1.056` symbol), `slm_only` chỉ vượt qua **123/1.056 (11,65%)**, trong khi `full` giải quyết **1.010/1.056 (95,64%)** và `llm_only` giải quyết **1.037/1.056 (98,20%)**. Còn `46/1.056` symbol (4,36%) thất bại ở `full`, lặp lại ở descriptor/metaclass (`structly`, `stock*`) và đánh giá bài phức hợp (`gin_rummy`).
5. **Dương tính giả C2 (`raise` literals):** `7/14 FP` đến từ thay đổi chữ hoa/thường hoặc chuỗi thông báo ngoại lệ.
6. **Ràng buộc Python 3.8 trên BugsInPy:** `8/11` lỗi bị sót của `full` thuộc môi trường cũ Python 3.8 nơi `mutmut 3.8.1` không chạy được Phase B.

> **Trả lời RQ4:** Các ca thất bại còn lại bắt nguồn có hệ thống từ (i)~lỗi đường dẫn dữ liệu tương đối ở `doudizhu`, (ii)~bất biến descriptor/metaclass (`4,36%` symbol của `full`), (iii)~trục trặc trampoline của `mutmut` (xảy ra ít nhất ở `full` với `4/60`), (iv)~chuỗi `raise` ở C2 (`7/14` FP), và (v)~hạn chế Python 3.8 trên BugsInPy cũ.

---

## 5.6. Mở rộng P4.8: Bộ định tuyến Dự đoán XGBoost trên 1.056 Symbol (3 Seed)

Vì **47,72%** lần leo thang của `full` (`951/1.993`) phát sinh sau khi SLM thất bại ở các vòng đầu, nhóm tác giả cài đặt `PredictiveRouterPolicy` (`src/pymutroute/router/predictive.py`) sử dụng cây quyết định XGBoost (tuần tự hóa thành JSON nhẹ, kiểm chứng `mypy --strict` và `tests/test_predictive_router.py`) trích xuất **14 đặc trưng AST tĩnh từ C1** ngay ở Vòng 0 để dự đoán sớm khả năng phải leo thang Tier 2.

**Bảng 5.8:** Đánh giá chéo *Leave-One-Project-Family-Out (LOFO CV)* của `PredictiveRouterPolicy` qua 3 seed (`1.056` symbol, `results/summary/rq_predictive_router.csv`).

| Phạm vi LOFO CV | Số mẫu ($n$) | Tỷ lệ cần Tier 2 | Ngưỡng $\tau$ | ROC-AUC | PR-AUC | Accuracy (%) | F1 | Baseline `T >= 5` Acc (%) | Số lượt SLM thừa tránh được |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Tổng hợp 7 họ (3 seed)** | **1.056** | **0,9536** | **0,50** | **0,6817** | **0,9798** | **95,36** | **0,9762** | 13,45 | **1.975** |
| Tổng hợp (`threshold = 0,65`) | 1.056 | 0,9536 | 0,65 | 0,6817 | 0,9798 | 95,08 | 0,9748 | 13,45 | 1.969 |
| Họ kiểm chứng `rlcard_family` | 498 | 0,9438 | 0,50 | 0,7346 | 0,9792 | 94,38 | 0,9711 | 18,27 | 911 |
| Họ kiểm chứng `stock_family` | 345 | 0,9594 | 0,50 | 0,6172 | 0,9794 | 95,94 | 0,9793 | 5,80 | 652 |
| Họ kiểm chứng `fuzzy_family` | 126 | 0,9444 | 0,50 | 0,7107 | 0,9795 | 94,44 | 0,9714 | 19,84 | 238 |

Mô hình đạt **Accuracy = 95,36%, PR-AUC = 0,9798, F1 = 0,9762** (vượt xa ngưỡng tĩnh `T >= 5` chỉ đúng `13,45%`) mà không hề rò rỉ dữ liệu giữa các dự án cùng họ, đồng thời nhận diện sớm **1.975 lượt gọi SLM không sinh công** ở Vòng 0 trên tập log 3 seed.

Khi kiểm chứng *live* trực tuyến trên 6 dự án Đợt 1 (`84` symbol, Seed 42, chi phí API **\$0,4168**, `results/summary/rq_predictive_router_live.csv`), `PredictiveRouterPolicy` cắt giảm **76,2%** số lượt gọi SLM (`522 -> 124`) và rút ngắn **20,6%** tổng thời gian thực thi (`13.595,1s -> 10.799,4s`, đặc biệt giảm `39,0%` trên `stock2`, `26,8%` trên `keras_preprocessing` và `25,4%` trên `fuzzywuzzy`). Cả 6/6 dự án giữ nguyên **100,0% pass rate** (`98,97%–100,0%` line cov trên 5/6 dự án) và cải thiện MS_all trên 3/4 dự án chạy sạch `mutmut` (`slugify`: `77,31% -> 88,43%`, `blackjack`: `90,76% -> 94,29%`, `svm`: `64,81% -> 81,48%`; trong khi `fuzzywuzzy` `516/516 pass` và `stock2` `303/303 pass` gặp lỗi nền `mutmut` trên bộ test ghép nên giữ nguyên `0%` thô). Đổi lại, việc bỏ qua Vòng 0 khiến Tầng 2 phải tự sinh từ đầu với ngữ cảnh đầy đủ, làm chi phí API tăng từ **\$0,2843** lên **\$0,4168** dù tổng số lượt LLM gần tương đương (`227` vs `236`) — thể hiện nút vặn rõ ràng giữa tối ưu độ trễ và tối ưu chi phí.

**Bảng 5.9:** Kiểm chứng *live* `PredictiveRouterPolicy` so với `full` mặc định trên 6 dự án Seed 42 (`results/summary/rq_predictive_router_live.csv`).

| Dự án | Thời gian `full` / `pred` (s) | Tăng tốc (%) | SLM `full` / `pred` | LLM `full` / `pred` | Chi phí `full` / `pred` (\$) | MS_all `full` / `pred` (%) |
|---|---:|---:|---:|---:|---:|---:|
| `slugify` | 843,9 / 1.177,5 | -39,54 | 31 / 16 | 14 / 19 | 0,0199 / 0,0418 | 77,31 / **88,43** |
| `blackjack` | 1.302,8 / 1.242,6 | +4,62 | 51 / 13 | 19 / 17 | 0,0384 / 0,0449 | 90,76 / **94,29** |
| `fuzzywuzzy` | 4.433,1 / 3.306,5 | **+25,41** | 170 / 41 | 83 / 80 | 0,0936 / 0,1322 | 74,72 / 0,00* |
| `keras_preprocessing` | 3.582,6 / 2.623,2 | **+26,78** | 133 / 39 | 50 / 54 | 0,0688 / 0,1173 | 73,25 / 72,54 |
| `stock2` | 2.488,8 / 1.518,2 | **+39,00** | 104 / 1 | 59 / 42 | 0,0503 / **0,0449** | 83,99 / 0,00* |
| `svm` | 944,0 / 931,4 | +1,34 | 33 / 14 | 11 / 15 | 0,0134 / 0,0357 | 64,81 / **81,48** |
| **Tổng (6 dự án)** | **13.595,1 / 10.799,4** | **+20,56** | **522 / 124** | **236 / 227** | **0,2843 / 0,4168** | *100% pass cả 6/6* |

---

## 5.7. Mở rộng P4.9: Kiểm toán Mùi mã Kiểm thử AST trên Toàn bộ 300 Bộ Test

Để đánh giá chất lượng bảo trì mã kiểm thử vượt ra ngoài các chỉ số độ phủ/đột biến, nhóm cài đặt bộ phân tích AST cho **7 loại test smell Python** (*Assertion Roulette, Eager Test, Magic Number, Duplicate Assert, Conditional Test Logic, Sensitive Equality, Mystery Guest*) cùng lớp `TestSmellRefactorer` kèm chốt chặn hồi quy `RegressionGate` (`src/pymutroute/smells/`, kiểm chứng sạch với `tests/test_smells.py`) và quét toàn bộ **300 bộ kiểm thử** sinh ra từ P4.1.

**Bảng 5.10:** Mật độ mùi mã kiểm thử AST trên 300 bộ test P4.1 (`60` bộ/phương pháp, `results/summary/smells_summary.csv`).

| Phương pháp | Số bộ | Tệp test | Hàm test | Tổng Smell | Smell / Test | Magic Number | Assertion Roulette | Eager Test | Cond. Logic | Sens. Eq | Mystery Guest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Pynguin | 60 | 224 | 1.528 | 2.362 | 1,5458 | 1.584 | 561 | 217 | 0 | 0 | 0 |
| CoverUp | 60 | 1.604 | 3.137 | 4.615 | 1,4712 | 1.770 | 1.753 | 572 | 348 | 132 | 0 |
| Pure-SLM | 60 | 123 | 773 | 499 | 0,6455 | 247 | 136 | 12 | 25 | 78 | 0 |
| Pure-LLM | 60 | 1.037 | 9.909 | 9.922 | 1,0013 | 3.418 | 3.726 | 1.387 | 925 | 410 | 0 |
| **PyMutRoute (`full`)** | **60** | **1.010** | **6.750** | **6.920** | **1,0252** | **3.005** | **2.319** | **677** | **558** | **340** | **0** |

`PyMutRoute (full)` đạt mật độ **1,0252 smell/test**, **thấp hơn 30,3% so với CoverUp (`1,4712`) và 33,7% so với Pynguin (`1,5458`)**, tương đương `Pure-LLM` (`1,0013`) và tuyệt đối không phát sinh `Mystery Guest` (`0`) nhờ cô lập ngữ cảnh đa tệp C1. Hai mùi phổ biến nhất còn lại ở `full` là `Magic Number` (`3.005`) và `Assertion Roulette` (`2.319`).

Khi kích hoạt *live* `TestSmellRefactorer` bằng mô hình SLM 7B cục bộ dưới chốt chặn `RegressionGate` trên 6 dự án Seed 42 (tối đa 6 tệp nhiều smell nhất mỗi dự án, `31` tệp được thử, chi phí API **\$0,0000**, `results/summary/test_smells_before_after.csv`), Gate chấp nhận **9/31 tệp (29,0%)**, giúp giảm **-7,89%** tổng số smell (`621 -> 572`, nổi bật `blackjack` giảm `-32,08%` qua `4/6` tệp), trong khi vẫn **bảo toàn 100% pass rate và line coverage trên cả 6/6 dự án** và giữ nguyên hoặc tăng điểm đột biến (`blackjack` MS_all tăng nhẹ `90,76% -> 91,30%`).

**Bảng 5.11:** Kết quả tái cấu trúc test smells *live* dùng SLM 7B cục bộ dưới `RegressionGate` (`results/summary/test_smells_before_after.csv`, chi phí API **\$0,0000**).

| Dự án | Tệp chấp nhận / thử | Smells trước → sau | Giảm smell (%) | Pass trước → sau (%) | MS_all trước → sau (%) |
|---|---:|---:|---:|---:|---:|
| `slugify` | 0 / 2 | 17 → 17 | 0,00 | 100,0 → 100,0 | 77,31 → 77,31 |
| `blackjack` | **4 / 6** | **53 → 36** | **-32,08** | 100,0 → 100,0 | 90,76 → **91,30** |
| `fuzzywuzzy` | 2 / 6 | 286 → 261 | -8,74 | 100,0 → 100,0 | 74,72 → 74,72 |
| `keras_preprocessing` | 0 / 6 | 138 → 138 | 0,00 | 99,12 → 99,12 | 73,25 → 73,25 |
| `stock2` | 2 / 6 | 81 → 77 | -4,94 | 100,0 → 100,0 | 83,99 → 83,99 |
| `svm` | 1 / 5 | 46 → 43 | -6,52 | 100,0 → 100,0 | 64,81 → 64,81 |
| **Tổng** | **9 / 31 (29,0%)** | **621 → 572** | **-7,89** | **0 hồi quy** | **0 hồi quy** |

---

## 5.8. Đánh giá Phiên bản Tối ưu PyMutRoute v2.0 (`v0.2.0`, 150/150 lượt sạch Colab L4)

Khắc phục hai nút thắt phát hiện ở bản v1.0 (thời gian chạy trung bình `63,22` phút/dự án và dương tính giả C2 Tầng 2), toàn bộ chiến dịch v2.0 gồm **120 lượt benchmark chính** (`v2_full` và `v2_pure_llm` sạch trên 20 dự án MultiFileTest $\times$ 3 seed `{42, 1337, 2026}`) và **30 lượt ablation Gói 2** (6 dự án lõi, `seed=42`) được thực thi trên cùng phần cứng **Google Colab L4 (`12 vCPU`, `24 GB VRAM`, `OLLAMA_NUM_PARALLEL=6`, `W=6`, `B=3`)** với `0` retry và `0` `not_checked` khi chấm trong Docker cô lập `--network=none`. Toàn bộ chi phí quy đổi đồng nhất theo đơn giá nội bộ `deepseek-v4-pro` (`\$0,27/\$1,10` mỗi 1M token; gateway ngoài `1gw.gwai.cloud` $\approx 2,97\times$). Số liệu gốc lưu tại `results/summary/v2_*.csv`, bảng Markdown tại `thesis/tables/v2_*.md`, và biểu đồ SVG tại `paper/figures/v2_*.svg`.

### 5.8.1. Kết quả Benchmark Chính v2.0 (120/120 lượt sạch) và Kiểm định Holm–Bonferroni

**Bảng 5.12:** So sánh PyMutRoute v2.0 (`120` lượt sạch Colab L4) với các baseline v1.0 (`60` lượt/phương pháp; `results/summary/v2_rq1_summary.csv`, `v2_rq1_stats.csv`).

| Phương pháp ($n=60$) | Pass (%) | Line (%) | Branch (%) | MS_all (%) | MS_cov (%) | Chi phí (USD) | MS/1¢ | Time TB (phút) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 96,40 | 87,10 | 80,29 | 71,60 | 83,63 | **\$2,6260** | **16,36** | **6,11** |
| *— bỏ `doudizhu` (19 dự án, $n=57$)* | 99,72 | 90,34 | 83,44 | 74,32 | 86,45 | \$2,4823 | 17,07 | 6,16 |
| `v2_pure_llm` | 94,82 | 90,64 | 85,75 | **79,85** | **86,70** | \$3,4963 | 13,70 | **5,24** |
| *— bỏ `doudizhu` (19 dự án, $n=57$)* | 99,81 | 95,41 | 90,27 | 84,05 | 91,26 | \$3,2518 | 14,73 | 5,30 |
| `v1_full` | 96,57 | 89,04 | 82,27 | 71,06 | 79,80 | \$3,9335 | 10,84 | 63,22 |
| `v1_llm_only` | 94,92 | **91,27** | **86,89** | 68,82 | 73,81 | \$5,2463 | 7,87 | 35,86 |
| `v1_coverup` | **98,02** | 86,11 | 78,94 | 57,61 | 69,27 | \$2,9273 | 11,81 | 8,70 |
| `v1_slm_only` | 73,33 | 21,76 | 9,16 | 4,59 | 45,71 | \$0,0000 | — | 36,94 |
| `v1_pynguin` | 46,11 | 56,34 | 41,82 | 8,77 | 18,70 | \$0,0000 | — | 4,81 |

- **Tăng tốc vượt mục tiêu và dẫn đầu hiệu suất chi phí:** `v2_full` giảm **90,34%** thời gian thực thi so với `v1_full` (**10,35×**: `63,22 → 6,11` phút/repo, trung vị `5,33` phút; $p_{\text{adj}} = 7,64 \times 10^{-6}$, $\hat{A}_{12} = 0,000$ *large*), giảm **82,97%** thời gian và **49,95%** chi phí so với `v1_llm_only` (cả hai $p_{\text{adj}} = 7,64 \times 10^{-6}$), nhanh hơn `v1_coverup` **29,79%** ($p_{\text{adj}} = 0,0215$) với **+13,99 đpt** MS_all ($p_{\text{adj}} = 0,3162$).
- **Đối sánh trực diện `v2_full` vs. `v2_pure_llm`:** `v2_full` tiết kiệm **24,89%** tổng chi phí API (`\$2,6260` vs. `\$3,4963`; $n=20$: $p_{\text{adj}} = 9,54 \times 10^{-5}$, $\hat{A}_{12} = 0,333$ *medium*; $n=60$: $p_{\text{adj}} = 2,0 \times 10^{-8}$) và đạt **16,36 MS/1¢** (cao nhất toàn bảng), đổi lấy thời gian chậm hơn `52,0s` (`+16,54%`, $p_{\text{adj}} = 0,0214$) và MS_all thấp hơn `8,25 đpt` ($p_{\text{adj}} = 0,0769$ *ns* ở $n=20$; $p_{\text{adj}} = 2,66 \times 10^{-5}$ ở $n=60$; MS_cov `-3,07 đpt`, $p_{\text{adj}} = 0,0126$).
- **Độ nhạy đối xứng ngoài `doudizhu` (`n=57`):** Lỗi đọc đường dẫn tương đối `././jsondata/card_type.json` của `doudizhu/utils.py` (kèm ghi đè `sys.modules`) gây lỗi collection `0%` trên `2/3` seed `v2_full` và `3/3` seed `v2_pure_llm`. Khi giữ nguyên `60/60` lượt ở trung bình chính và báo cáo đối xứng trên 19 dự án còn lại, `v2_full` đạt `74,32%` MS_all / `17,07 MS/1¢` so với `v2_pure_llm` `84,05%` / `14,73 MS/1¢` (tiết kiệm **−23,66%** chi phí API).

### 5.8.2. Phân rã Thời gian CPU theo Từng Pha (`n=60` lượt/phương pháp)

**Bảng 5.13:** Phân rã thời gian CPU cộng dồn trung bình theo từng pha và hệ số tăng tốc song song hiệu dụng (`results/summary/v2_timing_breakdown.csv`).

| Phương pháp | `phase_a_slm` | `phase_a_llm` | `phase_b_llm` | `mutmut_init` | `phase_a_pytest` | `mutmut_exec` | `c2_filter` | `CPU sum` (s) | `Wall` (s) | Tăng tốc |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 576,8 s (36,73%) | 423,9 s (26,99%) | 156,8 s (9,99%) | 139,6 s (8,89%) | 130,5 s (8,31%) | 78,7 s (5,01%) | 32,6 s (2,08%) | 1.570,5 | 366,4 | **4,29×** |
| `pure_llm` | 0,0 s (0,00%) | 706,0 s (63,91%) | 130,0 s (11,77%) | 142,4 s (12,89%) | 69,5 s (6,29%) | 43,2 s (3,91%) | 0,0 s (0,00%) | 1.104,7 | 314,4 | 3,51× |

*(Các pha phụ còn lại của `v2_full`: `phase_b_pytest_s = 17,6s [1,12%]`, `mutmut_show_s = 10,3s [0,65%]`, `phase_b_slm_s = 3,5s [0,22%]`, `slice_s = 0,02s [0,00%]`.)*

### 5.8.3. Ablation Tốc độ Cùng Phần cứng L4 và Tri-Zone LOFO (Gói 2, `30/30` lượt sạch)

Để tách bạch tác động thuật toán khỏi khác biệt phần cứng T4 $\rightarrow$ L4, **Bảng 5.14** trình bày 30 lượt chạy sạch trên 6 dự án lõi (`slugify`, `blackjack`, `fuzzywuzzy`, `keras_preprocessing`, `stock2`, `svm`; `seed=42`) trên cùng máy Colab L4. Mô hình XGBoost hiệu chỉnh Platt LOFO lồng nhau (không rò rỉ dữ liệu, `1.056` symbol v2) đạt **ROC-AUC = 0,7103**, **PR-AUC = 0,9620** (từng họ `0,7407–0,7618`), cấu hình Tri-Zone $(\tau_{\text{low}}, \tau_{\text{high}}) = (0,85;\ 0,92)$.

**Bảng 5.14:** Ablation tốc độ Gói 2 trên cùng phần cứng Colab L4 và Tri-Zone LOFO (6 dự án lõi, `seed=42`, `results/summary/v2_ablation_summary.csv`).

| Biến thể | Tổng Time (phút) | $\Delta$ Time | MS_all (%) | MS_cov (%) | Line (%) | SLM / LLM | Chi phí (USD) | $\Delta$ vs. `pure_llm` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v2_full`** | 31,31 | 0,0% | 76,43 | 85,05 | 93,06 | 235 / 158 | **\$0,1780** | **-33,7%** |
| `pure_llm` | 29,04 | -7,2% | **84,52** | **90,14** | 95,23 | 0 / 159 | \$0,2685 | 0,0% |
| `v2_predictive_trizone` (6 dự án) | 30,77 | -1,7% | 72,34 | 85,73 | 88,10 | **99** / 153 | \$0,2413 | -10,1% |
| *bỏ outlier `slugify` (5/6)* | 28,81 | +4,3% | **83,48** | 89,81 | 94,89 | 96 / 146 | \$0,2307 | -8,5% |
| `no_persistent` | **29,23** | -6,7% | 77,97 | 83,03 | **95,57** | 239 / 160 | \$0,1899 | -29,3% |
| `no_batch` (`B=1`) | 40,74 | **+30,1%** | 77,25 | 83,12 | 95,14 | 235 / 185 | \$0,2066 | -23,0% |
| `no_early_stop` | 39,60 | **+26,5%** | 79,79 | 87,38 | 93,78 | 214 / 196 | \$0,2432 | -9,4% |
| `no_parallel` (`W=1`, tắt cache) | **100,06** | **+219,6%** | 75,39 | 85,06 | 92,83 | 220 / 168 | \$0,1899 | -29,3% |

- **Xếp hạng đóng góp tốc độ:** Song song hóa & bộ nhớ đệm (**3,20×** chậm hơn nếu tắt), Batch Mutant Killing `B=3` (**+30,1%** thời gian, `mutmut_exec_s` `3,24×` từ `56,9 → 184,1s`, **+16,1%** chi phí), và Dừng sớm thích ứng (**+26,5%** thời gian, `phase_b_llm_s` `+75,0%`, **+36,6%** chi phí đổi lấy `+3,36 đpt` MS_all). Phiên `persistent` cho kết quả **trung tính** trên `mutmut 3.8` (`CPU sum = 1.264,9s` vs `1.260,2s`).
- **Tri-Zone LOFO:** Cắt **-57,9%** lượt SLM (`235 → 99`), **-78,8%** `phase_a_slm_s` (`571,9 → 121,3s`), rẻ hơn `pure_llm` **-10,1%**, và trên 5/6 dự án không dính outlier Pha A `slugify` (`16,67%`) đạt **83,48% MS_all** (`+8,06 đpt` so với `v2_full` `75,42%`, vượt `pure_llm` trên `keras_preprocessing` `75,27%` và `stock2` `87,54%`).

### 5.8.4. Kiểm toán Bộ lọc C2 v2 Phản chứng và Thực tế (`V2.2.3`)

Để bảo đảm trung thực khoa học (không tự tạo nhãn người giả), **Bảng 5.15** kết hợp đánh giá phản chứng trên bộ chuẩn vàng 180 đột biến v1.0 (Rater-1 đủ ngữ cảnh) và kiểm toán nhật ký thực tế trên toàn bộ 60 lượt `v2_full` (`results/summary/v2_c2_filter_audit.csv`).

**Bảng 5.15:** Kiểm toán C2 v2 phản chứng (180 đột biến vàng, Rater-1) và thực tế (60 lượt `v2_full`, `27.546` đột biến).

| Chế độ / Cấu hình C2 | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Ghi chú |
|---|---:|---:|---:|---:|---:|---|
| v1.0 gốc (`conf ≥ 0,70`, chưa veto) | 7 / 14 / 157 / 2 | 33,33 | 77,78 | 46,67 | 91,11 | Chuẩn đối sánh v1.0 |
| v2.0 Hard Veto (mức dòng, `conf ≥ 0,85`) | 7 / 5 / 166 / 2 | **58,33** | 77,78 | 66,67 | 96,11 | Khử **9/14 (64,3%)** FP, `0` FN mới |
| v2.0 Hard Veto (đủ AST `raise`) | 7 / 4 / 167 / 2 | **63,64** | 77,78 | **70,00** | **96,67** | Khử **10/14 (71,4%)** FP |
| v2.0 Live (`v2_main/v2_full`, 60 lượt) | — / **0** / — / — | — | — | — | — | 7 S1 lọc; 549 S2 (419 CE-rej, 3 lỗi parse, **0** S2 pos) |
| v2.0 Live Human (Rater-1 mù, 135 dứt khoát) | 0 / **0** / 113 / 22 | N/A | 0,00 | 0,00 | **83,70** | **100,00% Spec**; NPV 83,70%; 18/22 CE ảo giác, 4/22 bề mặt; 29 `unsure` |

Chốt chặn **Hard Non-Equivalent Veto Guards** kích hoạt trên `86/180` (`47,8%`) mẫu vàng (`none_swap=41`, `raise=28`, `key_str=9`, `default_param=8`) mà không loại nhầm bất kỳ đột biến tương đương thật nào (`0/9`, đồng thời `0/22` trên tập live). Ở môi trường thực tế (`27.546` đột biến, `24.618` bị diệt), số truy vấn Tầng 2 trên `seed_42` giảm **-79,4%** (`798 → 164` duy nhất), **419/549 (76,3%)** bị bác bỏ nhờ phản ví dụ rõ ràng và không phát sinh bất kỳ dương tính Tầng 2 nào. Qua **kiểm toán mù một người chấm (`rater1`, đủ ngữ cảnh, ẩn toàn bộ dự đoán và lý do SLM)** trên toàn bộ **164 mẫu `seed_42` thực tế** (`experiments/labels/v2_blind_rater1.xlsx`, `results/summary/v2_c2_human_rater1_164.csv`), kết quả phân bổ gồm **113 `killable` (`68,90%`)**, **22 `equivalent` (`13,41%`)**, và **29 `unsure` (`17,68%`)** (chủ yếu là các hàm bọc liên tệp như `fuzzywuzzy`/`thefuzz` thiếu chữ ký mặc định của hàm đích trong cửa sổ 2.000 ký tự). Trên tập dứt khoát $n=135$, C2 v2 Tầng 2 đạt **Specificity = 100,00% (`113/113`)**, **NPV/Accuracy = 83,70% (`113/135`)**, **Precision = N/A (`0/0` vì không phát sinh dự đoán dương tính)** và tỷ lệ FN thực tế **`22/135 = 16,30%`**. Phân tích nguyên nhân gốc của 22 FN chỉ ra **`18/22 (81,8%)`** bắt nguồn từ việc SLM 7B tự tạo phản ví dụ ảo giác dưới gợi nhắc *counterexample-first* (ví dụ `chips <= remained_chips` → `<`, `RANKS.index` → `rindex`, `(dealer + i) % 2` → `(dealer - i) % 2`) và **`4/22 (18,2%)`** do suy luận cú pháp bề mặt (`payoffs = [0, 0]` bị ghi đè trong vòng lặp, `float("inf")` vs `float("INF")`, `hash_function=hash` trùng mặc định). *(Giới hạn minh bạch: kiểm toán v2.0 thực hiện bởi **một người chấm duy nhất** nên không tính mới hệ số Cohen's $\kappa$.)*
