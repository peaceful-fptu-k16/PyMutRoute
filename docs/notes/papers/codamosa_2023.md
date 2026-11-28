# Paper Note — CodaMosa

- **Trích dẫn:** Caroline Lemieux, Jeevana Priya Inala, Shuvendu K. Lahiri, Siddhartha Sen, "CodaMosa: Escaping Coverage Plateaus in Test Generation with Pre-trained Large Language Models", 2023 IEEE/ACM 45th International Conference on Software Engineering (ICSE), pp. 919–931, 2023. DOI: `10.1109/ICSE48619.2023.00085` · https://doi.org/10.1109/ICSE48619.2023.00085
- **BibTeX key:** `lemieux2023codamosa` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** https://github.com/microsoft/codamosa · **License:** MIT (`[CẦN KIỂM CHỨNG]` trong P1.2)

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Python |
| Mức (function/class/module/project) | Module / Package Python |
| Dùng coverage feedback? | Có (SBST DynaMOSA theo dõi coverage plateau và gọi LLM khi bão hòa) |
| Dùng mutation feedback? | Không |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | Không (chỉ giảm số lần gọi LLM bằng cách chạy SBST trước, vẫn dùng Codex API) |
| Mô hình | OpenAI Codex (`code-davinci-002`) + Pynguin (SBST) |
| Benchmark | 27 dự án Python mã nguồn mở (486 module) — trở thành benchmark chuẩn cho CoverUp |
| Kết quả chính (có số) | Vượt trội Pynguin (MOSA) trên phần lớn module nhờ thoát coverage plateau bằng các test case mẫu do LLM sinh ra (theo CoverUp FSE'25, CodaMosa đạt median 47% line+branch coverage trên tập đối chiếu). |

**Tóm tắt (3–5 câu):** CodaMosa là công trình tiên phong kết hợp Search-Based Software Testing (Pynguin/MOSA) với LLM để sinh unit test cho Python. Khi thuật toán tiến hóa SBST bị kẹt tại điểm bão hòa độ phủ (*coverage plateau*) do không tìm được đối số phức tạp hoặc cấu trúc gọi hàm hợp lệ, CodaMosa truy vấn Codex để sinh test case mẫu cho hàm chưa được phủ rồi nạp ngược vào quần thể tiến hóa của SBST. Nhờ đó, CodaMosa cải thiện đáng kể độ phủ nhánh so với Pynguin thuần túy và thiết lập bộ benchmark Python thực tế được cộng đồng tái sử dụng rộng rãi.

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☐ C3 ☐ · Mức va chạm: 🟢 thấp
**Cách ta khác biệt / dùng làm baseline?:** Ta dùng **Pynguin** làm baseline SBST thuần và **CoverUp** làm baseline LLM SOTA (đã chứng minh vượt CodaMosa 80% vs. 47%), đồng thời tái sử dụng tập con benchmark Python có nguồn gốc từ CodaMosa/CoverUp để so sánh công bằng. Khác với CodaMosa (dùng SBST làm lõi, test sinh ra khó đọc và không tối ưu mutation), PyMutRoute dùng vòng lặp agentic SLM→LLM kết hợp call-graph slicing (C1) và mutation testing có lọc equivalent mutant (C2).
