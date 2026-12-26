# Chapter 1: Introduction and Theoretical Foundations

## 1.1. Research Motivation and Problem Context

Within modern Software Engineering (SE) workflows, **unit testing** serves as the earliest and most cost-effective defense against logic defects, verifying behavioral correctness during refactoring and preventing regression bugs inside Continuous Integration and Continuous Deployment (CI/CD) pipelines. Nevertheless, authoring and maintaining unit test suites with high structural coverage and strong test oracles demands substantial manual engineering effort. Under tight delivery schedules, production codebases frequently leave boundary conditions, exception paths, and cross-module interactions under-tested.

Rapid advances in *AI for Software Engineering (AI4SE)* have reshaped **automated unit test generation**. Early **Search-Based Software Testing (SBST)** tools such as Pynguin `[cite: lukasczyk2022pynguin]` automated Python test synthesis through evolutionary search, yet often struggled with large input spaces, coverage plateaus, and poorly readable tests lacking domain semantics `[cite: lemieux2023codamosa]`. Between 2023 and 2026, **Large Language Models (LLMs)** demonstrated strong code comprehension and generated substantially more natural, maintainable suites than classical SBST approaches `[cite: schafer2024testpilot, pizzorno2025coverup]`.

Despite this momentum, generating reliable unit tests for real-world **multi-file Python repositories** remains constrained by three tightly intertwined bottlenecks:

1. **Cross-File Context vs. Executability and Token Inflation:** Prior generators primarily targeted standalone functions or isolated classes. In multi-file Python packages, dynamic typing, relative imports (`from . import ...`), symbol re-exports through `__init__.py`, and stateful external dependencies complicate static dependency extraction. Empirical evaluations on MultiFileTest `[cite: wang2026multifiletest]` confirm that even frontier LLMs repeatedly suffer basic import and cascade runtime failures when cross-file context is incomplete. Conversely, stuffing an entire repository into a prompt inflates token expenditure and dilutes attention within smaller context windows.
2. **The "Coverage Illusion" and Equivalent Mutants:** Most LLM-based test generators optimize **line coverage** or **branch coverage** `[cite: pizzorno2025coverup, ryan2024symprompt]`. Structural coverage alone, however, is a weak proxy for fault-detection capability: a 100%-covered suite can still yield a mere 4% **Mutation Score (MS)** when assertions are shallow `[cite: wang2026mutgen]`, and coverage frequently saturates near its ceiling on Python classes where only mutation score and executability separate suite quality `[cite: alahmad2026classevalpython]`. Embedding **Mutation Testing (MT)** into the generation loop strengthens assertions, but introduces **Equivalent Mutants (EMs)**—syntactic variants semantically identical to the original program that no valid test can kill. Left unfiltered, equivalent mutants consume repair iterations in vain.
3. **Prohibitive Frontier API Cost and Latency:** Iterative generate–execute–repair and mutant-killing loops issue many sequential Application Programming Interface (API) calls per target symbol `[cite: straubinger2025mutation, wang2026mutgen]`. Routing every utility function and repair attempt directly to commercial frontier LLM APIs renders continuous CI/CD adoption economically impractical for mid-sized engineering teams and privacy-sensitive repositories.

To overcome these three bottlenecks simultaneously, this thesis introduces **PyMutRoute**, an open-source, cost-aware multi-file Python unit test generation framework. PyMutRoute unites token-budgeted static cross-file Abstract Syntax Tree (AST) and call-graph context slicing, Python-specific two-stage equivalent mutant filtering, deterministic execution-guided **cascaded routing** from a free local **Small Language Model (SLM)** to a frontier LLM, and a scalable parallel execution engine.

---

## 1.2. Theoretical Foundations

### 1.2.1. Unit Testing and Structural Coverage

**Unit testing** is fine-grained white-box verification that validates an isolated program unit (function, method, or class) independently of external state via *mocking* or *stubbing*. A well-structured unit test follows the *Arrange–Act–Assert* pattern: preparing inputs and preconditions (*Arrange*), invoking the target symbol (*Act*), and verifying return values, exceptions, or side effects against expected outcomes via assertions (*Assert*, the *test oracle*).

Two structural adequacy metrics quantify how thoroughly a test suite $T$ exercises a program $P$:

