# Chương 3: Phương pháp đề xuất PyMutRoute

Chương này trình bày chi tiết thiết kế thuật toán và cơ sở kỹ thuật của ba đóng góp khoa học cốt lõi trong **PyMutRoute**: (1) cắt lát ngữ cảnh liên tệp dựa trên AST và đồ thị lời gọi theo ngân sách token (**C1**), (2) bộ lọc đột biến tương đương hai tầng đặc thù cho Python bảo toàn kiểu dữ liệu (**C2**), và (3) cơ chế định tuyến phân tầng SLM→LLM không cần huấn luyện dựa trên tín hiệu thực thi kết hợp bảo vệ ngân sách (**C3**). Hai mục cuối chương lần lượt phân tích tính cộng hưởng chặt (*tight synergy*) giữa C1–C2–C3 và kiến trúc nâng cấp hiệu năng cùng gia cố độ chính xác của phiên bản **PyMutRoute v2.0 (`v0.2.0`)**.

---

## 3.1. Tổng quan quy trình xử lý hai pha của PyMutRoute

Với mỗi biểu tượng mục tiêu $s$ (hàm hoặc phương thức) thuộc gói nguồn $P$ của một dự án Python đa tệp $R$, hệ thống thực hiện một vòng lặp hai pha do `TestGenAgent` điều phối:

- **Bước tiền xử lý (C1):** `CallGraphSlicer` lập chỉ mục toàn kho mã nguồn bằng `RepoSymbolIndex`, phân giải các khai báo nhập cùng đồ thị lời gọi 1–2 bước quanh $s$, đóng gói `CodeContext` trong ngân sách `max_context_tokens` (mặc định 4.096 token) và tính chỉ số độ phức tạp phụ thuộc liên tệp `cross_file_complexity` ($\sigma$) trước khi cắt ngân sách.
- **Pha A — Sinh kiểm thử, sửa lỗi và lấp đầy độ phủ:** Lặp tối đa `max_rounds` vòng (mặc định 6). Tại mỗi vòng, bộ định tuyến C3 chọn `Tier.SLM` hoặc `Tier.LLM` dựa trên ảnh chụp trạng thái hiện thời `TaskState`. Sau khi trích xuất mã Python và kiểm tra cú pháp tĩnh bằng `ast.parse`, bộ kiểm thử được chạy trong hộp cát `PytestSandboxRunner`. Nếu phát sinh lỗi (`SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`), bộ đếm `consecutive_failures` tăng lên và thông báo lỗi được phản hồi vào câu lệnh nhắc sửa lỗi (*repair prompt*). Khi bộ kiểm thử chạy xanh, hệ thống cập nhật phiên bản tốt nhất `best_test_code` theo thứ tự ưu tiên `(symbol_line_cov, pkg_line_cov, pkg_branch_cov)`, đặt lại `consecutive_failures = 0`, và dừng sớm Pha A khi độ phủ dòng cục bộ của $s$ đạt ngưỡng `target_coverage_pct` (90%).
- **Pha B — Kiểm thử đột biến, lọc tương đương C2 và diệt đột biến:** Khi Pha A tạo được bộ kiểm thử chạy xanh, `MutmutEngine` kích hoạt `mutmut` với cờ tầng hạ tầng `covered_only = True` để sinh thể đột biến trên các dòng đã phủ. Các đột biến còn sống thuộc phạm vi dòng của $s$ đi qua `TwoStageEquivalenceFilter` (**C2**). Chỉ những đột biến không tương đương (*actionable mutants*) mới được đưa vào vòng lặp diệt đột biến (tối đa $\max(2, m+1)$ lượt cho mỗi mục tiêu). Một bộ kiểm thử ứng viên $t'$ chỉ được chấp nhận thay thế $t^\star$ khi thỏa mãn đồng thời ba điều kiện: (i) chạy xanh toàn bộ trên `pytest`, (ii) tiêu diệt được đột biến mục tiêu và giảm thực sự tổng số đột biến còn sống, và (iii) không gây thoái lui độ phủ (*no coverage regression*).

```mermaid
flowchart LR
    C1 --> PhaseA --> PhaseB
```

---

