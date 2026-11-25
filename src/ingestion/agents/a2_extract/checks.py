"""Semantic checks and quote verification for extracted evidence."""

import re
from calendar import month_abbr, month_name
from datetime import date
from typing import Any, Self

from pydantic import ModelWrapValidatorHandler, PrivateAttr, model_validator

from ingestion.agents.catalogue import Catalogue
from ingestion.contracts.understanding import (
    EvidenceItem,
    EvidenceType,
    ExtractEvidenceOutput,
    ExtractPassage,
    SupportLevel,
)

_DOCUMENT_METADATA = re.compile(
    r"^(?:this|the) (?:document|file|guide|brochure|report|text|page) "
    r"(?:contains|describes|sets out|covers|(?:is|was) "
    r"(?:titled|called|intended to|(?:a|an|the) (?:set of|collection of|"
    r"summary|overview|guide|brochure|report|document|file|page|text|list|"
    r"brand guidelines|handbook excerpt|press release|rate card)))\b"
)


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
                if not (
                    isinstance(item, dict)
                    and (item.get("type") == "price" or item.get("kind") == "price")
                )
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
    labels = {passage.label.root for passage in passages}
    errors: list[str] = []
    for item in output.items:
        if item.passage.root not in labels:
            errors.append(f"Unknown passage label: {item.passage.root}")
        for hint in item.field_hints:
            if not catalogue.has_key(hint.key.root):
                errors.append(f"Unknown field key: {hint.key.root}")
    return errors


def verify_quotes(
    passages: list[ExtractPassage], output: ExtractEvidenceOutput
) -> tuple[list[EvidenceItem], int]:
    """Drop evidence whose quote is absent from its passage or exceeds 25 words."""
    texts = {passage.label.root: passage.text for passage in passages}
    kept = [
        _ground_metadata(item, texts[item.passage.root])
        for item in output.items
        if item.passage.root in texts
        and item.quote in texts[item.passage.root]
        and len(item.quote.split()) <= 25
    ]
    return kept, len(output.items) - len(kept)


def filter_redundant_evidence(items: list[EvidenceItem]) -> tuple[list[EvidenceItem], int, int]:
    """Remove explicit document descriptions and keep the first verified duplicate."""
    seen: set[str] = set()
    kept: list[EvidenceItem] = []
    metadata = duplicates = 0
    for item in items:
        statement = " ".join(item.text.casefold().split())
        if _DOCUMENT_METADATA.match(statement):
            metadata += 1
            continue
        key = statement.rstrip(".,;:!? ")
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        kept.append(item)
    return kept, metadata, duplicates


def _stated_date(value: str, passage: str) -> bool:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return False
    forms = [value]
    for month in (month_name[day.month], month_abbr[day.month]):
        forms.extend(
            [
                f"{month} {day.day}, {day.year}",
                f"{month} {day.day} {day.year}",
                f"{day.day} {month} {day.year}",
            ]
        )
    return any(re.search(rf"\b{re.escape(form.casefold())}\b", passage) for form in forms)


def _ground_metadata(item: EvidenceItem, passage: str) -> EvidenceItem:
    update: dict[str, object] = {}
    if item.type in {
        EvidenceType.claim_of_belief,
        EvidenceType.slogan,
        EvidenceType.instruction_like,
    }:
        update["support_level"] = SupportLevel.aspirational

    normalized = " ".join(passage.casefold().split())
    condition = " ".join(item.condition.casefold().split()) if item.condition else ""
    if item.condition is not None and (
        not condition or re.search(rf"(?<!\w){re.escape(condition)}(?!\w)", normalized) is None
    ):
        update["condition"] = None
    for field, value in (("valid_from", item.valid_from), ("valid_to", item.valid_to)):
        if value is not None and not _stated_date(value.root, normalized):
            update[field] = None
    return item.model_copy(update=update)
