"""Enforce the shared input schemas' revision pins before queueing."""

from collections import Counter
from uuid import UUID

from ingestion.contracts.envelope import OperationRequest, OperationType

_SOURCE_PIN = "source_revision"
_ANSWER_PIN = "answer_revision"
_PIN_RULES = {
    OperationType.ingestion_parse_document: "source_id",
    OperationType.ingestion_describe_photo: "source_id",
    OperationType.ingestion_screen_passages: "single_source",
    OperationType.ingestion_classify_source: "single_source",
    OperationType.ingestion_extract_evidence: "single_source",
    OperationType.ingestion_detect_conflicts: "statements",
    OperationType.ingestion_suggest_answers: "evidence",
    OperationType.ingestion_analyse_answers: "answers",
}


def _is_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def validate_pins(request: OperationRequest) -> str | None:
    rule = _PIN_RULES.get(request.operation_type)
    if rule is None:
        return None
    data = request.input
    if rule == "answers":
        expected = Counter(answer["answer_id"] for answer in data["answers"])
        actual = Counter(
            pin.record_id.root for pin in request.depends_on if pin.record_type == _ANSWER_PIN
        )
        if expected != actual or any(count != 1 for count in expected.values()):
            return "exactly one answer_revision pin is required for each answer"
        return None

    pins = {pin.record_id.root for pin in request.depends_on if pin.record_type == _SOURCE_PIN}
    if rule == "source_id" and data.get("source_revision_id") in pins:
        return None
    if rule == "single_source" and pins:
        return None
    if rule in {"statements", "evidence"}:
        sources = (
            {item["source"] for cluster in data["clusters"] for item in cluster["statements"]}
            if rule == "statements"
            else {item["source"] for item in data["evidence"]}
        )
        # The shared payload permits source display labels in place of revision IDs.
        if len(pins) >= len(sources) and all(
            source in pins for source in sources if _is_uuid(source)
        ):
            return None
    return "missing required source_revision pin"
