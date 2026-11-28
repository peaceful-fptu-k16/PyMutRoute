# Paper Note — CoverUp

- **Trích dẫn:** Juan Altmayer Pizzorno, Emery D. Berger, "CoverUp: Effective High Coverage Test Generation for Python", Proceedings of the ACM on Software Engineering (PACMSE, FSE) 2025. DOI: `10.1145/3729398` · https://arxiv.org/abs/2403.16218
- **BibTeX key:** `pizzorno2025coverup` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** https://github.com/plasma-umass/coverup · **License:** Apache-2.0 (`[CẦN KIỂM CHỨNG]` khi tải repo trong P1.2)

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Python |
| Mức (function/class/module/project) | Package / Multi-file Python |
| Dùng coverage feedback? | Có (đo lặp bằng `pytest-cov` / SlipCover, đưa dòng & nhánh chưa phủ vào prompt) |
| Dùng mutation feedback? | Không |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | Không (dùng thuần Frontier LLM API như GPT-4) |
| Mô hình | GPT-4 (và các mô hình OpenAI tương đương) |
| Benchmark | Tập dự án Python mã nguồn mở từ CodaMosa/Pynguin và tập đối chiếu với MuTAP |
| Kết quả chính (có số) | Median line+branch coverage **80%** trên mỗi module (vs. **47%** của CodaMosa); overall line+branch coverage **89%** (vs. **77%** của MuTAP). |

**Tóm tắt (3–5 câu):** CoverUp là công cụ sinh unit test hồi quy cho Python đạt độ phủ cao bằng cách kết hợp phân tích độ phủ động (line và branch coverage), trích xuất ngữ cảnh mã nguồn và phản hồi lỗi trực tiếp trong vòng lặp prompt. Thay vì gửi toàn bộ dự án, CoverUp chia nhỏ mã nguồn thành các đoạn mục tiêu cần phủ, chạy thử test sinh ra để đo coverage thực tế và yêu cầu LLM sửa test hoặc viết thêm test cho các nhánh còn sót. Thực nghiệm chứng minh CoverUp vượt xa CodaMosa (80% vs. 47% median line+branch coverage) và MuTAP (89% vs. 77%), đồng thời khẳng định hiệu quả đến từ sự kết hợp đồng bộ của các thành phần chứ không chỉ do bản thân LLM.

**Liên quan tới PyMutRoute:** C1 ☑ C2 ☐ C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** Dùng CoverUp làm **baseline SOTA chính** cho Python (chạy trên cả tập con CoverUp benchmark và MultiFileTest). PyMutRoute khác biệt ở 3 điểm cốt lõi: (1) bổ sung **C1** trích xuất call-graph liên tệp chính xác hơn cho dự án đa tệp, (2) tích hợp **mutation-guided refinement + bộ lọc equivalent mutant 2 tầng (C2)** vì coverage cao của CoverUp vẫn có thể cho mutation score và khả năng bắt bug thật thấp, và (3) **định tuyến leo thang SLM→LLM (C3)** để giảm mạnh chi phí API so với việc CoverUp gọi thuần Frontier LLM.
