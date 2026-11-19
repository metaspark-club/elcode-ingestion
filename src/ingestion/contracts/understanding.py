"""Provisional input and output contracts for screen_passages (A8), classify_source (A1) and
extract_evidence (A2). Doc 12 Part A is the source; decisions #3 and #12 apply."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LABEL_PATTERN = r"^P[0-9]+$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LabelledPassage(_Strict):
    label: str = Field(pattern=LABEL_PATTERN)
    text: str = Field(min_length=1)


# ---- screen_passages (A8)


class ScreenPassagesInput(_Strict):
    passages: list[LabelledPassage] = Field(min_length=1, max_length=20)


class ScreenItem(_Strict):
    passage: str = Field(pattern=LABEL_PATTERN)
    instruction_like: bool
    quote: str | None
    confidence: float = Field(ge=0, le=1)


class ScreenPassagesOutput(_Strict):
    results: list[ScreenItem]


# ---- classify_source (A1)


class DocumentType(StrEnum):
    BRAND_GUIDELINES = "brand_guidelines"
    PITCH_DECK = "pitch_deck"
    WEBSITE_COPY = "website_copy"
    PAST_SOCIAL_POSTS = "past_social_posts"
    ANALYTICS_EXPORT = "analytics_export"
    CUSTOMER_FEEDBACK = "customer_feedback"
    COMPETITOR_MATERIAL = "competitor_material"
    RESEARCH_REPORT = "research_report"
    PRICING = "pricing"
    LEGAL_COMPLIANCE = "legal_compliance"
    INTERNAL_NOTES = "internal_notes"
    OTHER = "other"


class ClassifySourceInput(_Strict):
    upload_slot: str | None
    file_name: str
    page_count: int | None = Field(default=None, ge=1)
    outline: list[str]
    passages: list[LabelledPassage] = Field(min_length=1)


class SectionHint(_Strict):
    field_prefix: str
    relevance: float = Field(ge=0, le=1)


class ClassifySourceOutput(_Strict):
    document_type: DocumentType
    language: Literal["en", "other"]
    language_supported: bool
    readable: bool
    quality: float = Field(ge=0, le=1)
    section_hints: list[SectionHint]
    contains_instruction_like_text: bool
    notes: str = Field(max_length=200)


# ---- extract_evidence (A2)


class EvidenceKind(StrEnum):
    FACT = "fact"
    NUMBER = "number"
    OFFER = "offer"
    PRICE = "price"
    POLICY = "policy"
    PROOF = "proof"
    QUOTE = "quote"
    BELIEF = "belief"
    SLOGAN = "slogan"
    INSTRUCTION_LIKE = "instruction_like"


class Sensitivity(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    UNKNOWN = "unknown"


class ExtractPassage(_Strict):
    label: str = Field(pattern=LABEL_PATTERN)
    text: str = Field(min_length=1)
    locator: str = ""


class ExtractEvidenceInput(_Strict):
    passages: list[ExtractPassage] = Field(min_length=1, max_length=6)
    section_hints: list[str] = Field(
        default_factory=list, description="Field-key prefixes from A1."
    )


class FieldHint(_Strict):
    key: str
    confidence: float = Field(ge=0, le=1)


class EvidenceItem(_Strict):
    passage: str = Field(pattern=LABEL_PATTERN)
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    kind: EvidenceKind
    entities: list[str]
    field_hints: list[FieldHint]
    sensitivity: Sensitivity
    confidence: float = Field(ge=0, le=1)


class ExtractEvidenceOutput(_Strict):
    items: list[EvidenceItem]


OPERATION_MODELS: dict[str, type[BaseModel]] = {
    "screen_passages_input": ScreenPassagesInput,
    "screen_passages_output": ScreenPassagesOutput,
    "classify_source_input": ClassifySourceInput,
    "classify_source_output": ClassifySourceOutput,
    "extract_evidence_input": ExtractEvidenceInput,
    "extract_evidence_output": ExtractEvidenceOutput,
}


class ExtractEvidenceResult(_Strict):
    """What the operation returns: verified items plus how many the model produced that failed
    verification (fabricated quote, quote over 25 words) and were dropped."""

    items: list[EvidenceItem]
    dropped_items: int = Field(ge=0)


OPERATION_MODELS["extract_evidence_result"] = ExtractEvidenceResult