- **Line Coverage:** The fraction of executable source statements traversed at least once by passing tests.
- **Branch Coverage:** The fraction of conditional control-flow outcomes (both True and False edges across `if`, `while`, `for`, and conditional expressions) traversed by passing tests.

Although Python tools such as `pytest` paired with `pytest-cov` and `coverage.py` measure line and branch coverage cheaply, structural coverage captures *execution traversal* rather than *oracle strength*. Under a regression-testing model (where the system under test is assumed correct), combining structural coverage with mutation testing supplies a much stronger adequacy signal; when the code under test already harbors latent faults, proxy metrics must still be complemented by direct real-bug detection studies `[cite: zhao2026correlation]`.

### 1.2.2. Mutation Testing and the Equivalent Mutant Problem

**Mutation Testing (MT)** evaluates oracle rigor by injecting small syntactic faults (*mutation operators*, such as replacing `>` with `>=`, `+` with `-`, or modifying literals) into an original program $P$ to produce a set of variants called **mutants** $M$. MT rests on two classical foundations: the *Competent Programmer Hypothesis* (real faults typically differ from correct programs by minor syntactic errors) and the *Coupling Effect* (test suites strong enough to detect simple mutants also uncover complex multi-fault defects).

Running test suite $T$ against a mutant $m \in M$ yields one of two outcomes:

- If at least one test in $T$ fails on $m$ while passing on $P$, $m$ is a **killed mutant**.
- If every test in $T$ still passes on $m$, $m$ is a **surviving mutant**.

A surviving mutant implies either that $T$ lacks strong assertions or branch exercise, or that $m$ is an **Equivalent Mutant (EM)** satisfying $\forall x,\, m(x) \equiv P(x)$ across all valid inputs and therefore impossible to kill. Test suite strength is quantified by the **Mutation Score (MS)** over non-equivalent mutants:

$$\text{MS}(T, P) = \frac{|M_{\text{killed}}|}{|M_{\text{total}}| - |M_{\text{equiv}}|}$$

where $|M_{\text{total}}|$ is the total number of generated mutants, $|M_{\text{killed}}|$ is the count of killed mutants, and $|M_{\text{equiv}}|$ is the count of equivalent mutants. Throughout our empirical evaluation, we report both overall mutation score across all generated mutants ($\text{MS}_{\text{all}}$) and mutation score restricted to covered lines ($\text{MS}_{\text{cov}}$).

General automated **Equivalent Mutant Detection (EMD)** is undecidable because it reduces to semantic program equivalence. In compiled languages such as C and C++, *Trivial Compiler Equivalence (TCE)* `[cite: papadakis2015tce]` compiles both $P$ and $m$ with aggressive compiler optimizations and compares the resulting binaries to prune trivial equivalents with zero false positives. In dynamically typed, interpreted Python, however, CPython compiles AST nodes to bytecode without aggressive type-blind expression folding, preventing direct reuse of classical TCE and motivating Python-specific static AST rules paired with conservative semantic classification.

It is equally important to separate **infrastructure search-space reduction** from **semantic equivalent mutant filtering**: enabling `mutate_only_covered_lines = true` in `mutmut` skips mutating uncovered statements to save runtime, yet leaves semantic equivalents on executed lines untouched.

### 1.2.3. Static Analysis: ASTs and Call Graphs

Static program analysis inspects source structure without executing untrusted code by relying on two complementary representations:

- **Abstract Syntax Tree (AST):** A hierarchical representation capturing syntactic declarations—modules, classes, functions, `import` and `from ... import` bindings, type annotations, control-flow branches, and expressions—independent of formatting. Python exposes lossless AST manipulation directly through its standard-library `ast` module alongside multilingual parsers such as `tree-sitter`.
- **Call Graph (CG):** A directed graph $G = (V, E)$ whose vertices $V$ represent functions or methods across a repository and whose directed edges $(u, v) \in E$ record caller-to-callee invocations within or across module boundaries.

Combining AST inspection with CG traversal enables **cross-file context slicing**: extracting the minimal sufficient neighborhood around a target symbol $f$, including its source definition, resolved 1–2 hop callees, relevant classes and type hints, and resolved imports (covering relative imports and `__init__.py` re-exports). Bounding prompt size within a strict token budget preserves reasoning quality on compact models while discarding irrelevant repository noise.

