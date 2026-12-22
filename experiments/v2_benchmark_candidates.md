# PyMutRoute v2.0 — Expanded Benchmark Candidates & Unified Timing Protocol (`V2.4.1`)

> Tài liệu chuẩn bị ngoại tuyến (`$0` API) cho **Mốc 7 (`V2.4.2–V2.4.3`)**.
> Mục tiêu thống kê: mở rộng số họ dự án độc lập từ **`n = 7`** lên **`n = 15`** để giảm ngưỡng `p` tối thiểu của kiểm định Wilcoxon hai phía chính xác từ `2 / 2^7 = 0,015625` (sau Holm–Bonferroni `m = 4`: `0,0625`, không bao giờ đạt `< 0,05`) xuống **`2 / 2^15 = 0,000061`** (sau Holm–Bonferroni `m = 4`: **`0,000244 << 0,05`**).

## 1. Danh mục 8 Repository Ứng viên Thuần Python Đa Tệp

Các repo dưới đây được chọn theo tiêu chí: thuần Python (không bắt buộc C-extension để biên dịch/cài đặt trong container cô lập), có cấu trúc đa tệp/relative import thực tế, giấy phép mở thân thiện nghiên cứu, và hoàn toàn độc lập với 3 họ hiện có (`rlcard`, `stock/structly`, `fuzzy/thefuzz`).

| # | Repository | Họ độc lập | Giấy phép dự kiến | Đặc điểm phù hợp C1/C2/C3 | Quy mô ước lượng | Commit Hash |
|---|---|---|---|---|---|---|
| 1 | `pypa/packaging` | `family_packaging` | Apache-2.0 / BSD-2-Clause | Phân tích phiên bản, markers, specifiers, nhiều module liên kết chéo | ~15–20 tệp lõi | `[TO PIN IN V2.4.2]` |
| 2 | `dateutil/dateutil` | `family_dateutil` | Apache-2.0 / BSD-3-Clause | Logic biên ngày/tháng/múi giờ phức tạp, lý tưởng cho mutation testing | ~15–20 tệp lõi | `[TO PIN IN V2.4.2]` |
| 3 | `astanin/python-tabulate` | `family_tabulate` | MIT | Định dạng bảng, nhiều nhánh/điều kiện biên và cấu trúc dữ liệu | Gói nhỏ–trung bình | `[TO PIN IN V2.4.2]` |
| 4 | `python-humanize/humanize` | `family_humanize` | MIT | Chuyển đổi số/thời gian/dung lượng sang chuỗi tự nhiên, nhiều boundary mutant | ~8–12 tệp lõi | `[TO PIN IN V2.4.2]` |
| 5 | `mahmoud/boltons` | `family_boltons` | BSD-3-Clause | Tập tiện ích thuần Python đa dạng (`strutils`, `iterutils`, `dictutils`, …) | Chọn subset ~10–15 module | `[TO PIN IN V2.4.2]` |
| 6 | `hukkin/tomli` | `family_tomli` | MIT | Parser TOML thuần Python có relative import nội bộ, độ khó cao cho SLM 7B | ~4 tệp lõi cô đặc | `[TO PIN IN V2.4.2]` |
| 7 | `python-attrs/attrs` | `family_attrs` | MIT | OOP/descriptor/decorator hiện đại, bổ sung cho lỗ hổng `structly`/`stock*` | Chọn module lõi thuần Python | `[TO PIN IN V2.4.2]` |
| 8 | `more-itertools/more-itertools` | `family_more_itertools` | MIT | Generator/iterator đa tệp, kiểm thử cao về edge case và equivalent mutants | ~3–5 tệp lõi lớn | `[TO PIN IN V2.4.2]` |

> **Lưu ý liêm chính khoa học:** Không điền trước commit hash hoặc số LOC khi chưa clone thực tế trong môi trường cô lập. Tại `V2.4.2`, chốt commit hash, SHA, Python version và LOC vào `experiments/benchmarks.lock` (hoặc `benchmarks_v2.lock`).

## 2. Giao thức Đo Thời gian Thống nhất (Unified v2 Timing Protocol)

Để loại bỏ nhiễu phiên bản khi so sánh `63,2 phút/repo` (`v0.1.0`) với mục tiêu `31–35 phút/repo` (`v0.2.0`):
1. **Cùng phiên bản mã nguồn & phần cứng:** Chạy toàn bộ `v2_full.yaml`, `pure_llm.yaml`, `v2_predictive_trizone.yaml`, 4 config speed ablation (`v2_ablation_no_{persistent,batch,early_stop,parallel}.yaml`), và `CoverUp` trên cùng host/GPU/container (`--network=none` ở pha đánh giá).
2. **Đo song song 2 mức:**
   - Tổng wall-clock từ lúc bắt đầu đến lúc xuất `metrics.json` (`elapsed_s` / `timing.wall_total_s`).
   - Phân rã `TimingBreakdown` trong `per_symbol.csv` và `metrics.json["timing"]`: `slice_s`, `phase_a_slm_s`, `phase_a_llm_s`, `phase_a_pytest_s`, `mutmut_init_s`, `mutmut_exec_s`, `mutmut_show_s`, `c2_filter_s`, `phase_b_slm_s`, `phase_b_llm_s`, `phase_b_pytest_s`.
3. **Baseline sạch `Pure-LLM`:** Dùng `experiments/configs/pure_llm.yaml` (`stage1_enabled: false`, `stage2_enabled: false`, không gọi SLM cục bộ) để đảm bảo mức tiết kiệm `>= 25%` là công bằng tuyệt đối.
4. **3 seeds lặp:** `{42, 1337, 2026}`, báo cáo đồng thời `all_N` và `family_15`, kèm `p_value` và Holm–Bonferroni `p_adj`.

## 3. Giao thức Sửa Công bằng cho BugsInPy (`CoverUp` Permission & Timeout Fix)

Tại `P4.2` (`v0.1.0`), `CoverUp` chịu `PermissionError` và `timeout 300s` trên nhiều bug (`black`, `youtube-dl`, `httpie`, `thefuck`, `tqdm`). Ở `V2.4.2`:
- Đảm bảo thư mục checkout và cache `.pytest_cache` / `tmp` thuộc quyền ghi của user container (không chạy lẫn `root` với user không đặc quyền).
- Đồng bộ timeout tường minh giữa `PyMutRoute` và `CoverUp` (ví dụ `600s` cho mọi bug hoặc ngân sách thời gian ngang nhau).
- Báo cáo song song `passed/fixed`, `failed/buggy`, `timeout`, và `env_error` (không gộp lỗi quyền tệp vào lỗi năng lực công cụ).
- Tách riêng tập con Python `>= 3.10` (nơi `mutmut 3.8+` chạy đầy đủ Phase B) với tập con Python `3.8` (chỉ Phase A) khi diễn giải tác động của kiểm thử đột biến.
