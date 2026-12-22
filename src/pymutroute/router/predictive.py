"""Predictive XGBoost/GBDT router and static AST feature extractor (P4.8).

Runtime inference uses pure Python (``math.exp`` + serialized JSON trees) so core
``pymutroute`` keeps zero heavyweight ML runtime dependencies.
"""

from __future__ import annotations

import ast
import json
import math
import textwrap
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

from pymutroute.router.base import (
    TRIGGER_BUDGET_CAP_DOWNGRADE,
    RoutingDecision,
)
from pymutroute.router.policies import CascadedPolicy, _validate_budget
from pymutroute.types import CodeContext, ErrorKind, Symbol, TaskState, Tier

TRIGGER_PREDICTIVE_ESCALATE: Final[str] = "predictive_escalate"

AST_FEATURE_NAMES: Final[tuple[str, ...]] = (
    "symbol_loc",
    "cyclomatic_complexity",
    "num_params",
    "has_decorators",
    "has_exception_handlers",
    "has_loops",
    "is_class",
    "is_method",
)

STATE_FEATURE_NAMES: Final[tuple[str, ...]] = (
    "round_index",
    "consecutive_failures",
    "surviving_mutant_rounds",
    "cross_file_complexity",
    "line_coverage_pct",
    "branch_coverage_pct",
    "last_error_syntax",
    "last_error_import",
    "last_error_assertion",
    "last_error_runtime",
    "last_error_timeout",
)

ALL_PREDICTIVE_FEATURES: Final[tuple[str, ...]] = AST_FEATURE_NAMES + STATE_FEATURE_NAMES


def _sigmoid(logit: float) -> float:
    if logit >= 0.0:
        exp_neg = math.exp(-logit)
        return 1.0 / (1.0 + exp_neg)
    exp_pos = math.exp(logit)
    return exp_pos / (1.0 + exp_pos)


def extract_ast_features(source: str, *, kind: str = "function") -> dict[str, float]:
    """Extract lightweight static AST structural features from a symbol's source snippet."""
    lines = [line for line in source.splitlines() if line.strip()]
    loc = float(len(lines))
    base_features: dict[str, float] = {
        "symbol_loc": loc,
        "cyclomatic_complexity": 1.0,
        "num_params": 0.0,
        "has_decorators": 0.0,
        "has_exception_handlers": 0.0,
        "has_loops": 0.0,
        "is_class": 1.0 if kind == "class" else 0.0,
        "is_method": 1.0 if kind == "method" else 0.0,
    }
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return base_features

    cc = 1
    num_params = 0
    has_decorators = 0.0
    has_except = 0.0
    has_loops = 0.0

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.decorator_list:
                has_decorators = 1.0
            param_count = (
                len(node.args.posonlyargs)
                + len(node.args.args)
                + len(node.args.kwonlyargs)
                + (1 if node.args.vararg is not None else 0)
                + (1 if node.args.kwarg is not None else 0)
            )
            num_params = max(num_params, param_count)
        elif isinstance(node, ast.ClassDef):
            if node.decorator_list:
                has_decorators = 1.0
        elif isinstance(node, (ast.If, ast.IfExp, ast.With, ast.AsyncWith, ast.Assert)):
            cc += 1
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.While, ast.comprehension)):
            cc += 1
            has_loops = 1.0
        elif isinstance(node, ast.ExceptHandler):
            cc += 1
            has_except = 1.0
        elif isinstance(node, ast.BoolOp):
            cc += max(0, len(node.values) - 1)

    base_features["cyclomatic_complexity"] = float(cc)
    base_features["num_params"] = float(num_params)
    base_features["has_decorators"] = has_decorators
    base_features["has_exception_handlers"] = has_except
    base_features["has_loops"] = has_loops
    return base_features


def _eval_xgb_tree(node: Mapping[str, Any], features: Mapping[str, float]) -> float:
    """Evaluate a single XGBoost JSON-dumped decision tree on ``features``."""
    cur: Mapping[str, Any] = node
    while "leaf" not in cur:
        split_name = str(cur["split"])
        threshold = float(cur["split_condition"])
        children = {int(child["nodeid"]): child for child in cur["children"]}
        val = features.get(split_name)
        if val is None or math.isnan(val):
            next_id = int(cur.get("missing", cur["no"]))
        elif val < threshold:
            next_id = int(cur["yes"])
        else:
            next_id = int(cur["no"])
        cur = children[next_id]
    return float(cur["leaf"])


