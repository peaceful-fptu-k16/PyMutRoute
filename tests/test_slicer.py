"""Unit tests for C1 cross-file AST & call-graph context slicing (pymutroute.slicer)."""

from __future__ import annotations

from pathlib import Path

import pytest

from pymutroute.config import SlicingConfig
from pymutroute.slicer import (
    CallGraphSlicer,
    ContextSlicer,
    RepoSymbolIndex,
    WholeFileSlicer,
    build_slicer,
    estimate_tokens,
)
from pymutroute.types import Symbol

MINI_CALC_DIR = Path(__file__).parent / "fixtures" / "sample_projects" / "mini_calc"


def _find_symbol(symbols: list[Symbol], module: str, qualname: str) -> Symbol:
    for sym in symbols:
        if sym.module == module and sym.qualname == qualname:
            return sym
    raise AssertionError(f"Symbol {module}.{qualname} not found in {symbols}")


def test_build_slicer_factory_and_protocol() -> None:
    sliced = build_slicer(MINI_CALC_DIR, SlicingConfig(enabled=True, max_hops=2))
    whole = build_slicer(MINI_CALC_DIR, SlicingConfig(enabled=False))

    assert isinstance(sliced, CallGraphSlicer)
    assert isinstance(whole, WholeFileSlicer)
    assert isinstance(sliced, ContextSlicer)
    assert isinstance(whole, ContextSlicer)


def test_discover_symbols_on_mini_calc() -> None:
    slicer = CallGraphSlicer(MINI_CALC_DIR)
    symbols = slicer.discover_symbols(MINI_CALC_DIR)
    pairs = {(s.module, s.qualname) for s in symbols}

    assert ("mini_calc.ops", "add") in pairs
    assert ("mini_calc.ops", "divide") in pairs
    assert ("mini_calc.ops", "clamp") in pairs
    assert ("mini_calc.stats", "mean") in pairs
    assert ("mini_calc.stats", "weighted_average") in pairs
    assert ("mini_calc.stats", "summarize") in pairs


def test_mini_calc_mean_pulls_cross_file_callees_from_ops() -> None:
    slicer = CallGraphSlicer(MINI_CALC_DIR, max_hops=2)
    symbols = slicer.discover_symbols(MINI_CALC_DIR)
    mean_sym = _find_symbol(symbols, "mini_calc.stats", "mean")

    ctx = slicer.slice(mean_sym, max_tokens=4096)

    assert ctx.mode == "sliced"
    assert "def mean(" in ctx.source
    assert "def weighted_average(" not in ctx.source

    callee_names = {(c.module, c.qualname) for c in ctx.callees}
    assert ("mini_calc.ops", "add") in callee_names
    assert ("mini_calc.ops", "divide") in callee_names
    assert ("mini_calc.ops", "clamp") not in callee_names

    assert len(ctx.callee_sources) == len(ctx.callees)
    joined_snippets = "\n".join(ctx.callee_sources)
    assert "def add(" in joined_snippets
    assert "def divide(" in joined_snippets

    # Relevant imports should include mini_calc.ops and Sequence, plus __future__.
    joined_imports = "\n".join(ctx.imports)
    assert "from mini_calc.ops import" in joined_imports
    assert "from collections.abc import Sequence" in joined_imports
    assert ctx.cross_file_complexity == 2
    assert ctx.cross_file_complexity > 0
    assert ctx.token_estimate > 0


