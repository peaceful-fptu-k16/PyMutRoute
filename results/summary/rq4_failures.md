# RQ4: Phân tích Lỗi, Điểm nghẽn và Độ bền Hệ thống (P4.6 — 300/300 Multi-Seed)

> **Phạm vi dữ liệu:** Báo cáo này tổng hợp trọn bộ **300 lượt chạy P4.1 (20 dự án MultiFileTest × 5 phương pháp × 3 seed `{42, 1337, 2026}` từ `results/summary/rq1.csv`, 1,056 symbol mục tiêu qua 3 seed)**, **26 lỗi thực tế BugsInPy (`rq1_bugs.csv`: 52 lượt đánh giá `full` và `coverup`)**, và **180 mutant sống sót được gán nhãn độc lập bởi 2 người chấm (`results/summary/c2_filter_prf.csv`)**.

---

## 1. Bức tranh tổng quan trên 20 dự án MultiFileTest × 3 Seed (300 lượt chạy)

| Phương pháp | Pass Rate (%) | Line Cov (%) | Branch Cov (%) | MS All (%) | MS Cov (%) | Test Pass / Total (Fail / Err / Skip) | Mutants Timeout | Eq Filtered | Tổng Calls (SLM / LLM) | Escalations | Cost / Run (3-seed Sum) |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|
| `pynguin` | 46.11 ± 25.80 | 56.34 ± 29.88 | 41.82 ± 32.21 | 8.77 ± 13.47 | 18.70 ± 20.06 | 865 / 1,528 (69 fail, 0 err, 0 skip) | 0 | 0 | 0 / 0 | 0 | \$0.0000 (\$0.0000) |
| `slm_only` | 73.33 ± 33.51 | 21.76 ± 12.92 | 9.16 ± 14.89 | 4.59 ± 3.90 | 45.71 ± 24.87 | 757 / 757 (0 fail, 0 err, 0 skip) | 0 | 15 | 4,847 / 0 | 0 | \$0.0000 (\$0.0000) |
| `coverup` | **98.02 ± 7.44** | 86.11 ± 14.80 | 78.94 ± 20.73 | 57.61 ± 31.74 | 69.27 ± 31.95 | 4,193 / 4,206 (4 fail, 8 err, 1 skip) | 41 | 0 | 0 / 5,895 | 0 | \$0.9758 (\$2.9273) |
| `llm_only` | 94.92 ± 16.29 | **91.27 ± 17.87** | **86.90 ± 17.91** | 68.82 ± 28.56 | 73.81 ± 28.46 | 16,005 / 16,052 (3 fail, 30 err, 14 skip) | 68 | 138 | 1,215 / 2,651 | 0 | \$1.7488 (\$5.2463) |
| `full` | 96.57 ± 14.89 | 89.04 ± 16.48 | 82.27 ± 19.08 | **71.06 ± 20.35** | **79.80 ± 17.70** | 7,365 / 7,382 (3 fail, 8 err, 6 skip) | 42 | **188** | 5,197 / 2,663 | 1,993 | \$1.3112 (\$3.9335) |

> Khi khử trùng lặp theo **7 họ dự án độc lập (`FAMILY_7_UNITS`)**, `full` đạt hiệu quả cao nhất cả ở **Pass Rate (`98.88 ± 2.85%`)**, **MS All (`73.68 ± 11.74%`)** và **MS Cov (`82.33 ± 7.54%`)**, vượt `llm_only` (`66.87%` MS All) và `coverup` (`52.70%` MS All, $\hat{A}_{12} = 0.7551$ *large*). Lưu ý rằng với `llm_only` và `slm_only`, các tệp sinh ra chỉ được gom giữ ở vòng eval khi symbol vượt qua kiểm tra Phase A, vì vậy thất bại cấp symbol được phân tích trực tiếp qua `checkpoint.jsonl` tại Mục 4.

---

## 2. Phân loại 6 nhóm lỗi và điểm nghẽn chính

