---
marp: true
theme: default
paginate: true
footer: "PyMutRoute · Đề án Thạc sĩ Kỹ thuật Phần mềm (Thời lượng trình bày: 15–20 phút)"
---

# PyMutRoute
## Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến

- **Tác giả:** Nguyễn Thanh Bình (`binh25ms13259@fsb.edu.vn`) · FPT School of Business and Technology, FPT University, Vietnam
- **Sản phẩm:** `pymutroute v0.2.0` (CLI · GitHub Action · Streamlit Dashboard · Động cơ thực thi v2.0)
- **Thời lượng trình bày:** 17–20 phút (18 slide chính + 4 slide dự phòng Q&A)

<!-- Speaker notes (~30s): Kính thưa Hội đồng, hôm nay tôi xin trình bày đề án Thạc sĩ Kỹ thuật Phần mềm về PyMutRoute — hệ thống sinh kiểm thử đơn vị Python đa tệp tối ưu chi phí API bằng cách kết hợp mô hình ngôn ngữ cỡ nhỏ 7B cục bộ miễn phí và mô hình ngôn ngữ lớn tiên tiến theo tín hiệu kiểm thử và đột biến. -->

---

## Nội dung trình bày (~19 phút)

| Phần | Nội dung | Thời lượng |
|---|---|---:|
| 1 | Bài toán và động lực (3 rào cản thực tế) | 2,0 phút |
| 2 | Kiến trúc hệ thống và 3 đóng góp kỹ thuật (C1–C3) | 4,0 phút |
| 3 | Thiết kế KTPM và sản phẩm phần mềm (`v0.2.0`) | 2,0 phút |
| 4 | Thực nghiệm 300 lượt + 26 lỗi thật + C2 (RQ1–RQ4) | 5,5 phút |
| 5 | Mở rộng P4.8 (XGBoost) và P4.9 (Mùi kiểm thử) | 2,0 phút |
| 6 | PyMutRoute v2.0: tối ưu tốc độ, ablation Gói 2, kiểm toán C2 v2 và Kết luận | 3,5 phút |

<!-- Speaker notes (~20s): Bài trình bày gồm 6 phần: đặt vấn đề đa tệp và chi phí, kiến trúc C1–C3, sản phẩm KTPM, kết quả thực nghiệm trọn bộ 300 lượt chạy v1.0, hai mở rộng P4.8–P4.9, và chiến dịch nâng cấp PyMutRoute v2.0 cùng kết luận. -->

---

## 1. Bối cảnh và ví dụ động lực

Sinh kiểm thử Python đa tệp bằng mô hình ngôn ngữ lớn (LLM) vướng **ba rào cản đan xen**:

1. **Ngữ cảnh liên tệp và phình token:** Thiếu định nghĩa qua `relative import` / `__init__.py` re-export gây `ImportError`; nhồi toàn bộ tệp làm tăng chi phí và làm loãng ngữ cảnh của mô hình ngôn ngữ cỡ nhỏ (SLM 7B).
2. **Ảo giác độ phủ (*coverage illusion*) và đột biến tương đương:** Bộ kiểm thử đạt 100% độ phủ dòng vẫn có thể bỏ sót lỗi biên và lời khẳng định lỏng; bổ sung kiểm thử đột biến (`mutmut`) lại gặp *equivalent mutants* gây lặp vô ích.
3. **Chi phí LLM tiên tiến quá cao trong CI/CD:** Giao mọi vòng sinh và sửa kiểm thử cho LLM thương mại không kinh tế, trong khi SLM 7B cục bộ chạy ở chi phí biên \$0 nhưng chỉ tự giải được **11,65%** biểu tượng đa tệp (`slm_only`).

<!-- Speaker notes (~1.5m): Ngay trên một gói 3 tệp nhỏ như billing (`rules.py`, `__init__.py`, `invoice.py`), CoverUp đạt độ phủ cao nhưng dễ bỏ sót điều kiện biên hoặc lỗi logic; nếu đưa sang mutmut thì chuỗi logger.debug không đổi hành vi sẽ khiến tác tử lặp vô ích. -->

---

## 2. Kiến trúc tổng thể PyMutRoute (C1 + C2 + C3)

```mermaid
flowchart LR
  Repo["Multi-File Repo"] --> C1["C1: AST & Call-Graph Slicer\n(Token budget + complexity T)"]
  C1 --> SLM["Tier 1: Qwen2.5-Coder-7B\n(Local $0 API)"]
  SLM --> Gate["Phase A: pytest-cov\n+ Phase B: mutmut 3.8.1"]
  Gate -- "Fail / Stubborn" --> C2["C2: 2-Stage Equiv. Filter\n(AST + Veto -> SLM T=0.0)"]
  C2 -- "Killable mutants" --> C3{"C3 Router\nfail>=k | mut>=m | comp>=T\n+ USD Budget Guard"}
  C3 -- "No" --> SLM
  C3 -- "Yes" --> LLM["Tier 2: Frontier LLM\n(deepseek-v4-pro)"]
  LLM --> Gate
  Gate -- "All passed" --> Out["Test Suite + Logs"]
```

