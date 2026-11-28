# Thẻ task theo Phase — Cách dùng

Mỗi file `P<n>.md` chứa **thẻ task** chi tiết. Orchestrator copy thẻ vào `.agents/templates/task_brief.md` khi giao việc.

Trường của một thẻ task:
- **Agent** · **Phụ thuộc** · **Đóng góp** (C1/C2/C3/KTPM/Hạ tầng/Paper) · **Ước lượng** (giờ) · **Chi phí API**
- **Đầu ra** — file cụ thể · **Ghi vào** — phạm vi được phép sửa (dùng để chạy song song an toàn)
- **Các bước** · **DoD** (tiêu chí nghiệm thu kiểm tra được)

Mỗi phase có **Entry criteria** (điều kiện bắt đầu) và **Exit criteria** (cổng chuyển phase — xem `.agents/PLAYBOOK.md` mục 5).

| Phase | File | Tuần | Trạng thái |
|---|---|---|---|
| P0 Hạ tầng | [P0.md](P0.md) | 0 | xem ROADMAP |
| P1 Khảo sát & Benchmark | [P1.md](P1.md) | 1–4 | |
| P2 Lõi Engine | [P2.md](P2.md) | 5–10 | |
| P3 Sản phẩm KTPM | [P3.md](P3.md) | 11–14 | |
| P4 Thực nghiệm | [P4.md](P4.md) | 15–19 | |
| P5 Viết & Nộp | [P5.md](P5.md) | 20–24 | |
