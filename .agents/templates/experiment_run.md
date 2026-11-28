# Experiment Run Card — <run_id>

- **run_id:** YYYYMMDD-HHMM-<config>-<benchmark>
- **Task:** P?.? · **RQ:** RQ? · **Người chạy:** pmr-experimenter
- **Git commit:** <hash> · **Benchmark version:** <commit hash>
- **Config:** `experiments/configs/<file>.yaml`
- **Models:** SLM=<id@date>, LLM=<id@date> · temperature=… · seed=…
- **Lệnh tái lập:** `make exp CONFIG=... BENCH=...`

## Ước tính trước khi chạy
- Số task/module: … · Chi phí ước tính: \$… · Thời gian ước tính: …

## Kết quả thực tế
- Chi phí: \$… · Thời gian: … · Lỗi/timeout: …
- Metrics chính: (trích từ `results/<run_id>/metrics.json`)

## Bất thường & ghi chú
- …
