---
marp: true
theme: default
paginate: true
size: 16:9
---

# PyMutRoute
## Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến

- **Học viên thực hiện:** Nguyễn Thanh Bình (`binh25ms13259@fsb.edu.vn`)
- **Đơn vị đào tạo:** FPT School of Business and Technology, FPT University, Vietnam
- **Sản phẩm:** `pymutroute` (CLI · GitHub Action · Streamlit Dashboard · 38 mô-đun · 280 unit test)
- **Năm thực hiện:** 2026

<!-- Speaker notes (~30s): Kính chào Hội đồng. Hôm nay em trình bày đề án Thạc sĩ Kỹ thuật phần mềm về PyMutRoute — hệ thống sinh unit test Python đa tệp tối ưu chi phí kết hợp context slicing, lọc equivalent mutant hai tầng, cascaded routing SLM–LLM và bộ máy thực thi song song. -->

---

## Nội dung trình bày (~19 phút)

| Phần | Nội dung | Thời lượng |
| :---: | :--- | :---: |
| 1 | Bối cảnh, khoảng trống nghiên cứu và kiến trúc C1–C3 | 3,5 phút |
| 2 | Sản phẩm Kỹ thuật phần mềm `pymutroute` | 2,0 phút |
| 3 | Thiết kế thực nghiệm (300 lượt + 26 lỗi + 66 ablation) | 2,0 phút |
| 4 | RQ1 & RQ2: Hiệu lực, BugsInPy, chi phí, biên Pareto & phân rã CPU | 5,0 phút |
| 5 | RQ3 & RQ4: Ablation cùng phần cứng L4, Tri-Zone, C2 & test smell | 4,5 phút |
| 6 | Kết luận, hạn chế và hướng phát triển | 2,0 phút |

<!-- Speaker notes (~20s): Bài trình bày trình bày thống nhất trên một kiến trúc PyMutRoute duy nhất, xuyên suốt từ đặt vấn đề, thiết kế KTPM đến thực nghiệm định lượng và kiểm toán độ tin cậy. -->

---

## 1. Bối cảnh và động lực nghiên cứu

Sinh unit test tự động bằng LLM cho dự án Python **đa tệp** đối mặt ba rào cản lớn:

1. **Lỗi ngữ cảnh liên tệp:** Relative import, re-export `__init__.py` và phụ thuộc trạng thái khiến sinh mã dễ gãy; nhồi cả repo gây loãng ngữ cảnh và đội chi phí token.
2. **Ảo tưởng độ phủ (*coverage illusion*) & equivalent mutant:** Test suite đạt 100% line coverage vẫn có thể chỉ đạt 4% Mutation Score; tích hợp mutation testing kéo theo equivalent mutant không thể tiêu diệt.
3. **Chi phí API & độ trễ CI/CD:** Mọi lượt sinh/sửa/kill mutant đều gọi frontier LLM thì chi phí token tăng cao và khó triển khai thường xuyên.

**Mục tiêu PyMutRoute:** Tối đa hóa hiệu lực kiểm thử và tốc độ thực thi trên **biên tối ưu Pareto chi phí–chất lượng**.

<!-- Speaker notes (~1m): Ví dụ tiêu biểu là dự án đa tệp nơi một hàm gọi helper từ tệp khác qua relative import; nếu thiếu ngữ cảnh, SLM sẽ gặp ImportError ngay vòng đầu. -->

---

## 2. Kiến trúc tổng thể PyMutRoute (C1 + C2 + C3 + Engine)

```
Repository Python (đa tệp)
   │
   ▼
[C1: CallGraphSlicer]  ── AST + call graph 1–2 hop, token budget 4.096, điểm σ
   │
   ▼
[Pha A: Sinh & Sửa]    ── C3 chọn SLM (7B cục bộ, $0) / LLM (API khi escalate)
   │                      Adaptive early stopping (≥90% hoặc 2 vòng <1,0 đpt)
   ▼
[Pha B: Mutation + C2] ── mutmut 3.8.1 (covered_only) + MutationSession cô lập
   │                      C2: 6 luật AST/TCE + 4 Hard Veto ($0) → SLM (conf ≥ 0,85)
   │                      Batch mutant killing (B=3) + không coverage regression
   ▼
Test suite xác minh + Log SHA-256 JSONL + Báo cáo (HTML/MD/JSON) + Dashboard
```

