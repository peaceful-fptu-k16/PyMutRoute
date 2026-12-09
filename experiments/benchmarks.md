# Benchmark, Baseline và Công cụ Thực nghiệm — PyMutRoute

> **Tài liệu của:** Task `P1.2` (`pmr-researcher`) · **Cập nhật:** 2026-11-28  
> **Mục đích:** Cung cấp nguồn tải chính thức, commit/tag khóa phiên bản, license, yêu cầu môi trường (Python/Docker), lệnh cài đặt/chạy chuẩn bị cho `P1.3`–`P1.7`, và đề xuất 3 dự án pilot cho `P1.4`–`P1.6`.  
> **Quy ước:** Mọi URL, commit hash, tag, license và phiên bản trong tài liệu này đều được kiểm chứng trực tiếp từ GitHub API, PyPI API, HuggingFace và arXiv vào ngày 2026-11-28. Các mục chưa kiểm chứng trực tiếp được đánh dấu `[CẦN KIỂM CHỨNG]`.

---

## 1. Bảng tổng hợp 6 nhóm benchmark, baseline & công cụ

| # | Tên | URL chính thức | Commit / Tag chọn | License | Kích thước (Python) | Python / Docker | Cách cài / chạy nhanh | Rủi ro chính |
|---|---|---|---|---|---|---|---|---|
| 1 | **ProjectTest / MultiFileTest** (Python subset) | [YiboWANG214/ProjectTest](https://github.com/YiboWANG214/ProjectTest) · [HF Dataset](https://huggingface.co/datasets/yibowang214/ProjectTest) | `a893144b017c` (`main`, 2025-05-07) | MIT | 20 dự án Python (TB 6.10 tệp, 654.60 LOC/dự án) | Python 3.11/3.12 (không bắt buộc Docker riêng) | `git clone` + `pip install numpy scipy pytest coverage text_unidecode rlcard rapidfuzz` | Một số dự án trích từ `rlcard` (`blackjack`, `uno`, `mahjong`…) hoặc `keras_preprocessing` có thể cần chỉnh `PYTHONPATH` hoặc dependency cũ; không có `requirements.txt` chuẩn hóa cho từng dự án. |
| 2 | **CoverUp** (Tool + Benchmark `coverup-eval`) | Tool: [plasma-umass/coverup](https://github.com/plasma-umass/coverup) · Eval: [plasma-umass/coverup-eval](https://github.com/plasma-umass/coverup-eval) | Tool: `v0.6.3` (`d9ca25b92826`) · Eval: `f3173196b901` (`main`, 2025-04-15) | Apache-2.0 (CoverUp; submodule CM/PY/MT theo license riêng) | Tool PyPI; Eval gồm CM suite, PY suite (trong `codamosa`) và MT suite (163 module trong `MuTAP-benchmarks`) | Tool: Python ≥ 3.10 · Eval CM/PY: Linux + Docker (`coverup-runner.tar.bz2`); MT: Python 3.9 | `pip install coverup==0.6.3` · `coverup --package src/pkg --tests tests` | Chi phí API LLM cao khi chạy full (cần khóa ngân sách); `coverup-eval` chứa submodule git (`--recurse-submodules`) và Docker image cũ của CodaMosa; SlipCover yêu cầu hệ điều hành Linux/macOS. |
| 3 | **BugsInPy** | [soarsmu/BugsInPy](https://github.com/soarsmu/BugsInPy) | `11c5f1eea954` (`master`, 2025-10-09) | Không khai báo file LICENSE trên repo (`[CẦN KIỂM CHỨNG]` điều khoản sử dụng lại từng dự án gốc) | 17 dự án thực tế, 501 thư mục bug (`projects/*/bugs/*`) | Docker chính thức: `python:3.12-slim-trixie` + `uv` (từng bug cũ có thể cần Python 3.7–3.10) | `docker build -t bugsinpy .` · `bugsinpy-checkout -p <proj> -v 0 -i <id> -w <dir>` · `bugsinpy-compile && bugsinpy-test` | Nhiều bug cũ (2018–2020) bị hỏng dependency khi cài mới (PyPI yanked/build lỗi C-extension trên Python 3.12); cần lọc chọn kỹ 20–30 bug tái lập sạch ở P1.7. |
| 4 | **SWT-bench** | [logic-star-ai/swt-bench](https://github.com/logic-star-ai/swt-bench) · [HF SWE-bench_Lite](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite) | Tag `1.3.0` (2025-09-13) hoặc `be12d4c8e7a5` (`master`, 2026-11-04) | MIT | Lite: 276 · Verified: 433 · Full: 2,294 instance (Python) | Python ≥ 3.9 + Docker (`x86_64`, khuyến nghị ≥ 120 GB disk, 16 GB RAM, 8 CPU) | `git clone` + `pip install -e .` · `python -m src.main --dataset_name princeton-nlp/SWE-bench_Lite --filter_swt --predictions_path gold` | Yêu cầu ổ đĩa Docker rất lớn (~120 GB cho nhiều image per-repo); `arm64` chỉ mang tính thử nghiệm; mỗi instance là repo rất lớn (Django, SymPy, scikit-learn…) nên chỉ chạy subset 20–30 bug ở P1.7/P4.2. |
| 5 | **Pynguin** (Baseline SBST) | [se2p/pynguin](https://github.com/se2p/pynguin) · [PyPI](https://pypi.org/project/pynguin/) · [Zenodo DOI](https://doi.org/10.5281/zenodo.3989840) | Release `0.48.0` (PyPI, 2026-10-15) · HEAD `27382f912e54` | MIT | Công cụ baseline (tạo test SBST/DynaMOSA cho module Python) | Python `>=3.10, <3.16` (tương thích tốt Python 3.11 & 3.12) | `pip install pynguin==0.48.0` · `PYNGUIN_DANGER_AWARE=1 pynguin --project-path ... --output-path ... --module-name ...` | Bắt buộc đặt biến môi trường `PYNGUIN_DANGER_AWARE=1` và chạy trong Docker sandbox vì Pynguin thực thi mã ngẫu nhiên (có thể ghi/xóa file); hoạt động yếu trên mã thiếu type hint hoặc có side-effect/I/O. |
| 6 | **mutmut & pytest-cov** (Hạ tầng đo lường) | [boxed/mutmut](https://github.com/boxed/mutmut) · [pytest-dev/pytest-cov](https://github.com/pytest-dev/pytest-cov) | `mutmut==3.8.1` (`398450058367`) · `pytest-cov==7.1.0` (`a8cb12601707`) | `mutmut`: BSD-3-Clause · `pytest-cov`: MIT | Công cụ đo coverage & mutation score | Python ≥ 3.10 (`mutmut`), ≥ 3.9 (`pytest-cov`); tương thích tốt 3.11/3.12; `mutmut` yêu cầu OS hỗ trợ `fork` (Linux) | `pip install mutmut==3.8.1 pytest-cov==7.1.0` · `pytest --cov=<pkg> --cov-branch` · `mutmut run` | `mutmut 3.x` chỉ đột biến mã **bên trong hàm** (bỏ qua mã cấp module) và cần `fork` (Linux); bật `mutate_only_covered_lines = true` để chạy coverage-masked mutation; cần `libcst` wheel (x86_64 Linux có sẵn wheel, kiến trúc lạ cần Rust toolchain). |

---

## 2. Chi tiết từng benchmark, baseline và công cụ

### 2.1. ProjectTest / MultiFileTest (Python subset)
- **Bài báo gốc:** Yibo Wang et al., *MultiFileTest (ProjectTest): A Multi-File-Level LLM Unit Test Generation Benchmark and Impact of Error Fixing Mechanisms*, [arXiv:2502.06556](https://arxiv.org/abs/2502.06556).
- **Nguồn chính thức:**
  - GitHub: `https://github.com/YiboWANG214/ProjectTest`
  - HuggingFace Dataset: `https://huggingface.co/datasets/yibowang214/ProjectTest`
- **Commit khóa khuyến nghị cho `benchmarks.lock`:** `a893144b017c` (nhánh `main`, ngày 2025-05-07).
- **License:** MIT (`LICENSE` trong repo).
- **Kích thước tập Python (`dataset/Python/`):** Đúng **20 dự án** (trung bình 6.10 tệp/dự án, 654.60 LOC/dự án):
  `blackjack`, `bridge`, `doudizhu`, `fuzzywuzzy`, `gin_rummy`, `keras_preprocessing`, `leducholdem`, `limitholdem`, `mahjong`, `nolimitholdem`, `slugify`, `stock`, `stock2`, `stock3`, `stock4`, `structly`, `svm`, `thefuzz`, `tree`, `uno`.
- **Yêu cầu môi trường & cài đặt (cho P1.3):**
  ```bash
  git clone https://github.com/YiboWANG214/ProjectTest.git third_party/ProjectTest
  git -C third_party/ProjectTest checkout a893144b017c
  pip install numpy scipy pytest coverage text_unidecode rlcard rapidfuzz
  ```
- **Cách chạy test:** Đặt `PYTHONPATH` trỏ vào từng thư mục dự án trong `dataset/Python/<project>` rồi chạy `pytest --cov=<project> --cov-branch`.
- **Rủi ro kỹ thuật:**
  - Nhiều dự án (`blackjack`, `bridge`, `doudizhu`, `gin_rummy`, `leducholdem`, `limitholdem`, `mahjong`, `nolimitholdem`, `uno`) là các game con tách từ `rlcard`; một số import chéo có thể yêu cầu package `rlcard` cài sẵn hoặc sửa relative import.
  - **Cảnh báo thiên lệch trùng lặp (Homogeneity Bias — quan trọng cho RQ1/Threats to Validity):** Trong 20 dự án Python có **9/20** tách từ `rlcard`, **4/20** là biến thể `stock*`, và `thefuzz` thực chất là bản đổi tên của `fuzzywuzzy`. Khi chạy kiểm định Wilcoxon ở P4, cần báo cáo cả **toàn tập 20 dự án** lẫn **gom nhóm theo họ dự án (project-family aggregated)**, kết hợp với **CoverUp Benchmark** đa dạng hơn để đảm bảo *External/Conclusion Validity*.
  - `keras_preprocessing` có thể phụ thuộc `numpy`/`scipy`/`Pillow` phiên bản tương thích. Ở P1.3 cần chạy smoke test cho từng dự án trong 20 dự án và ghi lại vào `experiments/benchmarks.lock` những dự án chạy sạch hoặc lý do loại/vá import.
  - Thư mục `structly` có chứa tệp rác `.DS_Store` và cấu trúc lồng `structly/structly` + `stock.py` ngoài cùng — cần kiểm tra cấu trúc package khi chạy `mutmut` và `pynguin`.

---

### 2.2. CoverUp Benchmark và Công cụ CoverUp (Baseline LLM + Coverage)
- **Bài báo gốc:** Juan Altmayer Pizzorno & Emery D. Berger, *CoverUp: Effective High Coverage Test Generation for Python*, Proc. ACM Softw. Eng. 2 (FSE 2025), Article FSE128, DOI: `10.1145/3729398`, [arXiv:2403.16218](https://arxiv.org/abs/2403.16218).
- **Nguồn chính thức:**
  - Công cụ CoverUp: `https://github.com/plasma-umass/coverup` · PyPI: `https://pypi.org/project/coverup/`
  - Bộ benchmark & replication package: `https://github.com/plasma-umass/coverup-eval`
- **Commit / Tag khóa khuyến nghị:**
  - Công cụ: tag `v0.6.3` (PyPI `coverup==0.6.3`, 2025-07-31) hoặc `main` `d9ca25b92826` (2026-04-05).
  - Benchmark `coverup-eval`: `f3173196b901` (`main`, 2025-04-15).
- **License:** Apache-2.0 cho CoverUp và phần chỉnh sửa của tác giả; các submodule bên trong `coverup-eval` (`codamosa`, `MuTAP`) giữ nguyên license gốc của từng dự án.
- **Kích thước benchmark trong `coverup-eval`:**
  - **CM suite** & **PY suite:** nằm trong submodule `codamosa` (kế thừa từ CodaMosa/Pynguin, chạy bằng Docker image `docker/coverup-runner.tar.bz2`). Số module chính xác cần giải nén submodule ở P1.3 để ghi vào `benchmarks.lock` (`[CẦN KIỂM CHỨNG]` số module cụ thể sau khi clone `--recurse-submodules`).
  - **MT suite (`MuTAP-benchmarks/`):** 163 module (`f001`–`f163`), tách từ MuTAP và tổ chức lại dạng module Python.
- **Yêu cầu môi trường & cài đặt (cho P1.3 / P1.6):**
  - Công cụ CoverUp yêu cầu `Python >= 3.10`, sử dụng `slipcover>=1.0.13`, `litellm>=1.33.1`, `pytest-cleanslate`, `pytest-isolate`, `pytest-repeat`. Hỗ trợ OpenAI, Anthropic, AWS Bedrock và endpoint tương thích qua LiteLLM.
  ```bash
  # Cài công cụ CoverUp (dùng làm baseline trên ProjectTest và CoverUp subset)
  pip install coverup==0.6.3

  # Tải bộ benchmark coverup-eval (chú ý --recurse-submodules)
  git clone --recurse-submodules https://github.com/plasma-umass/coverup-eval.git third_party/coverup-eval
  git -C third_party/coverup-eval checkout f3173196b901
  ```
- **Cách chạy baseline CoverUp:**
  ```bash
  export OPENAI_API_KEY="<key>"
  coverup --package <path_to_pkg> --tests <path_to_tests> --model <model_name>
  ```
- **Rủi ro kỹ thuật:**
  - CoverUp gọi LLM lặp nhiều lượt để tăng coverage (ví dụ trong README: chạy trên Flask tốn ~$4.19 cho 92 segment với GPT-4o). Phải thử nghiệm pilot ở P1.6 (ngân sách ≤ $3) và ước tính chi phí full run vào `docs/budget.md` trước P4.
  - Submodule `coverup-eval` chứa `docker/coverup-runner.tar.bz2` khá nặng và MT suite yêu cầu Python 3.9 nếu chạy nguyên bản; với PyMutRoute chỉ cần trích **CoverUp benchmark subset** (các module sạch, tương thích Python 3.11/3.12) để đánh giá RQ1.

---

### 2.3. BugsInPy (Tập bug thực tế — nguồn 1 cho P1.7)
- **Nguồn chính thức:** `https://github.com/soarsmu/BugsInPy`
- **Commit khóa khuyến nghị:** `11c5f1eea954` (`master`, 2025-10-09; repo không có Git tag/release).
- **License:** Không có tệp `LICENSE` khai báo ở root repo (`[CẦN KIỂM CHỨNG]` — mỗi trong 17 dự án nguồn như `black`, `fastapi`, `httpie`, `tqdm`, `tornado`… có license mã nguồn mở riêng).
- **Kích thước:** **17 dự án Python** (`PySnooper`, `ansible`, `black`, `cookiecutter`, `fastapi`, `httpie`, `keras`, `luigi`, `matplotlib`, `pandas`, `sanic`, `scrapy`, `spacy`, `thefuck`, `tornado`, `tqdm`, `youtube-dl`) với **501 thư mục bug** (`projects/<proj>/bugs/<id>`).
- **Yêu cầu môi trường & cài đặt (cho P1.3 / P1.7):**
  - Repo có sẵn `Dockerfile` chính thức dựa trên `python:3.12-slim-trixie` và công cụ `uv`.
  ```bash
  git clone https://github.com/soarsmu/BugsInPy.git third_party/BugsInPy
  git -C third_party/BugsInPy checkout 11c5f1eea954
  cd third_party/BugsInPy
  docker build -t bugsinpy .
  ```
- **Cách checkout & chạy test 1 bug:**
  ```bash
  # -v 0: phiên bản buggy; -v 1: phiên bản fixed
  bugsinpy-checkout -p tqdm -v 0 -i 1 -w /home/workspace
  cd /home/workspace/tqdm
  bugsinpy-compile
  bugsinpy-test
  ```
- **Rủi ro kỹ thuật:**
  - BugsInPy chứa nhiều commit từ 2018–2020; các dự án lớn có C-extension (`pandas`, `matplotlib`, `spacy`, `keras`) thường lỗi build trên Python 3.12 hoặc thiếu wheel cũ.
  - **Khuyến nghị chọn bug ở P1.7:** ưu tiên các dự án thuần Python, nhẹ và ít phụ thuộc C-extension trong BugsInPy như `PySnooper`, `tqdm`, `httpie`, `cookiecutter`, `thefuck`, `black`, `fastapi`, `youtube-dl`. Chỉ giữ bug nào đạt tiêu chí tái lập: test gốc **FAIL** trên `-v 0` (buggy) và **PASS** trên `-v 1` (fixed).

---

### 2.4. SWT-bench (Tập bug thực tế — nguồn 2 cho P1.7)
- **Bài báo gốc:** Niels Mündler, Mark Niklas Müller, Jingxuan He, Martin Vechev, *SWT-Bench: Testing and Validating Real-World Bug-Fixes with Code Agents*, NeurIPS 2024, [arXiv:2406.12952](https://arxiv.org/abs/2406.12952).
- **Nguồn chính thức:**
  - GitHub (harness chính thức): `https://github.com/logic-star-ai/swt-bench` (lưu ý: URL cũ `eth-sri/swt-bench` hiện trả về 404, đã chuyển sang tổ chức `logic-star-ai`).
  - HuggingFace Dataset gốc dùng với `--filter_swt`: `https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite`
  - HuggingFace Prompt datasets (BM25 27k):
    - Lite: `https://huggingface.co/datasets/nmuendler/SWT-Bench_Lite_bm25_27k_zsb/`
    - Verified: `https://huggingface.co/datasets/nmuendler/SWT-Bench_Verified_bm25_27k_zsb/`
- **Commit / Tag khóa khuyến nghị:** Tag `1.3.0` (2025-09-13) hoặc `be12d4c8e7a5` (`master`, 2026-11-04).
- **License:** MIT.
- **Kích thước:**
  - **SWT-Bench Lite:** 276 instances
  - **SWT-Bench Verified:** 433 instances
  - **SWT-Bench Full:** 2,294 instances
- **Yêu cầu môi trường & cài đặt (cho P1.3 / P1.7):**
  - Python `>= 3.9` + Docker Engine trên máy `x86_64` (khuyến nghị ≥ 120 GB ổ đĩa trống nếu chạy full, 16 GB RAM, 8 CPU).
  ```bash
  git clone https://github.com/logic-star-ai/swt-bench.git third_party/swt-bench
  git -C third_party/swt-bench checkout 1.3.0
  pip install -e third_party/swt-bench
  ```
- **Cách kiểm chứng cài đặt (gold test trên 1 instance):**
  ```bash
  python -m src.main \
      --dataset_name princeton-nlp/SWE-bench_Lite \
      --filter_swt \
      --predictions_path gold \
      --max_workers 1 \
      --instance_ids sympy__sympy-20590 \
      --run_id validate-gold
  ```
- **Rủi ro kỹ thuật:**
  - Chiếm dung lượng Docker rất lớn nếu build hàng trăm image; với PyMutRoute (chỉ cần 20–30 bug thật kết hợp BugsInPy + SWT-bench), **chỉ chạy trên danh sách `--instance_ids` đã chọn lọc** (thuộc 2–3 repo gọn, build nhanh) và dọn Docker image sau mỗi lô để tránh đầy ổ đĩa VM.
  - **Giao thức đánh giá Real Bug Detection (đã chốt):** Khác với mặc định của SWT-bench (sinh reproduction test từ mô tả GitHub issue), PyMutRoute áp dụng giao thức **regression testing** (phù hợp phát hiện của `zhao2026correlation`, ISSTA 2026): sinh bộ test trên phiên bản **fixed** của hàm/tệp bị sửa, sau đó chạy lại bộ test đó trên phiên bản **buggy**; một bug được tính là phát hiện thành công khi test **PASS trên fixed và FAIL trên buggy**. Mọi tham số đều ghi vào `docs/experiment_log.md`.

---

### 2.5. Pynguin (Baseline SBST — P1.5)
- **Bài báo / DOI:** Stephan Lukasczyk & Gordon Fraser, *Pynguin: Automated Unit Test Generation for Python*, ICSE-Companion 2022 · Zenodo: [10.5281/zenodo.3989840](https://doi.org/10.5281/zenodo.3989840).
- **Nguồn chính thức:**
  - GitHub: `https://github.com/se2p/pynguin`
  - PyPI: `https://pypi.org/project/pynguin/`
  - Docs: `https://pynguin.readthedocs.io/`
- **Phiên bản khóa khuyến nghị:** `pynguin==0.48.0` (PyPI release 2026-10-15; HEAD `27382f912e54` đang ở `0.49.0.dev`).
- **License:** MIT.
- **Yêu cầu môi trường & cài đặt:**
  - `requires-python = ">=3.10, <3.16"` (tương thích trực tiếp cả Python 3.11 và 3.12 — không còn bị khóa cứng ở Python 3.10 như các bản Pynguin 0.3x trước đây).
  ```bash
  pip install pynguin==0.48.0
  ```
- **Cách chạy trên 1 module (bắt buộc trong Docker sandbox):**
  ```bash
  PYNGUIN_DANGER_AWARE=1 pynguin \
      --project-path /workspace/project \
      --output-path /workspace/pynguin_tests \
      --module-name slugify.slugify \
      --maximum-search-time 60 \
      --seed 42
  ```
- **Rủi ro kỹ thuật:**
  - Pynguin thực thi mã ngẫu nhiên với dữ liệu sinh động; **tuyệt đối chỉ chạy trong Docker container cô lập** (không chạy trực tiếp trên host).
  - Pynguin phụ thuộc mạnh vào type annotation và cấu trúc import chuẩn (`module.submodule`); một số dự án không có type hints hoặc có lời gọi I/O/mạng có thể đạt coverage thấp hoặc timeout. Cần cố định `--seed` (3 seed cho 3 lần lặp ở P4) và `--maximum-search-time` (ví dụ 60s–120s/module) để công bằng và tái lập.

---

### 2.6. Công cụ hỗ trợ thực nghiệm: `mutmut` & `pytest-cov`
- **Nguồn chính thức:**
  - `mutmut`: `https://github.com/boxed/mutmut` · PyPI: `https://pypi.org/project/mutmut/`
  - `pytest-cov`: `https://github.com/pytest-dev/pytest-cov` · PyPI: `https://pypi.org/project/pytest-cov/`
- **Phiên bản khóa khuyến nghị:**
  - `mutmut==3.8.1` (BSD-3-Clause, `requires-python >= 3.10`, phụ thuộc `libcst>=1.9.0`, `coverage>=7.3.0`, `pytest>=6.2.5`)
  - `pytest-cov==7.1.0` (MIT, `requires-python >= 3.9`, phụ thuộc `coverage[toml]>=7.10.6`, `pytest>=7`)
  - Cả hai tương thích hoàn toàn với **Python 3.11** và **Python 3.12**.
- **Cài đặt:**
  ```bash
  pip install mutmut==3.8.1 pytest-cov==7.1.0 pytest
  ```
- **Lưu ý quan trọng khi chạy Coverage-Masked Mutation (phục vụ C2 & P1.4):**
  1. **Hỗ trợ gốc trong `mutmut 3.8.1`:** Theo mặc định, `mutmut 3.x` chỉ đột biến các **hàm** được test gọi tới (dùng cơ chế trampoline để ánh xạ test → hàm). Để bật lọc chi tiết ở mức **dòng đã phủ** (coverage-masked mutation đúng thiết kế C2), cấu hình trong `pyproject.toml` (hoặc `setup.cfg`):
     ```toml
     [tool.mutmut]
     paths_to_mutate = ["src/"]          # hoặc source_paths = ["src/"] tùy bản config
     mutate_only_covered_lines = true
     mutants_dir = ".mutmut-cache"
     ```
     Khi bật `mutate_only_covered_lines = true`, `mutmut` dùng `coverage.py` để chỉ sinh/kiểm tra mutant trên các dòng thực sự được phủ và đồng thời tôn trọng `# pragma: no cover` cũng như `# pragma: no mutate` / `# pragma: no mutate block` / `# pragma: no mutate start|end`.
  2. **Giới hạn của `mutmut 3.x`:**
     - **Chỉ đột biến mã bên trong hàm (`def` / method):** không đột biến mã ở cấp module (hằng số toàn cục, biểu thức top-level). Điều này phù hợp với mục tiêu unit test mức hàm/lớp của PyMutRoute, nhưng cần ghi rõ trong phần Threats to Validity của paper.
     - **Yêu cầu `fork` (Linux):** hoạt động tốt trong Docker Linux; không chạy trực tiếp trên Windows native (cần WSL/Docker).
     - **Hiệu năng & bộ nhớ đệm:** `mutmut` tạo thư mục `mutants/` (hoặc `mutants_dir`) chứa bản sao mã nguồn đã chèn trampoline và lưu trạng thái chạy tăng dần; khi đánh giá nhiều cấu hình/baseline trên cùng dự án trong P1.4/P4, phải xóa sạch `mutants_dir` giữa các lần chạy để tránh nhiễm trạng thái cũ.
     - **Build `libcst`:** trên `linux/amd64` (x86_64) có sẵn binary wheel; nếu chạy trên kiến trúc không có wheel sẽ cần cài Rust toolchain (`rustc`, `cargo`).
  3. **Chạy `pytest-cov` chuẩn:**
     ```bash
     pytest --cov=<package_name> --cov-branch --cov-report=json:coverage.json --cov-report=term-missing
     ```
     Xuất file `coverage.json` giúp `runner/` và `mutation/` đọc chính xác tập dòng/nhánh đã phủ và chưa phủ.

---

## 3. Khuyến nghị kiến trúc môi trường Docker cho P1.3

Để tránh xung đột dependency giữa các benchmark, khuyến nghị tách thành **3 lớp Docker image** thay vì nhồi tất cả vào 1 container:

1. **Image chính (`pymutroute-bench:py311`) — dùng cho ProjectTest, Pynguin, CoverUp, mutmut, pytest-cov và PyMutRoute:**
   - **Base image:** `python:3.11-slim-bookworm` (ưu tiên 3.11 thay vì 3.12 vì toàn bộ stack `pynguin==0.48.0`, `coverup==0.6.3`, `mutmut==3.8.1`, `pytest-cov==7.1.0` đều hỗ trợ đầy đủ 3.11, đồng thời các gói cũ trong ProjectTest như `rlcard` / `keras_preprocessing` / `scipy` có wheel ổn định hơn trên 3.11).
   - **Gói hệ thống tối thiểu:** `git`, `build-essential`, `curl`, `ca-certificates`.
   - **Cài sẵn:** `pytest`, `pytest-cov==7.1.0`, `mutmut==3.8.1`, `pynguin==0.48.0`, `coverup==0.6.3`, `numpy`, `scipy`, `text_unidecode`, `rlcard`, `rapidfuzz`, `pytest-mock`, `hypothesis`, `responses`.
   - **Cô lập:** chạy container với `--network=none` (khi chạy Pynguin/pytest/mutmut, ngoại trừ bước gọi API LLM) và giới hạn CPU/RAM (`--cpus`, `--memory`).
2. **Image BugsInPy (`bugsinpy:local`) — chỉ dùng cho P1.7 & P4.2:**
   - Build trực tiếp từ `Dockerfile` chính thức của `soarsmu/BugsInPy` (`python:3.12-slim-trixie` + `uv`), vì `uv` cho phép tạo venv theo đúng phiên bản Python cũ (3.8/3.9/3.10) mà từng bug yêu cầu.
3. **Harness SWT-bench — chỉ dùng cho P1.7 & P4.2 (nếu bổ sung bug ngoài BugsInPy):**
   - Cài `logic-star-ai/swt-bench` (tag `1.3.0`) trên host/VM có quyền gọi Docker daemon (hoặc Docker-in-Docker), chỉ build image cho đúng danh sách `--instance_ids` đã chọn.

---

## 4. Đề xuất 3 dự án pilot cho P1.4 – P1.6

Tiêu chí chọn pilot từ 20 dự án Python của **ProjectTest** (`YiboWANG214/ProjectTest/dataset/Python/`): **(i)** đa tệp có quan hệ import/gọi hàm chéo để kiểm chứng C1, **(ii)** dung lượng nhỏ–trung bình để chạy `pytest` + `mutmut` nhanh (< 5–10 phút/dự án), **(iii)** ít phụ thuộc nặng (không cần GPU/TensorFlow/Keras).

| STT | Dự án (ProjectTest) | Số tệp `.py` & Dung lượng | Cấu trúc tệp chính | Lý do chọn làm pilot | Lưu ý cài đặt ở P1.3 |
|---|---|---|---|---|---|
| 1 | **`slugify`** | 3 tệp `.py` (~7.5 KB) | `__init__.py`, `slugify.py`, `special.py` | Nhẹ nhất, chạy `pytest` + `mutmut` cực nhanh; có lời gọi liên tệp (`slugify.py` → `special.py`) và nhiều nhánh xử lý chuỗi/regex (dễ quan sát coverage & mutant sống). | Cần `text_unidecode` (đã có trong requirements của ProjectTest). |
| 2 | **`blackjack`** | 6 tệp `.py` (~13.7 KB) | `__init__.py`, `base.py`, `dealer.py`, `game.py`, `judger.py`, `player.py` | Kiến trúc OOP đa tệp điển hình (6 lớp/tệp tương tác chặt chẽ qua `game` ↔ `dealer`/`player`/`judger`), rất lý tưởng để thử nghiệm **C1 (Call-Graph Slicing)** và **C3 (độ phức tạp liên tệp)**. | Trích từ `rlcard`; cần kiểm tra ở P1.3 xem có import từ `rlcard` hay tự chạy độc lập, cài sẵn `numpy` + `rlcard`. |
| 3 | **`fuzzywuzzy`** | 6 tệp `.py` (~26.9 KB) | `StringMatcher.py`, `__init__.py`, `fuzz.py`, `process.py`, `string_processing.py`, `utils.py` | Quy mô trung bình, thuật toán so khớp chuỗi nhiều phép so sánh biên & toán tử số học → sinh số lượng mutant phong phú để đo tốc độ `mutmut` (P1.4) và kiểm thử **C2 (Equivalent Mutant Filter)**. | Kiểm tra import `difflib` / `rapidfuzz` / `python-Levenshtein` khi chạy ở P1.3. *(Phương án dự phòng siêu nhẹ: **`thefuzz`** — 3 tệp `.py`, ~5.6 KB, nếu `fuzzywuzzy` gặp vấn đề dependency).* |

---

## 5. Checklist đầu ra cho P1.3

- [ ] `experiments/scripts/fetch_benchmarks.sh`: clone đúng commit/tag đã chốt ở Mục 1 (`ProjectTest@a893144b017c`, `coverup-eval@f3173196b901`, `BugsInPy@11c5f1eea954`, `swt-bench@1.3.0`).
- [ ] `experiments/benchmarks.lock`: lưu bảng ánh xạ tên → URL → commit hash đầy đủ + trạng thái smoke test cho 20 dự án ProjectTest Python.
- [ ] `experiments/docker/Dockerfile`: build image `pymutroute-bench:py311` với `pynguin==0.48.0`, `coverup==0.6.3`, `mutmut==3.8.1`, `pytest-cov==7.1.0`.
- [ ] Xác nhận 3 dự án pilot (`slugify`, `blackjack`, `fuzzywuzzy`) chạy sạch `pytest --cov` và `mutmut run` với `mutate_only_covered_lines = true`.