## 3.2. Đóng góp C1: Cắt lát ngữ cảnh AST và đồ thị lời gọi

### 3.2.1. Động cơ thiết kế

Trên các dự án Python đa tệp, chiến lược chỉ trích thân hàm đích khiến mô hình thiếu định nghĩa của các hàm hoặc lớp được gọi từ tệp khác, dẫn đến lỗi `ImportError`, sai chữ ký tham số hoặc giả lập sai hành vi `[cite: wang2026multifiletest]`. Ngược lại, đưa toàn bộ tệp nguồn hay toàn bộ kho mã vào câu lệnh nhắc vừa gây lãng phí token nghiêm trọng, vừa làm suy giảm độ chính xác của SLM 7B do loãng ngữ cảnh. Theo quyết định kiến trúc **ADR-0003**, C1 được xây dựng thuần trên mô-đun chuẩn `ast` của Python (không cần phụ thuộc ngoài, tốc độ mức mili-giây) với hai lớp lõi `RepoSymbolIndex` và `CallGraphSlicer` (cùng `WholeFileSlicer` phục vụ nhánh cắt bỏ *w/o C1*).

### 3.2.2. Phân giải Relative Import và Re-export liên tệp

`RepoSymbolIndex` duyệt toàn bộ cây thư mục dự án (hỗ trợ cả bố cục phẳng và `src/`, loại trừ `.venv`, `__pycache__`, `.git`, `build`, `dist`), ánh xạ từng tệp `.py` sang tên mô-đun dạng chấm `module_name` và cờ gói `is_package = (file_path.name == "__init__.py")`. Quá trình phân giải biểu tượng liên tệp gồm ba cơ chế:

1. **Phân giải nhập tương đối (*relative import*):** Với nút `ast.ImportFrom` có mức tương đối $\ell = \text{node.level} > 0$, hệ thống xác định tiền tố gói `pkg_parts` (lấy toàn bộ `module_name.split(".")` nếu `is_package`, ngược lại bỏ thành phần cuối), lùi $\ell - 1$ cấp để thu được `base_parts = pkg_parts[:len(pkg_parts) - (level - 1)]`, rồi ghép thêm `node.module` (nếu có) để tạo tên mô-đun đích chuẩn hóa.
2. **Phân giải chuỗi tái xuất (*re-export*) qua `__init__.py` có chống vòng lặp:** Hàm `resolve_symbol(module_name, attr_name, _seen)` tra cứu theo ba bước: (i) tìm định nghĩa trực tiếp trong `mod.symbols[attr_name]`, (ii) nếu chưa thấy thì lần theo ràng buộc `mod.bindings[attr_name]` và đệ quy sang `(binding.target_module, binding.imported_attr)`, (iii) nếu vẫn chưa thấy thì duyệt các mô-đun trong `mod.star_imports` (`from ... import *`). Tập `_seen` ngăn chặn triệt để đệ quy vô hạn khi dự án tồn tại nhập vòng (*circular import*).
3. **Phân giải điểm gọi hàm và duyệt BFS theo bước (`max_hops`):** Trích xuất lời gọi từ `ast.Call`, decorator và lớp cha — hỗ trợ các mẫu gọi phổ biến trong Python: `func()`, `self.method()` / `cls.method()`, `ClassName.method()`, biến cục bộ có chú thích kiểu hoặc khởi tạo trực tiếp (`x: Foo; x.bar()`), bí danh mô-đun (`import pkg.ops as ops; ops.add()`), và đường dẫn đầy đủ (`pkg.ops.add()`). Đồ thị lời gọi được mở rộng theo chiều rộng (BFS) tối đa `max_hops = 2` bước.

### 3.2.3. Đóng gói theo ngân sách token và độ phức tạp liên tệp

Hệ thống sử dụng hàm ước lượng token tất định, không phụ thuộc tokenizer ngoài:
$$\widehat{\text{tok}}(x) = \begin{cases} 0, & \text{nếu } x = \varepsilon \\ \max\left(1, \lfloor |x| / 4 \rfloor\right), & \text{ngược lại} \end{cases}$$

