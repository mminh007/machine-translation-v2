"""Pydantic schemas and sliding-window helpers for AI Graph."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CorrectionCardSchema(BaseModel):
    original_text: str
    natural_text: str
    explanation_vi: str


class GrammarAuditSchema(BaseModel):
    diagnosis_note: str = Field(
        default="",
        description="Brief 1-sentence linguistic diagnosis of the learner's English before deciding has_mistake.",
    )
    has_mistake: bool = Field(default=False)
    correction_card: CorrectionCardSchema | None = Field(default=None)


class ReplyCompanionSchema(BaseModel):
    vietnamese_hint: str = Field(
        default="",
        description="Accurate, natural Vietnamese translation of the assistant reply.",
    )
    suggested_replies: list[str] = Field(default_factory=list, max_length=3)


class PedagogySchema(BaseModel):
    vietnamese_hint: str = Field(description="Concise Vietnamese meaning or hint for the assistant reply.")
    has_mistake: bool = Field(default=False)
    correction_card: CorrectionCardSchema | None = Field(default=None)
    suggested_replies: list[str] = Field(default_factory=list, max_length=3)
