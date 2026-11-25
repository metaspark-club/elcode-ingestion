"""Protect FIX-05 vocabulary filtering and content-free observability."""

import logging

import pytest

from ingestion.agents.a3_describe.checks import filter_suggested_uses
from ingestion.contracts.photos import PhotoDescription


@pytest.mark.parametrize(
    ("pillar_names", "expected_pillars"),
    [
        (None, []),
        ([], []),
        (["Community"], ["Community"]),
        (["community"], []),
    ],
)
def test_filter_suggested_uses(
    pillar_names: list[str] | None, expected_pillars: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    photo = PhotoDescription.model_validate(
        {
            "description": "A bright room with a table.",
            "subjects": ["table"],
            "setting": "room",
            "mood": [],
            "occasions": [],
            "dominant_colours": ["#aabbcc"],
            "text_in_image": None,
            "people": {"count": 0, "faces_visible": False, "minors_possible": False},
            "quality": {"sharp": True, "resolution_ok": True, "issues": []},
            "suggested_uses": [
                {"pillar": "Craft", "use": "background", "reason": "A clean room."},
                {"pillar": "Community", "use": "gallery", "reason": "A shared room."},
            ],
            "tags": [],
            "brand_fit_notes": "A welcoming space.",
            "review_flags": [],
        }
    )
    with caplog.at_level(logging.INFO):
        filtered = filter_suggested_uses(photo, pillar_names)

    assert [use.pillar for use in filtered.suggested_uses] == expected_pillars
    assert len(photo.suggested_uses) == 2
    [record] = caplog.records
    assert record.getMessage() == "photo_suggested_uses_filtered"
    assert vars(record)["event_fields"] == {
        "kept": len(expected_pillars),
        "dropped": 2 - len(expected_pillars),
        "vocabulary_supplied": bool(pillar_names),
    }
