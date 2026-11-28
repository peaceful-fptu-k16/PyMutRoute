# Paper Note — Meta ACH

- **Trích dẫn:** Christopher Foster, Abhishek Gulati, Mark Harman, Inna Harper, Ke Mao, Jillian Ritchey, Hervé Robert, Shubho Sengupta, "Mutation-Guided LLM-based Test Generation at Meta", FSE 2025 Industry Track (arXiv:2501.12862), 2025. https://arxiv.org/abs/2501.12862
- **BibTeX key:** `foster2025ach` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** Không công khai (hệ thống nội bộ của Meta) · **License:** Proprietary

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Kotlin (Android) |
| Mức (function/class/module/project) | Class (10.795 Android Kotlin classes trên 7 nền tảng Meta) |
| Dùng coverage feedback? | Không (tập trung sinh mutant nhắm mục tiêu theo vấn đề quan tâm) |
| Dùng mutation feedback? | Có (LLM sinh mutant mục tiêu + LLM sinh test diệt mutant) |
| Lọc equivalent mutant? | Có (LLM-based equivalent mutant detection agent + pre-processing) |
| Tối ưu chi phí / dùng SLM? | Không (hạ tầng LLM nội bộ quy mô lớn của Meta) |
| Mô hình | LLM nội bộ Meta |
| Benchmark | 7 nền tảng Android triển khai thực tế tại Meta (Messenger, WhatsApp, v.v.) |
| Kết quả chính (có số) | Áp dụng trên **10.795** class Kotlin → sinh **9.095** mutant và **571** privacy-hardening tests; kỹ sư chấp nhận **73%** số test (36% liên quan trực tiếp quyền riêng tư); bộ lọc equivalent mutant đạt **P=0.79 / R=0.47**, tăng lên **P=0.95 / R=0.96** sau bước tiền xử lý đơn giản. |

**Tóm tắt (3–5 câu):** Meta ACH (Automated Compliance Hardening) triển khai kiểm thử đột biến dẫn đường bởi LLM ở quy mô công nghiệp tại Meta. Thay vì sinh hàng loạt mutant cú pháp truyền thống, ACH dùng LLM sinh một lượng nhỏ mutant có chủ đích mô phỏng lỗi thuộc mối quan tâm cụ thể (như vi phạm quyền riêng tư), sau đó lọc bỏ equivalent mutants bằng một tác tử LLM riêng rồi mới sinh test case diệt các mutant còn lại. Kết quả triển khai thực tế trên Messenger và WhatsApp đạt tỷ lệ kỹ sư chấp nhận lên tới 73%, đồng thời chứng minh tiền xử lý kết hợp bộ lọc LLM có thể đạt độ chính xác phát hiện equivalent mutant rất cao (0.95/0.96).

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☑ C3 ☐ · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** Không thể dùng làm baseline chạy thực nghiệm vì mã nguồn đóng (nội bộ Meta, Android Kotlin). Meta ACH là minh chứng công nghiệp mạnh mẽ ủng hộ trực tiếp thiết kế **C2** của PyMutRoute (bước tiền xử lý đơn giản giúp nâng vọt hiệu quả bộ lọc equivalent mutant). PyMutRoute khác biệt ở chỗ: (1) mã nguồn mở cho hệ sinh thái **Python đa tệp** với call-graph slicing (C1), (2) thiết kế bộ lọc 2 tầng nhẹ dùng **luật AST + Coverage Mask + SLM 7B cục bộ** (C2) thay vì frontier LLM đắt tiền, và (3) tích hợp **định tuyến leo thang SLM→LLM (C3)**.
