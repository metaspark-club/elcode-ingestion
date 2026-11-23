"""Provisional contracts for the brand-wide operations: detect_conflicts (A4), generate_questions
(A5), analyse_answers and suggest_answers (decision #4). Doc 12 Part A is the source for A4, A5."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ingestion.contracts.understanding import OPERATION_MODELS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- detect_conflicts (A4)


class Statement(_Strict):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source: str = Field(min_length=1)
    date: str | None = None


class Cluster(_Strict):
    cluster_id: str = Field(min_length=1)
    statements: list[Statement] = Field(min_length=2, max_length=8)


class DetectConflictsInput(_Strict):
    clusters: list[Cluster] = Field(min_length=1, max_length=10)


class Conflict(_Strict):
    ids: list[str] = Field(min_length=2)
    topic: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    severity: Literal["material", "minor"]
    suggested_question: str = Field(min_length=1)


class ClusterConflicts(_Strict):
    """What the model returns for one cluster."""

    conflicts: list[Conflict]
    consistent: list[str]


class ClusterResult(_Strict):
    cluster_id: str
    conflicts: list[Conflict]
    consistent: list[str]


class DetectConflictsResult(_Strict):
    results: list[ClusterResult]


# ---- generate_questions (A5)


class Gap(_Strict):
    rank: int = Field(ge=1)
    field_key: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    known_context: str = ""


class ConflictRef(_Strict):
    ids: list[str] = Field(min_length=2)
    topic: str
    explanation: str
    suggested_question: str = ""


class GenerateQuestionsInput(_Strict):
    brand_summary: str = Field(max_length=2000)
    gaps: list[Gap] = Field(min_length=1, max_length=10)
    conflicts: list[ConflictRef] = Field(default_factory=list, max_length=10)
    already_asked: list[str] = Field(default_factory=list, max_length=5)


class Question(_Strict):
    field_keys: list[str] = Field(min_length=1)
    text: str = Field(min_length=1)
    answer_type: Literal["short", "long", "choice", "upload"]
    options: list[str]
    needed_for: str = Field(min_length=1)
    skippable: bool


class GenerateQuestionsOutput(_Strict):
    questions: list[Question] = Field(max_length=3)


# ---- analyse_answers (decision #4)

ClaimKind = Literal["factual", "number", "superlative", "comparison"]
GapReason = Literal["missing_detail", "vague", "off_topic", "unverifiable"]


class AnswerIn(_Strict):
    answer_id: str = Field(min_length=1)
    field_key: str = Field(min_length=1)
    question: str = Field(min_length=1)
    answer_text: str = Field(min_length=1)


class AnalyseAnswersInput(_Strict):
    answers: list[AnswerIn] = Field(min_length=1, max_length=20)


class AnswerStatement(_Strict):
    answer_id: str
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)


class AnswerClaim(_Strict):
    answer_id: str
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    kind: ClaimKind
    needs_evidence: bool


class AnswerGap(_Strict):
    answer_id: str
    field_key: str
    reason: GapReason
    detail: str = Field(min_length=1)


class AnalyseAnswersOutput(_Strict):
    statements: list[AnswerStatement]
    claims: list[AnswerClaim]
    gaps: list[AnswerGap]


class AnalyseAnswersResult(_Strict):
    statements: list[AnswerStatement]
    claims: list[AnswerClaim]
    gaps: list[AnswerGap]
    dropped_items: int = Field(ge=0)


# ---- suggest_answers (decision #4)


class QuestionIn(_Strict):
    field_key: str = Field(min_length=1)
    question: str = Field(min_length=1)
    answer_type: Literal["short", "long", "choice"]
    options: list[str] = Field(default_factory=list)


class EvidenceIn(_Strict):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    source: str = Field(min_length=1)


class SuggestAnswersInput(_Strict):
    questions: list[QuestionIn] = Field(min_length=1, max_length=5)
    evidence: list[EvidenceIn] = Field(min_length=1, max_length=40)
    known_gaps: list[str] = Field(default_factory=list)


class Suggestion(_Strict):
    field_key: str
    answer: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    supporting_ids: list[str] = Field(min_length=1)
    rationale: str = Field(min_length=1)


class SuggestAnswersOutput(_Strict):
    suggestions: list[Suggestion]
    unanswerable: list[str]


OPERATION_MODELS.update(
    {
        "detect_conflicts_input": DetectConflictsInput,
        "detect_conflicts_result": DetectConflictsResult,
        "generate_questions_input": GenerateQuestionsInput,
        "generate_questions_output": GenerateQuestionsOutput,
        "analyse_answers_input": AnalyseAnswersInput,
        "analyse_answers_result": AnalyseAnswersResult,
        "suggest_answers_input": SuggestAnswersInput,
        "suggest_answers_output": SuggestAnswersOutput,
    }
)


class SuggestAnswersResult(_Strict):
    """What the operation returns: verified suggestions, the questions left unanswered (including
    those whose suggestion failed verification) and how many suggestions were dropped."""

    suggestions: list[Suggestion]
    unanswerable: list[str]
    dropped_suggestions: int = Field(ge=0)


OPERATION_MODELS["suggest_answers_result"] = SuggestAnswersResult