### Nhóm 1 — Lỗi Thu thập / Import / Đường dẫn Dữ liệu (`Collection & Path Errors`)
- **Nút thắt `doudizhu` qua 3 seed:** Các tệp trong `doudizhu/utils.py` mở tệp JSON phụ trợ bằng đường dẫn tương đối nhạy với thư mục làm việc hiện hành. Kết quả: `pynguin` (`3/3` seed), `slm_only` (`3/3` seed), `llm_only` (`2/3` seed: 42, 2026) và `full` (`2/3` seed: 1337, 2026) rơi vào **0.00%** ở pha đánh giá gộp (`FileNotFoundError` khi `pytest` thu thập suite). Riêng lượt không vướng lỗi thu thập đạt kết quả tốt (`full` Seed 42: `58.09% MS_all`; `llm_only` Seed 1337: `61.15% MS_all`).
- **`pynguin` (0.48.0):** Gặp lỗi thu thập/chạy trên nhiều dự án có cấu trúc module phẳng hoặc shadow tên package (`slugify`, `tree`, `doudizhu`), chỉ thu được **865 / 1,528 test pass** qua 60 lượt (pass rate `46.11%`).
- **`slm_only` (Qwen2.5-Coder-7B):** Đạt `0%` test vượt qua Phase A trên nhiều dự án nhiều tệp như `svm`, `tree`, `doudizhu`, `stock4` (tổng 60 lượt chỉ tạo được `123` tệp hợp lệ cho `757` test).

### Nhóm 2 — Bất tương thích Trampoline `mutmut 3.8.1` & Flakiness (`MS_all = 0%` dù Coverage Cao)
Trên 60 lượt mỗi phương pháp, hiện tượng *line coverage cao (>10%) nhưng `mutmut` báo `not_checked` toàn bộ (`MS_all = 0.0%`)* xảy ra rõ rệt nhất ở hai baseline và ít nhất ở `full`:
- **`full` ổn định nhất — chỉ mất `mutmut` trên `4/60` lượt có suite hợp lệ** (`6/60` lượt `0%` gồm `2` lượt collection `doudizhu/1337, 2026` và `4` lượt `mutmut`: `gin_rummy/42`, `nolimitholdem/1337`, `bridge/2026`, `stock2/2026`). Nguyên nhân điển hình ở `stock2/2026` (`79/79` pass, `97.47%` line cov) là `test_headings_set` phụ thuộc thứ tự phần tử `set` thay đổi theo `PYTHONHASHSEED` khi `mutmut` sinh tiến trình con. Trên `54/60` lượt sạch (`MS > 0`), `full` đạt trung bình **`78.95% MS_all`** (trung vị toàn 60 lượt: **`77.09%`**).
- **`llm_only` mất `9/60` lượt do `mutmut` + `3/60` lượt do collection (`12/60` bằng `0%`)**: đáng chú ý là `fuzzywuzzy` bị mất cả `3/3` seed (`test_dedupe...` gãy dưới trampoline), `bridge` mất `2/3` seed, cộng `blackjack/2026` và `keras_preprocessing/2026`.
- **`coverup` mất `10/60` lượt do `mutmut` trampoline + `1/60` collection (`tree/1337`) (`11/60` bằng `0%`)**: phần lớn đến từ dự án module phẳng dùng bare import / `importlib` (`stock` `3/3`, `structly` `3/3`, `tree` `2/3` thêm `1` lỗi collection), không khớp khóa trampoline `<pkg>.<mod>` của `mutmut 3.8.1`.

### Nhóm 3 — Lỗi Assertion / Runtime & Timeout Đột biến (`Runtime & Timeout Failures`)
- **Độ sạch test sinh ra:** Qua toàn bộ 300 lượt, `full` đạt **7,365 / 7,382 test pass** (chỉ `3 fail, 8 error, 6 skip`), so với `coverup` (`4,193 / 4,206`: `4 fail, 8 error, 1 skip`), `llm_only` (`16,005 / 16,052`: `3 fail, 30 error, 14 skip`) và `pynguin` (`865 / 1,528`: **`69 fail`** do suy diễn oracle sai).
- **Timeout đột biến (30s/mutant):** Tổng số mutant hết giờ qua 60 lượt là **`42`** (`full`), **`41`** (`coverup`), và **`68`** (`llm_only`), chủ yếu rơi vào vòng lặp game bài (`limitholdem`, `nolimitholdem`, `gin_rummy`, `blackjack`) và chuỗi (`slugify`).
- **Trên BugsInPy:** `youtube-dl` có các tệp đơn khối 2,971–3,887 LOC vượt ngưỡng quét `mutmut` (`youtube-dl#1, #3, #5`), buộc `full` dừng ở `phase_a_only`.

