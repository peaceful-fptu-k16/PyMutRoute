# Đề cương Nghiên cứu & Đề án Thạc sĩ Kỹ thuật Phần mềm (AI4SE)

> [!IMPORTANT]
> Đề cương này được thiết kế theo mô hình **Design Science Research (1 mũi tên trúng 2 đích)**: sản phẩm phần mềm hoàn chỉnh dùng để bảo vệ **Đề án Thạc sĩ KTPM**, đồng thời lõi thuật toán và bộ thực nghiệm đáp ứng tiêu chuẩn công bố tại hội nghị quốc tế uy tín (**SANER, APSEC, MSR**) hoặc mở rộng lên tạp chí **Scopus Q1–Q2 (IST, JSS)**.

---

## 1. Tên đề tài & Tên công cụ gợi ý

* **Tên công cụ (Tool Name):** **PyMutRoute** *(hoặc **SliceMutAgent**)*
* **Tên Đề án Thạc sĩ (Tiếng Việt):**
  *Nghiên cứu và phát triển hệ thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định tuyến mô hình ngôn ngữ và kiểm thử đột biến.*
* **Tên Bài báo khoa học (Tiếng Anh):**
  *Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing, Equivalent Mutant Filtering, and Cascaded SLM–LLM Routing*

---

## 2. Đối chiếu tình hình nghiên cứu (SOTA 2023–2026) & Điểm mới

Để vượt qua vòng phản biện quốc tế, đề tài định vị rõ ràng sự khác biệt so với các công trình hiện có:

