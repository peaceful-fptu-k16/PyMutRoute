# Chương 5: Thực nghiệm và Đánh giá

Chương này trình bày thiết lập thực nghiệm, cấu hình hạ tầng và kết quả đánh giá toàn diện của hệ thống **PyMutRoute** nhằm trả lời trọn vẹn bốn câu hỏi nghiên cứu (**RQ1–RQ4**) trên một phiên bản kiến trúc thống nhất duy nhất: (i) **300 lượt chạy đa seed trên MultiFileTest** (20 dự án Python đa tệp $\times$ 5 phương pháp $\times$ 3 seed `{42, 1337, 2026}`, tương ứng 1.056 lượt chạy cấp symbol cho mỗi cấu hình PyMutRoute), (ii) **26 lỗi thực tế trên BugsInPy** theo giao thức regression testing, (iii) **66 lượt ablation thống nhất cùng phần cứng Google Colab L4** trên 6 dự án lõi (`seed=42`, 84 symbol), (iv) **kiểm toán bộ lọc C2 qua ba lớp** (180 mẫu vàng ngoại tuyến, nhật ký trực tuyến 60 lượt trên 27.546 mutant và blind audit 164 mẫu thực tế), và (v) **kiểm toán 7 loại test smell AST trên toàn bộ 300 test suite**. Toàn bộ dữ liệu tổng hợp được truy vết và kiểm chứng tự động trong `results/summary/`.

---

## 5.1. Thiết lập thực nghiệm và môi trường chạy

### 5.1.1. Bộ dữ liệu benchmark

Để tránh thiên lệch của một benchmark đơn lẻ, đề án kết hợp hai bộ dữ liệu Python bổ trợ lẫn nhau:

1. **MultiFileTest (`ProjectTest`) `[cite: wang2026multifiletest]`:** Toàn bộ **20 dự án Python đa tệp** (khóa commit `a893144b017c`, tổng cộng 122 tệp nguồn và 13.092 LOC, trung bình 6,10 tệp và 654,60 LOC/dự án), kiểm chứng trực tiếp khả năng xử lý *relative import*, bố cục gói và mocking liên tệp. Do 9/20 dự án xuất phát từ họ game `rlcard`, 5/20 thuộc họ schema `stock`/`structly` và `thefuzz` là fork của `fuzzywuzzy`, mọi chỉ số hiệu lực và hiệu quả chi phí đều được báo cáo đồng thời trên **ba phạm vi**: toàn bộ **20 dự án** ($n=60$), **7 họ dự án độc lập** (`family_rlcard` [9], `family_stock` [5], `family_fuzz` [2], `keras_preprocessing`, `slugify`, `svm`, `tree`), và **tập đối xứng 19 dự án loại trừ `doudizhu`** ($n=57$) do mã gốc `doudizhu/utils.py` đọc `././jsondata/card_type.json` ở thời điểm import.
2. **BugsInPy `[cite: widyasari2020bugsinpy]`:** Sàng lọc 46 lỗi ứng viên (commit `11c5f1eea954`) và xác nhận **26 lỗi tái lập được** trên 6 dự án mã nguồn mở (`PySnooper`: 1, `tqdm`: 6, `youtube-dl`: 6, `thefuck`: 4, `httpie`: 3, `black`: 6), bao gồm cả các lỗi đa tệp (`tqdm#2`, `httpie#2`). Theo giao thức regression testing `[cite: zhao2026correlation]`, mỗi công cụ sinh test trên phiên bản *fixed* của tệp thay đổi, sau đó chạy trên phiên bản *buggy*; một lỗi được tính là phát hiện *khi và chỉ khi* test suite pass trên *fixed* và fail trên *buggy*.

### 5.1.2. Phương pháp đối sánh, hạ tầng và giao thức thống kê

Toàn bộ thực nghiệm so sánh **5 phương pháp** trên cùng giao thức cô lập:

- **Pynguin `0.48.0` `[cite: lukasczyk2022pynguin]`:** Baseline SBST đại diện, chạy trong container Docker CPU (ngân sách 120 s/mô-đun, chi phí API \$0).
- **CoverUp `0.6.3` `[cite: pizzorno2025coverup]`:** Baseline SOTA sinh kiểm thử Python đa tệp hướng độ phủ `pytest-cov`, gọi trực tiếp API `deepseek-v4-pro`.
- **Pure-SLM (`7B`):** Cấu hình chỉ dùng Tầng 1 `Qwen2.5-Coder-7B-Instruct` `[cite: hui2024qwen25coder]` chạy cục bộ trên Ollama GPU Google Colab L4 (`OLLAMA_NUM_PARALLEL=6`, chi phí API \$0).
- **Pure-LLM:** Cấu hình chỉ gọi Tầng 2 `deepseek-v4-pro` qua bộ máy thực thi song song của PyMutRoute (tắt hoàn toàn SLM và C2).
- **PyMutRoute (`Full` — C1 + C2 + C3):** Tích hợp C1 context slicing (`max_context_tokens=4096`), C2 hai tầng (5 luật AST + Luật 6 Bytecode TCE + 4 Hard Non-Equivalent Veto Guards + SLM *counterexample-first* với ngưỡng 0,85 và `CachedEquivalenceFilter`), C3 cascaded routing $(k=2, m=1, T=5)$, song song hóa có giới hạn (`W=6`), `MutationSession` cô lập, batch mutant killing (`B=3`) và adaptive early stopping.

Mọi cấu hình sinh test được lặp độc lập **$N=3$ seed** (`{42, 1337, 2026}`, `temperature = 0,2` khi sinh/sửa test và `0,0` khi phân loại C2). Pha đo độ phủ và đột biến (`mutmut 3.8.1`, `mutate_only_covered_lines = true`, `not_checked = 0`) chạy hoàn toàn trong container Docker cô lập mạng **`--network=none`** (`pymutroute-bench:py311`). Kiểm định thống kê sử dụng **Wilcoxon signed-rank** hai phía ($\alpha = 0{,}05$), hiệu chỉnh đa so sánh **Holm–Bonferroni** ($m=4$ đối sánh baseline), và kích thước ảnh hưởng phi tham số **Vargha–Delaney $\hat{A}_{12}$** (quy ước $|{\hat{A}_{12}} - 0{,}5|$: *small* $\ge 0{,}06$, *medium* $\ge 0{,}14$, *large* $\ge 0{,}21$). Riêng 66 lượt ablation RQ3 (`6` dự án lõi: `slugify`, `blackjack`, `fuzzywuzzy`, `keras_preprocessing`, `stock2`, `svm`; `84` symbol; `seed=42`) đều thực thi trên **cùng host Colab L4** để loại bỏ hoàn toàn nhiễu phần cứng.

---

## 5.2. Kết quả RQ1: Hiệu lực kiểm thử và phát hiện lỗi thực tế

### 5.2.1. Hiệu lực trên MultiFileTest (300 lượt, 3 phạm vi)

Bảng 5.1 tổng hợp kết quả đa seed trên cả ba phạm vi đánh giá (`results/summary/v2_pure_family_summary.csv`), còn Bảng 5.2 báo cáo kiểm định Wilcoxon ghép cặp kèm hiệu chỉnh Holm–Bonferroni và $\hat{A}_{12}$ (`results/summary/v2_pure_stats.csv`).

