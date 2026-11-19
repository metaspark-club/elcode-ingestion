"""Provisional operation contract (decision #12; architecture section 7).

These models are the source of truth. ``scripts/export_schemas.py`` writes the JSON Schemas
in ``contracts/`` from them, and a contract test fails if the committed schemas are stale.
The contracts package in ``elcode-contracts`` replaces this copy once released.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0.0"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OperationType(StrEnum):
    PARSE_DOCUMENT = "parse_document"
    SCREEN_PASSAGES = "screen_passages"
    CLASSIFY_SOURCE = "classify_source"
    EXTRACT_EVIDENCE = "extract_evidence"
    DESCRIBE_PHOTO = "describe_photo"
    EMBED_TEXTS = "embed_texts"
    DETECT_CONFLICTS = "detect_conflicts"
    GENERATE_QUESTIONS = "generate_questions"
    ANALYSE_ANSWERS = "analyse_answers"
    SUGGEST_ANSWERS = "suggest_answers"


class OperationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ErrorCode(StrEnum):
    FILE_UNREADABLE = "file_unreadable"
    NO_TEXT_LAYER = "no_text_layer"
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    FILE_TOO_LARGE = "file_too_large"
    LIMIT_EXCEEDED = "limit_exceeded"
    MODEL_UNAVAILABLE = "model_unavailable"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    INVALID_INPUT = "invalid_input"
    UNKNOWN_OPERATION = "unknown_operation"
    REQUEST_ID_CONFLICT = "request_id_conflict"
    CANCELLED = "cancelled"
    INTERNAL = "internal"


class OperationError(_Strict):
    code: ErrorCode
    retryable: bool
    message: str = Field(description="For logs only. Never shown to users verbatim.")


class OperationRequest(_Strict):
    """POST /v1/operations body."""

    schema_version: str = SCHEMA_VERSION
    request_id: str = Field(min_length=1, description="Stable idempotency key.")
    operation_type: OperationType
    brand_id: str = Field(min_length=1)
    snapshot_id: str = Field(min_length=1)
    input_hash: str = Field(min_length=1)
    depends_on_revisions: dict[str, str] = Field(default_factory=dict)
    input: dict[str, Any]


class SubmitResponse(_Strict):
    operation_id: str
    status: OperationStatus


class Provenance(_Strict):
    """Which code, prompt and model produced a result (AGENTS.md rule 6)."""

    operation_type: OperationType
    implementation: str = Field(
        description="prompt_id@semver for model operations, parser.<format>@semver for parsers."
    )
    model: str | None = None
    model_version: str | None = None
    schema_version: str
    input_hash: str


class OperationState(_Strict):
    """GET /v1/operations/{id} body."""

    operation_id: str
    request_id: str
    operation_type: OperationType
    snapshot_id: str
    input_hash: str
    status: OperationStatus
    cancel_requested: bool = False
    error: OperationError | None = None


class OperationResult(_Strict):
    """GET /v1/operations/{id}/result body (only when the operation succeeded)."""

    operation_id: str
    request_id: str
    snapshot_id: str
    input_hash: str
    output: dict[str, Any]
    provenance: Provenance


CONTRACT_MODELS: dict[str, type[BaseModel]] = {
    "operation_request": OperationRequest,
    "submit_response": SubmitResponse,
    "operation_state": OperationState,
    "operation_result": OperationResult,
    "operation_error": OperationError,
    "provenance": Provenance,
}
