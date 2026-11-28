# ADR 0002 — Thiết kế schema dữ liệu lõi, cấu hình (Pydantic) và HTTP client (httpx)

- **Ngày:** 2026-11-28
- **Trạng thái:** Chấp nhận
- **Task liên quan:** P2.1, P2.2, P2.3

## Bối cảnh
PyMutRoute gồm nhiều module độc lập (`slicer`, `models`, `router`, `runner`, `mutation`, `agent`) cần trao đổi dữ liệu nhất quán, hỗ trợ bật/tắt từng đóng góp (C1/C2/C3) cho thực nghiệm ablation (RQ3), đảm bảo tái lập (ghi log toàn bộ lời gọi model và chi phí), đồng thời giữ package gọn nhẹ, dễ kiểm thử offline bằng `FakeModelClient` và không khóa cứng vào một nhà cung cấp LLM nào.

## Quyết định
1. **Kiểu dữ liệu trao đổi lõi (`src/pymutroute/types.py`):**
   - Dùng `@dataclass(frozen=True)` và `Enum` (`str, Enum`) cho toàn bộ đối tượng truyền giữa các module (`Tier`, `ErrorKind`, `Message`, `Completion`, `Symbol`, `CodeContext`, `Mutant`, `FilterVerdict`, `FileCoverage`, `CoverageReport`, `RunResult`, `TaskState`).
   - Dữ liệu bất biến (immutable) giúp hàm định tuyến `RoutingPolicy.decide(TaskState) -> Tier` và bộ lọc AST giữ tính thuần (pure function), tránh side-effect ẩn trong vòng lặp agent và dễ kiểm thử đơn vị.
2. **Cấu hình (`src/pymutroute/config.py`):**
   - Dùng **Pydantic v2 (`BaseModel`)** kết hợp `PyYAML` và cơ chế ghi đè từ biến môi trường (`PMR_SLM_*`, `PMR_LLM_*`).
   - Mọi tham số ablation (`slicing.enabled`, `eq_filter.stage1_enabled`, `eq_filter.stage2_enabled`, `routing.mode`, `routing.max_fail_rounds`, `routing.max_mutant_rounds`, `routing.complexity_threshold`, `budget.max_cost_usd`) được khai báo rõ ràng và kiểm tra ràng buộc (validation) ngay lúc nạp cấu hình.
3. **Model client HTTP (`src/pymutroute/models/openai_compat.py`):**
   - Dùng **`httpx`** gọi trực tiếp chuẩn OpenAI-compatible `/chat/completions` thay vì phụ thuộc SDK nặng theo từng hãng (`openai`, `anthropic`, `litellm`).
   - Hỗ trợ inject `httpx.Client` (ví dụ `httpx.MockTransport`) để kiểm thử retry 429/5xx, đo latency, tính cost và ghi JSONL hoàn toàn offline với chi phí \$0.
4. **Ghi log tái lập (`src/pymutroute/logging_utils.py`):**
   - Mọi lời gọi model được ghi append-only ra `results/<run_id>/llm_calls.jsonl` với định dạng `run_id = YYYYMMDD-HHMM-<tag>`, kèm `prompt_hash` (SHA-256), `prompt_tokens`, `completion_tokens`, `cost_usd`, `latency_s`, `timestamp`.

## Phương án đã cân nhắc
| Phương án | Ưu | Nhược |
|---|---|---|
| `dataclass(frozen=True)` cho types + `pydantic` chỉ cho config | Nhẹ, tốc độ tạo object cao, strict mypy sạch, validation mạnh ở biên cấu hình | Tách 2 phong cách giữa `types.py` và `config.py` |
| Dùng `pydantic.BaseModel` cho cả `types.py` | Đồng nhất 1 thư viện | Chi phí overhead lớn hơn cho hàng nghìn `Symbol`/`Mutant` và kém tự nhiên khi hash/freeze |
| Dùng `httpx` trực tiếp cho `/chat/completions` | Rất nhẹ, hỗ trợ Ollama/vLLM/OpenAI/DeepSeek qua 1 chuẩn, dễ mock với `MockTransport` | Tự viết logic retry ngắn gọn (~20 dòng) |
| Dùng SDK `openai` hoặc `litellm` | Có sẵn retry và nhiều provider | Cây phụ thuộc nặng, hành vi retry/timeout ẩn, khó kiểm soát chi phí chính xác theo bảng giá riêng |

## Hệ quả
- **Tích cực:** Bộ phụ thuộc lõi chỉ gồm 3 thư viện nhẹ (`pydantic`, `pyyaml`, `httpx`); toàn bộ `mypy --strict` sạch; mọi test chạy offline \$0; dữ liệu thực nghiệm JSONL dễ nạp vào script phân tích RQ1–RQ4.
- **Tiêu cực / việc phải làm thêm:** Cần cập nhật định kỳ bảng giá trong `src/pymutroute/models/pricing.py` nếu thêm model mới cho thực nghiệm P4.

## Ảnh hưởng tới paper / đề án
- **Đề án (Chương Thiết kế hệ thống):** Mô tả rõ kiến trúc interface-first, schema dữ liệu lõi và cơ chế tái lập log JSONL.
- **Paper (Section Implementation / Experimental Setup):** Nêu rõ cách cấu hình ablation qua YAML và log chi phí chuẩn hóa ở mức từng lời gọi model.