- **Thực thi song song `W=6`:** `ThreadPoolExecutor`, semaphore theo tầng (`OLLAMA_NUM_PARALLEL=6`), HTTP *keep-alive* và cache SHA-256 `CachedEquivalenceFilter`.

<!-- Speaker notes (~1.5m): Toàn bộ pipeline tách rời 6 Protocol chuẩn Strategy/Proxy. Bộ máy song song giúp nén 1.570,5 giây CPU cộng dồn xuống chỉ 366,4 giây thực tế (4,29×). -->

---

## 3. Ba đóng góp kỹ thuật cốt lõi (C1–C3)

- **C1 — Cross-File AST & Call-Graph Context Slicing (`slicer/`):**
  - Phân giải relative import và chuỗi re-export `__init__.py` có chống vòng lặp.
  - Tính `cross_file_complexity` ($\sigma = |\mathcal{C}_{\text{cross}}| + |\mathcal{E}_{\text{ext}}|$) *trước* khi cắt token budget 4.096.
- **C2 — Bộ lọc Equivalent Mutant hai tầng ưu tiên độ chính xác (`mutation/`):**
  - **Tầng 1 (\$0):** 5 luật AST bảo toàn kiểu Python + Luật 6 Bytecode TCE + **4 Hard Non-Equivalent Veto Guards** (chuỗi `raise`, tham số mặc định, khóa/chuỗi hằng, `None`).
  - **Tầng 2 (`temp=0.0`):** SLM 7B *counterexample-first* (`conf ≥ 0,85`, chặn `NaN`/`Inf`).
- **C3 — Cascaded Routing SLM→LLM & Budget Guard (`router/`):**
  - Ưu tiên xác định $f_{\text{fail}} \ge k \succ r_{\text{mut}} \ge m \succ \sigma \ge T$ (mặc định `2, 1, 5`).
  - Tùy chọn **Tri-Zone XGBoost** hiệu chỉnh Platt ($\tau_{\text{low}}=0{,}85,\ \tau_{\text{high}}=0{,}92$).

<!-- Speaker notes (~1m): C1 giúp SLM 7B đủ ngữ cảnh để không fail sớm; C2 chặn false escalation từ equivalent mutant; C3 tập trung ngân sách API vào đúng chỗ khó. -->

---

## 4. Sản phẩm Kỹ thuật phần mềm `pymutroute`

- **Quy mô & kiến trúc:** **38 tệp Python** (`4.738` câu lệnh) chia 4 tầng, lõi chỉ phụ thuộc 3 thư viện nhẹ (`pydantic`, `pyyaml`, `httpx`).
- **Ba giao diện hoàn chỉnh:**
  1. **CLI (`pymutroute`):** `init`, `estimate-cost`, `run`, `report` (`text|json|html|markdown`).
  2. **Composite GitHub Action (`action.yml`):** Tự động chạy trên PR, bình luận kết quả và upload artifact.
  3. **Streamlit Web Dashboard (4 tab):** Overview & KPIs, Cost & Routing, Per-Symbol Browser, Call-Graph Explorer.
- **Kiểm định chất lượng tự động (`make verify`):**
  - `verify_repo.py`: **PASS** · `ruff check` & `format`: **PASS** (`209` tệp) · `mypy --strict`: **0 lỗi (38/38 tệp)**.
  - **`pytest` ngoại tuyến:** **280 passed, 1 deselected** (`@pytest.mark.live`).
  - **Statement coverage:** **87%** tổng thể (**89,9%** phần lõi ngoài `dashboard/app.py`).
  - **Gói tái lập SHA-256:** **58/58 artifact** xác thực sạch (`results/MANIFEST.sha256`).

<!-- Speaker notes (~1m): Đây là phần KTPM cốt lõi của đề án — toàn bộ kiểm thử CI chạy ngoại tuyến ở chi phí 0 USD, cài đặt sạch bằng wheel và có đủ 3 giao diện vận hành thực tế. -->

---

## 5. Thiết kế thực nghiệm

