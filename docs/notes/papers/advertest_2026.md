# Paper Note — AdverTest

- **Trích dẫn:** Pengyu Chang, Yixiong Fang, Silin Chen, Yuling Shi, Beijun Shen, Xiaodong Gu, "Test vs Mutant: Adversarial LLM Agents for Robust Unit Test Generation", arXiv:2602.08146, 2026. https://arxiv.org/abs/2602.08146
- **BibTeX key:** `chang2026advertest` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** `[CẦN KIỂM CHỨNG]` · **License:** `[CẦN KIỂM CHỨNG]`

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Java (Defects4J) |
| Mức (function/class/module/project) | Class / Method |
| Dùng coverage feedback? | Có (đồng dẫn đường bởi coverage và mutation score) |
| Dùng mutation feedback? | Có (vòng lặp đối kháng giữa Test Agent T và Mutant Agent M) |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | Không (dùng 2 tác tử LLM chạy đối kháng nhiều vòng → chi phí API cao) |
| Mô hình | Frontier LLMs |
| Benchmark | Defects4J (Java) |
| Kết quả chính (có số) | Trên Defects4J, AdverTest cải thiện tỷ lệ phát hiện lỗi (**fault detection rate**) **+8.56%** so với phương pháp LLM tốt nhất hiện có và **+63.30%** so với EvoSuite, đồng thời tăng line & branch coverage. |

**Tóm tắt (3–5 câu):** AdverTest đề xuất kiến trúc đa tác tử đối kháng gồm Test Agent ($T$) và Mutant Agent ($M$) nhằm nâng cao khả năng phát hiện lỗi thực tế ở các trường hợp biên (corner cases). Trong mỗi vòng lặp, $M$ liên tục tạo ra các mutant mới nhằm khai thác điểm mù của bộ test hiện tại, còn $T$ tinh chỉnh bộ test để diệt các mutant khó đó; quá trình đồng tiến hóa được dẫn đường bởi cả code coverage lẫn mutation score. Thực nghiệm trên Defects4J chứng minh cách tiếp cận kết hợp coverage và mutation tăng rõ rệt tỷ lệ phát hiện bug (+8.56% so với LLM SOTA).

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☑ (một phần: coverage + mutation co-evolution) C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** AdverTest chạy trên **Java (Defects4J)** và có chi phí gọi LLM rất lớn do vận hành đồng thời hai tác tử LLM ($T$ và $M$) qua nhiều vòng mà **không có cơ chế lọc equivalent mutant (C2)** và **không có định tuyến chi phí SLM–LLM (C3)**. PyMutRoute nhắm trực tiếp **Python đa tệp** (C1), dùng công cụ mutation xác định nhẹ (`mutmut` có coverage mask) kết hợp bộ lọc equivalent mutant 2 tầng (C2), và định tuyến SLM→LLM (C3) để giữ chi phí thấp.