def test_mini_calc_summarize_two_hop_traversal_and_hop_control() -> None:
    symbols = CallGraphSlicer(MINI_CALC_DIR).discover_symbols(MINI_CALC_DIR)
    summarize_sym = _find_symbol(symbols, "mini_calc.stats", "summarize")

    # 2 hops: summarize -> mean (same file), clamp (ops.py) -> add, divide (ops.py)
    ctx_2hop = CallGraphSlicer(MINI_CALC_DIR, max_hops=2).slice(summarize_sym, max_tokens=4096)
    callees_2hop = {(c.module, c.qualname) for c in ctx_2hop.callees}
    assert ("mini_calc.stats", "mean") in callees_2hop
    assert ("mini_calc.ops", "clamp") in callees_2hop
    assert ("mini_calc.ops", "add") in callees_2hop
    assert ("mini_calc.ops", "divide") in callees_2hop
    # Cross-file callees: clamp, add, divide -> 3 (mean is same-file)
    assert ctx_2hop.cross_file_complexity == 3

    # 1 hop: only direct callees mean and clamp
    ctx_1hop = CallGraphSlicer(MINI_CALC_DIR, max_hops=1).slice(summarize_sym, max_tokens=4096)
    callees_1hop = {(c.module, c.qualname) for c in ctx_1hop.callees}
    assert callees_1hop == {("mini_calc.stats", "mean"), ("mini_calc.ops", "clamp")}
    assert ctx_1hop.cross_file_complexity == 1

    # 0 hops: no callees
    ctx_0hop = CallGraphSlicer(MINI_CALC_DIR, max_hops=0).slice(summarize_sym, max_tokens=4096)
    assert ctx_0hop.callees == ()
    assert ctx_0hop.cross_file_complexity == 0


def test_mini_calc_leaf_function_has_zero_cross_file_complexity() -> None:
    slicer = CallGraphSlicer(MINI_CALC_DIR, max_hops=2)
    symbols = slicer.discover_symbols(MINI_CALC_DIR)
    add_sym = _find_symbol(symbols, "mini_calc.ops", "add")

    ctx = slicer.slice(add_sym, max_tokens=4096)
    assert ctx.callees == ()
    assert ctx.cross_file_complexity == 0


def test_whole_file_slicer_and_sliced_token_savings(tmp_path: Path) -> None:
    pkg = tmp_path / "bigpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "helper.py").write_text(
        'def double(x: int) -> int:\n    """Double x."""\n    return x * 2\n',
        encoding="utf-8",
    )

    # Create a large module with many unrelated functions plus one target calling helper.double.
    filler = "\n\n".join(
        f'def unrelated_{i}(x: int) -> int:\n    """Unrelated helper {i}."""\n    return x + {i}'
        for i in range(25)
    )
    target_mod = (
        "from .helper import double\n\n"
        f"{filler}\n\n"
        "def compute_score(n: int) -> int:\n"
        '    """Compute doubled score."""\n'
        "    return double(n) + 1\n"
    )
    (pkg / "service.py").write_text(target_mod, encoding="utf-8")

    call_slicer = CallGraphSlicer(tmp_path, max_hops=2)
    whole_slicer = WholeFileSlicer(tmp_path)

    symbols = call_slicer.discover_symbols(tmp_path)
    target = _find_symbol(symbols, "bigpkg.service", "compute_score")

    sliced_ctx = call_slicer.slice(target, max_tokens=4096)
    whole_ctx = whole_slicer.slice(target, max_tokens=4096)

    assert sliced_ctx.mode == "sliced"
    assert whole_ctx.mode == "whole_file"
    assert whole_ctx.callees == ()
    assert whole_ctx.cross_file_complexity == sliced_ctx.cross_file_complexity
    assert whole_ctx.cross_file_complexity > 0
    assert "def unrelated_0(" in whole_ctx.source
    assert "def unrelated_0(" not in sliced_ctx.source
    assert ("bigpkg.helper", "double") in {(c.module, c.qualname) for c in sliced_ctx.callees}
    assert sliced_ctx.token_estimate < whole_ctx.token_estimate