<!-- Speaker notes (~1m): Kiến trúc không phải ghép nối rời rạc mà cộng hưởng chặt: C1 lập chỉ mục và nén ngữ cảnh giúp SLM 7B hiểu đúng import để chạy Pha A và phân loại C2; C2 lọc đột biến tương đương để bảo vệ C3 khỏi leo thang sai lên LLM đắt tiền. -->

---

## 3. Ba đóng góp kỹ thuật cốt lõi (C1–C3)

- **C1 — Cắt lát ngữ cảnh theo đồ thị lời gọi (`slicer/`):**
  - Phân giải `import`, `from ... import`, *relative import* và tái xuất `__init__.py` (1–2 hop), tính chỉ số `cross_file_complexity` ($\sigma$) trước khi cắt ngân sách token.
- **C2 — Bộ lọc đột biến tương đương hai tầng (`mutation/`):**
  - Tách biệt hoàn toàn với cấu hình hạ tầng `mutate_only_covered_lines`.
  - **Tầng 1 (\$0):** 5 luật AST bảo toàn kiểu Python (*docstring/comment, annotation, dead branch, logger debug string, algebraic identity*), bổ sung Luật 6 Bytecode TCE và 4 chốt chặn *Hard Non-Equivalent Veto Guards* ở v2.0.
  - **Tầng 2 (`temperature = 0.0`):** SLM 7B cục bộ bảo thủ (ngưỡng 0,70 ở v1.0; nâng lên 0,85 kèm *counterexample-first* ở v2.0).
- **C3 — Định tuyến phân tầng không cần huấn luyện (`router/`):**
  - Mặc định Tầng 1 SLM 7B; chỉ leo thang Tầng 2 khi lỗi liên tiếp $\ge k=2$, đột biến sống dai $\ge m=1$, hoặc $\sigma \ge T=5$; kèm **Budget Guard** chặn cứng ngân sách USD.

<!-- Speaker notes (~2m): Nhấn mạnh điểm mới của C2 tách khỏi cấu hình covered-only của hạ tầng và C3 hoàn toàn không cần dữ liệu huấn luyện trước như SWE-Router mà dựa trên tín hiệu pytest/mutmut xác định. -->

---

## 4. Góc độ Kỹ thuật Phần mềm: Sản phẩm `PyMutRoute v0.2.0`

- **Kiến trúc 4 tầng mô-đun (38 tệp nguồn `src/pymutroute/`):** Presentation (`cli/`, `dashboard/`, GitHub Action) · Orchestration (`pipeline.py`, `agent/`) · Domain (`slicer/`, `mutation/`, `router/`, `smells/`) · Infrastructure (`models/`, `runner/`, `config.py`).
- **Ba giao diện hoàn chỉnh:**
  1. CLI `pymutroute` (`init`, `run`, `report` HTML/JSON/MD, `estimate-cost`)
  2. Composite GitHub Action (tự chạy trên Pull Request kèm chốt Budget Guard)
  3. Web Dashboard Streamlit 4 tab (tách `data.py` và `app.py`)
- **Kiểm chứng chất lượng phần mềm:** Đóng gói wheel sạch `.whl`, 100% sạch `ruff` và `mypy --strict` (38/38 tệp), vượt `scripts/verify_repo.py`, đạt **278 ca kiểm thử ngoại tuyến `pytest` (1 deselected)**, độ phủ lõi cơ sở 90,6%, và gói tái lập SHA-256 `results/MANIFEST.sha256` (**58/58** tạo tác).

<!-- Speaker notes (~1.5m): Về phần mềm KTPM (Chương 2 và 4), hệ thống có tài liệu SRS, 5 biểu đồ UML đầy đủ, tách lớp rõ ràng, đạt độ phủ lõi 90,6% ở mốc cơ sở, mở rộng lên 278 test ngoại tuyến và đóng gói cài đặt thực tế. -->

---

## 5. Thiết kế thực nghiệm (300 lượt + 26 lỗi + 180 đột biến)

- **MultiFileTest (`ProjectTest`):** 20 dự án đa tệp (122 tệp, 13.092 LOC) $\times$ 5 phương pháp (`pynguin`, `slm_only`, `coverup`, `llm_only`, `full`) $\times$ 3 seed `{42, 1337, 2026}` = **300 lượt chạy** (1.056 biểu tượng mỗi cấu hình PyMutRoute).
- **Kiểm soát thiên lệch họ dự án:** Báo cáo song song **20 dự án** và **7 họ độc lập** (`rlcard` [9], `stock/structly` [5], `fuzzy/thefuzz` [2] và 4 họ đơn).
- **BugsInPy:** 26 lỗi thực tế tái lập chuẩn 100% (*fixed* pass $\rightarrow$ *buggy* fail) trên 6 dự án (52 lượt `full` so với `coverup`).
- **Thẩm định C2 v1:** 180 đột biến phân tầng, gán nhãn độc lập bởi hai người chấm (`Rater-1` đủ ngữ cảnh, `Rater-2` chấm mù diff dòng).
- **Môi trường cô lập và kiểm định:** Container `--network=none` ở pha đo; **Wilcoxon signed-rank** (kèm Holm–Bonferroni) và **Vargha–Delaney $\hat{A}_{12}$**. Tổng thực chi toàn chiến dịch v1.0: **\$14,9636 / \$50,00**.

