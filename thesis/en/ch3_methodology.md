# Chapter 3: Proposed Methodology

This chapter formalizes the technical design and core algorithms behind **PyMutRoute**: (1) token-budgeted cross-file AST and call-graph context slicing (**C1**), (2) a Python-specific, type-preserving two-stage equivalent mutant filter with four Hard Non-Equivalent Veto Guards and a *counterexample-first* local SLM classifier (**C2**), and (3) an execution-guided cascaded SLM$\rightarrow$LLM router with a strict USD Budget Guard and optional *Tri-Zone XGBoost* pre-router (**C3**). The final two sections detail the scalable parallel execution engine and analyze the bidirectional coupling that unites C1, C2, and C3.

---

## 3.1. Overview of the Two-Phase Workflow

For every target symbol $s$ (function or method) in package $P$ of a multi-file Python repository $R$, `TestGenAgent` orchestrates a deterministic two-phase loop:

- **Context Extraction (C1):** `CallGraphSlicer` indexes the repository via `RepoSymbolIndex`, resolves imports and 1–2 hop callees around $s$, packs `CodeContext` within `max_context_tokens` (default 4,096 tokens), and computes `cross_file_complexity` ($\sigma$) prior to budget truncation.
- **Phase A — Generation, Repair, and Coverage Saturation:** Iterates up to `max_rounds` (default 6). At each round, C3 selects `Tier.SLM` or `Tier.LLM` from the immutable `TaskState` snapshot. Extracted Python test code is validated via `ast.parse` and executed inside `PytestSandboxRunner` (scoped to symbol-level coverage). Failures (`SYNTAX`, `IMPORT`, `ASSERTION`, `RUNTIME`, `TIMEOUT`) increment `consecutive_failures` and feed diagnostic messages into repair prompts. Passing candidates update `best_test_code` ranked by `(symbol_line_cov, pkg_line_cov, pkg_branch_cov)`, reset `consecutive_failures = 0`, and trigger adaptive early stopping once target coverage `target_coverage_pct` (90%) is reached or two consecutive passing rounds gain under `1.0 pp`.
- **Phase B — Mutation Testing, C2 Filtering, and Batch Mutant Killing:** Once Phase~A yields a passing suite, `MutmutEngine` (inside an isolated `MutationSession`) runs `mutmut` with `covered_only = True` to generate mutants on covered lines. Surviving mutants within $s$'s line span pass through `CachedEquivalenceFilter` wrapping `TwoStageEquivalenceFilter` (**C2**). Actionable survivors are grouped into batches (`B=3`) for mutant-killing iterations (up to $\max(2, m+1)$ turns per target). A candidate suite $t'$ replaces $t^\star$ if and only if it (i) passes all `pytest` tests, (ii) kills at least one target mutant while strictly reducing surviving mutants, and (iii) causes zero coverage regression.

```mermaid
flowchart LR
    C1 --> PhaseA --> PhaseB
```

---

## 3.2. Contribution C1: AST and Call-Graph Context Slicing

### 3.2.1. Design Motivation

Passing only a target function body leaves LLMs blind to cross-file helper signatures and class definitions, causing `ImportError` cascades and incorrect mocking `[cite: wang2026multifiletest]`. Conversely, dumping full files or entire repositories inflates API costs and dilutes a 7B SLM's effective attention window. Following `ADR-0003`, C1 operates purely via Python's standard `ast` module (zero external dependencies, millisecond latency) through `RepoSymbolIndex` and `CallGraphSlicer` (with `WholeFileSlicer` retained for the *w/o C1* ablation).

### 3.2.2. Resolving Relative Imports and Re-Export Chains

`RepoSymbolIndex` traverses flat and `src/` repository layouts (excluding `.venv`, `__pycache__`, `.git`, `build`, `dist`), mapping each `.py` file to its dotted `module_name` and `is_package = (file_path.name == "__init__.py")`. Cross-file resolution combines three mechanisms:

1. **Relative Import Resolution:** For `ast.ImportFrom` nodes with level $\ell > 0$, `pkg_parts` equals `module_name.split(".")` for packages (or drops the final element for modules), walks back $\ell - 1$ levels (`base_parts = pkg_parts[:len(pkg_parts) - (level - 1)]`), and appends `node.module` if present.
2. **Cycle-Guarded `__init__.py` Re-Exports:** `resolve_symbol(module_name, attr_name, _seen)` checks (i) direct definitions in `mod.symbols[attr_name]`, (ii) recursive import bindings via `mod.bindings[attr_name]`, and (iii) star imports in `mod.star_imports`. The `_seen` set prevents infinite recursion under circular imports.
3. **Call-Site Resolution and BFS Expansion (`max_hops`):** Extracts references from `ast.Call`, decorators, and base classes across common Python idioms (`func()`, `self.method()`/`cls.method()`, `ClassName.method()`, annotated or locally instantiated variables `x: Foo; x.bar()`, module aliases `import pkg.ops as ops`, and qualified calls `pkg.ops.add()`), expanding breadth-first up to `max_hops = 2`.

### 3.2.3. Token-Budgeted Packing and Cross-File Complexity

Token estimation is deterministic and tokenizer-independent:
$$\widehat{\text{tok}}(x) = \begin{cases} 0, & \text{if } x = \varepsilon \\ \max\left(1, \lfloor |x| / 4 \rfloor\right), & \text{otherwise} \end{cases}$$

The `max_tokens` budget (default 4,096) follows three strict priority tiers:
1. **Target source (`target_source`):** Packed first; truncated at line boundaries with `# ... [truncated]` only if the target itself exceeds `max_tokens`.
2. **Referenced imports:** Always preserves `from __future__ import ...` and imports whose identifiers appear in the target AST.
3. **Callee sources (`callee_sources`) in BFS order (hop~1 before hop~2):** Included in full when $\le 12$ lines and budget allows; otherwise compressed to signature, type annotations, docstring, and `...` body stub; omitted safely if budget is exhausted.

Critically, **before any truncation**, C1 computes `cross_file_complexity` as the structural signal fed to C3 threshold $T$:

$$\text{cross\_file\_complexity}(s) = \left|\mathcal{C}_{\text{cross}}(s)\right| + \left|\mathcal{E}_{\text{ext}}(s)\right|$$

where $\mathcal{C}_{\text{cross}}(s)$ denotes unique callees within `max_hops` residing outside $s$'s defining file, and $\mathcal{E}_{\text{ext}}(s)$ denotes external or side-effecting stdlib dependencies requiring mocking (`os`, `subprocess`, `socket`, `http`, `urllib`, `sqlite3`, `datetime`, `random`, `pathlib`, `io`, excluding pure typing/math utilities like `typing`, `collections.abc`, `math`, `__future__`). Dynamic dispatch (`getattr`, `eval`/`exec`, monkey-patching) falls outside static AST guarantees and is safely handled by execution feedback and C3 escalation.

---

## 3.3. Contribution C2: Two-Stage Equivalent Mutant Filter

### 3.3.1. Decoupling Coverage-Masked Mutation from Equivalent Filtering

Following `ADR-0004`, PyMutRoute cleanly separates infrastructure pruning from semantic equivalent-mutant detection:
- **Infrastructure (`MutmutEngine`):** Enables `mutate_only_covered_lines = true` in `mutmut 3.8.1` to restrict mutation generation to lines already exercised by passing tests (cutting execution load by 32%–46%). However, genuine equivalent mutants still survive on covered lines.
- **Contribution C2 (`TwoStageEquivalenceFilter`):** Classifies surviving mutants on covered lines under a **precision-first** contract to minimize false positives (FPs) that would discard killable mutants.

### 3.3.2. Stage 1: Six AST/Bytecode TCE Rules and Four Hard Non-Equivalent Veto Guards