Ngân sách `max_tokens` (mặc định 4.096) được phân bổ theo ba mức ưu tiên chặt chẽ:
1. **Mã nguồn hàm đích (`target_source`):** Bắt buộc đưa vào đầu tiên; chỉ cắt ở ranh giới dòng kèm chú thích `# ... [truncated]` khi bản thân hàm đích vượt quá `max_tokens`.
2. **Các câu lệnh `import` liên quan:** Luôn bảo toàn `from __future__ import ...` và các câu lệnh `import` có định danh được tham chiếu thực sự trong AST của hàm đích.
3. **Các hàm được gọi (`callee_sources`) theo thứ tự BFS (hop 1 trước hop 2):** Nếu hàm được gọi dài $\le 12$ dòng và còn đủ ngân sách thì giữ nguyên toàn thân; nếu dài hơn hoặc vượt ngân sách còn lại thì nén xuống chỉ gồm chữ ký hàm, chú thích kiểu, docstring và thân rút gọn `...`; nếu vẫn vượt ngân sách thì bỏ qua an toàn.

Đặc biệt, **trước khi thực hiện bất kỳ thao tác cắt giảm ngân sách nào**, C1 tính chỉ số `cross_file_complexity` làm tín hiệu cấu trúc đầu vào cho ngưỡng $T$ của bộ định tuyến C3:

$$\text{cross\_file\_complexity}(s) = \left|\mathcal{C}_{\text{cross}}(s)\right| + \left|\mathcal{E}_{\text{ext}}(s)\right|$$