@dataclass(frozen=True)
class JsonTreeEnsemble:
    """Portable binary-logistic boosted tree ensemble serialized as pure JSON."""

    feature_names: tuple[str, ...]
    base_margin: float
    trees: tuple[dict[str, Any], ...]
    calibration_a: float = 1.0
    calibration_b: float = 0.0

    def predict_margin(self, features: Mapping[str, float]) -> float:
        """Compute raw additive log-odds margin."""
        total = self.base_margin
        for tree in self.trees:
            total += _eval_xgb_tree(tree, features)
        return total

    def predict_proba(self, features: Mapping[str, float]) -> float:
        """Compute calibrated escalation probability within ``[0.0, 1.0]``."""
        raw_margin = self.predict_margin(features)
        calibrated = self.calibration_a * raw_margin + self.calibration_b
        return _sigmoid(calibrated)

    def to_dict(self) -> dict[str, Any]:
        """Serialize ensemble parameters and JSON trees cleanly."""
        return {
            "format": "pymutroute_xgb_json_v1",
            "feature_names": list(self.feature_names),
            "base_margin": self.base_margin,
            "trees": list(self.trees),
            "calibration_a": self.calibration_a,
            "calibration_b": self.calibration_b,
        }

    def save_json_file(self, path: Path) -> Path:
        """Write model artifact to JSON on disk."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> JsonTreeEnsemble:
        """Load ensemble from parsed JSON mapping."""
        names = tuple(str(name) for name in payload.get("feature_names", ()))
        base_margin = float(payload.get("base_margin", 0.0))
        trees = tuple(dict(tree) for tree in payload.get("trees", ()))
        cal_a = float(payload.get("calibration_a", 1.0))
        cal_b = float(payload.get("calibration_b", 0.0))
        return cls(
            feature_names=names,
            base_margin=base_margin,
            trees=trees,
            calibration_a=cal_a,
            calibration_b=cal_b,
        )

    @classmethod
    def from_json_file(cls, path: Path) -> JsonTreeEnsemble:
        """Load serialized ensemble from a JSON file path."""
        if not path.is_file():
            raise FileNotFoundError(f"Predictive router model not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Invalid predictive router model payload in {path}")
        return cls.from_dict(payload)


def precompute_symbol_features(
    symbols: Sequence[Symbol],
    contexts: Mapping[str, CodeContext],
) -> dict[str, dict[str, float]]:
    """Precompute pure static AST features before routing so ``decide()`` stays I/O-free."""
    table: dict[str, dict[str, float]] = {}
    for sym in symbols:
        key = f"{sym.module}.{sym.qualname}"
        ctx = contexts.get(key)
        if ctx is None or not ctx.source:
            continue
        feats = extract_ast_features(ctx.source, kind=sym.kind)
        table[key] = feats
        table.setdefault(sym.qualname, feats)
    return table


def build_state_features(
    state: TaskState,
    static_features: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Build complete feature vector from ``TaskState`` and optional static AST features."""
    default_loc = float(max(1, state.target.end_lineno - state.target.lineno + 1))
    features: dict[str, float] = {
        "symbol_loc": default_loc,
        "cyclomatic_complexity": 1.0,
        "num_params": 0.0,
        "has_decorators": 0.0,
        "has_exception_handlers": 0.0,
        "has_loops": 0.0,
        "is_class": 1.0 if state.target.kind == "class" else 0.0,
        "is_method": 1.0 if state.target.kind == "method" else 0.0,
    }
    if static_features is not None:
        for name in AST_FEATURE_NAMES:
            if name in static_features:
                features[name] = float(static_features[name])

    features["round_index"] = float(state.round_index)
    features["consecutive_failures"] = float(state.consecutive_failures)
    features["surviving_mutant_rounds"] = float(state.surviving_mutant_rounds)
    features["cross_file_complexity"] = float(state.cross_file_complexity)
    features["line_coverage_pct"] = float(state.line_coverage_pct)
    features["branch_coverage_pct"] = float(state.branch_coverage_pct)
    features["last_error_syntax"] = 1.0 if state.last_error_kind == ErrorKind.SYNTAX else 0.0
    features["last_error_import"] = 1.0 if state.last_error_kind == ErrorKind.IMPORT else 0.0
    features["last_error_assertion"] = (
        1.0 if state.last_error_kind == ErrorKind.ASSERTION else 0.0
    )
    features["last_error_runtime"] = 1.0 if state.last_error_kind == ErrorKind.RUNTIME else 0.0
    features["last_error_timeout"] = 1.0 if state.last_error_kind == ErrorKind.TIMEOUT else 0.0
    return features


