# Chapter 3: PyMutRoute Methodology and Core Algorithms

This chapter formalizes the technical design and core algorithms behind **PyMutRoute**'s three synergistic scientific contributions: (1) token-budgeted cross-file AST and call-graph context slicing (**C1**), (2) a Python-specific, type-preserving two-stage equivalent mutant filter (**C2**), and (3) a training-free, execution-guided cascaded SLM$\rightarrow$LLM router with a strict Budget Guard (**C3**). It then presents modular extensions `P4.8` and `P4.9`, analyzes bidirectional coupling across C1–C3, and details the **PyMutRoute~v2.0 (`v0.2.0`)** throughput and filter-hardening upgrades.

---

## 3.1. Overview of the Synergistic Two-Phase Pipeline

For each target symbol $s$ (function or method) inside source package $P$ of a multi-file Python repository $R$, `TestGenAgent` orchestrates a deterministic two-phase execution loop (Figure~3.1):

- **Pre-Processing Step (C1):** `CallGraphSlicer` indexes the entire repository through `RepoSymbolIndex`, resolves cross-file imports and 1–2 hop callees around $s$, packs `CodeContext` within `max_context_tokens` (default 4,096 tokens), and computes `cross_file_complexity` ($\sigma$) before any truncation occurs.
- **Phase~A — Coverage-Guided Generation, Repair, and Expansion:** Runs for at most `max_rounds` iterations (default 6). At every step, C3 selects `Tier.SLM` or `Tier.LLM` deterministically from the immutable `TaskState`. Generated code is extracted, syntax-checked via `ast.parse`, and executed inside `PytestSandboxRunner`. Any `SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, or `TIMEOUT` failure increments `consecutive_failures` and passes exact tracebacks into repair prompts. Passing candidates update `best_test_code` ranked by `(symbol_line_cov, pkg_line_cov, pkg_branch_cov)`, reset `consecutive_failures = 0`, and exit Phase~A early once symbol line coverage reaches `target_coverage_pct` (90%).
- **Phase~B — Mutation Testing, C2 Filtering, and Mutant Killing:** Given a passing Phase~A suite $t^\star$, `MutmutEngine` invokes `mutmut` with `covered_only = True` to restrict instrumentation to executed lines. Surviving mutants inside $s$'s line span pass through `TwoStageEquivalenceFilter` (**C2**). Only actionable non-equivalent mutants enter killing rounds (at most $\max(2, m+1)$ attempts per mutant). A candidate suite $t'$ replaces $t^\star$ if and only if (i) all tests pass under `pytest`, (ii) the target mutant is killed and total survivors strictly decrease, and (iii) zero structural coverage regression occurs.

```mermaid
flowchart LR
    C1 --> PhaseA --> PhaseB
