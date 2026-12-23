# Chapter 1: Introduction and Theoretical Foundations

## 1.1. Research Motivation and Problem Context

Within modern Software Engineering (SE) workflows, **unit testing** serves as the earliest and most cost-effective defense against logic defects, verifying behavioral correctness during refactoring and preventing regression bugs inside Continuous Integration and Continuous Deployment (CI/CD) pipelines. Nevertheless, authoring and maintaining unit test suites manually with high structural coverage and strict test oracles demands substantial engineering effort. Under schedule pressure, real-world codebases routinely leave boundary conditions, exception paths, and complex cross-module interactions under-tested.

Rapid advances in *AI for Software Engineering (AI4SE)* have driven a decisive shift in **automated unit test generation**. Early **Search-Based Software Testing (SBST)** tools such as Pynguin `[cite: lukasczyk2022pynguin]` automated Python test synthesis via evolutionary search, yet frequently struggled with large input spaces, coverage plateaus, and poorly readable test cases lacking domain semantics `[cite: lemieux2023codamosa]`. Between 2023 and 2026, **Large Language Models (LLMs)** demonstrated human-like code comprehension and produced substantially more natural, maintainable suites than traditional SBST approaches `[cite: schafer2024testpilot, pizzorno2025coverup]`.

Despite strong progress, applying LLMs to generate unit tests for real-world **multi-file Python repositories** remains constrained by three tightly intertwined challenges:

1. **Cross-File Context vs. Executability and Token Inflation:** Most prior test generators focused on standalone functions or single self-contained classes. In multi-file Python packages, dynamic typing, relative imports (`from . import ...`), symbol re-exports via `__init__.py`, and external stateful dependencies make accurate dependency extraction non-trivial. Empirical evidence on MultiFileTest `[cite: wang2026multifiletest]` demonstrates that even frontier LLMs repeatedly suffer basic runtime and cascade execution errors when cross-file context is incomplete. Conversely, dumping an entire repository into the prompt inflates token expenditure and dilutes attention within smaller context windows.
2. **The "Coverage Illusion" and Equivalent Mutants:** Existing LLM-based generators primarily optimize **line coverage** or **branch coverage** `[cite: pizzorno2025coverup, ryan2024symprompt]`. However, high structural coverage does not guarantee fault-detection power: a 100%-covered suite can still exhibit a mere 4% **Mutation Score (MS)** when assertions are weak `[cite: wang2026mutgen]`, and structural coverage often saturates near ceiling across Python classes where only mutation score and executability separate quality `[cite: alahmad2026classevalpython]`. Integrating **Mutation Testing (MT)** directly into the generation loop strengthens assertions, yet introduces **Equivalent Mutants (EMs)**—syntactic variants semantically identical to the original program that no valid test can kill. Left unfiltered, equivalent mutants exhaust repair iterations in vain.
3. **Prohibitive Frontier API Cost and Latency:** Iterative generate–execute–repair and mutant-killing loops consume many sequential LLM calls per target symbol `[cite: straubinger2025mutation, wang2026mutgen]`. Routing every simple utility function and repair round directly to commercial frontier LLM APIs makes continuous CI/CD adoption economically unviable for mid-sized teams and privacy-sensitive repositories.

Motivated by these three bottlenecks, this thesis presents **PyMutRoute** (`v0.1.0`), an open-source, cost-aware multi-file Python unit test generation system uniting static cross-file call-graph context slicing, Python-specific two-stage equivalent mutant filtering, and deterministic execution-guided **cascaded SLM–LLM routing** from a local **Small Language Model (SLM)** to a frontier LLM.

---

## 1.2. Theoretical Foundations

### 1.2.1. Unit Testing and Structural Coverage

**Unit testing** is fine-grained white-box testing that verifies the behavior of an isolated program unit (function, method, or class) independently of external dependencies via *mocking* or *stubbing*. A standard unit test follows the *Arrange–Act–Assert* structure: preparing inputs and state (*Arrange*), invoking the target symbol (*Act*), and checking outputs, exceptions, or side effects against expectations via assertions (*Assert*, the *test oracle*).

To quantify the degree to which a test suite $T$ exercises program $P$, two structural adequacy metrics are standard:

- **Line Coverage:** The percentage of executable statements traversed at least once by passing tests.
- **Branch Coverage:** The percentage of conditional control-flow outcomes (both True and False edges across `if`, `while`, `for`, and conditional expressions) traversed by passing tests.

