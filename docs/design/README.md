# Tài liệu Thiết kế Kỹ thuật Phần mềm — PyMutRoute

> **Hệ thống:** PyMutRoute — *Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến.*
> **Mục đích:** Bộ đặc tả kỹ thuật phần mềm chuẩn hội đồng bảo vệ Đề án Thạc sĩ Kỹ thuật Phần mềm (KTPM), đồng bộ 100% với mã nguồn lõi đã cài đặt tại `src/pymutroute/` (Phase 2) và sản phẩm KTPM đang đóng gói (Phase 3).

---

## 1. Mục lục tài liệu thiết kế

| Tệp tài liệu | Nội dung chính | Nguyên liệu trực tiếp cho Đề án Thạc sĩ |
|---|---|---|
| [`README.md`](./README.md) | Tổng quan bộ tài liệu thiết kế, ánh xạ sang chương đề án và danh mục quyết định kiến trúc (ADR) | Khung nối Chương 2 & Chương 4 |
| [`requirements.md`](./requirements.md) | Phân tích tác nhân (Actors), 10 Yêu cầu chức năng (`FR-01` → `FR-10`), 7 Yêu cầu phi chức năng (`NFR-01` → `NFR-07`) và đặc tả chi tiết 4 Use Case chính (`UC-01` → `UC-04`) | **Chương 2** (Mục 2.1 Phân tích yêu cầu & Mục 2.2 Đặc tả ca sử dụng) |
| [`architecture_uml.md`](./architecture_uml.md) | Kiến trúc phân lớp và 5 biểu đồ UML chuẩn Mermaid: Use Case Diagram, Package/Layered Architecture Diagram, Class Diagram (Protocol & Strategy), Sequence Diagram (Phase A & Phase B), và Deployment Diagram (CPU-only CI + SLM/LLM + Sandbox) | **Chương 2** (Mục 2.3 Thiết kế kiến trúc & Mục 2.4 Thiết kế chi tiết) và **Chương 4** (Mục 4.1 Cài đặt hệ thống & Triển khai) |

---

## 2. Ánh xạ chi tiết sang Chương 2 và Chương 4 Đề án Thạc sĩ

Để đáp ứng tiêu chí chấm điểm của Hội đồng chuyên ngành Kỹ thuật Phần mềm (tránh chỉ trình bày thuần thuật toán AI mà thiếu bài bản phân tích – thiết kế phần mềm), bộ tài liệu này được ánh xạ trực tiếp như sau:

### Chương 2 — Phân tích yêu cầu và Thiết kế hệ thống
- **Mục 2.1. Khảo sát bài toán và tác nhân hệ thống:** Lấy trực tiếp từ Mục 1 của [`requirements.md`](./requirements.md) (3 tác nhân: Lập trình viên Python, Kỹ sư CI/CD, Nhà nghiên cứu thực nghiệm).
- **Mục 2.2. Đặc tả yêu cầu chức năng và phi chức năng:** Lấy trực tiếp Bảng `FR-01`–`FR-10` và Bảng `NFR-01`–`NFR-07` trong [`requirements.md`](./requirements.md).
- **Mục 2.3. Mô hình hóa ca sử dụng (Use Case):** Ghép Sơ đồ Use Case trong [`architecture_uml.md`](./architecture_uml.md) (Mục 1) cùng 4 bảng đặc tả chi tiết `UC-01`–`UC-04` trong [`requirements.md`](./requirements.md) (Mục 4).
- **Mục 2.4. Thiết kế kiến trúc phần mềm:** Ghép Sơ đồ kiến trúc phân lớp & Package Diagram ([`architecture_uml.md`](./architecture_uml.md), Mục 2) cùng lý giải mô hình thiết kế *Interface-first* (`Protocol` + `Strategy Pattern`) và tính cộng hưởng giữa 3 đóng góp khoa học **C1 – C2 – C3**.
- **Mục 2.5. Thiết kế chi tiết lớp và luồng tương tác:** Ghép Class Diagram ([`architecture_uml.md`](./architecture_uml.md), Mục 3), Sequence Diagram Phase A/B ([`architecture_uml.md`](./architecture_uml.md), Mục 4), và thiết kế lược đồ dữ liệu bất biến (`src/pymutroute/types.py`).

