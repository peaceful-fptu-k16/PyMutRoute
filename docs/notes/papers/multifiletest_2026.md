# Paper Note — MultiFileTest (ProjectTest)

- **Trích dẫn:** Yibo Wang, Congying Xia, Wenting Zhao, Jiangshu Du, Chunyu Miao, Zhongfen Deng, Philip S. Yu, Chen Xing, "MultiFileTest: A Multi-File-Level LLM Unit Test Generation Benchmark and Impact of Error Fixing Mechanisms", Findings of the Association for Computational Linguistics (ACL), 2026 (arXiv:2502.06556v5). https://arxiv.org/abs/2502.06556
- **BibTeX key:** `wang2026multifiletest` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** https://github.com/YiboWANG214/ProjectTest · **License:** `[CẦN KIỂM CHỨNG]` (sẽ kiểm tra trong P1.2)

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Python, Java, JavaScript |
| Mức (function/class/module/project) | **Multi-File / Project-level** |
| Dùng coverage feedback? | Có (đánh giá độ phủ và tác động của cơ chế sửa lỗi) |
| Dùng mutation feedback? | Không |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | Không (đánh giá 11 frontier LLMs) |
| Mô hình | 11 frontier LLMs (bao gồm Gemini-3.0-Pro, GPT-4, Claude, v.v.) |
| Benchmark | **60 dự án chất lượng cao (20 dự án/ngôn ngữ: Python, Java, JavaScript)** có kích thước vừa phải và phụ thuộc liên tệp |
| Kết quả chính (có số) | Hầu hết trong 11 frontier LLMs chỉ đạt hiệu năng trung bình trên MultiFileTest; phân tích lỗi cho thấy ngay cả mô hình rất mạnh như Gemini-3.0-Pro vẫn mắc lỗi nghiêm trọng về **executability và cascade errors**; cơ chế sửa lỗi (manual/self-error-fixing) cải thiện đáng kể tiềm năng sinh test. |

**Tóm tắt (3–5 câu):** MultiFileTest (tên ban đầu ở bản v1 là ProjectTest) khắc phục hạn chế lớn của các benchmark sinh unit test cũ vốn chỉ dừng ở mức hàm hoặc class đơn tệp. Tác giả xây dựng 20 dự án đa tệp thực tế cho mỗi ngôn ngữ (Python, Java, JavaScript) và đánh giá 11 frontier LLMs. Kết quả cho thấy các LLM hàng đầu vẫn gặp rất nhiều lỗi thực thi (import, phụ thuộc liên tệp, lỗi dây chuyền/cascade errors) khi chuyển sang mã nguồn đa tệp, đồng thời khẳng định vai trò thiết yếu của ngữ cảnh liên tệp và vòng lặp sửa lỗi dựa trên thực thi.

**Liên quan tới PyMutRoute:** C1 ☑ (động lực & benchmark chính) C2 ☐ C3 ☐ · Mức va chạm: 🟢 thấp (Benchmark)
**Cách ta khác biệt / dùng làm baseline?:** Tập con **20 dự án Python** của MultiFileTest là **benchmark chính** của PyMutRoute cho RQ1–RQ4. Phân tích lỗi trong bài báo này chính là bằng chứng học thuật trực tiếp biện minh cho **C1 (Cross-File AST & Call-Graph Context Slicing)** nhằm loại bỏ lỗi import/dependency và cho vòng lặp sửa lỗi thực thi trong **C3**.
