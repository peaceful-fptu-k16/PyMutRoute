---
name: pymutroute-context
description: Ngữ cảnh gốc của dự án PyMutRoute (Đề án Thạc sĩ KTPM + paper AI4SE về sinh unit test Python tối ưu chi phí bằng định tuyến SLM–LLM và kiểm thử đột biến). LUÔN đọc skill này trước khi làm bất kỳ việc gì liên quan tới dự án pymutroute.
---

# PyMutRoute — Ngữ cảnh dự án

## 1. Danh tính dự án
- **Repo:** `.` (thư mục gốc dự án PyMutRoute)
- **Tên đề án (VI):** Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến.
- **Tên paper (EN):** Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM–LLM Routing
- **Mục tiêu kép:** (1) sản phẩm phần mềm bảo vệ Đề án Thạc sĩ KTPM; (2) paper nộp APSEC 2027 / ASE 2027 Tool Track → mở rộng IST/JSS / SANER 2028.
- **Tài liệu gốc:** `docs/proposal.md` (đề cương đầy đủ), `docs/ROADMAP.md` (tiến độ theo phase — nguồn sự thật về trạng thái).

## 2. Ba đóng góp khoa học (KHÔNG được làm lệch)
1. **C1 – Cross-file AST & Call-Graph Context Slicing:** trích ngữ cảnh tối thiểu (hàm đích + callee + type + import) cho dự án Python đa tệp.
2. **C2 – Two-Stage Equivalent Mutant Filter:** Tầng 1 luật AST + Coverage Mask; Tầng 2 bộ phân loại SLM.
3. **C3 – Execution-Guided Cascaded SLM→LLM Routing:** SLM chạy trước; leo thang lên LLM khi fail > k vòng, mutant sống > m vòng, hoặc độ phức tạp liên tệp > T.

Mọi tính năng mới phải trả lời được: *"Nó phục vụ C1, C2, C3 hay sản phẩm KTPM?"* Nếu không → đưa vào backlog, không làm.

## 3. Câu hỏi nghiên cứu
- **RQ1 Effectiveness:** Pass rate, line/branch coverage, mutation score, real-bug detection so với baselines.
- **RQ2 Cost-efficiency:** token, USD/100 LOC, latency, % tác vụ SLM tự giải; Pareto frontier.
- **RQ3 Ablation + Sensitivity:** w/o C1, w/o C2, w/o C3; quét k∈{1,2,3}, m∈{1,2}, T.
- **RQ4 Failure analysis:** phân loại lỗi mà cả LLM vẫn thất bại.

## 4. Thiết lập thực nghiệm cố định
- **Benchmarks:** ProjectTest/MultiFileTest (Python, 20 dự án) · CoverUp benchmark subset · 20–30 bug thật (BugsInPy / SWT-bench).
- **Baselines:** Pynguin, CoverUp, Pure-SLM agent, Pure-LLM agent.
- **Tier 1 SLM:** Qwen2.5-Coder-7B-Instruct (Ollama/vLLM). VM dự án **không có GPU** → chạy SLM trên Colab/máy cá nhân qua endpoint OpenAI-compatible, hoặc provider API giá rẻ. Code phải gọi model qua **interface trừu tượng**, không hardcode provider.
- **Tier 2 LLM:** 1–2 frontier API (GPT-4o / Claude / DeepSeek). Ngân sách tổng \$20–\$50 → luôn log chi phí.
- **Công cụ:** pytest, pytest-cov/coverage.py, mutmut, Python `ast`/tree-sitter, Docker sandbox.

## 5. Kiến trúc module (package `pymutroute`)
| Module | Trách nhiệm | Đóng góp |
|---|---|---|
| `slicer/` | AST + call-graph, xây ngữ cảnh tối thiểu | C1 |
| `models/` | Client SLM/LLM thống nhất, đếm token & chi phí | C3 |
| `router/` | Chính sách leo thang cascaded (k, m, T) | C3 |
| `runner/` | Sandbox chạy pytest + coverage, timeout | hạ tầng |
| `mutation/` | mutmut trên dòng đã phủ + bộ lọc equivalent 2 tầng | C2 |
| `agent/` | Vòng lặp sinh → chạy → sửa → diệt mutant | tích hợp |
| `cli/`, `dashboard/`, `.github/` | Sản phẩm KTPM | sản phẩm |
| `experiments/` | Script benchmark, baseline, phân tích | RQ1–4 |

## 6. Bộ agent & skill của dự án
- Skills: `pymutroute-context` (file này), `pymutroute-phase-workflow`, `pymutroute-coding-standards`, `pymutroute-experiment-protocol`, `pymutroute-sota-check`, `pymutroute-writing`.
- Agents (prompt lưu tại `.agents/agents/*.md`): `pmr-researcher`, `pmr-engineer`, `pmr-experimenter`, `pmr-reviewer`, `pmr-writer`.

## 7. Quy tắc vàng
1. Đọc `docs/ROADMAP.md` để biết phase hiện tại trước khi làm.
2. Mọi quyết định thiết kế quan trọng → ghi ADR vào `docs/decisions/`.
3. Mọi lần chạy thực nghiệm → ghi `docs/experiment_log.md` + lưu raw results; không bao giờ báo cáo số liệu không có file log.
4. Không bịa trích dẫn/số liệu. Chưa kiểm chứng → ghi `[CẦN KIỂM CHỨNG]`.
5. Ngôn ngữ: giao tiếp & tài liệu đề án bằng tiếng Việt; code, docstring, commit, paper bằng tiếng Anh.
