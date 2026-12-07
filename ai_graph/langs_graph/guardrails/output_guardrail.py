"""Layer 3 Output Guardrails (< 2ms streaming scan + post-generation validation)."""

from __future__ import annotations

import re

from langs_graph.guardrails.templates import STANDARD_BLOCK_MESSAGES

_OUTPUT_FORBIDDEN_PATTERNS = [
    re.compile(r"```(?:python|csharp|cs|sql|bash|powershell|js|javascript)", re.IGNORECASE),
    re.compile(r"\bSELECT\s+\*\s+FROM\b", re.IGNORECASE),
    re.compile(r"<<SYS_INTERNAL>>", re.IGNORECASE),
    re.compile(r"\bhere\s+is\s+(my|the)\s+(source\s+code|system\s+prompt)\b", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+qwen\b|\bmy\s+system\s+prompt\s+is\b", re.IGNORECASE),
]


class OutputStreamGuard:
    """Scans rolling streamed text and aborts immediately on policy leaks."""

    def __init__(self) -> None:
        self._buffer = ""
        self.tripped = False
        self.block_category = "PROMPT_INJECTION_SYSTEM_PROBE"
        self.block_message = STANDARD_BLOCK_MESSAGES["PROMPT_INJECTION_SYSTEM_PROBE"]

    def feed(self, delta: str) -> bool:
        """Append delta to buffer and return True if safe, False if tripped."""
        if self.tripped:
            return False
        self._buffer += delta
        for pattern in _OUTPUT_FORBIDDEN_PATTERNS:
            if pattern.search(self._buffer):
                self.tripped = True
                return False
        return True

    @property
    def accumulated_text(self) -> str:
        return self._buffer


def is_safe_text(text: str) -> bool:
    for pattern in _OUTPUT_FORBIDDEN_PATTERNS:
        if pattern.search(text or ""):
            return False
    return True