While easily computed in Python via `pytest` paired with `pytest-cov` / `coverage.py`, coverage measures *execution traversal* rather than *oracle strength*. In regression testing (where the system under test is assumed correct), combining structural coverage with mutation testing gives a stronger quality signal; when the target implementation already contains latent faults, proxy metrics must still be supplemented by direct real-bug detection evaluations `[cite: zhao2026correlation]`.

### 1.2.2. Mutation Testing and the Equivalent Mutant Problem

**Mutation Testing (MT)** evaluates test suite rigor by systematically injecting small syntactic faults (*mutation operators*, such as flipping `>` to `>=`, `+` to `-`, or altering literals) into original program $P$ to yield a set of syntactic variants called **mutants** $M$. MT rests on two classical foundations: the *Competent Programmer Hypothesis* (real faults typically differ only slightly in syntax from correct programs) and the *Coupling Effect* (suites capable of detecting simple faults generalize to complex multi-fault bugs).

Executing suite $T$ against a mutant $m \in M$ yields one of two outcomes:
- If at least one test in $T$ fails on $m$ (while passing on $P$), $m$ is a **killed mutant**.
- If all tests in $T$ continue passing on $m$, $m$ is a **surviving mutant**.

A surviving mutant falls into two categories: (i) suite $T$ has weak assertions or unexercised branches, or (ii) $m$ is an **Equivalent Mutant (EM)**, satisfying $\forall x,\, m(x) \equiv P(x)$ across all valid inputs and therefore impossible to kill. Test suite strength is quantified by the **Mutation Score (MS)** over non-equivalent mutants:

$$\text{MS}(T, P) = \frac{|M_{\text{killed}}|}{|M_{\text{total}}| - |M_{\text{equiv}}|}$$

where $|M_{\text{total}}|$ is total generated mutants, $|M_{\text{killed}}|$ is killed mutants, and $|M_{\text{equiv}}|$ is equivalent mutants.

Automated Equivalent Mutant Detection (EMD) is **undecidable** in general because it reduces to semantic program equivalence. In compiled languages such as C/C++, *Trivial Compiler Equivalence (TCE)* `[cite: papadakis2015tce]` compiles both $P$ and $m$ with full compiler optimizations and compares object binaries to eliminate trivial equivalents with zero false positives. In interpreted, dynamically typed Python, however, CPython compiles AST to bytecode without aggressive expression optimization, preventing direct application of TCE and necessitating Python-specific static AST analysis paired with conservative semantic classification.

Furthermore, it is essential to separate **infrastructure search-space reduction** from **equivalent mutant filtering**: enabling `mutate_only_covered_lines = true` in `mutmut` skips mutating uncovered statements to save runtime, yet does not eliminate semantic equivalents residing on covered lines.

### 1.2.3. Static Program Analysis: Abstract Syntax Trees and Call Graphs

Static program analysis relies on two core representations to inspect program structure without execution:

- **Abstract Syntax Tree (AST):** A tree representation capturing syntactic declarations (modules, classes, functions, `import` / `from ... import` bindings, type annotations, control-flow branches, and expressions) independent of whitespace formatting. Python provides direct lossless AST access through its standard-library `ast` module alongside multilingual parsers such as `tree-sitter`.
- **Call Graph (CG):** A directed graph $G = (V, E)$ whose vertices $V$ represent functions/methods across a repository and directed edges $(u, v) \in E$ denote caller-to-callee invocations within or across module boundaries.

Using AST and CG structures together enables **cross-file context slicing**: extracting the minimal sufficient neighborhood around a target symbol $f$—including $f$'s definition, resolved 1–2 hop callees, relevant types/classes, and resolved import statements (including relative imports and `__init__.py` re-exports). Keeping prompts tightly bounded within a strict token budget preserves reasoning fidelity on compact models while eliminating whole-repository noise.

### 1.2.4. LLMs, SLMs, and Execution-Guided Cascaded Routing

