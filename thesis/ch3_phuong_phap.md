# Chương 3: Phương pháp đề xuất PyMutRoute

Chương này trình bày chi tiết thiết kế thuật toán và cơ sở kỹ thuật của ba đóng góp khoa học cốt lõi trong **PyMutRoute**: (1) cross-file context slicing dựa trên AST và call graph theo ngân sách token (**C1**), (2) bộ lọc equivalent mutant hai tầng đặc thù cho Python bảo toàn kiểu dữ liệu kèm bốn Hard Non-Equivalent Veto Guards và prompt *counterexample-first* (**C2**), và (3) cơ chế cascaded routing SLM→LLM dẫn hướng thực thi kết hợp bảo vệ ngân sách USD cùng tùy chọn bộ tiền định tuyến *Tri-Zone XGBoost* (**C3**). Hai mục cuối chương trình bày bộ máy thực thi song song giúp tăng thông lượng mạnh mẽ và phân tích tính cộng hưởng chặt (*tight synergy*) giữa C1, C2 và C3.

---

## 3.1. Tổng quan quy trình xử lý hai pha của PyMutRoute

Với mỗi symbol mục tiêu $s$ (hàm hoặc phương thức) thuộc gói nguồn $P$ của một dự án Python đa tệp $R$, hệ thống thực hiện một vòng lặp hai pha do `TestGenAgent` điều phối:

- **Bước tiền xử lý (C1):** `CallGraphSlicer` lập chỉ mục toàn repository bằng `RepoSymbolIndex`, phân giải các khai báo `import` cùng call graph 1–2 bước quanh $s$, đóng gói `CodeContext` trong ngân sách `max_context_tokens` (mặc định 4.096 token) và tính chỉ số độ phức tạp phụ thuộc liên tệp `cross_file_complexity` ($\sigma$) trước khi cắt ngân sách.
- **Pha A — Sinh kiểm thử, sửa lỗi và lấp đầy độ phủ:** Lặp tối đa `max_rounds` vòng (mặc định 6). Tại mỗi vòng, bộ định tuyến C3 chọn `Tier.SLM` hoặc `Tier.LLM` dựa trên state snapshot hiện thời `TaskState`. Sau khi trích xuất mã Python và kiểm tra cú pháp tĩnh bằng `ast.parse`, test suite được chạy trong sandbox `PytestSandboxRunner` (thu hẹp phạm vi đo độ phủ ở mức symbol mục tiêu). Nếu phát sinh lỗi (`SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`), bộ đếm `consecutive_failures` tăng lên và thông báo lỗi được phản hồi vào repair prompt. Khi bộ test pass, hệ thống cập nhật phiên bản tốt nhất `best_test_code` theo thứ tự ưu tiên `(symbol_line_cov, pkg_line_cov, pkg_branch_cov)`, đặt lại `consecutive_failures = 0`, và áp dụng adaptive early stopping khi độ phủ mục tiêu `target_coverage_pct` (90%) đạt ngưỡng hoặc hai vòng pass liên tiếp tăng dưới 1,0 đpt.
- **Pha B — Mutation testing, lọc tương đương C2 và batch mutant killing:** Khi Pha A tạo được bộ test pass, `MutmutEngine` (chạy bên trong `MutationSession` cô lập) kích hoạt `mutmut` với cờ tầng hạ tầng `covered_only = True` để sinh mutant trên các dòng đã phủ. Các surviving mutant thuộc phạm vi dòng của $s$ đi qua `CachedEquivalenceFilter` bọc `TwoStageEquivalenceFilter` (**C2**). Chỉ những actionable mutant mới được gom lô (`B=3`) đưa vào vòng lặp kill mutant (tối đa $\max(2, m+1)$ lượt cho mỗi mục tiêu). Một test suite ứng viên $t'$ chỉ được chấp nhận thay thế $t^\star$ khi thỏa mãn đồng thời ba điều kiện: (i) pass toàn bộ trên `pytest`, (ii) tiêu diệt được ít nhất một target mutant và giảm thực sự tổng số surviving mutant, và (iii) không gây coverage regression.

```mermaid
flowchart LR
    C1 --> PhaseA --> PhaseB
```

---

## 3.2. Đóng góp C1: Context slicing AST và call graph

### 3.2.1. Mục tiêu thiết kế