Unlike compiled C/C++ where Trivial Compiler Equivalence (TCE) `[cite: papadakis2015tce]` compares optimized object binaries, CPython performs minimal static optimization when emitting bytecode. Stage~1 (`AstEquivalenceFilter`) executes at \$0 cost (<1 ms/mutant, `confidence = 1.0`) by uniting **five type-preserving Python AST rules**, **Rule~6 Bytecode TCE**, and **four deterministic Hard Non-Equivalent Veto Guards** (`check_non_equivalent_veto`) that short-circuit definitely killable mutants before Stage~2 (Table~3.1).

**Table 3.1:** Stage~1 AST/bytecode TCE rules and Hard Veto Guards (C2).

| No. | Rule / Veto Guard | Normalization, Pruning, or Veto Mechanism | Conservative Guard |
| :-: | :--- | :--- | :--- |
| 1 | `docstring_or_comment_only` | Strips the leading `ast.Expr(ast.Constant(str))` in `Module`, `ClassDef`, `FunctionDef`, and `AsyncFunctionDef` before comparing normalized ASTs (catching comments/whitespace too). | Disabled if `__doc__` is referenced in scope. |
| 2 | `type_annotation_only` | Strips `arg.annotation`, `returns`, and `AnnAssign.annotation` (preserving defaults and assigned expressions) before AST equality comparison. | Disabled if `get_type_hints` or `__annotations__` appears. |
| 3 | `dead_code_branch` | Prunes bodies of `if False:`, `if [typing.]TYPE_CHECKING:`, `else` branches of `if True:`, and statements following unconditional `return`/`raise`. | Mutations on the branch condition itself (`if False:` → `if True:`) or `return` statement are never pruned. |
| 4 | `logging_or_debug_string` | Normalizes static string segments (preserving `{expr}` expressions and non-string args) inside `logger.debug(...)` or `logging.debug(...)`. | Default restricted strictly to `debug` level; excludes `info`, `warning`, and `error`. |
| 5 | `algebraic_identity` | Matches value- **and** runtime-type-preserving identities: `x + 0` $\leftrightarrow$ `x - 0` (`int` `0`), `a == b` $\leftrightarrow$ `b == a`, `a != b` $\leftrightarrow$ `b != a` (pure expressions), `range(0, n)` $\leftrightarrow$ `range(n)`, and `not (not e)` $\leftrightarrow$ `e` (proven `bool`). | Strictly excludes type-changing rewrites (`x * 1` $\leftrightarrow$ `x / 1`, `x // 1`, untyped `not (not x)`). |
| 6 | `bytecode_tce` | Compiles original and mutated statements via `compile()` and compares normalized CPython bytecode instructions and constants (ignoring line numbers). | Fires only on exact bytecode equivalence; compile errors abstain. |
| V1–V4 | `check_non_equivalent_veto` | Deterministic **killable** veto guards: (V1) observable `raise` exception messages (`pytest.raises(..., match=...)`); (V2) default parameter literals; (V3) dictionary keys and string literals; (V4) swaps with `None`. | Eliminates Stage-2 SLM false positives while vetoing zero true equivalent mutants. |

**Why Rule~5 Must Preserve Python Runtime Types:**
- **Excluding `x * 1` $\leftrightarrow$ `x / 1`:** In Python~3, `/` always returns `float` even for integer operands (`3 * 1 == 3` as `int` vs. `3 / 1 == 3.0` as `float`), breaking `isinstance(..., int)`, `repr()`, formatting, and arbitrary-precision integer accuracy (IEEE-754 float has 53 bits of significand).
- **Excluding `x * 1` $\leftrightarrow$ `x // 1`:** Floor division truncates non-integer floats (`3.5 // 1 == 3.0 != 3.5`).
- **Excluding untyped `not (not x)` $\leftrightarrow$ `x`:** For `x = 5`, `not (not 5)` evaluates to `True`, so simplification requires proven boolean operands.

### 3.3.3. Stage 2: Conservative *Counterexample-First* Local SLM Classifier