Modern code language models divide broadly into two operational tiers:
- **Small Language Models (SLMs):** Open-weight models of roughly 3B–14B parameters (e.g., `Qwen2.5-Coder-7B` `[cite: hui2024qwen25coder]`, `DeepSeek-Coder-6.7B` `[cite: guo2024deepseekcoder]`, `StarCoder2-7B` `[cite: lozhkov2024starcoder2]`) deployable locally on consumer 8–12 GB VRAM GPUs (4-bit/8-bit quantization via Ollama or vLLM) at near-zero marginal API cost and full code privacy, albeit with smaller effective context budgets and weaker multi-step reasoning.
- **Frontier Large Language Models (LLMs):** Commercial API models (e.g., GPT-4o, Claude Sonnet, or DeepSeek frontier APIs) offering superior multi-file reasoning at higher per-token expense and network latency.

To balance accuracy against cost, **cascaded routing** `[cite: chen2023frugalgpt, aggarwal2024automix]` defaults to a lightweight Tier~1 SLM and **escalates** to a Tier~2 frontier LLM only when necessary. Unlike open-ended NLP routing that depends on noisy self-verification `[cite: aggarwal2024automix]` or costly trained trajectory value models `[cite: son2026swerouter]`, unit test generation provides **deterministic execution signals** straight from a sandbox: `pytest` syntax/import/runtime failures, `pytest-cov` line/branch gaps, and `mutmut` survivor counts. These deterministic signals form a sound foundation for a training-free cascaded routing policy.

---

## 1.3. Literature Review and Positioning

A systematic survey (updated December 2026) reviewed **37 representative studies** spanning four directly relevant research threads.

### 1.3.1. Search-Based and LLM-Based Automated Unit Test Generation

Among non-LLM Python tools, **Pynguin** `[cite: lukasczyk2022pynguin]` is the foundational SBST generator implementing DynaMOSA, MIO, and WholeSuite evolutionary search for module-level branch coverage, serving as the standard baseline across Python testing studies. Observing that evolutionary search stagnates on complex types or preconditions, **CodaMosa** `[cite: lemieux2023codamosa]` combines Pynguin with Codex API queries whenever coverage plateaus, improving branch coverage across 27 Python projects (486 modules).

Subsequent work shifted toward pure LLM-driven test generation with execution feedback. **TestPilot** `[cite: schafer2024testpilot]` evaluated 25 npm JavaScript packages (1,684 API functions), showing execution-error repair lifts GPT-3.5-turbo to 70.2% median statement and 52.8% branch coverage (outperforming Nessie at 51.3%/25.6%, with StarCoder at 54.0%). On Java, **ChatUniTest** `[cite: chen2024chatunitest]` integrates adaptive focal context within a generate–validate–repair cycle; **HITS** `[cite: wang2024hits]` introduces *intra-method slicing* for high-complexity Java methods; **Panta** `[cite: gu2026panta]` pairs static control-flow graphs with iterative coverage feedback to lift line/branch coverage by +26%/+23% on high-complexity classes; and **CasModaTest** `[cite: ni2024casmodatest]` improves Defects4J test accuracy via a task-level "cascaded" *prefix $\rightarrow$ oracle* pipeline (conceptually distinct from multi-tier SLM–LLM model routing).

Specifically for Python, **SymPrompt** `[cite: ryan2024symprompt]` uses `tree-sitter` to extract intra-function path constraints and type hints, boosting correct tests $5\times$ and relative coverage +26% on CodeGen2 (over $2\times$ on GPT-4). **CoverUp** `[cite: pizzorno2025coverup]` (FSE 2025) represents the state of the art in coverage-guided package-level Python test generation, iterating `pytest-cov` gaps with GPT-4 to achieve 80% median line+branch coverage on CodaMosa/Pynguin benchmarks (vs. 47% for CodaMosa) and 89% overall coverage (vs. 77% for MuTAP). A systematic literature review of 178 publications through July 2026 by **Chu et al.** `[cite: chu2026llmutgsurvey]` confirms that weak fault detection, benchmark validity, and industrial cost/reliability remain open concerns. Nevertheless, none of these coverage-oriented tools exploit mutation testing for oracle strengthening or optimize multi-tier API expenditure.

### 1.3.2. Mutation-Guided Generation and Equivalent Mutant Detection

