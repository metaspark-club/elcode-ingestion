"""Validate photo description invariants beyond the output schema."""

import logging
import re

from ingestion.contracts.photos import PhotoDescription
from ingestion.observability.logs import log_event

logger = logging.getLogger(__name__)


def check_description(output: PhotoDescription) -> list[str]:
    errors: list[str] = []
    if any(re.fullmatch(r"#[0-9a-fA-F]{6}", colour) is None for colour in output.dominant_colours):
        errors.append("Dominant colours must be six-digit hex colours.")
    if len(output.description.split()) > 80:
        errors.append("Description must contain at most 80 words.")
    if output.people.faces_visible and "consent_needed" not in output.review_flags:
        errors.append("Visible faces require the consent_needed review flag.")
    return errors


def filter_suggested_uses(
    output: PhotoDescription, pillar_names: list[str] | None
) -> PhotoDescription:
    pillars = set(pillar_names or [])
    kept = [use for use in output.suggested_uses if use.pillar in pillars]
    dropped = len(output.suggested_uses) - len(kept)
    if not pillars or dropped:
        log_event(
            logger,
            "photo_suggested_uses_filtered",
            kept=len(kept),
            dropped=dropped,
            vocabulary_supplied=bool(pillars),
        )
    return output.model_copy(update={"suggested_uses": kept})