@dataclass(frozen=True)
class PredictiveRouterPolicy:
    """Cost-aware Tri-Zone GBDT/XGBoost predictive router with cascaded fallback & budget guard.

    Zones (when ``low_threshold`` is set):
    - Zone 1 (``prob < low_threshold``): standard ``fallback`` (SLM-first, e.g. ``k=2``).
    - Zone 2 (``low_threshold <= prob < threshold``): tight probe (``k=min(1, fallback.k)``).
    - Zone 3 (``prob >= threshold``): direct LLM escalation when expected latency/cost utility
      is non-negative and within budget; otherwise downgrades to Zone-2 ``k=1`` probe.
    """

    model: JsonTreeEnsemble | None = None
    threshold: float = 0.5
    low_threshold: float | None = None
    cost_weight: float = 0.0
    estimated_slm_latency_s: float = 25.0
    estimated_llm_cost_usd: float = 0.002
    max_budget_usd: float | None = None
    fallback: CascadedPolicy = field(default_factory=CascadedPolicy)
    symbol_features: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    allow_disk_fallback: bool = True

    def __post_init__(self) -> None:
        if not (0.0 <= self.threshold <= 1.0):
            raise ValueError(f"threshold must be within [0.0, 1.0], got {self.threshold}")
        if self.low_threshold is not None and not (0.0 <= self.low_threshold <= self.threshold):
            raise ValueError(
                f"low_threshold ({self.low_threshold}) must be within [0.0, {self.threshold}]"
            )
        if self.cost_weight < 0.0:
            raise ValueError(f"cost_weight must be >= 0.0, got {self.cost_weight}")
        _validate_budget(self.max_budget_usd)

    def _resolve_static_features(self, state: TaskState) -> Mapping[str, float] | None:
        static_feats = self.symbol_features.get(
            f"{state.target.module}.{state.target.qualname}"
        ) or self.symbol_features.get(state.target.qualname)
        if static_feats is not None:
            return static_feats
        if not self.allow_disk_fallback:
            return None
        target_path = state.target.file_path
        if target_path.is_file():
            try:
                lines = target_path.read_text(encoding="utf-8", errors="replace").splitlines()
                start_idx = max(0, state.target.lineno - 1)
                end_idx = max(start_idx + 1, state.target.end_lineno)
                snippet = "\n".join(lines[start_idx:end_idx])
                if snippet.strip():
                    return extract_ast_features(snippet, kind=state.target.kind)
            except OSError:
                return None
        return None

    def _probe_fallback(self) -> CascadedPolicy:
        return replace(
            self.fallback,
            max_fail_rounds=min(1, self.fallback.max_fail_rounds),
        )

    def decide(self, state: TaskState) -> RoutingDecision:
        """Predict escalation probability and apply Tri-Zone cost-aware routing."""
        if self.model is None:
            return self.fallback.decide(state)

        static_feats = self._resolve_static_features(state)
        features = build_state_features(state, static_feats)
        prob = self.model.predict_proba(features)

        if self.low_threshold is not None and prob < self.low_threshold:
            return self.fallback.decide(state)
        if prob < self.threshold:
            if self.low_threshold is not None:
                return self._probe_fallback().decide(state)
            return self.fallback.decide(state)

        if self.cost_weight > 0.0 and state.round_index == 0:
            utility = (
                prob * self.estimated_slm_latency_s
                - self.cost_weight * self.estimated_llm_cost_usd
            )
            if utility < 0.0:
                return self._probe_fallback().decide(state)

        if self.max_budget_usd is not None and state.total_cost_usd >= self.max_budget_usd:
            return RoutingDecision(
                tier=Tier.SLM,
                escalated=False,
                reason=(
                    f"Budget cap reached ({state.total_cost_usd:.4f} >= "
                    f"{self.max_budget_usd:.4f} USD); downgraded predictive escalation "
                    f"(p={prob:.3f}) to Tier 1 SLM."
                ),
                trigger=TRIGGER_BUDGET_CAP_DOWNGRADE,
            )

        return RoutingDecision(
            tier=Tier.LLM,
            escalated=True,
            reason=(
                f"Predictive escalation probability ({prob:.3f}) >= threshold "
                f"({self.threshold:.2f}); routing to Tier 2 LLM."
            ),
            trigger=TRIGGER_PREDICTIVE_ESCALATE,
        )


__all__ = [
    "ALL_PREDICTIVE_FEATURES",
    "AST_FEATURE_NAMES",
    "STATE_FEATURE_NAMES",
    "TRIGGER_PREDICTIVE_ESCALATE",
    "JsonTreeEnsemble",
    "PredictiveRouterPolicy",
    "build_state_features",
    "extract_ast_features",
    "precompute_symbol_features",
]
