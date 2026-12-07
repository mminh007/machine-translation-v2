"""Sliding window history trimming for constant low TTFT."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class MessageLike(Protocol):
    role: str
    content: str


def trim_history(history: Sequence[MessageLike], max_messages: int = 8) -> list[dict[str, str]]:
    """Keep at most the most recent N turns (default 8 messages = 4 user/assistant pairs)."""
    if max_messages <= 0:
        return []
    sliced = list(history)[-max_messages:]
    return [
        {"role": m.role if m.role in {"user", "assistant", "system"} else "user", "content": m.content}
        for m in sliced
        if m.content
    ]
