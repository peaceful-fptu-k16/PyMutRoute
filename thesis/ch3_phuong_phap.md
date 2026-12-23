# Chương 3: Phương pháp đề xuất PyMutRoute

Chương này trình bày chi tiết thiết kế thuật toán và cơ sở kỹ thuật của ba đóng góp khoa học cốt lõi trong **PyMutRoute**: (1) cắt lát ngữ cảnh liên tệp dựa trên AST và đồ thị lời gọi theo ngân sách token (**C1**), (2) bộ lọc đột biến tương đương hai tầng đặc thù cho Python bảo toàn kiểu dữ liệu (**C2**), và (3) cơ chế định tuyến theo tầng SLM→LLM không cần huấn luyện dựa trên tín hiệu thực thi kết hợp bảo vệ ngân sách (**C3**). Cuối chương phân tích tính cộng hưởng chặt (*tight synergy*) giải thích lý do ba thành phần này phải vận hành như một thể thống nhất.

---

## 3.1. Tổng quan quy trình xử lý hai pha của PyMutRoute

Với mỗi biểu tượng mục tiêu $s$ (hàm hoặc phương thức) thuộc gói nguồn $P$ của một dự án Python đa tệp $R$, hệ thống thực hiện một vòng lặp hai pha được điều phối bởi `TestGenAgent`:

- **Bước tiền xử lý (C1):** `CallGraphSlicer` lập chỉ mục toàn kho mã nguồn bằng `RepoSymbolIndex`, phân giải các khai báo nhập và đồ thị lời gọi 1–2 bước quanh $s$, đóng gói `CodeContext` trong ngân sách `max_context_tokens` (mặc định 4.096 token) và tính chỉ số `cross_file_complexity` ($\sigma$) trước khi cắt ngân sách.
- **Pha A — Sinh kiểm thử, sửa lỗi và lấp đầy độ phủ:** Lặp tối đa `max_rounds` vòng (mặc định 6). Tại mỗi vòng, bộ định tuyến C3 chọn `Tier.SLM` hoặc `Tier.LLM` dựa trên trạng thái hiện thời `TaskState`. Sau khi trích xuất mã Python và kiểm tra cú pháp tĩnh `ast.parse`, bộ kiểm thử được chạy trong hộp cát `PytestSandboxRunner`. Nếu xảy ra lỗi (`SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`), bộ đếm `consecutive_failures` tăng lên và thông báo lỗi được phản hồi vào câu lệnh nhắc sửa lỗi (*repair prompt*). Khi kiểm thử chạy xanh, hệ thống cập nhật phiên bản tốt nhất `best_test_code` theo thứ hạng `(symbol_line_cov, pkg_line_cov, pkg_branch_cov)`, đặt lại `consecutive_failures = 0`, và dừng sớm Pha A nếu độ phủ dòng cục bộ của $s$ đạt ngưỡng `target_coverage_pct` (90%).
- **Pha B — Kiểm thử đột biến, lọc tương đương C2 và diệt đột biến:** Nếu Pha A tạo được bộ kiểm thử chạy xanh, `MutmutEngine` chạy `mutmut` với cờ tầng hạ tầng `covered_only = True` để sinh thể đột biến trên các dòng đã được phủ. Các đột biến còn sống thuộc phạm vi dòng của $s$ đi qua `TwoStageEquivalenceFilter` (**C2**). Chỉ những đột biến không tương đương (*actionable mutants*) mới được đưa vào vòng lặp diệt đột biến (tối đa $\max(2, m+1)$ lượt cho mỗi đột biến). Một bộ kiểm thử ứng viên $t'$ chỉ được chấp nhận thay thế $t^\star$ khi thỏa đồng thời ba điều kiện: (i) chạy xanh toàn bộ trên `pytest`, (ii) tiêu diệt được đột biến mục tiêu và làm giảm thực sự tổng số đột biến còn sống, và (iii) không gây thoái lui độ phủ (*no coverage regression*).

```mermaid
flowchart LR
    C1 --> PhaseA --> PhaseB
```

---

## 3.2. Đóng góp C1: Cắt lát ngữ cảnh AST và Đồ thị lời gọi liên tệp

