# Chương 6: Kết luận và Hướng phát triển

Chương cuối cùng tổng kết những kết quả đã đạt được của đề án tốt nghiệp Thạc sĩ kỹ thuật phần mềm đối với hệ thống **PyMutRoute**, đối chiếu với các mục tiêu đặt ra ở Chương 1 và đề xuất các hướng nghiên cứu mở rộng tiếp theo.

---

## 6.1. Tổng kết kết quả đạt được

Đề án đã thiết kế, cài đặt hoàn chỉnh và đánh giá thực nghiệm trên quy mô đa seed hệ thống **PyMutRoute (`v0.1.0`)** — khung sinh ca kiểm thử đơn vị Python đa tệp tối ưu chi phí theo kiến trúc phối hợp ba đóng góp kỹ thuật:
1. **C1 — Cắt lát ngữ cảnh theo đồ thị lời gọi có ngân sách token (`slicer/`):** Tự động lập chỉ mục liên mô-đun, phân giải `relative import` và chuỗi tái xuất qua `__init__.py`, đóng gói ngữ cảnh vừa khít ngân sách token kèm chỉ số cấu trúc `cross_file_complexity`.
2. **C2 — Bộ lọc đột biến tương đương hai tầng ưu tiên độ chính xác (`mutation/`):** Kết hợp 5 luật AST tĩnh bảo toàn kiểu dữ liệu Python ở Tầng 1 (\$0 chi phí) với bộ phân loại ngữ nghĩa SLM ở Tầng 2 (`temperature = 0,0`), tách biệt hoàn toàn với cơ chế tối ưu hạ tầng `mutate_only_covered_lines`.
3. **C3 — Bộ định tuyến phân tầng SLM–LLM dẫn hướng thực thi kèm bộ bảo vệ ngân sách (`router/`, `agent/`):** Ưu tiên thực thi trên mô hình SLM 7B cục bộ miễn phí và chỉ leo thang lên LLM frontier khi xuất hiện tín hiệu bế tắc từ `pytest`/`mutmut` ($k$ vòng lỗi liên tiếp, $m$ vòng mutant cứng đầu, hoặc độ phức tạp $T$), bảo đảm ngưỡng trần chi phí USD tuyệt đối.

Về mặt sản phẩm Kỹ thuật phần mềm, **PyMutRoute v0.1.0** đã đóng gói thành công tệp phân phối `.whl`, tích hợp đủ 3 giao diện vận hành (CLI `pymutroute`, Composite GitHub Action cho CI/CD Pull Request và Web Dashboard Streamlit), mở rộng lên **38 tệp nguồn trong `src/pymutroute/`** (gồm bộ định tuyến dự đoán XGBoost `PredictiveRouterPolicy` và bộ phát hiện/tái cấu trúc test smell `TestSmellRefactorer` có `RegressionGate`), đạt **100% sạch lỗi `ruff` và `mypy --strict`**, vượt qua kiểm chứng toàn vẹn `scripts/verify_repo.py` và gói tái lập có mã băm SHA-256 (`results/MANIFEST.sha256`).

