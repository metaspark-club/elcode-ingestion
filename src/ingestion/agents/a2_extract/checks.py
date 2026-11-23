"""Semantic checks and quote verification for extracted evidence."""

from typing import Any, Self

from pydantic import ModelWrapValidatorHandler, PrivateAttr, model_validator

from ingestion.agents.catalogue import Catalogue
from ingestion.contracts.understanding import EvidenceItem, ExtractEvidenceOutput, ExtractPassage


class ExtractEvidenceReply(ExtractEvidenceOutput):
    """Discard model-marked prices before validating the public evidence contract."""

    _dropped_prices: int = PrivateAttr(default=0)

    @model_validator(mode="wrap")
    @classmethod
    def drop_prices(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        dropped = 0
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            items = data["items"]
            kept = [
                item
                for item in items
                if not (isinstance(item, dict) and item.get("kind") == "price")
            ]
            dropped = len(items) - len(kept)
            data = {**data, "items": kept}
        output = handler(data)
        output._dropped_prices = dropped
        return output

    @property
    def dropped_prices(self) -> int:
        return self._dropped_prices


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