Trên các dự án Python đa tệp, chiến lược chỉ trích thân hàm đích khiến mô hình thiếu định nghĩa của các hàm hoặc lớp được gọi từ tệp khác, dẫn đến lỗi `ImportError`, sai chữ ký tham số hoặc mocking sai hành vi `[cite: wang2026multifiletest]`. Ngược lại, đưa toàn bộ tệp nguồn hay toàn bộ repository vào prompt vừa gây lãng phí token nghiêm trọng, vừa làm suy giảm độ chính xác của SLM 7B do loãng ngữ cảnh. Theo quyết định kiến trúc **ADR-0003**, C1 được xây dựng thuần trên mô-đun chuẩn `ast` của Python (không cần phụ thuộc ngoài, tốc độ mức mili-giây) với hai lớp lõi `RepoSymbolIndex` và `CallGraphSlicer` (cùng `WholeFileSlicer` phục vụ nhánh ablation *w/o C1*).

### 3.2.2. Phân giải Relative Import và Re-export liên tệp

`RepoSymbolIndex` duyệt toàn bộ cây thư mục dự án (hỗ trợ cả bố cục phẳng và `src/`, loại trừ `.venv`, `__pycache__`, `.git`, `build`, `dist`), ánh xạ từng tệp `.py` sang tên mô-đun dạng chấm `module_name` và cờ gói `is_package = (file_path.name == "__init__.py")`. Quá trình phân giải symbol liên tệp gồm ba cơ chế:

1. **Phân giải relative import:** Với nút `ast.ImportFrom` có mức tương đối $\ell = \text{node.level} > 0$, hệ thống xác định tiền tố gói `pkg_parts` (lấy toàn bộ `module_name.split(".")` nếu `is_package`, ngược lại bỏ thành phần cuối), lùi $\ell - 1$ cấp để thu được `base_parts = pkg_parts[:len(pkg_parts) - (level - 1)]`, rồi ghép thêm `node.module` (nếu có) để tạo tên mô-đun đích chuẩn hóa.
2. **Phân giải chuỗi re-export qua `__init__.py` có chống vòng lặp:** Hàm `resolve_symbol(module_name, attr_name, _seen)` tra cứu theo ba bước: (i) tìm định nghĩa trực tiếp trong `mod.symbols[attr_name]`, (ii) nếu chưa thấy thì lần theo ràng buộc `mod.bindings[attr_name]` và đệ quy sang `(binding.target_module, binding.imported_attr)`, (iii) nếu vẫn chưa thấy thì duyệt các mô-đun trong `mod.star_imports` (`from ... import *`). Tập `_seen` ngăn chặn triệt để đệ quy vô hạn khi dự án tồn tại circular import.
3. **Phân giải điểm gọi hàm và duyệt BFS theo bước (`max_hops`):** Trích xuất lời gọi từ `ast.Call`, decorator và lớp cha — hỗ trợ các mẫu gọi phổ biến trong Python: `func()`, `self.method()` / `cls.method()`, `ClassName.method()`, biến cục bộ có type annotation hoặc khởi tạo trực tiếp (`x: Foo; x.bar()`), bí danh mô-đun (`import pkg.ops as ops; ops.add()`), và đường dẫn đầy đủ (`pkg.ops.add()`). Call graph được mở rộng theo chiều rộng (BFS) tối đa `max_hops = 2` bước.

### 3.2.3. Đóng gói theo ngân sách token và độ phức tạp liên tệp

Hệ thống sử dụng hàm ước lượng token tất định, không phụ thuộc tokenizer ngoài:
$$\widehat{\text{tok}}(x) = \begin{cases} 0, & \text{nếu } x = \varepsilon \\ \max\left(1, \lfloor |x| / 4 \rfloor\right), & \text{ngược lại} \end{cases}$$

Ngân sách `max_tokens` (mặc định 4.096) được phân bổ theo ba mức ưu tiên chặt chẽ:
1. **Mã nguồn hàm đích (`target_source`):** Bắt buộc đưa vào đầu tiên; chỉ cắt ở ranh giới dòng kèm chú thích `# ... [truncated]` khi bản thân hàm đích vượt quá `max_tokens`.
2. **Các câu lệnh `import` liên quan:** Luôn bảo toàn `from __future__ import ...` và các câu lệnh `import` có định danh được tham chiếu thực sự trong AST của hàm đích.
3. **Các hàm được gọi (`callee_sources`) theo thứ tự BFS (hop 1 trước hop 2):** Nếu hàm được gọi dài $\le 12$ dòng và còn đủ ngân sách thì giữ nguyên toàn thân; nếu dài hơn hoặc vượt ngân sách còn lại thì nén xuống chỉ gồm chữ ký hàm, type annotation, docstring và thân rút gọn `...`; nếu vẫn vượt ngân sách thì bỏ qua an toàn.

