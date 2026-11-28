# Paper Note — MuTAP

- **Trích dẫn:** Arghavan Moradi Dakhel, Amin Nikanjam, Vahid Majdinasab, Foutse Khomh, Michel C. Desmarais, "Effective Test Generation Using Pre-trained Large Language Models and Mutation Testing", Information and Software Technology (IST), Vol. 171, 107468, 2024. DOI: `10.1016/j.infsof.2024.107468` · https://arxiv.org/abs/2308.16557
- **BibTeX key:** `dakhel2024mutap` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** `[CẦN KIỂM CHỨNG]` (repo artifact từ bản IST 2024) · **License:** `[CẦN KIỂM CHỨNG]`

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Python |
| Mức (function/class/module/project) | Function đơn lẻ |
| Dùng coverage feedback? | Gián tiếp (tập trung sửa lỗi cú pháp/assertion và diệt mutant) |
| Dùng mutation feedback? | Có (đưa surviving mutants vào prompt để LLM sinh test bổ sung) |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | Không |
| Mô hình | Codex / GPT-3.5 / các pre-trained Code LLMs |
| Benchmark | Tập hàm Python lỗi do người viết & synthetic buggy benchmarks (HumanEval / Refactory) |
| Kết quả chính (có số) | Phát hiện thêm tới **28%** đoạn mã lỗi do người viết (trong đó **17%** bị cả Pynguin lẫn zero/few-shot LLM bỏ sót); đạt **93.57%** Mutation Score trên synthetic buggy code. |

**Tóm tắt (3–5 câu):** MuTAP giải quyết hạn chế cố hữu của các phương pháp sinh test chỉ tối ưu code coverage — vốn có tương quan yếu với khả năng phát hiện lỗi thực tế. Công cụ hoạt động không cần mô tả ngôn ngữ tự nhiên của hàm đích: sau khi sinh bộ test khởi tạo và sửa lỗi cú pháp/chức năng, MuTAP chạy kiểm thử đột biến rồi bổ sung trực tiếp các *surviving mutants* vào prompt để ép LLM viết test case diệt chúng. Kết quả cho thấy MuTAP vượt trội Pynguin và các chiến lược zero-shot/few-shot LLM cả về mutation score (93.57%) lẫn tỷ lệ phát hiện bug (+28%).

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☑ (một phần: mutation-guided) C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** MuTAP chỉ xử lý **hàm Python đơn lẻ** (không giải quyết được import/call-graph liên tệp như MultiFileTest), **không có bộ lọc equivalent mutant** (dẫn tới tốn vòng lặp gọi LLM vô ích cho các mutant không thể diệt), và **không tối ưu chi phí bằng SLM→LLM routing**. PyMutRoute kế thừa ý tưởng phản hồi surviving mutants của MuTAP nhưng mở rộng lên mức dự án đa tệp (C1), lọc equivalent mutant 2 tầng + coverage-masked mutation (C2), và định tuyến SLM→LLM (C3).