def test_relative_imports_and_init_reexports_and_external_deps(tmp_path: Path) -> None:
    pkg = tmp_path / "app"
    sub = pkg / "sub"
    sub.mkdir(parents=True)

    # Chained re-export: app/sub/impl.py -> app/sub/__init__.py -> app/__init__.py
    (sub / "impl.py").write_text(
        "def normalize(text: str) -> str:\n"
        '    """Trim and lowercase text."""\n'
        "    return text.strip().lower()\n",
        encoding="utf-8",
    )
    (sub / "__init__.py").write_text(
        "from .impl import normalize\n",
        encoding="utf-8",
    )
    (pkg / "core.py").write_text(
        "class Formatter:\n"
        "    def format_tag(self, value: str) -> str:\n"
        '        """Wrap value in brackets."""\n'
        '        return f"[{value}]"\n',
        encoding="utf-8",
    )
    (pkg / "__init__.py").write_text(
        "from .sub import normalize\nfrom .core import Formatter\n",
        encoding="utf-8",
    )
    # Consumer using parent relative import (..), __init__.py re-exports, mockable stdlib,
    # and third-party external library.
    (sub / "consumer.py").write_text(
        "import math\n"
        "import subprocess\n"
        "import requests\n"
        "from .. import Formatter, normalize\n\n"
        "def run_pipeline(raw: str, fmt: Formatter) -> str:\n"
        "    cleaned = normalize(raw)\n"
        "    _ = math.floor(1.5)\n"
        "    _ = subprocess.PIPE\n"
        "    _ = requests.codes\n"
        "    return fmt.format_tag(cleaned)\n",
        encoding="utf-8",
    )

    slicer = CallGraphSlicer(tmp_path, max_hops=2)
    symbols = slicer.discover_symbols(tmp_path)
    target = _find_symbol(symbols, "app.sub.consumer", "run_pipeline")

    ctx = slicer.slice(target, max_tokens=4096)
    callee_pairs = {(c.module, c.qualname) for c in ctx.callees}

    # Resolved through chained __init__.py re-exports + relative `from .. import ...`
    assert ("app.sub.impl", "normalize") in callee_pairs
    # Resolved via parameter type annotation `fmt: Formatter`
    assert ("app.core", "Formatter.format_tag") in callee_pairs

    # Cross-file callees (2: normalize, Formatter.format_tag)
    # + external/mockable imports (2: subprocess, requests; math is pure stdlib) = 4
    assert ctx.cross_file_complexity == 4


def test_budget_truncation_respects_max_tokens(tmp_path: Path) -> None:
    pkg = tmp_path / "tight"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")

    # Long callee (> 12 lines) to exercise compact signature+docstring fallback and dropping.
    long_body = "\n".join(f"    acc += {i}" for i in range(25))
    (pkg / "heavy.py").write_text(
        "def heavy_compute(x: int) -> int:\n"
        '    """Perform a long multi-step computation."""\n'
        "    acc = x\n"
        f"{long_body}\n"
        "    return acc\n",
        encoding="utf-8",
    )
    (pkg / "entry.py").write_text(
        "from .heavy import heavy_compute\n\n"
        "def run(x: int) -> int:\n"
        "    return heavy_compute(x) + 1\n",
        encoding="utf-8",
    )

    slicer = CallGraphSlicer(tmp_path, max_hops=2)
    target = _find_symbol(slicer.discover_symbols(tmp_path), "tight.entry", "run")

    # Medium budget: long callee should be rendered compactly (with `...`) rather than full body.
    ctx_medium = slicer.slice(target, max_tokens=120)
    assert ctx_medium.token_estimate <= 120
    assert len(ctx_medium.callee_sources) == 1
    assert "..." in ctx_medium.callee_sources[0]
    assert "acc += 20" not in ctx_medium.callee_sources[0]

    # Very tight budget: strictly obeys max_tokens even if target itself must be truncated,
    # while still reporting true cross_file_complexity for C3.
    ctx_tiny = slicer.slice(target, max_tokens=10)
    assert ctx_tiny.token_estimate <= 10
    assert estimate_tokens(ctx_tiny.source) <= 10
    assert ctx_tiny.cross_file_complexity == 1

    # WholeFileSlicer also strictly respects max_tokens.
    whole_tiny = WholeFileSlicer(tmp_path).slice(target, max_tokens=10)
    assert whole_tiny.token_estimate <= 10


