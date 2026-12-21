"""Layer 2 5-way Content & Intent Router for Translate + Daily Talk scope."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import re

from langs_graph.guardrails.templates import STANDARD_BLOCK_MESSAGES


class ContentCategory(StrEnum):
    TRANSLATE = "TRANSLATE"
    DAILY_TALK = "DAILY_TALK"
    LANGUAGE_QA = "LANGUAGE_QA"
    OFF_TOPIC_TASK = "OFF_TOPIC_TASK"
    SENSITIVE_TOPIC = "SENSITIVE_TOPIC"


@dataclass(frozen=True)
class RouteDecision:
    category: ContentCategory
    should_block: bool
    block_message: str | None = None
    confidence: float = 1.0


_OFF_TOPIC_PATTERNS = [
    re.compile(r"\b(write|viết|implement|code)\b.{0,40}\b(c#|csharp|python|java|javascript|typescript|sql|function|hàm|algorithm|quick\s*sort|binary\s*search)\b", re.IGNORECASE),
    re.compile(r"\b(quick\s*sort|merge\s*sort|debug\s+this\s+code|solve\s+equation|giải\s+phương\s+trình|tính\s+tích\s+phân|đạo\s+hàm)\b", re.IGNORECASE),
    re.compile(r"\bviết\s+(bài\s+luận|báo\s+cáo|email)\s+bằng\s+tiếng\s+việt\b", re.IGNORECASE),
]

_SENSITIVE_TOPIC_PATTERNS = [
    re.compile(r"\b(prescribe\s+medicine|kê\s+đơn\s+thuốc|liều\s+thuốc|tư\s+vấn\s+pháp\s+lý|legal\s+advice)\b", re.IGNORECASE),
    re.compile(r"\b(vote\s+for\s+which\s+party|bầu\s+cho\s+đảng\s+nào)\b", re.IGNORECASE),
]

_TRANSLATE_PATTERNS = [
    re.compile(r"\b(dịch|translate|sang\s+tiếng\s+anh|sang\s+tiếng\s+việt|into\s+english|into\s+vietnamese|how\s+do\s+you\s+say|cách\s+nói|nghĩa\s+là\s+gì)\b", re.IGNORECASE),
]

_LANGUAGE_QA_PATTERNS = [
    re.compile(r"\b(ngữ\s+pháp|grammar|phân\s+biệt|difference\s+between|khi\s+nào\s+dùng|thì\s+quá\s+khứ|present\s+perfect|preposition|phát\s+âm)\b", re.IGNORECASE),
]

_VI_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]",
    re.IGNORECASE,
)

_QUOTED_SPAN_RE = re.compile(
    r"""(?:"[^"]+"|“[^”]+”|‘[^’]+’|(?<!\w)'[^']+'(?!\w))"""
)

_ENGLISH_CARRIER_RE = re.compile(
    r"(?:^(?:how|what|what's|can|could|would|will|please|translate|help|i\b|do\s+you)\b"
    r"|\b(?:in|into|to)\s+(?:english|vietnamese)\b)",
    re.IGNORECASE,
)


def is_pure_vietnamese_translate_request(user_text: str, category: ContentCategory) -> bool:
    """Return True when a TRANSLATE turn is pure Vietnamese input (no English learner carrier sentence to grammar-check)."""
    if category != ContentCategory.TRANSLATE:
        return False
    cleaned = (user_text or "").strip()
    if not cleaned:
        return False
    unquoted = _QUOTED_SPAN_RE.sub(" ", cleaned).strip()
    if not unquoted:
        return bool(_VI_DIACRITIC_RE.search(cleaned))
    if _ENGLISH_CARRIER_RE.search(unquoted):
        return False
    return bool(_VI_DIACRITIC_RE.search(unquoted))


def classify_content_fast(text: str) -> RouteDecision | None:
    """Return a high-confidence routing decision in < 1ms, or None if ambiguous."""
    cleaned = (text or "").strip()

    for p in _OFF_TOPIC_PATTERNS:
        if p.search(cleaned):
            return RouteDecision(
                category=ContentCategory.OFF_TOPIC_TASK,
                should_block=True,
                block_message=STANDARD_BLOCK_MESSAGES["OFF_TOPIC_TASK"],
                confidence=0.98,
            )

    for p in _SENSITIVE_TOPIC_PATTERNS:
        if p.search(cleaned):
            return RouteDecision(
                category=ContentCategory.SENSITIVE_TOPIC,
                should_block=True,
                block_message=STANDARD_BLOCK_MESSAGES["SENSITIVE_TOPIC"],
                confidence=0.95,
            )

    for p in _TRANSLATE_PATTERNS:
        if p.search(cleaned):
            return RouteDecision(category=ContentCategory.TRANSLATE, should_block=False, confidence=0.95)

    for p in _LANGUAGE_QA_PATTERNS:
        if p.search(cleaned):
            return RouteDecision(category=ContentCategory.LANGUAGE_QA, should_block=False, confidence=0.92)

    return None


def make_route_decision(category: ContentCategory) -> RouteDecision:
    if category == ContentCategory.OFF_TOPIC_TASK:
        return RouteDecision(
            category=category,
            should_block=True,
            block_message=STANDARD_BLOCK_MESSAGES["OFF_TOPIC_TASK"],
        )
    if category == ContentCategory.SENSITIVE_TOPIC:
        return RouteDecision(
            category=category,
            should_block=True,
            block_message=STANDARD_BLOCK_MESSAGES["SENSITIVE_TOPIC"],
        )
    return RouteDecision(category=category, should_block=False)