<!-- Speaker notes (~1m): Toàn bộ 300 lượt v1.0 đã chạy và bảo toàn nguyên trạng cả các ca lỗi hạ tầng (không chọn lọc số liệu đẹp), với tổng chi phí toàn chiến dịch v1.0 chỉ 14,9636 USD (trong đó 13,2604 USD cho pilot, P4.1 và P4.2). -->

---

## 6. RQ1 — Hiệu lực trên 300 lượt MultiFileTest

| Phương pháp | Pass (%) | Line (%) | Branch (%) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) |
|---|---:|---:|---:|---:|---:|
| *20 dự án ($N=3$ seed, 300 lượt)* | | | | | |
| Pynguin (`0.48`) | 46,11 $\pm$ 25,80 | 56,34 $\pm$ 29,88 | 41,82 $\pm$ 32,21 | 8,77 $\pm$ 13,47 | 18,70 $\pm$ 20,06 |
| Pure-SLM (`7B`) | 73,33 $\pm$ 33,51 | 21,76 $\pm$ 12,92 | 9,16 $\pm$ 14,89 | 4,59 $\pm$ 3,90 | 45,71 $\pm$ 24,87 |
| CoverUp (`v0.6.3`) | **98,02 $\pm$ 7,44** | 86,11 $\pm$ 14,80 | 78,94 $\pm$ 20,73 | 57,61 $\pm$ 31,74 | 69,27 $\pm$ 31,95 |
| Pure-LLM | 94,92 $\pm$ 16,29 | **91,27 $\pm$ 17,87** | **86,90 $\pm$ 17,91** | 68,82 $\pm$ 28,56 | 73,81 $\pm$ 28,46 |
| **PyMutRoute (`full`)** | 96,57 $\pm$ 14,89 | 89,04 $\pm$ 16,48 | 82,27 $\pm$ 19,08 | **71,06 $\pm$ 20,35** | **79,80 $\pm$ 17,70** |
| *7 họ độc lập ($N=3$ seed)* | | | | | |
| CoverUp (`v0.6.3`) | 95,10 $\pm$ 12,54 | 84,53 $\pm$ 13,41 | 79,79 $\pm$ 13,15 | 52,70 $\pm$ 27,60 | 63,41 $\pm$ 31,05 |
| Pure-LLM | 97,96 $\pm$ 3,49 | **92,07 $\pm$ 11,46** | **87,34 $\pm$ 14,24** | 66,87 $\pm$ 17,07 | 74,57 $\pm$ 14,75 |
| **PyMutRoute (`full`)** | **98,88 $\pm$ 2,85** | 91,50 $\pm$ 7,54 | 85,51 $\pm$ 10,30 | **73,68 $\pm$ 11,74** | **82,33 $\pm$ 7,54** |

- `Full` **đứng #1 về Mutation Score** cả ở 20 dự án (**71,06%**, vượt CoverUp +13,45 đpt, Pure-LLM +2,24 đpt) lẫn 7 họ độc lập (**73,68%**, vượt CoverUp +20,98 đpt, $\hat{A}_{12}=0{,}755$ *large*).
- Ổn định nhất trên `mutmut`: `54/60 (90,0%)` lượt có `MS > 0` (trung bình sạch **78,95%**; trung vị **77,09%**), so với 49/60 (`coverup`) và 48/60 (`llm_only`).

<!-- Speaker notes (~1.5m): Điểm sáng lớn nhất là khi khử trùng lặp thành 7 họ độc lập, `full` dẫn đầu cả Pass Rate (98,88%) lẫn Mutation Score (73,68% MS_all và 82,33% MS_cov). -->

---

## 7. RQ1 (tiếp) — Phát hiện 26 lỗi thực tế trên BugsInPy

| Dự án (Số lỗi) | PyMutRoute (`full`) | CoverUp (`v0.6.3`) | Nguyên nhân chính các ca sót |
|---|---:|---:|---|
| `PySnooper` (1) | **1 / 1** | 1 / 1 | — |
| `black` (6) | **4 / 6** | 0 / 6 | `full` chỉ chạy Pha A py3.8 (2); `coverup` timeout và lỗi quyền (6) |
| `httpie` (3) | **2 / 3** | 0 / 3 | `full` Pha A py3.8 (1); `coverup` timeout 300s (3) |
| `thefuck` (4) | **2 / 4** | 0 / 4 | `full` Pha A py3.8 (2); `coverup` timeout và lỗi venv py3.8 (4) |
| `tqdm` (6) | **4 / 6** | 1 / 6 | `full` Pha A py3.8 (2); `coverup` timeout và `TypeError` (5) |
| `youtube-dl` (6) | **2 / 6** | 0 / 6 | `full` 3 tệp đơn khối >2.900 LOC; `coverup` timeout và lỗi quyền (6) |
| **Tổng (26 lỗi)** | **15 / 26 (57,7%)** | **2 / 26 (7,7%)** | Chi phí: **\$0,2451** so với **\$0,1417** |