### 3.2.1. Động cơ thiết kế

Trên các dự án Python đa tệp, chiến lược chỉ trích thân hàm đích làm mô hình thiếu định nghĩa của các hàm/lớp được gọi từ tệp khác, gây ra lỗi `ImportError`, sai tham số hoặc giả lập (*mock*) sai hành vi `[cite: wang2026multifiletest]`. Ngược lại, đưa toàn bộ tệp nguồn hoặc toàn bộ kho mã vào câu lệnh nhắc gây lãng phí token nghiêm trọng và làm giảm độ chính xác của SLM 7B do hiện tượng loãng ngữ cảnh. Theo quyết định thiết kế **ADR-0003**, C1 được xây dựng thuần trên mô-đun chuẩn `ast` của Python (0 phụ thuộc ngoài, chạy trong vài mili-giây) với hai lớp lõi `RepoSymbolIndex` và `CallGraphSlicer` (cùng `WholeFileSlicer` cho chế độ ablation *w/o C1*).

### 3.2.2. Thuật toán phân giải Relative Import và Re-export qua `__init__.py`

`RepoSymbolIndex` duyệt toàn bộ cây thư mục dự án (hỗ trợ cả bố cục phẳng và `src/`, bỏ qua `.venv`, `__pycache__`, `.git`, `build`, `dist`), ánh xạ từng tệp `.py` sang tên mô-đun dạng chấm `module_name` và cờ gói `is_package = (file_path.name == "__init__.py")`. Quá trình phân giải biểu tượng liên tệp gồm ba cơ chế:

1. **Phân giải nhập tương đối (*relative import*):** Với nút `ast.ImportFrom` có mức tương đối $\ell = \text{node.level} > 0$, xác định tiền tố gói `pkg_parts` (lấy toàn bộ `module_name.split(".")` nếu `is_package`, ngược lại bỏ thành phần cuối). Lùi $\ell - 1$ cấp để thu được `base_parts = pkg_parts[:len(pkg_parts) - (level - 1)]`, rồi ghép thêm `node.module` (nếu có) để ra mô-đun đích chuẩn hóa.
2. **Phân giải chuỗi tái xuất (*re-export*) có chống vòng lặp:** Hàm `resolve_symbol(module_name, attr_name, _seen)` tra cứu theo 3 bước: (i) tìm định nghĩa trực tiếp trong `mod.symbols[attr_name]`, (ii) nếu không có thì lần theo ràng buộc `mod.bindings[attr_name]` và đệ quy sang `(binding.target_module, binding.imported_attr)`, (iii) nếu vẫn không có thì duyệt các mô-đun trong `mod.star_imports` (`from ... import *`). Tập `_seen` chặn triệt để đệ quy vô hạn khi dự án tồn tại nhập vòng (*circular import*).
3. **Phân giải vị trí gọi hàm và duyệt BFS theo bước (`max_hops`):** Trích xuất lời gọi từ `ast.Call`, decorator và lớp cha — hỗ trợ các dạng phổ biến trong Python: `func()`, `self.method()` / `cls.method()`, `ClassName.method()`, biến cục bộ có chú thích kiểu hoặc khởi tạo trực tiếp (`x: Foo; x.bar()`), bí danh mô-đun (`import pkg.ops as ops; ops.add()`), và đường dẫn đầy đủ (`pkg.ops.add()`). Đồ thị lời gọi được mở rộng theo chiều rộng (BFS) tối đa `max_hops = 2` bước.

### 3.2.3. Chiến lược đóng gói theo ngân sách token và chỉ số `cross_file_complexity`

Hệ thống sử dụng hàm ước lượng token tất định, độc lập với tokenizer ngoài:
$$\widehat{\text{tok}}(x) = \begin{cases} 0, & \text{nếu } x = \varepsilon \\ \max\left(1, \lfloor |x| / 4 \rfloor\right), & \text{ngược lại} \end{cases}$$