def test_resilience_to_syntax_error_and_circular_reexports(tmp_path: Path) -> None:
    pkg = tmp_path / "edge"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("from .a import ghost\n", encoding="utf-8")
    (pkg / "a.py").write_text("from .b import ghost\n", encoding="utf-8")
    (pkg / "b.py").write_text("from .a import ghost\n", encoding="utf-8")
    (pkg / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
    (pkg / "ok.py").write_text("def healthy() -> int:\n    return 42\n", encoding="utf-8")

    idx = RepoSymbolIndex(tmp_path)
    # Circular re-export returns None without RecursionError.
    assert idx.resolve_symbol("edge", "ghost") is None
    # Healthy module is still indexed despite broken.py.
    assert idx.get_symbol("edge.ok", "healthy") is not None


def test_invalid_arguments_raise_value_error() -> None:
    with pytest.raises(ValueError, match="max_hops"):
        CallGraphSlicer(MINI_CALC_DIR, max_hops=-1)
    with pytest.raises(ValueError, match="default_max_tokens"):
        CallGraphSlicer(MINI_CALC_DIR, default_max_tokens=0)
    with pytest.raises(ValueError, match="default_max_tokens"):
        WholeFileSlicer(MINI_CALC_DIR, default_max_tokens=0)

    slicer = CallGraphSlicer(MINI_CALC_DIR)
    sym = slicer.discover_symbols(MINI_CALC_DIR)[0]
    with pytest.raises(ValueError, match="max_tokens"):
        slicer.slice(sym, max_tokens=0)


def test_discover_symbols_deduplicates_class_methods_by_default(tmp_path: Path) -> None:
    pkg = tmp_path / "calc"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "engine.py").write_text(
        "class Calculator:\n"
        "    def _helper(self, x: int) -> int:\n"
        "        return x * 2\n\n"
        "    def add(self, a: int, b: int) -> int:\n"
        "        return self._helper(a) + b\n",
        encoding="utf-8",
    )
    (pkg / "api.py").write_text(
        "from .engine import Calculator\n\n"
        "def compute(calc: Calculator, x: int, y: int) -> int:\n"
        "    return calc.add(x, y)\n",
        encoding="utf-8",
    )

    slicer = CallGraphSlicer(tmp_path, max_hops=2)
    whole_slicer = WholeFileSlicer(tmp_path, max_hops=2)

    # Default discover_symbols() emits only top-level classes and functions (no class methods).
    default_syms = slicer.discover_symbols(tmp_path)
    default_pairs = {(s.module, s.qualname, s.kind) for s in default_syms}
    assert default_pairs == {
        ("calc.engine", "Calculator", "class"),
        ("calc.api", "compute", "function"),
    }
    assert {(s.module, s.qualname) for s in whole_slicer.discover_symbols(tmp_path)} == {
        ("calc.engine", "Calculator"),
        ("calc.api", "compute"),
    }

    # Opt-in include_class_methods=True still returns all methods.
    with_methods = slicer.discover_symbols(tmp_path, include_class_methods=True)
    with_method_pairs = {(s.module, s.qualname, s.kind) for s in with_methods}
    assert ("calc.engine", "Calculator.add", "method") in with_method_pairs
    assert ("calc.engine", "Calculator._helper", "method") in with_method_pairs

    # RepoSymbolIndex still indexes methods so 2-hop call-graph resolution works 100%.
    assert slicer.index.get_symbol("calc.engine", "Calculator.add") is not None
    assert slicer.index.get_symbol("calc.engine", "Calculator._helper") is not None

    compute_sym = _find_symbol(default_syms, "calc.api", "compute")
    ctx = slicer.slice(compute_sym, max_tokens=4096)
    callee_pairs = {(c.module, c.qualname) for c in ctx.callees}
    assert ("calc.engine", "Calculator.add") in callee_pairs
    assert ("calc.engine", "Calculator._helper") in callee_pairs