- **MultiFileTest (20 dự án đa tệp, 122 tệp, 13.092 LOC):**
  - 5 phương pháp (`Pynguin 0.48.0`, `CoverUp 0.6.3`, `Pure-SLM 7B`, `Pure-LLM`, `PyMutRoute`) × 3 seed (`42, 1337, 2026`) = **300 lượt chạy** (`1.056` symbol/phương pháp).
  - Kiểm soát thiên lệch họ dự án qua **3 phạm vi**: 20 dự án ($n=60$), **7 họ độc lập**, và 19 dự án ngoài `doudizhu` ($n=57$).
- **BugsInPy (26 lỗi thực tế tái lập):** Giao thức regression testing (*pass-on-fixed / fail-on-buggy*) so với CoverUp.
- **Ablation cùng phần cứng Colab L4:** **66 lượt** trên 6 dự án lõi (84 symbol, `seed=42`).
- **Kiểm toán C2 & test smell:** 180 mẫu vàng ngoại tuyến (hai rater), 60 lượt trực tuyến (`27.546` mutant), **blind audit 164 mẫu thực tế** (`rater1`), và quét **7 test smell AST trên 300 test suite**.
- **Cô lập & thống kê:** Docker `--network=none` (`not_checked=0`); **Wilcoxon signed-rank** (Holm–Bonferroni $m=4$) + **Vargha–Delaney $\hat{A}_{12}$**.

<!-- Speaker notes (~1m): Toàn bộ khâu chấm độ phủ và đột biến chạy cô lập không mạng để bảo đảm kết quả công bằng và tái lập hoàn toàn. -->

---

## 6. RQ1 — Hiệu lực trên 300 lượt MultiFileTest

| Phạm vi / Phương pháp | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **20 dự án** — Pynguin (0.48.0) | 46,11 | 56,34 | 41,82 | 8,77 | 18,70 |
| **20 dự án** — Pure-SLM (7B) | 73,33 | 21,76 | 9,16 | 4,59 | 45,71 |
| **20 dự án** — CoverUp (0.6.3) | **98,02** | 86,11 | 78,94 | 57,61 | 69,27 |
| **20 dự án** — Pure-LLM | 94,82 | **90,64** | **85,75** | **79,85** | **86,70** |
| **20 dự án — PyMutRoute (Full)** | 96,40 | 87,10 | 80,29 | **71,60** | **83,63** |
| **7 họ độc lập — PyMutRoute** | **98,85** | 89,48 | 82,50 | **72,78** | 84,09 |
| **19 dự án sạch — PyMutRoute** | 99,72 | 90,34 | 83,44 | **74,32** | 86,45 |

- Vượt **CoverUp +13,99 đpt** $\text{MS}_{\text{all}}$ (**+20,08 đpt** theo 7 họ, $\hat{A}_{12}=0{,}796$ *large*; $p_{\text{adj}}=0{,}023$ ở $n=60$).
- Vượt **Pynguin +62,83 đpt** và **Pure-SLM +67,01 đpt** (đều $p_{\text{adj}}<0{,}001$).
- **0/57 lỗi harness `mutmut`** trên 19 dự án ngoài `doudizhu` (so với **11/57** ở CoverUp).

<!-- Speaker notes (~1.5m): Độ lệch chuẩn MS của PyMutRoute chỉ 15,11%, thấp hơn một nửa CoverUp (31,74%). -->

---

## 7. RQ1 (tiếp) — Phát hiện 26 lỗi thực tế trên BugsInPy

| Dự án | Số bug | PyMutRoute (Full) | CoverUp (0.6.3) | Ghi chú |
| :--- | ---: | :---: | :---: | :--- |
| `PySnooper` | 1 | 1 / 1 (100%) | 1 / 1 (100%) | Pha A (py3.8) |
| `tqdm` | 6 | **3 / 6 (50,0%)** | 1 / 6 (16,7%) | CoverUp: timeout / `TypeError` |
| `youtube-dl` | 6 | **3 / 6 (50,0%)** | 0 / 6 (0,0%) | `#43` do **SLM cục bộ tự giải (\$0)** |
| `thefuck` | 4 | **1 / 4 (25,0%)** | 0 / 4 (0,0%) | Pha A (py3.8) |
| `httpie` | 3 | **3 / 3 (100%)** | 0 / 3 (0,0%) | Bắt trọn cả bug đa tệp `#2` |
| `black` | 6 | **2 / 6 (33,3%)** | 0 / 6 (0,0%) | CoverUp: timeout / lỗi quyền log |
| **TỔNG CỘNG** | **26** | **13 / 26 (50,0%)** | **2 / 26 (7,7%)** | **Gấp 6,5×** · Chi phí **\$0,1938** vs \$0,1417 |