```

---

## 3.2. Contribution C1: Cross-File Call-Graph Slicing

### 3.2.1. Design Motivation

In multi-file Python repositories, supplying only the target function body hides helper signatures, custom exception classes, and data structures declared across module boundaries, causing `ImportError`, invalid arguments, or mismatched mocks `[cite: wang2026multifiletest]`. Conversely, injecting complete source files or whole repositories wastes prompt tokens and induces attention dilution inside a 7B SLM's limited context window. Under **ADR-0003**, C1 operates exclusively over Python's standard `ast` module with zero external dependencies (`RepoSymbolIndex`, `CallGraphSlicer`, and `WholeFileSlicer` for *w/o C1* ablations).

### 3.2.2. Relative Imports and Re-Export Resolution

`RepoSymbolIndex` walks the repository (supporting both flat and `src/` layouts while skipping `.venv`, `__pycache__`, `.git`, `build`, and `dist`), mapping every `.py` file to its dotted module name and package indicator `is_package = (file_path.name == "__init__.py")`. Accurate cross-file symbol binding relies on three mechanisms:

1. **Relative Import Resolution:** For every `ast.ImportFrom` node with `node.level` $\ell > 0$, `pkg_parts` stores the enclosing package path (`module_name.split(".")` when `is_package` is true, or excluding the leaf module stem otherwise). Ascending $\ell - 1$ levels yields `base_parts = pkg_parts[:len(pkg_parts) - (level - 1)]`, concatenated with `node.module` when present.
2. **Cycle-Guarded Re-Export Traversal:** `resolve_symbol(module_name, attr_name, _seen)` follows a three-step chain: (i) direct lookup in `mod.symbols[attr_name]`, (ii) recursive resolution through `mod.bindings[attr_name]` to `(binding.target_module, binding.imported_attr)`, and (iii) wildcard lookup across `mod.star_imports` (`from ... import *`). Tracking visited `(module, attr)` pairs in `_seen` prevents infinite recursion on circular imports.
3. **Call-Site Expansion & Breadth-First Search (BFS):** Extracts invocation targets from `ast.Call` nodes, decorators, and base classes—handling bare calls `func()`, instance and class calls `self.method()` / `cls.method()`, static `ClassName.method()`, type-annotated locals (`x: Foo; x.bar()`), module aliases (`import pkg.ops as ops`), and dotted chains (`pkg.ops.add()`)—expanded via BFS up to `max_hops = 2`.

### 3.2.3. Token-Budgeted Packing and Coupling Score

Prompt sizing uses a deterministic, tokenizer-independent character heuristic:

$$\widehat{\text{tok}}(x) = \begin{cases} 0, & \text{if } x = \varepsilon \\ \max\left(1, \lfloor |x| / 4 \rfloor\right), & \text{otherwise} \end{cases}$$

The context budget `max_tokens` (default 4,096) packs prompt segments in strict priority order:

1. **Target Source (`target_source`):** Always placed first, truncating at clean line boundaries (`# ... [truncated]`) only if the target symbol itself exceeds `max_tokens`.
2. **Referenced Imports:** Retains `from __future__` directives and every import statement whose bound identifier appears in the target AST.
3. **Hop-Ordered Callees (`callee_sources`, hop~1 before hop~2):** Callees of at most 12 lines appear verbatim while budget remains; longer callees or tight budgets compact each callee to its signature, type annotations, docstring, and an ellipsis body (`...`), safely omitting deeper hops once the budget is exhausted.

Critically, **before any truncation**, C1 computes the target's structural coupling score feeding C3 threshold $T$:

$$\text{cross\_file\_complexity}(s) = \left|\mathcal{C}_{\text{cross}}(s)\right| + \left|\mathcal{E}_{\text{ext}}(s)\right|$$

Here, $\mathcal{C}_{\text{cross}}(s)$ counts distinct resolved callees within `max_hops` residing outside $s$'s file, and $\mathcal{E}_{\text{ext}}(s)$ counts external or side-effecting standard-library dependencies that require mocking or fixture setup (`os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, etc.), intentionally excluding pure typing and arithmetic imports (`typing`, `collections.abc`, `math`, and `__future__`).

*Static Analysis Boundary:* Pure static AST inspection cannot resolve dynamic runtime dispatch (`getattr(obj, name)()`, `eval`/`exec`, or runtime monkey-patching). When a call target is statically ambiguous, C1 omits uncertain callees rather than guessing, delegating recovery to Phase~A traceback repair and C3 escalation.

---

## 3.3. Contribution C2: Two-Stage Equivalent Mutant Filter

### 3.3.1. Coverage Masking vs. Semantic Filtering

A common pitfall in mutation-testing literature is conflating `mutmut`'s `mutate_only_covered_lines = true` option with equivalent mutant filtering. Under **ADR-0004**, PyMutRoute separates these concerns cleanly:

- **Infrastructure Search-Space Masking (`MutmutEngine`):** Setting `covered_only = True` avoids generating mutants on uncovered lines (trimming raw candidate volume by 32–46% in early pilot profiling), yet leaves all semantic equivalents residing on executed lines intact.
- **Scientific Contribution C2 (`TwoStageEquivalenceFilter`):** Performs **precision-first** semantic classification over surviving mutants on covered lines so actionable, killable mutants are never wrongly discarded.

