# ADR-0007: Cost-Aware Predictive Router v2 (Tri-Zone & Platt Calibration)

- **Trạng thái:** Đã chấp nhận (`2026-12-22`, Roadmap v2.0 — `V2.3.1`)
- **Liên quan:** `src/pymutroute/router/predictive.py`, `src/pymutroute/router/policies.py`, `experiments/scripts/train_predictive_router.py`, `src/pymutroute/config.py`

## Bối cảnh
Ở thực nghiệm `P4.8` trên `v0.1.0`, `PredictiveRouterPolicy` cắt được `76,2%` lượt gọi SLM và giảm `20,6%` wall-clock latency (`13.595 s -> 10.799 s`), nhưng lại làm **tăng chi phí API `+46,62%`** (`$0.2843 -> $0.4168`). Ba nguyên nhân kỹ thuật được xác định:
1. Nhãn huấn luyện cũ (`needs_llm = not slm_passed or full_llm_calls > 0`) quá thiên lệch lớp dương (`pos_rate ≈ 95%`), khiến bộ phân loại gần như luôn đẩy thẳng sang LLM.
2. `extract_ast_features()` không gọi `textwrap.dedent()`, làm lỗi `SyntaxError` với mọi phương thức lớp (`method`) có thụt đầu dòng và rơi về đặc trưng mặc định.
3. `_resolve_static_features()` đọc lại tệp nguồn từ đĩa ngay trong `decide()`, gây I/O lặp lại trong vòng lặp agent.

## Quyết định
1. **Vá lỗi đặc trưng & loại bỏ I/O trong `decide()`:**
   - Thêm `textwrap.dedent(source)` trước `ast.parse()` trong `extract_ast_features()`.
   - Bổ sung `precompute_symbol_features(symbols, contexts)` chạy đúng một lần trước vòng lặp trong `pipeline.py`, đặt `allow_disk_fallback=False` cho `PredictiveRouterPolicy` khi chạy qua pipeline (mặc định `True` để tương thích ngược unit test cũ).
2. **Hiệu chuẩn xác suất Platt Scaling (`calibration_a`, `calibration_b`):**
   - Mở rộng `JsonTreeEnsemble` với `calibration_a: float = 1.0`, `calibration_b: float = 0.0` (tương thích ngược JSON cũ).
   - Bổ sung `fit_platt_scaling()` thuần Python (Newton–Raphson có điều chuẩn L2) trong `experiments/scripts/train_predictive_router.py`.
3. **Chính sách định tuyến 3 vùng có xét chi phí (Tri-Zone Cost-Aware Routing):**
   - **Vùng 1 (`prob < low_threshold`):** giữ `fallback` mặc định (SLM-first, `k=2`).
   - **Vùng 2 (`low_threshold <= prob < threshold`):** thăm dò ngắn SLM (`k=min(1, fallback.k)`).
   - **Vùng 3 (`prob >= threshold`):** leo thang thẳng LLM khi độ hữu dụng kỳ vọng `prob * estimated_slm_latency_s - cost_weight * estimated_llm_cost_usd >= 0` và chưa chạm trần ngân sách; nếu âm thì hạ xuống thăm dò Vùng 2 (`k=1`).
4. **Cải tiến huấn luyện (`train_predictive_router.py`):**
   - Thêm `--target {phase_a_fail,needs_llm}` (mặc định `phase_a_fail`), `--scale-pos-weight auto`, `--calibrate`, và `--pareto-out` (quét `sweep_trizone_pareto()`).

## Phương án đã cân nhắc
- **Giữ nhãn `needs_llm` và chỉ tăng ngưỡng `threshold`:** không tách được symbol SLM có thể giải Phase A khỏi symbol cần LLM sửa đột biến Phase B — loại bỏ.
- **Đưa `xgboost`/`scikit-learn` vào runtime chính:** phá vỡ mục tiêu lõi zero-ML-dependency — giữ suy luận cây JSON thuần Python.

## Hệ quả
- Sửa triệt để lỗi parse method thụt lề và loại bỏ disk I/O khi định tuyến.
- Cho phép cân bằng tường minh giữa độ trễ SLM và chi phí API LLM qua `v2_predictive_trizone.yaml` ở `V2.4.2–V2.4.3`.
