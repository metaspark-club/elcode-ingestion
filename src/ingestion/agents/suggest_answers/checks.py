"""Deterministic evidence selection and suggestion verification."""

import re

from ingestion.contracts.brandwide import (
    EvidenceIn,
    QuestionIn,
    SuggestAnswersOutput,
)

_WORDS = re.compile(r"[a-z]{3,}")
_NUMBERS = re.compile(r"\d+(?:[.,]\d+)*%?")


def select_evidence(
    questions: list[QuestionIn], evidence: list[EvidenceIn], per_question: int = 8
) -> list[EvidenceIn]:
    """Select the highest word-overlap evidence per question, preserving input order."""
    selected: set[int] = set()
    words = [set(_WORDS.findall(item.text.lower())) for item in evidence]
    for question in questions:
        question_words = set(_WORDS.findall(question.question.lower()))
        ranked = sorted(range(len(evidence)), key=lambda i: -len(words[i] & question_words))
        selected.update(ranked[:per_question])
    return [item for i, item in enumerate(evidence) if i in selected]


def verify_suggestions(
    questions: list[QuestionIn],
    evidence_ids_by_id: dict[str, EvidenceIn],
    output: SuggestAnswersOutput,
) -> list[str]:
    """Reject unknown questions and evidence, unsupported numbers and contradictory answers."""
    keys = {question.field_key.root for question in questions}
    errors: list[str] = []
    unanswerable = {key.root for key in output.unanswerable}
    for suggestion in output.suggestions:
        if suggestion.field_key.root not in keys:
            errors.append(f"Unknown question field key: {suggestion.field_key.root}")
        if suggestion.field_key.root in unanswerable:
            errors.append(f"Field key both suggested and unanswerable: {suggestion.field_key.root}")
        for evidence_id in suggestion.supporting_ids:
            if evidence_id not in evidence_ids_by_id:
                errors.append(f"Unknown supporting evidence id: {evidence_id}")
        numbers = {
            number
            for evidence_id in suggestion.supporting_ids
            if evidence_id in evidence_ids_by_id
            for number in _NUMBERS.findall(evidence_ids_by_id[evidence_id].text)
        }
        for number in _NUMBERS.findall(suggestion.answer):
            if number not in numbers:
                errors.append(f"Unsupported number: {number}")
    return errors