**Bảng 5.1:** Hiệu lực kiểm thử MultiFileTest qua 3 phạm vi (60 lượt/pp).

| Phạm vi / Phương pháp | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | Chi phí 60 lượt (\$) | T.gian TB / TV (p) | MS/1¢ | Tỷ trọng SLM (%) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| *Toàn bộ 20 dự án ($n=60$)* | | | | | | | | | |
| Pynguin (0.48.0) | 46,11 ± 25,80 | 56,34 ± 29,88 | 41,82 ± 32,21 | 8,77 ± 13,47 | 18,70 ± 20,06 | 0,0000 | 4,81 / 3,74 | --- | 0,00 |
| Pure-SLM (7B) | 73,33 ± 33,51 | 21,76 ± 12,92 | 9,16 ± 14,89 | 4,59 ± 3,90 | 45,71 ± 24,87 | 0,0000 | 36,94 / 34,01 | --- | 100,00 |
| CoverUp (v0.6.3) | **98,02 ± 7,44** | 86,11 ± 14,80 | 78,94 ± 20,73 | 57,61 ± 31,74 | 69,27 ± 31,95 | 2,9273 | 8,70 / 6,83 | 11,81 | 0,00 |
| Pure-LLM | 94,82 ± 22,32 | **90,64 ± 22,09** | **85,75 ± 23,57** | **79,85 ± 20,94** | **86,70 ± 20,76** | 3,4963 | 5,24 / 4,97 | 13,70 | 0,00 |
| **PyMutRoute (Full)** | 96,40 ± 14,88 | 87,10 ± 17,05 | 80,29 ± 18,89 | 71,60 ± 15,11 | 83,63 ± 13,43 | **2,6260** | 6,11 / 5,33 | **16,36** | **57,56** |
| *7 họ độc lập ($n=7$)* | | | | | | | | | |
| Pynguin (0.48.0) | 29,14 ± 25,73 | 52,61 ± 36,40 | 43,55 ± 35,53 | 8,70 ± 15,37 | 13,80 ± 20,37 | 0,0000 | 3,80 / 3,68 | --- | 0,00 |
| Pure-SLM (7B) | 59,63 ± 25,92 | 20,31 ± 12,57 | 11,87 ± 12,81 | 5,91 ± 4,54 | 38,96 ± 19,17 | 0,0000 | 30,50 / 36,52 | --- | 100,00 |
| CoverUp (v0.6.3) | 95,10 ± 12,54 | 84,53 ± 13,41 | 79,79 ± 13,15 | 52,70 ± 27,60 | 63,41 ± 31,05 | 0,6685 | 6,12 / 6,36 | 16,55 | 0,00 |
| Pure-LLM | 98,32 ± 4,27 | **94,68 ± 6,18** | **91,33 ± 9,25** | **82,72 ± 5,87** | **88,06 ± 5,56** | 0,9893 | 5,26 / 5,84 | 17,56 | 0,00 |
| **PyMutRoute (Full)** | **98,85 ± 3,00** | 89,48 ± 8,08 | 82,50 ± 9,76 | 72,78 ± 7,61 | 84,09 ± 6,20 | 0,7039 | 5,80 / 5,34 | **21,71** | **56,92** |
| *19 dự án ngoài `doudizhu` ($n=57$)* | | | | | | | | | |
| Pynguin (0.48.0) | 48,53 ± 24,04 | 59,31 ± 27,51 | 44,02 ± 31,51 | 9,23 ± 13,67 | 19,68 ± 20,11 | 0,0000 | 4,98 / 3,90 | --- | 0,00 |
| Pure-SLM (7B) | 77,19 ± 29,51 | 22,90 ± 12,18 | 9,65 ± 15,14 | 4,83 ± 3,85 | 48,12 ± 23,04 | 0,0000 | 37,22 / 34,40 | --- | 100,00 |
| CoverUp (v0.6.3) | 98,13 ± 7,63 | 88,18 ± 11,85 | 81,78 ± 16,84 | 59,55 ± 31,37 | 69,53 ± 32,80 | 2,3844 | 7,74 / 6,79 | 14,24 | 0,00 |
| Pure-LLM | **99,81 ± 0,54** | **95,41 ± 5,88** | **90,27 ± 12,51** | **84,05 ± 9,48** | **91,26 ± 3,93** | 3,2518 | 5,30 / 5,22 | 14,73 | 0,00 |
| **PyMutRoute (Full)** | 99,72 ± 1,06 | 90,34 ± 9,21 | 83,44 ± 12,90 | 74,32 ± 9,23 | 86,45 ± 4,64 | 2,4823 | 6,16 / 5,35 | **17,07** | **57,90** |

**Bảng 5.2:** Kiểm định Wilcoxon (Holm $m=4$) và $\hat{A}_{12}$ so với baseline.

| Đối sánh với PyMutRoute | Chỉ số | Phạm vi | $\Delta$ (Full $-$ Base) | $p$ ($p_{\text{adj}}$) | $\hat{A}_{12}$ (Mức độ) |
| :--- | :--- | :--- | ---: | ---: | ---: |
| Pynguin (0.48.0) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | +62,83 / +64,08 | <0,001 (<0,001) / 0,016 (0,063) | 0,993 (L) / 1,000 (L) |
| Pure-SLM (7B) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | +67,01 / +66,87 | <0,001 (<0,001) / 0,016 (0,063) | 1,000 (L) / 1,000 (L) |
| CoverUp (v0.6.3) | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | **+13,99 / +20,08** | 0,105 (0,105) / 0,078 (0,078) | 0,553 (N) / **0,796 (L)** |
| CoverUp (v0.6.3) | T.gian (s/repo) | 20 proj / 60 run | **−155,44 (−29,79%)** | 0,021 (**0,038**) / <0,001 (<0,001) | 0,360 (M) / 0,366 (S) |
| CoverUp (v0.6.3) | Chi phí (\$/repo) | 20 proj / 7 fam | −0,0050 (−10,29%) | 0,956 (0,956) / 0,813 (0,813) | 0,473 (N) / 0,551 (N) |
| Pure-LLM | $\text{MS}_{\text{all}}$ (%) | 20 proj / 7 fam | −8,24 / −9,94 | 0,019 (0,038) / 0,016 (0,063) | 0,225 (L) / 0,163 (L) |
| Pure-LLM | $\text{MS}_{\text{cov}}$ (%) | 20 proj / 7 fam | −3,07 / −3,97 | 0,003 (0,006) / 0,109 (0,219) | 0,218 (L) / 0,286 (L) |
| Pure-LLM | Line Cov (%) | 20 proj / 7 fam | −3,54 / −5,20 | 0,058 (0,117) / 0,016 (0,063) | 0,291 (M) / 0,265 (L) |
| Pure-LLM | Chi phí (\$/repo) | 20 proj / 7 fam | **−0,0145 (−24,89%)** | <0,001 (**<0,001**) / 0,016 (0,063) | **0,333 (M)** / **0,286 (L)** |
| Pure-LLM | T.gian (s/repo) | 20 proj / 60 run | +51,99 (+16,54%) | 0,011 (0,032) / <0,001 (<0,001) | 0,568 (S) / 0,580 (S) |

*Ghi chú: Ở cấp $n=7$ họ độc lập, giá trị $p$ Wilcoxon hai phía nhỏ nhất có thể đạt được là $2/2^7 = 0{,}0156$ ($p_{\text{adj}} = 0{,}0625$ với $m=4$). Ký hiệu cỡ ảnh hưởng: N = negligible, S = small, M = medium, L = large.*