### 1.2.4. LLMs, SLMs, and Execution-Guided Cascaded Routing

Modern code language models operate across two practical deployment tiers:

- **Small Language Models (SLMs):** Open-weight models of roughly 3B–14B parameters—such as `Qwen2.5-Coder-7B` `[cite: hui2024qwen25coder]`, `DeepSeek-Coder-6.7B` `[cite: guo2024deepseekcoder]`, and `StarCoder2-7B` `[cite: lozhkov2024starcoder2]`—that run locally on consumer 8–12 GB Video Random-Access Memory (VRAM) Graphics Processing Units (GPUs) via Ollama or vLLM at near-zero marginal API cost and full code privacy, albeit with narrower context budgets and weaker multi-step reasoning.
- **Frontier Large Language Models (LLMs):** Commercial cloud API models (such as GPT-4o, Claude Sonnet, and frontier DeepSeek models) offering superior multi-file reasoning at higher per-token expense and network latency.

To reconcile accuracy with operating cost, **cascaded routing** `[cite: chen2023frugalgpt, aggarwal2024automix]` defaults each task to a lightweight Tier~1 SLM and escalates to a Tier~2 frontier LLM only when warranted. Unlike open-ended Natural Language Processing (NLP) cascades that rely on noisy self-verification `[cite: aggarwal2024automix]` or expensive learned trajectory value models `[cite: son2026swerouter]`, automated unit test generation yields **deterministic execution signals** directly from a sandbox: `pytest` syntax, import, and runtime failures, `pytest-cov` line and branch gaps, and `mutmut` survivor counts. These deterministic observations provide a sound, training-free foundation for cascaded routing.

---

## 1.3. Literature Review and Positioning

To situate PyMutRoute rigorously within the current landscape, we conducted a systematic literature survey (updated December 2026) covering **37 representative studies** across four closely connected research threads: search-based and LLM-based test generation, mutation-guided generation and equivalent mutant detection, cost-aware model routing and code SLMs, and multi-file benchmarks paired with empirical test-quality studies.

### 1.3.1. Search-Based and LLM Unit Test Generation

Among non-LLM Python tools, **Pynguin** `[cite: lukasczyk2022pynguin]` serves as the canonical SBST baseline, applying DynaMOSA, MIO, and WholeSuite evolutionary search to maximize module-level branch coverage. Recognizing that evolutionary search stalls on complex types and preconditions, **CodaMosa** `[cite: lemieux2023codamosa]` augments Pynguin with Codex API queries whenever coverage plateaus, improving branch coverage across 27 Python projects (486 modules).

Subsequent work shifted toward pure LLM-driven synthesis guided by execution feedback. **TestPilot** `[cite: schafer2024testpilot]` evaluated 25 npm JavaScript packages (1,684 API functions), showing that iterative execution-error repair lifts GPT-3.5-turbo to 70.2% median statement coverage and 52.8% branch coverage (outperforming Nessie at 51.3%/25.6%, with StarCoder reaching 54.0%). In Java, **ChatUniTest** `[cite: chen2024chatunitest]` pairs adaptive focal context with a generate–validate–repair cycle; **HITS** `[cite: wang2024hits]` introduces *intra-method slicing* for high-complexity methods; **Panta** `[cite: gu2026panta]` combines static control-flow graphs with iterative coverage feedback to boost line and branch coverage by +26% and +23% on complex classes; and **CasModaTest** `[cite: ni2024casmodatest]` raises Defects4J test accuracy via a task-level cascaded *prefix $\rightarrow$ oracle* workflow (conceptually orthogonal to multi-tier SLM–LLM routing).

For Python specifically, **SymPrompt** `[cite: ryan2024symprompt]` parses intra-function path constraints and type hints with `tree-sitter`, multiplying valid tests by $5\times$ and relative coverage by +26% on CodeGen2 (and over $2\times$ on GPT-4). **CoverUp** `[cite: pizzorno2025coverup]` represents the state of the art in coverage-guided package-level Python test generation, feeding `pytest-cov` gap reports to GPT-4 to reach 80% median line+branch coverage on CodaMosa/Pynguin benchmarks (versus 47% for CodaMosa) and 89% overall coverage (versus 77% for MuTAP). A systematic literature review of 178 publications through July 2026 by **Chu et al.** `[cite: chu2026llmutgsurvey]` confirms that weak fault detection, benchmark validity, and industrial cost remain unresolved obstacles. None of these coverage-oriented tools integrate mutation testing for oracle strengthening or optimize multi-tier API expenditure.

