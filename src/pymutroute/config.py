"""Configuration schema and YAML + environment loader for PyMutRoute."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field


class ModelEndpointConfig(BaseModel):
    """Configuration for an OpenAI-compatible model endpoint."""

    base_url: str
    model: str
    api_key: str = ""
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, gt=0)
    seed: int | None = 42
    timeout_s: float = Field(default=60.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0)


class ModelsConfig(BaseModel):
    """Tier 1 (SLM) and Tier 2 (LLM) model endpoint settings."""

    slm: ModelEndpointConfig = Field(
        default_factory=lambda: ModelEndpointConfig(
            base_url="http://localhost:11434/v1",
            model="qwen2.5-coder:7b-instruct",
            api_key="ollama",
            timeout_s=120.0,
        )
    )
    llm: ModelEndpointConfig = Field(
        default_factory=lambda: ModelEndpointConfig(
            base_url="https://api.openai.com/v1",
            model="gpt-4o",
            api_key="",
        )
    )


class SlicingConfig(BaseModel):
    """C1 cross-file AST & call-graph slicing configuration."""

    enabled: bool = True
    max_context_tokens: int = Field(default=4096, gt=0)
    max_hops: int = Field(default=2, ge=0)


class EqFilterConfig(BaseModel):
    """C2 two-stage equivalent mutant filter configuration."""

    stage1_enabled: bool = True
    stage2_enabled: bool = True
    veto_guards_enabled: bool = True
    confidence_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    self_consistency_passes: int = Field(default=1, ge=1, le=5)


class RoutingConfig(BaseModel):
    """C3 cascaded SLM->LLM routing and V2.3 tri-zone predictive routing configuration."""

    mode: Literal["cascaded", "slm_only", "llm_only", "predictive"] = "cascaded"
    max_fail_rounds: int = Field(default=2, ge=0)
    max_mutant_rounds: int = Field(default=1, ge=0)
    complexity_threshold: int = Field(default=5, ge=0)
    predictive_model_path: Path | None = None
    predictive_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    predictive_low_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    predictive_cost_weight: float = Field(default=0.0, ge=0.0)
    estimated_slm_latency_s: float = Field(default=25.0, gt=0.0)
    estimated_llm_cost_usd: float = Field(default=0.002, ge=0.0)


class BudgetConfig(BaseModel):
    """Cost, iteration, and adaptive early-stopping guardrails per task."""

    max_cost_usd: float = Field(default=1.0, ge=0.0)
    max_rounds: int = Field(default=6, gt=0)
    max_mutants_per_symbol: int = Field(default=5, ge=0)
    early_stop_min_cov_delta: float = Field(default=1.0, ge=0.0)
    early_stop_cov_patience: int = Field(default=2, ge=1)
    early_stop_target_ms_pct: float = Field(default=90.0, ge=0.0, le=100.0)
    early_stop_zero_kill_batches: int = Field(default=1, ge=1)


class MutationConfig(BaseModel):
    """V2.1 mutation engine execution, caching, and batching configuration."""

    persistent_session: bool = True
    incremental: bool = True
    batch_size: int = Field(default=3, ge=1)
    max_children: int = Field(default=2, ge=1)


class ExecutionConfig(BaseModel):
    """V2.3 parallelism, concurrency semaphores, caching, and optional smell refactoring."""

    max_workers: int = Field(default=1, ge=1)
    slm_concurrency: int = Field(default=1, ge=1)
    llm_concurrency: int = Field(default=4, ge=1)
    enable_cache: bool = True
    enable_smell_refactor: bool = False


class RunnerConfig(BaseModel):
    """Sandbox pytest + coverage runner configuration."""

    timeout_s: float = Field(default=30.0, gt=0.0)
    python_executable: str | None = None
    use_docker: bool = False


class LoggingConfig(BaseModel):
    """Reproducibility logging configuration."""

    results_dir: Path = Path("results")
    tag: str = "default"


class PyMutRouteConfig(BaseModel):
    """Root configuration model for PyMutRoute."""

    models: ModelsConfig = Field(default_factory=ModelsConfig)
    slicing: SlicingConfig = Field(default_factory=SlicingConfig)
    eq_filter: EqFilterConfig = Field(default_factory=EqFilterConfig)
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    mutation: MutationConfig = Field(default_factory=MutationConfig)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    runner: RunnerConfig = Field(default_factory=RunnerConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


_ENV_MODEL_OVERRIDES: tuple[tuple[str, str, str], ...] = (
    ("PMR_SLM_BASE_URL", "slm", "base_url"),
    ("PMR_SLM_MODEL", "slm", "model"),
    ("PMR_SLM_API_KEY", "slm", "api_key"),
    ("PMR_LLM_BASE_URL", "llm", "base_url"),
    ("PMR_LLM_MODEL", "llm", "model"),
    ("PMR_LLM_API_KEY", "llm", "api_key"),
)


def _apply_env_overrides(raw: dict[str, Any], env: Mapping[str, str]) -> dict[str, Any]:
    """Merge non-empty PMR_* environment overrides into the raw config dictionary."""
    data = dict(raw)
    models_raw = dict(data.get("models") or {})
    slm_raw = dict(models_raw.get("slm") or {})
    llm_raw = dict(models_raw.get("llm") or {})
    tiers = {"slm": slm_raw, "llm": llm_raw}

    for env_key, tier_name, field_name in _ENV_MODEL_OVERRIDES:
        value = env.get(env_key)
        if value is not None and value != "":
            tiers[tier_name][field_name] = value

    if slm_raw:
        models_raw["slm"] = slm_raw
    if llm_raw:
        models_raw["llm"] = llm_raw
    if models_raw:
        data["models"] = models_raw

    pred_path = env.get("PMR_PREDICTIVE_MODEL_PATH")
    if pred_path is not None and pred_path != "":
        routing_raw = dict(data.get("routing") or {})
        routing_raw["predictive_model_path"] = pred_path
        data["routing"] = routing_raw
    return data


def load_config(
    path: Path | str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> PyMutRouteConfig:
    """Load PyMutRouteConfig from an optional YAML file with PMR_* env overrides.

    Parameters
    ----------
    path:
        Optional path to a YAML configuration file. If omitted, schema defaults are used.
    env:
        Environment mapping to read ``PMR_*`` overrides from. Defaults to ``os.environ``.
    """
    raw: dict[str, Any] = {}
    if path is not None:
        config_path = Path(path)
        if not config_path.is_file():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if loaded is None:
            raw = {}
        elif isinstance(loaded, dict):
            raw = loaded
        else:
            raise ValueError(f"Expected YAML mapping in {config_path}, got {type(loaded).__name__}")

    env_map = os.environ if env is None else env
    merged = _apply_env_overrides(raw, env_map)
    return PyMutRouteConfig.model_validate(merged)


__all__ = [
    "BudgetConfig",
    "EqFilterConfig",
    "ExecutionConfig",
    "LoggingConfig",
    "ModelEndpointConfig",
    "ModelsConfig",
    "MutationConfig",
    "PyMutRouteConfig",
    "RoutingConfig",
    "RunnerConfig",
    "SlicingConfig",
    "load_config",
]
