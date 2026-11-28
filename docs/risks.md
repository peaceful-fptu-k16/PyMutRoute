# Sổ rủi ro

Mức: Xác suất (T/TB/C) × Ảnh hưởng (T/TB/C). Cập nhật ở mỗi cổng phase.

| ID | Rủi ro | XS | AH | Dấu hiệu sớm | Giảm thiểu | Phase | Trạng thái |
|---|---|---|---|---|---|---|---|
| R1 | Xuất hiện paper mới trùng C1–C3 trên Python | TB | C | Kết quả rà soát SOTA | Rà soát định kỳ; tái định vị nhấn mạnh chi phí + đa tệp; ADR | mọi phase | Mở |
| R2 | mutmut quá chậm trên dự án lớn | C | TB | P1.4 > 30 phút/dự án | Coverage-masked mutation, giới hạn mutant/hàm, timeout, song song | P1, P4 | Mở |
| R3 | Không có GPU → SLM chậm/không ổn định | C | TB | Colab ngắt phiên | Provider API rẻ cho Qwen2.5-Coder-7B; cache phản hồi | P2, P4 | Mở |
| R4 | Benchmark ProjectTest khó cài/không chạy test | TB | C | P1.3 lỗi môi trường | Docker theo từng dự án; loại dự án có lý do; bổ sung từ CoverUp benchmark | P1 | Mở |
| R5 | Vượt ngân sách API | TB | TB | budget.md lũy kế | Pilot + ước tính; DeepSeek/model rẻ cho tier 2 | P1, P4 | Mở |
| R6 | Data contamination | TB | TB | Benchmark cũ hơn cutoff model | Ghi rõ ngày; ưu tiên dự án mới; bàn trong Threats | P4, P5 | Mở |
| R7 | Kết quả không vượt CoverUp | TB | C | P2.9 / P4.1 sớm | Định vị lại: cùng chất lượng, rẻ hơn X% (Pareto) — vẫn là đóng góp | P4 | Mở |
| R8 | Chậm tiến độ do công việc cá nhân | TB | TB | Trễ > 1 tuần so với ROADMAP | Cắt Backlog; Tool track 4–6 trang làm phương án B | mọi phase | Mở |
| R9 | Hạn nộp hội nghị thay đổi | T | TB | CFP chính thức | Kiểm tra CFP đầu P4; có venue dự phòng | P5 | Mở |