### 3.3.2. Stage 1: Type-Preserving Python AST Rules

Whereas C and C++ benefit from *Trivial Compiler Equivalence (TCE)* `[cite: papadakis2015tce]` through optimizing compilers, interpreted Python executes AST-derived bytecode without aggressive dead-code or type-invariant folding. Stage~1 (`AstEquivalenceFilter`) bridges this gap with **five deterministic Python AST normalization rules** executing in under 1 ms at \$0.00 API cost and returning `confidence = 1.0` upon match (Table~3.1).

**Table 3.1:** Five Python-specific static AST rules in C2 Stage~1.

| # | Rule Name | AST Normalization / Pruning Rule | Conservative Safety Guard (False-Positive Prevention) |
| :-: | :--- | :--- | :--- |
| 1 | `docstring_or_comment_only` | Strips leading `ast.Expr(ast.Constant(str))` docstrings in `Module`, `ClassDef`, `FunctionDef`, and `AsyncFunctionDef` before comparing canonical ASTs (also absorbing comments and whitespace). | Disabled automatically whenever the source references `__doc__`. |
| 2 | `type_annotation_only` | Strips `arg.annotation`, `returns`, and `AnnAssign.annotation` (preserving defaults and assigned values) prior to AST comparison. | Disabled automatically if `get_type_hints` or `__annotations__` is referenced. |
| 3 | `dead_code_branch` | Prunes statically unreachable bodies (`if False:`, `if [typing.]TYPE_CHECKING:`, `else` of `if True:`) and statements following unconditional `return` or `raise` inside a block. | Mutations modifying the guard condition itself (`if False:` $\rightarrow$ `if True:`) or the `return`/`raise` statement are never pruned. |
| 4 | `logging_or_debug_string` | Normalizes static literal fragments (including f-string constant chunks while keeping `{expr}` expressions and non-string args intact) in `logger.debug(...)` and `logging.debug(...)`. | Restricted to `debug` severity by default (`include_warnings=False`), leaving `info`, `warning`, and `error` messages unprotected. |
| 5 | `algebraic_identity` | Matches identities preserving **both value and runtime Python type**: integer `x + 0` $\leftrightarrow$ `x - 0` (exact `int` `0`), `a == b` $\leftrightarrow$ `b == a` and `a != b` $\leftrightarrow$ `b != a` (pure subexpressions), `range(0, n)` $\leftrightarrow$ `range(n)`, and `not (not e)` $\leftrightarrow$ `e` (provably boolean `e`, or `bool(x)`). | Strictly excludes type-altering identities such as `x * 1` $\leftrightarrow$ `x / 1` or `x // 1`. |

Rule~5 (`algebraic_identity`) enforces strict Python runtime type preservation for three concrete reasons:

- **Excluding `x * 1` $\leftrightarrow$ `x / 1`:** In Python~3, true division `/` always coerces `int` operands to `float` (`3 * 1 == 3` is `int`, whereas `3 / 1 == 3.0` is `float`), breaking `isinstance(..., int)` assertions, changing `repr()` output, and losing arbitrary-precision integer accuracy above 53-bit IEEE-754 floats.
- **Excluding `x * 1` $\leftrightarrow$ `x // 1`:** Floor division truncates fractional floats (`3.5 // 1 == 3.0 != 3.5`).
- **Guarding `not (not x)` $\leftrightarrow$ `x`:** For non-boolean operands (`x = 5`), `not (not 5)` evaluates to `True` rather than `5`, so simplification applies strictly when `x` is provably boolean or wrapped in `bool(...)`.

### 3.3.3. Stage 2: Conservative Local SLM Classifier

`TwoStageEquivalenceFilter` executes in **short-circuit** order: Stage~1 matches return immediately at \$0.00 cost. Unmatched survivors proceed to Stage~2 (`SlmEquivalenceFilter`):