Trên toàn bộ 20 dự án, `PyMutRoute` vượt trội rõ rệt so với **Pynguin** (+62,83 đpt $\text{MS}_{\text{all}}$, +30,75 đpt line coverage, đều $p_{\text{adj}} < 0{,}001$) và **Pure-SLM** (+67,01 đpt $\text{MS}_{\text{all}}$, +65,34 đpt line coverage, đều $p_{\text{adj}} < 0{,}001$), chứng minh một SLM 7B đứng độc lập không đủ khả năng xử lý ổn định dự án Python đa tệp. So với **CoverUp**, `PyMutRoute` nâng $\text{MS}_{\text{all}}$ trung bình thêm **+13,99 đpt** trên toàn tập (71,60% so với 57,61%; $p_{\text{adj}} = 0{,}023$ ở cấp $n=60$ lượt chạy), nâng $\text{MS}_{\text{cov}}$ thêm **+14,36 đpt**, và mở rộng ưu thế lên **+20,08 đpt trên 7 họ độc lập** (72,78% so với 52,70%, $\hat{A}_{12} = 0{,}796$ mức *large*) với độ lệch chuẩn thấp hơn một nửa (15,11% so với 31,74%), đồng thời **chạy nhanh hơn 29,79%** ($p_{\text{adj}} = 0{,}0385$) và **rẻ hơn 10,29%**. Trên 19 dự án ngoài `doudizhu`, `PyMutRoute` đạt **99,72% pass rate**, **90,34% line**, **83,44% branch**, **74,32% $\text{MS}_{\text{all}}$** và **86,45% $\text{MS}_{\text{cov}}$** với **0/57 lỗi harness** (so với 11/57 lượt 0% MS ở CoverUp). So với `Pure-LLM`, `PyMutRoute` bảo toàn line coverage tương đương (−3,54 đpt, $p_{\text{adj}} = 0{,}117$ không có ý nghĩa thống kê) và chấp nhận đánh đổi −8,24 đpt $\text{MS}_{\text{all}}$ để tiết kiệm **24,89%** chi phí API.

### 5.2.2. Phát hiện lỗi thực tế trên BugsInPy (26 lỗi)

Bảng 5.3 trình bày kết quả đối chiếu từng lỗi giữa `PyMutRoute` và `CoverUp` trên 26 lỗi thực tế thuộc 6 dự án mã nguồn mở (`results/summary/v2_rq1_bugs.csv` và `v2_rq1_bugs_summary.csv`).

**Bảng 5.3:** Kết quả phát hiện 26 lỗi thực tế trên bộ BugsInPy (giao thức regression testing).

| Dự án | Bug ID | Số symbol | PyMutRoute: Pass (Fixed) / Fail (Buggy) | Phát hiện (Full) | SLM / LLM | Chi phí Full (\$) | Phát hiện (CoverUp) | Ghi chú thực thi / Nguyên nhân bỏ sót |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | :---: | :--- |
| `PySnooper` | #2 | 4 | 48 / 4 | **Có** | 9 / 8 | 0,0196 | **Có** (44/11) | Pha A (py3.8: `mutmut` cần ≥3.10) |
| `tqdm` | #1 | 1 | 6 / 1 | **Có** | 2 / 1 | 0,0011 | **Có** (7/1) | Pha A (py3.8) |
| `tqdm` | #2 | 2 | 58 / 7 | **Có** | 4 / 8 | 0,0256 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #3 | 1 | 59 / 0 | Không | 0 / 5 | 0,0195 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #4 | 1 | 38 / 0 | Không | 0 / 4 | 0,0161 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `tqdm` | #7 | 3 | 12 / 0 | Không | 4 / 6 | 0,0081 | Không | Pha A (py3.8) |
| `tqdm` | #9 | 2 | 5 / 2 | **Có** | 2 / 4 | 0,0076 | Không | Pha A (py3.8); CoverUp lỗi `TypeError` |
| `youtube-dl` | #1 | 1 | 5 / 1 | **Có** | 4 / 2 | 0,0050 | Không | Monolith 3.887 LOC; CoverUp timeout |
| `youtube-dl` | #3 | 1 | 4 / 0 | Không | 1 / 0 | 0,0000 | Không | Monolith 3.826 LOC; CoverUp lỗi quyền log |
| `youtube-dl` | #4 | 1 | 0 / 0 | Không | 2 / 4 | 0,0075 | Không | Pha A+B; CoverUp timeout 300 s |
| `youtube-dl` | #5 | 1 | 6 / 0 | Không | 2 / 1 | 0,0011 | Không | Monolith 2.971 LOC; CoverUp lỗi quyền log |
| `youtube-dl` | #11 | 1 | 6 / 1 | **Có** | 2 / 1 | 0,0008 | Không | Monolith 5.612 LOC; CoverUp timeout |
| `youtube-dl` | #43 | 1 | 3 / 1 | **Có** | 1 / 0 | 0,0000 | Không | Pha A+B (chỉ SLM); CoverUp timeout |
| `thefuck` | #1 | 1 | 8 / 0 | Không | 2 / 1 | 0,0006 | Không | Pha A (py3.8) |
| `thefuck` | #2 | 1 | 1 / 0 | Không | 4 / 2 | 0,0022 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `thefuck` | #25 | 1 | 1 / 0 | Không | 2 / 2 | 0,0009 | Không | Pha A (py3.8) |
| `thefuck` | #31 | 1 | 5 / 4 | **Có** | 2 / 3 | 0,0019 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `httpie` | #1 | 4 | 15 / 11 | **Có** | 8 / 10 | 0,0080 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `httpie` | #2 | 2 | 21 / 2 | **Có** | 2 / 4 | 0,0125 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `httpie` | #3 | 1 | 12 / 1 | **Có** | 4 / 2 | 0,0027 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `black` | #4 | 1 | 13 / 1 | **Có** | 3 / 3 | 0,0049 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `black` | #5 | 2 | 0 / 0 | Không | 2 / 5 | 0,0149 | Không | Pha A (py3.8); CoverUp lỗi quyền log |
| `black` | #7 | 1 | 0 / 0 | Không | 0 / 3 | 0,0069 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `black` | #9 | 1 | 5 / 2 | **Có** | 2 / 1 | 0,0006 | Không | Pha A (py3.8); CoverUp lỗi quyền log |
| `black` | #10 | 1 | 17 / 0 | Không | 0 / 6 | 0,0222 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| `black` | #13 | 1 | 7 / 0 | Không | 4 / 2 | 0,0035 | Không | Pha A (py3.8); CoverUp timeout 300 s |
| **TỔNG CỘNG** | **26** | **39** | --- | **13/26 (50,0%)** | **68 / 88** | **0,1938** | **2/26 (7,7%)** | **CoverUp: \$0,1417 (16 timeout, 4 lỗi quyền log)** |

