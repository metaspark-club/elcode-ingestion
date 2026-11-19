"""Semantic guards for source classification."""

from ingestion.agents.catalogue import Catalogue
from ingestion.contracts.understanding import ClassifySourceOutput


def check_classification(output: ClassifySourceOutput, catalogue: Catalogue) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for hint in output.section_hints:
        if not catalogue.has_prefix(hint.field_prefix):
            errors.append(f"Unknown field prefix: {hint.field_prefix}")
        if hint.field_prefix in seen:
            errors.append(f"Duplicate field prefix: {hint.field_prefix}")
        seen.add(hint.field_prefix)
    if output.language == "other" and output.language_supported:
        errors.append("Non-English language cannot be supported")
    return errors