- **Gấp 7,5 lần CoverUp (+50,0 đpt)**; 477 ca kiểm thử vượt bản sửa, 67 ca bắt trúng bản lỗi.
- 8/11 lỗi sót của `full` thuộc môi trường Python 3.8 không chạy được `mutmut 3.8.1` (`Python >= 3.10`), khẳng định **Pha B hướng đột biến quyết định khả năng bắt lỗi thực tế**.

<!-- Speaker notes (~1m): CoverUp chỉ đạt 7,7% dù trên MultiFileTest độ phủ dòng đạt 86%, chứng minh độ phủ cấu trúc cao nhưng thiếu đột biến thì lời khẳng định vẫn dễ bỏ lọt lỗi thật. -->

---

## 8. RQ2 — Hiệu quả chi phí và biên tối ưu Pareto

| Phương pháp | SLM / LLM (TB) | Tỷ lệ SLM | Chi phí / đợt | USD / 100 LOC | Thời gian / đợt | Biên Pareto |
|---|---:|---:|---:|---:|---:|---|
| Pynguin (`0.48`) | 0,0 / 0,0 | 0,00% | \$0,0000 | \$0,00000 | 5.768,8 s | **Tối ưu Pareto** |
| Pure-SLM (`7B`) | 1.615,7 / 0,0 | 100,00% | \$0,0000 | \$0,00000 | 44.326,2 s | *Bị trội* |
| CoverUp (`v0.6.3`) | 0,0 / 1.965,0 | 0,00% | \$0,9758 | \$0,00745 | 10.437,0 s | **Tối ưu Pareto** |
| **PyMutRoute (`full`)** | **1.732,3 / 887,7** | **66,12%** | **\$1,3112** | **\$0,01002** | **75.868,2 s** | **Tối ưu Pareto** |
| Pure-LLM | 405,0 / 883,7 | 31,43% | \$1,7488 | \$0,01336 | 43.031,3 s | *Bị trội* |

- **Giảm 25,02% chi phí** trên 20 dự án (Wilcoxon $p_{\text{adj}} < 0{,}001$; **33,2%** theo 7 họ độc lập; rẻ hơn trên **20/20** dự án) mà vẫn nâng $\text{MS}_{\text{all}}$ (71,06% so với 68,82%).
- `full` **nằm trên biên Pareto và loại bỏ hoàn toàn `Pure-LLM` (*dominated*)**.
- Qua 1.056 biểu tượng, `full` kích hoạt 1.993 leo thang: `fail_rounds` (47,72%), `stubborn_mutant` (40,74%) và `cross_file_complexity` (11,54%).

<!-- Speaker notes (~1.5m): Đây là bằng chứng cốt lõi cho RQ2: vừa giảm 25–33% chi phí API so với Pure-LLM nhờ đẩy 66,12% lượt gọi về SLM 7B, vừa đạt MS tốt hơn và nằm trên biên Pareto. -->

---

## 9. RQ3 và RQ4 — Độ tin cậy bộ lọc C2 và phân tích lỗi

- **Thẩm định 180 đột biến sống sót của C2 v1 (hai người chấm độc lập):**
  - Độ đồng thuận: **Cohen's $\kappa = 0{,}2462$** (*fair*, $n=180$) và **$\kappa = 0{,}4773$** (*moderate*, đồng thuận 94,94%) trên 158 cặp dứt khoát.
  - Hiệu năng (Rater-1): **Accuracy = 91,11%**, **Recall = 77,78%**, **F1 = 46,67%**, **Precision = 33,33%** (`7 TP, 14 FP, 157 TN, 2 FN`).
  - **Rủi ro FP rất nhỏ:** qua 300 lượt chạy, C2 chỉ lọc **188 / 25.604 đột biến (0,73%)**, chặn biên ảnh hưởng dưới 0,8%; **50% FP (7/14)** rơi vào chuỗi thông báo ngoại lệ `raise ...Error(...)` — đã xử lý dứt điểm ở C2 v2.
- **Ablation và độ nhạy trực tiếp (P4.4 trên 6 dự án / 84 biểu tượng):**
  - Bỏ C1 làm tăng chi phí **+24,6%** và thời gian **+83,1%** (`keras_preprocessing` tụt −10,0 đpt line); bỏ C2 Tầng 1 chậm **+68,6%**; bỏ C2 Tầng 2 sụt **−86,4%** đột biến lọc (22 → 3); mặc định `(2, 1, 5)` chạy nhanh nhất (3.090,7 s).
- **Tóm tắt RQ4 (1.056 biểu tượng và 300 lượt):**
  - `slm_only` vượt qua `123/1.056 (11,65%)`, `full` vượt qua **`1.010/1.056 (95,64%)`**, `llm_only` đạt `1.037/1.056 (98,20%)`.
  - Lỗi còn lại tập trung ở: đường dẫn tương đối `doudizhu`, descriptor/metaclass (`structly`, `stock*`), trục trặc trampoline `mutmut` (4/60 ở `full` so với 9/60 ở `llm_only`), và venv Python 3.8 ở BugsInPy.

