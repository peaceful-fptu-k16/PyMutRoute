# ADR 0001 — Dùng bộ skill + agent chuyên trách cho dự án

**Bối cảnh:** Dự án kéo dài 6 tháng, phục vụ đồng thời đề án KTPM và paper; cần giữ nhất quán về phạm vi (C1/C2/C3), chuẩn code và giao thức thực nghiệm qua nhiều phiên làm việc.

**Quyết định:** Lưu 6 skill tại `.agents/skills/` và 5 prompt agent tại `.agents/agents/` (researcher, engineer, experimenter, reviewer, writer). `docs/ROADMAP.md` là nguồn sự thật về tiến độ.

**Hệ quả:** Mọi phiên làm việc mới bắt đầu bằng việc đọc `pymutroute-context` + ROADMAP. Thay đổi phạm vi phải sửa skill context và ghi ADR mới.
