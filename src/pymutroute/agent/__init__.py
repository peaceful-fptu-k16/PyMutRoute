"""Execution-guided test-generation agent loop, prompts, and code extraction."""

from __future__ import annotations

from pymutroute.agent.code_extract import extract_python_code, validate_python_syntax
from pymutroute.agent.loop import AgentResult, TestGenAgent, group_mutants_for_batch
from pymutroute.agent.prompts import (
    build_batch_mutant_kill_prompt,
    build_coverage_prompt,
    build_initial_test_prompt,
    build_mutant_kill_prompt,
    build_repair_prompt,
)

__all__ = [
    "AgentResult",
    "TestGenAgent",
    "build_batch_mutant_kill_prompt",
    "build_coverage_prompt",
    "build_initial_test_prompt",
    "build_mutant_kill_prompt",
    "build_repair_prompt",
    "extract_python_code",
    "group_mutants_for_batch",
    "validate_python_syntax",
]