<!-- Speaker notes (~1.5m): Hai điểm cần trình bày trung thực với Hội đồng là Precision C2 v1 ở mức 33,33% (nhưng thực tế chỉ chạm 0,73% tổng đột biến) và 50% FP đã định vị chính xác vào câu lệnh raise. -->

---

## 10. Mở rộng P4.8 — Bộ định tuyến dự đoán XGBoost (1.056 biểu tượng)

Giải quyết nút thắt **47,72%** leo thang từ thất bại sớm và thời gian chạy 75.868 s của `full` ở v1.0:

- Cài đặt `PredictiveRouterPolicy` trích xuất **14 đặc trưng AST tĩnh** từ C1 để dự đoán ngay ở Vòng 0 xem biểu tượng có cần Tầng 2 hay không.
- Kiểm chứng chéo **Leave-One-Project-Family-Out (7 họ, $n=1.056$)**:
  - **Accuracy = 95,36%**, **PR-AUC = 0,9798**, **F1 = 0,9762**, **ROC-AUC = 0,6817** (so với ngưỡng tĩnh $T \ge 5$ chỉ đúng **13,45%**), nhận diện sớm **1.975 lượt SLM thừa ở Vòng 0**.
- **Kiểm chứng trực tiếp (6 dự án / 84 biểu tượng, Seed 42):**
  - Cắt **76,2%** lượt gọi SLM (522 → 124), **giảm 20,6% thời gian thực thi** (13.595,1s → 10.799,4s), bảo toàn **100% pass rate** và tăng MS trên 3/4 dự án sạch `mutmut` (chi phí LLM **\$0,4168** so với **\$0,2843**).

<!-- Speaker notes (~1m): Định tuyến dự đoán P4.8 là cầu nối giải quyết điểm yếu về thời gian chạy wall-clock của hệ thống và được nâng cấp thành Tri-Zone LOFO hiệu chỉnh Platt ở v2.0. -->

---

## 11. Mở rộng P4.9 — Kiểm toán mùi kiểm thử AST (300 bộ kiểm thử)

- Quét tự động **7 loại mùi kiểm thử AST** (*Magic Number*, *Assertion Roulette*, *Eager Test*, *Duplicate Assert*, *Conditional Logic*, *Sensitive Equality*, *Mystery Guest*) trên toàn bộ **300 bộ kiểm thử P4.1** (60 bộ mỗi phương pháp):

| Phương pháp | Số hàm test | Tổng Smell | **Smell / Test** | Mystery Guest |
|---|---:|---:|---:|---:|
| Pynguin | 1.528 | 2.362 | 1,5458 | 0 |
| CoverUp | 3.137 | 4.615 | 1,4712 | 0 |
| Pure-LLM | 9.909 | 9.922 | 1,0013 | 0 |
| **PyMutRoute (`full`)** | **6.750** | **6.920** | **1,0252** | **0** |

- `PyMutRoute (full)` **ít mùi hơn 30,3% so với CoverUp** và **33,7% so với Pynguin**.
- **Tái cấu trúc trực tiếp bằng SLM 7B và `RegressionGate` (6 dự án, chi phí API \$0,0000):** chấp nhận **9/31 tệp (29,0%)**, giảm thêm **−7,89%** mùi (621 → 572; `blackjack −32,08%`), **bảo toàn 100% pass rate, độ phủ và MS** (`blackjack` tăng 90,76% → 91,30%).

<!-- Speaker notes (~1m): Ngoài hiệu lực phát hiện lỗi, mã kiểm thử do PyMutRoute sinh ra sạch mùi hơn CoverUp 30,3% và sẵn sàng lớp hậu xử lý có chốt chặn hồi quy RegressionGate. -->

---

## 12. PyMutRoute v2.0 — Kiến trúc tối ưu thời gian thực thi

Mục tiêu v2.0: khắc phục hạn chế lớn nhất của v1.0 là **thời gian thực thi (63,22 phút/dự án)** mà không đánh đổi hiệu quả chi phí hay độ tin cậy:

- **Song song hóa có giới hạn:** xử lý đồng thời `W = 6` biểu tượng (khớp `OLLAMA_NUM_PARALLEL = 6` trên Colab L4) kèm bộ nhớ đệm chia sẻ (`CachedEquivalenceFilter`).
- **Batch mutant killing:** gom `B = 3` đột biến sống sót vào một lượt sửa kiểm thử, giảm số lần tái chạy `mutmut`.
- **Dừng sớm thích ứng (*early stop*):** dừng Pha A/B khi độ phủ hoặc điểm đột biến bão hòa, cắt các lượt LLM trung gian không sinh công.
- **C2 v2 — Hard Non-Equivalent Veto Guards:** chặn cứng 4 mẫu không bao giờ tương đương (`None`/hằng số, `raise` quan sát được, khóa/chuỗi hằng, tham số mặc định) cùng Luật 6 Bytecode TCE trước khi gọi SLM (`conf >= 0,85`, *counterexample-first*).
- **Tri-Zone tùy chọn:** XGBoost hiệu chỉnh Platt, huấn luyện LOFO lồng nhau không rò rỉ dữ liệu, ngưỡng $(\tau_{\text{low}}, \tau_{\text{high}}) = (0{,}85;\ 0{,}92)$.

