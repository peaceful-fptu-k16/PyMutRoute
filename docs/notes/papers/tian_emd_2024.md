# Paper Note — Tian et al. (LLM Equivalent Mutant Detection)

- **Trích dẫn:** Zhao Tian, Honglin Shu, Dong Wang, Xuejie Cao, Yasutaka Kamei, Junjie Chen, "Large Language Models for Equivalent Mutant Detection: How Far Are We?", Proceedings of the 33rd ACM SIGSOFT International Symposium on Software Testing and Analysis (ISSTA), 2024. https://arxiv.org/abs/2408.01760
- **BibTeX key:** `tian2024emd` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** `[CẦN KIỂM CHỨNG]` · **License:** `[CẦN KIỂM CHỨNG]`

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Java (mở rộng sang Java + C trong Shu et al. 2026 `arXiv:2607.00511`) |
| Mức (function/class/module/project) | Method-level mutant pairs |
| Dùng coverage feedback? | Không (nghiên cứu chuyên biệt cho bài toán EMD) |
| Dùng mutation feedback? | Có (đánh giá trực tiếp trên cặp mã gốc–mutant) |
| Lọc equivalent mutant? | **Có (trọng tâm chính của bài báo)** |
| Tối ưu chi phí / dùng SLM? | Có đánh giá ảnh hưởng kích thước mô hình, thời gian huấn luyện và suy luận |
| Mô hình | Nhiều Code LLMs & chiến lược (prompting, fine-tuning, fine-tuned code embedding) |
| Benchmark | **3.302** cặp mutant mức phương thức bằng Java |
| Kết quả chính (có số) | Kỹ thuật dựa trên LLM vượt trội các phương pháp EMD truyền thống với mức cải thiện trung bình **+35.69% F1-score**; chiến lược fine-tuned code embedding đạt hiệu quả cao nhất đồng thời giữ cân bằng tốt giữa độ chính xác và chi phí thời gian suy luận. |

**Tóm tắt (3–5 câu):** Bài báo là nghiên cứu thực nghiệm quy mô lớn đầu tiên đánh giá năng lực của LLM trong bài toán phát hiện đột biến tương đương (Equivalent Mutant Detection — EMD) trên 3.302 cặp mutant Java. Tác giả so sánh nhiều chiến lược sử dụng LLM với các công cụ EMD truyền thống (dựa trên phân tích tĩnh và học máy), phân tích tính trực giao giữa các kỹ thuật cũng như chi phí thời gian huấn luyện/suy luận. Kết quả cho thấy LLM nắm bắt ngữ nghĩa chương trình tốt hơn hẳn (+35.69% F1-score trung bình) và vẫn giữ thời gian suy luận thực tế (bản mở rộng 2026 `arXiv:2607.00511` còn chứng minh khả năng tổng quát hóa đa ngôn ngữ sang C).

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☑ (nền tảng trực tiếp cho Tầng 2 của C2) C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** Tian et al. nghiên cứu bài toán EMD **độc lập** (offline classification) trên Java/C, chưa tích hợp trực tiếp vào một hệ thống sinh unit test đầu-cuối cho Python. PyMutRoute kế thừa phát hiện này để thiết kế **C2 (Two-Stage Equivalent Mutant Filter)** chuyên biệt cho Python: Tầng 1 dùng luật AST tĩnh + Coverage Mask (chi phí ~0, không cần compiler tối ưu như TCE) để lọc nhanh các mẫu tầm thường, và Tầng 2 dùng **SLM 7B cục bộ** để phân loại các surviving mutants còn lại ngay trong vòng lặp sinh test — tránh tốn ngân sách API cho Tier-2 LLM.
