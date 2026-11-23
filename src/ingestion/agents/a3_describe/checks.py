"""Validate photo description invariants beyond the output schema."""

import re

from ingestion.contracts.photos import DescribePhotoInput, PhotoDescription


def check_description(output: PhotoDescription, inputs: DescribePhotoInput) -> list[str]:
    errors: list[str] = []
    if any(re.fullmatch(r"#[0-9a-fA-F]{6}", colour) is None for colour in output.dominant_colours):
        errors.append("Dominant colours must be six-digit hex colours.")
    if len(output.description.split()) > 80:
        errors.append("Description must contain at most 80 words.")
    pillars = set(inputs.pillar_names or [])
    if any(use.pillar not in pillars for use in output.suggested_uses):
        errors.append("Suggested use pillars must come from the vocabulary.")
    if output.people.faces_visible and "consent_needed" not in output.review_flags:
        errors.append("Visible faces require the consent_needed review flag.")
    return errors