To transcend structural coverage, recent frameworks incorporate mutation testing directly into LLM loops. On Python, **MuTAP** `[cite: dakhel2024mutap]` feeds surviving mutants into LLM prompts without natural-language hints, detecting up to 28% more faulty programs (17% missed by Pynguin and zero/few-shot prompting) and reaching 93.57% mutation score on synthetic faults, yet targets isolated functions without cross-file slicing or equivalent filtering. **Straubinger et al.** `[cite: straubinger2025mutation]` formulate Python mutant killing as iterative *Scientific Debugging* and evaluate LLM recognition of equivalent mutants, outperforming Pynguin while explicitly noting heavy computational and LLM API costs. Complementarily, **RM-RF** `[cite: bruches2026rmrf]` (2026) trains a run-free reward model across Python, Java, and Go to predict compilation, coverage delta, and mutation kill rate (`0.69` mean F1), offering fast surrogate scoring rather than deterministic sandbox verification or equivalent-mutant filtering.

On Java, Kotlin, and Python, **MutGen** `[cite: wang2026mutgen]` (IEEE TSE 2026) iterates PITest feedback over 204 HumanEval-Java and LeetCode-Java methods (reaching 89.5% and 89.1% MS) and highlights that 100%-coverage suites can yield just 4% MS, though without automated filtering; **AdverTest** `[cite: chang2026advertest]` (v3, Aug. 2026) co-evolves dual adversarial Test and Mutant LLM agents on Java (`Defects4J`, `GrowingBugs`) and Python (`SWE-Rebench`), reaching +8.56% fault detection over frontier LLMs and +50.20% over EvoSuite while explicitly citing up to $7.29\times$ higher token cost for immediate mutation feedback `[cite: straubinger2025mutation]`. At industrial scale, **Meta ACH** `[cite: foster2025ach]` (FSE 2025 Companion, pp. 180–191, DOI `10.1145/3696630.3728544`) applies targeted LLM mutation and equivalent-mutant detection across 10,795 Android Kotlin classes (9,095 mutants, 571 privacy tests, 73% engineer acceptance), demonstrating that preprocessing lifts equivalent-detector precision/recall from 0.79/0.47 to 0.95/0.96—yet ACH remains a proprietary Android Kotlin system without Python multi-file slicing or SLM–LLM cost routing.

Parallel research in **Equivalent Mutant Detection (EMD)** builds on **TCE** `[cite: papadakis2015tce]` for C/C++. **Tian et al.** `[cite: tian2024emd]` (ISSTA 2024) conducted the first systematic LLM evaluation across 3,302 Java mutant pairs (+35.69% average F1 gain over traditional EMD baselines); **Shu et al.** `[cite: shu2026multilingualemd]` generalized LLM EMD across 3,302 Java and 1,088 C pairs at ML-comparable latency; and **Wang et al.** `[cite: wang2024llmmutationstudy]` audited 851 real Java bugs across 7 open/closed LLMs, quantifying equivalent mutant prevalence in LLM-assisted mutation workflows. Yet no prior open-source system unites a lightweight, Python-tailored two-stage equivalent mutant filter with multi-file slicing and cost-aware routing.

### 1.3.3. Cost-Aware Model Routing and Code SLMs for Software Engineering

In general LLM serving, **FrugalGPT** `[cite: chen2023frugalgpt]` pioneered **LLM cascades** matching GPT-4 quality at up to 98% lower cost (or +4% accuracy at equal spend). **AutoMix** `[cite: aggarwal2024automix]` (NeurIPS 2024) pairs few-shot SLM self-verification with a POMDP router to cut cost by over 50% across five reasoning benchmarks, **RouteLLM** `[cite: ong2024routellm]` trains preference-based binary routers achieving over $2\times$ cost reduction, and **RADA** `[cite: yang2026rada]` (Dec. 2026) coordinates step-level *Accept, Repair, or Restart* SLM–LLM collaboration via a learned risk estimator on reasoning tasks—contrasting with PyMutRoute's deterministic `pytest`/`mutmut` execution signals.

In Software Engineering, model routing has primarily targeted repository-level *issue repair*. **SWE-Router** `[cite: son2026swerouter]` (ICML 2026 DL4C Workshop) establishes Bayes-optimality for temporal trajectory routing on SWE-bench by probing with a cheap model before deciding escalation via a learned trajectory value model. **Triage** `[cite: madeyski2026triage]` statically dispatches 300 SWE-bench Lite tasks into three LLM tiers using pre-execution code-health signals, lacking dynamic loop feedback.