### Chương 4 — Cài đặt, Kiểm thử và Triển khai sản phẩm
- **Mục 4.1. Tổ chức mã nguồn và cấu trúc gói phần mềm:** Đối chiếu bảng 8 gói (`slicer`, `models`, `router`, `runner`, `mutation`, `agent`, `cli`, `dashboard`) cùng `pipeline.py` trong [`architecture_uml.md`](./architecture_uml.md) (Mục 2).
- **Mục 4.2. Cài đặt cơ chế an toàn hộp cát, cấu hình và nhật ký tái lập:** Tham chiếu `NFR-01`, `NFR-04` trong [`requirements.md`](./requirements.md) và `ADR-0002` (Pydantic v2, `httpx`, `LLMCallLogger` JSONL).
- **Mục 4.3. Mô hình triển khai thực tế (CLI, GitHub Action, Dashboard):** Ghép Deployment Diagram ([`architecture_uml.md`](./architecture_uml.md), Mục 5) mô tả kịch bản vận hành không cần GPU trên máy chủ CI/CD.
- **Mục 4.4. Kiểm thử chất lượng phần mềm của chính công cụ:** Đối chiếu `NFR-05` (đạt 145 unit/integration tests xanh, `mypy --strict` sạch, `ruff` sạch, độ phủ gói lõi đạt **89%** $\ge 70\%$ tại mốc `phase-2-done`, và sẽ bổ sung báo cáo kiểm thử Phase 3 tại `docs/testing_report.md`).

---

## 3. Danh mục Quyết định Kiến trúc tham chiếu (ADR 0001–0005)

Mọi lựa chọn thiết kế cốt lõi trong tài liệu này đều bắt nguồn từ các hồ sơ quyết định kiến trúc (*Architecture Decision Records*) đã được phê duyệt tại thư mục `docs/decisions/`:

| Mã ADR | Tiêu đề | Phạm vi & Module ảnh hưởng | Trạng thái |
|---|---|---|---|
| [`ADR-0001`](../decisions/0001-project-agents-and-skills.md) | Dùng bộ skill và agent chuyên trách cho dự án | Quy trình phát triển, đảm bảo nhất quán phạm vi C1/C2/C3 và `docs/ROADMAP.md` | Chấp nhận |
| [`ADR-0002`](../decisions/0002-core-data-schema.md) | Thiết kế schema dữ liệu lõi, cấu hình (Pydantic) và HTTP client (`httpx`) | `types.py` (`@dataclass(frozen=True)`), `config.py` (YAML + `PMR_*` env), `models/openai_compat.py`, `logging_utils.py` (JSONL) | Chấp nhận |
| [`ADR-0003`](../decisions/0003-context-slicing-strategy.md) | Chiến lược cắt lát ngữ cảnh liên tệp bằng AST & Call-Graph (C1) | `slicer/` (`ContextSlicer`, `RepoSymbolIndex`, `CallGraphSlicer`, `WholeFileSlicer`, giải relative import/`__init__.py` re-export, `cross_file_complexity`) | Chấp nhận |
| [`ADR-0004`](../decisions/0004-equivalent-mutant-stage1-rules.md) | Bộ luật tĩnh AST Tầng 1 lọc đột biến tương đương cho Python (C2 Stage 1) | `mutation/engine.py` (`MutmutEngine` + `covered_only`), `mutation/stage1_rules.py` (`AstEquivalenceFilter` 5 luật bảo toàn kiểu, `NoOpEquivalenceFilter`) | Chấp nhận |
| [`ADR-0005`](../decisions/0005-cascaded-routing-triggers.md) | Định nghĩa 3 trigger định tuyến theo tầng $(k, m, T)$ và cơ chế Budget Guard (C3) | `router/` (`RoutingPolicy`, `RoutingDecision`, `CascadedPolicy` thứ tự ưu tiên $k > m > T$, `Budget Guard`, `SlmOnlyPolicy`, `LlmOnlyPolicy`) | Chấp nhận |

---

## 4. Quy ước thuật ngữ và trạng thái hiện thực hóa

- **Thống nhất thuật ngữ:** Toàn bộ thuật ngữ tiếng Việt – tiếng Anh tuân thủ nghiêm ngặt bảng thuật ngữ tại [`docs/glossary.md`](../glossary.md) (ví dụ: *Mô hình ngôn ngữ cỡ nhỏ (SLM)*, *Mô hình ngôn ngữ lớn (LLM)*, *Cắt lát ngữ cảnh*, *Đột biến tương đương*, *Định tuyến theo tầng*, *Hộp cát thực thi*, *Nghiên cứu cắt bỏ thành phần*).
- **Trạng thái hiện thực hóa:**
  - **Đã hoàn thiện & kiểm chứng (`phase-2-done`):** Toàn bộ lõi engine gồm `types.py`, `config.py`, `logging_utils.py`, `pipeline.py`, và 6 gói `slicer/`, `models/`, `router/`, `runner/`, `mutation/`, `agent/` (145 test pass, độ phủ 89%, `mypy --strict` sạch).
  - **Đang hoàn thiện ở Phase 3 (Sản phẩm KTPM):** Các tầng giao tiếp người dùng gồm `cli/` (`P3.1`), GitHub Action (`P3.2`), và `dashboard/` (`P3.3`). Trong tài liệu này, các thành phần Phase 3 được đặc tả đồng bộ theo đúng giao diện `run_pipeline()` và định dạng đầu ra (`metrics.json`, `per_symbol.csv`, `llm_calls.jsonl`, `generated_tests/`) đã chốt ở Phase 2.
