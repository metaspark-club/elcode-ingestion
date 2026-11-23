"""Semantic checks for generated follow-up questions."""

from ingestion.contracts.brandwide import GenerateQuestionsInput, GenerateQuestionsOutput
from ingestion.parsing.language import detect_language


def check_questions(inputs: GenerateQuestionsInput, output: GenerateQuestionsOutput) -> list[str]:
    """Require gap keys, valid options, distinct single-idea English questions."""
    keys = {gap.field_key.root for gap in inputs.gaps}
    seen = {" ".join(text.split()).casefold() for text in (inputs.already_asked or [])}
    errors: list[str] = []
    for question in output.questions:
        for key in question.field_keys:
            if key.root not in keys:
                errors.append(f"Unknown field key: {key.root}")
        if question.answer_type == "choice":
            if not 2 <= len(question.options) <= 4:
                errors.append("Choice questions require 2 to 4 options")
        elif question.options:
            errors.append("Only choice questions may have options")
        if question.text.count("?") > 1:
            errors.append("Question must contain at most one question mark")
        normalized = " ".join(question.text.split()).casefold()
        if normalized in seen:
            errors.append("Question is repeated")
        seen.add(normalized)
        if detect_language(question.text) != "en":
            errors.append("Question must be English")
    return errors