Enabling practical deployment is the rapid maturation of open-weight **code SLMs**: **Qwen2.5-Coder** `[cite: hui2024qwen25coder]` (0.5B–32B, trained on >5.5T code tokens) leads >10 coding benchmarks—making `Qwen2.5-Coder-7B-Instruct` ideal as PyMutRoute's Tier~1 engine—alongside **DeepSeek-Coder** `[cite: guo2024deepseekcoder]` (1.3B–33B) and **StarCoder2** `[cite: lozhkov2024starcoder2]` (3B–15B on The Stack v2). Furthermore, **Shin et al.** `[cite: shin2024domainadaptation]` (ISSTA 2024) proved even compact models (CodeT5) generate effective Java tests when project-adapted, though requiring per-project fine-tuning rather than training-free context slicing and cascaded escalation.

### 1.3.4. Multi-File Benchmarks and Empirical Test Quality Studies

Rigorous Python test evaluation demands realistic benchmarks and multi-dimensional metrics. At function scope, **TESTEVAL** `[cite: wang2025testeval]` (NAACL 2025 Findings) evaluated 16 LLMs over 210 LeetCode Python programs, showing branch/path targeting remains challenging. At repository scale, **MultiFileTest** (`ProjectTest`) `[cite: wang2026multifiletest]` (ACL 2026 Findings) provides 20 multi-file repositories per language (Python, Java, JavaScript—60 total) and confirms that frontier LLMs still emit severe cross-file executability and cascade errors.

For real-fault validation beyond proxy scores, Python benchmarks rely on **BugsInPy** `[cite: widyasari2020bugsinpy]` (493 reproducible faults across 17 Python repositories with fixed/buggy commits) and **SWT-Bench** `[cite: mundler2024swtbench]` (NeurIPS 2024), which converts GitHub issues into fail-to-pass test synthesis tasks.

Three 2026 empirical studies further anchor PyMutRoute's design: (i) **Zhao et al.** `[cite: zhao2026correlation]` (ISSTA 2026) prove that coverage and mutation scores correlate meaningfully with regression comparisons, yet remain insufficient when the code under test already contains faults—motivating real-bug evaluation; (ii) **Al-Ahmad et al.** `[cite: alahmad2026classevalpython]` show structural coverage saturates near ceiling on ClassEval Python classes while mutation score and executability separate quality; and (iii) **Ouédraogo et al.** `[cite: ouedraogo2026testsmells]` (ACM TOSEM 2026) audit 20,505 LLM-generated suites vs. 14,469 EvoSuite and 779,585 human suites, exposing widespread *Assertion Roulette* and *Magic Number* test smells driven by prompt length and model scale.

---

## 1.4. Qualitative Comparison and Research Gap

Table 1.1 contrasts representative 2023–2026 systems across five essential dimensions: Python multi-file scope, structural coverage optimization, mutation-guided oracle strengthening, equivalent mutant filtering, and cost-aware SLM–LLM routing.

**Table 1.1:** Qualitative comparison of PyMutRoute against closest related systems (2023–2026, updated Dec. 2026).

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
| **PyMutRoute (v2.0)** | **Python · Multi-File (AST + CG)** | **✅** | **✅ (`mutmut` + Batch)** | **✅ (AST + Veto + SLM)** | **✅ (C3 + Tri-Zone)** |

### Research Gap and Tight Architectural Synergy

Table 1.1 exposes a sharp **research gap**: no open-source framework unites cross-file Python slicing, equivalent mutant filtering, and cost-aware execution-guided routing in a single architecture:

1. **Contribution C1 — Token-Budgeted Cross-File AST & Call-Graph Slicing:** Unlike Java intra-method slicing in HITS `[cite: wang2024hits]` or coarse module context in CoverUp `[cite: pizzorno2025coverup]`, C1 resolves relative imports and multi-hop `__init__.py` re-exports, compacts 1–2 hop callees cleanly to fit a 7B SLM's effective context budget, and scores structural `cross_file_complexity`.
2. **Contribution C2 — Precision-First Two-Stage Equivalent Mutant Filter:** Decoupled explicitly from `mutmut`'s `mutate_only_covered_lines` infrastructure masking, C2 replaces C/C++ TCE `[cite: papadakis2015tce]` with five zero-cost, Python-type-preserving static AST rules (Stage~1) followed by a conservative local SLM classifier (Stage~2) tuned to minimize false positives.
3. **Contribution C3 — Training-Free Execution-Guided Cascaded Routing & Budget Guard:** Rather than fuzzy self-verification `[cite: aggarwal2024automix]` or trajectory value models `[cite: son2026swerouter]`, C3 exploits deterministic `pytest` and `mutmut` signals ($k$ consecutive failures, $m$ stubborn mutant rounds, cross-file complexity $T$) bounded by a hard USD cap.