Ngân sách `max_tokens` (mặc định 4.096) được phân bổ theo ba mức ưu tiên chặt chẽ:
1. **Mã nguồn hàm đích (`target_source`):** Bắt buộc đưa vào đầu tiên; chỉ cắt ở ranh giới dòng kèm chú thích `# ... [truncated]` nếu bản thân hàm đích vượt quá `max_tokens`.
2. **Các câu lệnh `import` liên quan:** Luôn giữ `from __future__ import ...` và các câu lệnh `import` có định danh được tham chiếu thực sự trong AST của hàm đích.
3. **Các hàm được gọi (`callee_sources`) theo thứ tự BFS (hop 1 trước hop 2):** Nếu hàm được gọi dài $\le 12$ dòng và còn đủ ngân sách thì giữ nguyên toàn thân; nếu dài hơn hoặc vượt ngân sách còn lại thì nén xuống chỉ gồm chữ ký hàm, chú thích kiểu, docstring và thân rút gọn `...`; nếu vẫn vượt ngân sách thì bỏ qua an toàn.

Đặc biệt, **trước khi thực hiện bất kỳ thao tác cắt giảm ngân sách nào**, C1 tính chỉ số độ phức tạp phụ thuộc liên tệp làm đầu vào trực tiếp cho ngưỡng $T$ của bộ định tuyến C3:

$$\text{cross\_file\_complexity}(s) = \left|\mathcal{C}_{\text{cross}}(s)\right| + \left|\mathcal{E}_{\text{ext}}(s)\right|$$

