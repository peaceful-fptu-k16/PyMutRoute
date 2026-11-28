---
name: pymutroute-phase-workflow
description: Quy trình bắt đầu, thực hiện và nghiệm thu một phase/task của dự án PyMutRoute — cách đọc ROADMAP, chia task cho agent, Definition of Done, cập nhật tiến độ, ghi ADR. Dùng khi bắt đầu phase mới, nhận task mới, hoặc báo cáo tiến độ.
---

# Quy trình Phase của PyMutRoute

## Các phase (chi tiết checklist trong `docs/ROADMAP.md`)
| Phase | Tuần | Trọng tâm | Agent chủ trì |
|---|---|---|---|
| P0 Hạ tầng | 0 | Repo, skill, agent, roadmap | orchestrator |
| P1 Khảo sát & Benchmark | 1–4 | Related work, cài ProjectTest/CoverUp/BugsInPy, chạy baseline | pmr-researcher, pmr-experimenter |
| P2 Lõi Engine | 5–10 | slicer, models, router, runner, mutation, agent loop | pmr-engineer |
| P3 Sản phẩm KTPM | 11–14 | CLI, GitHub Action, Dashboard, tài liệu | pmr-engineer |
| P4 Thực nghiệm | 15–19 | RQ1–RQ4, ablation, sensitivity, gán nhãn mutant | pmr-experimenter |
| P5 Viết | 20–24 | Paper EN + quyển đề án VI + replication package | pmr-writer |
| Liên tục | — | Review code/novelty/thực nghiệm | pmr-reviewer |

## Bắt đầu một task
1. Đọc skill `pymutroute-context` và `docs/ROADMAP.md`.
2. Xác định task ID dạng `P<phase>.<số>` (ví dụ `P2.3`). Không làm task không có trong ROADMAP — nếu cần, thêm vào ROADMAP trước (mục Backlog) và nêu lý do.
3. Kiểm tra phụ thuộc: task phụ thuộc chưa xong → dừng, báo lại.
4. Nạp skill chuyên môn tương ứng: code → `pymutroute-coding-standards`; thực nghiệm → `pymutroute-experiment-protocol`; tài liệu tham khảo → `pymutroute-sota-check`; viết → `pymutroute-writing`.

## Definition of Done (DoD)
Một task chỉ được đánh dấu `[x]` khi:
- **Code:** có unit test, `pytest` xanh, `ruff check` sạch, type hints đầy đủ ở API công khai.
- **Thực nghiệm:** có entry trong `docs/experiment_log.md`, raw output trong `results/`, script tái lập được bằng 1 lệnh.
- **Tài liệu/nghiên cứu:** có nguồn trích dẫn kiểm chứng được (URL/DOI).
- **Quyết định thiết kế:** có ADR nếu ảnh hưởng tới kiến trúc, metric, hoặc phạm vi.
- Đã qua `pmr-reviewer` với task thuộc lõi khoa học (C1/C2/C3) hoặc số liệu dùng trong paper.

## Cập nhật tiến độ
- Đánh dấu checklist trong `docs/ROADMAP.md` (`[ ]` → `[~]` đang làm → `[x]` xong) kèm ngày.
- Ghi 1–3 dòng vào mục **Nhật ký** cuối ROADMAP: ngày, task, kết quả, vấn đề.
- Commit theo Conventional Commits: `feat(router): ...`, `exp(baseline): ...`, `docs(roadmap): ...`.

## ADR (Architecture Decision Record)
File `docs/decisions/NNNN-ten-ngan.md` với các mục: Bối cảnh · Quyết định · Phương án đã cân nhắc · Hệ quả · Ảnh hưởng tới paper (nếu có).

## Báo cáo cho người dùng
Ngắn gọn, tiếng Việt: task đã xong, bằng chứng (test/log/file), rủi ro, việc tiếp theo đề xuất. Không phóng đại kết quả.