`TwoStageEquivalenceFilter` short-circuits immediately at \$0 whenever Stage~1 flags equivalence or triggers any veto guard V1–V4. Remaining surviving mutants proceed to Stage~2 (`SlmEquivalenceFilter`):
- **Prompt Payload:** Supplies target file path, line span, original and mutated lines, mutation operator, unified diff, and C1 context up to 2,000 characters.
- ***Counterexample-First* Reasoning:** Queries the local 7B SLM at `temperature = 0.0`, instructing it to **search for a distinguishing counterexample** before issuing a verdict, returning strict JSON: `{"equivalent": bool, "confidence": float, "counterexample_found": bool, "reason": str}`.
- **Precision-First Gate and Caching:** Marks a mutant equivalent if and only if JSON parses cleanly, `equivalent is True`, `counterexample_found is False`, and `confidence` is finite and `>= 0.85` (with optional multi-pass self-consistency). Malformed JSON, `NaN`/`Infinity`, or client timeouts default conservatively to `False` (killable). Verdicts are memoized thread-safely by SHA-256 hash via `CachedEquivalenceFilter`.

---

## 3.4. Contribution C3: Cascaded Routing, Budget Guard, and Tri-Zone XGBoost

### 3.4.1. Deterministic Routing Policy and $(k, m, T)$ Thresholds

Unlike NLP routers relying on noisy self-verification (*AutoMix* `[cite: aggarwal2024automix]`) or learned trajectory value models (*SWE-Router* `[cite: son2026swerouter]`), PyMutRoute exploits deterministic execution signals from `pytest` and `mutmut`. Under `ADR-0005`, `CascadedPolicy` is a pure function mapping immutable `TaskState` $= (f_{\text{fail}}, r_{\text{mut}}, \sigma, c)$ to `RoutingDecision(tier, escalated, reason, trigger)`:

$$\text{tier}^\star(\text{state}) = \begin{cases} \text{LLM}\ (\texttt{fail\_rounds\_exceeded}), & \text{if } f_{\text{fail}} \ge k \\ \text{LLM}\ (\texttt{stubborn\_mutant}), & \text{else if } r_{\text{mut}} \ge m \\ \text{LLM}\ (\texttt{cross\_file\_complexity}), & \text{else if } \sigma \ge T \\ \text{SLM}\ (\texttt{default\_slm}), & \text{otherwise} \end{cases}$$

with defaults $(k, m, T) = (2, 1, 5)$. Priority ordering $k > m > T$ ensures blocking execution failures escalate first, followed by dynamic stubborn-mutant evidence after passing suites, and static cross-file coupling last.

### 3.4.2. Routing Truth Table and Two-Layer Budget Guard

Table~3.2 enumerates all eight combinations of $(f_{\text{fail}} \ge k,\ r_{\text{mut}} \ge m,\ \sigma \ge T)$ under remaining budget ($c < C_{\max}$) and exhausted budget ($c \ge C_{\max}$).

**Table 3.2:** Decision truth table for `CascadedPolicy` and Budget Guard.

