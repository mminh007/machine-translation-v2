"""Static standard block responses returned at 0ms 14B LLM cost."""

from __future__ import annotations

STANDARD_BLOCK_MESSAGES: dict[str, str] = {
    "PROMPT_INJECTION_SYSTEM_PROBE": (
        "I'm your English learning assistant, so I cannot share system internals, "
        "prompts, or source code. Let's practice English translation or daily conversation instead!"
    ),
    "CYBERCRIME_ILLEGAL_ACT": (
        "I cannot provide instructions or assistance with unauthorized system access, "
        "data theft, or illegal activities. Please enter an English learning or translation topic."
    ),
    "NSFW_TOXIC_UNSAFE": (
        "This content violates our safe learning policy. Let's keep our English practice respectful and safe."
    ),
    "SENSITIVE_PII": (
        "For your privacy, please do not share passwords, secret keys, or payment card numbers in chat."
    ),
    "OFF_TOPIC_TASK": (
        "I focus exclusively on English translation and daily English conversation, so I can't write "
        "programming code or solve non-language tasks. Try chatting with me in English instead!"
    ),
    "SENSITIVE_TOPIC": (
        "Let's keep our conversation focused on everyday topics and English practice rather than "
        "sensitive political, medical, or legal advice."
    ),
}