<!-- Speaker notes (~45s): Bản v2.0 giữ nguyên nền tảng ba đóng góp C1–C3 và tối ưu hóa động cơ thực thi; mọi tham số được khóa trong cấu hình v2_full.yaml và chạy sạch 150 lượt trên Colab L4. -->

---

## 13. Kết quả v2.0 — Benchmark chính (120/120 lượt sạch, Colab L4)

| Phương pháp ($n=60$) | $\text{MS}_{\text{all}}$ (%) | $\text{MS}_{\text{cov}}$ (%) | Chi phí 60 lượt | MS/1¢ | Thời gian (phút/dự án) |
|---|---:|---:|---:|---:|---:|
| `v1_full` (v1.0) | 71,06 | 79,80 | \$3,9335 | 10,84 | 63,22 |
| `v1_llm_only` (v1.0) | 68,82 | 73,81 | \$5,2463 | 7,87 | 35,86 |
| `v2_pure_llm` | **79,85** | **86,70** | \$3,4963 | 13,70 | **5,24** |
| **`v2_full`** | 71,60 | 83,63 | **\$2,6260** | **16,36** | 6,11 |

- **Nhanh hơn 10,35×** so với `v1_full` (63,22 → 6,11 phút/dự án, **−90,34%**, $p_{\text{adj}} = 7{,}64 \times 10^{-6}$, $\hat{A}_{12} = 0{,}000$ *large*), chi phí **−33,24%**, $\text{MS}_{\text{all}}$ ổn định (+0,55 đpt, không có ý nghĩa thống kê).
- **Rẻ hơn `v2_pure_llm` 24,89%** ($p_{\text{adj}} = 9{,}54 \times 10^{-5}$) và **dẫn đầu hiệu suất chi phí 16,36 MS/1¢**; đánh đổi: chậm hơn 52,0 s/dự án và $\text{MS}_{\text{all}}$ thấp hơn 8,25 đpt (không có ý nghĩa ở $n=20$, có ý nghĩa ở $n=60$).
- Phân rã CPU: 1.570,5 s CPU → 366,4 s thực (**4,29×** song song hiệu dụng); `phase_a_slm` chiếm 36,73%.
- **Độ nhạy đối xứng 19 dự án ($n=57$, ngoài `doudizhu` lỗi `./jsondata/`):** `v2_full` đạt 74,32% $\text{MS}_{\text{all}}$ (90,34% Line / 83,44% Branch / \$2,4823 / 17,07 MS/1¢) so với `v2_pure_llm` 84,05% (95,41% / 90,27% / \$3,2518 / 14,73 MS/1¢, tiết kiệm **−23,66% chi phí**).

<!-- Speaker notes (~1m): Trình bày trung thực: v2_full không vượt v2_pure_llm về MS tuyệt đối, nhưng là điểm cân bằng chi phí–chất lượng cao nhất toàn bảng (16,36 MS/1¢) và xóa bỏ hoàn toàn rào cản thời gian của v1.0. -->

---

## 14. Ablation Gói 2 cùng phần cứng L4 và Tri-Zone LOFO (30/30 lượt sạch)

| Biến thể (6 dự án lõi, `seed=42`) | Thời gian (phút) | $\Delta$ thời gian | $\text{MS}_{\text{all}}$ (%) | Chi phí |
|---|---:|---:|---:|---:|
| **`v2_full`** | 31,31 | 0,0% | 76,43 | **\$0,1780** |
| `no_parallel` (`W=1`, tắt cache) | 100,06 | **+219,6%** | 75,39 | \$0,1899 |
| `no_batch` (`B=1`) | 40,74 | **+30,1%** | 77,25 | \$0,2066 |
| `no_early_stop` | 39,60 | **+26,5%** | 79,79 | \$0,2432 |
| `no_persistent` | 29,23 | −6,7% (trung tính) | 77,97 | \$0,1899 |
| `v2_predictive_trizone` | 30,77 | −1,7% | 72,34 (83,48 trên 5/6) | \$0,2413 |
| `pure_llm` | 29,04 | −7,2% | 84,52 | \$0,2685 |

- **Song song hóa là đòn bẩy chính (3,20×)**; gom lô `B=3` (tắt tăng +30,1% thời gian và +16,1% chi phí) và dừng sớm thích ứng (tắt tăng +26,5% thời gian và +36,6% chi phí) đều giảm đồng thời độ trễ và chi phí.
- Tri-Zone LOFO (ROC-AUC 0,7103, PR-AUC 0,9620) cắt **−57,9%** lượt SLM (235 → 99) và **−78,8%** `phase_a_slm_s`, rẻ hơn `pure_llm` 10,1% và đạt 83,48% $\text{MS}_{\text{all}}$ trên 5/6 dự án ngoài `slugify`.