Về mặt thực nghiệm định lượng toàn diện (trọn bộ **300 lượt MultiFileTest = 20 dự án $\times$ 5 phương pháp $\times$ 3 seed**, **26 lỗi thực tế BugsInPy**, **180 mẫu đột biến gán nhãn bởi 2 người chấm**, cùng bộ thực nghiệm *live* mở rộng cho P4.4 ablation/sensitivity, P4.8 và P4.9, với tổng thực chi toàn chiến dịch **\$14,9636 / \$50,00**):
- **Chất lượng phát hiện biến dị và lỗi thực tế đứng đầu:** `PyMutRoute (full)` đạt **96,57% Pass Rate**, **89,04% Line Coverage** và **Mutation Score cao nhất (71,06% MS_all / 79,80% MS_cov)** — vượt **+13,45 đpt** MS_all so với CoverUp (`57,61%`) và **+2,24 đpt** so với Pure-LLM (`68,82%`). Khi gộp thành 7 họ dự án độc lập, `full` dẫn đầu cả Pass Rate (**98,88%**) lẫn MS_all (**73,68%**, vượt CoverUp **+20,98 đpt**, $\hat{A}_{12}=0,755$ *large*, và vượt Pure-LLM **+6,81 đpt**). Trên 26 lỗi thực tế BugsInPy, hệ thống phát hiện **15/26 lỗi (57,7%)**, gấp 7,5 lần CoverUp (**2/26 = 7,7%**).
- **Hiệu quả chi phí được kiểm chứng thống kê trên cả 20/20 dự án:** Định tuyến phân tầng C3 chuyển **66,12% tổng số lượt gọi** về SLM 7B cục bộ miễn phí, giảm **25,02% chi phí API** so với Pure-LLM (\$1,3112 so với \$1,7488 mỗi đợt 20 dự án; Wilcoxon $p_{\text{adj}} < 0,001$; giảm **33,2%** theo 7 họ độc lập), đưa `PyMutRoute (full)` lên biên tối ưu Pareto và loại bỏ hoàn toàn `Pure-LLM`.
- **Độ tin cậy C2, thực nghiệm bóc tách *live* P4.4 và giá trị P4.8–P4.9:** Trên 180 đột biến được hai người chấm độc lập ($\kappa = 0,2462$ toàn bộ / $\kappa = 0,4773$ trên 158 mẫu dứt khoát), C2 đạt Accuracy **91,11%** và Recall **77,78%** trong khi chỉ lọc `0,73%` tổng số đột biến (`188 / 25.604`). Thực nghiệm *live* P4.4 chứng minh bỏ C1 làm tăng chi phí **+24,6%** và thời gian chạy **+83,1%**, bỏ C2 Stage 1 làm chậm **+68,6%**, bỏ C2 Stage 2 làm sụt **-86,4%** số đột biến lọc được, và cấu hình $(2, 1, 5)$ đạt thời gian chạy nhanh nhất (`3.090,7s`). Bộ định tuyến dự đoán XGBoost (`P4.8`) đạt **95,36% độ chính xác LOFO-CV** (tránh `1.975` lượt SLM thừa ở Vòng 0) và khi chạy *live* trên 6 dự án giúp cắt **76,2%** lượt SLM và **20,6%** tổng thời gian thực thi. Về chất lượng mã kiểm thử (`P4.9`), `full` có mật độ smell **thấp hơn 30,3% so với CoverUp** (`1,0252` vs `1,4712` smell/test), và tái cấu trúc *live* bằng SLM 7B miễn phí dưới `RegressionGate` giúp giảm thêm **7,89%** số smell (`621 -> 572`) với **0 hồi quy**.

---

## 6.2. Hạn chế còn tồn tại

1. **Giới hạn của SLM cục bộ và thời gian thực thi *wall-clock*:** Khi tách riêng (`slm_only`), mô hình 7B chỉ tự hoàn tất `11,65%` symbol (`123/1.056`) qua 3 seed; do phải thử Tier 1 tuần tự trước khi leo thang, tổng thời gian chạy của `full` (`3.793,4` s/dự án) dài hơn `Pure-LLM` (`2.151,6` s) và `CoverUp` (`521,8` s).
2. **Độ chính xác chuỗi ngoại lệ trong C2 Stage 2:** SLM 7B chưa phân biệt nhất quán giữa chuỗi thông báo có thể bị `pytest.raises(..., match=...)` kiểm tra với chuỗi nội bộ vô hại, dẫn tới Precision `33,33%` (`14 FP / 180 mẫu`), dù tác động thực tế trên MS bị giới hạn dưới `0,8%`.
3. **Ràng buộc hạ tầng `mutmut 3.8.1` và tệp đơn khối:** `mutmut 3.8.1` yêu cầu Python $\ge 3,10$ (không chạy Phase B trên venv Python 3.8 của BugsInPy), quét cấp tệp trên monolith `youtube-dl` (>2.900 LOC), và vẫn gặp tỷ lệ gãy trampoline ở một số ít bộ test ghép (`4/60` ở `full`, thấp hơn `9/60` của `Pure-LLM`).

---

## 6.3. Hướng phát triển tiếp theo

1. **Bổ sung luật bảo vệ chuỗi ngoại lệ và tham số mặc định vào C2 Stage 1:** Thêm bộ lọc AST bảo thủ gắn nhãn `killable` (bỏ qua SLM Stage 2) đối với đột biến bên trong tham số của `raise`, `warnings.warn`, và giá trị mặc định chữ ký hàm để khử trực tiếp nhóm 50% FP đã phát hiện.
2. **Đột biến khoanh vùng theo hàm mục tiêu (Function-Scoped Mutation):** Thu hẹp không gian đột biến `mutmut` theo phạm vi AST của hàm/lớp mục tiêu nhằm xử lý hiệu quả các tệp monolith nhiều nghìn dòng như `youtube-dl`.
3. **Định tuyến lai động giữa C3 và P4.8:** Huấn luyện bộ định tuyến nhận thức ngân sách USD để tự động chọn giữa chiến lược ưu tiên chi phí (`full` C3) và chiến lược ưu tiên tốc độ (`PredictiveRouterPolicy`, giảm 20,6% thời gian chạy).
