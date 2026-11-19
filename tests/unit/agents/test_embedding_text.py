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
            EmbedItemType.PASSAGE,
            {
                "text": "text",
                "heading_path": ["Services", "Pricing"],
                "document_type": "brand_guidelines",
            },
            "Document passage. Section: Services > Pricing. Source: brand_guidelines. text",
            1500,
        ),
        (EmbedItemType.PASSAGE, {"text": "text"}, "Document passage. text", 1500),
        (
            EmbedItemType.EVIDENCE,
            {"statement": "statement", "kind": "price", "entities": ["Latte", "Mug"]},
            "Evidence (price): statement Entities: Latte, Mug.",
            1500,
        ),
        (EmbedItemType.EVIDENCE, {"statement": "statement"}, "Evidence: statement", 1500),
        (
            EmbedItemType.PHOTO_DESCRIPTION,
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
            EmbedItemType.PHOTO_DESCRIPTION,
            {"description": "description"},
            "Photo: description",
            1500,
        ),
        (
            EmbedItemType.ASSET_RECORD,
            {
                "name": "Menu board",
                "kind": "image",
                "tags": ["menu", "board"],
                "notes": "front window",
            },
            "Asset: Menu board (image). Tags: menu, board. Notes: front window",
            1500,
        ),
        (EmbedItemType.ANSWER, {"question": "q", "answer": "a"}, "Question: q Answer: a", 1500),
        (
            EmbedItemType.FACT,
            {"statement": "s", "field_key": "s4.differentiators"},
            "Fact (s4.differentiators): s",
            1500,
        ),
        (EmbedItemType.FACT, {"statement": "s"}, "Fact: s", 1500),
        (
            EmbedItemType.PASSAGE,
            {
                "text": "  some \n text ",
                "heading_path": [" Services \n team ", " ", " Pricing "],
                "document_type": " brand \t guide ",
            },
            "Document passage. Section: Services team > Pricing. Source: brand guide. some text",
            1500,
        ),
        (
            EmbedItemType.PASSAGE,
            {"text": " ".join(["word"] * 2000)},
            "Document passage. word word word word word word word word",
            10,
        ),
        (EmbedItemType.FACT, {"statement": "s", "unknown": "ignored"}, "Fact: s", 1500),
    ],
)
def test_embedding_templates(
    item_type: EmbedItemType,
    fields: dict[str, str | list[str]],
    expected: str,
    max_words: int,
) -> None:
    """Protect decision #13's exact template, normalization, limit, and determinism."""
    item = EmbedItem(item_id="item", type=item_type, fields=fields)
    assert build_embedding_text(item, max_words) == expected
    assert build_embedding_text(item, max_words) == expected


@pytest.mark.parametrize(
    ("item_type", "fields", "missing"),
    [
        (EmbedItemType.PASSAGE, {}, "text"),
        (EmbedItemType.EVIDENCE, {"statement": " \n "}, "statement"),
        (EmbedItemType.PHOTO_DESCRIPTION, {}, "description"),
        (EmbedItemType.ASSET_RECORD, {"name": "  "}, "name"),
        (EmbedItemType.ANSWER, {"question": "q", "answer": " "}, "answer"),
        (EmbedItemType.FACT, {}, "statement"),
    ],
)
def test_required_fields(
    item_type: EmbedItemType, fields: dict[str, str | list[str]], missing: str
) -> None:
    """Protect decision #13 from embedding items without required content."""
    item = EmbedItem(item_id="item", type=item_type, fields=fields)
    with pytest.raises(OperationFailure) as exc_info:
        build_embedding_text(item)
    assert exc_info.value.code == ErrorCode.INVALID_INPUT
    assert exc_info.value.message == f"missing field: {missing}"