- **Prompt Payload:** Supplies target file path, line span, original and mutated lines, mutation operator, unified diff, and C1 context capped at 1,500 characters (expanded to 2,000 characters in `v0.2.0` audit prompts).
- **Inference Setup:** Invokes Tier~1 SLM at `temperature = 0.0`, requiring a strict JSON response `{"equivalent": bool, "confidence": float, "reason": str}`.
- **Precision-First Gate:** Declares a mutant equivalent if and only if JSON parses cleanly, `equivalent is True`, and `confidence >= confidence_threshold` (default $\theta_{\text{conf}} = 0.70$ in v1.0; hardened to $0.85$ in v2.0). Malformed JSON, schema errors, non-finite scores, or timeouts conservatively return `False` (killable).

---

## 3.4. Contribution C3: Cascaded Routing and Budget Guard

### 3.4.1. Deterministic Routing and (k, m, T) Thresholds

Whereas general NLP cascades depend on noisy self-verification `[cite: aggarwal2024automix]` or learned trajectory value models `[cite: son2026swerouter]`, **ADR-0005** defines `CascadedPolicy` as a pure deterministic state-machine function mapping an immutable snapshot `TaskState` $= (f_{\text{fail}}, r_{\text{mut}}, \sigma, c)$ to `RoutingDecision(tier, escalated, reason, trigger)`:

$$\text{tier}^\star(\text{state}) = \begin{cases} \text{LLM}\ (\texttt{fail\_rounds\_exceeded}), & \text{if } f_{\text{fail}} \ge k \\ \text{LLM}\ (\texttt{stubborn\_mutant}), & \text{else if } r_{\text{mut}} \ge m \\ \text{LLM}\ (\texttt{cross\_file\_complexity}), & \text{else if } \sigma \ge T \\ \text{SLM}\ (\texttt{default\_slm}), & \text{otherwise} \end{cases}$$

Default thresholds are $(k, m, T) = (2, 1, 5)$. Strict precedence $k > m > T$ mirrors diagnostic severity: consecutive failures ($k$) block execution completely; stubborn mutants ($m$) provide direct dynamic evidence after tests compile; and structural complexity ($T$) proactively escalates tightly coupled cross-file symbols at Round~0.

### 3.4.2. Routing Truth Table and Two-Layer Budget Guard

Table~3.2 enumerates all eight Boolean combinations of $(f_{\text{fail}} \ge k,\, r_{\text{mut}} \ge m,\, \sigma \ge T)$ under both healthy budget ($c < C_{\max}$) and exhausted budget ($c \ge C_{\max}$).

**Table 3.2:** Decision truth table for `CascadedPolicy` and Budget Guard.