### 1.3.2. Mutation-Guided Testing and Equivalent Mutants

To move beyond structural coverage, recent frameworks incorporate mutation testing directly into LLM generation loops. On Python, **MuTAP** `[cite: dakhel2024mutap]` supplies surviving mutants to LLM prompts without natural-language hints, detecting up to 28% more faulty programs (17% missed by Pynguin and zero/few-shot prompting) and attaining a 93.57% mutation score on synthetic faults, yet targets isolated functions without cross-file slicing or equivalent mutant filtering. **Straubinger et al.** `[cite: straubinger2025mutation]` frame Python mutant killing as iterative *Scientific Debugging* and audit LLM recognition of equivalent mutants, outperforming Pynguin while highlighting steep computational and LLM API costs. Complementarily, **RM-RF** `[cite: bruches2026rmrf]` trains a run-free reward model across Python, Java, and Go to predict compilation, coverage delta, and mutation kill rate (0.69 mean F1), offering fast surrogate scoring rather than deterministic sandbox verification or equivalent-mutant filtering.

Across Java, Kotlin, and Python, **MutGen** `[cite: wang2026mutgen]` iterates PITest feedback over 204 HumanEval-Java and LeetCode-Java methods (reaching 89.5% and 89.1% MS) and demonstrates that 100%-covered suites can still exhibit a 4% MS, though without automated equivalent filtering. **AdverTest** `[cite: chang2026advertest]` co-evolves dual adversarial Test and Mutant LLM agents on Java (`Defects4J`, `GrowingBugs`) and Python (`SWE-Rebench`), lifting fault detection by +8.56% over frontier LLMs and +50.20% over EvoSuite while noting up to $7.29\times$ higher token consumption for immediate mutation feedback `[cite: straubinger2025mutation]`. At industrial scale, **Meta ACH** `[cite: foster2025ach]` deploys targeted LLM mutation and equivalent-mutant detection across 10,795 Android Kotlin classes (9,095 mutants, 571 privacy tests, 73% engineer acceptance), showing that preprocessing raises equivalent-detector precision and recall from 0.79/0.47 to 0.95/0.96; however, ACH remains a proprietary Android Kotlin system without Python multi-file slicing or SLM–LLM cost routing.

Parallel research in **Equivalent Mutant Detection (EMD)** builds on **TCE** `[cite: papadakis2015tce]` for C and C++. **Tian et al.** `[cite: tian2024emd]` conducted the first systematic LLM EMD evaluation across 3,302 Java mutant pairs (+35.69% average F1 gain over classical EMD baselines); **Shu et al.** `[cite: shu2026multilingualemd]` generalized LLM EMD across 3,302 Java and 1,088 C pairs at machine-learning-comparable latency; and **Wang et al.** `[cite: wang2024llmmutationstudy]` audited 851 real Java bugs across seven open and closed LLMs to quantify equivalent-mutant prevalence. No prior open-source system unites a lightweight, Python-specific two-stage equivalent mutant filter with multi-file context slicing and cost-aware routing.

### 1.3.3. Cost-Aware Model Routing and Code SLMs

In general LLM serving, **FrugalGPT** `[cite: chen2023frugalgpt]` pioneered **LLM cascades** that match GPT-4 quality at up to 98% lower API cost (or +4% accuracy at equal spend). **AutoMix** `[cite: aggarwal2024automix]` pairs few-shot SLM self-verification with a Partially Observable Markov Decision Process (POMDP) router to reduce cost by over 50% across five reasoning benchmarks. **RouteLLM** `[cite: ong2024routellm]` trains preference-based binary routers exceeding $2\times$ cost reduction, while **RADA** `[cite: yang2026rada]` coordinates step-level *Accept, Repair, or Restart* SLM–LLM collaboration via a learned risk estimator on reasoning tasks—contrasting with PyMutRoute's deterministic `pytest` and `mutmut` execution signals.