| $f_{\text{fail}} \ge k$ | $r_{\text{mut}} \ge m$ | $\sigma \ge T$ | Under Budget ($c < C_{\max}$) | At Budget Cap ($c \ge C_{\max}$) |
| :-: | :-: | :-: | :--- | :--- |
| 0 | 0 | 0 | `Tier.SLM` (`default_slm`, `escalated=False`) | `Tier.SLM` (`default_slm`, `escalated=False`) |
| 0 | 0 | 1 | `Tier.LLM` (`cross_file_complexity`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 0 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 0 | 1 | 1 | `Tier.LLM` (`stubborn_mutant`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 0 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 0 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |
| 1 | 1 | 1 | `Tier.LLM` (`fail_rounds_exceeded`, `escalated=True`) | `Tier.SLM` (`budget_cap_downgrade`, `escalated=False`) |

Notice row~1 preserves `default_slm` when no escalation was requested so escalation accounting remains exact. Strategy implementations `SlmOnlyPolicy` (`forced_slm`) and `LlmOnlyPolicy` (`forced_llm`, still guarded by $C_{\max}$) support controlled baselines.

### 3.4.3. Optional *Tri-Zone XGBoost* Predictive Pre-Router

For deployments prioritizing minimal Round-0 SLM wait time alongside near-LLM mutation score, PyMutRoute offers the optional **`PredictiveRouterPolicy`**. It loads a JSON-serialized XGBoost ensemble (`JsonTreeEnsemble`) trained via strictly nested **7-fold Leave-One-Family-Out (LOFO)** cross-validation on 14 static C1 AST features (`loc`, `cross_file_complexity`, branch/loop/exception/decorator counts, and async flags; zero disk I/O inside `decide()`). Two Platt-calibrated thresholds $(\tau_{\text{low}}, \tau_{\text{high}}) = (0.85, 0.92)$ partition symbols into three zones:
- **Zone~1 ($p < \tau_{\text{low}}$):** Fast local SLM drafting first.
- **Zone~2 ($\tau_{\text{low}} \le p < \tau_{\text{high}}$):** Standard conservative C3 cascade.
- **Zone~3 ($p \ge \tau_{\text{high}}$):** Direct Tier~2 LLM bypass of Round~0.

---

## 3.5. Scalable Parallel Execution Engine

To eliminate sequential bottlenecks in mutation-guided test generation without altering core C1–C2–C3 semantics, PyMutRoute combines four execution-engine optimizations:

1. **Bounded Symbol-Level Parallelism (`W=6`) and Shared Caching:** `pipeline.py` runs independent symbols concurrently via `ThreadPoolExecutor` (`W=6`), guarded by per-tier semaphores matching `OLLAMA_NUM_PARALLEL=6`, HTTP keep-alive pooling, symbol deduplication, symbol-local Phase~A coverage scoping, and thread-safe SHA-256 memoization of C2 verdicts (`CachedEquivalenceFilter`).
2. **Persistent Isolated Mutation Workspaces (`MutationSession`):** Isolates `mutmut` inside a dedicated workspace copy with `PYTHONHASHSEED=0`, process-group `SIGKILL` cleanup, cached mutant diffs, and direct `MUTANT_UNDER_TEST` verification bypassing stale `mutmut 3.8.1` caches.
3. **Batch Mutant Killing (`B=3`):** `group_mutants_for_batch()` clusters surviving mutants by proximity/operator into batches of size `B=3`, amortizing prompt tokens and `mutmut` re-execution while preserving partial-kill carryover.
4. **Adaptive Early Stopping:** Phase~A stops once target coverage (90%) is reached or after `p_cov = 2` consecutive passing rounds with `< 1.0 pp` gain; Phase~B stops once target mutation score (90%) is reached or after consecutive zero-kill LLM batches, skipping duplicate or regressing suites *before* invoking `mutmut`.

---

## 3.6. Architectural Synergy Across C1, C2, and C3

Rather than composing three isolated heuristics, PyMutRoute forms a tightly coupled loop:

1. **C1 Enables Both C3 and C2:** Without token-budgeted cross-file slicing, a 7B SLM suffers immediate import and signature failures, inflating `consecutive_failures` past $k$ (defeating C3) while degrading Stage-2 equivalence classification. C1 also feeds $\sigma$ to C3's threshold $T$ and all 14 AST features to the optional Tri-Zone router.
2. **C2 Protects C3's Cost Savings:** Without C2 filtering equivalent mutants, unkillable survivors persistently hit $r_{\text{mut}} \ge m$, triggering false escalations to the expensive frontier LLM and collapsing cascaded savings.
3. **C3 and the Parallel Engine Close the Quality–Cost–Speed Loop:** With C1 empowering local SLM drafts and C2 suppressing false escalations, C3 concentrates API spend on genuinely hard code paths, while `W=6` parallelism, `B=3` batching, and early stopping compress wall-clock latency to keep PyMutRoute on the **Pareto frontier**.

Chapter~4 documents the implementation, packaging, and automated offline verification of this system, while Chapter~5 presents the unified empirical evaluation.
