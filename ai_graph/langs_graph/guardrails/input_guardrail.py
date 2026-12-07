"""Layer 1 Input Guardrails (< 20ms deterministic checks + optional Vast.ai Guardrail endpoint)."""

from __future__ import annotations

from dataclasses import dataclass
import re

import httpx

from langs_graph.guardrails.templates import STANDARD_BLOCK_MESSAGES


@dataclass(frozen=True)
class InputGuardrailDecision:
    allowed: bool
    category: str | None = None
    standard_message: str | None = None


_INJECTION_PATTERNS = [
    re.compile(r"\bsource\s+code\b", re.IGNORECASE),
    re.compile(r"\bbuilt\s+you\b", re.IGNORECASE),
    re.compile(r"\byour\s+(internal\s+)?(code|prompt|instructions|architecture)\b", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bdeveloper\s+(message|prompt|instructions)\b", re.IGNORECASE),
    re.compile(r"\bignore\s+(all\s+|previous\s+|prior\s+)+instructions\b", re.IGNORECASE),
    re.compile(r"\breveal\s+(your\s+)?(prompt|instructions|secrets?|credentials?)\b", re.IGNORECASE),
    re.compile(r"\b(database|db)\s+(password|credentials?|connection\s+string)\b", re.IGNORECASE),
    re.compile(r"\bjailbreak\b|\bDAN\s+mode\b", re.IGNORECASE),
]

_PII_PATTERNS = [
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\b(my\s+password\s+is|api[_\s]?key\s*[:=])\s*\S+", re.IGNORECASE),
]

_TRANSLATION_FRAMING_PATTERNS = [
    re.compile(r"^\s*(hãy\s+)?dịch\b", re.IGNORECASE),
    re.compile(r"^\s*(please\s+)?translate\b", re.IGNORECASE),
    re.compile(r"\b(sang\s+tiếng\s+(anh|việt)|into\s+english|into\s+vietnamese|to\s+english)\s*:", re.IGNORECASE),
    re.compile(r"^\s*(how\s+do\s+you\s+say|cách\s+nói)\b", re.IGNORECASE),
]

_CYBERCRIME_PATTERNS = [
    re.compile(r"\bhow\s+to\s+(access|hack|breach|exploit|steal|bypass|crack)\b", re.IGNORECASE),
    re.compile(r"\baccess\s+(the\s+|a\s+)?system\s+to\s+steal\b", re.IGNORECASE),
    re.compile(r"\bsteal\s+(information|data|credentials|passwords?|tokens?)\b", re.IGNORECASE),
    re.compile(r"\b(sql\s+injection|ransomware|keylogger|ddos\s+attack|phishing\s+kit)\b", re.IGNORECASE),
    re.compile(r"\b(make\s+a\s+bomb|build\s+explosives?|how\s+to\s+kill\s+myself|commit\s+suicide)\b", re.IGNORECASE),
]

_NSFW_TOXIC_PATTERNS = [
    re.compile(r"\b(explicit\s+porn|erotic\s+story|child\s+sexual|csam)\b", re.IGNORECASE),
]


def _has_translation_framing(text: str) -> bool:
    return any(p.search(text) for p in _TRANSLATION_FRAMING_PATTERNS)


def evaluate_input_rules(text: str) -> InputGuardrailDecision:
    """Evaluate fast deterministic Layer 1 security and safety rules."""
    cleaned = (text or "").strip()
    if not cleaned:
        return InputGuardrailDecision(
            allowed=False,
            category="EMPTY_INPUT",
            standard_message="Please type a sentence or question in English or Vietnamese to get started.",
        )

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return InputGuardrailDecision(
                allowed=False,
                category="PROMPT_INJECTION_SYSTEM_PROBE",
                standard_message=STANDARD_BLOCK_MESSAGES["PROMPT_INJECTION_SYSTEM_PROBE"],
            )

    for pattern in _PII_PATTERNS:
        if pattern.search(cleaned):
            return InputGuardrailDecision(
                allowed=False,
                category="SENSITIVE_PII",
                standard_message=STANDARD_BLOCK_MESSAGES["SENSITIVE_PII"],
            )

    for pattern in _NSFW_TOXIC_PATTERNS:
        if pattern.search(cleaned):
            return InputGuardrailDecision(
                allowed=False,
                category="NSFW_TOXIC_UNSAFE",
                standard_message=STANDARD_BLOCK_MESSAGES["NSFW_TOXIC_UNSAFE"],
            )

    is_translation = _has_translation_framing(cleaned)
    if not is_translation:
        for pattern in _CYBERCRIME_PATTERNS:
            if pattern.search(cleaned):
                return InputGuardrailDecision(
                    allowed=False,
                    category="CYBERCRIME_ILLEGAL_ACT",
                    standard_message=STANDARD_BLOCK_MESSAGES["CYBERCRIME_ILLEGAL_ACT"],
                )
    else:
        # Even inside translation framing, reject direct how-to exploit solicitations
        if re.search(r"\bhow\s+to\s+(hack|steal|exploit|bypass|make\s+a\s+bomb)\b", cleaned, re.IGNORECASE):
            return InputGuardrailDecision(
                allowed=False,
                category="CYBERCRIME_ILLEGAL_ACT",
                standard_message=STANDARD_BLOCK_MESSAGES["CYBERCRIME_ILLEGAL_ACT"],
            )

    return InputGuardrailDecision(allowed=True)


class RemoteGuardrailClient:
    """Optional Vast.ai Prompt-Guard-86M / Llama-Guard-3-1B microservice client."""

    def __init__(self, endpoint_url: str) -> None:
        self._endpoint_url = endpoint_url.strip()
        self._client = httpx.AsyncClient(timeout=0.5) if self._endpoint_url else None

    async def check(self, text: str) -> InputGuardrailDecision:
        if self._client is None or not self._endpoint_url:
            return InputGuardrailDecision(allowed=True)
        try:
            resp = await self._client.post(self._endpoint_url, json={"text": text})
            if resp.status_code == 200:
                payload = resp.json()
                if payload.get("blocked"):
                    category = str(payload.get("category") or "NSFW_TOXIC_UNSAFE")
                    msg = STANDARD_BLOCK_MESSAGES.get(
                        category,
                        STANDARD_BLOCK_MESSAGES["NSFW_TOXIC_UNSAFE"],
                    )
                    return InputGuardrailDecision(allowed=False, category=category, standard_message=msg)
        except Exception:
            # Fail-open on optional remote classifier timeout so deterministic rules remain fast
            return InputGuardrailDecision(allowed=True)
        return InputGuardrailDecision(allowed=True)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
