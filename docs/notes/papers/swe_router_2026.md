# Paper Note — SWE-Router

- **Trích dẫn:** Seongho Son, Sangwoong Yoon, Jiahua Tang, Shuhan Wang, Lorenz Wolf, Ilija Bogunovic, "SWE-Router: Routing in Multi-turn Agentic Software Engineering Tasks", The 5th Deep Learning for Code Workshop, ICML 2026 (arXiv:2607.00053). https://arxiv.org/abs/2607.00053
- **BibTeX key:** `son2026swerouter` (đã thêm vào paper/refs.bib: có)
- **Code/Artifact:** Phát hành kèm bộ dữ liệu quỹ đạo đa-LLM (multi-LLM trajectory dataset) `[CẦN KIỂM CHỨNG URL]` · **License:** `[CẦN KIỂM CHỨNG]`

| Thuộc tính | Giá trị |
|---|---|
| Ngôn ngữ đích | Python (các tác vụ SWE agentic) |
| Mức (function/class/module/project) | Repository / Issue-level |
| Dùng coverage feedback? | Không |
| Dùng mutation feedback? | Không |
| Lọc equivalent mutant? | Không |
| Tối ưu chi phí / dùng SLM? | **Có (trọng tâm chính: value-based temporal routing giữa model yếu/rẻ và mạnh/đắt)** |
| Mô hình | Các cặp weak–strong LLMs dọc theo đường biên chi phí–năng lực hiện đại |
| Benchmark | Các tác vụ agentic Software Engineering (kiểu SWE-bench, multi-turn) |
| Kết quả chính (có số) | Chứng minh **định lý Bayes-optimality** rằng việc cho model rẻ chạy trước vài lượt thăm dò và định tuyến dựa trên quỹ đạo trung gian không bao giờ làm giảm hiệu quả định tuyến và **tốt hơn nghiêm ngặt** bất cứ khi nào bước thăm dò mang lại thông tin; cải thiện mạnh hiệu quả chi phí trong khi giữ phần lớn hiệu năng của model mạnh. |

**Tóm tắt (3–5 câu):** SWE-Router chỉ ra điểm yếu lý thuyết của các bộ định tuyến LLM truyền thống (như RouteLLM) trong tác vụ kỹ thuật phần mềm đa bước: chỉ nhìn vào mô tả đề bài ban đầu sẽ vướng giới hạn sai số Bayes (*Bayes-error floor*), vì hai issue có mô tả tương tự có thể ẩn chứa một lỗi chính tả đơn giản hoặc một cuộc tái cấu trúc đa module. Để khắc phục, SWE-Router đề xuất cơ chế định tuyến theo thời gian (*temporal routing*): cho mô hình rẻ chạy thăm dò vài lượt trước, quan sát quỹ đạo trung gian (partial trajectory) rồi mới quyết định tiếp tục bằng model rẻ hay leo thang lên frontier model. Bài báo chứng minh tính tối ưu Bayes về mặt toán học và cải thiện mạnh đường biên chi phí–chất lượng trên các cặp weak–strong LLM.

**Liên quan tới PyMutRoute:** C1 ☐ C2 ☐ C3 ☑ (cơ sở lý thuyết gần nhất với C3) · Mức va chạm: 🟠 trung bình
**Cách ta khác biệt / dùng làm baseline?:** SWE-Router củng cố trực tiếp cơ sở lý thuyết cho chiến lược *"SLM chạy trước, chỉ leo thang khi quan sát tín hiệu thực thi"* của **C3**. Tuy nhiên, PyMutRoute khác biệt rõ rệt ở 3 điểm: (1) **miền bài toán**: SWE-Router giải bài toán sửa lỗi theo issue (SWE-bench), không xử lý sinh unit test đa tệp (C1) hay kiểm thử đột biến + lọc equivalent mutant (C2); (2) **cơ chế định tuyến không cần huấn luyện (training-free)**: thay vì phải thu thập tập quỹ đạo đa-LLM để huấn luyện value model như SWE-Router, PyMutRoute tận dụng trực tiếp **tín hiệu thực thi xác định đặc thù của kiểm thử** (số vòng fail `pytest` $> k$, số vòng mutant sống $> m$, độ phức tạp call-graph $> T$) dễ cấu hình, minh bạch và không tốn chi phí thu thập dữ liệu huấn luyện.
