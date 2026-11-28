---
name: pymutroute-sota-check
description: Quy trình rà soát tài liệu (related work) và bảo vệ tính mới cho PyMutRoute — tìm paper mới, kiểm tra trùng lặp với C1/C2/C3, cập nhật bảng so sánh SOTA và file BibTeX. Dùng khi khảo sát tài liệu, kiểm tra novelty, hoặc trước mỗi mốc nộp bài.
---

# Rà soát SOTA & bảo vệ tính mới

## Tài liệu nền đã biết (phải có trong `docs/related_work.md` + `paper/refs.bib`)
CodaMosa (ICSE'23) · MuTAP (IST'24) · CoverUp (FSE'25) · Meta ACH (FSE'25 Industry) · MutGen (TSE'26) · AdverTest (arXiv 2602.08146) · ProjectTest/MultiFileTest (arXiv 2502.06556) · HITS (ASE'24) · Pynguin · SWT-bench · TestEval · nghiên cứu về tương quan coverage/mutation với bug thật (arXiv 2607.22880) · test smells trong test sinh bởi LLM (arXiv 2609.24341). Danh mục tổng hợp: github.com/iSEngLab/AwesomeLLM4UT.

## Quy trình mỗi lần rà soát
1. Truy vấn: arXiv, Google Scholar, DBLP, researchr (ICSE/FSE/ASE/ISSTA/SANER/APSEC) với các cụm: "LLM unit test generation Python", "mutation-guided test generation LLM", "equivalent mutant detection LLM", "LLM cascade routing cost software engineering", "small language model test generation", "repository-level test generation".
2. Với mỗi paper liên quan, ghi vào `docs/related_work.md`: trích dẫn đầy đủ + link, ngôn ngữ đích, mức (function/class/project), có coverage? mutation? equivalent filter? tối ưu chi phí/SLM?, benchmark, kết quả chính.
3. **Kiểm tra va chạm:** paper nào chạm ≥ 2 trong 3 đóng góp C1/C2/C3 trên Python → đánh dấu 🔴 và báo ngay cho người dùng kèm đề xuất cách tái định vị (ví dụ thêm baseline, đổi trọng tâm).
4. Cập nhật bảng so sánh SOTA trong `docs/proposal.md` mục 2.
5. Thêm BibTeX kiểm chứng (lấy từ DBLP/arXiv, không tự gõ) vào `paper/refs.bib`.

## Tần suất
Đầu P1 (toàn diện) · cuối mỗi phase (nhanh) · 2 tuần trước hạn nộp bài (bắt buộc).

## Cấm
Bịa paper, bịa số liệu, trích dẫn chưa mở được. Không chắc → `[CẦN KIỂM CHỨNG]`.
