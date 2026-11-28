---
name: pymutroute-writing
description: Hướng dẫn viết paper tiếng Anh (IEEE, APSEC/ASE/SANER) và quyển Đề án Thạc sĩ tiếng Việt cho PyMutRoute — cấu trúc, checklist reviewer, quy tắc số liệu và trích dẫn. Dùng khi viết/sửa bất kỳ phần nào của paper, đề án, slide hoặc báo cáo tiến độ cho GVHD.
---

# Viết paper & đề án

## Paper (EN, IEEE conference template, 10–12 trang; Tool track 4–6 trang)
1. Abstract (problem → gap → approach C1–C3 → key numbers → artifact link)
2. Introduction (motivating example Python đa tệp; 3 contributions dạng bullet; RQ list)
3. Background & Motivation (coverage vs mutation; equivalent mutants; chi phí LLM)
4. Approach (1 hình kiến trúc; mỗi C một tiểu mục có thuật toán/pseudocode)
5. Experimental Setup (benchmarks, baselines, metrics, implementation, budget)
6. Results (RQ1–RQ4; mỗi RQ kết thúc bằng khung **Answer to RQx**)
7. Discussion (implications cho practitioner; khi nào nên dùng SLM)
8. Threats to Validity (internal/external/construct)
9. Related Work · 10. Conclusion · Data Availability (Zenodo DOI)

**Checklist reviewer:** baseline mạnh nhất có mặt? ablation đủ? kiểm định thống kê + effect size? chi phí báo minh bạch? contamination được bàn? artifact ẩn danh (double-blind) nếu venue yêu cầu?

## Đề án Thạc sĩ (VI) — gợi ý chương
Mở đầu · Ch.1 Tổng quan & cơ sở lý thuyết · Ch.2 Phân tích yêu cầu & thiết kế hệ thống (use case, kiến trúc, UML, thiết kế module) · Ch.3 Phương pháp đề xuất (C1–C3) · Ch.4 Cài đặt & sản phẩm (CLI, GitHub Action, Dashboard; kiểm thử phần mềm của chính công cụ) · Ch.5 Thực nghiệm & đánh giá · Kết luận & hướng phát triển · Tài liệu tham khảo · Phụ lục.
Chương 2 và 4 là phần "KTPM" hội đồng chấm kỹ — phải có tài liệu thiết kế thật, không chỉ mô tả AI.

## Quy tắc
- Mọi con số lấy từ `results/` qua script sinh bảng (`experiments/make_tables.py`), không gõ tay.
- Trích dẫn chỉ từ `paper/refs.bib`. Thuật ngữ: lần đầu viết đầy đủ kèm viết tắt.
- Tên đề án tiếng Việt không chứa từ viết tắt; trong thân bài được dùng SLM/LLM sau khi định nghĩa.
- Văn phong paper: chủ động, ngắn, không cường điệu ("significantly" chỉ khi có p-value).
- Lưu trữ: `paper/` (LaTeX), `thesis/` (bản Việt), `docs/reports/` (báo cáo GVHD).
