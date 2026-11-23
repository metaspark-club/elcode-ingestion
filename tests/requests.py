"""Shared request fixtures for operation scenarios."""

from typing import Any
from uuid import UUID

from elcode_contracts.models import OperationRequest

BRAND_ID = str(UUID(int=1))
OTHER_BRAND_ID = str(UUID(int=2))
SNAPSHOT_ID = str(UUID(int=3))
SOURCE_ID = str(UUID(int=4))
REQUEST_ID = str(UUID(int=5))
SECOND_SOURCE_ID = str(UUID(int=6))
FILE_URL = "https://files.example.test/source?expires=300&signature=fixture"
MISSING_FILE_URL = "https://files.example.test/missing?expires=300&signature=fixture"
INPUT_HASH = "sha256:" + "a" * 64
OTHER_HASH = "sha256:" + "b" * 64


def pin(record_id: str = SOURCE_ID, record_type: str = "source_revision") -> dict[str, Any]:
    return {"record_type": record_type, "record_id": record_id, "revision": 1}


def payload(operation: str, data: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "request_id": REQUEST_ID,
        "operation_type": f"ingestion.{operation}",
        "brand_id": BRAND_ID,
        "snapshot_id": SNAPSHOT_ID,
        "input_hash": INPUT_HASH,
        "depends_on": [pin()],
        "input": data,
        **fields,
    }


def stored_request(key: str = "request-1", **fields: Any) -> OperationRequest:
    from uuid import NAMESPACE_URL, uuid5

    return OperationRequest.model_validate(
        payload(
            "parse_document",
            {"text": "example", "source_revision_id": SOURCE_ID},
            request_id=str(uuid5(NAMESPACE_URL, key)),
            **fields,
        )
    )
