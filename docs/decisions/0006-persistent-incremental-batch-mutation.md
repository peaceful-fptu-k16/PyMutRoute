# ADR-0006: Persistent/Incremental MutationSession & Batch Mutant Killing

- **Trạng thái:** Đã chấp nhận (`2026-12-22`, Roadmap v2.0 — `V2.1`)
- **Liên quan:** `src/pymutroute/mutation/engine.py`, `src/pymutroute/agent/loop.py`, `src/pymutroute/agent/prompts.py`, `src/pymutroute/config.py`

## Bối cảnh
Ở phiên bản `v0.1.0`, Phase B gọi `MutmutEngine.run()` riêng cho từng mutant sống sót (tối đa `5 × 2 = 10` lần/symbol). Mỗi lần đều xóa/dựng lại thư mục `mutants/`, sao chép lại repository, sửa `pyproject.toml`, và spawn nhiều tiến trình con `mutmut show`. Đây là nguyên nhân chính khiến PyMutRoute mất trung bình `63,2 phút/repo` so với `35,9 phút/repo` của Pure-LLM.

## Quyết định
1. **`MutationSession` (Persistent Isolated Workspace):**
   - Sao chép repo nguồn **đúng 1 lần** sang thư mục tạm ngoài repo gốc (`tempfile.mkdtemp(prefix="pmr_mut_work_")`). Không bao giờ ghi đè `pyproject.toml` hay xóa `mutants/` gốc.
   - Cache kết quả `mutmut show` theo `mutant_id` trong phiên (`_diff_cache`) để mỗi diff chỉ lấy tối đa 1 lần.
   - Khi kiểm chứng bản test ứng viên (`verify_mutants`), chỉ ghi đè duy nhất tệp test mục tiêu trong thư mục staging đang dùng và giữ nguyên `mutants/`.
2. **Incremental Verification:**
   - Chỉ truyền danh sách `current_surviving_ids` còn sống vào `mutmut run`.
   - Khi `mutation.incremental = True` và có `covered_lines` từ `coverage.py`, bỏ qua không chạy lại các mutant có `lineno > 0` không nằm trong `covered_lines` (biết chắc vẫn sống).
3. **Batch Mutant Killing (`batch_size = 3` mặc định):**
   - `group_mutants_for_batch()` sắp xếp và gom các mutant gần dòng/cùng toán tử thành batch `B`.
   - `build_batch_mutant_kill_prompt()` yêu cầu mô hình giữ nguyên test cũ và bổ sung assertion diệt đồng thời cả batch `M1..MB`.
   - Chấp nhận **partial batch kill**: nếu diệt được `≥ 1` mutant và không tụt coverage / không `aborted`, lưu bản test mới và chỉ giữ phần mutant còn sống cho lượt leo thang tiếp theo. `batch_size = 1` tái lập chính xác hành vi đơn lẻ của `v0.1.0` phục vụ ablation.

## Phương án đã cân nhắc
- **Chạy in-place trên repo gốc với lock:** nhanh hơn ~100ms khi khởi tạo nhưng có nguy cơ phá hỏng `pyproject.toml` hoặc xóa `mutants/` gốc nếu bị `SIGKILL` — loại bỏ.
- **Diệt toàn bộ mutant trong 1 batch không giới hạn:** prompt quá dài, giảm tỷ lệ diệt thành công của SLM 7B — chọn `batch_size = 3` (tùy chỉnh qua config/CLI).

## Hệ quả
- Giảm mạnh số lượt copy repo, khởi tạo `mutmut`, gọi `mutmut show` và số lượt gọi mô hình ở Phase B.
- Bổ sung cấu hình `MutationConfig` tương thích ngược 100% với YAML cũ.
- Mở đường đo tách bạch `V2.1` qua config ablation `v2_ablation_no_persistent.yaml` và `v2_ablation_no_batch.yaml`.