Tổng thể, `PyMutRoute` phát hiện **13/26 lỗi thực tế (50,0%)** với tổng chi phí **\$0,1938** (68 lượt SLM / 88 lượt LLM, **43,6% tỷ trọng SLM**, 82,5 phút chạy tuần tự qua các virtualenv Python 3.8/3.11 cô lập), gấp **6,5 lần** CoverUp (**2/26 = 7,7%**, \$0,1417). Đặc biệt, hệ thống bắt được **3/3 (100%)** lỗi trên `httpie`, **3/6** trên `tqdm`, **3/6** trên `youtube-dl` (trong đó `youtube-dl#43` do chính SLM 7B cục bộ giải quyết ở chi phí \$0,0000) và **2/6** trên `black`. Đáng chú ý, 24/26 lỗi chỉ thực thi Pha A do 20 lỗi chạy Python 3.8 (không tương thích `mutmut 3.8.1`) và 4 lỗi nhắm vào tệp đơn khối `youtube-dl` (2.971–5.612 LOC); tỷ lệ phát hiện thấp của CoverUp chủ yếu bắt nguồn từ 16 lượt chạm giới hạn container 300 s và 4 lỗi quyền ghi `/out/coverup.log`.

> **Trả lời RQ1:** Trên 60 lượt MultiFileTest mỗi phương pháp, `PyMutRoute` đạt **96,40% pass rate** (**99,72%** ngoài `doudizhu`), **87,10% line coverage**, **71,60% $\text{MS}_{\text{all}}$** và **83,63% $\text{MS}_{\text{cov}}$** — vượt CoverUp **+13,99 đpt** (**+20,08 đpt** theo 7 họ, $\hat{A}_{12}=0{,}796$ *large*), Pynguin **+62,83 đpt** và Pure-SLM **+67,01 đpt**. Trên 26 lỗi thực tế BugsInPy, hệ thống phát hiện **50,0%** so với **7,7%** của CoverUp (gấp **6,5×**).

---

## 5.3. Kết quả RQ2: Hiệu quả chi phí, phân rã CPU và biên Pareto

### 5.3.1. Tiêu thụ tài nguyên, chi phí API và biên tối ưu Pareto

Bảng 5.4 và Hình 5.1 so sánh mức tiêu thụ mô hình, chi phí API 60 lượt (cùng chuẩn hóa theo 100 LOC trên 39.276 LOC cộng dồn), thời gian thực thi và trạng thái tối ưu Pareto của cả 5 phương pháp.

**Bảng 5.4:** Tài nguyên, chi phí 60 lượt và biên Pareto trên MultiFileTest.

| Phương pháp ($n=60$) | SLM / LLM | Tỷ trọng SLM | Chi phí 60 lượt (\$) | \$/100 LOC | MS/1¢ | T.gian TB (p) | TV (p) | Biên Pareto |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Pynguin (0.48.0) | 0 / 0 | 0,0% | 0,0000 | 0,00000 | --- | **4,81** | 3,74 | **Tối ưu** |
| Pure-SLM (7B) | 4.847 / 0 | 100,0% | 0,0000 | 0,00000 | --- | 36,94 | 34,01 | Dominated |
| CoverUp (v0.6.3) | 0 / 5.895 | 0,0% | 2,9273 | 0,00745 | 11,81 | 8,70 | 6,83 | Dominated |
| **PyMutRoute (Full)** | **2.656 / 1.958** | **57,6%** | **2,6260** | **0,00669** | **16,36** | 6,11 | 5,33 | **Tối ưu** |
| Pure-LLM | 0 / 2.012 | 0,0% | 3,4963 | 0,00890 | 13,70 | 5,24 | 4,97 | **Tối ưu** |

*Ghi chú: MS/1¢ là tỷ số $\text{MS}_{\text{all}}$ trung bình trên mỗi \$0,01/dự án. Theo 7 họ độc lập, `PyMutRoute` đạt **21,71** so với 17,56 (Pure-LLM) và 16,55 (CoverUp); trên 19 dự án ngoài `doudizhu`, đạt **17,07** so với 14,73 và 14,24.*

Nhờ xử lý thành công các vòng sinh và sửa cơ bản trên SLM 7B cục bộ, `PyMutRoute` chuyển **57,56%** tổng lượt gọi mô hình (`2.656` SLM / `1.958` LLM, `1.028` escalation trên `1.056` symbol; `56,92%` trung bình trên 7 họ). Tổng chi phí API 60 lượt giảm từ **\$3,4963** (Pure-LLM: \$0,00890/100 LOC) xuống **\$2,6260** (\$0,8753 cho mỗi đợt 20 dự án; \$0,00669/100 LOC) — **tiết kiệm 24,89%** có ý nghĩa thống kê ($p_{\text{adj}} = 9{,}54 \times 10^{-5}$, $\hat{A}_{12} = 0{,}333$; cấp lượt $n=60$: $p_{\text{adj}} = 2{,}0 \times 10^{-8}$; **7/7 họ độc lập đều rẻ hơn** ở mức **−28,85%**). Hơn nữa, trên đồ thị biên Pareto (Hình 5.1), **Pynguin**, **PyMutRoute (Full)** và **Pure-LLM** tạo thành biên không bị chi phối, trong khi **CoverUp bị `PyMutRoute` chi phối hoàn toàn (*strictly dominated*)** về cả chất lượng (+13,99 đpt $\text{MS}_{\text{all}}$), chi phí (**−10,29%**) lẫn tốc độ (**nhanh hơn 29,79%**: 6,11 so với 8,70 phút/repo, $p_{\text{adj}} = 0{,}0385$).

### 5.3.2. Phân rã thời gian CPU theo từng pha ($n=60$)

Bảng 5.5 và Hình 5.2 phân rã thời gian CPU cộng dồn của từng pha qua 60 lượt chạy (`results/summary/v2_timing_breakdown.csv`).

**Bảng 5.5:** Phân rã thời gian CPU theo pha và tăng tốc song song ($n=60$).

| Pha thực thi | PyMutRoute (s) | Tỷ trọng (%) | Pure-LLM (s) | Tỷ trọng (%) |
| :--- | ---: | ---: | ---: | ---: |
| `phase_a_slm_s` (Sinh/sửa SLM Pha A) | 576,78 | **36,73%** | 0,00 | 0,00% |
| `phase_a_llm_s` (Sinh/sửa LLM Pha A) | 423,87 | **26,99%** | 705,99 | **63,91%** |
| `phase_b_llm_s` (Kill mutant LLM Pha B) | 156,82 | 9,99% | 130,03 | 11,77% |
| `mutmut_init_s` (Khởi tạo `mutmut`) | 139,65 | 8,89% | 142,42 | 12,89% |
| `phase_a_pytest_s` (Chạy sandbox Pha A) | 130,55 | 8,31% | 69,53 | 6,29% |
| `mutmut_exec_s` (Thực thi mutant) | 78,74 | 5,01% | 43,15 | 3,91% |
| `c2_filter_s` + khác (`mutmut_show`, `pb_slm`, `pb_pytest`, `slice`) | 64,07 | 4,07% | 13,59 | 1,22% |
| **Tổng CPU cộng dồn (`cpu_sum_elapsed_s`)** | **1.570,48** | **100,00%** | **1.104,71** | **100,00%** |
| **Thời gian thực tế (`wall_total_s`)** | **366,41** | --- | **314,42** | --- |
| **Hệ số tăng tốc song song hiệu dụng** | **4,29×** | --- | **3,51×** | --- |

*Ghi chú: Riêng chi phí lọc C2 (`c2_filter_s`) trung bình chỉ chiếm **32,60 s (2,08%)** trên mỗi dự án; `phase_b_slm_s` chiếm 3,50 s (0,22%), `phase_b_pytest_s` 17,61 s (1,12%), `mutmut_show_s` 10,26 s (0,65%) và C1 `slice_s` chỉ **0,02 s (0,00%)**.*

