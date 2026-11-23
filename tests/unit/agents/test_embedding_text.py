"""Decision #13: embedding text is deterministic and fixed per item type."""

import pytest

from ingestion.agents.embedding_text import build_embedding_text
from ingestion.contracts.embedding import EmbedItem, EmbedItemType
from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure


@pytest.mark.parametrize(
    ("item_type", "fields", "expected", "max_words"),
    [
        (
            EmbedItemType.passage,
            {
                "text": "text",
                "heading_path": ["Services", "Pricing"],
                "document_type": "brand_guidelines",
            },
            "Document passage. Section: Services > Pricing. Source: brand_guidelines. text",
            1500,
        ),
        (EmbedItemType.passage, {"text": "text"}, "Document passage. text", 1500),
        (
            EmbedItemType.evidence,
            {"statement": "statement", "kind": "fact", "entities": ["Latte", "Mug"]},
            "Evidence (fact): statement Entities: Latte, Mug.",
            1500,
        ),
        (EmbedItemType.evidence, {"statement": "statement"}, "Evidence: statement", 1500),
        (
            EmbedItemType.photo_description,
            {
                "description": "a latte on a wooden table, warm light.",
                "subjects": ["latte", "table"],
                "setting": "café",
                "mood": "cozy",
                "tags": ["menu"],
            },
            "Photo: a latte on a wooden table, warm light. Subjects: latte, table. "
            "Setting: café. Mood: cozy. Asset tags: menu.",
            1500,
        ),
        (
            EmbedItemType.photo_description,
            {"description": "description"},
            "Photo: description",
            1500,
        ),
        (
            EmbedItemType.asset_record,
            {
                "name": "Menu board",
                "kind": "image",
                "tags": ["menu", "board"],
                "notes": "front window",
            },
            "Asset: Menu board (image). Tags: menu, board. Notes: front window",
            1500,
        ),
        (EmbedItemType.answer, {"question": "q", "answer": "a"}, "Question: q Answer: a", 1500),
        (
            EmbedItemType.fact,
            {"statement": "s", "field_key": "s4.differentiators"},
            "Fact (s4.differentiators): s",
            1500,
        ),
        (EmbedItemType.fact, {"statement": "s"}, "Fact: s", 1500),
        (
            EmbedItemType.passage,
            {
                "text": "  some \n text ",
                "heading_path": [" Services \n team ", " ", " Pricing "],
                "document_type": " brand \t guide ",
            },
            "Document passage. Section: Services team > Pricing. Source: brand guide. some text",
            1500,
        ),
        (
            EmbedItemType.passage,
            {"text": " ".join(["word"] * 2000)},
            "Document passage. word word word word word word word word",
            10,
        ),
        (EmbedItemType.fact, {"statement": "s", "unknown": "ignored"}, "Fact: s", 1500),
    ],
)
def test_embedding_templates(
    item_type: EmbedItemType,
    fields: dict[str, str | list[str]],
    expected: str,
    max_words: int,
) -> None:
    """Protect decision #13's exact template, normalization, limit, and determinism."""
    item = EmbedItem.model_validate({"item_id": "item", "type": item_type, "fields": fields})
    assert build_embedding_text(item, max_words) == expected
    assert build_embedding_text(item, max_words) == expected


@pytest.mark.parametrize(
    ("item_type", "fields", "missing"),
    [
        (EmbedItemType.passage, {}, "text"),
        (EmbedItemType.evidence, {"statement": " \n "}, "statement"),
        (EmbedItemType.photo_description, {}, "description"),
        (EmbedItemType.asset_record, {"name": "  "}, "name"),
        (EmbedItemType.answer, {"question": "q", "answer": " "}, "answer"),
        (EmbedItemType.fact, {}, "statement"),
    ],
)
def test_required_fields(
    item_type: EmbedItemType, fields: dict[str, str | list[str]], missing: str
) -> None:
    """Protect decision #13 from embedding items without required content."""
    item = EmbedItem.model_validate({"item_id": "item", "type": item_type, "fields": fields})
    with pytest.raises(OperationFailure) as exc_info:
        build_embedding_text(item)
    assert exc_info.value.code == ErrorCode.INVALID_REQUEST
    assert exc_info.value.message == f"missing field: {missing}"
