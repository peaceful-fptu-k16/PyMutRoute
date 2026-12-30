"""Unit tests for core data types and Pydantic YAML + env configuration."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from pydantic import ValidationError

from pymutroute.config import PyMutRouteConfig, load_config
from pymutroute.types import ErrorKind, Message, Symbol, TaskState, Tier

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "configs" / "default.yaml"


def test_load_default_yaml_config() -> None:
    cfg = load_config(DEFAULT_CONFIG_PATH, env={})
    assert isinstance(cfg, PyMutRouteConfig)
    assert cfg.models.slm.model == "qwen2.5-coder:7b-instruct"
    assert cfg.models.llm.model == "gpt-4o"
    assert cfg.slicing.enabled is True
    assert cfg.slicing.max_context_tokens == 4096
    assert cfg.eq_filter.stage1_enabled is True
    assert cfg.eq_filter.stage2_enabled is True
    assert cfg.eq_filter.confidence_threshold == pytest.approx(0.85)
    assert cfg.routing.mode == "cascaded"
    assert cfg.routing.max_fail_rounds == 2
    assert cfg.routing.max_mutant_rounds == 1
    assert cfg.routing.complexity_threshold == 5
    assert cfg.budget.max_cost_usd == pytest.approx(1.0)
    assert cfg.budget.max_mutants_per_symbol == 5
    assert cfg.models.slm.timeout_s == pytest.approx(120.0)
    assert cfg.models.llm.timeout_s == pytest.approx(60.0)
    assert cfg.runner.timeout_s == pytest.approx(30.0)
    assert cfg.runner.python_executable is None


def test_load_config_defaults_without_file() -> None:
    cfg = load_config(None, env={})
    assert cfg.routing.mode == "cascaded"
    assert cfg.models.slm.base_url == "http://localhost:11434/v1"
    assert cfg.models.slm.timeout_s == pytest.approx(120.0)
    assert cfg.models.llm.timeout_s == pytest.approx(60.0)
    assert cfg.budget.max_mutants_per_symbol == 5


def test_experiment_configs_use_120s_slm_timeout() -> None:
    exp_configs_dir = REPO_ROOT / "experiments" / "configs"
    yaml_files = sorted(exp_configs_dir.glob("*.yaml"))
    assert len(yaml_files) >= 7
    for yaml_path in yaml_files:
        cfg = load_config(yaml_path, env={})
        assert cfg.models.slm.timeout_s == pytest.approx(120.0), yaml_path.name
        assert cfg.budget.max_mutants_per_symbol == 5, yaml_path.name


def test_env_overrides_take_precedence_over_yaml() -> None:
    env = {
        "PMR_SLM_BASE_URL": "http://10.0.0.5:8000/v1",
        "PMR_SLM_MODEL": "qwen2.5-coder:14b-instruct",
        "PMR_SLM_API_KEY": "slm-secret",
        "PMR_LLM_BASE_URL": "https://api.deepseek.com/v1",
        "PMR_LLM_MODEL": "deepseek-chat",
        "PMR_LLM_API_KEY": "llm-secret",
    }
    cfg = load_config(DEFAULT_CONFIG_PATH, env=env)
    assert cfg.models.slm.base_url == "http://10.0.0.5:8000/v1"
    assert cfg.models.slm.model == "qwen2.5-coder:14b-instruct"
    assert cfg.models.slm.api_key == "slm-secret"
    assert cfg.models.llm.base_url == "https://api.deepseek.com/v1"
    assert cfg.models.llm.model == "deepseek-chat"
    assert cfg.models.llm.api_key == "llm-secret"


def test_empty_env_var_does_not_clobber_yaml() -> None:
    env = {"PMR_SLM_MODEL": "", "PMR_LLM_API_KEY": ""}
    cfg = load_config(DEFAULT_CONFIG_PATH, env=env)
    assert cfg.models.slm.model == "qwen2.5-coder:7b-instruct"
    assert cfg.models.llm.api_key == ""


def test_missing_config_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "does_not_exist.yaml", env={})


def test_invalid_yaml_root_type_raises(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected YAML mapping"):
        load_config(bad_file, env={})


def test_validation_rejects_invalid_routing_mode_and_thresholds(tmp_path: Path) -> None:
    bad_cfg = tmp_path / "invalid.yaml"
    bad_cfg.write_text("routing:\n  mode: unknown_mode\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(bad_cfg, env={})

    bad_thresh = tmp_path / "bad_thresh.yaml"
    bad_thresh.write_text("eq_filter:\n  confidence_threshold: 1.5\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(bad_thresh, env={})


def test_core_types_are_frozen() -> None:
    sym = Symbol(
        name="add",
        qualname="add",
        module="mini_calc.ops",
        file_path=Path("mini_calc/ops.py"),
        lineno=1,
        end_lineno=3,
    )
    state = TaskState(task_id="t1", target=sym, last_error_kind=ErrorKind.NONE)
    msg = Message(role="user", content="hello")
    assert state.current_tier == Tier.SLM
    with pytest.raises(FrozenInstanceError):
        state.round_index = 2  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        msg.content = "changed"  # type: ignore[misc]
