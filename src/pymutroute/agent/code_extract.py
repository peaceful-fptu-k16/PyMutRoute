"""Python code extraction and fast AST syntax validation for LLM responses."""

from __future__ import annotations

import ast
import re

_FENCE_RE = re.compile(
    r"```(?P<lang>[a-zA-Z0-9_+-]*)[ \t]*\r?\n(?P<body>.*?)```",
    re.DOTALL,
)
_PYTHON_LANGS: frozenset[str] = frozenset({"python", "py", "python3"})


def validate_python_syntax(code: str) -> tuple[bool, str]:
    """Validate Python syntax quickly via ``ast.parse`` without executing code.

    Returns ``(True, "")`` for non-empty syntactically valid Python code, or
    ``(False, error_message)`` otherwise.
    """
    stripped = code.strip()
    if not stripped:
        return False, "SyntaxError: extracted test code is empty"
    try:
        ast.parse(stripped)
    except SyntaxError as exc:
        line_info = f" (line {exc.lineno})" if exc.lineno is not None else ""
        return False, f"SyntaxError: {exc.msg}{line_info}"
    return True, ""


def extract_python_code(response_text: str) -> str:
    """Extract Python source code from a language-model response.

    Handles:
    - Single or multiple fenced ```` ```python ... ``` ```` / ```` ```py ... ``` ```` blocks.
    - Generic fenced ```` ``` ... ``` ```` blocks when no Python-labeled fence exists.
    - Raw Python code returned without markdown fences.
    """
    if not response_text or not response_text.strip():
        return ""

    py_blocks: list[str] = []
    generic_blocks: list[str] = []

    for match in _FENCE_RE.finditer(response_text):
        lang = match.group("lang").strip().lower()
        body = match.group("body").strip()
        if not body:
            continue
        if lang in _PYTHON_LANGS:
            py_blocks.append(body)
        elif lang == "":
            generic_blocks.append(body)

    candidates = py_blocks if py_blocks else generic_blocks
    if not candidates:
        return response_text.strip()

    if len(candidates) == 1:
        return candidates[0]

    # Multiple blocks: prefer joining if the combined code parses cleanly.
    joined = "\n\n".join(candidates)
    valid_joined, _ = validate_python_syntax(joined)
    if valid_joined:
        return joined

    # Otherwise return the longest syntactically valid block, falling back to the longest block.
    valid_blocks = [block for block in candidates if validate_python_syntax(block)[0]]
    pool = valid_blocks if valid_blocks else candidates
    return max(pool, key=len)


__all__ = ["extract_python_code", "validate_python_syntax"]
