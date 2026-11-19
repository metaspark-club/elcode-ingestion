"""Semantic checks and quote verification for extracted evidence."""

from ingestion.agents.catalogue import Catalogue
from ingestion.contracts.understanding import EvidenceItem, ExtractEvidenceOutput, ExtractPassage


def check_extraction(
    passages: list[ExtractPassage], output: ExtractEvidenceOutput, catalogue: Catalogue
) -> list[str]:
    """Require input passage labels and catalogue keys before accepting model output."""
    labels = {passage.label for passage in passages}
    errors: list[str] = []
    for item in output.items:
        if item.passage not in labels:
            errors.append(f"Unknown passage label: {item.passage}")
        for hint in item.field_hints:
            if not catalogue.has_key(hint.key):
                errors.append(f"Unknown field key: {hint.key}")
    return errors


def verify_quotes(
    passages: list[ExtractPassage], output: ExtractEvidenceOutput
) -> tuple[list[EvidenceItem], int]:
    """Drop evidence whose quote is absent from its passage or exceeds 25 words."""
    texts = {passage.label: passage.text for passage in passages}
    kept = [
        item
        for item in output.items
        if item.passage in texts
        and item.quote in texts[item.passage]
        and len(item.quote.split()) <= 25
    ]
    return kept, len(output.items) - len(kept)
