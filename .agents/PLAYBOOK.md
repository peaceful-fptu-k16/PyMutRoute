# PLAYBOOK điều phối — PyMutRoute

Tài liệu cho **orchestrator** (agent chính trò chuyện với người dùng). Đọc cùng `.agents/skills/pymutroute-phase-workflow/SKILL.md`.

## 1. Khởi động một phiên làm việc mới (checklist 5 phút)
1. `make verify` — kiểm tra repo nguyên vẹn (cấu trúc, skill đồng bộ, test xanh).
2. Đọc `docs/ROADMAP.md` → xác định phase hiện tại và task `[~]`/`[ ]` kế tiếp.
3. Đọc thẻ task tương ứng trong `docs/phases/P<n>.md`.
4. Dựng lại agent từ `.agents/registry.yaml` (chỉ những agent cần cho phiên này).
5. Nếu skill trong repo khác bản đã đăng ký → `save_skill(skill_dir=..., overwrite=true)` cho skill đó.

## 2. Giao task cho agent
- Mỗi lần giao dùng mẫu `.agents/templates/task_brief.md` (điền đủ: Task ID, đầu vào, đầu ra, DoD, ràng buộc ngân sách).
- **Một agent ↔ một task ID** tại một thời điểm. Task lớn → tách nhỏ trong thẻ phase trước.
- Chạy song song chỉ khi các task **không ghi cùng file** (xem cột "Ghi vào" trong thẻ task).
- Task tốn tiền API: orchestrator phải hỏi người dùng trước khi giao nếu ước tính > \$2.

## 3. Ma trận phân công
| Loại việc | Agent chính | Agent nghiệm thu |
|---|---|---|
| Khảo sát tài liệu, novelty, nguồn benchmark | pmr-researcher | pmr-reviewer (novelty mode) |
| Code package, CLI, Action, dashboard | pmr-engineer | pmr-reviewer (code mode) |
| Benchmark, baseline, chạy RQ, thống kê | pmr-experimenter | pmr-reviewer (experiment mode) |
| Paper, đề án, báo cáo GVHD | pmr-writer | pmr-reviewer (writing mode) |
| Quyết định phạm vi, ngân sách, chọn venue | **người dùng** (orchestrator đề xuất) | — |

## 4. Vòng đời một task
```
[ ] → orchestrator giao (task_brief) → [~] agent làm → agent báo cáo
    → (task lõi C1/C2/C3 hoặc số liệu paper?) → pmr-reviewer → sửa 🔴 → [x] + nhật ký ROADMAP + commit
```
Có 🔴 chưa giải quyết thì KHÔNG được đánh `[x]`.

## 5. Cổng chuyển phase (Phase Gate)
Cuối mỗi phase, orchestrator:
1. Kiểm tra mọi task bắt buộc `[x]` (theo mục "Exit criteria" của `docs/phases/P<n>.md`).
2. Gọi pmr-reviewer review tổng phase.
3. Nhờ pmr-writer viết báo cáo tiến độ GVHD theo `.agents/templates/weekly_report.md` → `docs/reports/`.
4. Chạy rà soát SOTA nhanh (skill `pymutroute-sota-check`).
5. Tag git: `git tag phase-<n>-done`.

## 6. Mẫu prompt giao việc (copy & điền)
```
Task: P1.1 — <tên task>
Đọc trước: .agents/skills/pymutroute-context/SKILL.md, docs/ROADMAP.md, thẻ P1.1 trong docs/phases/P1.md.
Brief: <dán nội dung task_brief đã điền>
Khi xong: cập nhật ROADMAP (trạng thái + nhật ký), commit theo Conventional Commits, báo cáo theo mục "Báo cáo" của brief.
```

## 7. Xử lý sự cố
| Tình huống | Hành động |
|---|---|
| Phát hiện paper trùng ≥ 2 đóng góp | Dừng phase, báo người dùng, đề xuất tái định vị, ghi ADR |
| Chi phí vượt 30% ngân sách còn lại | Dừng run, báo người dùng kèm ước tính |
| Benchmark không cài được | Ghi `[!]` + lý do, đề xuất thay thế, ghi ADR |
| Agent báo xong nhưng test đỏ | Không nhận; giao lại kèm log lỗi |