| $f_{\text{fail}} \ge k$ | $r_{\text{mut}} \ge m$ | $\sigma \ge T$ | Under Budget ($c < C_{\max}$) | At Hard Cap ($c \ge C_{\max}$) |
| :-: | :-: | :-: | :--- | :--- |
| 0 | 0 | 0 | `Tier.SLM` (`default_slm`, `escalated=False`) | `Tier.SLM` (`default_slm`, `escalated=False`) |
| 0 | 0 | 1 | `Tier.LLM` (`cross_file_complexity`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 0 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 1 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |

Notice the first row: whenever `Tier.SLM` (`default_slm`) is chosen organically, the Budget Guard preserves `default_slm` rather than overwriting it with `budget_cap_downgrade`, keeping escalation telemetry unbiased across RQ2 and RQ3. The identical `RoutingPolicy` protocol hosts `SlmOnlyPolicy` (*Pure-SLM*) and `LlmOnlyPolicy` (*Pure-LLM*, likewise protected by the Budget Guard).

---

## 3.5. Extensions P4.8–P4.9 and Architectural Synergy

Two modular extensions attach cleanly behind PyMutRoute's existing protocols without altering the core loop:

- **Extension P4.8 (`PredictiveRouterPolicy`):** Extracts 14 static C1 AST features (`loc`, `cross_file_complexity`, branch, loop, exception, and decorator counts, plus async flags) into a lightweight JSON-serialized XGBoost ensemble to bypass predictable Round-0 SLM failures directly to Tier~2 whenever $P(\text{needs\_llm}) \ge \tau$.
- **Extension P4.9 (`TestSmellDetector` & `TestSmellRefactorer` with `RegressionGate`):** Detects seven Python AST test smells (*Assertion Roulette*, *Eager Test*, *Magic Number*, *Duplicate Assert*, *Conditional Test Logic*, *Sensitive Equality*, and *Mystery Guest*) and refactors smell-dense suites using the \$0 local 7B SLM, automatically rolling back any candidate that regresses passing test count, line or branch coverage, or mutation score.

Ultimately, **C1, C2, and C3 form a mutually reinforcing loop**: (1) **C1 enables C3 and C2**, delivering the compact cross-file context a 7B SLM needs to resolve Tier~1 symbols and classify mutants cleanly alongside structural complexity $\sigma$; (2) **C2 protects C3**, stopping equivalent mutants from triggering unnecessary $m$-round escalations to frontier LLMs; and (3) **C3 governs global API economics**, concentrating frontier tokens on hard failures, stubborn actionable mutants, and deeply coupled multi-file targets.

---

## 3.6. PyMutRoute v2.0 Architectural Upgrades

To eliminate the sequential wall-clock latency bottleneck (63.22 min/repo) and Stage~2 exception-message false positives identified in v1.0 while preserving full C1–C2–C3 synergy, **PyMutRoute~v2.0 (`v0.2.0`)** introduces four modular upgrades:

1. **Bounded Symbol-Level Parallelism and Shared Caching:** `pipeline.py` schedules independent target symbols across a bounded `ThreadPoolExecutor` ($W=6$) governed by per-tier semaphores aligned with `OLLAMA_NUM_PARALLEL=6`, HTTP keep-alive connection pooling, symbol-local Phase~A coverage scoping, deduplicated test targets, and thread-safe memoization of file SHA-256 digests and C2 verdicts (`CachedEquivalenceFilter`).
2. **Isolated Mutation Sessions, Batch Killing, and Adaptive Early Stopping:** `MutationSession` runs `mutmut` inside a temporary workspace copy (`PYTHONHASHSEED=0`, process-group `SIGKILL`), caches mutant diffs, and verifies kills directly via `MUTANT_UNDER_TEST` to avoid stale `mutmut 3.8.1` caches. `group_mutants_for_batch()` groups related surviving mutants ($B=3$) to amortize LLM calls and `pytest` reruns, while Phase~A and Phase~B early stopping halts stagnant loops and discards duplicate or coverage-regressing candidates *before* invoking `mutmut`.
3. **C2 v2 Filter Hardening:** Stage~1 tightens AST purity checks, adds lightweight bytecode TCE (Rule~6), and enforces four deterministic **Hard Non-Equivalent Veto Guards** (`check_non_equivalent_veto`: `raise` exception messages, default parameter literals, dictionary/key string literals, and `None`-constant swaps) marked immediately *killable* before Stage~2. Stage~2 adopts a *counterexample-first* JSON prompt, raises `confidence_threshold` from 0.70 to **0.85**, rejects non-finite scores (`NaN` and `Infinity`), and supports multi-pass self-consistency.
4. **Leak-Free Nested-LOFO Tri-Zone Predictive Router:** `PredictiveRouterPolicy` loads strictly nested inner Leave-One-Family-Out (LOFO) Platt-calibrated XGBoost models (`results/models/predictive_router_lofo_*.json`) trained on 14 dedented static C1 AST features with zero disk I/O inside `decide()`. Calibrated thresholds $(\tau_{\text{low}}, \tau_{\text{high}}) = (0.85, 0.92)$ partition symbols into *Zone~1* (fast SLM draft), *Zone~2* (conservative cascade), and *Zone~3* (direct Tier~2 bypass).