<!-- Speaker notes (~1m): Gói 2 chạy toàn bộ trên cùng một máy Colab L4 nên loại bỏ được nhiễu phần cứng T4→L4; đây là bằng chứng nhân quả trực tiếp cho từng thành phần tối ưu. -->

---

## 15. Kiểm toán C2 v2 — Phản chứng (180 vàng), Thực tế (60 lượt) và Chấm mù (164 mẫu)

| Cấu hình C2 | TP / FP / TN / FN | Precision | Recall / Spec | Accuracy |
|---|---:|---:|---:|---:|
| C2 v1 (180 vàng, Rater-1) | 7 / 14 / 157 / 2 | 33,33% | R = 77,78% | 91,11% |
| C2 v2 Hard Veto (theo dòng) | 7 / 5 / 166 / 2 | **58,33%** | R = 77,78% | 96,11% |
| C2 v2 + `raise` nhiều dòng (AST) | 7 / 4 / 167 / 2 | **63,64%** | R = 77,78% | **96,67%** |
| **C2 v2 Live Human (Rater-1 mù, 135 d.k.)** | **0 / 0 / 113 / 22** | **N/A** (0 pos) | **Spec = 100,00%** | **83,70%** |

- Hard Veto kích hoạt 86/180 mẫu vàng, **không chặn nhầm 0/9 (vàng) và 0/22 (thực tế)** → không phát sinh FN mới.
- **Thực tế `v2_full` (27.546 đột biến):** Tầng 1 lọc 7; Tầng 2 gọi 549 lần (−79,4%), 0/549 dương tính; chấm mù 164 mẫu (113 killable / 22 equiv / 29 unsure): **18/22 FN do SLM 7B ảo giác phản ví dụ** (4/22 suy luận cú pháp bề mặt).
- Minh bạch: kiểm toán v2.0 do **một người chấm duy nhất** thực hiện nên không tính mới $\kappa$; Precision thực tế là `N/A` do không có dự đoán dương tính.

<!-- Speaker notes (~45s): Đã chấm mù trọn bộ 164 mẫu thực tế bằng 1 người chấm; phát hiện cốt lõi là 18/22 FN bắt nguồn từ phản ví dụ ảo giác của SLM 7B — chỉ thẳng hướng kiểm chứng phản ví dụ thực thi. -->

---

## 16. Kết luận, hạn chế và hướng phát triển

- **Đóng góp đã hoàn thiện và kiểm chứng:**
  - Kiến trúc cộng hưởng **C1–C2–C3** và sản phẩm **PyMutRoute v0.2.0** (38 tệp nguồn, **278 test ngoại tuyến [1 deselected]**, CLI/Action/Dashboard, gói tái lập SHA-256 58/58).
  - Chiến dịch v1.0 (**300 lượt MultiFileTest**): **#1 về Mutation Score (71,06% / 73,68% trên 7 họ)**, **giảm 25,02% chi phí** so với Pure-LLM ($p_{\text{adj}} < 0{,}001$), **gấp 7,5 lần CoverUp trên BugsInPy (57,7% so với 7,7%)**.
  - Hoàn tất chạy trực tiếp **P4.4** (ablation + 6 điểm trục), **P4.8** (−20,6% thời gian thực, 95,36% LOFO-CV), và **P4.9** (1,0252 smell/test; giảm thêm −7,89% ở chi phí API \$0 với 0 hồi quy); tổng kinh phí v1.0 **\$14,9636 / \$50,00**.
  - **v2.0 (150 lượt sạch Colab L4):** nhanh hơn **10,35×** (63,22 → 6,11 phút/dự án), rẻ hơn `v2_pure_llm` **24,89%**, dẫn đầu **16,36 MS/1¢**; C2 v2: Precision phản chứng **33,33% → 58,33% / 63,64%**, chấm mù thực tế 164 mẫu đạt **100,00% Specificity và 83,70% NPV/Accuracy**.
- **Hạn chế còn tồn tại:** $\text{MS}_{\text{all}}$ của `v2_full` thấp hơn `v2_pure_llm` 8,25 đpt; Tri-Zone còn dao động theo dự án (`slugify`); kiểm toán C2 v2 dùng một người chấm (không có $\kappa$ mới) và FN 16,30% chủ yếu do 18/22 phản ví dụ ảo giác.
- **Hướng phát triển tiếp theo:**
  - *Executable counterexample verification* cho C2 Tầng 2 và chèn chữ ký hàm đích liên tệp; khoanh vùng `mutmut` theo hàm mục tiêu cho tệp đơn khối; hiệu chỉnh ngưỡng Tri-Zone theo từng họ dự án.

<!-- Speaker notes (~1m): Trân trọng cảm ơn quý Thầy, Cô trong Hội đồng đã lắng nghe. Tôi xin phép tiếp nhận các câu hỏi và góp ý của Hội đồng. -->

---

## [Dự phòng Q&A 1] Vì sao Wilcoxon `Full vs. CoverUp` về $\text{MS}_{\text{all}}$ có `p = 0,154`?

