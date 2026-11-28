# ADR 0003 — Chiến lược trích ngữ cảnh liên tệp bằng AST & Call-Graph (C1)

- **Ngày:** 2026-11-28
- **Trạng thái:** Chấp nhận
- **Task liên quan:** P2.4

## Bối cảnh
Khi sinh unit test cho các dự án Python đa tệp, việc đưa toàn bộ mã nguồn của tệp đích (hoặc toàn bộ repository) vào prompt gây lãng phí token lớn và làm giảm chất lượng suy luận của SLM 7B do nhiễu ngữ cảnh. Ngược lại, chỉ đưa riêng thân hàm đích sẽ làm mô hình thiếu định nghĩa của các hàm/lớp được gọi từ tệp khác (cross-file callees), dẫn đến lỗi `ImportError`, sai chữ ký hàm hoặc mock sai hành vi. Đóng góp **C1** của PyMutRoute cần một bộ trích ngữ cảnh tĩnh:
1. Nhẹ, chạy hoàn toàn offline bằng thư viện chuẩn `ast` (không cần chạy mã dự án hay GPU).
2. Xử lý chính xác cấu trúc package Python thực tế: `import`, `from ... import ...`, relative imports (`.ops`, `..pkg`), và re-export qua `__init__.py`.
3. Tuân thủ chặt ngân sách token (`max_tokens`) bằng hàm ước lượng tất định (deterministic).
4. Cung cấp chỉ số `cross_file_complexity` để làm đầu vào cho ngưỡng leo thang $T$ của bộ định tuyến SLM→LLM (**C3**).
5. Hỗ trợ chế độ ablation `WholeFileSlicer` (`slicing.enabled = False`) cho thực nghiệm RQ3.

## Quyết định

### 1. Kiến trúc Strategy + Protocol (`src/pymutroute/slicer/`)
- Định nghĩa `@runtime_checkable class ContextSlicer(Protocol)` trong `slicer/base.py` với hai phương thức:
  - `slice(target: Symbol, *, max_tokens: int) -> CodeContext`
  - `discover_symbols(project_dir: Path) -> list[Symbol]`
- Cung cấp hai chiến lược:
  - `CallGraphSlicer`: trích ngữ cảnh tối thiểu dựa trên `RepoSymbolIndex` và đồ thị lời gọi 1–`max_hops` bước (mặc định `max_hops = 2`).
  - `WholeFileSlicer`: chế độ ablation trả về toàn bộ nội dung tệp chứa hàm đích (có cắt theo `max_tokens`).
- Factory `build_slicer(project_dir, cfg: SlicingConfig) -> ContextSlicer` chuyển đổi giữa hai chiến lược theo `cfg.enabled`.

### 2. Thuật toán giải Relative Import và `__init__.py` Re-Export
- `RepoSymbolIndex` duyệt toàn repo Python (bỏ qua thư mục ảo/cache như `.venv`, `__pycache__`, `.git`, `build`, `dist`; hỗ trợ cả layout phẳng và layout `src/`).
- Mỗi tệp `.py` được ánh xạ sang tên module dạng chấm (`module_name`) và cờ `is_package = (file_path.name == "__init__.py")`.
- **Giải relative import (`ast.ImportFrom` với `level > 0`):**
  - Xác định danh sách thành phần package hiện tại `pkg_parts`: nếu `is_package` thì lấy toàn bộ `module_name.split(".")`, ngược lại bỏ thành phần cuối `module_name.split(".")[:-1]`.
  - Lùi `level - 1` cấp: `base_parts = pkg_parts[: len(pkg_parts) - (level - 1)]`.
  - Ghép thêm `node.module` (nếu có) để ra `target_module` chuẩn hóa.
- **Giải re-export qua `__init__.py` (và chuỗi re-export nhiều cấp):**
  - Hàm `resolve_symbol(module_name, attr_name, _seen)` tra cứu theo 3 bước:
    1. Tìm định nghĩa trực tiếp trong `mod.symbols[attr_name]`.
    2. Nếu không thấy, kiểm tra `mod.bindings[attr_name]` (từ `from ... import ...`) và đệ quy sang `(binding.target_module, binding.imported_attr)`.
    3. Nếu vẫn không thấy, duyệt các module trong `mod.star_imports` (`from ... import *`).
  - Tập `_seen: set[tuple[str, str]]` chặn vòng lặp vô hạn khi dự án có circular import/re-export.
- **Giải biểu thức gọi hàm (`ast.Call`), decorator và lớp cha:**
  - Hỗ trợ `func()`, `self.method()` / `cls.method()`, `ClassName.method()`, biến có type annotation/khởi tạo đơn giản (`x: Foo; x.bar()`), bí danh module (`import pkg.ops as ops; ops.add()`), và đường dẫn đầy đủ (`pkg.ops.add()`).