trong đó $\mathcal{C}_{\text{cross}}(s)$ là tập các hàm được gọi duy nhất trong phạm vi `max_hops` nằm ở tệp khác với tệp chứa $s$, và $\mathcal{E}_{\text{ext}}(s)$ là tập các phụ thuộc ngoài hoặc mô-đun thư viện chuẩn có hiệu ứng phụ/I/O cần giả lập (`os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, ... — loại trừ các mô-đun thuần kiểu/toán học như `typing`, `collections.abc`, `math`, `__future__`).

*Giới hạn kỹ thuật được ghi nhận:* Phân tích AST tĩnh không giải quyết được lời gọi động lúc chạy (*dynamic dispatch*) như `getattr(obj, name)()`, `eval`/`exec` hoặc *monkey-patching*. Khi không chắc chắn, C1 bỏ qua an toàn (ưu tiên độ chính xác hơn độ phủ) và để vòng lặp phản hồi lỗi thực thi cùng cơ chế leo thang C3 bù đắp.

---

## 3.3. Đóng góp C2: Bộ lọc đột biến tương đương hai tầng đặc thù Python

### 3.3.1. Phân tách rạch ròi giữa Coverage-Masked Mutation và Lọc đột biến tương đương

Một điểm thường bị nhầm lẫn trong kiểm thử đột biến là vai trò của tùy chọn `mutate_only_covered_lines = true` có sẵn trong `mutmut 3.8.1`. Theo **ADR-0004**, PyMutRoute tách bạch rõ hai lớp độc lập:
- **Tầng hạ tầng (`MutmutEngine`):** Bật `mutate_only_covered_lines = true` để thu hẹp không gian sinh đột biến về đúng các dòng đã có kiểm thử đi qua, giúp giảm thời gian chạy thực nghiệm (thử nghiệm pilot Phase 1 cho thấy giảm 32–46% số đột biến cần chạy). Tuy nhiên, một dòng đã được phủ vẫn chứa nhiều đột biến tương đương.
- **Đóng góp khoa học C2 (`TwoStageEquivalenceFilter`):** Phân loại ngữ nghĩa các đột biến còn sống trên dòng đã phủ theo nguyên tắc **bảo thủ tối đa (*precision-first*)** — tuyệt đối hạn chế dương tính giả (*false positive*) để không loại nhầm các đột biến có thể bị tiêu diệt.

### 3.3.2. Tầng 1: Năm luật phân tích tĩnh AST bảo toàn kiểu dữ liệu Python (\$0)

Trong C/C++, kỹ thuật kinh điển *Trivial Compiler Equivalence (TCE)* `[cite: papadakis2015tce]` so sánh mã đối tượng sau tối ưu hóa của trình biên dịch. Đối với Python (ngôn ngữ thông dịch, định kiểu động, CPython ít tối ưu hóa biểu thức lúc dịch sang bytecode), TCE không áp dụng trực tiếp được. Tầng 1 (`AstEquivalenceFilter`) thay thế vai trò của TCE bằng **5 luật chuẩn hóa và tỉa cây AST** có chi phí \$0, tốc độ dưới 1 mili-giây/đột biến và độ tin cậy `confidence = 1.0` khi khớp (Bảng 3.1).

**Bảng 3.1:** Năm luật phân tích tĩnh AST Tầng 1 trong `AstEquivalenceFilter` (C2 Stage 1).

| STT | Tên luật | Cơ chế chuẩn hóa / tỉa cây AST | Điều kiện bảo thủ (tránh loại nhầm) |
| :-: | :--- | :--- | :--- |
| 1 | `docstring_or_comment_only` | Loại bỏ nút `ast.Expr(ast.Constant(str))` đầu tiên trong thân `Module`, `ClassDef`, `FunctionDef`, `AsyncFunctionDef` rồi so sánh AST chuẩn hóa (bắt cả sửa comment/khoảng trắng). | Tắt tự động nếu mã nguồn có tham chiếu thuộc tính `__doc__`. |
| 2 | `type_annotation_only` | Loại bỏ `arg.annotation`, `returns` và `AnnAssign.annotation` (giữ nguyên giá trị mặc định và biểu thức gán) rồi so sánh AST. | Tắt tự động nếu mã nguồn có dùng `get_type_hints` hoặc `__annotations__`. |
| 3 | `dead_code_branch` | Tỉa thân `if False:`, thân `if [typing.]TYPE_CHECKING:`, nhánh `else` của `if True:`, và mọi câu lệnh đứng sau `return`/`raise` vô điều kiện trong cùng khối. | Đột biến nằm ngay trên điều kiện `if False:` → `if True:` hoặc trên chính câu lệnh `return` không bị tỉa nên không bao giờ bị lọc nhầm. |
| 4 | `logging_or_debug_string` | Chuẩn hóa phần chuỗi hằng tĩnh (kể cả phần văn bản tĩnh trong f-string, giữ nguyên mọi biểu thức `{expr}` và đối số khác) bên trong `logger.debug(...)` / `logging.debug(...)`. | Mặc định chỉ áp dụng cho mức `debug` (có cờ tùy chọn `include_warnings`); không áp dụng cho `info`/`warning`/`error`. |
| 5 | `algebraic_identity` | Khớp các đồng nhất thức bảo toàn **cả giá trị lẫn kiểu runtime** trong Python: `x + 0` $\leftrightarrow$ `x - 0` (chỉ số nguyên `int` `0`), `a == b` $\leftrightarrow$ `b == a` và `a != b` $\leftrightarrow$ `b != a` (biểu thức thuần không hiệu ứng phụ), `range(0, n)` $\leftrightarrow$ `range(n)`, và `not (not e)` $\leftrightarrow$ `e` (chỉ khi `e` chắc chắn là `bool`, hoặc `not (not x)` $\leftrightarrow$ `bool(x)`). | Loại trừ nghiêm ngặt các phép biến đổi làm đổi kiểu dữ liệu runtime của Python (phân tích chi tiết bên dưới). |

**Phân tích lý do bảo toàn kiểu dữ liệu ở Luật 5 (`algebraic_identity`):**
- **Loại trừ `x * 1` $\leftrightarrow$ `x / 1`:** Trong Python 3, toán tử chia `/` luôn trả về kiểu `float` ngay cả khi toán hạng là `int` (`3 * 1 == 3` thuộc `int`, trong khi `3 / 1 == 3.0` thuộc `float`). Sự thay đổi kiểu này làm gãy các phép kiểm tra `isinstance(..., int)`, thay đổi `repr()`/định dạng chuỗi, và gây mất độ chính xác với số nguyên lớn (kiểu `int` của Python có độ chính xác tùy ý, còn `float` bị giới hạn 53 bit theo chuẩn IEEE-754).
- **Loại trừ `x * 1` $\leftrightarrow$ `x // 1`:** Phép chia nguyên `//` làm cắt cụt phần thập phân khi `x` là số thực (`3.5 // 1 == 3.0 != 3.5`).
- **Loại trừ `not (not x)` $\leftrightarrow$ `x` với biểu thức tổng quát:** Với `x = 5`, `not (not 5)` trả về `True` thay vì `5`, nên chỉ cho phép rút gọn khi `x` là biểu thức chắc chắn trả về `bool` (so sánh, `not ...`, `True`/`False`, `bool(...)`).

### 3.3.3. Tầng 2: Bộ phân loại ngữ nghĩa SLM bảo thủ

`TwoStageEquivalenceFilter` vận hành theo cơ chế **đoản mạch (*short-circuit*)**: nếu Tầng 1 đã kết luận tương đương thì trả về ngay với chi phí \$0 mà không gọi SLM. Chỉ những đột biến vượt qua Tầng 1 mới được chuyển tới Tầng 2 (`SlmEquivalenceFilter`):
- **Đầu vào:** Tệp, số dòng, dòng gốc, dòng đột biến, toán tử đột biến, diff và đoạn mã ngữ cảnh từ C1 (giới hạn 1.500 ký tự).
- **Cấu hình suy luận:** Gọi Tier 1 SLM tại `temperature = 0.0` (tối đa hóa tính tất định), yêu cầu duy nhất một đối tượng JSON theo lược đồ chặt `{"equivalent": bool, "confidence": float, "reason": str}`.
- **Quy tắc quyết định bảo thủ:** Trả về `is_equivalent = True` **khi và chỉ khi** JSON hợp lệ, `equivalent is True` và `confidence >= confidence_threshold` (mặc định $\theta_{\text{conf}} = 0{,}7$). Mọi trường hợp đầu ra sai định dạng JSON, thiếu trường, sai kiểu dữ liệu hoặc lỗi mạng đều trả về `is_equivalent = False` để bảo toàn tối đa các đột biến có thể diệt.

---

## 3.4. Đóng góp C3: Định tuyến theo tầng dựa trên tín hiệu thực thi và Bảo vệ ngân sách

### 3.4.1. Định nghĩa bài toán định tuyến và 3 ngưỡng $(k, m, T)$

Khác với các hệ thống định tuyến NLP phải dùng cơ chế tự kiểm chứng nhiễu (*AutoMix* `[cite: aggarwal2024automix]`) hoặc phải huấn luyện mô hình định giá trên dữ liệu quỹ đạo tốn kém (*SWE-Router* `[cite: son2026swerouter]`), PyMutRoute khai thác trực tiếp tín hiệu thực thi xác định từ `pytest` và `mutmut`. Theo **ADR-0005**, chính sách định tuyến `CascadedPolicy` là hàm thuần, tất định nhận ảnh chụp bất biến `TaskState` $= (f_{\text{fail}}, r_{\text{mut}}, \sigma, c)$ và trả về `RoutingDecision(tier, escalated, reason, trigger)`:

$$\text{tier}^\star(\text{state}) = \begin{cases} \text{LLM}\ (\texttt{fail\_rounds\_exceeded}), & \text{nếu } f_{\text{fail}} \ge k \\ \text{LLM}\ (\texttt{stubborn\_mutant}), & \text{ngược lại nếu } r_{\text{mut}} \ge m \\ \text{LLM}\ (\texttt{cross\_file\_complexity}), & \text{ngược lại nếu } \sigma \ge T \\ \text{SLM}\ (\texttt{default\_slm}), & \text{trường hợp còn lại} \end{cases}$$

với bộ tham số mặc định $(k, m, T) = (2, 1, 5)$. Thứ tự ưu tiên $k > m > T$ được thiết lập dựa trên mức độ khẩn cấp của tín hiệu: lỗi thực thi liên tiếp ($k$) làm nghẽn hoàn toàn đường ống (không thể đo coverage hay mutation); tiếp đến là đột biến sống dai ($m$) phản ánh bằng chứng thực thi động khi bộ kiểm thử đã chạy xanh; cuối cùng là độ phức tạp cấu trúc liên tệp ($T$) cho phép leo thang chủ động ngay từ vòng đầu.

### 3.4.2. Bảng chân trị định tuyến và Cơ chế Budget Guard

Để đảm bảo khả năng kiểm chứng chặt chẽ và kiểm soát chi phí tuyệt đối trong ngưỡng ngân sách $C_{\max}$ (`budget.max_cost_usd`), Bảng 3.2 trình bày đầy đủ bảng chân trị quyết định cho cả 8 tổ hợp điều kiện $(f_{\text{fail}} \ge k,\ r_{\text{mut}} \ge m,\ \sigma \ge T)$ trong hai trạng thái ngân sách: còn ngân sách ($c < C_{\max}$) và đã chạm trần ngân sách ($c \ge C_{\max}$).

**Bảng 3.2:** Bảng chân trị quyết định định tuyến của `CascadedPolicy` kèm cơ chế Budget Guard.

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

Một chi tiết thiết kế quan trọng thể hiện ở hàng đầu tiên của Bảng 3.2: khi chính sách vốn đã chọn `Tier.SLM` (`default_slm`), cơ chế **Budget Guard** không ghi đè nhãn thành `budget_cap_downgrade`, giúp thống kê phân bổ trigger cho RQ2 và RQ3 phản ánh đúng thực tế. Song song với `CascadedPolicy`, hệ thống cung cấp hai chính sách đối chứng qua Strategy Pattern: `SlmOnlyPolicy` (`forced_slm` cho baseline *Pure-SLM*) và `LlmOnlyPolicy` (`forced_llm` cho baseline *Pure-LLM*, vẫn được bảo vệ bởi Budget Guard).

---

## 3.5. Phân tích tính cộng hưởng chặt giữa C1, C2 và C3

Ba đóng góp C1, C2 và C3 không phải là sự ghép nối cơ học ba kỹ thuật độc lập mà tạo thành một vòng cộng hưởng phụ thuộc lẫn nhau:

1. **C1 là điều kiện tiên quyết cho cả C3 và C2:** SLM 7B (`Qwen2.5-Coder-7B-Instruct`) có cửa sổ ngữ cảnh hiệu dụng nhỏ hơn nhiều so với frontier LLM. Nếu không có C1 nén đúng ngữ cảnh liên tệp (hàm đích + import liên quan + callees 1–2 hop), SLM sẽ thường xuyên sinh lỗi nhập hoặc sai chữ ký hàm, dẫn tới vượt ngưỡng $k$ và đẩy phần lớn tác vụ lên Tier 2 LLM (làm vô hiệu hóa C3), đồng thời làm giảm độ chính xác của bộ phân loại ngữ nghĩa SLM ở C2 Tầng 2. Ngoài ra, C1 còn cung cấp trực tiếp tín hiệu $\sigma$ (`cross_file_complexity`) cho ngưỡng $T$ của C3.
2. **C2 là lá chắn bảo vệ hiệu quả chi phí của C3:** Trong Pha B, nếu không có C2 lọc các đột biến tương đương, mỗi đột biến tương đương nằm trên dòng đã phủ sẽ không bao giờ bị tiêu diệt dù SLM thử bao nhiêu vòng. Hệ quả tất yếu là bộ đếm $r_{\text{mut}}$ sẽ luôn chạm ngưỡng $m$ và kích hoạt **leo thang giả (*false escalation*)** lên frontier LLM, gây lãng phí toàn bộ lợi ích tiết kiệm chi phí của C3. Ngược lại, nhờ Tầng 1 AST lọc tức thì các trường hợp tầm thường với chi phí \$0 và Tầng 2 SLM lọc các trường hợp ngữ nghĩa bảo thủ, C3 chỉ leo thang lên Tier 2 LLM cho những đột biến thực sự có thể diệt nhưng khó suy luận.
3. **C3 khép kín bài toán chi phí – chất lượng cho toàn hệ thống:** Khi C1 giúp SLM tự giải đa số hàm đơn giản đến trung bình và C2 chặn leo thang giả, C3 tập trung ngân sách API đắt tiền vào đúng những điểm nghẽn phức tạp (lỗi liên tiếp, đột biến khó, phụ thuộc liên tệp cao), hướng tới nằm trên **biên Pareto** giữa chi phí USD và điểm đột biến.

Các giả thuyết về hiệu quả độc lập và tác động cộng hưởng này sẽ được kiểm chứng định lượng thông qua bộ thực nghiệm RQ1–RQ4 (bao gồm Ablation Study và Sensitivity Analysis) trình bày trong Chương 5.

---

## 3.6. Kiến trúc nâng cấp PyMutRoute v2.0 (`v0.2.0`)

Nhằm giải quyết triệt để hai nút thắt phát hiện sau chiến dịch v1.0 (thời gian thực thi trung bình `63,22` phút/dự án và tỷ lệ dương tính giả C2 Tầng 2 do chuỗi ngoại lệ `raise`), phiên bản **PyMutRoute v2.0** bổ sung bốn mô-đun nâng cấp tương thích ngược hoàn toàn với lõi C1–C2–C3:

1. **Thực thi song song cấp biểu tượng và bộ nhớ đệm chia sẻ (`V2.3.3/V2.3.5`):** `pipeline.py` điều phối các biểu tượng độc lập qua `ThreadPoolExecutor` có giới hạn (`W=6`), được bảo vệ bởi semaphore riêng cho từng tầng mô hình (khớp `OLLAMA_NUM_PARALLEL=6`), kết nối HTTP keep-alive, thu hẹp phạm vi đo độ phủ Pha A ở mức từng biểu tượng, khử trùng lặp hàm mục tiêu và ghi nhớ khóa băm SHA-256 cùng phán quyết C2 (`CachedEquivalenceFilter`).
2. **Động cơ đột biến bền vững/gia tăng, Batch Killing và dừng sớm thích ứng (`V2.1/V2.3.2`):** `MutationSession` cô lập `mutmut` trong bản sao workspace riêng (`PYTHONHASHSEED=0`, `killpg` `SIGKILL`), lưu đệm diff đột biến và xác minh trực tiếp qua biến `MUTANT_UNDER_TEST` để bỏ qua cache lỗi thời của `mutmut 3.8.1`. Hàm `group_mutants_for_batch()` gom nhóm đột biến liên quan theo lô (**`B=3`**) nhằm phân bổ chi phí suy luận và tái chạy `pytest`; cơ chế dừng sớm thích ứng Pha A/B dừng ngay các vòng lặp bão hòa độ phủ hoặc không tiêu diệt thêm đột biến, đồng thời loại bỏ ứng viên trùng lặp hoặc thoái lui độ phủ *trước* khi gọi `mutmut`.
3. **Gia cố độ chính xác C2 v2 (`V2.2`):** Tầng 1 siết chặt luật biểu thức thuần túy, bổ sung **Luật 6 Bytecode TCE** và bốn chốt chặn xác định **Hard Non-Equivalent Veto Guards** (`check_non_equivalent_veto`: chuỗi ngoại lệ `raise`, giá trị tham số mặc định, khóa/chuỗi hằng và hoán đổi `None`) gắn nhãn `killable` tức thì trước Tầng 2. Tầng 2 chuyển sang câu lệnh nhắc *counterexample-first* (bắt buộc tìm phản ví dụ phân biệt), nâng ngưỡng `confidence_threshold` từ `0,70` lên **`0,85`**, chặn điểm `NaN`/`Infinity` và hỗ trợ `self_consistency_passes`.
4. **Bộ định tuyến dự đoán Tri-Zone XGBoost hiệu chỉnh Platt (`V2.3.1`):** `PredictiveRouterPolicy` sử dụng 7 mô hình LOFO lồng nhau không rò rỉ dữ liệu (`results/models/predictive_router_lofo_*.json`) huấn luyện trên 14 đặc trưng AST tĩnh (đã `dedent`, không đọc đĩa trong `decide()`). Hai ngưỡng xác suất hiệu chỉnh $(\tau_{\text{low}}, \tau_{\text{high}}) = (0,85;\ 0,92)$ chia biểu tượng thành 3 vùng: *Zone 1* (ưu tiên SLM nhanh), *Zone 2* (định tuyến phân tầng bảo thủ) và *Zone 3* (chuyển thẳng Tầng 2 LLM).