### Nhóm 4 — Vòng lặp Sửa lỗi Bế tắc và Động lực Định tuyến C3 (`1,056` Symbol qua 3 Seed)
Phân tích `checkpoint.jsonl` trên **1,056 symbol duy nhất** (`352 symbol × 3 seed`) của 20 dự án:
- **`slm_only` (4,847 SLM calls, 0 escalation):** Chỉ **`123 / 1,056` symbol (11.65%)** vượt qua được kiểm tra Phase A/B bằng Qwen2.5-Coder-7B đơn lẻ (`933 / 1,056 = 88.35%` thất bại), đặc biệt ở kế thừa nhiều lớp/metaclass (`stock*`, `structly`) và state machine `rlcard`.
- **`llm_only` (1,215 SLM calls cho C2 + 2,651 LLM calls):** **`1,037 / 1,056` symbol (98.20%)** vượt qua; chỉ còn `19` lượt symbol thất bại (lặp lại ở `structly:Structure` `3/3`, `structly:typed_structure` `3/3`, `stock4:Structure` `2/3`, `slugify:slugify` `2/3`).
- **`full` (5,197 SLM + 2,663 LLM calls):** **`1,010 / 1,056` symbol (95.64%)** vượt qua. Trong đó:
  - **`76 / 1,056` symbol (7.20%)** giải quyết hoàn toàn bằng SLM (`0` escalation, chi phí \$0).
  - **`980 / 1,056` symbol** kích hoạt tổng cộng **`1,993` lần leo thang (escalation)** gồm:
    - `fail_rounds_exceeded` ($k=2$): **`951` lần (47.72%)**
    - `stubborn_mutant` ($m=1$): **`812` lần (40.74%)**
    - `cross_file_complexity` ($T \ge 5$): **`230` lần (11.54%)**
  - **`46 / 1,056` symbol (4.36%)** chưa vượt qua sau tối đa 6 vòng lặp, tập trung lặp lại ở `gin_rummy:GinRummyJudge` (`3/3`), `gin_rummy:get_all_run_melds` (`3/3`), `structly:Structure` (`3/3`), `structly:validate_attributes` (`3/3`), `structly:typed_structure` (`3/3`), `stock:Stock` (`2/3`), `stock2:{Stock, Structure}` (`2/3`), và `stock4:typed_structure` (`2/3`) — nơi xuất hiện descriptor (`__set__`/`__set_name__`), kiểu động đa tầng và tổ hợp bài phức tạp.
- **Định lượng giá trị của P4.8 (Predictive Router):** Chính vì **47.72%** leo thang đến từ failure ngay các vòng đầu (chỉ `7.20%` symbol hoàn tất bằng SLM-only khi tính cả Phase B), mô hình dự đoán XGBoost `PredictiveRouterPolicy` (P4.8, huấn luyện LOFO CV trên cả `1,056` mẫu 3 seed) đạt **ROC-AUC = 0.6817, PR-AUC = 0.9798, Accuracy = 95.36%**, giúp nhận diện trước để tránh **1,975 lượt gọi SLM thừa** ngay ở Round 0.