- Tỷ trọng SLM trên BugsInPy: **68 SLM / 88 LLM (43,6%)**; 24/26 bug chạy Pha A do `mutmut 3.8.1` yêu cầu Python ≥3.10 (20 bug py3.8) và 4 tệp đơn khối `youtube-dl` >2.900 LOC.

<!-- Speaker notes (~1m): Ngoài 16 timeout 300 s và 4 lỗi quyền log của CoverUp, PyMutRoute vẫn phát hiện 13/26 bug với chi phí chưa tới 20 xu. -->

---

## 8. RQ2 — Hiệu quả chi phí, tốc độ & biên Pareto

| Phương pháp ($n=60$) | SLM / LLM | SLM% | Chi phí 60 lượt (\$) | \$/100 LOC | T.gian (p) | MS/1¢ | Pareto |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Pynguin (0.48.0) | 0 / 0 | 0,0% | 0,0000 | 0,00000 | **4,81** | --- | **Tối ưu** |
| Pure-SLM (7B) | 4.847 / 0 | 100,0% | 0,0000 | 0,00000 | 36,94 | --- | Dominated |
| CoverUp (0.6.3) | 0 / 5.895 | 0,0% | 2,9273 | 0,00745 | 8,70 | 11,81 | Dominated |
| **PyMutRoute (Full)** | **2.656 / 1.958** | **57,6%** | **2,6260** | **0,00669** | 6,11 | **16,36** | **Tối ưu** |
| Pure-LLM | 0 / 2.012 | 0,0% | 3,4963 | 0,00890 | 5,24 | 13,70 | **Tối ưu** |

- **Tiết kiệm 24,89% chi phí API** so với Pure-LLM ($p_{\text{adj}} = 9{,}54 \times 10^{-5}$; **7/7 họ rẻ hơn ở −28,85%**).
- **Chi phối hoàn toàn CoverUp:** rẻ hơn **10,29%**, nhanh hơn **29,79%** (6,11 vs 8,70 p/repo, $p_{\text{adj}}=0{,}0385$), $\text{MS}_{\text{all}}$ cao hơn **+13,99 đpt**.
- **Hiệu suất chi phí #1 ở cả 3 phạm vi:** **16,36** (20 dự án) · **21,71** (7 họ) · **17,07** (19 dự án sạch).

<!-- Speaker notes (~1.5m): Minh bạch đánh đổi: Pure-LLM nhanh hơn 52 giây/repo và MS cao hơn 8,24 đpt, nhưng PyMutRoute là điểm cân bằng chất lượng-trên-USD tốt nhất toàn bảng. -->

---

## 9. RQ2 (tiếp) — Phân rã thời gian CPU theo pha ($n=60$)

| Pha thực thi | PyMutRoute (s) | Tỷ trọng (%) | Pure-LLM (s) | Tỷ trọng (%) |
| :--- | ---: | ---: | ---: | ---: |
| `phase_a_slm_s` (Sinh/sửa SLM) | 576,78 | **36,73%** | 0,00 | 0,00% |
| `phase_a_llm_s` (Sinh/sửa LLM) | 423,87 | **26,99%** | 705,99 | **63,91%** |
| `phase_b_llm_s` (Kill mutant LLM) | 156,82 | 9,99% | 130,03 | 11,77% |
| `mutmut_init_s` (Khởi tạo) | 139,65 | 8,89% | 142,42 | 12,89% |
| `phase_a_pytest_s` (Sandbox) | 130,55 | 8,31% | 69,53 | 6,29% |
| `mutmut_exec_s` (Chạy mutant) | 78,74 | 5,01% | 43,15 | 3,91% |
| `c2_filter_s` + khác | 64,07 | 4,07% | 13,59 | 1,22% |
| **Tổng CPU → Wall-clock** | **1.570,48 → 366,41** | **4,29×** | **1.104,71 → 314,42** | **3,51×** |

- Riêng bộ lọc **C2** chỉ chiếm **32,60 s (2,08%)** và **C1 slicing** chỉ **0,02 s (0,00%)**.

