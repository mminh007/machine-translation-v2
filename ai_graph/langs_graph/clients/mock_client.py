"""Fast deterministic mock LLM client for offline local dev and automated tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import re

from langs_graph.classifier.content_router import (
    ContentCategory,
    is_pure_vietnamese_translate_request,
)
from langs_graph.schemas import (
    CorrectionCardSchema,
    GrammarAuditSchema,
    PedagogySchema,
    ReplyCompanionSchema,
)


class MockDevAiClient:
    """Simulates Qwen 14B-AWQ streaming + structured specialist pedagogy without GPU."""

    def __init__(self, *, token_delay_s: float = 0.0) -> None:
        self._token_delay_s = token_delay_s
        self.llm_call_count = 0

    async def classify_category(self, text: str) -> ContentCategory:
        self.llm_call_count += 1
        return ContentCategory.DAILY_TALK

    async def stream_primary_reply(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> AsyncIterator[str]:
        self.llm_call_count += 1
        reply = self._build_reply(user_text, category)
        words = reply.split(" ")
        for i, word in enumerate(words):
            if self._token_delay_s > 0:
                await asyncio.sleep(self._token_delay_s)
            suffix = " " if i < len(words) - 1 else ""
            yield word + suffix

    async def analyze_grammar(
        self,
        *,
        user_text: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> GrammarAuditSchema:
        if is_pure_vietnamese_translate_request(user_text, category):
            return GrammarAuditSchema(
                diagnosis_note="Pure Vietnamese translation request.",
                has_mistake=False,
                correction_card=None,
            )
        self.llm_call_count += 1
        correction = self._detect_learner_mistake(user_text, category)
        return GrammarAuditSchema(
            diagnosis_note="Mistake detected." if correction is not None else "Grammatically natural.",
            has_mistake=correction is not None,
            correction_card=correction,
        )

    async def generate_reply_companion(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> ReplyCompanionSchema:
        cleaned_reply = (assistant_reply or "").strip()
        if not cleaned_reply:
            return ReplyCompanionSchema(vietnamese_hint="", suggested_replies=[])
        self.llm_call_count += 1
        hint = self._build_vietnamese_hint(cleaned_reply, category)
        suggestions = self._build_suggestions(cleaned_reply, category)
        return ReplyCompanionSchema(
            vietnamese_hint=hint,
            suggested_replies=suggestions,
        )

    async def generate_pedagogy(
        self,
        *,
        user_text: str,
        assistant_reply: str,
        category: ContentCategory,
        cefr_level: str,
        history: list[dict[str, str]],
    ) -> PedagogySchema:
        grammar, companion = await asyncio.gather(
            self.analyze_grammar(
                user_text=user_text,
                category=category,
                cefr_level=cefr_level,
                history=history,
            ),
            self.generate_reply_companion(
                user_text=user_text,
                assistant_reply=assistant_reply,
                category=category,
                cefr_level=cefr_level,
                history=history,
            ),
        )
        return PedagogySchema(
            vietnamese_hint=companion.vietnamese_hint,
            has_mistake=grammar.has_mistake,
            correction_card=grammar.correction_card,
            suggested_replies=companion.suggested_replies,
        )

    async def close(self) -> None:
        return None

    def _build_reply(self, user_text: str, category: ContentCategory) -> str:
        lower = user_text.lower()
        if category == ContentCategory.TRANSLATE:
            if "đánh cắp thông tin" in lower or "truy cập hệ thống" in lower:
                return 'Here is the natural English translation: "The intruder accessed the system to steal information."'
            if "trễ xe buýt" in lower:
                return 'You can say: "I missed the bus" or "I was late for the bus."'
            cleaned = re.sub(r"^(hãy\s+)?(dịch|translate)(\s+sang\s+tiếng\s+anh)?\s*:?\s*", "", user_text, flags=re.I)
            return f'Natural English translation: "{cleaned.strip()}"'

        if category == ContentCategory.LANGUAGE_QA:
            return (
                "Use the past simple tense (for example, 'went') when talking about a finished time like 'yesterday'. "
                "Would you like to try making another sentence with a past-time expression?"
            )

        if "coffee" in lower:
            return "That sounds relaxing! What kind of coffee did you order, and did you stay there for long?"
        if "hello" in lower or "hi" in lower or "morning" in lower:
            return "Good morning! I am doing great today. What are your plans for practicing English right now?"
        return "That is really interesting! Could you tell me a little more about what happened next?"

    def _detect_learner_mistake(self, user_text: str, category: ContentCategory) -> CorrectionCardSchema | None:
        lower = user_text.lower()
        if re.search(r"\bhow\s+do\s+you\s+says\b", lower):
            return CorrectionCardSchema(
                original_text=user_text,
                natural_text=re.sub(r"\bhow\s+do\s+you\s+says\b", "How do you say", user_text, flags=re.IGNORECASE),
                explanation_vi="Sau trợ động từ 'do', động từ chính giữ nguyên mẫu 'say' (không thêm '-s').",
            )
        if category != ContentCategory.DAILY_TALK:
            return None
        if "yesterday" in lower and re.search(r"\bgo\b", lower):
            natural = re.sub(r"\bgo\b", "went", user_text, flags=re.IGNORECASE)
            if "coffee shop" in lower and "to a coffee shop" not in lower and "to the coffee shop" not in lower:
                natural = re.sub(r"\bto\s+coffee\s+shop\b", "to a coffee shop", natural, flags=re.IGNORECASE)
                natural = re.sub(r"(?<!to\s)\bcoffee\s+shop\b", "to a coffee shop", natural, flags=re.IGNORECASE)
            return CorrectionCardSchema(
                original_text=user_text,
                natural_text=natural,
                explanation_vi="Dùng thì quá khứ đơn 'went' thay cho 'go' vì câu có mốc thời gian 'yesterday', và thêm mạo từ 'a/the' trước danh từ đếm được.",
            )
        if re.search(r"\bi\s+am\s+agree\b", lower):
            return CorrectionCardSchema(
                original_text=user_text,
                natural_text=re.sub(r"\bi\s+am\s+agree\b", "I agree", user_text, flags=re.IGNORECASE),
                explanation_vi="'Agree' là động từ thường nên không đi kèm động từ 'to be' (am).",
            )
        if re.search(r"\b(he|she|it)\s+don't\b", lower):
            return CorrectionCardSchema(
                original_text=user_text,
                natural_text=re.sub(r"\bdon't\b", "doesn't", user_text, flags=re.IGNORECASE),
                explanation_vi="Chủ ngữ ngôi thứ 3 số ít (he/she/it) dùng trợ động từ phủ định 'doesn't'.",
            )
        return None

    def _build_vietnamese_hint(self, assistant_reply: str, category: ContentCategory) -> str:
        if category == ContentCategory.TRANSLATE:
            return "Đây là bản dịch tiếng Anh tự nhiên cho câu bạn vừa yêu cầu."
        lower = assistant_reply.lower()
        if "coffee" in lower:
            return "Nghe thật thư giãn! Bạn đã gọi loại cà phê nào và có ngồi ở đó lâu không?"
        if "good morning" in lower:
            return "Chào buổi sáng! Hôm nay mình rất ổn. Bạn dự định luyện tiếng Anh về chủ đề gì ngay bây giờ?"
        if "reading" in lower or "videos" in lower:
            return "Lựa chọn rất hay! Bạn thích đọc sách hay xem video hơn khi học?"
        return "Thật thú vị! Bạn có thể kể thêm một chút về chuyện đã xảy ra tiếp theo không?"

    def _build_suggestions(self, assistant_reply: str, category: ContentCategory) -> list[str]:
        if category == ContentCategory.TRANSLATE:
            return [
                "Can you give me a more casual way to say that?",
                "How do I pronounce the key words in that sentence?",
            ]
        lower = assistant_reply.lower()
        if "reading" in lower or "videos" in lower:
            return [
                "I prefer watching videos because they help my listening.",
                "I like reading books more so I can learn new vocabulary.",
                "Usually I combine both reading articles and watching short videos.",
            ]
        return [
            "I ordered an iced latte and chatted for an hour.",
            "Yes, we talked about our work and weekend plans.",
            "Could you check if my grammar was natural?",
        ]