### Nhóm 5 — Sai số Phân loại của Bộ lọc Mutant Tương đương C2 (`c2_filter_prf.csv`)
Từ mẫu phân tầng **180 mutant** (rút từ **798 mutant duy nhất** đi qua C2 Stage 2 trên Seed 42 `full`), cả **Rater-1** (đọc đủ ngữ cảnh AST/Diff) và **Rater-2** (chấm mù độc lập chỉ từ diff dòng trong `mutants_rater2.csv`: `147 killable`, `11 equivalent`, `22 unsure`) đã hoàn tất gán nhãn toàn bộ 180 mẫu:
- **Độ đồng thuận liên người chấm (`results/summary/c2_filter_prf.csv`):** Cohen's $\kappa = \mathbf{0.2462}$ (**fair**, $n=180$ cả 3 lớp gồm 22 mẫu `unsure`; đồng thuận thô $150/180 = 83.33\%$), và trên tập $158$ mẫu dứt khoát đạt $\kappa = \mathbf{0.4773}$ (**moderate**, đồng thuận thô $150/158 = 94.94\%$).
- **Hiệu năng C2 (trên nhãn Rater-1, $n=180$, `0 unsure`):** **TP = 7, FP = 14, TN = 157, FN = 2** $\Rightarrow$ **Precision = 33.33%**, **Recall = 77.78%**, **F1 = 46.67%**, **Accuracy = 91.11%** *(trên 158 mẫu dứt khoát của Rater-2: P = 17.65%, R = 27.27%, F1 = 21.43%, Acc = 86.08%)*.
- **Phân tích 14 False Positives:** **7/14 FP (50%)** liên quan đến chuỗi thông báo ngoại lệ trong `raise ...Error(...)` (SLM 7B nhầm là không quan sát được dù `pytest.raises(..., match=...)` bắt được); **7/14 FP (50%)** là ảo giác ngữ nghĩa (`'S'` $\rightarrow$ `'s'` trong `blackjack`/`leducholdem`, `limit=5` $\rightarrow$ `6` trong `fuzzywuzzy`, `annotations.pop('return', None)` $\rightarrow$ `'RETURN'` trong `stock3`, `self.target = None` $\rightarrow$ `""` trong `mahjong`, `< 4` $\rightarrow$ `<= 4` trong `bridge.judger`).
- **Phân tích 2 False Negatives:** `nolimitholdem.game` (`randint(0, n)` vs `randint(n)`) và `limitholdem.judger` (`elif in_chips[i] > 0:` vs `>= 0`).

### Nhóm 6 — Phân tích Lỗi Thực tế trên BugsInPy (`rq1_bugs.csv`: 26 lỗi xác minh)

| Dự án (số lỗi) | `full` Phát hiện | `coverup` Phát hiện | Nguyên nhân bỏ sót chính của `full` | Nguyên nhân bỏ sót chính của `coverup` |
|---|---:|---:|---|---|
| `PySnooper` (1) | 1 / 1 | 1 / 1 | — | — |
| `black` (6) | 4 / 6 | 0 / 6 | 2 lỗi (`black#10`, `black#13`) test sinh pass cả bản fixed lẫn buggy | 4 timeout 300s + 2 `PermissionError: '/out/coverup.log'` |
| `httpie` (3) | 2 / 3 | 0 / 3 | 1 lỗi (`httpie#2`) chỉ chạy Phase A (Python 3.8), test không chạm điều kiện sai | 3 timeout 300s (container running) |
| `thefuck` (4) | 2 / 4 | 0 / 4 | 2 lỗi (`thefuck#1`, `thefuck#2`) thiếu đột biến Phase B (Python 3.8), test pass trên cả bản lỗi | 2 timeout 300s + 2 thất bại khác trong venv py3.8 |
| `tqdm` (6) | 4 / 6 | 1 / 6 | 2 lỗi (`tqdm#3`, `tqdm#7`) không chạy được Phase B (Python 3.8), assertion chưa đủ chặt | 4 timeout 300s + 1 `TypeError` (`tqdm#9`) |
| `youtube-dl` (6) | 2 / 6 | 0 / 6 | 3 monolith 2,971–3,887 LOC vượt ngưỡng quét `mutmut` + 1 (`youtube-dl#4`) không giết được biến dị | 4 timeout 300s + 2 `PermissionError: '/out/coverup.log'` |
| **Tổng cộng (26)** | **15 / 26 (57.7%)** | **2 / 26 (7.7%)** | **8 pass trên cả bản lỗi + 3 monolith LOC** | **16 timeout 300s + 4 `PermissionError` + 3 env/other + 1 `TypeError`** |

- `full` hoàn tất 26 lỗi với **74 SLM + 92 LLM calls** (`36` escalations, tổng chi phí **\$0.2451**), đạt 477 test pass trên fixed và phát hiện **15/26 (57.7%)**, vượt xa `coverup` (**2/26 = 7.7%**, \$0.1417). Phần lớn 8 lỗi `full` bỏ sót nằm ở venv Python 3.8 không chạy được `mutmut 3.8.1` (yêu cầu Python $\ge 3.10$), khẳng định vai trò quyết định của Phase B mutation-guided refinement đối với độ nhạy phát hiện lỗi thực tế.