<!-- Speaker notes (~1m): Việc C1 và C2 gần như không tốn thời gian thực thi cho thấy chi phí phân tích tĩnh là cực nhỏ so với gọi mô hình. -->

---

## 10. RQ3 — Ablation thống nhất cùng phần cứng Colab L4 (66 lượt)

| Biến thể (6 dự án lõi, 84 symbol, `seed=42`) | Pass | Line | $\text{MS}_{\text{all}}$ | Chi (\$) | $\Delta$Chi | T.gian (p) | MS/1¢ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **PyMutRoute (Full)** | 100,0 | 93,06 | 76,43 | **0,1780** | 0,0% | 31,31 | **25,76** |
| *w/o C1* (tắt slicing, 68/84 sym) | 100,0 | **85,27** | **69,91** | 0,2759 | **+55,0%** | 32,62 | 15,20 |
| *w/o C2-S1* (tắt AST/Veto)$^\dagger$ | 100,0 | 93,94 | 77,20 | 0,2501 | **+40,5%** | 36,86 | 18,52 |
| *w/o C2-S2* (thô / nhạy 12 tệp)$^{\dagger\ddagger}$ | 83,3 / 100 | 79,1 / 94,5 | 64,2 / 76,0 | 0,2760 | **+55,0%** | 35,43 | 14,0 / 16,5 |
| *w/o Parallel* ($W=1$, tắt cache) | 100,0 | 92,83 | 75,39 | 0,1899 | +6,7% | **100,06** | 23,82 |
| *w/o Batch* ($B=1$) | 100,0 | 95,14 | 77,25 | 0,2066 | +16,1% | **40,74** | 22,43 |
| *w/o Early Stop* | 100,0 | 93,78 | 79,79 | 0,2432 | **+36,6%** | **39,60** | 19,69 |
| *w/o Persistent* | 100,0 | 95,57 | 77,97 | 0,1899 | +6,6% | 29,23 | 24,64 |
| Pure-LLM | 100,0 | 95,23 | **84,52** | 0,2685 | +50,8% | **29,04** | 18,89 |
| Tri-Zone Predictive (cả 6 / bỏ `slugify`) | 100,0 | 88,1 / 94,9 | 72,3 / **83,5** | 0,2413 | +35,6% | 30,77 | 18,0 / 18,1 |

- $^\dagger$Hiệu chỉnh 2 retry LLM thoáng qua: *w/o C2-S1* còn **34,77 p** (+11,0%), *w/o C2-S2* còn **33,37 p** (+6,6%). $^\ddagger$1 dòng `import keras` thừa chặn collect Docker; bỏ riêng tệp này đạt 106/106 pass (`not_checked=0`).

<!-- Speaker notes (~1.5m): Cả C1, C2 và 3 đòn bẩy engine (song song 3,20×, batch +30,1%, early stop +26,5%) đều đóng góp rõ rệt trên cùng phần cứng L4. -->

---

## 11. RQ3 (tiếp) — Kiểm toán bộ lọc C2 ba lớp & Tri-Zone

| Lớp kiểm toán C2 | Chuẩn tham chiếu | TP / FP / TN / FN | Prec. / Rec. (%) | F1 / Acc. (%) |
| :--- | :--- | :---: | :---: | :---: |
| Không veto ($\theta=0{,}70$) | 180 vàng (`Rater-1`) | 7 / 14 / 157 / 2 | 33,33 / 77,78 | 46,67 / 91,11 |
| **Hard Veto (dòng, $\theta=0{,}85$)** | 180 vàng (`Rater-1`) | 7 / 5 / 166 / 2 | **58,33** / 77,78 | 66,67 / 96,11 |
| **Hard Veto (AST `raise`, $0{,}85$)** | 180 vàng (`Rater-1`) | 7 / 4 / 167 / 2 | **63,64** / 77,78 | **70,00 / 96,67** |
| Trực tuyến 60 lượt (27.546 mutant) | Nhật ký thực thi | --- / **0** / --- / --- | 7 S1 · 419 CE-rej | **0/549 FP Tầng 2** |
| **Blind audit 164 mẫu (`seed_42`)** | `rater1` (135 def.) | 0 / **0** / 113 / 22 | N/A / 0,00 | **100% Sp. / 83,7% Acc** |

