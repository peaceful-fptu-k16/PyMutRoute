---
name: pymutroute-coding-standards
description: Chuẩn lập trình cho package Python pymutroute — cấu trúc thư mục, typing, test, lint, interface model client, config, logging phục vụ tái lập. Dùng mỗi khi viết hoặc sửa code trong repo pymutroute.
---

# Chuẩn code PyMutRoute

## Công cụ
- Python ≥ 3.11 (VM: 3.12). Quản lý dự án bằng `pyproject.toml` (build backend hatchling), cài dev: `pip install -e ".[dev]"`.
- Lint/format: `ruff check . && ruff format .` · Type: `mypy src/` (strict ở `router/`, `mutation/`, `models/`) · Test: `pytest -q`.
- Layout `src/pymutroute/...`, test ở `tests/` phản chiếu cấu trúc module.

## Nguyên tắc thiết kế
1. **Interface trước, cài đặt sau.** Mỗi module lõi có `Protocol`/ABC trong `base.py`:
   - `ModelClient.complete(messages, *, max_tokens, temperature) -> Completion` (Completion chứa text, prompt_tokens, completion_tokens, cost_usd, latency_s, model_id).
   - `RoutingPolicy.decide(state: TaskState) -> Tier` (thuần, không I/O → dễ test & ablation).
   - `EquivalenceFilter.is_equivalent(mutant, context) -> FilterVerdict`.
   - `ContextSlicer.slice(target: Symbol) -> CodeContext`.
2. **Ablation-ready:** mọi đóng góp (C1/C2/C3) bật/tắt bằng config (`slicing.enabled`, `eq_filter.stage1/stage2`, `routing.mode: cascaded|slm_only|llm_only`). Không if/else rải rác — dùng strategy pattern.
3. **Không hardcode provider/model/khóa API.** Config YAML + biến môi trường (`PMR_SLM_BASE_URL`, `PMR_LLM_API_KEY`...). Không bao giờ commit secret; `.env` nằm trong `.gitignore`.
4. **Tái lập:** mỗi lần gọi model ghi 1 dòng JSONL (`run_id, task_id, tier, model, prompt_hash, prompt, response, tokens, cost, latency, timestamp`) vào `results/<run_id>/llm_calls.jsonl`. Seed và temperature lấy từ config.
5. **Sandbox:** code sinh ra luôn chạy trong subprocess (hoặc Docker) có timeout; không `exec()` trong tiến trình chính.
6. **Thuần hóa logic:** tách tính toán (quyết định route, lọc AST, chấm điểm) khỏi I/O để unit test không cần mạng/LLM. Dùng fake `ModelClient` trong test.
7. Dataclass (`@dataclass(frozen=True)`) hoặc pydantic cho dữ liệu trao đổi giữa module.
8. Logging bằng `logging` chuẩn (không `print` trong thư viện); CLI dùng `typer` + `rich`.

## Test
- Mỗi PR/task: test cho happy path + ít nhất 1 edge case.
- Test cần LLM thật đánh dấu `@pytest.mark.live` và mặc định bị skip.
- Fixtures dự án Python mẫu nhỏ đặt ở `tests/fixtures/sample_projects/`.

## Commit
Conventional Commits, scope = tên module. Một commit = một ý.
