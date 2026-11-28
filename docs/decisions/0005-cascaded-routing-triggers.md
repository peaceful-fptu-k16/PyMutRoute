# ADR 0005 — Định nghĩa 3 trigger định tuyến cascaded (k, m, T) và cơ chế Budget Guard (C3)

- **Ngày:** 2026-11-28
- **Trạng thái:** Chấp nhận
- **Task liên quan:** P2.8

## Bối cảnh
Đóng góp khoa học **C3 (Execution-Guided Cascaded SLM→LLM Routing)** nhằm giảm chi phí gọi frontier LLM bằng cách để Tier 1 SLM (ví dụ `Qwen2.5-Coder-7B-Instruct`) xử lý các tác vụ sinh kiểm thử đơn vị thông thường và chỉ leo thang lên Tier 2 LLM (ví dụ `GPT-4o` / `DeepSeek`) khi có tín hiệu thực thi hoặc độ phức tạp cấu trúc cho thấy SLM khó giải quyết.

Để đảm bảo:
1. Quyết định định tuyến là **hàm thuần, tất định (deterministic)**, dễ kiểm thử bảng chân trị và tái lập hoàn toàn trong thực nghiệm RQ1–RQ3;
2. Có thứ tự xử lý rõ ràng khi nhiều tín hiệu kích hoạt đồng thời;
3. Không bao giờ vượt quá ngân sách thực nghiệm (tổng \$20–\$50 cho toàn dự án);
4. Bật/tắt dễ dàng cho các cấu hình ablation (`cascaded`, `slm_only`, `llm_only`) thông qua Strategy Pattern,

cần chốt định nghĩa chính thức của 3 ngưỡng $(k, m, T)$, thứ tự ưu tiên trigger và cơ chế kiểm soát ngân sách (Budget Guard).

## Quyết định

### 1. Giao diện thuần (`src/pymutroute/router/base.py`)
- Định nghĩa `RoutingDecision(tier: Tier, escalated: bool, reason: str, trigger: str)` dạng `@dataclass(frozen=True)` để ghi lại đầy đủ lý do và tên trigger vào log thực nghiệm JSONL.
- Định nghĩa `RoutingPolicy` (`@runtime_checkable Protocol`) với phương thức duy nhất `decide(state: TaskState) -> RoutingDecision` không thực hiện I/O, không thay đổi `state`.

### 2. Định nghĩa 3 trigger leo thang $(k, m, T)$ trong `CascadedPolicy`
Mặc định chính sách chọn `Tier.SLM` (`escalated=False`, `trigger="default_slm"`). Chính sách đề xuất leo thang lên `Tier.LLM` (`escalated=True`) khi ít nhất một trong ba điều kiện sau thỏa mãn (so sánh `>=` trên ảnh chụp `TaskState`):

| Ưu tiên | Trigger | Điều kiện trên `TaskState` | Tham số cấu hình | Mặc định | Ý nghĩa |
|---:|---|---|---|---|---|
| 1 | `"fail_rounds_exceeded"` | `state.consecutive_failures >= max_fail_rounds` | `routing.max_fail_rounds` ($k$) | `2` | Bộ test sinh ra liên tục lỗi thực thi (syntax/import/assertion/runtime/timeout) qua $k$ vòng sửa. |
| 2 | `"stubborn_mutant"` | `state.surviving_mutant_rounds >= max_mutant_rounds` | `routing.max_mutant_rounds` ($m$) | `1` | Test đã pass nhưng vẫn còn mutant không tương đương sống sót sau $m$ vòng diệt mutant bằng SLM. |
| 3 | `"cross_file_complexity"` | `state.cross_file_complexity >= complexity_threshold` | `routing.complexity_threshold` ($T$) | `5` | Độ phức tạp liên tệp (từ bộ cắt ngữ cảnh C1) đạt ngưỡng $T$; cho phép leo thang chủ động ngay từ vòng đầu. |

**Thứ tự ưu tiên khi nhiều trigger cùng kích hoạt:** `fail_rounds_exceeded` ($k$) > `stubborn_mutant` ($m$) > `cross_file_complexity` ($T$).
- Lý do: lỗi thực thi liên tiếp ($k$) làm nghẽn hoàn toàn vòng lặp (không đo được coverage hay mutation score) nên có độ khẩn cấp cao nhất; tiếp đến là mutant ngoan cố ($m$) phản ánh tín hiệu thực thi sau khi test đã chạy xanh; cuối cùng là tín hiệu tĩnh về độ phức tạp liên tệp ($T$).