Đặc biệt, **trước khi thực hiện bất kỳ thao tác cắt giảm ngân sách nào**, C1 tính chỉ số `cross_file_complexity` làm tín hiệu cấu trúc đầu vào cho ngưỡng $T$ của bộ định tuyến C3:

$$\text{cross\_file\_complexity}(s) = \left|\mathcal{C}_{\text{cross}}(s)\right| + \left|\mathcal{E}_{\text{ext}}(s)\right|$$

trong đó $\mathcal{C}_{\text{cross}}(s)$ là tập các hàm được gọi duy nhất trong phạm vi `max_hops` nằm ở tệp khác với tệp chứa $s$, còn $\mathcal{E}_{\text{ext}}(s)$ là tập các phụ thuộc ngoài hoặc mô-đun thư viện chuẩn có hiệu ứng phụ/I/O cần mocking (`os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, ... — loại trừ các mô-đun thuần kiểu hoặc toán học như `typing`, `collections.abc`, `math`, `__future__`).

*Giới hạn kỹ thuật được ghi nhận:* Phân tích AST tĩnh không giải quyết được dynamic dispatch như `getattr(obj, name)()`, `eval`/`exec` hay *monkey-patching*. Khi không chắc chắn, C1 bỏ qua an toàn (ưu tiên độ chính xác hơn độ phủ) và để vòng lặp phản hồi lỗi thực thi cùng cơ chế escalation C3 bù đắp.

---

## 3.3. Đóng góp C2: Bộ lọc equivalent mutant hai tầng

### 3.3.1. Phân tách Coverage-Masked Mutation và bộ lọc C2

Một điểm thường bị nhầm lẫn trong mutation testing là vai trò của tùy chọn `mutate_only_covered_lines = true` có sẵn trong `mutmut 3.8.1`. Theo **ADR-0004**, PyMutRoute tách bạch rõ hai lớp độc lập:
- **Tầng hạ tầng (`MutmutEngine`):** Kích hoạt `mutate_only_covered_lines = true` để thu hẹp không gian sinh đột biến về đúng các dòng đã có kiểm thử đi qua, giúp cắt giảm thời gian thực thi (giảm 32%–46% số mutant cần chạy). Tuy nhiên, trên những dòng đã phủ vẫn tồn tại nhiều equivalent mutant.
- **Đóng góp khoa học C2 (`TwoStageEquivalenceFilter`):** Phân loại ngữ nghĩa các surviving mutant trên dòng đã phủ theo nguyên tắc **ưu tiên độ chính xác (*precision-first*)** — hạn chế tối đa false positive (FP) để không loại nhầm các mutant có thể bị tiêu diệt.

### 3.3.2. Tầng 1: Sáu luật tĩnh AST/Bytecode TCE và bốn Hard Non-Equivalent Veto Guards

Trong C/C++, kỹ thuật kinh điển *Trivial Compiler Equivalence* (TCE) `[cite: papadakis2015tce]` so sánh object code sau tối ưu hóa của trình biên dịch. Đối với Python (ngôn ngữ thông dịch, định kiểu động, CPython ít tối ưu hóa biểu thức lúc biên dịch sang bytecode), TCE thuần túy có phạm vi bao phủ hẹp. Tầng 1 (`AstEquivalenceFilter`) đảm nhiệm vai trò lọc tĩnh chi phí \$0 bằng **năm luật chuẩn hóa và tỉa cây AST bảo toàn kiểu**, **Luật 6 Bytecode TCE** (tốc độ dưới 1 mili-giây/đột biến, `confidence = 1.0`), kết hợp **bốn Hard Non-Equivalent Veto Guards** (`check_non_equivalent_veto`) nhằm chặn cứng các đột biến chắc chắn *killable* trước khi chạm tới Tầng 2 (Bảng 3.1).

**Bảng 3.1:** Luật AST/Bytecode TCE và Hard Veto Guards ở Tầng 1 bộ lọc C2.

| STT | Tên luật / Veto Guard | Cơ chế chuẩn hóa, tỉa cây AST hoặc chặn cứng | Điều kiện bảo thủ (tránh loại nhầm) |
| :-: | :--- | :--- | :--- |
| 1 | `docstring_or_comment_only` | Loại bỏ nút `ast.Expr(ast.Constant(str))` đầu tiên trong thân `Module`, `ClassDef`, `FunctionDef`, `AsyncFunctionDef` rồi so sánh AST chuẩn hóa (bắt cả sửa chú thích và khoảng trắng). | Tắt tự động nếu mã nguồn có tham chiếu thuộc tính `__doc__`. |
| 2 | `type_annotation_only` | Loại bỏ `arg.annotation`, `returns` và `AnnAssign.annotation` (giữ nguyên giá trị mặc định và biểu thức gán) rồi so sánh AST. | Tắt tự động nếu mã nguồn có dùng `get_type_hints` hoặc `__annotations__`. |
| 3 | `dead_code_branch` | Tỉa thân `if False:`, thân `if [typing.]TYPE_CHECKING:`, nhánh `else` của `if True:`, và mọi câu lệnh đứng sau `return`/`raise` vô điều kiện trong cùng khối. | Đột biến nằm ngay trên điều kiện `if False:` → `if True:` hoặc trên chính câu lệnh `return` không bị tỉa. |
| 4 | `logging_or_debug_string` | Chuẩn hóa phần chuỗi hằng tĩnh (giữ nguyên mọi biểu thức `{expr}` và đối số khác) bên trong `logger.debug(...)` hoặc `logging.debug(...)`. | Mặc định chỉ áp dụng mức `debug`; không áp dụng cho `info`, `warning` hay `error`. |
| 5 | `algebraic_identity` | Khớp đồng nhất thức bảo toàn **cả giá trị lẫn kiểu runtime**: `x + 0` $\leftrightarrow$ `x - 0` (chỉ `int` `0`), `a == b` $\leftrightarrow$ `b == a`, `a != b` $\leftrightarrow$ `b != a` (thuần túy không hiệu ứng phụ), `range(0, n)` $\leftrightarrow$ `range(n)`, và `not (not e)` $\leftrightarrow$ `e` (khi `e` chắc chắn là `bool`). | Loại trừ nghiêm ngặt các phép đổi kiểu như `x * 1` $\leftrightarrow$ `x / 1`, `x // 1` hay `not (not x)` tổng quát. |
| 6 | `bytecode_tce` | Biên dịch cặp câu lệnh gốc và đột biến bằng `compile()` rồi đối chiếu hằng số và mã lệnh CPython bytecode chuẩn hóa (loại trừ số dòng). | Chỉ lọc khi đối tượng mã bytecode tương đương hoàn toàn; lỗi biên dịch trả về không kết luận. |
| V1–V4 | `check_non_equivalent_veto` | Bốn veto guard tất định gắn nhãn **killable ngay lập tức**: (V1) đột biến chuỗi thông báo `raise` có thể quan sát qua `pytest.raises(..., match=...)`; (V2) giá trị tham số mặc định; (V3) khóa từ điển hoặc chuỗi hằng nghiệp vụ; (V4) hoán đổi giá trị với `None`. | Ngăn chặn các dương tính giả nghiêm trọng ở Tầng 2 SLM mà không bao giờ phủ quyết equivalent mutant thật. |

**Lý do bắt buộc bảo toàn kiểu dữ liệu ở Luật 5 (`algebraic_identity`):**
- **Loại trừ `x * 1` $\leftrightarrow$ `x / 1`:** Trong Python 3, toán tử chia `/` luôn trả về `float` ngay cả khi toán hạng là `int` (`3 * 1 == 3` thuộc `int`, còn `3 / 1 == 3.0` thuộc `float`), phá vỡ kiểm tra `isinstance(..., int)`, kết quả `repr()` và làm mất độ chính xác trên số nguyên lớn (IEEE-754 chỉ có 53 bit mantissa).
- **Loại trừ `x * 1` $\leftrightarrow$ `x // 1`:** Phép chia nguyên `//` làm cắt cụt phần thập phân khi `x` là số thực (`3.5 // 1 == 3.0 != 3.5`).
- **Loại trừ `not (not x)` $\leftrightarrow$ `x` với biểu thức tổng quát:** Với `x = 5`, `not (not 5)` trả về `True` thay vì `5`, nên chỉ cho phép rút gọn khi `x` chắc chắn trả về `bool` (so sánh, `not ...`, `True`/`False`, `bool(...)`).

### 3.3.3. Tầng 2: Bộ phân loại ngữ nghĩa SLM *counterexample-first*

`TwoStageEquivalenceFilter` vận hành theo cơ chế **short-circuit**: nếu Tầng 1 kết luận tương đương hoặc bất kỳ veto guard V1–V4 nào kích hoạt, kết quả được trả về ngay ở chi phí \$0 mà không gọi SLM. Chỉ những đột biến chưa phân định ở Tầng 1 mới được chuyển tới Tầng 2 (`SlmEquivalenceFilter`):
- **Đầu vào:** Tệp nguồn, số dòng, dòng gốc, dòng đột biến, mutation operator, diff và đoạn mã ngữ cảnh từ C1 (giới hạn tới 2.000 ký tự).
- **Prompt *counterexample-first* và cấu hình suy luận:** Gọi Tầng 1 SLM tại `temperature = 0.0`, yêu cầu mô hình **nỗ lực tìm một counterexample phân biệt hành vi** giữa mã gốc và mã đột biến trước khi kết luận, trả về duy nhất một đối tượng JSON chặt: `{"equivalent": bool, "confidence": float, "counterexample_found": bool, "reason": str}`.
- **Quy tắc quyết định bảo thủ và memoization:** Trả về `is_equivalent = True` **khi và chỉ khi** JSON hợp lệ, `equivalent is True`, `counterexample_found is False`, và `confidence` là số thực hữu hạn thỏa mãn `confidence >= 0.85` (hỗ trợ tùy chọn `self_consistency_passes`). Mọi lỗi parse JSON, giá trị `NaN`/`Infinity`, hoặc lỗi mạng đều mặc định trả về `False` (killable). Phán quyết được memoize an toàn luồng theo mã băm SHA-256 qua `CachedEquivalenceFilter`.

---

## 3.4. Đóng góp C3: Cascaded routing, bảo vệ ngân sách và Tri-Zone XGBoost

### 3.4.1. Chính sách định tuyến tất định và ba ngưỡng $(k, m, T)$

Khác với các hệ thống định tuyến NLP phải dựa vào cơ chế noisy self-verification (*AutoMix* `[cite: aggarwal2024automix]`) hoặc phải huấn luyện value model trên dữ liệu quỹ đạo tốn kém (*SWE-Router* `[cite: son2026swerouter]`), PyMutRoute khai thác trực tiếp tín hiệu thực thi xác định từ `pytest` và `mutmut`. Theo **ADR-0005**, chính sách định tuyến `CascadedPolicy` là hàm thuần, tất định nhận snapshot bất biến `TaskState` $= (f_{\text{fail}}, r_{\text{mut}}, \sigma, c)$ và trả về `RoutingDecision(tier, escalated, reason, trigger)`:

$$\text{tier}^\star(\text{state}) = \begin{cases} \text{LLM}\ (\texttt{fail\_rounds\_exceeded}), & \text{nếu } f_{\text{fail}} \ge k \\ \text{LLM}\ (\texttt{stubborn\_mutant}), & \text{ngược lại nếu } r_{\text{mut}} \ge m \\ \text{LLM}\ (\texttt{cross\_file\_complexity}), & \text{ngược lại nếu } \sigma \ge T \\ \text{SLM}\ (\texttt{default\_slm}), & \text{trường hợp còn lại} \end{cases}$$

với bộ tham số mặc định $(k, m, T) = (2, 1, 5)$. Thứ tự ưu tiên $k > m > T$ phản ánh mức độ khẩn cấp của từng tín hiệu: lỗi thực thi liên tiếp ($k$) làm tắc nghẽn toàn bộ pipeline (không thể đo độ phủ hay đột biến); tiếp đến là stubborn mutant ($m$) thể hiện bằng chứng thực thi động sau khi test suite đã pass; cuối cùng là độ phức tạp cấu trúc liên tệp ($T$) cho phép escalate chủ động ngay từ vòng đầu.

### 3.4.2. Bảng chân trị định tuyến và cơ chế Budget Guard hai lớp

Để bảo đảm tính kiểm chứng chặt chẽ và khống chế tuyệt đối chi phí trong trần ngân sách $C_{\max}$ (`budget.max_cost_usd`), Bảng 3.2 liệt kê đầy đủ bảng chân trị quyết định cho cả 8 tổ hợp điều kiện $(f_{\text{fail}} \ge k,\ r_{\text{mut}} \ge m,\ \sigma \ge T)$ dưới hai trạng thái ngân sách: còn ngân sách ($c < C_{\max}$) và đã chạm trần ngân sách ($c \ge C_{\max}$).

**Bảng 3.2:** Bảng chân trị định tuyến của `CascadedPolicy` và Budget Guard.

| $f_{\text{fail}} \ge k$ | $r_{\text{mut}} \ge m$ | $\sigma \ge T$ | Khi còn ngân sách ($c < C_{\max}$) | Khi chạm trần ngân sách ($c \ge C_{\max}$) |
| :-: | :-: | :-: | :--- | :--- |
| 0 | 0 | 0 | `Tier.SLM` (`default_slm`, `escalated=False`) | `Tier.SLM` (`default_slm`, `escalated=False`) |
| 0 | 0 | 1 | `Tier.LLM` (`cross_file_complexity`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 0 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 1 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |

Khi chính sách vốn đã chọn `Tier.SLM` (`default_slm`), cơ chế **Budget Guard** không ghi đè nhãn thành `budget_cap_downgrade`, giúp thống kê phân bổ tín hiệu escalation cho RQ2 và RQ3 phản ánh đúng thực tế. Song song với `CascadedPolicy`, hệ thống cung cấp hai chính sách đối chứng thông qua Strategy Pattern: `SlmOnlyPolicy` (`forced_slm` cho cấu hình *Pure-SLM*) và `LlmOnlyPolicy` (`forced_llm` cho cấu hình *Pure-LLM*, vẫn được bảo vệ bởi Budget Guard).

### 3.4.3. Tùy chọn bộ tiền định tuyến dự đoán *Tri-Zone XGBoost*

Đối với các kịch bản triển khai ưu tiên tối thiểu hóa thời gian chờ SLM cục bộ ở Vòng 0 mà vẫn duy trì Mutation Score tiệm cận `Pure-LLM`, PyMutRoute cung cấp tùy chọn **`PredictiveRouterPolicy`**. Mô-đun sử dụng ensemble cây quyết định XGBoost tuần tự hóa dạng JSON (`JsonTreeEnsemble`) được huấn luyện bằng kiểm chứng chéo **Leave-One-Family-Out (LOFO) lồng nhau 7 fold** trên 14 đặc trưng AST tĩnh trích xuất từ C1 (như `loc`, `cross_file_complexity`, số nhánh, vòng lặp, ngoại lệ, decorator và cờ `async`, không đọc đĩa trong `decide()`). Xác suất dự đoán đã hiệu chỉnh Platt được phân vùng qua hai ngưỡng $(\tau_{\text{low}}, \tau_{\text{high}}) = (0{,}85;\ 0{,}92)$ thành ba miền:
- **Zone 1 ($p < \tau_{\text{low}}$):** Giao nhanh cho Tầng 1 SLM xử lý bản nháp đầu tiên.
- **Zone 2 ($\tau_{\text{low}} \le p < \tau_{\text{high}}$):** Kích hoạt cascaded routing C3 bảo thủ chuẩn mực.
- **Zone 3 ($p \ge \tau_{\text{high}}$):** Bỏ qua Vòng 0 SLM, chuyển thẳng lên Tầng 2 LLM.

---

## 3.5. Bộ máy thực thi song song và tối ưu thông lượng

Nhằm loại bỏ các nút thắt tuần tự trong sinh test dẫn hướng bởi kiểm thử đột biến mà không làm thay đổi ngữ nghĩa lõi C1–C2–C3, PyMutRoute tích hợp bốn đòn bẩy ở tầng bộ máy thực thi:

1. **Song song hóa cấp symbol có giới hạn (`W=6`) và shared caching:** `pipeline.py` thực thi đồng thời các symbol độc lập bằng `ThreadPoolExecutor` (`W=6` luồng), kiểm soát bằng semaphore riêng cho từng tầng mô hình (khớp `OLLAMA_NUM_PARALLEL=6`), kết nối HTTP *keep-alive*, khử trùng lặp symbol mục tiêu, thu hẹp phạm vi đo độ phủ Pha A ở mức symbol và dùng `CachedEquivalenceFilter` memoize phán quyết C2 theo mã băm SHA-256.
2. **Workspace đột biến bền vững và cô lập (`MutationSession`):** Cô lập `mutmut` trong bản sao dự án riêng với `PYTHONHASHSEED=0`, dọn nhóm tiến trình bằng `SIGKILL`, cache diff đột biến và xác minh trực tiếp qua biến môi trường `MUTANT_UNDER_TEST` nhằm tránh lệ thuộc vào cache lỗi thời của `mutmut 3.8.1`.
3. **Batch mutant killing (`B=3`):** Hàm `group_mutants_for_batch()` gom các surviving mutant có cùng vị trí/toán tử thành từng lô kích thước `B=3`, giúp khấu hao chi phí token prompt lẫn chi phí tái thực thi `mutmut` qua nhiều đột biến cùng lúc trong khi vẫn giữ lại kết quả tiêu diệt từng phần.
4. **Adaptive early stopping:** Pha A dừng ngay khi đạt độ phủ mục tiêu `target_coverage_pct` (90%) hoặc sau `p_cov = 2` vòng pass liên tiếp tăng dưới `1,0 đpt`; Pha B dừng khi đạt Mutation Score mục tiêu (90%) hoặc sau chuỗi batch LLM không tiêu diệt thêm đột biến, đồng thời loại bỏ ứng viên trùng lặp hoặc gây coverage regression *trước* khi gọi `mutmut`.

---

## 3.6. Phân tích tính cộng hưởng chặt giữa C1, C2 và C3

Ba đóng góp C1, C2 và C3 không phải là sự ghép nối cơ học ba kỹ thuật độc lập mà hình thành một vòng cộng hưởng phụ thuộc lẫn nhau:

1. **C1 là điều kiện tiên quyết cho cả C3 và C2:** SLM 7B (`Qwen2.5-Coder-7B-Instruct`) có context window hiệu dụng nhỏ hơn nhiều so với frontier LLM. Nếu không có C1 nén đúng ngữ cảnh liên tệp (hàm đích, khai báo `import` liên quan và hàm được gọi 1–2 hop), SLM sẽ thường xuyên sinh import error hoặc sai chữ ký hàm, dẫn tới vượt ngưỡng $k$ và đẩy phần lớn tác vụ lên Tầng 2 LLM (làm vô hiệu hóa C3), đồng thời làm suy giảm độ chính xác của bộ phân loại ngữ nghĩa SLM ở C2 Tầng 2. Ngoài ra, C1 còn cung cấp trực tiếp chỉ số $\sigma$ (`cross_file_complexity`) cho ngưỡng $T$ của C3 và 14 đặc trưng AST cho tùy chọn Tri-Zone XGBoost.
2. **C2 là lá chắn bảo vệ hiệu quả chi phí của C3:** Trong Pha B, nếu thiếu C2 lọc các equivalent mutant, mỗi equivalent mutant nằm trên dòng đã phủ sẽ không bao giờ bị tiêu diệt bất kể SLM thử bao nhiêu vòng. Hệ quả tất yếu là bộ đếm $r_{\text{mut}}$ luôn chạm ngưỡng $m$ và kích hoạt **false escalation** lên frontier LLM, làm triệt tiêu lợi ích tiết kiệm chi phí của C3. Nhờ Tầng 1 AST/TCE/Veto (\$0) và Tầng 2 SLM *counterexample-first* bảo thủ, C3 tập trung ngân sách vào đúng các đột biến thực sự có thể tiêu diệt.
3. **C3 và bộ máy thực thi song song khép kín bài toán chi phí – chất lượng – thời gian:** Khi C1 giúp SLM tự giải đa số hàm đơn giản đến trung bình và C2 chặn đứng false escalation, C3 tập trung ngân sách API đắt tiền vào đúng những điểm nghẽn phức tạp, trong khi song song hóa `W=6`, batching `B=3` và early stopping rút ngắn mạnh độ trễ thực tế để đưa hệ thống lên **biên tối ưu Pareto** toàn diện.

Toàn bộ quá trình hiện thực hóa, đóng gói và kiểm chứng chất lượng phần mềm của hệ thống được trình bày ở Chương 4, còn đánh giá thực nghiệm định lượng thống nhất được phân tích chi tiết trong Chương 5.
