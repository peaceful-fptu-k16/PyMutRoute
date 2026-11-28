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
| R10 | Quy ước import không đồng nhất trong ProjectTest (shadowing ở `slugify`, bare import ở `fuzzywuzzy`/`svm`) gây lỗi `mutmut`/Pynguin | C | TB | P1.3–P1.5: `slugify` fail `AttributeError`, `fuzzywuzzy` cần `conftest.py` | Chuẩn hóa runner `conftest.py` (`cwd` trước, `append(cwd/<proj>)`); ghi rõ ngoại lệ vào `benchmarks.lock` và Threats to Validity | P1, P2, P4 | Mở |
| R11 | Pynguin 0.48.0 crash nội bộ (`unhashable type: 'dict'`) và sinh nhiều test `@pytest.mark.xfail` | TB | T | P1.5: `fuzzywuzzy/utils.py` crash; 12/20 test `blackjack` là `xfail` | Đặt `hard_timeout = TIME_LIMIT + 120s`; tách báo cáo `passed` vs `xfailed`; chỉ chạy `mutmut` trên test PASS sạch | P1, P4 | Mở |
| R12 | Tập bug BugsInPy (2018–2020) yêu cầu Python 3.8 và phiên bản `pytest`/dep cũ (khác môi trường Python 3.11 của PyMutRoute) | C | TB | P1.7: 5/6 dự án (`PySnooper`, `tqdm`, `thefuck`, `httpie`, `black`) cần Python 3.8 + `pytest==3.2.1`/`5.4.3` | Cô lập thực thi test qua `uv` venv riêng từng dự án trong `checkout_and_verify.py`; `runner/` P2 hỗ trợ cấu hình `python_executable` cho P4.2 | P1, P2, P4 | Mở |