| Công trình (SOTA) | Mức độ mã nguồn | Tối ưu Coverage | Tối ưu Mutation | Lọc Equivalent Mutant | Tối ưu chi phí (SLM–LLM) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **CodaMosa** (ICSE 2023) | Module/Package (Python) | ✅ (SBST+LLM) | ❌ | ❌ | ❌ |
| **MuTAP** (IST 2024) | Hàm đơn lẻ (Python) | Gián tiếp | ✅ | ❌ | ❌ |
| **HITS** (ASE 2024) | Hàm phức tạp (Java, intra-method slicing) | ✅ | ❌ | ❌ | ❌ |
| **CoverUp** (FSE 2025) | Package/Multi-file (Python) | ✅ (`pytest-cov`) | ❌ | ❌ | ❌ (API đắt tiền) |
| **Meta ACH** (FSE 2025, DOI `10.1145/3696630.3728544`) | Class (Android Kotlin nội bộ) | ❌ | ✅ (Targeted) | ✅ (LLM agent) | ❌ (Nội bộ Meta) |
| **Straubinger et al.** (arXiv 2025) | Hàm/Module (Python) | ✅ | ✅ (Sci. Debugging) | Một phần (đánh giá) | ❌ (Chi phí cao, tới 7,29× token) |
| **MutGen** (IEEE TSE 2026) | Hàm đơn lẻ (Java — HumanEval/LeetCode) | ✅ | ✅ | ❌ | ❌ |
| **AdverTest** (arXiv 2026 v3) | Class/Hàm (Java Defects4J/GrowingBugs & Python SWE-Rebench) | ✅ | ✅ (Adversarial) | ❌ | ❌ (2 agent LLM) |
| **SWE-Router** (ICML'26 DL4C) | Repo (Issue Repair, không phải Test Gen) | ❌ | ❌ | ❌ | ✅ (Temporal Routing) |
| **PyMutRoute (Đề xuất)** | **Multi-File Python (Call-Graph Slicing)** | **✅** | **✅ (`mutmut`)** | **✅ (2 tầng AST+SLM)** | **✅ (Cascaded SLM–LLM)** |

### 3 Đóng góp khoa học cốt lõi (Novelty) & Tính cộng hưởng chặt (Synergy)
1. **C1 — Cross-File AST & Call-Graph Context Slicing theo ngân sách token cho Python:** Khác với cơ chế lấy ngữ cảnh mức module/file của CoverUp hay slicing nội hàm của HITS, C1 xây dựng đồ thị lời gọi liên tệp có xử lý relative imports, re-exports và chữ ký kiểu (type stubs/docstrings), nén đúng ngữ cảnh tối thiểu (hàm đích + callee 1–2 hop + imports) phù hợp với cửa sổ ngữ cảnh hiệu dụng nhỏ của SLM 7B.
2. **C2 — Bộ lọc Equivalent Mutant 2 tầng đặc thù cho Python:** *(Tách biệt hoàn toàn với kỹ thuật Coverage-Masked Mutation có sẵn của `mutmut` vốn chỉ cắt giảm không gian tìm kiếm ở tầng hạ tầng.)* Vì kỹ thuật TCE (so sánh bytecode biên dịch) không áp dụng trực tiếp cho Python thông dịch, **Tầng 1** áp dụng bộ luật phân tích tĩnh AST lọc các mẫu *trivial equivalent mutants* đặc thù Python (docstring/comment, type annotation, nhánh chết, phép biến đổi hằng/toán tử bất biến); **Tầng 2** dùng bộ phân loại SLM 7B với ngưỡng tin cậy bảo thủ để giảm thiểu *false positive* (tránh bỏ sót mutant có thể diệt).
3. **C3 — Định tuyến leo thang SLM→LLM không cần huấn luyện dựa trên tín hiệu thực thi (Training-Free Execution-Guided Cascaded Routing):** Khác với AutoMix (tự kiểm chứng nhiễu) hay SWE-Router (cần huấn luyện value model trên dữ liệu quỹ đạo cho SWE-bench), C3 khai thác trực tiếp tín hiệu thực thi xác định của kiểm thử (`pytest` + `mutmut`): ưu tiên chạy **SLM cục bộ** (`Qwen2.5-Coder-7B`), chỉ leo thang (*escalate*) lên **Frontier LLM API** khi fail kiểm thử sau $k$ vòng, mutant sống dai sau $m$ vòng, hoặc độ phức tạp phụ thuộc liên tệp vượt ngưỡng $T$.

> [!NOTE]
> **Tại sao C1 + C2 + C3 là một kiến trúc cộng hưởng chặt chứ không phải ghép nối rời rạc?**
> - **C1 → C3 & C2:** Ngữ cảnh đa tệp nén tối thiểu là điều kiện tiên quyết để SLM 7B đủ sức tự giải đa số tác vụ ở Tier 1 và phân loại equivalent mutant chính xác mà không bị loãng ngữ cảnh.
> - **C2 → C3:** Nếu không có C2, các *equivalent mutant* không thể diệt sẽ luôn sống quá $m$ vòng và liên tục kích hoạt leo thang sai lên Frontier LLM ở C3, làm sụp đổ hoàn toàn lợi ích tiết kiệm chi phí.

---

## 3. Bộ Câu hỏi Nghiên cứu (Research Questions)

* **RQ1 (Effectiveness — Hiệu quả kiểm thử):** So với các phương pháp đối chứng (`Pynguin`, `CoverUp`, `Pure-SLM Agent`, và `Pure-Frontier LLM Agent` — trong đó bản *w/o C1,C2* đóng vai trò baseline mutation-guided LLM thuần túy), **PyMutRoute** cải thiện bao nhiêu % về *Pass Rate*, *Line/Branch Coverage*, *Mutation Score* và *Real Bug Detection Rate*?
* **RQ2 (Efficiency — Hiệu quả chi phí & Đường biên Pareto):** Cơ chế định tuyến lai SLM–LLM giảm được bao nhiêu % chi phí token và độ trễ API so với việc dùng thuần Frontier LLM trong khi vẫn giữ được chất lượng bộ test tương đương?
* **RQ3 (Ablation Study — Đóng góp từng thành phần):** Mỗi thành phần đề xuất (*Call-Graph Slicing*, *Equivalent Mutant Filtering*, *Cascaded Routing*) đóng góp cụ thể bao nhiêu vào độ chính xác và chi phí?
* **RQ4 (Failure & Robustness Analysis — Phân tích lỗi):** Những loại nhánh mã nguồn hoặc đột biến nào mà ngay cả tầng LLM API vẫn thất bại trên Python đa tệp (ví dụ: async I/O, dynamic typing, external state mocking)?

---

## 4. Kiến trúc hệ thống (System Architecture)

```mermaid
flowchart TD
    Repo["Multi-File Python Repository"] --> Static["Module 1: AST & Call-Graph Slicer\n(tree-sitter / Python ast)"]
    Static --> Context["Minimal Cross-File Context\n(Target Function + Callees + Types + Imports)"]
    
    Context --> Router{"Module 2: Cascaded Router\n(Execution-Guided)"}
    Router -->|"Default / Easy Task"| SLM["Tier 1: Local SLM\n(Qwen2.5-Coder-7B via Ollama/vLLM)"]
    Router -->|"Escalation Trigger:\nFail > k rounds / Stubborn Mutant /\nHigh Cross-File Complexity"| LLM["Tier 2: Frontier LLM API\n(GPT-4o / Claude / DeepSeek)"]
    
    SLM --> TestGen["Generated pytest Test Suite"]
    LLM --> TestGen
    
    TestGen --> Exec["Module 3: Sandbox Runner\n(pytest + pytest-cov)"]
    Exec -->|"Syntax / Import / Assertion Error"| Router
    Exec -->|"Pass & Coverage Report"| CovCheck{"Coverage Target\nReached?"}
    CovCheck -->|"Uncovered Branches"| Router
    
    CovCheck -->|"Yes"| Mut["Module 4: Mutation Engine\n(mutmut on Covered Lines)"]
    Mut --> EqFilter["2-Stage Equivalent Mutant Filter\n(AST Rules + SLM Classifier)"]
    EqFilter -->|"Surviving Non-Equivalent Mutants"| Router
    EqFilter -->|"All Killed / Budget Met"| Output["Module 5: Verified Test Suite +\nCLI / GitHub Action / Web Dashboard"]
```

---

## 5. Thiết kế thực nghiệm (Experimental Setup)

### 5.1. Bộ dữ liệu chuẩn (Benchmarks)
1. **ProjectTest / MultiFileTest (Python subset — 20 dự án đa tệp thực tế):** Đánh giá trực tiếp năng lực xử lý phụ thuộc liên tệp, import và mocking *(có báo cáo thêm theo nhóm họ dự án để kiểm soát tính trùng lặp của nhóm `rlcard` / `fuzzywuzzy–thefuzz`)*.
2. **CoverUp Benchmark (tập con các gói Python thực tế từ CodaMosa/Pynguin):** Cho phép so sánh công bằng (head-to-head) với kết quả đã công bố của `CoverUp` và `CodaMosa`.
3. **Tập kiểm chứng lỗi thật (Real Bug Detection — Giao thức Regression Testing):** Chọn **20–30 lỗi thực tế** từ `BugsInPy` (và/hoặc tập con `SWT-bench` có phiên bản buggy/fixed). Áp dụng giao thức **regression testing** (phù hợp phát hiện của Zhao et al., ISSTA 2026): sinh bộ test trên phiên bản **fixed** của hàm/tệp liên quan, sau đó chạy lại trên phiên bản **buggy**; một bug được tính là phát hiện thành công khi test **PASS trên fixed và FAIL trên buggy**.

### 5.2. Các phương pháp đối chứng (Baselines)
* **Pynguin** (Search-Based Software Testing truyền thống cho Python).
* **CoverUp** (SOTA Coverage-guided LLM test generation — FSE 2025).
* **Pure-SLM Agent** (`Qwen2.5-Coder-7B` chạy toàn bộ pipeline — để đo mức cải thiện khi có leo thang).
* **Pure-Frontier LLM Agent** (Chạy toàn bộ pipeline bằng LLM API; kèm biến thể *w/o C1,C2* làm baseline *naive mutation-guided LLM* để so sánh công bằng với hướng mutation-guided và đo cận trên chất lượng/chi phí).

### 5.3. Độ đo đánh giá & Thiết kế Thực nghiệm Sâu (Metrics & Deep Analysis)
* **Chất lượng kiểm thử:** Compilation/Execution Pass Rate (%), Line Coverage (%), Branch Coverage (%), **Mutation Score (%)**, và **Real Bug Detection Rate (%)** trên tập lỗi thật.
* **Kiểm định thủ công Bộ lọc Equivalent Mutant:** Gán nhãn thủ công **150–200 surviving mutants** làm tập chuẩn (*ground truth*) để báo cáo đầy đủ **Confusion Matrix (Precision, Recall, F1-score)** của bộ lọc 2 tầng.
* **Hiệu quả kinh tế & Đường biên Pareto:** Tổng số Token API tiêu thụ, Chi phí thực tế (USD / 100 dòng code), Thời gian thực thi (giây), Tỷ lệ tác vụ do SLM tự xử lý thành công (%), kèm biểu đồ **Pareto Frontier (Chi phí USD vs. Mutation Score)**.
* **Khảo sát độ nhạy (Sensitivity Analysis) & Ablation Study:** Khảo sát ảnh hưởng của các ngưỡng leo thang ($k \in \{1, 2, 3\}$, $m \in \{1, 2\}$, ngưỡng phức tạp $T$) và tắt từng module (*w/o Call-Graph Slicing*, *w/o Equivalent Mutant Filter*, *w/o Cascaded Routing*) để chứng minh đóng góp khoa học độc lập của từng thành phần.

### 5.4. Hạ tầng triển khai
* **Tier 1 (SLM):** `Qwen2.5-Coder-7B-Instruct` (quantized 4-bit/8-bit chạy qua Ollama hoặc vLLM trên GPU 8–12GB VRAM / Google Colab).
* **Tier 2 (Frontier API):** 1–2 API mạnh và tối ưu chi phí (ví dụ `GPT-4o` hoặc `Claude Sonnet` / `DeepSeek-V3`), dự kiến ngân sách thực nghiệm toàn khóa khoảng **\$20–\$50**.

---

## 6. Sản phẩm phần mềm cho Đề án Thạc sĩ KTPM

Để gây ấn tượng mạnh với Hội đồng bảo vệ Đề án chuyên ngành Kỹ thuật phần mềm, hệ thống sẽ được đóng gói thành 3 giao diện sử dụng thực tế:
1. **Python CLI Package (`pymutroute`):** Cài đặt qua `pip`, hỗ trợ cấu hình YAML (ngân sách token tối đa, ngưỡng leo thang $k, m, T$, chọn model SLM/LLM).
2. **GitHub Action Integration:** Tự động chạy khi có Pull Request mới, sinh unit test cho các file Python bị thay đổi và bình luận báo cáo Coverage/Mutation lên PR.
3. **Web Dashboard (Streamlit + FastAPI):**
   * Hiển thị Call-Graph của các file được phân tích.
   * Biểu đồ tiến trình tăng Coverage & Mutation Score theo từng vòng lặp Agent.
   * Biểu đồ so sánh chi phí Token thực tế vs. ước tính nếu dùng thuần Frontier LLM.
   * Danh sách các surviving mutants và test case mới sinh (cho phép lập trình viên duyệt và tải về).

---

## 7. Lộ trình thực hiện 6 tháng (24 tuần)

| Giai đoạn | Thời gian | Mục tiêu & Sản phẩm bàn giao |
| :--- | :--- | :--- |
| **Giai đoạn 1: Khởi động & Khảo sát** | Tuần 1–4 | Cài đặt môi trường `ProjectTest`, `CoverUp` & tập con `BugsInPy`/`SWT-bench`; chạy thử baseline `CoverUp` và `Pynguin`; hoàn thiện chương Tổng quan (Related Work). |
| **Giai đoạn 2: Xây dựng Lõi Engine** | Tuần 5–10 | Cài đặt Module AST/Call-Graph Slicer (`tree-sitter`/`ast`), Sandbox `pytest-cov` + `mutmut`, Bộ lọc Equivalent Mutant 2 tầng và Cascaded Router (Ollama + API). |
| **Giai đoạn 3: Đóng gói Sản phẩm KTPM** | Tuần 11–14 | Hoàn thiện Python CLI, GitHub Action và Web Dashboard (Streamlit/FastAPI); viết bộ unit test & tài liệu kỹ thuật cho chính công cụ. |
| **Giai đoạn 4: Thực nghiệm & Ablation** | Tuần 15–19 | Chạy thực nghiệm trên 20 dự án `ProjectTest`, tập con `CoverUp` và 20–30 bug thật; chạy Ablation Study & Sensitivity Analysis; gán nhãn thủ công 150–200 mutants; vẽ đường biên Pareto. |
| **Giai đoạn 5: Viết Paper & Đề án** | Tuần 20–24 | Viết bản thảo tiếng Anh nộp hội nghị mục tiêu (xem Mục 8); hoàn thiện quyển Đề án Thạc sĩ, Replication Package (GitHub + Zenodo) và slide bảo vệ. |

---

## 8. Chiến lược nộp bài & Lịch Hội nghị quốc tế dự kiến (2027)

Tính từ mốc khởi động **cuối tháng 11/2026** với kế hoạch hoàn thành bản thảo vào **tháng 5–6/2027**, dưới đây là các đích đến phù hợp nhất (ưu tiên theo độ khớp tiến độ và tỷ lệ thành công):

| Hội nghị / Tạp chí | Xếp hạng / Uy tín | Track phù hợp nhất | Hạn nộp dự kiến (CFP) | Đánh giá độ khớp |
| :--- | :--- | :--- | :--- | :--- |
| **ASE 2027** *(IEEE/ACM)* | **CORE A\*** / CCF A | **Tools & Datasets / Tool Demo Track** (4–6 trang) | Tháng 6–7/2027 *(Research Track khoảng tháng 5/2027)* | **Rất cao** cho Tool Track — vừa khớp tháng 6, uy tín cực lớn |
| **APSEC 2027** *(IEEE)* | **CORE B/C** / Scopus | **Technical Track** (10 trang) hoặc **Tool Demo** | Tháng 7–8/2027 | **Chắc suất nhất** cho Research Track trong khu vực Châu Á–Thái Bình Dương |
| **QRS 2027** *(IEEE)* | **CORE C** / Scopus (IEEE) | **Regular Research Paper** | Tháng 3–4/2027 | Tốt nếu đẩy nhanh thực nghiệm xong vào tháng 4 |
| **SANER 2028** *(IEEE)* | **CORE A** / CCF B | **Agentic AI4SE Track** hoặc **Tool Demo Track** | Tháng 9–10/2027 *(SANER 2027 đã đóng sổ 09/2026)* | **Cực kỳ khớp chủ đề** (SANER có hẳn track riêng *Agentic AI4SE*) |
| **KSE / SOICT 2027** | IEEE / ACM (Scopus) | **Full Paper** | Tháng 7–9/2027 | Phương án dự phòng an toàn để đảm bảo có bài bảo vệ Thạc sĩ |
| **IST / JSS** *(Elsevier)* | **Scopus Q1** (ISI/SCIE) | **Journal Extension** (18–25 trang) | Nộp quanh năm (*Rolling*) | **Bước 2 sau hội nghị**: mở rộng thêm ~30% thực nghiệm để xuất bản tạp chí Q1 |

> [!TIP]
> **Chiến lược khuyến nghị (2 bước):**
> 1. **Tháng 6–7/2027:** Nộp **APSEC 2027 (Technical Track)** hoặc **ASE 2027 (Tool Demo Track)** để kịp có kết quả phục vụ bảo vệ Đề án Thạc sĩ.
> 2. **Quý 4/2027 (sau bảo vệ):** Nếu muốn nâng cấp hồ sơ học thuật, mở rộng thêm mô hình SLM và phân tích sâu hơn về Real Bug Detection để nộp **SANER 2028 (Agentic AI4SE Track)** hoặc bản mở rộng cho tạp chí **Q1 (IST / JSS)**.

---

## 9. Các rủi ro cần kiểm soát sớm (Threats to Validity)

> [!WARNING]
> * **Tốc độ chạy `mutmut` trên dự án lớn:** Mutation testing có thể chậm nếu sinh quá nhiều mutant. *Giải pháp:* Chỉ mutate các dòng thuộc hàm mục tiêu đã được phủ bởi test (Coverage-Masked Mutation) và áp dụng giới hạn timeout chặt cho mỗi lần chạy `pytest`.
> * **Biến động kết quả của LLM (Non-determinism):** Reviewer quốc tế hay bắt bẻ vấn đề này. *Giải pháp:* Cố định `temperature = 0` (hoặc `0.2`), chạy lặp 3 lần trên tập con để báo cáo độ lệch chuẩn, và ghi log toàn bộ prompt/response vào Replication Package.
> * **Rò rỉ dữ liệu (Data Contamination):** Ghi rõ mốc thời gian phát hành của `ProjectTest` (2025) và kiểm tra xem các repo có nằm ngoài tập train của SLM hay không, đồng thời trình bày minh bạch trong mục *Threats to Validity*.