Within Software Engineering, model routing has largely focused on repository-level *issue repair*. **SWE-Router** `[cite: son2026swerouter]` proves Bayes-optimality for temporal trajectory routing on SWE-bench by probing with a cheaper model before escalating via a learned trajectory value model. **Triage** `[cite: madeyski2026triage]` statically dispatches 300 SWE-bench Lite tasks across three LLM tiers using pre-execution code-health metrics, without dynamic execution-loop feedback.

Making practical tiering feasible is the rapid progress of open-weight **code SLMs**: **Qwen2.5-Coder** `[cite: hui2024qwen25coder]` (0.5B–32B parameters, trained on over 5.5 trillion code tokens) leads over ten coding benchmarks—making `Qwen2.5-Coder-7B-Instruct` an effective Tier~1 engine for PyMutRoute—alongside **DeepSeek-Coder** `[cite: guo2024deepseekcoder]` (1.3B–33B) and **StarCoder2** `[cite: lozhkov2024starcoder2]` (3B–15B on The Stack v2). Additionally, **Shin et al.** `[cite: shin2024domainadaptation]` demonstrated that compact models (CodeT5) generate effective Java tests after project-level fine-tuning, whereas PyMutRoute achieves training-free deployment through cross-file slicing and execution-guided escalation.

### 1.3.4. Multi-File Benchmarks and Test Quality Studies

Credible Python test evaluation requires realistic benchmarks and multi-dimensional adequacy metrics. At function granularity, **TESTEVAL** `[cite: wang2025testeval]` benchmarked 16 LLMs over 210 LeetCode Python programs and showed that targeted branch and path coverage remains difficult. At repository granularity, **MultiFileTest** (`ProjectTest`) `[cite: wang2026multifiletest]` supplies 20 multi-file repositories per language across Python, Java, and JavaScript (60 total) and demonstrates that frontier LLMs still emit frequent cross-file executability and cascade failures.

For real-fault validation beyond proxy metrics, Python studies rely on **BugsInPy** `[cite: widyasari2020bugsinpy]` (493 reproducible bugs across 17 Python repositories with fixed and buggy commits) and **SWT-Bench** `[cite: mundler2024swtbench]`, which converts GitHub issues into fail-to-pass test synthesis tasks.

Three 2026 empirical studies further shape PyMutRoute's experimental design: (i) **Zhao et al.** `[cite: zhao2026correlation]` confirm that coverage and mutation scores correlate meaningfully with fault detection in regression settings, yet remain insufficient when production code already contains defects—motivating real-bug evaluation; (ii) **Al-Ahmad et al.** `[cite: alahmad2026classevalpython]` show that structural coverage saturates near ceiling on ClassEval Python classes while mutation score and executability discriminate quality; and (iii) **Ouédraogo et al.** `[cite: ouedraogo2026testsmells]` audit 20,505 LLM-generated suites against 14,469 EvoSuite and 779,585 human suites, exposing widespread *Assertion Roulette* and *Magic Number* smells driven by prompt length and model scale.

---

## 1.4. Qualitative Comparison and Research Gap

Table~1.1 compares PyMutRoute against ten representative 2023–2026 systems (surveyed through December 2026) across five core capabilities: Python multi-file scope, structural coverage optimization, mutation-guided oracle strengthening, equivalent mutant filtering, and cost-aware SLM–LLM routing.

**Table 1.1:** Comparison of PyMutRoute against related systems (2023–2026).