trong đó $\mathcal{C}_{\text{cross}}(s)$ là tập các hàm được gọi duy nhất trong phạm vi `max_hops` nằm ở tệp khác với tệp chứa $s$, còn $\mathcal{E}_{\text{ext}}(s)$ là tập các phụ thuộc ngoài hoặc mô-đun thư viện chuẩn có hiệu ứng phụ/I/O cần giả lập (`os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, ... — loại trừ các mô-đun thuần kiểu hoặc toán học như `typing`, `collections.abc`, `math`, `__future__`).

*Giới hạn kỹ thuật được ghi nhận:* Phân tích AST tĩnh không giải quyết được lời gọi động lúc chạy (*dynamic dispatch*) như `getattr(obj, name)()`, `eval`/`exec` hay *monkey-patching*. Khi không chắc chắn, C1 bỏ qua an toàn (ưu tiên độ chính xác hơn độ phủ) và để vòng lặp phản hồi lỗi thực thi cùng cơ chế leo thang C3 bù đắp.

---

## 3.3. Đóng góp C2: Bộ lọc đột biến tương đương hai tầng

### 3.3.1. Phân tách Coverage-Masked Mutation và bộ lọc C2

Một điểm thường bị nhầm lẫn trong kiểm thử đột biến là vai trò của tùy chọn `mutate_only_covered_lines = true` có sẵn trong `mutmut 3.8.1`. Theo **ADR-0004**, PyMutRoute tách bạch rõ hai lớp độc lập:
- **Tầng hạ tầng (`MutmutEngine`):** Kích hoạt `mutate_only_covered_lines = true` để thu hẹp không gian sinh đột biến về đúng các dòng đã có kiểm thử đi qua, giúp cắt giảm thời gian thực thi (thử nghiệm pilot cho thấy giảm 32%–46% số thể đột biến cần chạy). Tuy nhiên, trên những dòng đã phủ vẫn tồn tại nhiều đột biến tương đương.
- **Đóng góp khoa học C2 (`TwoStageEquivalenceFilter`):** Phân loại ngữ nghĩa các đột biến còn sống trên dòng đã phủ theo nguyên tắc **ưu tiên độ chính xác (*precision-first*)** — hạn chế tối đa dương tính giả (FP) để không loại nhầm các thể đột biến có thể bị tiêu diệt.

### 3.3.2. Tầng 1: Năm luật tĩnh AST bảo toàn kiểu Python

Trong C/C++, kỹ thuật kinh điển *Trivial Compiler Equivalence* (TCE) `[cite: papadakis2015tce]` so sánh mã đối tượng sau tối ưu hóa của trình biên dịch. Đối với Python (ngôn ngữ thông dịch, định kiểu động, CPython ít tối ưu hóa biểu thức lúc biên dịch sang bytecode), TCE thuần túy có phạm vi bao phủ rất hạn chế. Tầng 1 (`AstEquivalenceFilter`) đảm nhiệm vai trò lọc tĩnh chi phí \$0 bằng **năm luật chuẩn hóa và tỉa cây AST** (bổ sung thêm Luật 6 Bytecode TCE và bốn chốt chặn *Hard Non-Equivalent Veto Guards* trong bản v2.0), đạt tốc độ dưới 1 mili-giây/đột biến và độ tin cậy `confidence = 1.0` khi khớp (Bảng 3.1).

**Bảng 3.1:** Năm luật phân tích tĩnh AST Tầng 1 của bộ lọc C2.

| STT | Tên luật | Cơ chế chuẩn hóa / tỉa cây AST | Điều kiện bảo thủ (tránh loại nhầm) |
| :-: | :--- | :--- | :--- |
| 1 | `docstring_or_comment_only` | Loại bỏ nút `ast.Expr(ast.Constant(str))` đầu tiên trong thân `Module`, `ClassDef`, `FunctionDef`, `AsyncFunctionDef` rồi so sánh AST chuẩn hóa (bắt cả sửa chú thích và khoảng trắng). | Tắt tự động nếu mã nguồn có tham chiếu thuộc tính `__doc__`. |
| 2 | `type_annotation_only` | Loại bỏ `arg.annotation`, `returns` và `AnnAssign.annotation` (giữ nguyên giá trị mặc định và biểu thức gán) rồi so sánh AST. | Tắt tự động nếu mã nguồn có dùng `get_type_hints` hoặc `__annotations__`. |
| 3 | `dead_code_branch` | Tỉa thân `if False:`, thân `if [typing.]TYPE_CHECKING:`, nhánh `else` của `if True:`, và mọi câu lệnh đứng sau `return`/`raise` vô điều kiện trong cùng khối. | Đột biến nằm ngay trên điều kiện `if False:` → `if True:` hoặc trên chính câu lệnh `return` không bị tỉa nên không bao giờ bị lọc nhầm. |
| 4 | `logging_or_debug_string` | Chuẩn hóa phần chuỗi hằng tĩnh (kể cả phần văn bản tĩnh trong f-string, giữ nguyên mọi biểu thức `{expr}` và đối số khác) bên trong `logger.debug(...)` hoặc `logging.debug(...)`. | Mặc định chỉ áp dụng cho mức `debug` (có cờ tùy chọn `include_warnings`); không áp dụng cho `info`, `warning` hay `error`. |
| 5 | `algebraic_identity` | Khớp các đồng nhất thức bảo toàn **cả giá trị lẫn kiểu runtime** trong Python: `x + 0` $\leftrightarrow$ `x - 0` (chỉ số nguyên `int` `0`), `a == b` $\leftrightarrow$ `b == a` và `a != b` $\leftrightarrow$ `b != a` (biểu thức thuần không hiệu ứng phụ), `range(0, n)` $\leftrightarrow$ `range(n)`, và `not (not e)` $\leftrightarrow$ `e` (chỉ khi `e` chắc chắn là `bool`, hoặc `not (not x)` $\leftrightarrow$ `bool(x)`). | Loại trừ nghiêm ngặt các phép biến đổi làm đổi kiểu dữ liệu runtime của Python (phân tích chi tiết bên dưới). |

**Lý do bắt buộc bảo toàn kiểu dữ liệu ở Luật 5 (`algebraic_identity`):**
- **Loại trừ `x * 1` $\leftrightarrow$ `x / 1`:** Trong Python 3, toán tử chia `/` luôn trả về kiểu `float` ngay cả khi toán hạng là `int` (`3 * 1 == 3` thuộc `int`, còn `3 / 1 == 3.0` thuộc `float`). Sự thay đổi kiểu này phá vỡ các phép kiểm tra `isinstance(..., int)`, thay đổi kết quả `repr()` hoặc định dạng chuỗi, và gây mất độ chính xác trên số nguyên lớn (kiểu `int` có độ chính xác tùy ý, còn `float` bị giới hạn 53 bit theo chuẩn IEEE-754).
- **Loại trừ `x * 1` $\leftrightarrow$ `x // 1`:** Phép chia nguyên `//` làm cắt cụt phần thập phân khi `x` là số thực (`3.5 // 1 == 3.0 != 3.5`).
- **Loại trừ `not (not x)` $\leftrightarrow$ `x` với biểu thức tổng quát:** Với `x = 5`, `not (not 5)` trả về `True` thay vì `5`, nên chỉ cho phép rút gọn khi `x` là biểu thức chắc chắn trả về `bool` (so sánh, `not ...`, `True`/`False`, `bool(...)`).

### 3.3.3. Tầng 2: Bộ phân loại ngữ nghĩa SLM bảo thủ

`TwoStageEquivalenceFilter` vận hành theo cơ chế **đoản mạch (*short-circuit*)**: nếu Tầng 1 đã kết luận tương đương (hoặc chặn cứng không tương đương ở v2.0) thì trả về ngay ở chi phí \$0 mà không gọi SLM. Chỉ những đột biến chưa phân định ở Tầng 1 mới được chuyển tới Tầng 2 (`SlmEquivalenceFilter`):
- **Đầu vào:** Tệp nguồn, số dòng, dòng gốc, dòng đột biến, toán tử đột biến, diff và đoạn mã ngữ cảnh từ C1 (giới hạn 1.500 ký tự ở v1.0; mở rộng 2.000 ký tự ở v2.0).
- **Cấu hình suy luận:** Gọi Tầng 1 SLM tại `temperature = 0.0` (tối đa hóa tính tất định), yêu cầu duy nhất một đối tượng JSON theo lược đồ chặt `{"equivalent": bool, "confidence": float, "reason": str}`.
- **Quy tắc quyết định bảo thủ:** Trả về `is_equivalent = True` **khi và chỉ khi** JSON hợp lệ, `equivalent is True` và `confidence >= confidence_threshold` (mặc định $\theta_{\text{conf}} = 0{,}70$ ở bản cơ sở v1.0, nâng lên $\theta_{\text{conf}} = 0{,}85$ kèm câu lệnh nhắc *counterexample-first* ở bản nâng cấp v2.0 trình bày tại Mục 3.6). Mọi trường hợp JSON sai định dạng, thiếu trường, sai kiểu dữ liệu hoặc lỗi mạng đều trả về `is_equivalent = False` để bảo toàn tối đa các đột biến có thể diệt.

---

## 3.4. Đóng góp C3: Định tuyến phân tầng và bảo vệ ngân sách

### 3.4.1. Chính sách định tuyến và ba ngưỡng $(k, m, T)$

Khác với các hệ thống định tuyến NLP phải dựa vào cơ chế tự kiểm chứng nhiễu (*AutoMix* `[cite: aggarwal2024automix]`) hoặc phải huấn luyện mô hình định giá trên dữ liệu quỹ đạo tốn kém (*SWE-Router* `[cite: son2026swerouter]`), PyMutRoute khai thác trực tiếp tín hiệu thực thi xác định từ `pytest` và `mutmut`. Theo **ADR-0005**, chính sách định tuyến `CascadedPolicy` là hàm thuần, tất định nhận ảnh chụp bất biến `TaskState` $= (f_{\text{fail}}, r_{\text{mut}}, \sigma, c)$ và trả về `RoutingDecision(tier, escalated, reason, trigger)`:

$$\text{tier}^\star(\text{state}) = \begin{cases} \text{LLM}\ (\texttt{fail\_rounds\_exceeded}), & \text{nếu } f_{\text{fail}} \ge k \\ \text{LLM}\ (\texttt{stubborn\_mutant}), & \text{ngược lại nếu } r_{\text{mut}} \ge m \\ \text{LLM}\ (\texttt{cross\_file\_complexity}), & \text{ngược lại nếu } \sigma \ge T \\ \text{SLM}\ (\texttt{default\_slm}), & \text{trường hợp còn lại} \end{cases}$$

với bộ tham số mặc định $(k, m, T) = (2, 1, 5)$. Thứ tự ưu tiên $k > m > T$ phản ánh mức độ khẩn cấp của từng tín hiệu: lỗi thực thi liên tiếp ($k$) làm tắc nghẽn toàn bộ đường ống (không thể đo độ phủ hay đột biến); tiếp đến là đột biến sống dai dẳng ($m$) thể hiện bằng chứng thực thi động sau khi bộ kiểm thử đã chạy xanh; cuối cùng là độ phức tạp cấu trúc liên tệp ($T$) cho phép leo thang chủ động ngay từ vòng đầu.

### 3.4.2. Bảng chân trị định tuyến và cơ chế Budget Guard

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

Một chi tiết thiết kế tinh tế thể hiện ở hàng đầu tiên của Bảng 3.2: khi chính sách vốn đã chọn `Tier.SLM` (`default_slm`), cơ chế **Budget Guard** không ghi đè nhãn thành `budget_cap_downgrade`, giúp thống kê phân bổ tín hiệu leo thang cho RQ2 và RQ3 phản ánh đúng thực tế. Song song với `CascadedPolicy`, hệ thống cung cấp hai chính sách đối chứng thông qua Strategy Pattern: `SlmOnlyPolicy` (`forced_slm` cho cấu hình *Pure-SLM*) và `LlmOnlyPolicy` (`forced_llm` cho cấu hình *Pure-LLM*, vẫn được bảo vệ bởi Budget Guard).

---

## 3.5. Phân tích tính cộng hưởng chặt giữa C1, C2 và C3

Ba đóng góp C1, C2 và C3 không phải là sự ghép nối cơ học ba kỹ thuật độc lập mà hình thành một vòng cộng hưởng phụ thuộc lẫn nhau:

1. **C1 là điều kiện tiên quyết cho cả C3 và C2:** SLM 7B (`Qwen2.5-Coder-7B-Instruct`) có cửa sổ ngữ cảnh hiệu dụng nhỏ hơn nhiều so với frontier LLM. Nếu không có C1 nén đúng ngữ cảnh liên tệp (hàm đích, khai báo nhập liên quan và hàm được gọi 1–2 hop), SLM sẽ thường xuyên sinh lỗi nhập hoặc sai chữ ký hàm, dẫn tới vượt ngưỡng $k$ và đẩy phần lớn tác vụ lên Tầng 2 LLM (làm vô hiệu hóa C3), đồng thời làm suy giảm độ chính xác của bộ phân loại ngữ nghĩa SLM ở C2 Tầng 2. Ngoài ra, C1 còn cung cấp trực tiếp chỉ số $\sigma$ (`cross_file_complexity`) cho ngưỡng $T$ của C3.
2. **C2 là lá chắn bảo vệ hiệu quả chi phí của C3:** Trong Pha B, nếu thiếu C2 lọc các đột biến tương đương, mỗi đột biến tương đương nằm trên dòng đã phủ sẽ không bao giờ bị tiêu diệt bất kể SLM thử bao nhiêu vòng. Hệ quả tất yếu là bộ đếm $r_{\text{mut}}$ luôn chạm ngưỡng $m$ và kích hoạt **leo thang giả (*false escalation*)** lên frontier LLM, làm triệt tiêu lợi ích tiết kiệm chi phí của C3. Nhờ Tầng 1 AST lọc tức thì các trường hợp tầm thường ở chi phí \$0 và Tầng 2 SLM lọc bảo thủ các trường hợp ngữ nghĩa, C3 chỉ leo thang lên Tầng 2 LLM cho những đột biến thực sự có thể diệt nhưng đòi hỏi suy luận sâu.
3. **C3 khép kín bài toán chi phí – chất lượng cho toàn hệ thống:** Khi C1 giúp SLM tự giải đa số hàm đơn giản đến trung bình và C2 chặn đứng leo thang giả, C3 tập trung ngân sách API đắt tiền vào đúng những điểm nghẽn phức tạp (lỗi liên tiếp, đột biến cứng đầu, phụ thuộc liên tệp cao), đưa hệ thống lên **biên tối ưu Pareto** giữa chi phí USD và điểm đột biến.

---

## 3.6. Kiến trúc nâng cấp PyMutRoute v2.0 (`v0.2.0`)

Nhằm khắc phục triệt để hai nút thắt bộc lộ sau chiến dịch thực nghiệm v1.0 (thời gian thực thi trung bình 63,22 phút/dự án và tỷ lệ dương tính giả ở C2 Tầng 2 trên chuỗi ngoại lệ `raise`), phiên bản **PyMutRoute v2.0 (`v0.2.0`)** bổ sung bốn mô-đun nâng cấp tương thích ngược hoàn toàn với lõi C1–C2–C3:

1. **Thực thi song song cấp biểu tượng và bộ nhớ đệm chia sẻ (`V2.3.3/V2.3.5`):** `pipeline.py` điều phối các biểu tượng độc lập qua `ThreadPoolExecutor` có giới hạn (`W=6`), được bảo vệ bởi semaphore riêng cho từng tầng mô hình (khớp `OLLAMA_NUM_PARALLEL=6`), kết nối HTTP *keep-alive*, thu hẹp phạm vi đo độ phủ Pha A ở mức từng biểu tượng, khử trùng lặp hàm mục tiêu và lưu đệm phán quyết C2 theo mã băm SHA-256 (`CachedEquivalenceFilter`).
2. **Động cơ đột biến cô lập, gom lô diệt đột biến và dừng sớm thích ứng (`V2.1/V2.3.2`):** `MutationSession` cô lập `mutmut` trong bản sao workspace riêng (`PYTHONHASHSEED=0`, hủy nhóm tiến trình bằng `SIGKILL`), lưu đệm diff đột biến và xác minh trực tiếp qua biến `MUTANT_UNDER_TEST` để tránh lệ thuộc vào cache lỗi thời của `mutmut 3.8.1`. Hàm `group_mutants_for_batch()` gom nhóm đột biến liên quan theo lô (**`B=3`**) nhằm phân bổ chi phí suy luận và tái chạy `pytest`; cơ chế dừng sớm thích ứng Pha A và Pha B kết thúc ngay các vòng lặp đã bão hòa độ phủ hoặc không tiêu diệt thêm đột biến, đồng thời loại bỏ ứng viên trùng lặp hoặc thoái lui độ phủ *trước* khi gọi `mutmut`.
3. **Gia cố độ chính xác C2 v2 (`V2.2`):** Tầng 1 siết chặt kiểm tra biểu thức thuần túy, bổ sung **Luật 6 Bytecode TCE** và bốn chốt chặn xác định **Hard Non-Equivalent Veto Guards** (`check_non_equivalent_veto`: chuỗi ngoại lệ `raise`, giá trị tham số mặc định, khóa hoặc chuỗi hằng và hoán đổi `None`) gắn nhãn không tương đương tức thì trước khi chạm tới Tầng 2. Tầng 2 chuyển sang câu lệnh nhắc *counterexample-first* (yêu cầu tìm phản ví dụ phân biệt trước khi kết luận), nâng ngưỡng `confidence_threshold` từ 0,70 lên **0,85**, chặn điểm `NaN`/`Infinity` và hỗ trợ tùy chọn `self_consistency_passes`.
4. **Bộ định tuyến dự đoán Tri-Zone XGBoost hiệu chỉnh Platt (`V2.3.1`):** `PredictiveRouterPolicy` sử dụng 7 mô hình LOFO lồng nhau không rò rỉ dữ liệu (`results/models/predictive_router_lofo_*.json`) huấn luyện trên 14 đặc trưng AST tĩnh (đã `dedent`, không đọc đĩa trong `decide()`). Hai ngưỡng xác suất hiệu chỉnh $(\tau_{\text{low}}, \tau_{\text{high}}) = (0{,}85;\ 0{,}92)$ phân vùng biểu tượng thành ba miền: *Zone 1* (ưu tiên SLM nhanh), *Zone 2* (định tuyến phân tầng bảo thủ) và *Zone 3* (chuyển thẳng Tầng 2 LLM).

Toàn bộ quá trình hiện thực hóa, đóng gói và kiểm chứng chất lượng phần mềm của hệ thống được trình bày ở Chương 4, còn đánh giá thực nghiệm định lượng cho cả hai thế hệ v1.0 và v2.0 được phân tích chi tiết trong Chương 5.
