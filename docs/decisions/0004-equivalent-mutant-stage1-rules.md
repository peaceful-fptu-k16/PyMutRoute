# ADR 0004 — Bộ luật tĩnh AST Tầng 1 lọc Equivalent Mutant cho Python (C2 Stage 1)

- **Ngày:** 2026-11-28
- **Trạng thái:** Chấp nhận
- **Task liên quan:** P2.6

## Bối cảnh
Trong kiểm thử đột biến (mutation testing), các *equivalent mutant* (đột biến giữ nguyên ngữ nghĩa quan sát được của chương trình) không thể bị tiêu diệt bởi bất kỳ bộ kiểm thử hợp lệ nào. Nếu đưa trực tiếp vào vòng lặp agent sinh kiểm thử, chúng gây lãng phí vòng lặp sửa lỗi, kích hoạt leo thang giả từ SLM lên LLM (làm tăng chi phí ở C3) và làm sai lệch mutation score.

Trong hệ sinh thái C/C++/Java, kỹ thuật **TCE (Trivial Compiler Equivalence)** so sánh bytecode/mã máy sau tối ưu hóa của trình biên dịch (`gcc -O2`, `javac`) để loại bỏ nhanh các *trivial equivalent mutant*. Tuy nhiên, đối với **Python** (ngôn ngữ thông dịch, định kiểu động, trình biên dịch CPython bytecode không thực hiện tối ưu hóa biểu thức/kiểu mạnh như LLVM/GCC), TCE truyền thống không thể áp dụng trực tiếp.

Đồng thời, công cụ `mutmut 3.8.1` có sẵn tùy chọn `mutate_only_covered_lines = true` (lọc bỏ các dòng chưa từng được bộ test chạy qua). Đây là **tối ưu hóa tầng hạ tầng** giúp thu hẹp không gian sinh đột biến, **không phải** bộ lọc tương đương ngữ nghĩa (một dòng chưa được phủ không đồng nghĩa với đột biến tương đương, và ngược lại nhiều đột biến tương đương nằm ngay trên các dòng đã được phủ). Do đó, cần tách bạch hoàn toàn hai lớp này trong kiến trúc và báo cáo khoa học.

## Quyết định
1. **Phân tách rạch ròi giữa hạ tầng Coverage Mask và Đóng góp C2 Tầng 1:**
   - **Tầng hạ tầng (`src/pymutroute/mutation/engine.py` — `MutmutEngine`):** Bọc `mutmut` trong subprocess có timeout, tự dọn cache `mutants/` cũ, cấu hình `mutate_only_covered_lines` (bật/tắt qua tham số `covered_only`), giữ nguyên `pyproject.toml` gốc của dự án đích, và trích xuất danh sách surviving mutants kèm diff, số dòng và toán tử đột biến.
   - **Đóng góp C2 Tầng 1 (`src/pymutroute/mutation/stage1_rules.py` — `AstEquivalenceFilter`):** Bộ lọc tĩnh thuần AST Python (`ast.parse` + chuẩn hóa/tỉa cây AST), hoạt động theo nguyên tắc **precision-first (bảo thủ tối đa)** nhằm tránh false positive (tuyệt đối không loại nhầm đột biến có khả năng bị tiêu diệt). Mọi kết luận tương đương từ Tầng 1 có `stage = "stage1_ast"`, `confidence = 1.0`, kèm lý do ghi rõ tên luật.

2. **Tập 5 luật AST đặc thù Python trong `AstEquivalenceFilter`:**
   - **Rule 1 — `docstring_or_comment_only`:** Chuẩn hóa AST sau khi loại bỏ docstring (câu lệnh `ast.Expr(ast.Constant(str))` đầu tiên trong thân `Module`, `ClassDef`, `FunctionDef`, `AsyncFunctionDef`). Nếu AST chuẩn hóa giống hệt nhau (bao gồm thay đổi chỉ ở comment/khoảng trắng hoặc chuỗi docstring) → tương đương. Bỏ qua một cách bảo thủ nếu mã nguồn có tham chiếu `__doc__`.
   - **Rule 2 — `type_annotation_only`:** Chuẩn hóa AST sau khi loại bỏ `arg.annotation`, `FunctionDef.returns`/`AsyncFunctionDef.returns` và `AnnAssign.annotation` (giữ nguyên giá trị mặc định của tham số và giá trị gán của `AnnAssign`). Nếu AST còn lại giống hệt nhau → tương đương. Bỏ qua một cách bảo thủ nếu mã nguồn có sử dụng `get_type_hints` hoặc `__annotations__`.
   - **Rule 3 — `dead_code_branch`:** Tỉa các nhánh chết tĩnh trên AST gồm thân `if False:`, thân `if TYPE_CHECKING:` / `if typing.TYPE_CHECKING:`, nhánh `else` của `if True:`, và mọi câu lệnh đứng sau `return` hoặc `raise` vô điều kiện trong cùng một khối lệnh. Nếu AST sau khi tỉa giống hệt nhau → tương đương. (Đột biến ngay trên điều kiện `if False:` → `if True:` hoặc trên chính câu lệnh `return` không bị tỉa nên không bao giờ bị lọc nhầm.)
   - **Rule 4 — `logging_or_debug_string`:** Chuẩn hóa phần chuỗi tĩnh (kể cả phần chữ tĩnh trong f-string, giữ nguyên mọi biểu thức `{expr}` và các đối số khác) bên trong lệnh `logger.debug(...)` / `logging.debug(...)`. Mặc định bảo thủ chỉ áp dụng cho mức `debug`; hỗ trợ tùy chọn bật thêm `warnings.warn(...)` qua cờ `include_warnings=True`. Không áp dụng cho `info`/`warning`/`error` hay khi đối số không phải chuỗi bị thay đổi.
   - **Rule 5 — `algebraic_identity` (bảo toàn kiểu dữ liệu Python):** Chỉ chấp nhận các đồng nhất thức chắc chắn bảo toàn **cả giá trị lẫn kiểu dữ liệu runtime** trong Python:
     - `x + 0` ↔ `x - 0` (chỉ khi hằng số vế phải là `int` `0`, không phải `0.0` hay `False`; và không áp dụng cho `0 + x` ↔ `0 - x`).
     - `a == b` ↔ `b == a` và `a != b` ↔ `b != a` chỉ khi cả `a` và `b` là biểu thức thuần (side-effect-free, không chứa lời gọi hàm/biểu thức gán `:=`).
     - `range(0, n)` ↔ `range(n)` (với đúng 2 đối số và đối số đầu là `int` `0`).
     - `not (not expr)` ↔ `expr` **chỉ khi** `expr` chắc chắn trả về `bool` (biểu thức so sánh, `not ...`, hằng `True`/`False`, `bool(...)`), và `not (not x)` ↔ `bool(x)` cho biểu thức tổng quát.
     - **Lý do KHÔNG gom `x * 1` ↔ `x / 1` (và `x * 1` ↔ `x // 1`):** Trong Python 3, phép chia `/` luôn trả về `float` ngay cả khi toán hạng là `int` (`3 * 1 == 3` kiểu `int` khác với `3 / 1 == 3.0` kiểu `float`), làm thay đổi kết quả `isinstance(..., int)`, `repr()`, định dạng chuỗi, và gây mất độ chính xác với số nguyên lớn (`int` có độ chính xác tùy ý còn `float` bị giới hạn IEEE-754 53-bit). Tương tự, `x // 1` làm cắt cụt phần thập phân nếu `x` là `float` (`3.5 // 1 == 3.0 != 3.5`). Tương tự, `not (not x)` ↔ `x` bị loại trừ khi `x` không chắc là `bool` vì `not (not 5)` trả về `True` chứ không phải `5`.

