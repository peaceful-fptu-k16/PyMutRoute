# ADR-0008: Song song hóa theo tệp, Adaptive Early Stopping & Feature Parity

- **Trạng thái:** Đã chấp nhận (`2026-12-22`, Roadmap v2.0 — `V2.3.2–V2.3.4`)
- **Liên quan:** `src/pymutroute/config.py`, `src/pymutroute/pipeline.py`, `src/pymutroute/agent/loop.py`, `src/pymutroute/smells/refactor.py`, `src/pymutroute/cli/app.py`, `src/pymutroute/dashboard/`, `action.yml`

## Bối cảnh
Ngoài nút thắt khởi tạo `mutmut` (đã xử lý ở ADR-0006), `v0.1.0` còn ba điểm nghẽn:
1. Toàn bộ symbol chạy tuần tự đơn luồng, không có giới hạn đồng thời riêng cho SLM cục bộ (T4 GPU) và LLM API thương mại, và không tái sử dụng kết quả lọc C2 giữa các lượt.
2. Vòng lặp Phase A/B thiếu dừng sớm thích nghi khi độ phủ bão hòa, lỗi lặp cùng chữ ký, hoặc batch LLM liên tiếp không diệt thêm mutant.
3. `RegressionGate` chạy baseline `pytest` ngay cả khi số lượng test smell không giảm, và CLI/GitHub Action/Dashboard chưa đồng bộ các cờ `v0.2.0` (`predictive`, `workers`, `batch-mutants`, `timing`).

## Quyết định
1. **`ExecutionConfig` & Song song hóa theo tệp nguồn:**
   - Thêm `max_workers=1` (mặc định an toàn; cấu hình `v2_full.yaml` dùng `2`), `slm_concurrency=1`, `llm_concurrency=4`, `enable_cache=True`, `enable_smell_refactor=False`.
   - Gom nhóm symbol theo `file_path` để chạy `ThreadPoolExecutor` không tranh chấp tệp; bọc client bằng `_SemaphoreModelClientProxy`, bảo vệ cộng dồn chi phí bằng `cost_lock`, và sắp xếp lại kết quả theo thứ tự ban đầu để bảo đảm tái lập tất định.
   - Bọc `eq_filter` trong `CachedEquivalenceFilter` khi `enable_cache=True`.
2. **Adaptive Early Stopping (`BudgetConfig`):**
   - **Phase A:** dừng khi qua `early_stop_cov_patience=2` vòng liên tiếp test pass nhưng cả line/branch tăng dưới `early_stop_min_cov_delta=1.0%`; mở rộng phát hiện đình trệ lỗi bằng chữ ký `(error_kind, first_error_line)`.
   - **Phase B:** dừng sớm khi `MS_covered >= early_stop_target_ms_pct=90.0%` hoặc gặp `early_stop_zero_kill_batches=1` batch LLM liên tiếp không diệt được mutant nào.
3. **An toàn cho `RegressionGate` & Feature Parity:**
   - Trong `src/pymutroute/smells/refactor.py`, kiểm tra `cand_smells >= base_smells` **trước** khi gọi `runner.run` baseline và bọc việc ghi/chạy candidate trong `try/except Exception` để luôn khôi phục `original_source`.
   - Bổ sung `--mode predictive`, `--predictive-model`, `--predictive-threshold`, `--workers`, `--batch-mutants`, `--enable-smell-refactor` cùng xử lý lỗi sạch (`ModelClientError`, ...) vào CLI; đồng bộ `action.yml` (dùng `env: PMR_RUN_DIR` thay vì chèn trực tiếp trong JS) và hiển thị biểu đồ `timing` trong Streamlit Dashboard.

## Phương án đã cân nhắc
- **Song song hóa theo từng symbol không gom nhóm tệp:** tăng nguy cơ xung đột ghi tệp test / `mutmut` trên cùng module — chọn gom nhóm theo `file_path`.
- **Bật `enable_smell_refactor=True` mặc định:** làm tăng thời gian chạy baseline khi benchmark tốc độ — giữ mặc định `False`, bật rõ ràng qua cờ CLI/YAML.

## Hệ quả
- Sẵn sàng mở rộng song song I/O với LLM API mà không quá tải GPU SLM cục bộ.
- Cho phép đo tách bạch từng tối ưu qua `v2_ablation_no_early_stop.yaml` và `v2_ablation_no_parallel.yaml`.

## Cập nhật bổ sung (V2.3.5 — 2026-12-22)
1. **Song song hóa cấp symbol trong `pipeline.py`:** Thay vì gom nhóm theo `file_path` (làm nghẽn các repo chỉ có 1–2 tệp như `slugify`, `svm`, `fuzzywuzzy`), `run_pipeline` gửi trực tiếp từng `(idx, symbol)` vào `ThreadPoolExecutor`. Điều này an toàn vì `PytestSandboxRunner` dùng `-p no:cacheprovider` + thư mục `.coverage` tạm riêng biệt, còn `MutationSession` sao chép workspace cô lập cho từng symbol.
2. **Xác minh trực tiếp qua `MUTANT_UNDER_TEST` trong `MutationSession.verify_mutants`:** Do `mutmut 3.8.1` lưu đệm `.meta` và `mutmut-stats.json` (có thể bỏ sót test mới), khi layout trampoline `workspace/mutants/<staging>` tồn tại trên đĩa, `verify_mutants` ghi test mới vào cả hai nơi và chạy `pytest -x -q -p no:cacheprovider` trực tiếp với `MUTANT_UNDER_TEST=<id>` (song song theo `max_children`, giới hạn `killpg`, và fallback về `_execute_mutmut` kèm xóa `mutmut-stats.json` nếu gặp exit code `4`/`5`).
3. **Đồng bộ `experiments/scripts/run_p4_1.py` với `v0.2.0` và đo wall-clock thực:** Tái sử dụng chung 1 `slicer`/bản đồ context, client bọc `_SemaphoreModelClientProxy`, `CachedEquivalenceFilter`, và đặc trưng tiền tính toán của `PredictiveRouterPolicy` trong mỗi project; đo thời gian wall-clock thực qua `.wall_clock.json` (thay cho tổng CPU `elapsed_s` của các symbol song song); ghi đủ cột `TimingBreakdown` vào `checkpoint.jsonl`, `per_symbol.csv` (LF) và `gen_metrics.json["timing"]`.