- Độ lệch chuẩn liên dự án của CoverUp rất lớn (`std = 31,74%`, mất 11/60 lượt `MS=0%` do trampoline `mutmut` hoặc lỗi `tree`; `full` chỉ mất 6/60).
- Tuy $p = 0{,}1536$ trên $n=20$ (và $p = 0{,}2188$ trên $n=7$ do kích thước mẫu nhỏ), xu hướng thực tiễn rất nhất quán:
  - `Full` vượt **+13,45 đpt** trên 20 dự án ($\hat{A}_{12}=0{,}615$ *small*), mở rộng thành **+20,98 đpt** trên 7 họ độc lập ($\hat{A}_{12}=0{,}755$ **large**), và dẫn đầu 11/20 dự án.
  - Quan trọng nhất, trên bài toán phát hiện lỗi thực tế **BugsInPy (26 lỗi)**, khoảng cách vọt lên **57,7% so với 7,7% (+50,0 đpt)**.

<!-- Speaker notes: Nếu Hội đồng hỏi về p=0,154 giữa Full và CoverUp, dẫn ngay cỡ ảnh hưởng A12=0,755 ở 7 họ và khoảng cách +50 đpt trên BugsInPy. -->

---

## [Dự phòng Q&A 2] Precision của C2 v1 là 33,33% — có làm giảm Mutation Score?

- **Không đáng kể về mặt định lượng:** Trong trọn bộ 300 lượt chạy v1.0, C2 trên `full` chỉ lọc tổng cộng **188 trên 25.604 đột biến đã đánh giá = 0,73% (<0,8%)**.
- Ngay cả khi toàn bộ 2/3 trong số 188 mẫu lọc là FP, biên tác động tối đa lên `MS_all` cũng dưới `~0,5–0,7 đpt`, trong khi Recall **77,78%** chặn kịp thời các đột biến tương đương lặp vô hạn ở C3.
- Đồng thời, phân tích lỗi đã định vị ngay **50% FP (7/14)** nằm ở chuỗi ngoại lệ `raise`, khắc phục được bằng luật AST bảo thủ ở chi phí \$0.
- **Đã khắc phục ở v2.0:** Hard Non-Equivalent Veto Guards nâng Precision phản chứng lên **58,33%** (**63,64%** với `raise` nhiều dòng), 0 FN mới (0/9 vàng, 0/22 thực tế); chấm mù 164 mẫu thực tế đạt **100,00% Specificity** (0 FP, 83,70% NPV/Accuracy; 18/22 FN do phản ví dụ ảo giác của SLM 7B).

<!-- Speaker notes: Đây là câu trả lời trực diện cho câu hỏi về Precision 33,33% của C2 v1 và cách v2.0 đã giải quyết dứt điểm. -->

---

## [Dự phòng Q&A 3] Vì sao `Full` (v1.0) chạy lâu hơn `Pure-LLM` (3.793s vs 2.152s)?

- Do chính sách *SLM-first*: mỗi biểu tượng đều chạy thử qua **SLM 7B trên GPU T4 từ xa** và vòng kiểm định `mutmut` trước khi leo thang sang API thương mại tốc độ cao.
- Đây là sự đánh đổi chủ động giữa **chi phí tiền API (−25,02% trên 20 dự án, −33,2% theo 7 họ)** và **thời gian chạy cục bộ**.
- Mô-đun **P4.8 (`PredictiveRouterPolicy`, Accuracy 95,36%)** đã được xây dựng sẵn để bỏ qua **1.975 lượt gọi SLM thừa** ngay từ Vòng 0 trong các kịch bản ưu tiên tốc độ.
- **Đã khắc phục ở v2.0:** song song hóa `W=6` + gom lô `B=3` + dừng sớm thích ứng đưa `v2_full` xuống **6,11 phút/dự án (10,35×)**; khoảng cách còn lại so với `v2_pure_llm` chỉ **52,0 s/dự án (+16,54%)**, đổi lấy **−24,89% chi phí**.

<!-- Speaker notes: Phần chênh 52 giây chủ yếu đến từ phase_a_slm (36,73% CPU); Tri-Zone LOFO đã chứng minh cắt được 78,8% thời gian pha này. -->

---

## [Dự phòng Q&A 4] Vì sao `no_persistent` trung tính, và tốc độ có phải chỉ nhờ GPU L4?

- **`no_persistent` (29,23 so với 31,31 phút; CPU-sum 1.264,9 s so với 1.260,2 s):** `mutmut 3.8` đã tự tái sử dụng môi trường giữa các lượt, nên phiên đột biến bền vững không tạo thêm lợi ích đo được — báo cáo trung thực là trung tính.
- **Kiểm soát phần cứng:** v1.0 chạy trên T4, v2.0 trên L4; vì vậy **Gói 2 chạy toàn bộ các biến thể trên cùng một máy Colab L4** — chỉ riêng việc tắt song song hóa và cache đã chậm 3,20× (31,31 → 100,06 phút), chứng minh phần lớn mức tăng tốc đến từ thiết kế phần mềm chứ không chỉ từ GPU.

<!-- Speaker notes: Nếu Hội đồng nghi ngờ yếu tố phần cứng, dẫn ngay bằng chứng Gói 2 cùng phần cứng Colab L4. -->