3. **Hỗ trợ Ablation (RQ3):**
   - Cung cấp `NoOpEquivalenceFilter` (trả về `is_equivalent=False, stage="none", confidence=0.0`) cài đặt cùng `EquivalenceFilter` Protocol để tắt sạch Tầng 1 khi cấu hình `eq_filter.stage1_enabled = False` theo đúng Strategy Pattern.

## Phương án đã cân nhắc
| Phương án | Ưu | Nhược |
|---|---|---|
| 5 luật tĩnh AST bảo thủ (chọn) | Chi phí \$0, tốc độ <1 ms/mutant, hoàn toàn tất định, không phụ thuộc trình biên dịch ngoài, precision rất cao, dễ chứng minh tính đúng kiểu Python | Recall giới hạn ở *trivial equivalent mutants*; các trường hợp ngữ nghĩa phức tạp vẫn cần Tầng 2 (SLM) |
| So sánh bytecode Python (`compile` + `dis`) mô phỏng TCE | Đơn giản về khái niệm | CPython ít tối ưu hóa biểu thức nên hầu như chỉ bắt được comment/whitespace; không bắt được `type_annotation_only`, `logging_or_debug_string`, hay `range(0, n) ↔ range(n)` |
| Đẩy toàn bộ surviving mutants sang SLM Tầng 2 | Không cần viết luật AST | Tốn token/latency cho các trường hợp tầm thường (docstring, type hint, dead branch), giảm hiệu quả chi phí ở RQ2 |
| Gộp `mutate_only_covered_lines` vào C2 Tầng 1 | Mô tả đơn giản hơn | Sai bản chất khoa học, dễ bị reviewer phản biện vì `mutate_only_covered_lines` là tính năng có sẵn của `mutmut` |

## Hệ quả
- **Tích cực:** Loại bỏ tức thì các *trivial equivalent mutants* đặc thù Python với chi phí \$0 và độ chính xác bảo thủ, giảm tải cho SLM ở C2 Tầng 2 và tránh leo thang giả ở C3; dễ kiểm thử đơn vị cả positive lẫn negative cases.
- **Tiêu cực / giới hạn cần ghi nhận:** Các dự án dùng `pytest` `caplog` để kiểm tra chính xác nội dung chuỗi `logger.debug(...)` hoặc các lớp tùy biến nạp chồng `__add__`/`__sub__` bất đối xứng với `0` là các ngoại lệ biên; đã giảm thiểu bằng việc đặt mặc định bảo thủ và cho phép tắt qua `eq_filter.stage1_enabled = False`.

## Ảnh hưởng tới paper / đề án
- **Paper — Section Approach (C2: Two-Stage Equivalent Mutant Filter):** Trình bày rõ vai trò thay thế TCE cho Python bằng 5 luật AST bảo toàn kiểu ở Tầng 1, tách biệt hoàn toàn khỏi cấu hình hạ tầng `mutate_only_covered_lines` của `mutmut`.
- **Paper — Section Threats to Validity:** Nêu rõ giả định bảo thủ của Rule 1 (`__doc__`), Rule 2 (`get_type_hints`), Rule 4 (`caplog`) và lý do loại trừ `x * 1 ↔ x / 1`.
- **Đề án Thạc sĩ (Chương Thiết kế hệ thống & Cơ sở lý thuyết):** Bổ sung bảng 5 luật AST kèm ví dụ positive/negative và sơ đồ luồng `MutmutEngine` → `AstEquivalenceFilter` (Stage 1) → SLM Classifier (Stage 2).