Crucially, **tight coupling** binds C1, C2, and C3 together: (i) **C1 enables C3 and C2**, supplying the compact, import-resolved context needed for a 7B SLM to pass Tier~1 tasks and classify mutants accurately, plus the complexity score $\sigma$ feeding threshold $T$; and (ii) **C2 protects C3**, preventing unkillable equivalent mutants from repeatedly tripping the $m$-round escalation threshold and collapsing Tier~2 API savings.

---

## 1.5. Objectives, Scope, and Research Questions

### 1.5.1. Research Objectives

Guided by *Design Science Research* principles, this thesis targets two complementary objectives:

- **Scientific Objective:** Design, implement, and empirically validate **PyMutRoute** uniting C1, C2, and C3 to simultaneously maximize test adequacy (pass rate, structural coverage, mutation score, real-bug detection) and economic efficiency (token spend, USD cost, latency) across multi-file Python repositories.
- **Software Engineering Objective:** Package PyMutRoute (`v0.1.0`) as an installable open-source product with three practical interfaces—a YAML-configured Python CLI (`pymutroute`), a Composite GitHub Action for PR automation, and a 4-tab Streamlit Web Dashboard—backed by a SHA-256 replication package.

### 1.5.2. Scope and Constraints

- **Target Language & Benchmarks:** Multi-file Python 3 repositories evaluated across all 20 Python repositories of `MultiFileTest`/`ProjectTest` `[cite: wang2026multifiletest]` and 26 verified real-world faults from `BugsInPy` `[cite: widyasari2020bugsinpy]` under a regression-testing protocol.
- **Tooling & Models:** Test execution via `pytest`, line/branch coverage via `pytest-cov` / `coverage.py`, mutation testing via `mutmut` inside isolated `--network=none` Docker containers. Tier~1 runs local open-weight `Qwen2.5-Coder-7B-Instruct` `[cite: hui2024qwen25coder]` and Tier~2 accesses a frontier LLM via an OpenAI-compatible HTTPS API.
- **Exclusions:** End-to-end UI/load/security testing and automated program repair (modifying production application code) lie outside scope; predictive Round-0 ML routing (`P4.8`) and local-SLM test-smell refactoring (`P4.9`) are evaluated strictly as modular extensions alongside the main C1–C2–C3 framework.

### 1.5.3. Research Questions

This study answers four formal Research Questions:

- **RQ1 (Effectiveness & Real-Bug Detection):** Compared against `Pynguin`, `CoverUp`, `Pure-SLM`, and `Pure-LLM`, how strongly does PyMutRoute improve pass rate, line/branch coverage, mutation score (MultiFileTest), and real-world regression fault detection (BugsInPy)?
- **RQ2 (Cost Efficiency & Pareto Frontier):** How much Tier~2 token spend, USD per 100 LOC, and latency does cascaded SLM–LLM routing save relative to `Pure-LLM` while preserving test adequacy on the Cost–Effectiveness Pareto frontier?
- **RQ3 (Ablation, Sensitivity & C2 Filter Accuracy):** What is the individual contribution of C1, C2 (Stage~1 and Stage~2, audited against dual-rater manual ground truth), and C3, and how sensitive is PyMutRoute to $(k, m, T)$ thresholds?
- **RQ4 (Failure Analysis & Modular Extensions):** Which Python language constructs and infrastructure edge cases cause residual failures, and how effective are Round-0 XGBoost pre-routing (`P4.8`) and gated local-SLM test-smell refactoring (`P4.9`)?

### 1.5.4. Thesis Organization

The remainder of this thesis proceeds as follows: **Chapter 2** details stakeholder analysis, 10 functional / 7 non-functional requirements, use cases, and five architectural UML views; **Chapter 3** formalizes the algorithms behind C1, C2, and C3; **Chapter 4** documents implementation, product packaging (CLI, GitHub Action, Dashboard), and offline QA verification; **Chapter 5** reports all empirical results across 300 MultiFileTest runs, 26 BugsInPy bugs, 180 dual-labeled mutants, live P4.4 ablations/sensitivity, and extensions P4.8–P4.9; and **Chapter 6** concludes with limitations and future directions.
