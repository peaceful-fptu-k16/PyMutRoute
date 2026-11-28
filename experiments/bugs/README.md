# Tập bug thực tế BugsInPy cho Real Bug Detection (RQ1 — P1.7 / P4.2)

## 1. Nguồn dữ liệu & phiên bản khóa
- **Nguồn chính thức:** `https://github.com/soarsmu/BugsInPy.git`
- **Thư mục cục bộ (gitignored):** `third_party/BugsInPy`
- **Commit khóa thực tế:** `11c5f1eea954` (`11c5f1e Merge pull request #91 from ku-selene/master`)
- **Phạm vi tuyển chọn:** 26 bug thực tế từ 6 dự án thuần Python nhẹ (`PySnooper`, `tqdm`, `youtube-dl`, `thefuck`, `httpie`, `black`), tránh các dự án C-extension nặng (`pandas`, `matplotlib`, `spacy`, `keras`).

## 2. Phân bổ 26 bug theo dự án

| Dự án | Số bug chọn | Phiên bản Python kiểm chứng | Framework test | Ghi chú môi trường |
|---|---:|---|---|---|
| `tqdm` | 6 | `3.8` (`uv`) | `pytest 5.4.3` | Thuần Python; có 1 bug đa tệp (`tqdm#2`) |
| `youtube-dl` | 6 | `3.11` (`uv`) | `unittest` (stdlib) | Zero runtime deps; chạy trực tiếp trên Python 3.11 |
| `black` | 6 | `3.8` (`uv`) | `unittest` (stdlib) | Gồm cả `black.py` và `blib2to3/pgen2/` (`driver.py`, `tokenize.py`) |
| `thefuck` | 4 | `3.8` (`uv`) | `pytest 5.4.3` | Cần `setuptools<60` (`pkg_resources`) + `pytest-mock` |
| `httpie` | 3 | `3.8` (`uv`) | `pytest 3.2.1` | Cần `pytest==3.2.1` cho `pytest-httpbin==1.0.0`; có 1 bug đa tệp (`httpie#2`) |
| `PySnooper` | 1 | `3.8` (`uv`) | `pytest 5.4.3` | Cần `python_toolbox` + `decorator` |
| **Tổng** | **26** | **3.8 / 3.11** | `pytest` / `unittest` | **100% (26/26) tái lập sạch: PASS trên `fixed`, FAIL trên `buggy`** |

## 3. Giao thức kiểm chứng & sử dụng cho P4.2
Áp dụng giao thức **regression testing** đã chốt trong `experiments/benchmarks.md` §2.4:
1. Kiểm chứng P1.7: chạy lệnh test của developer (`dev_test_cmd`) lấy từ bản `fixed` trên cả 2 phiên bản `fixed` và `buggy` (copy `test_file` từ `fixed` sang `buggy` đúng theo `bugsinpy-checkout`). Bug hợp lệ khi **PASS trên `fixed`** và **FAIL trên `buggy`**.
2. Thực nghiệm P4.2 (Real Bug Detection): sinh unit test tự động bằng PyMutRoute / baselines trên bản **`fixed`** của các tệp trong `changed_files`, sau đó chạy bộ test vừa sinh trên bản **`buggy`**; bug được tính là phát hiện thành công khi test **PASS trên `fixed` và FAIL trên `buggy`**.

## 4. Cách chạy script `checkout_and_verify.py`
Yêu cầu: `git`, `uv` và `third_party/BugsInPy` ở commit `11c5f1eea954`. Script tự động tạo bare-repo cache và `uv` venv tại `third_party/BugsInPy/.cache/`.

```bash
# Kiểm chứng toàn bộ 26 bug trong selected_bugs.csv và xuất báo cáo JSON
.venv/bin/python experiments/bugs/checkout_and_verify.py \
    --all \
    --json-out results/<run_id>/metrics.json

# Kiểm chứng nhanh 1 bug cụ thể
.venv/bin/python experiments/bugs/checkout_and_verify.py --bug tqdm:2

# Checkout cặp (fixed/, buggy/) ra thư mục làm việc cho P4.2 mà không xóa sau khi chạy
.venv/bin/python experiments/bugs/checkout_and_verify.py \
    --bug youtube-dl:4 \
    --checkout-only \
    --workdir /tmp/bip_ytdl_4
```

## 5. Cấu trúc file `selected_bugs.csv`
Các cột:
- `project`, `bug_id`: định danh dự án và mã bug trong BugsInPy.
- `buggy_commit`, `fixed_commit`: SHA đầy đủ của commit lỗi và commit vá.
- `python_version`: phiên bản Python đã kiểm chứng chạy sạch với `uv` (`3.8` hoặc `3.11`).
- `changed_files`: danh sách tệp mã nguồn bị sửa trong `bug_patch.txt` (phân cách bằng `;`).
- `dev_test_cmd`: lệnh test tối thiểu của developer dùng để kiểm chứng tái lập.
- `verified_fixed_pass`, `verified_buggy_fail`: kết quả kiểm chứng thực tế (`true`/`true` cho 100% hàng).
- `notes`: tóm tắt ngắn hàm/module đích của bug.
