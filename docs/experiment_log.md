# Nhật ký thực nghiệm

| Ngày | run_id | Mục đích | Config | Chi phí (USD) | Kết quả chính | Bất thường |
|---|---|---|---|---|---|---|
| 2026-11-28 | `20261128-0456-mutmut-pilot-projecttest` | P1.4 Pilot `pytest-cov` + `mutmut 3.8.1` (xác minh `mutate_only_covered_lines`) trên 3 dự án | `measure_baseline_quality.py` (smoke tests), `pymutroute-bench:py311` | 0.00 | `slugify`: 216→146 mut (−32.4%, 13.5s); `blackjack`: 368→249 mut (−32.3%, 17.6s); `fuzzywuzzy`: 530→284 mut (−46.4%, 16.4s) | Cần `conftest.py` chèn `cwd` trước và `append(cwd/<proj>)` để `mutmut` nạp đúng bản đột biến cho cả package & bare import |
| 2026-11-28 | `20261128-0504-pynguin-pilot-projecttest` | P1.5 Baseline Pynguin 0.48.0 trên 3 dự án pilot (`TIME_LIMIT=30s/mod`, `seed=42`) | `experiments/baselines/pynguin/run.sh`, `pymutroute-bench:py311` | 0.00 | `slugify`: 0% pass (89.0% line, 0% mut); `blackjack`: 40.0% pass (47.2% line, 15.2% branch, 13.3% mut); `fuzzywuzzy`: 74.1% pass (97.6% line, 88.5% branch, 48.3% mut) | `slugify` fail do `__init__.py` shadow tên submodule (`AttributeError`); `fuzzywuzzy/utils.py` crash nội bộ Pynguin (`TypeError: unhashable type: 'dict'`) |