### 3. Cơ chế Budget Guard (`budget_cap_downgrade`)
- Áp dụng cho cả `CascadedPolicy` và `LlmOnlyPolicy` khi `max_budget_usd is not None` (nạp từ `BudgetConfig.max_cost_usd` qua `build_router`).
- Nếu quyết định dự kiến là `Tier.LLM` nhưng `state.total_cost_usd >= max_budget_usd`:
  - Hệ thống **chặn** việc gọi Tier 2 LLM và hạ về `Tier.SLM` với `escalated=False`, `trigger="budget_cap_downgrade"`, đồng thời ghi rõ trigger gốc bị hạ cấp trong `reason`.
- Nếu `CascadedPolicy` vốn đã chọn `Tier.SLM` (`"default_slm"`), Budget Guard **không** đổi nhãn trigger sang `"budget_cap_downgrade"` để giữ thống kê phân bổ trigger chính xác cho phân tích RQ2/RQ3.

### 4. Các chính sách ablation & Factory
- `SlmOnlyPolicy`: luôn trả về `Tier.SLM` (`escalated=False`, `trigger="forced_slm"`) cho baseline `Pure-SLM`.
- `LlmOnlyPolicy`: luôn trả về `Tier.LLM` (`escalated=False`, `trigger="forced_llm"`) cho baseline `Pure-LLM` (trừ khi chạm trần ngân sách `max_budget_usd` thì hạ về `Tier.SLM` với `"budget_cap_downgrade"`).
- `build_router(cfg: RoutingConfig, budget_cfg: BudgetConfig | None = None) -> RoutingPolicy`: factory tạo chính sách tương ứng với `cfg.mode` (`"cascaded" | "slm_only" | "llm_only"`).

## Phương án đã cân nhắc
| Phương án | Ưu | Nhược |
|---|---|---|
| Ngưỡng cố định minh bạch $(k, m, T)$ theo thứ tự ưu tiên rõ ràng | Thuần, tất định, dễ phân tích độ nhạy (RQ3: quét $k \in \{1,2,3\}, m \in \{1,2\}, T$), không cần dữ liệu huấn luyện trước | Ngưỡng chưa tự thích nghi theo từng dự án |
| Bộ định tuyến học máy (XGBoost / MLP predictive router) | Có thể tối ưu Pareto tốt hơn nếu đủ dữ liệu gán nhãn | Cần tập huấn luyện lớn, khó giải thích, rủi ro overfitting theo benchmark; đưa vào Backlog theo `docs/ROADMAP.md` |
| Dừng hẳn tác vụ (abort) khi chạm trần ngân sách thay vì hạ về SLM | Ngắt hoàn toàn chi phí | Làm mất cơ hội để SLM tự hoàn thiện hoặc sửa lỗi nhỏ miễn phí; hạ về SLM an toàn hơn về chi phí mà vẫn giữ được tiến độ |
| Dùng phép so sánh `>` thay vì `>=` | Khớp cách diễn đạt tự nhiên "vượt quá" | Khó đọc biên khi $k=0$ hoặc $m=1$ (người dùng đặt `max_mutant_rounds=1` kỳ vọng leo thang sau 1 vòng không diệt được mutant, tức `>= 1`) |

## Hệ quả
- **Tích cực:** Logic định tuyến hoàn toàn tách khỏi I/O và vòng lặp agent; kiểm thử bảng chân trị 100% bao phủ mọi tổ hợp $(k, m, T)$ và Budget Guard; log `trigger` và `reason` phục vụ trực tiếp việc vẽ biểu đồ phân bổ nguyên nhân leo thang trong RQ2/RQ3.
- **Tiêu cực / việc phải làm thêm:** Vòng lặp `agent/` (P2.5/P2.9) cần cập nhật đúng các bộ đếm `consecutive_failures`, `surviving_mutant_rounds`, `cross_file_complexity` và `total_cost_usd` trong `TaskState` sau mỗi vòng, đồng thời ghi `RoutingDecision.trigger` và `RoutingDecision.reason` vào log kết quả.

## Ảnh hưởng tới paper / đề án
- **Paper (Section Approach — C3 Cascaded Routing):** Trình bày công thức định tuyến theo 3 điều kiện $(k, m, T)$, thứ tự ưu tiên và cơ chế Budget Guard.
- **Paper (Section Evaluation — RQ2 & RQ3):** Thống kê tỷ lệ từng loại `trigger` và độ nhạy theo lưới tham số $k \in \{1, 2, 3\}$, $m \in \{1, 2\}$, $T$.
- **Đề án Thạc sĩ (Chương 2 & Chương 3):** Bổ sung sơ đồ quyết định định tuyến và thiết kế Strategy Pattern cho `RoutingPolicy`.