Nhờ song song hóa cấp symbol (`W=6`) kết hợp semaphore theo tầng và `CachedEquivalenceFilter`, `PyMutRoute` nén **1.570,48 s** công việc CPU cộng dồn xuống chỉ còn **366,41 s** thời gian thực tế (**4,29×** tăng tốc song song hiệu dụng; `Pure-LLM` đạt 3,51×).

> **Trả lời RQ2:** `PyMutRoute` chuyển **57,56%** lượt gọi về SLM 7B cục bộ, giảm **24,89%** chi phí API so với Pure-LLM ($p_{\text{adj}} = 9{,}54 \times 10^{-5}$; **−28,85%** trên 7 họ) và **10,29%** so với CoverUp, chạy **nhanh hơn CoverUp 29,79%** (6,11 so với 8,70 phút/repo, tăng tốc song song 4,29×), và đạt **hiệu suất chi phí #1 ở cả ba phạm vi (16,36 MS/1¢ toàn tập)**.

---

## 5.4. Kết quả RQ3: Ablation thống nhất cùng phần cứng L4, Tri-Zone và kiểm toán C2

### 5.4.1. Ablation thống nhất (66 lượt cùng phần cứng Colab L4, `seed=42`)

Để đo chính xác đóng góp độc lập của từng thành phần khoa học (C1, C2-S1/Veto, C2-S2), từng đòn bẩy bộ máy thực thi (song song hóa, batch killing, early stopping, phiên bền vững) và định tuyến (Pure-LLM, Tri-Zone), Bảng 5.6 và Hình 5.3 hợp nhất toàn bộ **66 lượt chạy** trên **cùng host Colab L4** (6 dự án lõi, 84 symbol, `seed=42`, chấm Docker `--network=none`; nguồn `results/summary/v2_unified_ablation_summary.csv`). Bảng 5.7 bổ sung chi tiết từng dự án của 18 lượt Component Ablation (`results/summary/v2_component_ablation_seed42.csv`).

**Bảng 5.6:** Ablation thống nhất cùng phần cứng Colab L4 (6 dự án lõi, 84 symbol, `seed=42`, Docker `--network=none`).