### 3. Chiến lược cắt theo ngân sách token (`max_tokens`)
- Hàm ước lượng tất định `estimate_tokens(text) = 0 if not text else max(1, len(text) // 4)` (không phụ thuộc tokenizer bên ngoài, tái lập 100%).
- Thứ tự ưu tiên phân bổ ngân sách:
  1. `target_source` (bắt buộc; nếu bản thân hàm đích vượt `max_tokens` thì cắt ở ranh giới dòng kèm `# ... [truncated]`).
  2. `imports` liên quan (luôn giữ `from __future__ import ...` và các lệnh `import` mà tên ràng buộc được tham chiếu trong AST của hàm đích).
  3. `callee_sources` theo thứ tự BFS (hop 1 trước hop 2). Với mỗi callee: nếu ≤ 12 dòng thì giữ toàn bộ thân hàm; nếu dài hơn hoặc vượt ngân sách còn lại thì hạ cấp sang dạng rút gọn gồm chữ ký + docstring + `...`; nếu vẫn vượt ngân sách thì bỏ qua callee đó.

### 4. Công thức tính `cross_file_complexity` (đầu vào ngưỡng $T$ cho C3)
Chỉ số độ phức tạp phụ thuộc liên tệp được tính **trước khi cắt ngân sách token** (để không làm sai lệch tín hiệu định tuyến khi `max_tokens` nhỏ):

$$\text{cross\_file\_complexity} = |\mathcal{C}_{\text{cross}}| + |\mathcal{E}_{\text{ext}}|$$

Trong đó:
- $\mathcal{C}_{\text{cross}}$ là tập các callee duy nhất trong đồ thị lời gọi `max_hops` bước có `file_path != target.file_path`.
- $\mathcal{E}_{\text{ext}}$ là tập các phụ thuộc ngoài/cần mock được tham chiếu trực tiếp trong hàm đích, bao gồm: (a) thư viện bên thứ ba (không thuộc repo và không nằm trong `sys.stdlib_module_names`) và (b) các module stdlib có hiệu ứng phụ/I/O thường cần mock khi viết unit test (ví dụ: `os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, ...). Các module thuần kiểu/toán học (`typing`, `collections.abc`, `math`, `__future__`, ...) không bị cộng vào $\mathcal{E}_{\text{ext}}$.

## Phương án đã cân nhắc
| Phương án | Ưu | Nhược |
|---|---|---|
| Python `ast` chuẩn + `RepoSymbolIndex` tự xây (chọn) | 0 phụ thuộc ngoài, chạy nhanh, kiểm soát toàn bộ logic relative import / re-export / complexity, dễ bảo trì & kiểm thử | Không theo dõi được dynamic dispatch lúc runtime |
| `tree-sitter-python` | Chịu lỗi cú pháp tốt hơn, đa ngôn ngữ | Thêm phụ thuộc native C, vẫn phải tự viết toàn bộ symbol resolution và import graph |
| `pycg` / `jedi` | Phân tích kiểu và call-graph sâu hơn | Chậm trên repo lớn, phụ thuộc nặng, một số phiên bản cũ không tương thích tốt Python 3.12 |
| Dynamic tracing (`sys.settrace`) | Bắt được dynamic dispatch thực tế | Cần bộ test có sẵn để chạy (mâu thuẫn vì ta đang *sinh* test), rủi ro side-effect |

## Hệ quả
- **Tích cực:** Module `slicer/` không thêm bất kỳ phụ thuộc nào ngoài stdlib, chạy trong vài mili-giây trên dự án nhỏ/vừa, hỗ trợ đầy đủ ablation C1 (`CallGraphSlicer` vs `WholeFileSlicer`), và cung cấp trực tiếp `cross_file_complexity` cho bộ định tuyến C3.
- **Tiêu cực / giới hạn (Python dynamic dispatch):**
  - Phân tích AST tĩnh không thể giải quyết các lời gọi động như `getattr(obj, name)()`, `eval`/`exec`, monkey-patching lúc runtime, duck typing không có type annotation, hoặc hàm trả về từ closure/factory phức tạp.
  - Khi không giải được một callee động, slicer bỏ qua an toàn (precision cao hơn recall) thay vì đoán sai; phần thiếu ngữ cảnh sẽ được vòng lặp phản hồi lỗi thực thi + leo thang lên LLM (C3) bù đắp.

## Ảnh hưởng tới paper / đề án
- **Paper (Section Approach — C1 & Threats to Validity):** Trình bày thuật toán giải relative import/`__init__.py` re-export, cơ chế cắt ngân sách token ưu tiên theo hop, và công thức `cross_file_complexity` kết nối C1→C3; nêu rõ giới hạn phân tích tĩnh với Python dynamic dispatch trong *Threats to Validity (Construct/Internal)*.
- **Đề án (Chương Thiết kế hệ thống & Cài đặt):** Minh họa luồng dữ liệu `RepoSymbolIndex` → `CallGraphSlicer` → `CodeContext` và bảng ablation C1 (`sliced` vs `whole_file`).
