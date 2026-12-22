# Sổ rủi ro

Mức: Xác suất (T/TB/C) × Ảnh hưởng (T/TB/C). Cập nhật ở mỗi cổng phase.

| ID | Rủi ro | XS | AH | Dấu hiệu sớm | Giảm thiểu | Phase | Trạng thái |
|---|---|---|---|---|---|---|---|
| R1 | Xuất hiện paper mới trùng C1–C3 trên Python | TB | C | Kết quả rà soát SOTA | Rà soát định kỳ; tái định vị nhấn mạnh chi phí + đa tệp; ADR | mọi phase | Mở |
| R2 | mutmut quá chậm trên dự án lớn | C | TB | P1.4 > 30 phút/dự án; v0.1.0 TB `63,2 phút/repo` | `MutationSession`, incremental verification, batch killing `B=3`, early stopping, `--workers` (`v0.2.0`) | P1, P4, V2 | Đang giảm thiểu (`v0.2.0`) |
| R3 | Không có GPU → SLM chậm/không ổn định | C | TB | Colab ngắt phiên | Provider API rẻ cho Qwen2.5-Coder-7B; cache phản hồi; semaphore theo tier | P2, P4, V2 | Mở |
| R4 | Benchmark ProjectTest khó cài/không chạy test | TB | C | P1.3 lỗi môi trường | Docker theo từng dự án; loại dự án có lý do; bổ sung từ danh mục `v2_benchmark_candidates.md` | P1, V2 | Đã giảm thiểu |
| R5 | Vượt ngân sách API | TB | TB | `budget.md` lũy kế (`$14.9636 / $50.00` sau v0.1.0) | Pilot + ước tính; Budget Guard cứng (kể cả trong C2 loop); DeepSeek/model rẻ cho tier 2 | P1, P4, V2 | Đã giảm thiểu |
| R6 | Data contamination | TB | TB | Benchmark cũ hơn cutoff model | Ghi rõ ngày; ưu tiên dự án mới; bàn trong Threats | P4, P5 | Mở |
| R7 | Kết quả không vượt CoverUp | TB | C | `all_20` MS_all `71.06%` vs `57.61%`, `p_adj=0.3073` | Báo cáo song song Pareto + BugsInPy + mở rộng `n=7 -> n=15` họ độc lập (`V2.4.2`) | P4, V2 | Mở |
| R8 | Chậm tiến độ do công việc cá nhân | TB | TB | Trễ > 1 tuần so với ROADMAP | Cắt Backlog; Tool track FSE 2027 làm song song | mọi phase | Mở |
| R9 | Hạn nộp hội nghị thay đổi | T | TB | CFP chính thức | Kiểm tra CFP trước ISSTA/EASE/FSE 2027; có venue dự phòng | P5, V2.6 | Mở |
| R10 | Quy ước import không đồng nhất trong ProjectTest (`slugify`, `fuzzywuzzy`, `svm`) | C | TB | `AttributeError` / cần `conftest.py` | Chuẩn hóa runner `conftest.py`; ghi rõ ngoại lệ vào `benchmarks.lock` và Threats | P1, P2, P4 | Đã xử lý |
| R11 | Pynguin 0.48.0 crash nội bộ và sinh nhiều test `@pytest.mark.xfail` | TB | T | `fuzzywuzzy/utils.py` crash; `blackjack` `xfail` | `hard_timeout = TIME_LIMIT + 120s`; tách báo cáo `passed` vs `xfailed` | P1, P4 | Đã xử lý |
| R12 | Tập bug BugsInPy yêu cầu Python 3.8 & dep cũ khác môi trường Python 3.11 | C | TB | 5/6 dự án cần Python 3.8; CoverUp gặp `PermissionError`/timeout | Cô lập venv `uv`; tại `V2.4.2` đồng bộ quyền ghi và timeout công bằng cho CoverUp | P1, P4, V2.4 | Đang giảm thiểu |
| R13 | So sánh thời gian `v0.1.0` (`63,2 phút`) vs `v0.2.0` (`31–35 phút`) bị nhiễu do khác phiên bản/máy | TB | C | Chạy lại rời rạc | Thực nghiệm thống nhất 3 seeds + `TimingBreakdown` + 4 config speed ablation (`V2.4.2–V2.4.3`) | V2.4 | Mở |
| R14 | Precision C2 thấp (`33,33%`) và `κ=0,2462` do Rater-2 thiếu ngữ cảnh | TB | C | FP trên `raise`/literal | Veto guards + bytecode TCE + counterexample-first (`V2.2.1–V2.2.2`); gán nhãn lại đủ ngữ cảnh (`V2.2.3`) | V2.2 | Đang giảm thiểu |
| R15 | Rò rỉ ẩn danh double-blind hoặc sai số khi đồng bộ `v0.2.0` vào 5 gói nộp | TB | C | Placeholder `[ANONYMOUS_ARTIFACT_URL]`, metadata PDF | Quét `pdftotext`/`pdfinfo`, dùng `MANIFEST.sha256` sạch và biên dịch lại trên TeX Live 2024+ (`V2.6`) | V2.6 | Mở |