| Nhóm | Cấu hình | Pass (%) | Line (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | SLM / LLM | Chi phí (\$) | $\Delta$Chi | T.gian (p) | MS/1¢ |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Chuẩn | **PyMutRoute (Full)** | 100,0 | 93,06 | 76,43 | 85,05 | 235 / 158 | **0,1780** | 0,0% | 31,31 | **25,76** |
| Thành phần | *w/o C1* (tắt slicing) | 100,0 | **85,27** | **69,91** | 82,59 | 225 / 189 | 0,2759 | **+55,0%** | 32,62 | 15,20 |
| Thành phần | *w/o C2-S1* (tắt AST/Veto)$^\dagger$ | 100,0 | 93,94 | 77,20 | 84,34 | 324 / 161 | 0,2501 | **+40,5%** | 36,86 | 18,52 |
| Thành phần | *w/o C2-S2* (thô, tắt SLM)$^{\dagger\ddagger}$ | 83,3 | 79,06 | 64,24 | 69,79 | 187 / 172 | 0,2760 | **+55,0%** | 35,43 | 13,96 |
| Thành phần | *nhạy 12 tệp (bỏ `keras`)* | 100,0 | 94,54 | 75,96 | 83,28 | 187 / 172 | 0,2760 | +55,0% | 35,43 | 16,51 |
| Engine | *w/o Parallel* ($W=1$, tắt cache) | 100,0 | 92,83 | 75,39 | 85,06 | 220 / 168 | 0,1899 | +6,7% | **100,06** | 23,82 |
| Engine | *w/o Batch* ($B=1$) | 100,0 | 95,14 | 77,25 | 83,12 | 235 / 185 | 0,2066 | +16,1% | **40,74** | 22,43 |
| Engine | *w/o Early Stop* | 100,0 | 93,78 | 79,79 | 87,38 | 214 / 196 | 0,2432 | **+36,6%** | **39,60** | 19,69 |
| Engine | *w/o Persistent* | 100,0 | 95,57 | 77,97 | 83,03 | 239 / 160 | 0,1899 | +6,6% | 29,23 | 24,64 |
| Định tuyến | Pure-LLM | 100,0 | 95,23 | **84,52** | **90,14** | 0 / 159 | 0,2685 | +50,8% | **29,04** | 18,89 |
| Định tuyến | Tri-Zone Predictive (cả 6) | 100,0 | 88,10 | 72,34 | 85,73 | **99** / 153 | 0,2413 | +35,6% | 30,77 | 17,99 |
| Định tuyến | *bỏ `slugify` (5/6 dự án)* | 100,0 | 94,89 | **83,48** | 89,81 | 96 / 146 | 0,2307 | +42,2% | 28,81 | 18,09 |

*Ghi chú: $^\dagger$Có 1 run dính 2 lượt retry LLM thoáng qua — thời gian hiệu chỉnh còn **34,77 phút** (+11,0%, trừ 125,2 s trên `fuzzywuzzy`) ở w/o C2-S1 và **33,37 phút** (+6,6%, trừ 123,6 s trên `stock2`) ở w/o C2-S2. $^\ddagger$Trong w/o C2-S2, một dòng `import keras` thừa ở đầu `test_keras_preprocessing_get_keras_submodule.py` chặn collect Docker (0/1); phân tích độ nhạy bỏ riêng tệp này đạt 106/106 pass, 92,86% line, 85,54% branch, 70,30% $\text{MS}_{\text{all}}$ và 80,96% $\text{MS}_{\text{cov}}$ (`not_checked=0`).*

**Bảng 5.7:** Kết quả chi tiết 18 lượt Component Ablation theo từng dự án (6 dự án lõi, `seed=42`, Colab L4).

| Dự án | Biến thể | Sym pass/tổng | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | SLM / LLM | Chi (\$) | T.gian (s) | Retry (s) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `slugify` | *w/o C1* | 2 / 3 | 100,0 | 90,83 | 81,48 | 80,56 | 86,93 | 7 / 12 | 0,0145 | 260,6 | 0 (0,0) |
| `blackjack` | *w/o C1* | 6 / 6 | 100,0 | 97,95 | 90,91 | 85,87 | 86,58 | 21 / 13 | 0,0184 | 173,7 | 0 (0,0) |
| `fuzzywuzzy` | *w/o C1* | 24 / 29 | 100,0 | 85,67 | 70,19 | 65,85 | 85,12 | 80 / 69 | 0,0927 | 566,8 | 0 (0,0) |
| `keras_prep.` | *w/o C1* | 7 / 13 | 100,0 | **49,71** | 34,34 | **33,25** | 76,36 | 34 / 34 | 0,0615 | 257,1 | 0 (0,0) |
| `stock2` | *w/o C1* | 24 / 28 | 100,0 | 94,09 | 98,08 | 95,02 | 95,70 | 67 / 50 | 0,0735 | 532,6 | 0 (0,0) |
| `svm` | *w/o C1* | 5 / 5 | 100,0 | 93,38 | 84,09 | 58,89 | 64,88 | 16 / 11 | 0,0152 | 166,6 | 0 (0,0) |
| `slugify` | *w/o C2-S1* | 3 / 3 | 100,0 | 90,83 | 85,19 | 78,70 | 86,60 | 21 / 10 | 0,0178 | 298,5 | 0 (0,0) |
| `blackjack` | *w/o C2-S1* | 6 / 6 | 100,0 | 98,97 | 95,45 | 90,49 | 90,98 | 25 / 10 | 0,0187 | 202,5 | 0 (0,0) |
| `fuzzywuzzy` | *w/o C2-S1* | 29 / 29 | 100,0 | 96,95 | 83,65 | 78,68 | 87,37 | 114 / 51 | 0,0756 | 620,5 | 2 (125,2) |
| `keras_prep.` | *w/o C2-S1* | 13 / 13 | 100,0 | 92,29 | 82,53 | 72,07 | 81,42 | 67 / 35 | 0,0688 | 567,5 | 0 (0,0) |
| `stock2` | *w/o C2-S1* | 26 / 28 | 100,0 | 89,03 | 92,31 | 82,92 | 94,33 | 77 / 46 | 0,0572 | 354,1 | 0 (0,0) |
| `svm` | *w/o C2-S1* | 5 / 5 | 100,0 | 95,59 | 84,09 | 60,37 | 65,32 | 20 / 9 | 0,0121 | 168,3 | 0 (0,0) |
| `slugify` | *w/o C2-S2* | 3 / 3 | 100,0 | 89,91 | 83,33 | 77,31 | 87,83 | 8 / 14 | 0,0282 | 367,9 | 0 (0,0) |
| `blackjack` | *w/o C2-S2* | 6 / 6 | 100,0 | 99,49 | 96,97 | 89,13 | 89,13 | 10 / 10 | 0,0147 | 167,8 | 0 (0,0) |
| `fuzzywuzzy` | *w/o C2-S2* | 29 / 29 | 100,0 | 93,90 | 83,65 | 76,79 | 86,54 | 66 / 61 | 0,0920 | 561,2 | 0 (0,0) |
| `keras_prep.` | *w/o C2-S2* | 13 / 13 | **0,0** | 0,00 | 0,00 | 0,00 | 0,00 | 31 / 29 | 0,0597 | 462,6 | 0 (0,0) |
| `stock2` | *w/o C2-S2* | 26 / 28 | 100,0 | 96,20 | 98,08 | 81,49 | 89,11 | 60 / 48 | 0,0674 | 416,2 | 2 (123,6) |
| `svm` | *w/o C2-S2* | 5 / 5 | 100,0 | 94,85 | 84,09 | 60,74 | 66,12 | 12 / 10 | 0,0139 | 150,4 | 0 (0,0) |

Các phát hiện chính từ thực nghiệm ablation cùng phần cứng:
- **Đóng góp thành phần lõi (C1, C2):** Cấu hình đầy đủ **`PyMutRoute (Full)`** đạt chi phí API thấp nhất (**\$0,1780**) và hiệu suất chi phí cao nhất (**25,76 MS/1¢**) trên toàn bộ 11 biến thể. Tắt **C1 context slicing** gây suy giảm toàn diện nặng nhất: số symbol pass tụt từ **81/84 (96,4%) xuống 68/84 (81,0%)**, line coverage giảm **−7,79 đpt** (`keras_preprocessing`: 80,29% → 49,71%), $\text{MS}_{\text{all}}$ giảm **−6,52 đpt**, lượt LLM tăng 158 → 189 và chi phí vọt **+55,0%** (hiệu suất rơi xuống 15,20 MS/1¢). Tắt **C2-S1/Veto** làm tăng lượt SLM **+37,9%** (235 → 324), tăng chi phí **+40,5%** và tăng thời gian thô **+17,7%** (hiệu chỉnh retry: +11,0%). Tắt **C2-S2** làm tăng chi phí **+55,0%** và thời gian thô **+13,2%** (hiệu chỉnh retry: +6,6%), trong khi phân tích độ nhạy 12 tệp trên `keras_preprocessing` cho thấy $\text{MS}_{\text{all}}$ đạt 75,96% (−0,47 đpt so với bản Full).
- **Đòn bẩy tầng bộ máy thực thi:** Tắt **song song hóa và cache** (`W=1`) khiến thời gian chạy phình to **+219,6% (3,20× chậm hơn**: 31,31 → 100,06 phút); tắt **batch mutant killing** (`B=1`) chậm **+30,1%** và tốn thêm **+16,1%** chi phí; tắt **adaptive early stopping** chậm **+26,5%** và tốn thêm **+36,6%** chi phí (đổi +3,36 đpt $\text{MS}_{\text{all}}$); còn tắt phiên bền vững `MutationSession` mang tính trung tính (−6,7% thời gian, +6,6% chi phí).

### 5.4.2. Đánh giá chéo LOFO-CV của bộ tiền định tuyến *Tri-Zone XGBoost*

Bảng 5.8 báo cáo kết quả kiểm chứng chéo Leave-One-Family-Out (LOFO) lồng nhau 7 fold trên toàn bộ 1.056 mẫu symbol MultiFileTest (`results/summary/v2_predictive_router_lofo.csv`).

**Bảng 5.8:** Đánh giá chéo LOFO-CV 7 fold của bộ tiền định tuyến *Tri-Zone XGBoost* (1.056 symbol).

| Phạm vi / Họ dự án | Số mẫu | Tỷ lệ cần LLM | Ngưỡng | ROC-AUC | PR-AUC | Accuracy | F1 | Cố định $T=5$ Acc | Lượt SLM tránh được |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tổng thể LOFO-CV** | 1.056 | 0,9100 | 0,50 | **0,7103** | **0,9620** | **0,9100** | **0,9529** | 0,1780 | **1.861** |
| **Tổng thể LOFO-CV** | 1.056 | 0,9100 | 0,85 | 0,7103 | 0,9620 | 0,8087 | 0,8906 | 0,1780 | 1.583 |
| `family_rlcard` | 498 | 0,8996 | 0,50 | 0,7407 | 0,9636 | 0,8996 | 0,9471 | 0,2269 | 840 |
| `family_stock` | 345 | 0,9101 | 0,50 | 0,7618 | 0,9624 | 0,9101 | 0,9530 | 0,1072 | 628 |
| `family_fuzzy` | 126 | 0,8889 | 0,50 | 0,7487 | 0,9566 | 0,8889 | 0,9412 | 0,2540 | 224 |
| `keras_preprocessing` | 39 | 1,0000 | 0,50 | --- | --- | 1,0000 | 1,0000 | 0,0000 | 78 |
| `tree` / `svm` / `slugify` | 24 / 15 / 9 | 1,0000 | 0,50 | --- | --- | 1,0000 | 1,0000 | 0,125 / 0,200 / 0,000 | 43 / 30 / 18 |

Khi triển khai trực tuyến trên 6 dự án lõi ở Bảng 5.6 với cặp ngưỡng Platt $(\tau_{\text{low}}, \tau_{\text{high}}) = (0{,}85;\ 0{,}92)$, Tri-Zone cắt **−57,9%** lượt gọi SLM (235 → 99), giảm **−78,8%** thời gian `phase_a_slm_s` (571,9 → 121,3 s) và rẻ hơn `Pure-LLM` **10,1%** (\$0,2413 so với \$0,2685). Ngoài một ca stochastic outlier Pha A trên `slugify` (16,67% $\text{MS}_{\text{all}}$), trên **5/6 dự án còn lại**, Tri-Zone đạt **83,48% $\text{MS}_{\text{all}}$** — thu hẹp khoảng cách với `Pure-LLM` (84,20%) xuống chỉ **0,72 đpt** với chi phí rẻ hơn **8,5%**.

### 5.4.3. Kiểm toán bộ lọc equivalent mutant C2 qua ba lớp

Bảng 5.9 tổng hợp toàn diện độ tin cậy của bộ lọc C2 qua: (1) ablation ngoại tuyến trên **180 mutant vàng** gán nhãn độc lập bởi hai rater (`Rater-1` đủ ngữ cảnh, `Rater-2` blind labeling diff dòng; $\kappa = 0{,}2462$ toàn bộ, $\kappa = 0{,}4773$ trên 158 mẫu definitive), (2) nhật ký trực tuyến **60 lượt MultiFileTest** (27.546 mutant), và (3) **blind audit một rater** (`rater1`) trên toàn bộ 164 mẫu Tầng 2 duy nhất của `seed_42` (`results/summary/v2_c2_filter_audit.csv`, `v2_c2_human_rater1_164.csv`).

**Bảng 5.9:** Kiểm toán C2: 180 mẫu vàng, 60 lượt trực tuyến và 164 mẫu blind.

| Lớp kiểm toán / Cấu hình | Chuẩn tham chiếu | Mẫu ($n$) | TP / FP / TN / FN | Precision (%) | Recall (%) | F1 (%) | Accuracy (%) | Ghi chú |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | :--- |
| Không veto ($\theta = 0{,}70$) | `Rater-1` (đủ ctx) | 180 | 7 / 14 / 157 / 2 | 33,33 | 77,78 | 46,67 | 91,11 | 7/14 FP trên `raise` |
| Không veto ($\theta = 0{,}70$) | `Rater-2` (def.) | 158 | 3 / 14 / 133 / 8 | 17,65 | 27,27 | 21,43 | 86,08 | Không Hard Veto |
| Không veto ($\theta = 0{,}70$) | Đồng thuận 2 rater | 150 | 3 / 13 / 133 / 1 | 18,75 | 75,00 | 30,00 | 90,67 | Không Hard Veto |
| **Hard Veto (dòng, $\theta=0{,}85$)** | `Rater-1` (đủ ctx) | 180 | 7 / 5 / 166 / 2 | **58,33** | 77,78 | 66,67 | 96,11 | Khử 9/14 FP; 0 eq bị veto |
| Hard Veto (dòng, $\theta=0{,}85$) | `Rater-2` (def.) | 158 | 3 / 5 / 142 / 8 | 37,50 | 27,27 | 31,58 | 91,77 | 0/9 eq thật bị veto |
| Hard Veto (dòng, $\theta=0{,}85$) | Đồng thuận 2 rater | 150 | 3 / 4 / 142 / 1 | 42,86 | 75,00 | 54,55 | 96,67 | 0/9 eq thật bị veto |
| **Hard Veto (AST, $\theta=0{,}85$)** | `Rater-1` (đủ ctx) | 180 | 7 / 4 / 167 / 2 | **63,64** | 77,78 | **70,00** | **96,67** | Khử 10/14 FP `raise` |
| Hard Veto (AST, $\theta=0{,}85$) | `Rater-2` (def.) | 158 | 3 / 4 / 143 / 8 | 42,86 | 27,27 | 33,33 | 92,41 | AST `raise` đa dòng |
| Hard Veto (AST, $\theta=0{,}85$) | Đồng thuận 2 rater | 150 | 3 / 3 / 143 / 1 | 50,00 | 75,00 | 60,00 | 97,33 | AST `raise` đa dòng |
| Trực tuyến 60 lượt (27.546) | Nhật ký thực thi | 549 | --- / **0** / --- / --- | --- | --- | --- | --- | 7 S1; 419 CE-rej; 3 parse err; 0 S2 pos |
| Blind audit 164 mẫu (`seed_42`) | `rater1` (def.) | 135 | 0 / **0** / 113 / 22 | N/A | 0,00 | 0,00 | **83,70** | **100,00% Sp.**; 18/22 CE halluc.; 29 `unsure` |

Bốn *Hard Non-Equivalent Veto Guards* kích hoạt trên 86/180 (47,8%) mẫu vàng mà **không phủ quyết nhầm bất kỳ equivalent mutant thật nào (0/9)**, nâng Precision ngoại tuyến từ **33,33% lên 58,33%** (mức dòng) và **63,64%** (đủ AST `raise` đa dòng, F1 **70,00%**, Accuracy **96,67%**). Trực tuyến qua 60 lượt (27.546 mutant, 24.618 bị tiêu diệt, 2.921 sống), Tầng 1 lọc xác định 7 mutant (`gin_rummy`: 5, `tree`: 2), Tầng 2 xử lý 549 lượt (419 bị bác bỏ bởi `counterexample_found`, 3 lỗi parse) và sinh **0/549 dương tính giả**. Trên blind audit 164 mẫu (113 killable, 22 equivalent, 29 `unsure`), tập definitive ($n=135$) đạt **Specificity = 100,00%** (113/113), **NPV/Accuracy = 83,70%**, Precision `N/A` (0/0), với **18/22 (81,8%) FN** do SLM 7B bị hallucination phản ví dụ không phân biệt được (ví dụ `chips <= remained_chips` → `<`) và **4/22 (18,2%)** do suy luận cú pháp bề mặt.

> **Trả lời RQ3:** Trên cùng phần cứng L4, `PyMutRoute (Full)` đạt hiệu suất chi phí cao nhất (**25,76 MS/1¢**). Tắt C1 làm giảm nặng nhất cả chất lượng lẫn chi phí (−6,52 đpt $\text{MS}_{\text{all}}$, +55,0% chi phí); tắt C2-S1/Veto hay C2-S2 tăng chi phí +40,5%/+55,0%; tắt song song hóa, batching, early stopping chậm thêm **+219,6% (3,20×)**, **+30,1%** và **+26,5%**. Hard Veto Guards nâng Precision ngoại tuyến lên **58,33%/63,64%** (0 equivalent mutant bị veto) và đạt **100,00% Specificity** trực tuyến.

---

## 5.5. Kết quả RQ4: Độ bền hệ thống, phân tích lỗi và kiểm toán test smell AST

Kiểm toán toàn bộ 300 lượt MultiFileTest, 1.056 checkpoint cấp symbol, 18 lượt Component Ablation và 26 lượt BugsInPy chỉ ra **5 nhóm lỗi và đặc trưng độ bền nổi bật**:

1. **Triệt tiêu lỗi harness `mutmut` ngoài `doudizhu`:** Cả `PyMutRoute` và `Pure-LLM` đều đạt **0/57 lượt 0% MS** (và `not_checked = 0` toàn bộ) trên 19 dự án sạch, trong khi **CoverUp gặp 11/57 lượt 0% MS** do lệch cấu trúc trampoline/flat-module (`stock` $\times 3$, `structly` $\times 3$, `tree` $\times 3$, `svm/1337`, `gin_rummy/2026`).
2. **Nhạy cảm với đường dẫn tương đối lúc import:** `doudizhu/utils.py` đọc `././jsondata/card_type.json` ở thời điểm import khiến 2/3 seed `PyMutRoute` (riêng `seed=1337` pass 100%, 59,89% $\text{MS}_{\text{all}}$) và 3/3 seed `Pure-LLM` gặp collection error. Tương tự, trong biến thể *w/o C2-S2*, một dòng `import keras` thừa (có sẵn trên Colab nhưng không cài trong Docker cô lập) đã chặn collect 12 tệp test `keras_preprocessing` vốn đạt 100% pass.
3. **Cấu trúc Python động phức tạp:** `PyMutRoute` giải quyết thành công **1.004/1.056 symbol (95,08%)**, so với 1.017/1.056 (96,31%) của Pure-LLM và chỉ 123/1.056 (11,65%) của Pure-SLM. 52 symbol chưa vượt qua tập trung ở bất biến metaclass/descriptor (`structly`, `stock*`) và logic trọng tài trạng thái game (`gin_rummy`).
4. **Phản ví dụ chưa kiểm chứng thực thi ở C2 Tầng 2:** 18/22 FN trong blind audit bắt nguồn từ phản ví dụ hallucination của SLM 7B — khẳng định giá trị của hướng phát triển kiểm chứng thực thi phản ví dụ (*Executable Counterexample Verification*).
5. **Giới hạn Python 3.8 và tệp đơn khối trên BugsInPy:** 20/26 lỗi BugsInPy chạy Python 3.8 (không tương thích `mutmut 3.8.1`) và 4/26 nhắm vào tệp đơn khối 2.971–5.612 LOC của `youtube-dl`, giới hạn Pha B ở 2/26 lỗi.

### 5.5.1. Kiểm toán chất lượng test smell AST (300 bộ test)

Để đánh giá khả năng bảo trì mã test vượt ra ngoài độ phủ và đột biến `[cite: ouedraogo2026testsmells]`, bộ phân tích AST (`src/pymutroute/smells/detector.py`) quét 7 loại test smell Python trên toàn bộ **300 bộ test MultiFileTest** (60 bộ/phương pháp; tổng hợp từ `results/summary/v2_smells_summary.csv` và `smells_summary.csv` trong Bảng 5.10).

**Bảng 5.10:** Kiểm toán mật độ 7 loại test smell AST trên 300 test suite MultiFileTest (60 bộ/phương pháp).

| Phương pháp ($n=60$) | Tệp test | Hàm test | Tổng Smell | Smell / Test | Magic Num. | Assert. Roul. | Eager Test | Cond. Logic | Sens. Eq. | Dup. Assert | Mystery Guest |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pynguin (0.48.0) | 224 | 1.528 | 2.362 | 1,5458 | 1.584 | 561 | 217 | 0 | 0 | 0 | **0** |
| CoverUp (v0.6.3) | 1.604 | 3.137 | 4.615 | 1,4712 | 1.770 | 1.753 | 572 | 348 | 132 | 40 | **0** |
| Pure-SLM (7B) | 123 | 773 | 499 | 0,6455 | 247 | 136 | 12 | 25 | 78 | 1 | **0** |
| Pure-LLM | 1.017 | 9.367 | 8.759 | **0,9351** | 2.899 | 3.436 | 1.248 | 789 | 347 | 40 | **0** |
| **PyMutRoute (Full)** | **1.004** | **6.527** | **6.818** | **1,0446** | **2.993** | **2.253** | **653** | **533** | **363** | **23** | **0** |

`PyMutRoute` đạt mật độ **1,0446 smell/test** (6.818 smell / 6.527 hàm test, **0 *Mystery Guest*** nhờ cô lập ngữ cảnh đa tệp C1) — **giảm 29,0% so với CoverUp** (1,4712) và **32,4% so với Pynguin** (1,5458), tương đương `Pure-LLM` (0,9351). `Pure-SLM` có mật độ thấp (0,6455) chỉ vì sinh ra các test sơ sài (773 hàm test, 4,59% $\text{MS}_{\text{all}}$). Hai nhóm smell phổ biến nhất của `PyMutRoute` là *Magic Number* (2.993) và *Assertion Roulette* (2.253).

> **Trả lời RQ4:** `PyMutRoute` loại bỏ hoàn toàn lỗi harness `mutmut` ngoài `doudizhu` (**0/57** so với 11/57 ở CoverUp) và giải quyết **95,08%** symbol. Các giới hạn còn lại tập trung ở đường dẫn tương đối lúc import, phản ví dụ hallucination của SLM 7B và ràng buộc Python 3.8 của `mutmut 3.8.1`. Mật độ test smell đạt **1,0446 smell/test** (**−29,0%** vs CoverUp, **−32,4%** vs Pynguin, **0 *Mystery Guest***).

---

## 5.6. Đe dọa tính hợp lệ (Threats to Validity)

- **Tính hợp lệ nội tại (*Internal Validity*):** Tính ngẫu nhiên của LLM được kiểm soát bằng `temperature = 0,2 / 0,0` và $N=3$ seed trên benchmark chính; 10 biến thể ablation RQ3 chạy đơn seed (`seed=42`) nên các chênh lệch nhỏ $\pm 1$–$2$ đpt cần diễn giải thận trọng. Hai lượt ablation thành phần (*w/o C2-S1* trên `fuzzywuzzy`, *w/o C2-S2* trên `stock2`) dính 2 retry HTTP thoáng qua và đã được báo cáo minh bạch cả thời gian thô lẫn hiệu chỉnh; tương tự, lỗi `import keras` thừa ở *w/o C2-S2* trên `keras_preprocessing` được báo cáo song song cả kết quả thô 0,00% lẫn độ nhạy 12 tệp.
- **Tính hợp lệ bên ngoài (*External Validity*):** Dù MultiFileTest có 20 dự án đa tệp, sự hiện diện của `rlcard` và `stock`/`structly` tạo độ tương quan họ; đề án kiểm soát bằng cách báo cáo đồng thời cấp 20 dự án, 7 họ độc lập và 19 dự án ngoài `doudizhu`, bổ sung 26 lỗi thực tế BugsInPy. `PyMutRoute`/`Pure-LLM` chạy trên GPU Colab L4 còn `CoverUp`/`Pynguin` chạy trên CPU Docker (chỉ toàn bộ 66 lượt ablation RQ3 thực thi trên cùng host L4).
- **Tính hợp lệ cấu trúc (*Construct Validity*):** Các toán tử đột biến của `mutmut 3.8.1` không bao quát mọi lớp lỗi thực tế và đòi hỏi Python $\ge 3{,}10$ (giới hạn Pha B trên BugsInPy ở 2/26 bug); đề án bù đắp bằng đánh giá trực tiếp năng lực phát hiện lỗi thực tế `[cite: zhao2026correlation]` và kiểm toán test smell AST `[cite: ouedraogo2026testsmells]`. Với thẩm định C2, bộ 180 mẫu vàng ngoại tuyến có hai rater độc lập ($\kappa = 0{,}2462 / 0{,}4773$), còn blind audit trực tuyến trên 164 mẫu được hoàn thành bởi một rater duy nhất (`rater1`) và Tầng 2 sinh 0 dương tính nên việc đo lại $\kappa$ và Precision trực tuyến cần chấm kép trong tương lai; toàn bộ bảng chấm ngữ cảnh đầy đủ `v2_mutants_sample_164_context.csv` được phát hành mở phục vụ tái lập độc lập.