| System | Language & Scope | Coverage Guided | Mutation Guided | Equiv. Mutant Filter | Cost-Aware Routing |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **CodaMosa** `[cite: lemieux2023codamosa]` (ICSE 2023) | Python · Module / Package | ✅ (SBST + LLM) | ❌ | ❌ | ❌ |
| **MuTAP** `[cite: dakhel2024mutap]` (IST 2024) | Python · Single Function | Indirect | ✅ (Surviving mutants) | ❌ | ❌ |
| **HITS** `[cite: wang2024hits]` (ASE 2024) | Java · Complex Method (intra-slice) | ✅ | ❌ | ❌ | ❌ |
| **CoverUp** `[cite: pizzorno2025coverup]` (FSE 2025) | Python · Package / Multi-File | ✅ (`pytest-cov`) | ❌ | ❌ | ❌ (Frontier LLM API) |
| **Meta ACH** `[cite: foster2025ach]` (FSE 2025 Comp.) | Android Kotlin · Class (internal) | ❌ | ✅ (Targeted LLM) | ✅ (LLM agent) | ❌ (Proprietary) |
| **Straubinger et al.** `[cite: straubinger2025mutation]` (2025) | Python · Function / Module | ✅ | ✅ (Sci. Debugging) | Partial (audited) | ❌ (Up to 7.29× tokens) |
| **MutGen** `[cite: wang2026mutgen]` (IEEE TSE 2026) | Java · Single-Class Method | ✅ | ✅ (Iterative PITest) | ❌ | ❌ |
| **AdverTest** `[cite: chang2026advertest]` (2026 v3) | Java (`Defects4J`) & Python (`SWE-Rebench`) | ✅ | ✅ (Adversarial T–M) | ❌ | ❌ (Dual LLM agents) |
| **SWE-Router** `[cite: son2026swerouter]` (ICML 2026) | Python · Repo (*Issue repair*) | ❌ | ❌ | ❌ | ✅ (Trajectory model) |
| **Triage** `[cite: madeyski2026triage]` (2026) | Python · Repo (*Issue repair*) | ❌ | ❌ | ❌ | ✅ (Static 3-tier) |
| **PyMutRoute** | **Python · Multi-File (AST + CG)** | **✅** | **✅ (`mutmut` + Batch)** | **✅ (AST + Veto + SLM)** | **✅ (C3 + Tri-Zone)** |

### 1.4.1. Research Gap and Architectural Synergy

Table~1.1 exposes a clear **research gap**: no open-source framework unites cross-file Python context slicing, equivalent mutant filtering, and cost-aware execution-guided routing in a single architecture. PyMutRoute closes this gap through three tightly coupled scientific contributions:

1. **Contribution C1 — Token-Budgeted Cross-File AST & Call-Graph Slicing:** Unlike Java intra-method slicing in HITS `[cite: wang2024hits]` or coarse module context in CoverUp `[cite: pizzorno2025coverup]`, C1 resolves relative imports and multi-hop `__init__.py` re-exports, compacts 1–2 hop callees to fit a 7B SLM's effective context window, and computes structural `cross_file_complexity` before truncation.
2. **Contribution C2 — Precision-First Two-Stage Equivalent Mutant Filter:** Decoupled explicitly from `mutmut`'s `mutate_only_covered_lines` infrastructure masking, C2 adapts the spirit of C/C++ TCE `[cite: papadakis2015tce]` to Python via five zero-cost type-preserving static AST rules, Rule~6 bytecode TCE, and four Hard Non-Equivalent Veto Guards (Stage~1), followed by a conservative *counterexample-first* local SLM classifier (Stage~2, threshold `0.85`) engineered to minimize false positives.
3. **Contribution C3 — Training-Free Execution-Guided Cascaded Routing & Budget Guard:** Rather than relying on noisy self-verification `[cite: aggarwal2024automix]` or learned trajectory value models `[cite: son2026swerouter]`, C3 routes via deterministic `pytest` and `mutmut` signals ($k$ consecutive failures, $m$ stubborn mutant rounds, and cross-file complexity $T$), bounded by a hard United States Dollar (USD) spending cap and extensible with an optional Platt-calibrated *Tri-Zone XGBoost* pre-router.

Crucially, **bidirectional synergy** binds C1, C2, and C3 together: (i) **C1 enables C3 and C2**, providing the compact, import-resolved context a 7B SLM needs to solve Tier~1 tasks and classify mutants accurately alongside the coupling score $\sigma$ feeding threshold $T$; and (ii) **C2 protects C3**, stopping unkillable equivalent mutants from repeatedly tripping the $m$-round escalation threshold and eroding Tier~2 API savings.

---

## 1.5. Objectives, Scope, and Research Questions

### 1.5.1. Research Objectives

Guided by *Design Science Research* principles, this thesis pursues two complementary objectives:

- **Scientific Objective:** Design, implement, and empirically validate **PyMutRoute**, uniting C1, C2, C3, and a bounded parallel execution engine (`W=6`, batch mutant killing `B=3`, adaptive early stopping) to simultaneously maximize test adequacy (pass rate, structural coverage, mutation score, and real-bug detection) and economic efficiency (token spend, USD cost, and wall-clock latency) across multi-file Python repositories.
- **Software Engineering Objective:** Deliver PyMutRoute as an installable open-source product offering three practical interfaces—a YAML-configured Python Command-Line Interface (CLI) (`pymutroute`), a Composite GitHub Action for Pull Request (PR) automation, and a 4-tab Streamlit Web Dashboard—backed by a SHA-256 replication package.

### 1.5.2. Scope and Constraints

- **Target Language & Benchmarks:** Multi-file Python~3 repositories evaluated across all 20 Python repositories of `MultiFileTest`/`ProjectTest` `[cite: wang2026multifiletest]` (controlled across 7 independent families and a symmetric 19-repository subset excluding `doudizhu`) and 26 verified real-world faults from `BugsInPy` `[cite: widyasari2020bugsinpy]` under a regression-testing protocol.
- **Tooling & Model Tiers:** Test execution via `pytest`, line and branch coverage via `pytest-cov` and `coverage.py`, and mutation testing via `mutmut 3.8.1` inside isolated `--network=none` Docker containers. Tier~1 executes local open-weight `Qwen2.5-Coder-7B-Instruct` `[cite: hui2024qwen25coder]` on a Google Colab L4 GPU at \$0.00 marginal API cost, while Tier~2 accesses `deepseek-v4-pro` over an OpenAI-compatible HTTPS API.
- **Exclusions:** End-to-end UI, load, and security testing, as well as automated program repair (modifying production source code), fall outside scope. Optional *Tri-Zone XGBoost* pre-routing and AST test-smell auditing/refactoring complement the training-free C1–C2–C3 core.

### 1.5.3. Research Questions

This empirical investigation answers four formal Research Questions (RQs):

- **RQ1 (Effectiveness & Real-Bug Detection):** Compared against `Pynguin`, `CoverUp`, `Pure-SLM`, and `Pure-LLM`, how strongly does PyMutRoute improve pass rate, line and branch coverage, mutation score on MultiFileTest, and real-world regression fault detection on BugsInPy?
- **RQ2 (Cost Efficiency, Latency & Pareto Frontier):** How much Tier~2 API spend (60-run USD and USD/100 LOC) and wall-clock latency does cascaded SLM–LLM routing plus bounded parallelism save relative to `Pure-LLM` and `CoverUp`, what share of calls offload locally, and how does PyMutRoute sit on the Cost–Effectiveness Pareto frontier?
- **RQ3 (Unified Ablation, Tri-Zone Routing & C2 Audit):** What is the quantitative contribution of each core component (C1, C2-S1/Veto, C2-S2), each execution-engine optimization (parallelism, batching, early stopping, persistent sessions), and the optional *Tri-Zone XGBoost* pre-router on identical Colab L4 hardware? How accurate is C2 offline and on live blind human auditing?
- **RQ4 (Robustness, Failure Analysis & AST Test Smells):** Which Python constructs, environment quirks, or mutant classes still trigger failures or C2 false negatives, and how does AST test-smell density compare against baselines across all 300 generated suites?

### 1.5.4. Thesis Organization

The remainder of this thesis is organized into five chapters. **Chapter~2** specifies stakeholders, 10 functional and 7 non-functional requirements, five use cases, and five Unified Modeling Language (UML) architectural views. **Chapter~3** formalizes the core algorithms of C1, C2 (with Hard Veto Guards and *counterexample-first* SLM), C3 (with optional Tri-Zone XGBoost), and the scalable parallel execution engine. **Chapter~4** documents package implementation, product interfaces (CLI, GitHub Action, Dashboard), wheel distribution, and automated offline Quality Assurance (QA) across 38 source modules and 280 passing offline tests. **Chapter~5** reports unified empirical findings across 300 MultiFileTest runs, 26 BugsInPy bugs, 66 same-hardware Colab L4 ablation runs, three-tier C2 auditing (180 gold offline + 164 live blind mutants), and AST test-smell auditing across 300 suites. Finally, **Chapter~6** synthesizes key contributions, transparently examines remaining limitations, and outlines directions for future work.
