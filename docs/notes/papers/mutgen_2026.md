# Paper Note — MutGen

- **Trích dẫn:** Guancheng Wang, Qinghua Xu, Lionel Briand, Kui Liu, "Mutation-Guided Unit Test Generation with a Large Language Model", IEEE Transactions on Software Engineering (TSE), 2026. DOI: `10.1109/TSE.2026.3682975` · https://arxiv.org/abs/2506.02954
- **BibTeX key:** `wang2026mutgen` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** `[CẦN KIỂM CHỨNG]` (từ bản TSE 2026 / arXiv:2506.02954v8) · **License:** `[CẦN KIỂM CHỨNG]`

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Java (đối chiếu EvoSuite) `[CẦN KIỂM CHỨNG: kiểm tra xem có subset Python không]` |
| Mức (function/class/module/project) | Method / Class (204 subjects từ 2 benchmarks) |
| Dùng coverage feedback? | Có (kết hợp phân tích coverage và mutation) |
| Dùng mutation feedback? | Có (đưa phản hồi mutation trực tiếp vào prompt + cơ chế sinh lặp) |
| Lọc equivalent mutant? | Hạn chế (chỉ phân tích nguyên nhân mutant sống/không phủ, không có bộ lọc 2 tầng tự động trước khi gọi LLM) |
| Tối ưu chi phí / dùng SLM? | Không |
| Mô hình | Frontier LLMs |
| Benchmark | 204 đối tượng từ 2 benchmark chuẩn (đối chiếu với EvoSuite và vanilla prompt) |
| Kết quả chính (có số) | Chứng minh trường hợp bộ test đạt **100% coverage** nhưng chỉ có **4% mutation score**; MutGen vượt trội đáng kể cả EvoSuite lẫn chiến lược vanilla prompt về mutation score trên 204 đối tượng nhờ cơ chế phản hồi mutation lặp. |

**Tóm tắt (3–5 câu):** MutGen chỉ ra điểm yếu chí mạng của xu hướng tối ưu hóa code coverage đơn thuần trong nghiên cứu sinh test bằng LLM: một bộ test có thể đạt tới 100% line/branch coverage nhưng chỉ đạt 4% mutation score. Để khắc phục, MutGen đưa trực tiếp phản hồi kiểm thử đột biến vào prompt và áp dụng cơ chế sinh lặp nhằm thúc đẩy LLM tiêu diệt thêm các mutant còn sống. Bên cạnh việc vượt trội EvoSuite và vanilla prompt trên 204 đối tượng, bài báo còn phân tích chi tiết nguyên nhân tồn tại của live/uncovered mutants và tác động của từng toán tử đột biến.

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☑ (một phần: mutation-guided lặp) C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** MutGen củng cố trực tiếp động lực của PyMutRoute (coverage cao ≠ mutation score cao), nhưng vẫn còn 3 khoảng trống lớn mà PyMutRoute giải quyết: (1) không giải bài toán **ngữ cảnh liên tệp cho dự án Python đa tệp (C1)**, (2) không có **bộ lọc equivalent mutant 2 tầng tự động (C2)** để chặn vòng lặp lãng phí vào mutant tương đương, và (3) không có **định tuyến chi phí SLM→LLM (C3)** khiến vòng lặp mutation tiêu tốn nhiều token API.