- **0/9 equivalent mutant thật bị veto**; 18/22 FN trực tuyến do hallucinated counterexample của SLM 7B → động lực cho kiểm chứng thực thi phản ví dụ.
- **Tri-Zone XGBoost** (LOFO lồng nhau 1.056 symbol): **ROC-AUC 0,7103**, **PR-AUC 0,9620**; cắt **57,9%** lượt SLM, rẻ hơn Pure-LLM **10,1%**, và đạt **83,48% $\text{MS}_{\text{all}}$** trên 5/6 dự án (trừ `slugify`).

<!-- Speaker notes (~1.5m): Nêu rõ giới hạn trung thực: blind audit 164 mẫu do 1 rater thực hiện nên chưa tính lại kappa mới, và đã phát hành mở bảng ngữ cảnh đầy đủ. -->

---

## 12. RQ4 — Độ bền hệ thống & Kiểm toán 7 loại test smell AST

| Phương pháp ($n=60$) | Tệp test | Hàm test | Tổng Smell | Smell / Test | Top 2 (`Magic Num.` / `Assert. Roul.`) | Mystery Guest |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| Pynguin (0.48.0) | 224 | 1.528 | 2.362 | 1,5458 | 1.584 / 561 | **0** |
| CoverUp (0.6.3) | 1.604 | 3.137 | 4.615 | 1,4712 | 1.770 / 1.753 | **0** |
| Pure-SLM (7B) | 123 | 773 | 499 | 0,6455 | 247 / 136 | **0** |
| Pure-LLM | 1.017 | 9.367 | 8.759 | **0,9351** | 2.899 / 3.436 | **0** |
| **PyMutRoute (Full)** | **1.004** | **6.527** | **6.818** | **1,0446** | **2.993 / 2.253** | **0** |

- **Độ bền:** Giải quyết **1.004/1.056 symbol (95,08%)**; **0/57 lỗi harness** ngoài `doudizhu` (so với 11/57 ở CoverUp).
- **Chất lượng bảo trì:** Giảm **29,0%** mật độ test smell so với CoverUp và **32,4%** so với Pynguin, **0 *Mystery Guest***.

<!-- Speaker notes (~1m): Pure-SLM ít smell chỉ vì sinh các test rất sơ sài (4,59% MS); PyMutRoute giữ chất lượng bảo trì gần sát Pure-LLM. -->

---

## 13. Kết luận, Hạn chế và Hướng phát triển

- **Đóng góp đã đạt:**
  - Hệ thống `PyMutRoute` thống nhất (C1–C3 + engine song song `W=6, B=3`), **38 mô-đun**, **280 test ngoại tuyến**, **58/58 artifact SHA-256**.
  - **#1 hiệu suất chi phí (16,36 MS/1¢)**, tiết kiệm **24,89%** vs Pure-LLM, **nhanh hơn 29,79%** & vượt **+13,99 đpt** MS so với CoverUp, phát hiện **13/26 (50,0%)** lỗi BugsInPy (**6,5×** CoverUp).
  - Ablation cùng phần cứng L4 (66 lượt) xác nhận đóng góp của C1, C2, song song hóa (`3,20×`), batching và early stopping; C2 đạt **58,33%/63,64%** Precision ngoại tuyến và **100% Specificity** trực tuyến.
- **Hạn chế trung thực:** Ablation đơn seed (`seed=42`, 2 retry LLM thoáng qua); blind audit 164 mẫu C2 thực hiện bởi 1 rater; `mutmut 3.8.1` đòi hỏi Python ≥3.10 và quét cấp tệp trên monolith lớn.
- **Hướng phát triển:** Kiểm chứng thực thi phản ví dụ (*Executable Counterexample Verification*) + chấm kép 164 mẫu C2; *function-scoped mutation* & hỗ trợ Python 3.8; tự động tinh chỉnh `(k, m, T)`, đánh giá quy mô lớn `TestSmellRefactorer`, và mở rộng lên $n \ge 12$ họ dự án độc lập.

<!-- Speaker notes (~1m): Em xin cảm ơn quý Thầy, Cô trong Hội đồng đã lắng nghe và rất mong nhận được ý kiến góp ý của Hội đồng. -->
